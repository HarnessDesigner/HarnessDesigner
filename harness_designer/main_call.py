# © 2025-2026 Kevin G. Schlosser

"""
Run a function on the main thread, wait for it, and hand back its result or its error.

Every change to the data cache runs on the main thread (``DATABASE_READ_CACHE_WRITE_THREAD.md`` section 10.11): the render is on the
main thread too, so a change can never land in the middle of a frame and the render needs no lock. A thread that wants to change the
cache calls the change through :func:`apply_on_main`, or the function that makes the change is decorated with :func:`on_main`.

What a call does depends on the thread it is made from:

* The main thread: the function is called right there. Nothing is queued, nothing is waited for and an error is raised to the caller
  as usual. This is the common case and costs one set lookup on the thread identifier.
* A thread that asked to make its own changes (:func:`make_changes_here`): the same as on the main thread, for :func:`on_main`.
* Any other thread: the function is handed to the main thread and the caller waits until it has run. The result is returned. An
  error the function raised is raised again in the caller, with the same type, so code that catches ``RowDeletedError`` from a
  change still works. The hand-over is :func:`~harness_designer.app.CallAfter`, registered by the application with
  :func:`set_poster`; this module imports nothing from the package so the data classes can use it without an import cycle.
* No application (a stand-in script, a CI import, a tool, the start of the program before the application object exists): there
  is no main thread to hand the work to, so the function runs in the caller.

``CallAfter`` alone is not enough for this. From any thread but the controlling worker it only queues and returns ``None``, so the
caller would get neither a result nor an error, and an error raised on the main thread is only logged. This module waits for the
call itself, in every thread.

**A thread that waits for the main thread must not hold a lock the main thread needs.** If it does, neither can go on. A caller that
waits for more than ten seconds causes an error in the log with the name of the thread, the function and the stack the main thread
is at. :func:`close` is called as the application ends: a thread still waiting then runs its function itself, once, because
nothing is drawn any more and the main thread may never come back for it.
"""

import functools
import sys
import threading
import traceback

from .thread_ident import MAIN_THREAD_ID

# How often a waiting thread looks to see whether the application is closing.
_POLL_SECONDS = 0.5

# How long a thread waits before it says in the log that it is still waiting.
_WARN_AFTER_SECONDS = 10.0

# What hands a callable to the main thread (CallAfter), set by the application.
_poster = None

# Set when the application is ending.
_closed = False

# The threads an on_main function runs on as it is: the main thread, and any thread that asked to (make_changes_here)
_CHANGE_THREADS = {MAIN_THREAD_ID}


def set_poster(poster):
    """
    Register what hands a callable with no arguments to the main thread.

    The application registers :func:`~harness_designer.app.CallAfter` as soon as the main thread signal exists. Before that,
    and without an application, a call from another thread runs in that thread.

    :param poster: Called with one callable that takes no arguments; it must not wait, or may wait only until the callable has
                   run. ``None`` removes it.
    :type poster: collections.abc.Callable | None
    """

    global _poster

    _poster = poster


def make_changes_here():
    """
    Let the calling thread run the :func:`on_main` functions itself from now on.

    For a thread the main thread waits for (the peg board rope pull thread), which therefore must not wait for the main thread. Its
    changes to the data cache still take the scene gate, so no frame is drawn while one is made.
    """

    _CHANGE_THREADS.add(threading.get_ident())


def close():
    """
    Tell this module the application is ending.

    A thread that is waiting for the main thread runs its function itself, and later calls run in the thread that makes them, so
    nothing waits for a main thread that has stopped taking work.
    """

    global _closed

    _closed = True


class _Call:
    """
    One function waiting to run on the main thread, and what came of it.

    The main thread and a waiting thread whose application is closing can both reach for the same call. Whichever claims it first
    runs it; the other leaves it alone, so it never runs twice.
    """

    __slots__ = ('func', 'args', 'kwargs', 'done', 'result', 'error', '_claimed', '_lock')

    def __init__(self, func, args, kwargs):
        """
        :param func: The function to call.
        :type func: collections.abc.Callable

        :param args: Its positional arguments.
        :type args: tuple

        :param kwargs: Its keyword arguments.
        :type kwargs: dict
        """

        self.func = func
        self.args = args
        self.kwargs = kwargs
        self.done = threading.Event()
        self.result = None
        self.error = None
        self._claimed = False
        self._lock = threading.Lock()

    def claim(self):
        """
        Take the right to run this call.

        :returns: ``True`` for the first caller only.
        :rtype: bool
        """

        with self._lock:
            if self._claimed:
                return False

            self._claimed = True

            return True

    def run(self):
        """
        Call the function, keep its result or its error, and release the waiting thread.
        """

        try:
            self.result = self.func(*self.args, **self.kwargs)

        except BaseException as err:  # NOQA -- whatever it was is raised again in the thread that waits
            self.error = err

        finally:
            self.done.set()

    def __call__(self):
        """
        Run on the main thread, unless the waiting thread has already run it.
        """

        if self.claim():
            self.run()


def _warn(call, waited):
    """
    Say in the log that a thread has been waiting a long time, and where the main thread is.

    :param call: The call that has not run.
    :type call: _Call

    :param waited: How many seconds the thread has waited.
    :type waited: float
    """

    from . import logger  # NOQA -- late, so that this module needs nothing from the package when it is imported

    name = getattr(call.func, '__qualname__', repr(call.func))
    frame = sys._current_frames().get(MAIN_THREAD_ID)  # NOQA

    if frame is None:
        stack = '(no main thread)'
    else:
        stack = ''.join(traceback.format_stack(frame))

    logger.error(
        f'Thread {threading.current_thread().name} has waited {waited:.0f} s for the main thread to run {name}. A lock held by '
        f'this thread may be what the main thread is waiting for.\nThe main thread is at:\n{stack}')


def _wait(call):
    """
    Wait until the main thread has run a call.

    :param call: The call that was handed over.
    :type call: _Call
    """

    waited = 0.0
    warned = False

    while not call.done.wait(_POLL_SECONDS):
        if _closed:
            if call.claim():
                call.run()

            continue

        waited += _POLL_SECONDS

        if not warned and waited >= _WARN_AFTER_SECONDS:
            warned = True
            _warn(call, waited)


def apply_on_main(func, *args, **kwargs):
    """
    Call ``func(*args, **kwargs)`` on the main thread and return what it returns.

    See the module docstring for what each thread gets. An error raised by ``func`` is raised again in the calling thread.

    :param func: The function to call.
    :type func: collections.abc.Callable

    :param args: Its positional arguments.
    :type args: Any

    :param kwargs: Its keyword arguments.
    :type kwargs: Any

    :returns: What ``func`` returned.
    :rtype: Any
    """

    if threading.get_ident() == MAIN_THREAD_ID:
        return func(*args, **kwargs)

    poster = _poster

    if poster is None or _closed:
        return func(*args, **kwargs)

    call = _Call(func, args, kwargs)

    poster(call)
    _wait(call)

    error = call.error

    if error is not None:
        call.error = None

        try:
            raise error

        finally:
            del error  # the traceback would hold the frame that holds the error

    return call.result


def on_main(func):
    """
    Decorate a function so it always runs on the main thread.

    Called on the main thread it is a plain call plus one comparison. From any other thread the caller waits for the main
    thread, as :func:`apply_on_main` does.

    :param func: The function to wrap.
    :type func: collections.abc.Callable

    :returns: The wrapper.
    :rtype: collections.abc.Callable
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        """
        Call the wrapped function on the main thread.

        :param args: Positional arguments of the wrapped function.

        :param kwargs: Keyword arguments of the wrapped function.

        :returns: What the wrapped function returns.
        """

        if threading.get_ident() in _CHANGE_THREADS:
            return func(*args, **kwargs)

        return apply_on_main(func, *args, **kwargs)

    return wrapper
