# © 2025-2026 Kevin G. Schlosser

"""A way to stop a call that is in flight, from another thread."""

from collections.abc import Callable

import threading

from . import errors as _errors
from .... import check_types as _check_types


class CancelToken:
    """
    Cooperative cancellation flag for a call in flight.

    Hand one to a call; call :meth:`cancel` from anywhere to stop it.

    Cancelling also runs the callbacks registered by the call (it registers one
    that closes its network connection), so a call blocked waiting for the next
    piece of the answer stops promptly instead of at the next piece.
    """

    @_check_types.do
    def __init__(self):
        """
        Create a token that is not cancelled.
        """

        self._event = threading.Event()
        self._lock = threading.Lock()
        self._callbacks: list[Callable[[], None]] = []

    @property
    @_check_types.do
    def is_cancelled(self) -> bool:
        """
        Whether :meth:`cancel` has been called.

        :returns: ``True`` once cancelled.
        :rtype: bool
        """

        return self._event.is_set()

    @_check_types.do
    def cancel(self) -> None:
        """
        Cancel the token and run its callbacks.

        Only the first call counts. The callbacks run on the calling thread.
        """

        with self._lock:
            if self._event.is_set():
                return

            self._event.set()
            callbacks = list(self._callbacks)

        for callback in callbacks:
            callback()

    @_check_types.do
    def raise_if_cancelled(self) -> None:
        """
        Raise if the token has been cancelled.

        :raises harness_designer.plugins.plugins.claude_ai.errors.Cancelled:
            If :meth:`cancel` has been called.
        """

        if self._event.is_set():
            raise _errors.Cancelled()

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
