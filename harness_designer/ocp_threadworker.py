# © 2025-2026 Kevin G. Schlosser

"""
Ensures OCP is only ever accessed from a single, dedicated thread.

OCP is not built/marked as free-threading-safe, so every actual call
into it -- across the whole application -- is funneled through one
worker thread (started here, at import time) via the ``ocp_thread``
decorator. Callers on any other thread block until their submitted work
has run and get the return value (or a re-raised exception) back.

Example use::

    from .ocp_threadworker import ocp_thread as _ocp_thread


    @_ocp_thread
    def func_with_ocp_calls(param1, param2):
        import OCP

        # do ocp code here using the params given
        # NOTE: OCP objects can be returned from this function to be
        #       used in local storage, but if any operations need to be
        #       performed on that object it must be done like what is
        #       seen with this function -- i.e. via another @ocp_thread
        #       function, never directly from an arbitrary thread.


    some_result = func_with_ocp_calls('some arg', param2='some kwarg')
"""

# TODO: I have successfully gotten OCP to compile for all 3 platforms for
#       free threaded python (3.14t). This is a huge deal in terms of
#       performnace but it will require a lot of planning in order to bump the
#       python version being used to 3.14t. This code represents only the start
#       of that work and this work was done to validate being able to use multiple
#       threads when accessing some portions of OCP.

from typing import Any
from collections.abc import Callable

import queue
import threading
import types

from . import check_types as _check_types


class OCPThreadTask:
    """
    One call queued for the OCP thread, and the way to wait for its result.

    The instance holds its own lock acquired from creation until the OCP thread
    has run it, so entering it as a context manager blocks until then.

    Public attributes are the :attr:`result` and :attr:`exception` properties.
    """

    @_check_types.do
    def __init__(self, func: Callable,
                 *args: tuple[Any], **kwargs: dict[str, Any]):

        """
        Store the call and acquire the lock.

        :param func: Function to run on the OCP thread.
        :type func: collections.abc.Callable

        :param args: Positional arguments for ``func``.
        :type args: Any

        :param kwargs: Keyword arguments for ``func``.
        :type kwargs: Any
        """

        self._func = func
        self._args = args
        self._kwargs = kwargs
        self._exception: Exception | None = None
        self._lock = threading.Lock()
        self._lock.acquire()
        self._result = None

    @_check_types.do
    def __enter__(self) -> None:
        """
        Block until the task has been run.
        """

        self._lock.acquire()

    @_check_types.do
    def __exit__(self, exc_type: type[BaseException] | None,
                 exc_val: BaseException | None,
                 exc_tb: types.TracebackType | None) -> None:

        """
        Release the lock again.

        :param exc_type: Type of an exception raised inside the block.
        :type exc_type: type[BaseException] | None

        :param exc_val: That exception.
        :type exc_val: BaseException | None

        :param exc_tb: Its traceback.
        :type exc_tb: :class:`~types.TracebackType` | None
        """

        self._lock.release()

    @_check_types.do
    def __call__(self) -> None:
        """
        Run the call on the current thread and wake the waiting caller.

        An :class:`Exception` is kept in :attr:`exception`
        instead of being raised.
        """

        try:
            self._result = self._func(*self._args, **self._kwargs)
        except Exception as err:
            self._exception = err

        self._lock.release()

    @property
    @_check_types.do
    def result(self) -> object:
        """
        The value the function returned.

        :returns: Return value, ``None`` if it raised.
        :rtype: object
        """

        return self._result

    @property
    @_check_types.do
    def exception(self) -> Exception | None:
        """
        The exception the function raised.

        :returns: The exception, or ``None``.
        :rtype: Exception | None
        """

        return self._exception


class _OCPThreadWorker(threading.Thread):
    """
    The one daemon thread that runs every OCP call, in queue order.
    """

    @_check_types.do
    def __init__(self):
        """
        Create the queue and exit flag. The thread is not started.
        """

        super().__init__(name='OCP Access Thread')
        self.daemon = True
        self._queue = queue.Queue()
        self._exit_event = threading.Event()

    @_check_types.do
    def add(self, func: Callable, *args: tuple[Any],
            **kwargs: dict[str, Any]) -> object:

        """
        Run a function on the OCP thread and wait for it.

        Must not be called from the OCP thread itself,
        which would wait on itself.

        :param func: Function to run.
        :type func: collections.abc.Callable

        :param args: Positional arguments for ``func``.
        :type args: Any

        :param kwargs: Keyword arguments for ``func``.
        :type kwargs: Any

        :returns: What ``func`` returned.
        :rtype: object

        :raises Exception: Whatever ``func`` raised.
        """

        worker = OCPThreadTask(func, *args, **kwargs)
        self._queue.put_nowait(worker)

        with worker:
            pass

        if worker.exception is not None:
            raise worker.exception

        return worker.result

    @_check_types.do
    def run(self) -> None:
        """
        Thread body: run queued tasks until :meth:`stop` is called.
        """

        while not self._exit_event.is_set():
            worker = self._queue.get(True)
            if worker is not None:
                worker()

    @_check_types.do
    def stop(self) -> None:
        """
        Ask the thread to end and wait for it.

        :raises RuntimeError: If it has not ended after 20 seconds.
        """

        self._exit_event.set()
        self._queue.put(None)

        self.join(20.0)
        if self.is_alive():
            raise RuntimeError('could not stop OCP access thread')


OCPThreadWorker = _OCPThreadWorker()
OCPThreadWorker.start()


@_check_types.do
def ocp_thread(func: Callable) -> Callable:
    """
    Decorate a function so that it always runs on the OCP thread.

    The caller blocks until it has run and gets its return value, or has its
    exception raised.

    :param func: Function that uses OCP.
    :type func: collections.abc.Callable

    :returns: Wrapper that queues the call.
    :rtype: collections.abc.Callable
    """

    @_check_types.do
    def _wrapper(*args: tuple[Any], **kwargs: dict[str, Any]) -> object:
        """
        Run the decorated function on the OCP thread.

        :param args: Positional arguments for the function.
        :type args: Any

        :param kwargs: Keyword arguments for the function.
        :type kwargs: Any

        :returns: What the function returned.
        :rtype: object
        """

        res = OCPThreadWorker.add(func, *args, **kwargs)
        return res

    return _wrapper
