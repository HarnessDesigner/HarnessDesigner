# © 2025-2026 Kevin G. Schlosser

"""
OpenGL canvas of the Schematic Editor.

Provides the floor grid, the locked top-down camera, the mouse handler and the
orthographic projection on top of
:class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`.
"""

from typing import TYPE_CHECKING

from OpenGL import GL
import numpy as np
from PySide6 import QtCore

from ... import config as _config
from . import camera as _camera
from . import mouse_handler as _mouse_handler2d
from ... import check_types as _check_types
from ..canvas_base import canvas_base as _canvas_base
from . import floor as _floor2d


if TYPE_CHECKING:
    from ... import ui as _ui
    from ... import objects as _objects
    from ...objects.objectsvar import base_var as _base_var


class Canvas(_canvas_base.CanvasBase):
    """
    GL surface of the Schematic Editor.

    Draws each object's ``objschematic`` view under a straight-down orthographic
    camera with a fixed, angled light.

    Public attributes:

    * camera: The editor's
              :class:`~harness_designer.gl.canvas_schematic.camera.Camera`.
    * bounds_manager: The schematic editor's bounds manager, taken from the main
                      frame.
    """

    _floor: _floor2d.Floor = None
    camera: _camera.Camera = None
    _mouse_handler: _mouse_handler2d.MouseHandler = None
    _editor_name = 'editor2d'
    _debug_frame_end = True  # DEBUG (temporary) -- see CanvasBase._on_draw

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 config: _config.ConfigEditorSchematicType,
                 size: QtCore.QSize | None = None):
        """
        Create the canvas with its camera and mouse handler.

        :param mainframe: Application main frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param config: Schematic editor configuration.
        :type config: :class:`~harness_designer.config.Config.editor_schematic`

        :param size: Size of the virtual canvas.
        :type size: :class:`PySide6.QtCore.QSize` | None
        """

        self.bounds_manager = mainframe.bounds_manager.editor_schematic

        super().__init__(mainframe, config, size)

        self.camera = _camera.Camera(self)
        self._mouse_handler = _mouse_handler2d.MouseHandler(self)

    # ------------------------------------------------------------------
    # Object management
    # ------------------------------------------------------------------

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

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_var.BaseVar":
        """
        Get the view of an object that this canvas draws.

        :param obj: Project object.
        :type obj: :class:`~harness_designer.objects.ObjectBase`

        :returns: The object's schematic view.
        :rtype: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`
        """

        return obj.objschematic

    @_check_types.do
    def add_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Register an object with the canvas, unless it is an unfinished wire.

        A wire with a dangling end (not connected to a terminal or splice at both
        ends) is never drawn or picked in the schematic view; it gets registered for
        real once ``wire_routing.reroute.on_wire_attached`` calls back in after both
        ends attach. A duplicate entry is guarded against, since that later call
        invokes this again rather than assuming the wire was never registered.

        A repaint is requested once the object is registered. The ``Refresh()`` in
        ``CanvasBase.add_object`` is a no-op (it runs inside ``with self:``, which
        ``Refresh()`` treats as "batching, don't repaint"), and unlike the 3D and peg
        board views a schematic object has no model load step whose ``_set_model()``
        refreshes afterwards, so without this nothing repaints while a project's
        objects load. An outer ``with canvas:`` batch is still respected.

        :param obj: Object to register.
        :type obj: :class:`~harness_designer.objects.ObjectBase`
        """

        if obj.is_wire and not obj.is_connected:
            return

        if obj in self._objects:
            return

        super().add_object(obj)

        # Ask for a repaint now that the object is really registered.
        # CanvasBase.add_object's own Refresh() is a no-op (it runs inside
        # `with self:`, which Refresh() treats as "batching, don't
        # repaint"), and unlike the 3D/peg board views, a schematic
        # object has no model-load step whose _set_model() refreshes
        # afterwards -- so without this nothing repaints as a project's
        # objects load. Still respects an outer `with canvas:` batch.
        self.Refresh()

    @_check_types.do
    def add_preview_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Register a wire that is still being drawn so that it is rendered.

        One end of the wire is not attached yet, which :meth:`add_object` deliberately
        refuses. The wire is removed like any other object when it is deleted or the
        drawing is cancelled; once it is fully attached :meth:`add_object` finds it
        already registered.

        :param obj: The wire being placed.
        :type obj: :class:`~harness_designer.objects.ObjectBase`
        """

        if obj in self._objects:
            return

        super().add_object(obj)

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
        near, far = -101.0, 1000.0

        # See gl.canvas_pegboard.canvas.Canvas._set_view for the full
        # explanation -- modelview is identity, so gl_Position = projection
        # * vec4(world, 1) in faces.py's vertex shader means matrix ROW 1
        # reads the vertex's Y component and ROW 2 reads its Z component,
        # regardless of which world axis the bounds used to build that row
        # came from. Row 1 (screen-vertical) reads column 2 (world Z), row 2
        # (depth) reads column 1 (world Y).
        #
        # Row 1 only is negated (both the scale AND the paired translation
        # term, to keep a valid [-1,1] range) for the same reason as
        # canvas_pegboard's own fix: this locked top-down camera's correct
        # screen mapping is side=(1,0,0)/up=(0,0,-1) (verified against the
        # free 3D camera's actual render-matrix vectors, `side = cross(
        # forward, up)`, taken to their continuous limit approaching
        # straight down -- row 0 was already correct), not the un-negated
        # up=(0,0,1) this used to encode (which is what a camera BELOW the
        # view looking up would need). Confirmed 2026-09-11 (Kevin).
        # Previously "invisible" here because schematic's own flat
        # rectangle symbols (objects_schematic/*) have no real depth
        # extent to reveal a Y/Z mixup -- but this Z-axis flip DOES change
        # screen-space vertical placement, so every schematic symbol
        # position/rotation computed assuming the old (backwards) mapping
        # needs re-deriving against this corrected one -- tracked
        # separately, not fixed as part of this change.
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
