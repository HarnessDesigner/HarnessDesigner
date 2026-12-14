# © 2025-2026 Kevin G. Schlosser

"""
The built-in browser: address bar, navigation, the page and its capture.

It also carries the plumbing that reports the page's fetch / XHR traffic and
its source.

QtWebEngine (Chromium) is heavy, so this module is only imported when the
browser dock is first opened -- never at application start.

The page is locked down the way a scraping browser should be: downloads are
refused, every permission request (camera, location, notifications) is denied,
and a link that wants a new window opens in this one.
"""

from typing import Any

import os
import re

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWebChannel
from PySide6 import QtWebEngineCore
from PySide6 import QtWebEngineWidgets
from PySide6 import QtWidgets

from . import capture_bridge as _capture_bridge
from ...scraping import browser_pick as _browser_pick
from ...scraping import capture_hook as _capture_hook
from ...scraping import url_input as _url_input
from ... import check_types as _check_types

_QWEBCHANNEL_RESOURCE = ':/qtwebchannel/qwebchannel.js'

_ENGINE_TOKEN = re.compile(r'\s*QtWebEngine/[\d.]+')

# What a popup page is allowed to report before it is discarded.
_BLANK_URLS = ('', 'about:blank')

# An address in a message is cut to this many characters (its start and its end are kept).
_URL_SHOWN = 100
_URL_HEAD = 70


@_check_types.do
def clean_user_agent(user_agent: str) -> str:
    """
    Remove the ``QtWebEngine/x.y.z`` token from a user agent string.

    Without the token sites see an ordinary Chrome.

    :param user_agent: The browser's default user agent.
    :type user_agent: str

    :returns: The user agent without the token.
    :rtype: str
    """

    return _ENGINE_TOKEN.sub('', user_agent)


@_check_types.do
def shorten_url(url: str) -> str:
    """
    Cut a long web address down for use in a message.

    Search links run past a thousand characters. A long address keeps its start
    and its end with ``...`` between them; a short one is returned unchanged.

    :param url: The address.
    :type url: str

    :returns: The address, at most 100 characters long.
    :rtype: str
    """

    if len(url) <= _URL_SHOWN:
        return url

    return f'{url[:_URL_HEAD]}...{url[-(_URL_SHOWN - _URL_HEAD - 3):]}'


class _ScraperPage(QtWebEngineCore.QWebEnginePage):
    """
    A page that keeps navigation in one view and refuses permission requests.
    """

    openRequested = QtCore.Signal(QtCore.QUrl)

    @_check_types.do
    def __init__(self, profile: QtWebEngineCore.QWebEngineProfile, parent: QtCore.QObject | None = None):
        """
        Create the page and deny every permission it asks for.

        :param profile: Browser profile holding the cookies and cache.
        :type profile: :class:`~PySide6.QtWebEngineCore.QWebEngineProfile`

        :param parent: Parent object.
        :type parent: :class:`~PySide6.QtCore.QObject` | None
        """

        super().__init__(profile, parent)
        self.permissionRequested.connect(self._deny)

    @_check_types.do
    def _deny(self, permission: QtWebEngineCore.QWebEnginePermission) -> None:
        """
        Refuse a permission request from the page.

        :param permission: The request.
        :type permission: :class:`~PySide6.QtWebEngineCore.QWebEnginePermission`
        """

        permission.deny()

    @_check_types.do
    def createWindow(self, window_type: QtWebEngineCore.QWebEnginePage.WebWindowType  # NOQA -- Qt override
                     ) -> QtWebEngineCore.QWebEnginePage:
        """
        Supply a throw-away page for ``target="_blank"`` and ``window.open``.

        The new page only exists long enough to report where it was going; that
        address is then opened in this view.

        :param window_type: Kind of window Chromium asked for (not used).
        :type window_type: :class:`~PySide6.QtWebEngineCore.QWebEnginePage.WebWindowType`

        :returns: The temporary page.
        :rtype: :class:`~PySide6.QtWebEngineCore.QWebEnginePage`
        """

        popup = QtWebEngineCore.QWebEnginePage(self.profile(), self)
        popup.urlChanged.connect(lambda url: self._popup_navigated(popup, url))
        return popup

    @_check_types.do
    def _popup_navigated(self, popup: QtWebEngineCore.QWebEnginePage, url: QtCore.QUrl) -> None:
        """
        Forward the address a temporary popup page was sent to.

        A blank address is ignored. Any other one is emitted through
        ``openRequested`` and the popup is deleted.

        :param popup: The temporary page.
        :type popup: :class:`~PySide6.QtWebEngineCore.QWebEnginePage`

        :param url: The address the popup changed to.
        :type url: :class:`~PySide6.QtCore.QUrl`
        """

        if url.toString() in _BLANK_URLS:
            return

        self.openRequested.emit(url)
        popup.deleteLater()

    @_check_types.do
    def javaScriptConsoleMessage(  # NOQA -- Qt override
            self, level: QtWebEngineCore.QWebEnginePage.JavaScriptConsoleMessageLevel, message: str,
            line_number: int, source_id: str) -> None:
        """
        Discard the page's console output; it is not the user's business here.

        :param level: Severity of the message.
        :type level: :class:`~PySide6.QtWebEngineCore.QWebEnginePage.JavaScriptConsoleMessageLevel`

        :param message: The console message.
        :type message: str

        :param line_number: Line the message came from.
        :type line_number: int

        :param source_id: Script the message came from.
        :type source_id: str
        """


class _ScraperView(QtWebEngineWidgets.QWebEngineView):
    """
    The web view, with a "Scraper" submenu added to the context menu.

    Public signals:

    * showInSourceRequested: The user asked to find the selected text in the
                             Source tab (``str``).
    * pickRequested: The user asked for a selector for the element under the
                     pointer (position in CSS pixels, what to read, every
                     similar element).
    """

    showInSourceRequested = QtCore.Signal(str)
    pickRequested = QtCore.Signal(QtCore.QPoint, str, bool)

    @_check_types.do
    def contextMenuEvent(self, event: QtGui.QContextMenuEvent) -> None:  # NOQA -- Qt override
        """
        Show the standard context menu with a "Scraper" submenu.

        The submenu finds the selected text in the Source tab, or asks for a selector
        for the element under the pointer: its text (this one or every similar one),
        its link or its image. The pointer position is divided by the zoom factor to
        get CSS pixels.

        :param event: The context menu event.
        :type event: :class:`~PySide6.QtGui.QContextMenuEvent`
        """

        request = self.lastContextMenuRequest()
        menu = self.createStandardContextMenu()
        menu.addSeparator()

        scraper = menu.addMenu('Scraper')
        selected = request.selectedText().strip()
        position = QtCore.QPoint(round(request.position().x() / self.zoomFactor()),
                                 round(request.position().y() / self.zoomFactor()))

        show = scraper.addAction('Show the selected text in Source')
        show.setEnabled(bool(selected))
        show.triggered.connect(lambda: self.showInSourceRequested.emit(selected))

        scraper.addSeparator()
        text = scraper.addAction('Selector for this element - its text')
        text.triggered.connect(lambda: self.pickRequested.emit(position, 'text', False))
        similar = scraper.addAction('Selector for every similar element - their text')
        similar.triggered.connect(lambda: self.pickRequested.emit(position, 'text', True))

        link = scraper.addAction('Selector for this element - its link (href)')
        link.setEnabled(not request.linkUrl().isEmpty())
        link.triggered.connect(lambda: self.pickRequested.emit(position, 'href', False))

        image = scraper.addAction('Selector for this element - its image (src)')
        image.setEnabled(not request.mediaUrl().isEmpty())
        image.triggered.connect(lambda: self.pickRequested.emit(position, 'src', False))

        menu.exec(event.globalPos())


class BrowserWidget(QtWidgets.QWidget):
    """
    The browser: address bar, page view and page source controls.

    Public signals:

    * requestCaptured: A fetch / XHR call finished
                       (:class:`~harness_designer.scraping.capture_model.CapturedRequest`).
    * pageLoaded: A page finished loading (url, user agent).
    * sourceReady: The page source arrived (url, text, rendered).
    * showInSourceRequested: Find this text in the Source tab (``str``).
    * elementPicked: A selector was built for an element (pick dict, what to read,
                     every similar).
    * messageRaised: Something the user should be told (``str``).
    """

    requestCaptured = QtCore.Signal(object)
    pageLoaded = QtCore.Signal(str, str)
    sourceReady = QtCore.Signal(str, str, bool)
    showInSourceRequested = QtCore.Signal(str)
    elementPicked = QtCore.Signal(object, str, bool)
    messageRaised = QtCore.Signal(str)

    @_check_types.do
    def __init__(self, storage_path: str | None = None, parent: QtWidgets.QWidget | None = None):
        """
        Build the profile, the page, the capture channel and the controls.

        :param storage_path: Folder for cookies and cache, so logins survive between
                             sessions. ``None`` browses privately: nothing is kept.
        :type storage_path: str | None

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None
        """

        super().__init__(parent)

        self._profile = self._make_profile(storage_path)
        self._page = _ScraperPage(self._profile, self)
        self._view = _ScraperView(self)
        self._view.setPage(self._page)

        self._bridge = _capture_bridge.CaptureBridge(self)
        self._channel = QtWebChannel.QWebChannel(self)
        self._channel.registerObject(_capture_hook.BRIDGE_NAME, self._bridge)
        self._page.setWebChannel(self._channel)
        self._install_scripts()

        self._back = QtWidgets.QToolButton(self)
        self._forward = QtWidgets.QToolButton(self)
        self._reload = QtWidgets.QToolButton(self)
        self._address = QtWidgets.QLineEdit(self)
        self._address.setPlaceholderText('Address')
        self._go = QtWidgets.QPushButton('Go', self)
        self._progress = QtWidgets.QProgressBar(self)
        self._progress.setMaximumHeight(3)
        self._progress.setTextVisible(False)

        style = self.style()
        self._back.setIcon(style.standardIcon(QtWidgets.QStyle.StandardPixmap.SP_ArrowBack))
        self._forward.setIcon(style.standardIcon(QtWidgets.QStyle.StandardPixmap.SP_ArrowForward))
        self._reload.setIcon(style.standardIcon(QtWidgets.QStyle.StandardPixmap.SP_BrowserReload))
        self._back.setToolTip('Back')
        self._forward.setToolTip('Forward')
        self._reload.setToolTip('Reload')

        self._as_served = QtWidgets.QRadioButton('As served', self)
        self._rendered = QtWidgets.QRadioButton('Rendered DOM', self)
        self._as_served.setChecked(True)
        self._as_served.setToolTip('The HTML the server sends -- what a script using requests receives.')
        self._rendered.setToolTip('The page after JavaScript has run -- what you see in the browser.')
        self._refresh = QtWidgets.QPushButton('Refresh source', self)
        self._auto = QtWidgets.QCheckBox('after each page load', self)
        self._auto.setChecked(True)

        bar = QtWidgets.QHBoxLayout()
        for widget in (self._back, self._forward, self._reload):
            bar.addWidget(widget)
        bar.addWidget(self._address, 1)
        bar.addWidget(self._go)

        source_bar = QtWidgets.QHBoxLayout()
        source_bar.addWidget(QtWidgets.QLabel('Source:', self))
        source_bar.addWidget(self._as_served)
        source_bar.addWidget(self._rendered)
        source_bar.addWidget(self._refresh)
        source_bar.addWidget(self._auto)
        source_bar.addStretch(1)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addLayout(bar)
        layout.addWidget(self._progress)
        layout.addWidget(self._view, 1)
        layout.addLayout(source_bar)

        self._connect()

    # -- public ------------------------------------------------------------

    @_check_types.do
    def load(self, text: str) -> None:
        """
        Go to what was typed in the address bar.

        Emits ``messageRaised`` when the text cannot be turned into an address.

        :param text: The typed text.
        :type text: str
        """

        url = _url_input.normalize_url(text)
        if not url:
            self.messageRaised.emit('That is not an address the browser can open.')
            return

        self._view.load(QtCore.QUrl(url))

    @_check_types.do
    def current_url(self) -> str:
        """
        The address of the page being shown.

        :returns: The address.
        :rtype: str
        """

        return self._view.url().toString()

    @_check_types.do
    def user_agent(self) -> str:
        """
        The user agent the browser profile sends.

        :returns: The user agent string.
        :rtype: str
        """

        return self._profile.httpUserAgent()

    @_check_types.do
    def page(self) -> QtWebEngineCore.QWebEnginePage:
        """
        The web page shown in the view.

        :returns: The page.
        :rtype: :class:`~PySide6.QtWebEngineCore.QWebEnginePage`
        """

        return self._page

    @_check_types.do
    def request_source(self) -> None:
        """
        Fetch the page source in the chosen mode.

        "Rendered DOM" reads the live document; "As served" asks the injected page
        script to download the page again. The result arrives through the
        ``sourceReady`` signal. Only pages loaded over http or https are supported.
        """

        url = self._view.url().toString()
        if not url.startswith(('http://', 'https://')):
            self.messageRaised.emit('The source can only be shown for pages loaded over http or https.')
            return

        if self._rendered.isChecked():
            self._page.toHtml(lambda text: self.sourceReady.emit(url, text, True))
            return

        self._page.runJavaScript(
            'window.__hdPageSource ? window.__hdPageSource() : false', self._served_started)

    @_check_types.do
    def shutdown(self) -> None:
        """
        Release the page before the profile it uses.

        QtWebEngine warns, and may misbehave, when a profile goes first. The view is
        stopped and given an empty page, then the scraper page and the profile are
        scheduled for deletion.
        """

        self._view.stop()
        self._view.setPage(QtWebEngineCore.QWebEnginePage(self))
        self._page.deleteLater()
        self._profile.deleteLater()

    # -- setup -------------------------------------------------------------

    @_check_types.do
    def _make_profile(self, storage_path: str | None) -> QtWebEngineCore.QWebEngineProfile:
        """
        Create the browser profile.

        With a folder the profile keeps cookies and cache there; without one it is
        off the record. In both cases the QtWebEngine token is removed from the user
        agent and downloads are routed to :func:`_refuse_download`.

        :param storage_path: Folder for cookies and cache (created if needed), or
                             ``None``.
        :type storage_path: str | None

        :returns: The configured profile.
        :rtype: :class:`~PySide6.QtWebEngineCore.QWebEngineProfile`
        """

        if storage_path is None:
            profile = QtWebEngineCore.QWebEngineProfile(self)
        else:
            os.makedirs(storage_path, exist_ok=True)
            profile = QtWebEngineCore.QWebEngineProfile('scraper', self)
            profile.setPersistentStoragePath(storage_path)
            profile.setCachePath(os.path.join(storage_path, 'cache'))
            profile.setPersistentCookiesPolicy(
                QtWebEngineCore.QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies)

        profile.setHttpUserAgent(clean_user_agent(profile.httpUserAgent()))
        profile.downloadRequested.connect(self._refuse_download)
        return profile

    @_check_types.do
    def _install_scripts(self) -> None:
        """
        Inject ``qwebchannel.js`` and the capture hook into every page.

        Both run in the page's main world, in every frame, as soon as the document is
        created.

        :raises RuntimeError: ``qwebchannel.js`` is missing from the PySide6 install.
        """

        resource = QtCore.QFile(_QWEBCHANNEL_RESOURCE)
        if not resource.open(QtCore.QIODevice.OpenModeFlag.ReadOnly):
            raise RuntimeError('QtWebChannel\'s qwebchannel.js is missing from this PySide6 install')

        channel_source = bytes(resource.readAll()).decode('utf-8')
        resource.close()

        for name, source in (('hd-qwebchannel', channel_source), ('hd-capture', _capture_hook.hook_source())):
            script = QtWebEngineCore.QWebEngineScript()
            script.setName(name)
            script.setSourceCode(source)
            script.setInjectionPoint(QtWebEngineCore.QWebEngineScript.InjectionPoint.DocumentCreation)
            script.setWorldId(QtWebEngineCore.QWebEngineScript.ScriptWorldId.MainWorld)
            script.setRunsOnSubFrames(True)
            self._page.scripts().insert(script)

    @_check_types.do
    def _connect(self) -> None:
        """
        Connect the controls, the view, the page and the capture bridge.
        """

        self._back.clicked.connect(self._view.back)
        self._forward.clicked.connect(self._view.forward)
        self._reload.clicked.connect(self._reload_or_stop)
        self._go.clicked.connect(lambda: self.load(self._address.text()))
        self._address.returnPressed.connect(lambda: self.load(self._address.text()))
        self._refresh.clicked.connect(self.request_source)

        self._view.urlChanged.connect(lambda url: self._address.setText(url.toString()))
        self._view.loadStarted.connect(self._load_started)
        self._view.loadProgress.connect(self._progress.setValue)
        self._view.loadFinished.connect(self._load_finished)
        self._view.showInSourceRequested.connect(self.showInSourceRequested.emit)
        self._view.pickRequested.connect(self._pick)
        self._page.openRequested.connect(self._view.load)

        self._bridge.captured.connect(self.requestCaptured.emit)
        self._bridge.pageSourceReceived.connect(self._served_received)

        self._view.urlChanged.connect(self._update_buttons)
        self._update_buttons()

    # -- slots -------------------------------------------------------------

    @_check_types.do
    def _reload_or_stop(self) -> None:
        """
        Handle the reload button: stop a load in progress, otherwise reload.

        A load counts as in progress when the progress bar is neither 0 nor 100.
        """

        if self._progress.value() not in (0, 100):
            self._view.stop()
        else:
            self._view.reload()

    @_check_types.do
    def _load_started(self) -> None:
        """
        Turn the reload button into a stop button while a page loads.
        """

        self._reload.setIcon(self.style().standardIcon(QtWidgets.QStyle.StandardPixmap.SP_BrowserStop))
        self._reload.setToolTip('Stop')

    @_check_types.do
    def _load_finished(self, ok: bool) -> None:
        """
        Restore the reload button and report the loaded page.

        A failed load raises a message. A successful one emits ``pageLoaded`` and,
        when "after each page load" is ticked, fetches the page source.

        :param ok: ``False`` when the page could not be loaded.
        :type ok: bool
        """

        self._reload.setIcon(self.style().standardIcon(QtWidgets.QStyle.StandardPixmap.SP_BrowserReload))
        self._reload.setToolTip('Reload')
        self._progress.setValue(100)
        self._update_buttons()

        if not ok:
            self.messageRaised.emit(f'The page could not be loaded: {shorten_url(self._view.url().toString())}')
            return

        self.pageLoaded.emit(self._view.url().toString(), self._profile.httpUserAgent())
        if self._auto.isChecked():
            self.request_source()

    @_check_types.do
    def _update_buttons(self, *_args: tuple[Any]) -> None:
        """
        Enable the back and forward buttons according to the history.

        :param _args: Ignored signal arguments.
        :type _args: tuple[Any]
        """

        history = self._view.history()
        self._back.setEnabled(history.canGoBack())
        self._forward.setEnabled(history.canGoForward())

    @_check_types.do
    def _served_started(self, started) -> None:
        """
        Report a failure when the page could not start downloading its source.

        :param started: Result of the script; ``True`` when the download started.
        :type started: 
        """

        if started is not True:
            self.messageRaised.emit('The page is not ready to report its source yet - try again in a moment.')

    @_check_types.do
    def _served_received(self, url: str, text: str) -> None:
        """
        Pass on the source the page downloaded again, as served.

        An empty text raises a message instead of emitting ``sourceReady``.

        :param url: Address of the page.
        :type url: str

        :param text: The downloaded source.
        :type text: str
        """

        if not text:
            self.messageRaised.emit(f'The source of {shorten_url(url)} could not be downloaded.')
            return

        self.sourceReady.emit(url, text, False)

    @_check_types.do
    def _pick(self, position: QtCore.QPoint, what: str, every_similar: bool) -> None:
        """
        Run the element picking script at a position in the page.

        :param position: Click position in CSS pixels.
        :type position: :class:`~PySide6.QtCore.QPoint`

        :param what: What to read from the element: ``'text'``, ``'href'`` or
                     ``'src'``.
        :type what: str

        :param every_similar: ``True`` to select every similar element.
        :type every_similar: bool
        """

        script = _browser_pick.pick_script(position.x(), position.y())
        self._page.runJavaScript(script, lambda answer: self._picked(answer, what, every_similar))

    @_check_types.do
    def _picked(self, answer, what: str, every_similar: bool) -> None:
        """
        Validate the picking script's answer and announce the element.

        :param answer: What the script returned; untrusted data from the page.
        :type answer: 

        :param what: What to read from the element: ``'text'``, ``'href'`` or
                     ``'src'``.
        :type what: str

        :param every_similar: ``True`` to select every similar element.
        :type every_similar: bool
        """

        pick = _browser_pick.parse_pick(answer)
        if pick is None:
            self.messageRaised.emit('No element was found under the pointer.')
            return

        self.elementPicked.emit(pick, what, every_similar)

    @_check_types.do
    def _refuse_download(self, download: QtWebEngineCore.QWebEngineDownloadRequest) -> None:
        """
        Cancel a download the page started and tell the user.

        :param download: The download request.
        :type download: :class:`~PySide6.QtWebEngineCore.QWebEngineDownloadRequest`
        """

        download.cancel()
        self.messageRaised.emit('Downloads are not supported in the scraper browser.')
