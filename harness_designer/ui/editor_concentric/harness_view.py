# © 2025-2026 Kevin G. Schlosser

"""
The whole harness as laid out on the peg board; a click on a bundle opens its sheet.
"""

import dataclasses
import math

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from .. import qt_guard as _guard
from ...concentric import edit as _edit
from ... import check_types as _check_types


__all__ = ['HarnessBundle', 'HarnessDrawing', 'HarnessView']


_OK_COLOR = QtGui.QColor(72, 140, 100)
_FAULT_COLOR = QtGui.QColor(215, 70, 60)
_EMPTY_COLOR = QtGui.QColor(130, 130, 130)
_HOVER_COLOR = QtGui.QColor(70, 150, 255)


@dataclasses.dataclass
class HarnessBundle:
    """
    One bundle of the drawing.

    Attributes:

    * bundle_id: The bundle.
    * name: Its name.
    * points: Its path, ``(x, y)`` in peg board millimetres.
    * diameter: Diameter of its cable, 0 when nothing is laid out.
    * wires: Number of wires.
    * problems: Number of errors.
    """

    bundle_id: bytes
    name: str
    points: list
    diameter: float
    wires: int
    problems: int


@dataclasses.dataclass
class HarnessDrawing:
    """
    Everything the harness view draws, in peg board millimetres.

    Attributes:

    * bundles: The bundles.
    * routes: The path of every wire.
    * housings: ``(name, x, y)`` per housing.
    * transitions: ``(name, x, y)`` per transition.
    """

    bundles: list = dataclasses.field(default_factory=list)
    routes: list = dataclasses.field(default_factory=list)
    housings: list = dataclasses.field(default_factory=list)
    transitions: list = dataclasses.field(default_factory=list)


class HarnessView(QtWidgets.QWidget):
    """
    Draws the harness and reports the bundle clicked.
    """

    section_picked = QtCore.Signal(object)  # bundle id

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Create an empty view.

        :param parent: The parent widget.
        :type parent:  :class:`PySide6.QtWidgets.QWidget`
        """

        super().__init__(parent)

        self.setMouseTracking(True)
        self.setMinimumSize(400, 300)

        self._drawing = HarnessDrawing()
        self._hover = None

    @_check_types.do
    def set_drawing(self, drawing: HarnessDrawing) -> None:
        """
        Show a harness.

        :param drawing: What to draw.
        :type drawing:  :class:`HarnessDrawing`
        """

        self._drawing = drawing
        self._hover = None
        self.update()

    @_check_types.do
    def _transform(self) -> tuple[float, float, float]:
        """
        How peg board millimetres become widget pixels.

        :returns: ``(scale, x offset, y offset)``.
        :rtype: tuple[float, float, float]
        """

        drawing = self._drawing
        points = [point for bundle in drawing.bundles for point in bundle.points]
        points += [point for route in drawing.routes for point in route]
        points += [(x, y) for _name, x, y in drawing.housings + drawing.transitions]

        if not points:
            return 1.0, self.width() / 2.0, self.height() / 2.0

        xs = [point[0] for point in points]
        ys = [point[1] for point in points]
        span_x = max(max(xs) - min(xs), 1.0)
        span_y = max(max(ys) - min(ys), 1.0)
        scale = min((self.width() - 200) / span_x, (self.height() - 120) / span_y)
        scale = max(scale, 0.05)

        return (scale, self.width() / 2.0 - (min(xs) + max(xs)) / 2.0 * scale,
                self.height() / 2.0 - (min(ys) + max(ys)) / 2.0 * scale)

    @_check_types.do
    def _screen(self, point: tuple, transform: tuple) -> QtCore.QPointF:
        """
        Place a peg board point on the widget.

        :param point: ``(x, y)`` in millimetres.
        :type point:  tuple

        :param transform: From :meth:`_transform`.
        :type transform:  tuple

        :returns: The position.
        :rtype: :class:`PySide6.QtCore.QPointF`
        """

        scale, dx, dy = transform
        return QtCore.QPointF(point[0] * scale + dx, point[1] * scale + dy)

    @_check_types.do
    def _width(self, bundle: HarnessBundle, transform: tuple) -> float:
        """
        Line width of a bundle.

        :param bundle: The bundle.
        :type bundle:  :class:`HarnessBundle`

        :param transform: From :meth:`_transform`.
        :type transform:  tuple

        :returns: Pixels.
        :rtype: float
        """

        return min(max(bundle.diameter * transform[0], 8.0), 30.0)

    @_check_types.do
    def _bundle_at(self, position: QtCore.QPointF) -> HarnessBundle | None:
        """
        The bundle under a point.

        :param position: Widget position.
        :type position:  :class:`PySide6.QtCore.QPointF`

        :returns: The bundle, or None.
        :rtype: :class:`HarnessBundle` | None
        """

        transform = self._transform()

        for bundle in self._drawing.bundles:
            screen = [self._screen(point, transform) for point in bundle.points]

            for a, b in zip(screen, screen[1:]):
                dx, dy = b.x() - a.x(), b.y() - a.y()
                length = dx * dx + dy * dy
                t = 0.0

                if length:
                    t = min(max(((position.x() - a.x()) * dx + (position.y() - a.y()) * dy) / length, 0.0), 1.0)

                distance = math.hypot(position.x() - a.x() - t * dx, position.y() - a.y() - t * dy)

                if distance <= max(self._width(bundle, transform) / 2.0, 9.0):
                    return bundle

        return None

    @_guard.guarded
    @_check_types.do
    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        """
        Draw the harness.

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
        text_color = self.palette().color(QtGui.QPalette.ColorRole.Text)
        drawing = self._drawing

        if not drawing.bundles:
            painter.setPen(text_color)
            painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, 'This project has no bundles yet.')
            return

        transform = self._transform()

        painter.setPen(QtGui.QPen(self.palette().color(QtGui.QPalette.ColorRole.Mid), 1))
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)

        for route in drawing.routes:
            painter.drawPolyline(QtGui.QPolygonF([self._screen(point, transform) for point in route]))

        for bundle in drawing.bundles:
            color = _EMPTY_COLOR

            if bundle.problems:
                color = _FAULT_COLOR
            elif bundle.diameter:
                color = _OK_COLOR

            if bundle.bundle_id == self._hover:
                color = _HOVER_COLOR

            pen = QtGui.QPen(color, self._width(bundle, transform), QtCore.Qt.PenStyle.SolidLine,
                             QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawPolyline(QtGui.QPolygonF([self._screen(point, transform) for point in bundle.points]))

        metrics = painter.fontMetrics()

        for name, x, y in drawing.transitions:
            center = self._screen((x, y), transform)
            painter.setPen(QtGui.QPen(text_color, 1))
            painter.setBrush(self.palette().color(QtGui.QPalette.ColorRole.Button))
            painter.drawPolygon(QtGui.QPolygonF([center + QtCore.QPointF(dx, dy)
                                                 for dx, dy in ((0, -11), (11, 0), (0, 11), (-11, 0))]))
            painter.drawText(center + QtCore.QPointF(14.0, -8.0), name.split(' ')[0])

        for name, x, y in drawing.housings:
            center = self._screen((x, y), transform)
            painter.setPen(QtGui.QPen(text_color, 1))
            painter.setBrush(self.palette().color(QtGui.QPalette.ColorRole.Button))
            painter.drawRect(QtCore.QRectF(center.x() - 6.0, center.y() - 6.0, 12.0, 12.0))
            painter.drawText(center + QtCore.QPointF(10.0, 4.0), name.split(' ')[0])

        for bundle in drawing.bundles:
            middle = len(bundle.points) // 2
            a = self._screen(bundle.points[middle - 1], transform)
            b = self._screen(bundle.points[middle], transform)
            center = (a + b) / 2.0

            lines = [bundle.name]
            wires = _edit.counted(bundle.wires, 'wire')

            if bundle.diameter:
                lines.append(f'{wires}, {bundle.diameter:.1f} mm')
            else:
                lines.append(f'{wires}, not laid out')

            if bundle.problems:
                lines.append(_edit.counted(bundle.problems, 'problem'))

            width = max(metrics.horizontalAdvance(line) for line in lines) + 10
            height = metrics.height() * len(lines) + 4

            # beside the bundle (under it where it runs level), far enough out
            # that the box clears the thick line at any angle
            along = b - a
            length = math.hypot(along.x(), along.y())
            across = QtCore.QPointF(0.0, 1.0)

            if length:
                across = QtCore.QPointF(-along.y() / length, along.x() / length)

            if across.y() < 0.0:
                across = across * -1.0

            reach = (self._width(bundle, transform) / 2.0 + 4.0
                     + abs(across.x()) * width / 2.0 + abs(across.y()) * height / 2.0)
            spot = center + across * reach
            box = QtCore.QRectF(spot.x() - width / 2.0, spot.y() - height / 2.0, width, height)
            background = self.palette().color(QtGui.QPalette.ColorRole.Window)
            background.setAlpha(215)
            painter.fillRect(box, background)
            painter.setPen(text_color)
            painter.drawText(box, QtCore.Qt.AlignmentFlag.AlignCenter, '\n'.join(lines))

        painter.setPen(text_color)
        painter.drawText(self.rect().adjusted(8, 6, -8, -6), QtCore.Qt.AlignmentFlag.AlignTop,
                         'Click a bundle to open its sheet.')

    @_guard.guarded
    @_check_types.do
    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Light the bundle under the mouse.

        :param event: The mouse event.
        :type event:  :class:`PySide6.QtGui.QMouseEvent`
        """

        bundle = self._bundle_at(event.position())
        hover = None

        if bundle is not None:
            hover = bundle.bundle_id

        if hover == self._hover:
            return

        self._hover = hover

        if hover is None:
            self.setCursor(QtCore.Qt.CursorShape.ArrowCursor)
        else:
            self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)

        self.update()

    @_guard.guarded
    @_check_types.do
    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Open the clicked bundle.

        :param event: The mouse event.
        :type event:  :class:`PySide6.QtGui.QMouseEvent`
        """

        bundle = self._bundle_at(event.position())

        if bundle is not None and event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.section_picked.emit(bundle.bundle_id)
