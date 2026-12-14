# © 2025-2026 Kevin G. Schlosser

"""Run a Claude call on its own thread and hear about it on the GUI thread.

    job = ClaudeJob.ask(client, 'Which layer?')
    job.textDelta.connect(self.append_text)
    job.finished.connect(self.show_answer)
    job.failed.connect(lambda error: self.show_error(error.user_message))
    job.start()
    ...
    job.cancel()          # from a Stop button

Exactly one of ``finished``, ``failed`` and ``cancelled`` is emitted, once.
"""

from collections.abc import Callable
from typing import Any

import threading
import traceback

from PySide6 import QtCore

from . import gui_call as _gui_call
from .. import cancel as _cancel
from .. import client as _client
from .. import conversation as _conversation
from .. import errors as _errors
from .. import messages as _messages
from ..... import check_types as _check_types

# A job that is running must not be garbage collected under its own thread.
_running: set['ClaudeJob'] = set()
_running_lock = threading.Lock()

Work = Callable[[_cancel.CancelToken, _conversation.TextCallback, _conversation.ToolCallback], _messages.Response]


class ClaudeJob(QtCore.QObject):
    """
    One Claude call run on its own thread, reporting on the GUI thread.

    Exactly one of ``finished``, ``failed`` and ``cancelled`` is emitted, once.
    These are its signals:

    * textDelta: A piece of Claude's answer (``str``).
    * toolCalled: A tool ran (name, arguments, result text, ``is_error``).
    * finished: Done (``Response``).
    * failed: It failed (``ClaudeError``; show its ``user_message``).
    * cancelled: :meth:`cancel` stopped it.
    """

    textDelta = QtCore.Signal(str)
    toolCalled = QtCore.Signal(str, object, str, bool)
    finished = QtCore.Signal(object)
    failed = QtCore.Signal(object)
    cancelled = QtCore.Signal()

    @_check_types.do
    def __init__(self, work: Work, parent: QtCore.QObject | None = None):
        """
        Create a job; do this on the GUI thread.

        :param work: Receives the cancel token and the two progress callbacks
                     and returns the Response.
        :type work: Callable[[:class:`~harness_designer.plugins.plugins.claude_ai.cancel.CancelToken`, Callable, Callable], :class:`~harness_designer.plugins.plugins.claude_ai.messages.Response`]

        :param parent: Qt parent of the job.
        :type parent: :class:`~PySide6.QtCore.QObject` | None

        :raises RuntimeError: If not created on the GUI thread of an
                              application.
        """

        super().__init__(parent)
        _gui_call.install()

        self._work = work
        self._token = _cancel.CancelToken()
        self._thread = threading.Thread(target=self._run, name='ClaudeJob', daemon=True)
        self._started = False

    @classmethod
    @_check_types.do
    def ask(cls, client: _client.ClaudeClient, prompt: str, parent: QtCore.QObject | None = None,
            **options: dict[str, Any]) -> 'ClaudeJob':
        """
        Make a job for ``client.ask(prompt, **options)``.

        :param client: Client that makes the call.
        :type client: :class:`~harness_designer.plugins.plugins.claude_ai.client.ClaudeClient`

        :param prompt: The question.
        :type prompt: str

        :param parent: Qt parent of the job.
        :type parent: :class:`~PySide6.QtCore.QObject` | None

        :param options: Further keyword arguments of ``ask``.
        :type options: Any

        :returns: The job, not yet started.
        :rtype: :class:`ClaudeJob`
        """

        @_check_types.do
        def work(token: _cancel.CancelToken, on_text: _conversation.TextCallback,
                 on_tool: _conversation.ToolCallback) -> _messages.Response:
            """
            Run the ``ask`` call on the job's thread.

            :param token: The job's cancel token.
            :type token: :class:`~harness_designer.plugins.plugins.claude_ai.cancel.CancelToken`

            :param on_text: Called with each piece of the answer.
            :type on_text: Callable[[str], None]

            :param on_tool: Called after each tool ran.
            :type on_tool: Callable[[str, dict[str, Any], str, bool], None]

            :returns: The finished answer.
            :rtype: :class:`~harness_designer.plugins.plugins.claude_ai.messages.Response`
            """

            return client.ask(prompt, on_text=on_text, on_tool=on_tool, cancel=token, **options)

        return cls(work, parent)

    @classmethod
    @_check_types.do
    def send(cls, conversation: _conversation.Conversation, content: str | list[dict[str, Any]],
             parent: QtCore.QObject | None = None) -> 'ClaudeJob':
        """
        Make a job for ``conversation.send(content)``.

        :param conversation: Conversation to continue.
        :type conversation: :class:`~harness_designer.plugins.plugins.claude_ai.conversation.Conversation`

        :param content: Text, or a list of content blocks.
        :type content: str | list[dict[str, Any]]

        :param parent: Qt parent of the job.
        :type parent: :class:`~PySide6.QtCore.QObject` | None

        :returns: The job, not yet started.
        :rtype: :class:`ClaudeJob`
        """

        @_check_types.do
        def work(token: _cancel.CancelToken, on_text: _conversation.TextCallback,
                 on_tool: _conversation.ToolCallback) -> _messages.Response:
            """
            Run the ``send`` call on the job's thread.

            :param token: The job's cancel token.
            :type token: :class:`~harness_designer.plugins.plugins.claude_ai.cancel.CancelToken`

            :param on_text: Called with each piece of the answer.
            :type on_text: Callable[[str], None]

            :param on_tool: Called after each tool ran.
            :type on_tool: Callable[[str, dict[str, Any], str, bool], None]

            :returns: The finished answer.
            :rtype: :class:`~harness_designer.plugins.plugins.claude_ai.messages.Response`
            """

            return conversation.send(content, on_text=on_text, on_tool=on_tool, cancel=token)

        return cls(work, parent)

    @property
    @_check_types.do
    def token(self) -> _cancel.CancelToken:
        """
        The job's cancel token.

        Hand it to anything the job's tools wait on.

        :returns: The token.
        :rtype: :class:`~harness_designer.plugins.plugins.claude_ai.cancel.CancelToken`
        """

        return self._token

    @property
    @_check_types.do
    def is_running(self) -> bool:
        """
        Whether the job has started and its thread is still alive.

        :returns: ``True`` while running.
        :rtype: bool
        """

        return self._started and self._thread.is_alive()

    @_check_types.do
    def start(self) -> None:
        """
        Start the job's thread.

        The job is kept referenced until it finishes, so that it is not garbage
        collected under its own thread.

        :raises RuntimeError: If it was started before.
        """

        if self._started:
            raise RuntimeError('a job can only be started once')

        self._started = True
        with _running_lock:
            _running.add(self)

        self._thread.start()

    @_check_types.do
    def cancel(self) -> None:
        """
        Stop the call; ``cancelled`` follows shortly.
        """

        self._token.cancel()

    @_check_types.do
    def _run(self) -> None:
        """
        Thread body: do the work and emit exactly one final signal.

        Any unexpected exception is reported through ``failed``, so that a bug
        reaches the user as a failure instead of vanishing with the thread.
        """

        try:
            response = self._work(self._token, self.textDelta.emit, self._tool_called)
        except _errors.Cancelled:
            self._finish(self.cancelled.emit)
        except _errors.ClaudeError as err:
            # Cython can't compile `except ... as err` when a nested closure (the lambda
            # below) captures `err` directly: it needs to implicitly `del err` at the end
            # of the block but can't delete a name that's become a closure cell. Rebinding
            # to a plain local first keeps `err` itself out of the closure.
            caught = err
            self._finish(lambda: self.failed.emit(caught))
        except Exception as err:  # NOQA -- a bug must reach the user as a failure, not vanish with the thread
            wrapped = _errors.ClaudeError(f'Unexpected {type(err).__name__}: {err}',
                                          details=traceback.format_exc())
            self._finish(lambda: self.failed.emit(wrapped))
        else:
            self._finish(lambda: self.finished.emit(response))

    @_check_types.do
    def _tool_called(self, name: str, arguments: dict[str, Any], result: str, is_error: bool) -> None:
        """
        Forward a tool report as the ``toolCalled`` signal.

        :param name: Name of the tool.
        :type name: str

        :param arguments: Arguments it was called with.
        :type arguments: dict[str, Any]

        :param result: The result text.
        :type result: str

        :param is_error: Whether it failed.
        :type is_error: bool
        """

        self.toolCalled.emit(name, arguments, result, is_error)

    @_check_types.do
    def _finish(self, emit: Callable[[], None]) -> None:
        """
        Emit the final signal and stop keeping the job alive.

        :param emit: Emits the signal.
        :type emit: Callable[[], None]
        """

        try:
            emit()
        finally:
            with _running_lock:
                _running.discard(self)
