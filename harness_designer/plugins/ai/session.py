# © 2025-2026 Kevin G. Schlosser

"""Session -- one open-ended AI activity. See AI_PLUGIN_DESIGN.md.

Created by an AIBase plugin (AIBase.create_session), never directly. Named
from its first Job's instruction (mechanism not yet built). Closed when the
user closes the AI dialog that owns it -- never when a Job completes; the
user can hand the same Session another, related Job right after.
"""

from collections.abc import Callable
from typing import Any

import queue
import threading

from . import cancel as _cancel
from . import messages as _messages
from ... import check_types as _check_types


class Session:
    """
    Hold a conversation's settings and run Jobs one at a time on its own thread.

    * name: Name of the Session.
    * system: System prompt, the same for every Job.
    * tools: Tools the AI may use, the same for every Job.
    * output_schema: JSON Schema of the answer, or ``None``.
    """

    @_check_types.do
    def __init__(
        self,
        *,
        name: str = '',
        system: str | None = None,
        tools: list[_messages.Tool] | None = None,
        output_schema: dict[str, Any] | None = None
    ):
        """
        Create a Session; its thread is started by ``AIBase``.

        What is given here stays the same for every Job of the Session (a
        provider's own conversation object is built from these once and only
        ever grows).

        :param name: Name of the Session.
        :type name: str

        :param system: System prompt.
        :type system: str | None

        :param tools: Functions the AI may ask the application to run; copied.
        :type tools: list[:class:`~harness_designer.plugins.ai.messages.Tool`] | None

        :param output_schema: JSON Schema the answer must follow.
        :type output_schema: dict[str, Any] | None
        """

        self.name = name

        # What stays the same for every Job of the Session (a provider's own conversation object is
        # built from these once and only ever grows).
        self.system = system
        self.tools: list[_messages.Tool] = []
        self.output_schema = output_schema

        if tools is not None:
            self.tools = list(tools)

        self._queue: queue.Queue = queue.Queue()
        self._cancel_token: _cancel.CancelToken | None = None
        self._pending_steer: str | None = None
        self._lock = threading.Lock()
        self._closed = False
        self._thread: threading.Thread | None = None

    @property
    @_check_types.do
    def is_closed(self) -> bool:
        """
        Whether :meth:`close` has been called.

        :returns: ``True`` once closed.
        :rtype: bool
        """

        return self._closed

    @_check_types.do
    def current_cancel_token(self) -> _cancel.CancelToken:
        """
        Make a fresh token for the call about to start, replacing the last one.

        :returns: The new token, cancelled already when the Session is closed.
        :rtype: :class:`~harness_designer.plugins.ai.cancel.CancelToken`
        """

        with self._lock:
            token = _cancel.CancelToken()
            self._cancel_token = token
            closed = self._closed

        if closed:
            token.cancel(_cancel.REASON_CLOSE)

        return token

    @_check_types.do
    def steer(self, message: str) -> None:
        """
        "Send now": fold a message into the Job that is running.

        Cancels whatever call is in flight (reason ``REASON_STEER``) and stashes
        *message* for the plugin's run loop to pick up (see
        :meth:`take_steer_message`) and re-send with -- the Job keeps running
        and nothing is reported to it as an error.

        :param message: The text to add.
        :type message: str
        """

        with self._lock:
            self._pending_steer = message
            token = self._cancel_token

        if token is not None:
            token.cancel(_cancel.REASON_STEER)

    @_check_types.do
    def take_steer_message(self) -> str | None:
        """
        Return and clear whatever :meth:`steer` last stashed.

        :returns: The message, or ``None`` when there is none.
        :rtype: str | None
        """

        with self._lock:
            message = self._pending_steer
            self._pending_steer = None
            return message

    @_check_types.do
    def close(self) -> None:
        """
        Stop the current call and end the thread.

        Used when the user closes the AI dialog. Calling it again does nothing.
        """

        with self._lock:
            if self._closed:
                return

            self._closed = True
            token = self._cancel_token

        if token is not None:
            token.cancel(_cancel.REASON_CLOSE)

        self._put(None)

    @_check_types.do
    def _start(self, loop: Callable) -> None:
        """
        Start the Session's own worker thread; called once, by ``AIBase``.

        :param loop: Thread body, called with this Session.
        :type loop: Callable
        """

        thread = threading.Thread(target=loop, args=(self,), daemon=True)
        self._thread = thread
        thread.start()

    @_check_types.do
    def _put(self, item) -> None:
        """
        Add an item to the Session's queue.

        :param item: A Job, or ``None`` to end the thread.
        :type item: 
        """

        self._queue.put(item)

    @_check_types.do
    def _get(self) -> object:
        """
        Take the next item from the queue, blocking until there is one.

        :returns: A Job, or ``None`` to end the thread.
        :rtype: 
        """

        return self._queue.get()
