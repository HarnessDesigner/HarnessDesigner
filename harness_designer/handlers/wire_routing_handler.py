# © 2025-2026 Kevin G. Schlosser

"""
Skeleton-first wire routing, the engine half of BUNDLE_DESIGN.md section 2.7.

Read that section (and 2.6, the ``pjt_wire_paths`` storage design) in full
before touching this module.

**What this module does:** given a wire, the section of it the user grabbed
(the stretch between two consecutive existing wire points, per 2.7's "where the
route starts" rule), an entry terminus (a bundle's free end or a transition's
free branch) and, for every transition the route subsequently reaches, either
the branch to continue down or an instruction to end at a splice there, it walks
the skeleton, computes the two mandatory guard waypoints and writes the result
into ``pjt_wire_paths`` (see
:mod:`~harness_designer.database.project_db.pjt_wire_path`), replacing the
single straight segment between the grabbed points with the detour, as 2.7
specifies.

**Both views, one engine.** The functions take a ``view`` argument (``'3d'`` or
``'pegboard'``) and resolve the right per-view point columns and accessors
throughout: a bundle's ``start_position3d_id``/``start_position_pegboard_id``,
a branch's ``position3d_id``/``position_pegboard_id``, a transition's centre
point, a wire's start and stop, a housing's or terminal's position for the guard
group-center rule, and which of ``pjt_points3d_table`` and
``pjt_points_pegboard_table`` a new guard point is inserted into. The SKELETON
TOPOLOGY walked (which bundles, transitions and branches) is the same in either
view, only the geometry differs (BUNDLE_DESIGN.md 2.7: "A wire's route is
topology... its pjt_wire_path rows are generated FROM IT for each view"), so
the same ``EnterBundle``/``EnterBranch``/``ContinueBranch``/``EndAtSplice``
objects, wrapping the same ``PJTBundle``/``PJTTransitionBranch`` rows, drive a
call for either view. Only *grabbed_position*, the two guard points and which
of the wire's two per-view point lists is spliced differ. The 3D and peg board
calls for one wire are two separate, independent calls. (The module was first
scoped to 3D only, deferring the peg board per BUNDLE_DESIGN.md section 6's
"one view at a time" rule; that rule covered getting the engine right once
before generalizing it, not a permanent restriction.)

**Known gaps, deliberately left for a later pass (flagged, not hidden):**

1. **No shared-guard-across-wires lookup.** BUNDLE_PLACEMENT.md section 2.7
   ("Guards are shared per group") says every wire of one group (by housing, by
   terminal, or the free wire end centroid) at one bundle end should reference
   the SAME guard point, not one each. This module always creates a fresh guard
   point and never searches for one to join: there is no schema marker that
   identifies a guard to search by (adding one is a real, if small, schema
   change in both ``create_database`` locations, per MEMORY.md, left for
   whoever builds the multi-wire reuse pass). Routing two wires into the same
   bundle end gives each its own guard at the same computed position rather
   than one shared row. This applies to both views.
2. **Splice placement is caller-resolved.** The exit splice's connection point
   id is accepted directly (an :class:`EndAtSplice` hop) rather than picking a
   point on a ``PJTSplice`` here: the splice model's own rewrite (its module
   docstring's "accept models and a set number of splice points" TODO) is a
   separate, not yet scoped task. The id must be a row in the point table of
   the call's ``view``.
3. **Splice inside a bundle's own span** (BUNDLE_DESIGN.md 2.4e, allowed when
   the bundle is not concentric-twisted) is not implemented, only "splice
   inside the transition just reached" (:class:`EndAtSplice` consumed where a
   branch choice would otherwise go). Mid-bundle splice termination is a
   follow-up.
4. **A guard's follow of its bundle end** (BUNDLE_PLACEMENT.md 2.7's "driven
   by the bundle end through a point callback") is not a point callback. A
   guard is placed here at commit time; the code that moves a bundle end (the
   drag handlers and ``rope_pull_handler``) finds and moves the guards through
   :func:`guard_points_at` and :func:`reposition_guards_for_bundle_end`.
5. **Housing breakout point's "wire side" direction** is derived from the
   housing's local -Z axis (``[0, 0, -1]`` rotated by ``housing.angle3d`` for
   the 3D view, ``housing.angle_pegboard`` for the peg board), by analogy with
   the one confirmed convention for an analogous question
   (``PJTCavity.wire_position3d_id``: "the cavity's own OBB... local -Z per the
   cavity-frame convention") applied one level up, and carried over to
   ``angle_pegboard`` on the strength of that mixin's "mirroring Angle3DMixin
   exactly". Neither is independently confirmed for the housing level; verify
   against a real housing before trusting it on one whose cavities are not all
   aligned with the housing's frame the usual way.

Everything here is pure Python plus direct ``ptables`` calls (no GL, no mouse
or canvas state), so it can be exercised with a script against a real or fake
project database, per this codebase's usual verification convention (see
MEMORY.md's rope-pull entries). It has not been run against the live app.
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np

from ..geometry.point import Point as _Point
from .. import config as _config
from .. import check_types as _check_types
from . import wire_topology as _wire_topology
from ..objects import terminal as _terminal_obj
from ..objects import wire_layout as _wire_layout_obj
from ..database.project_db import pjt_cable as _pjt_cable


if TYPE_CHECKING:
    from ..database.project_db import pjt_point3d as _pjt_point3d
    from ..database.project_db import pjt_point_pegboard as _pjt_point_pegboard
    from ..database.project_db import pjt_wire as _pjt_wire
    from ..database.project_db.pjt_bases import PJTTables as _ProjectTables
    from ..database.project_db.pjt_bundle import PJTBundle as _PJTBundle
    from ..database.project_db.pjt_transition_branch import PJTTransitionBranch as _PJTTransitionBranch
    from ..database.project_db.pjt_transition import PJTTransition as _PJTTransition
    from ..database.project_db.pjt_housing import PJTHousing as _PJTHousing
    from ..objects import wire as _wire_obj
    from ..objects import splice as _splice_obj
    from ..objects import wire_service_loop as _wsl_obj


_VIEWS = ('3d', 'pegboard')

# Which ptables point table a guard/new point gets inserted into, per view.

# The real pjt_transition_branches column name for a branch's own point,
# per view -- used for the reverse "is this point a branch" lookup.
_VIEW_BRANCH_COLUMN = {'3d': 'point3d_id', 'pegboard': 'point_pegboard_id'}


@_check_types.do
def check_view(view: str) -> None:
    """
    Make sure a view name is valid.

    Public because ``handlers.wire_routing_drag`` calls it from outside this
    module.

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :raises ValueError: *view* is neither of those.
    """

    if view not in _VIEWS:
        raise ValueError(f"view must be one of {_VIEWS!r}, got {view!r}")


@_check_types.do
def _points_table(
    ptables: "_ProjectTables",
    view: str
) -> _Union["_pjt_point3d.PJTPoints3DTable",
            "_pjt_point_pegboard.PJTPointsPegboardTable"]:

    """
    Return the point table of a view.

    :param ptables: The project database tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :returns: ``pjt_points3d_table`` or ``pjt_points_pegboard_table``.
    :rtype: :class:`~harness_designer.database.project_db.pjt_point3d.PJTPoints3DTable` |
            :class:`~harness_designer.database.project_db.pjt_point_pegboard.PJTPointsPegboardTable`

    :raises ValueError: *view* is not valid.
    """

    check_view(view)
    if view == '3d':
        return ptables.pjt_points3d_table

    return ptables.pjt_points_pegboard_table


@_check_types.do
def _branch_point_id(branch: "_PJTTransitionBranch", view: str) -> bytes:
    """
    Return a transition branch's position point id for a view.

    :param branch: The branch row.
    :type branch: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :returns: The point row id.
    :rtype: bytes

    :raises ValueError: *view* is not valid.
    """

    check_view(view)

    return branch.position3d_id if view == '3d' else branch.position_pegboard_id


@_check_types.do
def _transition_centre_point_id(transition: "_PJTTransition",
                                view: str) -> bytes:
    """
    Return a transition's center point id for a view.

    :param transition: The transition row.
    :type transition: :class:`~harness_designer.database.project_db.pjt_transition.PJTTransition`

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :returns: The point row id.
    :rtype: bytes

    :raises ValueError: *view* is not valid.
    """

    check_view(view)
    if view == '3d':
        return transition.position3d_id

    return transition.position_pegboard_id


@_check_types.do
def _wire_end_point(wire_db: "_pjt_wire.PJTWire",
                    is_start: bool, view: str) -> _Point:

    """
    Return a wire's start or stop point for a view.

    :param wire_db: The wire row.
    :type wire_db: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :param is_start: ``True`` for the start, ``False`` for the stop.
    :type is_start: bool

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :returns: The point.
    :rtype: :class:`~harness_designer.geometry.point.Point`

    :raises ValueError: *view* is not valid.
    """

    check_view(view)
    if view == '3d':
        if is_start:
            return wire_db.start_position3d

        return wire_db.stop_position3d

    if is_start:
        return wire_db.start_position_pegboard

    return wire_db.stop_position_pegboard


class EnterBundle:
    """
    Entry terminus: a bundle's own free end.

    :ivar bundle: The bundle being entered.
    :ivar point: The actual ``Point`` of whichever end is free and being entered,
                 not a ``'start'``/``'stop'`` label.
    """

    @_check_types.do
    def __init__(self, bundle: "_PJTBundle", point: _Point):
        """
        Name the bundle end the route enters through.

        :param bundle: The bundle being entered.
        :type bundle: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

        :param point: The end point being entered.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self.bundle = bundle
        self.point = point


class EnterBranch:
    """
    Entry terminus: a transition's free branch.

    The branch has no bundle plugged into it, so the route enters the transition
    directly.

    :ivar branch: The free branch being entered.
    """

    @_check_types.do
    def __init__(self, branch: "_PJTTransitionBranch"):
        """
        Name the branch the route enters through.

        :param branch: The free branch being entered.
        :type branch: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`
        """

        self.branch = branch


class ContinueBranch:
    """
    A hop choice: continue down a branch of the transition just reached.

    If the branch has a bundle attached the walk continues down it automatically;
    if the branch is free the route ends there.

    :ivar branch: The branch to continue down.
    """

    @_check_types.do
    def __init__(self, branch: "_PJTTransitionBranch"):
        """
        Name the branch to continue down.

        :param branch: A branch of the transition just reached.
        :type branch: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`
        """

        self.branch = branch


class EndAtSplice:
    """
    A hop choice: end the route at a splice in the transition just reached.

    This is BUNDLE_DESIGN.md 2.4e's splice placement rule, instead of continuing
    down another branch.

    :ivar point_id: The splice's connection point.
    """

    @_check_types.do
    def __init__(self, point_id: bytes):
        """
        Name the splice point the route ends on.

        :param point_id: Row id in the point table of the view being routed. Which of
                         the splice's points it is is resolved by the caller (module
                         docstring, gap 2).
        :type point_id: bytes
        """

        self.point_id = point_id


@_check_types.do
def guard_distance(diameter: float) -> float:
    """
    Standoff distance for a wire guard.

    The floor BUNDLE_DESIGN.md 2.7 defines both for a guard's distance from the
    bundle end it attaches to and, reused as the lower clamp, for a housing
    breakout point's distance from the back of the housing: the larger of a
    configured minimum and a configured multiple of the diameter. It does not
    depend on the view, since a bundle's physical diameter does not.

    :param diameter: A bundle's diameter, or a free branch's diameter when there is
                     no bundle.
    :type diameter: float

    :returns: The distance in mm.
    :rtype: float
    """

    cfg = _config.Config.bundle.routing

    return max(cfg.guard_distance_min_mm,
               cfg.guard_distance_diameter_multiple * diameter)


@_check_types.do
def _centroid(points: list[_Point]) -> np.ndarray:
    """
    Centroid of a set of points.

    :param points: The points.
    :type points: list[:class:`~harness_designer.geometry.point.Point`]

    :returns: The ``(x, y, z)`` centroid.
    :rtype: :class:`~numpy.ndarray`

    :raises ValueError: *points* is empty.
    """

    if not points:
        raise ValueError('need at least one point')

    acc = np.zeros(3, dtype=np.float64)
    for p in points:
        acc += p.as_numpy

    return acc / len(points)


@_check_types.do
def _bundle_end_direction(bundle: "_PJTBundle",
                          end_point: _Point, view: str) -> np.ndarray:

    """
    Unit vector pointing outward from one end of a bundle.

    It continues the direction of the bundle's last section there, which is the way
    a wire guard's stub should travel (BUNDLE_PLACEMENT.md section 12, 2026-10-10
    fix: "the stub should travel in the same direction the bundle is", superseding
    the group-center direction for the bundle end case).

    The last section runs from the end to the nearest interior waypoint at that
    end, or to the bundle's other end when it has no waypoints.

    :param bundle: The bundle row.
    :type bundle: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :param end_point: The actual end ``Point``, not a ``'start'``/``'stop'`` label.
    :type end_point: :class:`~harness_designer.geometry.point.Point`

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :returns: The unit vector, or ``(1, 0, 0)`` when the section has no length.
    :rtype: :class:`~numpy.ndarray`

    :raises ValueError: *view* is not valid.
    """

    check_view(view)

    if view == '3d':
        start_point = bundle.start_position3d
    else:
        start_point = bundle.start_position_pegboard

    if end_point is start_point:
        if view == '3d':
            other_point = bundle.stop_position3d
            waypoints = bundle.waypoints3d
        else:
            other_point = bundle.stop_position_pegboard
            waypoints = bundle.waypoints_pegboard

        if waypoints:
            adjacent = waypoints[0].point
        else:
            adjacent = other_point
    else:
        other_point = start_point

        if view == '3d':
            waypoints = bundle.waypoints3d
        else:
            waypoints = bundle.waypoints_pegboard

        if waypoints:
            adjacent = waypoints[-1].point
        else:
            adjacent = other_point

    direction = end_point.as_numpy - adjacent.as_numpy
    length = float(np.linalg.norm(direction))

    if length < 1e-9:
        # Degenerate: the end coincides with its own adjacent point (a
        # zero-length bundle/section -- not expected, but guarded rather
        # than dividing by zero).
        return np.array([1.0, 0.0, 0.0])

    return direction / length


@_check_types.do
def compute_guard_position(
    bundle_end: _Point,
    group_center: np.ndarray,
    diameter: float,
    direction_override: np.ndarray | None = None
) -> _Point:

    """
    Position of a guard, one standoff distance out from a bundle end.

    With a *direction_override* (the bundle's outward end tangent, see
    :func:`_bundle_end_direction`) the guard continues straight along it, so the
    stub leaving the bundle or branch travels in the SAME direction the bundle does
    there, before anything about the wire's remaining path.

    Without one (a bare free branch, which has no bundle direction) it follows
    BUNDLE_PLACEMENT.md 2.7's original rule: along the line from *group_center* to
    *bundle_end*. The guard is placed once and does not stay bound to
    *group_center*.

    :param bundle_end: The terminus the guard stands off from.
    :type bundle_end: :class:`~harness_designer.geometry.point.Point`

    :param group_center: World position of the wire group's center.
    :type group_center: :class:`~numpy.ndarray`

    :param diameter: Diameter that drives :func:`guard_distance`.
    :type diameter: float

    :param direction_override: Direction to place the guard in.
    :type direction_override: :class:`~numpy.ndarray` | None

    :returns: A new point at the guard position.
    :rtype: :class:`~harness_designer.geometry.point.Point`
    """

    end_pos = bundle_end.as_numpy

    if direction_override is not None:
        length = float(np.linalg.norm(direction_override))

        if length >= 1e-9:
            direction = direction_override
        else:
            direction = None
    else:
        length = 0
        direction = None

    if direction is None:
        direction = group_center - end_pos
        length = float(np.linalg.norm(direction))

        if length < 1e-9:
            # Degenerate: the group's center coincides with the bundle end
            # itself (not expected in the normal single-wire case -- see
            # the module docstring's gap 1 -- but guarded rather than
            # dividing by zero). Falls back to an arbitrary horizontal
            # direction so the guard still lands somewhere sane instead of
            # raising.
            direction = np.array([1.0, 0.0, 0.0])
            length = 1.0

    unit = direction / length
    guard_pos = end_pos + unit * guard_distance(diameter)

    return _Point(float(guard_pos[0]), float(guard_pos[1]), float(guard_pos[2]))


@_check_types.do
def guard_points_at(ptables: "_ProjectTables",
                    view: str, point_id: bytes) -> list[bytes]:

    """
    Every guard point next to a given route point, in some wire's route.

    The given point is usually a bundle's start or stop point, the thing that
    actually moved. No schema marker is needed (user, 2026-10-10): a guard is a
    route point one index before or after it that is not itself part of a bundle's
    span (no ``bundle_id`` tag), which also rules out an ordinary interior bundle
    waypoint. It is meant to be run once per drag rather than per frame of anything
    else, so a plain scan per wire is fine, with no caching or stored flag.

    Callers move each returned point by the same delta they moved *point_id* by:
    the whole of BUNDLE_PLACEMENT.md section 12's "only movable when the bundle
    moves" rule.

    :param ptables: The project database tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :param point_id: The route point.
    :type point_id: bytes

    :returns: The guard point ids, without duplicates.
    :rtype: list[bytes]
    """

    guard_ids: list[bytes] = []
    seen: set = set()

    for paths_table in (ptables.pjt_wire_paths_table, ptables.pjt_cable_paths_table):
        for wire_id in paths_table.wire_ids_for_point(view, point_id):
            ordered = paths_table.for_wire(wire_id, view)
            point_ids = [row.point_id for row in ordered]

            try:
                idx = point_ids.index(point_id)
            except ValueError:
                continue

            for neighbor_idx in (idx - 1, idx + 1):
                if neighbor_idx < 0 or neighbor_idx >= len(ordered):
                    continue

                neighbor_row = ordered[neighbor_idx]
                if (
                    neighbor_row.bundle_id is not None or neighbor_row.transition_id is not None
                    or neighbor_row.transition_branch_id is not None
                ):
                    continue  # still inside a bundle's span or a transition (its centre) -- not a guard

                if neighbor_row.point_id not in seen:
                    seen.add(neighbor_row.point_id)
                    guard_ids.append(neighbor_row.point_id)

    return guard_ids


@_check_types.do
def guard_points_beside(ptables: "_ProjectTables",
                        view: str, point_ids: set) -> dict[bytes, list[bytes]]:
    """
    :func:`guard_points_at` for several points at once, reading every route only once.

    Ask it about bundle ends only, as :func:`guard_points_at`.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :param point_ids: The route points asked about.
    :type point_ids: set

    :returns: The guard points next to each point that has any.
    :rtype: dict[bytes, list[bytes]]
    """

    found: dict[bytes, dict[bytes, None]] = {}

    if not point_ids:
        return {}

    for paths_table, members in (
        (ptables.pjt_wire_paths_table, ptables.pjt_wires_table),
        (ptables.pjt_cable_paths_table, ptables.pjt_cables_table),
    ):
        for member in members:
            ordered = paths_table.for_wire(member.db_id, view)
            route = [row.point_id for row in ordered]

            for idx, point_id in enumerate(route):
                if point_id not in point_ids:
                    continue

                for neighbor_idx in (idx - 1, idx + 1):
                    if neighbor_idx < 0 or neighbor_idx >= len(ordered):
                        continue

                    neighbor_row = ordered[neighbor_idx]
                    if (
                        neighbor_row.bundle_id is not None or neighbor_row.transition_id is not None
                        or neighbor_row.transition_branch_id is not None
                    ):
                        continue  # still inside a bundle's span or a transition -- not a guard

                    found.setdefault(point_id, {})[route[neighbor_idx]] = None

    return {point_id: list(guard_ids) for point_id, guard_ids in found.items()}


@_check_types.do
def is_guard_point(ptables: "_ProjectTables",
                   view: str, point_id: bytes) -> bool:

    """
    Test whether a point is a guard waypoint in some wire's route.

    This is the lock check behind a ``WireLayout``'s ``can_drag()``
    (BUNDLE_PLACEMENT.md section 12: a guard cannot be dragged directly). It is
    :func:`guard_points_at`'s neighbor check seen from the other point: the point
    carries no ``bundle_id`` tag itself but sits next to one that does.

    :param ptables: The project database tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :param point_id: The point to check.
    :type point_id: bytes

    :returns: ``True`` when the point is a guard.
    :rtype: bool
    """

    for paths_table in (ptables.pjt_wire_paths_table, ptables.pjt_cable_paths_table):
        for wire_id in paths_table.wire_ids_for_point(view, point_id):
            ordered = paths_table.for_wire(wire_id, view)
            point_ids = [row.point_id for row in ordered]

            try:
                idx = point_ids.index(point_id)
            except ValueError:
                continue

            row = ordered[idx]
            if row.bundle_id is not None or row.transition_id is not None or row.transition_branch_id is not None:
                continue  # part of a bundle's span or a transition itself, not a guard

            for neighbor_idx in (idx - 1, idx + 1):
                if (
                    0 <= neighbor_idx < len(ordered) and
                    ordered[neighbor_idx].bundle_id is not None
                ):
                    return True

    return False


@_check_types.do
def reposition_guards_for_bundle_end(
    ptables: "_ProjectTables",
    bundle: "_PJTBundle",
    end_position: _Point,
    view: str
) -> None:

    """
    Move every guard at a bundle end to where it belongs now.

    Call whenever the bundle's SHAPE changes near that end (the end moved without
    the rest of the bundle, as when an attached transition was dragged, or the
    nearest waypoint there moved). A rigid translation of the whole bundle (the
    whole body drag of ``drag_handlers.editor_3d.bundle.Bundle``) keeps every
    direction and only needs a matching delta; this is for every other case, where
    the end's outward tangent (:func:`_bundle_end_direction`) can have changed too.

    It is safe, and cheap enough, to call on every drag frame that could matter
    (user, 2026-10-10: "not something where the calculation gets done over and over
    again"). It does nothing when there are no guards there.

    :param ptables: The project database tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param bundle: The bundle row.
    :type bundle: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :param end_position: The actual end ``Point``, not a ``'start'``/``'stop'``
                         label.
    :type end_position: :class:`~harness_designer.geometry.point.Point`

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :raises ValueError: *view* is not valid.
    """

    check_view(view)

    if view == '3d':
        start_id, stop_id = (bundle.start_position3d_id,
                             bundle.stop_position3d_id)
    else:
        start_id, stop_id = (bundle.start_position_pegboard_id,
                             bundle.stop_position_pegboard_id)

    if view == '3d':
        start_point = bundle.start_position3d
    else:
        start_point = bundle.start_position_pegboard

    if end_position is start_point:
        end_point_id = start_id
    else:
        end_point_id = stop_id

    direction = _bundle_end_direction(bundle, end_position, view)
    diameter = float(bundle.diameter)
    points_table = _points_table(ptables, view)

    for guard_id in guard_points_at(ptables, view, end_point_id):
        guard_point = points_table[guard_id].point

        target = compute_guard_position(
            end_position, np.zeros(3), diameter, direction)

        delta = target.as_numpy - guard_point.as_numpy
        guard_point += _Point(float(delta[0]), float(delta[1]), float(delta[2]))


@_check_types.do
def compute_housing_breakout_point(
    housing: "_PJTHousing",
    cavity_points: list[_Point],
    diameter: float,
    view: str = '3d',
) -> _Point:

    """
    Where wires leaving a housing break out before joining a bundle.

    BUNDLE_DESIGN.md 2.7's algorithm: take the centroid *C* of the cavity points and
    *R*, the distance of the furthest one from *C*, then move *C* away from the
    housing along its local -Z (module docstring, gap 5) by
    ``max(sqrt(3) * R, guard_distance(diameter))``.

    Gathering the right points is the caller's job: they are the wire side cavity
    points (``PJTCavity.wire_position3d``/``wire_position_pegboard``) common to the
    group joining a bundle, which per 2.7 is ALL wires common to the housing, not
    just the ones in this bundle. This function is pure geometry.

    :param housing: The housing row.
    :type housing: :class:`~harness_designer.database.project_db.pjt_housing.PJTHousing`

    :param cavity_points: Wire side cavity points of the view.
    :type cavity_points: list[:class:`~harness_designer.geometry.point.Point`]

    :param diameter: Diameter that drives :func:`guard_distance`.
    :type diameter: float

    :param view: ``'3d'`` or ``'pegboard'``, selecting the housing angle used.
    :type view: str

    :returns: A new point at the breakout position.
    :rtype: :class:`~harness_designer.geometry.point.Point`

    :raises ValueError: *view* is not valid or *cavity_points* is empty.
    """

    check_view(view)
    center = _centroid(cavity_points)

    r = 0.0
    for p in cavity_points:
        dist = float(np.linalg.norm(p.as_numpy - center))
        if dist > r:
            r = dist

    distance = max(np.sqrt(3.0) * r, guard_distance(diameter))

    if view == '3d':
        angle = housing.angle3d
    else:
        angle = housing.angle_pegboard

    local_back = np.array([0.0, 0.0, -1.0])
    direction = local_back @ angle.as_matrix_numpy

    norm = float(np.linalg.norm(direction))
    if norm < 1e-9:
        direction = local_back
    else:
        direction = direction / norm

    breakout = center + direction * distance

    return _Point(float(breakout[0]), float(breakout[1]), float(breakout[2]))


@_check_types.do
def _branch_at_point(
    ptables: "_ProjectTables",
    point_id: bytes,
    view: str
) -> _Union["_PJTTransitionBranch", None]:

    """
    Find the transition branch that uses a point as its position.

    The same query as ``handlers.transition_handler.is_bundle_end_free``, returning
    the branch instead of a bool.

    :param ptables: The project database tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param point_id: Row id in the view's point table.
    :type point_id: bytes

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :returns: The branch row, or ``None``.
    :rtype: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch` | None

    :raises ValueError: *view* is not valid.
    """

    check_view(view)
    column = _VIEW_BRANCH_COLUMN[view]
    rows = ptables.pjt_transition_branches_table.select(
        'id', **{column: point_id})

    if not rows:
        return None

    return ptables.pjt_transition_branches_table[rows[0][0]]


@_check_types.do
def _group_center_for_wire_point(
    sibling: _Union["_terminal_obj.Terminal", "_splice_obj.Splice", "_wsl_obj.WireServiceLoop", None],
    point: _Point,
    view: str,
) -> np.ndarray:

    """
    Group center used to aim the guard of the wire being routed.

    It is the housing's position when *sibling* is a seated terminal, the
    terminal's position when it is a terminal in no cavity, and otherwise the point
    itself (a free wire end, or an interior waypoint, where *sibling* is ``None``).
    It never looks at any other wire's ends to form a real multi-wire centroid
    (module docstring, gap 1).

    :param sibling: What the wire's end is attached to, if anything.
    :type sibling: :class:`~harness_designer.objects.terminal.Terminal` |
                   :class:`~harness_designer.objects.splice.Splice` |
                   :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop` |
                   None

    :param point: The wire point.
    :type point: :class:`~harness_designer.geometry.point.Point`

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :returns: The ``(x, y, z)`` center.
    :rtype: :class:`~numpy.ndarray`

    :raises ValueError: *view* is not valid.
    """

    check_view(view)

    if isinstance(sibling, _terminal_obj.Terminal):
        cavity = sibling.db_obj.cavity
        if cavity is not None:
            housing = cavity.housing
            if view == '3d':
                return housing.position3d.as_numpy

            return housing.position_pegboard.as_numpy

        if view == '3d':
            return sibling.db_obj.position3d.as_numpy

        return sibling.db_obj.position_pegboard.as_numpy

    return point.as_numpy


@_check_types.do
def _diameter_of_terminus(
    entry: _Union[EnterBundle, EnterBranch, "_PJTBundle", "_PJTTransitionBranch"]
) -> float:

    """
    Diameter that drives :func:`guard_distance` for a terminus.

    A bundle's diameter, or a free branch's project-level diameter when there is no
    bundle. A single project fact, not per view.

    :param entry: An entry terminus, or the bare bundle or branch row the walk
                  reaches later on.
    :type entry: :class:`EnterBundle` | :class:`EnterBranch` |
                 :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` |
                 :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`

    :returns: The diameter in mm.
    :rtype: float
    """

    if isinstance(entry, EnterBundle):
        return float(entry.bundle.diameter)

    if isinstance(entry, EnterBranch):
        return float(entry.branch.diameter)

    # A bare PJTBundle or PJTTransitionBranch, as route_wire's own walk
    # passes once it is past the initial entry (a far bundle end with no
    # transition, or a branch reached mid-walk with no bundle of its
    # own) -- both expose a plain .diameter property, so no further
    # isinstance split is needed here.
    return float(entry.diameter)


class RouteWalk:
    """
    Resumable walk along the bundle and transition skeleton.

    It lets an interactive session (the drag-and-drop UI, BUNDLE_PLACEMENT.md
    section 12) drive the engine ONE hop at a time, pausing at each transition
    reached (:attr:`pending_transition`) instead of needing every hop up front the
    way :func:`route_wire` does. :func:`route_wire` is a thin wrapper around it.

    Usage: construct with the entry terminus; while not :attr:`is_finished`, read
    :attr:`pending_transition` to know which transition needs a choice and call
    :meth:`choose`; once finished, call :meth:`commit` exactly once to write the
    result into ``pjt_wire_paths``.
    """

    @_check_types.do
    def __init__(
        self,
        ptables: "_ProjectTables",
        wire: "_wire_obj.Wire",
        grabbed_position: np.ndarray,
        entry: _Union[EnterBundle, EnterBranch],
        view: str,
    ):
        """
        Start a walk and advance it to the first choice or the end.

        For the peg board, the grabbed section index is clamped so the route cannot be
        spliced before a leading, or after a trailing, terminal or cavity stub point.

        :param ptables: The project database tables.
        :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

        :param wire: The wire being routed.
        :type wire: :class:`~harness_designer.objects.wire.Wire`

        :param grabbed_position: World position used to find the section of the wire,
                                 in this view's point list, that the route replaces.
        :type grabbed_position: :class:`~numpy.ndarray`

        :param entry: Where the route enters the skeleton.
        :type entry: :class:`EnterBundle` | :class:`EnterBranch`

        :param view: ``'3d'`` or ``'pegboard'``.
        :type view: str

        :raises ValueError: *view* is not valid.

        :raises TypeError: *entry* is neither an ``EnterBundle`` nor an
                           ``EnterBranch``.
        """

        check_view(view)

        self._ptables = ptables
        self._wire = wire
        self._view = view
        self._points_table = _points_table(ptables, view)

        # same helper split_wire_at_point uses
        self._section_idx = _wire_topology.segment_index(
            wire, grabbed_position, view)

        if view == 'pegboard':
            # Companion-view routing (wire_routing_drag._route_companion_view)
            # has no real click to constrain where the detour lands --
            # segment_index just picks whichever existing segment is
            # geometrically nearest the bundle/branch position, with no
            # awareness that this wire's own leading/trailing peg-board
            # interior points might be a terminal/cavity structural stub
            # (rope_pull_handler._structural_stub_ids) rather than ordinary
            # free slack. Splicing the detour BEFORE such a stub point (a
            # raw section_idx of 0, or len(existing interior)) pushes that
            # stub out of array position 0/-1 -- which defeats
            # rope_pull_handler._stub_boundary's own by-POSITION identity
            # check (it only ever reads old_ids[0]/old_ids[-1], never a
            # tag) -- and the stub then gets reconciled away as ordinary,
            # disposable slack the next time this wire's peg-board chain is
            # re-solved (the exact class of corruption _structural_stub_ids
            # was built to prevent, confirmed live 2026-10-13). A real
            # interactive drag can never land here on its own -- its own
            # eligibility precondition (WireRouteMixin._is_routing_eligible)
            # already forbids a grab touching the wire's true start/stop --
            # but nothing stops it from landing on the segment immediately
            # next to a stub either, so this clamp is unconditional here,
            # not companion-view-specific.

            # avoid a cycle at import time
            from . import rope_pull_handler as _rope_pull_handler

            leading, trailing = _rope_pull_handler.stub_boundary_for_chain(
                ptables, wire.db_obj)

            interior_count = len(wire.db_obj.waypoints_pegboard)

            self._section_idx = max(
                leading, min(self._section_idx, interior_count - trailing))

        self._point_tags: dict[bytes, dict] = {}
        self._ordered: list[bytes] = []
        self._bundle = None
        self._current_point: _Union[_Point, None] = None
        self._branch = None
        self._exit_diameter = None
        # (bundle, point) when the entry/exit terminus is a bundle's own
        # end -- None for a bare branch or a splice, which have no
        # "bundle direction" of their own. Drives the guard's direction
        # (bundle's own outward tangent, see _bundle_end_direction) and
        # its guard_bundle_id/guard_end tags, set in _commit_route.
        self._entry_bundle_end: _Union[tuple["_PJTBundle", _Point], None] = None
        self._exit_bundle_end: _Union[tuple["_PJTBundle", _Point], None] = None
        self._finished = False

        if isinstance(entry, EnterBundle):
            self._bundle = entry.bundle
            self._current_point = entry.point
            self._entry_bundle_end = (self._bundle, self._current_point)

            self._add(self._current_point.db_id[:-2],
                      bundle_id=self._bundle.db_id)

        elif isinstance(entry, EnterBranch):
            self._branch = entry.branch

            self._add(_branch_point_id(self._branch, view),
                      transition_id=self._branch.transition_id,
                      transition_branch_id=self._branch.db_id)
        else:
            raise TypeError('entry must be EnterBundle or EnterBranch')

        self._entry_diameter = _diameter_of_terminus(entry)
        self._advance()

    @_check_types.do
    def _add(self, point_id: bytes, **tags: int | bytes | None) -> None:
        """
        Append a point to the route and record its tags.

        :param point_id: The point row id.
        :type point_id: bytes

        :param tags: Route tags for the point (``bundle_id``, ``transition_id``,
                     ``transition_branch_id``); ``None`` values are skipped.
        :type tags: int | bytes | None
        """

        self._ordered.append(point_id)
        d = self._point_tags.setdefault(point_id, {})
        for key, value in tags.items():
            if value is not None:
                d[key] = value

    @_check_types.do
    def _advance(self) -> None:
        """
        Walk the current bundle, if any, to its far end.

        The walk then either finishes (a free end was reached) or adds the center of
        the transition there and pauses, waiting for :meth:`choose`.
        """

        if self._bundle is not None:
            bundle = self._bundle

            if self._view == '3d':
                start_point = bundle.start_position3d
                stop_point = bundle.stop_position3d

            else:
                start_point = bundle.start_position_pegboard
                stop_point = bundle.stop_position_pegboard

            waypoint_ids = self._ptables.pjt_bundle_paths_table.point_ids(bundle.db_id, self._view)
            if self._current_point is not start_point:
                waypoint_ids = list(reversed(waypoint_ids))

            for point_id in waypoint_ids:
                self._add(point_id, bundle_id=bundle.db_id)

            if self._current_point is start_point:
                far_point = stop_point
            else:
                far_point = start_point

            far_point_id = far_point.db_id[:-2]

            far_branch = _branch_at_point(self._ptables, far_point_id, self._view)
            if far_branch is None:
                self._add(far_point_id, bundle_id=bundle.db_id)
                self._exit_diameter = _diameter_of_terminus(bundle)
                self._exit_bundle_end = (bundle, far_point)
                self._finished = True
                self._bundle = None

                return

            self._add(far_point_id, bundle_id=bundle.db_id,
                      transition_id=far_branch.transition_id,
                      transition_branch_id=far_branch.db_id)

            self._branch = far_branch
            self._bundle = None

        transition = self._branch.transition
        self._add(_transition_centre_point_id(transition, self._view),
                  transition_id=transition.db_id)

    @property
    @_check_types.do
    def is_finished(self) -> bool:
        """
        Whether the walk has reached the end of the route.

        :returns: ``True`` when :meth:`commit` may be called.
        :rtype: bool
        """

        return self._finished

    @property
    @_check_types.do
    def pending_transition(self) -> _Union["_PJTTransition", None]:
        """
        The transition waiting for a :meth:`choose` call.

        :returns: The transition row, or ``None`` once finished.
        :rtype: :class:`~harness_designer.database.project_db.pjt_transition.PJTTransition` | None
        """

        return None if self._finished else self._branch.transition

    @property
    @_check_types.do
    def touched_bundles(self) -> list["_PJTBundle"]:
        """
        Every bundle the walk routes the wire through.

        Read from the ``bundle_id`` tags collected while walking (BUNDLE_DESIGN.md
        section 2.6), so entering directly onto a free end still returns that bundle.
        Callers use it after :meth:`commit` to refresh each bundle's wire-driven
        diameter.

        :returns: The bundle rows in walk order, without duplicates.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`]
        """

        bundles_table = self._ptables.pjt_bundles_table
        ids: list[bytes] = []
        seen = set()
        for tags in self._point_tags.values():
            bundle_id = tags.get('bundle_id')
            if bundle_id is not None and bundle_id not in seen:
                seen.add(bundle_id)
                ids.append(bundle_id)

        return [bundles_table[bundle_id] for bundle_id in ids]

    @_check_types.do
    def choose(self, hop: _Union[ContinueBranch, EndAtSplice]) -> None:
        """
        Resolve the hop at :attr:`pending_transition`.

        The walk may finish (a free exit branch, or an :class:`EndAtSplice`) or, when
        the chosen branch's bundle leads to another transition, pause again.

        :param hop: The choice made.
        :type hop: :class:`ContinueBranch` | :class:`EndAtSplice`

        :raises RuntimeError: The walk is already finished.

        :raises TypeError: *hop* is not a ``ContinueBranch`` or ``EndAtSplice``.

        :raises ValueError: The chosen branch does not belong to the pending
                            transition.
        """

        if self._finished:
            raise RuntimeError('walk is already finished')

        transition = self._branch.transition

        if isinstance(hop, EndAtSplice):
            self._add(hop.point_id)
            self._exit_diameter = _diameter_of_terminus(self._branch)
            self._finished = True
            self._branch = None
            return

        if not isinstance(hop, ContinueBranch):
            raise TypeError('each hop must be ContinueBranch or EndAtSplice')

        next_branch = hop.branch
        if next_branch.transition_id != transition.db_id:
            raise ValueError(
                'chosen branch does not belong to the transition just reached')

        next_bundle = next_branch.bundle

        if self._view == '3d':
            branch_point = next_branch.position3d
        else:
            branch_point = next_branch.position_pegboard

        # A branch's own point row carries the attached bundle's id too
        # (2.6: "a branch with a bundle plugged in always carries that
        # bundle's id") -- next_bundle must be resolved before this _add()
        # call, not after, or that tag is silently dropped.
        self._add(
            branch_point.db_id[:-2],
            bundle_id=(next_bundle.db_id if next_bundle is not None else None),
            transition_id=transition.db_id,
            transition_branch_id=next_branch.db_id)

        if next_bundle is None:
            self._exit_diameter = _diameter_of_terminus(next_branch)
            self._finished = True
            self._branch = None
            return

        # The branch's own point IS one of next_bundle's two end points
        # (the same shared row, by BUNDLE_DESIGN.md 2.6's point-sharing
        # design) -- no need to work out which one, just carry it over
        # directly as the walk's new current point.
        self._bundle, self._current_point = next_bundle, branch_point
        self._branch = None

        self._advance()

    @_check_types.do
    def commit(self) -> None:
        """
        Write the finished route into the wire's or cable's route table.

        Call exactly once, only when :attr:`is_finished`.

        :raises RuntimeError: The walk is not finished.
        """

        if not self._finished:
            raise RuntimeError('cannot commit an unfinished route walk')

        first_point = self._points_table[self._ordered[0]].point
        last_point = self._points_table[self._ordered[-1]].point

        _commit_route(
            self._ptables, self._wire, self._section_idx, self._view,
            entry_point=first_point, entry_diameter=self._entry_diameter,
            exit_point=last_point, exit_diameter=self._exit_diameter,
            skeleton_point_ids=self._ordered, point_tags=self._point_tags,
            entry_bundle_end=self._entry_bundle_end,
            exit_bundle_end=self._exit_bundle_end)


@_check_types.do
def unroute_from_bundle(ptables: "_ProjectTables", chain_db_obj, bundle_id: bytes, view: str) -> set:
    """
    Take the route through a bundle out of a wire's or a cable's path.

    The whole run the bundle is part of goes, with the guard at each end of it, since a
    route cannot leave one bundle of a run and stay in the next. The points that
    bundles and transitions own stay theirs; the guard points are deleted.

    :param ptables: The project database tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param chain_db_obj: The wire or cable row.
    :type chain_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` |
                        :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :param bundle_id: The bundle to leave.
    :type bundle_id: bytes

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :returns: The ids of the bundles the path no longer runs through.
    :rtype: set
    """

    check_view(view)

    paths_table = chain_db_obj.route_table
    rows = paths_table.for_wire(chain_db_obj.db_id, view)

    tagged = [
        row.bundle_id is not None or row.transition_id is not None
        or row.transition_branch_id is not None for row in rows]

    drop: set = set()
    left: set = set()
    index = 0

    while index < len(rows):
        if not tagged[index]:
            index += 1
            continue

        start = index
        while index < len(rows) and tagged[index]:
            index += 1

        bundle_ids = {rows[i].bundle_id for i in range(start, index) if rows[i].bundle_id is not None}
        if bundle_id not in bundle_ids:
            continue

        left |= bundle_ids
        drop.update(range(max(start - 1, 0), min(index + 1, len(rows))))

    if not drop:
        return left

    kept = [
        (row.point_id, (row.bundle_id, row.concentric_id, row.transition_id, row.transition_branch_id))
        for i, row in enumerate(rows) if i not in drop]
    dropped_ids = {rows[i].point_id for i in drop}

    paths_table.set_route(chain_db_obj.db_id, view, [point_id for point_id, _tags in kept])

    for row, (_point_id, tags) in zip(paths_table.for_wire(chain_db_obj.db_id, view), kept):
        row.bundle_id, row.concentric_id, row.transition_id, row.transition_branch_id = tags

    points_table = _points_table(ptables, view)

    # a point a bundle or transition still uses is not deleted
    for point_id in dropped_ids:
        points_table[point_id].delete()

    return left


@_check_types.do
def route_wire(
    ptables: "_ProjectTables",
    wire: "_wire_obj.Wire",
    grabbed_position: np.ndarray,
    entry: _Union[EnterBundle, EnterBranch],
    hops: list,
    view: str = '3d',
) -> None:

    """
    Route a wire into the skeleton in one call.

    Starting at *entry*, one hop is consumed per transition the walk reaches until
    it reaches a free end or an :class:`EndAtSplice`, and the result is committed to
    ``pjt_wire_paths`` for the view. This is for callers that already have the whole
    hop sequence; the drag UI uses :class:`RouteWalk` directly.

    Routing the same wire along the same skeleton for both views takes two calls,
    one per view, since each view has its own ``pjt_wire_paths`` rows and grabbed
    section. *entry* and *hops* are view-agnostic and can be reused; only
    *grabbed_position* has to be in the world coordinates of the call's view.

    There is no dangling wire or loop validation beyond what the construction
    enforces: a route can only walk real skeleton edges.

    :param ptables: The project database tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param wire: The wire being routed.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param grabbed_position: World position used to find, with
                             ``handlers.wire_topology.segment_index``, the section
                             (P(i), P(i+1)) of the wire in this view the drag
                             started from (BUNDLE_DESIGN.md 2.7, "where the route
                             starts").
    :type grabbed_position: :class:`~numpy.ndarray`

    :param entry: Where the route enters the skeleton.
    :type entry: :class:`EnterBundle` | :class:`EnterBranch`

    :param hops: :class:`ContinueBranch`/:class:`EndAtSplice` objects, one per
                 transition reached, in order.
    :type hops: list

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :raises ValueError: *view* is not valid, *hops* runs out before a free end is
                        reached, or a chosen branch is not on the transition the
                        walk is at.
    """

    walk = RouteWalk(ptables, wire, grabbed_position, entry, view)

    for hop in hops:
        if walk.is_finished:
            break
        walk.choose(hop)

    if not walk.is_finished:
        transition = walk.pending_transition
        raise ValueError(f'route reached transition {transition.db_id!r} '
                         f'with no hop supplied for it')

    walk.commit()


@_check_types.do
def _commit_route(
    ptables: "_ProjectTables",
    wire: "_wire_obj.Wire",
    section_idx: int, view: str,
    entry_point: _Point,
    entry_diameter: float,
    exit_point: _Point,
    exit_diameter: float,
    skeleton_point_ids: list[bytes],
    point_tags: dict,
    entry_bundle_end: _Union[tuple["_PJTBundle", _Point], None],
    exit_bundle_end: _Union[tuple["_PJTBundle", _Point], None],
) -> None:

    """
    Splice the guards and skeleton points into a wire's route.

    [entry guard, skeleton points, exit guard] go into the wire's interior waypoint
    list of the view at *section_idx*. The tags of every other interior point are
    preserved (``set_route`` replaces all rows and drops tags) and *point_tags* are
    applied to the new points. Each guard gets a real ``WireLayout`` marker, so it
    renders and behaves like any other waypoint.

    :param ptables: The project database tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param wire: The routed wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param section_idx: Index against ``[start] + interior + [stop]`` of the section
                        being replaced (see
                        ``handlers.wire_topology.segment_index``).
    :type section_idx: int

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :param entry_point: First point of the skeleton route.
    :type entry_point: :class:`~harness_designer.geometry.point.Point`

    :param entry_diameter: Diameter driving the entry guard's distance.
    :type entry_diameter: float

    :param exit_point: Last point of the skeleton route.
    :type exit_point: :class:`~harness_designer.geometry.point.Point`

    :param exit_diameter: Diameter driving the exit guard's distance.
    :type exit_diameter: float

    :param skeleton_point_ids: Point ids of the walked skeleton, in order.
    :type skeleton_point_ids: list[bytes]

    :param point_tags: Route tags of those points, keyed by point id.
    :type point_tags: dict

    :param entry_bundle_end: ``(bundle, end_point)`` when the entry is a bundle end,
                             so the guard stub points along the bundle's end
                             tangent; ``None`` for a bare branch or a splice.
    :type entry_bundle_end: tuple[:class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`,
                            :class:`~harness_designer.geometry.point.Point`] | None

    :param exit_bundle_end: The same for the exit.
    :type exit_bundle_end: tuple[:class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`,
                           :class:`~harness_designer.geometry.point.Point`] | None
    """

    wire_db = wire.db_obj
    paths_table = wire_db.route_table
    points_table = _points_table(ptables, view)

    existing_rows = paths_table.for_wire(wire_db.db_id, view)
    existing_interior_ids = [row.point_id for row in existing_rows]
    old_tags = {
        row.point_id: {
            'bundle_id': row.bundle_id,
            'concentric_id': row.concentric_id,
            'transition_id': row.transition_id,
            'transition_branch_id': row.transition_branch_id,
        }
        for row in existing_rows
    }

    # P(i)/P(i+1) -- the wire's own two points bracketing the grabbed
    # section (section_idx indexes into [start] + interior + [stop], see
    # wire_topology.segment_index) -- needed only to find each side's
    # own sibling (Terminal/Splice), for the guard group-center rule.
    # Neither is otherwise touched: both stay exactly where they are,
    # per 2.7's "the wire's own points up to P(i) stay"/"P(i+1) onward
    # resume from there" rule -- only what sits BETWEEN them changes.
    is_p_i_start = section_idx == 0
    is_p_i1_stop = section_idx == len(existing_interior_ids)

    p_i_sibling = wire.start_sibling if is_p_i_start else None
    p_i1_sibling = wire.stop_sibling if is_p_i1_stop else None

    if is_p_i_start:
        p_i_point = _wire_end_point(wire_db, True, view)
    else:
        p_i_point = points_table[existing_interior_ids[section_idx - 1]].point

    if is_p_i1_stop:
        p_i1_point = _wire_end_point(wire_db, False, view)
    else:
        p_i1_point = points_table[existing_interior_ids[section_idx]].point

    entry_group_center = _group_center_for_wire_point(
        p_i_sibling, p_i_point, view)

    exit_group_center = _group_center_for_wire_point(
        p_i1_sibling, p_i1_point, view)

    entry_direction = (
        _bundle_end_direction(entry_bundle_end[0], entry_bundle_end[1], view)
        if entry_bundle_end is not None else None)

    exit_direction = (
        _bundle_end_direction(exit_bundle_end[0], exit_bundle_end[1], view)
        if exit_bundle_end is not None else None)

    entry_guard_point = compute_guard_position(
        entry_point, entry_group_center, entry_diameter, entry_direction)

    exit_guard_point = compute_guard_position(
        exit_point, exit_group_center, exit_diameter, exit_direction)

    entry_guard_row = points_table.insert(
        entry_guard_point.x, entry_guard_point.y, entry_guard_point.z)

    exit_guard_row = points_table.insert(
        exit_guard_point.x, exit_guard_point.y, exit_guard_point.z)

    # Route the wire through the guards BEFORE either gets its own
    # WireLayout marker (below) -- the view object's own diameter/color
    # (objects_3d/objects_pegboard WireLayout.__init__) are read ONCE at
    # construction from PJTWireLayout.attached_wires, which resolves via
    # pjt_wire_paths_table.wire_ids_for_point. Creating the marker first
    # and routing second left that lookup with nothing to find yet, so
    # every guard fell back to WireLayout.__init__'s own hardcoded
    # default (3.0mm plain gray plastic) instead of the wire's actual
    # part diameter/color, permanently -- nothing re-reads it later.
    detour = ([entry_guard_row.db_id] +
              list(skeleton_point_ids) +
              [exit_guard_row.db_id])

    new_interior_ids = (existing_interior_ids[:section_idx] +
                        detour + existing_interior_ids[section_idx:])

    paths_table.set_route(wire_db.db_id, view, new_interior_ids)

    # Each guard gets a real WireLayout marker, like any other waypoint
    # (BUNDLE_DESIGN.md 2.7) -- so it renders and is reachable the same
    # way; whether it's a GUARD specifically (locked against a direct
    # drag, only moved by its bundle end) is derived on demand from the
    # route itself (see guard_points_at/is_guard_point), not stored here.
    # A cable has no layouts at its waypoints: its guards are bare points
    if isinstance(wire_db, _pjt_cable.PJTCable):
        guard_rows = ()
    else:
        guard_rows = (entry_guard_row, exit_guard_row)

    layouts_table = ptables.pjt_wire_layouts_table
    mainframe = wire.mainframe
    for guard_row in guard_rows:

        if view == '3d':
            point_kwargs = {'point3d_id': guard_row.db_id}
        else:
            point_kwargs = {'point_pegboard_id': guard_row.db_id}

        layout_db = layouts_table.insert(**point_kwargs)
        layout_obj = _wire_layout_obj.WireLayout(mainframe, layout_db)
        mainframe.project.add_wire_layout(layout_obj)

    new_rows = paths_table.for_wire(wire_db.db_id, view)
    new_tags_by_point = point_tags
    for row in new_rows:
        tags = new_tags_by_point.get(row.point_id) or old_tags.get(row.point_id)
        if not tags:
            continue

        row.bundle_id = tags.get('bundle_id')
        row.concentric_id = tags.get('concentric_id')
        row.transition_id = tags.get('transition_id')
        row.transition_branch_id = tags.get('transition_branch_id')
