# © 2025-2026 Kevin G. Schlosser

"""The controlling worker: one thread that runs the application's events, in order, away from the main thread.

The design is ``THREADING_DESIGN.md`` section 2. The main thread stays the only one that touches the interface, so
anything that needs it is sent there with a *waited* call.

* **Jobs** (:meth:`ControllingWorker.call_on_worker`) run one at a time, in the order they were queued. After each job
  the worker sends an empty call to the main thread and waits for it, which gives the main thread its turn before the
  next job starts (about 0.07 ms when the main thread has nothing to do). A job that has itself waited for the main
  thread has already given it that turn, so no empty call is sent after it.
* **CallAfter from the worker waits** until the main thread has run the call (:meth:`ControllingWorker.call_after`).
  From any other thread it only queues the call, as it always did.
* **CallLater** (:meth:`ControllingWorker.call_later`) starts a zero timer on the main thread; the timer puts the call
  at the back of the worker's queue; the worker then runs it on the main thread. So it runs after every job that was
  already queued, from whichever thread it was called.
* **Idle**: the worker is idle once its queue has stayed empty for :data:`IDLE_SECONDS`. Each idle callback
  (:meth:`ControllingWorker.call_when_idle`) runs once, on the main thread, one step at a time through ``CallLater``;
  one that returns ``True`` runs again. The steps are not activity, so they do not restart the wait. A job that arrives
  while the idle callbacks are running puts the remaining steps back, and the worker waits for another quiet second
  before it continues. With no idle callback queued the worker waits with no timeout.

A call that the worker sends to the main thread and waits for is logged and answered with ``None`` if it raises: an
exception must not stop the worker. Stopping the worker releases every call it is waiting for, so it can be stopped
while the main thread is blocked.
"""

from typing import Any
from collections.abc import Callable

import collections
import queue
import threading
from PySide6 import QtCore

from . import check_types as _check_types
from . import logger as _logger

# How long the worker's queue has to stay empty before the idle callbacks run (user, 2026-12-02).
IDLE_SECONDS = 1.0

# How long :meth:`ControllingWorker.stop` waits for the thread to end.
_STOP_TIMEOUT = 20.0


class _Call:
    """A function with its arguments, made when it is called with none."""

    @_check_types.do
    def __init__(self, func: Callable, args: tuple[Any, ...]):
        self._func = func
        self._args = args

    @_check_types.do
    def __call__(self) -> object:
        return self._func(*self._args)


class _WaitedCall:
    """A call that runs on the main thread while the worker waits for it to finish."""

    @_check_types.do
    def __init__(self, func: Callable, args: tuple[Any, ...]):
        self._func = func
        self._args = args
        self.done = threading.Event()
        self.result: object = None

    @_check_types.do
    def __call__(self) -> None:
        try:
            self.result = self._func(*self._args)
        except Exception as err:  # NOQA
            _logger.traceback(err, 'a call the controlling worker made on the main thread failed')
        finally:
            self.done.set()


class _StartZeroTimer:
    """Runs on the main thread: starts the zero timer that carries a :class:`_LaterCall` or :class:`_IdleStep`."""

    @_check_types.do
    def __init__(self, call: Callable[[], None]):
        self._call = call

    @_check_types.do
    def __call__(self) -> None:
        QtCore.QTimer.singleShot(0, self._call)


class _LaterCall:
    """A ``CallLater`` call: run first by the zero timer on the main thread, then by the worker."""

    @_check_types.do
    def __init__(self, worker: 'ControllingWorker', func: Callable, args: tuple[Any, ...]):
        self._worker = worker
        self._func = func
        self._args = args

    @_check_types.do
    def __call__(self) -> None:
        if threading.current_thread() is self._worker:
            self._worker.call_on_main_and_wait(self._func, *self._args)
        else:
            # the timer fired on the main thread: join the back of the worker's queue
            self._worker.enqueue(self)


class _IdleCallback:
    """A function to run when the worker is idle, with its arguments."""

    @_check_types.do
    def __init__(self, func: Callable, args: tuple[Any, ...]):
        self.func = func
        self.args = args


class _QuietJob:
    """Base of the jobs that are not activity: they neither restart the idle wait nor give the main thread a turn."""


class _Wake(_QuietJob):
    """Wakes the worker so that it works out its timeout again (an idle callback was added)."""

    @_check_types.do
    def __call__(self) -> None:
        pass


class _IdleStep(_QuietJob):
    """One run of one idle callback, carried like a ``CallLater``: by the zero timer, then by the worker."""

    @_check_types.do
    def __init__(self, worker: 'ControllingWorker', callback: _IdleCallback, activity: int):
        self._worker = worker
        self.callback = callback

        # how many jobs the worker had run when this step was scheduled
        self.activity = activity

    @_check_types.do
    def __call__(self) -> None:
        if threading.current_thread() is self._worker:
            self._worker.run_idle_step(self)
        else:
            self._worker.enqueue(self)


@_check_types.do
def _nothing() -> None:
    pass


class ControllingWorker(threading.Thread):
    """Runs the queued jobs one at a time, hands the main thread a turn after each, and runs the idle callbacks."""

    @_check_types.do
    def __init__(self, call_on_main: Callable[[Callable[[], object]], None]):
        """
        :param call_on_main: Queues a call without arguments to the main thread (the emit of the signal that the
            application's dispatcher is connected to). From the main thread it runs the call at once.
        """
        super().__init__(name='ControllingWorker', daemon=True)

        self._call_on_main = call_on_main
        self._jobs = queue.SimpleQueue()

        # guards _idle, _waiting and the stopping check
        self._lock = threading.Lock()
        self._stopping = threading.Event()
        self._waiting: set[_WaitedCall] = set()
        self._idle: collections.deque[_IdleCallback] = collections.deque()

        # the next two are only used on the worker thread
        self._activity = 0
        self._idle_step_out = False

        # set when a job has waited for the main thread: it has had its turn, so the hand-over after the job is not needed
        self._waited_in_job = False

    # ------------------------------------------------------------------
    # Called from any thread
    # ------------------------------------------------------------------

    @_check_types.do
    def enqueue(self, job: Callable[[], object]) -> None:
        """Put a job without arguments at the back of the queue."""
        self._jobs.put(job)

    @_check_types.do
    def call_on_worker(self, func: Callable, *args: tuple[Any]) -> None:
        """Run ``func(*args)`` on the worker, after every job that is already queued."""
        self._jobs.put(_Call(func, args))

    @_check_types.do
    def call_after(self, func: Callable, *args: tuple[Any]) -> object:
        """Run ``func(*args)`` on the main thread.

        Called on the main thread it runs at once and returns what ``func`` returned. Called on the worker it waits until
        the main thread has run the call and returns what ``func`` returned (``None`` if it raised, which is logged, or the
        worker is stopping); called on any other thread it only queues it and returns ``None``.
        """
        if threading.current_thread() is threading.main_thread():
            try:
                return func(*args)
            except Exception as err:  # NOQA
                _logger.traceback(err, 'a call made on the main thread failed')
                return None

        if threading.current_thread() is self:
            return self.call_on_main_and_wait(func, *args)

        self._call_on_main(_Call(func, args))
        return None

    @_check_types.do
    def call_later(self, func: Callable, *args: tuple[Any]) -> None:
        """Run ``func(*args)`` on the main thread once the worker has run every job that is queued now."""
        self.call_after(_StartZeroTimer(_LaterCall(self, func, args)))

    @_check_types.do
    def call_when_idle(self, func: Callable, *args: tuple[Any]) -> None:
        """Run ``func(*args)`` on the main thread when the worker is idle.

        It runs once, unless it returns ``True``, which asks to be called again at the next idle step.
        """
        with self._lock:
            self._idle.append(_IdleCallback(func, args))

        self._jobs.put(_Wake())

    @_check_types.do
    def stop(self) -> None:
        """End the thread. Safe while the worker waits for a main thread that is blocked: the wait is released."""
        with self._lock:
            self._stopping.set()
            waiting = list(self._waiting)

        for call in waiting:
            call.done.set()

        self._jobs.put(None)

        if threading.current_thread() is self:
            return

        self.join(_STOP_TIMEOUT)

        if self.is_alive():
            _logger.error('The controlling worker did not stop')

    # ------------------------------------------------------------------
    # The worker thread
    # ------------------------------------------------------------------

    @_check_types.do
    def call_on_main_and_wait(self, func: Callable, *args: tuple[Any]) -> object:
        """Run ``func(*args)`` on the main thread and wait for it. Worker thread only.

        :returns: What ``func`` returned: ``None`` if it raised (the error is logged) or the worker is stopping.
        """
        call = _WaitedCall(func, args)
        self._waited_in_job = True

        with self._lock:
            if self._stopping.is_set():
                return None

            self._waiting.add(call)

        try:
            self._call_on_main(call)
            call.done.wait()
        finally:
            with self._lock:
                self._waiting.discard(call)

        return call.result

    @_check_types.do
    def run_idle_step(self, step: _IdleStep) -> None:
        """Run one idle callback on the main thread, then start the next step. Worker thread only."""
        self._idle_step_out = False

        if step.activity != self._activity:
            # a job has run since this step was scheduled: the app is not idle, so wait for another quiet second
            with self._lock:
                self._idle.appendleft(step.callback)

            return

        again = self.call_on_main_and_wait(step.callback.func, *step.callback.args)

        if again is True:
            with self._lock:
                self._idle.append(step.callback)

        self._schedule_idle_step()

    @_check_types.do
    def _schedule_idle_step(self) -> None:
        if not self._jobs.empty():
            # a job is waiting: run it first, and wait for a quiet second again afterwards
            return

        with self._lock:
            if not self._idle:
                return

            callback = self._idle.popleft()

        self._idle_step_out = True
        self.call_after(_StartZeroTimer(_IdleStep(self, callback, self._activity)))

    @_check_types.do
    def _timeout(self) -> float | None:
        if self._idle_step_out:
            # the step that is on its way through the queue ends the wait
            return None

        with self._lock:
            if not self._idle:
                return None

        return IDLE_SECONDS

    @_check_types.do
    def _run_job(self, job: Callable[[], object]) -> None:
        try:
            job()
        except Exception as err:  # NOQA
            _logger.traceback(err, 'a controlling worker job failed')

    @_check_types.do
    def run(self) -> None:
        while not self._stopping.is_set():
            try:
                job = self._jobs.get(True, self._timeout())
            except queue.Empty:
                self._schedule_idle_step()
                continue

            if job is None:
                break

            quiet = isinstance(job, _QuietJob)

            if not quiet:
                self._activity += 1

            self._waited_in_job = False
            self._run_job(job)

            if not quiet and not self._waited_in_job:
                # the main thread's turn, before the next job (a job that waited for it has already given it)
                self.call_on_main_and_wait(_nothing)
