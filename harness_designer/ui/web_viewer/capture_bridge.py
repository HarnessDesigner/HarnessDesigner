# © 2025-2026 Kevin G. Schlosser

"""
The object the page's capture hook talks to.

It is registered on a ``QWebChannel`` under the name the hook expects
(:data:`~harness_designer.scraping.capture_hook.BRIDGE_NAME`). Anything page
JavaScript can reach it can call, so each slot treats its arguments as
untrusted: reports are parsed and validated by
:func:`~harness_designer.scraping.capture_model.parse_record`, and these slots
are the only thing the page can call.
"""

from PySide6 import QtCore

from ...scraping import capture_model as _capture_model
from ... import check_types as _check_types


class CaptureBridge(QtCore.QObject):
    """
    Receive what the injected page script reports and re-emit it as signals.

    Public signals:

    * captured: A request finished
                (:class:`~harness_designer.scraping.capture_model.CapturedRequest`).
    * pageSourceReceived: The page was downloaded again (url, text).
    """

    captured = QtCore.Signal(object)
    pageSourceReceived = QtCore.Signal(str, str)

    @_check_types.do
    def __init__(self, parent: QtCore.QObject | None = None):
        """
        Start the bridge with its request numbering at zero.

        :param parent: Parent object.
        :type parent: :class:`~PySide6.QtCore.QObject` | None
        """

        super().__init__(parent)
        self._counter = 0

    @QtCore.Slot(str)
    @_check_types.do
    def record(self, text: str) -> None:
        """
        Accept one captured request reported by the page.

        A report that does not parse is dropped. A good one is numbered in order and
        emitted through ``captured``.

        :param text: The JSON text the page sent; untrusted.
        :type text: str
        """

        request = _capture_model.parse_record(text, self._counter + 1)
        if request is None:
            return

        self._counter += 1
        self.captured.emit(request)

    @QtCore.Slot(str, str)
    @_check_types.do
    def pageSource(self, url: str, text: str) -> None:  # NOQA -- the name the page's script calls
        """
        Accept the page source the page script downloaded.

        The name is the one the page's script calls.

        :param url: Address that was downloaded.
        :type url: str

        :param text: The downloaded text.
        :type text: str
        """

        self.pageSourceReceived.emit(url, text)
