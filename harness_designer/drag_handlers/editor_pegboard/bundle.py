# © 2025-2026 Kevin G. Schlosser

"""
Segment drag for a bundle in the Peg Board Editor.

Waypoints and bundle ends are covered by :mod:`~.generic` (a waypoint is a real
``bundle_layout.BundleLayout`` object; an end is always attached to a real
anchor, there is no free floating bundle end). What is left is clicking the
drawn strand itself between two chain nodes, close to neither: both bounding
nodes move together by the same world delta ("if a wire or bundle section is
clicked and dragged between 2 waypoints then that section should move",
confirmed 2026-08-16).

The dragged segment keeps its length, since both its points move by the same
delta. With rope pull on, the two points are resolved as one rigid unit by
``rope_pull_handler.resolve_rigid_move``. With it off, wires and cables may not
stick out of the bundle further than they do in 3D
(``rope_pull_handler.stretch_limits``), their short exits travel with the
dragged points, and each bounding node's
other touching edge, if it has one, is limited, and not independently the way a
single point clamp would, which would stretch the segment between them: the most
restrictive scale factor over both points' budgets is found first
(:meth:`Bundle._max_scale_within_budget`) and applied to both. A point that is an
outermost bundle end has no other edge, so that side is unconstrained.

This is kept as its own self contained copy, deliberately not reusing
:mod:`~.wire`. That one is built on
:class:`~harness_designer.handlers.wire_drag_base.WireDragMixin`, which assumes
``target.db_obj.part`` is a real wire part (the snap probes' AWG and crimp range
checks need a wire's conductor fields, which a bundle's part, a ``BundleCover``,
does not have), and a bundle never has a free end that could snap anyway.
"""

from typing import TYPE_CHECKING

import math

from .. import editor_pegboard as _editor_pegboard
from .. import base as _base
from ...handlers import rope_pull_handler as _rope_pull_handler
from ...handlers import wire_slack_handler as _wire_slack_handler
from ...handlers import wire_routing_handler as _wire_routing_handler
from ...geometry import point as _point
from ... import debug as _debug
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_pegboard import canvas as _canvas
    from ... import objects as _objects
    from ...objects import project as _project
    from ...database.project_db import pjt_bundle as _pjt_bundle


class SegmentDragPlan:
    """
    What a click on a bundle's drawn strand drags.

    Worked out once, when the drag starts, by :func:`plan_segment_drag`. Public
    attributes:

    * points: The two live points bounding the clicked segment; they move by the
              same delta every frame.
    * outer_budgets: One entry per point, in the same order:
                     ``(neighbour x, neighbour z, max length in mm)`` of the point's
                     other edge, or ``None`` for an outermost bundle end.
    * point_ids: Row ids of the two points.
    """

    __slots__ = ('points', 'outer_budgets', 'point_ids')

    @_check_types.do
    def __init__(self, points: tuple[_point.Point, _point.Point],
                 outer_budgets: tuple[tuple[float, float, float] | None,
                                       tuple[float, float, float] | None],
                 point_ids: tuple[bytes, bytes] | None = None):
        """
        Store the plan.

        :param points: The two points bounding the clicked segment.
        :type points: tuple[:class:`~harness_designer.geometry.point.Point`, :class:`~harness_designer.geometry.point.Point`]

        :param outer_budgets: The other edge budget of each point, see the class
                              docstring.
        :type outer_budgets: tuple[tuple[float, float, float] | None, tuple[float, float, float] | None]

        :param point_ids: Row ids of the two points.
        :type point_ids: tuple[bytes, bytes] | None
        """

        self.points = points
        self.point_ids = point_ids
        self.outer_budgets = outer_budgets


@_check_types.do
def _closest_segment_index(positions: list[tuple[float, float]], click_x: float, click_z: float) -> int:
    """
    Find the segment of a path that is nearest a click.

    :param positions: ``(x, z)`` of every node of the path, in order.
    :type positions: list[tuple[float, float]]

    :param click_x: World X of the click.
    :type click_x: float

    :param click_z: World Z of the click.
    :type click_z: float

    :returns: Index ``i`` of the segment from ``positions[i]`` to
              ``positions[i + 1]``.
    :rtype: int
    """

    best_dist = math.inf
    best_index = 0

    for i in range(len(positions) - 1):
        ax, az = positions[i]
        bx, bz = positions[i + 1]
        dx, dz = bx - ax, bz - az

        seg_len_sq = dx * dx + dz * dz
        if seg_len_sq < 1e-12:
            t = 0.0
        else:
            t = ((click_x - ax) * dx + (click_z - az) * dz) / seg_len_sq
            t = max(0.0, min(1.0, t))

        px, pz = ax + t * dx, az + t * dz
        dist = math.hypot(click_x - px, click_z - pz)

        if dist < best_dist:
            best_dist = dist
            best_index = i

    return best_index


@_check_types.do
def plan_segment_drag(project: "_project.Project", chain_db_obj: "_pjt_bundle.PJTBundle",
                       click_pos: _point.Point) -> SegmentDragPlan | None:
    """
    Work out what a click on a bundle's drawn strand drags.

    The bundle's length is split over its segments in proportion to their drawn
    lengths to get the budgets.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param chain_db_obj: The bundle row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :param click_pos: World space click position (X and Z are used).
    :type click_pos: :class:`~harness_designer.geometry.point.Point`

    :returns: The plan, or ``None`` for a chain with fewer than two nodes.
    :rtype: :class:`SegmentDragPlan` | None
    """

    ids = [chain_db_obj.start_position_pegboard_id]
    ids += [wp.db_id for wp in chain_db_obj.waypoints_pegboard]
    ids.append(chain_db_obj.stop_position_pegboard_id)

    if len(ids) < 2:
        return None

    points_table = project.ptables.pjt_points_pegboard_table
    live_points = [points_table[point_id].point for point_id in ids]
    positions = [(float(p.x), float(p.z)) for p in live_points]

    index = _closest_segment_index(
        positions, float(click_pos.x), float(click_pos.z))

    # Budgets for every edge in the chain, same proportional-split
    # formula as chain_edges.touching_edges -- computed once here rather
    # than calling that per point, since both this segment's own budget
    # (unused -- see module docstring) and each bounding point's outer
    # budget come from the same single pass.
    total_length_mm = chain_db_obj.length_mm
    distances = [
        math.hypot(positions[i + 1][0] - positions[i][0],
                   positions[i + 1][1] - positions[i][1])
        for i in range(len(positions) - 1)
    ]
    total_distance = sum(distances)

    if total_distance < 1e-9:
        budgets = [total_length_mm / len(distances)] * len(distances)
    else:
        budgets = [total_length_mm * (d / total_distance) for d in distances]

    point_a, point_b = live_points[index], live_points[index + 1]

    outer_a = None
    if index > 0:
        nx, nz = positions[index - 1]
        outer_a = (nx, nz, budgets[index - 1])

    outer_b = None
    if index + 1 < len(positions) - 1:
        nx, nz = positions[index + 2]
        outer_b = (nx, nz, budgets[index + 1])

    return SegmentDragPlan(points=(point_a, point_b), outer_budgets=(outer_a, outer_b),
                           point_ids=(ids[index], ids[index + 1]))


class Bundle(_editor_pegboard.DragHandlerPegboard):
    """
    Drag of one segment of a bundle on the peg board.

    See the module docstring.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas", target: "_objects.ObjectBase",
                 mouse_pos: _point.Point):
        """
        Plan the segment drag and open a write gesture.

        The base class constructor is skipped: it caches the budgets of one dragged
        point, but this drag moves two and the bundle has no position of its own.

        :param canvas: The peg board canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_pegboard.canvas.Canvas`

        :param target: The bundle being dragged.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param mouse_pos: Where the mouse went down, in screen space.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        # Bypass DragHandlerPegboard's own __init__ -- it caches
        # target.objpegboard.touching_budgets(), meaningful for a
        # single-point drag, but a segment drag moves TWO points and the
        # bundle wrapper itself has no position of its own at all (see
        # objects_pegboard.bundle.Bundle's own docstring).
        _base.DragHandlerBase.__init__(self, canvas, target)

        project = canvas.mainframe.project
        bundle_db_obj = target.objpegboard.db_obj

        world_pos = canvas.camera.screen_to_world(mouse_pos)
        plan = plan_segment_drag(project, bundle_db_obj, world_pos)

        self._points = plan.points
        self._outer_budgets = plan.outer_budgets

        # The world position the click itself landed on -- NOT either
        # bounding point's own position, which can (and usually does)
        # sit well away from wherever along the segment was actually
        # clicked. Every __call__ diffs against this (updated each
        # frame to whatever was actually applied) so the segment
        # translates by however far the mouse has moved since the last
        # frame -- using either point's own position as the reference
        # instead (as an earlier version of this did) made that point
        # snap outright onto the cursor on the very first move, since
        # the "delta" would then be the full point-to-click distance
        # rather than a small per-frame increment -- visually
        # indistinguishable from a new bend/waypoint suddenly appearing.
        self._last_x = float(world_pos.x)
        self._last_z = float(world_pos.z)

        # Rope-pull drag: the two bounding points as one rigid unit, measured
        # from where the drag began (see Generic and resolve_rigid_move).
        self._start_x = self._last_x
        self._start_z = self._last_z
        self._applied = (0.0, 0.0)
        self._starts = [(point_id, point.copy()) for point_id, point in zip(plan.point_ids, plan.points)]

        # With the rope pull off nothing else gives: the wires sticking out of the bundle limit the move, and the short
        # exits they leave it by go with it. The rows stay referenced, a point's write-back to its row is a weak callback.
        self._stretch_limits: list[tuple[float, float, float, float, float]] = []
        self._exit_rows: list = []

        if not _rope_pull_handler.is_enabled():
            ptables = project.ptables
            self._stretch_limits = _rope_pull_handler.stretch_limits(ptables, plan.point_ids)

            exit_ids = {
                exit_id for point_id in plan.point_ids
                for exit_id in _wire_routing_handler.guard_points_at(ptables, 'pegboard', point_id)
                if exit_id not in plan.point_ids}

            self._exit_rows = [ptables.pjt_points_pegboard_table[exit_id] for exit_id in exit_ids]

        # The slack this grab found: with the rope pull on the drag goes no further than taking it out
        self._pull_stop = _rope_pull_handler.PullStop(set())
        if _rope_pull_handler.is_enabled():
            self._pull_stop = _rope_pull_handler.pull_stop(canvas.mainframe, self._starts)

        # Open the move gesture for this drag's whole lifetime -- see
        # drag_handlers.editor_pegboard.generic.Generic.__init__ for the
        # same hook and WRITE_DESIGN.md section 4.12. Closed in delete()
        # below. Without this, every point this drag moves hits the
        # database immediately and individually on every frame instead
        # of deferring into the gesture's own batched flush -- confirmed
        # live, 2026-10-12: this class never opened a gesture at all.
        canvas.mainframe.project.begin_gesture()

    @_check_types.do
    def delete(self) -> None:
        """
        Close the write gesture, then reconcile for real if rope pull moved anything.

        The reconcile of the release frame is the one that gives bends their layouts.
        """

        try:
            super().delete()
        finally:
            # Close the gesture opened in __init__ -- see that method's
            # comment. Must run even if super().delete() raises, or the
            # gesture would silently stay open and defer every later
            # write app-wide until something else closes it.
            self.canvas.mainframe.project.end_gesture()

    @staticmethod
    @_check_types.do
    def _max_scale_within_budget(px: float, pz: float, dx: float, dz: float,
                                 nx: float, nz: float, max_length_mm: float) -> float:
        """
        The largest part of a move that keeps a point within its length budget.

        It solves ``|(point - neighbour) + t * (dx, dz)| = max_length_mm`` for the
        larger root instead of clamping the final position radially, because clamping the
        two points of the drag to different distances would stretch the segment between
        them. The point is assumed to be within the budget before the move, which every
        earlier frame ensured.

        :param px: World X of the point.
        :type px: float

        :param pz: World Z of the point.
        :type pz: float

        :param dx: Wanted movement in X.
        :type dx: float

        :param dz: Wanted movement in Z.
        :type dz: float

        :param nx: World X of the neighbour.
        :type nx: float

        :param nz: World Z of the neighbour.
        :type nz: float

        :param max_length_mm: The most the distance to the neighbour may be.
        :type max_length_mm: float

        :returns: ``t`` between 0 and 1.
        :rtype: float
        """

        ox = px - nx
        oz = pz - nz

        a = dx * dx + dz * dz
        if a < 1e-12:
            return 1.0

        b = 2.0 * (ox * dx + oz * dz)
        c = ox * ox + oz * oz - max_length_mm * max_length_mm

        discriminant = b * b - 4.0 * a * c
        if discriminant < 0.0:
            # The line the point travels along never reaches the budget
            # circle at all (passes entirely inside or entirely outside
            # it) -- no clamp needed either way.
            return 1.0

        # f(t) = a*t^2 + b*t + c is an upward parabola (a > 0); f(0) = c
        # is <= 0 by invariant (the point already satisfies its budget
        # before this frame's move). The two roots' product is c / a
        # <= 0, so they never have the same sign -- the LARGER root
        # (computed with +sqrt) is always the non-negative one, and is
        # exactly where f first crosses back above zero as t increases
        # from 0 -- i.e. the point leaving the budget circle. Do not take
        # the smaller root or filter/rank the roots by "positive" -- for
        # a point starting exactly AT the boundary (c == 0) the smaller
        # root is negative and the correct answer (0.0, no further
        # outward movement allowed) IS the larger root, not a filtered-
        # out candidate.
        sqrt_disc = math.sqrt(discriminant)
        t = (-b + sqrt_disc) / (2.0 * a)

        return max(0.0, min(1.0, t))

    @property
    @_check_types.do
    def runs_on_rope_thread(self) -> bool:
        """
        Whether this drag's mouse moves run on the rope pull thread.

        :returns: ``True`` while the rope pull is on.
        :rtype: bool
        """

        return _rope_pull_handler.is_enabled()

    @property
    @_check_types.do
    def placement_position(self) -> _point.Point | None:
        """
        The spot the segment was grabbed by: both of its ends move.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point` or None
        """

        if _rope_pull_handler.is_enabled():
            return _point.Point(self._start_x + self._applied[0], 0.0, self._start_z + self._applied[1])

        return _point.Point(self._last_x, 0.0, self._last_z)

    @_debug.logfunc
    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:  # NOQA -- delta unused, locked ortho camera gives an absolute world position directly
        """
        Move the dragged segment toward the mouse, as far as the lengths allow.

        :param delta: Not used; the locked camera gives an absolute world position from ``mouse_pos``.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Current cursor position, in screen space.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        world_pos = self.canvas.camera.screen_to_world(mouse_pos)
        target_x, target_z = float(world_pos.x), float(world_pos.z)

        if _rope_pull_handler.is_enabled():
            full_delta = (target_x - self._start_x, target_z - self._start_z)
            self._applied = _rope_pull_handler.resolve_rigid_move(
                self.canvas.mainframe, self._starts, full_delta, self._pull_stop)

            # resolve_rigid_move already reconciled every wire through this bundle;
            # moving the points one by one must not re-run a reconcile per point.
            _wire_slack_handler.WireSlackHandler._reconciling_any = True
            try:
                for (_point_id, start), point in zip(self._starts, self._points):
                    point += _point.Point(
                        float(start.x) + self._applied[0] - float(point.x), 0.0,
                        float(start.z) + self._applied[1] - float(point.z))
            finally:
                _wire_slack_handler.WireSlackHandler._reconciling_any = False

            return

        # Incremental, from the last frame's (possibly budget-clamped)
        # world position -- NOT from either bounding point's own
        # position (see __init__'s own comment on why that snapped the
        # segment onto the cursor instead of translating it).
        raw_dx = target_x - self._last_x
        raw_dz = target_z - self._last_z

        # Both points must move by the exact same delta -- find the most
        # restrictive scale factor across each point's own outer budget
        # (if any) first, then apply that single scale to both, rather
        # than clamping each point's own candidate position independently
        # (which would let the segment between them stretch or compress).
        scale = 1.0
        for point, budget in zip(self._points, self._outer_budgets):
            if budget is None:
                continue

            neighbor_x, neighbor_z, max_length_mm = budget
            point_scale = self._max_scale_within_budget(
                float(point.x), float(point.z), raw_dx, raw_dz,
                neighbor_x, neighbor_z, max_length_mm)
            scale = min(scale, point_scale)

        moved_x = float(self._points[0].x) - float(self._starts[0][1].x)
        moved_z = float(self._points[0].z) - float(self._starts[0][1].z)

        for near_x, near_z, far_x, far_z, length in self._stretch_limits:
            scale = min(scale, self._max_scale_within_budget(
                near_x + moved_x, near_z + moved_z, raw_dx, raw_dz, far_x, far_z, length))

        for point in self._points:
            point.x = float(point.x) + raw_dx * scale
            point.z = float(point.z) + raw_dz * scale

        for row in self._exit_rows:
            point = row.point
            point += _point.Point(raw_dx * scale, 0.0, raw_dz * scale)

        # Track what was actually applied, not the raw mouse target --
        # a budget-clamped frame (scale < 1) must not let the cursor
        # "run ahead" and then snap the segment forward the moment it
        # drifts back within budget.
        self._last_x += raw_dx * scale
        self._last_z += raw_dz * scale
