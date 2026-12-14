# © 2025-2026 Kevin G. Schlosser

"""
Cooperative cancellation for a Job in flight, with a reason.

Generalizes the ``CancelToken`` of
``harness_designer/plugins/plugins/claude_ai/cancel.py`` one layer up (see
AI_PLUGIN_DESIGN.md "Threading and cancellation") so any AI plugin can use the
same mechanism without depending on the Claude-specific package. Plain Python
threads cannot be killed from outside, so this cooperative check-then-raise
pattern is the only mechanism -- a plugin with a real side effect must
checkpoint rather than assume a call will run to completion.
"""

from collections.abc import Callable

import threading

from ... import check_types as _check_types


REASON_CLOSE = 0
"""The Session itself is shutting down -- stop the thread, do not re-send."""

REASON_STEER = 1
""""Send now": discard the in-flight call and immediately re-send with the
new message folded in -- the Job keeps running, this is never reported to
it as an error."""


class Cancelled(Exception):
    """
    Raised when a cancelled token is checked.

    ``reason`` carries why it was cancelled, one of the ``REASON_*`` values.
    """

    @_check_types.do
    def __init__(self, reason: int):
        """
        Record why the call was cancelled.

        :param reason: One of the ``REASON_*`` values.
        :type reason: int
        """

        super().__init__('cancelled')
        self.reason = reason


class CancelToken:
    """
    Cooperative cancellation flag for one call in flight.

    Hand one to a call; call :meth:`cancel` from anywhere to stop it.
    """

    @_check_types.do
    def __init__(self):
        """
        Create a token that is not cancelled.
        """

        self._event = threading.Event()
        self._lock = threading.Lock()
        self._callbacks: list[Callable[[], None]] = []
        self._reason: int | None = None

    @property
    @_check_types.do
    def is_cancelled(self) -> bool:
        """
        Whether :meth:`cancel` has been called.

        :returns: ``True`` once cancelled.
        :rtype: bool
        """

        return self._event.is_set()

    @property
    @_check_types.do
    def reason(self) -> int | None:
        """
        Why the token was cancelled.

        :returns: ``None`` until cancelled, then one of the ``REASON_*`` values.
        :rtype: int | None
        """

        return self._reason

    @_check_types.do
    def cancel(self, reason: int = REASON_CLOSE) -> None:
        """
        Cancel the token and run its callbacks.

        Only the first call counts; later ones keep the original reason and do
        nothing. The callbacks run on the calling thread.

        :param reason: One of the ``REASON_*`` values.
        :type reason: int
        """

        with self._lock:
            if self._event.is_set():
                return

            self._reason = reason
            self._event.set()
            callbacks = list(self._callbacks)

        for callback in callbacks:
            callback()

    @_check_types.do
    def raise_if_cancelled(self) -> None:
        """
        Raise if the token has been cancelled.

        :raises Cancelled: If :meth:`cancel` has been called.
        """

        if self._event.is_set():
            raise Cancelled(self._reason)

    @_check_types.do
    def wait(self, timeout: float) -> bool:
        """
        Wait for the token to be cancelled.

        :param timeout: Longest time to wait, seconds.
        :type timeout: float

        :returns: ``True`` when cancelled, ``False`` if the wait timed out.
        :rtype: bool
        """

        return self._event.wait(timeout)

    @_check_types.do
    def add_callback(self, callback: Callable[[], None]) -> None:
        """
        Register a function to run when the token is cancelled.

        If the token is cancelled already the function runs at once.

        :param callback: Called with no arguments.
        :type callback: Callable[[], None]
        """

        with self._lock:
            already = self._event.is_set()
            if not already:
                self._callbacks.append(callback)

        if already:
            callback()

    @_check_types.do
    def remove_callback(self, callback: Callable[[], None]) -> None:
        """
        Unregister a function added with :meth:`add_callback`.

        Does nothing if it is not registered.

        :param callback: The function to remove.
        :type callback: Callable[[], None]
        """

        with self._lock:
            if callback in self._callbacks:
                self._callbacks.remove(callback)
