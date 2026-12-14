# © 2025-2026 Kevin G. Schlosser

"""
The object-space protractor ring -- ticks, text and washer, rotating
with the tracked object.

Its own-slot spin tracks the object's current Euler value for this axis
directly (see :meth:`InnerRing._disc_rotation`), so its ``0`` tick
always points at wherever the object's own local zero currently is --
same nested-Euler ("gyroscope") plane orientation as the rest of this
gizmo, driven straight off ``obj3d.angle`` with no separate cached copy.

Grabbing anywhere along its band and dragging free-rotates the object
about this axis, replacing the old fixed-handle drag in
``rotation_handlers/rotation_rings.py``'s retired ``DragRotate``.
"""

from typing import TYPE_CHECKING, Union as _Union

import math
import numpy as np

from . import _hit_test
from ._protractor_base import ProtractorRingBase
from ...geometry import point as _point
from ...geometry import angle as _angle
from .. import rotation_mesh as _rotation_mesh
from .. import _axis as _axis
from ... import check_types as _check_types
from ...gl.canvas_base import camera_base as _camera_base


if TYPE_CHECKING:
    from ...gl import context as _gl_context
    from ...gl.materials import material as _material


# Fixed, light label color -- same reasoning as _TICK_COLOR above, but
# labels need the OPPOSITE end of the brightness scale from ticks:
# they're read against the dark scene background (past the washer's
# own outer/inner edge, see _recompute_local_geometry's label_gap),
# not against the washer's own face, so a dark color nearly disappears
# there instead of standing out.
_LABEL_COLORS = {'x': (0.8, 0.2, 0.2, 1.0),
                 'y': (0.2, 0.8, 0.2, 1.0),
                 'z': (0.2, 0.2, 0.8, 1.0)}


class InnerRing(ProtractorRingBase):
    """
    One axis's object-space protractor ring.

    Its own spin follows the object's Euler value for the axis, so its ``0`` tick
    points at the object's local zero. Dragging anywhere on its band
    free-rotates the object about the axis.
    """

    @_check_types.do
    def __init__(self, axis: str, center: _point.Point, inner_radius: float,
                 outer_radius: float, depth: float, material: "_material.GLMaterial", label_size: float,
                 obj_angle: _angle.Angle, context: "_gl_context.GLContext", camera: _Union["_camera_base.CameraBase", None] = None,
                 local_tilt: _angle.Angle | None = None):
        """
        Build the ring, place it and start following the camera.

        :param axis: ``'x'``, ``'y'`` or ``'z'``: the Euler slot shown and driven.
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

        :param obj_angle: The tracked object's own angle (shared, read directly).
        :type obj_angle: :class:`~harness_designer.geometry.angle.Angle`

        :param context: GL context the buffers belong to.
        :type context: :class:`~harness_designer.gl.context.GLContext`

        :param camera: Camera the labels face, or ``None`` for the 2D views.
        :type camera: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase` | None

        :param local_tilt: Fixed label tilt, or ``None``.
        :type local_tilt: :class:`~harness_designer.geometry.angle.Angle` | None
        """

        self._obj_angle = obj_angle

        self._dragging = False
        self._drag_start_value = 0.0
        self._drag_cx = 0.0
        self._drag_cy = 0.0
        self._drag_prev_phi = None
        self._drag_total = 0.0
        self._drag_sign = 1.0

        # The inner protractor's OD sits at the torus ring -- the only
        # side clear of it is the ID, toward the object -- see
        # ProtractorRingBase's own docstring.
        super().__init__(axis, center, inner_radius, outer_radius, depth,
                         material, label_size, context, camera, labels_outward=False,
                         local_tilt=local_tilt)

        self.reposition_all(self._disc_rotation())
        self.start_camera_tracking()

    @_check_types.do
    def _get_label_color(self) -> tuple[float, float, float, float]:
        """
        Return the label colour of this ring's axis.

        :returns: RGBA colour.
        :rtype: tuple[float, float, float, float]
        """

        return _LABEL_COLORS[self.axis]

    @_check_types.do
    def _disc_rotation(self) -> _angle.Angle:
        """
        Return the ring orientation, including this axis's own spin.

        This axis's Euler value is applied as a spin about the ring's local Z, under
        the nesting transform from ``slot_ring_angle``. That function leaves the own
        value out (it was written for the rotationally symmetric torus), but this
        ring has tick marks whose ``0`` has to track the value, so it is added back.

        :returns: The orientation.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        ex, ey, ez = self._obj_angle.as_euler_float
        own_degrees = {'x': ex, 'y': ey, 'z': ez}[self.axis]

        outer_matrix = _rotation_mesh.slot_ring_angle(
            self.axis, (ex, ey, ez)).as_matrix_numpy

        theta = math.radians(own_degrees)
        cos_t, sin_t = math.cos(theta), math.sin(theta)

        local_spin = np.array([[cos_t, -sin_t, 0.0], [sin_t, cos_t, 0.0],
                               [0.0, 0.0, 1.0]], dtype=np.float32)

        total_matrix = (outer_matrix @ local_spin).astype(np.float32)

        return _angle.Angle.from_matrix(total_matrix)

    @_check_types.do
    def on_object_angle_changed(self) -> None:
        """
        Re-place the ring after the object's angle changed.

        The assembler owns the bind/unbind, so this is a plain method and not itself a
        callback.
        """

        self.reposition_all(self._disc_rotation())

    @_check_types.do
    def begin_drag(self, mouse_pos: _point.Point,
                   camera: _camera_base.CameraBase) -> None:
        """
        Start a free-rotation drag on the ring's band.

        The drag tracks the mouse's screen angle around the projected ring centre
        (the mouse position itself when the centre cannot be projected). Which side of
        the ring the camera is on decides the drag's sign.

        :param mouse_pos: Mouse position in screen coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param camera: Camera used for projection.
        :type camera: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase`
        """

        self._dragging = True
        self._drag_start_value = float(_axis.get_axis(self._obj_angle, self.axis))

        center_screen = camera.ProjectPoint(self.center)
        if center_screen is None:
            # Degenerate projection (behind the camera's own eye plane,
            # w == 0) -- fall back to the mouse's own position so the
            # drag still starts cleanly instead of crashing; the first
            # motion sample will just read as zero delta.
            center_screen = mouse_pos

        self._drag_cx = float(center_screen.x)
        self._drag_cy = float(center_screen.y)

        normal = _rotation_mesh.slot_normal(
            self.axis, self._obj_angle.as_euler_float)

        to_camera = (camera.position - self.center).as_numpy

        facing = float(
            np.dot(normal, np.asarray(to_camera[:3], dtype=np.float32)))

        if facing >= 0.0:
            self._drag_sign = 1.0
        else:
            self._drag_sign = -1.0

        self._drag_prev_phi = None
        self._drag_total = 0.0

    @_check_types.do
    def _screen_phi(self, mouse_pos: _point.Point) -> float:
        """
        Return the mouse's screen angle around the ring centre.

        :param mouse_pos: Mouse position in screen coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: Angle in radians, counter-clockwise positive.
        :rtype: float
        """

        return math.atan2(-(float(mouse_pos.y) - self._drag_cy),
                          float(mouse_pos.x) - self._drag_cx)

    @_check_types.do
    def update_drag(self, mouse_pos: _point.Point) -> float | None:
        """
        Advance the drag and return the new Euler value for this axis.

        This only computes the value; the gizmo writes it, so that it can unbind and
        rebind its own change callback around the write. The first sample after
        :meth:`begin_drag` only sets the baseline.

        :param mouse_pos: Mouse position in screen coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: The new value in degrees, or ``None`` when no drag is active or this
                  is the first sample.
        :rtype: float | None
        """

        if not self._dragging:
            return None

        phi = self._screen_phi(mouse_pos)

        if self._drag_prev_phi is None:
            self._drag_prev_phi = phi
            return None

        step = math.atan2(math.sin(phi - self._drag_prev_phi),
                          math.cos(phi - self._drag_prev_phi))

        self._drag_prev_phi = phi
        self._drag_total += step

        return _rotation_mesh.wrap_angle(
            self._drag_start_value + self._drag_sign * math.degrees(self._drag_total))

    @_check_types.do
    def end_drag(self) -> None:
        """
        End the drag and clear the accumulated angle.
        """

        self._dragging = False
        self._drag_prev_phi = None
        self._drag_total = 0.0

    @property
    @_check_types.do
    def drag_sign(self) -> float:
        """
        Which way the angle of the current drag grows on screen.

        :returns: ``1.0`` when turning the mouse counter-clockwise raises the angle,
                  ``-1.0`` when it lowers it.
        :rtype: float
        """

        return self._drag_sign

    @property
    @_check_types.do
    def is_dragging(self) -> bool:
        """
        Whether a drag is in progress.

        :returns: ``True`` while dragging.
        :rtype: bool
        """

        return self._dragging

    @_check_types.do
    def hit_test(self, mouse_pos: _point.Point,
                 camera: _camera_base.CameraBase, tolerance: float = 8.0,
                 samples: int = 64) -> bool:
        """
        Test whether the mouse is on the band, anywhere from ID to OD.

        Points round both edges are projected to the screen; a hit is within
        *tolerance* pixels of either edge polyline or of the radial spoke between
        them, which stays correct at any viewing angle.

        :param mouse_pos: Mouse position in screen coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param camera: Camera used for projection.
        :type camera: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase`

        :param tolerance: Hit distance in pixels.
        :type tolerance: float

        :param samples: Number of steps round the ring.
        :type samples: int

        :returns: ``True`` on a hit; ``False`` also when the ring is hidden.
        :rtype: bool
        """

        if not self.is_visible:
            return False

        px = float(mouse_pos.x)
        py = float(mouse_pos.y)
        ring_angle = self._disc_rotation()

        prev_outer = None
        prev_inner = None
        for i in range(samples + 1):
            theta = 2.0 * math.pi * i / samples
            cos_t = math.cos(theta)
            sin_t = math.sin(theta)

            local_outer = np.array(
                [cos_t * self.outer_radius, sin_t * self.outer_radius, 0.0],
                dtype=np.float32)

            local_inner = np.array(
                [cos_t * self.inner_radius, sin_t * self.inner_radius, 0.0],
                dtype=np.float32)

            world_outer = ring_angle @ local_outer
            world_inner = ring_angle @ local_inner

            outer_pt = _point.Point(float(self.center.x) + float(world_outer[0]),
                                    float(self.center.y) + float(world_outer[1]),
                                    float(self.center.z) + float(world_outer[2]))

            inner_pt = _point.Point(float(self.center.x) + float(world_inner[0]),
                                    float(self.center.y) + float(world_inner[1]),
                                    float(self.center.z) + float(world_inner[2]))

            screen_outer = camera.ProjectPoint(outer_pt)
            screen_inner = camera.ProjectPoint(inner_pt)

            if screen_outer is None or screen_inner is None:
                # Degenerate projection (behind the camera's own eye
                # plane, w == 0) -- skip this sample; not connecting
                # across it to a stale previous point avoids a bogus
                # segment spanning the gap.
                prev_outer = None
                prev_inner = None
                continue

            cur_outer = (float(screen_outer.x), float(screen_outer.y))
            cur_inner = (float(screen_inner.x), float(screen_inner.y))

            if prev_outer is not None:
                if (
                    _hit_test.point_near_segment(
                        px, py, prev_outer[0], prev_outer[1],
                        cur_outer[0], cur_outer[1], tolerance) or
                    _hit_test.point_near_segment(
                        px, py, prev_inner[0], prev_inner[1],
                        cur_inner[0], cur_inner[1], tolerance) or
                    _hit_test.point_near_segment(
                        px, py, cur_outer[0], cur_outer[1],
                        cur_inner[0], cur_inner[1], tolerance)
                ):
                    return True

            prev_outer = cur_outer
            prev_inner = cur_inner

        return False

    @_check_types.do
    def delete(self, context: "_gl_context.GLContext") -> None:
        """
        Release the ring's GL buffers.

        :param context: GL context the buffers belong to.
        :type context: :class:`~harness_designer.gl.context.GLContext`
        """

        super().delete(context)
