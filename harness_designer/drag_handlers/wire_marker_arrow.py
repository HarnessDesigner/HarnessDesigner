# © 2025-2026 Kevin G. Schlosser

"""
Directional arrow gizmo for a drag that is held to a wire, lying along the wire
instead of a world axis.

It mirrors :class:`~.move_arrows.MoveArrows` and ``Arrows3D`` (the same single
cached arrow VBO, see ``shapes.arrow.create_vbo``, drawn twice per frame with
different position and rotation uniforms for the bidirectional look) but takes
the direction directly instead of an ``'x'``, ``'y'`` or ``'z'`` axis name: a
wire marker, or a service loop locked to its wire, is held to an arbitrary line.

The rotation (:func:`angle_for_direction`) was verified numerically against the
hardcoded per axis rotations of ``Arrows3D`` before use. The mesh of
``shapes.arrow.create_vbo`` points along local +X, NOT local -Z as
``Angle.from_points`` assumes for every other object in the codebase, so
``from_points`` cannot be reused here without a mirrored, wrong orientation.
"""

from typing import Union as _Union
from typing import TYPE_CHECKING

import numpy as np

from ..shapes import arrow as _arrow
from ..objects.objects_3d import base_3d as _base_3d
from ..objects.objects_schematic import base_schematic as _base_schematic
from ..objects import object_base as _object_base
from ..geometry import point as _point
from ..geometry import angle as _angle
from ..gl import materials as _materials
from .. import color as _color
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..gl import shaders as _shaders
    from .. import ui as _ui
    from ..ui.object_browser import objectbrowser as _objectbrowser


# Scale factor applied to the object's max dimension to determine arrow length
ARROW_LENGTH_SCALE = 0.055

# Scale factor applied to the object's max dimension to determine arrow offset from the object
ARROW_OFFSET_SCALE = 1.40


@_check_types.do
def angle_for_direction(direction: np.ndarray) -> _angle.Angle:
    """
    The rotation that points the arrow mesh along a world direction.

    The mesh's forward axis is local +X (see ``shapes.arrow.create_vbo``). This
    builds the same right, up, forward basis that ``Angle.from_points`` uses, but
    for a forward of +X instead of the -Z every other object in the codebase uses.
    It was verified numerically to reproduce the hardcoded per axis rotations of
    :class:`~harness_designer.drag_handlers.move_arrows.Arrows3D` for world X, Y and
    Z, and checked on two arbitrary directions.

    :param direction: World space direction to point the arrow along; it need not
                      be normalised.
    :type direction: :class:`numpy.ndarray`

    :returns: The rotation; no rotation for a zero length direction.
    :rtype: :class:`~harness_designer.geometry.angle.Angle`
    """

    direction = np.asarray(direction, dtype=np.float32)
    norm = np.linalg.norm(direction)
    if norm < 1e-8:
        return _angle.Angle.from_euler(0.0, 0.0, 0.0)

    forward = direction / norm

    up = np.asarray((0.0, 1.0, 0.0), dtype=np.float32)
    if np.allclose(np.abs(np.dot(forward, up)), 1.0, atol=1e-6):
        up = np.asarray((0.0, 0.0, 1.0), dtype=np.float32)

    right = np.cross(up, forward)  # NOQA
    right = right / np.linalg.norm(right)

    true_up = np.cross(forward, right)  # NOQA

    rot = np.column_stack((forward, right, true_up))
    return _angle.Angle.from_matrix(rot)


class WireMarkerArrow(_object_base.ObjectBase):
    """
    The bidirectional arrow gizmo that lies along a wire.

    See the module docstring. Unlike
    :class:`~harness_designer.drag_handlers.move_arrows.MoveArrows` it is registered
    with the main frame as a scene object. Public attributes:

    * obj3d: The :class:`ArrowMarker3D` that is drawn.
    * objschematic: Schematic stand in.
    """

    @_check_types.do
    def __init__(self, obj_position: _point.Point, direction: np.ndarray,
                 mainframe: "_ui.MainFrame", aabb: np.ndarray):
        """
        Build the arrows and add them to the main frame.

        :param obj_position: The dragged object's own point, bound so the gizmo follows
                             it as it is constrained onto the wire.
        :type obj_position: :class:`~harness_designer.geometry.point.Point`

        :param direction: World space direction of the wire (either end order, the
                          gizmo points both ways).
        :type direction: :class:`numpy.ndarray`

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param aabb: The dragged object's axis aligned bounding box, for sizing.
        :type aabb: :class:`numpy.ndarray`
        """

        _object_base.ObjectBase.__init__(self, mainframe, None)
        self.objschematic = _ArrowMarker2D(self)
        self.obj3d = ArrowMarker3D(self, obj_position, direction, mainframe, aabb)
        self._treeitem = None
        self.mainframe.add_object(self)

    @_check_types.do
    def set_treeitem(self, treeitem: "_objectbrowser.TreeItem") -> None:
        """
        Remember the object browser item of this object.

        :param treeitem: The tree item.
        :type treeitem: :class:`~harness_designer.ui.object_browser.objectbrowser.TreeItem`
        """

        self._treeitem = treeitem

    @_check_types.do
    def get_treeitem(self) -> _Union["_objectbrowser.TreeItem", None]:
        """
        The object browser item of this object.

        :returns: The tree item, ``None`` when none was set.
        :rtype: :class:`~harness_designer.ui.object_browser.objectbrowser.TreeItem` | None
        """

        return self._treeitem

    @_check_types.do
    def __del__(self) -> None:
        """
        Call :meth:`delete`, ignoring any error raised during teardown.
        """

        try:
            self.delete()
        except Exception:  # NOQA
            # See RotationRings.__del__ -- same reference-cycle/shutdown
            # reasoning applies here.
            pass

    @_check_types.do
    def delete(self) -> None:
        """
        Remove the gizmo from the main frame.
        """

        self.mainframe.remove_object(self)

    @_check_types.do
    def close(self) -> None:
        """
        Not supported for this gizmo.

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Do nothing; a gizmo cannot be selected.

        :param flag: Ignored.
        :type flag: bool
        """

        pass

    @property
    @_check_types.do
    def is_selected(self) -> bool:
        """
        Whether the gizmo is selected; it never is.

        :returns: ``False``.
        :rtype: bool
        """

        return False

    @is_selected.setter
    @_check_types.do
    def is_selected(self, value: bool) -> None:
        """
        Ignore the assignment; a gizmo cannot be selected.

        :param value: Ignored.
        :type value: bool
        """

        pass


class _ArrowMarker2D(_base_schematic.BaseSchematic):
    """
    Empty schematic view stand in for :class:`WireMarkerArrow`.

    The gizmo exists only in the 3D editor (wire markers have no schematic drag
    mechanics); :class:`~harness_designer.drag_handlers.move_arrows.ArrowsSchematic`
    is the same pattern.
    """

    @_check_types.do
    def __init__(self, parent: WireMarkerArrow):
        """
        Create a view object with nothing to draw.

        :param parent: The gizmo this belongs to.
        :type parent: :class:`WireMarkerArrow`
        """

        angle = _angle.Angle()
        position = _point.Point(0, 0)
        super().__init__(parent, None, None, angle, position, None, None)

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Do nothing; a gizmo cannot be selected.

        :param flag: Ignored.
        :type flag: bool
        """

        pass

    @property
    @_check_types.do
    def is_selected(self) -> bool:
        """
        Whether the gizmo is selected; it never is.

        :returns: ``False``.
        :rtype: bool
        """

        return False


class ArrowMarker3D(_base_3d.Base3D):
    """
    The 3D view of :class:`WireMarkerArrow`: the arrow pair along the wire.
    """

    _floor_guard: bool = False

    @_check_types.do
    def __init__(self, parent: WireMarkerArrow, obj_position: _point.Point, direction: np.ndarray,
                 mainframe: "_ui.MainFrame", aabb: np.ndarray):
        """
        Size, orient and place the two arrows and follow the dragged point.

        :param parent: The gizmo this belongs to.
        :type parent: :class:`WireMarkerArrow`

        :param obj_position: The dragged object's own point.
        :type obj_position: :class:`~harness_designer.geometry.point.Point`

        :param direction: World space direction of the wire.
        :type direction: :class:`numpy.ndarray`

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param aabb: The dragged object's axis aligned bounding box.
        :type aabb: :class:`numpy.ndarray`
        """

        color = _color.Color(0, 170, 170, 255)
        material = _materials.Glowing(color)

        width = abs(aabb[1][0] - aabb[0][0])
        height = abs(aabb[1][1] - aabb[0][1])
        depth = abs(aabb[1][2] - aabb[0][2])
        max_dim = max(width, height, depth)

        arrow_scale = max_dim * ARROW_LENGTH_SCALE
        scale = _point.Point(arrow_scale, arrow_scale, arrow_scale)

        arrow_angle = angle_for_direction(direction)
        flip = angle_for_direction(-np.asarray(direction, dtype=np.float32))

        offset_dist = max_dim / 2.0 * ARROW_OFFSET_SCALE
        norm = np.linalg.norm(direction)
        unit_dir = (np.asarray(direction, dtype=np.float32) / norm
                    if norm > 1e-8 else np.array([1.0, 0.0, 0.0], dtype=np.float32))

        offset1 = _point.Point(*[float(v) for v in (unit_dir * offset_dist)])
        offset2 = _point.Point(*[float(v) for v in (-unit_dir * offset_dist)])

        self._arrow1_offset = offset1
        self._arrow2_offset = offset2
        self._flip_angle = flip

        position = obj_position.copy()

        # Bind to the tracked marker position so the arrows follow it as
        # it's continuously re-clamped back onto the wire's line.
        obj_position.bind(self._on_obj_position)
        self._obj_position = obj_position
        self._o_obj_position = obj_position.copy()

        # _floor_guard defeats Base3D.__init__'s inline floor-lock check --
        # the arrows are a UI element and must never be pushed off their
        # anchor by the ground plane (same reasoning as move_arrows.Arrows3D).
        self._floor_guard = True

        with mainframe.editor3d.context:
            vbo = _arrow.create_vbo()
            super().__init__(parent, None, vbo, arrow_angle, position, scale, material)

        self._floor_guard = False
        self._compute_aabb()

        self._is_visible = True

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Track a position change without the floor lock of the base class.

        For the reason given on
        :meth:`~harness_designer.drag_handlers.move_arrows.Arrows3D._update_position`.

        :param position: The new position.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        self._o_position = position.copy()
        self.numpy_position[:] = position.as_numpy

        self._compute_obb()
        self._compute_aabb()

    @_check_types.do
    def _compute_aabb(self) -> None:
        """
        Compute the bounding box, keeping it above ground during construction.

        While ``_floor_guard`` is set the minimum height is clamped to the ground, so
        the base class constructor does not apply the floor lock to the arrows.
        """

        _base_3d.Base3D._compute_aabb(self)

        if self._floor_guard:
            ground = float(self.editor3d.config.floor.ground_height)
            if self._aabb[0][1] < ground:
                self._aabb[0][1] = ground

    @_check_types.do
    def _on_obj_position(self, position: _point.Point) -> None:
        """
        Move the arrows by as much as the dragged point moved.

        :param position: The dragged point after its move.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        delta = position - self._o_obj_position
        self._o_obj_position = position.copy()

        self._position += delta

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the bidirectional arrow, without floor reflection or stripe clipping.

        :param shaders: The shader programs of the frame being drawn.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        faces_program = shaders.faces

        with faces_program:
            self._material.set(faces_program)

            faces_program.has_reflection = 0
            faces_program.stripe_clip_start = 0.0
            faces_program.stripe_clip_stop = 0.0

            self._vbo.render(
                faces_program,
                self._position + self._arrow1_offset, self._angle, self._scale, None)

            self._vbo.render(
                faces_program,
                self._position + self._arrow2_offset, self._flip_angle, self._scale, None)

            config = self.editor3d.config
            faces_program.has_reflection = int(
                config.floor.reflections.enable and
                config.floor.enable_floor_lock)
