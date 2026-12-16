# © 2025-2026 Kevin G. Schlosser

"""
Wire-snapping splice placement for the 3D editor.

Ported from ``handlers.splice_handler.AddSpliceHandler`` -- the preview
splice is rebuilt (deleted and recreated) every time the wire it's
snapped to changes, exactly as the original did; the one thing that
changes here is bookkeeping ``self.target`` has to do every time that
happens, since this session's own ``_active_handler``/``canvas.
active_handler_obj`` pointers have to move to the new facade instance
along with it (``objects.objects_3d.wire.Wire.start_add``'s free-space
case has an analogous "target facade may change mid-session" wrinkle
when merging into another wire; this is the same technique).

``objects.objects_3d.splice.Splice.start_add`` builds a placeholder
(invisible, degenerate) preview immediately when no wire was given up
front (toolbar-started placement, matching every other migrated type's
"real object from the moment placement begins" rule) -- the first hover
over a compatible wire replaces it with a real one anyway, via
:meth:`Splice._recreate_preview`.
"""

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
    from ...gl.canvas_3d import canvas as _canvas
    from ... import objects as _objects
    from ...gl import materials as _materials
    from ...database.global_db import splice as _splice_part
    from ...objects.objects_3d import base_3d as _base_3d


class Splice(_base.AddHandlerBase):
    """
    Wire-snapping splice placement, see the module docstring.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas", target: "_objects.ObjectBase",
                 part_id: bytes, part: "_splice_part.Splice",
                 preview_material: "_materials.GLMaterial",
                 compat_material: "_materials.GLMaterial",
                 snapped_wire: _wire.Wire | None = None):
        """
        Set up the session.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas.Canvas`

        :param target: The preview splice.
        :type target: :class:`~harness_designer.objects.ObjectBase`

        :param part_id: Database id of the splice part.
        :type part_id: bytes

        :param part: The splice part.
        :type part: :class:`~harness_designer.database.global_db.splice.Splice`

        :param preview_material: Material of the preview.
        :type preview_material: :class:`~harness_designer.gl.materials.GLMaterial`

        :param compat_material: Material for compatible wires.
        :type compat_material: :class:`~harness_designer.gl.materials.GLMaterial`

        :param snapped_wire: Wire the splice was started on, if any.
        :type snapped_wire: :class:`~harness_designer.objects.wire.Wire` | None
        """

        super().__init__(canvas, target)

        self.mainframe = canvas.mainframe
        self.camera = canvas.camera

        self._part_id = part_id
        self._part = part
        self._preview_material = preview_material
        self._compat_material = compat_material
        self._snapped_wire = snapped_wire
        self._finalized = False

    @property
    @_check_types.do
    def is_finished(self) -> bool:
        """
        Whether the session has been committed or cancelled.

        :returns: ``True`` once finished.
        :rtype: bool
        """

        return self._finalized

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_3d.Base3D":
        """
        Return the 3D view object of an object.

        :param obj: Object.
        :type obj: :class:`~harness_designer.objects.ObjectBase`

        :returns: Its 3D object.
        :rtype: :class:`~harness_designer.objects.objects_3d.base_3d.Base3D`
        """

        return obj.obj3d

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

        return self.target.db_obj.branch_position3d

    @_check_types.do
    def __call__(self, last_pos: _point.Point, current_pos: _point.Point,
                 had_motion: bool, interaction_type: _interaction.MouseInteraction,
                 clicked_object: _Union["_objects.ObjectBase", None]) -> bool:
        """
        Handle one mouse event.

        Movement hovers, a left click without a drag commits and a cancel removes the
        preview.

        :param last_pos: Mouse position of the previous event.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Mouse position of this event.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse was dragged during this gesture.
        :type had_motion: bool

        :param interaction_type: Which mouse event happened.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse, not used.
        :type clicked_object: :class:`~harness_designer.objects.ObjectBase` | None

        :returns: ``True`` if the event was consumed.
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

        if (
            interaction_type is _interaction.MouseInteraction.LEFT_UP and
            not had_motion
        ):
            self._finalize(current_pos)

            return True

        return False

    @_check_types.do
    def hover(self, mouse_pos: _point.Point) -> None:
        """
        Slide the preview along a compatible wire under the mouse.

        A different wire gets a new preview. With no compatible wire under the
        mouse the preview is hidden.

        :param mouse_pos: Mouse position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        picked = _object_picker.find_object(
            mouse_pos, self.camera, self.camera.canvas)

        if isinstance(picked, _wire.Wire):
            wire = picked
        else:
            wire = None

        if (
            wire is None or
            not _splice_handler._wire_fits(self._part, wire)  # NOQA
        ):
            if self.target is not None:
                self.target.obj3d.is_visible = False

            self._snapped_wire = None

            return

        if wire is not self._snapped_wire:
            self._recreate_preview(wire)

        if self.target is None:
            return

        point, _angle, _idx = wire.obj3d.get_closest_point(mouse_pos)
        if point is None:
            return

        start_p = self.target.db_obj.start_position3d
        stop_p = self.target.db_obj.stop_position3d
        branch_p = self.target.db_obj.branch_position3d
        delta = point - branch_p
        start_p += delta
        stop_p += delta
        branch_p += delta

        self.target.obj3d.is_visible = True

    @_check_types.do
    def _recreate_preview(self, wire: _wire.Wire) -> None:
        """
        Replace the preview with one lying on a wire.

        The current preview (the placeholder built at the start, or the one of another
        wire) is deleted and a new one locked to ``wire`` is built, with this same
        session attached to the new object. A wire of no length gets no preview.

        :param wire: Wire to build the preview on.
        :type wire: :class:`~harness_designer.objects.wire.Wire`
        """

        from ...objects import splice as _splice

        if self.target is not None:
            # Null self.target before deleting it, not after -- that
            # delete tears down the old target's own view object, which
            # finds its _active_handler is still this same handler and
            # calls this object's delete() again, re-entrantly, while
            # we're still inside this call. delete()'s own cancel() path
            # only re-deletes self.target when it is not yet None, so it
            # has to already be None before the delete below ever runs.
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

        name = f'{self._part.manufacturer.name} {self._part.part_number}'

        db_obj = ptables.pjt_splices_table.insert(self._part_id, name,
                                                  start_db.db_id, stop_db.db_id,
                                                  branch_db.db_id,None,
                                                  None)

        facade = _splice.Splice(self.mainframe, db_obj)
        facade.identify(self._preview_material)

        self.target = facade
        facade.obj3d._active_handler = self  # NOQA
        self.canvas.active_handler_obj = facade.obj3d

        self._snapped_wire = wire

    @_check_types.do
    def _finalize(self, mouse_pos: _point.Point) -> None:
        """
        Cut the snapped wire around the splice and add it to the project.

        The splice takes the wire's circuit and operating temperature and becomes the
        sibling of the two halves. Nothing happens without a snapped wire; if no point
        on the wire can be found the preview is deleted and the session ends.

        :param mouse_pos: Mouse position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        if self._snapped_wire is None or self.target is None:
            return

        for w in self.mainframe.project.wires:
            w.identify(None)

        wire = self._snapped_wire

        position, wire_angle, _idx = wire.obj3d.get_closest_point(mouse_pos)

        if position is None or wire_angle is None:
            # Set before self.target.delete(), not after -- see
            # _recreate_preview's own comment above for why.
            self._finalized = True
            self.target.delete()
            self.target = None

            return

        direction = wire_angle.as_matrix_numpy[:, 2]
        half = float(self._part.length) / 2.0

        start_np = position.as_numpy - direction * half
        stop_np = position.as_numpy + direction * half

        start_p = self.target.db_obj.start_position3d
        stop_p = self.target.db_obj.stop_position3d
        branch_p = self.target.db_obj.branch_position3d

        target_start = _point.Point(*start_np.tolist())
        target_stop = _point.Point(*stop_np.tolist())

        start_p += target_start - start_p
        stop_p += target_stop - stop_p
        branch_p += position - branch_p

        splice_start_id = start_p.db_id[:-2]
        splice_stop_id = stop_p.db_id[:-2]

        circuit_id = wire.db_obj.circuit_id
        operating_temp = wire.db_obj.operating_temp
        project = self.mainframe.project

        # Fork the wire around the splice's own body -- wire_before keeps
        # the original wire's own start (through splice_start_id);
        # splitting the resulting "after" piece again at splice_stop_id
        # discards the middle span, which the splice's own body occupies
        # instead of a wire.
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
        Remove the wire highlights and delete the preview.
        """

        for w in self.mainframe.project.wires:
            w.identify(None)

        if self.target is not None:
            self.target.delete()
            self.target = None

    @_check_types.do
    def delete(self) -> None:
        """
        End the session, cancelling it if it had not finished.
        """

        if not self._finalized:
            self._finalized = True
            self.cancel()
