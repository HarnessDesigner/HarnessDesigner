# © 2025-2026 Kevin G. Schlosser

"""
Page-grid maths for printing the peg board at a chosen scale.

Pure Python (no Qt, no GL) so it can be checked on its own. Everything is in
millimetres: *world* millimetres on the peg board, *paper* millimetres on the
sheet. ``scale`` converts between them (``paper = world * scale``), so a scale
of 1.0 prints one world millimetre as one millimetre of paper.

World X runs to the right of the page and world Z runs DOWN the page, which is
how the peg board canvas draws (see ``gl/canvas_pegboard/camera.py``).
"""

import math
from dataclasses import dataclass


# Float noise must not push an exactly-fitting job onto an extra page.
_EPSILON = 1e-6


@dataclass(frozen=True)
class PageGeometry:
    """
    One sheet of paper, after orientation has been applied.

    The values are checked when the object is created (see
    :meth:`__post_init__`), and the class is frozen afterwards.

    * paper_width: Sheet width, mm.
    * paper_height: Sheet height, mm.
    * margin: Blank border on all four sides, mm. Must be at least what the
              printer cannot reach.
    * overlap: How far neighbouring pages overlap, mm. The alignment marks live
               in this strip.
    """

    paper_width: float
    paper_height: float
    margin: float
    overlap: float

    def __post_init__(self):
        """
        Reject a margin or overlap that leaves the sheet unusable.

        The marks sit half an overlap in from each edge, so a pair of them on
        the same axis needs at least one overlap between them; twice the overlap
        therefore has to be smaller than the shorter side of the printable area.

        :raises ValueError: If the margin or overlap is negative, if the margins
                            leave no printable area, or if the overlap is too
                            large for the paper.
        """

        if self.margin < 0.0 or self.overlap < 0.0:
            raise ValueError('The margin and overlap cannot be negative.')

        if self.area_width <= 0.0 or self.area_height <= 0.0:
            raise ValueError('The margin leaves no room to print on this paper.')

        # The marks sit half an overlap in from each edge, so a pair of them
        # on the same axis needs at least one overlap between them.
        if self.overlap * 2.0 >= min(self.area_width, self.area_height):
            raise ValueError('The overlap is too large for this paper.')

    @property
    def area_width(self) -> float:
        """
        Printable width inside the margins.

        :returns: Width, mm.
        :rtype: float
        """

        return self.paper_width - 2.0 * self.margin

    @property
    def area_height(self) -> float:
        """
        Printable height inside the margins.

        :returns: Height, mm.
        :rtype: float
        """

        return self.paper_height - 2.0 * self.margin

    @property
    def step_x(self) -> float:
        """
        Distance from one page's left edge to the next page's left edge.

        :returns: The printable width less the overlap, mm.
        :rtype: float
        """

        return self.area_width - self.overlap

    @property
    def step_y(self) -> float:
        """
        Distance from one page's top edge to the next page's top edge.

        :returns: The printable height less the overlap, mm.
        :rtype: float
        """

        return self.area_height - self.overlap


@dataclass(frozen=True)
class Tile:
    """
    The part of the peg board that one sheet prints.

    * number: 1-based page number, counted left to right then top to bottom.
    * col: 0-based column.
    * row: 0-based row.
    * x0: Left edge of the printable area, world mm.
    * z0: Top edge of the printable area, world mm.
    * x1: Right edge of the printable area, world mm.
    * z1: Bottom edge of the printable area, world mm.
    """

    number: int
    col: int
    row: int
    x0: float
    z0: float
    x1: float
    z1: float


@dataclass(frozen=True)
class PrintLayout:
    """
    The whole print job: which tile goes on which sheet.

    * geometry: The :class:`PageGeometry` of every sheet.
    * scale: Paper millimetres per world millimetre.
    * bounds: ``(x0, z0, x1, z1)`` of the content, world mm.
    * cols: Pages across.
    * rows: Pages down.
    * tiles: Every :class:`Tile`, in print order.
    """

    geometry: PageGeometry
    scale: float
    bounds: tuple[float, float, float, float]
    cols: int
    rows: int
    tiles: tuple[Tile, ...]

    @property
    def page_count(self) -> int:
        """
        Number of sheets in the job.

        :returns: The number of tiles.
        :rtype: int
        """

        return len(self.tiles)

    @property
    def printed_size(self) -> tuple[float, float]:
        """
        Size of the content in the finished, glued-up print.

        :returns: ``(width, height)`` in paper mm.
        :rtype: tuple[float, float]
        """

        x0, z0, x1, z1 = self.bounds
        return (x1 - x0) * self.scale, (z1 - z0) * self.scale

    def tile_at(self, col: int, row: int) -> Tile | None:
        """
        Return the tile at a column and row of the page grid.

        :param col: 0-based column.
        :type col: int

        :param row: 0-based row.
        :type row: int

        :returns: The tile, or ``None`` when the position is outside the grid.
        :rtype: :class:`Tile` | None
        """

        if 0 <= col < self.cols and 0 <= row < self.rows:
            return self.tiles[row * self.cols + col]

        return None


def _pages_needed(content: float, area: float, step: float) -> int:
    """
    Return the number of pages needed along one axis.

    A small tolerance keeps floating point noise from pushing an exactly fitting
    job onto an extra page.

    :param content: Length of the drawing along the axis, paper mm.
    :type content: float

    :param area: Printable length of one page along the axis, mm.
    :type area: float

    :param step: Distance from the start of one page to the start of the next,
                 mm.
    :type step: float

    :returns: Number of pages, at least 1.
    :rtype: int
    """

    if content <= area + _EPSILON:
        return 1

    return 1 + math.ceil((content - area) / step - _EPSILON)


def build_layout(bounds: tuple[float, float, float, float], scale: float,
                 geometry: PageGeometry) -> PrintLayout:
    """
    Split the content into pages.

    The page grid is centred on the content, so the spare room in the last row
    and column is shared between both ends.

    :param bounds: ``(x0, z0, x1, z1)`` of the content, world mm.
    :type bounds: tuple[float, float, float, float]

    :param scale: Paper mm per world mm; must be positive.
    :type scale: float

    :param geometry: The sheet.
    :type geometry: :class:`PageGeometry`

    :returns: The layout, with the tiles in print order.
    :rtype: :class:`PrintLayout`

    :raises ValueError: If the scale is not greater than zero or the bounds have
                        no area.
    """

    if scale <= 0.0:
        raise ValueError('The scale must be greater than zero.')

    x0, z0, x1, z1 = bounds
    if x1 <= x0 or z1 <= z0:
        raise ValueError('There is nothing to print.')

    content_w = (x1 - x0) * scale
    content_h = (z1 - z0) * scale

    cols = _pages_needed(content_w, geometry.area_width, geometry.step_x)
    rows = _pages_needed(content_h, geometry.area_height, geometry.step_y)

    covered_w = geometry.area_width + (cols - 1) * geometry.step_x
    covered_h = geometry.area_height + (rows - 1) * geometry.step_y

    # Paper mm -> world mm; the grid's top-left corner so the content is centred.
    start_x = x0 - (covered_w - content_w) / 2.0 / scale
    start_z = z0 - (covered_h - content_h) / 2.0 / scale

    area_w = geometry.area_width / scale
    area_h = geometry.area_height / scale
    step_x = geometry.step_x / scale
    step_y = geometry.step_y / scale

    tiles = []
    for row in range(rows):
        for col in range(cols):
            left = start_x + col * step_x
            top = start_z + row * step_y

            tiles.append(Tile(
                row * cols + col + 1, col, row, left, top, left + area_w, top + area_h))

    return PrintLayout(geometry, scale, (x0, z0, x1, z1), cols, rows, tuple(tiles))


def fit_scale(bounds: tuple[float, float, float, float], cols: int, rows: int,
              geometry: PageGeometry) -> float:
    """
    Return the largest scale at which the content fits a given page grid.

    :param bounds: ``(x0, z0, x1, z1)`` of the content, world mm.
    :type bounds: tuple[float, float, float, float]

    :param cols: Pages across; values below 1 are treated as 1.
    :type cols: int

    :param rows: Pages down; values below 1 are treated as 1.
    :type rows: int

    :param geometry: The sheet.
    :type geometry: :class:`PageGeometry`

    :returns: Paper mm per world mm.
    :rtype: float

    :raises ValueError: If the bounds have no area.
    """

    x0, z0, x1, z1 = bounds
    if x1 <= x0 or z1 <= z0:
        raise ValueError('There is nothing to print.')

    cols = max(1, cols)
    rows = max(1, rows)

    covered_w = geometry.area_width + (cols - 1) * geometry.step_x
    covered_h = geometry.area_height + (rows - 1) * geometry.step_y

    return min(covered_w / (x1 - x0), covered_h / (z1 - z0))
