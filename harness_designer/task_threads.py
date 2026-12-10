# (c) 2025-2026 Kevin G. Schlosser

"""Looping threads with queues that do work away from the main thread.

* **Task threads** (:func:`submit`) are made when they are needed. Work is queued onto a thread that has nothing long running
  or long waiting; if there is none, a new thread is started. A thread with nothing to do sleeps, and exits once it has slept
  for :data:`IDLE_EXIT_SECONDS`.
* **The database writer** (:func:`write`) is one more thread of its own: it is there from :func:`start` to :func:`stop`, it only
  does database writes, in the order they were given, and :func:`stop` waits for every one of them.

A task that has to touch a widget uses :func:`run_on_main`, which waits for the main thread. The main thread waits for a task
with :meth:`Task.wait`, which keeps its event loop running (without the user's input, unless asked) so it can serve those
calls.

A task given ``gl=True`` runs with a GL context of its thread's own that shares the canvases' buffers, textures and shaders.
No task thread ever makes a canvas's context current: ``with canvas.context:`` does nothing on them.
"""

import collections
import itertools
import os
import threading
from collections.abc import Callable
from typing import Any

from PySide6 import QtCore
from PySide6 import QtGui

from . import logger as _logger
from . import check_types as _check_types


# a task thread with nothing to do for this long exits
IDLE_EXIT_SECONDS = 120.0

# a task expected to take this long or longer is long running: nothing else is queued behind it
LONG_SECONDS = 0.5

# the main thread, the controlling worker, three render threads and the database writer are spoken for
MAX_THREADS = max(2, (os.cpu_count() or 8) - 6)

# how long stop() waits for a task thread to finish what it is doing
_STOP_TIMEOUT_MS = 5000


class _Main(QtCore.QObject):
    """Runs calls on the main thread."""

    _call = QtCore.Signal(object)

    @_check_types.do
    def __init__(self):
        super().__init__()
        self.moveToThread(QtCore.QCoreApplication.instance().thread())
        self._call.connect(self._run, QtCore.Qt.ConnectionType.QueuedConnection)

    @_check_types.do
    def post(self, func: Callable) -> None:
        self._call.emit(func)

    @QtCore.Slot(object)
    def _run(self, func: object) -> None:
        func()


_main_lock = threading.Lock()
_main: _Main | None = None


@_check_types.do
def _on_main() -> _Main:
    global _main

    with _main_lock:
        if _main is None:
            _main = _Main()

        return _main


class _MainCall:
    """One call a task thread is waiting for."""

    @_check_types.do
    def __init__(self, func: Callable, args: tuple):
        self.func = func
        self.args = args
        self.result = None
        self.done = threading.Event()

    def __call__(self) -> None:
        try:
            if not self.done.is_set():
                self.result = self.func(*self.args)
        except Exception as err:  # NOQA
            _logger.traceback(err, 'a call a task made on the main thread failed')
        finally:
            self.done.set()


class Task:
    """One piece of work. ``result`` and ``error`` are set once it is done."""

    @_check_types.do
    def __init__(self, func: Callable, args: tuple, estimate: float, gl: bool, lane: str):
        self.func = func
        self.args = args
        self.is_long = estimate >= LONG_SECONDS
        self.gl = gl
        self.lane = lane
        self.name = getattr(func, '__qualname__', type(func).__name__)

        self.result = None
        self.error: Exception | None = None

        self._lock = threading.Lock()
        self._done = threading.Event()
        self._loops: list = []

    @property
    def done(self) -> bool:
        return self._done.is_set()

    @_check_types.do
    def wait(self, user_input: bool = False) -> None:
        """Wait until the task is done. On the main thread its events keep running; the user's input only with *user_input*,
        which is for a caller that has locked whatever that input could break."""
        if threading.current_thread() is not threading.main_thread():
            self._done.wait()
            return

        loop = QtCore.QEventLoop()

        with self._lock:
            if self._done.is_set():
                return

            self._loops.append(loop)

        if user_input:
            loop.exec()
        else:
            loop.exec(QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

    @_check_types.do
    def _run(self) -> None:
        try:
            self.result = self.func(*self.args)
        except Exception as err:  # NOQA
            self.error = err
            _logger.traceback(err, f'task failed: {self.name}')

    @_check_types.do
    def _finish(self) -> None:
        with self._lock:
            self._done.set()
            loops, self._loops = self._loops, []

        for loop in loops:
            _on_main().post(loop.quit)


class TaskThread(QtCore.QThread):
    """A thread that works through its own queue. ``idle_seconds`` of ``None`` means it never exits on its own."""

    @_check_types.do
    def __init__(self, pool: "TaskPool", name: str, idle_seconds: float | None):
        super().__init__()

        self.pool = pool
        self.thread_name = name
        self.idle_seconds = idle_seconds

        # guarded by pool.lock
        self.tasks: collections.deque[Task] = collections.deque()
        self.current: Task | None = None
        self.condition = threading.Condition(pool.lock)

        self._surface: QtGui.QOffscreenSurface | None = None
        self._gl_context: QtGui.QOpenGLContext | None = None

    @property
    def backlog(self) -> int:
        return len(self.tasks) + int(self.current is not None)

    @property
    def has_long_work(self) -> bool:
        if self.current is not None and self.current.is_long:
            return True

        return any(task.is_long for task in self.tasks)

    @_check_types.do
    def _make_gl_context(self) -> None:
        """Main thread. A context made there and moved here really shares the canvases' objects."""
        share = QtGui.QOpenGLContext.globalShareContext()

        if share is None:
            raise RuntimeError('there is no shared GL context (AA_ShareOpenGLContexts)')

        surface = QtGui.QOffscreenSurface()
        surface.setFormat(share.format())
        surface.create()

        context = QtGui.QOpenGLContext()
        context.setFormat(share.format())
        context.setShareContext(share)

        if not context.create() or context.shareContext() is None:
            raise RuntimeError('could not make a GL context that shares with the canvases')

        context.moveToThread(self)

        self._surface = surface
        self._gl_context = context

    @_check_types.do
    def _next(self) -> Task | None:
        """The next task, sleeping until there is one; ``None`` when the thread is to end."""
        with self.pool.lock:
            self.current = None

            while not self.tasks:
                if self.pool.stopping:
                    return None

                if not self.condition.wait(self.idle_seconds) and not self.tasks:
                    self.pool._retire(self)  # NOQA
                    return None

            self.current = self.tasks.popleft()
            return self.current

    def run(self) -> None:
        # imported here: app.py imports this module long before OpenGL and the GL package should be loaded
        from OpenGL import GL
        from .gl import context as _context

        threading.current_thread().name = self.thread_name
        _context.CONTEXTS.use_own_context()
        current = False

        try:
            while True:
                task = self._next()

                if task is None:
                    break

                if task.gl and not current:
                    if self._gl_context is None:
                        # one thread at a time: asked for all at once, the main thread makes them back to back and stalls
                        with self.pool.context_lock:
                            run_on_main(self._make_gl_context)

                    current = self._gl_context is not None and self._gl_context.makeCurrent(self._surface)

                if task.gl and not current:
                    task.error = RuntimeError('no GL context for this task')
                    _logger.error(f'task not run, no GL context: {task.name}')
                else:
                    task._run()  # NOQA

                    if task.gl:
                        # on the GPU before another context uses it
                        GL.glFinish()

                self.pool._task_over(task)  # NOQA
                task._finish()  # NOQA
        except Exception as err:  # NOQA
            _logger.traceback(err, f'{self.thread_name} stopped')
        finally:
            if self._gl_context is not None:
                self._gl_context.doneCurrent()
                self._gl_context.moveToThread(QtCore.QCoreApplication.instance().thread())


class TaskPool:
    """The task threads and the database writer. The application uses the one the module-level functions work on."""

    @_check_types.do
    def __init__(self, idle_seconds: float = IDLE_EXIT_SECONDS, max_threads: int = MAX_THREADS):
        self.lock = threading.Lock()
        # held by the one thread that is asking the main thread for its GL context
        self.context_lock = threading.Lock()
        self.stopping = False

        self._idle_seconds = idle_seconds
        self._max_threads = max_threads
        self._numbers = itertools.count(1)

        # guarded by lock
        self._threads: list[TaskThread] = []
        # exited on their own: kept until Qt has finished with them
        self._retired: list[TaskThread] = []
        # lane -> [the thread its tasks are on, how many of them are not done]
        self._lanes: dict[str, list] = {}
        self._writer: TaskThread | None = None
        self._waiting: set[_MainCall] = set()

    @property
    def threads(self) -> list[TaskThread]:
        """The task threads there are now (not the writer)."""
        with self.lock:
            return list(self._threads)

    @property
    def writer(self) -> TaskThread | None:
        return self._writer

    @_check_types.do
    def start(self) -> None:
        """Main thread, once, after the application object exists: starts the database writer."""
        _on_main()

        with self.lock:
            if self._writer is not None:
                return

            self._writer = TaskThread(self, 'database writer', None)

        self._writer.start()

    @_check_types.do
    def submit(self, func: Callable, *args: Any, estimate: float = 0.0, gl: bool = False, lane: str = '') -> Task:
        """Queue ``func(*args)``.

        :param estimate: How many seconds it is expected to take (``0.0`` for a quick one).
        :param gl: It uploads to or draws with GL.
        :param lane: Tasks naming the same lane run one at a time, in the order they were queued.
        """
        _on_main()
        task = Task(func, args, estimate, gl, lane)
        on_main = threading.current_thread() is threading.main_thread()

        with self.lock:
            if self.stopping:
                raise RuntimeError('the task threads have been stopped')

            if on_main:
                self._retired = [thread for thread in self._retired if not thread.isFinished()]

            thread = self._choose(task)
            thread.tasks.append(task)
            thread.condition.notify()

        return task

    @_check_types.do
    def write(self, func: Callable, *args: Any) -> Task:
        """Queue ``func(*args)`` on the database writer."""
        task = Task(func, args, 0.0, False, '')

        with self.lock:
            if self._writer is None or self.stopping:
                raise RuntimeError('the database writer is not running')

            self._writer.tasks.append(task)
            self._writer.condition.notify()

        return task

    @_check_types.do
    def _choose(self, task: Task) -> TaskThread:
        """The thread *task* goes to. Called with the lock held."""
        if task.lane:
            held = self._lanes.get(task.lane)

            if held is not None:
                held[1] += 1
                return held[0]

        # never the thread that is asking: it may be about to wait for the answer
        here = QtCore.QThread.currentThread()
        others = [thread for thread in self._threads if thread != here]
        free = [thread for thread in others if not thread.has_long_work]

        # an idle thread first, whatever kind the task is
        idle = [thread for thread in free if thread.backlog == 0]

        if idle:
            chosen = idle[0]
        elif free and (not task.is_long or len(self._threads) >= self._max_threads):
            chosen = min(free, key=_backlog)
        elif len(self._threads) < self._max_threads or not others:
            chosen = TaskThread(self, f'task {next(self._numbers)}', self._idle_seconds)
            self._threads.append(chosen)
            chosen.start()
        else:
            chosen = min(others, key=_backlog)

        if task.lane:
            self._lanes[task.lane] = [chosen, 1]

        return chosen

    @_check_types.do
    def _task_over(self, task: Task) -> None:
        if not task.lane:
            return

        with self.lock:
            held = self._lanes.get(task.lane)

            if held is None:
                return

            held[1] -= 1

            if held[1] <= 0:
                del self._lanes[task.lane]

    @_check_types.do
    def _retire(self, thread: TaskThread) -> None:
        """An idle thread is ending. Called with the lock held, by that thread."""
        if thread in self._threads:
            self._threads.remove(thread)
            self._retired.append(thread)

    @_check_types.do
    def run_on_main(self, func: Callable, *args: Any) -> object:
        if threading.current_thread() is threading.main_thread():
            return func(*args)

        call = _MainCall(func, args)

        with self.lock:
            if self.stopping:
                return None

            self._waiting.add(call)

        try:
            _on_main().post(call)
            call.done.wait()
        finally:
            with self.lock:
                self._waiting.discard(call)

        return call.result

    @_check_types.do
    def stop(self) -> None:
        """Drop the task threads' queued work, finish every queued write, and end the threads."""
        dropped = []

        with self.lock:
            self.stopping = True

            for thread in self._threads:
                dropped.extend(thread.tasks)
                thread.tasks.clear()

            threads = list(self._threads) + list(self._retired)
            writer = self._writer
            waiting = list(self._waiting)

            for thread in threads:
                thread.condition.notify()

            if writer is not None:
                writer.condition.notify()

        # a task waiting for the main thread is let go: it may be this thread that is stopping them
        for call in waiting:
            call.done.set()

        for task in dropped:
            task.error = RuntimeError('dropped: the task threads were stopped')
            task._finish()  # NOQA

        for thread in threads:
            if not thread.wait(_STOP_TIMEOUT_MS):
                _logger.error(f'{thread.thread_name} did not stop')

        if writer is not None:
            # no time limit: a write that was queued is not thrown away
            writer.wait()


@_check_types.do
def _backlog(thread: TaskThread) -> int:
    return thread.backlog


POOL = TaskPool()


@_check_types.do
def start() -> None:
    """Start the database writer. Main thread, once the application object exists."""
    POOL.start()


@_check_types.do
def submit(func: Callable, *args: Any, estimate: float = 0.0, gl: bool = False, lane: str = '') -> Task:
    """Queue ``func(*args)`` on a task thread, see :meth:`TaskPool.submit`."""
    return POOL.submit(func, *args, estimate=estimate, gl=gl, lane=lane)


@_check_types.do
def writer_running() -> bool:
    """Whether :func:`write` has a thread to queue on."""
    return POOL.writer is not None and not POOL.stopping


@_check_types.do
def write(func: Callable, *args: Any) -> Task:
    """Queue ``func(*args)`` on the database writer."""
    return POOL.write(func, *args)


@_check_types.do
def run_on_main(func: Callable, *args: Any) -> object:
    """Run ``func(*args)`` on the main thread and wait for it. On the main thread it is a plain call."""
    return POOL.run_on_main(func, *args)


@_check_types.do
def stop() -> None:
    """Finish the queued writes and end the threads. Safe to call more than once."""
    POOL.stop()
