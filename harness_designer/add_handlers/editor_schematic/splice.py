# © 2025-2026 Kevin G. Schlosser

"""Wire-snapping splice placement for the schematic editor.

Per explicit direction: the actual wire-fork cut still goes through the
wire's own 3D geometry (``handlers.wire_topology.split_wire_at_point``,
the same call ``add_handlers.editor_3d.splice`` uses -- that function
only ever accepts a 3D cut position, and extending it to a genuinely
2D-native cut wasn't wanted for this pass). The schematic-side click is
mapped onto the wire's 3D chord by fractional arc-length: :func:`
closest_point_on_wire_2d` finds where the cursor landed along the
wire's full 2D polyline (0.0 at the true start, 1.0 at the true stop,
walking through every waypoint in between) and that same fraction is
used to interpolate a point on the *3D* straight line between the
wire's own 3D start/stop (interior 3D waypoints, if any, are not
accounted for -- an acceptable simplification here, matching this
mechanism's own already-established "no independent 2D geometry to go
by" fallback for a freshly split wire's own 2D endpoint -- see
``split_wire_at_point``'s own docstring). The splice's own rendered 2D
position is the real clicked point, not reinterpolated from the
fraction.
"""

import math
from typing import TYPE_CHECKING, Union as _Union

import numpy as np

from ...gl.canvas_base import interaction as _interaction
from ...gl import object_picker as _object_picker
from ...geometry import point as _point
from ...handlers import splice_handler as _splice_handler
from ...handlers import wire_topology as _wire_topology
from ...objects import wire as _wire
from .. import base as _base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_schematic import canvas as _canvas
    from ... import objects as _objects
    from ...gl import materials as _materials
    from ...database.global_db import splice as _glb_splice
    from ...objects.objects_schematic import base_schematic as _base_schematic


@_check_types.do
def closest_point_on_wire_2d(
    wire: _wire.Wire, world_x: float, world_z: float
) -> tuple[float, tuple[float, float]]:
    """
    Find the point of a wire's schematic path closest to a position.

    The whole polyline is searched, from the true start through every waypoint
    to the true stop.

    :param wire: The wire to search.
    :type wire:  :class:`~harness_designer.objects.wire.Wire`

    :param world_x: X coordinate of the position.
    :type world_x:  float

    :param world_z: Z coordinate of the position.
    :type world_z:  float

    :returns: ``(t, (px, pz))`` where *t* is the fractional arc-length position
              along the whole path (0.0 at the true start, 1.0 at the true
              stop) and ``(px, pz)`` is the closest point itself.
    :rtype: tuple[float, tuple[float, float]]
    """

    objschematic = wire.objschematic
    waypoints = list(wire.db_obj.waypoints2d)

    points = [objschematic._p1] + [wp.point for wp in waypoints] + [objschematic._p2]  # NOQA
    positions = [(float(p.x), float(p.z)) for p in points]

    seg_lengths = []
    total = 0.0
    for i in range(len(positions) - 1):
        ax, az = positions[i]
        bx, bz = positions[i + 1]
        length = math.hypot(bx - ax, bz - az)
        seg_lengths.append(length)
        total += length

    if total < 1e-9:
        return 0.0, positions[0]

    best_dist = math.inf
    best_t = 0.0
    best_point = positions[0]
    cum = 0.0

    for i, length in enumerate(seg_lengths):
        ax, az = positions[i]
        bx, bz = positions[i + 1]

        if length < 1e-9:
            frac = 0.0
        else:
            frac = max(0.0, min(1.0, (
                (world_x - ax) * (bx - ax) + (world_z - az) * (bz - az)) / (length * length)))

        px, pz = ax + frac * (bx - ax), az + frac * (bz - az)
        dist = math.hypot(world_x - px, world_z - pz)

        if dist < best_dist:
            best_dist = dist
            best_t = (cum + frac * length) / total
            best_point = (px, pz)

        cum += length

    return best_t, best_point


class Splice(_base.AddHandlerBase):
    """
    Placement session that drops a splice onto a wire in the schematic.

    A hidden or visible preview splice follows the mouse along a wire the splice
    part fits. A left click cuts that wire and wires the two halves into the
    splice.
    """

    @_check_types.do
    def __init__(
        self, canvas: "_canvas.Canvas", target: "_objects.ObjectBase", part_id: bytes,
        part: "_glb_splice.Splice", preview_material: "_materials.GLMaterial",
        compat_material: "_materials.GLMaterial"
    ):
        """
        Bind the session to its preview splice and the chosen part.

        :param canvas: Schematic canvas the session runs on.
        :type canvas:  :class:`~harness_designer.gl.canvas_schematic.canvas.Canvas`

        :param target: The preview splice.
        :type target:  :class:`~harness_designer.objects.object_base.ObjectBase`

        :param part_id: Database id of the global splice part.
        :type part_id:  bytes

        :param part: The global splice part.
        :type part:  :class:`~harness_designer.database.global_db.splice.Splice`

        :param preview_material: Material the preview splice is shown with.
        :type preview_material:  :class:`~harness_designer.gl.materials.GLMaterial`

        :param compat_material: Highlight material for compatible wires; stored, not
                                used by this class itself.
        :type compat_material:  :class:`~harness_designer.gl.materials.GLMaterial`
        """

        super().__init__(canvas, target)

        self.mainframe = canvas.mainframe
        self.camera = canvas.camera

        self._part_id = part_id
        self._part = part
        self._preview_material = preview_material
        self._compat_material = compat_material
        self._snapped_wire = None
        self._finalized = False

    @property
    @_check_types.do
    def is_finished(self) -> bool:
        """
        Whether the session has been committed or cancelled.

        :returns: True once the session no longer accepts events.
        :rtype: bool
        """

        return self._finalized

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_schematic.BaseSchematic":
        """
        Return the schematic view object of a wrapper object.

        :param obj: Wrapper object.
        :type obj:  :class:`~harness_designer.objects.object_base.ObjectBase`

        :returns: The schematic view object of *obj*.
        :rtype: :class:`~harness_designer.objects.objects_schematic.base_schematic.BaseSchematic`
        """

        return obj.objschematic

    @property
    @_check_types.do
    def placement_position(self) -> _point.Point | None:
        """
        The point on the wire the splice is snapped to.

        :returns: The point, or ``None`` while it is over no wire.
        :rtype: :class:`~harness_designer.geometry.point.Point` or None
        """

        if self.target is None or self._snapped_wire is None:
            return None

        return self.target.db_obj.position2d

    @_check_types.do
    def __call__(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction,
        clicked_object: _Union["_objects.ObjectBase", None]
    ) -> bool:
        """
        Handle one mouse event of the placement session.

        A move updates the preview, a left click without drag places the splice and
        a cancel event removes the preview.

        :param last_pos: Previous mouse position; not used.
        :type last_pos:  :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Current mouse position on the canvas.
        :type current_pos:  :class:`~harness_designer.geometry.point.Point`

        :param had_motion: True if the mouse was dragged since the button went down;
                           such a release does not place anything.
        :type had_motion:  bool

        :param interaction_type: The kind of mouse event.
        :type interaction_type:  :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse as picked by the canvas; not
                               used, the session does its own picking.
        :type clicked_object:  :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: True if the session consumed the event.
        :rtype: bool
        """

        if self._finalized:
            return False

        if interaction_type is _interaction.MouseInteraction.CANCEL:
            self._finalized = True
            self.cancel()
            return True

        if interaction_type is _interaction.MouseInteraction.MOVE:
            self.hover(current_pos)
            return True

        if interaction_type is _interaction.MouseInteraction.LEFT_UP and not had_motion:
            self._finalize(current_pos)
            return True

        return False

    @_check_types.do
    def hover(self, mouse_pos: _point.Point) -> None:
        """
        Show the preview splice on the wire under the mouse.

        The preview is hidden when there is no wire under the cursor or the splice
        does not fit it. A different wire gets a freshly built preview.

        :param mouse_pos: Current mouse position on the canvas.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        picked = _object_picker.find_object(mouse_pos, self.camera, self.camera.canvas)

        wire = picked if isinstance(picked, _wire.Wire) else None

        if wire is None or not _splice_handler._wire_fits(self._part, wire):  # NOQA
            if self.target is not None:
                self.target.objschematic.is_visible = False

            self._snapped_wire = None
            return

        if wire is not self._snapped_wire:
            self._recreate_preview(wire)

        if self.target is None:
            return

        world_pos = self.camera.screen_to_world(mouse_pos)
        _t, (px, pz) = closest_point_on_wire_2d(wire, float(world_pos.x), float(world_pos.z))

        position2d = self.target.db_obj.position2d
        with position2d:
            position2d.x = px
            position2d.z = pz

        self.target.objschematic.is_visible = True

    @_check_types.do
    def _recreate_preview(self, wire: _wire.Wire) -> None:
        """
        Replace the preview splice with one oriented along a new wire.

        The old preview object is deleted, new point rows and a splice row are
        inserted, and this session is re-attached to the new object.

        :param wire: The wire the preview is snapped to.
        :type wire:  :class:`~harness_designer.objects.wire.Wire`
        """

        from ...objects import splice as _splice_facade

        if self.target is not None:
            # Null self.target before deleting it, not after -- see
            # editor_3d.splice.Splice._recreate_preview's own comment for
            # the full reentrancy explanation.
            old_target = self.target
            self.target = None
            old_target.delete()

        p1 = wire.obj3d.start_position.as_numpy
        p2 = wire.obj3d.stop_position.as_numpy
        seg = p2 - p1
        seg_len = float(np.linalg.norm(seg))
        if seg_len < 1e-8:
            self._snapped_wire = None
            return

        direction = seg / seg_len
        center = (p1 + p2) / 2.0
        half = float(self._part.length) / 2.0

        start_np = center - direction * half
        stop_np = center + direction * half

        ptables = self.mainframe.project.ptables
        start_db = ptables.pjt_points3d_table.insert(*start_np.tolist())
        stop_db = ptables.pjt_points3d_table.insert(*stop_np.tolist())
        branch_db = ptables.pjt_points3d_table.insert(*center.tolist())
        point2d_db = ptables.pjt_points2d_table.insert(0.0, 0.0, 0.0)

        name = f'{self._part.manufacturer.name} {self._part.part_number}'

        db_obj = ptables.pjt_splices_table.insert(
            self._part_id, name,
            start_db.db_id, stop_db.db_id, branch_db.db_id, point2d_db.db_id, None)

        facade = _splice_facade.Splice(self.mainframe, db_obj)
        facade.identify(self._preview_material)

        self.target = facade
        facade.objschematic._active_handler = self  # NOQA
        self.canvas.active_handler_obj = facade.objschematic

        self._snapped_wire = wire

    @_check_types.do
    def _finalize(self, mouse_pos: _point.Point) -> None:
        """
        Place the splice at the clicked spot and cut the wire there.

        Does nothing while no wire is snapped. The wire is split at both ends of the
        splice, the piece in between is deleted, and the splice takes over the
        wire's circuit and operating temperature and becomes the sibling of both
        halves. See the module docstring for how the 2D click is mapped to 3D.

        :param mouse_pos: Mouse position of the click.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        if self._snapped_wire is None or self.target is None:
            return

        for w in self.mainframe.project.wires:
            w.identify(None)

        wire = self._snapped_wire

        world_pos = self.camera.screen_to_world(mouse_pos)
        t, (px, pz) = closest_point_on_wire_2d(wire, float(world_pos.x), float(world_pos.z))

        p1 = wire.obj3d.start_position.as_numpy
        p2 = wire.obj3d.stop_position.as_numpy
        position_np = p1 + t * (p2 - p1)

        seg = p2 - p1
        seg_len = float(np.linalg.norm(seg))
        if seg_len < 1e-8:
            # Set before self.target.delete(), not after -- see
            # _recreate_preview's own comment above for why.
            self._finalized = True
            self.target.delete()
            self.target = None
            return

        direction = seg / seg_len
        half = float(self._part.length) / 2.0

        start_np = position_np - direction * half
        stop_np = position_np + direction * half

        start_p = self.target.db_obj.start_position3d
        stop_p = self.target.db_obj.stop_position3d
        branch_p = self.target.db_obj.branch_position3d
        position2d = self.target.db_obj.position2d

        target_start = _point.Point(*start_np.tolist())
        target_stop = _point.Point(*stop_np.tolist())
        target_branch = _point.Point(*position_np.tolist())

        start_p += target_start - start_p
        stop_p += target_stop - stop_p
        branch_p += target_branch - branch_p

        with position2d:
            position2d.x = px
            position2d.z = pz

        splice_start_id = start_p.db_id[:-2]
        splice_stop_id = stop_p.db_id[:-2]

        circuit_id = wire.db_obj.circuit_id
        operating_temp = wire.db_obj.operating_temp
        project = self.mainframe.project

        wire_before, wire_rest = _wire_topology.split_wire_at_point(
            project, wire, splice_start_id)

        wire_gap, wire_after = _wire_topology.split_wire_at_point(
            project, wire_rest, splice_stop_id)

        wire_gap.delete()

        self.target.db_obj.circuit_id = circuit_id

        if operating_temp is not None:
            self.target.db_obj.operating_temp = operating_temp

        self.target.set_siblings(wire_before, wire_after)
        wire_before.set_sibling(self.target, wire_before.obj3d.stop_position)
        wire_after.set_sibling(self.target, wire_after.obj3d.start_position)

        project.add_splice(self.target)

        self._finalized = True

    @_check_types.do
    def cancel(self) -> None:
        """
        Clear the wire highlights and delete the preview splice.
        """

        for w in self.mainframe.project.wires:
            w.identify(None)

        if self.target is not None:
            self.target.delete()
            self.target = None

    @_check_types.do
    def delete(self) -> None:
        """
        Tear down the session, cancelling it first if it is still running.
        """

        if not self._finalized:
            self._finalized = True
            self.cancel()
