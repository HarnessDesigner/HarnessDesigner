# © 2025-2026 Kevin G. Schlosser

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
    Row-major (``matrix @ column_vector``) perspective projection matrix,
    equivalent to what ``gluPerspective`` would produce -- built locally
    here instead of applied via GLU and read back from GL.

    This is what replaced the old ``GLU.gluPerspective(65, aspect, 0.1,
    1000.0)`` call that used to run once in ``initializeGL()`` -- that
    call wrote into the legacy fixed-function ``GL_PROJECTION_MATRIX``
    register, which nothing reads anymore (no immediate-mode rendering
    exists in this codebase, and ``_set_shader_programs()`` uploads
    ``camera.projection`` -- the numpy array this function returns,
    stored via ``camera.set_view()`` -- directly as a shader uniform
    instead of reading that register back). Unlike the old call, this
    one runs every frame from ``_set_view()`` with the *current* aspect
    ratio, not a stale one frozen at construction time.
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
    3D perspective GL canvas -- the free-orbit camera view (housing/wire
    editor). See CanvasBase for the shared wx->Qt QOpenGLWidget lifecycle
    notes (paintGL/resizeGL/initializeGL, signals replacing wx events).

    Owns the perspective Camera, the floor grid, the headlight, and the
    focal-target indicator; _set_view() builds the perspective/look-at
    matrices this view specifically needs.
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
        Initialise the :class:`Canvas` instance.

        :param mainframe: Mainframe object.
        :type mainframe: :class:`_ui.MainFrame`

        :param config: Value for ``config``.
        :type config: :class:`_config.Config.editor_3d`

        :param size: Value for ``size``.
        :type size: :class:`QSize` | `None`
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
        Return the axis overlay.

        :rtype: :class:`_axis_overlay.Overlay`
        """

        return self.parent()._axis_overlay  # NOQA

    @_check_types.do
    def initializeGL(self) -> None:
        """
        Called once by Qt after the GL context is created.
        Qt guarantees the context is already current here — no makeCurrent needed.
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
        Bound to ``self.camera.position`` in :meth:`initializeGL` --
        must be a real bound method (not a lambda/free function):
        ``Point.bind()`` stores it as a ``weakref.WeakMethod``, which
        only works against an actual bound method's own ``__self__``.
        """

        _text.update_camera_tracking(self.camera)

    @_check_types.do
    def _create_focal_target(self) -> None:
        """
        Build the focal target if there isn't one and apply the persisted
        visibility. Needs the GL context (its sphere VBO), which
        :meth:`initializeGL` already has current.
        """

        if self._focal_target is not None:
            return

        with self.context:
            self._focal_target = _focal_target.FocalTarget(self)

        self.set_focal_target(self.config.focal_target.enable)

    @_check_types.do
    def create_focal_target(self) -> None:
        """
        Recreate the focal target after :meth:`delete_focal_target` -- when
        a project loads. A no-op if it already exists, and if this canvas
        hasn't created its GL context yet (nothing has shown it): then
        :meth:`initializeGL` builds the target itself when it does.
        """

        if not self.isValid():
            return

        self._create_focal_target()

    @_check_types.do
    def delete_focal_target(self) -> None:
        """
        Delete the focal target, releasing its slots in every view's
        bounds pools -- when a project unloads, before those pools are
        reset. Recreated by :meth:`create_focal_target`. A no-op if there
        isn't one.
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
        Show/hide the focal-target indicator -- called from the
        focal-target toggle button, and once at startup from
        initializeGL() with the persisted config value.

        Sets FocalTarget.is_visible directly; render() already checks
        that internally (`if not self.is_visible: return`), so nothing
        else needs to gate on it separately.

        :param flag: Whether the focal target should be visible.
        :type flag: bool
        """

        if self._focal_target is not None:
            self._focal_target.obj3d.is_visible = flag

    @_check_types.do
    def _set_view(self) -> None:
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
    def _set_axis_angle(self, angle: object) -> None:
        if self.axis_overlay is not None:
            self.axis_overlay.set_angle(angle)

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_3d.Base3D":
        return obj.obj3d

    @_check_types.do
    def _render_floor_after(self) -> None:
        try:
            self._floor.render(self._shaders)
        except:  # NOQA
            import traceback
            traceback.print_exc()
            raise

    @_debug.logfunc
    @_check_types.do
    def _on_draw(self) -> None:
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
