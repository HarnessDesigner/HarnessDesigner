# © 2025-2026 Kevin G. Schlosser

"""
The Web Browser dock: the scraper browser and its inspector side by side.

The browser is on one side, the inspector (Source / Network / Response and the
generated script) on the other.
"""

from typing import TYPE_CHECKING

import os

from PySide6 import QtCore
from PySide6 import QtWidgets

from . import browser_widget as _browser_widget
from .. import dock_base as _dock_base
from ..scraper_inspector import inspector as _inspector
from ..scraper_inspector import insertion as _insertion
from ...utils import paths as _paths
from ... import check_types as _check_types

if TYPE_CHECKING:
    from .. import mainframe as _mainframe


class ScraperBrowserPanel(QtWidgets.QWidget):
    """
    The browser and the inspector, wired together in a horizontal splitter.

    The signals of the browser are connected to the inspector, so captured
    requests, page loads, page source, element picks and messages show up there.

    Public attributes:

    * browser: The :class:`~.browser_widget.BrowserWidget`.
    * inspector: The
                 :class:`~harness_designer.ui.scraper_inspector.inspector.ScraperInspector`.
    """

    @_check_types.do
    def __init__(self, storage_path: str | None, parent: QtWidgets.QWidget | None = None):
        """
        Build the browser and the inspector and connect them.

        :param storage_path: Folder for the browser's cookies and cache; ``None``
                             browses privately.
        :type storage_path: str | None

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None
        """

        super().__init__(parent)

        self.browser = _browser_widget.BrowserWidget(storage_path, self)
        self.inspector = _inspector.ScraperInspector(self)

        self._splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal, self)
        self._splitter.addWidget(self.browser)
        self._splitter.addWidget(self.inspector)
        self._splitter.setStretchFactor(0, 3)
        self._splitter.setStretchFactor(1, 2)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._splitter)

        self.browser.requestCaptured.connect(self.inspector.add_request)
        self.browser.pageLoaded.connect(self.inspector.set_page)
        self.browser.sourceReady.connect(self._source_ready)
        self.browser.showInSourceRequested.connect(self.inspector.show_in_source)
        self.browser.elementPicked.connect(self.inspector.deliver_pick)
        self.browser.messageRaised.connect(self.inspector.show_message)

    @_check_types.do
    def set_sink(self, sink: _insertion.SnippetSink | None) -> None:
        """
        Choose where the inspector sends the code it generates.

        :param sink: The script editor that receives the code, or ``None`` to go back
                     to the inspector's built-in pane.
        :type sink: :class:`~harness_designer.ui.scraper_inspector.insertion.SnippetSink` | None
        """

        self.inspector.set_sink(sink)

    @_check_types.do
    def Refresh(self, *_, **__) -> None:  # NOQA -- the call every dock panel gets
        """
        Do nothing; present because every dock panel receives this call.

        :param _: Ignored.

        :param __: Ignored.
        """

        pass

    @_check_types.do
    def shutdown(self) -> None:
        """
        Release the browser's page and profile before the panel is destroyed.
        """

        self.browser.shutdown()

    @_check_types.do
    def _source_ready(self, url: str, text: str, rendered: bool) -> None:
        """
        Hand freshly fetched page source to the inspector.

        The browser's user agent is passed along with it.

        :param url: Address of the page the source belongs to.
        :type url: str

        :param text: The page source.
        :type text: str

        :param rendered: ``True`` for the DOM after JavaScript ran, ``False`` for the
                         HTML as the server sent it.
        :type rendered: bool
        """

        self.inspector.set_page_source(url, text, rendered, self.browser.user_agent())


class ScraperBrowser(_dock_base.DockBase):
    """
    The Web Browser dock.

    Created the first time the user opens the browser, not at application start
    (see SCRAPER_DESIGN.md).
    """

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Create the panel and dock it on the right side of the main window.

        The browser profile is stored in ``scraper/browser_profile`` under the
        application data folder.

        :param mainframe: Main window that receives the dock.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        storage = os.path.join(_paths.get_appdata(), 'scraper', 'browser_profile')
        self._ui_obj = ScraperBrowserPanel(storage, mainframe)
        super().__init__(mainframe, 'Web Browser', 'scraper_browser',
                         QtCore.Qt.DockWidgetArea.RightDockWidgetArea)

    @property
    @_check_types.do
    def panel(self) -> ScraperBrowserPanel:
        """
        The browser and inspector panel shown in the dock.

        :returns: The panel.
        :rtype: :class:`ScraperBrowserPanel`
        """

        return self._ui_obj

    @_check_types.do
    def Destroy(self) -> None:
        """
        Shut the browser down, then schedule the panel for deletion.
        """

        self._ui_obj.shutdown()
        super().Destroy()
