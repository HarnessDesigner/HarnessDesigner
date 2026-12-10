# © 2025-2026 Kevin G. Schlosser

from typing import TYPE_CHECKING, Union as _Union
from collections.abc import Callable

import contextlib
import gc
import types

from PySide6 import QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui
from OpenGL import GL

from .. import config as _config
# from .dialogs import closing_dialog as _closing_dialog
from . import toolbar as _toolbar
from . import idle_notifier as _idle_notifier
from .. import gl as _gl
from ..gl.canvas_base import interaction as _interaction
from ..gl import vbo as _vbo
from ..gl import context as _gl_context
from .. import handlers as _handlers
from .. import app as _app
from .. import task_threads as _task_threads
from .. import plugins as _plugins
from .. import qt_settings as _qt_settings
from .. import check_types as _check_types
from .. import memory_diagnostics as _memory_diagnostics


if TYPE_CHECKING:
    from .. import splash as _splash
    from .. import bounds as _bounds
    from ..handlers import handler_base as _handler_base
    from ..database.db_connectors import SQLConnector as _SQLConnector
    from .editor_3d import editor_3d as _editor_3d
    from .editor_pegboard import editor_pegboard as _editor_pegboard
    from .editor_schematic import editor_schematic as _editor_schematic
    from . import web_viewer as _web_viewer
    from . import editor_script as _editor_script
    from .dialogs import ray_tracing_dialog as _ray_tracing_dialog
    from .dialogs import pegboard_print_dialog as _pegboard_print_dialog
    from ..database import global_db as _global_db
    from ..database import project_db as _project_db
    from ..objects import project as _project
    from .. import objects as _objects
    from .. import logger as _logger


_mainframe: "MainFrame" = None

Config = _config.Config.mainframe

# A generous, deliberately over-large estimate of the OS title bar's
# height, used only to sanity-check a remembered Config.position/size
# against the currently-connected displays (see MainFrame.__init__
# below) -- the real frame extents aren't knowable before the OS window
# manager has actually realized the window, so this can't be exact.
# Native Windows caption height is ~31px at 100% display scaling;
# rounding well up costs nothing here (worst case, a genuinely reachable
# title bar gets reset a little too eagerly) while rounding down risks
# missing a title bar that's really off-screen.
_ASSUMED_TITLE_BAR_HEIGHT = 40

# Most often, in milliseconds, the status bar's X/Y/Z coordinate labels are
# rewritten while the mouse moves over a canvas (see MainFrame.__init__).
_STATUS_COORD_INTERVAL = 100

# ---------------------------------------------------------------------------
# EVT_GL_* constants are plain strings equal to the signal names,
# so pass them directly to editor.connect() — no mapping table needed.


class MainFrame(QtWidgets.QMainWindow):
    """
    Represent a main frame in :mod:`harness_designer.ui.mainframe`.
    """

    db_connector: "_SQLConnector" = None

    global_db: "_global_db.GLBTables" = None
    project_db: "_project_db.PJTTables" = None
    _project: "_project.Project" = None
    _project_opened: bool = False

    # True while a project loads (see loading_project): the objects are built on a loader thread, so the views can be looked
    # around, but nothing can be picked or edited.
    project_loading: bool = False
    # the window was asked to close during a load: it closes when the load is over
    _close_after_load: bool = False

    @contextlib.contextmanager
    def loading_project(self):
        """A ``with`` block around a project's load: :attr:`project_loading` is true in it and everything that edits the project is
        disabled (both are undone also when the load raises)."""
        self.project_loading = True
        locked = [widget for widget in self._editing_widgets() if widget.isEnabled()]

        for widget in locked:
            widget.setEnabled(False)

        try:
            yield
        finally:
            for widget in locked:
                widget.setEnabled(True)

            self.project_loading = False

            if self._close_after_load:
                self._close_after_load = False
                QtCore.QTimer.singleShot(0, self.close)

    @_check_types.do
    def _editing_widgets(self) -> list[QtWidgets.QWidget]:
        """What a user can edit a project with, apart from the three views."""
        return [self.system_menu, self.general_toolbar, self.editor_toolbar, self.note_toolbar, self.object_toolbar,
                self.settings3d_toolbar, self.pegboard_toolbar, self.object_browser.dock, self.editor_db.dock,
                self.editor_circuit.dock, self.editor_obj.dock, self.editor_assembly.dock]

    @property
    @_check_types.do
    def project(self) -> "_project.Project":

        while self._project is None:
            self._open_project()

        return self._project

    @project.setter
    @_check_types.do
    def project(self, value: _Union["_project.Project", None]) -> None:
        self._project = value

        if value is not None:
            # A project's notes are bulk-constructed directly into
            # Project._notes (see Project's own _load_objects helper),
            # never through add_note() -- so, unlike a freshly PLACED
            # note (see add_handlers.editor_3d.note.Note, which recomputes
            # explicitly once right after placement), every note this
            # project just loaded still only has whatever angle3d was
            # last persisted, not a real camera-facing billboard angle,
            # until something actually moves the camera. Nudging the 3D
            # camera's own position by a negligible amount fires the
            # exact same bound callback a real camera move would (see
            # gl.canvas_3d.canvas.Canvas.initializeGL/
            # _on_camera_moved_for_notes), which recomputes every
            # unlocked note in one batched pass -- cheaper and simpler
            # than a separate call here that would need its own import
            # of objects_3d.note and would run before this project's own
            # camera position/orientation has necessarily settled.
            self.editor3d.editor.camera.position.x += 0.000001

    @_check_types.do
    def __init__(self, splash: "_splash_screen.Splash", logger: _Union["_logger.Log", types.ModuleType]):
        """
        Initialise the :class:`MainFrame` instance.

        :param splash: Value for ``splash``.
        :type splash: UNKNOWN

        :param logger: Value for ``logger``.
        :type logger: :class:`_logger.Log`
        """

        QtWidgets.QMainWindow.__init__(self)

        # As early as possible so tracemalloc (when Config.debug.memory.enabled)
        # catches allocations from the rest of startup, including the database
        # opens below -- see memory_diagnostics.py's own docstring.
        _memory_diagnostics.start()

        self.config = _config.Config
        self._is_closing = False

        # The scraper's web browser is created the first time it is opened
        # (show_scraper_browser), not at startup: it pulls in QtWebEngine.
        self.scraper_browser: _Union["_web_viewer.ScraperBrowser", None] = None
        self.scraper_editor: _Union["_editor_script.ScriptEditor", None] = None
        self.ray_tracing_dialog: _Union["_ray_tracing_dialog.RayTracingDialog", None] = None
        self.pegboard_print_dialog: _Union["_pegboard_print_dialog.PegboardPrintDialog", None] = None

        splash.SetText('Startup logging ...')
        splash.flush()

        self.logger = logger
        self._clone_obj = None

        # A remembered position/size can go stale between runs -- a
        # monitor unplugged, or its resolution/arrangement changed --
        # leaving the title bar (the part actually clickable/draggable
        # to recover the window) off of every currently-connected
        # display, with no way for the user to drag it back. Config.
        # position is this widget's own top-left (see move() below and
        # _save_size()/_save_position() -- Qt's pos()/move() operate on
        # the client geometry, excluding the OS window frame), so the
        # title bar sits in a _ASSUMED_TITLE_BAR_HEIGHT-tall strip just
        # above that. If any part of that strip is off of every display
        # at once, both position and size are dropped back to None so
        # the fallback logic just below computes fresh, centered
        # defaults -- same as a first-ever launch.
        if Config.position is not None and Config.size is not None:
            title_bar = QtCore.QRect(
                int(Config.position[0]),
                int(Config.position[1]) - _ASSUMED_TITLE_BAR_HEIGHT,
                int(Config.size[0]),
                _ASSUMED_TITLE_BAR_HEIGHT)

            union = QtGui.QRegion()
            for screen in QtWidgets.QApplication.screens():
                union += QtGui.QRegion(screen.availableGeometry())

            if not QtGui.QRegion(title_bar).subtracted(union).isEmpty():
                Config.position = None
                Config.size = None

        if Config.size is None:
            screen = self.screen()
            geo = screen.availableGeometry()
            w = int(geo.width() * 0.95)
            h = int(geo.height() * 0.95)
            Config.size = (w, h)

        if Config.position is None:
            screen = self.screen()
            geo = screen.availableGeometry()
            x = (geo.width() - Config.size[0]) // 2
            y = (geo.height() - Config.size[1]) // 2
            Config.position = (x, y)

        self.setWindowTitle('Harness Designer')
        self.resize(*Config.size)
        self.move(*Config.position)

        self.db_connector = None
        self.global_db = None
        self.project = None
        self._selected_obj: "_objects.ObjectBase" = None
        self._obj_handler: _handlers.HandlerBase = None

        # Set by a mouse handler immediately before it triggers selection,
        # so _set_selected knows which viewer the click originated in and
        # can skip re-centering that one -- the user just clicked the
        # object, it's already exactly where they want it on screen.
        # Programmatic selection (tree view, "Select" menu action, etc.)
        # leaves this None, so all three viewers still center on it as
        # before.
        self._selection_source_editor: str | None = None

        # ------------------------------------------------------------------
        # Docking setup
        # Qt QMainWindow has built-in dock support. For full AUI-equivalent
        # floating/tabbing behaviour (Phase 17 note: PySide6-QtAds was
        # considered but QMainWindow dock widgets faithfully reproduce the
        # pane layout needed here; QtAds would be needed only if free-
        # floating drag-and-tab between arbitrary positions is required).
        # ------------------------------------------------------------------
        self.setDockOptions(
            QtWidgets.QMainWindow.DockOption.AnimatedDocks |
            QtWidgets.QMainWindow.DockOption.AllowNestedDocks |
            QtWidgets.QMainWindow.DockOption.AllowTabbedDocks
        )

        splash.SetText('Creating statusbar...')
        splash.flush()

        # ------------------------------------------------------------------
        # Status bar — 3 permanent QLabel widgets replace CreateStatusBar(3).
        # showMessage() is for transient notifications; coordinates use
        # permanent widgets so they are never overwritten by transient text.
        # ------------------------------------------------------------------
        status_bar = QtWidgets.QStatusBar(self)
        self.setStatusBar(status_bar)
        self.status_bar = status_bar

        fm = self.fontMetrics()
        coord_text = 'X: 0.000000'
        label_width = fm.horizontalAdvance(coord_text) + 8

        self._status_x = QtWidgets.QLabel('X: 0.000000')
        self._status_x.setFixedWidth(label_width)
        self._status_y = QtWidgets.QLabel('Y: 0.000000')
        self._status_y.setFixedWidth(label_width)
        self._status_z = QtWidgets.QLabel('Z: 0.000000')
        self._status_z.setFixedWidth(label_width)

        status_bar.addPermanentWidget(self._status_x)
        status_bar.addPermanentWidget(self._status_y)
        status_bar.addPermanentWidget(self._status_z)

        # The coordinates change on every mouse move, and QLabel.setText
        # asks the parent to re-lay-out each time (a LayoutRequest on this
        # window, which also repaints the tab bars/toolbars/panels): doing
        # that per mouse move capped the 3D view at ~45 fps. A worker thread
        # keeps only the newest text and has it written on this (the GUI)
        # thread at most every _STATUS_COORD_INTERVAL ms (coordinate_thread).
        from . import coordinate_thread as _coordinate_thread

        self._coordinate_thread = _coordinate_thread.CoordinateThread(
            _STATUS_COORD_INTERVAL / 1000.0)

        self._coordinate_thread.start()

        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setRange(0, 100)  # Set your known max here
        self.progress_bar.setValue(0)
        self.progress_bar.setMaximumWidth(300)
        self.progress_bar.setTextVisible(True)  # Shows "X%" label inside bar
        self.progress_bar.hide()

        status_bar.addPermanentWidget(self.progress_bar)
        status_bar.showMessage("Ready")

        splash.SetText('Creating bounds manager...')
        splash.flush()

        from .. import bounds

        self.bounds_manager = bounds.Manager()

        splash.SetText('Creating 3D editor...')
        splash.flush()

        from . import editor_3d

        self.editor3d = editor_3d.Editor3D(self)

        # the pooled model buffers are compacted and trimmed at idle time, under this editor's GL context
        _vbo.PooledVBOHandler.set_owner(self)

        splash.SetText('Creating 2D editor...')
        splash.flush()

        from . import editor_schematic

        self.editor2d = editor_schematic.EditorSchematic(self)

        splash.SetText('Creating peg board editor...')
        splash.flush()

        from . import editor_pegboard

        self.editor_pegboard = editor_pegboard.EditorPegboard(self)

        splash.SetText('Creating database editor...')
        splash.flush()

        from . import editor_db

        self.editor_db = editor_db.EditorDB(self)

        splash.SetText('Creating circuit editor...')
        splash.flush()

        from . import editor_circuit

        self.editor_circuit = editor_circuit.EditorCircuit(self)

        splash.SetText('Creating object editor...')
        splash.flush()

        from . import editor_obj

        self.editor_obj = editor_obj.EditorObj(self)

        splash.SetText('Creating assembly editor...')
        splash.flush()

        from . import editor_assembly

        self.editor_assembly = editor_assembly.EditorAssembly(self)

        splash.SetText('Creating object browser...')
        splash.flush()

        from . import object_browser

        self.object_browser = object_browser.ObjectBrowser(self)

        splash.SetText('Creating log viewer...')
        splash.flush()

        from . import log_viewer

        self.log_viewer = log_viewer.LogViewer(self)

        splash.SetText('Creating toolbars...')
        splash.flush()

        self.general_toolbar = _toolbar.GeneralToolbar(self)
        self.editor_toolbar = _toolbar.EditorToolbar(self)
        self.note_toolbar = _toolbar.NoteToolbar(self)
        self.object_toolbar = _toolbar.EditorObjectToolbar(self)
        self.settings3d_toolbar = _toolbar.Setting3DToolbar(self)
        self.pegboard_toolbar = _toolbar.PegBoardToolbar(self)

        splash.SetText('Loading system menu...')
        splash.flush()

        # Group the 3D, schematic, and peg board editors into one tabbed
        # notebook by default. Each dock keeps its normal Qt drag behavior
        # (AllowTabbedDocks is set above), so the user can still drag any
        # tab out into its own floating/docked window and drag it back onto
        # the tab bar to re-join the notebook — this is standard QDockWidget
        # tabbing, not custom UI. editor3d's dock is deliberately not
        # DockWidgetClosable (see editor_3d.py), so it can be floated out but
        # not closed.
        self.tabifyDockWidget(self.editor3d.dock, self.editor2d.dock)
        self.tabifyDockWidget(self.editor3d.dock, self.editor_pegboard.dock)
        self.editor3d.dock.raise_()  # 3D editor is the initially active tab

        # Track which of the 3 tabbed canvas views is currently active, so
        # the shared "Add X" toolbar (ui/toolbar/toolbar.py's
        # EditorToolbar) can gate itself to what that view actually
        # supports, and _on_tool_mode_change can dispatch a click to the
        # right view's own start_add. QDockWidget.visibilityChanged fires
        # True for whichever dock becomes the active tab in a tabbed
        # group (and False for the one it replaced) -- the standard Qt
        # idiom for tab-switch detection here, since these 3 docks are
        # tabified rather than held in an explicit QTabWidget.
        self._active_canvas_view = 'editor3d'
        self.editor3d.dock.visibilityChanged.connect(
            lambda visible: self._on_canvas_view_activated('editor3d', visible))
        self.editor2d.dock.visibilityChanged.connect(
            lambda visible: self._on_canvas_view_activated('editor2d', visible))
        self.editor_pegboard.dock.visibilityChanged.connect(
            lambda visible: self._on_canvas_view_activated('editor_pegboard', visible))
        self.editor_toolbar.set_active_view('editor3d')

        # Dock options and the toolbars' icon size / button style, from
        # Config.interface (Preferences > Appearance). The defaults are what
        # was set here before: grouped dragging, animated, tabbed and nested
        # docks, no vertical tabs.
        _qt_settings.apply_mainframe(self)

        self.setTabShape(QtWidgets.QTabWidget.TabShape(Config.tab_shape))

        # Tab bar on the right edge (vertical tabs) instead of Qt's default
        # bottom placement, for the dock area these three editors share.
        self.setTabPosition(
            QtCore.Qt.DockWidgetArea.AllDockWidgetAreas,
            QtWidgets.QTabWidget.TabPosition(Config.tab_location)
        )

        self.tabifyDockWidget(self.editor_obj.dock, self.object_browser.dock)
        self.tabifyDockWidget(self.editor_obj.dock, self.editor_circuit.dock)
        self.tabifyDockWidget(self.editor_obj.dock, self.editor_assembly.dock)
        self.tabifyDockWidget(self.editor_obj.dock, self.log_viewer.dock)

        self.editor3d.dock.raise_()  # 3D editor is the initially active tab

        # Tab bar on the right edge (vertical tabs) instead of Qt's default
        # bottom placement, for the dock area these three editors share.
        self.setTabPosition(
            QtCore.Qt.DockWidgetArea.AllDockWidgetAreas,
            QtWidgets.QTabWidget.TabPosition(Config.tab_location)
        )

        from . import system_menu
        self.system_menu = system_menu.SystemMenu(self)
        self.setMenuBar(self.system_menu)

        splash.SetText('Loading plugins...')
        splash.flush()

        from . import plugin_host

        self.plugin_host = plugin_host.PluginHost(self)
        self.plugin_host.start()

        splash.SetText('Starting boot editor...')
        splash.flush()
        from ..database.project_db import pjt_boot

        pjt_boot.PJTBootsTable.start_control(self)

        splash.SetText('Starting bundle cover editor...')
        splash.flush()
        from ..database.project_db import pjt_bundle

        pjt_bundle.PJTBundlesTable.start_control(self)

        splash.SetText('Starting bundle layout editor...')
        splash.flush()
        from ..database.project_db import pjt_bundle_layout

        pjt_bundle_layout.PJTBundleLayoutsTable.start_control(self)

        splash.SetText('Starting cavity editor...')
        splash.flush()
        from ..database.project_db import pjt_cavity

        pjt_cavity.PJTCavitiesTable.start_control(self)

        splash.SetText('Starting cover editor...')
        splash.flush()
        from ..database.project_db import pjt_cover

        pjt_cover.PJTCoversTable.start_control(self)

        splash.SetText('Starting cpa lock editor...')
        splash.flush()
        from ..database.project_db import pjt_cpa_lock

        pjt_cpa_lock.PJTCPALocksTable.start_control(self)

        splash.SetText('Starting housing editor...')
        splash.flush()
        from ..database.project_db import pjt_housing

        pjt_housing.PJTHousingsTable.start_control(self)

        splash.SetText('Starting note editor...')
        splash.flush()
        from ..database.project_db import pjt_note

        pjt_note.PJTNotesTable.start_control(self)

        splash.SetText('Starting seal editor...')
        splash.flush()
        from ..database.project_db import pjt_seal

        pjt_seal.PJTSealsTable.start_control(self)

        splash.SetText('Starting splice editor...')
        splash.flush()
        from ..database.project_db import pjt_splice

        pjt_splice.PJTSplicesTable.start_control(self)

        splash.SetText('Starting terminal editor...')
        splash.flush()
        from ..database.project_db import pjt_terminal

        pjt_terminal.PJTTerminalsTable.start_control(self)

        splash.SetText('Starting tpa lock editor...')
        splash.flush()
        from ..database.project_db import pjt_tpa_lock

        pjt_tpa_lock.PJTTPALocksTable.start_control(self)

        splash.SetText('Starting transition editor...')
        splash.flush()
        from ..database.project_db import pjt_transition

        pjt_transition.PJTTransitionsTable.start_control(self)

        splash.SetText('Starting wire editor...')
        splash.flush()
        from ..database.project_db import pjt_wire

        pjt_wire.PJTWiresTable.start_control(self)

        splash.SetText('Starting wire layout editor...')
        splash.flush()
        from ..database.project_db import pjt_wire_layout

        pjt_wire_layout.PJTWireLayoutsTable.start_control(self)

        splash.SetText('Starting wire marker editor...')
        splash.flush()
        from ..database.project_db import pjt_wire_marker

        pjt_wire_marker.PJTWireMarkersTable.start_control(self)

        splash.SetText('Starting wire service loop editor...')
        splash.flush()
        from ..database.project_db import pjt_wire_service_loop

        pjt_wire_service_loop.PJTWireServiceLoopsTable.start_control(self)

        splash.SetText('Starting cable editor...')
        splash.flush()
        from ..database.project_db import pjt_cable

        pjt_cable.PJTCablesTable.start_control(self)

        splash.SetText('Loading UI perspective...')
        splash.flush()

        # Restore saved dock layout.  saveState() returns QByteArray; we store
        # it in Config as bytes.  restoreState() accepts both QByteArray and
        # bytes directly.
        if Config.ui_perspective:
            logger.debug('SAVED UI:', repr(Config.ui_perspective))
            state = Config.ui_perspective
            self.restoreState(QtCore.QByteArray(state))

        if Config.position:
            QtCore.QTimer.singleShot(0, lambda: self.move(*Config.position))
        else:
            QtCore.QTimer.singleShot(0, self._center_on_screen)

        # ------------------------------------------------------------------
        # Connect GL canvas signals using editor3d.connect() shim.
        # editor3d.connect(signal_name, handler) calls
        # getattr(self.editor, signal_name).connect(handler) on the inner
        # QOpenGLWidget.  We derive the snake_case signal name from the
        # EVT_GL_* constants are plain strings equal to the signal names.
        # ------------------------------------------------------------------
        self._connect_editor3d_signals()
        self._connect_editor2d_signals()
        self._connect_editor_pegboard_signals()

        self.editor_toolbar.modeChanged.connect(self._on_tool_mode_change)

        # ------------------------------------------------------------------
        # Idle processing — replaces wx.EVT_IDLE.
        # _on_idle runs once each time the event queue goes from populated to
        # empty (see idle_notifier). Do not use a zero-interval QTimer for
        # this: it is always due, so the loop never sleeps and one processor
        # core is consumed.
        # ------------------------------------------------------------------
        self._idle_notifier = _idle_notifier.IdleNotifier(self, self._on_idle)
        self._splash = splash

        splash.SetText('Loading Process Manager...')
        from .. import process as _process

        self.process_manager: _process.ProcessManager = _process.ProcessManager(self)

    # ------------------------------------------------------------------
    # Dock widget factory
    # ------------------------------------------------------------------

    @_check_types.do
    def end_progress_bar(self) -> None:
        self.progress_bar.hide()

    @_check_types.do
    def set_progress(self, value: int, label: str | None = None) -> None:
        """
        Set the progress.

        :param value: Value to store or process.
        :type value: int

        :param label: Value for ``label``.
        :type label: str | None
        """

        if label is not None:
            self.status_bar.showMessage(label)

        self.progress_bar.setValue(value)

        if value == self.progress_bar.maximum():
            self.status_bar.showMessage("Ready")
            self.progress_bar.hide()

        # Pumps the event queue so the bar/label actually repaint and
        # Windows doesn't flag the window "Not Responding" during a long
        # synchronous loop (e.g. Project.__init__'s object-loading loop) --
        # same pattern the shutdown sequence already uses (see MainFrame's
        # close handler).
        QtWidgets.QApplication.processEvents()

    @_check_types.do
    def start_progress(self, label: str, max_value: int) -> None:
        """
        Start the progress.

        :param label: Value for ``label``.
        :type label: str

        :param max_value: Value for ``max_value``.
        :type max_value: int
        """

        self.progress_bar.setRange(0, max_value)
        self.progress_bar.setValue(0)
        self.status_bar.showMessage(label)
        self.progress_bar.show()

    @_check_types.do
    def _center_on_screen(self) -> None:
        """
        Execute the center on screen operation.
        """

        screen = self.screen()
        geo = screen.availableGeometry()
        x = (geo.width() - self.width()) // 2
        y = (geo.height() - self.height()) // 2
        self.move(x, y)

    # ------------------------------------------------------------------
    # GL signal wiring
    # ------------------------------------------------------------------

    @_check_types.do
    def _connect_editor3d_signals(self) -> None:
        """
        Wire all EVT_GL_* signal sentinels to their mainframe handlers.
        """

        self.editor3d.bind(_gl.EVT_GL_OBJECT_SELECTED, self._on_obj_selected_3d)
        self.editor3d.bind(_gl.EVT_GL_OBJECT_UNSELECTED, self._on_obj_unselected_3d)
        self.editor3d.bind(_gl.EVT_GL_OBJECT_ACTIVATED, self._on_obj_activated_3d)
        self.editor3d.bind(_gl.EVT_GL_OBJECT_RIGHT_CLICK, self._on_obj_right_click_3d)
        self.editor3d.bind(_gl.EVT_GL_EMPTY_RIGHT_CLICK, self._on_empty_right_click_3d)
        self.editor3d.bind(_gl.EVT_GL_OBJECT_RIGHT_DCLICK, self._on_obj_right_dclick_3d)
        self.editor3d.bind(_gl.EVT_GL_OBJECT_MIDDLE_CLICK, self._on_obj_middle_click_3d)
        self.editor3d.bind(_gl.EVT_GL_OBJECT_MIDDLE_DCLICK, self._on_obj_middle_dclick_3d)
        self.editor3d.bind(_gl.EVT_GL_OBJECT_AUX1_CLICK, self._on_obj_aux1_click_3d)
        self.editor3d.bind(_gl.EVT_GL_OBJECT_AUX1_DCLICK, self._on_obj_aux1_dclick_3d)
        self.editor3d.bind(_gl.EVT_GL_OBJECT_AUX2_CLICK, self._on_obj_aux2_click_3d)
        self.editor3d.bind(_gl.EVT_GL_OBJECT_AUX2_DCLICK, self._on_obj_aux2_dclick_3d)
        self.editor3d.bind(_gl.EVT_GL_OBJECT_DRAG, self._on_obj_drag_3d)
        self.editor3d.bind(_gl.EVT_GL_KEY_DOWN, self._on_key_down_3d)
        self.editor3d.bind(_gl.EVT_GL_KEY_UP, self._on_key_up_3d)
        self.editor3d.bind(_gl.EVT_GL_MOUSE_MOVE, self._on_mouse_move_3d)
        self.editor3d.bind(_gl.EVT_GL_CAPTURE_LOST, self._on_capture_lost_3d)
        self.editor3d.bind(_gl.EVT_GL_LEFT_DOWN, self._on_left_down_3d)
        self.editor3d.bind(_gl.EVT_GL_LEFT_UP, self._on_left_up_3d)
        self.editor3d.bind(_gl.EVT_GL_LEFT_DCLICK, self._on_left_dclick_3d)
        self.editor3d.bind(_gl.EVT_GL_RIGHT_DOWN, self._on_right_down_3d)
        self.editor3d.bind(_gl.EVT_GL_RIGHT_UP, self._on_right_up_3d)
        self.editor3d.bind(_gl.EVT_GL_RIGHT_DCLICK, self._on_right_dclick_3d)
        self.editor3d.bind(_gl.EVT_GL_MIDDLE_DOWN, self._on_middle_down_3d)
        self.editor3d.bind(_gl.EVT_GL_MIDDLE_UP, self._on_middle_up_3d)
        self.editor3d.bind(_gl.EVT_GL_MIDDLE_DCLICK, self._on_middle_dclick_3d)
        self.editor3d.bind(_gl.EVT_GL_AUX1_DOWN, self._on_aux1_down_3d)
        self.editor3d.bind(_gl.EVT_GL_AUX1_UP, self._on_aux1_up_3d)
        self.editor3d.bind(_gl.EVT_GL_AUX1_DCLICK, self._on_aux1_dclick_3d)
        self.editor3d.bind(_gl.EVT_GL_AUX2_DOWN, self._on_aux2_down_3d)
        self.editor3d.bind(_gl.EVT_GL_AUX2_UP, self._on_aux2_up_3d)
        self.editor3d.bind(_gl.EVT_GL_AUX2_DCLICK, self._on_aux2_dclick_3d)
        self.editor3d.bind(_gl.EVT_GL_CAMERA_ZOOM, self._on_camera_zoom_3d)
        self.editor3d.bind(_gl.EVT_GL_CAMERA_ORBIT, self._on_camera_orbit_3d)
        self.editor3d.bind(_gl.EVT_GL_CAMERA_WALK, self._on_camera_walk_3d)
        self.editor3d.bind(_gl.EVT_GL_CAMERA_TRUCKPEDISTAL, self._on_camera_truckpedistal_3d)
        self.editor3d.bind(_gl.EVT_GL_CAMERA_ROTATE, self._on_camera_rotate_3d)
        self.editor3d.bind(_gl.EVT_GL_CAMERA_RESET, self._on_camera_reset_3d)

    @_check_types.do
    def _on_camera_zoom_3d(self, evt: _gl.GLCameraEvent) -> None:
        self.Set3DCoordinates(evt)

    @_check_types.do
    def _on_camera_orbit_3d(self, evt: _gl.GLCameraEvent) -> None:
        self.Set3DCoordinates(evt)

    @_check_types.do
    def _on_camera_walk_3d(self, evt: _gl.GLCameraEvent) -> None:
        self.Set3DCoordinates(evt)

    @_check_types.do
    def _on_camera_truckpedistal_3d(self, evt: _gl.GLCameraEvent) -> None:
        self.Set3DCoordinates(evt)

    @_check_types.do
    def _on_camera_rotate_3d(self, evt: _gl.GLCameraEvent) -> None:
        self.Set3DCoordinates(evt)

    @_check_types.do
    def _on_camera_reset_3d(self, evt: _gl.GLCameraEvent) -> None:
        self.Set3DCoordinates(evt)

    @_check_types.do
    def _connect_editor2d_signals(self) -> None:
        self.editor2d.bind(_gl.EVT_GL_OBJECT_SELECTED,      self._on_obj_selected_2d)
        self.editor2d.bind(_gl.EVT_GL_OBJECT_UNSELECTED, self._on_obj_unselected_2d)
        self.editor2d.bind(_gl.EVT_GL_OBJECT_ACTIVATED, self._on_obj_activated_2d)
        self.editor2d.bind(_gl.EVT_GL_OBJECT_RIGHT_CLICK, self._on_obj_right_click_2d)
        self.editor2d.bind(_gl.EVT_GL_EMPTY_RIGHT_CLICK, self._on_empty_right_click_2d)
        self.editor2d.bind(_gl.EVT_GL_OBJECT_MIDDLE_CLICK, self._on_obj_middle_click_2d)
        self.editor2d.bind(_gl.EVT_GL_OBJECT_MIDDLE_DCLICK, self._on_obj_middle_dclick_2d)
        self.editor2d.bind(_gl.EVT_GL_OBJECT_AUX1_CLICK, self._on_obj_aux1_click_2d)
        self.editor2d.bind(_gl.EVT_GL_OBJECT_AUX1_DCLICK, self._on_obj_aux1_dclick_2d)
        self.editor2d.bind(_gl.EVT_GL_OBJECT_AUX2_CLICK, self._on_obj_aux2_click_2d)
        self.editor2d.bind(_gl.EVT_GL_OBJECT_AUX2_DCLICK, self._on_obj_aux2_dclick_2d)
        self.editor2d.bind(_gl.EVT_GL_OBJECT_DRAG, self._on_obj_drag_2d)
        self.editor2d.bind(_gl.EVT_GL_KEY_DOWN, self._on_key_down_2d)
        self.editor2d.bind(_gl.EVT_GL_KEY_UP, self._on_key_up_2d)
        self.editor2d.bind(_gl.EVT_GL_MOUSE_MOVE, self._on_mouse_move_2d)
        self.editor2d.bind(_gl.EVT_GL_CAPTURE_LOST, self._on_capture_lost_2d)
        self.editor2d.bind(_gl.EVT_GL_LEFT_DOWN, self._on_left_down_2d)
        self.editor2d.bind(_gl.EVT_GL_LEFT_UP, self._on_left_up_2d)
        self.editor2d.bind(_gl.EVT_GL_LEFT_DCLICK, self._on_left_dclick_2d)
        self.editor2d.bind(_gl.EVT_GL_RIGHT_DOWN, self._on_right_down_2d)
        self.editor2d.bind(_gl.EVT_GL_RIGHT_UP, self._on_right_up_2d)
        self.editor2d.bind(_gl.EVT_GL_RIGHT_DCLICK, self._on_right_dclick_2d)
        self.editor2d.bind(_gl.EVT_GL_MIDDLE_DOWN, self._on_middle_down_2d)
        self.editor2d.bind(_gl.EVT_GL_MIDDLE_UP, self._on_middle_up_2d)
        self.editor2d.bind(_gl.EVT_GL_MIDDLE_DCLICK, self._on_middle_dclick_2d)
        self.editor2d.bind(_gl.EVT_GL_AUX1_DOWN, self._on_aux1_down_2d)
        self.editor2d.bind(_gl.EVT_GL_AUX1_UP, self._on_aux1_up_2d)
        self.editor2d.bind(_gl.EVT_GL_AUX1_DCLICK, self._on_aux1_dclick_2d)
        self.editor2d.bind(_gl.EVT_GL_AUX2_DOWN, self._on_aux2_down_2d)
        self.editor2d.bind(_gl.EVT_GL_AUX2_UP, self._on_aux2_up_2d)
        self.editor2d.bind(_gl.EVT_GL_AUX2_DCLICK, self._on_aux2_dclick_2d)

    @_check_types.do
    def _connect_editor_pegboard_signals(self) -> None:
        self.editor_pegboard.bind(_gl.EVT_GL_OBJECT_SELECTED,      self._on_obj_selected_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_OBJECT_UNSELECTED, self._on_obj_unselected_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_OBJECT_ACTIVATED, self._on_obj_activated_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_OBJECT_RIGHT_CLICK, self._on_obj_right_click_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_EMPTY_RIGHT_CLICK, self._on_empty_right_click_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_OBJECT_MIDDLE_CLICK, self._on_obj_middle_click_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_OBJECT_MIDDLE_DCLICK, self._on_obj_middle_dclick_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_OBJECT_AUX1_CLICK, self._on_obj_aux1_click_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_OBJECT_AUX1_DCLICK, self._on_obj_aux1_dclick_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_OBJECT_AUX2_CLICK, self._on_obj_aux2_click_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_OBJECT_AUX2_DCLICK, self._on_obj_aux2_dclick_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_OBJECT_DRAG, self._on_obj_drag_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_KEY_DOWN, self._on_key_down_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_KEY_UP, self._on_key_up_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_MOUSE_MOVE, self._on_mouse_move_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_CAPTURE_LOST, self._on_capture_lost_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_LEFT_DOWN, self._on_left_down_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_LEFT_UP, self._on_left_up_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_LEFT_DCLICK, self._on_left_dclick_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_RIGHT_DOWN, self._on_right_down_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_RIGHT_UP, self._on_right_up_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_RIGHT_DCLICK, self._on_right_dclick_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_MIDDLE_DOWN, self._on_middle_down_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_MIDDLE_UP, self._on_middle_up_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_MIDDLE_DCLICK, self._on_middle_dclick_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_AUX1_DOWN, self._on_aux1_down_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_AUX1_UP, self._on_aux1_up_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_AUX1_DCLICK, self._on_aux1_dclick_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_AUX2_DOWN, self._on_aux2_down_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_AUX2_UP, self._on_aux2_up_pegboard)
        self.editor_pegboard.bind(_gl.EVT_GL_AUX2_DCLICK, self._on_aux2_dclick_pegboard)

    # ------------------------------------------------------------------
    # QMainWindow event overrides (replace wx.EVT_* bindings)
    # ------------------------------------------------------------------

    @_check_types.do
    def moveEvent(self, event: QtGui.QMoveEvent) -> None:
        """
        Execute the move event operation.

        :param event: Event object.
        :type event: UNKNOWN
        """

        QtWidgets.QMainWindow.moveEvent(self, event)
        QtCore.QTimer.singleShot(0, self._save_position)

    @_check_types.do
    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        """
        Execute the resize event operation.

        :param event: Event object.
        :type event: UNKNOWN
        """

        QtWidgets.QMainWindow.resizeEvent(self, event)
        QtCore.QTimer.singleShot(0, self._save_size)

    @_check_types.do
    def show_scraper_browser(self) -> None:
        """
        Open the scraper's web browser (and its inspector), creating the
        dock the first time. Meant for a toolbar button or a menu entry.
        """

        if self.scraper_browser is None:
            from . import web_viewer

            self.scraper_browser = web_viewer.ScraperBrowser(self)
            # Pick up the position the user left it in last time; a dock
            # created after restoreState() at startup is not restored by it.
            self.restoreDockWidget(self.scraper_browser.dock)
            self._link_scraper_docks()

        self.scraper_browser.Show()

    @_check_types.do
    def show_script_editor(self) -> None:
        """
        Open the scraper's script editor (and its Claude assistant),
        creating the dock the first time. Meant for a toolbar button or a
        menu entry.
        """

        if self.scraper_editor is None:
            from . import editor_script

            self.scraper_editor = editor_script.ScriptEditor(self)
            self.restoreDockWidget(self.scraper_editor.dock)
            self._link_scraper_docks()

        self.scraper_editor.Show()

    @_check_types.do
    def show_ray_tracing(self) -> None:
        """
        Open the ray tracing dialog (settings and rendered image), creating
        it the first time. It is not modal, so the 3D editor stays usable
        while a render runs. Meant for a toolbar button or a menu entry.
        """

        if self.ray_tracing_dialog is None:
            from .dialogs import ray_tracing_dialog

            self.ray_tracing_dialog = ray_tracing_dialog.RayTracingDialog(self)

        self.ray_tracing_dialog.show()
        self.ray_tracing_dialog.raise_()
        self.ray_tracing_dialog.activateWindow()

    @_check_types.do
    def show_pegboard_print(self) -> None:
        """
        Open the dialog that prints the Peg Board Editor at a chosen scale,
        creating it the first time. It is modal: the print renders through the
        peg board's own canvas, so the editor is left alone until it is done.
        Meant for a menu entry.
        """

        if self.pegboard_print_dialog is None:
            from .dialogs import pegboard_print_dialog

            self.pegboard_print_dialog = pegboard_print_dialog.PegboardPrintDialog(self)

        self.pegboard_print_dialog.refresh()
        self.pegboard_print_dialog.exec()

    @_check_types.do
    def _link_scraper_docks(self) -> None:
        """Once both scraper docks exist, connect them: code made in the
        browser's inspector goes into the script editor, and the editor's
        assistant can see the page, its selection and the picked request."""

        if self.scraper_browser is None or self.scraper_editor is None:
            return

        self.scraper_browser.panel.set_sink(self.scraper_editor)
        self.scraper_editor.panel.assistant.set_context(self.scraper_browser.panel.inspector)

    @_check_types.do
    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        """
        Execute the close event operation.

        :param event: Event object.
        :type event: UNKNOWN
        """

        # small splash dialog appears letting the user know that the
        # application is closing. This dialog has a progress bar and a message
        # that gets set which will appear directly below the bar centered.
        # this dialog should remain on top of the application centered and have
        # no buttons to close the dialog. The dialog will close right before
        # the main application completely shuts down.

        # I would like to have a type of modal functionality where all user
        # input to the main application is no longer allowed. However, I cannot
        # use the modal of the dialog because it would take control of the main
        # thread which is something we do not want to have happen.

        # I also need to know how to exit the application gracefully once all
        # of the shutdown tasks have been completed.

        if self._is_closing:
            event.accept()
            return

        if self.project_loading:
            # the loader thread is building the project: unloading it now would pull it out from under that thread
            self._close_after_load = True
            event.ignore()
            return

        self._is_closing = True

        # No more status bar coordinate hand-overs once the window is going.
        self._coordinate_thread.stop()

        # close_dlg = _closing_dialog.ClosingDialog(self, total_steps=11)
        # close_dlg.setWindowModality(QtCore.Qt.WindowModality.ApplicationModal)
        # close_dlg.show()

        self.logger.info('Harness Designer shutting down')

        # Very first step: unload the open project, same as switching
        # projects does -- this is what tears its objects down and writes
        # its bounds (see unload()/_save_project_bounds()), so it has to
        # happen while the editors and the database are all still up.
        if self._project is not None:
            self.logger.info('Unloading Project...')
            # close_dlg.set_message('Unloading Project...')
            # QtWidgets.QApplication.processEvents()

            self.unload()

        # close_dlg.set_step(1)
        QtWidgets.QApplication.processEvents()

        _memory_diagnostics.stop()

        self.logger.info('Stopping Process Manager...')
        # close_dlg.set_message('Stopping Process Manager...')

        self.process_manager.stop()

        @_check_types.do
        def _finished() -> None:
            # close_dlg.close()

            # This call is itself running through the controlling worker (CallLater), so stopping it here releases the wait
            # it is in; nothing after this needs CallLater.
            _app.StopWorker()
            QtWidgets.QApplication.instance().quit()

        @_check_types.do
        def _do() -> None:
            count = 0
            import time

            while not self.process_manager.is_stopped:
                if count == 30:
                    break

                count += 1
                time.sleep(1)

            if count == 30:
                self.logger.error('Process manager did not shut down properly...')

            # close_dlg.set_step(2)
            QtWidgets.QApplication.processEvents()

            self.logger.info('Saving UI layout...')
            # close_dlg.set_message('Saving UI layout...')
            QtWidgets.QApplication.processEvents()

            # saveState() returns QByteArray; store as bytes for Config
            Config.ui_perspective = bytes(self.saveState())
            # close_dlg.set_step(3)
            QtWidgets.QApplication.processEvents()

            @_check_types.do
            def _run(label: str, func: Callable[[], None], step: int) -> None:  # NOQA
                # time.sleep(0.250)
                self.logger.info(label)
                # close_dlg.set_message(label)
                QtWidgets.QApplication.processEvents()
                func()
                # close_dlg.set_step(step)
                QtWidgets.QApplication.processEvents()

            _run('Closing 2D Editor....', self.editor2d.Destroy, 4)
            _run('Closing Peg Board Editor....', self.editor_pegboard.Destroy, 5)
            _run('Closing 3D Editor....', self.editor3d.Destroy, 6)
            _run('Closing Database Editor....', self.editor_db.Destroy, 7)
            _run('Closing Object Editor....', self.editor_obj.Destroy, 8)
            _run('Closing Assembly Editor....', self.editor_assembly.Destroy, 9)
            _run('Closing Log Viewer....', self.log_viewer.Destroy, 10)

            if self.scraper_editor is not None:
                _run('Closing Script Editor....', self.scraper_editor.Destroy, 10)

            if self.scraper_browser is not None:
                _run('Closing Web Browser....', self.scraper_browser.Destroy, 10)

            _run('Closing Database Connection....', self.db_connector.close, 11)

            _app.CallLater(_finished)

        _app.CallLater(_do)

        event.ignore()

    @_check_types.do
    def _save_position(self) -> None:
        """
        Save the position.
        """

        pos = self.pos()
        Config.position = (pos.x(), pos.y())

    @_check_types.do
    def _save_size(self) -> None:
        """
        Save the size.
        """

        sz = self.size()
        Config.size = (sz.width(), sz.height())

    # ------------------------------------------------------------------
    # Idle processing (replaces wx.EVT_IDLE / event.RequestMore)
    # ------------------------------------------------------------------

    @_check_types.do
    def _on_idle(self) -> bool:
        """
        Idle callback: the event queue is empty.

        Does one chunk of work and returns ``True`` if more remains, in which
        case it is called again once the queue is empty (see
        ``idle_notifier``). It also runs between bursts of events while the
        application is in use: keep a chunk short, and when there is no work
        do not post events or request repaints from here, or each call brings
        on the next one.

        Meant for orphan-point cleanup by the project's ProjectCleanup
        instance; that is currently switched off.
        """

        return False

        # if self.project is None:
        #     return False
        #
        # return self.project.cleanup.process_chunk()

    # ------------------------------------------------------------------
    # Status bar helpers (public API used by canvas handlers)
    # ------------------------------------------------------------------

    @_check_types.do
    def SetStatusText(self, text: str, _: None = None) -> None:
        """
        Execute the set status text operation.

        :param text: Text value.
        :type text: UNKNOWN

        :param _:
        """

        self.status_bar.showMessage(text)

    @_check_types.do
    def RevertStatusText(self) -> None:
        """
        Execute the revert status text operation.
        """

        self.status_bar.clearMessage()

    @_check_types.do
    def Set3DCoordinates(self, evt: _gl.GLEvent | _gl.GLCameraEvent) -> None:
        """
        Execute the set 3dcoordinates operation.

        :param evt: event.
        :type evt: UNKNOWN
        """

        if isinstance(evt, _gl.GLObjectEvent):
            obj = evt.GetEventObject()
            position = obj.position
        else:
            mouse_pos = evt.GetPosition()
            position = self.editor3d.camera.get_position_on_focal_plane(mouse_pos)

        x, y, z = position.as_float
        self._set_status_coordinates(
            f'X: {round(float(x), 4)}',
            f'Y: {round(float(y), 4)}',
            f'Z: {round(float(z), 4)}')

    @_check_types.do
    def _set_status_coordinates(self, x_text: str, y_text: str,
                                z_text: str) -> None:
        """Hand the status bar coordinate text to the coordinate thread; it
        keeps only the newest and has :meth:`_write_status_coordinates` run
        on the GUI thread at most once per ``_STATUS_COORD_INTERVAL`` ms (see
        ``__init__`` for why)."""
        self._coordinate_thread.add(
            self._write_status_coordinates, x_text, y_text, z_text)

    @_check_types.do
    def _write_status_coordinates(self, x_text: str, y_text: str,
                                  z_text: str) -> None:
        """Runs on the GUI thread (called by the coordinate thread)."""
        labels = (self._status_x, self._status_y, self._status_z)
        for label, text in zip(labels, (x_text, y_text, z_text)):
            # An unchanged text still costs a re-layout, so skip it.
            if label.text() != text:
                label.setText(text)

    @_check_types.do
    def Set2DCoordinates(self, evt: _gl.GLEvent | _gl.GLCameraEvent | _gl.GLObjectEvent) -> None:
        """
        Execute the set 3dcoordinates operation.

        :param evt: event.
        :type evt: UNKNOWN
        """

        # if isinstance(evt, _gl.GLObjectEvent):
        position = evt.GetWorldPosition()
        # else:
        #     mouse_pos = evt.GetPosition()
        #     position = self.editor_pegboard.camera.get_position_on_focal_plane(mouse_pos)

        x, y, _ = position.as_float
        self._set_status_coordinates(
            f'X: {round(float(x), 4)}', f'Y: {round(float(y), 4)}', '')

    @_check_types.do
    def showEvent(self, event: QtGui.QShowEvent) -> None:
        """
        Execute the show event operation.

        :param event: Event object.
        :type event: UNKNOWN
        """

        super().showEvent(event)

        # The splash stays up (see _open_project below) -- it isn't torn
        # down here anymore. cache_primitives() (arrow/box/cylinder/sphere
        # VBOs, then the full glyph set) needs a real GL context, which
        # only exists once this window has actually been created/shown, so
        # this is the earliest point that work could start anyway. Keeping
        # the splash visible through it gives the user something better
        # than a bare wait cursor for the several-second glyph build.
        QtCore.QTimer.singleShot(0, self._open_project)

    @_check_types.do
    def _open_project(self) -> None:
        # The one-time startup work below (VBO/glyph caching, tearing down
        # the splash, loading editor_db) must run exactly once, from
        # showEvent -- guarded here because the `project` property above
        # re-enters this method any time self._project is still None (e.g.
        # the user cancelled project selection below), and re-running the
        # splash teardown on that second pass would hand cache_primitives
        # an already-None self._splash and crash on splash.SetText(...).
        if not self._project_opened:
            self._project_opened = True

            # The per-object referents scan that used to run right here has
            # been superseded by the gc.callbacks hook registered in
            # harness_designer/__init__.py, which does the same scan
            # automatically, right before the first *real* gen2 collection --
            # wherever in the app that naturally ends up happening -- instead
            # of only at this one manually-chosen point. See that module for
            # the crash investigation this all traces back to.
            from .. import shapes
            from .. import task_threads as _task_threads

            # Built on a task thread. The wait runs the event loop, so the window and the splash stay alive; the user's input
            # is held back until it is done.
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)

            try:
                _task_threads.submit(shapes.cache_primitives, self, self._splash, estimate=5.0, gl=True).wait()
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()

            if self._splash is not None:
                import time

                # ---- show main window, hide splash ----
                self._splash.SetText('DONE!')
                time.sleep(0.50)

                self._splash.Destroy()
                self._splash = None

                # Destroy() only schedules deferred deletion of the underlying
                # Qt widget (self._window.deleteLater(), see splash.py) -- the
                # actual C++ QLabel is freed on the next return to the event
                # loop. Nothing must go on to hold a live reference to this
                # same Splash instance past this point -- harness_designer.
                # splash and App.splash (see app.py's _init, where both get
                # set alongside this MainFrame's own self._splash) -- or a
                # fully reachable Python object with an already-deleted C++
                # backing sits in the object graph indefinitely, crashing the
                # first time anything (e.g. gc.collect()'s tp_traverse walk)
                # touches it. See the crash investigation this was moved from
                # (originally in showEvent, right next to the old Destroy()
                # call -- same reasoning, just relocated so the splash can
                # stay up through cache_primitives() above).
                import harness_designer as _hd
                _hd.splash = None
                if _hd._app is not None:  # NOQA
                    _hd._app.splash = None  # NOQA

            self.editor_db.load_db(self.global_db)

        from ..objects import project as _proj

        self.project = _proj.Project.select_project(self)

    @_check_types.do
    def load_project(self) -> None:
        """
        Handler for the ``File > Load Project...`` menu action.

        Shows the same open-project dialog :meth:`objects.project.Project.
        select_project` uses at startup, but can run any time the app is
        already open (``_open_project`` above only ever runs once, from
        ``showEvent``). Picking the project that's already loaded is a
        no-op -- there is no reason to tear down and reload it. Picking a
        different one constructs a new ``Project`` the same way
        ``select_project`` does, which -- via ``PJTTables.load()`` --
        calls :meth:`unload` first to release every in-memory reference to
        the outgoing project before the new project's objects load.
        """

        from ..objects import project as _proj

        resolved = _proj.Project.resolve_project_id(self)
        if resolved is None:
            return

        project_name, project_id = resolved

        if self._project is not None and project_id == self._project.project_id:
            return

        db_obj = self.project_db.projects_table[project_id]
        _proj.Config.last_project = project_name

        self.project = _proj.Project(self, db_obj, project_name, project_id)

    # ------------------------------------------------------------------
    # GL object event handlers (3D canvas)
    # ------------------------------------------------------------------

    @_check_types.do
    def _on_obj_selected_3d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj selected 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_unselected_3d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj unselected 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_activated_3d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj activated 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_right_click_3d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj right click 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()
            obj = evt.GetGLObject()

            obj.obj3d._context_menu_click_pos = evt.GetPosition()  # NOQA
            context_menu = obj.obj3d.get_context_menu()
            if context_menu is not None:
                self.plugin_host.extend_context_menu(context_menu, obj, _plugins.VIEW_3D)
                # QMenu.exec() takes a global screen position.
                # evt.GetPosition() returns a Point in _canvas local coords
                # (the inner QOpenGLWidget, not the Canvas3D container).
                x, y, _ = evt.GetPosition().as_int
                gl_widget = self.editor3d.editor._canvas  # NOQA
                global_pos = gl_widget.mapToGlobal(
                    gl_widget.rect().topLeft().__class__(x, y)
                )
                context_menu.exec(global_pos)

    # `menu_cls` is a PySide6 widget *class* (e.g. `EmptySpaceMenu3D`) --
    # every Qt widget class's metaclass is `Shiboken.ObjectType`, a `type`
    # subclass, so a bare `type` annotation here would trip Cython's
    # pure-Python-mode ArgTypeTest (it rejects any `type` subclass) the
    # moment this is actually called. Keep this `object`, not `type`.
    @_check_types.do
    def _show_empty_space_menu(self, gl_widget: QtWidgets.QWidget, menu_cls: object, evt: _gl.GLEvent) -> None:
        """
        Pop up *menu_cls* (see ``ui.widgets.empty_space_menus``) at the
        position of the right click *evt* reports, over *gl_widget* (the
        inner GL widget -- ``evt.GetPosition()`` is in its local coords).
        The same position is handed to the menu to place whatever gets added.
        """

        mouse_pos = evt.GetPosition()
        menu = menu_cls(self, mouse_pos)

        x, y, _ = mouse_pos.as_int
        global_pos = gl_widget.mapToGlobal(gl_widget.rect().topLeft().__class__(x, y))
        menu.exec(global_pos)

    @_check_types.do
    def _on_empty_right_click_3d(self, evt: _gl.GLEvent) -> None:
        """
        Right click over empty space in the 3D editor.
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
            return

        evt.Skip()

        from .widgets import empty_space_menus as _empty_space_menus

        self._show_empty_space_menu(
            self.editor3d.editor._canvas, _empty_space_menus.EmptySpaceMenu3D, evt)  # NOQA

    @_check_types.do
    def _on_empty_right_click_2d(self, evt: _gl.GLEvent) -> None:
        """
        Right click over empty space in the schematic editor.
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
            return

        evt.Skip()

        from .widgets import empty_space_menus as _empty_space_menus

        self._show_empty_space_menu(
            self.editor2d.editor._canvas, _empty_space_menus.EmptySpaceMenuSchematic, evt)  # NOQA

    @_check_types.do
    def _on_empty_right_click_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Right click over empty space in the peg board editor.
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
            return

        evt.Skip()

        from .widgets import empty_space_menus as _empty_space_menus

        self._show_empty_space_menu(
            self.editor_pegboard.editor._canvas, _empty_space_menus.EmptySpaceMenuPegboard, evt)  # NOQA

    @_check_types.do
    def _on_obj_right_dclick_3d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj right dclick 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_middle_click_3d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj middle click 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_middle_dclick_3d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj middle dclick 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_aux1_click_3d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj aux 1 click 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_aux1_dclick_3d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj aux 1 dclick 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_aux2_click_3d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj aux 2 click 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_aux2_dclick_3d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj aux 2 dclick 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_drag_3d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj drag 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_key_down_3d(self, evt: _gl.GLKeyEvent) -> None:
        """
        Handle the key down 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLKeyEvent`
        """

        if self._obj_handler is not None:
            keycode = evt.GetKeyCode()
            if keycode == QtCore.Qt.Key.Key_Escape:
                mouse_event = evt.GetMouseEvent()

                if (
                    mouse_event is not None and
                    (mouse_event.Aux1IsDown() or
                     mouse_event.Aux2IsDown() or
                     mouse_event.RightIsDown() or
                     mouse_event.MiddleIsDown() or
                     mouse_event.LeftIsDown())
                ):
                    self._obj_handler.ignore_next_input()
                else:
                    self._obj_handler.cancel()
                    self._obj_handler = None

                evt.StopPropagation()
                return

        elif evt.GetKeyCode() == QtCore.Qt.Key.Key_Escape:
            if self._cancel_active_handler_obj(self.editor3d.editor):
                evt.StopPropagation()
                return

        evt.Skip()

    @_check_types.do
    def _cancel_active_handler_obj(self, canvas: _Union["_editor_3d.Editor3DPanel", "_editor_schematic.EditorSchematicPanel", "_editor_pegboard.EditorPegboardPanel"]) -> bool:
        """
        Escape for the new object-owned handler system (see
        objectsvar.base_var.BaseVar.handle_interaction) -- there's no
        mouse position to give a CANCEL interaction (it's a key event),
        so this bypasses the normal mouse dispatch and calls straight
        through, mirroring exactly what _dispatch_to_active_handler does
        with a real mouse event: forward, then clear the pointer if
        is_handler_active went False.

        :returns: Whether an active handler was actually cancelled.
        """

        target = canvas.active_handler_obj
        if target is None:
            return False

        target.handle_interaction(
            None, None, False, _interaction.MouseInteraction.CANCEL, None)

        if not target.is_handler_active:
            canvas.active_handler_obj = None

        return True

    @_check_types.do
    def _on_key_up_3d(self, evt: _gl.GLKeyEvent) -> None:
        """
        Handle the key up 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLKeyEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_mouse_move_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the mouse move 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            self._obj_handler.hover(evt.GetPosition())
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_capture_lost_3d(self, evt: _gl.GLCaptureLostEvent) -> None:
        """
        Handle the capture lost 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLCaptureLostEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_left_down_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the left down 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            position = evt.GetPosition()
            self._obj_handler.capture_position(position)
            # grabMouse() replaces wx CaptureMouse() on the canvas widget
            self.editor3d.editor.grabMouse()
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_left_up_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the left up 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            self._obj_handler.release_capture()

            if self._obj_handler.is_finalized:
                self._obj_handler = None

            evt.StopPropagation()
            return
        else:
            evt.Skip()

        mode = self.editor_toolbar.get_mode()

        if mode == _toolbar.ID_ZOOM_IN:
            evt.StopPropagation()
            self.editor3d.editor.Zoom(1.0)
        elif mode == _toolbar.ID_ZOOM_OUT:
            evt.StopPropagation()
            self.editor3d.editor.Zoom(-1.0)

    @_check_types.do
    def _on_left_dclick_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the left dclick 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_right_down_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the right down 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_right_up_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the right up 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            self._obj_handler.finalize_at_last_point()
            if self._obj_handler.is_finalized:
                self._obj_handler = None
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_right_dclick_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the right dclick 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_middle_down_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the middle down 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_middle_up_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the middle up 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_middle_dclick_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the middle dclick 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux1_down_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 1 down 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux1_up_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 1 up 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux1_dclick_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 1 dclick 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux2_down_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 2 down 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux2_up_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 2 up 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux2_dclick_3d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 2 dclick 3D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set3DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    # ------------------------------------------------------------------
    # 2D canvas GL event handlers
    # Mirror of the _3d handlers above; the 2D editor uses the same
    # EVT_GL_* signal protocol, routed through editor2d.connect().
    # ------------------------------------------------------------------

    @_check_types.do
    def _on_obj_selected_2d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj selected 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_unselected_2d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj unselected 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_activated_2d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj activated 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_right_click_2d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj right click 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()
            obj = evt.GetGLObject()

            context_menu = obj.objschematic.get_context_menu()
            if context_menu is not None:
                self.plugin_host.extend_context_menu(context_menu, obj, _plugins.VIEW_SCHEMATIC)
                x, y, _ = evt.GetPosition().as_int
                canvas_widget = self.editor2d.editor._canvas  # NOQA
                global_pos = canvas_widget.mapToGlobal(
                    canvas_widget.rect().topLeft().__class__(x, y)
                )
                context_menu.exec(global_pos)

    @_check_types.do
    def _on_obj_right_dclick_2d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj right dclick 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_middle_click_2d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj middle click 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_middle_dclick_2d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj middle dclick 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_aux1_click_2d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj aux 1 click 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_aux1_dclick_2d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj aux 1 dclick 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_aux2_click_2d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj aux 2 click 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_aux2_dclick_2d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj aux 2 dclick 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_drag_2d(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj drag 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_key_down_2d(self, evt: _gl.GLKeyEvent) -> None:
        """
        Handle the key down 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLKeyEvent`
        """

        if self._obj_handler is not None:
            keycode = evt.GetKeyCode()
            if keycode == QtCore.Qt.Key.Key_Escape:
                mouse_event = evt.GetMouseEvent()

                if (
                    mouse_event is not None and (
                        mouse_event.Aux1IsDown() or
                        mouse_event.Aux2IsDown() or
                        mouse_event.RightIsDown() or
                        mouse_event.MiddleIsDown() or
                        mouse_event.LeftIsDown()
                    )
                ):
                    self._obj_handler.ignore_next_input()
                else:
                    self._obj_handler.cancel()
                    self._obj_handler = None

                evt.StopPropagation()
                return

        evt.Skip()

    @_check_types.do
    def _on_key_up_2d(self, evt: _gl.GLKeyEvent) -> None:
        """
        Handle the key up 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLKeyEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_mouse_move_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the mouse move 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

        # mouse_pos = evt.GetPosition()

        # if self._add_handler is not None:
        #     self._add_handler.hover(mouse_pos)
        #     evt.StopPropagation()
        # else:
        #     evt.Skip()

    @_check_types.do
    def _on_capture_lost_2d(self, evt: _gl.GLCaptureLostEvent) -> None:
        """
        Handle the capture lost 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLCaptureLostEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_left_down_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the left down 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`

        :raises RuntimeError: Raised when the operation cannot be completed.
        """

        if self._obj_handler is not None:
            position = evt.GetPosition()
            self._obj_handler.capture_position(position)
            self.editor2d.editor.grabMouse()
            evt.StopPropagation()
        else:
            evt.Skip()
        #
        # mode = self.editor_toolbar.get_mode()
        #
        # if mode == _toolbar.ID_SELECT:
        #     return
        # elif mode == _toolbar.ID_CONNECTOR:
        #     evt.StopPropagation()
        #
        #     if (
        #         self._housing_handler is not None and
        #         not self._housing_handler.is_finalized
        #     ):
        #         raise RuntimeError('sanity check')
        #
        #     self.add_housing(position2d=evt.GetPosition())
        #
        # elif mode == _toolbar.ID_TERMINAL:
        #     evt.StopPropagation()
        #     self.add_terminal(position2d=evt.GetWorldPosition())
        # elif mode == _toolbar.ID_WIRE:
        #     evt.StopPropagation()
        #     self.add_wire(position2d=evt.GetWorldPosition())
        # elif mode == _toolbar.ID_WIRE_SERVICE_LOOP:
        #     evt.StopPropagation()
        #     self.add_wire_service_loop(position2d=evt.GetWorldPosition())
        # elif mode == _toolbar.ID_SPLICE:
        #     evt.StopPropagation()
        #     self.add_splice(position2d=evt.GetWorldPosition())
        # elif mode == _toolbar.ID_NOTE:
        #     evt.StopPropagation()
        #     self.add_note(position2d=evt.GetWorldPosition())
        # elif mode == _toolbar.ID_CIRCLE:
        #     evt.StopPropagation()
        #     self.add_circle(position2d=evt.GetWorldPosition())
        # elif mode == _toolbar.ID_SQUARE:
        #     evt.StopPropagation()
        #     self.add_square(position2d=evt.GetWorldPosition())
        # elif mode == _toolbar.ID_TRANSITION:
        #     evt.StopPropagation()
        #     self.add_transition(position2d=evt.GetWorldPosition())
        # elif mode == _toolbar.ID_SEAL:
        #     evt.StopPropagation()
        #     self.add_seal(position2d=evt.GetWorldPosition())
        # elif mode == _toolbar.ID_BUNDLE_COVER:
        #     evt.StopPropagation()
        #     self.add_bundle(position2d=evt.GetWorldPosition())
        # elif mode == _toolbar.ID_TPA_LOCK:
        #     evt.StopPropagation()
        #     self.add_tpa_lock(position2d=evt.GetWorldPosition())
        # elif mode == _toolbar.ID_CPA_LOCK:
        #     evt.StopPropagation()
        #     self.add_cpa_lock(position2d=evt.GetWorldPosition())
        # elif mode == _toolbar.ID_COVER:
        #     evt.StopPropagation()
        #     self.add_cover(position2d=evt.GetWorldPosition())
        # elif mode == _toolbar.ID_ZOOM_IN:
        #     evt.StopPropagation()
        #     self.editor2d.editor.camera.zoom_at_point(evt.GetPosition(), 1.0)
        # elif mode == _toolbar.ID_ZOOM_OUT:
        #     evt.StopPropagation()
        #     self.editor2d.editor.camera.zoom_at_point(evt.GetPosition(), -1.0)

        evt.Skip()

    @_check_types.do
    def _on_left_up_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the left up 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            self._obj_handler.release_capture()

            if self._obj_handler.is_finalized:
                self._obj_handler = None

            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_left_dclick_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the left dclick 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_right_down_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the right down 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_right_up_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the right up 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_right_dclick_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the right dclick 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_middle_down_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the middle down 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_middle_up_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the middle up 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_middle_dclick_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the middle dclick 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux1_down_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 1 down 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux1_up_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 1 up 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux1_dclick_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 1 dclick 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux2_down_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 2 down 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux2_up_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 2 up 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux2_dclick_2d(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 2 dclick 2D event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    # ------------------------------------------------------------------
    # Peg board canvas GL event handlers
    # Mirror of the _2d handlers above; the peg board editor uses the same
    # EVT_GL_* signal protocol, routed through editor_pegboard.bind().
    # Phase 1 has no peg-board object-picking/dragging model yet, so these
    # only need to exist and behave generically (same _obj_handler gate as
    # every other editor) -- no new logic beyond that gate.
    # ------------------------------------------------------------------

    @_check_types.do
    def _on_obj_selected_pegboard(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj selected peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_unselected_pegboard(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj unselected peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_activated_pegboard(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj activated peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_right_click_pegboard(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj right click peg board event

         see _on_obj_right_click_3d, mirrored exactly.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()
            obj = evt.GetGLObject()

            obj.objpegboard._context_menu_click_pos = evt.GetPosition()  # NOQA
            context_menu = obj.objpegboard.get_context_menu()
            if context_menu is not None:
                self.plugin_host.extend_context_menu(context_menu, obj, _plugins.VIEW_PEGBOARD)
                x, y, _ = evt.GetPosition().as_int
                gl_widget = self.editor_pegboard.editor._canvas  # NOQA
                global_pos = gl_widget.mapToGlobal(
                    gl_widget.rect().topLeft().__class__(x, y)
                )
                context_menu.exec(global_pos)

    @_check_types.do
    def _on_obj_right_dclick_pegboard(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj right dclick peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_middle_click_pegboard(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj middle click peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_middle_dclick_pegboard(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj middle dclick peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_aux1_click_pegboard(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj aux 1 click peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_aux1_dclick_pegboard(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj aux 1 dclick peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_aux2_click_pegboard(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj aux 2 click peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_aux2_dclick_pegboard(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj aux 2 dclick peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_obj_drag_pegboard(self, evt: _gl.GLObjectEvent) -> None:
        """
        Handle the obj drag peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLObjectEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_key_down_pegboard(self, evt: _gl.GLKeyEvent) -> None:
        """
        Handle the key down peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLKeyEvent`
        """

        if self._obj_handler is not None:
            keycode = evt.GetKeyCode()
            if keycode == QtCore.Qt.Key.Key_Escape:
                mouse_event = evt.GetMouseEvent()

                if (
                    mouse_event is not None and (
                        mouse_event.Aux1IsDown() or
                        mouse_event.Aux2IsDown() or
                        mouse_event.RightIsDown() or
                        mouse_event.MiddleIsDown() or
                        mouse_event.LeftIsDown()
                    )
                ):
                    self._obj_handler.ignore_next_input()
                else:
                    self._obj_handler.cancel()
                    self._obj_handler = None

                evt.StopPropagation()
                return

        evt.Skip()

    @_check_types.do
    def _on_key_up_pegboard(self, evt: _gl.GLKeyEvent) -> None:
        """
        Handle the key up peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLKeyEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_mouse_move_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the mouse move peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            self._obj_handler.hover(evt.GetPosition())
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_capture_lost_pegboard(self, evt: _gl.GLCaptureLostEvent) -> None:
        """
        Handle the capture lost peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLCaptureLostEvent`
        """

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_left_down_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the left down peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            position = evt.GetPosition()
            self._obj_handler.capture_position(position)
            self.editor_pegboard.editor.grabMouse()
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_left_up_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the left up peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            self._obj_handler.release_capture()

            if self._obj_handler.is_finalized:
                self._obj_handler = None

            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_left_dclick_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the left dclick peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_right_down_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the right down peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_right_up_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the right up peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_right_dclick_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the right dclick peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_middle_down_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the middle down peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """
        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_middle_up_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the middle up peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_middle_dclick_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the middle dclick peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux1_down_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 1 down peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux1_up_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 1 up peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux1_dclick_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 1 dclick peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux2_down_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 2 down peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux2_up_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 2 up peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_aux2_dclick_pegboard(self, evt: _gl.GLEvent) -> None:
        """
        Handle the aux 2 dclick peg board event.

        :param evt: Event object.
        :type evt: :class:`_gl.GLEvent`
        """

        self.Set2DCoordinates(evt)

        if self._obj_handler is not None:
            evt.StopPropagation()
        else:
            evt.Skip()

    @_check_types.do
    def _on_canvas_view_activated(self, view_key: str, visible: bool) -> None:
        """
        Fired by whichever of editor3d/editor2d/editor_pegboard's own
        dock just became the active tab (visible=True) or got replaced
        by another tab becoming active (visible=False) -- see the
        visibilityChanged wiring in __init__. Only the "became active"
        edge matters here; the "no longer active" edge for the
        previously-active view fires as its own separate, redundant
        False call and is ignored.
        """

        if not visible:
            return

        self._active_canvas_view = view_key
        self.editor_toolbar.set_active_view(view_key)

    # QDockWidget.visibilityChanged / raise_() is the Qt equivalent for
    # focus-tracking; this stub preserves the hook for future use.
    # ------------------------------------------------------------------

    @_check_types.do
    def _on_pane_activated(self, dock: QtWidgets.QDockWidget) -> None:
        """
        Handle the pane activated event.

        :param dock: Value for ``dock``.
        :type dock: :class:`QDockWidget`
        """

        widget = dock.widget() if dock is not None else None

        if widget is self.editor2d.editor:
            pass
        elif widget is self.editor_pegboard.editor:
            pass
        elif widget is self.editor3d.editor:
            pass
        elif widget is self.editor_db.editor:
            pass
        elif widget is self.editor_obj.editor:
            pass
        elif widget is self.editor_assembly.editor:
            pass

    # ------------------------------------------------------------------
    # Object management
    # ------------------------------------------------------------------

    @_check_types.do
    def set_clone_obj(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Set the clone obj.

        :param obj: Object instance to operate on.
        :type obj: UNKNOWN
        """

        self._clone_obj = obj
        self.editor3d.set_clone_obj(obj)
        self.editor2d.set_clone_obj(obj)
        self.editor_pegboard.set_clone_obj(obj)

    @_check_types.do
    def get_clone_obj(self) -> _Union["_objects.ObjectBase", None]:
        """
        Return the clone obj.

        :returns: Return value. UNKNOWN details.
        :rtype: UNKNOWN
        """

        return self._clone_obj

    @_check_types.do
    def set_obj_handler(self, handler: _Union["_handler_base.HandlerBase", None]) -> None:
        """
        Install an interactive placement handler.

        Cancels any handler that is currently active. Used by the editor
        context menus to start the same add-object flows as the toolbar.

        :param handler: Handler to install.
        :type handler: :class:`_handlers.HandlerBase`
        """

        if self._obj_handler is not None and not self._obj_handler.is_finalized:
            self._obj_handler.cancel()

        self._obj_handler = handler

    @_check_types.do
    def add_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Add an object.

        Fans out to all three editors -- peg board add is now genuinely
        incremental (``obj_pegboard`` is built once, at ``obj.__init__``
        time, and ``editor_pegboard.add_object`` just registers it), matching
        ``editor2d``/``editor3d`` exactly. This no longer triggers a full
        peg-board anchor-list rebuild on every call (that used to happen via
        an unconditional ``load_project()`` here -- removed).

        :param obj: Object instance to operate on.
        :type obj: UNKNOWN
        """

        if _gl_context.CONTEXTS.has_own_context:
            # built on a loader thread: what it uploaded has to be on the GPU before a view draws it
            GL.glFinish()

        self.editor2d.add_object(obj)
        self.editor3d.add_object(obj)
        self.editor_pegboard.add_object(obj)
        # the browser is a widget: the main thread's
        _task_threads.run_on_main(self._add_to_object_browser, obj)

    @_check_types.do
    def _add_to_object_browser(self, obj: "_objects.ObjectBase") -> None:
        """
        Register ``obj`` under the appropriate category in the object
        browser tree, if it is a part type the browser tracks.

        Single dispatch point for populating the browser -- covers both a
        freshly-placed object (this runs from :meth:`add_object`, which
        every wrapper's ``__init__`` calls unconditionally) and project load
        (``objects.project.Project`` loads objects in dependency order, and
        each one's ``__init__`` still calls ``mainframe.add_object`` the same
        way). Gizmo/non-part objects (e.g. ``RotationRings``, ``MoveArrows``)
        and part types the browser has no category for (project, generic,
        project_model, wire_layout, bundle_layout) fall through untouched.
        """

        if obj.is_boot:
            self.object_browser.add_boot(obj)
        elif obj.is_bundle:
            self.object_browser.add_bundle(obj)
        elif obj.is_cable:
            self.object_browser.add_cable(obj)
        elif obj.is_cavity:
            self.object_browser.add_cavity(obj)
        elif obj.is_circuit:
            self.object_browser.add_circuit(obj)
        elif obj.is_cover:
            self.object_browser.add_cover(obj)
        elif obj.is_cpa_lock:
            self.object_browser.add_cpa_lock(obj)
        elif obj.is_housing:
            self.object_browser.add_housing(obj)
        elif obj.is_note:
            self.object_browser.add_note(obj)
        elif obj.is_seal:
            self.object_browser.add_seal(obj)
        elif obj.is_splice:
            self.object_browser.add_splice(obj)
        elif obj.is_terminal:
            self.object_browser.add_terminal(obj)
        elif obj.is_tpa_lock:
            self.object_browser.add_tpa_lock(obj)
        elif obj.is_transition:
            self.object_browser.add_transition(obj)
        elif obj.is_wire:
            self.object_browser.add_wire(obj)
        elif obj.is_wire_marker:
            self.object_browser.add_wire_marker(obj)
        elif obj.is_wire_service_loop:
            self.object_browser.add_wire_service_loop(obj)

    @_check_types.do
    def remove_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Remove the object.

        See :meth:`add_object` -- same incremental-fan-out shape, same
        removed unconditional peg-board rebuild.

        :param obj: Object instance to operate on.
        :type obj: UNKNOWN
        """

        self.editor2d.remove_object(obj)
        self.editor3d.remove_object(obj)
        self.editor_pegboard.remove_object(obj)

    @_check_types.do
    def _set_selected(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Set the selected.

        :param obj: Object instance to operate on.
        :type obj: :class:`_objects.ObjectBase`
        """

        self._selected_obj = obj
        self.editor3d.set_selected(obj)
        self.editor2d.set_selected(obj)
        self.editor_pegboard.set_selected(obj)
        self.object_browser.set_selected(obj)
        _app.CallLater(self.editor_obj.set_selected, obj)

        if obj is None:
            return

        # Only consumed (and cleared) here, not on a deselect call (obj is
        # None, above) -- a click that swaps the selection deselects the
        # old object first, which would otherwise clear the flag before
        # the new object's own _set_selected call gets to read it.
        source_editor = self._selection_source_editor
        self._selection_source_editor = None

        # Bring the newly selected object into view in any editor where
        # it isn't actually visible -- pan, and zoom out (never in) only
        # as far as needed to fit it, so clicking something already
        # visible doesn't jerk the camera around, and centering never
        # surprises the user by zooming in. All three editors share the
        # same center_on_object shape now (2D used to reuse zoom_to_fit
        # here, which always changed zoom -- fixed to match 3D/peg
        # board). "Actually visible" is checked via each editor's own
        # objects_in_window(), not the raw is_in_Xview frustum test --
        # the GL canvas is a fixed, oversized "virtual" surface that the
        # surrounding dock only crops/recenters into (see
        # CanvasWindowBase.objects_in_window's own docstring), so
        # something can be in the camera's frustum while sitting in the
        # cropped-away part the user can't actually see; is_in_Xview
        # itself is left alone since other callers (accessory placement,
        # wire/bundle handlers) genuinely mean the frustum, not the
        # visible window. Whichever editor the click that caused this
        # selection originated in is skipped entirely -- the object is
        # already exactly where the user put it on screen there, and
        # re-centering that editor just makes the click feel like it
        # teleported the view.
        if (
            source_editor != 'editor3d' and
            obj.obj3d is not None and obj not in self.editor3d.editor.objects_in_window()
        ):
            self.editor3d.editor.center_on_object(obj)

        if (
            source_editor != 'editor2d' and
            obj.objschematic is not None and obj not in self.editor2d.editor.objects_in_window()
        ):
            self.editor2d.editor.center_on_object(obj)

        if (
            source_editor != 'editor_pegboard' and
            obj.objpegboard is not None and obj not in self.editor_pegboard.editor.objects_in_window()
        ):
            self.editor_pegboard.editor.center_on_object(obj)

    @_check_types.do
    def set_selected(self, obj: "_objects.ObjectBase") -> None:  # NOQA
        """
        Set the selected.

        :param obj: Object instance to operate on.
        :type obj: :class:`_objects.ObjectBase`
        """

        if obj is not None:
            obj.set_selected(True)

    @_check_types.do
    def get_selected(self) -> _Union["_objects.ObjectBase", None]:
        """
        Return the selected.

        :returns: Return value. UNKNOWN details.
        :rtype: :class:`_objects.ObjectBase`
        """

        return self._selected_obj

    # ------------------------------------------------------------------
    # Add-object helpers
    # ------------------------------------------------------------------

    @_check_types.do
    def _get_active_canvas(self) -> _Union["_editor_3d.Editor3DPanel", "_editor_schematic.EditorSchematicPanel", "_editor_pegboard.EditorPegboardPanel"]:
        """
        Return the currently-active canvas's own inner editor widget
        (editor3d.editor / editor2d.editor / editor_pegboard.editor) --
        see self._active_canvas_view, kept up to date by
        _on_canvas_view_activated.
        """

        return {
            'editor3d': self.editor3d.editor,
            'editor2d': self.editor2d.editor,
            'editor_pegboard': self.editor_pegboard.editor,
        }[self._active_canvas_view]

    @_check_types.do
    def _on_tool_mode_change(self, mode: int) -> None:
        if self._obj_handler is not None:
            if not self._obj_handler.is_finalized:
                self._obj_handler.cancel()

            self._obj_handler = None

        # New object-owned handler system (see objects.objects_3d.wire.
        # Wire.start_add and friends) -- switching tool mode away from an
        # in-progress session cancels it the same way Escape does, on
        # whichever view is actually active (sessions are sandboxed per
        # view -- see BaseVar.handle_interaction -- so only that one can
        # possibly have anything armed right now).
        active_canvas = self._get_active_canvas()
        self._cancel_active_handler_obj(active_canvas)

        if mode == _toolbar.ID_SELECT:
            return
        elif mode == _toolbar.ID_CONNECTOR:
            # Migrated to the object-owned handler system -- see
            # objects.objects_3d.housing.Housing.start_add and its
            # objects_schematic/objects_pegboard siblings. Every view
            # supports adding a Housing (see toolbar.VIEW_MODE_IDS), so
            # this is the one mode that always needs the active-view
            # dispatch below.
            if self._active_canvas_view == 'editor2d':
                from ..objects.objects_schematic import housing as _housing_2d

                _housing_2d.Housing.start_add(self)
            elif self._active_canvas_view == 'editor_pegboard':
                from ..objects.objects_pegboard import housing as _housing_pegboard

                _housing_pegboard.Housing.start_add(self)
            else:
                from ..objects.objects_3d import housing as _housing_3d

                _housing_3d.Housing.start_add(self)
        elif mode == _toolbar.ID_TERMINAL:
            # Migrated to the object-owned handler system -- see
            # objects.objects_3d.terminal.Terminal.start_add and its
            # objects_schematic sibling (pegboard never enables this
            # button -- see toolbar.VIEW_MODE_IDS).
            if self.editor_toolbar.is_selected:
                selected = self.get_selected()
            else:
                selected = None

            if self._active_canvas_view == 'editor2d':
                from ..objects.objects_schematic import terminal as _terminal_2d

                if selected is not None and selected.is_housing:
                    _terminal_2d.Terminal.start_add(self, housing=selected)
                else:
                    _terminal_2d.Terminal.start_add(self)
            else:
                from ..objects.objects_3d import terminal as _terminal_3d

                if selected is not None and selected.is_housing:
                    _terminal_3d.Terminal.start_add(self, housing=selected)
                else:
                    _terminal_3d.Terminal.start_add(self)
        elif mode == _toolbar.ID_WIRE:
            # Migrated to the object-owned handler system (see
            # objects.objects_3d.wire.Wire.start_add and its
            # objects_schematic sibling) -- no longer tracked via
            # self._obj_handler at all; the classmethod arms
            # canvas.active_handler_obj itself.
            if self.editor_toolbar.is_selected:
                selected = self.get_selected()
            else:
                selected = None

            if self._active_canvas_view == 'editor2d':
                from ..objects.objects_schematic import wire as _wire_2d

                if selected is not None and selected.is_terminal:
                    _wire_2d.Wire.start_add(self, terminal=selected)
                elif selected is not None and selected.is_splice:
                    _wire_2d.Wire.start_add(self, splice=selected)
                # A schematic wire always starts pinned to a terminal or
                # splice (see add_handlers.editor_schematic.wire's own
                # module docstring) -- without one selected there is
                # genuinely nothing this mode can do.
            else:
                from ..objects.objects_3d import wire as _wire_3d

                if selected is not None and selected.is_terminal:
                    _wire_3d.Wire.start_add(self, terminal=selected)
                elif selected is not None and selected.is_splice:
                    _wire_3d.Wire.start_add(self, splice=selected)
                else:
                    _wire_3d.Wire.start_add(self)
        elif mode == _toolbar.ID_SPLICE:
            # Migrated to the object-owned handler system (see
            # objects.objects_3d.splice.Splice.start_add and its
            # objects_schematic sibling) -- no longer tracked via
            # self._obj_handler at all; the classmethod arms
            # canvas.active_handler_obj itself.
            if self.editor_toolbar.is_selected:
                selected = self.get_selected()
            else:
                selected = None

            if self._active_canvas_view == 'editor2d':
                from ..objects.objects_schematic import splice as _splice_2d

                if selected is not None and selected.is_wire:
                    _splice_2d.Splice.start_add(self, wire=selected)
                else:
                    _splice_2d.Splice.start_add(self)
            else:
                from ..objects.objects_3d import splice as _splice_3d

                if selected is not None and selected.is_wire:
                    _splice_3d.Splice.start_add(self, wire=selected)
                else:
                    _splice_3d.Splice.start_add(self)
        elif mode == _toolbar.ID_NOTE:
            # Migrated to the object-owned handler system -- see
            # objects.objects_3d.note.Note.start_add.
            from ..objects.objects_3d import note as _note_3d

            _note_3d.Note.start_add(self)
        elif mode == _toolbar.ID_TRANSITION:
            # Migrated to the object-owned handler system (see
            # objects.objects_3d.transition.Transition.start_add).
            # AddTransitionHandler's own signature is (mainframe, part_id) --
            # the old branch here passed the selected object where a raw
            # part_id was expected, so it's dropped entirely rather than
            # forwarded (this mode never had a "start from selection" case).
            from ..objects.objects_3d import transition as _transition_3d

            _transition_3d.Transition.start_add(self)
        elif mode == _toolbar.ID_SEAL:
            # Migrated to the object-owned handler system (see
            # objects.objects_3d.seal.Seal.start_add). The old branch here
            # passed the selection as AddSealHandler's own housing=
            # positional regardless of its actual type -- fixed to route
            # by is_housing/is_terminal/is_cavity, same bug class as the
            # Terminal/Splice/Cover/TPALock/CPALock toolbar branches.
            if self.editor_toolbar.is_selected:
                selected = self.get_selected()
            else:
                selected = None

            from ..objects.objects_3d import seal as _seal_3d

            if selected is not None and selected.is_housing:
                _seal_3d.Seal.start_add(self, housing=selected)
            elif selected is not None and selected.is_terminal:
                _seal_3d.Seal.start_add(self, terminal=selected)
            elif selected is not None and selected.is_cavity:
                _seal_3d.Seal.start_add(self, cavity=selected)
            else:
                _seal_3d.Seal.start_add(self)
        elif mode == _toolbar.ID_BUNDLE_COVER:
            # Migrated to the object-owned handler system (see
            # objects.objects_3d.bundle.Bundle.start_add). AddBundleHandler
            # never took a selection argument -- the old branch here passed
            # one anyway, an outright TypeError on every use.
            from ..objects.objects_3d import bundle as _bundle_3d

            _bundle_3d.Bundle.start_add(self)
        elif mode == _toolbar.ID_TPA_LOCK:
            # Migrated to the object-owned handler system (see
            # objects.objects_3d.tpa_lock.TPALock.start_add).
            if self.editor_toolbar.is_selected:
                selected = self.get_selected()
            else:
                selected = None

            from ..objects.objects_3d import tpa_lock as _tpa_lock_3d

            if selected is not None and selected.is_housing:
                _tpa_lock_3d.TPALock.start_add(self, housing=selected)
            else:
                _tpa_lock_3d.TPALock.start_add(self)
        elif mode == _toolbar.ID_CPA_LOCK:
            # Migrated to the object-owned handler system (see
            # objects.objects_3d.cpa_lock.CPALock.start_add).
            if self.editor_toolbar.is_selected:
                selected = self.get_selected()
            else:
                selected = None

            from ..objects.objects_3d import cpa_lock as _cpa_lock_3d

            if selected is not None and selected.is_housing:
                _cpa_lock_3d.CPALock.start_add(self, housing=selected)
            else:
                _cpa_lock_3d.CPALock.start_add(self)
        elif mode == _toolbar.ID_COVER:
            # Migrated to the object-owned handler system (see
            # objects.objects_3d.cover.Cover.start_add).
            if self.editor_toolbar.is_selected:
                selected = self.get_selected()
            else:
                selected = None

            from ..objects.objects_3d import cover as _cover_3d

            if selected is not None and selected.is_housing:
                _cover_3d.Cover.start_add(self, housing=selected)
            else:
                _cover_3d.Cover.start_add(self)

    @_check_types.do
    def unload(self) -> None:
        """
        Tear down the currently loaded project's in-memory state,
        without touching the database or deleting anything.

        The sole caller is ``database.project_db.pjt_bases.PJTTables.
        load()``, which runs this as its very first step, before it
        re-scopes every ``PJT*Table`` wrapper to a (possibly different)
        project id -- so this fires for every project load, including the
        very first one at startup (when there is nothing yet to tear down,
        hence the early return) and every subsequent switch made through
        :meth:`load_project`/``objects.project.Project.select_project``.

        Clears every reference this app holds to the outgoing project's
        objects -- any in-progress placement handler, the current
        selection, the three canvases' scene lists, the object browser
        tree, the object editor dock, and the ``Project``'s own per-type
        registries -- so the pooled VBOs those objects hold onto
        (``gl.vbo.PooledVBOHandler``) can be released back to the pool.
        Never calls ``ObjectBase.delete()``/``db_obj.delete()`` -- the DB
        rows and the project's own row are untouched; ``self._project``
        itself is left as-is, since ``objects.project.Project.__init__``
        (the only thing that ever calls this, indirectly) always
        overwrites it with the new project moments after this returns.
        """

        old_project = self._project
        if old_project is None:
            return

        if self._obj_handler is not None:
            if not self._obj_handler.is_finalized:
                self._obj_handler.cancel()
            self._obj_handler = None

        self._selected_obj = None
        self.editor3d.set_selected(None)
        self.editor2d.set_selected(None)
        self.editor_pegboard.set_selected(None)
        self.object_browser.set_selected(None)
        self.editor_obj.set_selected(None)

        self.editor3d.clear()
        self.editor2d.clear()
        self.editor_pegboard.clear()
        self.object_browser.reset()
        self.editor_circuit.editor.load_project(None)

        old_project.close()

        # The 3D focal target holds slots in every view's bounds pools too:
        # delete it with the rest of the objects, so its box isn't counted
        # in the bounds saved below and doesn't outlive the pool reset
        # after. Project.__init__ recreates it for the next project.
        self.editor3d.editor.delete_focal_target()

        # Stored bounds go after everything above has been torn down: a
        # torn-down object's box is still in its view's AABB pool (slots
        # are only released by ObjectBase.delete(), which this never
        # calls), so the pools still hold exactly what the project
        # occupied.
        self._save_project_bounds(old_project)

        # Only now, with the bounds saved, empty the pools -- for the same
        # reason: nothing releases the torn-down objects' slots. Slots
        # owned by the canvases themselves (the 3D focal target) are kept.
        self.bounds_manager.reset()

        gc.collect()

    @_check_types.do
    def _save_project_bounds(self, project: "_project.Project") -> None:
        """
        Write the extent of everything *project* occupies in each editor
        view (from that view's AABB pool) into its ``bounds_3d``/
        ``bounds_schematic``/``bounds_pegboard`` columns, so the next load
        can frame the cameras before any object exists.

        A view with nothing in it stores ``None``. Failures are logged
        rather than raised: this runs on the shutdown path, where an
        exception would stop the application from ever closing.

        :param project: The project whose bounds to store.
        :type project: :class:`_project.Project`
        """

        @_check_types.do
        def _extent_value(view: "_bounds.View") -> list[list[float]] | None:
            extent = view.aabb.extent()
            if extent is None:
                return None

            return [extent[0].tolist(), extent[1].tolist()]

        try:
            project.db_obj.bounds_3d = _extent_value(self.bounds_manager.editor_3d)
            project.db_obj.bounds_schematic = _extent_value(self.bounds_manager.editor_schematic)
            project.db_obj.bounds_pegboard = _extent_value(self.bounds_manager.editor_pegboard)
        except Exception as err:  # NOQA
            self.logger.error(f'could not save project bounds: {err!r}')

    @_check_types.do
    def open_database(self, splash: "_splash_screen.Splash") -> None:
        """
        Open the database.

        :param splash: Value for ``splash``.
        :type splash: UNKNOWN
        """

        from ..database.db_connectors import SQLConnector

        self.db_connector = SQLConnector(self)
        self.db_connector.connect(splash)

        from ..database import global_db
        from ..database import project_db

        self.global_db = global_db.GLBTables(splash, self)
        self.project_db = project_db.PJTTables(splash, self)
