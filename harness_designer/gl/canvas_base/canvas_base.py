# © 2025-2026 Kevin G. Schlosser

from typing import Any
from typing import Union as _Union
from typing import Self as _Self, TYPE_CHECKING

import collections
import threading
import time
import types
from OpenGL import GL
import ctypes
import weakref
import numpy as np
from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtOpenGL
from PySide6 import QtOpenGLWidgets
from PySide6 import QtWidgets

from .. import shaders as _shaders
from .. import surface_format as _surface_format
from ... import app as _app
from ... import debug as _debug
from ... import config as _config
from .. import culling as _culling
from .. import wire_batch as _wire_batch
from ... import logger as _logger
from ... import crash_dump as _crash_dump
from ... import check_types as _check_types
from ... import bounds as _bounds
from . import camera_base as _camera_base
from . import drag_pointer as _drag_pointer
from . import floor_base as _floor_base
from . import key_handler as _key_handler
from . import scene_light as _scene_light
from . import mouse_handler_base as _mouse_handler_base
from . import stats_overlay as _stats_overlay
from . import render_thread as _render_thread
from .. import scene_gate as _scene_gate


if TYPE_CHECKING:
    from ... import ui as _ui
    from ...ui.dialogs import part_orientation as _part_orientation
    from ...ui.dialogs.housing_editor import housing_editor as _housing_editor
    from ...ui.dialogs.transition_editor import dialog as _transition_editor
    from ... import objects as _objects
    from ...objects.objectsvar import base_var as _base_var

MOUSE_REVERSE_Y_AXIS = _config.MOUSE_REVERSE_Y_AXIS
MOUSE_REVERSE_X_AXIS = _config.MOUSE_REVERSE_X_AXIS

_debug_config = _config.Config.debug.rendering3d
_performance_config = _config.Config.debug.performance
_opengl_config = _config.Config.debug.opengl
_graphics_config = _config.Config.graphics

# The frame rate is the frames painted over a window this long (seconds);
# a gap between two paints longer than the idle gap means nothing was
# repainting (the scene was still), so the window starts over instead of
# reporting a near-zero rate.
_STATS_WINDOW = 0.5
_STATS_IDLE_GAP = 1.0

# The averaged frame rate: the per-frame rate (1 / time since the previous
# paint) of the last this-many frames, a FIFO (the newest goes on the back,
# the oldest falls off the front).
_STATS_AVG_SAMPLES = 20

# the culling worker pool is one per process and takes one cull at a time
_CULL_LOCK = threading.Lock()


class CanvasEventFilter(QtCore.QObject):
    """Represent a canvas event filter in :mod:`harness_designer.gl.canvas3d.canvas`.

    UNKNOWN details are inferred from the class name and surrounding code.
    """

    @_check_types.do
    def __init__(self, canvas: "CanvasBase"):
        """Initialise the :class:`CanvasEventFilter` instance.

        UNKNOWN details are inferred from the callable name and signature.

        :param canvas: Canvas instance.
        :type canvas: UNKNOWN
        """
        self.canvas = canvas  # Qt: install event filter instead of canvas.Bind()

        super().__init__()
        canvas.installEventFilter(self)

    @_check_types.do
    def eventFilter(self, obj: QtCore.QObject, event: QtCore.QEvent) -> bool:
        """Execute the event filter operation.

        UNKNOWN details are inferred from the callable name and signature.

        :param obj: Object instance to operate on.
        :type obj: UNKNOWN
        :param event: Event object.
        :type event: UNKNOWN
        :returns: Return value. UNKNOWN details.
        :rtype: UNKNOWN
        """
        if obj != self.canvas:
            return False

        t = event.type()

        # QtCore.QEvent.Type.ActionAdded
        # QtCore.QEvent.Type.ActionChanged
        # QtCore.QEvent.Type.ActionRemoved
        # QtCore.QEvent.Type.ActivationChange
        # QtCore.QEvent.Type.ApplicationActivate
        # QtCore.QEvent.Type.ApplicationActivated
        # QtCore.QEvent.Type.ApplicationDeactivate
        # QtCore.QEvent.Type.ApplicationFontChange
        # QtCore.QEvent.Type.ApplicationLayoutDirectionChange
        # QtCore.QEvent.Type.ApplicationPaletteChange
        # QtCore.QEvent.Type.ApplicationStateChange
        # QtCore.QEvent.Type.ApplicationWindowIconChange
        # QtCore.QEvent.Type.ChildAdded
        # QtCore.QEvent.Type.ChildPolished
        # QtCore.QEvent.Type.ChildRemoved
        # QtCore.QEvent.Type.ChildWindowAdded
        # QtCore.QEvent.Type.ChildWindowRemoved
        # QtCore.QEvent.Type.Clipboard
        # QtCore.QEvent.Type.Close
        # QtCore.QEvent.Type.CloseSoftwareInputPanel
        # QtCore.QEvent.Type.ContentsRectChange
        # QtCore.QEvent.Type.ContextMenu
        # QtCore.QEvent.Type.CursorChange
        # QtCore.QEvent.Type.DeferredDelete
        # QtCore.QEvent.Type.DevicePixelRatioChange
        # QtCore.QEvent.Type.DragEnter
        # QtCore.QEvent.Type.DragLeave
        # QtCore.QEvent.Type.DragMove
        # QtCore.QEvent.Type.Drop
        # QtCore.QEvent.Type.DynamicPropertyChange
        # QtCore.QEvent.Type.EnabledChange
        # QtCore.QEvent.Type.Enter
        # QtCore.QEvent.Type.EnterEditFocus
        # QtCore.QEvent.Type.EnterWhatsThisMode
        # QtCore.QEvent.Type.Expose
        # QtCore.QEvent.Type.FileOpen
        # QtCore.QEvent.Type.FocusIn
        # QtCore.QEvent.Type.FocusOut
        # QtCore.QEvent.Type.FocusAboutToChange
        # QtCore.QEvent.Type.FontChange
        # QtCore.QEvent.Type.Gesture
        # QtCore.QEvent.Type.GestureOverride
        # QtCore.QEvent.Type.GrabKeyboard
        # QtCore.QEvent.Type.GrabMouse
        # QtCore.QEvent.Type.GraphicsSceneContextMenu
        # QtCore.QEvent.Type.GraphicsSceneDragEnter
        # QtCore.QEvent.Type.GraphicsSceneDragLeave
        # QtCore.QEvent.Type.GraphicsSceneDragMove
        # QtCore.QEvent.Type.GraphicsSceneDrop
        # QtCore.QEvent.Type.GraphicsSceneHelp
        # QtCore.QEvent.Type.GraphicsSceneHoverEnter
        # QtCore.QEvent.Type.GraphicsSceneHoverLeave
        # QtCore.QEvent.Type.GraphicsSceneHoverMove
        # QtCore.QEvent.Type.GraphicsSceneMouseDoubleClick
        # QtCore.QEvent.Type.GraphicsSceneMouseMove
        # QtCore.QEvent.Type.GraphicsSceneMousePress
        # QtCore.QEvent.Type.GraphicsSceneMouseRelease
        # QtCore.QEvent.Type.GraphicsSceneMove
        # QtCore.QEvent.Type.GraphicsSceneResize
        # QtCore.QEvent.Type.GraphicsSceneWheel
        # QtCore.QEvent.Type.GraphicsSceneLeave
        # QtCore.QEvent.Type.Hide
        # QtCore.QEvent.Type.HideToParent
        # QtCore.QEvent.Type.HoverEnter
        # QtCore.QEvent.Type.HoverLeave
        # QtCore.QEvent.Type.HoverMove
        # QtCore.QEvent.Type.IconDrag
        # QtCore.QEvent.Type.IconTextChange
        # QtCore.QEvent.Type.InputMethod
        # QtCore.QEvent.Type.InputMethodQuery
        # QtCore.QEvent.Type.KeyboardLayoutChange
        # QtCore.QEvent.Type.KeyPress
        # QtCore.QEvent.Type.KeyRelease
        # QtCore.QEvent.Type.LanguageChange
        # QtCore.QEvent.Type.LayoutDirectionChange
        # QtCore.QEvent.Type.LayoutRequest
        # QtCore.QEvent.Type.Leave
        # QtCore.QEvent.Type.LeaveEditFocus
        # QtCore.QEvent.Type.LeaveWhatsThisMode
        # QtCore.QEvent.Type.LocaleChange
        # QtCore.QEvent.Type.NonClientAreaMouseButtonDblClick
        # QtCore.QEvent.Type.NonClientAreaMouseButtonPress
        # QtCore.QEvent.Type.NonClientAreaMouseButtonRelease
        # QtCore.QEvent.Type.NonClientAreaMouseMove
        # QtCore.QEvent.Type.MacSizeChange
        # QtCore.QEvent.Type.MetaCall
        # QtCore.QEvent.Type.ModifiedChange
        # QtCore.QEvent.Type.MouseButtonDblClick
        # QtCore.QEvent.Type.MouseButtonPress
        # QtCore.QEvent.Type.MouseButtonRelease
        # QtCore.QEvent.Type.MouseMove
        # QtCore.QEvent.Type.MouseTrackingChange
        # QtCore.QEvent.Type.Move
        # QtCore.QEvent.Type.NativeGesture
        # QtCore.QEvent.Type.OrientationChange
        # QtCore.QEvent.Type.Paint
        # QtCore.QEvent.Type.PaletteChange
        # QtCore.QEvent.Type.ParentAboutToChange
        # QtCore.QEvent.Type.ParentChange
        # QtCore.QEvent.Type.ParentWindowAboutToChange
        # QtCore.QEvent.Type.ParentWindowChange
        # QtCore.QEvent.Type.PlatformPanel
        # QtCore.QEvent.Type.PlatformSurface
        # QtCore.QEvent.Type.Polish
        # QtCore.QEvent.Type.PolishRequest
        # QtCore.QEvent.Type.QueryWhatsThis
        # QtCore.QEvent.Type.Quit
        # QtCore.QEvent.Type.ReadOnlyChange
        # QtCore.QEvent.Type.RequestSoftwareInputPanel
        # QtCore.QEvent.Type.Resize
        # QtCore.QEvent.Type.ScrollPrepare
        # QtCore.QEvent.Type.Scroll
        # QtCore.QEvent.Type.Shortcut
        # QtCore.QEvent.Type.ShortcutOverride
        # QtCore.QEvent.Type.Show
        # QtCore.QEvent.Type.ShowToParent
        # QtCore.QEvent.Type.SockAct
        # QtCore.QEvent.Type.StateMachineSignal
        # QtCore.QEvent.Type.StateMachineWrapped
        # QtCore.QEvent.Type.StatusTip
        # QtCore.QEvent.Type.StyleChange
        # QtCore.QEvent.Type.TabletMove
        # QtCore.QEvent.Type.TabletPress
        # QtCore.QEvent.Type.TabletRelease
        # QtCore.QEvent.Type.TabletEnterProximity
        # QtCore.QEvent.Type.TabletLeaveProximity
        # QtCore.QEvent.Type.TabletTrackingChange
        # QtCore.QEvent.Type.ThreadChange
        # QtCore.QEvent.Type.Timer
        # QtCore.QEvent.Type.ToolBarChange
        # QtCore.QEvent.Type.ToolTip
        # QtCore.QEvent.Type.ToolTipChange
        # QtCore.QEvent.Type.TouchBegin
        # QtCore.QEvent.Type.TouchCancel
        # QtCore.QEvent.Type.TouchEnd
        # QtCore.QEvent.Type.TouchUpdate
        # QtCore.QEvent.Type.UngrabKeyboard
        # QtCore.QEvent.Type.UngrabMouse
        # QtCore.QEvent.Type.UpdateLater
        # QtCore.QEvent.Type.UpdateRequest
        # QtCore.QEvent.Type.WhatsThis
        # QtCore.QEvent.Type.WhatsThisClicked
        # QtCore.QEvent.Type.Wheel
        # QtCore.QEvent.Type.WinEventAct
        # QtCore.QEvent.Type.WindowActivate
        # QtCore.QEvent.Type.WindowBlocked
        # QtCore.QEvent.Type.WindowDeactivate
        # QtCore.QEvent.Type.WindowIconChange
        # QtCore.QEvent.Type.WindowStateChange
        # QtCore.QEvent.Type.WindowTitleChange
        # QtCore.QEvent.Type.WindowUnblocked
        # QtCore.QEvent.Type.WinIdChange
        # QtCore.QEvent.Type.ZOrderChange
        # QtCore.QEvent.Type.SafeAreaMarginsChange

        if t in (
            QtCore.QEvent.Type.MouseButtonPress,
            QtCore.QEvent.Type.MouseButtonRelease,
            QtCore.QEvent.Type.MouseButtonDblClick,
            QtCore.QEvent.Type.MouseMove,
            QtCore.QEvent.Type.Wheel
        ):
            if t != QtCore.QEvent.Type.MouseMove and t != QtCore.QEvent.Type.MouseButtonRelease:
                # A button press (or double click) or the wheel is the user
                # taking over the camera -- see CanvasBase.user_input_seen.
                self.canvas._user_input_seen = True  # NOQA

            # Copied and handed to the controlling worker, which has it handled on the main thread in order
            # (MouseHandlerBase.queue_event); the frame rate HUD times the handling there.
            self.canvas._mouse_handler.queue_event(event)  # NOQA

        elif t in (
            QtCore.QEvent.Type.KeyPress,
            QtCore.QEvent.Type.KeyRelease
        ):
            self.canvas._key_handler.handle_event(event)  # NOQA

        elif t == QtCore.QEvent.Type.FocusOut:
            # The canvas loses keyboard focus while a movement key is held
            # (a context menu or modal dialog opens, another dock gets
            # clicked, etc.) -- the KeyRelease that would normally clear
            # that key goes to whichever widget has focus now, never to
            # this filter, so without this the key stays "down" forever
            # and the camera keeps moving on its own after it's released.
            self.canvas._key_handler.clear_keys()  # NOQA

        # Mouse capture lost: Qt sends QEvent.Type.MouseButtonRelease with no
        # button held when the grab is broken externally.  For explicit
        # capture-lost notification we use QWidget.mouseGrabber() == None
        # after a grab was active.  The canvas calls this directly when
        # needed — see Canvas.changeEvent override (not required here).
        return super().eventFilter(obj, event)


class CanvasBase(QtOpenGLWidgets.QOpenGLWidget):
    """
    3D GL Engine — wx.glcanvas.GLCanvas → QOpenGLWidget

    All PyOpenGL rendering code (shaders, VBOs, materials, camera) is
    completely unchanged.  Only the canvas lifecycle changes:

        wx                          Qt
        ──────────────────────────  ────────────────────────────────────
        GLCanvas.__init__           QOpenGLWidget.__init__
        glcanvas.GLContext          managed by QOpenGLWidget internally
        SetCurrent(context)         makeCurrent()  (in GLContext.acquire)
        SwapBuffers()               automatically done by QOpenGLWidget
        EVT_PAINT → _on_paint       paintGL() override
        EVT_SIZE  → _on_size        resizeGL(w, h) override
        EVT_ERASE_BACKGROUND        not needed
        wx.PaintDC(self)            not needed
        wx.CallAfter(fn)            QTimer.singleShot(0, fn)
        GetSize() → wx.Size         self.width(), self.height()
        GetContentScaleFactor()     self.devicePixelRatio()

    Signals replace wx custom events (EVT_GL_*).  Each signal carries a
    single GL event data object (GLEvent / GLObjectEvent / GLKeyEvent /
    GLCaptureLostEvent) — all wx-free plain Python objects.

    The mouse/key handlers and all object-management code are unchanged.
    """

    # ------------------------------------------------------------------
    # Signals — replace wx EVT_GL_* custom events
    # Each carries a single GL event data object.
    # ------------------------------------------------------------------

    gl_object_selected = QtCore.Signal(object)
    gl_object_unselected = QtCore.Signal(object)
    gl_object_activated = QtCore.Signal(object)
    gl_object_right_click = QtCore.Signal(object)
    gl_empty_right_click = QtCore.Signal(object)
    gl_object_right_dclick = QtCore.Signal(object)
    gl_object_middle_click = QtCore.Signal(object)
    gl_object_middle_dclick = QtCore.Signal(object)
    gl_object_aux1_click = QtCore.Signal(object)
    gl_object_aux1_dclick = QtCore.Signal(object)
    gl_object_aux2_click = QtCore.Signal(object)
    gl_object_aux2_dclick = QtCore.Signal(object)
    gl_object_drag = QtCore.Signal(object)
    gl_key_down = QtCore.Signal(object)
    gl_key_up = QtCore.Signal(object)
    gl_mouse_move = QtCore.Signal(object)
    gl_left_down = QtCore.Signal(object)
    gl_left_up = QtCore.Signal(object)
    gl_left_dclick = QtCore.Signal(object)
    gl_right_down = QtCore.Signal(object)
    gl_right_up = QtCore.Signal(object)
    gl_right_dclick = QtCore.Signal(object)
    gl_middle_down = QtCore.Signal(object)
    gl_middle_up = QtCore.Signal(object)
    gl_middle_dclick = QtCore.Signal(object)
    gl_aux1_down = QtCore.Signal(object)
    gl_aux1_up = QtCore.Signal(object)
    gl_aux1_dclick = QtCore.Signal(object)
    gl_aux2_down = QtCore.Signal(object)
    gl_aux2_up = QtCore.Signal(object)
    gl_aux2_dclick = QtCore.Signal(object)
    gl_capture_lost = QtCore.Signal(object)

    gl_camera_zoom = QtCore.Signal(object)
    gl_camera_orbit = QtCore.Signal(object)
    gl_camera_walk = QtCore.Signal(object)
    gl_camera_truckpedistal = QtCore.Signal(object)
    gl_camera_rotate = QtCore.Signal(object)
    gl_camera_reset = QtCore.Signal(object)
    gl_camera_dolly = QtCore.Signal(object)

    # These next few attributes need to be created after super() is called
    _mouse_handler: _mouse_handler_base.MouseHandlerBase = None
    camera: _camera_base.CameraBase = None

    # Set by each subclass to the exact string MainFrame._set_selected
    # compares its own `source_editor` against ('editor3d'/'editor2d'/
    # 'editor_pegboard') -- see MouseHandlerBase.on_left_up, which stamps
    # `mainframe._selection_source_editor` with this so the editor a
    # selection click originated in is skipped when the other two views
    # decide whether to re-center on the newly selected object.
    _editor_name: str | None = None

    # This attribute needs to be created in an overrided initializeGL function
    # created before calling super().initializeGL
    _floor: _floor_base.FloorBase = None

    bounds_manager: _bounds.View = None

    # DEBUG (temporary): print a blank line at the end of every frame so
    # per-frame debug output can be told apart -- see _on_draw.
    _debug_frame_end: bool = False

    # `config` is a `Config.editor_3d`/`.editor_pegboard`/etc. *class*, not an
    # instance -- its metaclass is `ConfigDB`, a `type` subclass, so a bare
    # `type` annotation here would trip Cython's pure-Python-mode ArgTypeTest
    # (it rejects any `type` subclass) the moment a real config section is
    # passed in. Keep this `object`, not `type`.
    @_check_types.do
    def __init__(self, mainframe: _Union["_ui.MainFrame", "_part_orientation.PartOrientationDialog", "_housing_editor.HousingEditorDialog", "_transition_editor.TransitionEditorDialog"], config: _config.ConfigEditorBaseType, size: QtCore.QSize | None = None):
        """
        Initialise the :class:`CanvasBase` instance.

        :param mainframe: Parent object.
        :type mainframe: :class:`_ui.MainFrame`

        :param config: Config settings.

        :param size: Size of virtual canvas.
        :type size: :class:`QtCore.QSize` | `None`
        """

        super().__init__(None)

        # Internal format of the texture this widget renders into
        # (Config.graphics.texture_format); has to be set before the widget
        # is first shown/initialised, which is why it is the first thing here.
        self.setTextureFormat(_surface_format.texture_format())
        self.setUpdateBehavior(_surface_format.update_behavior())

        # held while the scene is being drawn into this canvas (its render thread, or a peg board print)
        self.frame_lock = threading.Lock()
        # held for the moment it takes to change the object lists, or to copy them for a frame
        self._scene_lock = threading.RLock()
        self._redraw_wanted = False
        # drawn into the picture while an object is dragged or turned; the system pointer is then hidden
        self._drag_pointer: _drag_pointer.Pointer | None = None
        self._pointer_hidden = False
        self._render_thread: _render_thread.RenderThread | None = None
        # set when this canvas's thread could not be started, so that every paint does not try (and log) again
        self._render_thread_failed = False
        # dialog canvases draw on the main thread
        self._threaded = not isinstance(mainframe, QtWidgets.QDialog)

        if self._threaded:
            # the render thread does the anti-aliasing; a finished picture cannot be copied into a multisampled widget
            widget_format = self.format()
            widget_format.setSamples(0)
            self.setFormat(widget_format)

            QtCore.QCoreApplication.instance().aboutToQuit.connect(self._stop_render_thread)

        self._gl_debug_logger: QtOpenGL.QOpenGLDebugLogger | None = None

        self._event_signals = {
            'gl_object_selected': self.gl_object_selected,
            'gl_object_unselected': self.gl_object_unselected,
            'gl_object_activated': self.gl_object_activated,
            'gl_object_right_click': self.gl_object_right_click,
            'gl_empty_right_click': self.gl_empty_right_click,
            'gl_object_right_dclick': self.gl_object_right_dclick,
            'gl_object_middle_click': self.gl_object_middle_click,
            'gl_object_middle_dclick': self.gl_object_middle_dclick,
            'gl_object_aux1_click': self.gl_object_aux1_click,
            'gl_object_aux1_dclick': self.gl_object_aux1_dclick,
            'gl_object_aux2_click': self.gl_object_aux2_click,
            'gl_object_aux2_dclick': self.gl_object_aux2_dclick,
            'gl_object_drag': self.gl_object_drag,
            'gl_key_down': self.gl_key_down,
            'gl_key_up': self.gl_key_up,
            'gl_mouse_move': self.gl_mouse_move,
            'gl_left_down': self.gl_left_down,
            'gl_left_up': self.gl_left_up,
            'gl_left_dclick': self.gl_left_dclick,
            'gl_right_down': self.gl_right_down,
            'gl_right_up': self.gl_right_up,
            'gl_right_dclick': self.gl_right_dclick,
            'gl_middle_down': self.gl_middle_down,
            'gl_middle_up': self.gl_middle_up,
            'gl_middle_dclick': self.gl_middle_dclick,
            'gl_aux1_down': self.gl_aux1_down,
            'gl_aux1_up': self.gl_aux1_up,
            'gl_aux1_dclick': self.gl_aux1_dclick,
            'gl_aux2_down': self.gl_aux2_down,
            'gl_aux2_up': self.gl_aux2_up,
            'gl_aux2_dclick': self.gl_aux2_dclick,
            'gl_capture_lost': self.gl_capture_lost,
            'gl_camera_zoom': self.gl_camera_zoom,
            'gl_camera_orbit': self.gl_camera_orbit,
            'gl_camera_walk': self.gl_camera_walk,
            'gl_camera_truckpedistal': self.gl_camera_truckpedistal,
            'gl_camera_rotate': self.gl_camera_rotate,
            'gl_camera_reset': self.gl_camera_reset,
            'gl_camera_dolly': self.gl_camera_dolly,
        }

        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)

        # Ensure depth buffering and double-buffering are active.
        # The model_preview canvas sets this explicitly; the main 3D canvas must too.
        # from PySide6.QtGui import QSurfaceFormat
        # fmt = QSurfaceFormat()
        # fmt.setDepthBufferSize(24)
        # fmt.setSwapBehavior(QSurfaceFormat.SwapBehavior.DoubleBuffer)
        # self.setFormat(fmt)

        self.mainframe = mainframe

        self.config = config
        self._mode = None

        # Set by the event filter on any mouse button press or wheel turn,
        # cleared by clear_user_input() -- see user_input_seen.
        self._user_input_seen = False

        from .. import context as _context

        # Create the GLContext wrapper for this widget.
        # Use it ONLY outside of initializeGL / resizeGL / paintGL —
        # Qt already makes the context current before calling those.
        self.context = _context.GLContext(self)

        self._init = False

        self._shaders = None

        self._last_culled = []
        self._object_refs = []
        self._objects_in_view = []
        self._object_addr_mapping = {}

        self._object_data = [[], [], [], [], [], [], [], [], [], []]

        # Frame rate / object count HUD (Config.debug.performance.show_stats)
        self._stats_overlay: _stats_overlay.StatsOverlay | None = None
        self._stats_frames = 0
        self._stats_paint_total = 0.0
        self._stats_repaint_total = 0.0
        self._stats_repaints = 0
        self._stats_mouse_total = 0.0
        self._stats_mouse_events = 0
        self._stats_busy_start = 0.0
        self._stats_busy_wall = 0.0
        self._stats_fps_samples: collections.deque = collections.deque(
            maxlen=_STATS_AVG_SAMPLES)

        self._stats_window_start = 0.0
        self._stats_last_paint = 0.0

        self.size = None

        self._selected = None
        self._objects = []
        self._ref_count = 0
        self._ref_lock = threading.Lock()

        # Set while a Refresh() from another thread is on its way to the main thread: one is enough, Qt merges the rest.
        self._refresh_pending = False
        self._virtual_w = None
        self._virtual_h = None

        # The view object (obj.obj3d / .objschematic / .objpegboard)
        # currently armed with an add/drag/rotation handler on THIS canvas
        # -- see MouseHandlerBase's dispatch, which routes every mouse
        # event here first when set. Sandboxed per canvas by construction:
        # each of the 3 canvases has its own CanvasBase instance and
        # therefore its own independent pointer, so an armed handler in one
        # view is untouched by mouse activity in another.
        self._active_handler_obj = None

        self._event_filter = CanvasEventFilter(self)

        if size is not None:
            self.resize(size)

        font = self.font()
        font.setPointSize(15)
        self.setFont(font)

        # Deferred (not module-level) import: mouse_handler transitively
        # imports objects.housing -> ... -> ui.dialogs.housing_editor ->
        # gl.canvas_3d -> needs canvas_base.CanvasBase already defined --
        # a module-level import here creates a circular import that fails
        # with "partially initialized module ... has no attribute
        # 'CanvasBase'" the first time anything imports gl.canvas_base
        # before gl.canvas_3d has. By construction time (__init__ actually
        # running, not just the class being defined) the whole module
        # graph has already settled, so the cycle doesn't apply here.
        self._key_handler = _key_handler.KeyHandler(self)
        self._scene_light: _scene_light.SceneLight = None

    # ------------------------------------------------------------------
    # Properties / mode
    # -----------------------------------------------------------------

    @property
    @_check_types.do
    def light_position(self) -> np.ndarray:
        """
        World-space position ``SceneLight.render()`` uploads as
        ``light_position``.

        Defaults to the camera's own eye position -- a light that moves
        with the camera, which is what the free-orbit 3D camera wants
        (paired with its own separate camera-mounted ``Headlight`` for
        specular). Overridden by the permanently top-down canvases
        (pegboard, schematic): a light coincident with a camera that's
        always looking straight down means every surface is lit from
        the same angle it's viewed from, which gives no shading
        gradient to read shape by -- see their own overrides.
        """

        return self.camera.position.as_numpy

    @property
    @_check_types.do
    def view_position(self) -> np.ndarray:
        """
        World-space position ``_set_shader_programs`` uploads as
        ``viewPosition`` -- ``faces.py``'s fragment shader uses this for
        ``viewDir = normalize(viewPosition - fragPositionGeom)``, driving
        specular highlight direction and the emissive rim term.

        Defaults to the camera's own eye position -- correct for the
        free-orbit 3D camera, where that's a genuine, meaningfully-far
        perspective eye point. Overridden by the permanently top-down,
        orthographic canvases (pegboard, schematic -- see ``Camera.
        distance``/``position.y`` on those cameras): there, ``camera.
        position`` is only ever ``focal_position`` offset by the CURRENT
        ZOOM distance, which can be as little as the camera's own
        ``_min_distance`` (10 world units) -- a ``viewPosition`` that
        close to the geometry makes ``viewDir`` swing sharply across
        even a modest-length surface (a wire segment, say), instead of
        the near-constant direction a true orthographic "eye at infinity"
        would give. Confirmed 2026-09-13 as the actual mechanism behind a
        live bug report: a peg-board wire's cylinder appeared to taper to
        a point at each end when zoomed in -- not a geometry bug at all,
        a specular falloff artifact from treating a zoom-close camera
        point as if it were a real, far perspective eye. ``light_position``
        already gets this same zoom-independence treatment for the exact
        same reason (see its own docstring) -- this is the same fix
        applied to the other camera-position-driven lighting uniform.
        """

        return self.camera.position.as_numpy

    @_check_types.do
    def set_mode(self, mode: int) -> None:
        """
        Set the mode.

        :param mode: Value for ``mode``.
        :type mode: int
        """

        self._mode = mode

    # ------------------------------------------------------------------
    # Object management (unchanged from wx version)
    # ------------------------------------------------------------------

    @_check_types.do
    def set_selected(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Set the selected.

        :param obj: Object instance to operate on.
        """

        self._selected = obj

    @_check_types.do
    def get_selected(self) -> _Union["_objects.ObjectBase", None]:
        """
        Return the selected.
        """

        return self._selected

    @property
    @_check_types.do
    def active_handler_obj(self) -> _Union["_base_var.BaseVar", None]:
        """
        The view object currently armed with an add/drag/rotation
        handler on this canvas, or ``None`` if nothing is armed.

        Set by a view object's own ``handle_interaction`` override the
        moment it decides to arm one (see ``objectsvar.base_var.BaseVar.
        handle_interaction``); cleared by ``MouseHandlerBase`` once that
        same object's ``is_handler_active`` goes False after a dispatched
        call.
        """

        return self._active_handler_obj

    @active_handler_obj.setter
    @_check_types.do
    def active_handler_obj(self, value: _Union["_base_var.BaseVar", None]) -> None:
        self._active_handler_obj = value

    @_check_types.do
    def add_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Add an object.

        :param obj: Object instance to operate on.
        """

        # This canvas's own view of *obj* (obj3d/objschematic/
        # objpegboard) -- never hardcoded to obj3d specifically, since
        # this base class is shared by all three canvases; see
        # _get_view_object's own per-canvas override.
        view_obj = self._get_view_object(obj)

        # None here means *obj*'s own facade hasn't actually assigned
        # this attribute yet -- reachable mid-construction, e.g. a
        # Model3D that finishes loading synchronously fires its
        # download_complete callback (see objects_pegboard.base_pegboard
        # ._set_model) which calls straight back into add_object()
        # before the constructor that's still running has stored the
        # just-built view onto the facade. Nothing meaningful to
        # register yet -- whatever outer construction is still in
        # progress calls its own add_object() once everything is
        # actually wired up, same as every object type's facade already
        # does (see e.g. objects.note.Note.__init__).
        if view_obj is None:
            return

        # A placeholder with no real geometry in THIS canvas at all --
        # e.g. a note placed via the 3D editor is a real Base3D there,
        # but an inert, position-less placeholder in the schematic/
        # pegboard views it doesn't belong to (see objects_3d.note.Note
        # .__init__'s own docstring) -- yet mainframe.add_object() fans
        # every object out to all three canvases unconditionally,
        # regardless of which one(s) it actually has real content in.
        # Nothing to cull for a view that isn't really there.
        if view_obj.position is None:
            return

        aabb_min, aabb_max = view_obj.aabb
        pos = view_obj.position.as_numpy
        is_opaque = view_obj.is_opaque

        obj_ref = weakref.ref(obj, self.__remove_obj_ref)
        obj_address = id(obj_ref)

        with self._scene_lock:
            found_container = self._object_data[0]
            container_len = 9999999999

            for container in self._object_data:
                if len(container) < container_len:
                    found_container = container
                    container_len = len(container)

            self._object_refs.append(obj_ref)
            self._object_addr_mapping[obj] = obj_address

            found_container.append([aabb_min, aabb_max, pos, is_opaque, obj_address])
            self._objects.append(obj)

        with self:
            self.Refresh()

    @_check_types.do
    def __remove_obj_ref(self, ref: weakref.ref) -> None:
        """
        Remove the obj ref.
        """

        with self._scene_lock:
            try:
                self._object_refs.remove(ref)
            except ValueError:
                pass

    @_check_types.do
    def remove_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Remove the object.

        :param obj: Object instance to operate on.
        """

        try:
            self._objects.remove(obj)
        except ValueError:
            pass

        try:
            self._objects_in_view.remove(obj)
        except ValueError:
            pass

        with self._scene_lock:
            if obj in self._object_addr_mapping:
                obj_address = self._object_addr_mapping.pop(obj)
                for container in self._object_data:
                    for i, line in enumerate(container):
                        if line[-1] == obj_address:
                            container.pop(i)
                            break
                    else:
                        continue
                    break

        self.update()  # Qt: schedules a repaint (≈ wx Refresh)

    @_check_types.do
    def _dump_visible_objects(self) -> None:
        """Snapshot every object this canvas actually drew last frame --
        see ``key_handler.KeyHandler.handle_event``'s Ctrl+Shift+D
        shortcut. ``view_obj.is_in_view`` reflects whatever the most
        recently completed render pass marked visible, so this needs no
        fresh render of its own.
        """
        visible_view_objs = []
        for obj in self._objects:
            view_obj = self._get_view_object(obj)
            if view_obj is not None and view_obj.is_in_view:
                visible_view_objs.append(view_obj)

        _crash_dump.dump_visible_objects(visible_view_objs, type(self).__name__)

    @_check_types.do
    def clear(self) -> None:
        """
        Drop every scene object in bulk, without touching the database.

        Used when tearing down the current project so a different one can
        load in its place (see ``ui.mainframe.MainFrame.unload``) --
        resets the same tracking structures :meth:`remove_object` does,
        but in one shot instead of one O(n) scan per object, since a
        project can hold thousands of objects.
        """

        with self._scene_lock:
            self._object_refs = []
            self._objects_in_view = []
            self._object_addr_mapping = {}
            self._object_data = [[], [], [], [], [], [], [], [], [], []]
            self._objects = []
            self._selected = None

        self.update()

    # ------------------------------------------------------------------
    # Reference-counting context manager (unchanged)
    # ------------------------------------------------------------------

    @_check_types.do
    def __enter__(self) -> _Self:
        with self._ref_lock:
            self._ref_count += 1

        return self

    @_check_types.do
    def __exit__(self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: types.TracebackType | None) -> None:
        with self._ref_lock:
            self._ref_count -= 1

    # ------------------------------------------------------------------
    # Redraw requests: always carried out on the main thread
    #
    # The canvas is only ever drawn and updated by the main thread (THREADING_DESIGN.md section 3), but the controlling
    # worker (controlling_worker.py) and other threads decide when it has to be. Every redraw goes through Refresh(),
    # update() or repaint(), so each one hands itself to the main thread when it is called from any other. update() and
    # repaint() use ``CallAfter`` (run at once; from the worker it waits until the main thread has run the call); Refresh()
    # uses ``CallLater`` (run after the jobs already queued on the worker, and the caller does not wait).
    # ------------------------------------------------------------------

    @_check_types.do
    def Refresh(self, *_, **__) -> None:
        if self._ref_count:
            return

        if threading.current_thread() is threading.main_thread():
            self.update()
        else:
            _app.CallLater(self.update)

    @_check_types.do
    def update(self, *args: Any) -> None:
        """``QWidget.update``, on the main thread whichever thread asks."""
        if threading.current_thread() is not threading.main_thread():
            _app.CallAfter(self.update, *args)
            return

        # inside scene_gate.one_redraw() the redraw is made once, when that ends
        if _scene_gate.hold(self):
            return

        # tells the paint this causes that the picture is out of date
        self._redraw_wanted = True
        super().update(*args)

    @_check_types.do
    def repaint(self) -> None:
        """
        ``QWidget.repaint`` timed for the frame rate HUD, on the main thread whichever thread asks.

        Called from another thread it waits for the repaint if it is the controlling worker (``CallAfter`` waits there),
        so the caller sees the same "painted when this returns" it always had. A synchronous
        repaint covers ``paintGL`` plus the FBO resolve and the window
        flush that follow it, so ``Repaint`` minus ``Paint`` is the cost of
        Qt compositing the GL widgets, and the frame interval minus
        ``Repaint`` is time spent outside the repaint (mouse handling,
        event delivery).
        """
        if threading.current_thread() is not threading.main_thread():
            _app.CallAfter(self.repaint)
            return

        if _scene_gate.hold(self):
            return

        start = time.perf_counter()
        self._redraw_wanted = True
        super().repaint()
        self._stats_repaint_total += time.perf_counter() - start
        self._stats_repaints += 1

    @property
    @_check_types.do
    def user_input_seen(self) -> bool:
        """True if a mouse button was pressed or the wheel turned on this
        canvas since the last :meth:`clear_user_input`.

        A project load keeps pumping the event loop, so the user can move
        the camera while it runs; the automatic fit-to-project framing
        applied when the load finishes checks this so it doesn't yank the
        camera away from where they put it.
        """

        return self._user_input_seen

    @_check_types.do
    def clear_user_input(self) -> None:
        """Forget any mouse button press / wheel turn seen so far."""

        self._user_input_seen = False

    # ------------------------------------------------------------------
    # Camera movement API (unchanged — called by mouse/key handlers)
    # ------------------------------------------------------------------

    @_debug.logfunc
    @_check_types.do
    def TruckPedestal(self, dx: float, dy: float) -> None:
        """
        Execute the truck pedestal operation.

        :param dx: Value for ``dx``.
        :type dx: float

        :param dy: Value for ``dy``.
        :type dy: float
        """

        if self.config.input.truck_pedestal.mouse is None:
            return

        if self.config.input.truck_pedestal.mouse & MOUSE_REVERSE_X_AXIS:
            dx = -dx

        if self.config.input.truck_pedestal.mouse & MOUSE_REVERSE_Y_AXIS:
            dy = -dy

        sens = self.config.input.truck_pedestal.sensitivity
        self.camera.TruckPedestal(dx * sens, dy * sens, self.config.input.truck_pedestal.speed)

    @_debug.logfunc
    @_check_types.do
    def Zoom(self, dx: float, _: None = None) -> None:
        """
        Execute the zoom operation.

        :param dx: Value for ``dx``.
        :type dx: float

        :param _:
        """

        if self.config.input.zoom.sensitivity is None:
            return

        dx *= self.config.input.zoom.sensitivity
        self.camera.Zoom(dx)

    @_check_types.do
    def Dolly(self, distance: float) -> None:
        self.camera.Dolly(distance)

    @_check_types.do
    def Rotate(self, dx: float, dy: float) -> None:
        """
        Execute the rotate operation.

        :param dx: Value for ``dx``.
        :type dx: float

        :param dy: Value for ``dy``.
        :type dy: float
        """

        sens = self.config.input.rotate.sensitivity
        if sens is None:
            return

        self.camera.Rotate(dx * sens, dy * sens)

    @_debug.logfunc
    @_check_types.do
    def Walk(self, dx: float, dy: float) -> None:
        """
        Execute the walk operation.

        :param dx: Value for ``dx``.
        :type dx: float

        :param dy: Value for ``dy``.
        :type dy: float
        """

        if dy == 0.0:
            self.PanTilt(dx * 6.0, 0.0)
            return

        sens = self.config.input.walk.sensitivity
        self.camera.Walk(dx * sens, dy * sens, self.config.input.walk.speed)
        self.PanTilt(dx * 2.0, 0.0)

    @_debug.logfunc
    @_check_types.do
    def PanTilt(self, dx: float, dy: float) -> None:
        """
        Execute the pan tilt operation.

        :param dx: Value for ``dx``.
        :type dx: float

        :param dy: Value for ``dy``.
        :type dy: float
        """

        sens = self.config.input.pan_tilt.sensitivity
        if sens is None:
            return

        self.camera.PanTilt(dx * sens, dy * sens)

    # ------------------------------------------------------------------
    # QOpenGLWidget lifecycle overrides
    # wx: __init__ + EVT_PAINT + EVT_SIZE + EVT_ERASE_BACKGROUND
    # Qt: initializeGL + paintGL + resizeGL  (SwapBuffers implicit)
    # ------------------------------------------------------------------

    @_check_types.do
    def initializeGL(self) -> None:
        """
        Called once by Qt after the GL context is created.
        Qt guarantees the context is already current here — no makeCurrent needed.
        """

        # Qt calls this again when the widget gets a new context; the render thread shared the old one
        self._stop_render_thread()
        self._render_thread_failed = False
        self._attach_debug_logger()

        try:
            self._apply_gl_state()

            self._shaders = _shaders.ShaderProgram()

            # Use the virtual size recorded in resizeGL (first call), not the
            # current widget geometry, so the aspect ratio matches the virtual
            # canvas — not the (possibly different) container size.
            vw = self._virtual_w or self.width()
            vh = self._virtual_h or self.height()
            
            # Ensure we have valid dimensions (must be > 0)
            if vw <= 0 or vh <= 0:
                _logger.warning(f"  ! WARNING: Invalid viewport dimensions "
                                f"({vw}x{vh}), using fallback 1920x1080")

                vw = 1920
                vh = 1080

            GL.glViewport(0, 0, vw, vh)
            self.size = (vw, vh)

            # viewport is live; notify_virtual_size_changed may update it
            self._init = True

            self._scene_light = _scene_light.SceneLight(self)
            self.set_draw_floor(self.config.floor.enable)

        except Exception as err:  # NOQA
            _logger.traceback(err, 'initializeGL')
            raise

    @_check_types.do
    def _apply_gl_state(self) -> None:
        """The GL state a frame starts from. It belongs to the context, so the render thread's context needs it too."""
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glDepthFunc(GL.GL_LESS)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glEnable(GL.GL_LINE_SMOOTH)
        GL.glHint(GL.GL_LINE_SMOOTH_HINT, GL.GL_NICEST)

        # Config.graphics.srgb: the canvas texture is SRGB8_ALPHA8 (see
        # gl/surface_format.py); this makes writes to it sRGB-encode and
        # blend in linear space.
        if _graphics_config.srgb:
            GL.glEnable(GL.GL_FRAMEBUFFER_SRGB)

        GL.glClearColor(*self.config.background_color)

    @_check_types.do
    def _attach_debug_logger(self) -> None:
        """
        With ``Config.debug.opengl.debug_context`` on (the context was made
        a debug context, see ``gl/surface_format.py``), send the driver's own
        messages to the application log. The context is current here.
        """
        if not _opengl_config.debug_context:
            return

        debug_logger = QtOpenGL.QOpenGLDebugLogger(self)

        # False: this context is not a debug context, or the driver has
        # neither KHR_debug nor ARB_debug_output.
        if not debug_logger.initialize():
            _logger.warning(
                'OpenGL debug context requested but this context has no '
                'debug output; no driver messages will be logged')

            return

        debug_logger.messageLogged.connect(self._on_gl_debug_message)
        debug_logger.startLogging(
            QtOpenGL.QOpenGLDebugLogger.LoggingMode.SynchronousLogging)

        self._gl_debug_logger = debug_logger

    @_check_types.do
    def _on_gl_debug_message(self, message: QtOpenGL.QOpenGLDebugMessage) -> None:
        """A message from the OpenGL driver (see :meth:`_attach_debug_logger`)."""
        severity = message.severity()
        severities = QtOpenGL.QOpenGLDebugMessage.Severity

        text = f'[OpenGL {message.source().name}/{message.type().name}] {message.message()}'

        if severity == severities.HighSeverity:
            _logger.error(text)
        elif severity == severities.MediumSeverity:
            _logger.warning(text)
        elif severity == severities.LowSeverity:
            _logger.notice(text)
        else:
            _logger.debug(text)

    @_check_types.do
    def notify_virtual_size_changed(self, width: int, height: int) -> None:
        """
        Called by Canvas3D.set_virtual_size() (and on first initialisation)
        to update the GL viewport and camera projection for a new virtual
        canvas size.

        This is the Qt equivalent of wx EVT_SIZE triggered by SetVirtualSize.
        Unlike resizeGL — which Qt calls automatically whenever the widget's
        widget geometry changes — this method is only called when the *render*
        size genuinely changes, so the aspect ratio is never distorted by a
        passive parent-panel resize.
        """

        dpr = self.devicePixelRatio()
        w = int(width * dpr)
        h = int(height * dpr)
        self._virtual_w = w  # NOQA
        self._virtual_h = h  # NOQA
        self.size = (w, h)

        with self.context:
            GL.glViewport(0, 0, w, h)

        self.update()

    @_check_types.do
    def resizeGL(self, width: int, height: int) -> None:
        """
        Called by Qt whenever the *widget geometry* changes.

        wx behaviour: the canvas had a fixed virtual size set via
        SetVirtualSize().  Resizing the surrounding panel did NOT fire an
        EVT_SIZE on the canvas and therefore never changed the GL viewport.

        Qt equivalent: resizeGL fires for every geometry change, including
        passive ones caused by layout managers.  We ignore those here —
        viewport updates only happen through notify_virtual_size_changed(),
        which is triggered only when the virtual size is intentionally changed.

        The only exception is the very first call (before _init is set),
        which we use to record the initial size so the viewport is set up
        correctly when initializeGL runs.
        """

        if not self._init:
            # Record initial size; initializeGL will apply the viewport.
            dpr = self.devicePixelRatio()
            self._virtual_w = int(width * dpr)  # NOQA
            self._virtual_h = int(height * dpr)  # NOQA
            self.size = (self._virtual_w, self._virtual_h)

    @_check_types.do
    def paintGL(self) -> None:
        """
        Called by Qt to render a frame. Context is already current here.
        """

        if not self._threaded:
            paint_start = time.perf_counter()

            self._on_draw()
            self._draw_drag_pointer()
            self._update_stats(paint_start)
            return

        if self._render_thread is None and not self._render_thread_failed:
            self._start_render_thread()

        thread = self._render_thread

        if thread is None or self.size is None:
            GL.glClear(GL.GL_COLOR_BUFFER_BIT)
            return

        # The drawing is the thread's. A paint asks it for a new picture if something changed, and shows the newest one there is.
        if self._redraw_wanted or thread.requested_size != self.size:
            self._redraw_wanted = False
            thread.request(self.size)

        if thread.present(self.defaultFramebufferObject()):
            # as if the frame had been painted here: the HUD's "paint" time is the time the thread spent drawing it
            self._update_stats(time.perf_counter() - thread.frame_seconds)

    @_check_types.do
    def _start_render_thread(self) -> None:
        """Main thread, with the canvas's context current."""
        try:
            # the shaders and buffers made in this context have to be on the GPU before the thread's context uses them
            GL.glFinish()

            thread = _render_thread.RenderThread(
                self, QtOpenGLWidgets.QOpenGLWidget.context(self), _surface_format.texture_format(),
                QtGui.QSurfaceFormat.defaultFormat().samples())

            thread.frame_ready.connect(self._show_frame, QtCore.Qt.ConnectionType.QueuedConnection)
            thread.start()
        except Exception as err:  # NOQA
            _logger.traceback(err, 'render thread not started; this canvas stays blank')
            self._render_thread_failed = True
            return

        self._render_thread = thread
        self._redraw_wanted = True

    @_check_types.do
    def _stop_render_thread(self) -> None:
        thread = self._render_thread

        if thread is not None:
            self._render_thread = None
            thread.stop()

    @_check_types.do
    def _show_frame(self) -> None:
        """The render thread has a new picture: paint, without asking it for another."""
        thread = self._render_thread

        # show_picture may have shown it already
        if thread is not None and thread.has_new():
            super().update()

    @_check_types.do
    def request_picture(self) -> int | None:
        """Main thread: ask the render thread for a picture of the scene as it is now, to be waited for.

        :returns: What to give :meth:`wait_for_picture`; ``None`` if this canvas is not drawn by a render thread.
        """
        thread = self._render_thread

        if thread is None or self.size is None:
            return None

        # the paint that is already posted is not to ask for a second one
        self._redraw_wanted = False
        return thread.request(self.size)

    @_check_types.do
    def wait_for_picture(self, number: int) -> None:
        """Controlling worker: sleep until the picture :meth:`request_picture` asked for is drawn."""
        thread = self._render_thread

        # the limit is for a render thread that is held up (a print being rendered): the drag goes on without it
        if thread is not None:
            thread.wait_for(number, 0.5)

    @_check_types.do
    def show_picture(self) -> None:
        """Main thread: put the finished picture on the screen now. A posted paint would wait behind the next drag step."""
        thread = self._render_thread

        if thread is not None and thread.has_new():
            start = time.perf_counter()
            super().repaint()
            self._stats_repaint_total += time.perf_counter() - start
            self._stats_repaints += 1

    @_check_types.do
    def draw_frame(self) -> None:
        """Draw the scene into the bound framebuffer. Render thread."""
        self._apply_gl_state()

        # The camera can move while a frame is being drawn, and clearing the dirty mark afterwards would lose that move.
        self.camera._is_dirty = True  # NOQA

        self._on_draw()
        self._draw_drag_pointer()

    @_check_types.do
    def _draw_drag_pointer(self) -> None:
        pointer = self._drag_pointer

        if pointer is None:
            return

        try:
            pointer.draw(self._shaders.texture)
        except Exception as err:  # NOQA
            _logger.traceback(err, 'drag pointer error')

    @property
    @_check_types.do
    def has_drag_pointer(self) -> bool:
        return self._drag_pointer is not None

    @_check_types.do
    def set_drag_pointer(self, pointer: _Union[_drag_pointer.Pointer, None]) -> None:
        """Main thread: the pointer to draw into the pictures, ``None`` for the system's own.

        The system pointer is hidden only while the mouse is over what can be seen of the canvas, so that a drag taken outside it
        still shows where the mouse is.
        """
        previous = self._drag_pointer
        self._drag_pointer = pointer

        hide = pointer is not None and pointer.over_canvas

        if hide != self._pointer_hidden:
            self._pointer_hidden = hide

            if hide:
                self.setCursor(QtCore.Qt.CursorShape.BlankCursor)
            else:
                self.unsetCursor()

        # a picture without it
        if pointer is None and previous is not None:
            self.update()

    @_check_types.do
    def _update_stats(self, paint_start: float) -> None:
        """
        Frame rate and object count HUD. Called at the end of every
        ``paintGL`` with the time that paint began.

        The rate is the number of paints over a half second window, so it
        is the time from one paint to the next, everything a frame costs,
        not just the time spent in ``_on_draw``. ``perf_counter`` is used
        rather than ``time.time``: on Windows ``time.time`` only ticks every
        ~15 ms, which is a visible error on a 60 fps frame.
        """

        # Time spent inside paintGL itself (the CPU side of the draw). When
        # this is far below the frame interval the time is going somewhere
        # else -- Qt's event delivery, the window compositing the GL
        # widgets, or vsync -- not into drawing.
        paint_seconds = time.perf_counter() - paint_start

        # Independent of the HUD: picks up the saved profile_events setting
        # at startup (a no-op once it matches) -- the Debug Settings dialog
        # applies a change itself.
        _stats_overlay.event_profiler(_performance_config.profile_events)

        overlay = self._stats_overlay

        if not _performance_config.show_stats:
            if overlay is not None and not overlay.isHidden():
                overlay.hide()

            # Nothing reads the loop figure while the HUD is off.
            _stats_overlay.release_loop_monitor()

            # Start over when it is turned back on.
            self._stats_last_paint = 0.0
            self._stats_fps_samples.clear()
            return

        if overlay is None:
            wrapper = self.parentWidget()
            if wrapper is None:
                return

            overlay = _stats_overlay.StatsOverlay(wrapper)
            self._stats_overlay = overlay
        elif overlay.isHidden():
            overlay.show()
            overlay.raise_()

        monitor = _stats_overlay.loop_monitor()

        gap = paint_start - self._stats_last_paint
        self._stats_last_paint = paint_start

        if gap > _STATS_IDLE_GAP:
            self._stats_window_start = paint_start
            self._stats_frames = 0
            self._stats_paint_total = 0.0
            self._stats_repaint_total = 0.0
            self._stats_repaints = 0
            self._stats_mouse_total = 0.0
            self._stats_mouse_events = 0
            self._stats_busy_wall = time.perf_counter()
            self._stats_busy_start = monitor.busy_seconds()
            self._stats_fps_samples.clear()
            overlay.set_stats(None, len(self._objects_in_view))
            return

        # deque(maxlen=N): appending to the back drops the front once full.
        if gap > 0.0:
            self._stats_fps_samples.append(1.0 / gap)

        self._stats_frames += 1
        self._stats_paint_total += paint_seconds
        elapsed = paint_start - self._stats_window_start

        if elapsed >= _STATS_WINDOW:
            if self._stats_repaints:
                repaint_ms = (
                    self._stats_repaint_total * 1000.0 / self._stats_repaints)
            else:
                repaint_ms = None

            if self._stats_mouse_events:
                mouse_rate = self._stats_mouse_events / elapsed
                mouse_ms = (
                    self._stats_mouse_total * 1000.0 /
                    self._stats_mouse_events)
            else:
                mouse_rate = None
                mouse_ms = None

            samples = self._stats_fps_samples
            if samples:
                avg_fps = sum(samples) / len(samples)
            else:
                avg_fps = None

            busy_now = monitor.busy_seconds()
            wall_now = time.perf_counter()
            wall = wall_now - self._stats_busy_wall
            if wall > 0.0:
                loop_busy = (busy_now - self._stats_busy_start) / wall
            else:
                loop_busy = None

            overlay.set_stats(
                self._stats_frames / elapsed, len(self._objects_in_view),
                self._stats_paint_total * 1000.0 / self._stats_frames,
                repaint_ms, mouse_rate, mouse_ms, loop_busy, avg_fps)

            self._stats_busy_wall = wall_now
            self._stats_busy_start = busy_now
            self._stats_window_start = paint_start
            self._stats_frames = 0
            self._stats_paint_total = 0.0
            self._stats_repaint_total = 0.0
            self._stats_repaints = 0
            self._stats_mouse_total = 0.0
            self._stats_mouse_events = 0

    @_check_types.do
    def event_signal(self, event_type: str) -> QtCore.SignalInstance:
        """Return the Qt signal that carries a GL event of *event_type*.

        *event_type* is the event's own type name (its ``GetType()`` string,
        the same as the matching ``EVT_GL_*`` constant), looked up in the
        table built in ``__init__``. An unknown name raises ``KeyError``.
        """
        return self._event_signals[event_type]

    @_check_types.do
    def set_draw_floor(self, flag: bool) -> None:
        """
        Set the draw grid.

        :param flag: Value for ``flag``.
        :type flag: bool
        """

        try:
            self._floor.set(flag)
        except Exception as err:  # NOQA
            _logger.traceback(err, 'set floor error')

    @_check_types.do
    def _set_shader_programs(self) -> None:
        # Camera's own locally-computed matrices (row-major, for
        # matrix @ column_vector) -- transpose=GL_TRUE converts them to
        # the column-major layout the shaders expect, instead of reading
        # GL_PROJECTION_MATRIX/GL_MODELVIEW_MATRIX back off the legacy
        # fixed-function matrix stack.
        projection_matrix = self.camera.projection
        view_matrix = self.camera.modelview

        has_reflection = int(self.config.floor.reflections.enable and
                             self.config.floor.enable_floor_lock)

        # ---------- Faces program
        with self._shaders.faces:
            self._shaders.faces.view_position = self.view_position
            self._shaders.faces.projection = projection_matrix
            self._shaders.faces.view = view_matrix
            self._shaders.faces.floor_y = self.config.floor.ground_height
            self._shaders.faces.has_reflection = has_reflection
            self._shaders.faces.show_depth = _debug_config.show_depth

        # ---------- Edges program
        with self._shaders.edges:
            self._shaders.edges.projection = projection_matrix
            self._shaders.edges.view = view_matrix

        # ---------- Vertices program
        with self._shaders.vertices:
            self._shaders.vertices.projection = projection_matrix
            self._shaders.vertices.view = view_matrix

        # ---------- Texture program (peg-board floating wire tables --
        # see objects.objects_pegboard.table.Table.render)
        # -- unlit, no lighting/floor/reflection uniforms of its own, but
        # still needs projection/view every frame like every other
        # program above; left unset it defaults to an all-zero matrix
        # (confirmed 2026-09-16 as why a table's quad rendered nothing at
        # all -- every vertex collapsed through a zero transform instead
        # of throwing, so nothing in the render loop's own per-object
        # try/except ever caught it).
        with self._shaders.texture:
            self._shaders.texture.projection = projection_matrix
            self._shaders.texture.view = view_matrix

    @_check_types.do
    def _flush_wire_batch(self) -> None:
        """Draw the wires the objects have handed in (``gl/wire_batch.py``) with one call. An exception must not leave paintGL."""
        try:
            _wire_batch.BATCH.flush(self._shaders.faces)
        except Exception as err:  # NOQA
            _logger.traceback(err, 'wire batch render error')

    @_debug.logfunc
    @_check_types.do
    def _draw_scene(self, obj_data: np.ndarray | list[list[int | np.ndarray]]) -> None:
        _wire_batch.BATCH.begin()

        removed_objects = []
        objects_in_view = []

        for row in obj_data:
            try:
                ref_address = row[-1]
                obj_ref = ctypes.cast(ref_address, ctypes.py_object).value
                obj = obj_ref()

                if obj is None:
                    try:
                        self._object_refs.remove(obj_ref)
                    except ValueError:
                        pass

                    removed_objects.append(row)
                    continue

                objects_in_view.append(obj)

                # The selected object -- opaque or translucent -- is
                # deferred to a later pass (see below, right after this
                # loop) so its active handler (drag arrows / rotation
                # gizmo) always renders BEFORE it, and it in turn always
                # renders AFTER every other opaque object in the scene
                # regardless of where either falls in this loop's
                # arbitrary bucket order -- otherwise whichever opaque
                # objects (e.g. a housing's own interior terminals/wires)
                # happen to be drawn after it here would get fully
                # overwritten instead of showing through it, and the
                # handler's own depth contribution would have no agreed
                # relationship with this object's depth/blend passes.
                view_obj = self._get_view_object(obj)
                if obj is self._selected:
                    continue

                view_obj.render(self._shaders)

            except Exception as err:  # NOQA
                _logger.traceback(
                    err, 'object render error')
                if 'view_obj' in locals():
                    _crash_dump.dump_render_failure(view_obj, err)

        # Every wire that is not the selected object, in one call (they are opaque: where in the loop each was drawn made no
        # difference). The selected object is still drawn after them, below.
        self._flush_wire_batch()

        # Deferred full-color pass for the selected, translucent object --
        # see the matching "continue" in _draw_scene's own object loop,
        # which skips it there specifically so it always renders here,
        # after every opaque object in the scene already has its own
        # color+depth in the buffers. Depth writes are disabled for this
        # one render call so it still can't block whatever draws after it
        # (the depth-only pass below, the floor) -- it only ever reads the
        # depth buffer (correct occlusion against anything genuinely in
        # front of it, e.g. another housing between it and the camera)
        # and blends its own color on top of whatever's already there
        # (a housing's own interior terminals/wires, for instance)
        # instead of unconditionally overwriting them.
        #
        # This whole block runs once per frame, after the object loop
        # above has finished -- it must NOT sit inside that loop (it did,
        # for a long time, nested one level too deep): self._selected
        # doesn't depend on the loop variable at all, so running it once
        # per row in obj_data re-rendered/re-blended the selected object's
        # translucent shell and its debug overlay once per OTHER object in
        # the scene, compounding into exactly the over-darkened "muted"
        # look reported earlier.
        selected_view = (None if self._selected is None
                         else self._get_view_object(self._selected))

        if selected_view is None and self._selected is not None:
            # Skipped, not dereferenced: an exception escaping paintGL ends the whole process in this build.
            self._report_view_less_selection()

        if selected_view is not None:
            view_obj = selected_view

            # The selected object's own active handler (drag arrows /
            # rotation gizmo, whichever is armed) -- rendered here,
            # BEFORE the object itself, so the object's own depth/blend
            # passes below (opaque or translucent) composite against the
            # handler's depth contribution the same way they would
            # against any other already-drawn scene geometry, instead of
            # the handler being layered on top afterward with its own
            # separately hand-tuned depth-mask toggling (see
            # BaseVar.render_handler's own docstring, and the handler
            # render() methods themselves, which no longer touch
            # glDepthMask at all -- that reasoning belongs here, at the
            # one place that knows what renders before/after it, not
            # inside the handler).
            try:
                view_obj.render_handler(self._shaders)
            except Exception as err:  # NOQA
                _logger.traceback(
                    err, 'active handler render error')

            if view_obj.is_opaque:

                # Opaque selected objects skip the whole translucent
                # dance above -- a single normal render, same as any
                # other opaque object in the main loop, just deferred to
                # here so it lands after the handler render above.
                try:
                    view_obj.render(self._shaders)
                except Exception as err:  # NOQA
                    _logger.traceback(
                        err, 'selected object render error')
                    _crash_dump.dump_render_failure(view_obj, err)
            else:
                GL.glDepthMask(GL.GL_FALSE)

                try:
                    view_obj.render(self._shaders)
                except Exception as err:  # NOQA
                    _logger.traceback(
                        err, 'selected object deferred render error')

                GL.glDepthMask(GL.GL_TRUE)

                # Supplemental depth-only pass for selected (semi-transparent) objects.
                #
                # Transparent outer shells render with glDepthMask(FALSE) so interior
                # opaque parts remain visible through them.  That leaves 1.0 (background)
                # in the depth buffer at the shell's screen position, which lets the floor
                # pass the depth test and draw over the selected object.
                #
                # Fix: before the floor renders, write the outer-shell depth for each
                # selected object using GL_LESS with no colour output.  The floor then
                # fails the depth test at those positions and does not occlude the object.
                # Reflections are disabled for this pass so only above-floor geometry
                # contributes depth (reflections are deeper than the floor anyway, but
                # excluding them keeps the depth buffer clean).
                GL.glColorMask(GL.GL_FALSE, GL.GL_FALSE,
                               GL.GL_FALSE, GL.GL_FALSE)

                GL.glDepthMask(GL.GL_TRUE)
                GL.glDepthFunc(GL.GL_LESS)

                with self._shaders.faces:
                    self._shaders.faces.has_reflection = 0

                try:
                    view_obj.render(self._shaders)
                except Exception as err:  # NOQA
                    _logger.traceback(
                        err, 'selected object render error')
                    _crash_dump.dump_render_failure(view_obj, err)

                # Restore reflection uniform and colour mask before floor render.
                has_reflection = int(self.config.floor.reflections.enable and
                                     self.config.floor.enable_floor_lock)

                with self._shaders.faces:
                    self._shaders.faces.has_reflection = has_reflection

                GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE,
                               GL.GL_TRUE, GL.GL_TRUE)

        self._objects_in_view = objects_in_view

        for row in removed_objects:
            try:
                with self._scene_lock:
                    for container in self._object_data:
                        try:
                            container.remove(row)
                            break
                        except ValueError:
                            continue

            except Exception as err:  # NOQA
                _logger.traceback(
                    err, 'object render removal error')

        # a selected wire (drawn above, after the loop) and anything else handed in since
        self._flush_wire_batch()
        _wire_batch.BATCH.end()

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_var.BaseVar":
        raise NotImplementedError

    # (editor name, object class name) pairs already reported by _report_view_less_selection
    _reported_view_less: set[tuple[str, str]] = set()

    @_check_types.do
    def _report_view_less_selection(self) -> None:
        """The selected object has no view in this canvas, so there is nothing to draw for it.

        Every object that can be selected is supposed to have a view in every canvas, an inert placeholder if it has nothing
        to show (see ``objects.objects_3d.circuit``). The missing view is reported once per canvas and object class, not
        every frame.
        """
        key = (str(self._editor_name), type(self._selected).__name__)

        if key in self._reported_view_less:
            return

        self._reported_view_less.add(key)
        _logger.error(
            f'the selected {key[1]} has no view in the {key[0]} canvas; every selectable object needs one '
            f'(an inert placeholder if it has nothing to draw)')

    @_check_types.do
    def _set_view(self) -> None:
        raise NotImplementedError

    @_check_types.do
    def _render_floor_before(self) -> None:
        pass

    @_check_types.do
    def _render_floor_after(self) -> None:
        pass

    @_debug.logfunc
    @_check_types.do
    def _on_draw(self) -> None:
        # Every real frame must clear both buffers unconditionally, not
        # just when _set_view() actually rebuilds the projection --
        # schematic/pegboard's own _set_view() is dirty-gated (skips on
        # most frames, only rebuilding when the camera actually moved),
        # so a clear that only lived there left the previous frame's
        # dots/geometry on screen every time nothing but the view itself
        # changed, and the two blended into visible trailing/ghosting as
        # the camera panned. canvas_3d's own _set_view() already clears
        # unconditionally every call, so this is a harmless redundant
        # extra clear there, not a behavior change.
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)

        self.bounds_manager.obb.reset_visible()
        self.bounds_manager.aabb.reset_visible()

        self.camera.set()
        self._set_view()
        self._set_shader_programs()

        # ---------- Faces program rendering
        try:
            self._scene_light.render(self._shaders)
        except Exception as err:  # NOQA
            _logger.traceback(
                err, 'scene light error')

        # The rows hold the addresses of the weak references, so those are kept alive for as long as the frame uses the rows.
        with self._scene_lock:
            object_data = [list(container) for container in self._object_data]
            keep_alive = list(self._object_refs)

        try:
            with _CULL_LOCK:
                objs = _culling.cull(
                    object_data, self.camera.frustum_normals,
                    self.camera.frustum_distances, self.camera.position.as_numpy)
        except Exception as err:  # NOQA
            _logger.traceback(
                err, 'culling error')

            # if self._debug_frame_end:
                # print()  # DEBUG (temporary)

            return

        # This 3-call order is load-bearing -- do not reorder it and do
        # not move _render_selected_overlay() earlier. The AABB/OBB/
        # floor-projection debug overlay depends on the floor already
        # being drawn (color AND depth) by the time it runs, and the
        # floor depends on real object geometry already being drawn by
        # the time IT runs (reflections need the floor's own translucent
        # surface to composite over each object's mirrored geometry-
        # shader duplicate -- see _render_selected_overlay's own
        # docstring for the full chain of reasoning). Moving the overlay
        # before the floor brings back the exact bug this ordering fixed:
        # the floor can no longer be seen through the AABB/OBB boxes
        # (either the box's depth write blocks the floor from drawing
        # under it at all, or without a depth write the floor draws over
        # and erases the box -- neither gives real translucency, because
        # alpha blending can only show B through A if B was already in
        # the color buffer when A drew).
        self._render_floor_before()
        self._draw_scene(objs)
        self._render_floor_after()
        self._render_selected_overlay()

        del keep_alive

        # if self._debug_frame_end:
            # print()  # DEBUG (temporary)

    @_check_types.do
    def _render_selected_overlay(self) -> None:
        """
        Draw the selected object's AABB/OBB/floor-projection debug
        overlay -- deliberately the very last thing drawn each frame,
        after the floor (unlike everything else, which draws before it;
        see ``canvas_3d/canvas.py``'s own ``_render_floor_after`` for why
        the 3D floor specifically has to stay last relative to real
        object geometry: its own translucent surface needs to composite
        OVER each reflective object's mirrored geometry-shader duplicate
        to read as a believable tinted reflection, which only works if
        the floor draws after that geometry).

        The debug overlay has no such constraint -- it never emits a
        reflected duplicate of itself -- so there's nothing forcing it to
        draw before the floor the way real geometry is forced to. Drawing
        it after instead means its own translucent fill is blending on
        top of a framebuffer that already has the floor's (and every
        other object's) real color in it, which is what actually lets the
        floor and any other geometry show through the box rather than the
        box either erasing the floor or the floor erasing the box --
        neither of which alpha blending can produce correctly no matter
        how depth writes for the box are juggled if the floor hasn't been
        drawn yet when the box blends.

        No special depth-mask handling is needed here either: with
        nothing left to draw afterward in the frame, the overlay doesn't
        need to write its own depth for anything downstream to respect
        (see ``Base3D._render_overlay_group``'s own docstring for why it
        still disables depth writes -- that's purely so the AABB and OBB
        boxes, drawn in the same pass, don't occlude each other, not
        anything to do with the floor).
        """

        if self._selected is None:
            return

        view_obj = self._get_view_object(self._selected)
        if view_obj is None:
            # _draw_scene already reported it this frame
            return

        try:
            view_obj.render_selected_overlay(self._shaders)
        except Exception as err:  # NOQA
            _logger.traceback(
                err, 'selected object overlay render error')

    @_check_types.do
    def take_snapshot(self) -> QtGui.QImage:
        """
        Execute the take snapshot operation.

        :rtype: :class:`QtGui.QImage`
        """

        # grabFramebuffer() renders a frame and resolves the (multisampled)
        # widget FBO into a plain image — raw glReadPixels would be invalid
        # against the MSAA framebuffer.
        return self.grabFramebuffer().convertToFormat(
            QtGui.QImage.Format.Format_RGB888)

    @_check_types.do
    def cleanup(self) -> None:
        """
        Clean up GL resources before widget destruction.
        """

        # Currently no explicit cleanup needed - shaders/programs are
        # automatically cleaned up by Qt when the context is destroyed
        pass
