# © 2025-2026 Kevin G. Schlosser

"""
Qt application bootstrap and thread hand-over helpers.

:class:`App` owns the ``QApplication``, the splash screen, the background
loading thread, the controlling worker and the shutdown sequence. The module
functions (:func:`CallAfter`, :func:`CallLater`, :func:`CallOnWorker` and so
on) are how code moves work between the main thread and the worker.

Importing the module sets ``AA_ShareOpenGLContexts`` and, if it is not
already set, ``QSG_RHI_BACKEND=opengl``; both must be in place before the
``QApplication`` exists.
"""

from typing import Any
from collections.abc import Callable

import os
import sys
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


QtWidgets.QApplication.setAttribute(
    QtCore.Qt.ApplicationAttribute.AA_ShareOpenGLContexts)

# The 3D canvases are QOpenGLWidgets, so Qt composes the whole main window
# with OpenGL. QtWebEngine (the scraper's browser) draws through a QQuickWidget,
# and Qt Quick's own default graphics API is Direct3D 11 on Windows (Metal on
# macOS). That mismatch makes Qt re-create the main window's native window the
# first time a browser is opened -- the window hides and shows again, which runs
# the open-project prompt a second time -- and then leaves the page black.
# Telling Qt Quick to use OpenGL as well keeps one API for the whole window.
# This has to be in place before the first Qt Quick object exists; a value
# already set in the environment is left alone.
os.environ.setdefault('QSG_RHI_BACKEND', 'opengl')

_call_on_main = None

# The main thread: the one that imports this module when the application starts.
# ``call_on_main_now`` compares the calling thread with it.
_main_thread = threading.current_thread()

# The thread that runs the application's events,
# in order (controlling_worker.py, THREADING_DESIGN.md section 2).
# Made and started by App.__init__; None before that.
_worker: _controlling_worker.ControllingWorker | None = None

# How long the main thread may be blocked before the watchdog writes the stacks
# (App._start_hang_watchdog). A project's load runs in the main thread but
# handles events as it goes, so it does not count as blocked.
_HANG_SECONDS = 20

# Whether the hang watchdog runs at all (user, 2026-11-12: it left a
# ``log/hang_<time>.txt`` behind whenever the application did not exit cleanly
# (stopped from the IDE, a crash), and a slow start is not a hang). Set it to
# ``True`` to look for a real hang again.
_HANG_WATCHDOG = False


@_check_types.do
def _qt_message_handler(msg_type: QtCore.QtMsgType,
                        context: QtCore.QMessageLogContext,
                        message: str) -> None:

    """
    Log every message Qt emits from its C++ side.

    Installed with ``qInstallMessageHandler`` by :meth:`App._init`. Qt's own
    diagnostics, such as a failed ``makeCurrent()`` from the wrong thread, never
    raise a Python exception, so this is the only way they reach the log. The
    Python stack of the thread that triggered the message is logged with it.
    Critical and fatal messages are logged as errors, everything else as
    warnings. One harmless ``QRhi`` warning seen while dock tabs are dragged is
    dropped.

    :param msg_type: Severity of the message.
    :type msg_type: ~PySide6.QtCore.QtMsgType

    :param context: Source location; its fields may be empty, depending on how
                    Qt was built.
    :type context: ~PySide6.QtCore.QMessageLogContext

    :param message: Text of the message.
    :type message: str
    """

    # Benign Qt-internal noise: QOpenGLWidget canvases briefly ride along
    # on a transient top-level "ghost" window while a QDockWidget tab is
    # being dragged (even when the drop target is another dock slot in
    # the same main window, not a real float) -- each such reparent hands
    # the canvas's backing-store texture to a new QRhi, and Qt's own
    # compositor logs this warning about the stale one. Cosmetic only;
    # confirmed 2026-09-29 by reproducing it via dragging each GL canvas
    # tab (3D/schematic/pegboard) out of its notebook.
    if (
        'belongs to QRhi' in message and
        'client code attempted to use it with QRhi' in message
    ):
        return

    thread_name = threading.current_thread().name

    if context.file:
        location = f'{context.file}:{context.line}'
    else:
        location = ''

    text = (f'[Qt] {message} (thread={thread_name})'
            f'{" " + location if location else ""}')

    # The handler runs synchronously on whatever thread actually triggered
    # the Qt-side qWarning/qCritical call (a Python->C++ call in practice,
    # e.g. QOpenGLWidget.makeCurrent()) -- format_stack() here captures
    # that SAME thread's real Python call chain at this exact moment, the
    # one piece of information a bare Qt message never carries on its own.
    stack = ''.join(_traceback.format_stack())
    text += (f'\nPython call stack (thread={thread_name}) '
             f'at time of message:\n{stack}')

    if msg_type in (QtCore.QtMsgType.QtCriticalMsg,
                    QtCore.QtMsgType.QtFatalMsg):

        logger.error(text)

    else:
        logger.warning(text)


@_check_types.do
def CallLater(func: Callable, *args: tuple[Any]) -> None:
    """
    Run a callable on the main thread after the current handler has returned.

    Unlike :func:`CallAfter` this always defers, even when called on the main
    thread, until the event loop has control again. The call also goes behind
    every job the controlling worker had queued when it was made. Before the
    worker exists a zero length :class:`~PySide6.QtCore.QTimer` is used. Safe
    to call from any thread.

    :param func: Callable to invoke.
    :type func: collections.abc.Callable

    :param args: Positional arguments passed to ``func``.
    :type args: tuple[Any]
    """

    if _worker is None:
        QtCore.QTimer.singleShot(0, lambda f=func, a=args: f(*a))

        return

    _worker.call_later(func, *args)


@_check_types.do
def CallAfter(func: Callable, *args: tuple[Any]) -> object:
    """
    Run a callable on the Qt main thread as soon as it can.

    * Called on the main thread: ``func`` runs at once and its result
                                 is returned.
    * Called on the controlling worker: waits until the main thread has run
                                        ``func`` and returns its result, or
                                        ``None`` once the worker is stopping.
    * Called on any other thread: the call is only queued and ``None``
                                  is returned.

    Before :class:`App` is constructed it does nothing. The package can be
    imported without ever building an application (a CI build, for example),
    and there is no main thread to dispatch to then.

    :param func: Callable to invoke.
    :type func: collections.abc.Callable

    :param args: Positional arguments passed to ``func``.
    :type args: tuple[Any]

    :returns: The result of ``func`` or ``None``, as described above.
    :rtype: object
    """

    if _call_on_main is None:
        return None

    return _worker.call_after(func, *args)


@_check_types.do
def CallOnWorker(func: Callable, *args: tuple[Any]) -> None:
    """
    Run a callable on the controlling worker after every job already queued.

    ``func`` runs off the main thread, so it must not touch widgets or GL;
    use :func:`CallAfter` inside it to hand that work to the main thread
    (the call waits).

    :param func: Callable to invoke.
    :type func: collections.abc.Callable

    :param args: Positional arguments passed to ``func``.
    :type args: tuple[Any]
    """

    _worker.call_on_worker(func, *args)


@_check_types.do
def CallWhenIdle(func: Callable, *args: tuple[Any]) -> None:
    """
    Run a callable once the application has been idle for a second.

    It runs on the main thread, once, unless it returns ``True``; then it runs
    again at the next idle step. Each run is one step through :func:`CallLater`,
    so keep a step short. Activity between two steps puts the rest off until the
    next quiet second.

    :param func: Callable to invoke.
    :type func: collections.abc.Callable

    :param args: Positional arguments passed to ``func``.
    :type args: tuple[Any]
    """

    _worker.call_when_idle(func, *args)


@_check_types.do
def call_on_main_now(func: Callable) -> Callable:
    """
    Decorate a function so it always runs on the main thread, without delay.

    Meant for methods that update widgets, so that the controlling worker or
    any other thread can call them. On the main thread it is a plain call.
    From another thread it goes through :func:`CallAfter`: the controlling
    worker waits and gets the result, any other thread only queues it and gets
    ``None``, so use it there only on methods whose result is not needed.

    :param func: Function to wrap.
    :type func: collections.abc.Callable

    :returns: The wrapper.
    :rtype: collections.abc.Callable
    """

    @functools.wraps(func)
    def _wrapper(*args: tuple[Any], **kwargs: dict[str, Any]) -> object:
        """
        Call the wrapped function on the main thread.

        :param args: Positional arguments of the wrapped function.
        :type args: tuple[Any]

        :param kwargs: Keyword arguments of the wrapped function.
        :type kwargs: dict[str, Any]

        :returns: The function's result,
                  or ``None`` if the call was only queued.
        :rtype: object
        """

        ct = threading.current_thread()

        if ct is _main_thread:
            return func(*args, **kwargs)

        return CallAfter(functools.partial(func, *args, **kwargs))

    return _wrapper


@_check_types.do
def call_on_main_later(func: Callable) -> Callable:
    """
    Decorate a function so it runs on the main thread later.

    Whichever thread calls it, the main thread included, the call goes through
    :func:`CallLater`, behind the jobs the controlling worker has queued.
    It never runs inside the caller, which does not wait and gets ``None``,
    so use it on methods whose result is not needed.

    :param func: Function to wrap.
    :type func: collections.abc.Callable

    :returns: The wrapper.
    :rtype: collections.abc.Callable
    """

    @functools.wraps(func)
    def _wrapper(*args: tuple[Any], **kwargs: dict[str, Any]) -> None:
        """
        Queue the wrapped function with :func:`CallLater`.

        :param args: Positional arguments of the wrapped function.
        :type args: tuple[Any]

        :param kwargs: Keyword arguments of the wrapped function.
        :type kwargs: dict[str, Any]
        """

        CallLater(functools.partial(func, *args, **kwargs))

    return _wrapper


@_check_types.do
def StopWorker() -> None:
    """
    Stop the controlling worker.

    Safe to call more than once, from any thread, and before the worker exists.
    Call it before the pool and the database writer are stopped
    (THREADING_DESIGN.md section 5), and only when nothing needs
    :func:`CallLater` any more, because the worker runs no further jobs.
    """

    if _worker is not None:
        _worker.stop()


_after_start_cbs: list[tuple[Callable, tuple[Any]]] = []


@_check_types.do
def CallAfterStart(func: Callable, *args: tuple[Any]) -> None:
    """
    Remember a call to make once the main window has been shown.

    The calls are run on the main thread, in the order added, at the end of
    :meth:`App._thread_loop`. A call added after that is never run.

    :param func: Callable to invoke.
    :type func: collections.abc.Callable

    :param args: Positional arguments passed to ``func``.
    :type args: tuple[Any]
    """

    _after_start_cbs.append((func, args))


class _AppSignals(QtCore.QObject):
    """
    Signal that carries calls from other threads to the main thread.

    ``call_on_main`` has one argument, a callable that takes no arguments.
    """

    call_on_main = QtCore.Signal(object)   # payload: a zero-arg callable


class App(QtCore.QObject):
    """
    Own the Qt application object and the startup and shutdown sequence.

    * splash: the splash screen, once :meth:`_init` has made it
    * frame: set to ``None``; the main frame is kept on the package as
             ``harness_designer._mainframe``
    * logger: the :mod:`~harness_designer.logger` package, once started
    """

    @_check_types.do
    def __init__(self, args: list[str]):
        """
        Create the ``QApplication`` and the application's own threads.

        Settings that Qt reads while it creates the application are applied
        first. The main thread signal is connected, the controlling worker
        and the database writer are started and changed settings are routed
        to the writer.

        :param args: Command line arguments of the application.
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

        self._qt_app = (QtWidgets.QApplication.instance() or
                        QtWidgets.QApplication(sys.argv))

        # Font, style, colour scheme, pointer behaviour, Qt logging rules.
        _qt_settings.apply_application(self._qt_app)

        self._signals = _AppSignals()
        self._signals.call_on_main.connect(self._dispatch)

        _call_on_main = self._signals.call_on_main

        # Emitted from the worker thread the call is queued to the main thread;
        # the worker waits on it.
        _worker = _controlling_worker.ControllingWorker(
            self._signals.call_on_main.emit)

        _worker.start()

        # the database writer is there for as long as the application is;
        # the other task threads come and go
        _task_threads.start()

        # changed settings are saved on it too
        from . import config

        config.set_writer(_task_threads.write)

    @_check_types.do
    def setStyleSheet(self, style_sheet: str) -> None:
        """
        Set the style sheet of the whole application.

        :param style_sheet: Qt style sheet text.
        :type style_sheet: str
        """

        self._qt_app.setStyleSheet(style_sheet)

    # ------------------------------------------------------------------
    # Qt signal dispatch — runs on main thread
    # ------------------------------------------------------------------

    @_check_types.do
    def _dispatch(self, fn: Callable) -> None:  # NOQA
        """
        Run a callable received through the main thread signal.

        :param fn: Callable with no arguments.
        :type fn: collections.abc.Callable
        """

        fn()

    @_check_types.do
    def call_after(self, fn: Callable) -> None:
        """
        Emit a callable on the main thread signal, like ``wx.CallAfter``.

        On the main thread it runs immediately;
        from another thread it is queued.

        :param fn: Callable with no arguments.
        :type fn: collections.abc.Callable
        """

        self._signals.call_on_main.emit(fn)

    # ------------------------------------------------------------------
    # Startup sequence  (replaces OnInit + OnEventLoopEnter + _thread_loop)
    # ------------------------------------------------------------------

    @_check_types.do
    def _init(self) -> bool:
        """
        Do the startup work that runs on the main thread before the event loop.

        The default OpenGL surface format is set before any context exists,
        the logger is started, the GPU is reported, Qt's message handler is
        installed, the theme and splash screen are loaded and the loading
        thread is started. A failure of the OpenGL query or the splash screen
        is shown in a critical error dialog.

        :returns: ``False`` if the application cannot start.
        :rtype: bool
        """

        # Set default QSurfaceFormat for shared OpenGL contexts
        # This MUST be called before ANY OpenGL context is created
        # (including GL info query) The format itself (MSAA, vsync, buffering,
        # colour space, debug context, ...) comes from
        # Config.graphics/Config.debug.opengl;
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
        """
        Dump every thread's stack if the main thread stops running for a while.

        A hung application writes no crash data, since nothing raises. A timer
        on the main thread re-arms ``faulthandler``'s watchdog every second;
        when the main thread is blocked past ``_HANG_SECONDS`` the watchdog
        (its own thread) writes all stacks to ``log/hang_<time>.txt``, again
        every ``_HANG_SECONDS`` while it stays blocked, so the file shows where
        the application is stuck. :meth:`OnExit` removes the file if nothing
        was written. Only used when ``_HANG_WATCHDOG`` is on.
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
        """
        Push the watchdog's deadline out; the main thread is alive.
        """

        faulthandler.dump_traceback_later(
            _HANG_SECONDS, repeat=True, file=self._hang_file)

    @_check_types.do
    def _log_gpu_info(self) -> None:
        """
        Write the detected GPU's details to the log.

        The driver, VRAM, clock, PCIe and fan details are logged.
        :meth:`harness_designer.gpu.GPU.detect` finds the vendor from
        ``glGetString``, which only answers on a thread with a current
        OpenGL context, so a throwaway offscreen context (the way
        ``gl.info`` does it) is made current for the call. Must run on
        the GUI thread after the default surface format is set. A failure
        is logged and never stops startup.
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
                    logger.warning('GPU: no OpenGL context available, '
                                   'GPU details not collected')

                    return

                try:
                    if _gpu_vendor.get() == _gpu_vendor.GPU_UNKNOWN:
                        logger.warning('GPU: vendor not recognised from the '
                                       'OpenGL strings, '
                                       'GPU details not collected')

                        return

                    gpu = GPU()
                    gpu.detect()
                finally:
                    context.doneCurrent()
            finally:
                surface.destroy()

            logger.info_block(f'\n--------------    GPU    ---------------\n\n'
                              f'{gpu}\n\n----------------------------------------')

        except Exception as err:  # NOQA
            logger.warning(f'GPU: detection failed ({err!r})')
            logger.traceback(err)

    @_check_types.do
    def _start_loading_thread(self) -> None:
        """
        Start the daemon thread that finishes application startup.
        """

        t = threading.Thread(target=self._thread_loop, daemon=True)
        t.start()

    @_check_types.do
    def _thread_loop(self) -> None:
        """
        Finish startup from a background thread.

        After :meth:`~harness_designer.splash_screen.Splash.wait` returns,
        the main window is imported and built on the main thread, the database
        is opened, the window is shown and the calls added with
        :func:`CallAfterStart` are run. A failure to build the window or open
        the database shows a critical error dialog and quits the application.
        """

        self.splash.wait()

        event = threading.Event()
        error = [False]

        # ---- import mainframe on main thread ----
        @_check_types.do
        def _import_mainframe() -> None:
            """
            Import and build the main frame on the main thread.

            On failure the error is logged and shown, the splash screen
            is destroyed and the application quits. The waiting loading
            thread is released either way.
            """

            try:
                from .ui import mainframe

            except Exception as e:
                self.logger.traceback(e)
                from . import critical_error_dialog

                err_dlg = critical_error_dialog.CriticalErrorDialog(
                    None, e)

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
                    self.splash, self.logger)

            except Exception as e:
                self.logger.traceback(e)

                from . import critical_error_dialog

                err_dlg = critical_error_dialog.CriticalErrorDialog(
                    None, e)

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
                """
                Report a failure to open the database and quit,
                on the main thread.

                :param e: Exception raised while opening the database.
                :type e: Exception
                """

                self.logger.traceback(e)

                from . import critical_error_dialog

                err_dlg = critical_error_dialog.CriticalErrorDialog(
                    None, e)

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
            """
            Show the main frame once startup has completed.
            """

            _hd._mainframe.show()  # NOQA

        self.call_after(_do)

        @_check_types.do
        def _do() -> None:
            """
            Run the calls that were added with :func:`CallAfterStart`.
            """

            for func, args in _after_start_cbs:
                func(*args)

        self.call_after(_do)

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------

    @_check_types.do
    def MainLoop(self) -> None:
        """
        Initialise the application and run the Qt event loop.

        If initialisation fails it returns after stopping the task threads.
        Otherwise :meth:`OnExit` runs when the loop ends and the process
        exits with the loop's result through :func:`sys.exit`.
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
        """
        Do the work that has to happen after the windows are gone.

        Every queued database write is finished and the task threads are
        stopped, an unused hang file is removed, the settings are saved
        and closed and the log is closed.
        """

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
                self.logger.traceback(
                    err, 'the settings could not be saved at exit')

        if self.logger:
            self.logger.info('Exiting Application...')
            self.logger.log_handler.close()
            self.logger = None
