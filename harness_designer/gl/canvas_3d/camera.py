# © 2025-2026 Kevin G. Schlosser

"""
The free-orbit camera of the 3D view.
"""

from typing import TYPE_CHECKING

import numpy as np

from ...geometry import point as _point
from ... import check_types as _check_types
from ..canvas_base import camera_base as _camera_base
from .. import events as _events
from .. import scene_gate as _scene_gate


if TYPE_CHECKING:
    from . import canvas as _canvas


@_check_types.do
def build_lookat_matrix(position: np.ndarray, forward: np.ndarray,
                        up: np.ndarray) -> np.ndarray:
    """
    Build the view matrix of a camera, like ``gluLookAt`` would.

    The matrix is row-major (``matrix @ column_vector``) and is built here instead
    of applied through GLU and read back from GL. It lives in this module, not in
    ``canvas.py`` (which calls it from its ``_set_view()``), so that
    :meth:`Camera.set` can call it too. It is pure numpy, with no GL state.

    :param position: World position of the camera eye.
    :type position: numpy.ndarray

    :param forward: Normalized viewing direction.
    :type forward: numpy.ndarray

    :param up: Up vector, expected already orthogonal to *forward* (as produced by
               ``CameraBase._calculate_camera()``).
    :type up: numpy.ndarray

    :returns: The 4 x 4 view matrix.
    :rtype: numpy.ndarray
    """

    side = np.cross(forward, up)  # NOQA

    matrix = np.identity(4, dtype=np.float32)
    matrix[0, 0:3] = side
    matrix[1, 0:3] = up
    matrix[2, 0:3] = -forward
    matrix[0, 3] = -np.dot(side, position)
    matrix[1, 3] = -np.dot(up, position)
    matrix[2, 3] = np.dot(forward, position)

    return matrix


class Camera(_camera_base.CameraBase):
    """
    Free-orbit perspective camera of the 3D view.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas"):
        """
        Create the camera in its starting position above and in front of the origin.

        :param canvas: The 3D canvas the camera belongs to.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas.Canvas`
        """

        super().__init__(canvas)
        self._position = _point.Point(0.0, self.canvas.config.floor.ground_height + 100.0, 75.0)

    @_scene_gate.changes_canvas
    @_check_types.do
    def Reset(self) -> None:
        """
        Return the camera to its home position, with the eye's Z at 75.
        """

        super().Reset()
        self._position.z = 75.0

    @_check_types.do
    def MoveRigTo(self, eye_position: np.ndarray) -> None:
        """
        Put the camera eye at a position, moving the focal point with it.

        This is a rigid translation of the whole rig, so the distance between the two
        and the viewing direction stay exactly as they are. The mechanics are those of
        :meth:`CenterOn` and :meth:`Dolly` (position and focal position each written
        once, with the first write's recompute suppressed through ``_updating_rig``),
        aimed at an absolute eye position instead of a delta or a focal target.

        :param eye_position: World position for the camera eye.
        :type eye_position: numpy.ndarray
        """

        move = np.asarray(eye_position, dtype=np.float64) - self._position.as_numpy

        self._is_dirty = True

        self._updating_rig = True
        self._position += move
        self._updating_rig = False

        self._focal_position += move

        self._send_event(_events.EVT_GL_CAMERA_WALK)

    @_check_types.do
    def set(self) -> None:
        """
        Refresh the basis vectors and, after a move, the view matrices too.

        The base class only refreshes the basis vectors. If the camera actually moved,
        the view, clip and inverse clip matrices are rebuilt here as well instead of
        waiting for the next paint's ``_set_view()``. This is needed because
        ``_refresh_active_hover`` (called by every movement method's ``_send_event``,
        so a keyboard zoom with the mouse held still triggers it) runs right after the
        move, well before the next ``_on_draw()``: an add handler's
        ``get_position_on_focal_plane`` / ``UnprojectPoint`` calls would otherwise read
        the matrices of the position the camera had before the move. Painting still
        happens on its own schedule; this only runs the CPU side of the math early.

        The stored projection and field of view are reused, as a camera move never
        changes them. Does nothing extra before the first ``_set_view()``, as nothing
        can be hovering over an add handler before the canvas has painted once.
        """

        # CameraBase.set() only recomputes _calculate_camera() output if
        # dirty; it never clears the flag itself (set_view() does), so
        # checking is_dirty AFTER the super() call still reflects
        # whether this camera actually moved since the last set_view().
        super().set()

        if self.is_dirty and self._projection is not None:
            modelview = build_lookat_matrix(
                self.position.as_numpy, self.forward, self.up)
            self.set_view(self._projection, modelview, self._fov)
