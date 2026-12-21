# © 2025-2026 Kevin G. Schlosser

"""
The controlling worker: one thread that runs the application's events, in order,
away from the main thread.

The design is ``THREADING_DESIGN.md`` section 2. The main thread stays the only
one that touches the interface, so anything that needs it is sent there with
a *waited* call.

* **Jobs** (:meth:`ControllingWorker.call_on_worker`) run one at a time, in the
  order they were queued. After each job the worker sends an empty call to the
  main thread and waits for it, which gives the main thread its turn before the
  next job starts (about 0.07 ms when the main thread has nothing to do). A job
  that has itself waited for the main thread has already given it that turn, so
  no empty call is sent after it.
* **CallAfter** (:meth:`ControllingWorker.call_after`) means "right after I
  call this". From another thread it is a Qt signal to the main thread: no
  timer, no place in the worker's queue, so it runs as soon as the main thread
  can take it. Called from the worker it BLOCKS until the main thread has run
  the call. From any other thread it does not block: it only queues the call
  and returns ``None``. Called ON the main thread no signal is emitted at all:
  the call runs inside ``CallAfter`` and Qt's event queue is left out, so it runs
  ahead of calls other threads have queued and the main thread has not yet
  taken.
* **CallLater** (:meth:`ControllingWorker.call_later`) means "when you have
  time to". Its steps: (1) ``CallAfter`` starts a zero timer on the main thread
  (a timer has to be created there; this is the only wait, and only when the
  caller is the worker, for as long as creating the timer takes; it only looks
  blocking when reading the code; called ON the main thread step 1 is not a
  signal either: ``call_after`` runs it inline and the timer is created in the
  caller); (2) when the timer fires, it puts the call
  at the back of the worker's queue; (3) the worker reaches it and runs it on
  the main thread, waiting for it. So it runs after every job that was queued
  before the timer fired, from whichever thread it was called, and a slow call
  holds up the jobs behind it.
* **Order.** The order of ``CallLater`` calls is kept among themselves, through
  the timers and the worker's queue, and for nothing else: ``CallLater`` means
  "when it gets the time to", so it makes no promise about when it runs
  relative to a ``CallAfter`` (or any other event), whichever was made first.
  That depends on timing and on how much is waiting in Qt's event queue (not
  under the application's control) and in the worker's queue. ``CallAfter``
  calls made from one thread run in the order they were made, through Qt's
  event queue.
* **Idle**: the worker is idle once its queue has stayed empty for
  :data:`IDLE_SECONDS`. Each idle callback
  (:meth:`ControllingWorker.call_when_idle`) runs once, on the main thread, one
  step at a time through ``CallLater``; one that returns ``True`` runs again.
  The steps are not activity, so they do not restart the wait. A job that
  arrives while the idle callbacks are running puts the remaining steps back,
  and the worker waits for another quiet second before it continues. With no
  idle callback queued the worker waits with no timeout.

A call that the worker sends to the main thread and waits for is logged and
answered with ``None`` if it raises: an exception must not stop the worker.
Stopping the worker releases every call it is waiting for, so it can be stopped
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
from .thread_ident import MAIN_THREAD_ID

# How long the worker's queue has to stay empty before the
# idle callbacks run (user, 2026-12-02).
IDLE_SECONDS = 1.0

# How long :meth:`ControllingWorker.stop` waits for the thread to end.
_STOP_TIMEOUT = 20.0


class _Call:
    """
    A function with its arguments, run when the object is called with none.
    """

    @_check_types.do
    def __init__(self, func: Callable, args: tuple[Any, ...]):
        """
        Store the function and its arguments.

        :param func: Function to call later.
        :type func: collections.abc.Callable

        :param args: Positional arguments for ``func``.
        :type args: tuple[Any, ...]
        """

        self._func = func
        self._args = args

    @_check_types.do
    def __call__(self) -> object:
        """
        Run the stored call.

        :returns: What the function returned.
        :rtype: 
        """

        return self._func(*self._args)


class _WaitedCall:
    """
    A call run on the main thread while the worker waits for it to finish.

    Public attributes:

    * ``done``: A :class:`threading.Event`, set once the call has run or the
                worker is being stopped.
    * ``result``: What the function returned, ``None`` until then or if it
                  raised.
    """

    @_check_types.do
    def __init__(self, func: Callable, args: tuple[Any, ...]):
        """
        Store the function and its arguments.

        :param func: Function to run on the main thread.
        :type func: collections.abc.Callable

        :param args: Positional arguments for ``func``.
        :type args: tuple[Any, ...]
        """

        self._func = func
        self._args = args
        self.done = threading.Event()
        self.result = None

    @_check_types.do
    def __call__(self) -> None:
        """
        Run the call, keep its result and release the waiting worker.

        An exception is logged, not raised; ``done`` is set either way.
        """

        try:
            self.result = self._func(*self._args)
        except Exception as err:  # NOQA
            _logger.traceback(
                err, 'a call the controlling worker made on the main thread failed')
        finally:
            self.done.set()


class _StartZeroTimer:
    """
    Starts the zero timer that carries a later call back to the worker.

    Called on the main thread, with a :class:`_LaterCall` or an
    :class:`_IdleStep` as the timer's target.
    """

    @_check_types.do
    def __init__(self, call: Callable[[], None]):
        """
        Store what the timer is to call.

        :param call: Called with no arguments when the timer fires.
        :type call: collections.abc.Callable[[], None]
        """

        self._call = call

    @_check_types.do
    def __call__(self) -> None:
        """
        Start the zero length single shot timer.
        """

        QtCore.QTimer.singleShot(0, self._call)


class _LaterCall:
    """
    A ``CallLater`` call.

    It is run first by the zero timer on the main thread, which puts it at the
    back of the worker's queue, and then by the worker, which runs the function
    on the main thread.
    """

    @_check_types.do
    def __init__(self, worker: 'ControllingWorker',
                 func: Callable, args: tuple[Any, ...]):

        """
        Store the call and the worker that will run it.

        :param worker: Worker whose queue the call joins.
        :type worker: :class:`ControllingWorker`

        :param func: Function to run on the main thread.
        :type func: collections.abc.Callable

        :param args: Positional arguments for ``func``.
        :type args: tuple[Any, ...]
        """

        self._worker = worker
        self._func = func
        self._args = args

    @_check_types.do
    def __call__(self) -> None:
        """
        Move the call one stage on, depending on the calling thread.

        On the worker the function is run on the main thread and waited for;
        on any other thread (the timer firing on the main thread) the call is
        queued to the worker.
        """

        if threading.get_ident() == self._worker._run_id:
            self._worker.call_on_main_and_wait(self._func, *self._args)
        else:
            # the timer fired on the main thread: join the
            # back of the worker's queue
            self._worker.enqueue(self)


class _IdleCallback:
    """
    A function to run when the worker is idle, with its arguments.

    Public attributes:

    * ``func``: The function.
    * ``args``: Its positional arguments.
    """

    @_check_types.do
    def __init__(self, func: Callable, args: tuple[Any, ...]):
        """
        Store the function and its arguments.

        :param func: Function to run on the main thread when idle.
        :type func: collections.abc.Callable

        :param args: Positional arguments for ``func``.
        :type args: tuple[Any, ...]
        """

        self.func = func
        self.args = args


class _QuietJob:
    """
    Base of the jobs that are not activity.

    Running one neither restarts the idle wait nor gives the main thread a turn
    afterwards.
    """


class _Wake(_QuietJob):
    """
    Job that wakes the worker so that it works out its timeout again.

    Queued when an idle callback is added.
    """

    @_check_types.do
    def __call__(self) -> None:
        """
        Do nothing; taking the job off the queue is the whole effect.
        """

        pass


class _IdleStep(_QuietJob):
    """
    One run of one idle callback.

    It is carried like a ``CallLater``: by the zero timer on the main
    thread and then by the worker.

    Public attributes:

    * ``callback``: The :class:`_IdleCallback` to run.
    * ``activity``: How many jobs the worker had run when the step was
                    scheduled.
    """

    @_check_types.do
    def __init__(self, worker: 'ControllingWorker',
                 callback: _IdleCallback, activity: int):

        """
        Store the callback and the activity count it was scheduled at.

        :param worker: Worker whose queue the step joins.
        :type worker: :class:`ControllingWorker`

        :param callback: Idle callback to run.
        :type callback: :class:`_IdleCallback`

        :param activity: Number of jobs the worker had run when the step was
                         scheduled.
        :type activity: int
        """

        self._worker = worker
        self.callback = callback

        # how many jobs the worker had run when this step was scheduled
        self.activity = activity

    @_check_types.do
    def __call__(self) -> None:
        """
        Move the step one stage on, depending on the calling thread.

        On the worker the step is run with
        :meth:`ControllingWorker.run_idle_step`; on any other thread
        it is queued to the worker.
        """

        if threading.get_ident() == self._worker._run_id:
            self._worker.run_idle_step(self)
        else:
            self._worker.enqueue(self)


@_check_types.do
def _nothing() -> None:
    """
    Do nothing.

    Sent to the main thread and waited for, to give it a turn between two jobs.
    """

    pass


class ControllingWorker(threading.Thread):
    """
    Thread that runs the application's events in order, off the main thread.

    It runs the queued jobs one at a time, hands the main thread a turn after
    each and runs the idle callbacks when its queue has stayed empty. The module
    docstring describes the rules; the application uses it through the module
    level functions of ``app.py``.
    """

    @_check_types.do
    def __init__(self, call_on_main: Callable[[Callable[[], object]], None]):
        """
        Set up the queue and state of the worker. The thread is not started.

        :param call_on_main: Queues a call without arguments to the main thread
                             (the emit of the signal that the application's
                             dispatcher is connected to). From the main thread
                             it runs the call at once.
        :type call_on_main: collections.abc.Callable[[collections.abc.Callable[[], object]], None]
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

        # the identifier of this thread, set when it starts running; the
        # "is this the worker?" check compares it with the caller's
        self._run_id = 0

        # set when a job has waited for the main thread:
        #   it has had its turn, so the hand-over after the job is not needed
        self._waited_in_job = False

    # ------------------------------------------------------------------
    # Called from any thread
    # ------------------------------------------------------------------

    @_check_types.do
    def enqueue(self, job: Callable[[], object]) -> None:
        """
        Put a job at the back of the queue.

        :param job: Callable taking no arguments.
        :type job: collections.abc.Callable[[], object]
        """

        self._jobs.put(job)

    @_check_types.do
    def call_on_worker(self, func: Callable, *args: tuple[Any]) -> None:
        """
        Run a function on the worker, after every job that is already queued.

        :param func: Function to run.
        :type func: collections.abc.Callable

        :param args: Positional arguments for ``func``.
        :type args: Any
        """

        self._jobs.put(_Call(func, args))

    @_check_types.do
    def call_after(self, func: Callable, *args: tuple[Any]) -> object:
        """
        Run a function on the main thread "right after I call this".

        It is sent to the main thread as a signal: no timer and no place in the
        worker's queue, so it runs ahead of anything queued for the worker.
        What happens to the caller depends on the calling thread:

        * main thread: The function runs at once, inside this call. No signal
                       is emitted, so Qt's event queue is bypassed: it runs
                       ahead of calls other threads have queued.
        * worker thread: The worker waits until the main thread has run it.
        * any other thread: The call is only queued.

        :param func: Function to run.
        :type func: collections.abc.Callable

        :param args: Positional arguments for ``func``.
        :type args: Any

        :returns: What ``func`` returned. ``None`` if it raised on the main
                  thread or for the worker (the error is logged), if the worker
                  is stopping, or if the call was only queued.
        :rtype: 
        """

        caller = threading.get_ident()

        if caller == MAIN_THREAD_ID:
            try:
                return func(*args)

            except Exception as err:  # NOQA
                _logger.traceback(err, 'a call made on the main thread failed')
                return None

        if caller == self._run_id:
            return self.call_on_main_and_wait(func, *args)

        self._call_on_main(_Call(func, args))

        return None

    @_check_types.do
    def call_later(self, func: Callable, *args: tuple[Any]) -> None:
        """
        Run a function on the main thread "when there is time": after the jobs
        that are queued by the time the timer fires.

        Three steps. ``call_after`` starts a zero timer on the main thread (the
        caller waits for that only when it is the worker, and only while the
        timer is created). When the timer fires it puts the call at the back of
        the worker's queue. The worker then runs the call on the main thread
        and waits for it. Not a blocking call for the caller, even though it
        goes through :meth:`call_after`. On the main thread ``call_after``
        runs the timer start inline, so step one emits no signal.

        :param func: Function to run.
        :type func: collections.abc.Callable

        :param args: Positional arguments for ``func``.
        :type args: Any
        """

        self.call_after(_StartZeroTimer(_LaterCall(self, func, args)))

    @_check_types.do
    def call_when_idle(self, func: Callable, *args: tuple[Any]) -> None:
        """
        Run a function on the main thread when the worker is idle.

        It runs once, unless it returns ``True``, which asks to be called
        again at the next idle step.

        :param func: Function to run.
        :type func: collections.abc.Callable

        :param args: Positional arguments for ``func``.
        :type args: Any
        """

        with self._lock:
            self._idle.append(_IdleCallback(func, args))

        self._jobs.put(_Wake())

    @_check_types.do
    def stop(self) -> None:
        """
        End the thread.

        Safe while the worker waits for a main thread that is blocked: every
        waited call is released first. Called from another thread it waits up to
        ``_STOP_TIMEOUT`` seconds for the worker to end and logs an error if
        it did not.
        """

        with self._lock:
            self._stopping.set()
            waiting = list(self._waiting)

        for call in waiting:
            call.done.set()

        self._jobs.put(None)

        if threading.get_ident() == self._run_id:
            return

        self.join(_STOP_TIMEOUT)

        if self.is_alive():
            _logger.error('The controlling worker did not stop')

    # ------------------------------------------------------------------
    # The worker thread
    # ------------------------------------------------------------------

    @_check_types.do
    def call_on_main_and_wait(self, func: Callable,
                              *args: tuple[Any]) -> object:

        """
        Run a function on the main thread and wait for it. Worker thread only.

        :param func: Function to run.
        :type func: collections.abc.Callable

        :param args: Positional arguments for ``func``.
        :type args: Any

        :returns: What ``func`` returned: ``None`` if it raised
                  (the error is logged) or the worker is stopping.
        :rtype: 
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
        """
        Run one idle callback on the main thread, then start the next step.

        Worker thread only. If a job has run since the step was scheduled
        the application is not idle, so the callback goes back to the front
        of the idle queue without being run. A callback that returns ``True``
        is queued again.

        :param step: The step that has come through the queue.
        :type step: :class:`_IdleStep`
        """

        self._idle_step_out = False

        if step.activity != self._activity:
            # a job has run since this step was scheduled: the app is not idle,
            # so wait for another quiet second
            with self._lock:
                self._idle.appendleft(step.callback)

            return

        again = self.call_on_main_and_wait(step.callback.func,
                                           *step.callback.args)

        if again is True:
            with self._lock:
                self._idle.append(step.callback)

        self._schedule_idle_step()

    @_check_types.do
    def _schedule_idle_step(self) -> None:
        """
        Send the next idle callback on its way, if the worker is free to.

        Nothing happens while a job is waiting in the queue (it runs first, and
        another quiet second is waited for) or when no idle callback is queued.
        """

        if not self._jobs.empty():
            # a job is waiting: run it first, and wait for a quiet
            # second again afterwards
            return

        with self._lock:
            if not self._idle:
                return

            callback = self._idle.popleft()

        self._idle_step_out = True
        self.call_after(
            _StartZeroTimer(_IdleStep(self, callback, self._activity)))

    @_check_types.do
    def _timeout(self) -> float | None:
        """
        Work out how long to wait for the next job.

        :returns: :data:`IDLE_SECONDS` when an idle callback is waiting to
                  be scheduled; ``None`` (wait forever) when there is none,
                  or when a step is already on its way and its arrival ends
                  the wait.
        :rtype: float | None
        """

        if self._idle_step_out:
            # the step that is on its way through the queue ends the wait
            return None

        with self._lock:
            if not self._idle:
                return None

        return IDLE_SECONDS

    @_check_types.do
    def _run_job(self, job: Callable[[], object]) -> None:
        """
        Run one job, logging anything it raises so that the worker keeps going.

        :param job: Callable taking no arguments.
        :type job: collections.abc.Callable[[], object]
        """

        try:
            job()
        except Exception as err:  # NOQA
            _logger.traceback(err, 'a controlling worker job failed')

    @_check_types.do
    def run(self) -> None:
        """
        Thread body: run the queued jobs until the worker is stopped.

        After each job that is not a :class:`_QuietJob` and did not itself
        wait for the main thread, an empty call is sent to the main thread
        and waited for, so the main thread gets its turn. A wait that times
        out schedules an idle step.
        """

        self._run_id = threading.get_ident()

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
                # the main thread's turn, before the next job
                # (a job that waited for it has already given it)
                self.call_on_main_and_wait(_nothing)
