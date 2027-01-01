# (c) 2025-2026 Kevin G. Schlosser

"""Keeps the render threads from drawing a change that is only half made, and draws one change once.

A drag step changes several things one after the other (the two ends of a wire, a camera's position and what it looks at).
Every canvas has its own :class:`SceneGate`.

* ``with canvas.scene_gate.change():`` around a change that only that canvas draws (its camera): no frame of that canvas is
  being drawn while it runs. It waits for the frames in progress to finish, and the frames that waited for it are drawn
  before the next change is let in. The other canvases go on drawing.
* ``with SCENE.change():`` around a change to what every canvas draws (a drag step, the project's cached rows): the same for
  all canvases, taken in a fixed order.
* ``with one_redraw():`` around the part of it that runs on the main thread: every redraw asked for inside is carried out
  once, when it ends.
* a render thread draws inside ``with canvas.scene_gate.frame(abandon):``.

Waiting is on a condition variable: a waiting thread sleeps.
"""

import contextlib
import functools
import itertools
import threading
import weakref
from collections.abc import Iterator
from typing import TYPE_CHECKING

from .. import check_types as _check_types

if TYPE_CHECKING:
    from .canvas_base import canvas_base as _canvas_base


# the gates of the canvases, and the order they are taken in by SCENE.change()
_ORDER = itertools.count()
_GATES: "weakref.WeakSet[SceneGate]" = weakref.WeakSet()
_GATES_LOCK = threading.Lock()


def _gates() -> list:
    """
    Get the gates of the canvases that exist, in the order they were made.

    :returns: The gates.
    :rtype: list
    """

    with _GATES_LOCK:
        gates = list(_GATES)

    gates.sort(key=_order_of)
    return gates


def _order_of(gate: "SceneGate") -> int:
    """
    Get the place of a gate in the order they are taken in.

    :param gate: The gate.
    :type gate: SceneGate

    :returns: The number the gate was given when it was made.
    :rtype: int
    """

    return gate.order


class SceneGate:
    """
    Any number of frames, or any number of changes, never both.

    One belongs to each canvas (``canvas.scene_gate``) and registers itself, so that :data:`SCENE` can take all of them.

    The render threads draw inside :meth:`frame` and code that alters the scene in
    several steps does so inside :meth:`change`. Waiting is on one condition
    variable. After the last change ends, the frames that were waiting for it are
    drawn before another change is let in.

    The module's :data:`SCENE` is the one instance, shared by every canvas.
    """

    @_check_types.do
    def __init__(self):
        """
        Start with no frame being drawn and no change in progress.
        """

        # the place of this gate in the order SCENE.change() takes them in
        self.order = next(_ORDER)

        with _GATES_LOCK:
            _GATES.add(self)

        self._condition = threading.Condition()
        self._frames = 0
        self._changes = 0
        # frames waiting for the changes to end, and how many of them go before another change may start
        self._waiting = 0
        self._admitted = 0

    @contextlib.contextmanager
    def change(self) -> Iterator[None]:
        """
        Hold frames back while the scene is changed.

        Entry waits for the frames admitted by the previous change to start, and then
        for the frames in progress to finish. It may be nested, and may be held by one
        thread while another changes the scene.

        :returns: A context manager; the scene may be changed inside it.
        :rtype: Iterator[None]
        """

        with self._condition:
            while self._admitted and not self._changes:
                self._condition.wait()

            self._changes += 1

            while self._frames:
                self._condition.wait()

        try:
            yield
        finally:
            with self._condition:
                self._changes -= 1

                if not self._changes:
                    self._admitted = self._waiting

                self._condition.notify_all()

    @contextlib.contextmanager
    def frame(self, abandon: threading.Event) -> Iterator[bool]:
        """
        Wrap the drawing of one frame, waiting for any change to end first.

        :param abandon: Set to give up waiting. The waiting thread only looks at it
                        again when it is notified, see :meth:`wake`.
        :type abandon: threading.Event

        :returns: A context manager giving ``True`` if the frame is to be drawn, or
                  ``False`` if *abandon* was set.
        :rtype: Iterator[bool]
        """

        with self._condition:
            self._waiting += 1

            while self._changes and not self._admitted and not abandon.is_set():
                self._condition.wait()

            self._waiting -= 1

            if self._admitted:
                self._admitted -= 1

            admitted = not abandon.is_set()

            if admitted:
                self._frames += 1

            self._condition.notify_all()

        try:
            yield admitted
        finally:
            if admitted:
                with self._condition:
                    self._frames -= 1
                    self._condition.notify_all()

    @_check_types.do
    def wake(self) -> None:
        """
        Make the waiting frames look at their ``abandon`` events again.
        """

        with self._condition:
            self._condition.notify_all()


class AllScenes:
    """
    The gates of all canvases taken together, for a change that every canvas draws.

    A drag step, or a change to the cached rows of the project, is seen by every canvas, so no canvas may draw a frame while it
    is made. The gates are taken one after the other in the order they were made, so two threads that each want all of them
    cannot wait for each other.
    """

    @contextlib.contextmanager
    def change(self) -> Iterator[None]:
        """
        Hold the frames of every canvas back while the scene is changed.

        May be nested, and may be held by one thread while another changes the scene.

        :returns: A context manager; the scene may be changed inside it.
        :rtype: Iterator[None]
        """

        with contextlib.ExitStack() as stack:
            for gate in _gates():
                stack.enter_context(gate.change())

            yield

    def wake(self) -> None:
        """
        Make the waiting frames of every canvas look at their ``abandon`` events again.
        """

        for gate in _gates():
            gate.wake()


# the changes that every canvas draws
SCENE = AllScenes()

def changes_scene(function):
    """
    Decorate a function so that it runs inside ``SCENE.change()``, with the frames of every canvas held back.

    For what alters what every canvas reads (the project's cached rows): no frame is being drawn while the function runs, and
    a frame that is drawn after it sees all of it. It may be nested, and it must not be called from a render thread (a frame
    in progress would be waiting for itself).

    :param function: The function to wrap.
    :type function: Callable

    :returns: The wrapped function.
    :rtype: Callable
    """

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        with SCENE.change():
            return function(*args, **kwargs)

    return wrapper


def changes_canvas(method):
    """
    Decorate a method of an object that has a ``canvas`` so that it runs inside that canvas's gate.

    For a camera's moves: only the frames of the camera's own canvas are held back. Same rules as :func:`changes_scene`.

    :param method: The method to wrap.
    :type method: Callable

    :returns: The wrapped method.
    :rtype: Callable
    """

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self.canvas.scene_gate.change():
            return method(self, *args, **kwargs)

    return wrapper


class _Held(threading.local):
    """
    The redraws held back on the calling thread.

    * canvases: the canvases asked to redraw inside :func:`one_redraw`; ``None`` outside it.
    """

    canvases: set | None = None


_HELD = _Held()


@contextlib.contextmanager
def one_redraw() -> Iterator[set]:
    """
    Carry out the redraws asked for inside once per canvas, at the end.

    Main thread only. Canvases that ask to redraw while this is active are
    collected through :func:`hold` and ``update()`` is called on each of them when
    the outermost block ends. A nested block shares the outer one's set.

    :returns: A context manager giving the set of canvases held back; a canvas
              that draws itself another way is taken out of it.
    :rtype: Iterator[set]
    """

    if _HELD.canvases is not None:
        yield _HELD.canvases
        return

    _HELD.canvases = set()

    try:
        yield _HELD.canvases
    finally:
        canvases, _HELD.canvases = _HELD.canvases, None

        for canvas in canvases:
            canvas.update()


@_check_types.do
def hold(canvas: "_canvas_base.CanvasBase") -> bool:
    """
    Defer a canvas's redraw to the surrounding :func:`one_redraw`, if any.

    Main thread only.

    :param canvas: Canvas that was asked to redraw.
    :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`

    :returns: ``True`` if *canvas* is not to redraw now because
              :func:`one_redraw` will do it.
    :rtype: bool
    """

    if _HELD.canvases is None:
        return False

    _HELD.canvases.add(canvas)
    return True
