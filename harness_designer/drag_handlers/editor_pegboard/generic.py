# © 2025-2026 Kevin G. Schlosser

"""Generic locked-X/Z drag for the Peg Board Editor.

Applies to: transitions, housings, wire layouts, bundle layouts, and
terminals (not in a cavity) -- anything whose entire position is the one
thing a drag ever needs to move (no per-segment/rope mechanics, unlike
wire/bundle -- see :mod:`~.wire`/:mod:`~.bundle`).

No directional-arrows gizmo, no axis lock (see the package's own
``__init__`` docstring) -- the camera's locked top-down orthographic
projection already maps the cursor to an unambiguous world X/Z position
every frame.

**Movement is gated by the rope-pull solver** (``handlers.
rope_pull_handler.resolve_rigid_move``, see its own module docstring for
the full design), not the older per-edge length-budget clamp
(:meth:`~harness_designer.drag_handlers.editor_pegboard.
DragHandlerPegboard._apply_local_clamp`) -- this handler bypasses that
entirely (see :meth:`Generic.__init__`), since this object's own peg-board
point id is exactly what a wire/bundle's start/stop anchor OR an
interior ``BundleLayout``/``WireLayout`` waypoint IS (there is no
separate "drag the end" object, see ``BUNDLE_PLACEMENT.md`` section 6's
own implementation notes). Every touching chain must accept the SAME
candidate fraction of the drag's own full delta before anything moves at
that fraction -- see :func:`resolve_rigid_move`'s own docstring for why
this is resolved as a line from the drag's fixed starting point(s)
rather than a per-frame hard refuse (revised 2026-10-01 after a live
"stuck transition" report).

**:meth:`Generic.__init__` caches every real peg-board point this drag
could ever move, each at its OWN position when the drag began.**
:func:`resolve_rigid_move` must measure its candidate fraction from a
FIXED starting point every frame, never a "current" position re-derived
each call -- re-deriving it was exactly what caused the dragged object
to get stuck exactly where the last accepted frame left it (the next
frame's delta was computed against that now-stale position instead of
the drag's own real start). This object's own point (``point3d_id``
below, despite the name -- see
``objects_pegboard.transition.Transition.__init__``) is cached alongside,
for a Transition, every branch's own peg-board point -- a bundle is
never anchored at a transition's own CENTER point, only at one of its
BRANCHES, each with its own separate peg-board point that moves by the
exact same rigid delta the center does. :meth:`Generic.__call__` computes
one ``full_delta`` (current mouse target minus the CENTER's cached
start) and hands every cached point -- center and every branch alike --
to :func:`~harness_designer.handlers.rope_pull_handler.resolve_rigid_move`
together, since they all move by that same delta at once -- confirmed
necessary after a live report that dragging a transition in the
peg-board view wasn't being constrained by its attached bundle's length
at all (it was only ever checking the center point, which no bundle
references).
"""

from typing import TYPE_CHECKING

import os
import time

from .. import editor_pegboard as _editor_pegboard
from .. import base as _base
from ...handlers import rope_pull_handler as _rope_pull_handler
from ...geometry import point as _point
from ... import debug as _debug
from ... import check_types as _check_types
from ...utils import paths as _paths


if TYPE_CHECKING:
    from ...gl.canvas_pegboard import canvas_window as _canvas_window
    from ... import objects as _objects


@_check_types.do
def _write_profile_report() -> None:
    """
    Write the profile captured during one drag gesture to a file.

    Ends :mod:`debug` capture (:func:`debug.end_capture` also prints it) and writes
    the text to a timestamped ``rope_pull_profile_*.txt`` file in the appdata
    ``log`` directory, the same convention as :mod:`crash_dump`'s own dumps. Every
    failure is swallowed: a broken profile dump must never break the drag's own
    teardown (see :mod:`crash_dump.entrypoints` for the same reasoning).
    """

    try:
        text = _debug.end_capture()
    except Exception:  # NOQA -- a broken diagnostic must never mask the real teardown
        return

    try:
        log_dir = os.path.join(_paths.get_appdata(), 'log')
        os.makedirs(log_dir, exist_ok=True)
        stamp = time.strftime('%Y%m%d_%H%M%S')
        path = os.path.join(log_dir, f'rope_pull_profile_{stamp}.txt')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
    except Exception:  # NOQA -- same
        pass


class Generic(_editor_pegboard.DragHandlerPegboard):
    """
    Locked-X/Z drag of an object that is positioned by a single peg-board point.

    Used for transitions, housings, wire layouts, bundle layouts and free
    terminals. Movement is gated by the rope-pull solver; see the module docstring.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_objects.ObjectBase"):
        """
        Arm the drag and cache where every affected point starts.

        Every real peg-board point this drag could ever move is cached at its OWN
        position when the drag begins, and is never re-derived from a "current" position
        on a later frame:

        * the object's own point;
        * each branch point, for a transition;
        * the attach point, for a terminal (the wires and bundles plug in there, off the
          terminal's center);
        * the attach point of every seated terminal, for a housing. Nothing is attached
          to a housing's own point, so without these the solver sees no chains and does
          not constrain the move at all. The housing's own cascade moves these points;
          they are listed only so the solver can clamp the move.

        Starts :mod:`debug` capture when duration logging is enabled, then opens the
        project's move gesture, which :meth:`delete` closes. Opening the gesture is the
        last statement on purpose.

        :param canvas: The peg-board canvas window the drag happens on.
        :type canvas: :class:`~harness_designer.gl.canvas_pegboard.canvas_window.CanvasWindow`

        :param target: The object being dragged.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        _base.DragHandlerBase.__init__(self, canvas, target)

        # Every real peg-board point this drag could ever move, each at ITS
        # OWN position right now (the drag's start). Never re-derived from a
        # "current" position on a later frame.
        objpegboard = target.objpegboard
        point_id = objpegboard.point3d_id

        self._point_starts: list[tuple[bytes, _point.Point]] = []
        self._attach_live: _point.Point | None = None
        if point_id is not None:
            self._point_starts.append((point_id, objpegboard.position.copy()))

            if target.is_transition:
                for branch in target.db_obj.branches:
                    branch_point_id = branch.position_pegboard_id
                    if branch_point_id is not None:
                        self._point_starts.append(
                            (branch_point_id, branch.position_pegboard.copy()))

            # A terminal's wires/bundles plug in at its attach point, which sits
            # off the terminal's own center. It moves with the drag, so the
            # attached chain's length is measured from where it really is.
            if target.is_terminal:
                attach_id = target.db_obj.attach_position_pegboard_id_raw
                if attach_id is not None:
                    attach_live = target.db_obj.attach_position_pegboard
                    self._point_starts.append((attach_id, attach_live.copy()))
                    self._attach_live = attach_live

            # A housing's own structural point has nothing attached to it
            # directly -- every wire/bundle anchors at one of its seated
            # terminals' own attach points instead (PJTHousing.
            # _update_position_pegboard already rigidly carries those
            # along, unprompted, the moment this drag moves the housing's
            # own point -- see that method's own docstring). Without this,
            # resolve_rigid_move below never sees any of those chains at
            # all (it only ever checked the housing's own bare point,
            # which nothing references), so it always returns t=1.0 and
            # the housing drags the full raw delta regardless of what's
            # actually attached -- confirmed live, 2026-10-12: a wire
            # stretches straight past its real length instead of pulling
            # the far end, and shrinking the gap never bows slack back in,
            # because the rigid cascade runs with no constraint on it at
            # all. No separate post-hoc move is needed here the way the
            # terminal branch above needs self._attach_live -- the housing's
            # own cascade already moves every one of these points for us;
            # this only has to let resolve_rigid_move see them so it can
            # clamp the housing's own delta in the first place.
            if target.is_housing:
                for cavity in target.db_obj.cavities:
                    terminal = cavity.terminal if cavity is not None else None
                    if terminal is None:
                        continue

                    attach_id = terminal.attach_position_pegboard_id_raw
                    if attach_id is not None:
                        self._point_starts.append(
                            (attach_id, terminal.attach_position_pegboard.copy()))

        # The slack this grab found: with the rope pull on the drag goes no further than taking it out
        self._pull_stop = _rope_pull_handler.PullStop(set())
        if self._point_starts and _rope_pull_handler.is_enabled():
            self._pull_stop = _rope_pull_handler.pull_stop(canvas.mainframe, self._point_starts)

        # Profiling: see the module's debug.logfunc-decorated functions in
        # rope_pull_handler.py. Gated on the same config flag that controls
        # whether those are even wrapped (see debug.py's own module
        # docstring) -- off by default, so this costs nothing in normal use.
        # Started here rather than in __call__ so the very first frame's
        # resolve is captured too, not just subsequent ones.
        if _debug.Config.log_duration:
            _debug.begin_capture()

        # Open the move gesture for this drag's whole lifetime -- see
        # editor_3d/generic.py Generic.__init__ for the same hook, and
        # WRITE_DESIGN.md section 4.12. Closed in delete() below (this
        # class has no delete() override today, so one is added here
        # purely to close the gesture -- DragHandlerPegboard/DragHandlerBase
        # don't define their own delete(), so there's nothing else to do
        # on the way out but call super().delete() for form). Last
        # statement in __init__ on purpose -- see editor_3d/generic.py's
        # identical note.
        canvas.mainframe.project.begin_gesture()

    @property
    @_check_types.do
    def behind(self) -> bool:
        """
        Whether the drag still has some of the mouse's way to go.

        :returns: ``True`` after a step of a long push.
        :rtype: bool
        """

        return self._pull_stop.behind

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
        The position of the dragged object.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point` or None
        """

        return self.target.objpegboard.position

    @_debug.logfunc
    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:  # NOQA -- delta unused, the locked ortho camera gives an absolute world position directly
        """
        Move the dragged object to the cursor, as far as the attached chains allow.

        The cursor is turned into a world X/Z position and the move is measured from the
        drag's fixed starting point. With the rope pull enabled the solver gives the
        reachable fraction of that move; otherwise its local (non-cascading) form gives
        the allowed displacement. A terminal's attach point is moved by the same amount
        as the terminal.

        :param delta: Unused; the locked orthographic camera gives an absolute world
                      position directly.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: The current screen-space cursor position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        objpegboard = self.target.objpegboard

        world_pos = self.canvas.camera.screen_to_world(mouse_pos)
        target_pos = _point.Point(float(world_pos.x), 0.0, float(world_pos.z))

        if self._point_starts:
            center_start = self._point_starts[0][1]
            full_delta = (
                float(target_pos.x) - float(center_start.x),
                float(target_pos.z) - float(center_start.z))

            if _rope_pull_handler.is_enabled():
                displacement = _rope_pull_handler.resolve_rigid_move(
                    self.canvas.mainframe, self._point_starts, full_delta, self._pull_stop)
            else:
                displacement = _rope_pull_handler.resolve_local_move(
                    self.canvas.mainframe, self._point_starts, full_delta)

            target_pos = _point.Point(
                float(center_start.x) + displacement[0], 0.0,
                float(center_start.z) + displacement[1])

        current = objpegboard.position
        world_delta = _point.Point(
            float(target_pos.x) - float(current.x), 0.0,
            float(target_pos.z) - float(current.z))

        objpegboard.drag(world_delta)

        if self._attach_live is not None:
            _, center_start = self._point_starts[0]
            _, attach_start = self._point_starts[1]
            attach_x = float(attach_start.x) + float(target_pos.x) - float(center_start.x)
            attach_z = float(attach_start.z) + float(target_pos.z) - float(center_start.z)
            attach_now = self._attach_live
            attach_now += _point.Point(
                attach_x - float(attach_now.x), 0.0, attach_z - float(attach_now.z))

    @_check_types.do
    def delete(self) -> None:
        """
        End the drag and close the move gesture.

        The gesture is closed even if the base teardown raises, because a gesture left
        open would defer every later write app-wide. Also writes the profile report when
        duration logging is enabled.
        """

        try:
            super().delete()
        finally:
            # Close the gesture opened in __init__ -- see that method's
            # comment. Must run even if super().delete() raises, or the
            # gesture would silently stay open and defer every later write
            # app-wide until something else happened to close it.
            self.canvas.mainframe.project.end_gesture()

            # Mirror the begin_capture() in __init__ -- see that call's
            # comment.
            if _debug.Config.log_duration:
                _write_profile_report()
