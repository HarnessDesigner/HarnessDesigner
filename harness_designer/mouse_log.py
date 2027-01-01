# © 2025-2026 Kevin G. Schlosser

"""
The one place the mouse interaction timing log lives.

Everything that times a mouse (or wheel) interaction does it through :data:`MOUSE_LOG`, an instance of :class:`MouseLog`,
and does it by decorating the function it wants timed::

    @_mouse_log.MOUSE_LOG.timed('pick_object')
    @_check_types.do
    def _pick_object(self, mouse_pos): ...

``Config.debug.mouse_log.enabled`` is read once, when this module is imported (the Debug Settings dialog says a restart is
needed). While it is off every decorator here returns the function it was given, untouched, and :meth:`MouseLog.wrap_app`
returns the app module itself, so the code runs exactly as if nothing were decorated: no wrapper, no check, no cost on a call.

While it is on, each call is timed with ``perf_counter`` and the samples are collected. They are logged, as one summary with
the minimum, median, 95th percentile and maximum of each measurement in milliseconds, when input resumes after a pause of
half a second (so the summary of the last run is logged when the next input arrives). Names starting ``main.`` ran on the main
thread, ``worker.`` on any other thread.

Nothing here profiles with ``cProfile``: since Python 3.12 it is built on ``sys.monitoring``, which instruments every thread,
and it was a suspect in two access violations seen with the GIL off (2026-12-20).
"""

from collections.abc import Callable
from typing import Any

import functools
import threading
import time

from PySide6 import QtCore

from . import config as _config
from .thread_ident import MAIN_THREAD_ID


Config = _config.Config.debug.mouse_log

# the summary of a run of input is logged when the next input arrives after this long a pause (seconds)
_PAUSE = 0.5

# a button event (press, release, double click) that takes longer than this is logged as it happens (seconds)
_SLOW_EVENT = 0.03

# the time between two events of a kind is only measured when they are this close together (seconds)
_RECENT = 0.25

# the arrival times of the events that were never handled (a move replaced by a newer one) are dropped when there are this many
_MAX_ARRIVALS = 2000


class _TimedCall:
    """
    Stands in for a callable handed to ``CallAfter`` and times it on the main thread.

    Records how long a call posted by another thread waited for the main thread and how long it ran there.
    """

    def __init__(self, log: "MouseLog", func: Callable, name: str, posted: float | None):
        """
        :param log: The log the times go to.
        :param func: The callable.
        :param name: What to call it in the log.
        :param posted: ``time.perf_counter()`` when it was posted by a thread that is not the main one, or ``None``.
        """

        self._log = log
        self._func = func
        self._name = name
        self._posted = posted

    def __call__(self, *args):
        started = time.perf_counter()

        if self._posted is not None:
            self._log.add(f'main.call.{self._name}.queue_wait', started - self._posted)

        try:
            return self._func(*args)

        finally:
            self._log.add(f'main.call.{self._name}.run', time.perf_counter() - started)


class _TimedApp:
    """
    The ``app`` module with a timed ``CallAfter``; anything else is passed on to the module.
    """

    def __init__(self, log: "MouseLog", app):
        self._log = log
        self._app = app

    def __getattr__(self, name: str):
        return getattr(self._app, name)

    def CallAfter(self, func: Callable, *args) -> object:  # NOQA
        """
        Time and make the call ``app.CallAfter`` makes.

        A call made from another thread is timed for the whole of it, which includes the wait for the main thread.

        :param func: The callable.
        :param args: Its arguments.
        :returns: What ``app.CallAfter`` returns.
        """

        name = getattr(func, '__qualname__', None) or type(func).__name__
        where = self._log.where()
        began = time.perf_counter()

        if where == 'worker':
            wrapped = _TimedCall(self._log, func, name, began)
        else:
            wrapped = _TimedCall(self._log, func, name, None)

        result = self._app.CallAfter(wrapped, *args)

        if where == 'worker':
            self._log.add(f'worker.call.{name}.total', time.perf_counter() - began)

        return result


class MouseLog:
    """
    Collects the timing of mouse interactions and logs it. See the module docstring.

    * enabled: Whether the log is on. Fixed when the instance is made; every decorator returns its function unchanged if not.
    """

    def __init__(self):
        """
        Read the setting. Nothing else is done while the log is off.
        """

        self.enabled: bool = bool(Config.enabled)

        self._lock = threading.Lock()
        self._samples: dict[str, list[float]] = {}
        self._gaps: dict[str, float] = {}

        # when each event that is on its way to the worker reached the main thread, by id of its record
        self._arrivals: dict[int, float] = {}

        self._last_input = 0.0
        self._dropped = 0

    # ------------------------------------------------------------------
    # collecting
    # ------------------------------------------------------------------

    @staticmethod
    def where() -> str:
        """
        Name the calling thread.

        :returns: ``main`` or ``worker``.
        :rtype: str
        """

        if threading.get_ident() == MAIN_THREAD_ID:
            return 'main'

        return 'worker'

    def add(self, name: str, seconds: float) -> None:
        """
        Record one measurement.

        :param name: What was measured.
        :type name: str

        :param seconds: How long it took.
        :type seconds: float
        """

        with self._lock:
            self._samples.setdefault(name, []).append(seconds)

    def gap(self, name: str, now: float) -> None:
        """
        Record the time since the previous call with the same *name*, when there was one a moment ago.

        :param name: What is measured; the previous time is kept under it.
        :type name: str

        :param now: ``time.perf_counter()`` at the call.
        :type now: float
        """

        with self._lock:
            last = self._gaps.get(name)
            self._gaps[name] = now

            if last is not None and now - last < _RECENT:
                self._samples.setdefault(name, []).append(now - last)

    def _report(self) -> str:
        """
        Make the summary and start a new set of samples.

        :returns: One line for each measurement, or an empty string.
        :rtype: str
        """

        with self._lock:
            samples = self._samples
            dropped = self._dropped

            self._samples = {}
            self._gaps = {}
            self._arrivals = {}
            self._dropped = 0

        lines = []

        if dropped:
            lines.append(f'wheel events replaced by a newer one before the worker took them: {dropped}')

        for name in sorted(samples):
            values = sorted(samples[name])
            count = len(values)
            p95 = values[min(count - 1, int(count * 0.95))]

            lines.append(
                f'{name}: n={count} min={values[0] * 1000:.1f} med={values[count // 2] * 1000:.1f} '
                f'p95={p95 * 1000:.1f} max={values[-1] * 1000:.1f} ms')

        return '\n'.join(lines)

    def _input_arrived(self, now: float, is_wheel: bool) -> None:
        """
        Note an event reaching the main thread and log the summary of the run before it if it comes after a pause.

        :param now: ``time.perf_counter()`` when it arrived.
        :type now: float

        :param is_wheel: Whether it is a wheel event.
        :type is_wheel: bool
        """

        paused = now - self._last_input > _PAUSE
        self._last_input = now

        if is_wheel:
            self.gap('main.queue.wheel.arrival_interval', now)

        if not paused:
            return

        report = self._report()

        if report:
            from . import logger as _logger

            _logger.info('MOUSE TIMING\n' + report)

    @staticmethod
    def _kind(record: Any) -> str:
        """
        Sort an event record into ``wheel``, ``move`` or ``button``.

        :param record: A mouse or wheel event record (``harness_designer.event_records``).
        :returns: The kind.
        :rtype: str
        """

        if hasattr(record, 'angle_delta_y'):
            return 'wheel'

        if record.type == QtCore.QEvent.Type.MouseMove:
            return 'move'

        return 'button'

    @staticmethod
    def _event_name(record: Any, kind: str) -> str:
        """
        Name an event for the log, such as ``MouseButtonRelease.LeftButton``.

        :param record: A mouse or wheel event record.
        :param kind: What :meth:`_kind` made of it.
        :returns: The name.
        :rtype: str
        """

        name = getattr(record.type, 'name', str(record.type))

        if kind != 'button':
            return name

        return f'{name}.{getattr(record.button, "name", record.button)}'

    # ------------------------------------------------------------------
    # decorators
    # ------------------------------------------------------------------

    def timed(self, name: str) -> Callable:
        """
        Decorator: time every call of a function or method, under ``main.<name>`` or ``worker.<name>`` by the thread it ran on.

        :param name: What to call the measurement.
        :type name: str

        :returns: The decorator.
        :rtype: collections.abc.Callable
        """

        if not self.enabled:
            return self._unchanged

        def decorator(func: Callable) -> Callable:
            @functools.wraps(func)
            def wrapper(*args, **kwargs):
                began = time.perf_counter()

                try:
                    return func(*args, **kwargs)

                finally:
                    self.add(f'{self.where()}.{name}', time.perf_counter() - began)

            return wrapper

        return decorator

    def widget_event(self, *types: QtCore.QEvent.Type) -> Callable:
        """
        Decorator for a widget's ``event(self, evt)``: time the events of the given types, under ``<thread>.event.<type>``.

        :param types: The Qt event types to time; the others pass through untimed.
        :returns: The decorator.
        :rtype: collections.abc.Callable
        """

        if not self.enabled:
            return self._unchanged

        wanted = frozenset(types)

        def decorator(func: Callable) -> Callable:
            @functools.wraps(func)
            def wrapper(widget, evt):
                kind = evt.type()

                if kind not in wanted:
                    return func(widget, evt)

                began = time.perf_counter()

                try:
                    return func(widget, evt)

                finally:
                    self.add(f'{self.where()}.event.{kind.name}', time.perf_counter() - began)

            return wrapper

        return decorator

    def emit_event(self, func: Callable) -> Callable:
        """
        Decorator for ``MouseHandlerBase._emit_event(self, event)``: time the listeners of each kind of canvas event.

        :param func: The method.
        :returns: The method, or the timed one.
        :rtype: collections.abc.Callable
        """

        if not self.enabled:
            return func

        @functools.wraps(func)
        def wrapper(handler, event):
            began = time.perf_counter()

            try:
                return func(handler, event)

            finally:
                self.add(f'{self.where()}.emit_event.{event.GetType()}', time.perf_counter() - began)

        return wrapper

    def stamp_arrival(self, func: Callable) -> Callable:
        """
        Decorator for the functions that make an event record from a Qt event: note when each record was made.

        The record is a named tuple, so the time is kept here, by the record's id, until :meth:`input_event` takes it.

        :param func: The function.
        :returns: The function, or one that notes the time.
        :rtype: collections.abc.Callable
        """

        if not self.enabled:
            return func

        @functools.wraps(func)
        def wrapper(event):
            record = func(event)
            arrivals = self._arrivals

            if len(arrivals) > _MAX_ARRIVALS:
                arrivals.clear()

            arrivals[id(record)] = time.perf_counter()
            return record

        return wrapper

    def input_arrival(self, func: Callable) -> Callable:
        """
        Decorator for ``MouseHandlerBase.queue_event(self, event)``: note the arrival and log the summary after a pause.

        :param func: The method.
        :returns: The method, or the timed one.
        :rtype: collections.abc.Callable
        """

        if not self.enabled:
            return func

        @functools.wraps(func)
        def wrapper(handler, event):
            self._input_arrived(time.perf_counter(), event.type() == QtCore.QEvent.Type.Wheel)
            return func(handler, event)

        return wrapper

    def input_event(self, func: Callable) -> Callable:
        """
        Decorator for ``MouseHandlerBase._apply(self, record)``: time the handling of one event.

        Records how long the event waited for the worker, the time between events starting on it, and the whole handling of
        it by event name. A button event that takes longer than 30 ms is logged as it happens.

        :param func: The method.
        :returns: The method, or the timed one.
        :rtype: collections.abc.Callable
        """

        if not self.enabled:
            return func

        @functools.wraps(func)
        def wrapper(handler, record):
            start = time.perf_counter()
            arrived = self._arrivals.pop(id(record), None)
            where = self.where()
            kind = self._kind(record)

            if arrived is not None and where == 'worker':
                self.add(f'worker.queue.{kind}.wait', start - arrived)
                self.gap(f'worker.queue.{kind}.start_interval', start)

            try:
                return func(handler, record)

            finally:
                handled = time.perf_counter() - start
                name = self._event_name(record, kind)
                self.add(f'{where}.event.{name}', handled)

                if kind == 'button' and handled > _SLOW_EVENT:
                    waited = 0.0

                    if arrived is not None:
                        waited = start - arrived

                    from . import logger as _logger

                    _logger.info(f'SLOW EVENT {name} took {handled * 1000:.1f} ms (waited {waited * 1000:.1f} ms in the queue)')

        return wrapper

    def wheel_arrive(self, func: Callable) -> Callable:
        """
        Decorator for ``MouseHandlerBase._queue_wheel``: count the wheel events thrown away by a newer one.

        :param func: The method.
        :returns: The method, or the counting one.
        :rtype: collections.abc.Callable
        """

        if not self.enabled:
            return func

        @functools.wraps(func)
        def wrapper(*args):
            queued = func(*args)

            if not queued:
                with self._lock:
                    self._dropped += 1

            return queued

        return wrapper

    def wrap_app(self, app):
        """
        Give back the ``app`` module with every ``CallAfter`` timed, or the module itself while the log is off.

        :param app: The ``harness_designer.app`` module.
        :returns: ``app``, or an object that behaves like it with a timed ``CallAfter``.
        """

        if not self.enabled:
            return app

        return _TimedApp(self, app)

    @staticmethod
    def _unchanged(func: Callable) -> Callable:
        """
        The decorator of a log that is off: the function as it is.

        :param func: The function.
        :returns: The same function.
        :rtype: collections.abc.Callable
        """

        return func


MOUSE_LOG = MouseLog()
