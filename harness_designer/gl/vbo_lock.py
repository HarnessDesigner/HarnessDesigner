# (c) 2025-2026 Kevin G. Schlosser

"""One lock for the GPU buffers the canvases share: any number of threads drawing from them, or one thread changing them.

The buffer classes take it themselves (``vbo.py``, ``arena_buffer.py``, ``wire_pool.py``, ``wire_batch.py``), so nothing that
uses a VBO has to know about it.

``threading.Lock`` is used as a binary semaphore: it is released by whichever thread is last, a thread waiting on one sleeps in
the operating system, and it costs about a seventh of ``threading.Semaphore``, which matters because the read side is taken once
per draw call.

Rules:

* The order is GL context first, then this lock, then ``VBOSingleton._instances_lock``.
* A thread that is reading may not ask to write; it would be waiting for itself.
* Nothing that holds the lock may wait on another thread.
"""

import contextlib
import functools
import threading
from collections.abc import Callable as _Callable
from collections.abc import Iterator as _Iterator
from OpenGL import GL
from PySide6 import QtGui

from .. import check_types as _check_types


class _Held(threading.local):
    """
    What the CURRENT thread already holds; a lock does not remember who took it.

    Being a :class:`threading.local`, each thread sees its own counters:

    * reads: How many read blocks the thread is inside.
    * writes: How many write blocks the thread is inside.
    """

    def __init__(self):
        """
        Start the calling thread's counters at zero.

        Run by :class:`threading.local` the first time a thread uses the object.
        """

        super().__init__()

        self.reads = 0
        self.writes = 0


class _ReadSide:
    """
    The read side of the lock, used as ``with VBO_LOCK.read():``.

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


class VBOLock:
    """
    Any number of threads reading the shared buffers, or one thread writing them.

    Reentrant per thread, and a thread that holds the write side may also read.
    A waiting writer holds back new readers.
    """

    @_check_types.do
    def __init__(self, finish: _Callable):
        """
        Create an unheld lock.

        :param finish: Called with the lock still held when a thread leaves its
                       outermost write block.
        :type finish: Callable
        """

        self._finish = finish
        self._held = _Held()
        self._read_side = _ReadSide(self._held)

        self._writers = 0
        self._writers_count = threading.Lock()

    def read(self) -> _ReadSide:
        """
        Get the context manager to hold while drawing from a shared buffer.

        :returns: The shared read side.
        :rtype: :class:`_ReadSide`
        """

        return self._read_side

    @contextlib.contextmanager
    @_check_types.do
    def write(self) -> _Iterator[None]:
        """
        Hold while changing a shared buffer.

        This also covers anything a draw reads along with the buffer (offsets, counts,
        which buffer). The finish callback runs before the outermost block lets go of
        the lock.

        :returns: A context manager.
        :rtype: Iterator[None]

        :raises RuntimeError: If the calling thread is reading and not already
                              writing, since it would be waiting for itself.
        """

        held = self._held

        if not held.writes:
            if held.reads:
                raise RuntimeError('VBO_LOCK.write() while this thread is reading would deadlock')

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
                if held.writes == 1:
                    self._finish()
            finally:
                held.writes -= 1

                if not held.writes:
                    self._read_side.room.release()

                    with self._writers_count:
                        self._writers -= 1

                        if not self._writers:
                            self._read_side.new_readers.release()


@_check_types.do
def _finish_writes() -> None:
    """
    Wait until the GPU has what was written, so other contexts can use it.

    Does nothing without a current OpenGL context, as nothing can have been
    written then.
    """

    if QtGui.QOpenGLContext.currentContext() is not None:
        GL.glFinish()


VBO_LOCK = VBOLock(_finish_writes)


@_check_types.do
def writes(func: _Callable) -> _Callable:
    """
    Decorate a method that changes a shared buffer.

    The whole call then holds ``VBO_LOCK.write()``.

    :param func: Function to wrap.
    :type func: Callable

    :returns: The wrapped function.
    :rtype: Callable
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        """
        Call the wrapped function while holding ``VBO_LOCK.write()``.

        :param args: Positional arguments passed on to the wrapped function.

        :param kwargs: Keyword arguments passed on to the wrapped function.

        :returns: Whatever the wrapped function returns.
        """

        with VBO_LOCK.write():
            return func(*args, **kwargs)

    return wrapper
