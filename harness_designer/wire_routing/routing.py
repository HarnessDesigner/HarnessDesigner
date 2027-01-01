# © 2025-2026 Kevin G. Schlosser

"""
Orthogonal (horizontal and vertical only) routing for schematic wires.

The main entry point is :func:`route`: given a project and a wire's two
world ``(x, z)`` end points, it returns the minimal list of interior bend
points for a path that:

* never crosses a housing, a splice, a note or a terminal's wire stub
  cylinder (hard obstacles), and
* never runs along the same lane as another already connected wire's segment
  (crossing it at a right angle is fine).

:class:`RoutingFrame` routes a whole batch of wires over one shared grid,
:func:`plan_shift` lets wires follow a moved object without a new search, and
:func:`segment_blocked` and :func:`free_segment_blocked` test single hand
placed or dragged segments.

Routing happens on a *compressed* grid rather than a uniform one: the grid
lines always include the two end points exactly (so nothing needs snapping
or stub connecting) plus every nearby obstacle's edges, with uniform lanes
filled in between for room to jog around obstacles. The lane pitch, and the
centre to centre gap kept between parallel wires, is one cavity's height
(:func:`_lane_spacing`), the pitch terminals already stack at, with the
lattice anchored at the start so a bundle leaving a housing stays evenly
spaced. A* (4-directional, state = node plus arrival direction, with a bend
cost penalty so straighter runs are preferred) finds the path; consecutive
nodes that do not turn are then collapsed away, so a wire that does not need
to bend at all comes back with an empty waypoint list.
"""

from collections.abc import Container, Iterable
from typing import NamedTuple, TYPE_CHECKING, Union as _Union

import bisect
import heapq
import math
import numpy as np

from .. import config as _config
from .. import bounds as _bounds
from ..geometry import cavity_layout as _cavity_layout
from .. import check_types as _check_types


# The four per-run arrays the vectorised run tests work on:
# (horizontal, lane, lo, hi), one entry per run.
_Runs = tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]

if TYPE_CHECKING:
    from ..objects import project as _project
    from ..objects import wire as _wire_obj
    from .. import objects as _objects
    from ..objects.objects_schematic import terminal as _terminal_schematic


try:
    from . import astar as _astar_ext
except ImportError:
    # The compiled search hasn't been built in this environment -- the pure
    # Python one (same rules, same results, much slower) takes over.
    _astar_ext = None


Config = _config.Config.editor_schematic

# Grid coordinates are rounded to 6 decimals, so scaling by 10 ** 6 makes them
# exact integers for the compiled search.
_SCALE = 1_000_000

# Extra cost added at every turn -- keeps A* from taking a longer but
# straighter path over a shorter one with more bends only when the
# difference is small; a large detour still wins on raw distance.
_BEND_COST_FACTOR = 4.0

_EPS = 1e-6

# Tolerance on the "is this lane at least one spacing away" comparison. Every
# coordinate here comes from float32 storage (noise of a few 1e-6 at the
# magnitudes involved), and terminals sit at EXACTLY one lane spacing apart, so
# a neighbour that is precisely one pitch away can measure a hair under it.
# 1e-3 mm is far above that noise and far below anything visible.
_LANE_EPS = 1e-3


@_check_types.do
def _lane_spacing() -> float:
    """
    Return the gap kept between parallel wires, which is also the lane pitch.

    The value is the centre-to-centre distance of one cavity height. Terminals
    stack at exactly that pitch inside a housing, so using it for the lanes too
    keeps a bundle of wires evenly spaced from the terminals all the way along
    their run, instead of fanning out wider once past the stubs.

    It is font driven (see :func:`~harness_designer.geometry.cavity_layout.
    compute_stack_geometry`) and the font metrics only exist once the app has
    built its glyph atlas, so it cannot be a constant. Until then (or if it is
    ever not positive) ``Config.layout.wire_spacing`` is returned, so the router
    never sees a zero pitch.

    :returns: The lane pitch in mm.
    :rtype: float
    """

    spacing = _cavity_layout.compute_stack_geometry(1).cavity_height

    if spacing > 0.0:
        return spacing

    return Config.layout.wire_spacing


@_check_types.do
def _terminal_cylinder_rect(
    term2d: "_terminal_schematic.Terminal"
) -> tuple[float, float, float, float] | None:

    """
    Return the world rect of one schematic terminal's wire stub cylinder.

    The rect covers the terminal's own rendered cylinder (``_cylinder_start`` to
    ``_wire_position``, the same black cylinder
    :meth:`~harness_designer.objects.objects_schematic.terminal.Terminal.render`
    draws). It is always axis aligned because a housing can only be rotated in
    90 degree steps (see ``ui/widgets/context_menus.py``'s ``Rotate2DMenu``), so
    the segment is purely horizontal or purely vertical in world space.

    Only the axis across the cylinder's length is padded, by half of
    ``Config.object_sizes.wire.diameter`` (its rendered radius), which matches
    the real rendered thickness. The length axis is left exact, with no margin,
    since one end (``_wire_position``) is exactly where a wire attaches.

    ``_cylinder_start`` and ``_wire_position`` are only set as instance
    attributes inside ``Terminal.__init__``'s ``if cavity is not None:`` branch,
    so ``_geometry`` is tested first (the same as ``wire_routing.reroute.
    _terminal_exit_stub_point`` does) rather than touching either of them and
    risking an ``AttributeError``.

    :param term2d: The schematic view of the terminal.
    :type term2d:
        :class:`~harness_designer.objects.objects_schematic.terminal.Terminal`

    :returns: ``(min_x, min_z, max_x, max_z)``, or ``None`` for a terminal with
        no seated cavity yet or with a degenerate (zero length) cylinder.
    :rtype: tuple[float, float, float, float] or None
    """

    if term2d._geometry is None:  # NOQA
        return None

    cyl_start = term2d._cylinder_start  # NOQA
    wire_pos = term2d._wire_position  # NOQA

    x1, z1 = float(cyl_start.x), float(cyl_start.z)
    x2, z2 = float(wire_pos.x), float(wire_pos.z)

    min_x, max_x = min(x1, x2), max(x1, x2)
    min_z, max_z = min(z1, z2), max(z1, z2)

    if max_x - min_x < _EPS and max_z - min_z < _EPS:
        return None

    half_width = Config.object_sizes.wire.diameter / 2.0
    if max_x - min_x < max_z - min_z:
        min_x -= half_width
        max_x += half_width
    else:
        min_z -= half_width
        max_z += half_width

    return min_x, min_z, max_x, max_z


@_check_types.do
def _terminal_cylinder_rects(
    project: "_project.Project",
    lo_x: float,
    lo_z: float,
    hi_x: float,
    hi_z: float,
    exclude: Iterable["_objects.ObjectBase"] = ()
) -> list[tuple[float, float, float, float]]:

    """
    Return the terminal stub cylinder rects that overlap a window.

    Each rect comes from :func:`_terminal_cylinder_rect`.

    ``project.terminals`` is walked fresh on every call rather than reading a
    pooled array (unlike the housing, splice and note rects of
    :func:`_housing_rects`). There is no bounds pool row for a cylinder's own
    footprint: a terminal's pooled OBB/AABB is its NAME label's box, used for
    click selection (see the ``obb``/``aabb`` properties in
    ``objects_schematic/terminal.py``), which is an entirely different box.
    Adding one would mean a new pooled slot kept live through every terminal
    construction, move, rotation and delete for what is, today, a single
    feature. :func:`attached_splice_rects` likewise walks ``project.splices``
    fresh on each call.

    :param project: The project whose terminals are tested.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param lo_x: Minimum x of the window, in mm.
    :type lo_x: float

    :param lo_z: Minimum z of the window, in mm.
    :type lo_z: float

    :param hi_x: Maximum x of the window, in mm.
    :type hi_x: float

    :param hi_z: Maximum z of the window, in mm.
    :type hi_z: float

    :param exclude: Terminal objects to leave out.
    :type exclude: Iterable[:class:`~harness_designer.objects.ObjectBase`]

    :returns: One ``(min_x, min_z, max_x, max_z)`` per overlapping cylinder.
    :rtype: list[tuple[float, float, float, float]]
    """

    rects = []
    for terminal in project.terminals:
        if terminal in exclude:
            continue

        rect = _terminal_cylinder_rect(terminal.objschematic)
        if rect is None:
            continue

        min_x, min_z, max_x, max_z = rect
        if max_x < lo_x or hi_x < min_x or max_z < lo_z or hi_z < min_z:
            continue

        rects.append(rect)

    return rects


@_check_types.do
def attached_terminal_cylinder_rects(
    project: "_project.Project",
    wire: "_wire_obj.Wire"
) -> list[tuple[float, float, float, float]]:

    """
    Return the cylinder rects of the terminals a wire is attached to.

    This is the :class:`RoutingFrame` batch mirror of
    :func:`attached_splice_rects`, for the identical reason: the wire's own
    mandatory exit geometry (see ``wire_routing.reroute.
    _terminal_exit_stub_point``) legitimately starts right where this rect is
    (at ``_wire_position``, its far end), so it must not count as an obstacle
    for THIS wire. Every other wire still sees it.

    :param project: The project. Not used by this function.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wire: The wire whose start and stop siblings are examined.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :returns: One ``(min_x, min_z, max_x, max_z)`` per attached terminal that
        has a cylinder.
    :rtype: list[tuple[float, float, float, float]]
    """

    from ..objects import terminal as _terminal_obj
    from ..objects import wire as _wire_facade

    rects = []
    for sibling in (wire.start_sibling, wire.stop_sibling):
        sibling = _wire_facade.schematic_end(wire, sibling)

        if not isinstance(sibling, _terminal_obj.Terminal):
            continue

        rect = _terminal_cylinder_rect(sibling.objschematic)
        if rect is not None:
            rects.append(rect)

    return rects


@_check_types.do
def _obstacle_excludes(
    project: "_project.Project",
    ignore_wire: _Union["_wire_obj.Wire", None]
) -> tuple[list, list]:

    """
    Return what is not an obstacle to one particular wire.

    That is the splices and terminals the wire is directly attached to, plus the
    shield ring of the wire's own cable (see
    :func:`~harness_designer.wire_routing.shield_ring.excluded_for`).

    Split out of :func:`_obstacle_rects` so that :func:`free_segment_blocked`
    can use it to query the two rect sources separately (it needs to tell a
    housing or splice hit from a terminal cylinder hit, to report a more
    specific reason).

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param ignore_wire: The wire being routed, or ``None``.
    :type ignore_wire: :class:`~harness_designer.objects.wire.Wire` or None

    :returns: ``(exclude_aabb_indices, exclude_terminals)``: the splice AABB
        pool row indices for :func:`_housing_rects` and the terminal objects for
        :func:`_terminal_cylinder_rects`. Both are empty when *ignore_wire* is
        ``None``.
    :rtype: tuple[list, list]
    """

    exclude_aabb = []
    exclude_terminals = []

    if ignore_wire is not None:
        from ..objects import terminal as _terminal_obj

        from . import shield_ring as _shield_ring

        for splice in project.splices:
            if splice in (ignore_wire.start_sibling, ignore_wire.stop_sibling) or _shield_ring.excluded_for(ignore_wire, splice):
                exclude_aabb.append(splice.objschematic._aabb_index)  # NOQA

        for sibling in (ignore_wire.start_sibling, ignore_wire.stop_sibling):
            if isinstance(sibling, _terminal_obj.Terminal):
                exclude_terminals.append(sibling)

    return exclude_aabb, exclude_terminals


@_check_types.do
def _housing_rects(
    project: "_project.Project",
    lo_x: float,
    lo_z: float,
    hi_x: float,
    hi_z: float,
    exclude: Iterable[int] = ()
) -> list[tuple[float, float, float, float]]:

    """
    Return the padded boxes of housings, splices and notes in a window.

    Each world AABB is padded out by half of the lane spacing
    (:func:`_lane_spacing`) and kept when it overlaps the window.

    The boxes are read straight out of the schematic view's AABB array pool
    (``bounds_manager.editor_schematic.aabb``) rather than by walking
    ``project.housings``/``splices``/``notes`` and asking each object for its
    bounds: every such object's ``BaseSchematic`` registers its slot under
    ``bounds.TAG_OBSTACLE``, and that slot is the very memory the object's own
    position updates write into, so the rows are always current with nothing to
    rebuild. Selecting, padding and window filtering are all single numpy
    operations over the whole array.

    A row with no real extent (an object that has no geometry yet, e.g. a note
    with no position, whose row still holds the sentinel) is skipped *before*
    padding, otherwise the padding alone would turn it into a phantom obstacle.

    The padding matters because :func:`route` and :func:`_astar` only ever test
    a single centreline point or edge against these rects. A wire is a real
    cylinder ``Config.object_sizes.wire.diameter`` wide, not an infinitely thin
    line, so a centreline running exactly along an obstacle's edge would still
    visually overlap it. Padding the obstacle first makes "centreline clear of
    the padded rect" equivalent to "the wire's own edge clear of the real rect",
    using the same buffer that :func:`_edge_too_close_to_wire` enforces between
    two parallel wires: one consistent "stay this far off anything" rule.

    Only HALF the spacing is used, not the full amount: the spacing is a wire to
    wire centreline gap, so each side only needs to give up half of it, and a
    terminal's mandatory straight exit stub (see ``reroute.
    _terminal_exit_stub_point`` and ``Config.layout.terminal_stub_length``, 2mm
    by default) starts right at the housing's edge. Padding a full 3mm out from
    the housing would put the stub's end inside the blocked zone, so the two
    rules would fight each other. 1.5mm leaves the 2mm stub clear.

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param lo_x: Minimum x of the window, in mm.
    :type lo_x: float

    :param lo_z: Minimum z of the window, in mm.
    :type lo_z: float

    :param hi_x: Maximum x of the window, in mm.
    :type hi_x: float

    :param hi_z: Maximum z of the window, in mm.
    :type hi_z: float

    :param exclude: AABB pool row indices to leave out (a splice the wire being
        routed is directly attached to, see :func:`_obstacle_excludes`). A
        housing's real attach point (a terminal's stub) always sits outside the
        housing's body, but a wire's fixed end sits exactly AT its splice's
        centre, deep inside that splice's AABB. :func:`segment_blocked` tests a
        dragged segment's own end points directly (unlike :func:`_astar`, which
        never tests the wire's start and goal), so without this exclusion every
        segment next to a splice attached wire would read as permanently blocked
        by its own splice.
    :type exclude: Iterable[int]

    :returns: One ``(min_x, min_z, max_x, max_z)`` per overlapping obstacle.
    :rtype: list[tuple[float, float, float, float]]
    """

    margin = _lane_spacing() / 2.0

    pool = project.mainframe.bounds_manager.editor_schematic.aabb

    rows = pool.rows_tagged(
        _bounds.TAG_OBSTACLE, list(exclude)).astype(np.float64)

    # rows[:, 0] is each box's min corner, rows[:, 1] its max corner,
    # both (x, y, z) -- this view is top-down, so only x/z matter.
    min_x = rows[:, 0, 0]
    min_z = rows[:, 0, 2]
    max_x = rows[:, 1, 0]
    max_z = rows[:, 1, 2]

    keep = (max_x > min_x) & (max_z > min_z)

    min_x = min_x - margin
    min_z = min_z - margin
    max_x = max_x + margin
    max_z = max_z + margin

    keep &= ~((max_x < lo_x) | (hi_x < min_x) | (max_z < lo_z) | (hi_z < min_z))

    rects = np.stack(
        (min_x[keep], min_z[keep], max_x[keep], max_z[keep]), axis=1)

    return [tuple(rect) for rect in rects.tolist()]


@_check_types.do
def _obstacle_rects(
    project: "_project.Project",
    lo_x: float,
    lo_z: float,
    hi_x: float,
    hi_z: float,
    ignore_wire: _Union["_wire_obj.Wire", None] = None
) -> list[tuple[float, float, float, float]]:

    """
    Return every hard obstacle that a routed path may never cross.

    The list holds the padded housing, splice and note boxes (see
    :func:`_housing_rects`) PLUS every terminal's wire stub cylinder (see
    :func:`_terminal_cylinder_rects`) that overlaps the window. A cylinder is
    padded by its own rendered half thickness instead of by half the lane
    spacing: it is a real, thin, visible object, not a keep away buffer.

    It is a single merged list since :func:`route`, :func:`_astar` and the drag
    blocked checks only ever need "blocked or not", never which kind of
    obstacle. The one place that does care (:func:`free_segment_blocked`, for
    its distinct ``'housing'`` and ``'terminal'`` reasons) queries the two
    sources separately instead of calling this.

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param lo_x: Minimum x of the window, in mm.
    :type lo_x: float

    :param lo_z: Minimum z of the window, in mm.
    :type lo_z: float

    :param hi_x: Maximum x of the window, in mm.
    :type hi_x: float

    :param hi_z: Maximum z of the window, in mm.
    :type hi_z: float

    :param ignore_wire: A wire whose own splices and terminals (see
        :func:`_obstacle_excludes`) are left out. This is a single wire
        exclusion only: :class:`RoutingFrame`'s whole scene bake has no one wire
        to give here, and instead un-paints and re-paints each batch wire's own
        splice and terminal rects around its search turn (see
        :meth:`RoutingFrame.route`, fed by :func:`attached_splice_rects` and
        :func:`attached_terminal_cylinder_rects`).
    :type ignore_wire: :class:`~harness_designer.objects.wire.Wire` or None

    :returns: One ``(min_x, min_z, max_x, max_z)`` per obstacle.
    :rtype: list[tuple[float, float, float, float]]
    """

    exclude_aabb, exclude_terminals = _obstacle_excludes(project, ignore_wire)

    return (
        _housing_rects(
            project, lo_x, lo_z, hi_x, hi_z, exclude=exclude_aabb) +
        _terminal_cylinder_rects(
            project, lo_x, lo_z, hi_x, hi_z, exclude=exclude_terminals))


@_check_types.do
def _wire_segments(
    project: "_project.Project",
    lo_x: float,
    lo_z: float,
    hi_x: float,
    hi_z: float,
    ignore_wire: _Union["_wire_obj.Wire", None] = None,
    skip_wires: frozenset["_wire_obj.Wire"] = frozenset()
) -> np.ndarray:

    """
    Return the segments of other connected wires near a window.

    Segments within one lane spacing of the window are returned. They are read
    from the schematic view's segment pool
    (``bounds_manager.editor_schematic.segments``, see
    :class:`~harness_designer.bounds.segment_pool.SegmentPool`): every wire
    keeps its path registered there, so nothing is re-queried from the database
    or rebuilt per call. Every edge :func:`_edge_too_close_to_wire` tests lies
    inside the window, so a segment further than the lane spacing from it can
    never be a match.

    An unconnected (still being drawn) wire is left out too, since it is not
    really "there" yet (see ``objects.wire.Wire.is_connected``).

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param lo_x: Minimum x of the window, in mm.
    :type lo_x: float

    :param lo_z: Minimum z of the window, in mm.
    :type lo_z: float

    :param hi_x: Maximum x of the window, in mm.
    :type hi_x: float

    :param hi_z: Maximum z of the window, in mm.
    :type hi_z: float

    :param ignore_wire: The wire currently being routed, so it never blocks its
        own re-route.
    :type ignore_wire: :class:`~harness_designer.objects.wire.Wire` or None

    :param skip_wires: Other wires to leave out, used while routing several
        wires attached to the same object being moved together (a housing drag,
        see the ``skip_wires`` of ``reroute.reroute_wire``) for the siblings not
        yet settled into a final path this pass. An unsettled sibling's current
        segments are stale (about to be recomputed), so treating them as a hard
        obstacle only makes the router dodge a path that is already about to
        change, and can make two siblings each dodge the other's stale position
        back and forth every frame instead of ever settling. No wire outside the
        batch is affected.
    :type skip_wires: frozenset[:class:`~harness_designer.objects.wire.Wire`]

    :returns: An ``(S, 2, 2)`` float64 array: ``[s, 0]`` is a segment's start
        and ``[s, 1]`` its end, each ``(x, z)``.
    :rtype: numpy.ndarray
    """

    exclude = []

    # A wire that is still being drawn is not in project.wires yet (it is added
    # when it is finished) but is already in the pool, so it is named directly.
    if ignore_wire is not None:
        exclude.append(ignore_wire.objschematic)

    for wire in project.schematic_wires:
        if wire is ignore_wire or wire in skip_wires or not wire.is_connected:
            exclude.append(wire.objschematic)

    spacing = _lane_spacing()
    pool = project.mainframe.bounds_manager.editor_schematic.segments

    segments = pool.segments(
        exclude, (lo_x - spacing, lo_z - spacing, hi_x + spacing, hi_z + spacing))

    return segments.astype(np.float64)


@_check_types.do
def _build_axis(
    a: float,
    b: float,
    extra_lines: list[float],
    lo: float,
    hi: float,
    pitch: float
) -> np.ndarray:

    """
    Build the grid lines along one axis for a single wire search.

    The lines are *a* and *b* themselves, every value in *extra_lines* that
    falls within ``[lo, hi]``, plus lanes at every *pitch* step from *a* across
    that same range. They are scaled by ``_SCALE`` and rounded to integers,
    which is what makes them exact.

    The lanes are anchored at *a* (the start, where terminals stack at this same
    pitch) rather than at the edge of the window, so a wire's lanes line up with
    its own terminal's coordinate and with its neighbours'. *b* only contributes
    its own exact coordinate: a second lattice anchored there would roughly
    quadruple the grid for little visible gain.

    :param a: Start coordinate on this axis, in mm; the lattice anchor.
    :type a: float

    :param b: Stop coordinate on this axis, in mm.
    :type b: float

    :param extra_lines: Obstacle edge coordinates on this axis, in mm.
    :type extra_lines: list[float]

    :param lo: Low limit of the window on this axis, in mm.
    :type lo: float

    :param hi: High limit of the window on this axis, in mm.
    :type hi: float

    :param pitch: Distance between lanes, in mm.
    :type pitch: float

    :returns: Sorted, unique int64 grid coordinates, scaled by ``_SCALE``.
    :rtype: numpy.ndarray
    """

    first = math.ceil((lo - a) / pitch)
    last = math.floor((hi - a) / pitch)

    parts = [np.array((a, b)), a + np.arange(first, last + 1) * pitch]

    if extra_lines:
        lines = np.array(extra_lines)
        parts.append(lines[(lines >= lo) & (lines <= hi)])

    return np.unique(np.rint(np.concatenate(parts) * _SCALE).astype(np.int64))


@_check_types.do
def _node_blocked(
    x: float,
    z: float,
    rects: list[tuple[float, float, float, float]]
) -> bool:

    """
    Test whether a grid point lies strictly inside any obstacle rect.

    A point on a boundary line is not blocked, so a path may hug an obstacle.

    :param x: X coordinate of the point, in mm.
    :type x: float

    :param z: Z coordinate of the point, in mm.
    :type z: float

    :param rects: Obstacle rects as ``(min_x, min_z, max_x, max_z)``.
    :type rects: list[tuple[float, float, float, float]]

    :returns: ``True`` when the point is inside a rect.
    :rtype: bool
    """

    for min_x, min_z, max_x, max_z in rects:
        if min_x + _EPS < x < max_x - _EPS and min_z + _EPS < z < max_z - _EPS:
            return True

    return False


@_check_types.do
def _edge_crosses_obstacle(
    x1: float,
    z1: float,
    x2: float,
    z2: float,
    rects: list[tuple[float, float, float, float]]
) -> bool:

    """
    Test whether an axis aligned edge cuts through any obstacle interior.

    This is a true overlap test (does the edge's span on its own axis overlap
    the rect's span at all), not containment, so an edge whose end points
    straddle a rect, or that passes all the way through, still registers as
    blocked.

    For an A* edge between adjacent compressed grid nodes this coincides with
    containment anyway (:func:`_build_axis` always adds every nearby obstacle's
    edges as grid lines, so such an edge can never straddle a rect's boundary).
    But :func:`segment_blocked` also calls this with arbitrary points that are
    not grid aligned (live interior segment dragging, see
    ``drag_handlers.editor_schematic.wire``), where that invariant does not
    hold: containment alone let a segment slice straight through a housing's
    interior undetected as long as it also extended past the housing on either
    side.

    :param x1: X of the first end of the edge.
    :type x1: float

    :param z1: Z of the first end of the edge.
    :type z1: float

    :param x2: X of the second end of the edge.
    :type x2: float

    :param z2: Z of the second end of the edge.
    :type z2: float

    :param rects: Obstacle rects as ``(min_x, min_z, max_x, max_z)``.
    :type rects: list[tuple[float, float, float, float]]

    :returns: ``True`` when the edge passes through a rect's interior.
    :rtype: bool
    """

    for min_x, min_z, max_x, max_z in rects:
        if z1 == z2:
            if (
                min_z + _EPS < z1 < max_z - _EPS and
                max(x1, x2) > min_x + _EPS and
                min(x1, x2) < max_x - _EPS
            ):
                return True
        else:
            if (
                min_x + _EPS < x1 < max_x - _EPS and
                max(z1, z2) > min_z + _EPS and
                min(z1, z2) < max_z - _EPS
            ):
                return True

    return False


@_check_types.do
def _edge_too_close_to_wire(
    x1: float,
    z1: float,
    x2: float,
    z2: float,
    segments: list[tuple[tuple[float, float], tuple[float, float]]],
    spacing: float
) -> bool:

    """
    Test whether an edge runs too close beside another wire's segment.

    A match needs a segment with the same orientation, closer than *spacing*
    across, with an overlapping stretch along the run (touching at a single
    point does not count). A perpendicular crossing never matches: wires may
    freely cross at a right angle, only running the same lane too closely is
    disallowed.

    :param x1: X of the first end of the edge.
    :type x1: float

    :param z1: Z of the first end of the edge.
    :type z1: float

    :param x2: X of the second end of the edge.
    :type x2: float

    :param z2: Z of the second end of the edge.
    :type z2: float

    :param segments: Other wires' segments as ``((x, z), (x, z))`` pairs.
    :type segments: list[tuple[tuple[float, float], tuple[float, float]]]

    :param spacing: The lane spacing (see :func:`_lane_spacing`). It is passed
        in rather than looked up here because a ``Config`` attribute read costs
        far more than the geometry test itself.
    :type spacing: float

    :returns: ``True`` when the edge runs too close to a segment.
    :rtype: bool
    """

    horizontal = abs(z1 - z2) < _EPS

    if horizontal:
        this_lo, this_hi = min(x1, x2), max(x1, x2)
        fixed = z1
    else:
        this_lo, this_hi = min(z1, z2), max(z1, z2)
        fixed = x1

    for (sx1, sz1), (sx2, sz2) in segments:
        seg_horizontal = abs(sz1 - sz2) < _EPS
        if seg_horizontal != horizontal:
            continue

        if horizontal:
            if abs(sz1 - fixed) >= spacing - _LANE_EPS:
                continue

            s_lo, s_hi = min(sx1, sx2), max(sx1, sx2)
        else:
            if abs(sx1 - fixed) >= spacing - _LANE_EPS:
                continue

            s_lo, s_hi = min(sz1, sz2), max(sz1, sz2)

        if max(this_lo, s_lo) < min(this_hi, s_hi) - _EPS:
            return True

    return False


@_check_types.do
def segment_blocked(
    project: "_project.Project",
    p1: tuple[float, float],
    p2: tuple[float, float],
    ignore_wire: _Union["_wire_obj.Wire", None] = None
) -> bool:

    """
    Test whether one orthogonal edge between two points is blocked.

    The edge is blocked when it crosses a housing, splice, note or terminal
    stub cylinder, or runs closer than the lane spacing to another connected
    wire's parallel lane over any overlapping stretch.

    This is the single edge equivalent of what :func:`_astar` checks per grid
    step, exposed for a live interactive drag (see
    ``drag_handlers.editor_schematic.wire``) to test one candidate move without
    paying for a full A* search when the direct move is still legal.

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param p1: ``(x, z)`` world point at one end. The edge must already be axis
        aligned.
    :type p1: tuple[float, float]

    :param p2: ``(x, z)`` world point at the other end.
    :type p2: tuple[float, float]

    :param ignore_wire: The wire being edited, so it does not block itself.
    :type ignore_wire: :class:`~harness_designer.objects.wire.Wire` or None

    :returns: ``True`` when the edge is not legal.
    :rtype: bool
    """

    x1, z1 = p1
    x2, z2 = p2

    lo_x, hi_x = min(x1, x2), max(x1, x2)
    lo_z, hi_z = min(z1, z2), max(z1, z2)

    rects = _obstacle_rects(
        project, lo_x, lo_z, hi_x, hi_z, ignore_wire=ignore_wire)

    segments = _wire_segments(
        project, lo_x, lo_z, hi_x, hi_z, ignore_wire=ignore_wire).tolist()

    if _node_blocked(x1, z1, rects) or _node_blocked(x2, z2, rects):
        return True

    if _edge_crosses_obstacle(x1, z1, x2, z2, rects):
        return True

    if _edge_too_close_to_wire(x1, z1, x2, z2, segments, _lane_spacing()):
        return True

    return False


@_check_types.do
def _segment_hits_rect(
    x1: float,
    z1: float,
    x2: float,
    z2: float,
    rect: tuple[float, float, float, float]
) -> bool:

    """
    Test whether a segment at any angle passes through a rect's interior.

    Liang-Barsky clipping against the rect shrunk by ``_EPS`` is used, so
    skimming along an edge is fine, as in :func:`_edge_crosses_obstacle`.

    :param x1: X of the segment start.
    :type x1: float

    :param z1: Z of the segment start.
    :type z1: float

    :param x2: X of the segment end.
    :type x2: float

    :param z2: Z of the segment end.
    :type z2: float

    :param rect: ``(min_x, min_z, max_x, max_z)``.
    :type rect: tuple[float, float, float, float]

    :returns: ``True`` when part of the segment lies inside the rect.
    :rtype: bool
    """

    lo_x = rect[0] + _EPS
    lo_z = rect[1] + _EPS
    hi_x = rect[2] - _EPS
    hi_z = rect[3] - _EPS

    if lo_x >= hi_x or lo_z >= hi_z:
        return False

    dx = x2 - x1
    dz = z2 - z1

    t0 = 0.0
    t1 = 1.0

    for p, q in ((-dx, x1 - lo_x), (dx, hi_x - x1),
                 (-dz, z1 - lo_z), (dz, hi_z - z1)):
        if abs(p) < 1e-12:
            # Parallel to this side: outside (or on) it means no interior hit.
            if q <= 0.0:
                return False

            continue

        r = q / p
        if p < 0.0:
            if r > t1:
                return False

            t0 = max(t0, r)
        else:
            if r < t0:
                return False

            t1 = min(t1, r)

    return t1 > t0


# Two runs count as parallel when they differ by less than this (sine of ~0.5
# degrees) -- over a 100 mm run that is under a millimetre of drift.
_PARALLEL_SINE = 0.0087


@_check_types.do
def free_segment_blocked(
    project: "_project.Project",
    p1: tuple[float, float],
    p2: tuple[float, float],
    ignore_wire: _Union["_wire_obj.Wire", None] = None,
    own_segments: list[tuple[tuple[float, float], tuple[float, float]]] | None = None
) -> str | None:
    """
    Test whether a hand placed segment at any angle is illegal, and why.

    The segment is checked against the padded housing, splice and note boxes
    (see :func:`_housing_rects`), then the terminal stub cylinders (see
    :func:`_terminal_cylinder_rects`), then other wires: it may not run parallel
    to, and within one lane spacing of, another wire over a real stretch.
    Crossing a wire at an angle, or touching one at a point, is fine, exactly as
    it is for the router.

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param p1: ``(x, z)`` start of the segment.
    :type p1: tuple[float, float]

    :param p2: ``(x, z)`` end of the segment.
    :type p2: tuple[float, float]

    :param ignore_wire: The wire being drawn, so it never blocks itself and its
        own attached splices and terminals are not obstacles (see
        :func:`_obstacle_excludes`).
    :type ignore_wire: :class:`~harness_designer.objects.wire.Wire` or None

    :param own_segments: The wire's own path so far, as ``((x, z), (x, z))``
        pairs. It is not in the segment pool yet, and is checked so that a new
        run cannot fold back over it.
    :type own_segments:
        list[tuple[tuple[float, float], tuple[float, float]]] or None

    :returns: ``'housing'`` (a housing, splice or note), ``'terminal'`` (a
        terminal cylinder), ``'wire'`` (too close beside a wire), or ``None``
        when the segment is fine.
    :rtype: str or None
    """

    x1, z1 = p1
    x2, z2 = p2

    lo_x, hi_x = min(x1, x2), max(x1, x2)
    lo_z, hi_z = min(z1, z2), max(z1, z2)

    exclude_aabb, exclude_terminals = _obstacle_excludes(project, ignore_wire)

    for rect in (
        _housing_rects(project, lo_x, lo_z, hi_x, hi_z, exclude=exclude_aabb)
    ):
        if _segment_hits_rect(x1, z1, x2, z2, rect):
            return 'housing'

    for rect in (
        _terminal_cylinder_rects(
            project, lo_x, lo_z, hi_x, hi_z, exclude=exclude_terminals)
    ):

        if _segment_hits_rect(x1, z1, x2, z2, rect):
            return 'terminal'

    dx = x2 - x1
    dz = z2 - z1
    length = math.hypot(dx, dz)

    if length < _EPS:
        return None

    ux = dx / length
    uz = dz / length

    others = _wire_segments(
        project, lo_x, lo_z, hi_x, hi_z, ignore_wire=ignore_wire)

    if own_segments:
        own = np.array(own_segments, dtype=np.float64).reshape(-1, 2, 2)
        if others.shape[0]:
            others = np.concatenate((others, own))
        else:
            others = own

    if others.shape[0] == 0:
        return None

    s0 = others[:, 0, :]
    s1 = others[:, 1, :]

    ex = s1[:, 0] - s0[:, 0]
    ez = s1[:, 1] - s0[:, 1]
    e_len = np.hypot(ex, ez)

    real = e_len > _EPS
    safe = np.where(real, e_len, 1.0)

    # sin of the angle between the runs; ~0 means parallel (either way round).
    parallel = real & (np.abs(ux * ez - uz * ex) / safe < _PARALLEL_SINE)

    # Distance of the other run from this one's line, at both its ends.
    d0 = np.abs((s0[:, 0] - x1) * uz - (s0[:, 1] - z1) * ux)
    d1 = np.abs((s1[:, 0] - x1) * uz - (s1[:, 1] - z1) * ux)
    close = np.minimum(d0, d1) < _lane_spacing() - _LANE_EPS

    # Overlap along this run's own direction; touching at a point is none.
    t0 = (s0[:, 0] - x1) * ux + (s0[:, 1] - z1) * uz
    t1 = (s1[:, 0] - x1) * ux + (s1[:, 1] - z1) * uz

    overlap = (np.minimum(np.maximum(t0, t1), length) -
               np.maximum(np.minimum(t0, t1), 0.0))

    if bool((parallel & close & (overlap > _LANE_EPS)).any()):
        return 'wire'

    return None


@_check_types.do
def _direction_sign(dx: float, dz: float) -> tuple[float, float]:
    """
    Return the sign of each component of a direction vector.

    The vectors given here come from an orthogonal edge or stub, so one
    component is zero and the result is an axis aligned unit vector. It is just
    each component's sign, not a true normalization.

    :param dx: X component.
    :type dx: float

    :param dz: Z component.
    :type dz: float

    :returns: ``(sign_x, sign_z)``, each -1.0, 0.0 or 1.0.
    :rtype: tuple[float, float]
    """

    return (0.0 if abs(dx) < _EPS else (1.0 if dx > 0.0 else -1.0),
            0.0 if abs(dz) < _EPS else (1.0 if dz > 0.0 else -1.0))


_NO_LANES = (np.empty((0, 3)), np.empty((0, 3)))


@_check_types.do
def _prepare_lanes(segments: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """
    Split wire segments into horizontal and vertical runs.

    This is done once per search, so nothing downstream has to re-derive a
    segment's orientation. A zero length horizontal run can never overlap
    anything, so it is dropped here.

    :param segments: ``(S, 2, 2)`` array of segment end points.
    :type segments: numpy.ndarray

    :returns: ``(H, 3)`` and ``(V, 3)`` arrays of ``lane coordinate, lo, hi``.
        The lane coordinate is ``z`` for a horizontal run and ``x`` for a
        vertical one; ``lo`` and ``hi`` are its extent along the run.
    :rtype: tuple[numpy.ndarray, numpy.ndarray]
    """

    if segments.shape[0] == 0:
        return _NO_LANES

    x1 = segments[:, 0, 0]
    z1 = segments[:, 0, 1]
    x2 = segments[:, 1, 0]
    z2 = segments[:, 1, 1]

    horizontal = np.abs(z1 - z2) < _EPS

    h_lo = np.minimum(x1, x2)[horizontal]
    h_hi = np.maximum(x1, x2)[horizontal]
    keep = (h_hi - h_lo) > _EPS

    h_lanes = np.stack(
        (z1[horizontal][keep], h_lo[keep], h_hi[keep]), axis=1)

    vertical = ~horizontal

    lanes = (x1[vertical],
             np.minimum(z1, z2)[vertical],
             np.maximum(z1, z2)[vertical])

    v_lanes = np.stack(lanes, axis=1)

    return h_lanes, v_lanes


@_check_types.do
def _build_tables(
    xs: list[float],
    zs: list[float],
    rects: list[tuple[float, float, float, float]],
    lanes: tuple[np.ndarray, np.ndarray],
    limit: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:

    """
    Decide for every grid node which of its four steps are allowed.

    A step is allowed when its destination is not inside an obstacle rect (see
    :func:`_node_blocked`), the edge does not cut through one (see
    :func:`_edge_crosses_obstacle`) and it does not run within *limit* of, and
    over a real stretch of, another wire's run (the rule of
    :func:`_edge_too_close_to_wire`). These are the same three tests that would
    otherwise be a Python call per neighbour of every node the search touches;
    here each is one vectorized numpy operation per obstacle or per run, and the
    search's inner loop is just a list lookup.

    :param xs: Grid column coordinates, ascending, in mm.
    :type xs: list[float]

    :param zs: Grid row coordinates, ascending, in mm.
    :type zs: list[float]

    :param rects: Obstacle rects as ``(min_x, min_z, max_x, max_z)``.
    :type rects: list[tuple[float, float, float, float]]

    :param lanes: Horizontal and vertical runs of other wires, from
        :func:`_prepare_lanes`.
    :type lanes: tuple[numpy.ndarray, numpy.ndarray]

    :param limit: Two parallel runs closer than this conflict, in mm.
    :type limit: float

    :returns: ``(ok_left, ok_right, ok_down, ok_up)``, each a flat boolean array
        indexed ``i * len(zs) + j``. A step off the edge of the grid is
        ``False``.
    :rtype: tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray, numpy.ndarray]
    """

    nx = len(xs)
    nz = len(zs)

    x = np.array(xs, dtype=np.float64)
    z = np.array(zs, dtype=np.float64)
    x_lo = x[:-1]
    x_hi = x[1:]
    z_lo = z[:-1]
    z_hi = z[1:]

    node_bad = np.zeros((nx, nz), dtype=bool)

    # edge (i, j) -> (i + 1, j)
    h_bad = np.zeros((nx - 1, nz), dtype=bool)

    # edge (i, j) -> (i, j + 1)
    v_bad = np.zeros((nx, nz - 1), dtype=bool)

    for min_x, min_z, max_x, max_z in rects:
        x_in = (x > min_x + _EPS) & (x < max_x - _EPS)
        z_in = (z > min_z + _EPS) & (z < max_z - _EPS)

        node_bad |= x_in[:, None] & z_in[None, :]
        h_bad |= (((x_hi > min_x + _EPS) &
                   (x_lo < max_x - _EPS))[:, None] &
                  z_in[None, :])

        v_bad |= (x_in[:, None] &
                  ((z_hi > min_z + _EPS) &
                   (z_lo < max_z - _EPS))[None, :])

    h_lanes, v_lanes = lanes

    for pos, lo, hi in h_lanes.tolist():
        j0 = bisect.bisect_right(zs, pos - limit)
        j1 = bisect.bisect_left(zs, pos + limit)
        i0 = max(bisect.bisect_right(xs, lo + _EPS) - 1, 0)
        i1 = min(bisect.bisect_left(xs, hi - _EPS), nx - 1)

        if j0 < j1 and i0 < i1:
            h_bad[i0:i1, j0:j1] = True

    for pos, lo, hi in v_lanes.tolist():
        i0 = bisect.bisect_right(xs, pos - limit)
        i1 = bisect.bisect_left(xs, pos + limit)
        j0 = max(bisect.bisect_right(zs, lo + _EPS) - 1, 0)
        j1 = min(bisect.bisect_left(zs, hi - _EPS), nz - 1)

        if i0 < i1 and j0 < j1:
            v_bad[i0:i1, j0:j1] = True

    ok_left = np.zeros((nx, nz), dtype=bool)
    ok_right = np.zeros((nx, nz), dtype=bool)
    ok_down = np.zeros((nx, nz), dtype=bool)
    ok_up = np.zeros((nx, nz), dtype=bool)

    ok_right[:-1, :] = ~h_bad & ~node_bad[1:, :]
    ok_left[1:, :] = ~h_bad & ~node_bad[:-1, :]
    ok_up[:, :-1] = ~v_bad & ~node_bad[:, 1:]
    ok_down[:, 1:] = ~v_bad & ~node_bad[:, :-1]

    return ok_left.ravel(), ok_right.ravel(), ok_down.ravel(), ok_up.ravel()


@_check_types.do
def _astar_py(
    xs: list[float],
    zs: list[float],
    start_ij: tuple[int, int],
    goal_ij: tuple[int, int],
    rects: list[tuple[float, float, float, float]],
    lanes: tuple[np.ndarray, np.ndarray],
    forbid_start_dir: tuple[float, float] | None = None,
    forbid_goal_dir: tuple[float, float] | None = None
) -> list[tuple[int, int]] | None:

    """
    Run the pure Python version of the A* grid search.

    It is used only when the compiled search (:mod:`.astar`) is not available,
    and is the reference the compiled one is checked against (see
    :func:`_astar`). It is a 4-directional A* over the compressed ``xs``/``zs``
    grid, blocked by *rects* and *lanes*.

    Beyond the fold back over a terminal stub that the two ``forbid`` arguments
    cover, a path also carries its own runs so far as search state and holds
    every candidate edge to the same lane rule against them, which forbids it
    from heading off, doubling back, and turning to run too close and parallel
    to a stretch of itself.

    The search state is ``(node, direction of arrival)``, not just the node:
    every bend costs extra, so what it costs to continue from a node depends on
    which way the path got there, and keying the best cost on the node alone
    lets a slightly cheaper arrival in the wrong direction shadow the one that
    would have gone straight on.

    This is the hot loop of the whole router, so it is written for the
    interpreter rather than for elegance: state and costs live in flat lists
    indexed by integers, the heuristic and step lengths come from tables built
    once, and everything about a step that does NOT depend on the path taken to
    reach it (see :func:`_build_tables`) is decided for the whole grid up front.

    :param xs: Grid column coordinates, ascending, in mm.
    :type xs: list[float]

    :param zs: Grid row coordinates, ascending, in mm.
    :type zs: list[float]

    :param start_ij: ``(column, row)`` index of the start node.
    :type start_ij: tuple[int, int]

    :param goal_ij: ``(column, row)`` index of the goal node.
    :type goal_ij: tuple[int, int]

    :param rects: Obstacle rects as ``(min_x, min_z, max_x, max_z)``.
    :type rects: list[tuple[float, float, float, float]]

    :param lanes: Other wires' runs, from :func:`_prepare_lanes`.
    :type lanes: tuple[numpy.ndarray, numpy.ndarray]

    :param forbid_start_dir: If given, the one direction (an axis aligned sign
        vector, see :func:`_direction_sign`) that the path's very first step out
        of *start_ij* may not take. This forbids a route from immediately
        reversing back over a terminal's mandatory exit stub, a real, already
        placed segment that ``reroute.reroute_wire`` glues on before calling and
        that this search has no other way of knowing about (see
        ``reroute._terminal_exit_stub_point``).
    :type forbid_start_dir: tuple[float, float] or None

    :param forbid_goal_dir: The mirror image at the other end: the one direction
        the path's very last step INTO *goal_ij* may not take.
    :type forbid_goal_dir: tuple[float, float] or None

    :returns: The node path as ``(column, row)`` pairs, both ends included, or
        ``None`` when the goal cannot be reached.
    :rtype: list[tuple[int, int]] or None
    """

    nx = len(xs)
    nz = len(zs)

    si, sj = start_ij
    gi, gj = goal_ij
    gx = xs[gi]
    gz = zs[gj]

    limit = _lane_spacing() - _LANE_EPS
    bend_cost = _BEND_COST_FACTOR * Config.layout.routing_grid

    ok_left, ok_right, ok_down, ok_up = [
        t.tolist() for t in _build_tables(xs, zs, rects, lanes, limit)]

    # Neighbour order is part of the search's tie-breaking -- keep it fixed.
    # (allowed?, di, dj, direction, node offset), direction 0 = horizontal, 1 = vertical.
    moves = ((ok_left, -1, 0, 0, -nz), (ok_right, 1, 0, 0, nz),
             (ok_down, 0, -1, 1, -1), (ok_up, 0, 1, 1, 1))

    # Heuristic (Manhattan distance to the goal) and per-step lengths.
    hx = [abs(x - gx) for x in xs]
    hz = [abs(z - gz) for z in zs]
    gap_x = [xs[k + 1] - xs[k] for k in range(nx - 1)]
    gap_z = [zs[k + 1] - zs[k] for k in range(nz - 1)]

    inf = float('inf')
    heappush = heapq.heappush
    heappop = heapq.heappop
    direction_sign = _direction_sign

    # State id = node * 3 + direction of arrival (0 h, 1 v, 2 = the start).
    best = [inf] * (nx * nz * 3)
    came = [-1] * (nx * nz * 3)
    best[(si * nz + sj) * 3 + 2] = 0.0

    # (priority, cost, i, j, arrival direction, own horizontal runs, own vertical runs)
    # where a run is (lane coordinate, lo, hi), straight steps merged.
    open_heap = [(hx[si] + hz[sj], 0.0, si, sj, 2, (), ())]

    while open_heap:
        _, cost, i, j, d, own_h, own_v = heappop(open_heap)

        node = i * nz + j
        sid = node * 3 + d

        if cost > best[sid] + _EPS:
            # Stale heap entry -- a cheaper path to this state was already
            # relaxed after this one was pushed.
            continue

        if i == gi and j == gj:
            path = [(i, j)]
            while came[sid] != -1:
                sid = came[sid]
                back = sid // 3
                path.append((back // nz, back % nz))
            path.reverse()

            return path

        x1 = xs[i]
        z1 = zs[j]

        for ok_list, di, dj, nd, offset in moves:
            if not ok_list[node]:
                continue

            ni = i + di
            nj = j + dj
            x2 = xs[ni]
            z2 = zs[nj]

            # The path's own earlier runs, same lane rule.
            if nd == 0:
                if x1 < x2:
                    lo, hi = x1, x2
                else:
                    lo, hi = x2, x1

                lane = z1
                own = own_h
            else:
                if z1 < z2:
                    lo, hi = z1, z2
                else:
                    lo, hi = z2, z1

                lane = x1
                own = own_v

            if own:
                lo_e = lo + _EPS
                hi_e = hi - _EPS
                lane_lo = lane - limit
                lane_hi = lane + limit

                too_close = False
                for s_lane, s_lo, s_hi in own:
                    if lane_lo < s_lane < lane_hi and s_hi > lo_e and s_lo < hi_e:
                        too_close = True
                        break

                if too_close:
                    continue

            if d == 2:
                if (
                    forbid_start_dir is not None and
                    direction_sign(x2 - x1, z2 - z1) == forbid_start_dir
                ):
                    continue

            if ni == gi and nj == gj:
                if (
                    forbid_goal_dir is not None and
                    direction_sign(x2 - x1, z2 - z1) == forbid_goal_dir
                ):
                    continue

            if nd == 0:
                new_cost = cost + gap_x[i if di > 0 else ni]
            else:
                new_cost = cost + gap_z[j if dj > 0 else nj]

            if d != 2 and nd != d:
                new_cost += bend_cost

            nsid = (node + offset) * 3 + nd
            if new_cost < best[nsid] - _EPS:
                best[nsid] = new_cost
                came[nsid] = sid

                # A step that carries on the way the path was already
                # heading just lengthens its last run.
                if nd == 0:
                    new_v = own_v
                    if d == 0:
                        s_lane, s_lo, s_hi = own_h[-1]
                        new_h = (own_h[:-1] +
                                 ((s_lane, min(s_lo, lo), max(s_hi, hi)),))
                    else:
                        new_h = own_h + ((lane, lo, hi),)
                else:
                    new_h = own_h
                    if d == 1:
                        s_lane, s_lo, s_hi = own_v[-1]
                        new_v = (own_v[:-1] +
                                 ((s_lane, min(s_lo, lo), max(s_hi, hi)),))
                    else:
                        new_v = own_v + ((lane, lo, hi),)

                heappush(open_heap, (
                    new_cost + hx[ni] + hz[nj], new_cost,
                    ni, nj, nd, new_h, new_v))

    return None


@_check_types.do
def _direction_code(sign: tuple[float, float] | None) -> int:
    """
    Convert a forbidden direction vector to the compiled search's code.

    :param sign: An axis aligned sign vector from :func:`_direction_sign`, or
        ``None``.
    :type sign: tuple[float, float] or None

    :returns: 0 left, 1 right, 2 down, 3 up, or -1 for none (also for a vector
        with both components nonzero).
    :rtype: int
    """

    if sign is None:
        return -1

    dx, dz = sign

    if dz == 0.0:
        if dx < 0.0:
            return 0

        if dx > 0.0:
            return 1

    elif dx == 0.0:
        if dz < 0.0:
            return 2

        return 3

    return -1


@_check_types.do
def _astar(
    xs: np.ndarray,
    zs: np.ndarray,
    start_ij: tuple[int, int],
    goal_ij: tuple[int, int],
    rects: list[tuple[float, float, float, float]],
    lanes: tuple[np.ndarray, np.ndarray],
    forbid_start_dir: tuple[float, float] | None = None,
    forbid_goal_dir: tuple[float, float] | None = None
) -> list[tuple[int, int]] | None:

    """
    Search the compressed grid for a path, compiled when possible.

    This is a 4-directional A* from *start_ij* to *goal_ij*. See
    :func:`_astar_py` for the full description of the rules; this is the same
    search, run by the compiled code in ``astar.pyx``, and it falls back to
    :func:`_astar_py` when that module is not built.

    The compiled side does all of it in integer math: which steps of the grid
    are allowed at all (``build_tables``: housings and other wires' lanes) and
    the search itself (everything that depends on the path taken: its own runs,
    bends and the stub directions).

    :param xs: Grid columns, ascending, scaled by ``_SCALE`` to exact integers.
    :type xs: numpy.ndarray

    :param zs: Grid rows, likewise.
    :type zs: numpy.ndarray

    :param start_ij: ``(column, row)`` index of the start node.
    :type start_ij: tuple[int, int]

    :param goal_ij: ``(column, row)`` index of the goal node.
    :type goal_ij: tuple[int, int]

    :param rects: Obstacle rects, in mm.
    :type rects: list[tuple[float, float, float, float]]

    :param lanes: Other wires' horizontal and vertical runs
        (:func:`_prepare_lanes`), in mm.
    :type lanes: tuple[numpy.ndarray, numpy.ndarray]

    :param forbid_start_dir: Direction the first step may not take, or ``None``.
    :type forbid_start_dir: tuple[float, float] or None

    :param forbid_goal_dir: Direction the last step may not take, or ``None``.
    :type forbid_goal_dir: tuple[float, float] or None

    :returns: The node path as ``(column, row)`` pairs, both ends included, or
        ``None`` when the goal cannot be reached.
    :rtype: list[tuple[int, int]] or None
    """

    if _astar_ext is None:
        return _astar_py((xs / _SCALE).tolist(), (zs / _SCALE).tolist(),
                         start_ij, goal_ij, rects, lanes,
                         forbid_start_dir, forbid_goal_dir)

    nz = len(zs)
    limit = int(round((_lane_spacing() - _LANE_EPS) * _SCALE))
    h_lanes, v_lanes = lanes

    ok_left, ok_right, ok_down, ok_up = _astar_ext.build_tables(
        xs, zs,
        np.rint(np.array(rects, dtype=np.float64).reshape(-1, 4) * _SCALE).astype(np.int64),
        np.rint(h_lanes * _SCALE).astype(np.int64),
        np.rint(v_lanes * _SCALE).astype(np.int64),
        limit)

    path = _astar_ext.astar(
        xs, zs, start_ij[0], start_ij[1], goal_ij[0], goal_ij[1],
        ok_left, ok_right, ok_down, ok_up,
        limit, int(round(_BEND_COST_FACTOR * Config.layout.routing_grid * _SCALE)),
        _direction_code(forbid_start_dir), _direction_code(forbid_goal_dir))

    if path is None:
        return None

    return [(node // nz, node % nz) for node in path.tolist()]


@_check_types.do
def _collapse(path_xz: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """
    Reduce a node path to just its interior turning points.

    Every node where the path does not turn is dropped, as are the first and
    last nodes (the caller's own start and stop, not waypoints).

    :param path_xz: The full path as ``(x, z)`` points.
    :type path_xz: list[tuple[float, float]]

    :returns: The bend points, empty for a straight run.
    :rtype: list[tuple[float, float]]
    """

    if len(path_xz) <= 2:
        return []

    interior = []
    for idx in range(1, len(path_xz) - 1):
        x0, z0 = path_xz[idx - 1]
        x1, z1 = path_xz[idx]
        x2, z2 = path_xz[idx + 1]

        prev_horizontal = abs(z0 - z1) < _EPS
        next_horizontal = abs(z1 - z2) < _EPS

        if prev_horizontal != next_horizontal:
            interior.append((x1, z1))

    return interior


_MAX_WINDOW_RETRIES = 6


@_check_types.do
def _search_window(
    project: "_project.Project",
    start: tuple[float, float],
    stop: tuple[float, float],
    margin: float,
    ignore_wire: _Union["_wire_obj.Wire", None] = None
) -> tuple[float, float, float, float, list[tuple[float, float, float, float]]]:

    """
    Work out the routing window and the obstacles that touch it.

    The window starts as the bounding box of start and stop grown by *margin*,
    then keeps growing to take in the FULL extent (plus *margin*) of every
    obstacle it overlaps, until nothing new is touched. Without that, a housing
    bigger than *margin* sitting between the two ends fills the whole window and
    A* has no lane around it at all, and :func:`route` then falls back to a
    dogleg that ignores every obstacle and every other wire.

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param start: ``(x, z)`` start of the route.
    :type start: tuple[float, float]

    :param stop: ``(x, z)`` end of the route.
    :type stop: tuple[float, float]

    :param margin: Room to leave around the ends and obstacles, in mm.
    :type margin: float

    :param ignore_wire: The wire being routed (see :func:`_obstacle_excludes`).
    :type ignore_wire: :class:`~harness_designer.objects.wire.Wire` or None

    :returns: ``(lo_x, lo_z, hi_x, hi_z, rects)``: the window and every obstacle
        rect that touches it.
    :rtype: tuple[float, float, float, float,
        list[tuple[float, float, float, float]]]
    """

    lo_x, hi_x = min(start[0], stop[0]) - margin, max(start[0], stop[0]) + margin
    lo_z, hi_z = min(start[1], stop[1]) - margin, max(start[1], stop[1]) + margin

    rects = _obstacle_rects(
        project, lo_x, lo_z, hi_x, hi_z, ignore_wire=ignore_wire)

    # Each pass can only grow the window, and it can't grow past the
    # obstacles that exist, so this terminates; the cap is just a guard.
    for _ in range(16):
        new_lo_x, new_hi_x, new_lo_z, new_hi_z = lo_x, hi_x, lo_z, hi_z

        for r_min_x, r_min_z, r_max_x, r_max_z in rects:
            new_lo_x = min(new_lo_x, r_min_x - margin)
            new_hi_x = max(new_hi_x, r_max_x + margin)
            new_lo_z = min(new_lo_z, r_min_z - margin)
            new_hi_z = max(new_hi_z, r_max_z + margin)

        if (new_lo_x, new_hi_x, new_lo_z, new_hi_z) == (lo_x, hi_x, lo_z, hi_z):
            break

        lo_x, hi_x, lo_z, hi_z = new_lo_x, new_hi_x, new_lo_z, new_hi_z

        rects = _obstacle_rects(
            project, lo_x, lo_z, hi_x, hi_z, ignore_wire=ignore_wire)

    return lo_x, lo_z, hi_x, hi_z, rects


class WireEnds(NamedTuple):
    """
    Where one wire being routed starts and stops.

    All coordinates are ``(x, z)`` in mm.

    * start: The wire's true start point.
    * stop: The wire's true stop point.
    * start_stub: End of the mandatory straight run out of the start terminal,
                  or ``None`` for an end with no stub, e.g. a splice, or a
                  junction terminal with more than one wire (see
                  ``wire_routing.reroute._terminal_exit_stub_point``).
    * stop_stub: The same for the stop end.
    * ignore_rects: Padded footprints of the splices and the terminal cylinder
                    rects the wire is attached to. The wire's fixed end sits AT
                    a splice's centre, deep inside that splice's box, or exactly
                    on a terminal's own cylinder rect, so neither counts as an
                    obstacle for this wire (see :func:`attached_splice_rects`
                    and :func:`attached_terminal_cylinder_rects`).
    """

    start: tuple[float, float]
    stop: tuple[float, float]
    start_stub: tuple[float, float] | None
    stop_stub: tuple[float, float] | None
    ignore_rects: list[tuple[float, float, float, float]]


@_check_types.do
def attached_splice_rects(
    project: "_project.Project",
    wire: "_wire_obj.Wire"
) -> list[tuple[float, float, float, float]]:

    """
    Return the padded boxes of the splices that are no obstacle to a wire.

    Those are the splices it is attached to and the shield ring of its own cable
    (:func:`~harness_designer.wire_routing.shield_ring.excluded_for`). Each box is
    computed exactly as :func:`_obstacle_rects` computes it, so painting one into
    a routing grid and taking it back out are exact opposites.

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wire: The wire whose start and stop siblings are examined.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :returns: One ``(min_x, min_z, max_x, max_z)`` per attached splice that has
        a real extent.
    :rtype: list[tuple[float, float, float, float]]
    """

    from . import shield_ring as _shield_ring

    margin = _lane_spacing() / 2.0
    pool = project.mainframe.bounds_manager.editor_schematic.aabb

    rects = []
    for splice in project.splices:
        # the same splices that _obstacle_excludes leaves out for this wire
        if (
            splice not in (wire.start_sibling, wire.stop_sibling)
            and not _shield_ring.excluded_for(wire, splice)
        ):
            continue

        row = pool.read(splice.objschematic._aabb_index).astype(np.float64)  # NOQA

        if row[1, 0] > row[0, 0] and row[1, 2] > row[0, 2]:

            rects.append((row[0, 0] - margin,
                          row[0, 2] - margin,
                          row[1, 0] + margin,
                          row[1, 2] + margin))

    return rects


@_check_types.do
def _scaled(values: np.ndarray) -> np.ndarray:
    """
    Convert mm values to the exact integer grid units.

    :param values: Coordinates in mm.
    :type values: numpy.ndarray

    :returns: The values times ``_SCALE``, rounded, as int64.
    :rtype: numpy.ndarray
    """

    return np.rint(values * _SCALE).astype(np.int64)


@_check_types.do
def _frame_axis(
    exact: list[float],
    anchor: float,
    lo: float,
    hi: float,
    pitch: float
) -> np.ndarray:

    """
    Build the grid lines along one axis of a :class:`RoutingFrame`.

    The lines are every value in *exact* (obstacle edges, wire ends and stubs,
    all of which must be grid lines) plus lanes every *pitch* from *anchor*
    across ``[lo, hi]``.

    A lane that falls within tolerance of an exact line is dropped in favour of
    it. Terminals stack at exactly one lane pitch, so their own coordinates
    would otherwise sit a few micrometres of float32 noise away from the lane
    lines and double up every line in the region for nothing.

    :param exact: Coordinates that must be grid lines, in mm.
    :type exact: list[float]

    :param anchor: Coordinate the lane lattice passes through, in mm.
    :type anchor: float

    :param lo: Low limit of the lattice, in mm.
    :type lo: float

    :param hi: High limit of the lattice, in mm.
    :type hi: float

    :param pitch: Distance between lanes, in mm.
    :type pitch: float

    :returns: Sorted, unique int64 grid coordinates, scaled by ``_SCALE``.
    :rtype: numpy.ndarray
    """

    exact_i = np.unique(_scaled(np.array(exact)))

    first = math.ceil((lo - anchor) / pitch)
    last = math.floor((hi - anchor) / pitch)
    lattice = _scaled(anchor + np.arange(first, last + 1) * pitch)

    tol = int(round(_LANE_EPS * _SCALE))
    at = np.searchsorted(exact_i, lattice)
    left = exact_i[np.clip(at - 1, 0, len(exact_i) - 1)]
    right = exact_i[np.clip(at, 0, len(exact_i) - 1)]
    near = (np.abs(lattice - left) <= tol) | (np.abs(lattice - right) <= tol)

    return np.unique(np.concatenate((exact_i, lattice[~near])))


class RoutingFrame:
    """
    A routing grid built once for a whole batch of wires.

    The batch is the wires attached to an object being dragged, all rerouted
    every frame. :func:`route` builds a grid from scratch for every call: the
    axes, which housings and other wires are in the way, which steps of the grid
    that blocks. For a housing with a hundred wires on it that is a hundred
    near identical grids per frame.

    Here the grid spans the whole scene, the housings and every wire NOT in the
    batch are painted into it once (:class:`~.astar.Router` keeps availability
    as counts, so painting is reversible), and routing the batch is just, for
    each wire in turn: take back the splice and terminal rects it is attached
    to, search, and paint the path it settled on so the wires after it route
    around it.

    Every wire in the batch starts out *unsettled*, represented only by the
    fixed exit stubs of its terminals (mandatory geometry that will exist
    whatever route it ends up with), and gets its full path painted in once it
    is routed.

    Only available when the compiled search is (see :func:`build_frame`).

    Public attributes:

    * relaxed: The wires for which no path clear of the other wires' lanes was
               found, so the lanes were ignored for them.
    """

    @_check_types.do
    def __init__(self, project: "_project.Project", batch: dict, pack_with: Iterable["_wire_obj.Wire"] = ()):
        """
        Build the grid and paint everything that stays put into it.

        :param project: The project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param batch: ``{wire: WireEnds}`` for every wire that will be routed
            through this frame.
        :type batch: dict[:class:`~harness_designer.objects.wire.Wire`,
            :class:`WireEnds`]

        :param pack_with: Wires OUTSIDE the batch that share a housing with it (the
            ones that just followed a moved housing, say). Together with each batch
            wire as it settles, their runs are what a wire being routed prefers to
            run right alongside (see :meth:`~.astar.Router.paint_pack`).
        :type pack_with: Iterable[:class:`~harness_designer.objects.wire.Wire`]
        """

        pitch = _lane_spacing()

        self._ends = batch
        self.relaxed = []

        self._bend = int(
            round(_BEND_COST_FACTOR * Config.layout.routing_grid * _SCALE))

        self._limit = int(round((pitch - _LANE_EPS) * _SCALE))

        rects = _obstacle_rects(
            project, -math.inf, -math.inf, math.inf, math.inf)

        x_exact = []
        z_exact = []
        for x1, z1, x2, z2 in rects:
            x_exact.extend((x1, x2))
            z_exact.extend((z1, z2))

        for ends in batch.values():
            for point in (
                ends.start,
                ends.stop,
                ends.start_stub,
                ends.stop_stub
            ):
                if point is not None:
                    x_exact.append(point[0])
                    z_exact.append(point[1])

        # Room around the outside for a whole bundle to run side by side.
        margin = Config.layout.housing_spacing + (len(batch) + 2) * pitch
        anchor = next(iter(batch.values())).start

        self._xs = _frame_axis(x_exact, anchor[0], min(x_exact) - margin,
                               max(x_exact) + margin, pitch)

        self._zs = _frame_axis(z_exact, anchor[1], min(z_exact) - margin,
                               max(z_exact) + margin, pitch)

        self._router = _astar_ext.Router(self._xs, self._zs, self._limit)

        self._router.paint_rects(
            _scaled(np.array(rects, dtype=np.float64).reshape(-1, 4)), 1)

        # Every connected wire outside the batch, as it stands.
        self._paint(_static_segments(project, batch), 1)

        # Siblings to pack against: the static ones that share a housing with
        # the batch (they are painted as lanes above; this only makes running
        # beside them cheaper).
        pack = _wire_segments_of(project, pack_with)
        if pack.shape[0]:
            self._pack(pack, 1)

        # The batch, unsettled: just the stubs its terminals are known to have.
        self._stubs = {}
        for wire, ends in batch.items():
            stubs = []
            if ends.start_stub is not None:
                stubs.append((ends.start, ends.start_stub))
            if ends.stop_stub is not None:
                stubs.append((ends.stop, ends.stop_stub))

            self._stubs[wire] = np.array(
                stubs, dtype=np.float64).reshape(-1, 2, 2)

            self._paint(self._stubs[wire], 1)

    @_check_types.do
    def __contains__(self, wire: "_wire_obj.Wire") -> bool:
        """
        Test whether a wire is part of this frame's batch.

        :param wire: The wire to look for.
        :type wire: :class:`~harness_designer.objects.wire.Wire`

        :returns: ``True`` when the wire is in the batch.
        :rtype: bool
        """

        return wire in self._ends

    @_check_types.do
    def _paint(self, segments: np.ndarray, delta: int) -> None:
        """
        Add or remove wire segments as blocking lanes in the grid.

        :param segments: ``(S, 2, 2)`` segment end points in mm.
        :type segments: numpy.ndarray

        :param delta: 1 to paint the segments in, -1 to take them out.
        :type delta: int
        """

        h_lanes, v_lanes = _prepare_lanes(segments)
        self._router.paint_lanes(_scaled(h_lanes), _scaled(v_lanes), delta)

    @_check_types.do
    def _pack(self, segments: np.ndarray, delta: int) -> None:
        """
        Add or remove wire segments as runs worth routing alongside.

        :param segments: ``(S, 2, 2)`` segment end points in mm.
        :type segments: numpy.ndarray

        :param delta: 1 to paint the segments in, -1 to take them out.
        :type delta: int
        """

        h_lanes, v_lanes = _prepare_lanes(segments)
        self._router.paint_pack(_scaled(h_lanes), _scaled(v_lanes), delta)

    @_check_types.do
    def _node(self, point: tuple[float, float]) -> tuple[int, int]:
        """
        Find the grid node at a point that is known to be on the grid.

        :param point: ``(x, z)`` in mm.
        :type point: tuple[float, float]

        :returns: ``(column, row)`` index of the node.
        :rtype: tuple[int, int]

        :raises ValueError: The point is not a grid line of this frame.
        """

        x = round(point[0] * _SCALE)
        z = round(point[1] * _SCALE)

        i = int(np.searchsorted(self._xs, x))
        j = int(np.searchsorted(self._zs, z))

        # Every end and stub was made a grid line on purpose; if one is missing
        # something is badly wrong, and routing from the wrong node would be worse.
        if self._xs[i] != x or self._zs[j] != z:
            raise ValueError(f'{point} is not a grid line of this routing frame')

        return i, j

    @_check_types.do
    def route(self, wire: "_wire_obj.Wire") -> list[tuple[float, float]]:
        """
        Route one wire of the batch and settle it into the grid.

        The search runs between the stub ends (or the true ends where there is no
        stub). If other wires' lanes box the wire in, it is searched again ignoring
        them (housings, splices and notes are still avoided) and the wire is added
        to ``relaxed``. If that fails too, a single dogleg is used.

        :param wire: The wire to route, which must be part of the batch.
        :type wire: :class:`~harness_designer.objects.wire.Wire`

        :returns: The interior ``(x, z)`` bend points between the two stub side
            ends, as :func:`route` returns them.
        :rtype: list[tuple[float, float]]
        """

        ends = self._ends[wire]
        router = self._router

        if ends.start_stub is None:
            start = ends.start
        else:
            start = ends.start_stub

        if ends.stop_stub is None:
            stop = ends.stop
        else:
            stop = ends.stop_stub

        # The splices it's attached to don't block it. Its OWN stubs stay in the
        # grid on purpose: they're part of its path, and a run alongside one
        # (say, overshooting a stub end and doubling back over it) is exactly as
        # illegal as a run alongside another wire. The start and goal nodes ARE
        # the stub ends, so nothing legitimate is shut out.
        ignore = _scaled(np.array(
            ends.ignore_rects, dtype=np.float64).reshape(-1, 4))

        router.paint_rects(ignore, -1)

        forbid_start = -1
        if ends.start_stub is not None:
            forbid_start = _direction_code(
                _direction_sign(ends.start[0] - start[0], ends.start[1] - start[1]))

        forbid_goal = -1
        if ends.stop_stub is not None:
            forbid_goal = _direction_code(
                _direction_sign(stop[0] - ends.stop[0], stop[1] - ends.stop[1]))

        si, sj = self._node(start)
        gi, gj = self._node(stop)

        path = router.search(si, sj, gi, gj, self._bend,
                             forbid_start, forbid_goal, True)

        if path is None:
            # Boxed in by other wires' lanes -- still avoid every housing, splice
            # and note (run close to a wire rather than through a housing).
            path = router.search(si, sj, gi, gj, self._bend, forbid_start,
                                 forbid_goal, False)

            self.relaxed.append(wire)

            # if path is not None:
            #    # print('ROUTE RELAXED (ignored wire lanes, housings still avoided)',  # DEBUG (temporary)
            #          # f'start={start} stop={stop}')

        router.paint_rects(ignore, 1)

        if path is None:
            # DEBUG (temporary)
            # print(f'ROUTE FALLBACK (dogleg) start={start} stop={stop} grid={len(self._xs)}x{len(self._zs)}')

            interior = [(stop[0], start[1])]
        else:
            nz = len(self._zs)
            xs_mm = (self._xs / _SCALE).tolist()
            zs_mm = (self._zs / _SCALE).tolist()
            interior = _collapse(
                [(xs_mm[n // nz], zs_mm[n % nz]) for n in path.tolist()])

        # Settled: its real path replaces the stubs, for the wires still to route.
        full = [ends.start]
        if ends.start_stub is not None:
            full.append(ends.start_stub)
        full.extend(interior)
        if ends.stop_stub is not None:
            full.append(ends.stop_stub)
        full.append(ends.stop)

        settled = np.array(
            list(zip(full, full[1:])), dtype=np.float64).reshape(-1, 2, 2)

        self._paint(settled, 1)

        # ... and a sibling for the wires after it to run alongside.
        self._pack(settled, 1)

        return interior


@_check_types.do
def _wire_segments_of(project: "_project.Project", wires: Iterable["_wire_obj.Wire"]) -> np.ndarray:
    """
    Return the pooled segments of only the given wires.

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wires: The wires wanted. Unconnected ones are ignored.
    :type wires: Iterable[:class:`~harness_designer.objects.wire.Wire`]

    :returns: ``(S, 2, 2)`` float64 array of segment end points.
    :rtype: numpy.ndarray
    """

    wanted = {wire for wire in wires if wire.is_connected}
    if not wanted:
        return np.empty((0, 2, 2), dtype=np.float64)

    skip = [wire.objschematic for wire in project.schematic_wires if wire not in wanted]

    pool = project.mainframe.bounds_manager.editor_schematic.segments

    return pool.segments(skip).astype(np.float64)


@_check_types.do
def _static_segments(project: "_project.Project", batch: Container["_wire_obj.Wire"]) -> np.ndarray:
    """
    Return the segments of every connected wire outside a batch.

    These are the lanes that stay put while the batch is being routed or
    shifted. An unconnected wire is not really "there" yet, so it is left out.

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param batch: The wires to leave out.
    :type batch: Container[:class:`~harness_designer.objects.wire.Wire`]

    :returns: ``(S, 2, 2)`` float64 array of segment end points.
    :rtype: numpy.ndarray
    """

    skip = []
    for wire in project.schematic_wires:
        if wire in batch or not wire.is_connected:
            skip.append(wire.objschematic)

    pool = project.mainframe.bounds_manager.editor_schematic.segments

    return pool.segments(skip).astype(np.float64)


@_check_types.do
def _runs(
    segments: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:

    """
    Convert segments to parallel arrays describing each run.

    :param segments: ``(S, 2, 2)`` segment end points.
    :type segments: numpy.ndarray

    :returns: ``(horizontal, lane, lo, hi)``, one entry per segment. The lane
        coordinate is ``z`` for a horizontal run and ``x`` for a vertical one.
    :rtype: tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray, numpy.ndarray]
    """

    x1 = segments[:, 0, 0]
    z1 = segments[:, 0, 1]
    x2 = segments[:, 1, 0]
    z2 = segments[:, 1, 1]

    horizontal = np.abs(z1 - z2) < _EPS

    lane = np.where(horizontal, z1, x1)
    lo = np.where(horizontal, np.minimum(x1, x2), np.minimum(z1, z2))
    hi = np.where(horizontal, np.maximum(x1, x2), np.maximum(z1, z2))

    return horizontal, lane, lo, hi


@_check_types.do
def _runs_hit_rects(runs: _Runs, rects: np.ndarray) -> bool:
    """
    Test whether any run cuts through the interior of any rect.

    This is the :func:`_edge_crosses_obstacle` test, vectorized over both.

    :param runs: ``(horizontal, lane, lo, hi)`` arrays from :func:`_runs`.
    :type runs:
        tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray, numpy.ndarray]

    :param rects: ``(R, 4)`` array of ``min_x, min_z, max_x, max_z``.
    :type rects: numpy.ndarray

    :returns: ``True`` when a run crosses a rect.
    :rtype: bool
    """

    horizontal, lane, lo, hi = runs

    if rects.shape[0] == 0 or lane.shape[0] == 0:
        return False

    min_x, min_z, max_x, max_z = (rects[:, k][None, :] for k in range(4))
    lane = lane[:, None]
    lo = lo[:, None]
    hi = hi[:, None]
    horizontal = horizontal[:, None]

    across_h = ((min_z + _EPS < lane) & (lane < max_z - _EPS) &
                (hi > min_x + _EPS) & (lo < max_x - _EPS))

    across_v = ((min_x + _EPS < lane) & (lane < max_x - _EPS) &
                (hi > min_z + _EPS) & (lo < max_z - _EPS))

    return bool(np.where(horizontal, across_h, across_v).any())


@_check_types.do
def _runs_hit_runs(
    runs: _Runs,
    other: _Runs,
    other_owner: np.ndarray,
    owner: int,
    limit: float
) -> bool:

    """
    Test whether any run lies too close beside another owner's run.

    This is the lane rule of :func:`_edge_too_close_to_wire`, vectorized over
    both sets of runs.

    :param runs: The runs being checked, from :func:`_runs`.
    :type runs:
        tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray, numpy.ndarray]

    :param other: The runs to check against.
    :type other:
        tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray, numpy.ndarray]

    :param other_owner: Owner index of each run in *other*.
    :type other_owner: numpy.ndarray

    :param owner: Owner index of *runs*; runs in *other* with the same owner are
        ignored.
    :type owner: int

    :param limit: Two parallel runs closer than this conflict, in mm.
    :type limit: float

    :returns: ``True`` when there is a conflict.
    :rtype: bool
    """

    horizontal, lane, lo, hi = runs
    o_horizontal, o_lane, o_lo, o_hi = other

    if o_lane.shape[0] == 0 or lane.shape[0] == 0:
        return False

    hit = ((horizontal[:, None] == o_horizontal[None, :]) &
           (np.abs(lane[:, None] - o_lane[None, :]) < limit) &
           (hi[:, None] > o_lo[None, :] + _EPS) &
           (lo[:, None] < o_hi[None, :] - _EPS) &
           (other_owner[None, :] != owner))

    return bool(hit.any())


@_check_types.do
def _path_folds(runs: _Runs, limit: float) -> bool:
    """
    Test whether a path runs too close beside an earlier stretch of itself.

    This is the rule :func:`_astar` holds every route to, applied to a path that
    was reshaped instead of searched. A jog that has shrunk to nothing is the
    classic case: the runs on either side of it end up a hair apart. Neighbouring
    runs are perpendicular, so only runs at least two apart can conflict.

    :param runs: The path's runs in order, from :func:`_runs`.
    :type runs:
        tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray, numpy.ndarray]

    :param limit: Two parallel runs closer than this conflict, in mm.
    :type limit: float

    :returns: ``True`` when the path folds back on itself.
    :rtype: bool
    """

    horizontal, lane, lo, hi = runs
    n = lane.shape[0]

    if n < 3:
        return False

    hit = ((horizontal[:, None] == horizontal[None, :]) &
           (np.abs(lane[:, None] - lane[None, :]) < limit) &
           (hi[:, None] > lo[None, :] + _EPS) &
           (lo[:, None] < hi[None, :] - _EPS) &
           np.triu(np.ones((n, n), dtype=bool), 2))

    return bool(hit.any())


class ShiftJob(NamedTuple):
    """
    One wire whose end sits on an object that just moved.

    This is the input to :func:`plan_shift`.

    * wire: The wire.
    * path: The wire's polyline with the MOVING end FIRST, exactly as it stands
            now: that end already at its new place, every other point still
            where it was.
    * axis: Axis of the terminal's exit stub, 0 for x and 1 for z.
    * sign: Direction of the stub along that axis.
    * stub_length: Length of the stub in mm.
    """

    wire: "_wire_obj.Wire"
    path: list[tuple[float, float]]
    axis: int
    sign: int
    stub_length: float


@_check_types.do
def _shift_candidates(
    job: ShiftJob,
    delta: tuple[float, float]
) -> list[list[tuple[int, tuple[float, float]]]]:

    """
    List the ways a wire can follow its moved end without a new route.

    The path leaves the terminal along its stub and turns at some first waypoint
    ``W1`` (``path[1]``), then runs to ``W2``. Movement across the stub drags
    ``W1`` along sideways; movement along it only lengthens or shortens the
    first run, which has to stay at least a stub long.

    While there is slack in the first run:

    1. Slide ``W1`` sideways with the terminal. ``W2`` and everything beyond
       stays put; only the run ``W1 -> W2`` changes length.
    2. Shift the jog rigidly: ``W1``, ``W2`` and ``W3`` all move sideways
       together, keeping the shape the router laid out (and the bundle's even
       spacing); only the run ``W3 -> W4`` changes length.

    Once the terminal has caught up with the turn (no slack left, typically a
    wire that turns right at its stub end):

    3. Carry the first sideways run forward with the terminal: ``W1`` and ``W2``
       both move along the stub direction by the same amount, so the first run
       keeps its length; only the run ``W2 -> W3`` changes.

    :param job: The wire and its stub description.
    :type job: :class:`ShiftJob`

    :param delta: ``(x, z)`` distance the terminal moved.
    :type delta: tuple[float, float]

    :returns: The candidates, cheapest first, each a list of
        ``(index into job.path, new point)``. Empty if the path cannot follow at
        all.
    :rtype: list[list[tuple[int, tuple[float, float]]]]
    """

    path = job.path
    if len(path) < 3:
        return []

    u = job.axis
    p = 1 - u
    tol = 1e-3

    terminal = path[0]
    first = path[1]
    second = path[2]
    old_terminal = (terminal[0] - delta[0], terminal[1] - delta[1])

    # Is this the shape we expect: out along the stub, then turn?
    if (
        abs(first[p] - old_terminal[p]) > tol or
        abs(first[u] - second[u]) > tol
    ):
        return []

    shift = terminal[p] - old_terminal[p]
    advance = terminal[u] - old_terminal[u]

    if abs(shift) < 1e-9 and abs(advance) < 1e-9:
        return [[]]

    @_check_types.do
    def moved(point: Iterable[float], amount: float, axis: int) -> tuple[float, float]:
        """
        Return a copy of a point moved along one axis.

        :param point: ``(x, z)`` point.
        :type point: Iterable[float]

        :param amount: Distance to move, in mm.
        :type amount: float

        :param axis: 0 to move in x, 1 to move in z.
        :type axis: int

        :returns: The moved ``(x, z)`` point.
        :rtype: tuple[float, float]
        """

        new = list(point)
        new[axis] = point[axis] + amount

        return new[0], new[1]

    @_check_types.do
    def keeps_direction(before: Iterable[float], after: Iterable[float], target: Iterable[float], axis: int) -> bool:
        """
        Test whether a run still heads the same way after its end moved.

        The run to *target* must also remain longer than the tolerance.

        :param before: The run's end point before the move.
        :type before: Iterable[float]

        :param after: The run's end point after the move.
        :type after: Iterable[float]

        :param target: The other end of the run.
        :type target: Iterable[float]

        :param axis: Axis the run lies along, 0 for x and 1 for z.
        :type axis: int

        :returns: ``True`` when the direction is kept.
        :rtype: bool
        """

        # Still runs the same way to *target*, and by more than nothing.
        old = target[axis] - before[axis]
        new = target[axis] - after[axis]

        return abs(new) > tol and (old > 0) == (new > 0)

    candidates = []

    if (first[u] - terminal[u]) * job.sign >= job.stub_length - 1e-4:
        first_new = moved(first, shift, p)

        if abs(shift) < 1e-9:
            candidates.append([])
        elif keeps_direction(first, first_new, second, p):
            candidates.append([(1, first_new)])

        if (
            abs(shift) >= 1e-9 and
            len(path) >= 5 and
            abs(second[p] - path[3][p]) <= tol and
            abs(path[3][u] - path[4][u]) <= tol
        ):
            third = path[3]
            second_new = moved(second, shift, p)
            third_new = moved(third, shift, p)

            if keeps_direction(third, third_new, path[4], p):
                candidates.append(
                    [(1, first_new), (2, second_new), (3, third_new)])

    elif len(path) >= 4 and abs(second[p] - path[3][p]) <= tol:
        # Out of slack: carry the first vertical run along with the terminal.
        third = path[3]
        first_new = moved(moved(first, advance, u), shift, p)
        second_new = moved(second, advance, u)

        if keeps_direction(second, second_new, third, u):
            candidates.append([(1, first_new), (2, second_new)])

    return candidates


@_check_types.do
def plan_shift(
    project: "_project.Project",
    jobs: list[ShiftJob],
    delta: tuple[float, float]
) -> dict:

    """
    Let wires follow a moved object without a new route where legal.

    A route is worth keeping until it collides: nothing here searches. Each
    wire's candidates (see :func:`_shift_candidates`) are checked against every
    housing (the WHOLE path, since the moved object itself may now be in the way
    of a run that used to be clear) and against every other wire's lanes. Wires
    are taken in order, and a wire not yet placed counts only as its fixed exit
    stub and the part of its path no candidate touches, the way the drag
    handler's unsettled wires always have. Each placed wire then counts as its
    new path for the wires after it.

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param jobs: The wires to shift, in the order they are placed.
    :type jobs: list[:class:`ShiftJob`]

    :param delta: ``(x, z)`` distance the object moved.
    :type delta: tuple[float, float]

    :returns: ``{wire: updates}``, where *updates* is a list of
        ``(index into that job's path, new point)`` to apply, or ``None`` for a
        wire that has to be routed properly instead.
    :rtype: dict
    """

    limit = _lane_spacing() - _LANE_EPS
    rects = np.array(
        _obstacle_rects(project, -math.inf, -math.inf, math.inf, math.inf),
        dtype=np.float64).reshape(-1, 4)

    batch = {job.wire for job in jobs}
    static = _static_segments(project, batch)

    segments = [static]
    owners = [np.full(static.shape[0], -1)]

    @_check_types.do
    def add(owner: int, points: list[tuple[float, float]]) -> None:
        """
        Record a polyline's segments as lanes belonging to one job.

        A polyline with fewer than two points is ignored.

        :param owner: Index of the job that owns the segments.
        :type owner: int

        :param points: The ``(x, z)`` points of the polyline.
        :type points: list[tuple[float, float]]
        """

        if len(points) >= 2:
            segments.append(np.array(
                list(zip(points, points[1:])),
                dtype=np.float64).reshape(-1, 2, 2))

            owners.append(np.full(len(points) - 1, owner))

    # Everyone starts out unplaced: just the stub, and the far part of the path.
    for index, job in enumerate(jobs):
        end = list(job.path[0])
        end[job.axis] += job.sign * job.stub_length
        add(index, [job.path[0], (end[0], end[1])])
        add(index, job.path[4:])

    result = {}
    for index, job in enumerate(jobs):
        result[job.wire] = None

        all_segments = np.concatenate(segments)
        other = _runs(all_segments)
        other_owner = np.concatenate(owners)

        for updates in _shift_candidates(job, delta):
            path = list(job.path)
            for at, point in updates:
                path[at] = point

            changed = np.array(
                list(zip(path, path[1:])), dtype=np.float64).reshape(-1, 2, 2)

            if changed.shape[0] == 0:
                continue

            runs = _runs(changed)
            if _runs_hit_rects(runs, rects) or _path_folds(runs, limit):
                continue

            # The WHOLE path against everyone else's lanes, not just the part that
            # moved: a wire placed later may still be sitting where this wire's
            # moved front now lands, and this is the only moment the pair is checked.
            if _runs_hit_runs(runs, other, other_owner, index, limit):
                continue

            result[job.wire] = updates
            add(index, path)
            break

    return result


@_check_types.do
def build_frame(
    project: "_project.Project",
    batch: dict,
    pack_with: Iterable["_wire_obj.Wire"] = ()
) -> RoutingFrame | None:

    """
    Make a :class:`RoutingFrame` for a batch of wires, if one can be used.

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param batch: ``{wire: WireEnds}`` for the wires to route.
    :type batch: dict[:class:`~harness_designer.objects.wire.Wire`,
        :class:`WireEnds`]

    :param pack_with: Wires outside the batch to run alongside (see
        :class:`RoutingFrame`).
    :type pack_with: Iterable[:class:`~harness_designer.objects.wire.Wire`]

    :returns: The frame, or ``None`` when there is nothing to route or the
        compiled search is not built here; callers then route wire by wire with
        :func:`route`.
    :rtype: :class:`RoutingFrame` or None
    """

    if not batch or _astar_ext is None:
        return None

    return RoutingFrame(project, batch, pack_with)


@_check_types.do
def route(
    project: "_project.Project",
    start: tuple[float, float],
    stop: tuple[float, float],
    ignore_wire: _Union["_wire_obj.Wire", None] = None,
    skip_wires: frozenset["_wire_obj.Wire"] = frozenset(),
    start_anchor: tuple[float, float] | None = None,
    stop_anchor: tuple[float, float] | None = None,
    extra_segments: list[tuple[tuple[float, float], tuple[float, float]]] | None = None
) -> list[tuple[float, float]]:

    """
    Find the bend points of an orthogonal path between two points.

    The path avoids every housing, splice, note and terminal stub cylinder, does
    not run along another connected wire's lane (crossing one is fine), and
    never doubles back to run too close and parallel to a stretch of its own
    path (see :func:`_astar`).

    The search window is widened and retried when the wire is boxed in. If that
    never succeeds the other wires' lanes are ignored (run close to a wire
    rather than through a housing), and if even that fails a single dogleg is
    returned rather than leaving the wire with no path at all.

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param start: ``(x, z)`` start of the route.
    :type start: tuple[float, float]

    :param stop: ``(x, z)`` end of the route.
    :type stop: tuple[float, float]

    :param ignore_wire: The wire being (re-)routed, if it already exists. It is
        excluded from the lane check so it never blocks its own path, and so are
        the obstacles of the splices and terminals it is directly attached to
        (see :func:`_obstacle_rects`).
    :type ignore_wire: :class:`~harness_designer.objects.wire.Wire` or None

    :param skip_wires: See :func:`_wire_segments`.
    :type skip_wires: frozenset[:class:`~harness_designer.objects.wire.Wire`]

    :param start_anchor: If *start* is itself a terminal exit stub end, the true
        end point behind it. The path's first step may not head back toward it,
        so it can never fold back over that already placed stub. ``None`` applies
        no constraint, for a *start* with no stub (e.g. splice attached).
    :type start_anchor: tuple[float, float] or None

    :param stop_anchor: The mirror image of *start_anchor* for *stop*.
    :type stop_anchor: tuple[float, float] or None

    :param extra_segments: Additional ``((x1, z1), (x2, z2))`` lanes treated
        like any other wire's segment. Used for the fixed exit stubs of the
        *skip_wires* siblings (see ``reroute.reroute_wire``): a sibling's final
        path is ignored while it is unsettled, but the short straight run out of
        its terminal is mandatory geometry that will be there regardless, so this
        route must not squat on it.
    :type extra_segments:
        list[tuple[tuple[float, float], tuple[float, float]]] or None

    :returns: The minimal list of interior ``(x, z)`` bend points, empty when a
        straight horizontal or vertical run reaches.
    :rtype: list[tuple[float, float]]
    """

    pitch = _lane_spacing()
    margin = Config.layout.housing_spacing

    # start_anchor sits BEHIND start (the already-placed stub segment runs
    # anchor -> start) -- forbid the interior's first step from heading
    # back toward it, i.e. the exact reverse of that stub's own direction.
    forbid_start_dir = (
        None if start_anchor is None
        else _direction_sign(start_anchor[0] - start[0], start_anchor[1] - start[1]))

    # stop_anchor sits AHEAD of stop (the already-placed stub segment
    # continues stop -> anchor) -- forbid the interior's LAST step (its
    # arrival direction at stop) from being the exact reverse of that
    # same stub direction, i.e. from arriving already headed away from
    # the anchor (mirror image of the start case above, opposite sign).
    forbid_goal_dir = (
        None if stop_anchor is None
        else _direction_sign(stop[0] - stop_anchor[0], stop[1] - stop_anchor[1]))

    path = None
    for _ in range(_MAX_WINDOW_RETRIES):
        lo_x, lo_z, hi_x, hi_z, rects = _search_window(
            project, start, stop, margin, ignore_wire)

        segments = _wire_segments(project, lo_x, lo_z, hi_x, hi_z,
                                  ignore_wire=ignore_wire, skip_wires=skip_wires)

        if extra_segments:
            segments = np.concatenate(
                (segments,
                 np.array(extra_segments, dtype=np.float64).reshape(-1, 2, 2)))

        x_lines = [v for r in rects for v in (r[0], r[2])]
        z_lines = [v for r in rects for v in (r[1], r[3])]

        # The window can be wider than start/stop's own bbox (it grows to
        # take in every obstacle it touches, see _search_window), so the
        # axes cover all of it -- otherwise A* couldn't reach the lanes
        # that go around them.
        xs = _build_axis(start[0], stop[0], x_lines, lo_x, hi_x, pitch)
        zs = _build_axis(start[1], stop[1], z_lines, lo_z, hi_z, pitch)

        start_ij = (int(np.searchsorted(xs, round(start[0] * _SCALE))),
                    int(np.searchsorted(zs, round(start[1] * _SCALE))))

        goal_ij = (int(np.searchsorted(xs, round(stop[0] * _SCALE))),
                   int(np.searchsorted(zs, round(stop[1] * _SCALE))))

        path = _astar(xs, zs, start_ij, goal_ij, rects, _prepare_lanes(segments),
                      forbid_start_dir, forbid_goal_dir)

        if path is not None:
            break

        # Boxed in at this width -- try again with a wider berth.
        margin *= 2.0

    if path is None:
        # Boxed in by other wires' lanes -- still avoid every housing, splice
        # and note (run close to a wire rather than through a housing).
        # xs/zs/start_ij/goal_ij are from the last, widest attempt above.
        path = _astar(xs, zs, start_ij, goal_ij, rects,   # NOQA
                      _NO_LANES, forbid_start_dir, forbid_goal_dir)

        # if path is not None:
        #    # print('ROUTE RELAXED (ignored wire lanes, housings still avoided)',  # DEBUG (temporary)
        #          # f'start={start} stop={stop}')

    if path is None:
        # DEBUG (temporary): A* found nothing even after widening -- dump
        # everything it was given so the failure can be reproduced.
        # print(f'ROUTE FALLBACK (dogleg) start={start} stop={stop} '
        #      # f'start_anchor={start_anchor} stop_anchor={stop_anchor} '
        #      # f'forbid_start_dir={forbid_start_dir} forbid_goal_dir={forbid_goal_dir}')
        # print(f'    window=({lo_x:.3f}, {lo_z:.3f}, {hi_x:.3f}, {hi_z:.3f}) margin={margin}')
        # print(f'    start_blocked={_node_blocked(start[0], start[1], rects)} '
        #      # f'stop_blocked={_node_blocked(stop[0], stop[1], rects)}')
        # for rect in rects:
        #    # print(f'    rect {tuple(round(v, 3) for v in rect)}')
        # for seg in segments:
        #    # print(f'    seg {seg}')

        # No orthogonal route avoiding every obstacle exists at this
        # resolution/margin -- fall back to a direct single dogleg
        # (matches _build_axis always including both endpoints, so this
        # can only happen with obstacles genuinely boxing the endpoint
        # in) rather than leaving the wire with no path at all.
        return [(stop[0], start[1])]

    xs_mm = (xs / _SCALE).tolist()
    zs_mm = (zs / _SCALE).tolist()

    return _collapse([(xs_mm[i], zs_mm[j]) for i, j in path])
