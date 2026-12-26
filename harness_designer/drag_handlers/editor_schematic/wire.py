# © 2025-2026 Kevin G. Schlosser

"""Interior-segment drag for a Wire in the Schematic Editor.

Every schematic wire is a strictly orthogonal (horizontal/vertical-only)
chain of points: its true start, zero or more interior waypoints (each a
real ``WireLayout``), and its true stop -- consecutive segments always
alternate H/V (see ``wire_routing.routing``, the auto-router
that lays this out in the first place).

Only a segment fully bounded by two real waypoints (not the wire's own
true start/stop, which are anchored to whatever they're attached to and
never move here) can be dragged directly. Dragging one moves both of its
bounding waypoints together by the same perpendicular delta (their
along-the-segment coordinate never changes -- it's shared with whichever
fixed point the *next* segment over connects to, so the path either side
stays orthogonal automatically, no re-derivation needed).

**A segment touching a true end.** Clicking one (an L-shaped wire's two
runs, or a straight wire's only run) makes it draggable by putting the
missing waypoints in first (:func:`_plan_end_segment_drag`), so the run
gets its own perpendicular jog at that end. A terminal's exit stub is a
fixed straight run -- :func:`~...wire_routing.reroute._terminal_exit_stub_point`
-- so at a terminal the jog goes at the END of that stub (two coincident
waypoints there: the fixed one closing the stub, the dragged one opening
the jog); anywhere without an exit direction (a splice, a junction
terminal) it starts right at the true end (one waypoint). They start out
coincident with what they split, so the path doesn't change until the
mouse actually moves, and a click that never drags puts them straight
back (see the commit in :meth:`Wire.delete`). A run that is only the
stub itself (no room past it) isn't draggable.

Five things happen live, every move:

- **Straightening.** If the moved segment's own connecting segment to
  a fixed neighbor shrinks to zero length (the dragged point has
  reached that neighbor's own coordinate), the wire has gone straight
  through there: the dragged segment now lies on the same line as the
  segment on the far side of that neighbor, so the two are ONE section
  and BOTH waypoints of the jog (the dragged point and the neighbor, if
  the neighbor is a real waypoint rather than the wire's own true end)
  are redundant. Rather than delete/recreate their ``WireLayout`` rows on
  every frame (thrashy, and wrong if the user backtracks a pixel later),
  they're simply hidden (``obj.objschematic.is_visible = False``) --
  shown again the moment the drag moves back past straight. The actual
  DB delete only happens once, on release, for whichever side(s) are
  still collapsed then (judged from the live points, not a flag).
- **Obstacle clamp.** The two connecting edges (dragged-point to fixed
  neighbor on either side) are a hard clamp, exactly as before: blocked
  by ``routing.segment_blocked`` (crosses a housing/terminal stub, or
  runs closer than ``Config.layout.wire_spacing`` to another connected
  wire's own parallel lane) means the candidate move is rejected
  outright and both points stay at the last legal position. These two
  never push -- only the segment actually being dragged does (below).
- **Push/shove.** The dragged segment itself (near -> far) no longer
  just clamps the instant it would run too close to another wire's own
  parallel run. Instead (see :func:`_attempt_push`) it tries to shove
  that other wire's own segment further out of the way first -- which
  can in turn need to shove whatever IT'S now too close to, cascading
  as deep as the stack goes (:data:`_MAX_PUSH_DEPTH` deep) -- and only
  falls back to a hard clamp once some link in that chain genuinely
  can't move (it cuts through a housing/terminal stub, or it isn't a
  segment this mechanism can move at all -- one bounded by a true wire
  end rather than two real waypoints). A segment that crosses a housing
  or a terminal's own stub is always a hard clamp outright, same as
  ever -- nothing pushes a housing aside.

- **Partial move / jog.** A push can fail even though the blocking
  wire's segment doesn't actually run the dragged segment's WHOLE
  length -- it might only overlap part of it, leaving the rest genuinely
  clear. When that's the case, and the mouse itself is over the clear
  part (not over where the blocker actually is), clamping the entire
  segment is needlessly conservative: :meth:`Wire._maybe_partial_jog`
  splits the drag in two instead -- the still-blocked side is pinned
  exactly at the last legal lane, the side the mouse is actually over
  keeps following it, and 2 new waypoints are spliced in at the
  boundary between them for the resulting step. This re-plans the drag
  onto the newly freed segment for the rest of the gesture -- the
  pinned side becomes an ordinary fixed neighbor from here on, same as
  the wire's own true start/stop always were.

  Once a push chain fails outright -- no partial jog applies either --
  and the user keeps dragging well past where it gave up, continuing to
  just sit at the clamped position stops being useful -- so
  :func:`_maybe_reroute_past` gives up on this interactive per-segment
  drag entirely and asks the auto-router (``wire_routing.reroute.
  reroute_wire``) for a whole fresh path instead, the only way to
  actually get the wire past a stack it can't shove aside or jog around.
  From that point on this handler goes inert for the rest of the
  gesture (:attr:`Wire._rerouted`) -- the wire's own waypoint structure
  just changed out from under the plan this drag started with, so
  there's nothing left here to keep dragging.
"""

from typing import TYPE_CHECKING, Union as _Union

import math

from .. import editor_schematic as _editor_schematic
from ...wire_routing import routing as _wire_routing
from ...wire_routing import reroute as _wire_reroute
from ...database.project_db import pjt_wire as _pjt_wire
from ...geometry import point as _point
from ... import debug as _debug
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_schematic import canvas as _canvas
    from ... import objects as _objects
    from ...objects import project as _project
    from ...objects import wire as _wire_obj
    from ...objects import wire_layout as _wire_layout_obj
    from ...database.project_db import pjt_point2d as _pjt_point2d


# How many wires deep a single push can cascade through before giving up --
# a generous ceiling against a pathological stack, not a number expected to
# ever actually bind in practice (a real bundle is a handful of wires wide).
_MAX_PUSH_DEPTH = 12

# How close a candidate lane needs to be to a fixed neighbor's own coordinate
# (as a fraction of one lane spacing) before it snaps to dead straight and
# the connecting run between them is treated as collapsed -- see __call__'s
# own straightening snap. Tunable: this is a feel/UX threshold, not a
# geometric constant with one correct value.
_STRAIGHTEN_TOLERANCE_FRACTION = 0.2


class WireSegmentDragPlan:
    """
    What a click on a wire's rendered strand should drag.

    Computed once at drag start by :func:`plan_wire_segment_drag`, and also built for
    an arbitrary segment index by :func:`_pushable_segment_plan` when deciding
    whether another wire's segment can be shoved out of the way (see
    :func:`_segment_plan_at`).

    * p_before: Live point just before the dragged segment. Fixed; may be the wire's
                own true start.
    * p_near: Live point at the dragged segment's start. Moves.
    * p_far: Live point at the dragged segment's end. Moves.
    * p_after: Live point just after the dragged segment. Fixed; may be the wire's
               own true stop.
    * horizontal: ``True`` when the dragged segment is horizontal. The drag moves it
                  perpendicular to itself: in Z when horizontal, in X when vertical.
    * layout_near: The ``WireLayout`` facade at ``p_near``, hidden and shown as the
                   near side's connecting segment collapses and uncollapses.
    * layout_far: The same for ``p_far``.
    * waypoint_near: The ``pjt_points2d`` row behind ``p_near``. It is the row that
                     is deleted on release if that side ends up collapsed
                     (``layout_near`` only owns the marker, not the point row).
    * waypoint_far: The same for ``p_far``.
    * waypoint_before: The row behind ``p_before``, or ``None`` when ``p_before`` is
                       the wire's true start. When the near side collapses, the
                       segment beyond ``p_before`` becomes one section with the
                       dragged one, so this waypoint is redundant too and is removed
                       along with ``waypoint_near``.
    * waypoint_after: The same for ``p_after``.
    * layout_before: The ``WireLayout`` facade at ``p_before``, or ``None`` when
                     there is no such waypoint or no facade was found.
    * layout_after: The same for ``p_after``.
    """

    __slots__ = (
        'p_before', 'p_near', 'p_far', 'p_after', 'horizontal',
        'layout_near', 'layout_far', 'waypoint_near', 'waypoint_far',
        'waypoint_before', 'waypoint_after', 'layout_before', 'layout_after')

    @_check_types.do
    def __init__(self, p_before: _point.Point, p_near: _point.Point, p_far: _point.Point,
                p_after: _point.Point, horizontal: bool,
                layout_near: _Union["_wire_layout_obj.WireLayout", None], layout_far: _Union["_wire_layout_obj.WireLayout", None],
                waypoint_near: "_pjt_point2d.PJTPoint2D", waypoint_far: "_pjt_point2d.PJTPoint2D",
                waypoint_before: _Union["_pjt_point2d.PJTPoint2D", None] = None,
                waypoint_after: _Union["_pjt_point2d.PJTPoint2D", None] = None,
                layout_before: _Union["_wire_layout_obj.WireLayout", None] = None, layout_after: _Union["_wire_layout_obj.WireLayout", None] = None):
        """
        Store the points, waypoints and layouts of a segment drag.

        :param p_before: Fixed point just before the dragged segment.
        :type p_before: :class:`~harness_designer.geometry.point.Point`

        :param p_near: Moving point at the segment's start.
        :type p_near: :class:`~harness_designer.geometry.point.Point`

        :param p_far: Moving point at the segment's end.
        :type p_far: :class:`~harness_designer.geometry.point.Point`

        :param p_after: Fixed point just after the dragged segment.
        :type p_after: :class:`~harness_designer.geometry.point.Point`

        :param horizontal: Whether the dragged segment is horizontal.
        :type horizontal: bool

        :param layout_near: Layout at ``p_near``.
        :type layout_near: :class:`~harness_designer.objects.wire_layout.WireLayout` | None

        :param layout_far: Layout at ``p_far``.
        :type layout_far: :class:`~harness_designer.objects.wire_layout.WireLayout` | None

        :param waypoint_near: Point row behind ``p_near``.
        :type waypoint_near: :class:`~harness_designer.database.project_db.pjt_point2d.PJTPoint2D`

        :param waypoint_far: Point row behind ``p_far``.
        :type waypoint_far: :class:`~harness_designer.database.project_db.pjt_point2d.PJTPoint2D`

        :param waypoint_before: Point row behind ``p_before``, ``None`` when that is the
                                wire's true start.
        :type waypoint_before: :class:`~harness_designer.database.project_db.pjt_point2d.PJTPoint2D` | None

        :param waypoint_after: Point row behind ``p_after``, ``None`` when that is the
                               wire's true stop.
        :type waypoint_after: :class:`~harness_designer.database.project_db.pjt_point2d.PJTPoint2D` | None

        :param layout_before: Layout at ``p_before``.
        :type layout_before: :class:`~harness_designer.objects.wire_layout.WireLayout` | None

        :param layout_after: Layout at ``p_after``.
        :type layout_after: :class:`~harness_designer.objects.wire_layout.WireLayout` | None
        """

        self.p_before = p_before
        self.p_near = p_near
        self.p_far = p_far
        self.p_after = p_after
        self.horizontal = horizontal
        self.layout_near = layout_near
        self.layout_far = layout_far
        self.waypoint_near = waypoint_near
        self.waypoint_far = waypoint_far
        self.waypoint_before = waypoint_before
        self.waypoint_after = waypoint_after
        self.layout_before = layout_before
        self.layout_after = layout_after


@_check_types.do
def _find_layout(project: "_project.Project", point: _point.Point) -> _Union["_wire_layout_obj.WireLayout", None]:
    """
    Find the wire layout anchored at a 2D point.

    A one-time lookup at drag start; ``objects.wire.Wire.layouts`` does the same scan
    for a whole wire's points.

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param point: The live 2D point.
    :type point: :class:`~harness_designer.geometry.point.Point`

    :returns: The layout at the point, or ``None``.
    :rtype: :class:`~harness_designer.objects.wire_layout.WireLayout` | None
    """

    for layout in project.wire_layouts:
        if layout.db_obj.position2d_id == point.db_id:
            return layout

    return None


@_check_types.do
def _chain_points(wire: "_wire_obj.Wire") -> tuple[list[_point.Point], list["_pjt_point2d.PJTPoint2D"]]:
    """
    Return a wire's live 2D path from start to stop.

    Shared by :func:`plan_wire_segment_drag` and :func:`_pushable_segment_plan` so
    that both build exactly the same chain.

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :returns: ``(points, waypoints)``. ``points`` holds every live point along the
              wire (true start, each interior waypoint's point in order, true stop)
              and ``waypoints`` the ``pjt_points2d`` rows of the interior ones only,
              matching ``points[1:-1]`` one to one.
    :rtype: tuple[list[:class:`~harness_designer.geometry.point.Point`], list[:class:`~harness_designer.database.project_db.pjt_point2d.PJTPoint2D`]]
    """

    objschematic = wire.objschematic
    waypoints = list(wire.db_obj.waypoints2d)
    points = [objschematic._p1] + [wp.point for wp in waypoints] + [objschematic._p2]  # NOQA
    return points, waypoints


@_check_types.do
def _segment_plan_at(wire: "_wire_obj.Wire", points: list[_point.Point],
                      waypoints: list["_pjt_point2d.PJTPoint2D"], i: int) -> WireSegmentDragPlan | None:
    """
    Build the drag plan for one segment of a wire, given its index.

    Only a segment fully bounded by two real waypoints qualifies, that is
    ``1 <= i <= len(points) - 3``. This is the shared tail of
    :func:`plan_wire_segment_drag` (which finds the index from a click) and
    :func:`_pushable_segment_plan` (which already has it, from
    :func:`_find_blocking_wire`).

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param points: The wire's live points, from :func:`_chain_points`.
    :type points: list[:class:`~harness_designer.geometry.point.Point`]

    :param waypoints: The wire's interior point rows, from :func:`_chain_points`.
    :type waypoints: list[:class:`~harness_designer.database.project_db.pjt_point2d.PJTPoint2D`]

    :param i: Index of the segment ``points[i] -> points[i + 1]``.
    :type i: int

    :returns: The plan, or ``None`` when the segment touches a true end.
    :rtype: :class:`WireSegmentDragPlan` | None
    """

    if i < 1 or i > len(points) - 3:
        return None

    az = float(points[i].z)
    bz = float(points[i + 1].z)
    horizontal = abs(az - bz) < 1e-9

    project = wire.mainframe.project

    # points[k] is waypoints[k - 1] for every interior point; the points
    # either side of the dragged segment are real waypoints too unless
    # they're the wire's own true start/stop.
    waypoint_before = None
    layout_before = None
    if i - 1 >= 1:
        waypoint_before = waypoints[i - 2]
        layout_before = _find_layout(project, points[i - 1])

    waypoint_after = None
    layout_after = None
    if i + 2 <= len(points) - 2:
        waypoint_after = waypoints[i + 1]
        layout_after = _find_layout(project, points[i + 2])

    return WireSegmentDragPlan(
        p_before=points[i - 1], p_near=points[i], p_far=points[i + 1],
        p_after=points[i + 2], horizontal=horizontal,
        layout_near=_find_layout(project, points[i]),
        layout_far=_find_layout(project, points[i + 1]),
        waypoint_near=waypoints[i - 1], waypoint_far=waypoints[i],
        waypoint_before=waypoint_before, waypoint_after=waypoint_after,
        layout_before=layout_before, layout_after=layout_after)


# Slack (world units) for "this point is on that line" / "this run has length"
# checks when working out where an end segment's jog goes.
_END_TOL = 1e-6


@_check_types.do
def _end_jog_points(wire: "_wire_obj.Wire", end: str, p_end: tuple[float, float],
                    p_next: tuple[float, float]) -> tuple[list[tuple[float, float]], float] | None:
    """
    Work out the waypoints that give an end run a draggable jog.

    The new waypoints, all at the same spot, give the run leaving one end of the wire
    a perpendicular jog to drag. See the module docstring's "segment touching a true
    end".

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param end: Which end, ``'start'`` or ``'stop'``.
    :type end: str

    :param p_end: ``(x, z)`` of that end.
    :type p_end: tuple[float, float]

    :param p_next: ``(x, z)`` of the next point along the run.
    :type p_next: tuple[float, float]

    :returns: ``(points, along)``: the waypoint positions to insert and how far
              along the run from ``p_end`` they sit. ``None`` when the run has no
              room for a jog: it is only the terminal's own exit stub, or it is not
              a straight horizontal or vertical run past the stub.
    :rtype: tuple[list[tuple[float, float]], float] | None
    """

    dx = p_next[0] - p_end[0]
    dz = p_next[1] - p_end[1]
    run_length = math.hypot(dx, dz)

    if run_length < _END_TOL or (abs(dx) > _END_TOL and abs(dz) > _END_TOL):
        return None

    stub = _wire_reroute._terminal_exit_stub_point(wire, end)  # NOQA
    if stub is None:
        # No fixed exit direction (a splice, a junction terminal): the jog
        # can start right at the true end.
        return [p_end], 0.0

    sx = stub[0] - p_end[0]
    sz = stub[1] - p_end[1]
    along = ((sx * dx) + (sz * dz)) / run_length
    off = abs((sx * dz) - (sz * dx)) / run_length

    if off > _END_TOL or along <= _END_TOL or along >= run_length - _END_TOL:
        return None

    # The fixed waypoint closing the stub and the one that moves opening
    # the jog -- coincident until the drag actually moves.
    return [stub, stub], along


@_check_types.do
def _plan_end_segment_drag(wire: "_wire_obj.Wire", points: list[_point.Point],
                           seg_index: int) -> WireSegmentDragPlan | None:
    """
    Make a segment that touches a true end draggable and plan the drag.

    The waypoints the segment is missing are inserted (:func:`_end_jog_points`) and
    the drag is planned on the run they leave. A wire with no interior waypoints has
    one segment touching both ends, so both get a jog.

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param points: The wire's live points, from :func:`_chain_points`.
    :type points: list[:class:`~harness_designer.geometry.point.Point`]

    :param seg_index: Index of the clicked segment, which touches the true start,
                      the true stop or both.
    :type seg_index: int

    :returns: The plan, or ``None`` when there is no room for the jog, in which case
              nothing was changed.
    :rtype: :class:`WireSegmentDragPlan` | None
    """

    project = wire.mainframe.project
    positions = [(float(p.x), float(p.z)) for p in points]
    count = len(positions)

    start_jog = []
    stop_jog = []
    start_along = 0.0
    stop_along = 0.0

    if seg_index == 0:
        result = _end_jog_points(wire, 'start', positions[0], positions[1])
        if result is None:
            return None

        start_jog = result[0]
        start_along = result[1]

    if seg_index == count - 2:
        result = _end_jog_points(wire, 'stop', positions[-1], positions[-2])
        if result is None:
            return None

        stop_jog = result[0]
        stop_along = result[1]

    if start_jog and stop_jog:
        # A straight wire between two ends: the two jogs have to leave a
        # real run between them.
        run_length = math.hypot(
            positions[1][0] - positions[0][0], positions[1][1] - positions[0][1])

        if run_length - stop_along - start_along <= _END_TOL:
            return None

    interior = positions[1:-1]

    _wire_reroute.set_waypoints(project, wire, start_jog + interior + stop_jog)

    new_points, new_waypoints = _chain_points(wire)

    if start_jog:
        # The dragged run starts at the last of the new start waypoints.
        new_index = len(start_jog)
    else:
        # ... or, with only the stop end changed, at what was already the
        # last interior waypoint.
        new_index = count - 2

    return _segment_plan_at(wire, new_points, new_waypoints, new_index)


@_check_types.do
def segment_is_horizontal(wire: "_objects.ObjectBase", world: tuple[float, float]) -> bool | None:
    """
    Which way the piece of a wire nearest a position runs. Changes nothing.

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.object_base.ObjectBase`

    :param world: X and z of the position.
    :type world: tuple[float, float]

    :returns: ``True`` for horizontal, ``False`` for vertical, ``None`` if the wire has no piece.
    :rtype: bool | None
    """

    points = _chain_points(wire)[0]
    positions = [(float(p.x), float(p.z)) for p in points]
    x, z = world

    result = None
    best = math.inf

    for (ax, az), (bx, bz) in zip(positions, positions[1:]):
        # the nearest point of an axis aligned piece is the position held inside its box
        distance = math.hypot(x - min(max(x, min(ax, bx)), max(ax, bx)), z - min(max(z, min(az, bz)), max(az, bz)))

        if distance < best:
            best = distance
            result = abs(az - bz) < 1e-9

    return result


@_check_types.do
def plan_wire_segment_drag(wire: "_wire_obj.Wire", world_click: tuple[float, float]) -> WireSegmentDragPlan | None:
    """
    Work out what a click on a wire's strand should drag.

    The segment nearest the click is picked. A segment touching the wire's true start
    or stop first gets the waypoints it needs (:func:`_plan_end_segment_drag`). See
    the module docstring for the full rule.

    :param wire: The wire that was clicked.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param world_click: ``(x, z)`` world position of the click.
    :type world_click: tuple[float, float]

    :returns: The plan, or ``None`` when nothing can be dragged.
    :rtype: :class:`WireSegmentDragPlan` | None
    """

    points, waypoints = _chain_points(wire)

    positions = [(float(p.x), float(p.z)) for p in points]

    click_x, click_z = world_click
    best_i = None
    best_dist = math.inf

    for i in range(len(points) - 1):
        ax, az = positions[i]
        bx, bz = positions[i + 1]

        if abs(az - bz) < 1e-9:  # horizontal segment
            if bx == ax:
                t = 0.0
            else:
                t = max(0.0, min(1.0, (click_x - ax) / (bx - ax)))

            px, pz = ax + t * (bx - ax), az
        else:  # vertical segment
            t = max(0.0, min(1.0, (click_z - az) / (bz - az)))
            px, pz = ax, az + t * (bz - az)

        dist = math.hypot(click_x - px, click_z - pz)
        if dist < best_dist:
            best_dist = dist
            best_i = i

    if best_i is None:
        return None

    # Only i in [1, len-3] has both bounding points as real waypoints
    # (index 0 and len-1 are the wire's own true start/stop).
    if 1 <= best_i <= len(points) - 3:
        return _segment_plan_at(wire, points, waypoints, best_i)

    return _plan_end_segment_drag(wire, points, best_i)


@_check_types.do
def _pushable_segment_plan(wire: "_wire_obj.Wire", seg_index: int) -> WireSegmentDragPlan | None:
    """
    Return the plan for pushing one of another wire's segments.

    A segment can only be pushed when it is bounded by two real waypoints, the same
    rule that limits interactive dragging (see :func:`_segment_plan_at`). A segment
    touching a true end cannot be shifted, because a true end never moves; this is
    what makes a wire impossible to push.

    :param wire: The wire to be pushed.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param seg_index: Index of the segment, the edge from chain point ``seg_index``
                      to ``seg_index + 1``.
    :type seg_index: int

    :returns: The plan, or ``None`` when the segment cannot be moved.
    :rtype: :class:`WireSegmentDragPlan` | None
    """

    points, waypoints = _chain_points(wire)
    return _segment_plan_at(wire, points, waypoints, seg_index)


@_check_types.do
def _find_blocking_wire(project: "_project.Project", exclude_wires: frozenset["_wire_obj.Wire"],
                         edge_p1: tuple[float, float], edge_p2: tuple[float, float]
                         ) -> tuple["_wire_obj.Wire", int, tuple[float, float], tuple[float, float]] | None:
    """
    Find another wire whose segment runs too close to an edge.

    A segment blocks when it runs parallel to the axis-aligned edge, within one lane
    spacing of it, over a real overlapping stretch. This mirrors
    ``routing._edge_too_close_to_wire``, but resolves back to the ``Wire`` facade and
    the segment's chain index so that the blocker can be inspected and possibly
    shoved. It is a plain per-wire loop rather than the segment pool because it only
    runs once or twice per mouse move, never per A* neighbour. Wires that are not
    connected are ignored.

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param exclude_wires: Wires to ignore.
    :type exclude_wires: frozenset[:class:`~harness_designer.objects.wire.Wire`]

    :param edge_p1: ``(x, z)`` of one end of the edge.
    :type edge_p1: tuple[float, float]

    :param edge_p2: ``(x, z)`` of the other end of the edge.
    :type edge_p2: tuple[float, float]

    :returns: ``(wire, seg_index, seg_p1, seg_p2)`` for the first blocker found, or
              ``None`` when nothing is close enough to matter.
    :rtype: tuple | None
    """

    x1, z1 = edge_p1
    x2, z2 = edge_p2
    horizontal = abs(z1 - z2) < _wire_routing._EPS  # NOQA
    spacing = _wire_routing._lane_spacing()  # NOQA

    if horizontal:
        this_lo, this_hi = min(x1, x2), max(x1, x2)
    else:
        this_lo, this_hi = min(z1, z2), max(z1, z2)

    for wire in project.schematic_wires:
        if wire in exclude_wires or not wire.is_connected:
            continue

        points, _waypoints = _chain_points(wire)
        positions = [(float(p.x), float(p.z)) for p in points]

        for idx in range(len(positions) - 1):
            (ax, az), (bx, bz) = positions[idx], positions[idx + 1]
            seg_horizontal = abs(az - bz) < _wire_routing._EPS  # NOQA
            if seg_horizontal != horizontal:
                continue

            if horizontal:
                if abs(az - z1) >= spacing - _wire_routing._LANE_EPS:  # NOQA
                    continue
                lo, hi = min(ax, bx), max(ax, bx)
            else:
                if abs(ax - x1) >= spacing - _wire_routing._LANE_EPS:  # NOQA
                    continue
                lo, hi = min(az, bz), max(az, bz)

            if max(this_lo, lo) < min(this_hi, hi) - _wire_routing._EPS:  # NOQA
                return wire, idx, positions[idx], positions[idx + 1]

    return None


@_check_types.do
def _attempt_push(project: "_project.Project", wire: "_wire_obj.Wire", seg_index: int,
                  candidate_lane: float, sign: float, horizontal: bool,
                  exclude_wires: frozenset["_wire_obj.Wire"],
                  updates: list[tuple[_point.Point, float, float]], depth: int = 0) -> bool:
    """
    Try to shove a wire's segment out of the way of another.

    The segment is moved one full lane spacing beyond ``candidate_lane`` in the
    ``sign`` direction. If that brings it too close to yet another wire, that wire is
    pushed in turn, with the current wire added to the excluded set so the chain
    cannot double back, up to :data:`_MAX_PUSH_DEPTH` links deep. The push fails
    when any link in the chain is a segment touching a true end, would cut through a
    housing or a terminal's stub, or exceeds the depth limit.

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wire: The wire to push.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param seg_index: Index of the segment of that wire to push.
    :type seg_index: int

    :param candidate_lane: Perpendicular coordinate of whatever is doing the
                           pushing.
    :type candidate_lane: float

    :param sign: Direction of the push along the perpendicular axis, ``1.0`` or
                 ``-1.0``.
    :type sign: float

    :param horizontal: Whether the segments involved are horizontal.
    :type horizontal: bool

    :param exclude_wires: Wires already part of the chain.
    :type exclude_wires: frozenset[:class:`~harness_designer.objects.wire.Wire`]

    :param updates: Output list. On success the ``(point, x, z)`` moves of the whole
                    chain are appended, for one batched
                    ``wire_routing.reroute.apply_shifts`` call. It is left unchanged
                    on failure.
    :type updates: list[tuple[:class:`~harness_designer.geometry.point.Point`, float, float]]

    :param depth: How many pushes deep this call is.
    :type depth: int

    :returns: ``True`` when the whole chain can move.
    :rtype: bool
    """

    if depth >= _MAX_PUSH_DEPTH or wire in exclude_wires:
        return False

    plan = _pushable_segment_plan(wire, seg_index)
    if plan is None or plan.horizontal != horizontal:
        return False

    spacing = _wire_routing._lane_spacing()  # NOQA
    target_lane = candidate_lane + sign * spacing

    if horizontal:
        near = (float(plan.p_near.x), target_lane)
        far = (float(plan.p_far.x), target_lane)
    else:
        near = (target_lane, float(plan.p_near.z))
        far = (target_lane, float(plan.p_far.z))

    before = (float(plan.p_before.x), float(plan.p_before.z))
    after = (float(plan.p_after.x), float(plan.p_after.z))

    # The two connecting runs never push, same as the live-dragged
    # segment's own connecting runs never do -- only the segment actually
    # being moved (here, the pushed one itself) ever tries to shove
    # something else out of the way.
    if (_wire_routing.segment_blocked(project, before, near, ignore_wire=wire) or
            _wire_routing.segment_blocked(project, far, after, ignore_wire=wire)):
        return False

    reason = _wire_routing.free_segment_blocked(project, near, far, ignore_wire=wire)

    if reason in ('housing', 'terminal'):
        return False

    chain_exclude = exclude_wires | {wire}

    if reason == 'wire':
        blocker = _find_blocking_wire(project, chain_exclude, near, far)
        if blocker is None:
            # free_segment_blocked disagreed with _find_blocking_wire's
            # own (numerically slightly different) test -- treat as
            # blocked rather than silently pushing into an unknown.
            return False

        if not _attempt_push(project, blocker[0], blocker[1], target_lane, sign, horizontal,
                             chain_exclude, updates, depth + 1):
            return False

    updates.append((plan.p_near, near[0], near[1]))
    updates.append((plan.p_far, far[0], far[1]))
    return True


class Wire(_editor_schematic.DragHandlerSchematic):
    """
    Interior-segment drag of a wire in the schematic.

    See the module docstring for what happens on every move.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas", target: "_objects.ObjectBase",
                plan: WireSegmentDragPlan):
        """
        Arm a segment drag and open the project's move gesture.

        Records the perpendicular coordinate the segment started at, which the push
        direction is judged against. The gesture makes the drag's writes defer into the
        table caches until :meth:`delete`; opening it is the last statement on purpose.

        :param canvas: The schematic canvas the drag happens on.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas.Canvas`

        :param target: The wire being dragged.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param plan: The segment to drag, from :func:`plan_wire_segment_drag`.
        :type plan: :class:`WireSegmentDragPlan`
        """

        super().__init__(canvas, target)

        self._plan = plan
        self._collapsed_near = False
        self._collapsed_far = False

        # The perpendicular coordinate this drag started at -- the fixed
        # reference push direction (_origin_lane -> candidate) is judged
        # against, and the last position this drag actually reached
        # legally, used by _maybe_reroute_past to tell "still stuck at
        # the same wall" from "mouse has clearly carried on past it".
        origin = float(plan.p_near.z if plan.horizontal else plan.p_near.x)
        self._origin_lane = origin
        self._last_legal_lane = origin

        # Set True once a push chain has failed badly enough that this
        # drag gave up and asked the auto-router for a whole fresh path
        # instead (see _maybe_reroute_past) -- from that point on this
        # handler is inert for the rest of the gesture: the wire's own
        # waypoint structure changed out from under self._plan.
        self._rerouted = False
        self._pointer_along: float | None = None

        # Open the move gesture for this drag's whole lifetime -- see
        # editor_schematic/generic.py Generic.__init__ for the same hook,
        # and WRITE_DESIGN.md section 4.12. apply_shifts (called from
        # __call__ below) defers into the cache instead of the database
        # for as long as this is open. Last statement in __init__ on
        # purpose -- see editor_3d/generic.py's identical note.
        canvas.mainframe.project.begin_gesture()

    @property
    @_check_types.do
    def placement_position(self) -> _point.Point | None:
        """
        The point of the dragged segment level with the pointer.

        :returns: The point, or ``None`` when there is none to show.
        :rtype: :class:`~harness_designer.geometry.point.Point` or None
        """

        if self._rerouted or self._pointer_along is None:
            return None

        plan = self._plan

        if plan.horizontal:
            low, high = sorted((float(plan.p_near.x), float(plan.p_far.x)))
            return _point.Point(min(max(self._pointer_along, low), high), 0.0, float(plan.p_near.z))

        low, high = sorted((float(plan.p_near.z), float(plan.p_far.z)))

        return _point.Point(float(plan.p_near.x), 0.0, min(max(self._pointer_along, low), high))

    @_debug.logfunc
    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:  # NOQA -- delta unused, locked ortho camera gives an absolute world position directly
        """
        Move the dragged segment toward the cursor.

        The target position snaps straight when it is close to a fixed neighbor. A move
        is refused when either connecting run would be blocked. A blocked dragged segment
        first tries to push the other wire, then to split the drag with a jog, and
        otherwise holds the last legal position (rerouting the wire if the cursor is well
        past it). Handles of collapsed jogs are hidden or shown to match. Does nothing
        once the wire has been rerouted.

        :param delta: Unused; the locked orthographic camera gives an absolute world
                      position directly.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: The current screen-space cursor position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        if self._rerouted:
            return

        plan = self._plan
        world_pos = self._world_xz(mouse_pos)
        self._pointer_along = float(world_pos.x if plan.horizontal else world_pos.z)

        if plan.horizontal:
            candidate = float(world_pos.z)
            before_fixed = float(plan.p_before.z)
            after_fixed = float(plan.p_after.z)
        else:
            candidate = float(world_pos.x)
            before_fixed = float(plan.p_before.x)
            after_fixed = float(plan.p_after.x)

        # Snap to dead straight once merely CLOSE to lining up with a
        # fixed neighbor -- pixel-perfect alignment with a mouse is
        # impractical, so "straight or close to being straight" (the
        # feature's own original wording) has to actually mean straight,
        # not almost. Whichever neighbor it's closer to wins the rare
        # case it's within tolerance of both. This has to happen before
        # the legality checks below, not just before the collapse
        # detection near the bottom of this method -- straightening a
        # single-mm-scale nudge into an exact match is what actually
        # makes the connecting run's own length hit zero (see the module
        # docstring's "Straightening" section), so the near/far positions
        # used everywhere below need to already be the snapped ones.
        straighten_tol = _wire_routing._lane_spacing() * _STRAIGHTEN_TOLERANCE_FRACTION  # NOQA
        if abs(candidate - before_fixed) < straighten_tol:
            candidate = before_fixed
        elif abs(candidate - after_fixed) < straighten_tol:
            candidate = after_fixed

        project = self.canvas.mainframe.project

        @_check_types.do
        def _candidate_edges(value: float) -> tuple[tuple[float, float], tuple[float, float],
                                                     tuple[float, float], tuple[float, float]]:
            """
            Return the points of the segment as they would be at a lane.

            :param value: Candidate perpendicular coordinate of the dragged segment.
            :type value: float

            :returns: ``(before, near, far, after)`` as ``(x, z)`` tuples.
            :rtype: tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float]]
            """

            if plan.horizontal:
                near = (float(plan.p_near.x), value)
                far = (float(plan.p_far.x), value)
                before = (float(plan.p_before.x), before_fixed)
                after = (float(plan.p_after.x), after_fixed)
            else:
                near = (value, float(plan.p_near.z))
                far = (value, float(plan.p_far.z))
                before = (float(plan.p_before.x), float(plan.p_before.z))
                after = (float(plan.p_after.x), float(plan.p_after.z))
            return before, near, far, after

        before, near, far, after = _candidate_edges(candidate)

        # The two connecting runs are always a hard clamp -- they never
        # push, only the dragged segment itself (near -> far) does.
        if (_wire_routing.segment_blocked(project, before, near, ignore_wire=self.target) or
                _wire_routing.segment_blocked(project, far, after, ignore_wire=self.target)):
            return

        reason = _wire_routing.free_segment_blocked(project, near, far, ignore_wire=self.target)

        if reason is not None:
            pushed = False

            if reason == 'wire':
                sign = 1.0 if candidate >= self._origin_lane else -1.0
                blocker = _find_blocking_wire(project, frozenset((self.target,)), near, far)

                if blocker is not None:
                    updates = []
                    if _attempt_push(project, blocker[0], blocker[1], candidate, sign, plan.horizontal,
                                     frozenset((self.target,)), updates):
                        _wire_reroute.apply_shifts(project, updates)
                        pushed = True
                    else:
                        along = float(world_pos.x if plan.horizontal else world_pos.z)
                        if self._maybe_partial_jog(project, candidate, along, blocker):
                            # Already fully applied -- including this
                            # frame's own move, on whichever side turned
                            # out to be free -- and re-planned onto the
                            # newly freed segment. Nothing left to do
                            # this frame.
                            return

            if not pushed:
                # A housing/terminal hit, a wire that couldn't be pushed
                # out of the way and didn't qualify for a partial jog
                # either -- last legal position holds, unless the mouse
                # has clearly carried on past it (see _maybe_reroute_past).
                self._maybe_reroute_past(project, candidate)
                return

        if plan.horizontal:
            plan.p_near.z = candidate
            plan.p_far.z = candidate
        else:
            plan.p_near.x = candidate
            plan.p_far.x = candidate

        self._last_legal_lane = candidate

        collapsed_near = abs(candidate - before_fixed) < 1e-6
        collapsed_far = abs(candidate - after_fixed) < 1e-6

        # Both waypoints of a collapsed side's jog are redundant (see the
        # module docstring's "Straightening"), so both handles go.
        if collapsed_near != self._collapsed_near:
            for layout in (plan.layout_near, plan.layout_before):
                if layout is not None:
                    layout.objschematic.is_visible = not collapsed_near

            self._collapsed_near = collapsed_near

        if collapsed_far != self._collapsed_far:
            for layout in (plan.layout_far, plan.layout_after):
                if layout is not None:
                    layout.objschematic.is_visible = not collapsed_far

            self._collapsed_far = collapsed_far

    @_check_types.do
    def _maybe_reroute_past(self, project: "_project.Project", candidate: float) -> None:
        """
        Give up on the segment drag and reroute the whole wire.

        Used once a push has failed outright, but only when the mouse has clearly carried
        on past whatever stopped it, taken as more than one and a half lane spacings
        beyond the last legal position. There is no cheap exact "far edge of the whole
        stuck stack" short of walking the failed push chain, and this was chosen as the
        easy first version (2026-09-22), to be tuned from use. After rerouting, this
        handler is inert for the rest of the gesture.

        :param project: The project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param candidate: Perpendicular coordinate the mouse is asking for.
        :type candidate: float
        """

        if self._rerouted:
            return

        spacing = _wire_routing._lane_spacing()  # NOQA
        if abs(candidate - self._last_legal_lane) > spacing * 1.5:
            _wire_reroute.reroute_wire(project, self.target)
            self._rerouted = True

    @_check_types.do
    def _maybe_partial_jog(self, project: "_project.Project", candidate: float, along: float,
                            blocker: tuple["_wire_obj.Wire", int, tuple[float, float], tuple[float, float]]
                            ) -> bool:
        """
        Split the drag so that the unblocked part of the segment keeps moving.

        Applies when the blocking segment covers only part of the dragged segment's
        length and the mouse is over the clear part. The blocked side is pinned at the
        last legal lane, the other side follows the mouse, and the two new waypoints of
        the step are spliced in. The drag is then re-planned onto the freed segment. The
        step stands one full lane spacing off the blocker's edge: placed flush it would
        line up with whatever the blocking wire does at that edge, typically its own
        corner.

        :param project: The project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param candidate: Perpendicular coordinate the free side should move to.
        :type candidate: float

        :param along: Mouse position along the segment: X for a horizontal segment, Z for
                      a vertical one.
        :type along: float

        :param blocker: The blocking segment, from :func:`_find_blocking_wire`.
        :type blocker: tuple[:class:`~harness_designer.objects.wire.Wire`, int, tuple[float, float], tuple[float, float]]

        :returns: ``True`` when the jog was made and this frame is fully applied.
                  ``False``, with nothing changed, when the blocked stretch covers the
                  whole segment or is an island inside it, the mouse is not over the
                  clear side, or the new geometry would itself be blocked.
        :rtype: bool
        """

        plan = self._plan
        _wire, _idx, seg_p1, seg_p2 = blocker

        if plan.horizontal:
            near_c, far_c = float(plan.p_near.x), float(plan.p_far.x)
            b_lo, b_hi = min(seg_p1[0], seg_p2[0]), max(seg_p1[0], seg_p2[0])
        else:
            near_c, far_c = float(plan.p_near.z), float(plan.p_far.z)
            b_lo, b_hi = min(seg_p1[1], seg_p2[1]), max(seg_p1[1], seg_p2[1])

        d_lo, d_hi = min(near_c, far_c), max(near_c, far_c)

        # Only the stretch where the blocker actually overlaps THIS
        # segment is "where the other wire is" -- clip to the segment's
        # own extent.
        blo = max(b_lo, d_lo)
        bhi = min(b_hi, d_hi)

        tol = _wire_routing._LANE_EPS  # NOQA
        if blo >= bhi - tol:
            return False

        touches_low = blo <= d_lo + tol
        touches_high = bhi >= d_hi - tol

        # The jog itself is stood off from the blocker's own edge by a
        # full lane spacing, not placed flush against it -- flush would
        # put the jog's own perpendicular step in direct alignment with
        # whatever the blocking wire does right at that edge (its own
        # corner turning out perpendicular there is the common case),
        # instead of clearing it the same way every other parallel run
        # in this router keeps its distance (confirmed 2026-09-22,
        # Kevin: the first version placed it flush and that was wrong).
        spacing = _wire_routing._lane_spacing()  # NOQA

        if touches_low and not touches_high:
            pinned_point = plan.p_near if near_c <= far_c else plan.p_far
            free_point = plan.p_far if pinned_point is plan.p_near else plan.p_near
            boundary = bhi + spacing
            if boundary >= d_hi - tol:
                return False
            mouse_clear = along > boundary + tol
        elif touches_high and not touches_low:
            pinned_point = plan.p_far if near_c <= far_c else plan.p_near
            free_point = plan.p_near if pinned_point is plan.p_far else plan.p_far
            boundary = blo - spacing
            if boundary <= d_lo + tol:
                return False
            mouse_clear = along < boundary - tol
        else:
            # Covers the whole segment, or is a strict interior island.
            return False

        if not mouse_clear:
            return False

        old_lane = self._last_legal_lane
        near_is_pinned = pinned_point is plan.p_near

        if plan.horizontal:
            new_a = (boundary, old_lane)
            new_b = (boundary, candidate)
            free_target = (float(free_point.x), candidate)
        else:
            new_a = (old_lane, boundary)
            new_b = (candidate, boundary)
            free_target = (candidate, float(free_point.z))

        # The jog step itself (new_a -> new_b, the perpendicular run
        # between the pinned and freed lanes) is the only genuinely new
        # geometry here -- the pinned side is an untouched subset of
        # what was already legal at old_lane, and the freed side's own
        # outer connecting edge (to whichever of p_before/p_after sits
        # beyond it) was already confirmed legal for *candidate* at the
        # top of __call__.
        if _wire_routing.segment_blocked(project, new_a, new_b, ignore_wire=self.target):
            return False

        if _wire_routing.free_segment_blocked(
                project, new_b, free_target, ignore_wire=self.target) is not None:
            return False

        points, waypoints = _chain_points(self.target)
        wi = None
        for k, wp in enumerate(waypoints):
            if wp.db_id == plan.waypoint_near.db_id:
                wi = k
                break

        if wi is None:
            # Shouldn't happen -- self._plan's own waypoint row, looked
            # up moments ago -- but never splice against a position that
            # can't be found.
            return False

        interior = [(float(p.x), float(p.z)) for p in points[1:-1]]

        if near_is_pinned:
            near_final = (float(plan.p_near.x), float(plan.p_near.z))
            splice = [near_final, new_a, new_b, free_target]
        else:
            far_final = (float(plan.p_far.x), float(plan.p_far.z))
            splice = [free_target, new_b, new_a, far_final]

        new_interior = interior[:wi] + splice + interior[wi + 2:]

        _wire_reroute.set_waypoints(project, self.target, new_interior)

        new_points, new_waypoints = _chain_points(self.target)
        new_i = wi + 3 if near_is_pinned else wi + 1

        new_plan = _segment_plan_at(self.target, new_points, new_waypoints, new_i)
        if new_plan is None:
            # Shouldn't happen (the indices are derived directly from
            # what was just written), but never leave the drag holding
            # a stale plan if it somehow does.
            return False

        self._plan = new_plan
        self._collapsed_near = False
        self._collapsed_far = False
        self._last_legal_lane = candidate

        return True

    @_check_types.do
    def _remove_waypoint(self, project: "_project.Project", layout: _Union["_wire_layout_obj.WireLayout", None],
                         waypoint: "_pjt_point2d.PJTPoint2D") -> None:
        """
        Delete one redundant waypoint for real.

        Removes its layout marker (through the facade when one was found at drag start,
        otherwise by sweeping the layouts at that point), then takes the point out of
        every wire route that uses it and deletes the point row. The route rows have to
        go first: they count as references, and ``PJTPoint2D.delete()`` silently refuses
        while a point is referenced, which would leave the bend in the wire after its
        handle was gone.

        :param project: The project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param layout: The waypoint's layout facade, if it was found.
        :type layout: :class:`~harness_designer.objects.wire_layout.WireLayout` | None

        :param waypoint: The waypoint's point row.
        :type waypoint: :class:`~harness_designer.database.project_db.pjt_point2d.PJTPoint2D`
        """

        if layout is not None:
            layout.delete()
        else:
            _pjt_wire.delete_layouts_at(
                project.ptables.pjt_wire_layouts_table, 'point2d_id', waypoint.db_id)

        paths_table = project.ptables.pjt_wire_paths_table
        for wire_id in paths_table.wire_ids_for_point('2d', waypoint.db_id):
            paths_table.remove(wire_id, '2d', waypoint.db_id)

        waypoint.delete()

    @_check_types.do
    def delete(self) -> None:
        """
        Commit the drag's result and close the move gesture.

        For each side whose connecting run has zero length, the dragged waypoint and the
        fixed neighbor (if it is a real waypoint and not a true end) are deleted, joining
        the two sections into one; during the drag they were only hidden. This is judged
        from the live points rather than the drag's collapsed flags, so a jog inserted for
        a drag that never moved (a plain click) is taken out again. No reroute is needed
        otherwise, as every point is already where it should be. After a mid-drag reroute
        (:meth:`_maybe_reroute_past`) there is nothing to commit.
        """

        project = self.canvas.mainframe.project

        try:
            if self._rerouted:
                super().delete()
                return

            plan = self._plan

            if plan.horizontal:
                near_collapsed = abs(float(plan.p_near.z) - float(plan.p_before.z)) < 1e-6
                far_collapsed = abs(float(plan.p_far.z) - float(plan.p_after.z)) < 1e-6
            else:
                near_collapsed = abs(float(plan.p_near.x) - float(plan.p_before.x)) < 1e-6
                far_collapsed = abs(float(plan.p_far.x) - float(plan.p_after.x)) < 1e-6

            if near_collapsed:
                self._remove_waypoint(project, plan.layout_near, plan.waypoint_near)

                if plan.waypoint_before is not None:
                    self._remove_waypoint(project, plan.layout_before, plan.waypoint_before)

            if far_collapsed:
                self._remove_waypoint(project, plan.layout_far, plan.waypoint_far)

                if plan.waypoint_after is not None:
                    self._remove_waypoint(project, plan.layout_after, plan.waypoint_after)

            self.target.objschematic.refresh_waypoints()

            super().delete()
        finally:
            # Close the gesture last, whichever way delete() exits -- see
            # __init__ above.
            project.end_gesture()
