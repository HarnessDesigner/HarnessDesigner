# © 2025-2026 Kevin G. Schlosser

"""Let code running on a worker thread ask the GUI thread to do something
and wait for the answer.

The reason this exists: a tool Claude calls runs on the worker thread (the
GUI thread must never wait on the network), but a tool that needs to ask the
user a question -- "which wire goes in the centre?" -- has to show a dialog,
and dialogs belong to the GUI thread. The tool handler calls
:func:`call_in_gui` with a function that shows the dialog and returns the
answer; the worker thread waits, the GUI thread stays live.
"""

from collections.abc import Callable
from typing import Any

import threading

from PySide6 import QtCore

from .. import cancel as _cancel
from .. import errors as _errors
from ..... import check_types as _check_types
from .....thread_ident import MAIN_THREAD_ID

# How often a waiting worker looks at its cancel token.
_POLL_SECONDS = 0.05


class _Call:
    """
    One function waiting to run on the GUI thread, and its outcome.

    * function: The function to run.
    * done: Set once it has finished.
    * result: What it returned.
    * error: What it raised, or ``None``.
    """

    @_check_types.do
    def __init__(self, function: Callable[[], Any]):
        """
        Wrap a function to be run.

        :param function: Called with no arguments.
        :type function: Callable[[], Any]
        """

        self.function = function
        self.done = threading.Event()
        self.result: Any = None
        self.error: BaseException | None = None

    @_check_types.do
    def execute(self) -> None:
        """
        Run the function and record its result or exception.

        ``done`` is set in every case.
        """

        try:
            self.result = self.function()
        except BaseException as error:  # NOQA -- handed back to the waiting thread, which re-raises it
            self.error = error
        finally:
            self.done.set()


class _Invoker(QtCore.QObject):
    """
    Object that lives on the GUI thread and runs the calls sent to it.

    Signals sent to it from other threads are queued and run there.

    * requested: Signal carrying the :class:`_Call` to run.
    """

    requested = QtCore.Signal(object)

    @_check_types.do
    def __init__(self):
        """
        Connect the request signal; create this on the GUI thread.
        """

        super().__init__()
        self.requested.connect(self._execute)

    @QtCore.Slot(object)
    @_check_types.do
    def _execute(self, call: _Call) -> None:
        """
        Run one requested call on the GUI thread.

        :param call: The call to run.
        :type call: :class:`_Call`
        """

        call.execute()


_invoker: _Invoker | None = None


@_check_types.do
def install() -> None:
    """
    Prepare :func:`call_in_gui`.

    This must run once on the GUI thread; a
    :class:`~harness_designer.plugins.plugins.claude_ai.qt.job.ClaudeJob` does
    it when created.

    :raises RuntimeError: If there is no application, or this is not the GUI
                          thread.
    """

    global _invoker

    application = QtCore.QCoreApplication.instance()
    if application is None:
        raise RuntimeError('there is no QApplication')

    if threading.get_ident() != MAIN_THREAD_ID:
        raise RuntimeError('install() must be called on the GUI thread')

    if _invoker is None:
        _invoker = _Invoker()


@_check_types.do
def call_in_gui(function: Callable[[], Any], cancel: _cancel.CancelToken | None = None) -> Any:
    """
    Run a function on the GUI thread and return what it returns.

    A tool Claude calls runs on the worker thread (the GUI thread must never
    wait on the network), but a tool that needs to ask the user a question has
    to show a dialog, and dialogs belong to the GUI thread.

    Called from the GUI thread itself this simply runs the function. Called from
    a worker it blocks that worker (never the GUI) until the function has
    finished; an exception in the function is raised here.

    :param function: Called with no arguments, on the GUI thread.
    :type function: Callable[[], Any]

    :param cancel: Stops the wait if the call is cancelled meanwhile. The
                   function itself is not interrupted: a dialog already on
                   screen stays until the user closes it.
    :type cancel: :class:`~harness_designer.plugins.plugins.claude_ai.cancel.CancelToken` | None

    :returns: What *function* returns.
    :rtype: Any

    :raises RuntimeError: If called from a worker before :func:`install` has
                          run.
    :raises harness_designer.plugins.plugins.claude_ai.errors.Cancelled:
        If *cancel* is cancelled while waiting.
    """

    application = QtCore.QCoreApplication.instance()
    if application is not None and threading.get_ident() == MAIN_THREAD_ID:
        return function()

    if _invoker is None:
        raise RuntimeError('call_in_gui needs install() to have run on the GUI thread first')

    call = _Call(function)
    _invoker.requested.emit(call)

    while not call.done.wait(_POLL_SECONDS):
        if cancel is not None and cancel.is_cancelled:
            raise _errors.Cancelled()

    if call.error is not None:
        raise call.error

    return call.result
