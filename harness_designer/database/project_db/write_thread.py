# © 2025-2026 Kevin G. Schlosser

"""
The thread that writes the project tables' write caches to the database.

A table that has something in its write cache puts itself on this thread's queue (``TableData.set_wake``). The thread
empties the queue, takes what every table has waiting in one step, builds the statements from what it took and writes them in
one transaction. See ``DATABASE_READ_CACHE_WRITE_THREAD.md`` sections 10.2 to 10.4 and 10.8.

* The queue is the only signal: it carries tables (something is waiting), a resume token (a gesture closed), flush tokens (wait
  until what was waiting is written) and a stop token.
* While a gesture is open the thread takes nothing, so a drag or rotation is written as one batch when the gesture closes.
* Only the tables that put themselves on the queue are taken (a table that woke the thread during a gesture is kept in a held set
  until the gesture closes). The database does not enforce foreign keys (on purpose, so a table can be written on its own), so
  nothing is ordered across tables. The take is made while holding
  :data:`~harness_designer.database.project_db.table_data.BUFFER_LOCK` (the lock the gesture's begin and end and the recording of a
  change in a gesture hold), so a gesture is either all in the take or not in it. Only the swaps of the write caches happen under
  that lock: the statements are built and run after it is let go.
* A batch that fails is kept in ``failed`` and ``on_failure`` is called. Nothing newer is written while one is kept (a retry of an old
  batch after newer ones would put old values over new ones): the tables that wake the thread are held, and what they hold is
  written after :meth:`retry` has written the kept batches. :meth:`discard` drops everything the thread holds, and ``drop`` makes it
  drop what it takes instead of writing it (the user chose to leave without writing).
* Each table's statements run through the connector as deletes, inserts, updates (a row deleted and inserted again needs the
  delete first), and the batch ends with one commit. With a writer running, the connector hands the transaction on to the
  database writer (``write_queue``); on MySQL this thread writes.
"""

import queue
import threading
import weakref
from collections.abc import Callable
from typing import Any

from ... import check_types as _check_types
from ... import logger as _logger
from . import table_data as _table_data


class _Token:
    """
    A marker on the queue that is not a table.
    """

    def __init__(self, name: str):
        """
        :param name: What the token is, for ``repr``.
        :type name: str
        """

        self._name = name

    def __repr__(self) -> str:
        return f'<{self._name}>'


_STOP = _Token('stop')
_RESUME = _Token('resume')
_RETRY = _Token('retry')


class FlushToken:
    """
    A request to say when everything on the queue before it has been written.

    Public attributes:

    * done: Set by the write thread once the batch that holds the token is written (or found to hold nothing).
    * held: ``True`` when a gesture was open, so what its changes left in the write caches was not written and was not waited for.
    """

    def __init__(self):
        self.done = threading.Event()
        self.held = False


class DiscardToken(FlushToken):
    """
    A request to drop everything the thread holds, answered like a flush when it has been dropped.
    """


_THREADS: "weakref.WeakSet[WriteThread]" = weakref.WeakSet()


class WriteThread:
    """
    One thread that writes the write caches of the open project's tables.

    Public attributes:

    * batch_number: How many batches have been taken.
    * written_number: The number of the newest batch that was written without an error.
    * failed: The batches that could not be written, as ``(batch number, batch)`` pairs, kept so that nothing is lost.
    * on_failure: Called as ``on_failure(batch number, error)`` on the write thread when a batch fails, or ``None``.
    * drop: When ``True`` the thread takes what is waiting and throws it away instead of writing it.
    """

    @_check_types.do
    def __init__(self, connector: Any, stalled: Callable[[], bool], name: str = 'ProjectWriteThread'):
        """
        Set up the thread; call :meth:`start` to run it.

        :param connector: The database connector; ``executemany``, ``commit`` and ``drain`` are used.
        :type connector: Any

        :param stalled: Returns ``True`` while a gesture is open. Called with ``BUFFER_LOCK`` held.
        :type stalled: :class:`~collections.abc.Callable`

        :param name: The thread's name.
        :type name: str
        """

        self._connector = connector
        self._stalled = stalled

        # tables that woke the thread while a gesture was open: written when it closes
        self._held: set = set()

        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)

        # One take-and-write at a time, so batches reach the database in the order they were taken (the thread and a caller of
        # write_now never interleave). The main thread never takes it.
        self._batch_lock = threading.Lock()

        self.batch_number = 0
        self.written_number = 0
        self.failed: list[tuple[int, list]] = []
        self.on_failure: Callable[[int, BaseException], None] | None = None
        self.drop = False

        _THREADS.add(self)

    @property
    def running(self) -> bool:
        """
        Whether the thread is started and has not stopped.

        :returns: ``True`` while it runs.
        :rtype: bool
        """

        return self._thread.is_alive()

    def start(self) -> None:
        """
        Start the thread. Does nothing if it is already running.
        """

        if not self._thread.is_alive() and self._thread.ident is None:
            self._thread.start()

    def wake(self, table: Any) -> None:
        """
        Tell the thread a table has something waiting. Never blocks while the thread runs, so it can be called with a lock held.

        A thread that has been stopped (the application is exiting) writes nothing more by itself, and a change made after that
        must not be lost, so the calling thread writes what is waiting.

        :param table: The table.
        :type table: :class:`~harness_designer.database.project_db.table_data.TableData`
        """

        self._queue.put(table)

        if self._thread.ident is not None and not self._thread.is_alive():
            self.write_now()

    def resume(self) -> None:
        """
        Tell the thread the last gesture has closed, so what it held is to be written. Never blocks.
        """

        self._queue.put(_RESUME)

    def retry(self) -> None:
        """
        Ask the thread to write the batches that failed again, in order, and then what was held behind them. Never blocks.

        A batch that fails again calls ``on_failure`` again.
        """

        self._queue.put(_RETRY)

    def discard(self, timeout: float | None = 30.0) -> bool:
        """
        Drop the failed batches and what the thread holds, and wait until that is done.

        What is still in the tables' write caches that did not wake the thread is not touched here; the owner of the tables takes
        that.

        :param timeout: Seconds to wait, or ``None`` to wait for ever.
        :type timeout: float | None

        :returns: ``True`` when everything was dropped.
        :rtype: bool
        """

        if not self.running:
            self._discard(set())
            return True

        token = DiscardToken()
        self._queue.put(token)

        return token.done.wait(timeout)

    def flush(self, timeout: float | None = None) -> bool:
        """
        Wait until everything that was waiting when this was called has been written.

        Never call it with a lock held that a change needs. A gesture that is open is not waited for (the thread that opened it
        may be the one waiting): what it changed stays in the caches.

        :param timeout: Seconds to wait, or ``None`` to wait for ever.
        :type timeout: float | None

        :returns: ``True`` when everything was written; ``False`` when a gesture was open, the wait ran out or the thread is not
                  running.
        :rtype: bool
        """

        if not self.running:
            return False

        token = FlushToken()
        self._queue.put(token)

        waited = 0.0

        while not token.done.wait(0.25):
            waited += 0.25

            if not self.running:
                # the thread ended without answering: it was stopped after the token went on the queue
                return False

            if timeout is not None and waited >= timeout:
                return False

        return not token.held

    def write_now(self, final: bool = False) -> bool:
        """
        Take the tables waiting on the queue and write them on the calling thread, the way the thread itself does.

        For a caller that has no thread to hand it to (do not use it while the thread runs: it would take the queue's entries
        from it). A gesture that is open stalls it unless *final* is set.

        :param final: Write even though a gesture is open.
        :type final: bool

        :returns: ``True`` when a gesture was open and its changes were left.
        :rtype: bool
        """

        tables, tokens, _, _ = self._drain([])
        held = self._pass(tables, final)

        for token in tokens:
            token.held = held
            token.done.set()

        return held

    def stop(self, timeout: float | None = None) -> None:
        """
        Write what is waiting, including what an open gesture held, and stop the thread.

        :param timeout: Seconds to wait for the thread to end, or ``None`` to wait for ever.
        :type timeout: float | None
        """

        if not self.running:
            return

        self._queue.put(_STOP)

        if threading.current_thread() is not self._thread:
            self._thread.join(timeout)

    def _drain(self, entries: list) -> tuple:
        """
        Empty the queue.

        :param entries: What was already taken from it.
        :type entries: list

        :returns: The tables, the flush tokens (a discard token is one), whether a stop token was among the entries and whether a retry
                  token was.
        :rtype: tuple
        """

        while True:
            try:
                entries.append(self._queue.get_nowait())
            except queue.Empty:
                break

        tables = {entry for entry in entries if not isinstance(entry, (_Token, FlushToken))}
        tokens = [entry for entry in entries if isinstance(entry, FlushToken)]

        return tables, tokens, _STOP in entries, _RETRY in entries

    def _run(self) -> None:
        """
        The thread's loop: wait on the queue, empty it, write one batch, answer the flush tokens, repeat.
        """

        while True:
            tables, tokens, stop, retry = self._drain([self._queue.get()])

            held = False

            try:
                if any(isinstance(token, DiscardToken) for token in tokens):
                    self._discard(tables)
                    tables = set()

                if retry:
                    self._retry_failed()

                held = self._pass(tables, stop)
            except Exception as err:  # NOQA -- the thread must outlive one bad pass
                _logger.traceback(err, 'the project write thread failed')

            try:
                if tokens:
                    # what a flush returns for is in the database file, not only handed to the connector's writer
                    self._connector.drain()
            except Exception as err:  # NOQA
                _logger.traceback(err, 'the project write thread could not wait for the database writer')

            for token in tokens:
                token.held = held
                token.done.set()

            if stop:
                return

    def _pass(self, tables: set, final: bool) -> bool:
        """
        Take what the tables that woke the thread have waiting and write it as one batch.

        :param tables: The tables that were on the queue.
        :type tables: set

        :param final: Take even though a gesture is open.
        :type final: bool

        :returns: ``True`` when a gesture was open and the tables were kept for when it closes.
        :rtype: bool
        """

        with self._batch_lock:
            if final and self.failed:
                # the last chance: the batches that failed go first, then everything else is written whatever happens to them
                self._retry_failed_locked()

                if self.failed:
                    _logger.error(f'{len(self.failed)} project write batch(es) could not be written and are lost')

            with _table_data.BUFFER_LOCK:
                if self.drop:
                    for table in tables | self._held:
                        if table.is_dirty:
                            table.take_writes()

                    self._held = set()
                    return False

                if self.failed and not final:
                    # nothing newer than a failed batch is written until the user has chosen what to do
                    self._held |= tables
                    return True

                if self._stalled() and not final:
                    self._held |= tables
                    return True

                tables |= self._held
                self._held = set()

                taken = [(table, table.take_writes()) for table in tables if table.is_dirty]

            if not taken:
                return False

            self.batch_number += 1
            number = self.batch_number

            # built from the copy, with no lock held
            batch = [(table, table.statements(writes)) for table, writes in taken]

            try:
                self._write(batch)

            except Exception as err:  # NOQA -- the batch is kept; what to do about it is for on_failure
                _logger.traceback(err, f'project write batch {number} failed')
                self.failed.append((number, batch))

                handler = self.on_failure

                if handler is not None:
                    handler(number, err)

            else:
                self.written_number = number

        return False

    def _discard(self, tables: set) -> None:
        """
        Throw away the failed batches, what the thread held and what the given tables have waiting.

        :param tables: Tables that woke the thread.
        :type tables: set
        """

        with self._batch_lock:
            with _table_data.BUFFER_LOCK:
                for table in tables | self._held:
                    if table.is_dirty:
                        table.take_writes()

                self._held = set()

            self.failed.clear()

    def _retry_failed(self) -> bool:
        """
        Write the batches that failed, oldest first.

        :returns: ``True`` when none is left.
        :rtype: bool
        """

        with self._batch_lock:
            return self._retry_failed_locked()

    def _retry_failed_locked(self) -> bool:
        """
        Write the batches that failed, oldest first. The batch lock is held by the caller.

        It stops at the first one that fails again, calls ``on_failure`` for it and leaves it and the ones after it in ``failed``.

        :returns: ``True`` when none is left.
        :rtype: bool
        """

        while self.failed:
            number, batch = self.failed[0]

            try:
                self._write(batch)

            except Exception as err:  # NOQA -- reported like the first failure
                _logger.traceback(err, f'project write batch {number} failed again')

                handler = self.on_failure

                if handler is not None:
                    handler(number, err)

                return False

            self.failed.pop(0)
            self.written_number = max(self.written_number, number)

        return True

    def _write(self, batch: list) -> None:
        """
        Run one batch through the connector in one transaction: for each table its deletes, inserts and updates.

        :param batch: ``(table, statements)`` pairs, as :meth:`_pass` built them.
        :type batch: list
        """

        connector = self._connector

        for table, statements in batch:
            delete, insert, updates = statements

            if delete is not None:
                sql, rows = delete
                connector.executemany(sql, rows)

            if insert is not None:
                sql, rows = insert
                connector.executemany(sql, rows)

            for sql, rows in updates:
                connector.executemany(sql, rows)

        connector.commit()


def stop_all() -> None:
    """
    Stop every write thread, each after writing what it holds. For the application's exit, before the database writer is flushed.
    """

    for thread in list(_THREADS):
        thread.stop(30)
