# (c) 2025-2026 Kevin G. Schlosser

"""Keeps the render threads from drawing a change that is only half made, and draws one change once.

A drag step changes several things one after the other (the two ends of a wire, a camera's position and what it looks at).

* ``with SCENE.change():`` around the step: no frame is being drawn while it runs. It waits for the frames in progress to
  finish, and the frames that waited for it are drawn before the next change is let in.
* ``with one_redraw():`` around the part of it that runs on the main thread: every redraw asked for inside is carried out
  once, when it ends.
* a render thread draws inside ``with SCENE.frame(abandon):``.

Waiting is on a condition variable: a waiting thread sleeps.
"""

import contextlib
import threading
from collections.abc import Iterator
from typing import TYPE_CHECKING

from .. import check_types as _check_types

if TYPE_CHECKING:
    from .canvas_base import canvas_base as _canvas_base


class SceneGate:
    """
    Any number of frames, or any number of changes, never both.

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


# the scene is shared by every canvas, so there is one
SCENE = SceneGate()

# canvases asked to redraw inside one_redraw(); None outside it. Main thread only.
_held: set | None = None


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

    global _held

    if _held is not None:
        yield _held
        return

    _held = set()

    try:
        yield _held
    finally:
        canvases, _held = _held, None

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

    if _held is None:
        return False

    _held.add(canvas)
    return True
