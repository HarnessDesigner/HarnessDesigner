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
    """Who queued a statement, in the form ``traceback.format_list`` takes, outermost first.

    Only the frames' names and line numbers are read: ``traceback.extract_stack`` takes 25 times as long, on every write.
    """
    frame = sys._getframe(3)  # NOQA -- past this, add() and the connector's execute
    callers = []

    while frame is not None and len(callers) < _STACK_DEPTH:
        code = frame.f_code
        callers.append((code.co_filename, frame.f_lineno, code.co_name, None))
        frame = frame.f_back

    callers.reverse()

    return callers


class _Transaction:
    """The writes one commit makes."""

    @_check_types.do
    def __init__(self):
        # (SQL, parameters, executemany, the caller's stack)
        self.statements: list[tuple] = []
        self.done = threading.Event()
        self.lastrowid: int | None = None


class WriteQueue:
    """The write buffer of one database file."""

    @_check_types.do
    def __init__(self, db_path: str, report_error: Callable):
        """
        :param db_path: The database file.
        :param report_error: ``report_error(error, sql, parameters, call_stack)``, called on the writer thread.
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
        """Whether there is a writer thread to hand writes to. Without one the caller writes for itself."""
        return _task_threads.writer_running()

    @_check_types.do
    def add(self, operation: str, params: Any, many: bool) -> None:
        """Take a statement into the calling thread's transaction.

        :param params: A copy: the caller may change what it passed in before the statement is run.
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
        """Put the calling thread's transaction in the buffer for the writer. Does not wait."""
        transaction = self._put([threading.get_ident()])

        if transaction is not None:
            self._local.transaction = transaction

    @_check_types.do
    def _put(self, idents: list[int]) -> _Transaction | None:
        """Move the transactions of *idents* into the buffer. Returns the last one moved."""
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
        """Take what is in the buffer, leaving it empty, and write it."""
        with self._writing:
            with self._lock:
                transactions, self._buffer = self._buffer, []
                self._asked = False

            for transaction in transactions:
                self._write(transaction)

    @_check_types.do
    def drain(self) -> None:
        """Return once everything passed in is in the database, the caller's own writes included.

        A plain wait, with no event loop: the writer never calls the main thread, and running events in the middle of a
        read could re-enter the code that is reading.
        """
        if threading.get_ident() in self._open:
            self.commit()

        with self._lock:
            last = self._last

        if last is not None:
            last.done.wait()

    @_check_types.do
    def flush(self) -> None:
        """Buffer what every thread has written, committed or not, and wait for all of it."""
        with self._lock:
            idents = list(self._open)

        self._put(idents)
        self.drain()

    @_check_types.do
    def thread_transaction(self) -> _Transaction | None:
        """The calling thread's latest transaction, written. ``None`` if its last write did not come through here."""
        self.drain()

        return getattr(self._local, 'transaction', None)

    @_check_types.do
    def forget(self) -> None:
        """The calling thread has written for itself: :meth:`thread_transaction` is no longer its latest write."""
        self._local.transaction = None

    @_check_types.do
    def close(self) -> None:
        """Write everything that is left and close the writer's connection."""
        self.flush()

        with self._writing:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    @_check_types.do
    def _write(self, transaction: _Transaction) -> None:
        """One transaction. A statement that fails is reported; the others are still written."""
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
    """Write everything every buffer holds. Before the writer thread is stopped."""
    for queue in list(_QUEUES):
        queue.flush()
