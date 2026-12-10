# © 2025-2026 Kevin G. Schlosser

"""The list of parts related to the ones looked up, to pick more parts to add."""

from typing import Any

from PySide6 import QtWidgets
from PySide6 import QtCore

from . import part_types as _part_types
from ....plugins import scraper as _scraper
from .... import check_types as _check_types


_NUMBER = 0
_TYPE = 1
_RELATION = 2
_FOUND_WITH = 3
_STATUS = 4
_DESCRIPTION = 5

STATUS_NEW = 'Not in database'
STATUS_QUEUED = 'Waiting to be added'
STATUS_ADDED = 'Added'
STATUS_NOT_FOUND = 'Not found'


class AssociatedPanel(QtWidgets.QWidget):
    #: the user wants these part numbers added
    queueRequested = QtCore.Signal(list)
    #: the user wants to see a part's page
    openRequested = QtCore.Signal(str)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        super().__init__(parent)

        self._items: dict[str, QtWidgets.QTreeWidgetItem] = {}

        layout = QtWidgets.QVBoxLayout(self)

        self.tree = QtWidgets.QTreeWidget(self)
        self.tree.setHeaderLabels(['Part Number', 'Type', 'Relation', 'Listed With', 'Status', 'Description'])
        self.tree.setRootIsDecorated(False)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(_NUMBER, QtCore.Qt.SortOrder.AscendingOrder)
        layout.addWidget(self.tree, 1)

        buttons = QtWidgets.QHBoxLayout()

        for text, slot in (('Check All New', self._on_check_all),
                           ('Add Checked Parts', self._on_add),
                           ('Show Page', self._on_open)):
            button = QtWidgets.QPushButton(text, self)
            button.setAutoDefault(False)
            button.clicked.connect(slot)
            buttons.addWidget(button)

        buttons.addStretch(1)
        layout.addLayout(buttons)

    @_check_types.do
    def new_count(self) -> int:
        return sum(1 for item in self._items.values() if item.text(_STATUS) == STATUS_NEW)

    @_check_types.do
    def merge(self, parts: list[_scraper.AssociatedPart], found_with: str, existing: dict[str, str]) -> None:
        """Add the parts that are not listed yet. ``existing`` maps part numbers in the catalog to their table."""
        for part in parts:
            if part.part_number in self._items:
                continue

            table = existing.get(part.part_number, part.table)

            if table in _part_types.PART_TYPES:
                type_label = _part_types.PART_TYPES[table].label
            else:
                type_label = ''

            if part.part_number in existing:
                status = 'In database'
            else:
                status = STATUS_NEW

            item = QtWidgets.QTreeWidgetItem(
                [part.part_number, type_label, part.relation, found_with, status, part.description])

            if status == STATUS_NEW:
                item.setCheckState(_NUMBER, QtCore.Qt.CheckState.Unchecked)

            self._items[part.part_number] = item
            self.tree.addTopLevelItem(item)

        for column in range(_DESCRIPTION):
            self.tree.resizeColumnToContents(column)

    @_check_types.do
    def set_status(self, part_number: str, status: str) -> None:
        item = self._items.get(part_number)

        if item is None:
            return

        item.setText(_STATUS, status)

        if status in (STATUS_ADDED, STATUS_QUEUED):
            item.setData(_NUMBER, QtCore.Qt.ItemDataRole.CheckStateRole, None)

    @_check_types.do
    def _on_check_all(self, *_: tuple[Any]) -> None:
        for item in self._items.values():
            if item.text(_STATUS) == STATUS_NEW:
                item.setCheckState(_NUMBER, QtCore.Qt.CheckState.Checked)

    @_check_types.do
    def _on_add(self, *_: tuple[Any]) -> None:
        numbers = [number for number, item in self._items.items()
                   if item.text(_STATUS) == STATUS_NEW and item.checkState(_NUMBER) == QtCore.Qt.CheckState.Checked]

        if numbers:
            self.queueRequested.emit(sorted(numbers))

    @_check_types.do
    def _on_open(self, *_: tuple[Any]) -> None:
        item = self.tree.currentItem()

        if item is not None:
            self.openRequested.emit(item.text(_NUMBER))
