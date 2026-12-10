# © 2025-2026 Kevin G. Schlosser

"""Qt application bootstrap helpers for :mod:`harness_designer`."""

from typing import Any
from collections.abc import Callable

import os
import sys
import time
import datetime
import faulthandler
import functools
import threading
import traceback as _traceback
from PySide6 import QtCore, QtGui, QtWidgets

import harness_designer as _hd
from . import logger
from . import config as _config
from . import themes as _themes
from . import qt_settings as _qt_settings
from . import check_types as _check_types
from . import controlling_worker as _controlling_worker
from . import task_threads as _task_threads

QtWidgets.QApplication.setAttribute(QtCore.Qt.ApplicationAttribute.AA_ShareOpenGLContexts)

# The 3D canvases are QOpenGLWidgets, so Qt composes the whole main window with OpenGL. QtWebEngine (the scraper's
# browser) draws through a QQuickWidget, and Qt Quick's own default graphics API is Direct3D 11 on Windows (Metal on
# macOS). That mismatch makes Qt re-create the main window's native window the first time a browser is opened -- the
# window hides and shows again, which runs the open-project prompt a second time -- and then leaves the page black.
# Telling Qt Quick to use OpenGL as well keeps one API for the whole window. This has to be in place before the first
# Qt Quick object exists; a value already set in the environment is left alone.
os.environ.setdefault('QSG_RHI_BACKEND', 'opengl')

_call_on_main = None

# The main thread: the one that imports this module when the application starts. ``call_on_main_now`` compares the calling
# thread with it.
_main_thread = threading.current_thread()

# The thread that runs the application's events, in order (controlling_worker.py, THREADING_DESIGN.md section 2).
# Made and started by App.__init__; None before that.
_worker: _controlling_worker.ControllingWorker | None = None

# How long the main thread may be blocked before the watchdog writes the stacks (App._start_hang_watchdog). A project's load runs
# in the main thread but handles events as it goes, so it does not count as blocked.
_HANG_SECONDS = 20

# Whether the hang watchdog runs at all (user, 2026-11-12: it left a ``log/hang_<time>.txt`` behind whenever the application did not exit cleanly
# (stopped from the IDE, a crash), and a slow start is not a hang). Set it to ``True`` to look for a real hang again.
_HANG_WATCHDOG = False


@_check_types.do
def _qt_message_handler(msg_type: QtCore.QtMsgType, context: QtCore.QMessageLogContext, message: str) -> None:
    """Log every Qt-native qDebug/qWarning/qCritical/qFatal message.

    Installed via qInstallMessageHandler in App._init -- see that call
    site for why this exists (Qt's own C++-side diagnostics, like a
    cross-thread OpenGL makeCurrent() failure, never raise a catchable
    Python exception, so this is the only way to ever see one logged).

    :param msg_type: The Qt message severity (QtDebugMsg/QtInfoMsg/
        QtWarningMsg/QtCriticalMsg/QtFatalMsg).
    :param context: QMessageLogContext -- may have empty file/line/
        function fields depending on build config.
    :param message: The message text.
    """
    # Benign Qt-internal noise: QOpenGLWidget canvases briefly ride along
    # on a transient top-level "ghost" window while a QDockWidget tab is
    # being dragged (even when the drop target is another dock slot in
    # the same main window, not a real float) -- each such reparent hands
    # the canvas's backing-store texture to a new QRhi, and Qt's own
    # compositor logs this warning about the stale one. Cosmetic only;
    # confirmed 2026-09-29 by reproducing it via dragging each GL canvas
    # tab (3D/schematic/pegboard) out of its notebook.
    if 'belongs to QRhi' in message and 'client code attempted to use it with QRhi' in message:
        return

    thread_name = threading.current_thread().name
    location = f'{context.file}:{context.line}' if context.file else ''
    text = f'[Qt] {message} (thread={thread_name}){" " + location if location else ""}'

    # The handler runs synchronously on whatever thread actually triggered
    # the Qt-side qWarning/qCritical call (a Python->C++ call in practice,
    # e.g. QOpenGLWidget.makeCurrent()) -- format_stack() here captures
    # that SAME thread's real Python call chain at this exact moment, the
    # one piece of information a bare Qt message never carries on its own.
    stack = ''.join(_traceback.format_stack())
    text += f'\nPython call stack (thread={thread_name}) at time of message:\n{stack}'

    if msg_type in (QtCore.QtMsgType.QtCriticalMsg, QtCore.QtMsgType.QtFatalMsg):
        logger.error(text)
    else:
        logger.warning(text)


@_check_types.do
def CallLater(func: Callable, *args: tuple[Any]) -> None:
    """Schedule a callable to execute after the current event handler returns.

    Unlike :func:`CallAfter`, this always defers ``func`` until the event loop
    regains control, even when called from the main thread. ``func`` runs on the
    main thread after every job the controlling worker had queued when this was
    called. Safe to call from any thread.

    :param func: Callable to invoke.
    :type func: collections.abc.Callable
    :param args: Positional arguments passed to ``func``.
    :type args: tuple
    """
    if _worker is None:
        QtCore.QTimer.singleShot(0, lambda f=func, a=args: f(*a))
        return

    _worker.call_later(func, *args)


@_check_types.do
def CallAfter(func: Callable, *args: tuple[Any]) -> object:
    """Schedule a callable to execute on the Qt main thread.

    A no-op before :class:`App` is constructed (e.g. the package gets
    imported for its side effects - stdout/stderr redirection starts as
    soon as ``logger`` is imported - without ever building an ``App``,
    such as a CI build importing the package to compile extensions).
    There's no main thread to dispatch to yet, so there's nothing to do.

    Called on the main thread it runs ``func`` at once and returns its result.
    Called on the controlling worker thread this waits until the main thread
    has run ``func`` and returns what it returned (``None`` once the worker is
    stopping). Called on any other thread it only queues the call and returns
    ``None``.

    :param func: Callable to invoke later.
    :type func: collections.abc.Callable
    :param args: Positional arguments passed to ``func``.
    :type args: tuple
    """
    if _call_on_main is None:
        return None

    return _worker.call_after(func, *args)


@_check_types.do
def CallOnWorker(func: Callable, *args: tuple[Any]) -> None:
    """Run ``func(*args)`` on the controlling worker thread, after every job already queued.

    The function runs off the main thread: it must not touch widgets or GL. Use
    :func:`CallAfter` from inside it to hand work to the main thread (that call waits).
    """
    _worker.call_on_worker(func, *args)


@_check_types.do
def CallWhenIdle(func: Callable, *args: tuple[Any]) -> None:
    """Run ``func(*args)`` on the main thread once the application has been idle for a second.

    It runs once, unless it returns ``True``: then it runs again at the next idle step. Each run is one step through
    :func:`CallLater`, so keep a step short. Activity between two steps puts the rest off until the next quiet second.
    """
    _worker.call_when_idle(func, *args)


@_check_types.do
def call_on_main_now(func: Callable) -> Callable:
    """Decorator: the function runs on the main thread whichever thread calls it, as soon as the main thread can.

    For the methods that update widgets, so that the controlling worker (or any thread) can call them. On the main thread it
    is a plain call and returns what the function returns. From any other thread it goes through ``CallAfter``: called on the
    worker it waits for the main thread and returns the result; called on any other thread it is only queued and returns
    ``None``, so use it on methods whose result is not needed from there.
    """

    @functools.wraps(func)
    def _wrapper(*args: tuple[Any], **kwargs: dict[str, Any]) -> object:
        ct = threading.current_thread()

        if ct is _main_thread:
            return func(*args, **kwargs)

        return CallAfter(functools.partial(func, *args, **kwargs))

    return _wrapper


@_check_types.do
def call_on_main_later(func: Callable) -> Callable:
    """Decorator: the function runs on the main thread later, after the jobs the controlling worker has queued.

    Whichever thread calls it (the main thread included) the call goes through ``CallLater``: it is never run inside the
    caller, and the caller does not wait and gets ``None`` back, so use it on methods whose result is not needed.
    """

    @functools.wraps(func)
    def _wrapper(*args: tuple[Any], **kwargs: dict[str, Any]) -> None:
        CallLater(functools.partial(func, *args, **kwargs))

    return _wrapper


@_check_types.do
def StopWorker() -> None:
    """Stop the controlling worker. Safe to call more than once, and from any thread.

    Call it before the pool and the database writer are stopped (THREADING_DESIGN.md section 5), and only once nothing
    needs ``CallLater`` any more: after it the worker runs no more jobs.
    """
    if _worker is not None:
        _worker.stop()


_after_start_cbs: list[tuple[Callable, tuple[Any]]] = []


@_check_types.do
def CallAfterStart(func: Callable, *args: tuple[Any]) -> None:
    _after_start_cbs.append((func, args))


class _AppSignals(QtCore.QObject):
    """Cross-thread signals for the App startup sequence."""
    call_on_main = QtCore.Signal(object)   # payload: a zero-arg callable


class App(QtCore.QObject):
    """Own the Qt application object and startup workflow.

    This class coordinates splash creation, background loading, and shutdown
    handling for :mod:`harness_designer`.
    """

    @_check_types.do
    def __init__(self, args: list[str]):
        """Initialise application state and cross-thread signals.

        :param args: Command-line arguments passed to the application.
        :type args: list[str]
        """
        global _call_on_main, _worker

        QtCore.QObject.__init__(self)  # must call this

        self._args = args
        self.splash = None
        self.frame = None
        self.logger = None

        # Display scaling, pen/touch and Windows platform options: Qt reads
        # these while it creates the application object.
        _qt_settings.apply_before_application()

        self._qt_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

        # Font, style, colour scheme, pointer behaviour, Qt logging rules.
        _qt_settings.apply_application(self._qt_app)

        self._signals = _AppSignals()
        self._signals.call_on_main.connect(self._dispatch)

        _call_on_main = self._signals.call_on_main

        # Emitted from the worker thread the call is queued to the main thread; the worker waits on it.
        _worker = _controlling_worker.ControllingWorker(self._signals.call_on_main.emit)
        _worker.start()

        # the database writer is there for as long as the application is; the other task threads come and go
        _task_threads.start()

        # changed settings are saved on it too
        from . import config
        config.set_writer(_task_threads.write)

    @_check_types.do
    def setStyleSheet(self, style_sheet: str) -> None:
        self._qt_app.setStyleSheet(style_sheet)

    # ------------------------------------------------------------------
    # Qt signal dispatch — runs on main thread
    # ------------------------------------------------------------------

    @_check_types.do
    def _dispatch(self, fn: Callable) -> None:  # NOQA
        """Execute a zero-argument callable on the main thread.

        :param fn: Callable emitted through :class:`_AppSignals`.
        :type fn: collections.abc.Callable
        """
        fn()

    @_check_types.do
    def call_after(self, fn: Callable) -> None:
        """Schedule fn() to run on the Qt main thread (like wx.CallAfter)."""
        self._signals.call_on_main.emit(fn)

    # ------------------------------------------------------------------
    # Startup sequence  (replaces OnInit + OnEventLoopEnter + _thread_loop)
    # ------------------------------------------------------------------

    @_check_types.do
    def _init(self) -> bool:
        """Runs on the main thread before the event loop starts."""

        # Set default QSurfaceFormat for shared OpenGL contexts
        # This MUST be called before ANY OpenGL context is created (including GL info query)
        # The format itself (MSAA, vsync, buffering, colour space, debug
        # context, ...) comes from Config.graphics / Config.debug.opengl;
        # see gl/surface_format.py. A change in Preferences needs a restart.
        from .gl import surface_format as _surface_format

        QtGui.QSurfaceFormat.setDefaultFormat(
            _surface_format.build_default_format())

        # Query GL capabilities using a temporary offscreen surface
        try:
            from .gl import info as _gl_info
            _gl_info.get()
        except Exception as err:
            from . import critical_error_dialog as _ced
            dlg = _ced.CriticalErrorDialog(None, err)
            dlg.exec()
            return False

        # Set up logger
        self.logger = logger
        logger.startup()
        self._log_gpu_info()
        if _HANG_WATCHDOG:
            self._start_hang_watchdog()

        # Capture Qt's own native warnings/errors (e.g. "Cannot make
        # QOpenGLContext current in a different thread") into the log --
        # these come from Qt's C++ side (qWarning/qCritical), not a raised
        # Python exception, so no try/except anywhere in Python code would
        # ever catch one. Logging the thread name lets an intermittent,
        # timing-dependent GL-threading issue actually be tracked down
        # from a real occurrence instead of guessed at.
        QtCore.qInstallMessageHandler(_qt_message_handler)

        _themes.load_theme(_config.Config.mainframe.theme)

        # Show splash
        try:
            from .splash_screen import Splash
            self.splash = _hd.splash = Splash(self._args, self.logger)
        except Exception as err:
            from . import critical_error_dialog as _ced
            dlg = _ced.CriticalErrorDialog(None, err)
            dlg.exec()
            return False

        # Kick off the background loading thread once the event loop is running
        self._start_loading_thread()
        return True

    @_check_types.do
    def _start_hang_watchdog(self) -> None:
        """Write the stack of every thread to ``log/hang_<time>.txt`` when the main thread has not run for a while.

        A hung application writes no crash data (nothing raises). A timer on the main thread re-arms ``faulthandler``'s watchdog
        every second; when the main thread is blocked past ``_HANG_SECONDS`` the watchdog (its own thread) dumps all stacks, again
        every ``_HANG_SECONDS`` while it stays blocked, so the file shows where the application is stuck. The file is removed at exit
        when nothing was written to it.
        """
        from .utils import paths as _paths

        log_dir = os.path.join(_paths.get_appdata(), 'log')
        os.makedirs(log_dir, exist_ok=True)

        stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        self._hang_path = os.path.join(log_dir, f'hang_{stamp}.txt')
        self._hang_file = open(self._hang_path, 'w')

        faulthandler.enable(file=self._hang_file)

        self._hang_timer = QtCore.QTimer(self)
        self._hang_timer.setInterval(1000)
        self._hang_timer.timeout.connect(self._hang_beat)
        self._hang_timer.start()
        self._hang_beat()

    @_check_types.do
    def _hang_beat(self) -> None:
        """The main thread is alive: push the watchdog's deadline out again."""
        faulthandler.dump_traceback_later(_HANG_SECONDS, repeat=True, file=self._hang_file)

    @_check_types.do
    def _log_gpu_info(self) -> None:
        """Write the detected GPU's driver, VRAM, clock, PCIe and fan details to the log.

        :meth:`.gpu.GPU.detect` finds the vendor from ``glGetString``, which only answers on a thread with an
        OpenGL context current, so a throwaway offscreen context (the same way ``gl.info`` does) is made current
        for the call. Must run on the GUI thread, after the default surface format is set. A failure here is
        logged and never stops startup.
        """
        try:
            from .gpu import GPU
            from .gpu import gpu_vendor as _gpu_vendor

            surface = QtGui.QOffscreenSurface()
            surface.setFormat(QtGui.QSurfaceFormat.defaultFormat())
            surface.create()

            context = QtGui.QOpenGLContext()
            context.setFormat(QtGui.QSurfaceFormat.defaultFormat())

            try:
                if not (context.create() and context.makeCurrent(surface)):
                    logger.warning('GPU: no OpenGL context available, GPU details not collected')
                    return

                try:
                    if _gpu_vendor.get() == _gpu_vendor.GPU_UNKNOWN:
                        logger.warning('GPU: vendor not recognised from the OpenGL strings, GPU details not collected')
                        return

                    gpu = GPU()
                    gpu.detect()
                finally:
                    context.doneCurrent()
            finally:
                surface.destroy()

            logger.info_block(f'\n--------------    GPU    ---------------\n\n{gpu}\n\n----------------------------------------')
        except Exception as err:  # NOQA
            logger.warning(f'GPU: detection failed ({err!r})')
            logger.traceback(err)

    @_check_types.do
    def _start_loading_thread(self) -> None:
        """Start the background worker that finishes application startup."""
        t = threading.Thread(target=self._thread_loop, daemon=True)
        t.start()

    @_check_types.do
    def _thread_loop(self) -> None:
        """Runs on the background thread — mirrors the original _thread_loop."""
        self.splash.wait()

        event = threading.Event()
        error = [False]

        # ---- import mainframe on main thread ----
        @_check_types.do
        def _import_mainframe() -> None:
            """Import and construct the main frame on the UI thread.

            """
            try:
                from .ui import mainframe
            except Exception as e:
                self.logger.traceback(e)
                from . import critical_error_dialog
                err_dlg = critical_error_dialog.CriticalErrorDialog(None, e)
                err_dlg.exec()
                self.splash.Show(False)
                self.splash.Destroy()
                self._qt_app.quit()
                error[0] = True
                event.set()
                return

            self.splash.SetText('Starting Mainframe')

            try:
                mainframe._mainframe = mainframe.MainFrame(
                    self.splash, self.logger
                )
            except Exception as e:
                self.logger.traceback(e)
                from . import critical_error_dialog
                err_dlg = critical_error_dialog.CriticalErrorDialog(None, e)
                err_dlg.exec()
                self.splash.Show(False)
                self.splash.Destroy()
                self._qt_app.quit()
                error[0] = True
                event.set()
                return

            _hd._mainframe = mainframe._mainframe  # NOQA
            event.set()

        self.call_after(_import_mainframe)
        event.wait()

        if error[0]:
            return

        # ---- open database ----
        try:
            _hd._mainframe.open_database(self.splash)  # NOQA
        except Exception as err:
            @_check_types.do
            def _do(e: Exception = err) -> None:
                """Report a database-open failure on the main thread.

                :param e: Exception raised while opening the database.
                :type e: Exception
                """
                self.logger.traceback(e)
                from . import critical_error_dialog
                err_dlg = critical_error_dialog.CriticalErrorDialog(None, e)
                err_dlg.exec()
                self.splash.Show(False)
                self.splash.Destroy()
                self._qt_app.quit()
                event.set()

            self.call_after(_do)
            event.wait()
            return

        @_check_types.do
        def _do() -> None:
            """Show the main frame after startup completes.

            """

            _hd._mainframe.show()  # NOQA

        self.call_after(_do)

        @_check_types.do
        def _do() -> None:
            for func, args in _after_start_cbs:
                func(*args)

        self.call_after(_do)

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------

    @_check_types.do
    def MainLoop(self) -> None:
        """Initialise the application and run the Qt event loop.

        :returns: This method does not normally return because it exits the
            process via :func:`sys.exit`.
        :rtype: None
        """
        if not self._init():
            _task_threads.stop()
            return

        try:
            result = self._qt_app.exec()
        finally:
            self.OnExit()

        sys.exit(result)

    @_check_types.do
    def OnExit(self) -> None:
        """Called by MainLoop when the event loop ends: the work that has to happen after the windows are gone."""
        from . import config

        # every queued database write is finished before anything else is closed
        from .database.db_connectors.sqlite_connector import write_queue as _write_queue

        config.set_writer(None)
        _write_queue.flush_all()
        _task_threads.stop()

        if _HANG_WATCHDOG:
            faulthandler.cancel_dump_traceback_later()
            self._hang_file.flush()
            empty = os.path.getsize(self._hang_path) == 0

            if empty:
                faulthandler.disable()
                self._hang_file.close()
                os.remove(self._hang_path)

        if self.logger:
            self.logger.info('Saving Config Data...')
        try:
            config.Config.close()
        except Exception as err:  # NOQA -- the log still has to be closed
            if self.logger:
                self.logger.traceback(err, 'the settings could not be saved at exit')

        if self.logger:
            self.logger.info('Exiting Application...')
            self.logger.log_handler.close()
            self.logger = None
