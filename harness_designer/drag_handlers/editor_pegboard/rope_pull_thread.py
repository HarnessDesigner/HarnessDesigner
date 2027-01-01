# (c) 2025-2026 Kevin G. Schlosser

"""
The thread the mouse moves of a peg board drag run on.

A step of a rope pull takes long enough that, run on the main thread, it held up the mouse and the screen. Each move of a board drag
that pulls is handed to this thread, which sleeps until there is one. Only the newest move waits: one that arrives while a step runs
takes the place of the move already waiting, so a slow step never builds up a queue.

The thread has no GL context and touches no widget. It asks the canvas's render thread for a picture and does not wait for it. It
makes its own changes to the project tables' cache (see :func:`~harness_designer.main_call.make_changes_here`), so it never waits for
the main thread, which is why the main thread may wait for it (:meth:`RopePullThread.wait_idle`).
"""

import threading
from typing import TYPE_CHECKING, Union as _Union

from ... import check_types as _check_types
from ... import logger as _logger
from ... import main_call as _main_call
from ... import step_batch as _step_batch
from ...geometry import point as _point
from ...gl import context as _context
from ...gl import scene_gate as _scene_gate
from ...gl.canvas_base import interaction as _interaction

if TYPE_CHECKING:
    from ...gl.canvas_base import canvas_base as _canvas_base
    from ...objects import ObjectBase as _ObjectBase
    from ...objects.objectsvar import base_var as _base_var


class _Step:
    """
    One mouse move of a drag, waiting for the thread.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_base.CanvasBase", target: "_base_var.BaseVar", last_pos: _point.Point,
                 mouse_pos: _point.Point, had_motion: bool, clicked_object: _Union["_ObjectBase", None]):
        """
        Initialize the instance.

        :param canvas: Canvas being dragged on.
        :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`

        :param target: View object whose drag handler takes the move.
        :type target: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`

        :param last_pos: Mouse position of the last move that was run.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Mouse position now.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the drag has moved.
        :type had_motion: bool

        :param clicked_object: Object under the pointer, if the caller looked for one.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` or None
        """

        self.canvas = canvas
        self.target = target
        self.last_pos = last_pos
        self.mouse_pos = mouse_pos
        self.had_motion = had_motion
        self.clicked_object = clicked_object


class RopePullThread(threading.Thread):
    """
    Runs the steps of a peg board drag, the newest one first and only.
    """

    @_check_types.do
    def __init__(self):
        """
        Initialize the instance. The thread starts with the first move it is given.
        """

        super().__init__(name='rope pull', daemon=True)

        # set while a move is waiting
        self._wake = threading.Event()

        # set while no move is waiting or running
        self._idle = threading.Event()
        self._idle.set()

        self._lock = threading.Lock()
        self._waiting: _Step | None = None

    @_check_types.do
    def move(self, canvas: "_canvas_base.CanvasBase", target: "_base_var.BaseVar", last_pos: _point.Point,
             mouse_pos: _point.Point, had_motion: bool, clicked_object: _Union["_ObjectBase", None]) -> None:
        """
        Hand the thread a mouse move, in place of one still waiting. Returns at once.

        :param canvas: Canvas being dragged on.
        :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`

        :param target: View object whose drag handler takes the move.
        :type target: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`

        :param last_pos: Mouse position before this move.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Mouse position now.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the drag has moved.
        :type had_motion: bool

        :param clicked_object: Object under the pointer, if the caller looked for one.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` or None
        """

        with self._lock:
            if self._waiting is not None:
                # that one is never run: this one covers the mouse's way since the last move that was
                last_pos = self._waiting.last_pos

            self._waiting = _Step(canvas, target, last_pos, mouse_pos, had_motion, clicked_object)
            self._idle.clear()
            self._wake.set()

            if not self.is_alive():
                self.start()

    @_check_types.do
    def wait_idle(self) -> None:
        """
        Wait until every move handed over has been run.

        Anything that reads or ends what a drag changes calls this first.
        """

        self._idle.wait()

    @_check_types.do
    def run(self) -> None:
        """
        Sleep until there is a move, run it, and go back to sleep.
        """

        _context.CONTEXTS.use_no_context()
        _main_call.make_changes_here()

        while True:
            self._wake.wait()

            with self._lock:
                step = self._waiting
                self._waiting = None
                self._wake.clear()

            behind = False

            try:
                self._run_step(step)
                behind = step.target.drag_is_behind
            except Exception as err:  # NOQA
                _logger.traceback(err, 'peg board drag step failed')

            with self._lock:
                if behind and self._waiting is None:
                    # a long push goes a short step at a time: the rest of the way follows, unless the mouse has moved on
                    self._waiting = _Step(
                        step.canvas, step.target, step.mouse_pos, step.mouse_pos, step.had_motion, step.clicked_object)
                    self._wake.set()

                if self._waiting is None:
                    self._idle.set()

    @staticmethod
    @_check_types.do
    def _run_step(step: _Step) -> None:
        """
        Move what one mouse move moves, then ask for the picture.

        :param step: The move.
        :type step: :class:`_Step`
        """

        with _scene_gate.SCENE.change():
            with _scene_gate.one_redraw() as held:
                with _step_batch.one_pass():
                    step.target.handle_interaction(
                        step.last_pos, step.mouse_pos, step.had_motion, _interaction.MouseInteraction.MOVE, step.clicked_object)

                # the render thread draws it once this change has ended; nothing here waits for the picture
                if step.canvas.request_picture() is not None:
                    held.discard(step.canvas)


THREAD = RopePullThread()
