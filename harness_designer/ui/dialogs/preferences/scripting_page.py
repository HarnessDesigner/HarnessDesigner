# © 2025-2026 Kevin G. Schlosser

"""The Scripting page of the Preferences dialog: whether scripts may use the
libraries of the Pythons installed on this computer, and where to look."""

from typing import TYPE_CHECKING

import os
import threading

from PySide6 import QtCore
from PySide6 import QtWidgets

from . import fields as _fields
from . import page_base as _page_base
from ....scraping import external_python as _external_python
from .... import config as _config
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .... import ui as _ui


_POLL_MS = 100


class _Search(threading.Thread):
    """
    One search for Python installations, off the main thread.

    * locations: The extra folders searched.
    * found: The result, ``None`` until the search ends.
    """

    @_check_types.do
    def __init__(self, locations: list[str]):
        """
        Set up a search; call :meth:`start` to begin it.

        :param locations: Extra folders to search.
        :type locations: list[str]
        """

        super().__init__(name='python-search', daemon=True)

        self.locations = locations
        self.found: list[_external_python.Installation] | None = None

    @_check_types.do
    def run(self) -> None:
        """
        Search and keep the result.
        """

        try:
            self.found = _external_python.find_installations(self.locations)
        except Exception:  # NOQA
            self.found = []


class _LocationsGroup(QtWidgets.QGroupBox):
    """
    The extra folders to search, and a list of what a search finds.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None):
        """
        Build the group.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None
        """

        super().__init__('Python installations', parent)

        self._shown = list(_config.Config.scripting.extra_python_locations)
        self._search: _Search | None = None

        layout = QtWidgets.QVBoxLayout(self)

        label = QtWidgets.QLabel('Extra folders to search (a Python installation or a virtual environment):', self)
        label.setWordWrap(True)
        layout.addWidget(label)

        self._locations = QtWidgets.QListWidget(self)
        self._locations.addItems(self._shown)
        self._locations.setMaximumHeight(90)
        layout.addWidget(self._locations)

        buttons = QtWidgets.QHBoxLayout()
        add = QtWidgets.QPushButton('Add Folder...', self)
        add.clicked.connect(self._add_folder)
        remove = QtWidgets.QPushButton('Remove', self)
        remove.clicked.connect(self._remove_folder)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self._search_button = QtWidgets.QPushButton('Search Now', self)
        self._search_button.clicked.connect(self._start_search)

        search_row = QtWidgets.QHBoxLayout()
        search_row.addWidget(self._search_button)
        search_row.addStretch(1)
        layout.addLayout(search_row)

        self._results = QtWidgets.QPlainTextEdit(self)
        self._results.setReadOnly(True)
        self._results.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        self._results.setPlaceholderText('Press Search Now to see which installations are used.')
        layout.addWidget(self._results)

        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(_POLL_MS)
        self._timer.timeout.connect(self._check_search)

    @_check_types.do
    def _values(self) -> list[str]:
        """
        Return the folders in the list.

        :returns: The folders, in order.
        :rtype: list[str]
        """

        return [self._locations.item(row).text() for row in range(self._locations.count())]

    @_check_types.do
    def _add_folder(self, *_) -> None:
        """
        Ask for a folder and add it to the list.
        """

        folder = QtWidgets.QFileDialog.getExistingDirectory(self, 'Python folder')
        if not folder:
            return

        folder = os.path.normpath(folder)
        if folder not in self._values():
            self._locations.addItem(folder)

    @_check_types.do
    def _remove_folder(self, *_) -> None:
        """
        Remove the selected folder from the list.
        """

        row = self._locations.currentRow()
        if row >= 0:
            self._locations.takeItem(row)

    @_check_types.do
    def _start_search(self, *_) -> None:
        """
        Search with the folders as they are listed now.

        The next script run searches again too, so it picks up what this shows.
        """

        _external_python.forget()

        self._search_button.setEnabled(False)
        self._results.setPlainText('Searching...')

        self._search = _Search(self._values())
        self._search.start()
        self._timer.start()

    @_check_types.do
    def _check_search(self) -> None:
        """
        Show the result once the search has ended.
        """

        if self._search is None or self._search.found is None:
            return

        self._timer.stop()
        self._search_button.setEnabled(True)

        lines: list[str] = []
        for installation in self._search.found:
            version = '.'.join(str(part) for part in installation.version)
            lines.append(f'Python {version}  {installation.executable}')
            lines.extend(f'    {folder}' for folder in installation.site_packages)

        if not lines:
            lines.append(f'No Python {_external_python.version_name()} installation with libraries was found.')

        self._results.setPlainText('\n'.join(lines))
        self._search = None

    @_check_types.do
    def apply(self) -> list[str]:
        """
        Save the folders if they changed.

        :returns: Nothing needs a restart.
        :rtype: list[str]
        """

        values = self._values()
        if values != self._shown:
            _config.Config.scripting.extra_python_locations = values
            self._shown = list(values)

        return []


class ScriptingPage(_page_base.PreferencesPage):
    """
    Settings for the scripts run from the Script Editor.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None, mainframe: "_ui.MainFrame"):
        """
        Build the page.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param mainframe: The main window.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        super().__init__(parent, mainframe)

        version = _external_python.version_name()

        self.add_group('Libraries', [
            _fields.boolean('scripting', 'use_system_packages',
                            f'Use libraries from installed Python {version}')
        ])

        self.add_note(f'When this is on, a script can import the libraries installed in any Python {version} '
                      'on this computer. A library the application already includes is always used instead '
                      'of an installed one. Those libraries run inside the application, so turn this on only '
                      'if you trust what is installed. A library a script has imported stays loaded until the '
                      'application is restarted.')

        self.add_item(_LocationsGroup(self))
        self.finish()
