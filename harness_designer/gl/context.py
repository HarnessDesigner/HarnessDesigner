# © 2025-2026 Kevin G. Schlosser

"""
Tracking of which OpenGL context is current on a thread.

:class:`GLContext` wraps one canvas's context in a ``with`` statement, and the
:data:`CONTEXTS` :class:`ContextManager` behind it puts the previously current
context back on exit.
"""

from typing import Union as _Union

import types
import threading
import weakref
import shiboken6
from PySide6 import QtGui, QtOpenGLWidgets

from .. import check_types as _check_types
from .. import logger as _logger


class _ThreadStack(threading.local):
    """
    The per-thread state of the context manager.

    Each thread gets its own empty stack (``__init__`` runs once per thread).

    * frames: The :class:`_Frame` of every enter not yet exited, oldest first.
    * own_context: ``True`` on a thread that draws in a GL context of its own (a
      render thread).
    * no_context: ``True`` on a thread that has no GL context and wants none (the
      peg board rope pull thread).
    """

    def __init__(self):
        """
        Start the calling thread with an empty stack.
        """

        super().__init__()
        self.frames: list = []
        # True on a thread that draws in a GL context of its own (a render thread)
        self.own_context = False
        # True on a thread that has no GL context and wants none (the peg board rope pull thread)
        self.no_context = False


class _Frame:
    """
    One ``with canvas.context:`` as the manager saw it on entry.

    * context: The :class:`GLContext` entered.
    * switched: ``True`` when the thread's current GL context had to be changed.
    * previous_qt: The Qt context that was current before, or ``None``.
    * previous: The :class:`GLContext` owning ``previous_qt``, or ``None``.
    """

    def __init__(self, context: "GLContext", switched: bool, previous_qt: QtGui.QOpenGLContext | None,
                 previous: _Union["GLContext", None]):
        """
        Record one enter.

        :param context: The context entered.
        :type context: :class:`GLContext`

        :param switched: Whether the current GL context was changed.
        :type switched: bool

        :param previous_qt: The Qt context that was current before.
        :type previous_qt: :class:`PySide6.QtGui.QOpenGLContext` | None

        :param previous: The canvas context that owns ``previous_qt``.
        :type previous: :class:`GLContext` | None
        """

        self.context = context
        self.switched = switched
        self.previous_qt = previous_qt
        self.previous = previous


class ContextManager:
    """
    The one place that knows which GL context is current on a thread, and puts the
    previous one back.

    OpenGL has one current context per thread, and ``makeCurrent()`` /
    ``doneCurrent()`` just replace it. A ``with canvas.context:`` that is entered
    while another context is current (the arena maintenance pass runs under the 3D
    editor's context, and can be entered from inside the peg board's ``paintGL``)
    used to end with ``doneCurrent()``, leaving NO context current for the rest of
    the caller, so every later GL call failed with ``GL_INVALID_OPERATION`` and Qt
    finished the paint without a context (access violation).

    Every :class:`GLContext` enter and exit goes through here. An enter that has to
    switch contexts remembers the one that was current (a :class:`GLContext` of a
    canvas, found through ``QOpenGLContext``, or any other context, such as an
    offscreen one); the matching exit makes it current again. If nothing was current
    before, the exit is a plain ``doneCurrent()``. An enter that finds its own
    context already current (inside that canvas's ``paintGL``) changes nothing and
    restores nothing.

    The stack is per thread, as the current context is.
    """

    def __init__(self):
        """
        Create the manager with no registered contexts.
        """

        self._local = _ThreadStack()
        self._contexts: weakref.WeakSet = weakref.WeakSet()

    @_check_types.do
    def register(self, context: "GLContext") -> None:
        """
        Make a canvas's :class:`GLContext` known, so that a context that is current can
        be traced back to its canvas.

        Only a weak reference is kept.

        :param context: The context to register.
        :type context: :class:`GLContext`
        """

        self._contexts.add(context)

    @_check_types.do
    def use_own_context(self) -> None:
        """
        Say that the calling thread keeps its own GL context current for good.

        This is for a render thread (``canvas_base/render_thread.py``): every
        ``with canvas.context:`` on it then does nothing. Its context shares the
        canvases' buffers, textures and shaders, and a canvas's own context must never be
        made current off the main thread.
        """

        self._local.own_context = True

    @_check_types.do
    def use_no_context(self) -> None:
        """
        Mark the calling thread as one that has no GL context and wants none.

        ``with canvas.context:`` does nothing on it. For a thread that only changes data and leaves the drawing to the render
        threads.
        """

        self._local.no_context = True

    @property
    @_check_types.do
    def takes_canvas_contexts(self) -> bool:
        """
        Return whether ``with canvas.context:`` makes the canvas's context current on the calling thread.

        :returns: ``False`` on a thread with a context of its own, or with none.
        :rtype: bool
        """

        return not (self._local.own_context or self._local.no_context)

    @property
    def has_own_context(self) -> bool:
        """
        Whether the calling thread called :meth:`use_own_context`.

        :returns: The flag of this thread.
        :rtype: bool
        """

        return self._local.own_context

    @property
    def _stack(self) -> list[_Frame]:
        """
        The calling thread's stack of entered contexts.

        :returns: The frames, oldest first.
        :rtype: list[:class:`_Frame`]
        """

        return self._local.frames

    @property
    @_check_types.do
    def active(self) -> _Union["GLContext", None]:
        """
        The :class:`GLContext` entered most recently on this thread and not yet exited.

        This is what the code running now asked for, not a promise that Qt has not made
        another context current since.

        :returns: The context, or ``None`` when none is entered.
        :rtype: :class:`GLContext` | None
        """

        stack = self._stack

        if stack:
            return stack[-1].context

        return None

    @_check_types.do
    def _owner_of(self, qt_context: QtGui.QOpenGLContext) -> _Union["GLContext", None]:
        """
        Find the registered canvas context that wraps a Qt context.

        :param qt_context: A Qt OpenGL context.
        :type qt_context: :class:`PySide6.QtGui.QOpenGLContext`

        :returns: The matching context, or ``None``.
        :rtype: :class:`GLContext` | None
        """

        for context in list(self._contexts):
            if not shiboken6.isValid(context.canvas):
                continue

            if QtOpenGLWidgets.QOpenGLWidget.context(context.canvas) == qt_context:
                return context

        return None

    @_check_types.do
    def enter(self, context: "GLContext") -> None:
        """
        Make a canvas's context current if it is not, remembering what was current.

        :param context: The context being entered.
        :type context: :class:`GLContext`
        """

        current = QtGui.QOpenGLContext.currentContext()
        widget_context = QtOpenGLWidgets.QOpenGLWidget.context(context.canvas)

        # current is None whenever nothing is current on this thread yet (e.g. a DB-callback cascade running before this canvas
        # has ever been shown/painted, so widget_context is also still None); None == None would read as "already current" and
        # skip makeCurrent() entirely. Only a real current context that is this widget's own counts as already current.
        # Checked on EVERY enter, not just the outermost: another GL widget's Qt-triggered repaint can make its own context
        # current while this one is held.
        if current is not None and current == widget_context:
            self._stack.append(_Frame(context, False, None, None))
            return

        previous = None
        if current is not None:
            previous = self._owner_of(current)

        context.canvas.makeCurrent()
        self._stack.append(_Frame(context, True, current, previous))

    @_check_types.do
    def exit(self, context: "GLContext") -> None:
        """
        End the matching :meth:`enter`.

        The context that was current before it is made current again, or none if there
        was none. An exit that does not match is logged.

        :param context: The context being exited.
        :type context: :class:`GLContext`
        """

        stack = self._stack

        if not stack:
            _logger.error('GLContext exit with no matching enter')
            return

        frame = stack.pop()

        if frame.context is not context:
            _logger.error('GLContext exit does not match the enter on top of the stack')

        if not frame.switched:
            return

        self._restore(frame)

    @_check_types.do
    def _restore(self, frame: _Frame) -> None:
        """
        Undo the context switch recorded in a frame.

        ``doneCurrent()`` is called when there was nothing to go back to, or what was
        there no longer exists.

        :param frame: The frame of the enter being ended.
        :type frame: :class:`_Frame`
        """

        previous_qt = frame.previous_qt

        if previous_qt is not None and shiboken6.isValid(previous_qt):
            previous = frame.previous

            if previous is not None and shiboken6.isValid(previous.canvas):
                # a canvas's own makeCurrent() also binds the widget's framebuffer, which a bare context switch would not
                previous.canvas.makeCurrent()
                return

            if previous is None:
                # a context that is not a canvas's (an offscreen one): back to it on its own surface
                previous_qt.makeCurrent(previous_qt.surface())
                return

        frame.context.canvas.doneCurrent()


CONTEXTS = ContextManager()


class GLContext:
    """
    Thread-safe OpenGL context manager for one canvas.

    ``QOpenGLWidget`` manages its own context internally; ``makeCurrent()`` is called
    on entry and, on exit, the thread is handed back to whatever context was current
    before (:data:`CONTEXTS`), or ``doneCurrent()`` if there was none.

    Re-entrant: the same thread may enter several times (for example a helper called
    from inside ``paintGL``) without deadlocking. Entering while this canvas's own
    context is already current (inside ``initializeGL`` / ``paintGL``) switches
    nothing, so nothing is released or restored on exit.

    Use ``with ctx:`` only; there is no public ``acquire()`` / ``release()``. An
    unhandled exception between a manual acquire and its release call silently leaks
    the reference count upward forever (Qt's own slot and callback dispatch swallows
    an uncaught Python exception instead of propagating it, so the code never reaches
    the release line): every later acquire on that instance then trusts a count above
    zero that it should not, eventually surfacing as a "context has not been
    acquired" crash at some unrelated, hard-to-reproduce later moment. ``with``
    closes this at the source: ``__exit__`` always runs, exception or not, so the
    count can never desync from reality. Confirmed 2026-07-29 as the actual root
    cause of exactly that crash.

    * canvas: The wrapped ``QOpenGLWidget``.
    * ref: Number of enters not yet exited.
    """

    @_check_types.do
    def __init__(self, canvas: "QtOpenGLWidgets.QOpenGLWidget"):
        """
        Wrap a canvas and register it with :data:`CONTEXTS`.

        :param canvas: Canvas whose context is managed.
        :type canvas: :class:`PySide6.QtOpenGLWidgets.QOpenGLWidget`
        """

        self.canvas = canvas
        self._lock = threading.RLock()
        self.ref = 0

        CONTEXTS.register(self)

    @property
    @_check_types.do
    def is_locked(self) -> bool:
        """
        Whether this context is entered (``with``) on any thread.

        :returns: ``True`` while it is entered.
        :rtype: bool
        """

        return self.ref != 0

    @_check_types.do
    def _acquire(self) -> None:
        """
        Take the lock and make the context current; called only by :meth:`__enter__`.

        Not public, see the class docstring for why. Does nothing on a thread that has a
        context of its own.
        """

        if not CONTEXTS.takes_canvas_contexts:
            return

        self._lock.acquire()
        CONTEXTS.enter(self)
        self.ref += 1

    @_check_types.do
    def _release(self) -> None:
        """
        Give the context and the lock back; called only by :meth:`__exit__`.

        Not public, see the class docstring for why. Does nothing on a thread that has a
        context of its own.
        """

        if not CONTEXTS.takes_canvas_contexts:
            return

        self.ref -= 1
        CONTEXTS.exit(self)
        self._lock.release()

    @_check_types.do
    def __enter__(self) -> "GLContext":
        """
        Enter the managed context, as in ``with ctx: ...``.

        :returns: This object.
        :rtype: :class:`GLContext`
        """

        self._acquire()
        return self

    @_check_types.do
    def __exit__(self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: types.TracebackType | None) -> None:
        """
        Exit the managed context.

        Always runs, exception or not, which is the entire point; see the class
        docstring.

        :param exc_type: Type of an exception raised in the block, if any.
        :type exc_type: type[BaseException] | None

        :param exc_val: The exception, if any.
        :type exc_val: BaseException | None

        :param exc_tb: Its traceback, if any.
        :type exc_tb: :class:`types.TracebackType` | None
        """

        self._release()
