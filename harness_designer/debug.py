# © 2025-2026 Kevin G. Schlosser

"""
Debug logging helpers and decorators for :mod:`harness_designer`.

Timing workflow:

1. Set ``Config.debug.functions.log_duration`` and restart, so :func:`logfunc`
   decorates the functions. Leave ``log_args`` off for timing runs: formatting
   arguments is work the timer would otherwise measure.
2. Call :func:`begin_capture`.
3. Run the drag, rotate, load, or flush.
4. Call :func:`end_capture`. It prints a depth-indented call tree and a
   per-function summary, and returns the same text.

Nothing is printed while a capture runs, so logging never lands inside a timed
region. Each call records its inclusive time (the whole call) and its self time
(inclusive minus the time of its decorated children). The summary is sorted by
self time, which is where time is actually spent. A recursive function's
inclusive time counts once per level, so use the self columns for totals.
"""

from typing import TYPE_CHECKING, Any, ParamSpec, TypeVar, cast
from collections.abc import Callable

import threading
import time
import sys
import functools
import inspect

from . import config as _config
from . import check_types as _check_types


if TYPE_CHECKING:
    from . import logger as _logger


Config = _config.Config.debug.functions


class DebugPrinter:
    """
    Callable that routes debug output to stdout or the application logger.

    It starts out printing to stdout and moves to the logger once
    :meth:`set_logger` is called, which it also does by itself as soon as it
    finds that the main frame exists.
    """

    @_check_types.do
    def __init__(self):
        """
        Start with the fallback printer that writes to stdout.
        """

        @_check_types.do
        def log_printer(*args: tuple[Any]) -> None:
            """
            Print debug output until a logger becomes available.

            If the main frame exists by now, its logger is adopted for later
            calls; this call is still printed.

            :param args: Values to print.
            :type args: Any
            """

            from .ui import mainframe

            if mainframe._mainframe is not None:  # NOQA
                self.set_logger(mainframe._mainframe.logger)  # NOQA

            print(*args)

        self._logger = log_printer
        self._flush = sys.stdout.flush

    @_check_types.do
    def set_logger(self, logger: "_logger.Log") -> None:
        """
        Send future debug output to the application logger.

        :param logger: Logger providing ``debug`` and ``log_handler``.
        :type logger: :class:`~harness_designer.logger.Log`
        """

        self._logger = logger.debug
        self._flush = logger.log_handler.flush

    @_check_types.do
    def __call__(self, *args: tuple[Any], end_stack: bool = False) -> None:
        """
        Emit debug output to the current sink.

        :param args: Message parts forwarded to the sink.
        :type args: Any

        :param end_stack: Flush after writing, when this ends a
                          stack trace block.
        :type end_stack: bool
        """

        self._logger(*args)

        if end_stack:
            self._flush()


_print_func = DebugPrinter()


class _Record:
    """
    One decorated call recorded during a capture.

    Public attributes:

    * ``qualname``: Qualified name of the function.
    * ``depth``: Number of decorated calls open around this one.
    * ``label``: Text shown in the call tree.
    * ``duration``: Inclusive time in nanoseconds.
    * ``self_time``: Duration less the time of decorated children, in
                     nanoseconds.
    """

    __slots__ = ('qualname', 'depth', 'label', 'duration', 'self_time')

    def __init__(self, qualname: str, depth: int, label: str):
        """
        Create the record with both times at zero.

        :param qualname: Qualified name of the function.
        :type qualname: str

        :param depth: Number of decorated calls open around this one.
        :type depth: int

        :param label: Text shown in the call tree.
        :type label: str
        """

        self.qualname = qualname
        self.depth = depth
        self.label = label
        self.duration: int = 0
        self.self_time: int = 0


class _ThreadState(threading.local):
    """
    Per-thread stack of child time accumulators, one entry per open call.
    """

    def __init__(self):
        """
        Start the thread with an empty stack.
        """

        self.stack: list[int] = []


_state = _ThreadState()

# None when no capture is running. A list of _Record while one is.
_records: list[_Record] | None = None


def _format_label(qualname: str, args: tuple[Any],
                  kwargs: dict[str, Any]) -> str:

    """
    Return the label of a call, with its arguments if ``log_args`` is on.

    :param qualname: Qualified name of the function.
    :type qualname: str

    :param args: Positional arguments of the call.
    :type args: tuple[Any]

    :param kwargs: Keyword arguments of the call.
    :type kwargs: dict[str, Any]

    :returns: ``qualname`` alone, or ``qualname(arg, ..., key=value, ...)``.
    :rtype: str
    """

    if not Config.log_args:
        return qualname

    parts = [repr(arg) for arg in args]
    parts.extend(f'{key}={value!r}' for key, value in kwargs.items())

    return f'{qualname}({", ".join(parts)})'


_P = ParamSpec('_P')
_R = TypeVar('_R')


# Typed with a ParamSpec so type checkers keep the real signature of every
# function it decorates (a bare `-> Callable` hides it). The body is in
# _logfunc, deliberately unannotated, so it is not held to those types.
@_check_types.do
def logfunc(func: Callable[_P, _R]) -> Callable[_P, _R]:
    """
    Decorate a callable so that it is timed while a capture is running.

    This is only a typed trampoline to :func:`_logfunc`, so that type checkers
    keep the real signature of every decorated function.

    :param func: Callable to wrap.
    :type func: collections.abc.Callable

    :returns: The original callable, or a timing wrapper around it.
    :rtype: collections.abc.Callable
    """

    return cast(Callable[_P, _R], _logfunc(func))


def _logfunc(func):
    """
    Build the timing wrapper for :func:`logfunc`; deliberately unannotated.

    When neither ``log_args`` nor ``log_duration`` is set in the configuration
    the function is returned undecorated.

    :param func: Callable to wrap.
    :type func: collections.abc.Callable

    :returns: ``func`` itself, or a timing wrapper around it.
    :rtype: collections.abc.Callable
    """

    if True not in (Config.log_args, Config.log_duration):
        return func

    # Cython staticmethods behave differently when a second decorator is also
    # on the function and it is called through an instance: the instance is
    # passed as an extra leading argument. Detect that case so the wrapper drops
    # it. Cython functions and methods also differ from Python's, so the check
    # has to cope with both; "func_name" is only present on the Cython function
    # objects.
    is_static_method = False

    try:
        func.__call__.__self__.func_name  # NOQA
    except AttributeError:
        if not inspect.isfunction(func):  # function
            is_static_method = True

    @functools.wraps(func)
    def _wrapper(*args, **kwargs):
        """
        Call ``func``, recording its timing when a capture is running.

        For a static method called through an instance the extra leading
        instance argument is dropped (see the comments in :func:`_logfunc`).
        A call that raises is still timed.

        :param args: Positional arguments for ``func``.
        :type args: Any

        :param kwargs: Keyword arguments for ``func``.
        :type kwargs: Any

        :returns: Whatever ``func`` returned.
        :rtype: object
        """

        if is_static_method:
            # a tuple, not a list: _format_label's `tuple` hint is an
            # exact-type check in the compiled build
            positional_args = tuple(args[1:])
        else:
            positional_args = args

        if _records is None:
            return func(*positional_args, **kwargs)

        record = _Record(
            func.__qualname__, len(_state.stack),
            _format_label(func.__qualname__, positional_args, kwargs))

        _records.append(record)
        _state.stack.append(0)

        start = time.perf_counter_ns()
        try:
            return func(*positional_args, **kwargs)

        finally:
            # Runs on an exception too, so the stack depth always stays right.
            duration = time.perf_counter_ns() - start
            child_time = _state.stack.pop()
            record.duration = duration
            record.self_time = duration - child_time

            if _state.stack:
                _state.stack[-1] += duration

    return _wrapper


@_check_types.do
def begin_capture() -> None:
    """
    Start recording timings for every decorated call.

    Starting a new capture discards the records of one that never ended.
    """

    global _records
    _records = []


@_check_types.do
def end_capture(print_report: bool = True) -> str:
    """
    Stop recording and report what was captured.

    :param print_report: Print the report through the debug printer.
    :type print_report: bool

    :returns: The call tree followed by the per-function summary.
    :rtype: str
    """

    global _records

    records: list[_Record] = []
    if _records is not None:
        records = _records

    _records = None

    text = f'{_format_tree(records)}\n\n{_format_summary(records)}'

    if print_report:
        _print_func(text)

    return text


def _format_tree(records: list[_Record]) -> str:
    """
    Format one line per call, indented by depth, in the order calls started.

    :param records: Calls recorded during the capture.
    :type records: list[_Record]

    :returns: The call tree as text, with a header line.
    :rtype: str
    """

    lines = ['CALL TREE   inclusive ms    self ms   call']

    for record in records:
        indent = '  ' * record.depth
        lines.append(f'{record.duration / 1e6:17.3f}'
                     f'{record.self_time / 1e6:12.3f}   '
                     f'{indent}{record.label}')

    return '\n'.join(lines)


def _format_summary(records: list[_Record]) -> str:
    """
    Format per-function totals, sorted by self time.

    :param records: Calls recorded during the capture.
    :type records: list[_Record]

    :returns: A table of call count, self time, inclusive time, mean self
              time and longest inclusive time per function.
    :rtype: str
    """

    # qualname -> [calls, inclusive ns, self ns, longest inclusive ns]
    totals: dict[str, list[int]] = {}

    for record in records:
        entry = totals.get(record.qualname)
        if entry is None:
            entry = [0, 0, 0, 0]
            totals[record.qualname] = entry

        entry[0] += 1
        entry[1] += record.duration
        entry[2] += record.self_time

        if record.duration > entry[3]:
            entry[3] = record.duration

    rows = sorted(totals.items(), key=lambda item: item[1][2], reverse=True)

    lines = ['SUMMARY     calls    self ms    incl ms   '
             'mean self ms   max incl ms   function']

    for qualname, (calls, inclusive, self_time, longest) in rows:
        lines.append(f'{calls:12d}{self_time / 1e6:11.3f}'
                     f'{inclusive / 1e6:11.3f}{self_time / 1e6 / calls:15.4f}'
                     f'{longest / 1e6:14.3f}   {qualname}')

    return '\n'.join(lines)
