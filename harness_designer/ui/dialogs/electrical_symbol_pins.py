# © 2025-2026 Kevin G. Schlosser

"""
Dialog that places and names the connection points of a schematic symbol.
"""

from typing import TYPE_CHECKING

import math
import numpy as np

from PySide6 import QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui

from . import dialog_base as _dialog_base
from ...shapes import symbols as _symbols
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui


# How close, in pixels, a click has to be to take a pin or snap to a line end.
_REACH = 10.0


class PinCanvas(QtWidgets.QWidget):
    """
    The symbol, drawn from the triangles the renderer uses, with its pins.

    A click on empty space places a pin, on the end of a line when one is close
    (hold Alt to place it anywhere). A pin can be dragged.
    """

    placed = QtCore.Signal(float, float)
    picked = QtCore.Signal(int)
    moved = QtCore.Signal(int, float, float)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, mesh: np.ndarray, line_ends: list[tuple[float, float]]):
        """
        Keep the shape as one outline.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param mesh: The symbol's triangles.
        :type mesh: :class:`numpy.ndarray`

        :param line_ends: Where a click may snap to.
        :type line_ends: list[tuple[float, float]]
        """

        super().__init__(parent)

        self.setMinimumSize(500, 300)

        self._line_ends = line_ends
        self._dragged: int | None = None

        #: ``(x, z)`` of each pin, in the order of the list beside the canvas.
        self.points: list[tuple[float, float]] = []
        #: Index of the selected pin, or -1.
        self.current = -1

        self._shape = QtGui.QPainterPath()
        self._shape.setFillRule(QtCore.Qt.FillRule.WindingFill)

        for a, b, c in mesh.reshape(-1, 3, 2).tolist():
            self._shape.addPolygon(QtGui.QPolygonF(
                [QtCore.QPointF(*a), QtCore.QPointF(*b), QtCore.QPointF(*c), QtCore.QPointF(*a)]))

    @_check_types.do
    def _scale(self) -> float:
        """
        Pixels to one unit of the symbol.

        :returns: The factor that fits the symbol's box in the widget with a margin.
        :rtype: float
        """

        width, height = _symbols.USER_SIZE
        return min((self.width() - 40) / width, (self.height() - 40) / height)

    @_check_types.do
    def to_pixels(self, x: float, z: float) -> QtCore.QPointF:
        """
        Where a place on the symbol is on the widget.

        :param x: Across, from the centre.
        :type x: float

        :param z: Down, from the centre.
        :type z: float

        :returns: The widget position.
        :rtype: :class:`~PySide6.QtCore.QPointF`
        """

        scale = self._scale()
        return QtCore.QPointF(self.width() / 2.0 + x * scale, self.height() / 2.0 + z * scale)

    @_check_types.do
    def _to_symbol(self, position: QtCore.QPointF, free: bool) -> tuple[float, float]:
        """
        The place on the symbol a widget position stands for.

        :param position: Widget position.
        :type position: :class:`~PySide6.QtCore.QPointF`

        :param free: ``True`` to not snap to a line end.
        :type free: bool

        :returns: x, z, inside the symbol's box.
        :rtype: tuple[float, float]
        """

        scale = self._scale()
        x = (position.x() - self.width() / 2.0) / scale
        z = (position.y() - self.height() / 2.0) / scale

        if not free and self._line_ends:
            ex, ez = min(self._line_ends, key=lambda end: math.hypot(end[0] - x, end[1] - z))

            if math.hypot(ex - x, ez - z) * scale <= _REACH:
                return round(ex, 2), round(ez, 2)

        half_x = _symbols.USER_SIZE[0] / 2.0
        half_z = _symbols.USER_SIZE[1] / 2.0

        return round(min(max(x, -half_x), half_x), 2), round(min(max(z, -half_z), half_z), 2)

    @_check_types.do
    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Take the pin under the pointer, or place one.

        :param event: The mouse event.
        :type event: :class:`~PySide6.QtGui.QMouseEvent`
        """

        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return

        position = event.position()

        for index, (x, z) in enumerate(self.points):
            pin = self.to_pixels(x, z)

            if math.hypot(pin.x() - position.x(), pin.y() - position.y()) <= _REACH:
                self._dragged = index
                self.picked.emit(index)
                return

        free = bool(event.modifiers() & QtCore.Qt.KeyboardModifier.AltModifier)
        self.placed.emit(*self._to_symbol(position, free))

    @_check_types.do
    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Move the dragged pin.

        :param event: The mouse event.
        :type event: :class:`~PySide6.QtGui.QMouseEvent`
        """

        if self._dragged is None:
            return

        free = bool(event.modifiers() & QtCore.Qt.KeyboardModifier.AltModifier)
        self.moved.emit(self._dragged, *self._to_symbol(event.position(), free))

    @_check_types.do
    def mouseReleaseEvent(self, _: QtGui.QMouseEvent) -> None:
        """
        Let go of the dragged pin.
        """

        self._dragged = None

    @_check_types.do
    def paintEvent(self, _: QtGui.QPaintEvent) -> None:
        """
        Draw the symbol and its pins.
        """

        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QtGui.QColor(255, 255, 255))

        painter.save()
        painter.translate(self.width() / 2.0, self.height() / 2.0)
        painter.scale(self._scale(), self._scale())
        painter.fillPath(self._shape, QtGui.QColor(0, 0, 0))
        painter.restore()

        for index, (x, z) in enumerate(self.points):
            if index == self.current:
                colour = QtGui.QColor(30, 120, 255)
            else:
                colour = QtGui.QColor(220, 40, 40)

            painter.setPen(QtGui.QPen(colour, 2.0))
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.drawEllipse(self.to_pixels(x, z), 6.0, 6.0)


class ElectricalSymbolPinsDialog(_dialog_base.BaseDialog):
    """
    Place and name the connection points of a symbol.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame", name: str, mesh: np.ndarray,
                 line_ends: list[tuple[float, float]]):
        """
        Show the symbol with an empty list of pins.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`

        :param name: The symbol's name.
        :type name: str

        :param mesh: The symbol's triangles.
        :type mesh: :class:`numpy.ndarray`

        :param line_ends: Where a click may snap to.
        :type line_ends: list[tuple[float, float]]
        """

        super().__init__(parent, f'Connection Points: {name}', size=(820, 460))

        hint = QtWidgets.QLabel(
            'Click to place a connection point and type its name. Drag a point to move it.\n'
            'Clicks snap to the ends of lines; hold Alt to place a point anywhere.', self.panel)

        self.canvas = PinCanvas(self.panel, mesh, line_ends)
        self.names = QtWidgets.QListWidget(self.panel)
        self.names.setFixedWidth(180)
        remove = QtWidgets.QPushButton('Remove', self.panel)

        side = QtWidgets.QVBoxLayout()
        side.addWidget(self.names, 1)
        side.addWidget(remove)

        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.canvas, 1)
        row.addLayout(side)

        layout = QtWidgets.QVBoxLayout(self.panel)
        layout.addWidget(hint)
        layout.addLayout(row, 1)

        # Enter ends the typing of a name; it must not also close the dialog
        for button in [remove, *self.button_box.buttons()]:
            button.setAutoDefault(False)
            button.setDefault(False)

        self.canvas.placed.connect(self._on_placed)
        self.canvas.picked.connect(self.names.setCurrentRow)
        self.canvas.moved.connect(self._on_moved)
        self.names.currentRowChanged.connect(self._on_row)
        remove.clicked.connect(self._on_remove)

        delete = QtGui.QShortcut(QtGui.QKeySequence(QtGui.QKeySequence.StandardKey.Delete), self.names)
        delete.setContext(QtCore.Qt.ShortcutContext.WidgetShortcut)
        delete.activated.connect(self._on_remove)

    @_check_types.do
    def _on_placed(self, x: float, z: float) -> None:
        """
        Add a pin, numbered until it is named.

        :param x: Across, from the centre.
        :type x: float

        :param z: Down, from the centre.
        :type z: float
        """

        used = {self.names.item(i).text() for i in range(self.names.count())}
        number = 1

        while str(number) in used:
            number += 1

        item = QtWidgets.QListWidgetItem(str(number))
        item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsEditable)

        self.canvas.points.append((x, z))
        self.names.addItem(item)
        self.names.setCurrentItem(item)
        self.names.editItem(item)
        self.canvas.update()

    @_check_types.do
    def _on_moved(self, index: int, x: float, z: float) -> None:
        """
        Put a pin somewhere else.

        :param index: Which pin.
        :type index: int

        :param x: Across, from the centre.
        :type x: float

        :param z: Down, from the centre.
        :type z: float
        """

        self.canvas.points[index] = (x, z)
        self.canvas.update()

    @_check_types.do
    def _on_row(self, row: int) -> None:
        """
        Mark the selected pin on the symbol.

        :param row: The selected row, or -1.
        :type row: int
        """

        self.canvas.current = row
        self.canvas.update()

    @_check_types.do
    def _on_remove(self, *_: object) -> None:
        """
        Remove the selected pin.
        """

        row = self.names.currentRow()

        if row < 0:
            return

        del self.canvas.points[row]
        self.names.takeItem(row)
        self.canvas.current = self.names.currentRow()
        self.canvas.update()

    @_check_types.do
    def GetValue(self) -> list[tuple[str, float, float]]:
        """
        The connection points.

        :returns: ``(name, x, z)`` of each, from the centre of the symbol.
        :rtype: list[tuple[str, float, float]]
        """

        return [(self.names.item(i).text().strip(), x, z)
                for i, (x, z) in enumerate(self.canvas.points)]

    @_check_types.do
    def accept(self) -> None:
        """
        Close with OK, unless a pin's name is empty or used twice.
        """

        names = [name for name, _, _ in self.GetValue()]

        if '' in names or len(set(names)) != len(names):
            QtWidgets.QMessageBox.warning(
                self, 'Connection Points', 'Every connection point needs a name of its own.')
            return

        if not names:
            answer = QtWidgets.QMessageBox.question(
                self, 'Connection Points',
                'No connection points are placed, so no trace can join this symbol. Add it anyway?')

            if answer != QtWidgets.QMessageBox.StandardButton.Yes:
                return

        super().accept()
