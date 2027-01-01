# © 2025-2026 Kevin G. Schlosser

"""
The cross-section of one bundle, drawn and edited with the mouse.

Keys name what can be picked: a wire's id, or ``('filler', layer)``.
"""

from typing import Any
import dataclasses
import math

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from ..concentric_section import wire_painter as _wire_painter
from ...concentric import edit as _edit
from .. import qt_guard as _guard
from ... import check_types as _check_types


__all__ = ['SectionDrawing', 'SectionGraphic', 'NEW_LAYER']


NEW_LAYER = -2  # drop target outside the outermost layer
_MARGIN = 1.3  # room round the cable to drop a wire into a new layer
_RING_FILLS = (QtGui.QColor(128, 140, 160, 46), QtGui.QColor(128, 140, 160, 92))
_FAULT_COLOR = QtGui.QColor(225, 60, 50)
_PICK_COLOR = QtGui.QColor(255, 190, 0)
_FOCUS_COLOR = QtGui.QColor(70, 150, 255)


@dataclasses.dataclass
class SectionDrawing:
    """
    Everything the graphic draws, in millimetres with the bundle axis at the origin.

    Attributes:

    * infos: The measurements of each layer, core first.
    * places: Wire id to ``(x, y)``.
    * diameters: Wire id to outer diameter.
    * cables: Wire id to the :class:`~harness_designer.ui.concentric_section.section_model.CableSpec` that draws it.
    * names: Wire id to the short text drawn on it.
    * layer_of: Wire id to layer index.
    * fillers: ``(layer, x, y, diameter)`` of every filler.
    * faulty_wires: Wires to ring in red.
    * faulty_layers: Layers to outline in red.
    * cover: Largest diameter the bundle cover takes.
    """

    infos: list = dataclasses.field(default_factory=list)
    places: dict = dataclasses.field(default_factory=dict)
    diameters: dict = dataclasses.field(default_factory=dict)
    cables: dict = dataclasses.field(default_factory=dict)
    names: dict = dataclasses.field(default_factory=dict)
    layer_of: dict = dataclasses.field(default_factory=dict)
    fillers: list = dataclasses.field(default_factory=list)
    faulty_wires: set = dataclasses.field(default_factory=set)
    faulty_layers: set = dataclasses.field(default_factory=set)
    cover: float = 0.0


class SectionGraphic(QtWidgets.QWidget):
    """
    Draws a section; wires are picked by clicking and moved by dragging.
    """

    picked = QtCore.Signal(object)  # key, or None
    layer_picked = QtCore.Signal(int)
    moved = QtCore.Signal(object, int, int)  # list of keys, target layer (NEW_LAYER), position in it
    menu_requested = QtCore.Signal(object, int, object)  # key or None, layer or NEW_LAYER, global position

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Create an empty graphic.

        :param parent: The parent widget.
        :type parent:  :class:`PySide6.QtWidgets.QWidget`
        """

        super().__init__(parent)

        self.setMinimumSize(320, 320)
        self.setMouseTracking(True)

        self._drawing = SectionDrawing()
        self._picked = None
        self._focus = -1
        self._press = None
        self._drag_at = None

    @_check_types.do
    def set_drawing(self, drawing: SectionDrawing) -> None:
        """
        Show a section.

        :param drawing: What to draw.
        :type drawing:  :class:`SectionDrawing`
        """

        self._drawing = drawing
        self._press = None
        self._drag_at = None

        if self._focus >= len(drawing.infos):
            self._focus = -1

        self.update()

    @_check_types.do
    def set_picked(self, key: Any) -> None:
        """
        Ring one wire or filler.

        :param key: The key, or None.
        """

        self._picked = key
        self.update()

    @_check_types.do
    def set_focus_layer(self, layer: int) -> None:
        """
        Bring one layer forward and fade the others.

        :param layer: Layer index, -1 for none.
        :type layer:  int
        """

        self._focus = layer
        self.update()

    @_check_types.do
    def _outer(self) -> float:
        """
        Diameter of the outermost layer, never zero.

        :returns: The diameter in millimetres.
        :rtype: float
        """

        infos = self._drawing.infos
        outer = 0.0

        if infos:
            outer = infos[-1].end_diameter

        return max(outer, 1.0)

    @_check_types.do
    def _scale(self) -> float:
        """
        Pixels per millimetre.

        :returns: The scale that fits the cable, its cover and a margin.
        :rtype: float
        """

        side = max(min(self.width(), self.height()) - 24, 40)
        return side / max(self._outer() * _MARGIN, self._drawing.cover * 1.06)

    @_check_types.do
    def _to_mm(self, position: QtCore.QPointF) -> tuple[float, float]:
        """
        Turn a widget position into section millimetres.

        :param position: Position in the widget.
        :type position:  :class:`PySide6.QtCore.QPointF`

        :returns: ``(x, y)``.
        :rtype: tuple[float, float]
        """

        scale = self._scale()
        return (position.x() - self.width() / 2.0) / scale, (position.y() - self.height() / 2.0) / scale

    @_check_types.do
    def _hit(self, x: float, y: float) -> Any:
        """
        The wire or filler at a point.

        :param x: Millimetres from the axis.
        :type x:  float

        :param y: Millimetres from the axis.
        :type y:  float

        :returns: Its key, or None.
        """

        for wire, (wx, wy) in self._drawing.places.items():
            if math.hypot(x - wx, y - wy) <= self._drawing.diameters[wire] / 2.0:
                return wire

        for layer, fx, fy, diameter in self._drawing.fillers:
            if math.hypot(x - fx, y - fy) <= diameter / 2.0:
                return 'filler', layer

        return None

    @_check_types.do
    def _layer_at(self, x: float, y: float) -> int:
        """
        The layer whose band a point is in.

        :param x: Millimetres from the axis.
        :type x:  float

        :param y: Millimetres from the axis.
        :type y:  float

        :returns: Layer index, or :data:`NEW_LAYER` outside the cable.
        :rtype: int
        """

        radius = math.hypot(x, y)

        for index, info in enumerate(self._drawing.infos):
            if radius <= info.end_diameter / 2.0:
                return index

        return NEW_LAYER

    @_check_types.do
    def _position_at(self, layer: int, x: float, y: float, keys: list) -> int:
        """
        Where in a layer's order a wire dropped at a point goes: after the wires at smaller angles.

        :param layer: The target layer.
        :type layer:  int

        :param x: Millimetres from the axis.
        :type x:  float

        :param y: Millimetres from the axis.
        :type y:  float

        :param keys: The keys being moved; they are not counted.
        :type keys:  list

        :returns: The position.
        :rtype: int
        """

        full = 2.0 * math.pi
        angle = math.atan2(y, x) % full

        return sum(1 for wire, (wx, wy) in self._drawing.places.items()
                   if self._drawing.layer_of[wire] == layer and wire not in keys and math.atan2(wy, wx) % full < angle)

    @_check_types.do
    def _paint_layers(self, painter: QtGui.QPainter, hover: int | None) -> None:
        """
        Draw the layer bands and the cover.

        :param painter: Painter already in millimetres.
        :type painter:  :class:`PySide6.QtGui.QPainter`

        :param hover: Layer under a dragged wire, or None.
        :type hover:  int | None
        """

        drawing = self._drawing

        if drawing.cover:
            pen = QtGui.QPen(self.palette().color(QtGui.QPalette.ColorRole.Text), 2, QtCore.Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QtCore.QPointF(0.0, 0.0), drawing.cover / 2.0, drawing.cover / 2.0)

        base = self.palette().color(QtGui.QPalette.ColorRole.Base)

        for index in range(len(drawing.infos) - 1, -1, -1):
            radius = drawing.infos[index].end_diameter / 2.0

            color = self.palette().color(QtGui.QPalette.ColorRole.Mid)
            width = 1

            if index in drawing.faulty_layers:
                color, width = _FAULT_COLOR, 2

            if index == self._focus or index == hover:
                color, width = _FOCUS_COLOR, 3

            pen = QtGui.QPen(color, width)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(base)
            painter.drawEllipse(QtCore.QPointF(0.0, 0.0), radius, radius)
            painter.setBrush(_RING_FILLS[index % 2])
            painter.drawEllipse(QtCore.QPointF(0.0, 0.0), radius, radius)

        if hover == NEW_LAYER:
            pen = QtGui.QPen(_FOCUS_COLOR, 3, QtCore.Qt.PenStyle.DotLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            radius = self._outer() * (1.0 + _MARGIN) / 4.0
            painter.drawEllipse(QtCore.QPointF(0.0, 0.0), radius, radius)

    @_check_types.do
    def _ring_around(self, painter: QtGui.QPainter, x: float, y: float, diameter: float, color: QtGui.QColor) -> None:
        """
        Draw a ring round a wire.

        :param painter: Painter in millimetres.
        :type painter:  :class:`PySide6.QtGui.QPainter`

        :param x: Centre.
        :type x:  float

        :param y: Centre.
        :type y:  float

        :param diameter: Wire diameter.
        :type diameter:  float

        :param color: Ring colour.
        :type color:  :class:`PySide6.QtGui.QColor`
        """

        pen = QtGui.QPen(color, 3)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QtCore.QPointF(x, y), diameter / 2.0, diameter / 2.0)

    @_check_types.do
    def _opacity(self, layer: int) -> float:
        """
        How strongly a layer's wires are drawn.

        :param layer: Layer index.
        :type layer:  int

        :returns: Full when no layer is in focus or this one is, else faded.
        :rtype: float
        """

        if self._focus in (-1, layer):
            return 1.0

        return 0.3

    @_guard.guarded
    @_check_types.do
    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        """
        Draw the section.

        :param event: The paint event; unused.
        :type event:  :class:`PySide6.QtGui.QPaintEvent`
        """

        painter = QtGui.QPainter(self)

        try:
            self._paint(painter)
        finally:
            painter.end()

    @_check_types.do
    def _paint(self, painter: QtGui.QPainter) -> None:
        """
        Draw everything.

        :param painter: A painter on this widget.
        :type painter:  :class:`PySide6.QtGui.QPainter`
        """

        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), self.palette().color(QtGui.QPalette.ColorRole.Base))
        drawing = self._drawing

        if not drawing.places and not drawing.fillers:
            painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, 'Nothing is laid out in this section yet.')
            return

        scale = self._scale()
        painter.save()
        painter.translate(self.width() / 2.0, self.height() / 2.0)
        painter.scale(scale, scale)

        hover = None

        if self._drag_at is not None:
            hover = self._layer_at(*self._to_mm(self._drag_at))

        self._paint_layers(painter, hover)

        for layer, x, y, diameter in drawing.fillers:
            painter.setOpacity(self._opacity(layer))
            pen = QtGui.QPen(self.palette().color(QtGui.QPalette.ColorRole.Text), 1, QtCore.Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(QtGui.QColor(150, 150, 150, 120))
            painter.drawEllipse(QtCore.QPointF(x, y), diameter / 2.0, diameter / 2.0)

            if self._picked == ('filler', layer):
                self._ring_around(painter, x, y, diameter, _PICK_COLOR)

        for wire, (x, y) in drawing.places.items():
            painter.setOpacity(self._opacity(drawing.layer_of[wire]))
            painter.save()
            painter.translate(x, y)
            _wire_painter.paint_cable(painter, drawing.cables[wire], 0.0)
            painter.restore()

            if wire in drawing.faulty_wires:
                self._ring_around(painter, x, y, drawing.diameters[wire], _FAULT_COLOR)

            if wire == self._picked:
                self._ring_around(painter, x, y, drawing.diameters[wire], _PICK_COLOR)

        painter.setOpacity(1.0)
        painter.restore()

        font = painter.font()
        font.setPointSizeF(max(font.pointSizeF() - 1.0, 6.0))
        painter.setFont(font)

        for wire, (x, y) in drawing.places.items():
            size = drawing.diameters[wire] * scale

            if size >= 34.0 and drawing.names[wire]:
                box = QtCore.QRectF(self.width() / 2.0 + x * scale - size / 2.0,
                                    self.height() / 2.0 + y * scale - 8.0, size, 16.0)
                painter.fillRect(box.adjusted(4.0, 0.0, -4.0, 0.0), QtGui.QColor(0, 0, 0, 150))
                painter.setPen(QtGui.QColor(255, 255, 255))
                name = painter.fontMetrics().elidedText(drawing.names[wire], QtCore.Qt.TextElideMode.ElideRight,
                                                        int(size - 10.0))
                painter.drawText(box, QtCore.Qt.AlignmentFlag.AlignCenter, name)

        painter.setPen(self.palette().color(QtGui.QPalette.ColorRole.Text))
        text = f'{self._outer():.2f} mm across'

        if drawing.cover:
            text += f'   (dashed: cover, {drawing.cover:.2f} mm at most)'

        painter.drawText(self.rect().adjusted(8, 4, -8, -6), QtCore.Qt.AlignmentFlag.AlignBottom, text)

        if self._drag_at is not None:
            painter.setBrush(QtGui.QColor(255, 190, 0, 90))
            painter.setPen(QtGui.QPen(_PICK_COLOR, 2))
            diameter = drawing.diameters.get(self._press[0], self._outer() / 8.0)
            painter.drawEllipse(self._drag_at, diameter * scale / 2.0, diameter * scale / 2.0)

    @_guard.guarded
    @_check_types.do
    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Pick a wire, filler or layer.

        :param event: The mouse event.
        :type event:  :class:`PySide6.QtGui.QMouseEvent`
        """

        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return

        x, y = self._to_mm(event.position())
        key = self._hit(x, y)
        self._press = None

        if key is not None:
            self._press = (key, event.position())

        self._picked = key
        self.update()
        self.picked.emit(key)

        if key is None:
            layer = self._layer_at(x, y)

            if layer == NEW_LAYER:
                layer = -1

            self.layer_picked.emit(layer)

    @_guard.guarded
    @_check_types.do
    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Carry the pressed wire once the mouse has moved far enough.

        :param event: The mouse event.
        :type event:  :class:`PySide6.QtGui.QMouseEvent`
        """

        if self._press is None:
            return

        moved = (event.position() - self._press[1]).manhattanLength()

        if self._drag_at is None and moved < QtWidgets.QApplication.startDragDistance():
            return

        self._drag_at = event.position()
        self.update()

    @_guard.guarded
    @_check_types.do
    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Drop a carried wire.

        :param event: The mouse event.
        :type event:  :class:`PySide6.QtGui.QMouseEvent`
        """

        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return

        press, self._press = self._press, None
        dragging = self._drag_at is not None
        self._drag_at = None
        self.update()

        if press is None or not dragging:
            return

        x, y = self._to_mm(event.position())
        layer = self._layer_at(x, y)
        keys = [press[0]]
        self.moved.emit(keys, layer, self._position_at(layer, x, y, keys))

    @_guard.guarded
    @_check_types.do
    def contextMenuEvent(self, event: QtGui.QContextMenuEvent) -> None:
        """
        Ask for the menu of what is under the mouse.

        :param event: The context menu event.
        :type event:  :class:`PySide6.QtGui.QContextMenuEvent`
        """

        x, y = self._to_mm(QtCore.QPointF(event.pos()))
        self.menu_requested.emit(self._hit(x, y), self._layer_at(x, y), event.globalPos())
