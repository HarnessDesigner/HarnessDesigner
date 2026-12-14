# © 2025-2026 Kevin G. Schlosser

"""
OpenGL canvas of the Peg Board Editor.

Provides the floor grid, the locked top-down camera, the mouse handler and the
orthographic projection on top of
:class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`.
"""

from typing import TYPE_CHECKING

from OpenGL import GL
import numpy as np
from PySide6 import QtCore

from ... import config as _config
from . import floor as _floor2d
from . import mouse_handler as _mouse_handler2d
from . import camera as _camera
from ..canvas_base import canvas_base as _canvas_base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui
    from ... import objects as _objects
    from ...objects.objectsvar import base_var as _base_var


class Canvas(_canvas_base.CanvasBase):
    """
    GL surface of the Peg Board Editor.

    Draws each placed part's ``objpegboard`` view under a straight-down
    orthographic camera with a fixed, angled light.

    Public attributes:

    * camera: The editor's :class:`~harness_designer.gl.canvas_pegboard.camera.Camera`.
    * bounds_manager: The peg board editor's bounds manager, taken from the main
                      frame.
    """

    _floor: _floor2d.Floor = None
    camera: _camera.Camera = None
    _mouse_handler: _mouse_handler2d.MouseHandler = None
    _editor_name = 'editor_pegboard'

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 config: _config.ConfigEditorPegboardType = None,
                 size: QtCore.QSize | None = None):

        """
        Create the canvas with its camera and mouse handler.

        :param mainframe: Application main frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param config: Peg board editor configuration.
        :type config: :class:`~harness_designer.config.Config.editor_pegboard`

        :param size: Size of the virtual canvas.
        :type size: :class:`PySide6.QtCore.QSize` | None
        """

        self.bounds_manager = mainframe.bounds_manager.editor_pegboard

        super().__init__(mainframe, config, size)

        self.camera = _camera.Camera(self)
        self._mouse_handler = _mouse_handler2d.MouseHandler(self)

    @_check_types.do
    def set_draw_floor(self, value: bool) -> None:
        """
        Show or hide the reference grid.

        The state is stored in the editor configuration.

        :param value: New grid visibility state.
        :type value: bool
        """

        self.config.floor.enable = bool(value)
        self._floor.set(self.config.floor.enable)
        self.update()

    @_check_types.do
    def initializeGL(self) -> None:
        """
        Do the one-time GL setup.

        Creates the floor before running the base class setup. Qt guarantees the
        context is already current here.
        """

        self._floor = _floor2d.Floor(self)

        super().initializeGL()

        GL.glDepthFunc(GL.GL_LESS)

    @_check_types.do
    def resizeGL(self, width: int, height: int) -> None:
        """
        Record the new size and set the viewport.

        Called by Qt on resize, with the context already current.

        :param width: New width in pixels.
        :type width: int

        :param height: New height in pixels.
        :type height: int
        """

        self.size = (width, height)
        GL.glViewport(0, 0, width, height)
        self.update()

    @_check_types.do
    def _render_floor_after(self) -> None:
        """
        Draw the floor grid.

        An exception is printed to stderr and raised again.
        """

        try:
            self._floor.render(self._shaders)
        except:  # NOQA
            import traceback
            traceback.print_exc()
            raise

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_var.BaseVar":
        """
        Get the view of an object that this canvas draws.

        :param obj: Project object.
        :type obj: :class:`~harness_designer.objects.ObjectBase`

        :returns: The object's peg board view.
        :rtype: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`
        """

        return obj.objpegboard

    @property
    @_check_types.do
    def light_position(self) -> np.ndarray:
        """
        Fixed light position, angled off vertical.

        See the docstring of ``CanvasBase.light_position`` for why the base's camera
        eye default (coincident with a permanently straight-down camera) gives flat,
        shadeless lighting here. The light is offset from the current focal point
        (not the camera eye) so panning does not leave it behind, and is independent
        of zoom (``camera.distance``) so it does not dim or brighten as the user
        zooms.

        :returns: World position of the light as a 3 element array.
        :rtype: numpy.ndarray
        """

        focal = self.camera.focal_position.as_numpy
        return focal + np.array([300.0, 500.0, -300.0], dtype=np.float32)

    @property
    @_check_types.do
    def view_position(self) -> np.ndarray:
        """
        Eye position used for shading, a fixed offset from the focal point.

        This is NOT ``camera.position``. See the docstring of
        ``CanvasBase.view_position`` for why the base's camera eye default is wrong
        here: this camera's ``position.y`` IS its zoom distance
        (``Camera.distance``), so it can sit as little as 10 world units above the
        board when zoomed in, close enough that ``viewDir`` (the fragment shader in
        ``faces.py``) swings sharply across even a modest length surface instead of
        the near-constant direction a genuine orthographic eye at infinity gives.
        That was confirmed 2026-09-13 as the cause of a wire's cylinder appearing to
        taper to a point at each end when zoomed in.

        The same fixed offset as :attr:`light_position` is reused, for the same zoom
        independence reason: it was already correct for a far, angled light, and is
        equally fine as a stand-in eye since a top-down view's specular highlight is
        only a rough shape cue.

        :returns: World position of the eye as a 3 element array.
        :rtype: numpy.ndarray
        """

        focal = self.camera.focal_position.as_numpy
        return focal + np.array([300.0, 500.0, -300.0], dtype=np.float32)

    @_check_types.do
    def _set_view(self) -> None:
        """
        Build the orthographic projection matrix and store it on the camera.

        The visible box is the same one ``Camera.screen_to_world`` and
        ``Camera.world_to_screen`` use (``world_per_pixel = distance / 1000.0``,
        centered on ``focal_position.x``/``.z``). The matrix is computed locally
        instead of being applied through ``GL.glOrtho`` and read back from GL.

        This is a failsafe only: it is rebuilt when the camera has actually moved
        (marked dirty by the camera's own pan and zoom methods), not on every frame.
        The render surface is a fixed virtual size that a plain window resize never
        changes, so there is no other source of staleness to guard against here.
        Nothing is done if the canvas has no size yet.
        """

        if not self.camera.is_dirty:
            return

        if self.size is None:
            return

        width, height = self.size
        if width == 0 or height == 0:
            return

        world_per_pixel = self.camera.distance / 1000.0
        half_width = (width / 2.0) * world_per_pixel
        half_height = (height / 2.0) * world_per_pixel

        focal_x, _, focal_z = self.camera.focal_position.as_float

        left = focal_x - half_width
        right = focal_x + half_width
        bottom = focal_z - half_height
        top = focal_z + half_height

        # modelview is identity (see below) -- world Y feeds directly into
        # this near/far range with no camera-relative transform in between,
        # so it's really just "how much of the world's Y axis is visible."
        # `near` needs to clear the floor, drawn at y=-100.0 (see
        # gl.shaders.grid2d's own vertex shader); `far` needs real headroom
        # above it for real part geometry, inherited from canvas_schematic's
        # own Phase 1 skeleton as a +1.0 placeholder that's invisible there
        # (schematic draws small symbolic flat primitives) but clips away
        # virtually all real geometry here, since the peg board reuses
        # actual physical-scale 3D part meshes (tens to hundreds of mm
        # tall) sitting above the floor -- widened to this file's own
        # 1000-unit world-scale convention (see world_per_pixel above) so
        # real part geometry is never clipped regardless of how tall it is.
        near, far = -101.0, 1000.0

        # modelview is identity, so this projection alone has to pick which
        # world axis is "depth" -- gl_Position = projection * vec4(world, 1)
        # in faces.py's vertex shader means matrix ROW 1 reads the vertex's
        # Y component and ROW 2 reads its Z component, regardless of which
        # world axis the bounds used to build that row came from. Row 1
        # (screen-vertical) reads column 2 (world Z), row 2 (depth) reads
        # column 1 (world Y).
        #
        # Row 1 only is negated (both the scale AND the paired translation
        # term, to keep a valid [-1,1] range) -- this camera is permanently
        # locked looking straight down -Y. Verified against the actual
        # render-matrix vectors the free 3D camera uses (`side = cross(
        # forward, up)`/`up = cross(forward, right)` from gl.canvas_3d.
        # camera.build_lookat_matrix/CameraBase._calculate_camera -- NOT
        # camera.right directly, which is the negative of `side` and is a
        # separate, distinct inconsistency in this codebase), taken to
        # their continuous limit as forward approaches straight down (-Y)
        # from the same +Z side the app's default camera sits on: side
        # stays (1,0,0) (row 0 was already correct, confirmed 2026-09-11
        # against a real dragged-object test in the 3D editor), up becomes
        # (0,0,-1) for a camera ABOVE looking down. The un-negated row 1
        # below matched up=(0,0,1) instead -- exactly what the same limit
        # gives for a camera BELOW the board looking up, which is why
        # housings rendered showing their underside instead of their top.
        projection = np.zeros((4, 4), dtype=np.float32)
        projection[0, 0] = 2.0 / (right - left)
        projection[1, 2] = -2.0 / (top - bottom)
        projection[2, 1] = -2.0 / (far - near)
        projection[0, 3] = -(right + left) / (right - left)
        projection[1, 3] = (top + bottom) / (top - bottom)
        projection[2, 3] = -(far + near) / (far - near)
        projection[3, 3] = 1.0

        modelview = np.identity(4, dtype=np.float32)

        self.camera.set_view(projection, modelview)
