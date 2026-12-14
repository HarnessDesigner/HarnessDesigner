# © 2025-2026 Kevin G. Schlosser

"""Runs idle work, one chunk at a time, while Qt's event queue is empty.

``QAbstractEventDispatcher.aboutToBlock`` is Qt saying the queue is empty (it
has no call that asks). It is emitted every time the event loop goes to sleep,
though, including after a wake-up that delivered no Qt event, so an application
event filter notes that an event arrived. The filter removes itself on the
first one, so the cost is one Python call per drain of the queue rather than
one per event.

When the callback reports more work, the next chunk is asked for by waking the
event loop: Qt handles whatever is waiting first and comes back to
``aboutToBlock`` only when the queue is empty again.
"""

from collections.abc import Callable

from PySide6 import QtCore

from .. import check_types as _check_types


class IdleNotifier(QtCore.QObject):
    """
    Calls a callback when the event queue has been emptied of events.

    The callback does one short chunk of work and returns ``True`` if there is more
    to do; it is then called again as soon as the queue is empty, until it returns
    ``False``. After that it is not called again until another event has arrived
    and the queue has emptied again. Must be made on the GUI thread.
    """

    @_check_types.do
    def __init__(self, parent: QtCore.QObject, callback: Callable[[], bool]):
        """
        Watch the application's events and its event dispatcher.

        :param parent: Owner; the notifier lives as long as it does.
        :type parent: :class:`~PySide6.QtCore.QObject`

        :param callback: Called with no arguments on the GUI thread; returns ``True``
                         while work remains.
        :type callback: Callable[[], bool]
        """

        super().__init__(parent)

        self._callback = callback
        self._populated = False

        self._app = QtCore.QCoreApplication.instance()
        self._app.installEventFilter(self)

        self._dispatcher = QtCore.QAbstractEventDispatcher.instance()
        self._dispatcher.aboutToBlock.connect(self._on_about_to_block)  # NOQA

    @_check_types.do
    def eventFilter(self, obj: QtCore.QObject, event: QtCore.QEvent) -> bool:
        """
        Note that the queue is populated, then stop filtering.

        The event itself is not touched.

        :param obj: Object the event is for; unused.
        :type obj: :class:`~PySide6.QtCore.QObject`

        :param event: The event; unused.
        :type event: :class:`~PySide6.QtCore.QEvent`

        :returns: Always ``False``, so the event is handled normally.
        :rtype: bool
        """

        self._populated = True
        self._app.removeEventFilter(self)
        return False

    @_check_types.do
    def _on_about_to_block(self) -> None:
        """
        The queue is empty: run a chunk if one is due.

        When the callback reports more work the event loop is woken, so another chunk
        follows once whatever is waiting has been handled; otherwise the event filter
        is installed again.
        """

        if not self._populated:
            return

        self._populated = False
        more_work = False

        try:
            more_work = self._callback()
        finally:
            if more_work:
                # Due again without waiting for an event. Waking the loop makes
                # it look at the queue before it comes back here.
                self._populated = True
                self._dispatcher.wakeUp()
            else:
                # Watch again only after the callback, so events it sends
                # directly do not count; ones it posts are delivered later
                # and do.
                self._app.installEventFilter(self)
