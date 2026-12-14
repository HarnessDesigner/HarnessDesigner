# © 2025-2026 Kevin G. Schlosser

"""
The world-space protractor ring -- ticks, text and washer, with its
own-slot spin held fixed regardless of drag.

Its plane orientation still nests under the *other* two axes exactly
like every other ring in this gizmo (the "gyroscope" behavior) -- only
this axis's own Euler value is zeroed out before computing the plane,
so this ring's own ``0`` tick never moves even while the inner ring
(and the object) spin past it. See :meth:`OuterRing._disc_rotation`.

Owns the hover-highlight / click-to-snap-to-that-exact-angle
interaction -- there is no drag here, only discrete picks, done with a
real ray against each tick's own oriented box rather than a hand-rolled
screen-space nearest-point search. The 360 boxes are one NumPy array held
by :class:`._protractor_base.ProtractorRingBase` in the ring's own frame, and
:meth:`OuterRing.pick_tick_index` carries them to the world with the ring's
rotation and tests the ray against all of them in one array pass (see
"PICKING" in that module's docstring for the arrays and why nothing is ever
stale).
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np

from ._protractor_base import ProtractorRingBase, TICK_STEP_DEGREES
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...gl import object_picker as _object_picker
from .. import rotation_mesh as _rotation_mesh
from ... import check_types as _check_types
from ...gl.canvas_base import camera_base as _camera_base


if TYPE_CHECKING:
    from ...gl import context as _gl_context
    from ...gl.materials import material as _material


# Nearest-tick highlight color -- bright red, per "if the user clicks
# when a mark is red the rotation would be set to that exact angle."
_HOVER_TICK_COLOR = (1.0, 0.15, 0.15)


_LABEL_COLOR = (0.4, 0.4, 0.4, 1.0)


class OuterRing(ProtractorRingBase):
    """
    One axis's world-space protractor ring, whose own spin is held fixed.

    Hovering a tick highlights it and clicking it snaps the object's Euler value
    for this axis to that angle.
    """

    _HOVER_COLOR = _HOVER_TICK_COLOR

    @_check_types.do
    def __init__(self, axis: str, center: _point.Point, inner_radius: float,
                 outer_radius: float, depth: float, material: "_material.GLMaterial", label_size: float,
                 obj_angle: _angle.Angle, context: "_gl_context.GLContext",
                 camera: _Union["_camera_base.CameraBase", None] = None,
                 local_tilt: _angle.Angle | None = None):
        """
        Build the ring, place it and start following the camera.

        :param axis: ``'x'``, ``'y'`` or ``'z'``: the Euler slot snapped.
        :type axis: str

        :param center: Shared world-space centre.
        :type center: :class:`~harness_designer.geometry.point.Point`

        :param inner_radius: Inner radius (ID).
        :type inner_radius: float

        :param outer_radius: Outer radius (OD).
        :type outer_radius: float

        :param depth: Thickness along the ring's normal.
        :type depth: float

        :param material: Washer material.
        :type material: :class:`~harness_designer.gl.materials.material.GLMaterial`

        :param label_size: Font size of the degree labels.
        :type label_size: float

        :param obj_angle: The tracked object's own angle, read but not written, to
                          nest the plane under the other two axes.
        :type obj_angle: :class:`~harness_designer.geometry.angle.Angle`

        :param context: GL context the buffers belong to.
        :type context: :class:`~harness_designer.gl.context.GLContext`

        :param camera: Camera the labels face, or ``None`` for the 2D views.
        :type camera: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase` | None

        :param local_tilt: Fixed label tilt, or ``None``.
        :type local_tilt: :class:`~harness_designer.geometry.angle.Angle` | None
        """

        self._obj_angle = obj_angle

        # The outer protractor's ID sits at the torus ring -- the only
        # side clear of it is the OD, away from the object -- see
        # ProtractorRingBase's own docstring.
        super().__init__(axis, center, inner_radius, outer_radius, depth,
                         material, label_size, context, camera, labels_outward=True,
                         local_tilt=local_tilt)

        self.reposition_all(self._disc_rotation())
        self.start_camera_tracking()

    @_check_types.do
    def _get_label_color(self) -> tuple[float, float, float, float]:
        """
        Return the label colour of the outer ring.

        :returns: RGBA colour.
        :rtype: tuple[float, float, float, float]
        """

        return _LABEL_COLOR

    @_check_types.do
    def _disc_rotation(self) -> _angle.Angle:
        """
        Return the ring orientation with this axis's own Euler value zeroed.

        The plane still nests under the other two axes, so the ``0`` tick does not
        move while the object spins about this axis.

        :returns: The orientation.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        ex, ey, ez = self._obj_angle.as_euler_float

        if self.axis == 'x':
            ex = 0.0
        elif self.axis == 'y':
            ey = 0.0
        else:
            ez = 0.0

        return _rotation_mesh.slot_ring_angle(self.axis, (ex, ey, ez))

    @_check_types.do
    def on_object_angle_changed(self) -> None:
        """
        Re-place the ring after the object's angle changed.
        """

        self.reposition_all(self._disc_rotation())

    @_check_types.do
    def pick_tick_index(self, mouse_pos: _point.Point,
                        camera: _camera_base.CameraBase) -> int | None:
        """
        Return the tick the mouse ray passes through.

        The boxes live in the ring's own frame as three arrays (``_box_centre_l``,
        ``_box_axes_l``, ``_box_half``); here they are carried to the world with the
        ring's current rotation and centre and the ray is tested against all 360 with
        the vectorised slab method: along each of a box's three axes the ray enters
        and leaves the slab between ``(e -+ half) / f`` (``e`` the box centre's offset
        from the ray origin along the axis, ``f`` the ray direction along it); the box
        is hit when the latest entry is not after the earliest exit and that exit is
        not behind the origin. A ray parallel to a slab either stays inside it (no
        constraint) or is outside it (a miss). It is the same test as
        ``gl.object_picker._ray_intersect_obb``, over arrays (checked against it on
        random rays).

        :param mouse_pos: Mouse position in screen coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param camera: Camera the ray is built from.
        :type camera: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase`

        :returns: Index (degrees / ``TICK_STEP_DEGREES``) of the hit tick nearest the
                  ray origin, or ``None`` when the ray misses every tick, cannot be
                  built, or the ring is hidden.
        :rtype: int | None
        """

        if not self.is_visible:
            return None

        origin, direction = _object_picker.build_ray(mouse_pos, camera)
        if origin is None:
            return None

        origin = origin.astype(np.float64)
        direction = direction.astype(np.float64)

        matrix_t = self._ring_matrix.T

        centres = self._box_centre_l @ matrix_t + self._center_array()
        axes = self._box_axes_l @ matrix_t

        offset = np.einsum('nak,nk->na', axes, centres - origin)
        along = axes @ direction

        half = self._box_half
        parallel = np.abs(along) <= 1e-8
        divisor = np.where(parallel, 1.0, along)

        near = (offset - half) / divisor
        far = (offset + half) / divisor
        outside = np.abs(offset) > half

        slab_in = np.where(parallel, np.where(outside, np.inf, -np.inf), np.minimum(near, far))
        slab_out = np.where(parallel, np.where(outside, -np.inf, np.inf), np.maximum(near, far))

        enter = np.maximum(0.0, slab_in.max(axis=1))
        leave = slab_out.min(axis=1)

        hit = (enter <= leave) & (leave >= 0.0)

        if not hit.any():
            return None

        return int(np.argmin(np.where(hit, enter, np.inf)))

    @_check_types.do
    def update_hover(self, mouse_pos: _point.Point,
                     camera: _camera_base.CameraBase) -> bool:

        """
        Mark the tick under the mouse as hovered, or clear the hover.

        :param mouse_pos: Mouse position in screen coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param camera: Camera used to build the ray.
        :type camera: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase`

        :returns: ``True`` when a tick is now hovered.
        :rtype: bool
        """

        self._hovered_index = self.pick_tick_index(mouse_pos, camera)
        return self._hovered_index is not None

    @_check_types.do
    def click_hovered(self) -> float | None:
        """
        Return the Euler value the hovered tick snaps this axis to.

        The caller writes it to the object's angle.

        :returns: The wrapped value in degrees, or ``None`` when nothing is hovered.
        :rtype: float | None
        """

        if self._hovered_index is None:
            return None

        return _rotation_mesh.wrap_angle(self._hovered_index * TICK_STEP_DEGREES)

    @property
    @_check_types.do
    def hovered_degrees(self) -> float | None:
        """
        The angle of the hovered tick.

        :returns: Degrees from 0 to 359, or ``None``.
        :rtype: float | None
        """

        if self._hovered_index is None:
            return None

        return self._hovered_index * TICK_STEP_DEGREES

    @_check_types.do
    def clear_hover(self) -> None:
        """
        Remove the hover highlight.
        """

        self._hovered_index = None

    @_check_types.do
    def delete(self, context: "_gl_context.GLContext") -> None:
        """
        Release the ring's GL buffers.

        :param context: GL context the buffers belong to.
        :type context: :class:`~harness_designer.gl.context.GLContext`
        """

        super().delete(context)
