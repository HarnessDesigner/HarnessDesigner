# (c) 2025-2026 Kevin G. Schlosser

"""The database's write buffer, emptied by the database writer thread (see :mod:`harness_designer.task_threads`).

Any thread passes in what is to be written: its statements are gathered until it commits, and the finished transaction goes
into the buffer. The writer thread takes everything that is in the buffer, leaving it empty, and writes it on a connection of
its own. One lock guards the buffer, so only one thread at a time is ever in it.

Nothing waits for a write except a read: :meth:`WriteQueue.drain` returns once what was passed in is in the database.
"""

from collections.abc import Callable
from typing import Any

import sqlite3
import sys
import threading
import weakref

from .... import logger as _logger
from .... import check_types as _check_types
from .... import task_threads as _task_threads


# seconds a write waits for another connection (a download thread's) to let go of the database
_BUSY_TIMEOUT = 10.0

# how much of the caller's stack is kept with a write, for the report if it fails
_STACK_DEPTH = 16

_QUEUES: "weakref.WeakSet[WriteQueue]" = weakref.WeakSet()


@_check_types.do
def _callers() -> list[tuple]:
    """
    List who queued a statement, for the error report if it fails.

    The result is in the form ``traceback.format_list`` takes, outermost first,
    starting a few frames above this function and holding at most
    ``_STACK_DEPTH`` frames. Only the frames' names and line numbers are read:
    ``traceback.extract_stack`` takes 25 times as long, on every write.

    Compiled (Cython) functions make no Python frames, so in a compiled build
    they are missing from the result, which can be empty.

    :returns: One ``(filename, line number, function name, None)`` tuple per
              frame.
    :rtype: list[tuple]
    """

    try:
        frame = sys._getframe(3)  # NOQA -- past this, add() and the connector's execute
    except ValueError:
        # a compiled build: there are not even that many Python frames
        return []

    callers = []

    while frame is not None and len(callers) < _STACK_DEPTH:
        code = frame.f_code
        callers.append((code.co_filename, frame.f_lineno, code.co_name, None))
        frame = frame.f_back

    callers.reverse()

    return callers


class _Transaction:
    """
    The writes one commit makes.

    * statements: ``(sql, parameters, executemany, call stack)`` for each write.
    * done: Event set once the writer is finished with the transaction.
    * lastrowid: Row id left by the writer's cursor after the transaction.
    """

    @_check_types.do
    def __init__(self):
        """
        Start an empty transaction.
        """

        # (SQL, parameters, executemany, the caller's stack)
        self.statements: list[tuple] = []
        self.done = threading.Event()
        self.lastrowid: int | None = None


class WriteQueue:
    """
    The write buffer of one database file.

    Each thread gathers its own statements with :meth:`add` until it calls
    :meth:`commit`, which moves them into the buffer for the writer thread.
    Transactions are written in the order they were committed, on a connection of
    the queue's own.
    """

    @_check_types.do
    def __init__(self, db_path: str, report_error: Callable):
        """
        Set up an empty buffer for a database file.

        The writer's connection is not opened until there is something to write.

        :param db_path: The database file.
        :type db_path: str

        :param report_error: ``report_error(error, sql, parameters, call_stack)``,
                             called on the thread doing the writing when a write
                             fails.
        :type report_error: :class:`~collections.abc.Callable`
        """

        self._db_path = db_path
        self._report_error = report_error

        # guards everything from here to _local: the buffer and what goes with it
        self._lock = threading.Lock()
        # finished transactions the writer has not taken yet
        self._buffer: list[_Transaction] = []
        # thread ident -> what that thread has written and not committed
        self._open: dict[int, _Transaction] = {}
        # the newest transaction in the buffer: they are written in order, so when it is done they all are
        self._last: _Transaction | None = None
        # the writer has been asked to empty the buffer and has not done it yet
        self._asked = False

        self._local = threading.local()

        # held while writing, so there is one writer at a time and what was taken first is written first
        self._writing = threading.Lock()
        self._connection: sqlite3.Connection | None = None

        _QUEUES.add(self)

    @staticmethod
    @_check_types.do
    def running() -> bool:
        """
        Return whether there is a writer thread to hand writes to.

        Without one the caller writes for itself.

        :returns: ``True`` while the writer thread is running.
        :rtype: bool
        """

        return _task_threads.writer_running()

    @_check_types.do
    def add(self, operation: str, params: Any, many: bool) -> None:
        """
        Add a statement to the calling thread's open transaction.

        :param operation: SQL statement to run.
        :type operation: str

        :param params: The statement's parameters, or the list of parameter sets when
                       *many* is ``True``. Pass a copy: the caller may change what it
                       passed in before the statement is run.
        :type params: Any

        :param many: Whether to run the statement with ``executemany``.
        :type many: bool
        """

        call_stack = _callers()
        ident = threading.get_ident()

        with self._lock:
            transaction = self._open.get(ident)

            if transaction is None:
                transaction = self._open[ident] = _Transaction()

            transaction.statements.append((operation, params, many, call_stack))

    @_check_types.do
    def commit(self) -> None:
        """
        Put the calling thread's transaction in the buffer for the writer.

        Does not wait for it to be written.
        """

        transaction = self._put([threading.get_ident()])

        if transaction is not None:
            self._local.transaction = transaction

    @_check_types.do
    def _put(self, idents: list[int]) -> _Transaction | None:
        """
        Move open transactions into the buffer and ask the writer to empty it.

        The writer is only asked when it does not already have a request pending. If
        it is stopping, the calling thread writes the buffer itself.

        :param idents: Identifiers of the threads whose transactions are to be moved.
                       Threads with nothing open are skipped.
        :type idents: list[int]

        :returns: The last transaction moved, or ``None`` if there was none.
        :rtype: :class:`_Transaction` | None
        """

        moved = None

        with self._lock:
            for ident in idents:
                transaction = self._open.pop(ident, None)

                if transaction is not None:
                    self._buffer.append(transaction)
                    self._last = moved = transaction

            ask = moved is not None and not self._asked

            if ask:
                self._asked = True

        if ask:
            try:
                _task_threads.write(self._write_buffer)
            except RuntimeError:
                # the writer is stopping: the caller writes what is there
                self._write_buffer()

        return moved

    @_check_types.do
    def _write_buffer(self) -> None:
        """
        Take what is in the buffer, leaving it empty, and write it.
        """

        with self._writing:
            with self._lock:
                transactions, self._buffer = self._buffer, []
                self._asked = False

            for transaction in transactions:
                self._write(transaction)

    @_check_types.do
    def drain(self) -> None:
        """
        Wait until everything passed in is in the database.

        The calling thread's own uncommitted writes are committed first. This is a
        plain wait, with no event loop: the writer never calls the main thread, and
        running events in the middle of a read could re-enter the code that is
        reading.
        """

        if threading.get_ident() in self._open:
            self.commit()

        with self._lock:
            last = self._last

        if last is not None:
            last.done.wait()

    @_check_types.do
    def flush(self) -> None:
        """
        Write what every thread has queued, committed or not, and wait for it.
        """

        with self._lock:
            idents = list(self._open)

        self._put(idents)
        self.drain()

    @_check_types.do
    def thread_transaction(self) -> _Transaction | None:
        """
        Return the calling thread's latest transaction, once it has been written.

        :returns: The transaction, or ``None`` if the thread's last write did not come
                  through this queue.
        :rtype: :class:`_Transaction` | None
        """

        self.drain()

        return getattr(self._local, 'transaction', None)

    @_check_types.do
    def forget(self) -> None:
        """
        Note that the calling thread has written for itself.

        :meth:`thread_transaction` no longer describes its latest write.
        """

        self._local.transaction = None

    @_check_types.do
    def close(self) -> None:
        """
        Write everything that is left and close the writer's connection.
        """

        self.flush()

        with self._writing:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    @_check_types.do
    def _write(self, transaction: _Transaction) -> None:
        """
        Write one transaction and mark it done.

        A statement that fails is reported and the others are still written. If the
        transaction as a whole fails (opening the connection or committing, for
        example) it is rolled back, and the loss is logged and reported.

        :param transaction: The transaction to write.
        :type transaction: :class:`_Transaction`
        """

        try:
            if self._connection is None:
                self._connection = sqlite3.connect(self._db_path, timeout=_BUSY_TIMEOUT, check_same_thread=False)
                self._connection.execute('PRAGMA synchronous=NORMAL;')

            cursor = self._connection.cursor()

            for operation, params, many, call_stack in transaction.statements:
                try:
                    if many:
                        cursor.executemany(operation, params)
                    elif params is None:
                        cursor.execute(operation)
                    else:
                        cursor.execute(operation, params)

                except Exception as err:  # NOQA
                    _logger.error('SQLITE write ERROR:', 'CMD:', operation, '\n', 'PARAMS:', params)
                    self._report_error(err, operation, params, call_stack)

            transaction.lastrowid = cursor.lastrowid
            self._connection.commit()

        except Exception as err:  # NOQA
            if self._connection is not None:
                self._connection.rollback()

            operation, params, _, call_stack = transaction.statements[0]
            _logger.error(f'SQLITE: {len(transaction.statements)} writes were lost, the first one:', operation)
            self._report_error(err, operation, params, call_stack)

        finally:
            transaction.done.set()


@_check_types.do
def flush_all() -> None:
    """
    Write everything that every buffer holds.

    Called before the writer thread is stopped.
    """

    for queue in list(_QUEUES):
        queue.flush()
