# © 2025-2026 Kevin G. Schlosser

"""Job -- one instruction handed to an AI Session. See AI_PLUGIN_DESIGN.md.

Created and subclassed by the app's call site (the assistant panel, the
bundle organizer) -- never by a plugin. A plugin reads the Job's
``instruction`` and calls back into it; it never knows what the overridden
methods actually do with what it reports. What stays the same for a whole
Session (system prompt, tools, output schema) is given to the Session, not to
each Job (see ``AIBase.create_session``).
"""

from typing import Any
from collections.abc import Callable

from ... import app as _app
from ... import check_types as _check_types


class Job:
    """
    Base class a call site subclasses to hand the AI something to do.

    ``on_progress`` and ``on_usage`` may be called any number of times while the
    Job runs. Exactly one of ``on_complete`` and ``on_error`` is called once,
    and that is terminal. None of these run on the GUI thread -- a subclass that
    needs to touch a widget uses :meth:`call_after`, never anything else.

    * name: Name of the Job.
    * instruction: The request, the one thing that changes from Job to Job.
    """

    @_check_types.do
    def __init__(self, *, name: str = '', instruction: str = ''):
        """
        Create a Job.

        :param name: Name of the Job.
        :type name: str

        :param instruction: The request for the AI.
        :type instruction: str
        """

        self.name = name
        self.instruction = instruction

    @_check_types.do
    def call_after(self, fn: Callable, *args: tuple[Any]) -> None:
        """
        Run a function on the GUI thread, by way of ``app.CallAfter``.

        :param fn: Function to run.
        :type fn: Callable

        :param args: Positional arguments for *fn*.
        :type args: Any
        """

        _app.CallAfter(fn, *args)

    @_check_types.do
    def on_text(self, text: str) -> None:
        """
        Receive a piece of the answer as it streams in.

        Called zero or more times. Does nothing by default.

        :param text: The next piece of text.
        :type text: str
        """

    @_check_types.do
    def on_tool(self, name: str, arguments: dict[str, Any], result: str, is_error: bool) -> None:
        """
        Receive notice that a tool the AI asked for has run.

        Does nothing by default.

        :param name: Name of the tool.
        :type name: str

        :param arguments: Arguments the tool was called with.
        :type arguments: dict[str, Any]

        :param result: The result text.
        :type result: str

        :param is_error: Whether the tool failed.
        :type is_error: bool
        """

    @_check_types.do
    def on_progress(self, current: int | float, total: int | float) -> None:
        """
        Receive a progress report.

        Called zero or more times while the Job runs. Does nothing by default.

        :param current: How far along the Job is.
        :type current: int | float

        :param total: The value *current* reaches when finished.
        :type total: int | float
        """

    @_check_types.do
    def on_usage(self, tokens_used: int, tokens_limit: int | None) -> None:
        """
        Receive a token usage report.

        Called zero or more times while the Job runs. Does nothing by default.

        :param tokens_used: Tokens used.
        :type tokens_used: int

        :param tokens_limit: The limit on tokens, or ``None``.
        :type tokens_limit: int | None
        """

    @_check_types.do
    def on_complete(self, result: Any) -> None:
        """
        Receive the finished result; a subclass must implement this.

        :param result: The answer, normally a
                       :class:`~harness_designer.plugins.ai.messages.Result`.
        :type result: Any

        :raises NotImplementedError: Unless overridden.
        """

        raise NotImplementedError

    @_check_types.do
    def on_error(self, error: Exception) -> None:
        """
        Receive the reason the Job failed; a subclass must implement this.

        :param error: The exception that ended the Job.
        :type error: Exception

        :raises NotImplementedError: Unless overridden.
        """

        raise NotImplementedError
