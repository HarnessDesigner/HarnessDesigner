# © 2025-2026 Kevin G. Schlosser

"""
The table of one layer: a row per wire and filler, dragged between tables.
"""

from typing import Any
import json

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from .. import qt_guard as _guard
from ... import check_types as _check_types


__all__ = ['LayerTable', 'DropZone', 'UNPLACED', 'MIME', 'encode_keys', 'decode_keys']


UNPLACED = -1  # the table of the wires that are in no layer
MIME = 'application/x-harness-designer-concentric'


@_check_types.do
def encode_keys(keys: list) -> QtCore.QMimeData:
    """
    Put dragged rows on the clipboard format of the editor.

    :param keys: Wire ids and ``('filler', layer)`` tuples.
    :type keys:  list

    :returns: The drag data.
    :rtype: :class:`PySide6.QtCore.QMimeData`
    """

    items = [['f', key[1]] if isinstance(key, tuple) else ['w', key.hex()] for key in keys]
    data = QtCore.QMimeData()
    data.setData(MIME, QtCore.QByteArray(json.dumps(items).encode('ascii')))
    return data


@_check_types.do
def decode_keys(data: QtCore.QMimeData) -> list:
    """
    Read dragged rows back.

    :param data: The drag data.
    :type data:  :class:`PySide6.QtCore.QMimeData`

    :returns: Wire ids and ``('filler', layer)`` tuples.
    :rtype: list
    """

    items = json.loads(bytes(data.data(MIME).data()).decode('ascii'))
    return [('filler', value) if kind == 'f' else bytes.fromhex(value) for kind, value in items]


class LayerTable(QtWidgets.QTableWidget):
    """
    The wires and fillers of one layer.
    """

    dropped = QtCore.Signal(object, int, int)  # list of keys, this layer, row
    picked = QtCore.Signal(object)
    menu_requested = QtCore.Signal(object, int, object)  # key or None, this layer, global position
    columns_requested = QtCore.Signal()

    @_check_types.do
    def __init__(self, layer: int, parent: QtWidgets.QWidget):
        """
        Create an empty table.

        :param layer: Layer index, or :data:`UNPLACED`.
        :type layer:  int

        :param parent: The parent widget.
        :type parent:  :class:`PySide6.QtWidgets.QWidget`
        """

        super().__init__(parent)

        self.layer = layer

        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.DragDrop)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.verticalHeader().setVisible(False)
        self.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_menu)
        header = self.horizontalHeader()
        header.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._on_header_menu)
        header.setStretchLastSection(True)
        self.itemSelectionChanged.connect(self._on_selection)

    @_check_types.do
    def fill(self, headers: list[str], rows: list[tuple]) -> None:
        """
        Show the rows of the layer.

        :param headers: Header texts, the position column first.
        :type headers:  list[str]

        :param rows: ``(key, [cell texts], fault text)`` per row.
        :type rows:  list[tuple]
        """

        self.blockSignals(True)
        self.clear()
        self.setColumnCount(len(headers))
        self.setHorizontalHeaderLabels(headers)
        self.setRowCount(len(rows))

        for row, (key, cells, fault) in enumerate(rows):
            for column, text in enumerate(cells):
                item = QtWidgets.QTableWidgetItem(text)
                item.setData(QtCore.Qt.ItemDataRole.UserRole, key)

                if fault:
                    item.setBackground(QtGui.QColor(215, 70, 60, 110))
                    item.setToolTip(fault)

                self.setItem(row, column, item)

        self.resizeColumnsToContents()
        self.blockSignals(False)
        self._fit_height()

    @_check_types.do
    def _fit_height(self) -> None:
        """
        Make the table exactly as tall as its rows, so that only the sheet scrolls.
        """

        height = self.horizontalHeader().sizeHint().height() + 2 * self.frameWidth()
        height += sum(self.rowHeight(row) for row in range(self.rowCount()))
        height += self.horizontalScrollBar().sizeHint().height()
        self.setFixedHeight(max(height, 64))

    @_check_types.do
    def select_key(self, key: Any) -> None:
        """
        Select the row of a key and clear every other selection.

        :param key: The key, or None.
        """

        self.blockSignals(True)
        self.clearSelection()

        for row in range(self.rowCount()):
            if self.item(row, 0).data(QtCore.Qt.ItemDataRole.UserRole) == key:
                self.selectRow(row)
                break

        self.blockSignals(False)

    @_check_types.do
    def selected_keys(self) -> list:
        """
        The keys of the selected rows.

        :returns: The keys, top to bottom.
        :rtype: list
        """

        rows = sorted({index.row() for index in self.selectedIndexes()})
        return [self.item(row, 0).data(QtCore.Qt.ItemDataRole.UserRole) for row in rows]

    @_guard.guarded
    @_check_types.do
    def _on_selection(self) -> None:
        """
        Report the picked row.
        """

        keys = self.selected_keys()

        if keys:
            self.picked.emit(keys[0])

    @_guard.guarded
    @_check_types.do
    def _on_menu(self, position: QtCore.QPoint) -> None:
        """
        Ask for the menu of a row.

        :param position: Position in the viewport.
        :type position:  :class:`PySide6.QtCore.QPoint`
        """

        item = self.itemAt(position)
        key = None

        if item is not None:
            key = item.data(QtCore.Qt.ItemDataRole.UserRole)

        self.menu_requested.emit(key, self.layer, self.viewport().mapToGlobal(position))

    @_guard.guarded
    @_check_types.do
    def _on_header_menu(self, position: QtCore.QPoint) -> None:
        """
        Offer "Edit columns" on a column header.

        :param position: Position in the header.
        :type position:  :class:`PySide6.QtCore.QPoint`
        """

        menu = QtWidgets.QMenu(self)
        edit = menu.addAction('Edit columns...')

        if menu.exec(self.horizontalHeader().mapToGlobal(position)) == edit:
            self.columns_requested.emit()

    @_guard.guarded
    @_check_types.do
    def mimeTypes(self) -> list[str]:
        """
        The drag format.

        :returns: The one format.
        :rtype: list[str]
        """

        return [MIME]

    @_guard.guarded
    @_check_types.do
    def mimeData(self, items: list) -> QtCore.QMimeData:
        """
        Describe the dragged rows.

        :param items: The dragged cells.
        :type items:  list

        :returns: The drag data.
        :rtype: :class:`PySide6.QtCore.QMimeData`
        """

        keys = []

        for item in items:
            key = item.data(QtCore.Qt.ItemDataRole.UserRole)

            if key not in keys:
                keys.append(key)

        return encode_keys(keys)

    @_guard.guarded
    @_check_types.do
    def dragEnterEvent(self, event: QtGui.QDragEnterEvent) -> None:
        """
        Take drags of the editor's own format.

        :param event: The drag event.
        :type event:  :class:`PySide6.QtGui.QDragEnterEvent`
        """

        if event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()

    @_guard.guarded
    @_check_types.do
    def dragMoveEvent(self, event: QtGui.QDragMoveEvent) -> None:
        """
        Take the drag anywhere over the table.

        :param event: The drag event.
        :type event:  :class:`PySide6.QtGui.QDragMoveEvent`
        """

        if event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()

    @_guard.guarded
    @_check_types.do
    def dropEvent(self, event: QtGui.QDropEvent) -> None:
        """
        Report a drop; the sheet moves the wires and fills the tables again.

        :param event: The drop event.
        :type event:  :class:`PySide6.QtGui.QDropEvent`
        """

        if not event.mimeData().hasFormat(MIME):
            return

        row = self.rowAt(int(event.position().y()))
        keys = decode_keys(event.mimeData())

        # Ignored as a Qt action so the source table does not take its rows out itself
        event.setDropAction(QtCore.Qt.DropAction.IgnoreAction)
        event.accept()

        if row < 0:
            row = self.rowCount()

        self.dropped.emit(keys, self.layer, row)


class DropZone(QtWidgets.QLabel):
    """
    Where wires are dropped to start a new outermost layer.
    """

    dropped = QtCore.Signal(object, int, int)  # list of keys, the new layer, 0

    @_check_types.do
    def __init__(self, layer: int, parent: QtWidgets.QWidget):
        """
        Create the zone.

        :param layer: Index the new layer gets.
        :type layer:  int

        :param parent: The parent widget.
        :type parent:  :class:`PySide6.QtWidgets.QWidget`
        """

        super().__init__('Drop wires here to start a new outer layer', parent)

        self.layer = layer

        self.setAcceptDrops(True)
        self.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.setMinimumHeight(48)
        self.setStyleSheet('border: 2px dashed palette(mid); border-radius: 6px;')

    @_guard.guarded
    @_check_types.do
    def dragEnterEvent(self, event: QtGui.QDragEnterEvent) -> None:
        """
        Take drags of the editor's own format.

        :param event: The drag event.
        :type event:  :class:`PySide6.QtGui.QDragEnterEvent`
        """

        if event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()

    @_guard.guarded
    @_check_types.do
    def dropEvent(self, event: QtGui.QDropEvent) -> None:
        """
        Report a drop.

        :param event: The drop event.
        :type event:  :class:`PySide6.QtGui.QDropEvent`
        """

        keys = decode_keys(event.mimeData())
        event.setDropAction(QtCore.Qt.DropAction.IgnoreAction)
        event.accept()
        self.dropped.emit(keys, self.layer, 0)
