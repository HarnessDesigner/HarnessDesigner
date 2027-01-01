# © 2025-2026 Kevin G. Schlosser

"""Wire-into-skeleton drag-and-drop UI mechanics -- BUNDLE_PLACEMENT.md
section 12. Read that section in full before touching this module. Sits
between the GL mouse-event dispatch (``drag_handlers.editor_3d/
editor_pegboard.wire_route``, ``objects.objects_3d/objects_pegboard.
wire``) and the pure routing engine (``handlers.wire_routing_handler``).

**What lives here:**

- :func:`compute_eligible_targets` -- the drag-start eligibility scan
  (every bundle free end / transition free branch the dragged wire's own
  diameter fits into, per ``handlers.bundle_diameter.wire_fits_bundle``/
  ``wire_fits_branch``).
- The two-tier highlight (:func:`highlight_eligible`/
  :func:`clear_eligible_highlights`/:func:`set_hover_highlight`) -- every
  eligible target is recolored the moment the set is computed, and
  whichever one is currently under the cursor is further brightened
  (user, 2026-10-03: "Branch/bundles that are able to fit the wire
  should be identified by changing it's color when the drag operation
  starts," then, clarifying: "once the mouse hovers over that branch/
  bundle we can have it change color to indicate that a drop can
  occur there").
- :class:`WireRouteMixin` -- mixed into each view's own concrete
  ``WireRoute`` drag-handler subclass (alongside that view's ordinary
  ``Wire`` drag handler) to add eligibility-scan-on-arm and hover-
  tracking-on-move on top of the UNCHANGED ordinary bend-drag behavior
  (user: "when the wire section is dragged the wire should move as
  usual"). Same shared-mixin/thin-per-view-glue shape as
  ``handlers.wire_drag_base.WireDragMixin`` itself.
- :class:`RouteSession` -- the click-driven continuation once the
  initial drag lands mid-skeleton at a transition (user: "the user
  would then need to click on the branch the wire should exit the
  transition out of... This process will continue until the wire exits
  either from a transition branch that doesn't have a bundle or from a
  bundle end not attached to a transition."). Installed as a Wire view
  object's own ``_active_handler``, dispatched via the same
  ``__call__(last_pos, current_pos, had_motion, interaction_type,
  clicked_object)`` contract ``add_handlers.base.AddHandlerBase``/
  ``add_handlers.editor_3d.wire.Wire`` already use for a multi-step
  session -- see ``objects.objects_3d/objects_pegboard.wire.Wire.
  handle_interaction``'s own isinstance dispatch, which this module's
  caller must add a branch for (mirroring the existing one for
  ``add_handlers.editor_3d.wire.Wire`` exactly).
- :func:`begin_route` -- the one entry point ``handle_interaction``'s
  LEFT_UP branch calls once a :class:`WireRouteMixin` drag is dropped on
  a valid target: constructs the ``wire_routing_handler.RouteWalk``,
  commits immediately if it already finished (a free end with no
  transition in the way), or returns a :class:`RouteSession` to install
  as the new ``_active_handler`` otherwise.

**Splices are out of scope here** (user, 2026-10-03: "we will get to how
to handle splices a little bit later") -- a transition reached with no
free, fitting branch to continue down simply has nothing to click; the
session stays armed showing no eligible branches until the user gives up
(right-click to cancel) or a differently-sized wire is tried. Not
designed around yet, not expected to be the common case.

Not run against the live app (no GL context outside the real app -- same
ceiling as everything else in this area); verified so far only at the
level ``wire_routing_handler.py``'s own ``RouteWalk``/``route_wire`` are
(pure-logic scripts against fake DB objects) -- the object_picker/camera/
material calls in this module specifically have not been exercised.
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np

from PySide6 import QtCore, QtWidgets
from ..geometry import point as _point

from . import bundle_diameter as _bundle_diameter
from . import concentric_edit_handler as _concentric_edit_handler
from . import rope_pull_handler as _rope_pull_handler
from . import transition_handler as _transition_handler
from . import wire_routing_handler as _wire_routing_handler
from ..gl import object_picker as _object_picker
from ..gl.canvas_base import interaction as _interaction
from .. import check_types as _check_types
from .. import logger as _logger
from ..database.project_db import pjt_cable as _pjt_cable
from ..objects import bundle as _bundle_obj
from ..objects.objects_pegboard import base_pegboard as _base_pegboard


if TYPE_CHECKING:
    from .. import objects as _objects
    from ..objects.objectsvar import base_var as _base_var
    from ..gl import materials as _materials
    from ..objects.objects_3d import transition as _transition_3d
    from ..objects.objects_pegboard import transition as _transition_pegboard
    from ..objects.objects_3d import bundle as _bundle_3d
    from ..objects.objects_pegboard import bundle as _bundle_pegboard
    from ..objects import project as _project
    from ..objects import transition as _transition_obj
    from ..objects import wire as _wire_obj
    from ..gl.canvas_base import canvas_base as _canvas_base


# Reuse the existing fit/hover materials from transition_handler.py
# rather than declaring near-duplicate ones -- same green-means-eligible,
# blue-means-hovered-now visual language already used for bundle/
# transition placement (BUNDLE_PLACEMENT.md section 12's own open item
# on this, resolved this way: no dedicated new colors).
_ELIGIBLE = _transition_handler.BRANCH_FIT
_HOVERED = _transition_handler.HOVER_HIGHLIGHT

# A "hit" is one of:
#   ('bundle', bundle_facade, end_position)   end_position is the actual Point
#   ('branch', transition_facade, branch)  branch is the view-level Branch
# or None.


@_check_types.do
def _view_transition(t_obj: "_transition_obj.Transition", view: str) -> _Union["_transition_3d.Transition", "_transition_pegboard.Transition"]:
    """
    Return a transition's view object for a view.

    :param t_obj: The transition.
    :type t_obj: :class:`~harness_designer.objects.transition.Transition`

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :returns: ``t_obj.obj3d`` for ``'3d'``, otherwise ``t_obj.objpegboard``.
    :rtype: :class:`~harness_designer.objects.objects_3d.transition.Transition` |
            :class:`~harness_designer.objects.objects_pegboard.transition.Transition`
    """

    return t_obj.obj3d if view == '3d' else t_obj.objpegboard


@_check_types.do
def _view_bundle(bndl: "_bundle_obj.Bundle", view: str) -> _Union["_bundle_3d.Bundle", "_bundle_pegboard.Bundle"]:
    """
    Return a bundle's view object for a view.

    :param bndl: The bundle.
    :type bndl: :class:`~harness_designer.objects.bundle.Bundle`

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :returns: ``bndl.obj3d`` for ``'3d'``, otherwise ``bndl.objpegboard``.
    :rtype: :class:`~harness_designer.objects.objects_3d.bundle.Bundle` |
            :class:`~harness_designer.objects.objects_pegboard.bundle.Bundle`
    """

    return bndl.obj3d if view == '3d' else bndl.objpegboard



@_check_types.do
def _closest_bundle_end(
    start_pos: "_point.Point", stop_pos: "_point.Point", waypoint: "_point.Point",
) -> "_point.Point":
    """
    Return whichever bundle end is nearer a waypoint.

    Plain straight-line distance, nothing else (user, 2026-10-12: "feed in the end
    points of the bundle and one of the 2 waypoints that make up the section...
    whichever is the shorter straight line distance, return that bundle end").
    The winning ``Point`` itself is returned, not a ``'start'``/``'stop'`` label.
    It is view-agnostic by construction: the caller already resolved both positions
    in whichever view it cares about and *waypoint* is already world coordinates,
    so nothing here reads a view, a bundle or an eligibility list.

    :param start_pos: The bundle's start point.
    :type start_pos: :class:`~harness_designer.geometry.point.Point`

    :param stop_pos: The bundle's stop point.
    :type stop_pos: :class:`~harness_designer.geometry.point.Point`

    :param waypoint: The point to measure from.
    :type waypoint: :class:`~harness_designer.geometry.point.Point`

    :returns: *start_pos* or *stop_pos* (the start on a tie).
    :rtype: :class:`~harness_designer.geometry.point.Point`
    """

    start_dist_sq = float(np.sum((waypoint.as_numpy - start_pos.as_numpy) ** 2))
    stop_dist_sq = float(np.sum((waypoint.as_numpy - stop_pos.as_numpy) ** 2))
    return start_pos if start_dist_sq <= stop_dist_sq else stop_pos


@_check_types.do
def _refresh_committed_wire(wire_obj: "_wire_obj.Wire", view: str) -> None:
    """
    Resync a wire's view object with a route that was just committed.

    Without this the wire's cached waypoint list (and the hidden-segment cache
    ``_segment_transforms`` reads, see
    ``handlers.wire_topology.hidden_waypoint_ids``) would keep showing the geometry
    from before the route until something else happened to call
    ``refresh_waypoints``.

    :param wire_obj: The routed wire.
    :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str
    """

    view_obj = wire_obj.obj3d if view == '3d' else wire_obj.objpegboard
    view_obj.refresh_waypoints()

    # the leads of a split cable end lie on the trunk's split plane, which the route may have turned
    if isinstance(wire_obj.db_obj, _pjt_cable.PJTCable):
        if view == '3d':
            wire_obj.sync_split_ends()
        else:
            wire_obj.sync_board_split_ends()


@_check_types.do
def _join_bundles(wire_obj: "_wire_obj.Wire", walk: "_wire_routing_handler.RouteWalk") -> None:
    """
    Record a routed cable as being in every bundle it now runs through.

    A wire is in a bundle by its route alone; a cable also has a row per bundle
    (``pjt_bundle_cables``), which holds its place in the bundle's layout.

    :param wire_obj: The routed wire or cable.
    :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

    :param walk: The committed walk.
    :type walk: :class:`~harness_designer.handlers.wire_routing_handler.RouteWalk`
    """

    if not isinstance(wire_obj.db_obj, _pjt_cable.PJTCable):
        return

    ptables = wire_obj.mainframe.project.ptables
    for bundle_db in walk.touched_bundles:
        _concentric_edit_handler.add_cable(ptables, bundle_db, wire_obj.db_obj)


@_check_types.do
def _refresh_routed_bundle_diameters(walk: "_wire_routing_handler.RouteWalk") -> None:
    """
    Update every bundle a walk just routed the wire through.

    Each bundle's wire-driven diameter is recomputed and applied. Without this a
    free bundle with no wires yet would stay at its catalog minimum diameter even
    once wires are routed through it, since nothing else triggers
    ``handlers.bundle_diameter.refresh_diameter`` for a plain drag and drop commit
    (it was previously only called from ``objects.bundle.Bundle.set_sibling``, that
    is on transition attach). The bundle's peg board wire table is told that its
    wires changed too, as it bakes its wire ids in at construction.

    :param walk: The committed walk.
    :type walk: :class:`~harness_designer.handlers.wire_routing_handler.RouteWalk`
    """

    for bundle_db in walk.touched_bundles:
        _bundle_diameter.refresh_diameter(bundle_db.get_object())
        # The bundle's peg-board wire table bakes its wire ids in at
        # construction; without this it never lists the newly routed wire.
        _base_pegboard.notify_table_wires_changed(bundle_db)


_OTHER_VIEW = {'3d': 'pegboard', 'pegboard': '3d'}


@_check_types.do
def _companion_entry(
    entry: _Union["_wire_routing_handler.EnterBundle", "_wire_routing_handler.EnterBranch"],
    companion_view: str,
) -> _Union["_wire_routing_handler.EnterBundle", "_wire_routing_handler.EnterBranch"]:
    """
    Make the entry terminus of a route for the other view.

    It names the SAME physical bundle free end or transition branch as *entry*.

    ``EnterBranch`` needs no translation: ``branch`` is the same row in both views
    and ``RouteWalk`` resolves its point from the view itself. ``EnterBundle.point``
    is NOT view-translated by ``RouteWalk``: its ``__init__`` takes it as
    ``self._current_point`` verbatim. Reusing the original view's ``EnterBundle``
    therefore fed the companion ``RouteWalk`` a point from the WRONG view's table
    (confirmed live, 2026-10-28: ``commit()`` raised ``IndexError`` when it looked
    that point up in the companion view's point table), so a new ``EnterBundle``
    wraps the same bundle with the companion view's own end point. ``Point``'s
    singleton-by-``db_id`` contract is what makes the ``is`` check that tells the
    ends apart reliable whichever view *entry* was built from.

    :param entry: The terminus of the original route.
    :type entry: :class:`~harness_designer.handlers.wire_routing_handler.EnterBundle` |
                 :class:`~harness_designer.handlers.wire_routing_handler.EnterBranch`

    :param companion_view: The other view, ``'3d'`` or ``'pegboard'``.
    :type companion_view: str

    :returns: *entry* itself for a branch, otherwise a new ``EnterBundle``.
    :rtype: :class:`~harness_designer.handlers.wire_routing_handler.EnterBundle` |
            :class:`~harness_designer.handlers.wire_routing_handler.EnterBranch`
    """

    if isinstance(entry, _wire_routing_handler.EnterBranch):
        return entry

    bundle = entry.bundle
    is_start = (
        entry.point is bundle.start_position3d
        or entry.point is bundle.start_position_pegboard)

    if companion_view == '3d':
        point = bundle.start_position3d if is_start else bundle.stop_position3d
    else:
        point = bundle.start_position_pegboard if is_start else bundle.stop_position_pegboard

    return _wire_routing_handler.EnterBundle(bundle, point)


@_check_types.do
def _entry_position(
    entry: _Union["_wire_routing_handler.EnterBundle", "_wire_routing_handler.EnterBranch"],
    view: str,
) -> np.ndarray:
    """
    Position of an entry terminus in a view.

    *entry* must already be valid for *view* (see :func:`_companion_entry`), so
    this is a real position to give ``RouteWalk`` as its *grabbed_position* for a
    view that had no drag of its own (see :func:`_route_companion_view`), not a
    guess.

    :param entry: The terminus.
    :type entry: :class:`~harness_designer.handlers.wire_routing_handler.EnterBundle` |
                 :class:`~harness_designer.handlers.wire_routing_handler.EnterBranch`

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :returns: The ``(x, y, z)`` position.
    :rtype: :class:`~numpy.ndarray`
    """

    if isinstance(entry, _wire_routing_handler.EnterBundle):
        return entry.point.as_numpy

    branch = entry.branch
    point = branch.position3d if view == '3d' else branch.position_pegboard
    return point.as_numpy


@_check_types.do
def _route_companion_view(
    wire_obj: "_wire_obj.Wire",
    entry: _Union["_wire_routing_handler.EnterBundle", "_wire_routing_handler.EnterBranch"],
    hops: list, view: str,
) -> None:
    """
    Mirror a route just committed in one view into the wire's other view.

    Dropping a wire onto a bundle in either the 3D or the peg board view must route
    it through that same bundle in BOTH views (user, 2026-10-28). *entry* is the
    terminus the original drag resolved (it wraps a database row shared by both
    views). *hops* is every ``ContinueBranch`` the user clicked through, replayed
    here unchanged, since whether a transition's branch already has a bundle is a
    project-wide topology fact, not a per-view one (see
    :func:`compute_eligible_targets`). Only the view other than *view* is handled.

    An ``EndAtSplice`` hop is refused rather than guessed at: splices are not wired
    into this feature (module docstring), so one can't appear in *hops* today, and
    this only guards against silently mis-routing if that changes.

    The route finishes with a length reconciliation so that the peg board conforms
    to the 3D view whichever view the user dragged in (user, 2026-10-28; the same
    rule BUNDLE_PLACEMENT.md section 6 uses for every other peg board/3D
    interaction): the bundles first, when any were touched, otherwise the wire.

    Errors are caught and logged, never raised: the primary view's route has
    already been committed, so a failure here must only leave the other view
    unrouted.

    :param wire_obj: The routed wire.
    :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

    :param entry: The terminus of the original route.
    :type entry: :class:`~harness_designer.handlers.wire_routing_handler.EnterBundle` |
                 :class:`~harness_designer.handlers.wire_routing_handler.EnterBranch`

    :param hops: The hops chosen after the entry, in order.
    :type hops: list

    :param view: The view that was already routed.
    :type view: str
    """

    # Logged at ERROR level throughout, deliberately -- a companion-view
    # routing failure must never be invisible the way a plain `warning()`
    # can be (gated behind Config.log_warning, off in some configs/builds;
    # confirmed 2026-10-28: a live test produced neither a DB write nor a
    # single log line, `warning()` included, leaving no evidence at all
    # of where this function actually stopped). This whole function is
    # also wrapped so it can never raise out into the caller -- the
    # PRIMARY view's route already committed successfully by the time
    # this runs; a companion-view failure must degrade to "only one view
    # got routed," never take down the drag that already succeeded.
    try:
        for hop in hops:
            if isinstance(hop, _wire_routing_handler.EndAtSplice):
                _logger.error(
                    'wire_routing_drag: companion-view routing skipped -- '
                    'EndAtSplice is not supported across views yet')
                return

        ptables = wire_obj.mainframe.project.ptables
        companion_view = _OTHER_VIEW[view]
        companion_entry = _companion_entry(entry, companion_view)
        grabbed_position = _entry_position(companion_entry, companion_view)

        _logger.error(
            f'wire_routing_drag: routing companion view {companion_view!r} '
            f'(primary was {view!r}), grabbed_position={grabbed_position!r}')

        companion_walk = _wire_routing_handler.RouteWalk(
            ptables, wire_obj, grabbed_position, companion_entry, companion_view)

        for hop in hops:
            if companion_walk.is_finished:
                break
            companion_walk.choose(hop)

        if not companion_walk.is_finished:
            _logger.error(
                'wire_routing_drag: companion-view route did not finish -- '
                'skeleton topology disagreed between views, leaving the '
                'companion view unrouted')
            return

        companion_walk.commit()
        _join_bundles(wire_obj, companion_walk)
        _refresh_committed_wire(wire_obj, companion_view)
        _refresh_routed_bundle_diameters(companion_walk)

        wire_db = wire_obj.db_obj
        paths_table = wire_db.route_table

        def _route_summary() -> str:
            """
            Short text of the companion view's committed route, for the log.

            :returns: The ``repr`` of a list of ``(short point id, bundle id)`` pairs.
            :rtype: str
            """

            rows = paths_table.for_wire(wire_db.db_id, companion_view)
            return repr([(r.point_id.hex()[:8], r.bundle_id) for r in rows])

        # Bundle first, always (user's own rule, 2026-10-28): a bundle's
        # own waypoints can only ever be added/removed by its OWN solve,
        # never a wire's -- rope_pull_handler._reconcile_wire_through_
        # bundle protects every point this wire shares with a bundle/
        # transition, so calling realize_length_change on the WIRE here
        # directly (the original approach) left the bundle's own shape
        # whatever it already was, possibly stale/infeasible against
        # this wire's new route. touched_bundles can be empty (a bare
        # transition pass-through, no bundle plugged into either
        # branch) -- then there is nothing to settle first, and the
        # wire's own protected-run logic (transition tags, no bundle_id
        # needed) still applies on its own.
        touched_bundles = companion_walk.touched_bundles
        _logger.error(
            f'wire_routing_drag: companion-view commit done -- '
            f'{companion_view} route: {_route_summary()}; '
            f'touched_bundles={[b.db_id.hex()[:8] for b in touched_bundles]!r}')

        if touched_bundles:
            for bundle_db in touched_bundles:
                _rope_pull_handler.realize_bundle_and_wires(
                    wire_obj.mainframe, bundle_db, in_progress=False)
        else:
            _rope_pull_handler.realize_length_change(
                wire_obj.mainframe, wire_db, in_progress=False)

        _logger.error(
            f'wire_routing_drag: length reconciliation done -- '
            f'{companion_view} route: {_route_summary()}')
    except Exception as err:  # NOQA
        _logger.traceback(err, 'wire_routing_drag: companion-view routing failed')


@_check_types.do
def compute_eligible_targets(
    project: "_project.Project", wire_od: float, view: str,
) -> tuple[list, list]:
    """
    Find every free bundle end and transition branch a wire fits into.

    This is the drag-start eligibility scan of BUNDLE_PLACEMENT.md section 12.

    Whether something is free or occupied (``is_bundle_end_free``,
    ``branch.bundle``) is a project-wide topology fact, checked the same way in
    either view (see ``WireDragMixin.wire_end_anchors``). Only which objects are
    shown in a view (``is_in_3dview``/``is_in_pegboardview``) and which of a
    transition's two facades supplies ``.branches`` depend on *view*.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wire_od: Outside diameter of the dragged wire in mm.
    :type wire_od: float

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :returns: ``(eligible_ends, eligible_branches)``: a list of
              ``(bundle, end_position)`` and a list of ``(transition, branch)``
              tuples.
    :rtype: tuple[list, list]
    """

    _wire_routing_handler.check_view(view)

    eligible_ends = []
    for bndl in project.bundles:
        is_in_view = bndl.is_in_3dview if view == '3d' else bndl.is_in_pegboardview
        if not is_in_view:
            continue

        view_obj = _view_bundle(bndl, view)
        for end, point in (('start', view_obj.start_position), ('stop', view_obj.stop_position)):
            if not _transition_handler.is_bundle_end_free(project.ptables, bndl, end):
                continue
            if _bundle_diameter.wire_fits_bundle(wire_od, bndl.db_obj):
                eligible_ends.append((bndl, point))

    eligible_branches = []
    for t_obj in project.transitions:
        is_in_view = t_obj.is_in_3dview if view == '3d' else t_obj.is_in_pegboardview
        if not is_in_view:
            continue

        for branch in _view_transition(t_obj, view).branches:
            if branch.db_obj is None or branch.db_obj.bundle is not None:
                continue  # unplaced preview branch, or already occupied
            if _bundle_diameter.wire_fits_branch(wire_od, branch.db_obj):
                eligible_branches.append((t_obj, branch))

    return eligible_ends, eligible_branches


@_check_types.do
def highlight_eligible(eligible_ends: list, eligible_branches: list, view: str) -> None:
    """
    Color every eligible target.

    Called the moment a set is computed: at drag start, or when a transition is
    newly reached in a :class:`RouteSession`.

    :param eligible_ends: ``(bundle, end_position)`` tuples.
    :type eligible_ends: list

    :param eligible_branches: ``(transition, branch)`` tuples.
    :type eligible_branches: list

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str
    """

    for bndl, _end in eligible_ends:
        bndl.identify(_ELIGIBLE)
    for t_obj, branch in eligible_branches:
        _view_transition(t_obj, view).highlight_branch(branch, _ELIGIBLE)


@_check_types.do
def clear_eligible_highlights(eligible_ends: list, eligible_branches: list, view: str) -> None:
    """
    Remove the highlights :func:`highlight_eligible` applied.

    Called on teardown, when a drag or session is cancelled or finished.

    :param eligible_ends: ``(bundle, end_position)`` tuples.
    :type eligible_ends: list

    :param eligible_branches: ``(transition, branch)`` tuples.
    :type eligible_branches: list

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str
    """

    for bndl, _end in eligible_ends:
        bndl.identify(None)
    for t_obj, branch in eligible_branches:
        _view_transition(t_obj, view).clear_branch_highlight(branch)


@_check_types.do
def find_drop_hit(
    canvas: "_canvas_base.CanvasBase", mouse_pos: "_point.Point",
    eligible_ends: list, eligible_branches: list, view: str, moving: list["_point.Point"],
) -> _Union[tuple, None]:
    """
    Find the eligible target under the mouse.

    Bundles are tested before branches. The eligible bundles are ray tested
    directly rather than through the object picker, because the dragged wire rides
    under the pointer and would be the nearest pick, hiding the bundle. Branches
    are not separately pickable either and get a ray-sphere test per transition.

    :param canvas: The canvas being dragged in.
    :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`

    :param mouse_pos: Mouse position on screen.
    :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

    :param eligible_ends: ``(bundle, end_position)`` tuples.
    :type eligible_ends: list

    :param eligible_branches: ``(transition, branch)`` tuples.
    :type eligible_branches: list

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :param moving: The dragged section's two points, used to pick the END when a
                   hit bundle has more than one eligible end (see
                   :func:`_closest_bundle_end`).
    :type moving: list[:class:`~harness_designer.geometry.point.Point`]

    :returns: ``('bundle', bundle, end_position)``,
              ``('branch', transition, branch)`` or ``None``.
    :rtype: tuple | None
    """

    camera = canvas.camera

    origin, direc = _object_picker.build_ray(mouse_pos, camera)

    # The eligible bundles are tested directly, not through find_object: the dragged wire
    # itself rides under the pointer now and would be the nearest pick, hiding the bundle.
    if origin is not None:
        tested: list = []
        for bndl, _point_ in eligible_ends:
            if any(bndl is done for done in tested):
                continue

            tested.append(bndl)
            if not _view_bundle(bndl, view).hit_test_step3(origin, direc):
                continue

            candidates = [point for b, point in eligible_ends if b is bndl]
            if len(candidates) == 1:
                return 'bundle', bndl, candidates[0]

            view_obj = _view_bundle(bndl, view)
            end_position = _closest_bundle_end(view_obj.start_position, view_obj.stop_position, moving[0])
            return 'bundle', bndl, end_position

    if origin is not None:
        for t_obj, branch in eligible_branches:
            candidate = _view_transition(t_obj, view).hit_test_branch_ray(origin, direc)
            if candidate is branch:
                return 'branch', t_obj, branch

    return None


@_check_types.do
def _closest_point_on_path(path: list, origin: "np.ndarray", direc: "np.ndarray") -> "np.ndarray | None":
    """
    Find the point on a polyline nearest a ray.

    :param path: The polyline's points as xyz arrays.
    :type path: list

    :param origin: Ray origin.
    :type origin: :class:`~numpy.ndarray`

    :param direc: Ray direction, treated as a unit vector.
    :type direc: :class:`~numpy.ndarray`

    :returns: The point on the path, or ``None`` when no segment has any length.
    :rtype: :class:`~numpy.ndarray` | None
    """

    origin = np.asarray(origin, dtype=np.float64)
    direc = np.asarray(direc, dtype=np.float64)
    best = None
    best_dist = None

    for p0, p1 in zip(path, path[1:]):
        p0 = np.asarray(p0, dtype=np.float64)
        v = np.asarray(p1, dtype=np.float64) - p0
        c = float(np.dot(v, v))
        if c < 1e-12:
            continue

        w0 = origin - p0
        b = float(np.dot(direc, v))
        d = float(np.dot(direc, w0))
        e = float(np.dot(v, w0))
        denom = c - b * b
        t = (e / c) if denom < 1e-12 else (e - b * d) / denom
        t = max(0.0, min(1.0, t))

        candidate = p0 + v * t
        along = max(0.0, float(np.dot(direc, candidate - origin)))
        dist = float(np.linalg.norm(origin + direc * along - candidate))
        if best_dist is None or dist < best_dist:
            best, best_dist = candidate, dist

    return best


@_check_types.do
def same_hit(a: _Union[tuple, None], b: _Union[tuple, None]) -> bool:
    """
    Test whether two hits name the same target.

    Objects are compared by identity, since facades and view objects have no
    meaningful ``__eq__``.

    :param a: A hit tuple or ``None``.
    :type a: tuple | None

    :param b: A hit tuple or ``None``.
    :type b: tuple | None

    :returns: ``True`` when both are ``None`` or name the same target.
    :rtype: bool
    """

    if a is None or b is None:
        return a is b

    return a[0] == b[0] and a[1] is b[1] and a[2] is b[2]


@_check_types.do
def set_hover_highlight(hit: _Union[tuple, None], material: "_materials.GLMaterial", view: str) -> None:
    """
    Recolor a hit target; does nothing for ``None``.

    :param hit: A hit tuple as returned by :func:`find_drop_hit`.
    :type hit: tuple | None

    :param material: ``_ELIGIBLE`` to un-hover the target, ``_HOVERED`` to hover
                     it.
    :type material: :class:`~harness_designer.gl.materials.GLMaterial`

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str
    """

    if hit is None:
        return

    kind, obj, extra = hit
    if kind == 'bundle':
        obj.identify(material)
    else:
        _view_transition(obj, view).highlight_branch(extra, material)


class WireRouteMixin:
    """
    Adds routing into bundles and transitions to a wire drag.

    It is mixed into each view's concrete ``WireRoute`` drag handler
    (``drag_handlers.editor_3d.wire_route`` and
    ``drag_handlers.editor_pegboard.wire_route``) alongside that view's ordinary
    ``Wire`` drag handler, and adds the eligibility scan, the two-tier highlight and
    drop target tracking on top of the inherited bend drag, which is called
    unchanged (BUNDLE_PLACEMENT.md section 12: "the wire should move as usual").

    A concrete subclass must set ``_view`` at class level and call
    :meth:`_arm_routing` right after arming the ordinary drag,
    :meth:`_update_hover` on every move (after the ordinary move) and
    :meth:`_disarm_routing` right before disarming the ordinary drag. It is the
    same shared mixin shape as ``handlers.wire_drag_base.WireDragMixin``; never call
    ``super()`` here for the reason that module's docstring gives.

    ``canvas``, ``target``, ``snap_point``, ``moving``, ``anchor`` and
    ``last_pos`` are placeholders for what ``WireDragMixin`` sets on the concrete
    class, declared so static analysis can resolve them.

    :ivar drop_hit: The eligible target currently hovered, or ``None``.
    """

    _view: str | None = None  # '3d' or 'pegboard' -- set by the concrete subclass

    drop_hit = None
    cursor = None
    _lock_origin = None
    anchor = None
    last_pos = None
    _eligible_ends = None
    _eligible_branches = None

    # Class-level placeholders for everything this mixin reads but never
    # sets itself -- established by WireDragMixin (mixed in alongside
    # this one, on the concrete WireRoute subclass's OTHER base,
    # handlers.wire_drag_base.WireDragMixin), never by this mixin's own
    # __init__ (it has none -- see this mixin's own docstring on why).
    # WireRouteMixin has no inheritance relationship to WireDragMixin --
    # they only meet on the concrete subclass -- so without these,
    # static analysis has no way to know self.canvas/self.target/
    # self.snap_point/self.moving/self._get_view_object are ever going to
    # exist. Same convention WireDragMixin itself follows for its own
    # ``canvas``/``target``/etc. placeholders, for the identical reason.
    canvas = None
    target = None
    snap_point = None
    moving = None

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_var.BaseVar":
        """
        Placeholder for the accessor ``WireDragMixin`` provides.

        Declared only so static analysis can resolve ``self._get_view_object(...)``
        inside this mixin; the concrete class's method resolution order always picks
        the real per-view override.

        :param obj: The scene object.
        :type obj: :class:`~harness_designer.objects.ObjectBase`

        :returns: The view object.
        :rtype: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`

        :raises NotImplementedError: Always, if this placeholder is the one called.
        """

        raise NotImplementedError

    @_check_types.do
    def _is_routing_eligible(self) -> bool:
        """
        Test whether the current drag may route the wire into the skeleton.

        BUNDLE_PLACEMENT.md section 12's entry precondition: the dragged pair must be
        two of the wire's own REAL waypoints, never its start or stop. A single moving
        point (a true end, or a pair reduced to one by anchoring) is never eligible.

        :returns: ``True`` when the drag is eligible.
        :rtype: bool
        """

        if self.snap_point is not None or self.moving is None or len(self.moving) != 2:
            return False

        view_obj = self._get_view_object(self.target)
        start_id = view_obj.start_position.db_id
        stop_id = view_obj.stop_position.db_id

        for point in self.moving:
            if point.db_id in (start_id, stop_id):
                return False

        return True

    @_check_types.do
    def _arm_routing(self) -> None:
        """
        Scan for and highlight the eligible targets.

        Call once, right after the ordinary drag's ``_arm_drag``. Both lists stay empty
        when :meth:`_is_routing_eligible` says no, so that :meth:`_update_hover` does
        nothing and the drag behaves like an ordinary bend.
        """

        self._eligible_ends = []
        self._eligible_branches = []
        self.drop_hit = None

        if not self._is_routing_eligible():
            return

        project = self.target.mainframe.project
        wire_od = self.target.db_obj.part.od_mm
        self._eligible_ends, self._eligible_branches = compute_eligible_targets(
            project, wire_od, self._view)
        highlight_eligible(self._eligible_ends, self._eligible_branches, self._view)

    @_check_types.do
    def _update_hover(self, mouse_pos: "_point.Point") -> None:
        """
        Track which eligible target is under the mouse and highlight it.

        Call on every move, after the ordinary move has been applied.

        :param mouse_pos: Mouse position on screen.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        if not self._eligible_ends and not self._eligible_branches:
            return

        new_hit = find_drop_hit(
            self.canvas, mouse_pos, self._eligible_ends, self._eligible_branches, self._view,
            self.moving)

        if same_hit(new_hit, self.drop_hit):
            return

        set_hover_highlight(self.drop_hit, _ELIGIBLE, self._view)
        set_hover_highlight(new_hit, _HOVERED, self._view)
        self.drop_hit = new_hit

    @_check_types.do
    def _snap_to_hovered_bundle(self, mouse_pos: "_point.Point") -> None:
        """
        Put the dragged section on the hovered bundle's centreline (3D only).

        While a bundle is the hovered drop target, the section's grab point is moved to
        the spot on the centreline nearest the mouse ray. Every frame the ordinary
        latched move puts the section back under the pointer first, so moving off the
        bundle undoes the snap by itself.

        :param mouse_pos: Mouse position on screen.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        if self._view != '3d' or self.drop_hit is None or self.drop_hit[0] != 'bundle':
            return

        if self.cursor is None or self._lock_origin is None:
            return

        origin, direc = self.canvas.camera.get_mouse_ray(mouse_pos)
        if origin is None:
            return

        bndl = self.drop_hit[1]
        view_obj = _view_bundle(bndl, self._view)
        path = [view_obj.start_position] + [wp.point for wp in bndl.db_obj.waypoints3d] + [view_obj.stop_position]

        target = _closest_point_on_path([p.as_numpy for p in path], origin, direc)
        if target is None:
            return

        shift = _point.Point(*(target - self.anchor.as_numpy))
        for point in self.moving:
            point += shift

        self.anchor += shift
        self.last_pos = self.anchor.copy()

    @_check_types.do
    def _disarm_routing(self) -> None:
        """
        Remove the highlights and forget the eligible targets.

        Call right before the ordinary drag's ``_disarm_drag``. It is safe even when
        :meth:`_arm_routing` found nothing.
        """

        clear_eligible_highlights(self._eligible_ends or [], self._eligible_branches or [], self._view)
        self._eligible_ends = []
        self._eligible_branches = []
        self.drop_hit = None


class RouteSession:
    """
    Click-driven continuation of a route paused at a transition.

    It is shaped like ``add_handlers.base.AddHandlerBase`` (the same ``canvas`` and
    ``target`` attributes, ``__call__`` signature and ``is_finished`` contract) so
    it can be installed as a wire view object's ``_active_handler`` and dispatched
    the same way an ``add_handlers.editor_3d.wire.Wire`` placement session is. It is
    not a subclass of it, since it isn't constructed through any object's
    ``start_add``, and the calling contract is all ``handle_interaction`` needs.

    :ivar canvas: The canvas the session runs in.
    :ivar target: The wire being routed.
    """

    @_check_types.do
    def __init__(
        self, canvas: "_canvas_base.CanvasBase", wire_obj: "_wire_obj.Wire",
        walk: "_wire_routing_handler.RouteWalk", wire_od: float, view: str,
        entry: _Union["_wire_routing_handler.EnterBundle", "_wire_routing_handler.EnterBranch"],
    ):
        """
        Start the session and highlight the branches that can be clicked.

        :param canvas: The canvas the session runs in.
        :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`

        :param wire_obj: The wire being routed.
        :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

        :param walk: The unfinished walk, waiting at a transition.
        :type walk: :class:`~harness_designer.handlers.wire_routing_handler.RouteWalk`

        :param wire_od: Outside diameter of the wire in mm.
        :type wire_od: float

        :param view: ``'3d'`` or ``'pegboard'``.
        :type view: str

        :param entry: The terminus the route entered through, replayed for the other
                      view.
        :type entry: :class:`~harness_designer.handlers.wire_routing_handler.EnterBundle` |
                     :class:`~harness_designer.handlers.wire_routing_handler.EnterBranch`
        """

        self.canvas = canvas
        self.target = wire_obj
        self._walk = walk
        self._wire_od = wire_od
        self._view = view
        self._entry = entry
        self._hops: list = []
        self._finished = False
        self._eligible_branches: list = []
        self._hovered_branch = None
        self._highlight_current_transition()

    @_check_types.do
    def _current_transition_view_obj(self) -> _Union["_transition_3d.Transition", "_transition_pegboard.Transition"]:
        """
        Return the view object of the transition the walk is waiting at.

        :returns: The transition's view object.
        :rtype: :class:`~harness_designer.objects.objects_3d.transition.Transition` |
                :class:`~harness_designer.objects.objects_pegboard.transition.Transition`
        """

        transition_db = self._walk.pending_transition
        return _view_transition(transition_db.get_object(), self._view)

    @_check_types.do
    def _highlight_current_transition(self) -> None:
        """
        Highlight the free, fitting branches of the current transition.
        """

        view_transition = self._current_transition_view_obj()
        self._eligible_branches = []

        for branch in view_transition.branches:
            if branch.db_obj is None or branch.db_obj.bundle is not None:
                continue
            if not _bundle_diameter.wire_fits_branch(self._wire_od, branch.db_obj):
                continue

            view_transition.highlight_branch(branch, _ELIGIBLE)
            self._eligible_branches.append(branch)

        self._hovered_branch = None

    @_check_types.do
    def _clear_current_highlights(self) -> None:
        """
        Remove the branch highlights of the current transition.
        """

        view_transition = self._current_transition_view_obj()
        for branch in self._eligible_branches:
            view_transition.clear_branch_highlight(branch)

        self._eligible_branches = []
        self._hovered_branch = None

    @property
    @_check_types.do
    def is_finished(self) -> bool:
        """
        Whether the session has ended, by finishing or being cancelled.

        :returns: ``True`` when the session is over.
        :rtype: bool
        """

        return self._finished

    @_check_types.do
    def delete(self) -> None:
        """
        Clear the highlights the current transition still carries.

        :meth:`__call__` calls it at both a normal finish and a cancel, mirroring
        ``AddHandlerBase.delete``'s "called exactly once" contract; nothing outside
        calls it for a session. A second call is a harmless no-op.
        """

        if self._eligible_branches:
            self._clear_current_highlights()

    @_check_types.do
    def __call__(
        self, last_pos: "_point.Point", current_pos: "_point.Point", had_motion: bool,
        interaction_type: "_interaction.MouseInteraction", clicked_object: _Union["_objects.ObjectBase", None],
    ) -> bool:
        """
        Handle a mouse interaction while the session is armed.

        BUNDLE_PLACEMENT.md section 12: "the only left click with no motion that will
        be accepted as a click on anything is when a branch on the transition is
        clicked... a right click with no motion will cancel the operation. All other
        mouse interactions that move the camera are allowed to take place." Two things
        follow, both fixed 2026-10-10 (before, every MOVE, LEFT_UP and RIGHT_UP was
        swallowed, which blocked camera orbit/pan/truck while a session was armed and
        cancelled the route on a right drag camera release):

        * MOVE: updates the branch hover highlight only while no mouse button is held.
                A camera move drag is declined so ``on_mouse_motion``'s own button
                delta handling runs.
        * LEFT_UP / RIGHT_UP: act only when there was no motion, the convention of
                              ``add_handlers.base`` that a click event with motion is
                              really a drag release. A left click on a highlighted
                              branch takes that hop, a right click cancels.

        When the walk finishes it is committed and mirrored into the other view.

        :param last_pos: Previous mouse position.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Current mouse position.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse moved since the button went down.
        :type had_motion: bool

        :param interaction_type: What the mouse did.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse; not used here.
        :type clicked_object: :class:`~harness_designer.objects.ObjectBase` | None

        :returns: ``True`` when the interaction was consumed.
        :rtype: bool
        """

        if interaction_type is _interaction.MouseInteraction.MOVE:
            if QtWidgets.QApplication.mouseButtons() != QtCore.Qt.MouseButton.NoButton:
                return False

            view_transition = self._current_transition_view_obj()
            origin, direc = _object_picker.build_ray(current_pos, self.canvas.camera)
            hit = None
            if origin is not None:
                candidate = view_transition.hit_test_branch_ray(origin, direc)
                if candidate in self._eligible_branches:
                    hit = candidate

            if hit is not self._hovered_branch:
                if self._hovered_branch is not None:
                    view_transition.highlight_branch(self._hovered_branch, _ELIGIBLE)
                if hit is not None:
                    view_transition.highlight_branch(hit, _HOVERED)
                self._hovered_branch = hit

            return True

        if had_motion:
            # A camera-move drag's own release (orbit/pan/truck, whatever
            # button it used) -- never a branch pick or a cancel.
            return False

        if interaction_type is _interaction.MouseInteraction.LEFT_UP:
            if self._hovered_branch is None:
                return False  # click missed every eligible branch -- stay armed

            branch = self._hovered_branch
            self.delete()
            hop = _wire_routing_handler.ContinueBranch(branch.db_obj)
            self._hops.append(hop)
            self._walk.choose(hop)

            if self._walk.is_finished:
                self._walk.commit()
                _join_bundles(self.target, self._walk)
                _refresh_committed_wire(self.target, self._view)
                _refresh_routed_bundle_diameters(self._walk)
                _route_companion_view(self.target, self._entry, self._hops, self._view)
                self._finished = True
            else:
                self._highlight_current_transition()

            return True

        if interaction_type is _interaction.MouseInteraction.RIGHT_UP:
            # Cancel outright -- nothing has been written to pjt_wire_paths
            # yet (RouteWalk only writes on .commit()), so there is
            # nothing to roll back beyond the highlights themselves.
            self.delete()
            self._finished = True
            return True

        return False


@_check_types.do
def begin_route(
    canvas: "_canvas_base.CanvasBase", wire_obj: "_wire_obj.Wire",
    grabbed_position: "np.ndarray", hit: tuple, view: str,
) -> _Union["RouteSession", None]:
    """
    Start routing when a wire section is dropped on an eligible target.

    Call from ``handle_interaction``'s LEFT_UP branch once a
    :class:`WireRouteMixin` drag has a ``drop_hit`` at release. When the walk
    already reaches a free end (no transition in the way) it is committed at once
    and mirrored into the other view.

    :param canvas: The canvas the drop happened in.
    :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`

    :param wire_obj: The dragged wire.
    :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

    :param grabbed_position: World position where the wire was grabbed, used to
                             find the section the route is spliced into.
    :type grabbed_position: :class:`~numpy.ndarray`

    :param hit: ``('bundle', bundle, end_position)`` or
                ``('branch', transition, branch)``.
    :type hit: tuple

    :param view: ``'3d'`` or ``'pegboard'``.
    :type view: str

    :returns: A session to install as the new ``_active_handler``, or ``None`` when
              the route is already complete.
    :rtype: :class:`RouteSession` | None
    """

    project = wire_obj.mainframe.project
    ptables = project.ptables
    wire_od = wire_obj.db_obj.part.od_mm

    kind = hit[0]
    if kind == 'bundle':
        _kind, bundle, end_position = hit
        entry = _wire_routing_handler.EnterBundle(bundle.db_obj, end_position)
    else:
        _kind, _t_obj, branch = hit
        entry = _wire_routing_handler.EnterBranch(branch.db_obj)

    walk = _wire_routing_handler.RouteWalk(ptables, wire_obj, grabbed_position, entry, view)

    if walk.is_finished:
        walk.commit()
        _join_bundles(wire_obj, walk)
        _refresh_committed_wire(wire_obj, view)
        _refresh_routed_bundle_diameters(walk)
        _route_companion_view(wire_obj, entry, [], view)
        return None

    return RouteSession(canvas, wire_obj, walk, wire_od, view, entry)
