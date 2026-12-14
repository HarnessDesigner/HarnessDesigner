# © 2025-2026 Kevin G. Schlosser

"""
The alignment marks, page labels and scale bar printed on every sheet.

Neighbouring pages overlap by ``geometry.overlap``. Each mark sits half an
overlap in from the edge of the printable area, which puts the right-hand mark
of one page on exactly the same peg board point as the left-hand mark of the
page next to it (and likewise top/bottom). To glue up, lay the sheets so the
crosshairs of neighbours sit on top of each other.
"""

from PySide6 import QtCore, QtGui

from . import layout as _layout


_ARM_MM = 4.0
_RING_MM = 1.1
_LINE_MM = 0.25
_HALO_MM = 0.9
_LABEL_POINTS = 6.0

# Lengths (world mm) the scale bar can be, longest first.
_BAR_LENGTHS = (2000, 1000, 500, 200, 100, 50, 20, 10, 5, 2, 1)


def _page_name(col: int, row: int) -> str:
    """
    Return the short name pages use to refer to each other.

    :param col: 0-based column.
    :type col: int

    :param row: 0-based row.
    :type row: int

    :returns: A 1-based row and column label such as ``R2C3``.
    :rtype: str
    """

    return f'R{row + 1}C{col + 1}'


def _draw_crosshair(painter: QtGui.QPainter, x: float, y: float, px_per_mm: float) -> None:
    """
    Draw one alignment mark, a crosshair with a ring.

    The mark is drawn twice, first as a wide white halo and then as a thin black
    line, so that it still shows on top of dark parts.

    :param painter: Painter open on the printer, in device pixels.
    :type painter: :class:`~PySide6.QtGui.QPainter`

    :param x: Horizontal position of the mark's centre, device pixels.
    :type x: float

    :param y: Vertical position of the mark's centre, device pixels.
    :type y: float

    :param px_per_mm: Device pixels per paper millimetre.
    :type px_per_mm: float
    """

    arm = _ARM_MM * px_per_mm
    ring = _RING_MM * px_per_mm

    for width_mm, colour in ((_HALO_MM, QtGui.QColor(255, 255, 255)),
                             (_LINE_MM, QtGui.QColor(0, 0, 0))):
        pen = QtGui.QPen(colour)
        pen.setWidthF(width_mm * px_per_mm)
        pen.setCapStyle(QtCore.Qt.PenCapStyle.FlatCap)

        painter.setPen(pen)
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        painter.drawLine(QtCore.QPointF(x - arm, y), QtCore.QPointF(x + arm, y))
        painter.drawLine(QtCore.QPointF(x, y - arm), QtCore.QPointF(x, y + arm))
        painter.drawEllipse(QtCore.QPointF(x, y), ring, ring)


def _draw_label(painter: QtGui.QPainter, text: str, centre: QtCore.QPointF,
                px_per_mm: float) -> None:
    """
    Draw a line of small text on a translucent white box.

    :param painter: Painter open on the printer, in device pixels. Its font, pen
                    and brush are changed.
    :type painter: :class:`~PySide6.QtGui.QPainter`

    :param text: Text to draw.
    :type text: str

    :param centre: Point the box is centred on, device pixels.
    :type centre: :class:`~PySide6.QtCore.QPointF`

    :param px_per_mm: Device pixels per paper millimetre.
    :type px_per_mm: float
    """

    font = QtGui.QFont(painter.font())
    font.setPointSizeF(_LABEL_POINTS)
    painter.setFont(font)

    metrics = QtGui.QFontMetricsF(font, painter.device())
    pad = 0.6 * px_per_mm
    rect = QtCore.QRectF(0.0, 0.0, metrics.horizontalAdvance(text) + 2.0 * pad,
                         metrics.height() + pad)
    rect.moveCenter(centre)

    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(QtGui.QColor(255, 255, 255, 215))
    painter.drawRoundedRect(rect, pad, pad)

    painter.setPen(QtGui.QColor(0, 0, 0))
    painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, text)


def _bar_length(layout: _layout.PrintLayout) -> int:
    """
    Choose the world length the scale bar stands for.

    This is the longest round length from ``_BAR_LENGTHS`` whose printed bar is
    no wider than a third of a page's printable width, or the shortest of them
    when none fits.

    :param layout: The whole job; supplies the scale and the page size.
    :type layout: :class:`~harness_designer.pegboard_print.layout.PrintLayout`

    :returns: Length in world millimetres.
    :rtype: int
    """

    limit = layout.geometry.area_width / 3.0

    for length in _BAR_LENGTHS:
        if length * layout.scale <= limit:
            return length

    return _BAR_LENGTHS[-1]


def _draw_scale_bar(painter: QtGui.QPainter, layout: _layout.PrintLayout,
                    centre_x: float, y: float, px_per_mm: float) -> None:
    """
    Draw a bar whose printed length is a known number of world millimetres.

    Measure it with a ruler against the length written above it, taking the
    print scale into account: if the printed bar is not that long the printer
    scaled the page ("fit to page" and similar settings must be off).

    :param painter: Painter open on the printer, in device pixels.
    :type painter: :class:`~PySide6.QtGui.QPainter`

    :param layout: The whole job; supplies the scale and the page size.
    :type layout: :class:`~harness_designer.pegboard_print.layout.PrintLayout`

    :param centre_x: Horizontal position of the middle of the bar, device
                     pixels.
    :type centre_x: float

    :param y: Vertical position of the bar, device pixels.
    :type y: float

    :param px_per_mm: Device pixels per paper millimetre.
    :type px_per_mm: float
    """

    length = _bar_length(layout)
    width = length * layout.scale * px_per_mm
    tick = 1.2 * px_per_mm
    left = centre_x - width / 2.0

    pen = QtGui.QPen(QtGui.QColor(0, 0, 0))
    pen.setWidthF(0.3 * px_per_mm)
    pen.setCapStyle(QtCore.Qt.PenCapStyle.FlatCap)
    painter.setPen(pen)

    painter.drawLine(QtCore.QPointF(left, y), QtCore.QPointF(left + width, y))
    painter.drawLine(QtCore.QPointF(left, y - tick), QtCore.QPointF(left, y + tick))
    painter.drawLine(QtCore.QPointF(left + width, y - tick), QtCore.QPointF(left + width, y + tick))

    _draw_label(painter, f'{length} mm', QtCore.QPointF(centre_x, y - 2.6 * px_per_mm), px_per_mm)


def draw_page_marks(painter: QtGui.QPainter, layout: _layout.PrintLayout,
                    tile: _layout.Tile, px_per_mm: float) -> None:
    """
    Draw everything on one sheet that is not the peg board itself.

    That is the alignment marks on the edges that will be glued to a neighbour,
    a "joins R2C3" style label naming each neighbouring page, and along the
    bottom the page number with the print scale and a scale bar.

    :param painter: Painter open on the printer, in device pixels with the
                    origin at the paper's top-left corner. Its state is saved
                    and restored.
    :type painter: :class:`~PySide6.QtGui.QPainter`

    :param layout: The whole job.
    :type layout: :class:`~harness_designer.pegboard_print.layout.PrintLayout`

    :param tile: The page being drawn.
    :type tile: :class:`~harness_designer.pegboard_print.layout.Tile`

    :param px_per_mm: Device pixels per paper millimetre.
    :type px_per_mm: float
    """

    geo = layout.geometry
    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

    half = geo.overlap / 2.0
    left = (geo.margin + half) * px_per_mm
    right = (geo.margin + geo.area_width - half) * px_per_mm
    top = (geo.margin + half) * px_per_mm
    bottom = (geo.margin + geo.area_height - half) * px_per_mm
    mid_x = (geo.margin + geo.area_width / 2.0) * px_per_mm
    mid_y = (geo.margin + geo.area_height / 2.0) * px_per_mm

    has_left = tile.col > 0
    has_right = tile.col < layout.cols - 1
    has_up = tile.row > 0
    has_down = tile.row < layout.rows - 1

    # A mark is only worth printing where a neighbour will be glued to that
    # edge (or, for a corner, to either edge that meets there).
    points = []
    for x, side_x in ((left, has_left), (right, has_right)):
        for y, side_y in ((top, has_up), (bottom, has_down)):
            if side_x or side_y:
                points.append((x, y))

    if has_left:
        points.append((left, mid_y))
    if has_right:
        points.append((right, mid_y))
    if has_up:
        points.append((mid_x, top))
    if has_down:
        points.append((mid_x, bottom))

    for x, y in points:
        _draw_crosshair(painter, x, y, px_per_mm)

    # Which page sits beyond each edge, next to the edge's middle mark.
    gap = (_ARM_MM + 4.5) * px_per_mm
    for present, col, row, centre in (
            (has_left, tile.col - 1, tile.row, QtCore.QPointF(left + gap, mid_y)),
            (has_right, tile.col + 1, tile.row, QtCore.QPointF(right - gap, mid_y)),
            (has_up, tile.col, tile.row - 1, QtCore.QPointF(mid_x + gap, top)),
            (has_down, tile.col, tile.row + 1, QtCore.QPointF(mid_x + gap, bottom))):
        if present:
            _draw_label(painter, 'joins ' + _page_name(col, row), centre, px_per_mm)

    # Page id and scale to one side of the bottom-middle crosshair, the scale
    # bar to the other, in the strip along the bottom of the page.
    info_y = (geo.margin + geo.area_height - geo.overlap * 0.25) * px_per_mm
    percent = layout.scale * 100.0
    side = geo.area_width * px_per_mm

    _draw_label(
        painter,
        f'Page {tile.number}/{layout.page_count} {_page_name(tile.col, tile.row)}'
        f'  scale {percent:g}%',
        QtCore.QPointF(mid_x - 0.2 * side, info_y), px_per_mm)

    _draw_scale_bar(painter, layout, mid_x + 0.22 * side, info_y, px_per_mm)

    painter.restore()
