# © 2025-2026 Kevin G. Schlosser

"""
The OpenGL surface of the 3D view.
"""

from typing import TYPE_CHECKING, Union as _Union

from OpenGL import GL
import math
import numpy as np
from PySide6 import QtCore

from . import focal_target as _focal_target
from ... import debug as _debug
from ... import config as _config
from . import floor as _floor3d
from . import camera as _camera
from . import headlight as _headlight
from ... import logger as _logger
from ... import check_types as _check_types
from ...shapes import text as _text
from . import mouse_handler as _mouse_handler3d
from . import axis_overlay as _axis_overlay
from ..canvas_base import canvas_base as _canvas_base


if TYPE_CHECKING:
    from ... import ui as _ui
    from ...ui.dialogs import part_orientation as _part_orientation
    from ...ui.dialogs.housing_editor import housing_editor as _housing_editor
    from ...ui.dialogs.transition_editor import dialog as _transition_editor
    from ...objects.objects_3d import base_3d as _base_3d
    from ... import objects as _objects

_debug_config = _config.Config.debug.rendering3d

# Vertical field of view (degrees) of the 3D view's perspective projection --
# a module constant so anything that has to reason about what the camera can
# see (e.g. CanvasWindow's fit-to-project) uses the same value the renderer does.
FOV_DEGREES = 65.0


@_check_types.do
def _build_perspective_matrix(fov_deg: float, aspect: float,
                              near: float, far: float) -> np.ndarray:
    """
    Build a perspective projection matrix, like ``gluPerspective`` would.

    The matrix is row-major (``matrix @ column_vector``) and goes to the shaders as
    a uniform; nothing reads the fixed-function ``GL_PROJECTION_MATRIX``. It is
    built on every draw with the current aspect ratio.

    :param fov_deg: Vertical field of view in degrees.
    :type fov_deg: float

    :param aspect: Width divided by height.
    :type aspect: float

    :param near: Distance to the near clip plane.
    :type near: float

    :param far: Distance to the far clip plane.
    :type far: float

    :returns: The 4 x 4 projection matrix.
    :rtype: numpy.ndarray
    """

    f = 1.0 / math.tan(math.radians(fov_deg) / 2.0)

    matrix = np.zeros((4, 4), dtype=np.float32)
    matrix[0, 0] = f / aspect
    matrix[1, 1] = f
    matrix[2, 2] = (far + near) / (near - far)
    matrix[2, 3] = (2.0 * far * near) / (near - far)
    matrix[3, 2] = -1.0

    return matrix


class Canvas(_canvas_base.CanvasBase):
    """
    The 3D perspective GL canvas with a free-orbit camera.

    It owns the camera, floor, headlight and focal-target indicator, and builds
    the perspective and look-at matrices of this view in ``_set_view()``. See
    :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase` for the shared
    widget lifecycle.

    * camera: The :class:`~harness_designer.gl.canvas_3d.camera.Camera`.
    * axis_angle_changed: Signal carrying the camera's new direction to the axis
                          overlay. It is a signal because the overlay is a widget
                          and has to be told on the main thread.
    """

    camera: _camera.Camera = None
    _floor: _floor3d.Floor = None
    _mouse_handler: _mouse_handler3d.MouseHandler = None
    _editor_name = 'editor3d'

    # the camera's new direction for the axis overlay: a widget, so it is told on the main thread
    axis_angle_changed = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, mainframe: _Union["_ui.MainFrame", "_part_orientation.PartOrientationDialog", "_housing_editor.HousingEditorDialog", "_transition_editor.TransitionEditorDialog"],
                 config: _config.ConfigEditor3DType,
                 size: QtCore.QSize | None = None):
        """
        Create the canvas, its camera and its mouse handler.

        :param mainframe: The main window, or the dialog the canvas is part of.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame` |
            :class:`~harness_designer.ui.dialogs.part_orientation.PartOrientationDialog` |
            :class:`~harness_designer.ui.dialogs.housing_editor.housing_editor.HousingEditorDialog` |
            :class:`~harness_designer.ui.dialogs.transition_editor.dialog.TransitionEditorDialog`

        :param config: The 3D editor's config section.
        :type config: :class:`~harness_designer.config.Config.editor_3d`

        :param size: Initial widget size.
        :type size: PySide6.QtCore.QSize | None
        """

        self.bounds_manager = mainframe.bounds_manager.editor_3d

        super().__init__(mainframe, config, size)

        self.camera = _camera.Camera(self)
        self._mouse_handler = _mouse_handler3d.MouseHandler(self)

        self._headlight: _headlight.Headlight = None
        self._focal_target: _focal_target.FocalTarget = None

        # queued when emitted by the render thread, a plain call when the main thread draws
        self.axis_angle_changed.connect(self._set_axis_angle)

    @property
    @_check_types.do
    def axis_overlay(self) -> _axis_overlay.Overlay | None:
        """
        The axis gizmo held by the wrapping window.

        :returns: The overlay, or ``None`` if the window was built without one.
        :rtype: :class:`~harness_designer.gl.canvas_3d.axis_overlay.Overlay` | None
        """

        return self.parent()._axis_overlay  # NOQA

    @_check_types.do
    def initializeGL(self) -> None:
        """
        Create the floor, headlight and focal target in the new GL context.

        Qt calls this with the context already current. It also binds the camera
        position so camera-tracking text follows the camera.
        """

        try:
            self._floor = _floor3d.Floor(self)
            super().initializeGL()

            self._headlight = _headlight.Headlight(self)

            self._create_focal_target()

            # Keep every camera-tracking Text (currently just unlocked
            # notes) facing the camera -- see shapes.text.
            # update_camera_tracking's own docstring. Bound once, here,
            # rather than per-note, so a camera move recomputes every
            # tracked Text's angle in one batched pass instead of each
            # one independently redoing the same camera-position lookup
            # and matrix math.
            self.camera.position.bind(self._on_camera_moved_for_notes)

            self.update()
            self.repaint()

        except Exception as err:  # NOQA
            _logger.traceback(err, 'initializeGL')
            raise

    @_check_types.do
    def _on_camera_moved_for_notes(self, *_args) -> None:
        """
        Turn all camera-tracking text to face the camera.

        Bound to ``self.camera.position`` in :meth:`initializeGL`. One binding is used
        rather than one per note, so a camera move recomputes every tracked text in a
        single batch. It has to be a real bound method (not a lambda or free
        function): ``Point.bind()`` stores a ``weakref.WeakMethod``, which only works
        with a bound method.

        :param _args: Whatever the point callback passes; ignored.
        """

        _text.update_camera_tracking(self.camera)

    @_check_types.do
    def _create_focal_target(self) -> None:
        """
        Build the focal target if there is none and apply its saved visibility.

        It needs the GL context for its sphere VBO.
        """

        if self._focal_target is not None:
            return

        with self.context:
            self._focal_target = _focal_target.FocalTarget(self)

        self.set_focal_target(self.config.focal_target.enable)

    @_check_types.do
    def create_focal_target(self) -> None:
        """
        Recreate the focal target after :meth:`delete_focal_target`.

        Used when a project loads. Does nothing if it exists already, or if this canvas
        has no GL context yet (nothing has shown it); :meth:`initializeGL` then builds
        it.
        """

        if not self.isValid():
            return

        self._create_focal_target()

    @_check_types.do
    def delete_focal_target(self) -> None:
        """
        Delete the focal target, if there is one.

        This releases its slots in every view's bounds pools, so it is done when a
        project unloads, before those pools are reset.
        """

        focal_target = self._focal_target
        if focal_target is None:
            return

        # Cleared first: nothing may draw a half-deleted target.
        self._focal_target = None

        focal_target.delete()

    @_check_types.do
    def set_focal_target(self, flag: bool) -> None:
        """
        Show or hide the focal-target indicator.

        Called by the toggle button and once at startup with the saved setting. The
        target's own ``render()`` checks ``is_visible``, so nothing else has to.

        :param flag: Whether the focal target is visible.
        :type flag: bool
        """

        if self._focal_target is not None:
            self._focal_target.obj3d.is_visible = flag

    @_check_types.do
    def _set_view(self) -> None:
        """
        Clear the frame and give the camera this draw's matrices.

        The far clip distance is the floor grid size squared.
        """

        if self.size:
            w, h = self.size
        else:
            w = self.width()
            h = self.height()

        aspect = w / float(h) if h else 1.0

        f_size = self.config.floor.grid.size ** 2

        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glEnable(GL.GL_PROGRAM_POINT_SIZE)
        GL.glLineWidth(2.0)

        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)

        fov_deg = FOV_DEGREES
        near = 0.1
        far = float(math.sqrt(f_size * f_size))

        projection = _build_perspective_matrix(fov_deg, aspect, near, far)
        modelview = _camera.build_lookat_matrix(
            self.camera.position.as_numpy, self.camera.forward, self.camera.up)

        self.camera.set_view(projection, modelview, fov_deg)

    @_check_types.do
    def _set_axis_angle(self, angle) -> None:
        """
        Pass a new camera direction on to the axis overlay, if there is one.

        :param angle: The direction vector (the camera's forward direction).
        :type angle: 
        """

        if self.axis_overlay is not None:
            self.axis_overlay.set_angle(angle)

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_3d.Base3D":
        """
        Get the 3D view of an object.

        :param obj: The object.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`

        :returns: ``obj.obj3d``.
        :rtype: :class:`~harness_designer.objects.objects_3d.base_3d.Base3D`
        """

        return obj.obj3d

    @_check_types.do
    def _render_floor_after(self) -> None:
        """
        Draw the floor, after the scene objects.

        An exception is printed and raised again.
        """

        try:
            self._floor.render(self._shaders)
        except:  # NOQA
            import traceback
            traceback.print_exc()
            raise

    @_debug.logfunc
    @_check_types.do
    def _on_draw(self) -> None:
        """
        Draw a frame: the base scene, then the headlight and focal target.

        The camera's direction is then sent out for the axis overlay.
        """

        super()._on_draw()

        try:
            self._headlight.set(self._shaders)
        except Exception as err:  # NOQA
            _logger.traceback(err, 'headlight error')

        if self._focal_target is not None:
            # No visibility check needed here -- render() already checks
            # is_visible internally (set_focal_target() is the one place
            # that toggles it) and no-ops if it's off. render() binds
            # whichever program(s) it needs itself.
            try:
                self._focal_target.obj3d.render(self._shaders)
            except Exception as err:  # NOQA
                _logger.traceback(err, 'focal target error')

        self.axis_angle_changed.emit((self.camera.position - self.camera.focal_position).inverse)
