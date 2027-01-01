# © 2025-2026 Kevin G. Schlosser

"""
Shared "reroute one wire" transaction for the 2D schematic editor's
auto-router (see ``routing.py``) -- the single choke point every
caller (initial wire finalize, live drag rerouting, the release-time
overlap sweep, Auto Arrange's full-project pass) goes through to
replace a wire's interior 2D waypoints. Owns deleting the old waypoint
rows -- and any ``WireLayout`` handle anchored to one of them, via
``database/project_db/pjt_wire.py``'s ``delete_layouts_at`` -- inserting
the newly routed ones, and refreshing the live ``Wire`` object's
bindings, so callers never touch ``pjt_points2d_table`` directly.

Also owns resolving "every wire directly attached to this object" (used
by both the live per-frame drag hook and Auto Arrange) and the cheap
release-time overlap sweep that catches a wire elsewhere in the project
left crossing an object that was just moved.
"""

from typing import TYPE_CHECKING, Union as _Union
from collections.abc import Iterable

import math

from . import routing as _wire_routing
from ..database.project_db import pjt_wire as _pjt_wire
from ..database.project_db import pjt_point2d as _pjt_point2d
from .. import config as _config
from ..geometry import point as _point_module
from .. import check_types as _check_types


Config = _config.Config.editor_schematic

if TYPE_CHECKING:
    from .. import objects as _objects
    from ..geometry import point as _point
    from ..objects import project as _project
    from ..objects import wire as _wire_obj


@_check_types.do
def on_wire_attached(project: "_project.Project",
                     wire: "_wire_obj.Wire") -> None:

    """
    Show and route a wire that has just been attached and is now complete.

    Call once, right after a fresh terminal or splice attach completes on either of
    the wire's ends: ``objects.terminal.Terminal.add_wire``'s own internal
    ``set_sibling`` call for a terminal, or the explicit
    ``wire.set_sibling(splice, end)`` each splice-attach call site makes right after
    ``objects.splice.Splice.add_wire`` (``handlers.wire_snap.commit_snap``, and the
    ``_attach_splice``-shaped code in every editor's wire add-handler). This covers
    a fresh attach regardless of which editor (3D, schematic, peg board) performed
    it, and regardless of whether it happens during the wire's own initial add
    session or much later (a dangling end dragged onto a terminal or splice
    separately).

    If the wire just became fully connected (both ends now a real terminal or
    splice, see :attr:`~harness_designer.objects.wire.Wire.is_connected`), marks it
    visible in the schematic (``PJTWire.is_visible2d``), routes its schematic path
    and registers it with the schematic canvas, which otherwise never draws or picks
    an unconnected wire at all (see ``gl/canvas_schematic/canvas.py``'s
    ``Canvas.add_object``). Both wire-creation paths
    (``objects.objects_3d.wire.Wire._start_from_terminal`` /
    ``_start_from_splice`` and ``objects.objects_schematic.wire.Wire.start_add``)
    insert a brand-new wire row with ``is_visible2d`` false, and nothing else ever
    flips it back: ``objects_schematic/base_schematic.py``'s
    ``BaseSchematic.__init__`` seeds ``_is_visible`` straight from it, and
    ``BaseVar.render`` skips drawing entirely while it is false, so a wire stayed
    permanently invisible in the schematic regardless of connection state until
    this call sets it. A no-op if the wire is not (yet) fully connected, so it is
    safe to call unconditionally from every attach call site, including the end
    that does not complete the connection.

    Deliberately NOT hooked into ``Wire.set_sibling`` itself: that also runs during
    project-reload sibling-graph reconciliation
    (``Project._reconcile_wire_sibling_graph``), which must never re-route or
    re-touch the canvas for a wire whose path is already persisted.

    A lead of a cable's conductor is never drawn in the schematic. What is drawn is
    the conductor, as one wire from the terminal or splice one lead ends on to the
    one the other ends on
    (:class:`~harness_designer.objects.cable_conductor.ConductorRun`): attaching a
    lead is the moment that wire may have become complete, so the conductor is
    asked.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wire: The wire that was attached.
    :type wire: :class:`~harness_designer.objects.wire.Wire`
    """

    # (a piece of a lead cut by a wire service loop counts: the conductor looks past the loop)
    if wire.is_wire and wire.lead_node is not None:
        wire.lead_node.refresh_schematic(True)
        return

    if not wire.is_connected:
        return

    _show_attached_shield_sleeve(wire)

    wire.db_obj.is_visible2d = True

    # A wire whose path the user placed by hand (see add_handlers.
    # editor_schematic.wire) keeps those points and only has the rest routed.
    # Read here, not passed in: Terminal.add_wire calls this itself, deep
    # inside the attach, where the add handler can't reach it.
    reroute_wire(project, wire, fixed_prefix=wire.route_prefix)  # NOQA
    wire.mainframe.editor2d.add_object(wire)

    # a conductor of a shielded cable: the cable's wires are routed together, first, so they run side by side (see route_shield_group)
    if is_shield_group_wire(wire):
        route_shield_group(project, wire.node.cable)


# how far, in stub lengths, a shield sleeve is put from the terminal its pigtail is connected to
_SLEEVE_STUB_FACTOR = 4.0


@_check_types.do
def _show_attached_shield_sleeve(wire: "_wire_obj.Wire") -> None:
    """
    Show the shield ring for a newly connected shield wire (pigtail).

    A fully connected wire that has a solder sleeve on one end (the shield wire,
    the pigtail) shows the sleeve's ring in the schematic (a sleeve is hidden until
    its pigtail is connected) and has the cable's wires routed through it
    (:func:`route_shield_group`: the ring is placed where the cable's wires leave
    their terminals). While none of the cable's wires is drawn there is no ring to
    place, and the sleeve's point (where the shield wire ends) is put beside what
    the wire is connected to, out along the terminal's wire stub.

    :param wire: A wire that has just become fully connected.
    :type wire: :class:`~harness_designer.objects.wire.Wire`
    """

    for end, sibling in (('start', wire.start_sibling), ('stop', wire.stop_sibling)):
        if sibling is None or not getattr(sibling, 'is_splice', False):
            continue

        part = sibling.db_obj.part

        if part is None or not part.is_solder_sleeve:
            continue

        row = sibling.db_obj

        if not row.is_visible2d:
            row.is_visible2d = True

        found = row.shield_cable
        cable = None if found is None else found[0].get_object()

        if cable is not None:
            route_shield_group(wire.mainframe.project, cable)

        place = row.position2d

        if row.ring_size > 0.0 or abs(float(place.x)) > 1e-9 or abs(float(place.z)) > 1e-9:
            continue

        other_end = 'stop' if end == 'start' else 'start'
        other = wire.stop_sibling if end == 'start' else wire.start_sibling
        anchor = other.db_obj.wire_position2d if other is not None and other.is_terminal else other.db_obj.position2d
        stub = _terminal_exit_stub_point(wire, other_end)

        if stub is None:
            target_x, target_z = float(anchor.x) - 20.0, float(anchor.z)
        else:
            dx, dz = stub[0] - float(anchor.x), stub[1] - float(anchor.z)
            target_x = float(anchor.x) + dx * _SLEEVE_STUB_FACTOR
            target_z = float(anchor.z) + dz * _SLEEVE_STUB_FACTOR

        place += _point_module.Point(target_x - float(place.x), 0.0, target_z - float(place.z))


@_check_types.do
def _terminal_exit_stub_point(wire: "_wire_obj.Wire",
                              end: str) -> tuple[float, float] | None:

    """
    The point a wire must pass through when leaving a terminal at one end.

    If the wire's end is attached to a terminal, this is the world ``(x, z)`` point
    ``Config.layout.terminal_stub_length`` out from that end along the terminal's
    own wire-stub cylinder's real direction, ``cylinder_start -> wire_position``:
    the same two already-housing-rotation-correct world points
    ``objects_schematic/terminal.py``'s ``Terminal`` itself renders that black
    cylinder between. That is the *only* place this direction is authoritatively
    defined; deriving it independently from the housing's own angle would duplicate
    that same math and risk drifting out of sync with it.

    It is a mandatory first or last waypoint any route must pass through, so a wire
    always leaves or arrives at a terminal running straight in the terminal's own
    direction for at least that distance before it is allowed to turn. Otherwise a
    wire departing a terminal at a hard right angle immediately can cut across a
    neighboring terminal's own wire attachment point.

    ``None`` if this end is not attached to a terminal at all (a splice has no
    fixed exit direction of its own), the terminal has more than one wire (see
    below), or the direction is not resolvable yet (e.g. a bare terminal with no
    seated cavity).

    A terminal with more than one wire is a junction, not a single fixed exit, the
    moment it gains its second one (see
    ``objects.terminal.Terminal._make_room_for_second_wire`` and
    ``objects_schematic.terminal.Terminal.render``'s own ``wire_junction`` sphere).
    Every wire on it shares the SAME ``wire_position2d``, so forcing each one
    through its own copy of this same mandatory straight run made them overlap each
    other along the whole stretch out to it (worse than before the junction point
    existed, not better) instead of just meeting there like a splice's own wires
    already do (a splice has no exit stub of its own either, for exactly this
    reason). None of a junction terminal's wires get a stub any more, the first
    (now shared) one included, not only whichever arrived after the second.

    The direction is snapped to the dominant axis (see the comment in the code).

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param end: Which end of the wire: ``'start'`` or ``'stop'``.
    :type end: str

    :returns: The stub point as ``(x, z)``, or ``None``.
    :rtype: tuple[float, float] | None
    """

    from ..objects import terminal as _terminal

    from ..objects import wire as _wire

    sibling = _wire.schematic_end(wire, wire.start_sibling if end == 'start' else wire.stop_sibling)
    if not isinstance(sibling, _terminal.Terminal):
        return None

    if len(sibling.wires) > 1:
        return None

    term_schematic = sibling.objschematic

    # _cylinder_start/_wire_position are only ever set as INSTANCE
    # attributes, inside Terminal.__init__'s `if cavity is not None:`
    # branch (same branch that sets self._geometry, which DOES have a
    # class-level None default) -- a bare terminal (no seated cavity)
    # never gets them at all, so gate on _geometry first rather than
    # touching either directly, which would raise AttributeError.
    if term_schematic._geometry is None:  # NOQA
        return None

    cyl_start = term_schematic._cylinder_start  # NOQA
    wire_pos = term_schematic._wire_position  # NOQA

    dx = float(wire_pos.x) - float(cyl_start.x)
    dz = float(wire_pos.z) - float(cyl_start.z)
    if math.hypot(dx, dz) < 1e-6:
        return None

    stub_length = Config.layout.terminal_stub_length
    wire_x, wire_z = float(wire_pos.x), float(wire_pos.z)

    # Snapped to the dominant axis, NOT a general unit-vector scale
    # (dx / length, dz / length) -- a terminal's exit is always exactly
    # cardinal (the owning housing only ever rotates in 90 degree steps,
    # see PJTHousing._update_angle2d), so the non-moving axis should be
    # EXACTLY wire_pos's own coordinate, zero drift. The rotation math
    # that produced cyl_start/wire_pos in the first place accumulates
    # enough floating-point noise that the "should be zero" axis instead
    # comes out as a tiny (~1e-6) nonzero value -- small enough to be
    # invisible, but just large enough to clear routing._collapse's
    # own _EPS threshold, which then misreads this stub segment as not
    # actually horizontal/vertical and drops it as a false non-turn
    # (confirmed 2026-09-16 from a live capture: a stub's own z differed
    # from its terminal's by ~2.4e-6, _EPS is 1e-6). Snapping removes
    # that drift at the source instead of loosening the tolerance, which
    # would just mask smaller real diagonal cases elsewhere.
    if abs(dx) >= abs(dz):
        sign = 1.0 if dx >= 0.0 else -1.0

        return wire_x + sign * stub_length, wire_z

    sign = 1.0 if dz >= 0.0 else -1.0

    return wire_x, wire_z + sign * stub_length


@_check_types.do
def wire_ends(project: "_project.Project",
              wire: "_wire_obj.Wire") -> _wire_routing.WireEnds:

    """
    Collect what a routing frame needs to know about one wire.

    That is the wire's two true 2D ends, the terminal exit stub (if any) at each,
    and the splice and terminal-cylinder rectangles it is attached to.

    ``ignore_rects`` carries both the splices
    (:func:`~.routing.attached_splice_rects`) AND the terminal cylinders
    (:func:`~.routing.attached_terminal_cylinder_rects`) the wire is directly
    attached to. :class:`~.routing.RoutingFrame` bakes every terminal's cylinder
    into its shared grid as a hard obstacle (see
    :func:`~.routing._obstacle_rects`), the same as it does housings, splices and
    notes, so a wire's own attach point, which legitimately sits right on or at its
    own terminal's cylinder rectangle, needs the same "un-paint just for my own
    search turn" treatment a splice-attached end already gets (see
    :meth:`~.routing.RoutingFrame.route`).

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :returns: The wire's ends, stubs and rectangles to ignore.
    :rtype: :class:`~harness_designer.wire_routing.routing.WireEnds`
    """

    db_obj = wire.db_obj
    start = db_obj.start_position2d
    stop = db_obj.stop_position2d

    return _wire_routing.WireEnds(
        (float(start.x), float(start.z)),
        (float(stop.x), float(stop.z)),
        _terminal_exit_stub_point(wire, 'start'),
        _terminal_exit_stub_point(wire, 'stop'),
        _wire_routing.attached_splice_rects(project, wire)
        + _wire_routing.attached_terminal_cylinder_rects(project, wire))


@_check_types.do
def build_frame(
    project: "_project.Project",
    wires: list["_wire_obj.Wire"],
    pack_with: list["_wire_obj.Wire"] = []
) -> _Union["_wire_routing.RoutingFrame", None]:

    """
    Build one shared routing grid for a batch of wires.

    The frame (:class:`~.routing.RoutingFrame`) is passed to :func:`reroute_wire`
    as ``frame`` for each of the wires.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wires: The wires to be routed.
    :type wires: list[:class:`~harness_designer.objects.wire.Wire`]

    :param pack_with: Wires outside *wires* that sit on the same housing; the
                      routes prefer to run right alongside these (and alongside
                      each other as they settle), see
                      :meth:`~.routing.RoutingFrame.__init__`.
    :type pack_with: list[:class:`~harness_designer.objects.wire.Wire`]

    :returns: The frame, or ``None`` if it cannot be built (nothing to route, or
              the compiled search is not available), in which case
              :func:`reroute_wire` simply routes each wire on its own.
    :rtype: :class:`~harness_designer.wire_routing.routing.RoutingFrame` | None
    """

    if not wires:
        return None

    return _wire_routing.build_frame(
        project, {wire: wire_ends(project, wire) for wire in wires}, pack_with)


@_check_types.do
def shift_targets(
    waypoint_points: list,
    at_start: bool,
    updates: list[tuple[int, tuple[float, float]]]
) -> list[tuple["_point.Point", float, float]]:

    """
    Turn a wire's planned point updates into waypoint targets.

    The updates are ``(index, (x, z))`` as :func:`~.routing.plan_shift` returns
    them, the index counting along the wire's path with the MOVING end first, so
    for a wire that moves at its stop end the numbering runs the other way from the
    stored order.

    :param waypoint_points: The wire's interior waypoint points in stored order
                            (start to stop).
    :type waypoint_points: list

    :param at_start: ``True`` when the moving end is the wire's start.
    :type at_start: bool

    :param updates: ``(path index, new (x, z))`` pairs.
    :type updates: list[tuple[int, tuple[float, float]]]

    :returns: ``(waypoint point, x, z)`` triples.
    :rtype: list[tuple[:class:`~harness_designer.geometry.point.Point`, float, float]]
    """

    count = len(waypoint_points)
    targets = []

    for at, (x, z) in updates:
        # path[0] is the moving end itself; path[1] is the first waypoint.
        if at_start:
            point = waypoint_points[at - 1]
        else:
            point = waypoint_points[count - at]

        targets.append((point, x, z))

    return targets


@_check_types.do
def apply_shifts(project: "_project.Project",
                 targets: list[tuple["_point.Point", float, float]]) -> None:

    """
    Move waypoints to their new places, across all the wires being shifted.

    Each point is moved and its callbacks are fired.

    Every caller of this function (a wire's own schematic drag, and
    :func:`follow_moved` nested inside a housing's own schematic move) opens a move
    gesture before it ever runs (WRITE_DESIGN.md section 4.12), so each point's own
    ``_update_point`` / ``table.update()`` call defers into its table's cache
    instead of running real SQL, and no explicit batch write is needed here. The
    gesture's end flushes every waypoint any wire in this drag touched, across
    every nested caller, in one batched ``UPDATE``: the same "one commit no matter
    how many rows" property this function used to provide by hand with its own
    ``batch_update`` call. Outside a gesture each point gets one real ``UPDATE``.

    :param project: The open project (not used).
    :type project: :class:`~harness_designer.objects.project.Project`

    :param targets: ``(waypoint point, x, z)`` triples.
    :type targets: list[tuple[:class:`~harness_designer.geometry.point.Point`, float, float]]
    """

    if not targets:
        return

    for point, x, z in targets:
        with point:
            point.x = x
            point.z = z

        # Callbacks are suppressed inside ``with point:`` and the caller
        # is responsible for firing them afterwards (see reroute_wire).
        point._process_callbacks()  # NOQA


@_check_types.do
def follow_moved(
    project: "_project.Project",
    obj: "_objects.ObjectBase",
    wires: list["_wire_obj.Wire"],
    delta: tuple[float, float]
) -> list["_wire_obj.Wire"]:

    """
    Let a moved housing's wires follow it without a new route where possible.

    A wire whose existing path can follow the move (see
    :func:`~.routing.plan_shift`) has its waypoints shifted. A route is worth
    keeping until it collides: nothing is searched here.

    Only a housing has terminals with exit stubs to follow; for anything else (a
    splice, a lone terminal) every wire is returned.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param obj: The object that moved.
    :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`

    :param wires: The wires attached to *obj* (see :func:`wires_attached_to`), in
                  the order they should be placed, shortest first.
    :type wires: list[:class:`~harness_designer.objects.wire.Wire`]

    :param delta: How far the object moved, as ``(x, z)``.
    :type delta: tuple[float, float]

    :returns: The wires that cannot follow and still need :func:`reroute_wire`, in
              the order given.
    :rtype: list[:class:`~harness_designer.objects.wire.Wire`]
    """

    from ..objects import housing as _housing
    from ..objects import wire as _wire

    if not isinstance(obj, _housing.Housing):
        return list(wires)

    terminals = {cavity.terminal for cavity in obj.cavities
                 if cavity.terminal is not None}

    jobs = []
    at_start = {}
    rest = []

    for wire in wires:
        starts_here = _wire.schematic_end(wire, wire.start_sibling) in terminals
        stops_here = _wire.schematic_end(wire, wire.stop_sibling) in terminals

        if starts_here == stops_here:
            # Both ends on this housing (the whole path moves) or, oddly, neither.
            rest.append(wire)

            continue

        end = 'start' if starts_here else 'stop'
        stub = _terminal_exit_stub_point(wire, end)
        if stub is None:
            rest.append(wire)

            continue

        objs = wire.objschematic
        path = [(float(p.x), float(p.z))
                for p in [objs._p1] + list(objs._waypoint_points) + [objs._p2]]  # NOQA

        if not starts_here:
            path.reverse()

        out_x = stub[0] - path[0][0]
        out_z = stub[1] - path[0][1]

        if abs(out_x) >= abs(out_z):
            axis = 0
            sign = 1 if out_x >= 0.0 else -1
        else:
            axis = 1
            sign = 1 if out_z >= 0.0 else -1

        jobs.append(
            _wire_routing.ShiftJob(wire, path, axis, sign, math.hypot(out_x, out_z)))

        at_start[wire] = starts_here

    plan = _wire_routing.plan_shift(project, jobs, delta) if jobs else {}

    targets = []
    for job in jobs:
        updates = plan[job.wire]

        if updates is None:
            rest.append(job.wire)
            continue

        targets.extend(shift_targets(
            job.wire.objschematic._waypoint_points, at_start[job.wire], updates))  # NOQA

    # One write for the whole batch, not one commit per waypoint.
    apply_shifts(project, targets)

    # Back into the order the caller gave (shortest first).
    order = {wire: index for index, wire in enumerate(wires)}
    rest.sort(key=order.__getitem__)

    return rest


@_check_types.do
def _skipped_stub_segments(
    skip_wires: Iterable["_wire_obj.Wire"]
) -> list[tuple[tuple[float, float], tuple[float, float]]]:

    """
    The fixed terminal exit stubs of the wires being skipped.

    A skipped (unsettled) sibling's current path is deliberately ignored, but the
    short straight run out of each of its terminals is mandatory geometry that will
    exist whatever route it ends up with. A wire routed before it must keep out of
    that lane, or it can leave the sibling's own start boxed in (terminals are only
    a few mm apart).

    :param skip_wires: The wires whose paths are being ignored.
    :type skip_wires: Iterable[:class:`~harness_designer.objects.wire.Wire`]

    :returns: Segments ``((x1, z1), (x2, z2))`` from each true end to its stub
              point.
    :rtype: list[tuple[tuple[float, float], tuple[float, float]]]
    """

    segments = []

    for skipped in skip_wires:
        db_obj = skipped.db_obj

        for end, point in (('start', db_obj.start_position2d),
                           ('stop', db_obj.stop_position2d)):

            stub = _terminal_exit_stub_point(skipped, end)
            if stub is not None:
                segments.append(((float(point.x), float(point.z)), stub))

    return segments


@_check_types.do
def add_waypoint(
    project: "_project.Project",
    wire: "_wire_obj.Wire",
    x: float,
    z: float,
    idx: int
) -> _pjt_point2d.PJTPoint2D:

    """
    Insert a new interior 2D waypoint into a wire's path.

    The waypoint gets its own wire layout handle: every interior bend has one, so
    it is a real selectable and draggable object. The caller refreshes the wire
    (``objschematic.refresh_waypoints()``) once it is done adding.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param x: X of the waypoint.
    :type x: float

    :param z: Z of the waypoint.
    :type z: float

    :param idx: Index of the waypoint in the wire's path.
    :type idx: int

    :returns: The new point row.
    :rtype: :class:`~harness_designer.database.project_db.pjt_point2d.PJTPoint2D`
    """

    from ..objects import wire_layout as _wire_layout

    ptables = project.ptables

    point = ptables.pjt_points2d_table.insert(x, 0.0, z)
    ptables.pjt_wire_paths_table.add(
        wire.db_obj.db_id, '2d', idx, point.db_id)

    layout_db = ptables.pjt_wire_layouts_table.insert(point2d_id=point.db_id)
    layout_obj = _wire_layout.WireLayout(wire.mainframe, layout_db)
    project.add_wire_layout(layout_obj)

    return point


@_check_types.do
def remove_waypoint(project: "_project.Project",
                    point: "_pjt_point2d.PJTPoint2D") -> None:

    """
    Delete a waypoint row and its wire layout.

    The point has to come out of its wire's route first: a route row counts as a
    reference on its own, and ``PJTPoint2D.delete()`` silently refuses while the
    point is still referenced. The caller refreshes the wire afterwards.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param point: The waypoint row.
    :type point: :class:`~harness_designer.database.project_db.pjt_point2d.PJTPoint2D`
    """

    ptables = project.ptables

    _pjt_wire.delete_layouts_at(
        ptables.pjt_wire_layouts_table, 'point2d_id', point.db_id)

    paths_table = ptables.pjt_wire_paths_table
    for wire_id in paths_table.wire_ids_for_point('2d', point.db_id):
        paths_table.remove(wire_id, '2d', point.db_id)

    point.delete()


@_check_types.do
def set_waypoints(project: "_project.Project", wire: "_wire_obj.Wire",
                  waypoints: list[tuple[float, float]]) -> None:

    """
    Make a wire's interior 2D waypoint rows match a list exactly, in order.

    This is the shared "make the database match this exact path" tail of
    :func:`reroute_wire`, factored out so a caller that already knows the exact
    path it wants (not one that needs A* to find it) can reuse the same
    reconciliation instead of hand-rolling its own delete/insert bookkeeping. It is
    used by :func:`reroute_wire` itself and by
    ``drag_handlers.editor_schematic.wire``'s own partial-move jog, which inserts 2
    new waypoints mid-chain by hand (splitting a segment that is only partly
    blocked) rather than rerouting.

    Old waypoint rows are reused where possible (one database write per point
    moved, no delete or insert) and only the DIFFERENCE in count is deleted or
    inserted. The reuse is positional, not by identity: row *k* is simply repointed
    at ``waypoints[k]``, whatever it meant before, so a caller that wants a
    specific existing point left exactly where it is must include that point's own
    current position in *waypoints* at the same slot it already occupies. This does
    not try to detect or preserve "the same logical bend" on its own.

    The wire's schematic view is refreshed at the end.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param waypoints: The interior waypoints as ``(x, z)``, start to stop.
    :type waypoints: list[tuple[float, float]]
    """

    ptables = project.ptables
    db_obj = wire.db_obj

    old_waypoints = list(db_obj.waypoints2d)
    common = min(len(old_waypoints), len(waypoints))

    from ..objects import wire_layout as _wire_layout

    layouts_table = ptables.pjt_wire_layouts_table

    # See reroute_wire's own identical block for why every write here is
    # unconditional (even a "no-op" reuse) and why the explicit
    # _process_callbacks() call after `with point:` is required, not
    # optional.
    for old_point, (x, z) in zip(old_waypoints[:common], waypoints[:common]):
        point = old_point.point

        with point:
            point.x = x
            point.z = z

        point._process_callbacks()  # NOQA

        if layouts_table.for_point2d_id(old_point.db_id) is None:
            layout_db = layouts_table.insert(point2d_id=old_point.db_id)
            layout_obj = _wire_layout.WireLayout(wire.mainframe, layout_db)
            project.add_wire_layout(layout_obj)

    if len(waypoints) > len(old_waypoints):
        for i in range(common, len(waypoints)):
            x, z = waypoints[i]
            add_waypoint(project, wire, x, z, i)

    elif len(waypoints) < len(old_waypoints):
        for point in old_waypoints[common:]:
            remove_waypoint(project, point)

    wire.objschematic.refresh_waypoints()


@_check_types.do
def _axis_aligned(a: tuple[float, float], b: tuple[float, float]) -> bool:
    """
    Whether two points form a real horizontal or vertical run (not a point).

    :param a: First point, ``(x, z)``.
    :type a: tuple[float, float]

    :param b: Second point, ``(x, z)``.
    :type b: tuple[float, float]

    :returns: ``True`` for a horizontal or vertical segment of nonzero length.
    :rtype: bool
    """

    dx = abs(a[0] - b[0])
    dz = abs(a[1] - b[1])

    if dx < 1e-6 and dz < 1e-6:
        return False

    return dx < 1e-6 or dz < 1e-6


@_check_types.do
def reroute_wire(
    project: "_project.Project",
    wire: "_wire_obj.Wire",
    skip_wires: frozenset["_wire_obj.Wire"] | set["_wire_obj.Wire"] = frozenset(),
    frame: _Union["_wire_routing.RoutingFrame", None] = None,
    fixed_prefix: list[tuple[float, float]] | None = None
) -> None:

    """
    Recompute a wire's orthogonal 2D path and update its waypoint rows.

    Old waypoints are reused where possible (one database write per point moved, no
    delete or insert) and only the DIFFERENCE in count is deleted or inserted when
    the new path has more or fewer bends, never the whole set (see
    :func:`set_waypoints`). The update always runs, even when the new path needs no
    interior waypoints, so stale bindings never linger.

    The route runs between each end's own :func:`_terminal_exit_stub_point`
    (falling back to the end itself when not attached to a terminal) rather than
    directly between the wire's true start and stop. That guarantees the mandatory
    straight terminal-exit run without needing A* or the compressed grid to know
    anything about it, since a stub leg is a straight cardinal-direction hop by
    construction. The stub points are not unconditionally kept as real waypoints,
    though: :func:`routing._collapse` runs over the FULL point list (true start,
    stub(s), routed interior bends, true stop), so a stub that does not actually
    represent a turn (the common case: a route that continues straight past it, or
    needs no bend at all) is dropped, the same as any other non-turning node.

    Whenever an end has a stub, its true endpoint is passed to
    :func:`routing.route` as that end's anchor. This forbids the interior route
    from immediately folding back over the already-placed stub segment (see
    ``routing.route``'s own ``start_anchor`` / ``stop_anchor`` docs), which nothing
    else here would catch: A* itself physically cannot retrace its own interior (a
    simple grid path cannot revisit a node), so the stub seam, glued on before and
    after the A* call and invisible to it, is the only place a wire could ever
    literally double back over itself.

    A wire of a shielded cable (:func:`is_shield_group_wire`) whose start was not
    placed by hand is routed in legs so that it crosses the shield ring of its
    sleeve straight (see ``shield_ring.gates``).

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wire: The wire to route.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param skip_wires: See :func:`routing._wire_segments`; forwarded unchanged to
                       :func:`routing.route`.
    :type skip_wires: frozenset[:class:`~harness_designer.objects.wire.Wire`] | set[:class:`~harness_designer.objects.wire.Wire`]

    :param frame: A :class:`~.routing.RoutingFrame` (see :func:`build_frame`) that
                  the wire is part of. When given, the route comes from it: one
                  grid shared by the whole batch, which also tracks which of the
                  batch are settled, so *skip_wires* is not needed.
    :type frame: :class:`~harness_designer.wire_routing.routing.RoutingFrame` | None

    :param fixed_prefix: The first interior waypoints of the path, already placed
                         by hand, as ``(x, z)`` in order from the start end (a
                         terminal exit stub included, if the user's path starts
                         with one). They are kept exactly, whatever their angle,
                         and only the rest of the path, from the last of them to
                         the stop end, is routed. Not used with *frame*.
    :type fixed_prefix: list[tuple[float, float]] | None
    """

    db_obj = wire.db_obj

    start = db_obj.start_position2d
    stop = db_obj.stop_position2d

    start_xz = (float(start.x), float(start.z))
    stop_xz = (float(stop.x), float(stop.z))

    start_stub = _terminal_exit_stub_point(wire, 'start')
    stop_stub = _terminal_exit_stub_point(wire, 'stop')

    if fixed_prefix:
        fixed_prefix = [(float(x), float(z)) for x, z in fixed_prefix]
        own_path = [start_xz] + fixed_prefix

        route_start = own_path[-1]

        # Fold-back guard only makes sense against a real cardinal run.
        if _axis_aligned(own_path[-2], route_start):
            start_anchor = own_path[-2]
        else:
            start_anchor = None

        own_lanes = list(zip(own_path, own_path[1:]))
        if stop_stub is not None:
            own_lanes.append((stop_xz, stop_stub))
    else:
        if start_stub is None:
            route_start = start_xz
            start_anchor = None
        else:
            route_start = start_stub
            start_anchor = start_xz

        # The wire's own stubs count as lanes too (see RoutingFrame.route).
        own_lanes = []
        if start_stub is not None:
            own_lanes.append((start_xz, start_stub))

        if stop_stub is not None:
            own_lanes.append((stop_xz, stop_stub))

    if stop_stub is None:
        route_stop = stop_xz
    else:
        route_stop = stop_stub

    # A wire of a shielded cable crosses the shield ring of its sleeve straight, so it is routed in legs: up to the near side of the ring,
    # straight through it, on from the far side (``shield_ring.gates``). Not for a wire whose first part the user placed by hand.
    crossings = []

    if is_shield_group_wire(wire) and not fixed_prefix:
        from . import shield_ring as _shield_ring

        crossings = _shield_ring.ordered_gates(project, wire)

    if crossings:
        interior = []
        previous, previous_anchor = route_start, start_anchor
        through = list(crossings)
        fixed_legs = [(first, second) for first, second in through]

        for first, second in through:
            if math.hypot(first[0] - previous[0], first[1] - previous[1]) > 1e-9:
                interior.extend(_wire_routing.route(
                    project, previous, first, ignore_wire=wire, skip_wires=skip_wires,
                    start_anchor=previous_anchor, stop_anchor=second,
                    extra_segments=_skipped_stub_segments(skip_wires) + own_lanes + fixed_legs))

            interior.extend((first, second))
            previous, previous_anchor = second, first

        if math.hypot(route_stop[0] - previous[0], route_stop[1] - previous[1]) > 1e-9:
            interior.extend(_wire_routing.route(
                project, previous, route_stop, ignore_wire=wire, skip_wires=skip_wires,
                start_anchor=previous_anchor, stop_anchor=None if stop_stub is None else stop_xz,
                extra_segments=_skipped_stub_segments(skip_wires) + own_lanes + fixed_legs))
    elif frame is not None and wire in frame:
        interior = frame.route(wire)
    else:
        interior = _wire_routing.route(
            project, route_start, route_stop, ignore_wire=wire, skip_wires=skip_wires,
            start_anchor=start_anchor,
            stop_anchor=None if stop_stub is None else stop_xz,
            extra_segments=_skipped_stub_segments(skip_wires) + own_lanes)

    if fixed_prefix:
        full_path = [start_xz] + fixed_prefix + interior
    else:
        full_path = [start_xz]
        if start_stub is not None:
            full_path.append(start_stub)

        full_path.extend(interior)

    if stop_stub is not None:
        full_path.append(stop_stub)

    full_path.append(stop_xz)

    # A waypoint the wire runs straight through is no bend at all -- and one
    # the user placed can be exactly that once the routed tail joins it (the
    # last point placed, with the route carrying on the same way) -- so it goes.
    waypoints = _wire_routing._collapse(full_path)  # NOQA

    # Reposition whatever overlaps in place rather than tearing everything
    # down and inserting fresh rows (new ids, new Point objects, any
    # WireLayout re-anchored) and only add/remove the difference in
    # count -- see set_waypoints's own docstring.
    set_waypoints(project, wire, waypoints)


@_check_types.do
def is_shield_group_wire(wire: "_wire_obj.Wire") -> bool:
    """
    Whether a wire is one of the wires a cable shield is connected to.

    That is a drawn conductor (a
    :class:`~harness_designer.objects.cable_conductor.ConductorRun`) of a cable
    that has a solder sleeve on one of its ends (user, 2026-11-12).

    Those wires are routed FIRST (user, 2026-11-12), before every other wire, so
    that the ring and the cable's wires claim their place close to the housing and
    everything else routes around them. A wire that is not shielded but leaves the
    housing between the cable's wires needs room to get out first:
    ``shield_ring.auto_place`` pushes the ring away from the housing by one pitch
    for each such pin (``shield_ring.foreign_pins``). See
    :func:`route_shield_group`, the housing drag, the housing rotation and
    ``objects_schematic.auto_arrange.auto_arrange``.

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :returns: ``True`` for a conductor of a shielded cable.
    :rtype: bool
    """

    from ..objects import cable_conductor as _cable_conductor

    if not isinstance(wire, _cable_conductor.ConductorRun):
        return False

    node = wire.node

    if node is None:
        return False

    cable = node.cable

    if cable is None:
        return False

    db_obj = cable.db_obj

    return db_obj.start_shield_splice_id is not None or db_obj.stop_shield_splice_id is not None


@_check_types.do
def shield_cables(wires: list["_wire_obj.Wire"]) -> list["_objects.ObjectBase"]:
    """
    The cables that have a shield group wire among the given wires, each once.

    See :func:`is_shield_group_wire`.

    :param wires: The wires to look through.
    :type wires: list[:class:`~harness_designer.objects.wire.Wire`]

    :returns: The cables, in the order first met.
    :rtype: list[:class:`~harness_designer.objects.object_base.ObjectBase`]
    """

    cables = {}

    for wire in wires:
        if is_shield_group_wire(wire):
            cables[id(wire.node.cable)] = wire.node.cable

    return list(cables.values())


@_check_types.do
def route_shield_group(project: "_project.Project", cable: "_objects.ObjectBase") -> bool:
    """
    Route a shielded cable again: its ring, its conductors and its pigtails.

    (User, 2026-11-12.) The shield ring of each of the cable's sleeves is put where
    it belongs (``shield_ring.auto_place``: the closest place beyond the terminals
    where it circles all of the cable's wires and no other wire passes through it;
    a hard set ring is left where the user put it), every drawn conductor of the
    cable is routed through its ring or rings (:func:`reroute_wire` does the
    crossing), shortest first, and then the shield wires (the pigtails: black
    wires) are routed to the ring's connected end.

    Without a ring (the cable has no sleeve, or no place was found) the conductors
    are routed together through one shared grid instead, so they run side by side.
    Nothing else is rerouted: the group is routed FIRST, before the wires that are
    not shielded (:func:`is_shield_group_wire`), which route around the ring.

    :param project: The project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param cable: The cable (the facade).
    :type cable: :class:`~harness_designer.objects.object_base.ObjectBase`

    :returns: ``False`` when a ring that had a place could not be placed again
              (nothing frees a place for it where the wires are now: the move that
              caused this must not be allowed, user 2026-11-12, see
              ``drag_handlers.editor_schematic.generic.Generic``); ``True``
              otherwise.
    :rtype: bool
    """

    from . import shield_ring as _shield_ring

    db_obj = cable.db_obj

    if db_obj.start_shield_splice_id is None and db_obj.stop_shield_splice_id is None:
        return True

    runs = _shield_ring.runs_of(cable)

    if not runs:
        return True

    sleeves = []
    placed = True

    for at_start in (True, False):
        sleeve = cable.shield_sleeve(at_start)

        if sleeve is not None:
            sleeves.append((at_start, sleeve))

            # a ring that has never been placed does not refuse anything (there is nothing to keep); one that had a place does
            if not _shield_ring.auto_place(project, cable, at_start, sleeve) and sleeve.db_obj.ring_size > 0.0:
                placed = False

    runs.sort(key=crow_flies_distance)

    through_ring = any(_shield_ring.ring_of(sleeve.db_obj) is not None for _at_start, sleeve in sleeves)
    frame = build_frame(project, runs) if len(runs) > 1 and not through_ring else None
    unsettled = set(runs)

    for run in runs:
        unsettled.discard(run)
        reroute_wire(project, run, skip_wires=unsettled, frame=frame)

    # the shield wires end on the ring's connected end, which may have moved
    for _at_start, sleeve in sleeves:
        for wire in sleeve.branch_wires:
            if wire.is_connected:
                reroute_wire(project, wire)

    return placed


@_check_types.do
def is_junction_wire(wire: "_wire_obj.Wire") -> bool:
    """
    Whether either end of a wire is on a terminal that has more than one wire.

    Such a terminal is a schematic-view wire junction (see
    ``objects.terminal.Terminal._make_room_for_second_wire``).

    This is used to route and settle a junction terminal's own wires FIRST in any
    same-batch multi-wire routing pass, before every other wire, so they claim
    their lanes around the junction's own (pushed-out) ``wire_position2d`` and
    everything else routes around the result, rather than a junction's own wires
    and some unrelated neighbour's wire settling in whatever order they happened to
    be given in and landing their own 90-degree turns on top of each other
    (confirmed 2026-09-22, Kevin, from a live capture: two such wires' bends
    coincided exactly). See ``drag_handlers.editor_schematic.generic.Generic``'s own
    ``_attached`` sort and ``objects_schematic.auto_arrange.auto_arrange``'s own
    wire loop, both of which sort on this first.

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :returns: ``True`` when an end is on a junction terminal.
    :rtype: bool
    """

    from ..objects import terminal as _terminal

    for sibling in (wire.start_sibling, wire.stop_sibling):
        if isinstance(sibling, _terminal.Terminal) and len(sibling.wires) > 1:
            return True

    return False


@_check_types.do
def crow_flies_distance(wire: "_wire_obj.Wire") -> float:
    """
    Straight-line distance between a wire's true start and stop 2D points.

    It is used to order a same-frame multi-wire routing batch shortest first (see
    ``drag_handlers.editor_schematic.generic.Generic``): the shortest, most
    constrained run gets first pick of the available lanes while its longer
    siblings are still unsettled (and so still excluded as obstacles for it, see
    :func:`routing._wire_segments`'s own ``skip_wires``) rather than the other way
    around.

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :returns: The distance.
    :rtype: float
    """

    start = wire.db_obj.start_position2d
    stop = wire.db_obj.stop_position2d

    return math.hypot(float(stop.x) - float(start.x),
                      float(stop.z) - float(start.z))


@_check_types.do
def wires_attached_to(obj: "_objects.ObjectBase") -> list["_wire_obj.Wire"]:
    """
    Every wire of the schematic that is directly attached to an object.

    A terminal or splice exposes ``.wires`` directly. A housing has none of its
    own, so the list is built from every seated terminal across its cavities (those
    already have correct live positions by the time this is called each drag frame:
    ``objects_schematic/housing.py``'s ``Housing._update_position`` /
    ``_update_angle`` cascade to every child first). Anything else (a bare wire
    segment or handle, dragged through its own dedicated segment-drag interaction,
    not this generic path) gives an empty list.

    :param obj: The object.
    :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`

    :returns: The wires as the schematic has them (see :func:`_schematic_wires`).
    :rtype: list[:class:`~harness_designer.objects.wire.Wire`]
    """

    from ..objects import terminal as _terminal
    from ..objects import splice as _splice
    from ..objects import housing as _housing

    if isinstance(obj, (_terminal.Terminal, _splice.Splice)):
        return _schematic_wires(_past_loops(obj.wires))

    if isinstance(obj, _housing.Housing):
        result = []
        for cavity in obj.cavities:
            terminal = cavity.terminal
            if terminal is not None:
                result.extend(terminal.wires)

        return _schematic_wires(_past_loops(result))

    return []


@_check_types.do
def _past_loops(wires: list["_wire_obj.Wire"]) -> list:
    """
    Swap each wire piece that a service loop leaves undrawn for the piece drawn.

    A terminal with a loop just behind it holds the short piece of the cut wire,
    which has no length in the schematic. The piece past the loop is the one that
    has to move and be routed. Every other wire is returned as it is.

    :param wires: Wires attached to terminals or splices.
    :type wires: list[:class:`~harness_designer.objects.wire.Wire`]

    :returns: The wires the schematic draws for them.
    :rtype: list
    """

    result = []

    for wire in wires:
        loops = [sibling for sibling in (wire.start_sibling, wire.stop_sibling)
                 if sibling is not None and sibling.is_wire_service_loop]
        drawn = []

        if loops and not wire.is_connected:
            drawn = [other for loop in loops for other in (loop.start_sibling, loop.stop_sibling)
                     if other is not None and other is not wire and other.is_connected]

        result.extend(drawn or [wire])

    return result


@_check_types.do
def _schematic_wires(wires: list["_wire_obj.Wire"]) -> list:
    """
    Convert a list of wires into the wires the schematic draws.

    An ordinary wire is itself. A lead of a cable's conductor is not drawn but the
    conductor it belongs to is (one wire between the terminals its two leads end
    on), so the lead is replaced by that conductor's
    :class:`~harness_designer.objects.cable_conductor.ConductorRun`, once, and a
    lead whose conductor is not drawn is left out.

    :param wires: The wires.
    :type wires: list[:class:`~harness_designer.objects.wire.Wire`]

    :returns: The drawn wires and conductor runs.
    :rtype: list
    """

    result = []

    for wire in wires:
        node = wire.lead_node

        if node is None:
            result.append(wire)
        elif node.run is not None and node.run not in result:
            result.append(node.run)

    return result


@_check_types.do
def _path_overlaps_rect(wire: "_wire_obj.Wire",
                        rect: tuple[float, float, float, float]) -> bool:
    """
    Whether any 2D segment of a wire's path crosses or runs inside a rectangle.

    This is a cheap bounding box check, used by :func:`sweep_for_overlaps` to pick
    the wires that need the expensive :func:`reroute_wire` / A* call, rather than
    blindly rerouting every wire in the project.

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param rect: ``(min_x, min_z, max_x, max_z)``.
    :type rect: tuple[float, float, float, float]

    :returns: ``True`` when a segment's bounding box touches the rectangle.
    :rtype: bool
    """

    min_x, min_z, max_x, max_z = rect

    for p1, p2 in wire.objschematic._segments():  # NOQA
        x1, z1 = float(p1[0]), float(p1[2])
        x2, z2 = float(p2[0]), float(p2[2])

        seg_min_x, seg_max_x = min(x1, x2), max(x1, x2)
        seg_min_z, seg_max_z = min(z1, z2), max(z1, z2)

        if seg_max_x < min_x or max_x < seg_min_x:
            continue

        if seg_max_z < min_z or max_z < seg_min_z:
            continue

        return True

    return False


@_check_types.do
def sweep_for_overlaps(project: "_project.Project",
                       moved_obj: "_objects.ObjectBase",
                       already_rerouted: list["_wire_obj.Wire"]) -> None:

    """
    Reroute the wires that an object's new footprint now intrudes on.

    Run once, on drag or rotate release: every connected wire *not* already
    live-rerouted in this operation is rerouted if its current path now comes
    within ``Config.layout.housing_spacing`` of the moved object's new footprint.
    A cheap bounding box check comes first; the real A* reroute is only for wires
    actually violated.

    The object's bounds are grown by that same margin before the check (the
    technique the router itself uses to keep a margin around an obstacle, see
    ``wire_routing.routing``'s own housing obstacle rectangle expansion), so this
    catches a wire that is now merely too CLOSE to the new footprint, not only one
    that literally crosses into it. An un-padded bounds check would silently miss
    exactly the violation this function exists to catch: confirmed 2026-09-24
    (Kevin) as a real gap, found while wiring this same sweep into the rotation
    gizmo (see ``rotation_handlers.editor_schematic.generic.Rings2D.detach``)
    alongside the drag handler that already called it.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param moved_obj: The object that was moved or rotated.
    :type moved_obj: :class:`~harness_designer.objects.object_base.ObjectBase`

    :param already_rerouted: Wires already rerouted in this operation.
    :type already_rerouted: list[:class:`~harness_designer.objects.wire.Wire`]
    """

    bounds = moved_obj.objschematic.get_bounds()
    if bounds is None:
        return

    margin = float(Config.layout.housing_spacing)
    min_x, min_z, max_x, max_z = bounds
    bounds = (min_x - margin, min_z - margin, max_x + margin, max_z + margin)

    already = set(already_rerouted)

    for wire in project.schematic_wires:
        if wire in already or not wire.is_connected:
            continue

        if _path_overlaps_rect(wire, bounds):
            reroute_wire(project, wire)
