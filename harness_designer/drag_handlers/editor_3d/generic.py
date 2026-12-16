# © 2025-2026 Kevin G. Schlosser

"""
Generic single position drag for the 3D editor.

Applies to: housing, transition, splice, wire service loops, bundle layouts,
wire layouts, anything whose entire position is the one thing a drag ever needs
to move (contrast :mod:`~.wire` and :mod:`~.bundle`, which move a specific
point or segment along a path).

Eligibility for the two cases below is decided on the object itself
(``can_drag()``, see
:class:`~harness_designer.objects.objectsvar.base_var.BaseVar`), not here:

* A bundle layout that is shared with a boot or a transition is not draggable.
* A wire layout that shares its position with a cavity, terminal or splice is
  not draggable.

Ported from :class:`~harness_designer.gl.canvas_3d.dragging.base.DragObject`
(proven, working code from before this package existed).

**Peg board length realization.** Moving any of these six, not only a bundle or
wire layout marker, changes the real ``length_mm`` (derived live from the 3D
path) of every bundle and wire anchored at whichever of the object's own 3D
points moved. Per ``BUNDLE_PLACEMENT.md`` section 6, a 3D length change must be
realized in the peg board view, so every frame :meth:`Generic.__call__` solves
every chain attached to it again (``handlers.rope_pull_handler``,
``realize_length_change`` and ``realize_3d_move``) right after the move. A
chain's own peg board start anchor never moves (nothing here drags it), but its
far end, and whatever that cascades into (another transition, a housing and so
on, see the ``rope_pull_handler`` module docstring), can move when the chain's
slack alone cannot absorb the new length.

A bundle or wire layout marker's point is an interior waypoint, found through
``PJTBundleLayout.attached_bundles`` or ``PJTWireLayout.attached_wires``. The
points of every other type are real chain anchors: a housing has one; a splice
or wire service loop has two, its start and stop; a transition has one per
branch. Moving a transition moves every branch's point by the same rigid delta,
and a bundle is anchored at a branch's own point, never at the transition's
center (confirmed missing entirely in an earlier pass, after a live report that
dragging a transition in 3D did not lengthen its attached bundle's peg board
chain). Those are found by ``realize_3d_move``'s start and stop point id scan.
Each matched chain starts its own independent cascade; unlike the single shared
resolve of a peg board drag, nothing ties separate matched chains together here.
"""

from typing import TYPE_CHECKING

from .. import editor_3d as _editor_3d
from ...handlers import rope_pull_handler as _rope_pull_handler
from ...handlers import wire_routing_handler as _wire_routing_handler
from ...geometry import point as _point
from ... import debug as _debug
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_3d import canvas_window as _canvas_window
    from ... import objects as _objects


class Generic(_editor_3d.DragHandler3D):
    """
    Single position drag that moves ``obj3d.position`` directly.

    See the module docstring.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_objects.ObjectBase", arrow_object=None):
        """
        Start the drag and open its write gesture.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas_window.CanvasWindow`

        :param target: The object being dragged.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param arrow_object: View object whose bounding box sizes the move arrows;
                             ``None`` uses the target's own. A waypoint passes the
                             wire, bundle or cable it is dragged through, because its
                             layout object has no geometry and so no box.
        :type arrow_object: :class:`~harness_designer.objects.objects_3d.base_3d.Base3D` | None
        """

        super().__init__(canvas, target)

        # What the move-arrows gizmo is sized by: the dragged object's own box, or (a waypoint, whose layout object has no
        # geometry and so no box) the wire / bundle / cable the waypoint is dragged through
        if arrow_object is None:
            arrow_object = target.obj3d

        self._arrow_object = arrow_object

        # Last object world Point used for incremental moves.
        self.last_pos = target.obj3d.position.copy()

        # Only WireServiceLoop3D needs this (see its own begin_move_session
        # docstring) -- caches its collision-candidate list for the whole
        # drag instead of rebuilding it on every one of the many position
        # updates a drag produces.
        if target.is_wire_service_loop:
            target.obj3d.begin_move_session()

        # Open the move gesture for this drag's whole lifetime (WRITE_DESIGN.md
        # section 4.12): every database write this drag triggers -- the
        # housing/transition position cascade included -- defers into each
        # table's cache instead of touching the database, until delete()
        # below closes it and the outermost close flushes once. Last
        # statement in __init__ on purpose: if anything above raised, this
        # object was never fully constructed and delete() will never be
        # called on it, so a gesture opened earlier would leak open forever.
        canvas.mainframe.project.begin_gesture()

    @_check_types.do
    def delete(self) -> None:
        """
        Finish the drag and close its write gesture.

        Runs one last real peg board reconcile, so the waypoint counts match the final
        position, ends the collision session of a wire service loop and removes the
        move arrows. The gesture is closed even if one of those raises.
        """

        try:
            # One final, real (in_progress=False) reconcile before the
            # gesture closes below -- every per-frame call from
            # __call__ ran with in_progress=True while this drag was
            # open, which pins every touched chain's own waypoint COUNT
            # at whatever it already was (repositioning only); without
            # this, that count would never catch up to what the final
            # position actually needs. Still batched into the same
            # flush as everything else, since the gesture is still open
            # here -- see _realize_pegboard_length's own comment.
            self._realize_pegboard_length(in_progress=False)

            if self.target.is_wire_service_loop:
                self.target.obj3d.end_move_session()

            super().delete()
        finally:
            # Close the gesture last, whichever way this exits -- see
            # __init__ above. A gesture that never closes would silently
            # defer every later write app-wide until something else
            # happened to close it, so this must run even if the cleanup
            # above raises.
            self.canvas.mainframe.project.end_gesture()

    @property
    @_check_types.do
    def placement_position(self) -> _point.Point | None:
        """
        The position of the dragged object.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point` or None
        """

        return self.target.obj3d.position

    @_debug.logfunc
    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:
        """
        Move the object along the locked axis and update the peg board lengths.

        :param delta: Mouse movement since the last event, in screen pixels.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Current cursor position, in screen space.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        # Lets the axis-locked move keep the dragged object under the pointer.
        self.cursor = mouse_pos

        position = self.target.obj3d.position

        delta3d = self._axis_locked_delta3d(
            position, self.last_pos, delta, self._arrow_object.aabb)
        if delta3d is None:
            return

        position += delta3d
        self.last_pos = position.copy()

        self._realize_pegboard_length()

    @_check_types.do
    def _realize_pegboard_length(self, in_progress: bool | None = None) -> None:
        """
        Realize in the peg board view the length changes the move caused.

        See "Peg board length realization" in the module docstring. A target type not
        listed there is left alone.

        :param in_progress: Explicit override for this call. Every per frame call
                            leaves it ``None``, which derives it from whether a write
                            gesture is open; that is cheap and keeps each chain's
                            waypoint count. :meth:`delete` passes ``False`` to force the
                            count correcting reconcile once, while the gesture is still
                            open so it joins the same flush.
        :type in_progress: bool | None
        """

        target = self.target
        mainframe = self.canvas.mainframe
        ptables = mainframe.project.ptables

        if in_progress is None:
            in_progress = ptables.gesture_depth > 0

        if target.is_bundle_layout:
            layout_point_id = target.db_obj.position3d_id

            for bundle_db_obj in target.db_obj.attached_bundles:
                _rope_pull_handler.realize_length_change(
                    mainframe, bundle_db_obj, in_progress=in_progress)

                # This waypoint moving changes the bundle's own SHAPE, not
                # just its length -- if it's the waypoint nearest an end
                # (first/last in the bundle's own list), that end's own
                # outward tangent can have changed too, so any guard
                # there needs repositioning, not just translating (user,
                # 2026-10-10: bundle waypoint drags are one of the cases
                # that change a stub's direction, not only its position).
                waypoints = bundle_db_obj.waypoints3d
                if waypoints:
                    if waypoints[0].db_id == layout_point_id:
                        _wire_routing_handler.reposition_guards_for_bundle_end(
                            ptables, bundle_db_obj, bundle_db_obj.start_position3d, '3d')
                    if waypoints[-1].db_id == layout_point_id:
                        _wire_routing_handler.reposition_guards_for_bundle_end(
                            ptables, bundle_db_obj, bundle_db_obj.stop_position3d, '3d')
            return

        if target.is_wire_layout:
            for wire_db_obj in target.db_obj.attached_wires:
                _rope_pull_handler.realize_length_change(
                    mainframe, wire_db_obj, in_progress=in_progress)
            return

        if target.is_housing:
            point_ids = [target.db_obj.position3d_id]
        elif target.is_transition:
            point_ids = []
            for branch in target.db_obj.branches:
                point_id = branch.position3d_id
                point_ids.append(point_id)

                # A branch moves rigidly with its own transition, but a
                # bundle plugged into it is anchored ONLY at this one
                # point -- the rest of the bundle (and its guard at the
                # OTHER end) does not move with the transition, so this
                # end's own outward tangent can change even though the
                # far end's does not (user, 2026-10-10: the bundle's own
                # end points being draggable -- via whatever moves
                # them, here a dragged transition -- is the other case
                # that needs a guard reposition, not just a translation).
                if point_id is None:
                    continue

                bundle_db_obj = branch.bundle
                if bundle_db_obj is None:
                    continue

                is_start = bundle_db_obj.start_position3d_id == point_id
                end_position = (
                    bundle_db_obj.start_position3d if is_start else bundle_db_obj.stop_position3d)
                _wire_routing_handler.reposition_guards_for_bundle_end(
                    ptables, bundle_db_obj, end_position, '3d')
        elif target.is_splice or target.is_wire_service_loop:
            point_ids = [target.db_obj.start_position3d_id, target.db_obj.stop_position3d_id]
        else:
            return

        _rope_pull_handler.realize_3d_move(
            mainframe, [point_id for point_id in point_ids if point_id is not None],
            in_progress=in_progress)
