# (c) 2025-2026 Kevin G. Schlosser

"""A read/write lock: any number of threads reading at once, or one thread changing with nothing reading.

``vbo_lock.py`` makes the lock on the shared GPU buffers from it, ``arena_pool.py`` the one on the arena bookkeeping.

``threading.Lock`` is used as a binary semaphore: it is released by whichever thread is last, a thread waiting on one sleeps in
the operating system, and it costs about a seventh of ``threading.Semaphore``, which matters because the read side is taken once
per draw call.

Rules:

* Reentrant per thread, and a thread that holds the write side may also read. A waiting writer holds back new readers.
* A thread that is reading may not ask to write; it would be waiting for itself.
* Nothing that holds a lock may wait on another thread.
* The garbage collector runs weak reference callbacks on whatever thread it happens to be on, at any point, also in the middle
  of a block of one of these locks. A callback that would take that lock, or another one, asks :meth:`RWLock.defer` first.
"""

import collections
import contextlib
import functools
import threading
from collections.abc import Callable as _Callable
from collections.abc import Iterator as _Iterator

from .. import logger as _logger
from .. import check_types as _check_types


class _Held(threading.local):
    """
    What the CURRENT thread already holds; a lock does not remember who took it.

    Being a :class:`threading.local`, each thread sees its own values:

    * reads: How many read blocks the thread is inside.
    * writes: How many write blocks the thread is inside.
    * inside: How many blocks of either side it is inside, entering or leaving.
    * later: Calls to make once it is out of all of them.
    * running: ``True`` while those calls are being made.
    """

    def __init__(self):
        """
        Start the calling thread's values empty.

        Run by :class:`threading.local` the first time a thread uses the object.
        """

        super().__init__()

        self.reads = 0
        self.writes = 0
        self.inside = 0
        self.later = collections.deque()
        self.running = False

    def leave(self) -> None:
        """
        Count one block as left, and after the last one make the calls that waited for it.
        """

        self.inside -= 1

        if self.inside or self.running or not self.later:
            return

        # one loop makes them all: a call that takes the lock itself must not start another loop inside this one
        self.running = True

        try:
            while self.later:
                func, args = self.later.popleft()

                try:
                    func(*args)
                except Exception as err:  # NOQA
                    _logger.traceback(err, 'a call held back until a lock was let go of failed')
        finally:
            self.running = False


class _ReadSide:
    """
    The read side of the lock, used as ``with lock.read():``.

    A class with the two context manager methods, not a generator, because this
    runs for every draw call.
    """

    def __init__(self, held: _Held):
        """
        Create the semaphores and the reader count.

        :param held: Per-thread record of what the current thread holds.
        :type held: :class:`_Held`
        """

        self._held = held

        # held by the group of readers (first one in takes it, last one out frees it) or by one writer
        self.room = threading.Lock()
        # held by the group of writers, so that new readers queue up behind them
        self.new_readers = threading.Lock()

        self.readers = 0
        self._readers_count = threading.Lock()

    def __enter__(self) -> None:
        """
        Take the read side, waiting while a writer holds or is waiting for it.

        A thread that already holds either side goes straight in, or it would end up
        waiting on itself.
        """

        held = self._held

        # counted before anything is taken: a callback can run on this thread at any point from here on
        held.inside += 1

        # A thread that already holds either side goes straight in, or it would end up waiting on itself.
        if not held.reads and not held.writes:
            with self.new_readers:
                with self._readers_count:
                    if not self.readers:
                        self.room.acquire()

                    self.readers += 1

        held.reads += 1

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """
        Give up one level of read access.

        The last reader out frees the lock for a writer.

        :param exc_type: Class of an exception raised in the block, or ``None``.
        :type exc_type:

        :param exc_val: The exception raised in the block, or ``None``.
        :type exc_val:

        :param exc_tb: Traceback of that exception, or ``None``.
        :type exc_tb:
        """

        held = self._held
        held.reads -= 1

        if not held.reads and not held.writes:
            with self._readers_count:
                self.readers -= 1

                if not self.readers:
                    self.room.release()

        held.leave()


class RWLock:
    """
    Any number of threads reading, or one thread writing.

    Reentrant per thread, and a thread that holds the write side may also read.
    A waiting writer holds back new readers.
    """

    @_check_types.do
    def __init__(self, finish: _Callable | None = None):
        """
        Create an unheld lock.

        :param finish: Called with the lock still held when a thread leaves its
                       outermost write block; ``None`` for nothing to call.
        :type finish: Callable | None
        """

        self._finish = finish
        self._held = _Held()
        self._read_side = _ReadSide(self._held)

        self._writers = 0
        self._writers_count = threading.Lock()

    def read(self) -> _ReadSide:
        """
        Get the context manager to hold while reading what the lock is on.

        :returns: The shared read side.
        :rtype: :class:`_ReadSide`
        """

        return self._read_side

    @contextlib.contextmanager
    @_check_types.do
    def write(self) -> _Iterator[None]:
        """
        Hold while changing what the lock is on.

        The finish callback runs before the outermost block lets go of the lock.

        :returns: A context manager.
        :rtype: Iterator[None]

        :raises RuntimeError: If the calling thread is reading and not already
                              writing, since it would be waiting for itself.
        """

        held = self._held

        if held.reads and not held.writes:
            raise RuntimeError('write() while this thread is reading would deadlock')

        held.inside += 1

        try:
            if not held.writes:
                with self._writers_count:
                    if not self._writers:
                        self._read_side.new_readers.acquire()

                    self._writers += 1

                self._read_side.room.acquire()

            held.writes += 1

            try:
                yield
            finally:
                try:
                    if held.writes == 1 and self._finish is not None:
                        self._finish()
                finally:
                    held.writes -= 1

                    if not held.writes:
                        self._read_side.room.release()

                        with self._writers_count:
                            self._writers -= 1

                            if not self._writers:
                                self._read_side.new_readers.release()
        finally:
            held.leave()

    def reads(self, func: _Callable) -> _Callable:
        """
        Decorate a function so that the whole call holds the read side.

        :param func: Function to wrap.
        :type func: Callable

        :returns: The wrapped function.
        :rtype: Callable
        """

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            with self._read_side:
                return func(*args, **kwargs)

        return wrapper

    def writes(self, func: _Callable) -> _Callable:
        """
        Decorate a function so that the whole call holds the write side.

        :param func: Function to wrap.
        :type func: Callable

        :returns: The wrapped function.
        :rtype: Callable
        """

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            with self.write():
                return func(*args, **kwargs)

        return wrapper

    def defer(self, func: _Callable, *args) -> bool:
        """
        Hold a call back while the calling thread is inside this lock.

        For a weak reference callback: the collector can run it on a thread that is in
        the middle of reading or writing, where taking a lock could wait for a thread
        that is waiting for this one. ``func(*args)`` is then made on this same thread,
        as soon as it has let go of the lock altogether.

        :param func: Callable to make later.
        :type func: Callable

        :param args: Positional arguments passed to ``func``.

        :returns: ``True`` when the call was kept for later; ``False`` when the thread
                  is not inside the lock and should go on by itself.
        :rtype: bool
        """

        held = self._held

        if not held.inside:
            return False

        held.later.append((func, args))
        return True
