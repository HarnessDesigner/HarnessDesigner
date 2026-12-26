# © 2025-2026 Kevin G. Schlosser

"""
Base class of the schematic view objects and its plane geometry helpers.

The schematic is the X/Z plane seen from straight above, so dragging is locked
to that plane and rotation is about world Y only.
"""

from typing import TYPE_CHECKING, Any, Union as _Union

import math

import numpy as np
from PySide6 import QtCore

from .. import objectsvar as _objectsvar

from ...geometry import point as _point
from ...geometry import angle as _angle
from ...geometry.angle import quaternion as _quaternion
from ... import color as _color
from ... import config as _config
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ...gl import vbo as _vbo
from ...shapes import text as _text
from ... import check_types as _check_types


if TYPE_CHECKING:
    from .. import ObjectBase as _ObjectBase
    from ... import ui as _ui
    from ...ui import editor_schematic as _editor_schematic
    from ...database import project_db as _project_db
    from ...database.global_db import bases as _glb_bases
    from ...gl import vbo as _vbo
    from ...gl import shaders as _shaders


Config = _config.Config.editor_schematic


@_check_types.do
def box_hit_test(obb: np.ndarray | None, ray_origin: np.ndarray, ray_direction: np.ndarray) -> bool:
    """
    Whether a ray hits an oriented box.

    This is what the hit test of a label is: the box, never its glyph triangles.

    :param obb: ``(8, 3)`` box corners in the pool's corner order, or None.
    :type obb: :class:`numpy.ndarray` | None

    :param ray_origin: ``(3,)`` world space start of the ray.
    :type ray_origin: :class:`numpy.ndarray`

    :param ray_direction: ``(3,)`` world space direction of the ray.
    :type ray_direction: :class:`numpy.ndarray`

    :returns: True when the ray hits the box, False when it misses or *obb* is
              None.
    :rtype: bool
    """

    if obb is None:
        return False

    # avoid a cycle at import time
    from ...gl import object_picker as _object_picker

    hit, _t = _object_picker._ray_intersect_obb(ray_origin, ray_direction, obb)  # NOQA
    return hit


@_check_types.do
def _quat_about_y(degrees: float) -> _quaternion.Quaternion:
    """
    Build the quaternion that rotates about world Y.

    :class:`BaseSchematic` does not use it: rendering and the bounding boxes use
    the object's own ``_angle`` quaternion directly (the Y axis is the one a flat
    2D primitive must spin about to stay flat). It is a utility for callers that
    need a raw Y rotation without a live
    :class:`~harness_designer.geometry.angle.angle.Angle` object, such as the
    positioning of the extras in ``objects_schematic/housing.py``.

    :param degrees: Rotation about world Y in degrees.
    :type degrees: float

    :returns: The rotation.
    :rtype: :class:`~harness_designer.geometry.angle.quaternion.Quaternion`
    """

    return _quaternion.Quaternion.from_axis_angle([0.0, 1.0, 0.0], math.radians(degrees))


@_check_types.do
def _rotate_about_y(points: np.ndarray, degrees: float) -> np.ndarray:
    """
    Rotate an array of points about world Y.

    It is the same quaternion vector rotation formula the ``project_db`` angle
    update paths use.

    :param points: ``(N, 3)`` array of points.
    :type points: :class:`numpy.ndarray`

    :param degrees: Rotation about world Y in degrees.
    :type degrees: float

    :returns: The rotated ``(N, 3)`` array. *points* is not modified.
    :rtype: :class:`numpy.ndarray`
    """

    q = _quat_about_y(degrees)
    qvec = np.array([q.x, q.y, q.z], dtype=np.float32)
    t = np.cross(qvec, points)
    return points + 2.0 * q.w * t + 2.0 * np.cross(qvec, t)


class BaseSchematic(_objectsvar.BaseVar):
    """
    Base class of the 2D schematic view of an object, drawn with OpenGL.

    Object types that render a VBO (a shared primitive from ``shapes``, or a
    :class:`~harness_designer.shapes.text.Text`) pass ``vbo``, ``scale`` and
    ``material`` and get the same lifecycle the 3D base uses: bounding boxes, bound
    position, angle and scale updates, the selection material swap and the render
    passes. Types that have no schematic presence pass None for all of them and
    ``vbo`` stays None.

    Public attributes:

    * ``editor2d``: The schematic editor.
    * ``mainframe``: The application main window.
    """

    @_check_types.do
    def __init__(self, parent: "_ObjectBase", db_obj: _Union["_glb_bases.EntryBase", "_project_db.PJTEntryBase", None],
                 vbo: _vbo.VBOHandlerBase | _text.Text | None, angle: _angle.Angle | None,
                 position: _point.Point | None, scale: _point.Point | None,
                 material: _materials.GLMaterial | None):
        """
        Attach the view to the schematic editor and its bounding box pools.

        Initialisation stops early, leaving the object unset, when *parent* has no
        main window or editor to attach to. Visibility is read from and followed on the
        database entry's ``is_visible2d``; an entry without it is not visible.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param db_obj: Database entry the object shows, or None.
        :type db_obj: :class:`~harness_designer.database.global_db.bases.EntryBase` |
                      :class:`~harness_designer.database.project_db.pjt_bases.PJTEntryBase` |
                      None

        :param vbo: Primitive VBO (or text) handler to render with, or None for a type
                    that is not drawn here.
        :type vbo: :class:`~harness_designer.gl.vbo.VBOHandlerBase` |
                   :class:`~harness_designer.shapes.text.Text` | None

        :param angle: Schematic angle. Only rotation about Y is meaningful.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle` | None

        :param position: Schematic position.
        :type position: :class:`~harness_designer.geometry.point.Point` | None

        :param scale: World size the unit sized *vbo* is rendered at.
        :type scale: :class:`~harness_designer.geometry.point.Point` | None

        :param material: Fill material.
        :type material: :class:`~harness_designer.gl.materials.material.GLMaterial` |
                        None
        """

        try:
            self.editor2d: "_editor_schematic.EditorSchematic" = parent.mainframe.editor2d
            self.mainframe: "_ui.MainFrame" = parent.mainframe
        except AttributeError:
            return

        self._aabb_manager = parent.mainframe.bounds_manager.editor_schematic.aabb
        self._obb_manager = parent.mainframe.bounds_manager.editor_schematic.obb

        super().__init__(parent, db_obj, vbo, angle, position, scale, material)

        try:
            self._is_visible = db_obj.is_visible2d  # NOQA
            self.db_obj.bind(self._is_visible_callback, 'is_visible2d')
        except AttributeError:
            self._is_visible = False

    @_check_types.do
    def drag(self, delta: _point.Point) -> None:
        """
        Apply a drag step locked to the X/Z board plane.

        The camera of this view is locked looking straight down world Y, so movement
        in Y is never meaningful here. The boxes are recomputed afterwards. An object
        without a VBO has its scale, material and box attributes cleared instead.

        :param delta: World space distance to move this step; its Y part is ignored.
        :type delta: :class:`~harness_designer.geometry.point.Point`
        """

        super().drag(_point.Point(delta.x, 0.0, delta.z))

        if self._vbo is None:
            # Legacy immediate-mode contract -- unchanged for object types
            # not yet migrated to the VBO/shader pipeline.
            self._scale = None
            self._material = None
            self._unselected_material = None
            self._selected_material = None
            self._obb = None
            self._aabb = None
        else:
            self._compute_obb()
            self._compute_aabb()

    @_check_types.do
    def centre_offset(self) -> tuple[float, float]:
        """
        How far the middle of the object's footprint is from its position.

        :returns: X and z; nothing for an object centred on its position.
        :rtype: tuple[float, float]
        """

        return 0.0, 0.0

    @_check_types.do
    def handle_at(self, _x: float, _z: float) -> int | None:
        """
        The resize handle under a position. Objects with handles override this.

        :returns: ``None``.
        :rtype: int | None
        """

        return None

    @_check_types.do
    def drag_cursor(self, _x: float, _z: float) -> "QtCore.Qt.CursorShape | None":
        """
        The pointer shown where a press here would move this object. Objects that
        resize, or move only along one axis, override this.

        :param _x: X of the pointer.
        :type _x: float

        :param _z: Z of the pointer.
        :type _z: float

        :returns: The pointer, or ``None`` for the usual one.
        :rtype: :class:`~PySide6.QtCore.Qt.CursorShape` | None
        """

        if self.mainframe.get_selected() is self.parent and self.can_drag():
            return QtCore.Qt.CursorShape.SizeAllCursor

        return None

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point | None, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Arm and feed the generic drag handler and rotation gizmo.

        It serves every schematic object type that needs no special drag behaviour. A
        right press on the selected object arms the rotation gizmo and a left press on
        it arms a plane locked drag. A release that ends a drag with no motion is not
        consumed, so a plain click still toggles the selection. Wire overrides this
        with its own segment drag, and WireMarker to arm its own handler class (and so
        gets no rotation).

        :param last_pos: Mouse position of the previous event, in canvas pixels. It is
                         only used for motion while a drag handler is armed.
        :type last_pos: :class:`~harness_designer.geometry.point.Point` | None

        :param current_pos: Mouse position of this event, in canvas pixels.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: True when the mouse moved while the button was held.
        :type had_motion: bool

        :param interaction_type: Which button action happened.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the pointer, or None.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` |
                              None

        :returns: True when the event was consumed by a handler.
        :rtype: bool
        """

        from ...rotation_handlers import rotation_rings as _rotation_rings

        # Escape: close whatever is armed, the rotation gizmo or a drag
        if (
            interaction_type is _interaction.MouseInteraction.CANCEL and
            self._active_handler is not None
        ):
            try:
                self._active_handler.delete()
            finally:
                self._active_handler = None

            return True

        if isinstance(self._active_handler, _rotation_rings.RotationRings):
            return self._handle_rotation_interaction(
                current_pos, had_motion, interaction_type, clicked_object)

        if self._active_handler is not None:
            if interaction_type is _interaction.MouseInteraction.MOVE:
                self._active_handler(current_pos - last_pos, current_pos)
                return True

            if interaction_type is _interaction.MouseInteraction.LEFT_UP:
                self._active_handler.delete()
                self._active_handler = None
                # No real drag happened -- let a plain click-release fall
                # through to the default select/deselect toggle instead of
                # being eaten here (see objects_3d.base_3d.handle_interaction).
                return had_motion

            return False

        if (
            interaction_type is _interaction.MouseInteraction.RIGHT_DOWN and
            clicked_object is self.parent and
            self.parent.mainframe.get_selected() is self.parent and
            self.can_rotate()
        ):
            self._active_handler = _rotation_rings.RotationRings(self.editor2d.editor, self.parent)
            self._rotation_just_armed = True
            return True

        if (
            interaction_type is _interaction.MouseInteraction.LEFT_DOWN and
            clicked_object is self.parent and
            self.parent.mainframe.get_selected() is self.parent and
            self.can_drag()
        ):
            from ...drag_handlers.editor_schematic import generic as _drag_generic

            self._active_handler = _drag_generic.Generic(self.editor2d.editor, self.parent, current_pos)
            return True

        return False

    @_check_types.do
    def _handle_rotation_interaction(
        self, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Forward one mouse event to the armed rotation gizmo.

        It has the shape of the 3D version, with one Y axis ring instead of three: only
        what actually hits the gizmo is consumed, and the toggle off happens on a
        motionless right release, so the camera's own mouse controls keep working while
        the protractor is on screen.

        This gizmo comes up with its single axis already active, so there is no torus
        to pick. A left press that misses both protractor bands is a click off: the
        gizmo closes on the left release if nothing moved in between, and a left drag
        on open space still pans the camera with the gizmo left up.

        :param current_pos: Mouse position of this event, in canvas pixels.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: True when the mouse moved while the button was held.
        :type had_motion: bool

        :param interaction_type: Which button action happened.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the pointer, or None. Not used.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` |
                              None

        :returns: True when the event was consumed.
        :rtype: bool
        """

        rings = self._active_handler
        camera = self.editor2d.editor.camera

        if interaction_type is _interaction.MouseInteraction.RIGHT_DOWN:
            return False

        if interaction_type is _interaction.MouseInteraction.RIGHT_UP:
            if self._rotation_just_armed:
                self._rotation_just_armed = False
                return True

            if had_motion:
                return False

            rings.delete()
            self._active_handler = None
            return True

        if interaction_type is _interaction.MouseInteraction.MOVE:
            if rings.objschematic.is_inner_dragging:
                rings.objschematic.update_inner_drag(current_pos)
                return True

            if rings.objschematic.active_axis is not None:
                rings.objschematic.update_outer_hover(current_pos, camera)

            return False

        if interaction_type is _interaction.MouseInteraction.LEFT_UP:
            if rings.objschematic.is_inner_dragging:
                rings.objschematic.end_inner_drag()
                return True

            missed = self._rotation_click_missed
            self._rotation_click_missed = False

            if missed and not had_motion:
                # See Base3D._handle_rotation_interaction's own LEFT_UP.
                rings.delete()
                self._active_handler = None

            return False

        if interaction_type is _interaction.MouseInteraction.LEFT_DOWN:
            self._rotation_click_missed = False

            if rings.objschematic.begin_inner_drag(current_pos, camera):
                return True

            if rings.objschematic.click_outer_snap():
                return True

            self._rotation_click_missed = True
            return False

        return False

    @_check_types.do
    def render_handler(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the armed drag or rotation handler.

        The canvas calls this as part of drawing the selected object; it is not a tail
        call of ``render``, and the handler is deliberately not a scene object of its
        own. This view has no move arrow gizmo, since a locked top down drag has no
        ambiguous axis. Nothing is drawn unless the object has a mesh and a complete
        transform.

        :param shaders: The canvas's compiled shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        if self._active_handler is None:
            return

        if (
            self._vbo is None or
            self._position is None or
            self._scale is None or
            self._angle is None
        ):
            return

        # Every handler type exposes the same render(shaders) entry
        # point -- see objects_3d.base_3d.Base3D.render_handler's own
        # docstring for the full reasoning (same shape, this view's own
        # single Y-axis ring instead of 3 axes).
        self._active_handler.render(shaders)

    @property
    @_check_types.do
    def editor(self) -> "_editor_schematic.EditorSchematic":
        """
        The schematic editor.

        :returns: The editor this view object is shown in.
        :rtype: :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematic`
        """

        return self.editor2d

    @property
    @_check_types.do
    def is_visible(self) -> bool:
        """
        Whether the object is shown in the schematic.

        :returns: True when visible.
        :rtype: bool
        """

        return self._is_visible

    @is_visible.setter
    @_check_types.do
    def is_visible(self, value: bool) -> None:
        """
        Show or hide the object in the schematic.

        :param value: True to show the object.
        :type value: bool
        """

        self._is_visible = value
        try:
            self.db_obj.is_visible2d = value
        except AttributeError:
            pass

    @_check_types.do
    def _is_visible_callback(self, *_: tuple[Any], **__: dict[str, Any]) -> None:
        """
        Re-read the database visibility and redraw the schematic.

        :param _: Ignored callback arguments.
        :type _: tuple

        :param __: Ignored callback keyword arguments.
        :type __: dict
        """

        self._is_visible = self.db_obj.is_visible2d  # NOQA
        self.mainframe.editor2d.Refresh()

    @property
    @_check_types.do
    def _selected_color(self) -> _color.Color:
        """
        The configured schematic selection color.

        :returns: A new color from the configuration.
        :rtype: :class:`~harness_designer.color.Color`
        """

        return _color.Color(*Config.colors.selected)

    # ------------------------------------------------------------------
    # Hit-testing / bounds -- subclasses (Housing2D et al.) override these
    # against the OBB/AABB computed above; legacy subclasses override them
    # against their own manual geometry as before.
    # ------------------------------------------------------------------
