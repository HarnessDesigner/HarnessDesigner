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
    """Base class a call site subclasses to hand the AI something to do.

    ``on_progress``/``on_usage`` may be called any number of times while the
    Job runs. Exactly one of ``on_complete``/``on_error`` is called once,
    terminal. None of these run on the GUI thread -- a subclass that needs to
    touch a widget uses :meth:`call_after`, never anything else.
    """

    @_check_types.do
    def __init__(self, *, name: str = '', instruction: str = ''):
        self.name = name
        self.instruction = instruction

    @_check_types.do
    def call_after(self, fn: Callable, *args: tuple[Any]) -> None:
        """Run ``fn(*args)`` on the GUI thread; forwards to ``app.CallAfter``."""
        _app.CallAfter(fn, *args)

    @_check_types.do
    def on_text(self, text: str) -> None:
        """A piece of the answer as it streams in. Called zero or more times. No-op by default."""

    @_check_types.do
    def on_tool(self, name: str, arguments: dict[str, Any], result: str, is_error: bool) -> None:
        """A tool the AI asked for has run (its name, arguments, result text and whether it failed). No-op by default."""

    @_check_types.do
    def on_progress(self, current: int | float, total: int | float) -> None:
        """Called zero or more times while the Job runs. No-op by default."""

    @_check_types.do
    def on_usage(self, tokens_used: int, tokens_limit: int | None) -> None:
        """Called zero or more times while the Job runs. No-op by default."""

    @_check_types.do
    def on_complete(self, result: Any) -> None:
        raise NotImplementedError

    @_check_types.do
    def on_error(self, error: Exception) -> None:
        raise NotImplementedError
