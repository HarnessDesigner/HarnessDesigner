# © 2025-2026 Kevin G. Schlosser

"""The web page below the fields: navigate, read PDFs, and send selected text to a field.

Separate from the scraper's browser dock (``ui/web_viewer``), which records
requests and builds scraper code. Importing this module loads QtWebEngine.

Text cannot be taken from inside the PDF viewer with the right-click menu, so
"Use Copied Text" offers the same field menu for the clipboard.
"""

from typing import Any
from collections.abc import Callable

import os
import shutil
import tempfile

from PySide6 import QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWebEngineCore
from PySide6 import QtWebEngineWidgets

from .... import check_types as _check_types


# a double click selects the whole table cell (or short piece of text) under the pointer, not one word of it
_SELECT_CELL_SCRIPT = """
document.addEventListener('dblclick', function (event) {
    var element = event.target;
    if (!element || !element.closest) { return; }
    var cell = element.closest('td, th, dd, dt');
    if (!cell && element.children.length === 0 && !element.closest('p, input, textarea')) {
        var length = element.textContent.trim().length;
        if (length > 0 && length <= 60) { cell = element; }
    }
    if (!cell) { return; }
    var range = document.createRange();
    range.selectNodeContents(cell);
    var selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
}, true);
"""


class _Page(QtWebEngineCore.QWebEnginePage):
    """
    Web page that opens new window requests in itself.
    """

    @_check_types.do
    def createWindow(self, window_type: QtWebEngineCore.QWebEnginePage.WebWindowType  # NOQA -- Qt override
                     ) -> QtWebEngineCore.QWebEnginePage:
        """
        Return this page for links that want a new window.

        :param window_type: Kind of window that was requested, not used.
        :type window_type: :class:`~PySide6.QtWebEngineCore.QWebEnginePage.WebWindowType`

        :returns: ``self``.
        :rtype: :class:`~PySide6.QtWebEngineCore.QWebEnginePage`
        """

        # links that want a new window open in this one
        return self


class _View(QtWebEngineWidgets.QWebEngineView):
    """
    Web view whose context menu offers to put text or links into fields.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, field_menu: Callable[[QtWidgets.QMenu, str, str], None]):
        """
        Create the view.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param field_menu: Called as ``field_menu(menu, selected_text, link)``
                           to add the field entries to a menu.
        :type field_menu: collections.abc.Callable[[:class:`~PySide6.QtWidgets.QMenu`, str, str], None]
        """

        super().__init__(parent)
        self._field_menu = field_menu

    @_check_types.do
    def contextMenuEvent(self, event: QtGui.QContextMenuEvent) -> None:  # NOQA -- Qt override
        """
        Show the field entries followed by Back, Forward and Copy.

        The link is the clicked link, or else the clicked media address.  "Copy
        link" is added when a link was clicked.

        :param event: Context menu event from Qt.
        :type event: :class:`~PySide6.QtGui.QContextMenuEvent`
        """

        request = self.lastContextMenuRequest()

        if request is None:
            return

        link = request.linkUrl().toString()

        if not link:
            link = request.mediaUrl().toString()

        menu = QtWidgets.QMenu(self)
        self._field_menu(menu, request.selectedText(), link)
        menu.addSeparator()

        actions = [QtWebEngineCore.QWebEnginePage.WebAction.Back,
                   QtWebEngineCore.QWebEnginePage.WebAction.Forward,
                   QtWebEngineCore.QWebEnginePage.WebAction.Copy]

        if request.linkUrl().toString():
            actions.append(QtWebEngineCore.QWebEnginePage.WebAction.CopyLinkToClipboard)

        for action in actions:
            menu.addAction(self.pageAction(action))

        menu.popup(event.globalPos())


class PartBrowser(QtWidgets.QWidget):
    """
    Web browser shown below the fields of the Add Part dialog.

    It has its own off the record profile, shows PDF files, offers the field
    menu for selected text and makes a double click select a whole table cell.

    * view: The web view.
    * address: The address bar.

    Signals:

    * message: Text the user should be told.
    """

    #: something the user should be told
    message = QtCore.Signal(str)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, field_menu: Callable[[QtWidgets.QMenu, str, str], None]):
        """
        Build the address bar, profile, page and view.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param field_menu: Called as ``field_menu(menu, selected_text, link)``
                           to add the field entries to a menu.
        :type field_menu: collections.abc.Callable[[:class:`~PySide6.QtWidgets.QMenu`, str, str], None]
        """

        super().__init__(parent)

        self._field_menu = field_menu
        self._folder: str | None = None

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        bar = QtWidgets.QHBoxLayout()

        # created before the profile: Qt deletes children in this order, and the page must go first
        self.view = _View(self, field_menu)

        back = self._button('◀', 'Back', self.view.back)
        forward = self._button('▶', 'Forward', self.view.forward)
        reload_button = self._button('⟳', 'Reload', self.view.reload)

        for button in (back, forward, reload_button):
            button.setFixedWidth(32)
            bar.addWidget(button)

        self.address = QtWidgets.QLineEdit(self)
        self.address.returnPressed.connect(self._on_address)
        bar.addWidget(self.address, 1)

        bar.addWidget(self._button('Use Copied Text…', 'Put the text on the clipboard into a field',
                                   self._on_clipboard))

        layout.addLayout(bar)
        layout.addWidget(self.view, 1)

        self._profile = QtWebEngineCore.QWebEngineProfile(self)
        self._profile.downloadRequested.connect(self._on_download)

        page = _Page(self._profile, self.view)
        settings = page.settings()
        settings.setAttribute(QtWebEngineCore.QWebEngineSettings.WebAttribute.PluginsEnabled, True)
        settings.setAttribute(QtWebEngineCore.QWebEngineSettings.WebAttribute.PdfViewerEnabled, True)

        script = QtWebEngineCore.QWebEngineScript()
        script.setName('select-cell')
        script.setSourceCode(_SELECT_CELL_SCRIPT)
        script.setInjectionPoint(QtWebEngineCore.QWebEngineScript.InjectionPoint.DocumentReady)
        script.setWorldId(QtWebEngineCore.QWebEngineScript.ScriptWorldId.ApplicationWorld)
        script.setRunsOnSubFrames(True)
        page.scripts().insert(script)

        self.view.setPage(page)
        self.view.urlChanged.connect(self._on_url_changed)

    @_check_types.do
    def _button(self, text: str, tooltip: str, slot: Callable) -> QtWidgets.QPushButton:
        """
        Create a button for the address bar.

        :param text: Button caption.
        :type text: str

        :param tooltip: Button tooltip.
        :type tooltip: str

        :param slot: Called without arguments when the button is clicked.
        :type slot: collections.abc.Callable

        :returns: The button.
        :rtype: :class:`~PySide6.QtWidgets.QPushButton`
        """

        button = QtWidgets.QPushButton(text, self)
        button.setToolTip(tooltip)
        button.setAutoDefault(False)
        button.clicked.connect(lambda *_: slot())
        return button

    @_check_types.do
    def load(self, url: str) -> None:
        """
        Load a page.

        :param url: Address, which may be typed the short way without a scheme.
        :type url: str
        """

        self.view.load(QtCore.QUrl.fromUserInput(url))

    @_check_types.do
    def _on_address(self) -> None:
        """
        Load what was typed into the address bar.
        """

        text = self.address.text().strip()

        if text:
            self.load(text)

    @_check_types.do
    def _on_url_changed(self, url: QtCore.QUrl) -> None:
        """
        Show the new address in the address bar.

        :param url: Address of the page now shown.
        :type url: :class:`~PySide6.QtCore.QUrl`
        """

        self.address.setText(url.toString())
        self.address.setCursorPosition(0)

    @_check_types.do
    def _on_clipboard(self) -> None:
        """
        Show the field menu for the text on the clipboard.

        This stands in for the context menu inside the PDF viewer, which has
        none.
        """

        text = QtWidgets.QApplication.clipboard().text().strip()

        if not text:
            self.message.emit('The clipboard holds no text. Copy some text first.')
            return

        menu = QtWidgets.QMenu(self)
        self._field_menu(menu, text, '')
        menu.popup(QtGui.QCursor.pos())

    @_check_types.do
    def _on_download(self, download: QtWebEngineCore.QWebEngineDownloadRequest) -> None:
        """
        Accept PDF downloads and refuse everything else.

        PDF files are saved in a temporary folder that is created on first use.

        :param download: Download requested by the page.
        :type download: :class:`~PySide6.QtWebEngineCore.QWebEngineDownloadRequest`
        """

        name = download.downloadFileName()

        if download.mimeType() != 'application/pdf' and not name.lower().endswith('.pdf'):
            download.cancel()
            self.message.emit('Only PDF files open here. Right-click the link to put it in a field.')
            return

        if self._folder is None:
            self._folder = tempfile.mkdtemp(prefix='harness_part_')

        download.setDownloadDirectory(self._folder)
        download.isFinishedChanged.connect(lambda *_: self._on_downloaded(download))
        download.accept()
        self.message.emit('Opening the PDF…')

    @_check_types.do
    def _on_downloaded(self, download: QtWebEngineCore.QWebEngineDownloadRequest) -> None:
        """
        Open a downloaded PDF in the view, or report that it failed.

        :param download: The finished download.
        :type download: :class:`~PySide6.QtWebEngineCore.QWebEngineDownloadRequest`
        """

        completed = QtWebEngineCore.QWebEngineDownloadRequest.DownloadState.DownloadCompleted

        if download.state() != completed:
            self.message.emit('The PDF could not be downloaded.')
            return

        path = os.path.join(download.downloadDirectory(), download.downloadFileName())
        self.view.load(QtCore.QUrl.fromLocalFile(path))
        self.message.emit('PDF opened. To use text from it, copy it and press "Use Copied Text".')

    @_check_types.do
    def close_browser(self, *_: tuple[Any]) -> None:
        """
        Stop loading and delete the files that were opened.

        :param _: Signal arguments, not used.
        :type _: tuple[typing.Any]
        """

        self.view.stop()

        if self._folder is not None:
            shutil.rmtree(self._folder, ignore_errors=True)
            self._folder = None
