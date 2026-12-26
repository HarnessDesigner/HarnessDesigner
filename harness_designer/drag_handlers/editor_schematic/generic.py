# © 2025-2026 Kevin G. Schlosser

"""Generic locked-X/Z drag for the Schematic Editor.

Applies to: housing, terminal, splice -- anything whose entire position
is the one thing a drag ever needs to move (no per-segment/rope
mechanics, unlike wire -- see :mod:`~.wire`).

No directional-arrows gizmo, no axis lock, no length-budget clamp
(unlike the peg board) -- the camera's locked top-down orthographic
projection already maps the cursor to an unambiguous world X/Z
position, and a schematic wire's own path is entirely auto-routed
around whatever it connects to rather than a fixed-length physical run.

Every wire directly attached to the dragged object (see
``wire_routing.reroute.wires_attached_to``) is live-rerouted
on every move -- exactly the "live drag rerouting" use case that
module's own docstring already names as its reason for existing. On
release, :func:`~...wire_routing.reroute.sweep_for_overlaps` catches any other
wire elsewhere in the project left crossing the object's new footprint.

Routed shortest-crow-flies-distance first, one at a time, each pass
excluding whichever siblings haven't been routed yet THIS pass (see
``wire_routing.reroute.reroute_wire``'s own ``skip_wires``) from the
"don't run too close to another wire" check -- an unsettled sibling's
current path is stale (it's about to be recomputed itself, possibly a
frame later in the same drag), so treating it as a hard obstacle only
makes a wire dodge a position that's already changing, and can make two
siblings chase each other's stale path back and forth every frame
instead of ever settling.
"""

from typing import TYPE_CHECKING

import cProfile
import io
import pstats
import time

from .. import editor_schematic as _editor_schematic
from ...wire_routing import reroute as _wire_reroute
from ...geometry import point as _point
from ... import debug as _debug
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_schematic import canvas_window as _canvas_window
    from ... import objects as _objects
    from ...objects import project as _project
    from ...objects import wire as _wire_obj
    from ...objects.objects_schematic import base_schematic as _base_schematic


# Set True to print where every mouse move of a drag spends its time: the
# housing move itself (this includes the database writes and the callbacks
# that redraw the terminals), following, and routing. Off by default -- the
# timers are a few perf_counter calls, but the print is not free.
_TIMING = False

# Set True to profile the drag events themselves: it prints the busiest
# functions (by their own time, then including what they call) when you let go
# of the mouse -- or sooner, every _PROFILE_EVENTS mouse moves -- and starts
# over. For finding out WHAT inside a slow move is slow; much heavier than
# _TIMING, so leave it off otherwise.
_PROFILE = False
_PROFILE_EVENTS = 12
_profile = {'stats': None, 'count': 0}


@_check_types.do
def _profile_report() -> None:
    """
    Print the profile gathered over the drag events and start over.

    Prints the busiest functions by their own time and then by cumulative time. Does
    nothing when no profile has been gathered.
    """

    stats = _profile['stats']
    if stats is None:
        return

    stream = io.StringIO()
    stats.stream = stream
    stats.strip_dirs().sort_stats('tottime').print_stats(30)
    stats.sort_stats('cumulative').print_stats(30)
    print(f'---- profile of {_profile["count"]} drag events ----')
    print(stream.getvalue())

    _profile['stats'] = None
    _profile['count'] = 0


@_check_types.do
def _profile_event(profiler: cProfile.Profile) -> None:
    """
    Add one drag event's profile to the running total.

    Prints the report once ``_PROFILE_EVENTS`` events have been collected.

    :param profiler: The stopped profiler of the event.
    :type profiler: :class:`cProfile.Profile`
    """

    if _profile['stats'] is None:
        _profile['stats'] = pstats.Stats(profiler)
    else:
        _profile['stats'].add(profiler)

    _profile['count'] += 1
    if _profile['count'] >= _PROFILE_EVENTS:
        _profile_report()


class Generic(_editor_schematic.DragHandlerSchematic):
    """
    Locked-X/Z drag of a housing, terminal or splice in the schematic.

    Every wire attached to the dragged object is rerouted live on every move; see the
    module docstring.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_objects.ObjectBase",
                 grab_pos: _point.Point | None = None):
        """
        Arm the drag and work out which wires it will affect.

        The attached wires are resolved once here, not per move, since what is attached
        does not change during a drag. They are sorted so that the wires of a shielded
        cable come first (they run side by side close to the housing and the rest route
        around them), then junction wires (they have to claim their lanes around the
        pushed-out attach point before anything else routes near it), then shortest
        crow-flies distance first, as a short run is the more constrained one.

        Finally opens the project's move gesture: every write the drag triggers is
        deferred into the table caches until :meth:`delete` closes it. Opening the
        gesture is the last statement on purpose.

        :param canvas: The schematic canvas window the drag happens on.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas_window.CanvasWindow`

        :param target: The object being dragged.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param grab_pos: Mouse position the drag was started at. The object keeps its place
                         under the pointer from there; without it, its position follows the pointer.
        :type grab_pos: :class:`~harness_designer.geometry.point.Point` | None
        """

        super().__init__(canvas, target)

        # from the pointer to the object's position, which is not where a resized object was grabbed
        self._grab_x = 0.0
        self._grab_z = 0.0

        if grab_pos is not None:
            grabbed = self._world_xz(grab_pos)
            position = target.objschematic.position
            self._grab_x = float(position.x) - float(grabbed.x)
            self._grab_z = float(position.z) - float(grabbed.z)

        self._deadlocked = False

        # Resolved once at drag-arm, not per move -- same discipline
        # DragHandlerPegboard's own touching_budgets cache uses, and for
        # the same reason: what's attached doesn't change mid-drag, only
        # its routed path does.
        #
        # Sorted the wires of a shielded cable first (``wire_routing.reroute.is_shield_group_wire``: they have to run side by side
        # close to the housing, and the rest route around them), then junction wires (see ``wire_routing.reroute.
        # is_junction_wire``'s own docstring -- a wire-junction terminal's
        # own wires need to claim their lanes around its pushed-out
        # attach point before anyone else routes near it), then, within
        # each of those two groups, shortest-crow-flies-distance first: a
        # short run is the more constrained one (less room to route around
        # a conflict), so it gets first pick of the available lanes each
        # frame while its longer siblings are still unsettled -- see
        # __call__.
        self._attached = sorted(
            _wire_reroute.wires_attached_to(target),
            key=lambda w: (not _wire_reroute.is_shield_group_wire(w), not _wire_reroute.is_junction_wire(w),
                           _wire_reroute.crow_flies_distance(w)))

        # the wires of shielded cables are routed through their rings as a group, first; everything else as a batch
        self._plain = [w for w in self._attached if not _wire_reroute.is_shield_group_wire(w)]
        self._shield_cables = _wire_reroute.shield_cables(self._attached)

        # Open the move gesture for this drag's whole lifetime (WRITE_DESIGN.md
        # section 4.12): every write this drag triggers -- the housing/
        # transition position cascade, and any nested wire-reroute
        # apply_shifts call from follow_moved/_route below -- defers into
        # each table's cache instead of touching the database, until
        # delete() closes it and the outermost close flushes once. Last
        # statement in __init__ on purpose -- see editor_3d/generic.py's
        # identical note.
        canvas.mainframe.project.begin_gesture()

    @property
    @_check_types.do
    def placement_position(self) -> _point.Point | None:
        """
        The position of the dragged object.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point` or None
        """

        return self.target.objschematic.position

    @_debug.logfunc
    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:  # NOQA -- delta unused, the locked ortho camera gives an absolute world position directly
        """
        Handle one mouse move of the drag.

        The GL context is entered once around the whole move. Many of the callbacks that
        react to a position change enter it themselves, and the context is reference
        counted, so holding it here turns all of those into cheap checks. Also profiles
        the event when ``_PROFILE`` is set.

        :param delta: Unused; the locked orthographic camera gives an absolute world
                      position directly.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: The current screen-space cursor position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        objschematic = self.target.objschematic

        profiler = None
        if _PROFILE:
            profiler = cProfile.Profile()
            profiler.enable()

        t_begin = time.perf_counter()

        try:
            # ONE entry into the GL context for the whole move. Nearly every
            # object that reacts to a position change (the housing, each of its
            # terminals and cavities, the handle on each moved waypoint) does
            # ``with self.editor.context:`` in its callback, and each outermost
            # entry is a makeCurrent()/doneCurrent() pair on the widget. The
            # context nests (it is reference counted, and an entry made while
            # it is already current only re-checks), so holding it here turns
            # all of those into cheap checks.
            with objschematic.editor.context:
                t_context = time.perf_counter()
                self._event(objschematic, mouse_pos, t_begin, t_context)
        finally:
            if profiler is not None:
                profiler.disable()
                _profile_event(profiler)

    @_check_types.do
    def _event(self, objschematic: "_base_schematic.BaseSchematic", mouse_pos: _point.Point,
               t_begin: float, t_context: float) -> None:
        """
        Move the object to the cursor and update the wires attached to it.

        The shielded cables are routed again first; if a shield ring then has no place,
        the object is moved back and the frame is abandoned. Other attached wires simply
        follow where their existing path allows, and only those that cannot are routed
        again. If that leaves a wire with no legal lane, the whole batch is re-nested.

        :param objschematic: Schematic view object of the dragged object.
        :type objschematic: :class:`~harness_designer.objects.objects_schematic.base_schematic.BaseSchematic`

        :param mouse_pos: The current screen-space cursor position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param t_begin: ``time.perf_counter()`` when the event began, for the timing
                        print.
        :type t_begin: float

        :param t_context: ``time.perf_counter()`` once the GL context was entered.
        :type t_context: float
        """

        world_pos = self._world_xz(mouse_pos)
        current = objschematic.position
        world_delta = _point.Point(
            float(world_pos.x) + self._grab_x - float(current.x), 0.0,
            float(world_pos.z) + self._grab_z - float(current.z))

        t_start = time.perf_counter()
        objschematic.drag(world_delta)
        t_drag = time.perf_counter()

        project = self.canvas.mainframe.project

        # A route is worth keeping until it collides: wires whose end moved with
        # the housing just FOLLOW it where their existing path can, and only the
        # ones that can't get a new route.
        #
        #
        # The wires of a shielded cable are not followed: the cable is routed again as a whole FIRST (``route_shield_group``: its shield
        # rings are placed again, unless the user hard set them, pushed away from the housing far enough for the wires between the
        # cable's to get out, and its wires are routed through them), before the rest, which route around the ring (user, 2026-11-12).
        if not self._route_shield_cables(project):
            # No place for a shield ring where the wires now are (user, 2026-11-12): the move is not allowed. The object goes back
            # to where it was and the cable is routed as it was; the next frame tries again from the mouse's new position.
            objschematic.drag(_point.Point(-float(world_delta.x), 0.0, -float(world_delta.z)))
            self._route_shield_cables(project)
            return

        remaining = _wire_reroute.follow_moved(
            project, self.target, self._plain, (float(world_delta.x), float(world_delta.z)))

        t_follow = time.perf_counter()

        self._route(project, remaining)

        renested = False
        if self._deadlocked:
            # A wire that had to be re-routed found no legal lane between the
            # wires that followed: a real collision, so re-nest the whole bundle.
            renested = True
            self._route(project, self._plain)

        if _TIMING:
            t_end = time.perf_counter()
            print(f'drag event: context {1000 * (t_context - t_begin):6.1f} ms | '
                  f'move {1000 * (t_drag - t_start):6.1f} ms | follow {1000 * (t_follow - t_drag):6.1f} ms | '
                  f'route {1000 * (t_end - t_follow):6.1f} ms ({len(remaining)} of {len(self._attached)} wires'
                  f'{", re-nested" if renested else ""}) | total {1000 * (t_end - t_begin):6.1f} ms')

    @_check_types.do
    def _route(self, project: "_project.Project", wires: list["_wire_obj.Wire"]) -> None:
        """
        Reroute a batch of wires, one at a time, in the given order.

        One routing frame is built for the whole batch. A wire not yet routed in this
        pass stays out of the way of the one being routed (only its fixed exit stubs
        count), and each routed wire becomes an obstacle for the next. The attached wires
        that are not in the batch are the ones to run alongside. Also records whether the
        frame had to relax a rule while the batch was only part of the plain wires, which
        makes :meth:`_event` re-nest them all.

        :param project: The project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param wires: The wires to route, in routing order.
        :type wires: list[:class:`~harness_designer.objects.wire.Wire`]
        """

        # One grid for the whole batch, built once (see RoutingFrame). Every
        # wire in it not yet routed THIS pass stays out of the way of whichever
        # one IS being routed (only its fixed exit stubs count), and each one
        # settled becomes a real obstacle for the next -- the frame tracks that
        # split itself; skip_wires is only for the no-frame fallback.
        # The wires attached to the dragged object that are NOT being routed
        # (they followed it) are the ones to run alongside.
        routed = set(wires)
        siblings = [wire for wire in self._attached if wire not in routed]
        frame = _wire_reroute.build_frame(project, wires, siblings)

        unsettled = set(wires)
        for wire in wires:
            unsettled.discard(wire)
            _wire_reroute.reroute_wire(project, wire, skip_wires=unsettled, frame=frame)

        self._deadlocked = frame is not None and bool(frame.relaxed) and len(wires) < len(self._plain)

    @_check_types.do
    def _route_shield_cables(self, project: "_project.Project") -> bool:
        """
        Route every affected shielded cable again.

        Applies ``reroute.route_shield_group`` to each shielded cable that has a wire on
        the dragged object. All of them are routed even after one has failed.

        :param project: The project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :returns: ``False`` when a shield ring of one of them found no place, in which
                  case the drag has to be refused.
        :rtype: bool
        """

        placed = True

        for cable in self._shield_cables:
            if not _wire_reroute.route_shield_group(project, cable):
                placed = False

        return placed

    @_check_types.do
    def delete(self) -> None:
        """
        Finish the drag.

        Prints any remaining profile, sweeps for other wires left crossing the object's
        new footprint, and closes the move gesture. The gesture is closed even if the
        cleanup raises, because a gesture left open would defer every later write
        app-wide.
        """

        project = self.canvas.mainframe.project

        try:
            # Mouse released: report whatever the profiler gathered this drag.
            _profile_report()

            _wire_reroute.sweep_for_overlaps(project, self.target, self._attached)
            super().delete()
        finally:
            # Close the gesture last, whichever way this exits -- see
            # __init__ above. A gesture that never closes would silently
            # defer every later write app-wide until something else
            # happened to close it, so this must run even if the cleanup
            # above raises.
            project.end_gesture()
