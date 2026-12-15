# © 2025-2026 Kevin G. Schlosser

"""About dialog: application info, update check, and third-party package credits."""

import os
import sys
import platform
import importlib.metadata as _importlib_metadata
from typing import TYPE_CHECKING

import requests
import requests.exceptions

from PySide6 import QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui

from . import dialog_base as _dialog_base
from ... import __version__ as _version
from ... import check_types as _check_types

if TYPE_CHECKING:
    from ... import ui as _ui


_RELEASES_URL = (
    'https://api.github.com/repos/HarnessDesigner/HarnessDesigner/releases/latest')
_HOMEPAGE_URL = 'https://github.com/HarnessDesigner/HarnessDesigner'

_LICENSE_FILENAMES = frozenset([
    'LICENSE', 'LICENSE.txt', 'LICENSE.md', 'LICENSE.rst',
    'LICENCE', 'LICENCE.txt', 'LICENCE.md',
    'COPYING', 'COPYING.txt', 'COPYING.rst',
    'NOTICE', 'NOTICE.txt',
])

# The PySide6 installed with the app is our own 3.14t build (pyside6 /
# shiboken6, see builder/scripts/pyside_release.py); it is shown the same text
# as upstream's. PySide6's PyPI wheels (pyside6 / pyside6-essentials /
# pyside6-addons / shiboken6) declare "License: LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only"
# in their own dist-info metadata, but the only file they actually ship under
# License-File is a commercial-license referral notice (not the LGPLv3/GPLv3
# text) -- and that file's bare name, "LicenseRef-Qt-Commercial.txt", isn't
# in _LICENSE_FILENAMES anyway, so _dist_license_text() falls through to the
# bare SPDX expression string for these packages. Since this project chooses
# the LGPL-3.0-only branch of that expression, LGPLv3 section 4(b) requires
# accompanying the combined work with the actual LGPLv3 and GPLv3 text --
# this project supplies that text itself (harness_designer/licenses/) rather
# than relying on PySide6's own wheel to provide it.
_QT_FAMILY_DISTRIBUTIONS = frozenset([
    'pyside6', 'pyside6-essentials', 'pyside6-addons', 'shiboken6',
])

_LICENSES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), 'licenses')


class _PackageInfo:
    """
    Credit information for one package shown in the about dialog.

    The package is an installed distribution, or the Python interpreter itself.
    """

    @_check_types.do
    def __init__(self, name: str, version: str, summary: str,
                 author: str, homepage: str, license_text: str):
        """
        Store the information about one package.

        :param name: Package name.
        :type name: str

        :param version: Version string.
        :type version: str

        :param summary: One line description.
        :type summary: str

        :param author: Author name or email address.
        :type author: str

        :param homepage: Project URL, empty when unknown.
        :type homepage: str

        :param license_text: Full license text, or the best description available.
        :type license_text: str
        """

        self.name = name
        self.version = version
        self.summary = summary
        self.author = author
        self.homepage = homepage
        self.license_text = license_text


@_check_types.do
def _dist_license_text(dist: _importlib_metadata.Distribution) -> str:
    """
    Get the license text of an installed distribution.

    The first non-empty bundled license file of the distribution is used, then the
    ``License`` metadata field, then a message saying that no license information
    was found.

    :param dist: The installed distribution.
    :type dist: importlib.metadata.Distribution

    :returns: The license text.
    :rtype: str
    """

    for f in dist.files or ():
        if f.name in _LICENSE_FILENAMES:
            try:
                text = dist.locate_file(f).read_text(encoding='utf-8', errors='replace')
            except (OSError, AttributeError):
                continue
            if text:
                return text

    license_field = (dist.metadata.get('License') or '').strip()
    if license_field and license_field.upper() != 'UNKNOWN':
        return license_field

    return 'No license information was found for this package.'


@_check_types.do
def _read_license_file(filename: str) -> str:
    """
    Read one of this project's bundled license texts.

    The files live in ``harness_designer/licenses/``.

    :param filename: Name of the file in the licenses directory.
    :type filename: str

    :returns: The file's text, or a note that the file was not found.
    :rtype: str
    """

    try:
        with open(os.path.join(_LICENSES_DIR, filename), 'r', encoding='utf-8') as f:
            return f.read()
    except OSError:
        return f'[{filename} was not found alongside this application.]'


@_check_types.do
def _qt_license_text() -> str:
    """
    Build the license text shown for PySide6 and Qt.

    This is the LGPLv3 section 4(a)-(c) notice, followed by the actual LGPLv3 and
    GPLv3 text and PySide6's commercial-license referral notice. PySide6's own
    dist-info does not ship the LGPL or GPL text (see the comment on
    ``_QT_FAMILY_DISTRIBUTIONS`` above), so it is supplied directly here.

    :returns: The combined notice and license text.
    :rtype: str
    """

    notice = (
        'This application uses PySide6 and Shiboken6 (Qt for Python) with the\n'
        'Qt framework. These are a modified, unofficial build for free-threaded\n'
        'Python, maintained by HarnessDesigner; it is not provided, endorsed or\n'
        'supported by The Qt Company or the Qt Project. It is used here under\n'
        'the GNU Lesser General Public License, Version 3 (LGPLv3), dynamically\n'
        'linked as a separate, independently replaceable component -- it is not\n'
        'compiled into this application\'s own code. The Qt libraries are the\n'
        'unmodified official binaries. Some parts of the package, among them the\n'
        'Qt tools and some Qt modules, are under the GPLv3; the NOTICE.txt\n'
        'shipped with the package names them.\n\n'
        'Copyright (C) The Qt Company Ltd. and contributors.\n\n'
        'Source code, including the modifications:\n'
        '    https://github.com/HarnessDesigner/pyside-setup\n'
        'Qt source code:\n'
        '    https://download.qt.io/official_releases/qt/\n\n'
        'The full text of the LGPLv3 and the GPLv3 (which the LGPLv3 '
        'incorporates by\nreference) follows, along with the commercial-license '
        'referral notice\nshipped in PySide6\'s own package metadata.\n'
    )

    sep = '\n' + ('=' * 78) + '\n\n'

    return (
        notice
        + sep + _read_license_file('LGPLv3.txt')
        + sep + _read_license_file('GPLv3.txt')
        + sep + 'PySide6\'s own bundled notice:\n\n'
        + _read_license_file('Qt-Commercial-Reference.txt')
    )


@_check_types.do
def _dist_homepage(dist: _importlib_metadata.Distribution) -> str:
    """
    Get a project URL from a distribution's metadata, on a best-effort basis.

    The ``Home-page`` field is used when present, otherwise a URL taken from the
    ``Project-URL`` entries.

    :param dist: The installed distribution.
    :type dist: importlib.metadata.Distribution

    :returns: The URL, or an empty string when there is none.
    :rtype: str
    """

    meta = dist.metadata
    home = meta.get('Home-page')
    if home:
        return home

    entries = []

    for entry in meta.get_all('Project-URL') or ():
        label, _, url = entry.partition(',')
        entries.append((label.lower(), url.strip() or label.strip()))

    # a link labelled as the home page or the source is preferred to any other
    for label, url in entries:
        if url and ('home' in label or 'source' in label):
            return url

    return next((url for _, url in entries if url), '')


@_check_types.do
def _python_license_text() -> str:
    """
    Read the CPython license file.

    :returns: The text of ``LICENSE.txt`` under ``sys.prefix``, or the
              interpreter's copyright banner when it cannot be read.
    :rtype: str
    """

    candidate = os.path.join(sys.prefix, 'LICENSE.txt')
    try:
        with open(candidate, 'r', encoding='utf-8') as f:
            return f.read()
    except OSError:
        return sys.copyright


@_check_types.do
def _collect_packages() -> list[_PackageInfo]:
    """
    List every installed distribution plus the Python interpreter.

    Every third-party dependency is bundled into the compiled app alongside its
    ``*.dist-info`` directory (see ``builder/build.py`` ``_clean_dist``), so the
    same ``importlib.metadata`` lookup used here works identically in the dev
    environment and the frozen build. Each name is listed once, and the PySide6
    family gets the text from :func:`_qt_license_text`.

    :returns: The packages, sorted by name without regard to case.
    :rtype: list[_PackageInfo]
    """

    packages = []
    seen = set()

    for dist in _importlib_metadata.distributions():
        meta = dist.metadata
        name = meta.get('Name') or dist.name
        if not name:
            continue

        key = name.lower()
        if key in seen:
            continue
        seen.add(key)

        if key in _QT_FAMILY_DISTRIBUTIONS:
            license_text = _qt_license_text()
        else:
            license_text = _dist_license_text(dist)

        packages.append(_PackageInfo(
            name=name,
            version=dist.version or '',
            summary=meta.get('Summary') or '',
            author=meta.get('Author') or meta.get('Author-email') or '',
            homepage=_dist_homepage(dist),
            license_text=license_text,
        ))

    packages.append(_PackageInfo(
        name='Python',
        version=platform.python_version(),
        summary='The Python programming language interpreter.',
        author='Python Software Foundation',
        homepage='https://www.python.org',
        license_text=_python_license_text(),
    ))

    packages.sort(key=lambda p: p.name.lower())
    return packages


@_check_types.do
def _version_tuple(v: str) -> tuple[int, ...]:
    """
    Get the numeric parts of a version string.

    Only the leading digits of each dot separated part count, so any suffix is
    ignored. A part with no leading digits counts as 0.

    :param v: Version string, such as ``1.2.3``.
    :type v: str

    :returns: The numbers, for comparing versions.
    :rtype: tuple[int, ...]
    """

    parts = []
    for chunk in v.split('.'):
        digits = ''
        for ch in chunk:
            if not ch.isdigit():
                break
            digits += ch
        parts.append(int(digits) if digits else 0)

    return tuple(parts)


class _UpdateCheckWorker(QtCore.QThread):
    """
    A thread that fetches the latest GitHub release tag.

    Signals:

    * finished_check: Success flag, latest version (without a leading ``v``) and
                      error message. The unused string is empty.
    """

    finished_check: QtCore.SignalInstance = QtCore.Signal(bool, str, str)  # success, latest, error

    @_check_types.do
    def run(self) -> None:
        """
        Ask the GitHub releases API for the latest release.

        Emits ``finished_check`` with the result. Request errors and responses that are
        not valid JSON are reported as a failure.
        """

        try:
            resp = requests.get(
                _RELEASES_URL, timeout=8,
                headers={'Accept': 'application/vnd.github+json'})

            resp.raise_for_status()
            tag = resp.json().get('tag_name', '')
            self.finished_check.emit(True, tag.lstrip('v'), '')

        except (requests.exceptions.RequestException, ValueError) as err:
            self.finished_check.emit(False, '', str(err))


class AboutDialog(_dialog_base.BaseDialog):
    """
    The about box.

    A list of the credited packages is on the left. The right side shows the
    application information and update check, or the details and license of the
    selected package.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame"):
        """
        Collect the package information and build the dialog.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`
        """

        _dialog_base.BaseDialog.__init__(
            self, parent, 'About Harness Designer', size=(820, 560),
            button_ids=QtWidgets.QDialogButtonBox.StandardButton.Ok)

        self._update_worker: _UpdateCheckWorker | None = None
        self._packages = _collect_packages()

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal, self.panel)

        self._package_list = QtWidgets.QListWidget(splitter)
        self._package_list.setSelectionMode(
            QtWidgets.QListWidget.SelectionMode.SingleSelection)

        for pkg in self._packages:
            self._package_list.addItem(pkg.name)

        self._package_list.currentRowChanged.connect(self._on_package_selected)

        self._stack = QtWidgets.QStackedWidget(splitter)
        self._about_page = self._build_about_page()
        self._package_page = self._build_package_page()
        self._stack.addWidget(self._about_page)
        self._stack.addWidget(self._package_page)
        self._stack.setCurrentWidget(self._about_page)

        splitter.addWidget(self._package_list)
        splitter.addWidget(self._stack)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([220, 600])

        root = QtWidgets.QVBoxLayout(self.panel)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(splitter)

    # ------------------------------------------------------------------
    # About page
    # ------------------------------------------------------------------
    @_check_types.do
    def _build_about_page(self) -> QtWidgets.QWidget:
        """
        Build the default "about the software" page.

        :returns: The page, with the version, notices, homepage link and update check
                  button.
        :rtype: QtWidgets.QWidget
        """

        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setAlignment(
            QtCore.Qt.AlignmentFlag.AlignHCenter | QtCore.Qt.AlignmentFlag.AlignTop)

        layout.addSpacing(20)

        name_lbl = QtWidgets.QLabel('Harness Designer')
        font = name_lbl.font()
        font.setPointSize(font.pointSize() + 8)
        font.setBold(True)
        name_lbl.setFont(font)
        name_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(name_lbl)

        version_lbl = QtWidgets.QLabel(f'Version {_version.string}')
        version_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(version_lbl)

        desc_lbl = QtWidgets.QLabel('Wiring harness design software.')
        desc_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(desc_lbl)

        copyright_lbl = QtWidgets.QLabel('© 2025-2026 Kevin G. Schlosser')
        copyright_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(copyright_lbl)

        qt_notice_lbl = QtWidgets.QLabel(
            'Includes PySide6/Qt, © The Qt Company Ltd., used under the '
            'GNU Lesser General Public\nLicense v3 (LGPLv3) -- see the '
            '"PySide6" entry in the list at left for the full license text.')
        qt_notice_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        qt_notice_lbl.setWordWrap(True)
        layout.addWidget(qt_notice_lbl)

        link_lbl = QtWidgets.QLabel(f'<a href="{_HOMEPAGE_URL}">{_HOMEPAGE_URL}</a>')
        link_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        link_lbl.setOpenExternalLinks(True)
        link_lbl.setTextInteractionFlags(
            QtCore.Qt.TextInteractionFlag.TextBrowserInteraction)
        layout.addWidget(link_lbl)

        layout.addSpacing(20)

        self._update_btn = QtWidgets.QPushButton('Check for Updates')
        self._update_btn.setFixedWidth(180)
        self._update_btn.clicked.connect(self._on_check_updates)

        btn_row = QtWidgets.QHBoxLayout()
        btn_row.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        btn_row.addWidget(self._update_btn)
        layout.addLayout(btn_row)

        self._update_status_lbl = QtWidgets.QLabel('')
        self._update_status_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        self._update_status_lbl.setWordWrap(True)
        layout.addWidget(self._update_status_lbl)

        layout.addStretch(1)
        return page

    @_check_types.do
    def _on_check_updates(self) -> None:
        """
        Start a background check against the GitHub releases API.

        Nothing happens if a check is already running.
        """

        if self._update_worker is not None and self._update_worker.isRunning():
            return

        self._update_btn.setEnabled(False)
        self._update_status_lbl.setText('Checking for updates…')

        self._update_worker = _UpdateCheckWorker(self)
        self._update_worker.finished_check.connect(self._on_update_check_finished)
        self._update_worker.start()

    @_check_types.do
    def _on_update_check_finished(self, success: bool, latest: str, error: str) -> None:
        """
        Show the result of the background update check.

        :param success: Whether the release information was fetched.
        :type success: bool

        :param latest: Latest version, empty when there is none.
        :type latest: str

        :param error: Error message when the check failed.
        :type error: str
        """

        self._update_btn.setEnabled(True)

        if not success:
            self._update_status_lbl.setText(f'Update check failed: {error}')
            return

        if not latest:
            self._update_status_lbl.setText('No release information was found.')
            return

        if _version_tuple(latest) > _version_tuple(_version.string):
            self._update_status_lbl.setText(
                f'A new version is available: {latest} (you have {_version.string})')
        else:
            self._update_status_lbl.setText('You are running the latest version.')

    # ------------------------------------------------------------------
    # Package detail page
    # ------------------------------------------------------------------
    @_check_types.do
    def _build_package_page(self) -> QtWidgets.QWidget:
        """
        Build the page that shows a package's metadata and license.

        :returns: The page.
        :rtype: QtWidgets.QWidget
        """

        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)

        info_layout = QtWidgets.QVBoxLayout()
        info_layout.setAlignment(
            QtCore.Qt.AlignmentFlag.AlignHCenter | QtCore.Qt.AlignmentFlag.AlignTop)

        self._pkg_name_lbl = QtWidgets.QLabel()
        font = self._pkg_name_lbl.font()
        font.setPointSize(font.pointSize() + 4)
        font.setBold(True)
        self._pkg_name_lbl.setFont(font)
        self._pkg_name_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        info_layout.addWidget(self._pkg_name_lbl)

        self._pkg_version_lbl = QtWidgets.QLabel()
        self._pkg_version_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        info_layout.addWidget(self._pkg_version_lbl)

        self._pkg_summary_lbl = QtWidgets.QLabel()
        self._pkg_summary_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        self._pkg_summary_lbl.setWordWrap(True)
        info_layout.addWidget(self._pkg_summary_lbl)

        self._pkg_author_lbl = QtWidgets.QLabel()
        self._pkg_author_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        self._pkg_author_lbl.setWordWrap(True)
        info_layout.addWidget(self._pkg_author_lbl)

        self._pkg_homepage_lbl = QtWidgets.QLabel()
        self._pkg_homepage_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        self._pkg_homepage_lbl.setOpenExternalLinks(True)
        self._pkg_homepage_lbl.setTextInteractionFlags(
            QtCore.Qt.TextInteractionFlag.TextBrowserInteraction)
        info_layout.addWidget(self._pkg_homepage_lbl)

        layout.addLayout(info_layout)
        layout.addSpacing(10)
        layout.addWidget(QtWidgets.QLabel('License:'))

        self._pkg_license_txt = QtWidgets.QPlainTextEdit()
        self._pkg_license_txt.setReadOnly(True)
        mono = QtGui.QFont('Courier New', 9)
        mono.setStyleHint(QtGui.QFont.StyleHint.Monospace)
        self._pkg_license_txt.setFont(mono)
        layout.addWidget(self._pkg_license_txt, 1)

        return page

    @_check_types.do
    def _on_package_selected(self, row: int) -> None:
        """
        Fill the package page for the selected list entry.

        An index outside the package list shows the about page instead.

        :param row: Row selected in the package list.
        :type row: int
        """

        if row < 0 or row >= len(self._packages):
            self._stack.setCurrentWidget(self._about_page)
            return

        pkg = self._packages[row]
        self._pkg_name_lbl.setText(pkg.name)
        self._pkg_version_lbl.setText(f'Version {pkg.version}' if pkg.version else '')
        self._pkg_summary_lbl.setText(pkg.summary)
        self._pkg_author_lbl.setText(pkg.author)

        if pkg.homepage:
            self._pkg_homepage_lbl.setText(f'<a href="{pkg.homepage}">{pkg.homepage}</a>')
        else:
            self._pkg_homepage_lbl.setText('')

        self._pkg_license_txt.setPlainText(pkg.license_text)
        self._stack.setCurrentWidget(self._package_page)

    @_check_types.do
    def done(self, result: int) -> None:
        """
        Give a running update check up to 2 seconds to finish, then close.

        Every way of dismissing the dialog ends here.

        :param result: The dialog result code.
        :type result: int
        """

        if self._update_worker and self._update_worker.isRunning():
            self._update_worker.wait(2000)

        super().done(result)
