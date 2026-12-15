# © 2025-2026 Kevin G. Schlosser

"""
2-D "paint program" style dialog for laying out cavity shapes by hand.

The user draws circles and rectangles on a flattened projection of a housing
surface.  This is pure Qt widget-space math with no 3-D or mesh dependencies:
the caller (``housing_editor.py``) projects the surface outline into local
(x, y) millimetre coordinates before opening the dialog, and converts the
accepted shapes back into world space afterwards.

Coordinate convention: (0, 0) is wherever the caller's projection puts it
(``housing_editor.py`` anchors it at the surface's own plane, projected from
the world origin).  The dialog only ever works in that local 2-D space.
"""

import math
from dataclasses import dataclass

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from .... import check_types as _check_types


# Shapes smaller than this (radius, or half_w/half_h) are discarded as an
# accidental click rather than a real draw.
_MIN_SIZE_MM = 0.5

_RULER_SIZE = 26
_TICK_CANDIDATES = (0.1, 0.2, 0.25, 0.5, 1.0, 2.0, 2.5, 5.0, 10.0, 20.0,
                    25.0, 50.0, 100.0, 200.0, 250.0, 500.0, 1000.0)


@dataclass
class _PaintShape:
    """
    One circle or rectangle drawn on the paint canvas.

    All values are millimetres in the local 2-D space of the projected surface.

    * kind: ``'circle'`` or ``'rect'``.
    * x: Centre x position.
    * y: Centre y position.
    * radius: Circle radius, unused by rectangles.
    * half_w: Half of the rectangle width, unused by circles.
    * half_h: Half of the rectangle height, unused by circles.
    """

    kind: str   # 'circle' | 'rect'
    x: float = 0.0
    y: float = 0.0
    radius: float = 0.0
    half_w: float = 0.0
    half_h: float = 0.0

    @_check_types.do
    def bbox(self) -> tuple[float, float, float, float]:
        """
        Return the axis aligned bounding box of the shape.

        :returns: ``(xmin, xmax, ymin, ymax)`` in millimetres.
        :rtype: tuple[float, float, float, float]
        """

        if self.kind == 'circle':
            r = self.radius
            return self.x - r, self.x + r, self.y - r, self.y + r

        return (self.x - self.half_w, self.x + self.half_w,
                self.y - self.half_h, self.y + self.half_h)

    @_check_types.do
    def extent(self) -> float:
        """
        Return the single size value that a drag-to-draw gesture is setting.

        This is what gets compared against ``_MIN_SIZE_MM`` to throw away
        accidental clicks.

        :returns: The radius of a circle, or the larger half dimension of a
                  rectangle, in millimetres.
        :rtype: float
        """

        if self.kind == 'circle':
            return self.radius

        return max(self.half_w, self.half_h)

    @_check_types.do
    def contains(self, x: float, y: float) -> bool:
        """
        Test whether a point lies inside the shape or on its edge.

        :param x: X coordinate of the point in millimetres.
        :type x: float

        :param y: Y coordinate of the point in millimetres.
        :type y: float

        :returns: ``True`` if the shape covers the point.
        :rtype: bool
        """

        if self.kind == 'circle':
            return math.hypot(x - self.x, y - self.y) <= self.radius

        return abs(x - self.x) <= self.half_w and abs(y - self.y) <= self.half_h


@_check_types.do
def _bbox_overlap(a: tuple, b: tuple) -> bool:
    """
    Test whether two bounding boxes overlap.

    Boxes that only touch along an edge count as overlapping.

    :param a: First box as ``(xmin, xmax, ymin, ymax)``.
    :type a: tuple

    :param b: Second box as ``(xmin, xmax, ymin, ymax)``.
    :type b: tuple

    :returns: ``True`` if the two boxes intersect or touch.
    :rtype: bool
    """

    ax0, ax1, ay0, ay1 = a
    bx0, bx1, by0, by1 = b

    return not (ax1 < bx0 or bx1 < ax0 or ay1 < by0 or by1 < ay0)


@_check_types.do
def _merge_clusters(shapes: list[_PaintShape]) -> list[list[int]]:
    """
    Group shapes whose bounding boxes overlap.

    Union-find over bounding box overlap.  A cluster of two or more overlapping
    shapes becomes one bounding box cavity in
    :meth:`CavityPaintDialog.result_shapes`; a cluster of one stays exactly the
    shape the user drew.

    :param shapes: Shapes to group.
    :type shapes: list[_PaintShape]

    :returns: One list of indexes into ``shapes`` per cluster.
    :rtype: list[list[int]]
    """

    n = len(shapes)
    parent = list(range(n))

    @_check_types.do
    def find(i: int) -> int:
        """
        Return the root index of the cluster that a shape belongs to.

        :param i: Index of the shape.
        :type i: int

        :returns: Index of the cluster's root shape.
        :rtype: int
        """

        while parent[i] != i:
            i = parent[i]
        return i

    @_check_types.do
    def union(i: int, j: int) -> None:
        """
        Join the clusters that two shapes belong to.

        :param i: Index of the first shape.
        :type i: int

        :param j: Index of the second shape.
        :type j: int
        """

        ri, rj = find(i), find(j)
        if ri != rj:
            parent[ri] = rj

    boxes = [s.bbox() for s in shapes]
    for i in range(n):
        for j in range(i + 1, n):
            if _bbox_overlap(boxes[i], boxes[j]):
                union(i, j)

    clusters: dict[int, list[int]] = {}
    for i in range(n):
        clusters.setdefault(find(i), []).append(i)

    return list(clusters.values())


@_check_types.do
def _nice_tick_interval(scale: float, min_px: float = 40.0) -> float:
    """
    Pick a round grid and ruler spacing for the current zoom level.

    :param scale: Canvas scale in pixels per millimetre.
    :type scale: float

    :param min_px: Smallest wanted on-screen distance between two ticks.
    :type min_px: float

    :returns: The first candidate spacing in millimetres that is at least
              ``min_px`` pixels wide, or the largest candidate if none is.
    :rtype: float
    """

    for c in _TICK_CANDIDATES:
        if c * scale >= min_px:
            return c

    return _TICK_CANDIDATES[-1]


class _PaintCanvas(QtWidgets.QWidget):
    """
    The paint surface itself: background outline, grid, rulers and shapes.

    It also handles the mouse and keyboard input that draws, selects, moves and
    deletes shapes.

    * shapes: List of :class:`_PaintShape`, shared with the owning dialog.
    * draw_kind: ``'circle'``, ``'rect'`` or ``None`` when no tool is active.
    * selected: Index of the selected shape, ``-1`` when nothing is selected.

    Signals:

    * selectionChanged: Emitted with the newly selected index, ``-1`` for none.
    * shapesChanged: Emitted after a shape is added, moved, edited or removed.
    """

    selectionChanged: QtCore.SignalInstance = QtCore.Signal(int)   # -1 = none
    shapesChanged: QtCore.SignalInstance = QtCore.Signal()

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, outline_loops: list, shapes: list[_PaintShape]):
        """
        Set up the canvas and fit the view to the surface outline.

        :param parent: Owning widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param outline_loops: Boundary loops of the surface, each an (N, 2)
                              sequence of ``(x_mm, y_mm)`` points.  They never
                              change while the dialog is open.  The view framing
                              is computed from them and never rescaled while
                              drawing, because rescaling under an active drag
                              would make dragging unusable.
        :type outline_loops: list

        :param shapes: Shapes already on the surface.  The list is kept by
                       reference and edited in place, the dialog reads it back
                       on accept.
        :type shapes: list[_PaintShape]
        """

        super().__init__(parent)
        self.setMinimumSize(420, 320)
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)

        # list[(N, 2) sequences of (x_mm, y_mm)] -- static for this dialog's
        # lifetime, the view's fit-to-outline framing is computed once from
        # these and never rescaled while drawing (rescaling under an active
        # drag would make dragging unusable).
        self._outline_loops = outline_loops

        # Shared with the owning dialog -- the dialog reads this same list
        # back out when the user accepts.
        self.shapes = shapes

        self.draw_kind: str | None = None   # 'circle' | 'rect' | None
        self.selected: int = -1

        self._drag_mode: str | None = None   # 'new' | 'move' | None
        self._drag_new: _PaintShape | None = None
        self._drag_start: tuple[float, float] | None = None
        self._drag_orig: tuple[float, float] | None = None

        self._scale = 1.0
        self._view_xmin = -40.0
        self._view_ymax = 40.0
        self._off_x = float(_RULER_SIZE)
        self._off_y = float(_RULER_SIZE)

        self._rebuild_transform()

    # ── coordinate transform ─────────────────────────────────────────────────

    @_check_types.do
    def _rebuild_transform(self) -> None:
        """
        Recompute the millimetre to pixel transform.

        The view is framed around the outline loops plus a margin, scaled
        uniformly and centred in the area left over after the rulers.  Without
        any outline points a fixed 80 x 80 mm window centred on the origin is
        shown.
        """

        avail_w = max(1, self.width() - _RULER_SIZE)
        avail_h = max(1, self.height() - _RULER_SIZE)

        xs: list[float] = []
        ys: list[float] = []
        for loop in self._outline_loops:
            for px, py in loop:
                xs.append(float(px))
                ys.append(float(py))

        if not xs:
            xmin, xmax, ymin, ymax = -40.0, 40.0, -40.0, 40.0
        else:
            xmin, xmax = min(xs), max(xs)
            ymin, ymax = min(ys), max(ys)

            if xmax - xmin < 1e-6:
                xmin -= 10.0
                xmax += 10.0
            if ymax - ymin < 1e-6:
                ymin -= 10.0
                ymax += 10.0

            pad_x = (xmax - xmin) * 0.15 + 1.0
            pad_y = (ymax - ymin) * 0.15 + 1.0
            xmin -= pad_x
            xmax += pad_x
            ymin -= pad_y
            ymax += pad_y

        scale = min(avail_w / (xmax - xmin), avail_h / (ymax - ymin))
        used_w = (xmax - xmin) * scale
        used_h = (ymax - ymin) * scale

        self._scale = scale
        self._view_xmin = xmin
        self._view_ymax = ymax
        self._off_x = _RULER_SIZE + (avail_w - used_w) / 2.0
        self._off_y = _RULER_SIZE + (avail_h - used_h) / 2.0

    @_check_types.do
    def _mm_to_px(self, x: float, y: float) -> QtCore.QPointF:
        """
        Convert a surface position into widget pixel coordinates.

        Millimetre y points up while pixel y points down, so y is flipped.

        :param x: X position in millimetres.
        :type x: float

        :param y: Y position in millimetres.
        :type y: float

        :returns: The position in widget pixels.
        :rtype: :class:`~PySide6.QtCore.QPointF`
        """

        px = self._off_x + (x - self._view_xmin) * self._scale
        py = self._off_y + (self._view_ymax - y) * self._scale

        return QtCore.QPointF(px, py)

    @_check_types.do
    def _px_to_mm(self, px: float, py: float) -> tuple[float, float]:
        """
        Convert widget pixel coordinates into a surface position.

        This is the inverse of :meth:`_mm_to_px`.

        :param px: Widget x coordinate in pixels.
        :type px: float

        :param py: Widget y coordinate in pixels.
        :type py: float

        :returns: ``(x, y)`` in millimetres.
        :rtype: tuple[float, float]
        """

        x = self._view_xmin + (px - self._off_x) / self._scale
        y = self._view_ymax - (py - self._off_y) / self._scale

        return x, y

    # ── hit testing ───────────────────────────────────────────────────────────

    @_check_types.do
    def _hit_test(self, x: float, y: float) -> int:
        """
        Find the topmost shape under a position.

        Shapes are searched from the last drawn to the first.

        :param x: X position in millimetres.
        :type x: float

        :param y: Y position in millimetres.
        :type y: float

        :returns: Index of the shape, or ``-1`` if the position is not on a
                  shape.
        :rtype: int
        """

        for i in reversed(range(len(self.shapes))):
            if self.shapes[i].contains(x, y):
                return i

        return -1

    # ── public ────────────────────────────────────────────────────────────────

    @_check_types.do
    def set_draw_kind(self, kind: str | None) -> None:
        """
        Set which kind of shape a mouse drag draws.

        :param kind: ``'circle'``, ``'rect'``, or ``None`` so that clicking
                     selects and drags existing shapes instead.
        :type kind: str | None
        """

        self.draw_kind = kind

    @_check_types.do
    def select(self, idx: int) -> None:
        """
        Select a shape and repaint.

        :attr:`selectionChanged` is not emitted.

        :param idx: Index of the shape, ``-1`` to clear the selection.
        :type idx: int
        """

        self.selected = idx
        self.update()

    @_check_types.do
    def remove_selected(self) -> None:
        """
        Delete the selected shape and announce the change.

        Does nothing when no shape is selected.
        """

        if not (0 <= self.selected < len(self.shapes)):
            return

        self.shapes.pop(self.selected)
        self.selected = -1
        self.selectionChanged.emit(-1)
        self.shapesChanged.emit()
        self.update()

    @_check_types.do
    def clear_all(self) -> None:
        """
        Delete every shape and announce the change.
        """

        self.shapes.clear()
        self.selected = -1
        self.selectionChanged.emit(-1)
        self.shapesChanged.emit()
        self.update()

    @_check_types.do
    def notify_shape_edited(self) -> None:
        """
        Announce that a shape was changed from outside the canvas and repaint.
        """

        self.shapesChanged.emit()
        self.update()

    # ── Qt events ─────────────────────────────────────────────────────────────

    @_check_types.do
    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        """
        Refit the view to the new widget size.

        :param event: Resize event from Qt.
        :type event: :class:`~PySide6.QtGui.QResizeEvent`
        """

        self._rebuild_transform()
        super().resizeEvent(event)

    @_check_types.do
    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Start drawing a new shape, or select one and start moving it.

        Only the left button is handled.  With a draw tool active the press
        anchors a new shape at that point.  Without a tool the shape under the
        cursor is selected and can be dragged, and pressing on empty space
        clears the selection.

        :param event: Mouse event from Qt.
        :type event: :class:`~PySide6.QtGui.QMouseEvent`
        """

        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return

        pos = event.position()
        x, y = self._px_to_mm(pos.x(), pos.y())

        if self.draw_kind is not None:
            self._drag_new = _PaintShape(kind=self.draw_kind, x=x, y=y)
            self._drag_start = (x, y)
            self._drag_mode = 'new'
        else:
            idx = self._hit_test(x, y)
            if idx >= 0:
                self.selected = idx
                self._drag_start = (x, y)
                shape = self.shapes[idx]
                self._drag_orig = (shape.x, shape.y)
                self._drag_mode = 'move'
            else:
                self.selected = -1
                self._drag_mode = None

            self.selectionChanged.emit(self.selected)

        self.update()

    @_check_types.do
    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Size the shape being drawn or move the shape being dragged.

        A new shape grows outwards from the press point, which stays its centre.

        :param event: Mouse event from Qt.
        :type event: :class:`~PySide6.QtGui.QMouseEvent`
        """

        if self._drag_mode is None:
            return

        pos = event.position()
        x, y = self._px_to_mm(pos.x(), pos.y())

        if self._drag_mode == 'new':
            dx = x - self._drag_start[0]
            dy = y - self._drag_start[1]
            shape = self._drag_new

            if shape.kind == 'circle':
                shape.radius = math.hypot(dx, dy)
            else:
                shape.half_w = abs(dx)
                shape.half_h = abs(dy)

        elif self._drag_mode == 'move':
            dx = x - self._drag_start[0]
            dy = y - self._drag_start[1]
            shape = self.shapes[self.selected]
            shape.x = self._drag_orig[0] + dx
            shape.y = self._drag_orig[1] + dy

        self.update()

    @_check_types.do
    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Finish the current draw or move drag.

        A newly drawn shape is only kept, and selected, if it is at least
        ``_MIN_SIZE_MM`` in size.

        :param event: Mouse event from Qt.
        :type event: :class:`~PySide6.QtGui.QMouseEvent`
        """

        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return

        changed = False

        if self._drag_mode == 'new':
            shape = self._drag_new
            if shape.extent() >= _MIN_SIZE_MM:
                self.shapes.append(shape)
                self.selected = len(self.shapes) - 1
                self.selectionChanged.emit(self.selected)
                changed = True

            self._drag_new = None

        elif self._drag_mode == 'move':
            changed = True

        self._drag_mode = None
        self._drag_start = None
        self._drag_orig = None

        if changed:
            self.shapesChanged.emit()

        self.update()

    @_check_types.do
    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        """
        Delete the selected shape on Delete or Backspace.

        Other keys are passed to the base class.

        :param event: Key event from Qt.
        :type event: :class:`~PySide6.QtGui.QKeyEvent`
        """

        if event.key() in (QtCore.Qt.Key.Key_Delete, QtCore.Qt.Key.Key_Backspace):
            self.remove_selected()
        else:
            super().keyPressEvent(event)

    @_check_types.do
    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        """
        Paint the grid, outline, merge boxes, shapes and rulers.

        The shape currently being dragged out is drawn last of the shapes, in
        the preview colour.

        :param event: Paint event from Qt, not used.
        :type event: :class:`~PySide6.QtGui.QPaintEvent`
        """

        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        painter.fillRect(self.rect(), QtGui.QColor(235, 235, 235))

        tick = _nice_tick_interval(self._scale)
        self._draw_grid(painter, tick)
        self._draw_outline(painter)

        clusters = _merge_clusters(self.shapes)
        cluster_of: dict[int, list[int]] = {}
        for cluster in clusters:
            for i in cluster:
                cluster_of[i] = cluster

        for cluster in clusters:
            if len(cluster) > 1:
                self._draw_merge_box(painter, cluster)

        for i, shape in enumerate(self.shapes):
            self._draw_shape(painter, shape, selected=(i == self.selected))

        if self._drag_new is not None:
            self._draw_shape(painter, self._drag_new, selected=True, preview=True)

        self._draw_rulers(painter, tick)

        painter.end()

    # ── drawing helpers ───────────────────────────────────────────────────────

    @_check_types.do
    def _draw_grid(self, painter: QtGui.QPainter, tick: float) -> None:
        """
        Draw the background grid lines at every tick.

        :param painter: Active painter of the canvas.
        :type painter: :class:`~PySide6.QtGui.QPainter`

        :param tick: Grid spacing in millimetres.
        :type tick: float
        """

        pen = QtGui.QPen(QtGui.QColor(210, 210, 210))
        pen.setWidth(1)
        painter.setPen(pen)

        x0, _ = self._px_to_mm(_RULER_SIZE, 0)
        x1, _ = self._px_to_mm(self.width(), 0)
        _, y1 = self._px_to_mm(0, _RULER_SIZE)
        _, y0 = self._px_to_mm(0, self.height())

        n0 = math.floor(x0 / tick)
        n1 = math.ceil(x1 / tick)
        for n in range(n0, n1 + 1):
            x = n * tick
            p = self._mm_to_px(x, 0)
            painter.drawLine(QtCore.QPointF(p.x(), _RULER_SIZE),
                              QtCore.QPointF(p.x(), self.height()))

        n0 = math.floor(y0 / tick)
        n1 = math.ceil(y1 / tick)
        for n in range(n0, n1 + 1):
            y = n * tick
            p = self._mm_to_px(0, y)
            painter.drawLine(QtCore.QPointF(_RULER_SIZE, p.y()),
                              QtCore.QPointF(self.width(), p.y()))

    @_check_types.do
    def _draw_outline(self, painter: QtGui.QPainter) -> None:
        """
        Fill and stroke the surface outline.

        The odd-even fill rule leaves inner loops, such as holes in the surface,
        unfilled.  Loops with fewer than three points are skipped.

        :param painter: Active painter of the canvas.
        :type painter: :class:`~PySide6.QtGui.QPainter`
        """

        if not self._outline_loops:
            return

        path = QtGui.QPainterPath()
        path.setFillRule(QtCore.Qt.FillRule.OddEvenFill)

        for loop in self._outline_loops:
            if len(loop) < 3:
                continue

            poly = QtGui.QPolygonF(
                [self._mm_to_px(float(px), float(py)) for px, py in loop])
            path.addPolygon(poly)
            path.closeSubpath()

        painter.fillPath(path, QtGui.QBrush(QtGui.QColor(180, 210, 235)))
        painter.setPen(QtGui.QPen(QtGui.QColor(90, 130, 160), 2))
        painter.drawPath(path)

    @_check_types.do
    def _draw_shape(self, painter: QtGui.QPainter, shape: _PaintShape,
                    selected: bool, preview: bool = False) -> None:
        """
        Draw one shape in the colour that matches its state.

        :param painter: Active painter of the canvas.
        :type painter: :class:`~PySide6.QtGui.QPainter`

        :param shape: Shape to draw.
        :type shape: _PaintShape

        :param selected: ``True`` to use the selected (green) colours.
        :type selected: bool

        :param preview: ``True`` to use the in-progress (red) colours, which
                        takes priority over ``selected``.
        :type preview: bool
        """

        if preview:
            brush = QtGui.QColor(255, 80, 80, 140)
            pen = QtGui.QPen(QtGui.QColor(200, 30, 30), 2)
        elif selected:
            brush = QtGui.QColor(80, 220, 120, 170)
            pen = QtGui.QPen(QtGui.QColor(20, 140, 50), 2)
        else:
            brush = QtGui.QColor(60, 140, 220, 130)
            pen = QtGui.QPen(QtGui.QColor(30, 90, 160), 2)

        painter.setBrush(QtGui.QBrush(brush))
        painter.setPen(pen)

        if shape.kind == 'circle':
            c = self._mm_to_px(shape.x, shape.y)
            r = shape.radius * self._scale
            painter.drawEllipse(c, r, r)
        else:
            tl = self._mm_to_px(shape.x - shape.half_w, shape.y + shape.half_h)
            br = self._mm_to_px(shape.x + shape.half_w, shape.y - shape.half_h)
            painter.drawRect(QtCore.QRectF(tl, br))

    @_check_types.do
    def _draw_merge_box(self, painter: QtGui.QPainter, cluster: list) -> None:
        """
        Draw the dashed outline around a group of overlapping shapes.

        The box shows the single rectangle cavity that the group will be
        committed as.

        :param painter: Active painter of the canvas.
        :type painter: :class:`~PySide6.QtGui.QPainter`

        :param cluster: Indexes into :attr:`shapes` of the overlapping shapes.
        :type cluster: list
        """

        xmin = min(self.shapes[i].bbox()[0] for i in cluster)
        xmax = max(self.shapes[i].bbox()[1] for i in cluster)
        ymin = min(self.shapes[i].bbox()[2] for i in cluster)
        ymax = max(self.shapes[i].bbox()[3] for i in cluster)

        tl = self._mm_to_px(xmin, ymax)
        br = self._mm_to_px(xmax, ymin)

        pen = QtGui.QPen(QtGui.QColor(230, 140, 0))
        pen.setStyle(QtCore.Qt.PenStyle.DashLine)
        pen.setWidth(2)
        painter.setPen(pen)
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        painter.drawRect(QtCore.QRectF(tl, br))

    @_check_types.do
    def _draw_rulers(self, painter: QtGui.QPainter, tick: float) -> None:
        """
        Draw the top and left millimetre rulers over the canvas edges.

        :param painter: Active painter of the canvas.
        :type painter: :class:`~PySide6.QtGui.QPainter`

        :param tick: Spacing of the ruler marks in millimetres.
        :type tick: float
        """

        painter.fillRect(QtCore.QRectF(0, 0, self.width(), _RULER_SIZE),
                          QtGui.QColor(250, 250, 250))
        painter.fillRect(QtCore.QRectF(0, 0, _RULER_SIZE, self.height()),
                          QtGui.QColor(250, 250, 250))

        painter.setPen(QtGui.QPen(QtGui.QColor(60, 60, 60)))

        x0, _ = self._px_to_mm(_RULER_SIZE, 0)
        x1, _ = self._px_to_mm(self.width(), 0)

        n0 = math.floor(x0 / tick)
        n1 = math.ceil(x1 / tick)
        for n in range(n0, n1 + 1):
            x = n * tick
            p = self._mm_to_px(x, 0)
            painter.drawLine(QtCore.QPointF(p.x(), _RULER_SIZE - 6),
                              QtCore.QPointF(p.x(), _RULER_SIZE))
            painter.drawText(QtCore.QRectF(p.x() - 20, 2, 40, _RULER_SIZE - 8),
                              QtCore.Qt.AlignmentFlag.AlignCenter, f'{x:g}')

        _, y1 = self._px_to_mm(0, _RULER_SIZE)
        _, y0 = self._px_to_mm(0, self.height())

        n0 = math.floor(y0 / tick)
        n1 = math.ceil(y1 / tick)
        for n in range(n0, n1 + 1):
            y = n * tick
            p = self._mm_to_px(0, y)
            painter.drawLine(QtCore.QPointF(_RULER_SIZE - 6, p.y()),
                              QtCore.QPointF(_RULER_SIZE, p.y()))

            painter.save()
            painter.translate(10, p.y())
            painter.rotate(-90)
            painter.drawText(QtCore.QRectF(-20, -10, 40, 20),
                              QtCore.Qt.AlignmentFlag.AlignCenter, f'{y:g}')
            painter.restore()

        painter.fillRect(QtCore.QRectF(0, 0, _RULER_SIZE, _RULER_SIZE),
                          QtGui.QColor(240, 240, 240))


class CavityPaintDialog(QtWidgets.QDialog):
    """
    2-D paint-style editor for circle and rectangle cavities on a surface.

    Shapes are drawn on a flattened surface outline, listed beside the canvas
    and can be fine tuned with exact position and size fields.

    Overlapping shapes are automatically grouped and committed as a single
    bounding box cavity (see :func:`_merge_clusters`).  The side list and canvas
    still show and edit each drawn shape individually, the merge only happens
    when :meth:`result_shapes` is read.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, outline_loops: list,
                existing_shapes: list[dict]):
        """
        Build the canvas, toolbar, shape list and edit fields.

        :param parent: Parent widget of the dialog.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param outline_loops: Boundary loops of the surface, each an (N, 2)
                              sequence of ``(x_mm, y_mm)`` points.
        :type outline_loops: list

        :param existing_shapes: Shapes to start with, each a dict with the keys
                                ``'kind'``, ``'x'`` and ``'y'`` plus the
                                optional ``'radius'``, ``'half_w'`` and
                                ``'half_h'``.
        :type existing_shapes: list[dict]
        """

        super().__init__(parent)
        self.setWindowTitle('Draw Cavities on Surface')
        self.resize(760, 560)

        shapes = [
            _PaintShape(kind=s['kind'], x=s['x'], y=s['y'],
                        radius=s.get('radius', 0.0),
                        half_w=s.get('half_w', 0.0),
                        half_h=s.get('half_h', 0.0))
            for s in existing_shapes
        ]

        self._canvas = _PaintCanvas(self, outline_loops, shapes)
        self._canvas.selectionChanged.connect(self._on_selection_changed)
        self._canvas.shapesChanged.connect(self._on_shapes_changed)

        root = QtWidgets.QVBoxLayout(self)

        toolbar = QtWidgets.QHBoxLayout()
        self._btn_circle = QtWidgets.QPushButton('Circle', self)
        self._btn_rect = QtWidgets.QPushButton('Rectangle', self)
        for btn in (self._btn_circle, self._btn_rect):
            btn.setCheckable(True)

        # one tool at a time, and clicking the active one switches it off so that
        # shapes can be selected and moved
        self._btn_circle.clicked.connect(lambda: self._btn_rect.setChecked(False))
        self._btn_rect.clicked.connect(lambda: self._btn_circle.setChecked(False))

        self._btn_circle.toggled.connect(self._on_tool_toggled)
        self._btn_rect.toggled.connect(self._on_tool_toggled)

        toolbar.addWidget(QtWidgets.QLabel('Draw:', self))
        toolbar.addWidget(self._btn_circle)
        toolbar.addWidget(self._btn_rect)
        toolbar.addStretch(1)

        self._info_label = QtWidgets.QLabel(
            'Pick a shape above, then click and drag on the surface to draw it.', self)
        root.addLayout(toolbar)
        root.addWidget(self._info_label)

        body = QtWidgets.QHBoxLayout()
        body.addWidget(self._canvas, 1)

        side = QtWidgets.QVBoxLayout()

        self._list = QtWidgets.QListWidget(self)
        self._list.currentRowChanged.connect(self._on_list_row_changed)
        side.addWidget(QtWidgets.QLabel('Drawn Shapes', self))
        side.addWidget(self._list, 1)

        list_btn_row = QtWidgets.QHBoxLayout()
        self._btn_remove = QtWidgets.QPushButton('Remove', self)
        self._btn_remove.setEnabled(False)
        self._btn_remove.clicked.connect(self._canvas.remove_selected)
        self._btn_remove_all = QtWidgets.QPushButton('Remove All', self)
        self._btn_remove_all.clicked.connect(self._canvas.clear_all)
        list_btn_row.addWidget(self._btn_remove)
        list_btn_row.addWidget(self._btn_remove_all)
        side.addLayout(list_btn_row)

        edit_group = QtWidgets.QGroupBox('Selected Shape', self)
        form = QtWidgets.QFormLayout(edit_group)

        self._x_spin = self._make_spin()
        self._y_spin = self._make_spin()
        self._radius_spin = self._make_spin(minimum=0.01)
        self._w_spin = self._make_spin(minimum=0.01)
        self._h_spin = self._make_spin(minimum=0.01)

        self._x_spin.valueChanged.connect(self._on_x_changed)
        self._y_spin.valueChanged.connect(self._on_y_changed)
        self._radius_spin.valueChanged.connect(self._on_radius_changed)
        self._w_spin.valueChanged.connect(self._on_w_changed)
        self._h_spin.valueChanged.connect(self._on_h_changed)

        form.addRow('X (mm):', self._x_spin)
        form.addRow('Y (mm):', self._y_spin)

        self._radius_label = QtWidgets.QLabel('Radius (mm):', edit_group)
        self._w_label = QtWidgets.QLabel('Width (mm):', edit_group)
        self._h_label = QtWidgets.QLabel('Height (mm):', edit_group)

        form.addRow(self._radius_label, self._radius_spin)
        form.addRow(self._w_label, self._w_spin)
        form.addRow(self._h_label, self._h_spin)

        edit_group.setEnabled(False)
        self._edit_group = edit_group
        side.addWidget(edit_group)
        side.addStretch(1)

        body.addLayout(side)
        root.addLayout(body, 1)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok |
            QtWidgets.QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self._loading = False
        self._reload_list()

    @_check_types.do
    def _make_spin(self, minimum: float = -1000000.0) -> QtWidgets.QDoubleSpinBox:
        """
        Create a spin box for a millimetre value.

        :param minimum: Smallest value the spin box accepts.
        :type minimum: float

        :returns: A spin box with three decimals and a step of 0.1.
        :rtype: :class:`~PySide6.QtWidgets.QDoubleSpinBox`
        """

        spin = QtWidgets.QDoubleSpinBox(self)
        spin.setRange(minimum, 1000000.0)
        spin.setDecimals(3)
        spin.setSingleStep(0.1)

        return spin

    # ── toolbar ───────────────────────────────────────────────────────────────

    @_check_types.do
    def _on_tool_toggled(self, _checked: bool) -> None:
        """
        Pass the checked draw tool on to the canvas and update the hint text.

        :param _checked: New state of the button that toggled.  Not used, both
                         buttons are queried directly.
        :type _checked: bool
        """

        if self._btn_circle.isChecked():
            self._canvas.set_draw_kind('circle')
            self._info_label.setText(
                'Click and drag to draw a circle. Click Circle again to select and move shapes.')
        elif self._btn_rect.isChecked():
            self._canvas.set_draw_kind('rect')
            self._info_label.setText(
                'Click and drag to draw a rectangle. Click Rectangle again to select and move shapes.')
        else:
            self._canvas.set_draw_kind(None)
            self._info_label.setText('Click a shape to select it, or pick a tool above to draw.')

    # ── shape list <-> canvas sync ───────────────────────────────────────────

    @_check_types.do
    def _reload_list(self) -> None:
        """
        Rebuild the shape list and reselect the canvas selection.

        List signals are blocked meanwhile so that rebuilding does not change
        the canvas selection.
        """

        clusters = _merge_clusters(self._canvas.shapes)
        cluster_sizes = [1] * len(self._canvas.shapes)
        for cluster in clusters:
            for i in cluster:
                cluster_sizes[i] = len(cluster)

        self._list.blockSignals(True)
        self._list.clear()

        for i, shape in enumerate(self._canvas.shapes):
            label = self._shape_label(i, shape, cluster_sizes[i])
            self._list.addItem(label)

        if 0 <= self._canvas.selected < self._list.count():
            self._list.setCurrentRow(self._canvas.selected)
        else:
            self._list.setCurrentRow(-1)

        self._list.blockSignals(False)

    @staticmethod
    @_check_types.do
    def _shape_label(i: int, shape: _PaintShape, cluster_size: int) -> str:
        """
        Build the list text for one shape.

        :param i: Index of the shape, shown one based.
        :type i: int

        :param shape: Shape to describe.
        :type shape: _PaintShape

        :param cluster_size: Number of shapes in the overlap group the shape
                             belongs to.  Anything above one marks the entry as
                             merged.
        :type cluster_size: int

        :returns: Label with the number, shape type and dimensions.
        :rtype: str
        """

        if shape.kind == 'circle':
            dims = f'r={shape.radius:.3f}'
            name = 'Circle'
        else:
            dims = f'{shape.half_w * 2:.3f} x {shape.half_h * 2:.3f}'
            name = 'Rectangle'

        label = f'{i + 1}: {name} — {dims}'
        if cluster_size > 1:
            label += '  (merged)'

        return label

    @_check_types.do
    def _on_shapes_changed(self) -> None:
        """
        Refresh the list and edit fields after the canvas shapes change.
        """

        self._reload_list()
        self._load_selected_into_fields()

    @_check_types.do
    def _on_selection_changed(self, idx: int) -> None:
        """
        Follow a selection made on the canvas.

        Updates the list row, the Remove button and the edit fields.

        :param idx: Index of the selected shape, ``-1`` for none.
        :type idx: int
        """

        if 0 <= idx < self._list.count():
            self._list.blockSignals(True)
            self._list.setCurrentRow(idx)
            self._list.blockSignals(False)
        else:
            self._list.blockSignals(True)
            self._list.setCurrentRow(-1)
            self._list.blockSignals(False)

        self._btn_remove.setEnabled(idx >= 0)
        self._load_selected_into_fields()

    @_check_types.do
    def _on_list_row_changed(self, row: int) -> None:
        """
        Select on the canvas the shape that was picked in the list.

        :param row: Selected list row, ``-1`` for none.
        :type row: int
        """

        self._canvas.select(row)
        self._btn_remove.setEnabled(row >= 0)
        self._load_selected_into_fields()

    # ── edit fields ───────────────────────────────────────────────────────────

    @_check_types.do
    def _load_selected_into_fields(self) -> None:
        """
        Fill the edit fields from the selected shape.

        The whole group is disabled when nothing is selected.  The radius field
        is only shown for circles, width and height only for rectangles.
        ``self._loading`` is set meanwhile so the value change handlers do not
        write the values back.
        """

        idx = self._canvas.selected
        if not (0 <= idx < len(self._canvas.shapes)):
            self._edit_group.setEnabled(False)
            return

        shape = self._canvas.shapes[idx]
        self._edit_group.setEnabled(True)

        is_circle = shape.kind == 'circle'
        for w in (self._radius_label, self._radius_spin):
            w.setVisible(is_circle)
        for w in (self._w_label, self._w_spin, self._h_label, self._h_spin):
            w.setVisible(not is_circle)

        self._loading = True
        self._x_spin.setValue(shape.x)
        self._y_spin.setValue(shape.y)
        self._radius_spin.setValue(shape.radius)
        self._w_spin.setValue(shape.half_w * 2.0)
        self._h_spin.setValue(shape.half_h * 2.0)
        self._loading = False

    @_check_types.do
    def _selected_shape(self) -> _PaintShape | None:
        """
        Return the shape that is selected on the canvas.

        :returns: The selected shape, or ``None`` if nothing is selected.
        :rtype: _PaintShape | None
        """

        idx = self._canvas.selected
        if 0 <= idx < len(self._canvas.shapes):
            return self._canvas.shapes[idx]

        return None

    @_check_types.do
    def _on_x_changed(self, value: float) -> None:
        """
        Move the selected shape to a new x position.

        :param value: New centre x in millimetres.
        :type value: float
        """

        if self._loading:
            return

        shape = self._selected_shape()
        if shape is not None:
            shape.x = value
            self._canvas.notify_shape_edited()

    @_check_types.do
    def _on_y_changed(self, value: float) -> None:
        """
        Move the selected shape to a new y position.

        :param value: New centre y in millimetres.
        :type value: float
        """

        if self._loading:
            return

        shape = self._selected_shape()
        if shape is not None:
            shape.y = value
            self._canvas.notify_shape_edited()

    @_check_types.do
    def _on_radius_changed(self, value: float) -> None:
        """
        Resize the selected circle.

        :param value: New radius in millimetres.
        :type value: float
        """

        if self._loading:
            return

        shape = self._selected_shape()
        if shape is not None and shape.kind == 'circle':
            shape.radius = value
            self._canvas.notify_shape_edited()

    @_check_types.do
    def _on_w_changed(self, value: float) -> None:
        """
        Change the width of the selected rectangle.

        :param value: New full width in millimetres.
        :type value: float
        """

        if self._loading:
            return

        shape = self._selected_shape()
        if shape is not None and shape.kind == 'rect':
            shape.half_w = value / 2.0
            self._canvas.notify_shape_edited()

    @_check_types.do
    def _on_h_changed(self, value: float) -> None:
        """
        Change the height of the selected rectangle.

        :param value: New full height in millimetres.
        :type value: float
        """

        if self._loading:
            return

        shape = self._selected_shape()
        if shape is not None and shape.kind == 'rect':
            shape.half_h = value / 2.0
            self._canvas.notify_shape_edited()

    # ── result ────────────────────────────────────────────────────────────────

    @_check_types.do
    def result_shapes(self) -> list[dict]:
        """
        Return the final shapes with overlapping ones merged.

        Each shape that overlaps no other is returned as drawn.  Each group of
        overlapping shapes is replaced by one rectangle covering the group's
        bounding box.

        :returns: Dicts with the keys ``'kind'``, ``'x'``, ``'y'``,
                  ``'radius'``, ``'half_w'`` and ``'half_h'``, in the same local
                  2-D millimetre space the dialog was opened with.
        :rtype: list[dict]
        """

        shapes = self._canvas.shapes
        results: list[dict] = []

        for cluster in _merge_clusters(shapes):
            if len(cluster) == 1:
                s = shapes[cluster[0]]
                results.append(dict(
                    kind=s.kind, x=s.x, y=s.y,
                    radius=s.radius, half_w=s.half_w, half_h=s.half_h))
                continue

            xmin = min(shapes[i].bbox()[0] for i in cluster)
            xmax = max(shapes[i].bbox()[1] for i in cluster)
            ymin = min(shapes[i].bbox()[2] for i in cluster)
            ymax = max(shapes[i].bbox()[3] for i in cluster)

            results.append(dict(
                kind='rect', x=(xmin + xmax) / 2.0, y=(ymin + ymax) / 2.0,
                radius=0.0, half_w=(xmax - xmin) / 2.0, half_h=(ymax - ymin) / 2.0))

        return results
