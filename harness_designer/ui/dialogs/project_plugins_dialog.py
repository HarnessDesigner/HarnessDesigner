# © 2025-2026 Kevin G. Schlosser

"""File > Project Plugins...: the plugins the open project lists, and how each stands in this installation.

A new project lists every installed plugin. Here the user removes the ones the project does not use, adds installed
ones back, brings a listed version up to the installed one, and marks a plugin ``required`` (the project cannot be used
without it). Plugins are helpers by default: nothing stops a project opening because one is missing.
"""

from typing import TYPE_CHECKING

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from . import dialog_base as _dialog_base
from ... import check_types as _check_types
from ...plugins import project_plugins as _project_plugins


if TYPE_CHECKING:
    from ... import ui as _ui


_COLUMNS = ['Name', 'Listed version', 'Installed version', 'Status', 'Required']
_REQUIRED_COLUMN = 4


class _AddPluginsDialog(_dialog_base.BaseDialog):
    """
    The installed plugins the project does not list yet.

    The user picks any number of them.

    Public attributes:

    * list: The list of candidates.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame", candidates: list[_project_plugins.Listed]):
        """
        List the candidate plugins.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`

        :param candidates: Installed plugins the project does not list.
        :type candidates: list[:class:`~harness_designer.plugins.project_plugins.Listed`]
        """

        super().__init__(parent, 'Add Plugins', size=(520, 360))

        self._candidates = candidates
        self.list = QtWidgets.QListWidget(self.panel)
        self.list.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.addItems([f'{entry.name} {entry.version}' for entry in candidates])
        self.list.itemDoubleClicked.connect(lambda _item: self.accept())

        layout = QtWidgets.QVBoxLayout(self.panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.list)

    @_check_types.do
    def chosen(self) -> list[_project_plugins.Listed]:
        """
        Get the selected candidates.

        :returns: The selected plugins.
        :rtype: list[:class:`~harness_designer.plugins.project_plugins.Listed`]
        """

        return [self._candidates[self.list.row(item)] for item in self.list.selectedItems()]


class ProjectPluginsDialog(_dialog_base.BaseDialog):
    """
    Edit the list of plugins a project lists.

    :meth:`entries` is the edited list.

    Public attributes:

    * table: One row per listed plugin.
    * add_button: Adds installed plugins.
    * remove_button: Removes the selected entries.
    * update_button: Brings the selected entries to the installed version.
    * note: Explains what "Required" means.
    """

    @_check_types.do
    def __init__(
        self,
        parent: "_ui.MainFrame",
        entries: list[_project_plugins.Listed],
        containers: list,
        enabled: list[str]
    ):
        """
        Build the table of listed plugins and its buttons.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`

        :param entries: The plugins the project lists.
        :type entries: list[:class:`~harness_designer.plugins.project_plugins.Listed`]

        :param containers: The plugin manager's containers, one per installed plugin.
        :type containers: list[:class:`~harness_designer.plugins.PluginContainer`]

        :param enabled: Ids of the plugins that are turned on.
        :type enabled: list[str]
        """

        super().__init__(parent, 'Project Plugins', size=(860, 460))

        self._entries = list(entries)
        self._containers = containers
        self._enabled = enabled

        self.table = QtWidgets.QTableWidget(self.panel)
        self.table.setColumnCount(len(_COLUMNS))
        self.table.setHorizontalHeaderLabels(_COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)

        self.add_button = QtWidgets.QPushButton('Add...', self.panel)
        self.remove_button = QtWidgets.QPushButton('Remove', self.panel)
        self.update_button = QtWidgets.QPushButton('Use installed version', self.panel)

        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.remove_button)
        buttons.addWidget(self.update_button)
        buttons.addStretch(1)

        self.note = QtWidgets.QLabel(
            'Plugins are helpers: the project opens without them. A plugin marked Required is reported when it is '
            'not usable.', self.panel)
        self.note.setWordWrap(True)

        layout = QtWidgets.QVBoxLayout(self.panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(buttons)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.note)

        self.add_button.clicked.connect(self._on_add)
        self.remove_button.clicked.connect(self._on_remove)
        self.update_button.clicked.connect(self._on_use_installed)
        self.table.itemChanged.connect(self._on_item_changed)

        self._rebuild()

    @_check_types.do
    def entries(self) -> list[_project_plugins.Listed]:
        """
        Get the list as the user left it.

        :returns: A copy of the edited list.
        :rtype: list[:class:`~harness_designer.plugins.project_plugins.Listed`]
        """

        return list(self._entries)

    @_check_types.do
    def _statuses(self) -> list[_project_plugins.PluginStatus]:
        """
        Work out how each listed plugin stands in this installation.

        :returns: One status per entry.
        :rtype: list[:class:`~harness_designer.plugins.project_plugins.PluginStatus`]
        """

        return _project_plugins.evaluate(self._entries, self._containers, self._enabled)

    @_check_types.do
    def _rebuild(self) -> None:
        """
        Fill the table from the entries.

        Missing and failed plugins are shown in red.
        """

        self.table.blockSignals(True)
        statuses = self._statuses()
        self.table.setRowCount(len(statuses))
        red = QtGui.QBrush(QtGui.QColor('red'))

        for row, status in enumerate(statuses):
            entry = status.listed
            state = status.state.value

            if status.version_differs:
                state += ' (version differs)'

            cells = [entry.name, entry.version, status.installed_version or '', state]

            for column, text in enumerate(cells):
                item = QtWidgets.QTableWidgetItem(text)
                item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
                item.setData(QtCore.Qt.ItemDataRole.UserRole, entry.plugin_id)
                item.setToolTip(f'{entry.plugin_id}' + (f'\n{status.error}' if status.error else ''))

                if status.state is _project_plugins.State.MISSING or status.state is _project_plugins.State.ERROR:
                    item.setForeground(red)

                self.table.setItem(row, column, item)

            required = QtWidgets.QTableWidgetItem()
            required.setFlags(
                QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsUserCheckable |
                QtCore.Qt.ItemFlag.ItemIsSelectable)
            required.setCheckState(QtCore.Qt.CheckState.Checked if entry.required else QtCore.Qt.CheckState.Unchecked)
            required.setData(QtCore.Qt.ItemDataRole.UserRole, entry.plugin_id)
            self.table.setItem(row, _REQUIRED_COLUMN, required)

        for column in range(1, len(_COLUMNS)):
            self.table.resizeColumnToContents(column)

        self.table.blockSignals(False)

    @_check_types.do
    def _selected_ids(self) -> list[str]:
        """
        Get the ids of the selected rows.

        :returns: The plugin ids.
        :rtype: list[str]
        """

        ids = []

        for index in self.table.selectionModel().selectedRows():
            plugin_id = self.table.item(index.row(), 0).data(QtCore.Qt.ItemDataRole.UserRole)

            if plugin_id not in ids:
                ids.append(plugin_id)

        return ids

    @_check_types.do
    def _on_item_changed(self, item: QtWidgets.QTableWidgetItem) -> None:
        """
        Store a change of a Required check box in the entries.

        :param item: The changed table item.
        :type item: QtWidgets.QTableWidgetItem
        """

        if item.column() != _REQUIRED_COLUMN:
            return

        plugin_id = item.data(QtCore.Qt.ItemDataRole.UserRole)
        required = item.checkState() == QtCore.Qt.CheckState.Checked

        self._entries = [
            _project_plugins.Listed(entry.plugin_id, entry.name, entry.version, required)
            if entry.plugin_id == plugin_id else entry
            for entry in self._entries
        ]

    @_check_types.do
    def _on_add(self) -> None:
        """
        Let the user add installed plugins that are not listed.

        A message box says so when every installed plugin is already listed.
        """

        listed = {entry.plugin_id for entry in self._entries}
        candidates = [
            entry for entry in _project_plugins.installed(self._containers) if entry.plugin_id not in listed
        ]

        if not candidates:
            QtWidgets.QMessageBox.information(self, 'Add Plugins', 'Every installed plugin is already listed.')
            return

        dialog = _AddPluginsDialog(self.mainframe, candidates)

        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self._entries.extend(dialog.chosen())
            self._rebuild()

    @_check_types.do
    def _on_remove(self) -> None:
        """
        Remove the selected entries from the list.
        """

        gone = self._selected_ids()

        if gone:
            self._entries = [entry for entry in self._entries if entry.plugin_id not in gone]
            self._rebuild()

    @_check_types.do
    def _on_use_installed(self) -> None:
        """
        Bring the selected entries to the name and version that are installed.

        Entries whose plugin is not installed are left as they are.
        """

        chosen = self._selected_ids()
        installed = {entry.plugin_id: entry for entry in _project_plugins.installed(self._containers)}
        updated = []

        for entry in self._entries:
            now = installed.get(entry.plugin_id)

            if entry.plugin_id in chosen and now is not None:
                entry = _project_plugins.Listed(entry.plugin_id, now.name, now.version, entry.required)

            updated.append(entry)

        self._entries = updated
        self._rebuild()


@_check_types.do
def edit_project_plugins(mainframe: "_ui.MainFrame") -> bool:
    """
    Run the "Project Plugins..." action for the open project.

    The list is saved only when it changed. A message box says so when no project
    is open.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.MainFrame`

    :returns: ``True`` when the list was changed and saved.
    :rtype: bool
    """

    from ...handlers import project_plugins_handler as _handler  # NOQA -- avoid a cycle at import time

    if getattr(mainframe, '_project', None) is None:
        QtWidgets.QMessageBox.information(mainframe, 'Project Plugins', 'No project is open.')
        return False

    ptables = mainframe.project_db
    manager = mainframe.plugin_host.manager
    before = _handler.listed(ptables)
    dialog = ProjectPluginsDialog(mainframe, before, manager.containers(), manager.enabled())

    try:
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return False

        after = dialog.entries()
    finally:
        dialog.deleteLater()

    if after == before:
        return False

    _handler.save(ptables, after)
    return True
