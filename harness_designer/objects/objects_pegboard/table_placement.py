# © 2025-2026 Kevin G. Schlosser

"""Nearest-free-spot placement for a new peg-board floating wire table.

Run exactly once, at the moment a :class:`PJTPegboardTable` row is created
alongside its owning anchor (see ``pegboard_table.py``) -- not an ongoing
constraint; the user is free to drag a table on top of anything afterward.

Deliberately takes plain ``(min_x, min_z, max_x, max_z)`` obstacle rects
rather than live view objects/a canvas, so the actual search is a pure,
independently testable function -- the caller is responsible for gathering
those rects from whatever's actually in view (each object's own
:attr:`BaseVar.aabb`, X/Z only: peg-board is a top-down layout, so Y --
height off the board -- has no bearing on whether two footprints overlap).
Mirrors ``objects_schematic.auto_arrange._rects_overlap`` exactly (same
half-open overlap test), since that module already established the
convention for this codebase.
"""

from typing import TYPE_CHECKING, Union as _Union

import math
from collections.abc import Iterable

from ...geometry import point as _point
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import base_pegboard as _base_pegboard


# Ring expansion step, and how many candidate angles are sampled per ring --
# a fixed angle count (rather than one that grows with the ring's own
# circumference) is a deliberately simple, adequate-for-this-purpose
# choice: this runs once per new table, not per frame, so the search
# doesn't need to be more thorough than "good enough to reliably clear a
# normal peg-board's worth of clutter" -- see _MAX_RINGS's own comment for
# the failure-mode this trades against.
_ANGLE_SAMPLES = 16

# Hard cap so a pathologically cluttered board can't turn this into an
# unbounded search -- past this many rings, the anchor's own position is
# used as a last-resort fallback (better than hanging, and the user can
# always drag the table afterward anyway).
_MAX_RINGS = 200


@_check_types.do
def _rect_overlaps(a: tuple[float, float, float, float],
                   b: tuple[float, float, float, float]) -> bool:
    """
    Test two X/Z rectangles for overlap.

    The same half open test as
    ``objects_schematic.auto_arrange._rects_overlap``, so touching edges do not
    count.

    :param a: ``(min_x, min_z, max_x, max_z)`` of the first rectangle.
    :type a: tuple[float, float, float, float]

    :param b: ``(min_x, min_z, max_x, max_z)`` of the second rectangle.
    :type b: tuple[float, float, float, float]

    :returns: True if they overlap.
    :rtype: bool
    """

    a_min_x, a_min_z, a_max_x, a_max_z = a
    b_min_x, b_min_z, b_max_x, b_max_z = b

    return not (a_max_x <= b_min_x or b_max_x <= a_min_x
                or a_max_z <= b_min_z or b_max_z <= a_min_z)


@_check_types.do
def _table_rect(center_x: float, center_z: float, width: float,
                height: float) -> tuple[float, float, float, float]:
    """
    Build the rectangle of a table from its center and size.

    :param center_x: X of the center.
    :type center_x: float

    :param center_z: Z of the center.
    :type center_z: float

    :param width: Width along X.
    :type width: float

    :param height: Height along Z.
    :type height: float

    :returns: ``(min_x, min_z, max_x, max_z)``.
    :rtype: tuple[float, float, float, float]
    """

    half_w = width / 2.0
    half_h = height / 2.0
    return (center_x - half_w, center_z - half_h,
            center_x + half_w, center_z + half_h)


@_check_types.do
def _is_free(center_x: float, center_z: float, width: float, height: float,
            obstacles: list[tuple[float, float, float, float]]) -> bool:
    """
    Test whether a table at a position overlaps no obstacle.

    :param center_x: X of the table's center.
    :type center_x: float

    :param center_z: Z of the table's center.
    :type center_z: float

    :param width: Table width.
    :type width: float

    :param height: Table height.
    :type height: float

    :param obstacles: ``(min_x, min_z, max_x, max_z)`` rectangles to avoid.
    :type obstacles: list[tuple[float, float, float, float]]

    :returns: True if the spot is free.
    :rtype: bool
    """

    candidate = _table_rect(center_x, center_z, width, height)
    return not any(_rect_overlaps(candidate, obstacle) for obstacle in obstacles)


@_check_types.do
def find_free_position(
    anchor_center: _point.Point, width: float, height: float,
    obstacles: list[tuple[float, float, float, float]],
) -> _point.Point:
    """
    Find a spot near an anchor where a table overlaps no obstacle.

    An expanding ring search: the anchor position itself first, then rings of
    ``_ANGLE_SAMPLES`` points at growing radius, stepped by the table's smaller
    dimension. The first free spot is returned, which is no farther than any ring
    already tried but not necessarily the nearest free point of all (a discrete
    search cannot promise that, and a one time placement does not need it). When
    ``_MAX_RINGS`` rings find nothing, the anchor position is returned, so that a
    very cluttered board still gets a table; the user can drag it afterwards.

    :param anchor_center: Position the search starts from, normally the owning
                          anchor's peg board position. Its Y is ignored.
    :type anchor_center: :class:`~harness_designer.geometry.point.Point`

    :param width: Table width in world units.
    :type width: float

    :param height: Table height in world units.
    :type height: float

    :param obstacles: X/Z footprints to avoid, as ``(min_x, min_z, max_x, max_z)``.
                      Include the anchor's own footprint if the table should not
                      sit on top of it.
    :type obstacles: list[tuple[float, float, float, float]]

    :returns: The chosen center of the table, at Y=0.0. Depth on the board, which
              sets the draw order in this top down view, is decided later by what
              stores the result (``PJTPegboardTablesTable.insert`` raises it to
              ``TABLE_DEPTH_Y``).
    :rtype: :class:`~harness_designer.geometry.point.Point`
    """

    ax, az = anchor_center.x, anchor_center.z

    if _is_free(ax, az, width, height, obstacles):
        return _point.Point(ax, 0.0, az)

    step = max(min(width, height), 1.0)

    for ring in range(1, _MAX_RINGS + 1):
        radius = ring * step

        for sample in range(_ANGLE_SAMPLES):
            angle = (2.0 * math.pi * sample) / _ANGLE_SAMPLES
            cx = ax + (radius * math.cos(angle))
            cz = az + (radius * math.sin(angle))

            if _is_free(cx, cz, width, height, obstacles):
                return _point.Point(cx, 0.0, cz)

    return _point.Point(ax, 0.0, az)


@_check_types.do
def obstacle_rects_from_objects(
    objects: Iterable["_base_pegboard.BasePegboard"],
    exclude: _Union["_base_pegboard.BasePegboard", None] = None,
) -> list[tuple[float, float, float, float]]:
    """
    Collect the X/Z footprints of view objects from their bounding boxes.

    Objects with no VBO have no computed box and are skipped.

    :param objects: Peg board view objects, for example the objects in view.
    :type objects: Iterable[:class:`~harness_designer.objects.objects_pegboard.base_pegboard.BasePegboard`]

    :param exclude: One object to leave out, for example the table's owning anchor
                    if the table may sit on it, or None.
    :type exclude: :class:`~harness_designer.objects.objects_pegboard.base_pegboard.BasePegboard` | None

    :returns: Rectangles ready for :func:`find_free_position`.
    :rtype: list[tuple[float, float, float, float]]
    """

    rects = []
    for obj in objects:
        if obj is exclude:
            continue

        if obj.vbo is None:
            continue

        min_x, _min_y, min_z = obj.aabb[0]
        max_x, _max_y, max_z = obj.aabb[1]
        rects.append((float(min_x), float(min_z), float(max_x), float(max_z)))

    return rects
