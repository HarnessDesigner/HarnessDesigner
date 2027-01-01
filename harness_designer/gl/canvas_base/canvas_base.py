# © 2025-2026 Kevin G. Schlosser

"""
The OpenGL widget and render pipeline shared by the three editor canvases.
"""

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
from ...thread_ident import MAIN_THREAD_ID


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
    """
    Event filter that feeds a canvas's mouse and key handlers.

    Qt events are taken from here instead of by overriding the widget's event
    methods. It also notes that the user has taken over the camera and releases
    held keys when the canvas loses focus.
    """

    @_check_types.do
    def __init__(self, canvas: "CanvasBase"):
        """
        Install the filter on a canvas.

        :param canvas: The canvas to watch.
        :type canvas: :class:`CanvasBase`
        """

        self.canvas = canvas  # Qt: install event filter instead of canvas.Bind()

        super().__init__()
        canvas.installEventFilter(self)

    @_check_types.do
    def eventFilter(self, obj: QtCore.QObject, event: QtCore.QEvent) -> bool:
        """
        Route one event of the canvas.

        Mouse and wheel events go to ``MouseHandlerBase.queue_event``, key events to
        the key handler. A press, double click or wheel turn sets the canvas's
        user-input flag. On focus out the held keys are cleared: the ``KeyRelease``
        that would clear them goes to whichever widget has focus now, so without this
        the camera would keep moving on its own.

        :param obj: The object the event is for; only the canvas itself is handled.
        :type obj: PySide6.QtCore.QObject

        :param event: The event.
        :type event: PySide6.QtCore.QEvent

        :returns: ``False`` for other objects, else what ``QObject.eventFilter``
                  returns, so the event is not consumed.
        :rtype: bool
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

        elif t == QtCore.QEvent.Type.Leave:
            # no mouse callback runs for this, and a popup must not outlive the pointer
            self.canvas._mouse_handler.cancel_popup_timer()  # NOQA

        # Mouse capture lost: Qt sends QEvent.Type.MouseButtonRelease with no
        # button held when the grab is broken externally.  For explicit
        # capture-lost notification we use QWidget.mouseGrabber() == None
        # after a grab was active.  The canvas calls this directly when
        # needed — see Canvas.changeEvent override (not required here).
        return super().eventFilter(obj, event)


class CanvasBase(QtOpenGLWidgets.QOpenGLWidget):
    """
    The ``QOpenGLWidget`` all three editor canvases are built on.

    It owns the render pipeline, the lists of objects to draw, the selection, the
    camera movement entry points and the GL event signals. It was ported from a wx
    ``GLCanvas``; the lifecycle maps as follows::

        wx                          Qt
        --------------------------  --------------------------------------
        GLCanvas.__init__           QOpenGLWidget.__init__
        glcanvas.GLContext          managed by QOpenGLWidget internally
        SetCurrent(context)         makeCurrent()  (in GLContext._acquire)
        SwapBuffers()               done automatically by QOpenGLWidget
        EVT_PAINT -> _on_paint      paintGL() override
        EVT_SIZE  -> _on_size       resizeGL(w, h) override
        EVT_ERASE_BACKGROUND        not needed
        wx.PaintDC(self)            not needed
        wx.CallAfter(fn)            QTimer.singleShot(0, fn)
        GetSize() -> wx.Size        self.width(), self.height()
        GetContentScaleFactor()     self.devicePixelRatio()

    Qt signals replace the wx ``EVT_GL_*`` custom events; each carries a single
    plain Python GL event object (``GLEvent``, ``GLObjectEvent``, ``GLKeyEvent``
    or ``GLCaptureLostEvent``).

    The canvas of a dialog is drawn on the main thread. The others are drawn by a
    :class:`~harness_designer.gl.canvas_base.render_thread.RenderThread`.

    A subclass has to provide ``camera``, ``_mouse_handler``, ``_editor_name``,
    ``bounds_manager``, ``_floor`` (created in its ``initializeGL`` before calling
    this class's), :meth:`_get_view_object` and :meth:`_set_view`.

    Entering the canvas (``with canvas:``) makes :meth:`Refresh` do nothing until
    the block is left.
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
        Set up the widget, its object lists and its handlers.

        :param mainframe: The main window, or the dialog the canvas is part of.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame` |
            :class:`~harness_designer.ui.dialogs.part_orientation.PartOrientationDialog` |
            :class:`~harness_designer.ui.dialogs.housing_editor.housing_editor.HousingEditorDialog` |
            :class:`~harness_designer.ui.dialogs.transition_editor.dialog.TransitionEditorDialog`

        :param config: The editor's config section.
        :type config: :class:`~harness_designer.config.Config.editor_3d` |
                      :class:`~harness_designer.config.Config.editor_schematic` |
                      :class:`~harness_designer.config.Config.editor_pegboard`

        :param size: Initial widget size.
        :type size: PySide6.QtCore.QSize | None
        """

        super().__init__(None)

        # Internal format of the texture this widget renders into
        # (Config.graphics.texture_format); has to be set before the widget
        # is first shown/initialised, which is why it is the first thing here.
        self.setTextureFormat(_surface_format.texture_format())
        self.setUpdateBehavior(_surface_format.update_behavior())

        # held while the scene is being drawn into this canvas (its render thread, or a peg board print)
        self.frame_lock = threading.Lock()
        # this canvas's side of the scene gate: its frames and its camera's moves never overlap (see scene_gate)
        self.scene_gate = _scene_gate.SceneGate()
        # held for the moment it takes to change the object lists, or to copy them for a frame
        self._scene_lock = threading.RLock()
        self._redraw_wanted = False
        # drawn into the picture while an object is dragged or turned; the system pointer is then hidden
        self._drag_pointer: _drag_pointer.Pointer | None = None
        self._pointer_hidden = False
        # what set_hover_cursor last asked for
        self.hover_cursor: "QtCore.Qt.CursorShape | None" = None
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
        World position uploaded as ``light_position`` by the scene light.

        Defaults to the camera's eye: a light that moves with the camera, which is what
        the free-orbit 3D camera wants (paired with its camera-mounted headlight for
        specular). The permanently top-down canvases (peg board, schematic) override
        it: a light at a camera that always looks straight down lights every surface
        from the angle it is viewed from, which gives no shading gradient to read shape
        by.

        :returns: ``(x, y, z)``.
        :rtype: numpy.ndarray
        """

        return self.camera.position.as_numpy

    @property
    @_check_types.do
    def view_position(self) -> np.ndarray:
        """
        World position uploaded as ``viewPosition`` to the faces program.

        The fragment shader uses it for
        ``viewDir = normalize(viewPosition - fragPositionGeom)``, which drives the
        specular highlight direction and the emissive rim term.

        Defaults to the camera's eye, which is right for the free-orbit 3D camera, a
        genuine and meaningfully far perspective eye point. The top-down orthographic
        canvases (peg board, schematic) override it: there ``camera.position`` is only
        the focal position offset by the current zoom distance, which can be as little
        as the camera's ``_min_distance`` (10 world units). A view position that close
        makes ``viewDir`` swing sharply across even a modest surface (a wire segment),
        instead of the near constant direction of a true orthographic "eye at
        infinity". Confirmed 2026-09-13 as the cause of a reported bug where a peg
        board wire appeared to taper to a point at each end when zoomed in: a specular
        falloff artifact, not a geometry bug. :attr:`light_position` gets the same
        zoom independent treatment for the same reason.

        :returns: ``(x, y, z)``.
        :rtype: numpy.ndarray
        """

        return self.camera.position.as_numpy

    @_check_types.do
    def set_mode(self, mode: int) -> None:
        """
        Store the canvas's mode value.

        :param mode: Mode number.
        :type mode: int
        """

        self._mode = mode

    # ------------------------------------------------------------------
    # Object management (unchanged from wx version)
    # ------------------------------------------------------------------

    @_check_types.do
    def set_selected(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Set which object is drawn as selected.

        :param obj: The object, or ``None`` for no selection.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        self._selected = obj

    @_check_types.do
    def get_selected(self) -> _Union["_objects.ObjectBase", None]:
        """
        Get the selected object.

        :returns: The object, or ``None``.
        :rtype: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        return self._selected

    @property
    @_check_types.do
    def active_handler_obj(self) -> _Union["_base_var.BaseVar", None]:
        """
        The view object armed with an add, drag or rotation handler on this canvas.

        A view object's ``handle_interaction`` sets it when it decides to arm one;
        ``MouseHandlerBase`` clears it once that object's ``is_handler_active`` goes
        ``False`` after a dispatched call.

        :returns: The view object, or ``None`` if nothing is armed.
        :rtype: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar` | None
        """

        return self._active_handler_obj

    @active_handler_obj.setter
    @_check_types.do
    def active_handler_obj(self, value: _Union["_base_var.BaseVar", None]) -> None:
        """
        Set the armed view object.

        :param value: The view object, or ``None``.
        :type value: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar` | None
        """

        self._active_handler_obj = value

    @property
    @_check_types.do
    def objects_in_view(self) -> list:
        """
        The objects the last frame's culling found in view.

        :returns: The objects, as given to :meth:`add_object`.
        :rtype: list
        """

        return self._objects_in_view

    @_check_types.do
    def add_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Register an object to be culled and drawn by this canvas.

        Nothing is registered if this canvas's view of the object is not assigned yet
        (reachable mid construction; the construction in progress adds it later) or has
        no position (an inert placeholder for an object that has no content in this
        view). The canvas keeps a strong reference to the object.

        :param obj: The object.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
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
        Weak reference callback: forget the reference of a dead object.

        :param ref: The dead weak reference.
        :type ref: weakref.ref
        """

        with self._scene_lock:
            try:
                self._object_refs.remove(ref)
            except ValueError:
                pass

    @_check_types.do
    def remove_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Stop drawing an object and repaint.

        An object that was never added is ignored.

        :param obj: The object.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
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
        """
        Write out every object this canvas drew in the last frame.

        Run by the Ctrl+Shift+D shortcut (``key_handler.KeyHandler.handle_event``).
        ``view_obj.is_in_view`` reflects what the last completed render marked visible,
        so no fresh render is needed.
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

        Used when the current project is torn down so another can load (see
        ``ui.mainframe.MainFrame.unload``). It resets what :meth:`remove_object`
        maintains in one shot instead of one O(n) scan per object, as a project can
        hold thousands. The selection is cleared too.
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
        """
        Start a batch during which :meth:`Refresh` does nothing; it nests.

        :returns: This canvas.
        :rtype: :class:`CanvasBase`
        """

        with self._ref_lock:
            self._ref_count += 1

        return self

    @_check_types.do
    def __exit__(self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: types.TracebackType | None) -> None:
        """
        End one level of the batch. No repaint is made by this.

        :param exc_type: Class of an exception raised in the block, or ``None``.
        :type exc_type: type[BaseException] | None

        :param exc_val: The exception raised in the block, or ``None``.
        :type exc_val: BaseException | None

        :param exc_tb: Traceback of that exception, or ``None``.
        :type exc_tb: types.TracebackType | None
        """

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
        """
        Ask for a repaint, unless inside a ``with canvas:`` batch.

        May be called from any thread. From another thread the :meth:`update` is queued
        with ``app.CallLater``, so the caller does not wait.

        :param _: Ignored, for compatibility with the wx signature.

        :param __: Ignored.
        """

        if self._ref_count or _scene_gate.hold(self):
            return

        if threading.get_ident() == MAIN_THREAD_ID:
            self.update()
        else:
            _app.CallLater(self.update)

    @_check_types.do
    def update(self, *args: Any) -> None:
        """
        Ask for a new picture, on the main thread whichever thread asks.

        From another thread it goes through ``app.CallAfter``. Inside
        ``scene_gate.one_redraw()`` the redraw is held back and made once when that
        ends. A canvas with a render thread marks itself dirty and wakes the thread
        (:meth:`_request_frame`); Qt is asked for no paint, the thread does that
        when it has a picture. Any other canvas (a dialog's, or one that has not
        painted yet) asks Qt for the paint.

        :param args: Passed to ``QWidget.update``.
        :type args: Any
        """

        # inside scene_gate.one_redraw() the redraw is made once, when that ends
        if _scene_gate.hold(self):
            return

        if threading.get_ident() != MAIN_THREAD_ID:
            _app.CallAfter(self.update, *args)
            return

        # tells the paint this causes that the picture is out of date
        self._redraw_wanted = True

        if self._request_frame():
            return

        super().update(*args)

    @_check_types.do
    def _request_frame(self) -> bool:
        """
        Mark the canvas dirty and wake its render thread.

        Main thread. This is how everything that changes what the canvas shows gets a new picture drawn; the render thread then
        asks Qt for the one paint that swaps it in.

        :returns: ``False`` if the canvas has no render thread (or no size) yet, in which case nothing was requested.
        :rtype: bool
        """

        thread = self._render_thread

        if thread is None or self.size is None:
            return False

        # the paint that is already posted is not to ask for a second one
        self._redraw_wanted = False
        thread.request(self.size)
        return True

    @_check_types.do
    def repaint(self) -> None:
        """
        ``QWidget.repaint``, timed for the frame rate HUD, on the main thread.

        Called from another thread it goes through ``app.CallAfter``; the controlling
        worker waits there. Inside ``scene_gate.one_redraw()`` it is held back like
        :meth:`update`. A canvas with a render thread does what :meth:`update` does:
        it is not painted when this returns, the picture is swapped in when the render
        thread has drawn it.

        A synchronous repaint covers ``paintGL`` plus the FBO resolve and the window
        flush that follow, so ``Repaint`` minus ``Paint`` is the cost of Qt
        compositing the GL widgets, and the frame interval minus ``Repaint`` is time
        spent outside the repaint (mouse handling, event delivery).
        """

        if _scene_gate.hold(self):
            return

        if threading.get_ident() != MAIN_THREAD_ID:
            _app.CallAfter(self.repaint)
            return

        self._redraw_wanted = True

        if self._request_frame():
            return

        start = time.perf_counter()
        super().repaint()
        self._stats_repaint_total += time.perf_counter() - start
        self._stats_repaints += 1

    @property
    @_check_types.do
    def user_input_seen(self) -> bool:
        """
        Whether the user has used the mouse buttons or wheel on this canvas.

        True after a press or wheel turn since the last :meth:`clear_user_input`. A
        project load keeps pumping the event loop, so the user can move the camera
        while it runs; the automatic fit-to-project at the end of the load checks this
        so it does not pull the camera away from where they put it.

        :returns: ``True`` if such input was seen.
        :rtype: bool
        """

        return self._user_input_seen

    @_check_types.do
    def clear_user_input(self) -> None:
        """
        Forget any mouse button press or wheel turn seen so far.
        """

        self._user_input_seen = False

    # ------------------------------------------------------------------
    # Camera movement API (unchanged — called by mouse/key handlers)
    # ------------------------------------------------------------------

    @_debug.logfunc
    @_check_types.do
    def TruckPedestal(self, dx: float, dy: float) -> None:
        """
        Move the camera sideways and up or down from user input.

        The axis reversal flags and sensitivity of the ``truck_pedestal`` input config
        are applied. Does nothing if that has no mouse setting.

        :param dx: Sideways input.
        :type dx: float

        :param dy: Vertical input.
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
        Zoom the camera, scaled by the configured sensitivity.

        Does nothing if zoom has no sensitivity set.

        :param dx: Zoom input.
        :type dx: float

        :param _: Ignored.
        :type _: None
        """

        if self.config.input.zoom.sensitivity is None:
            return

        dx *= self.config.input.zoom.sensitivity
        self.camera.Zoom(dx)

    @_check_types.do
    def Dolly(self, distance: float) -> None:
        """
        Dolly the camera.

        :param distance: Signed distance; positive moves toward the focal point.
        :type distance: float
        """

        self.camera.Dolly(distance)

    @_check_types.do
    def Rotate(self, dx: float, dy: float) -> None:
        """
        Orbit the camera, scaled by the configured sensitivity.

        Does nothing if rotation has no sensitivity set.

        :param dx: Horizontal input.
        :type dx: float

        :param dy: Vertical input.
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
        Walk the camera.

        With *dy* of 0 it only turns (pans by ``dx * 6``). Otherwise the camera walks
        with the configured sensitivity and speed and turns by ``dx * 2`` as well.

        :param dx: Sideways (turning) input.
        :type dx: float

        :param dy: Forward input.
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
        Pan and tilt the camera, scaled by the configured sensitivity.

        Does nothing if pan/tilt has no sensitivity set.

        :param dx: Pan input.
        :type dx: float

        :param dy: Tilt input.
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
        Set up GL state, shaders, viewport, light and floor.

        Qt calls this with the context current, and again if the widget gets a new
        context, which is why any running render thread (it shared the old context) is
        stopped first. A subclass creates ``self._floor`` before calling this.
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
        """
        Set the GL state a frame starts from.

        The state belongs to the context, so the render thread's context needs it too.
        """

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
        Send the OpenGL driver's own messages to the application log.

        Only with ``Config.debug.opengl.debug_context`` on (the context was then made a
        debug context, see ``gl/surface_format.py``). Logs one warning if the context
        has no debug output. The context is current here.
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
        """
        Log one message from the OpenGL driver, at a level matching its severity.

        :param message: The driver's message.
        :type message: PySide6.QtOpenGL.QOpenGLDebugMessage
        """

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
        Apply a new virtual (render) canvas size to the viewport and repaint.

        Called by ``CanvasWindowBase.set_virtual_size``. This is the equivalent of wx
        ``EVT_SIZE`` triggered by ``SetVirtualSize``. Unlike :meth:`resizeGL`, which
        Qt calls whenever the widget geometry changes, this is only called when the
        render size really changes, so a passive resize of the parent panel never
        distorts the aspect ratio.

        :param width: Width in device independent pixels.
        :type width: int

        :param height: Height in device independent pixels.
        :type height: int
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
        Record the first size; later geometry changes are ignored.

        A wx canvas with a virtual size got no ``EVT_SIZE`` when the surrounding panel
        was resized, so its viewport never changed. Qt calls ``resizeGL`` for every
        geometry change, including passive ones from layout managers, so those are
        ignored here and the viewport only changes through
        :meth:`notify_virtual_size_changed`. The exception is the first call, before
        initialization, whose size ``initializeGL`` uses for the viewport.

        :param width: Widget width in device independent pixels.
        :type width: int

        :param height: Widget height in device independent pixels.
        :type height: int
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
        Render a frame; Qt has already made the context current.

        A canvas that is not threaded draws the scene here. A threaded one asks its
        render thread for a new picture if something changed, and shows the newest
        finished one.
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

        shown = thread.present(self.defaultFramebufferObject())

        if shown:
            # as if the frame had been painted here: the HUD's "paint" time is the time the thread spent drawing it
            self._update_stats(time.perf_counter() - thread.frame_seconds)

    @_check_types.do
    def _start_render_thread(self) -> None:
        """
        Create and start this canvas's render thread.

        Main thread, with the canvas's context current. A failure is logged once and
        the canvas stays blank.
        """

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
        """
        Stop the render thread, if one is running.
        """

        thread = self._render_thread

        if thread is not None:
            self._render_thread = None
            thread.stop()

    @_check_types.do
    def _show_frame(self) -> None:
        """
        Ask Qt for the one paint that swaps the render thread's new picture in.

        Connected to the thread's ``frame_ready`` signal: this is the only place that asks Qt for a paint of a canvas that
        has a render thread. The thread is stalled until that paint's ``paintGL`` has swapped the picture
        (:meth:`~harness_designer.gl.canvas_base.render_thread.RenderThread.present`). Nothing happens if a paint has
        swapped it already.
        """

        thread = self._render_thread

        if thread is not None and thread.has_new():
            super().update()

    @_check_types.do
    def request_picture(self) -> int | None:
        """
        Ask the render thread for a picture of the scene as it is now.

        Main thread.

        :returns: The request's number, or ``None`` if this canvas is not drawn by a
                  render thread. Nobody waits for it: a request that a newer one makes
                  obsolete is drawn by the newer one.
        :rtype: int | None
        """

        thread = self._render_thread

        if thread is None or self.size is None:
            return None

        # the paint that is already posted is not to ask for a second one
        self._redraw_wanted = False
        return thread.request(self.size)

    @_check_types.do
    def draw_frame(self) -> None:
        """
        Draw the scene into the bound framebuffer, on the render thread.

        The camera is marked dirty first: it can move while a frame is being drawn, and
        clearing the mark afterwards would lose that move.
        """

        self._apply_gl_state()

        # The camera can move while a frame is being drawn, and clearing the dirty mark afterwards would lose that move.
        self.camera._is_dirty = True  # NOQA

        self._on_draw()
        self._draw_drag_pointer()

    @_check_types.do
    def _draw_drag_pointer(self) -> None:
        """
        Draw the drag pointer into the picture, if one is set.

        An exception is logged, not raised.
        """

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
        """
        Whether a drag pointer is being drawn.

        :returns: ``True`` if one is set.
        :rtype: bool
        """

        return self._drag_pointer is not None

    @_check_types.do
    def set_hover_cursor(self, shape: "QtCore.Qt.CursorShape | None") -> None:
        """
        Set the pointer shown for what is under the mouse.

        The pointer of a drag hides it; it comes back when the drag ends.

        :param shape: The pointer, or ``None`` for the usual one.
        :type shape: :class:`~PySide6.QtCore.Qt.CursorShape` | None
        """

        self.hover_cursor = shape

        if not self._pointer_hidden:
            self._apply_hover_cursor()

    @_check_types.do
    def _apply_hover_cursor(self) -> None:
        """
        Give the widget the hover pointer.
        """

        if self.hover_cursor is None:
            self.unsetCursor()
        else:
            self.setCursor(self.hover_cursor)

    @_check_types.do
    def set_drag_pointer(self, pointer: _Union[_drag_pointer.Pointer, None]) -> None:
        """
        Set the pointer drawn into the pictures while dragging.

        Main thread. The system pointer is hidden only while the mouse is over the part
        of the canvas that can be seen, so that a drag taken outside it still shows
        where the mouse is. Removing the pointer asks for a new picture without it.

        :param pointer: The pointer, or ``None`` for the system's own.
        :type pointer: :class:`~harness_designer.gl.canvas_base.drag_pointer.Pointer` | None
        """

        previous = self._drag_pointer
        self._drag_pointer = pointer

        hide = pointer is not None and pointer.over_canvas

        if hide != self._pointer_hidden:
            self._pointer_hidden = hide

            if hide:
                self.setCursor(QtCore.Qt.CursorShape.BlankCursor)
            else:
                self._apply_hover_cursor()

        # a picture without it
        if pointer is None and previous is not None:
            self.update()

    @_check_types.do
    def _update_stats(self, paint_start: float) -> None:
        """
        Feed the frame rate and object count HUD at the end of a paint.

        The rate is the number of paints over a half second window, so it is the time
        from one paint to the next, everything a frame costs, not just the time in
        ``_on_draw``. A gap of more than a second between paints restarts the window.
        ``perf_counter`` is used rather than ``time.time``, which on Windows only ticks
        every ~15 ms, a visible error on a 60 fps frame. It also applies the saved
        ``profile_events`` setting, whether or not the HUD is shown.

        :param paint_start: ``time.perf_counter()`` value at which the paint began.
        :type paint_start: float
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
        """
        Get the Qt signal that carries a GL event of a type.

        :param event_type: The event's type name (its ``GetType()`` string, the same as
                           the matching ``EVT_GL_*`` constant).
        :type event_type: str

        :returns: The bound signal.
        :rtype: PySide6.QtCore.SignalInstance

        :raises KeyError: If the name is unknown.
        """

        return self._event_signals[event_type]

    @_check_types.do
    def set_draw_floor(self, flag: bool) -> None:
        """
        Turn the floor on or off. A failure is logged, not raised.

        :param flag: Whether to draw the floor.
        :type flag: bool
        """

        try:
            self._floor.set(flag)
        except Exception as err:  # NOQA
            _logger.traceback(err, 'set floor error')

    @_check_types.do
    def _set_shader_programs(self) -> None:
        """
        Upload the camera matrices and view settings to the shader programs.

        The matrices are the camera's own row-major ones, not read from the legacy
        fixed-function matrix stack. The faces, edges, vertices and texture programs
        all need them every frame.
        """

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

        # ---------- Box program (the schematic's boxes)
        with self._shaders.box:
            self._shaders.box.set_camera(projection_matrix, view_matrix)

        # ---------- Ink program (the schematic's symbols, traces and lines)
        with self._shaders.ink:
            self._shaders.ink.set_camera(projection_matrix, view_matrix)

    @_check_types.do
    def _flush_wire_batch(self) -> None:
        """
        Draw the wires the objects have handed in with one call.

        See ``gl/wire_batch.py``. An exception is logged, as it must not leave
        ``paintGL``.
        """

        try:
            _wire_batch.BATCH.flush(self._shaders.faces)
        except Exception as err:  # NOQA
            _logger.traceback(err, 'wire batch render error')

    @_debug.logfunc
    @_check_types.do
    def _draw_scene(self, obj_data: np.ndarray | list[list[int | np.ndarray]]) -> None:
        """
        Draw the culled objects, the selected one last.

        Objects other than the selected one are drawn first, then the batched wires,
        then the selected object's active handler and the selected object. A
        translucent selected object is drawn without depth writes, followed by a depth
        only pass so that the floor does not draw over it. An error in one object is
        logged and the others are still drawn. Rows of dead objects are removed.

        :param obj_data: The rows returned by culling,
                         ``[aabb min, aabb max, position, is opaque,
                         weak reference address]``.
        :type obj_data: numpy.ndarray | list[list[int | numpy.ndarray]]
        """

        _wire_batch.BATCH.begin()
        self._shaders.forget_sent()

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
        """
        Get this canvas's view of an object. Subclasses must implement this.

        :param obj: The object.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`

        :returns: ``obj.obj3d``, ``obj.objschematic`` or ``obj.objpegboard``.
        :rtype: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`

        :raises NotImplementedError: Always, here.
        """

        raise NotImplementedError

    # (editor name, object class name) pairs already reported by _report_view_less_selection
    _reported_view_less: set[tuple[str, str]] = set()

    @_check_types.do
    def _report_view_less_selection(self) -> None:
        """
        Log that the selected object has no view in this canvas.

        There is then nothing to draw for it. Every object that can be selected is
        supposed to have a view in every canvas, an inert placeholder if it has nothing
        to show (see ``objects.objects_3d.circuit``). It is reported once per canvas
        and object class, not every frame.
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
        """
        Build this view's matrices for a frame. Subclasses must implement this.

        :raises NotImplementedError: Always, here.
        """

        raise NotImplementedError

    @_check_types.do
    def _render_floor_before(self) -> None:
        """
        Hook for a floor drawn before the objects; does nothing here.
        """

        pass

    @_check_types.do
    def _render_floor_after(self) -> None:
        """
        Hook for a floor drawn after the objects; does nothing here.
        """

        pass

    @_debug.logfunc
    @_check_types.do
    def _on_draw(self) -> None:
        """
        Draw one frame of the scene.

        Clears the buffers, updates the camera and shader programs, culls the objects
        and draws, in this order: floor "before" hook, objects, floor "after" hook,
        selected object overlay. The order matters, see the comment in the code.
        """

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
            #     print()  # DEBUG (temporary)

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
        #     print()  # DEBUG (temporary)

    @_check_types.do
    def _render_selected_overlay(self) -> None:
        """
        Draw the selected object's AABB, OBB and floor projection overlay.

        It is deliberately the very last thing drawn each frame, after the floor. The 3D
        floor has to be drawn after the real object geometry so its translucent surface
        composites over each reflective object's mirrored duplicate and reads as a
        tinted reflection. The overlay emits no reflected duplicate, and drawn after
        the floor its translucent fill blends on top of the real floor and object
        colors, which is what lets them show through the box. Drawn earlier, either the
        box would erase the floor or the floor the box, however depth writes were
        juggled.

        No special depth mask handling is needed, as nothing is drawn afterwards (see
        ``Base3D._render_overlay_group`` for why it still disables depth writes: so the
        AABB and OBB boxes do not occlude each other).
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
        Get the canvas's picture as an image.

        ``grabFramebuffer()`` is used because it resolves the multisampled widget
        framebuffer into a plain image; raw ``glReadPixels`` would be invalid against
        it.

        :returns: The picture, in RGB888.
        :rtype: PySide6.QtGui.QImage
        """

        # grabFramebuffer() renders a frame and resolves the (multisampled)
        # widget FBO into a plain image — raw glReadPixels would be invalid
        # against the MSAA framebuffer.
        return self.grabFramebuffer().convertToFormat(
            QtGui.QImage.Format.Format_RGB888)

    @_check_types.do
    def cleanup(self) -> None:
        """
        Release GL resources before the widget is destroyed.

        Currently does nothing: Qt cleans the shaders and programs up when the context
        is destroyed.
        """

        # Currently no explicit cleanup needed - shaders/programs are
        # automatically cleaned up by Qt when the context is destroyed
        pass
