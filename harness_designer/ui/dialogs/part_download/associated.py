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
    """
    Checkable list of the parts related to the ones that were looked up.

    Each part number is listed once, with its type, relation, the part it was
    listed with, its status and its description.  Parts that are not in the
    catalog can be checked and queued to be added.

    * tree: The :class:`~PySide6.QtWidgets.QTreeWidget` showing the parts.

    Signals:

    * queueRequested: The user wants these part numbers added.  Emits a sorted
                      list.
    * openRequested: The user wants to see a part's page.  Emits the part
                     number.
    """

    #: the user wants these part numbers added
    queueRequested = QtCore.Signal(list)
    #: the user wants to see a part's page
    openRequested = QtCore.Signal(str)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the list and its buttons.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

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
        """
        Count the listed parts that are not in the database.

        :returns: Number of parts whose status is ``STATUS_NEW``.
        :rtype: int
        """

        return sum(1 for item in self._items.values() if item.text(_STATUS) == STATUS_NEW)

    @_check_types.do
    def merge(self, parts: list[_scraper.AssociatedPart], found_with: str, existing: dict[str, str]) -> None:
        """
        Add the parts that are not listed yet.

        A part that is already listed keeps its row unchanged.  New rows for
        parts that are not in the catalog get an unchecked check box.

        :param parts: Related parts from the provider.
        :type parts: list[:class:`~harness_designer.plugins.scraper.data.AssociatedPart`]

        :param found_with: Part number these parts are related to.
        :type found_with: str

        :param existing: Maps part numbers that are in the catalog to their
                         table.
        :type existing: dict[str, str]
        """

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
        """
        Change the status text of a listed part.

        The check box is removed once a part is added or waiting to be added.
        An unlisted part number is ignored.

        :param part_number: Part whose status changes.
        :type part_number: str

        :param status: New status text.
        :type status: str
        """

        item = self._items.get(part_number)

        if item is None:
            return

        item.setText(_STATUS, status)

        if status in (STATUS_ADDED, STATUS_QUEUED):
            item.setData(_NUMBER, QtCore.Qt.ItemDataRole.CheckStateRole, None)

    @_check_types.do
    def _on_check_all(self, *_: tuple[Any]) -> None:
        """
        Check every part that is not in the database.

        :param _: Signal arguments, not used.
        :type _: tuple[typing.Any]
        """

        for item in self._items.values():
            if item.text(_STATUS) == STATUS_NEW:
                item.setCheckState(_NUMBER, QtCore.Qt.CheckState.Checked)

    @_check_types.do
    def _on_add(self, *_: tuple[Any]) -> None:
        """
        Emit :attr:`queueRequested` with the checked new part numbers.

        Nothing is emitted when none is checked.

        :param _: Signal arguments, not used.
        :type _: tuple[typing.Any]
        """

        numbers = [number for number, item in self._items.items()
                   if item.text(_STATUS) == STATUS_NEW and item.checkState(_NUMBER) == QtCore.Qt.CheckState.Checked]

        if numbers:
            self.queueRequested.emit(sorted(numbers))

    @_check_types.do
    def _on_open(self, *_: tuple[Any]) -> None:
        """
        Emit :attr:`openRequested` for the current row.

        :param _: Signal arguments, not used.
        :type _: tuple[typing.Any]
        """

        item = self.tree.currentItem()

        if item is not None:
            self.openRequested.emit(item.text(_NUMBER))
