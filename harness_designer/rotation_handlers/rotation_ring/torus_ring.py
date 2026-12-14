# © 2025-2026 Kevin G. Schlosser

"""
The always-visible, click-to-activate ring for one rotation axis.

Round-tube (torus) cross-section -- unlike the flat disc-ring shape used
by :mod:`.inner_ring`/:mod:`.outer_ring`, a torus's tube only stays
circular under *uniform* scale, and this ring's diameter has to match
whatever object it's wrapped around. So this class builds its own
mesh, sized for the tracked object, rather than reusing the shared
unit VBO the disc-based rings use.

Clicking anywhere on this ring's band (no separate grab handle)
activates that axis's protractor -- see :mod:`..rotation_ring` for the
per-axis assembly and the show/hide state machine between this ring
and the protractor.
"""

from typing import TYPE_CHECKING

import math
import numpy as np

from . import _hit_test
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...gl import materials as _materials
from ...gl import vbo as _vbo_handler
from .. import rotation_mesh as _rotation_mesh
from ... import check_types as _check_types
from ...gl.canvas_base import camera_base as _camera_base
from ...gl import shaders as _shaders


if TYPE_CHECKING:
    from ...gl import context as _gl_context


class TorusRing:
    """
    One axis's activation ring.

    Public attributes:

    * position: World-space centre, shared with whatever it is wrapped around.
    * angle: Orientation of the ring's plane.
    * radius: Ring radius.
    * material: Material it renders with.
    * is_visible: Whether it is drawn.
    * is_pickable: Whether it can be clicked.
    """

    @_check_types.do
    def __init__(self, position: _point.Point, angle: _angle.Angle,
                 radius: float, tube_diameter_scale: float,
                 material: _materials.GLMaterial, context: "_gl_context.GLContext"):
        """
        Build the torus mesh.

        :param position: World-space centre, shared (not copied), so the ring stays
                         centered with no follow callback.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :param angle: Orientation of the ring's plane.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`

        :param radius: World-space ring radius.
        :type radius: float

        :param tube_diameter_scale: Tube thickness as a fraction of *radius* (see
                                    ``Config.rotation_handler.tube_diameter_scale``).
        :type tube_diameter_scale: float

        :param material: Material the ring renders with.
        :type material: :class:`~harness_designer.gl.materials.GLMaterial`

        :param context: GL context the buffer belongs to.
        :type context: :class:`~harness_designer.gl.context.GLContext`
        """

        self.position = position
        self.angle = angle
        self.radius = radius
        self.material = material

        self.is_visible = True

        # Only the torus rings that are NOT currently the active axis
        # stay pickable -- the assembler in rotation_ring/__init__.py
        # flips this off for the active one (and the other two once a
        # protractor is showing).
        self.is_pickable = True

        self._tube_diameter_scale = tube_diameter_scale

        packed, count = _rotation_mesh.build_ring_mesh(tube_diameter_scale)

        with context:
            self._vbo = _vbo_handler.NonPooledVBOHandler(packed, count)
            self._vbo.acquire()

    @_check_types.do
    def rebuild(self, tube_diameter_scale: float, context: "_gl_context.GLContext") -> None:
        """
        Rebuild the mesh for a new tube thickness.

        Radius, position and angle are applied at render time and never need this.
        Nothing happens when the value is unchanged.

        :param tube_diameter_scale: Tube thickness as a fraction of the radius.
        :type tube_diameter_scale: float

        :param context: GL context the buffer belongs to.
        :type context: :class:`~harness_designer.gl.context.GLContext`
        """

        if tube_diameter_scale == self._tube_diameter_scale:
            return

        self._tube_diameter_scale = tube_diameter_scale
        packed, count = _rotation_mesh.build_ring_mesh(tube_diameter_scale)

        with context:
            self._vbo.update(packed, count)

    @_check_types.do
    def render(self, shaders: _shaders.ShaderProgram) -> None:
        """
        Draw the ring when it is visible.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        if not self.is_visible:
            return

        faces_program = shaders.faces

        with faces_program:
            self.material.set(faces_program)

            # Dimmed (a sibling axis's protractor is active) -- blend needs
            # to be explicitly enabled for the alpha RotationRing.set_dimmed()
            # wrote into materialDiffuse to actually show as transparency
            # rather than just darker lighting math. Depth-mask handling
            # for this handler's whole render is the caller's
            # responsibility now (canvas_base.py's _draw_scene renders
            # the handler before the tracked object itself, rather than
            # this method reasoning about what renders after it -- see
            # that method's own docstring) -- this draw just uses
            # whatever depth-mask state it's called with.
            # dimmed = float(self.material.diffuse[3]) < 1.0
            # if dimmed:
            #     GL.glEnable(GL.GL_BLEND)
            #     GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)

            scale = _point.Point(self.radius, self.radius, self.radius)

            self._vbo.render(faces_program, self.position, self.angle,
                             scale, None)

            # if dimmed:
            #     GL.glDisable(GL.GL_BLEND)

    @_check_types.do
    def hit_test(self, mouse_pos: _point.Point, camera: _camera_base.CameraBase,
                 tolerance: float = 6.0, samples: int = 64) -> bool:

        """
        Test whether the mouse is on the ring's band.

        Points round the circumference are projected to the screen and the mouse is
        compared with the resulting polyline.

        :param mouse_pos: Mouse position in screen coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param camera: Camera used for projection.
        :type camera: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase`

        :param tolerance: Hit distance in pixels.
        :type tolerance: float

        :param samples: Number of steps round the ring.
        :type samples: int

        :returns: ``True`` on a hit; ``False`` also when hidden or not pickable.
        :rtype: bool
        """

        if not self.is_visible or not self.is_pickable:
            return False

        px = float(mouse_pos.x)
        py = float(mouse_pos.y)

        prev = None
        for i in range(samples + 1):
            theta = 2.0 * math.pi * i / samples

            local = np.array(
                [math.cos(theta) * self.radius, math.sin(theta) * self.radius, 0.0],
                dtype=np.float32)

            world = self.angle @ local

            world_pt = _point.Point(
                float(self.position.x) + float(world[0]),
                float(self.position.y) + float(world[1]),
                float(self.position.z) + float(world[2]))

            screen = camera.ProjectPoint(world_pt)
            if screen is None:
                # Degenerate projection (behind the camera's own eye
                # plane, w == 0) -- skip this sample rather than connect
                # across it to a stale previous point.
                prev = None
                continue

            cur = (float(screen.x), float(screen.y))
            if prev is not None:
                if _hit_test.point_near_segment(
                        px, py, prev[0], prev[1], cur[0], cur[1], tolerance):

                    return True

            prev = cur

        return False

    @_check_types.do
    def delete(self, context: "_gl_context.GLContext") -> None:
        """
        Release the ring's GL buffer, ignoring a context that is gone.

        :param context: GL context the buffer belongs to.
        :type context: :class:`~harness_designer.gl.context.GLContext`
        """

        try:
            with context:
                self._vbo.release()
        except Exception:  # NOQA
            # Context may be unavailable during shutdown -- the buffer
            # dies with the context in that case.
            pass
