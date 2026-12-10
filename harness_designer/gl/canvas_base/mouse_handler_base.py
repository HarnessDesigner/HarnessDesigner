# © 2025-2026 Kevin G. Schlosser

"""Editor-agnostic mouse dispatch.

Every add/drag/rotation handler lives directly on a view object instance
(``obj.obj3d`` / ``obj.objschematic`` / ``obj.objpegboard`` -- see
``objectsvar.base_var.BaseVar.handle_interaction``), not as a separate
listener object reacting to Qt signals. This module tracks, per canvas,
which view object (if any) is currently armed -- ``CanvasBase.
active_handler_obj`` -- and routes every relevant mouse event there first
via :meth:`MouseHandlerBase._dispatch_to_active_handler`, called at the top
of each button/motion handler below before any of that handler's own
default click/drag/selection behavior runs. A `True` return means the
event was consumed and this module's own default logic for that event is
skipped entirely; `False` (nothing armed, and the freshly picked object
declined to arm one) falls through unchanged to the existing behavior.
"""

from typing import Union as _Union
from collections.abc import Iterable, Callable
from typing import TYPE_CHECKING

import math
import threading
import time
from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from .. import object_picker as _object_picker
from ... import app as _app
from ... import event_records as _event_records
from ...geometry import point as _point
from ... import config as _config
from .. import events as _events
from . import drag_pointer as _drag_pointer
from . import interaction as _interaction
from ...objects import housing as _housing
from ... import check_types as _check_types
from .. import scene_gate as _scene_gate
from ... import step_batch as _step_batch


if TYPE_CHECKING:
    from . import canvas_base as _canvas_base
    from ...ui.prop_ctrls import events as _prop_events
    from ... import objects as _objects
    from ...objects.objectsvar import base_var as _base_var


MOUSE_NONE = _config.MOUSE_NONE
MOUSE_LEFT = _config.MOUSE_LEFT
MOUSE_MIDDLE = _config.MOUSE_MIDDLE
MOUSE_RIGHT = _config.MOUSE_RIGHT
MOUSE_AUX1 = _config.MOUSE_AUX1
MOUSE_AUX2 = _config.MOUSE_AUX2
MOUSE_WHEEL = _config.MOUSE_WHEEL

MOUSE_REVERSE_X_AXIS = _config.MOUSE_REVERSE_X_AXIS
MOUSE_REVERSE_Y_AXIS = _config.MOUSE_REVERSE_Y_AXIS
MOUSE_REVERSE_WHEEL_AXIS = _config.MOUSE_REVERSE_WHEEL_AXIS
MOUSE_SWAP_AXIS = _config.MOUSE_SWAP_AXIS

_EPSILON = 1e-6

# Mouse-wheel easing (see on_mouse_wheel/_on_wheel_tick): a physical wheel
# notch is one discrete hardware event with nothing to interpolate between
# notches on its own, so applying its full step instantly always reads as
# a visible "hard step" no matter how small the per-notch step is -- the
# fix is to ease each notch's contribution in over several frames instead
# of applying it in one shot, the same way a trackpad/smooth-scroll wheel
# already feels continuous.
_WHEEL_TICK_MS = 16          # ~60Hz easing tick rate
_WHEEL_EASE_RATIO = 0.35     # fraction of the still-pending distance applied per tick
_WHEEL_STOP_THRESHOLD = 0.01  # pending distance below which the ease-out is done

# Caps how much distance can ever sit in the pending buffer at once --
# without this, a long/fast scroll burst keeps adding to the same pending
# total (see on_mouse_wheel) and the ease-out then keeps "coasting" for
# proportionally longer the more you scrolled, so the camera visibly
# keeps moving well after you've actually stopped turning the wheel.
# Capping it bounds the coast-after-stop tail to a short, fixed length
# (roughly the time to ease out this many notches) regardless of how
# long or fast the scroll burst was -- it still smooths out a notch (or
# a couple of notches landing close together), it just can never build
# into an open-ended glide.
_WHEEL_MAX_PENDING = 2.0

# Hard stop, tied directly to wheel input specifically (not whatever
# movement type the wheel happens to be bound to -- a mouse-button+drag
# rebound onto the same movement doesn't have this discrete-notch problem
# at all, so it gets none of this wheel-only machinery): reset on every
# wheel event, and if this much time passes with no new wheel event, the
# easing timer is stopped outright and any still-pending distance is
# dropped, rather than left to keep decaying on its own. _WHEEL_MAX_PENDING
# already keeps the natural decay short, but this guarantees motion never
# continues past a point genuinely tied to "the user stopped scrolling",
# not just "the buffer happened to empty out around when they stopped".
_WHEEL_IDLE_MS = 500


@_check_types.do
def _qt_pos(qt_event: _event_records.MouseEvent | _event_records.WheelEvent) -> _point.Point:
    """Execute the qt pos operation.

    UNKNOWN details are inferred from the callable name and signature.

    :param qt_event: Value for ``qt_event``.
    :type qt_event: UNKNOWN
    :returns: Return value. UNKNOWN details.
    :rtype: :class:`_point.Point`
    """
    return _point.Point(qt_event.x, qt_event.y)


@_check_types.do
def _qt_buttons_flag(qt_event: _event_records.MouseEvent | _event_records.WheelEvent) -> int:
    """Convert Qt mouse buttons bitmask to our internal BTN_* flags."""
    btns = qt_event.buttons
    flags = 0
    if btns & QtCore.Qt.MouseButton.LeftButton:
        flags |= _events.BTN_LEFT
    if btns & QtCore.Qt.MouseButton.MiddleButton:
        flags |= _events.BTN_MIDDLE
    if btns & QtCore.Qt.MouseButton.RightButton:
        flags |= _events.BTN_RIGHT
    if btns & QtCore.Qt.MouseButton.XButton1:
        flags |= _events.BTN_AUX1
    if btns & QtCore.Qt.MouseButton.XButton2:
        flags |= _events.BTN_AUX2
    return flags


class _MoveCell:
    """The newest mouse move waiting for the controlling worker.

    A move that arrives before the worker has taken the one queued just before it replaces it: a move carries only a position,
    and it is the newest that is wanted.
    """

    @_check_types.do
    def __init__(self, record: _event_records.MouseEvent):
        self.record = record
        self.taken = False


class MouseHandlerBase:
    """Represent a mouse handler in :mod:`harness_designer.gl.canvas3d.mouse_handler`.

    UNKNOWN details are inferred from the class name and surrounding code.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_base.CanvasBase"):
        """Initialise the :class:`MouseHandler` instance.

        UNKNOWN details are inferred from the callable name and signature.

        :param canvas: Canvas instance.
        :type canvas: :class:`_canvas_base.CanvasBase`
        """
        self.canvas = canvas
        self.config = self.canvas.config.input

        self._is_motion = False
        self._mouse_pos = None

        # Events reach the handlers through the controlling worker, in order (queue_event). A run of mouse moves is kept as
        # only its newest one: _last_move_cell is the move still waiting for the worker, if the last thing queued was a move.
        self._queue_lock = threading.Lock()
        self._last_move_cell: _MoveCell | None = None

        self._gl_mouse_event: _events.GLEvent | _events.GLObjectEvent | None = None

        # Last position handed to an active/newly-armed handler via
        # _dispatch_to_active_handler -- independent of _mouse_pos (which
        # is cleared on button-up and serves the older click/drag-distance
        # bookkeeping below), so a handler always gets a real previous
        # position even across a plain hover with no button held.
        self._last_dispatch_pos: _point.Point | None = None

        # Wheel easing state -- see on_mouse_wheel/_on_wheel_tick.
        self._wheel_pending = 0.0
        self._wheel_timer = QtCore.QTimer()
        self._wheel_timer.setInterval(_WHEEL_TICK_MS)
        self._wheel_timer.timeout.connect(self._on_wheel_tick)  # NOQA

        # Idle-stop watchdog -- restarted on every wheel event, fires
        # (once, see _WHEEL_IDLE_MS's own comment) only once that much
        # time has passed with no further wheel input.
        self._wheel_idle_timer = QtCore.QTimer()
        self._wheel_idle_timer.setInterval(_WHEEL_IDLE_MS)
        self._wheel_idle_timer.setSingleShot(True)
        self._wheel_idle_timer.timeout.connect(self._on_wheel_idle)  # NOQA

    # ------------------------------------------------------------------
    # Qt event filter entry: copy, then handle on the controlling worker
    # ------------------------------------------------------------------

    @_check_types.do
    def queue_event(self, event: QtGui.QMouseEvent | QtGui.QWheelEvent) -> None:
        """Copy a Qt mouse or wheel event and hand the copy to the controlling worker, which handles it off the main thread.

        Called on the main thread by the canvas's event filter: the Qt event is gone when that returns, so only the copy
        (``event_records``) travels. Events are handled in the order they arrived; a run of moves is collapsed to its newest.
        A canvas in a dialog is not queued: its events are handled here, on the main thread.
        """
        t = event.type()

        if t == QtCore.QEvent.Type.Wheel:
            record = _event_records.wheel_event_from_qt(event)
        else:
            record = _event_records.mouse_event_from_qt(event)

        if isinstance(self.canvas.mainframe, QtWidgets.QDialog):
            # a canvas in a dialog (housing editor, part orientation, transition editor) stays on the main thread
            self._apply(record)
            return

        if t == QtCore.QEvent.Type.MouseMove:
            self._queue_move(record)
            return

        with self._queue_lock:
            # whatever is queued from here on comes after this event, so a later move must not join an earlier one
            self._last_move_cell = None

        _app.CallOnWorker(self._handle_queued, record)

    @_check_types.do
    def _queue_move(self, record: _event_records.MouseEvent) -> None:
        with self._queue_lock:
            cell = self._last_move_cell

            if cell is not None and not cell.taken:
                cell.record = record
                return

            cell = _MoveCell(record)
            self._last_move_cell = cell

        _app.CallOnWorker(self._handle_queued_move, cell)

    @_check_types.do
    def _handle_queued(self, record: _event_records.MouseEvent | _event_records.WheelEvent) -> None:
        """Controlling worker: handle one event."""
        self._apply(record)

    @_check_types.do
    def _handle_queued_move(self, cell: _MoveCell) -> None:
        """Controlling worker: take the newest move that is waiting and handle it."""
        with self._queue_lock:
            cell.taken = True
            record = cell.record

        self._apply(record)

    @_check_types.do
    def _apply(self, record: _event_records.MouseEvent | _event_records.WheelEvent) -> None:
        """Controlling worker: handle one event, timed for the frame rate HUD (events per second, ms each).

        The handlers run here, off the main thread. What only the main thread may touch (widgets, the mouse grab, timers,
        the camera, the scene objects, the signals the editors listen to) goes through ``app.CallAfter``, which runs it on the
        main thread and, called from here, waits for it and returns its result.
        """
        start = time.perf_counter()
        self.handle_event(record)
        self.canvas._stats_mouse_total += time.perf_counter() - start  # NOQA
        self.canvas._stats_mouse_events += 1  # NOQA

    # ------------------------------------------------------------------
    # Event dispatcher (controlling worker)
    # ------------------------------------------------------------------

    @_check_types.do
    def handle_event(self, event: _event_records.MouseEvent | _event_records.WheelEvent) -> bool:
        """
        Handle the event.

        :param event: Event object.
        """
        t = event.type

        if t == QtCore.QEvent.Type.MouseButtonPress:
            btn = event.button
            if btn == QtCore.Qt.MouseButton.LeftButton:
                self.on_left_down(event)
            elif btn == QtCore.Qt.MouseButton.MiddleButton:
                self.on_middle_down(event)
            elif btn == QtCore.Qt.MouseButton.RightButton:
                self.on_right_down(event)
            elif btn == QtCore.Qt.MouseButton.XButton1:
                self.on_aux1_down(event)
            elif btn == QtCore.Qt.MouseButton.XButton2:
                self.on_aux2_down(event)

            return False

        if t == QtCore.QEvent.Type.MouseButtonRelease:
            btn = event.button
            if btn == QtCore.Qt.MouseButton.LeftButton:
                self.on_left_up(event)
            elif btn == QtCore.Qt.MouseButton.MiddleButton:
                self.on_middle_up(event)
            elif btn == QtCore.Qt.MouseButton.RightButton:
                self.on_right_up(event)
            elif btn == QtCore.Qt.MouseButton.XButton1:
                self.on_aux1_up(event)
            elif btn == QtCore.Qt.MouseButton.XButton2:
                self.on_aux2_up(event)
            return False

        if t == QtCore.QEvent.Type.MouseButtonDblClick:
            btn = event.button
            if btn == QtCore.Qt.MouseButton.LeftButton:
                self.on_left_dclick(event)
            elif btn == QtCore.Qt.MouseButton.MiddleButton:
                self.on_middle_dclick(event)
            elif btn == QtCore.Qt.MouseButton.RightButton:
                self.on_right_dclick(event)
            elif btn == QtCore.Qt.MouseButton.XButton1:
                self.on_aux1_dclick(event)
            elif btn == QtCore.Qt.MouseButton.XButton2:
                self.on_aux2_dclick(event)
            return False

        if t == QtCore.QEvent.Type.MouseMove:
            self.on_mouse_motion(event)
            return False

        if t == QtCore.QEvent.Type.Wheel:
            self.on_mouse_wheel(event)
            return False

        # Mouse capture lost: Qt sends QEvent.Type.MouseButtonRelease with no
        # button held when the grab is broken externally.  For explicit
        # capture-lost notification we use QWidget.mouseGrabber() == None
        # after a grab was active.  The canvas calls this directly when
        # needed — see Canvas.changeEvent override (not required here).
        return False

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @_check_types.do
    def _blocks_deselection(self, obj: _Union["_objects.ObjectBase", None]) -> bool:
        """
        Whether *obj* currently has its rotation gizmo up -- if so, a
        click that lands back on the object itself (which would
        normally toggle selection off) or on open space shouldn't also
        drop the selection out from under it. Closing the gizmo itself
        is still entirely ``_handle_rotation_interaction``'s own call
        (see its own docstring) -- this only stops a click the gizmo
        *consumed the press of* (a torus pick, an outer-tick snap) from
        additionally deselecting on its release. A click-off that
        missed the gizmo has already closed it by the time this runs
        (``_handle_rotation_interaction``'s LEFT_UP), so it deselects
        like any other click on open space.
        """

        from ...rotation_handlers import rotation_rings as _rotation_rings

        view_obj = self._get_view_object(obj)
        if view_obj is None:
            return False

        return isinstance(view_obj._active_handler, _rotation_rings.RotationRings)

    @property
    @_check_types.do
    def _is_loading(self) -> bool:
        """A project is loading: the views can be looked around, but nothing in them can be picked or edited."""
        # (a canvas in a dialog, such as the housing editor, has a dialog for its ``mainframe``, which loads no project)
        return getattr(self.canvas.mainframe, 'project_loading', False)

    @_check_types.do
    def _pick_object(self, mouse_pos: "_point.Point", current_selection: _Union["_objects.ObjectBase", None] = None) -> _Union["_objects.ObjectBase", None]:
        """
        Pick a scene object. Gizmo overlays (the focal-target indicator,
        the rotation rings) never come back -- they set a negative
        ``_pick_priority``, which ``gl.object_picker.find_object`` honors.
        """
        if self._is_loading:
            return None

        return _object_picker.find_object(
            mouse_pos, self.canvas.camera, self.canvas,
            current_selection=current_selection)

    @_check_types.do
    def _dispatch_to_active_handler(self, mouse_pos: _point.Point,
                                    interaction_type: _interaction.MouseInteraction,
                                    had_motion: bool, clicked_object: _Union["_objects.ObjectBase", None] = None) -> bool:

        """
        Route one mouse event to whatever's armed on this canvas, or to
        a freshly picked object so it gets a chance to arm.

        Called first, before any of this handler's own default click/drag/
        selection logic -- see ``objectsvar.base_var.BaseVar.
        handle_interaction`` for the object side of this contract. Returns
        True when the event was consumed, in which case the caller must
        return immediately without running its own default behavior for
        this event (including its own ``_send_event`` call).

        *clicked_object* (from :meth:`_pick_object`) is the facade
        (``ObjectBase``) -- ``handle_interaction``/``is_handler_active``
        live on the view-level object (``obj.obj3d`` etc., what
        :attr:`CanvasBase.active_handler_obj` actually stores), so a freshly
        picked facade is resolved to its view object here via
        :meth:`_get_view_object` before use; *clicked_object* itself is
        still forwarded to the handler as-is (the facade), matching what
        every other picking call site in this module already hands out.
        """

        # Nothing is dragged, rotated or armed while a project is still loading
        if self._is_loading:
            return False

        target = self.canvas.active_handler_obj
        if target is None and clicked_object is not None:
            target = self._get_view_object(clicked_object)

        if target is None:
            # a drag cancelled from the keyboard leaves its pointer behind
            if self.canvas.has_drag_pointer:
                _app.CallAfter(self.canvas.set_drag_pointer, None)

            return False

        last_pos = self._last_dispatch_pos
        self._last_dispatch_pos = mouse_pos

        if interaction_type == _interaction.MouseInteraction.MOVE:
            # a drag step: it is drawn once, when all of it is done
            with _scene_gate.SCENE.change():
                step = _app.CallAfter(
                    self._apply_move_step, target, last_pos, mouse_pos, had_motion, interaction_type, clicked_object)

            # None: the call failed, which has been logged
            consumed, picture = step if step is not None else (False, None)

            if picture is not None:
                # Lock step: this step's picture is on the screen before the next mouse position is taken, so what is
                # shown is never more than the one step behind the pointer.
                self.canvas.wait_for_picture(picture)
                _app.CallAfter(self.canvas.show_picture)
        else:
            consumed = _app.CallAfter(
                target.handle_interaction, last_pos, mouse_pos, had_motion, interaction_type, clicked_object)

            # the pointer of a drag lasts until a button goes up or down
            if self.canvas.has_drag_pointer:
                _app.CallAfter(self.canvas.set_drag_pointer, None)

        # The pointer has to be reconciled with the handler's own state on
        # EVERY call, not just a consumed one: a handler can finish itself
        # and still decline the event (a click-release with no motion
        # returns False on purpose so the default select/deselect toggle
        # runs -- see Base3D/BaseSchematic/BasePegboard.handle_interaction's
        # LEFT_UP branch). Returning early there left this pointing at an
        # object with nothing armed, and every later click was routed to
        # that dead target instead of the object actually clicked, so
        # nothing else could ever arm a drag/rotation.
        if target.is_handler_active:
            if consumed and self.canvas.active_handler_obj is not target:
                self.canvas.active_handler_obj = target

        elif self.canvas.active_handler_obj is target:
            self.canvas.active_handler_obj = None

        return consumed

    @_check_types.do
    def _apply_move_step(self, target: object, last_pos: _Union[_point.Point, None], mouse_pos: _point.Point,
                         had_motion: bool, interaction_type: _interaction.MouseInteraction,
                         clicked_object: _Union["_objects.ObjectBase", None] = None) -> tuple:
        """Main thread: let the handler take one move, then ask for its picture: once, however much it changed.

        :returns: ``(consumed, picture)``; *picture* is for ``CanvasBase.wait_for_picture``, ``None`` if there is nothing
            to wait for.
        """
        picture = None

        with _scene_gate.one_redraw() as held:
            with _step_batch.one_pass():
                consumed = target.handle_interaction(last_pos, mouse_pos, had_motion, interaction_type, clicked_object)

            # drawn into the same picture as what the step moved
            self.canvas.set_drag_pointer(self._find_drag_pointer(target, mouse_pos))

            if consumed:
                picture = self.canvas.request_picture()

            if picture is not None:
                # show_picture puts it on the screen; the paint posted at the end of one_redraw would only show the old
                # picture again while this one is being drawn
                held.discard(self.canvas)

        # a canvas in a dialog draws on this thread
        if consumed and picture is None:
            self.canvas.repaint()

        return consumed, picture

    @_check_types.do
    def _find_drag_pointer(self, target: object, mouse_pos: _point.Point) -> _Union[_drag_pointer.Pointer, None]:
        """Main thread: the pointer for the drag or turn *target* is in the middle of, ``None`` if it is in neither."""
        from ...drag_handlers import base as _drag_base  # NOQA -- avoid a cycle at import time
        from ...rotation_handlers import rotation_rings as _rotation_rings

        handler = target._active_handler  # NOQA
        reading = None

        if isinstance(handler, _rotation_rings.RotationRings):
            reading = handler.drag_reading()

            if reading is None:
                return None

        elif not isinstance(handler, _drag_base.DragHandlerBase):
            return None

        return _drag_pointer.Pointer(self.canvas, target, handler, float(mouse_pos.x), float(mouse_pos.y), reading)

    @_check_types.do
    def _dispatch_wheel_to_active_handler(self, mouse_pos: _point.Point,
                                          qt_wheel_event: _event_records.WheelEvent,
                                          clicked_object: _Union["_objects.ObjectBase", None] = None) -> bool:

        """
        Route one wheel event to whatever's armed on this canvas, or
        to a freshly picked object, via :meth:`BaseVar.handle_wheel`.

        Mirrors :meth:`_dispatch_to_active_handler`'s own target
        resolution exactly (active handler first, else the freshly
        picked object's view object) -- kept as a separate method rather
        than folded into that one because wheel has no "arm on press,
        forward until release" lifecycle of its own (every wheel notch
        is a standalone event, there's no down/up pairing), so there's
        no ``is_handler_active``/``active_handler_obj`` bookkeeping to do
        afterward the way a consumed button-driven event requires.
        """

        target = self.canvas.active_handler_obj
        if target is None and clicked_object is not None:
            target = self._get_view_object(clicked_object)

        if target is None:
            return False

        return _app.CallAfter(target.handle_wheel, mouse_pos, qt_wheel_event, clicked_object)

    @_check_types.do
    def _process_mouse(self, code: int) -> Callable[[float, float], None]:
        """
        Execute the process mouse operation.

        :param code: Value for ``code``
        """

        if (
            self.config.truck_pedestal.mouse is not None and
            self.config.truck_pedestal.mouse & code
        ):

            @_check_types.do
            def _wrapper(dx: float, dy: float) -> None:

                if self.config.truck_pedestal.mouse & MOUSE_SWAP_AXIS:
                    dy, dx = dx, dy

                if self.config.truck_pedestal.mouse & MOUSE_REVERSE_X_AXIS:
                    dx = -dx

                if self.config.truck_pedestal.mouse & MOUSE_REVERSE_Y_AXIS:
                    dy = -dy

                sens = self.config.truck_pedestal.sensitivity
                self.canvas.camera.TruckPedestal(
                    dx * sens, dy * sens, self.config.truck_pedestal.speed)

            return _wrapper

        if (
            self.config.rotate.mouse is not None and
            self.config.rotate.mouse & code
        ):

            @_check_types.do
            def _wrapper(dx: float, dy: float) -> None:

                if self.config.rotate.mouse & MOUSE_SWAP_AXIS:
                    dy, dx = dx, dy

                if self.config.rotate.mouse & MOUSE_REVERSE_X_AXIS:
                    dx = -dx

                if self.config.rotate.mouse & MOUSE_REVERSE_Y_AXIS:
                    dy = -dy

                sens = self.config.rotate.sensitivity
                self.canvas.camera.Rotate(dx * sens, dy * sens)

            return _wrapper

        if (
            self.config.pan_tilt.mouse is not None and
            self.config.pan_tilt.mouse & code
        ):

            @_check_types.do
            def _wrapper(dx: float, dy: float) -> None:

                if self.config.pan_tilt.mouse & MOUSE_SWAP_AXIS:
                    dy, dx = dx, dy

                if self.config.pan_tilt.mouse & MOUSE_REVERSE_X_AXIS:
                    dx = -dx

                if self.config.pan_tilt.mouse & MOUSE_REVERSE_Y_AXIS:
                    dy = -dy

                sens = self.config.pan_tilt.sensitivity
                self.canvas.camera.PanTilt(dx * sens, dy * sens)

            return _wrapper

        if (
            self.config.dolly.mouse is not None and
            self.config.dolly.mouse & code
        ):

            if (
                self.config.walk.mouse is not None and
                self.config.walk.mouse & code
            ):
                @_check_types.do
                def _wrapper(dx: float, dy: float) -> None:

                    if dy == 0.0:
                        # dy == 0.0 here means this call came from the
                        # wheel (see on_mouse_wheel/_on_wheel_tick, which
                        # only ever pass (step, 0.0)) -- dolly and walk
                        # are BOTH bound to MOUSE_WHEEL in editor_3d's
                        # config, dolly claims the code first (checked
                        # above walk in this if/elif chain), so this is
                        # where that overlap has to be handled explicitly:
                        # dolly the camera AND turn it, together, on the
                        # same wheel tick.
                        #
                        # Edge-relative turn: driven by where the cursor
                        # CURRENTLY sits relative to the viewport's own
                        # center, not by dx (the wheel's own eased delta,
                        # which only drives the dolly amount below) --
                        # scaled by walk.sensitivity, same as every other
                        # movement type in this file. No smoothing/timer
                        # of its own needed here either: since this
                        # branch is reached once per already-eased wheel
                        # tick (see _on_wheel_tick), the turn naturally
                        # arcs in smoothly right along with the dolly
                        # instead of jumping to the full deflection in
                        # one step.

                        # QPoint, screen coordinates
                        global_pos = QtGui.QCursor.pos()

                        # QPoint, widget-local coordinates
                        local_pos = self.canvas.mapFromGlobal(global_pos)

                        vx, vy, vw, vh = self.canvas.camera.viewport
                        center_x = vx + (vw / 2.0)
                        center_y = vy + (vh / 2.0)

                        lx = local_pos.x()
                        ly = local_pos.y()

                        if self.config.walk.mouse & MOUSE_SWAP_AXIS:
                            lx, ly = ly, lx

                        walk_sens = self.config.walk.sensitivity * 0.005
                        yaw = (lx - center_x) * walk_sens
                        pitch = (ly - center_y) * walk_sens

                        if self.config.walk.mouse & MOUSE_REVERSE_X_AXIS:
                            yaw = -yaw

                        if self.config.walk.mouse & MOUSE_REVERSE_Y_AXIS:
                            pitch = -pitch

                        self.canvas.PanTilt(yaw, pitch)

                        if self.config.dolly.mouse & MOUSE_SWAP_AXIS:
                            dy, dx = dx, dy

                        sens = self.config.dolly.sensitivity
                        self.canvas.camera.Dolly(dx * sens)

                        return

                    if self.config.walk.mouse & MOUSE_SWAP_AXIS:
                        dy, dx = dx, dy

                    look_dx = dx
                    if self.config.walk.mouse & MOUSE_REVERSE_X_AXIS:
                        dx = -dx

                    if self.config.walk.mouse & MOUSE_REVERSE_Y_AXIS:
                        dy = -dy

                    sens = self.config.walk.sensitivity
                    self.canvas.camera.Walk(
                        dx * sens, dy * sens, self.config.walk.speed
                    )

                    self.canvas.PanTilt(look_dx * 2.0, 0.0)

                return _wrapper

            else:
                @_check_types.do
                def _wrapper(dx: float, dy: float) -> None:

                    if self.config.dolly.mouse & MOUSE_SWAP_AXIS:
                        dy, dx = dx, dy

                    sens = self.config.dolly.sensitivity
                    self.canvas.camera.Dolly(dx * sens)

            return _wrapper

        if (
            self.config.reset.mouse is not None and
            self.config.reset.mouse & code
        ):

            @_check_types.do
            def _wrapper(_: float, __: float) -> None:
                self.canvas.camera.Reset()

            return _wrapper

        if (
            self.config.walk.mouse is not None and
            self.config.walk.mouse & code
        ):
            @_check_types.do
            def _wrapper(dx: float, dy: float) -> None:
                if dy == 0.0:
                    self.canvas.PanTilt(dx * 6.0, 0.0)
                    return

                if self.config.walk.mouse & MOUSE_SWAP_AXIS:
                    dy, dx = dx, dy

                look_dx = dx
                if self.config.walk.mouse & MOUSE_REVERSE_X_AXIS:
                    dx = -dx

                if self.config.walk.mouse & MOUSE_REVERSE_Y_AXIS:
                    dy = -dy

                sens = self.config.walk.sensitivity
                self.canvas.camera.Walk(
                    dx * sens, dy * sens, self.config.walk.speed)

                self.canvas.PanTilt(look_dx * 2.0, 0.0)

            return _wrapper

        if (
            self.config.zoom.mouse is not None and
            self.config.zoom.mouse & code
        ):
            @_check_types.do
            def _wrapper(dx: float, dy: float) -> None:

                if self.config.zoom.mouse & MOUSE_SWAP_AXIS:
                    dy, dx = dx, dy

                camera = self.canvas.camera
                sens = self.config.zoom.sensitivity

                # A permanently top-down-locked 2D camera (schematic, peg
                # board -- see e.g. gl.canvas_schematic.camera.Camera.
                # zoom_at_point) keeps the point actually under the cursor
                # fixed on screen while zooming, the same way the 3D view's
                # own wheel-zoom already turns to face wherever the cursor
                # points (see _orient_to_mouse_on_focal_plane) -- neither
                # camera type just zooms toward the viewport's own center
                # regardless of where the mouse is. Read live (this runs from
                # the eased-out wheel tick, well after the original wheel
                # event's own position is gone -- same reason the walk+dolly
                # combined case above re-queries the cursor live instead of
                # capturing it once).
                if camera.is_top_down:
                    global_pos = QtGui.QCursor.pos()
                    local_pos = self.canvas.mapFromGlobal(global_pos)
                    camera.zoom_at_point(_point.Point(local_pos.x(), local_pos.y()), dx * sens)
                    return

                camera.Zoom(dx * sens)

            return _wrapper

        @_check_types.do
        def _do_nothing_func(_: float, __: float) -> None:
            pass

        return _do_nothing_func

    @property
    @_check_types.do
    def active_event(self) -> _events.GLEvent | _events.GLObjectEvent | None:
        """
        Return the active event.

        :rtype: _events.GLEvent | _events.GLObjectEvent | None
        """

        return self._gl_mouse_event

    @_check_types.do
    def _emit_event(self, event: _events.GLEvent | _events.GLObjectEvent) -> None:
        """Main thread: tell the listeners (the editors, the add handlers, the drag handlers) about the event."""
        self.canvas.event_signal(event.GetType()).emit(event)

    @_check_types.do
    def _send_event(self, new_event: _events.GLEvent | _events.GLObjectEvent,
                    qt_event: _event_records.MouseEvent) -> bool:
        """
        Execute the send event operation.

        :param new_event: Value for ``new_event``.
        :type new_event: _events.GLEvent | _events.GLObjectEvent

        :param qt_event: Value for ``qt_event``.

        :rtype: bool
        """

        position = _qt_pos(qt_event)
        world_position = self.canvas.camera.UnprojectPoint(position)

        flags = _qt_buttons_flag(qt_event)

        new_event.SetId(id(self.canvas))
        new_event.SetEventObject(self.canvas)
        new_event.SetPosition(position)
        new_event.SetWorldPosition(world_position)
        new_event.SetMouseButtons(flags)

        if flags:
            self._gl_mouse_event = new_event
        else:
            self._gl_mouse_event = None

        _app.CallAfter(self._emit_event, new_event)

        return new_event.ShouldPropagate()

    @_check_types.do
    def _send_capture_lost(self) -> None:
        """
        Execute the send capture lost operation.

        Unconditional -- every listener (including any active drag or
        rotation handler, via their own ``gl_capture_lost`` connection)
        is expected to hard-reset itself here regardless of whether
        anything calls ``StopPropagation``.
        """

        event = _events.GLCaptureLostEvent(_events.EVT_GL_CAPTURE_LOST)
        event.SetId(id(self.canvas))
        event.SetEventObject(self.canvas)
        _app.CallAfter(self.canvas.gl_capture_lost.emit, event)

        self._is_motion = False

    @_check_types.do
    def on_left_down(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the left down event.
        """

        mouse_pos = _qt_pos(evt)
        self._mouse_pos = mouse_pos
        self._is_motion = False

        clicked_object = self._pick_object(mouse_pos)
        if self._dispatch_to_active_handler(
            mouse_pos, _interaction.MouseInteraction.LEFT_DOWN,
            False, clicked_object
        ):
            _app.CallAfter(self.canvas.grabMouse)
            # A consumed click can change visible state on its own (e.g.
            # RotationRing.activate()'s newly-shown protractor, or an
            # outer-tick click snapping the object's angle) with no
            # button-drag delta of its own to fall through to the
            # refresh below -- repaint now so that shows up immediately
            # rather than waiting on some unrelated later event.
            self.canvas.repaint()
            return

        event = _events.GLEvent(_events.EVT_GL_LEFT_DOWN)
        if self._send_event(event, evt):
            return

        _app.CallAfter(self.canvas.grabMouse)

    @_check_types.do
    def on_left_up(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the left up event.
        """

        refresh = False

        mouse_pos = _qt_pos(evt)
        clicked_object = self._pick_object(mouse_pos)
        if self._dispatch_to_active_handler(
            mouse_pos, _interaction.MouseInteraction.LEFT_UP,
            self._is_motion, clicked_object
        ):
            _app.CallAfter(self.canvas.releaseMouse)
            self._mouse_pos = None
            self._is_motion = False
            # See on_left_down's own repaint -- a consumed release (e.g.
            # ending an inner-ring free-rotation drag) needs to show its
            # final state immediately too.
            self.canvas.repaint()
            return

        event = _events.GLEvent(_events.EVT_GL_LEFT_UP)

        if self._send_event(event, evt):
            mouse_pos = _qt_pos(evt)
            self._mouse_pos = mouse_pos

            cur_selected = self.canvas.get_selected()

            selected = self._pick_object(
                mouse_pos, current_selection=cur_selected)

            if not self._is_motion:
                # Read by MainFrame._set_selected: this click is what's about
                # to trigger the selection change below, so whichever editor
                # this click actually happened in shouldn't re-center on it
                # -- it's already right where the user clicked. Was
                # hardcoded to 'editor3d' from when this class was 3D-only;
                # now shared by all three canvases, it has to read the
                # actual originating canvas's own tag (see
                # CanvasBase._editor_name) instead of assuming 3D.
                self.canvas.mainframe._selection_source_editor = (
                    self.canvas._editor_name)  # NOQA

                # If the clicked object is a Housing, check whether the click
                # landed on a cavity face and select that cavity instead --
                # a cavity's own overlay/context menu are driven by its own
                # is_selected/render_selected_overlay() (see objects_3d/
                # cavity.py), same generic mechanism as every other object
                # type, so no separate "which housing has an active cavity
                # highlight" bookkeeping is needed here anymore: whichever
                # object ends up (de)selected below owns its own overlay.
                if isinstance(selected, _housing.Housing):
                    view_obj = self._get_view_object(selected)
                    if view_obj is not None:
                        cavity = view_obj.try_pick_cavity(
                            int(mouse_pos.x), int(mouse_pos.y))

                        if cavity is not None:
                            selected = cavity.parent

                if cur_selected is None and selected is not None:
                    _app.CallAfter(selected.set_selected, True)

                    event = _events.GLObjectEvent(_events.EVT_GL_OBJECT_SELECTED)
                    event.SetGLObject(selected)
                    if not self._send_event(event, evt):
                        _app.CallAfter(selected.set_selected, False)

                elif (
                    selected is None and cur_selected is not None and
                    not self._blocks_deselection(cur_selected)
                ):
                    _app.CallAfter(cur_selected.set_selected, False)

                    event = _events.GLObjectEvent(
                        _events.EVT_GL_OBJECT_UNSELECTED)

                    event.SetGLObject(selected)

                    if not self._send_event(event, evt):
                        _app.CallAfter(cur_selected.set_selected, True)

                elif (
                    selected is not None and
                    cur_selected is not None and
                    selected == cur_selected and
                    not self._blocks_deselection(cur_selected)
                ):
                    _app.CallAfter(selected.set_selected, False)
                    event = _events.GLObjectEvent(
                        _events.EVT_GL_OBJECT_UNSELECTED)

                    event.SetGLObject(selected)

                    if not self._send_event(event, evt):
                        _app.CallAfter(selected.set_selected, True)

                elif (
                    selected is not None and
                    cur_selected is not None and
                    selected != cur_selected
                ):
                    _app.CallAfter(cur_selected.set_selected, False)

                    event = _events.GLObjectEvent(
                        _events.EVT_GL_OBJECT_UNSELECTED)

                    event.SetGLObject(cur_selected)

                    if not self._send_event(event, evt):
                        _app.CallAfter(cur_selected.set_selected, True)

                    else:
                        _app.CallAfter(selected.set_selected, True)

                        event = _events.GLObjectEvent(
                            _events.EVT_GL_OBJECT_SELECTED)

                        event.SetGLObject(selected)

                        if not self._send_event(event, evt):
                            _app.CallAfter(selected.set_selected, False)

                refresh = True

        self._mouse_pos = None
        self._is_motion = False

        _app.CallAfter(self.canvas.releaseMouse)

        if refresh:
            self.canvas.repaint()

    @_check_types.do
    def on_left_dclick(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the left dclick event.
        """

        mouse_pos = _qt_pos(evt)

        clicked_object = self._pick_object(mouse_pos)
        if self._dispatch_to_active_handler(
            mouse_pos, _interaction.MouseInteraction.LEFT_DCLICK,
            self._is_motion, clicked_object
        ):
            self.canvas.repaint()
            return

        event = _events.GLEvent(_events.EVT_GL_LEFT_DCLICK)
        if self._send_event(event, evt):
            selected = self._pick_object(mouse_pos)

            with self.canvas:
                if selected:
                    event = _events.GLObjectEvent(
                        _events.EVT_GL_OBJECT_ACTIVATED)

                    event.SetGLObject(selected)
                    self._send_event(event, evt)

    @_check_types.do
    def on_middle_up(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the middle up event.
        """

        refresh = False

        mouse_pos = _qt_pos(evt)
        clicked_object = self._pick_object(mouse_pos)
        if self._dispatch_to_active_handler(
            mouse_pos, _interaction.MouseInteraction.MIDDLE_UP,
            self._is_motion, clicked_object
        ):
            _app.CallAfter(self.canvas.releaseMouse)
            return

        event = _events.GLEvent(_events.EVT_GL_MIDDLE_UP)
        if self._send_event(event, evt):
            if not self._is_motion:
                with self.canvas:
                    mouse_pos = _qt_pos(evt)
                    selected = self._pick_object(mouse_pos)

                    if selected:
                        event = _events.GLObjectEvent(
                            _events.EVT_GL_OBJECT_MIDDLE_CLICK)

                        event.SetGLObject(selected)
                        self._send_event(event, evt)

        _app.CallAfter(self.canvas.releaseMouse)

        if refresh:
            self.canvas.repaint()

    @_check_types.do
    def on_middle_down(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the middle down event.
        """

        self._is_motion = False

        mouse_pos = _qt_pos(evt)
        clicked_object = self._pick_object(mouse_pos)
        if self._dispatch_to_active_handler(
            mouse_pos, _interaction.MouseInteraction.MIDDLE_DOWN,
            False, clicked_object
        ):
            _app.CallAfter(self.canvas.grabMouse)
            self._mouse_pos = mouse_pos
            return

        event = _events.GLEvent(_events.EVT_GL_MIDDLE_DOWN)
        self._send_event(event, evt)

        _app.CallAfter(self.canvas.grabMouse)

        self._mouse_pos = _qt_pos(evt)

    @_check_types.do
    def on_middle_dclick(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the middle dclick event.
        """

        mouse_pos = _qt_pos(evt)

        event = _events.GLEvent(_events.EVT_GL_MIDDLE_DCLICK)
        if self._send_event(event, evt):

            selected = self._pick_object(mouse_pos)

            with self.canvas:
                if selected:
                    event = _events.GLObjectEvent(
                        _events.EVT_GL_OBJECT_MIDDLE_DCLICK)

                    event.SetGLObject(selected)
                    self._send_event(event, evt)

    @_check_types.do
    def on_right_up(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the right up event.
        """

        refresh = False

        mouse_pos = _qt_pos(evt)
        clicked_object = self._pick_object(mouse_pos)

        if self._dispatch_to_active_handler(
            mouse_pos, _interaction.MouseInteraction.RIGHT_UP,
            self._is_motion, clicked_object
        ):
            _app.CallAfter(self.canvas.releaseMouse)
            return

        event = _events.GLEvent(_events.EVT_GL_RIGHT_UP)
        if self._send_event(event, evt):

            with self.canvas:
                if not self._is_motion:
                    mouse_pos = _qt_pos(evt)

                    selected = self._pick_object(mouse_pos)
                    cur_selected = self.canvas.get_selected()

                    # A fresh pick at this exact position may not resolve
                    # to the same cavity that's actually selected (or to a
                    # cavity at all) -- try_pick_cavity re-derives it
                    # directly whenever the click landed on a housing, same
                    # unconditional check on_left_up already uses (a
                    # cavity's own is_selected is what actually decides
                    # whether this counts as "already selected" below, not
                    # separate per-housing bookkeeping).
                    cavity = None
                    if isinstance(selected, _housing.Housing):
                        view_obj = self._get_view_object(selected)
                        if view_obj is not None:
                            cavity = view_obj.try_pick_cavity(
                                int(mouse_pos.x), int(mouse_pos.y))

                    is_cavity_menu_target = (cavity is not None and
                                             cavity.parent is cur_selected)

                    if (
                        is_cavity_menu_target or
                        (selected and selected != cur_selected)
                    ):
                        # Cavity3D.get_context_menu() owns the cavity-aware
                        # menu now, so the event target is the cavity
                        # itself (cavity.parent, the wrapper) rather than
                        # the housing when this was a cavity hit.
                        if is_cavity_menu_target:
                            target = cavity.parent
                        else:
                            target = selected

                        event = _events.GLObjectEvent(
                            _events.EVT_GL_OBJECT_RIGHT_CLICK)

                        event.SetGLObject(target)
                        self._send_event(event, evt)
                    else:
                        refresh = True

                        # Nothing under the cursor at all (not just an
                        # already-selected object): the empty-space menu.
                        if selected is None and not self._is_loading:
                            event = _events.GLEvent(_events.EVT_GL_EMPTY_RIGHT_CLICK)
                            self._send_event(event, evt)

        _app.CallAfter(self.canvas.releaseMouse)

        if refresh:
            self.canvas.repaint()

    @_check_types.do
    def on_right_down(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the right down event.

        Entering angle mode for the selected object (if this editor's
        rotation handler decides to) is driven entirely by the picked
        object's own ``handle_interaction`` override -- see
        ``objectsvar.base_var.BaseVar.handle_interaction`` and
        ``_dispatch_to_active_handler``. This method's only remaining job
        is emitting the event and establishing the mouse grab when nothing
        claims the interaction.
        """

        self._is_motion = False

        mouse_pos = _qt_pos(evt)
        self._mouse_pos = mouse_pos

        clicked_object = self._pick_object(mouse_pos)

        if self._dispatch_to_active_handler(
            mouse_pos, _interaction.MouseInteraction.RIGHT_DOWN,
            False, clicked_object
        ):
            _app.CallAfter(self.canvas.grabMouse)
            return

        event = _events.GLEvent(_events.EVT_GL_RIGHT_DOWN)
        self._send_event(event, evt)

        _app.CallAfter(self.canvas.grabMouse)

    @_check_types.do
    def on_right_dclick(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the right dclick event.
        """

        mouse_pos = _qt_pos(evt)

        event = _events.GLEvent(_events.EVT_GL_RIGHT_DCLICK)
        if self._send_event(event, evt):

            selected = self._pick_object(mouse_pos)

            with self.canvas:
                if selected:
                    event = _events.GLObjectEvent(
                        _events.EVT_GL_OBJECT_RIGHT_DCLICK)

                    event.SetGLObject(selected)
                    self._send_event(event, evt)

    @_check_types.do
    def on_mouse_wheel(self, evt: _event_records.WheelEvent) -> None:
        """
        Handle the mouse wheel event.
        """

        mouse_pos = _qt_pos(evt)
        clicked_object = self._pick_object(mouse_pos)

        if self._dispatch_wheel_to_active_handler(
            mouse_pos, evt, clicked_object
        ):
            self.canvas.repaint()
            return

        delta = 1.0 if evt.angle_delta_y > 0 else -1.0

        # the camera and the easing timers are the main thread's
        _app.CallAfter(self._wheel_notch, mouse_pos, delta)

    @_check_types.do
    def _wheel_notch(self, mouse_pos: _point.Point, delta: float) -> None:
        """Main thread: orient the camera to the pointer and queue this notch for the easing timer."""

        if (
            self.config.walk.mouse is not None and
            self.config.walk.mouse & MOUSE_WHEEL
        ):
            self._orient_to_mouse_on_focal_plane(mouse_pos, delta)

        # Accumulate rather than apply instantly -- _on_wheel_tick eases
        # this notch's contribution in over several frames instead of
        # moving the camera the full step in one shot (see the module-
        # level comment on _WHEEL_TICK_MS/_WHEEL_EASE_RATIO for why).
        # Clamped to _WHEEL_MAX_PENDING (see its own comment) so a long
        # scroll burst can't build up an ever-growing tail that keeps
        # the camera coasting well after the wheel itself stops moving.
        if (
            (delta < 0 < self._wheel_pending) or
            (delta > 0 > self._wheel_pending)
        ):
            self._wheel_pending = delta
        else:
            self._wheel_pending += delta

        if not self._wheel_timer.isActive():
            self._wheel_timer.start()

        # (Re)start the idle watchdog on every wheel event -- calling
        # start() on an already-running QTimer resets its countdown, so
        # this only actually fires _WHEEL_IDLE_MS after the LAST wheel
        # event, not the first.
        self._wheel_idle_timer.start()

    @_check_types.do
    def _on_wheel_idle(self) -> None:
        """Stop the wheel-easing timer outright once no new wheel event
        has arrived for `_WHEEL_IDLE_MS` -- see that constant's own
        comment for why this exists alongside `_WHEEL_MAX_PENDING`.
        """
        self._wheel_pending = 0.0
        self._wheel_timer.stop()

    @_check_types.do
    def _on_wheel_tick(self) -> None:
        """Apply one eased-out slice of the accumulated wheel movement.

        Ease-out: each tick consumes a fixed fraction of whatever's still
        pending, so motion starts at roughly the speed a plain instant
        apply would have and decays smoothly to a stop instead of
        cutting off abruptly the moment the wheel itself stops moving.
        """
        if abs(self._wheel_pending) < _WHEEL_STOP_THRESHOLD:
            self._wheel_pending = 0.0
            self._wheel_timer.stop()
            return

        step = self._wheel_pending * _WHEEL_EASE_RATIO
        self._wheel_pending -= step

        self._process_mouse(MOUSE_WHEEL)(step, 0.0)
        self.canvas.repaint()

    @_check_types.do
    def _orient_to_mouse_on_focal_plane(self, mouse_pos: _point.Point,
                                        wheel_delta: float) -> None:

        @_check_types.do
        def _norm(values: Iterable[float]) -> float:
            return math.sqrt(sum(v * v for v in values))

        camera = self.canvas.camera
        target = camera.get_position_on_focal_plane(mouse_pos)
        camera_pos = camera.position
        focal_pos = camera.focal_position

        current_forward = (
            focal_pos.x - camera_pos.x,
            focal_pos.y - camera_pos.y,
            focal_pos.z - camera_pos.z
        )
        desired_forward = (
            target.x - camera_pos.x,
            target.y - camera_pos.y,
            target.z - camera_pos.z
        )

        current_norm = _norm(current_forward)
        desired_norm = _norm(desired_forward)

        if current_norm < _EPSILON or desired_norm < _EPSILON:
            return

        current_forward = tuple(v / current_norm for v in current_forward)
        desired_forward = tuple(v / desired_norm for v in desired_forward)

        current_xz = (current_forward[0], current_forward[2])
        desired_xz = (desired_forward[0], desired_forward[2])

        current_xz_norm = _norm(current_xz)
        desired_xz_norm = _norm(desired_xz)

        yaw_delta = 0.0
        if current_xz_norm > _EPSILON and desired_xz_norm > _EPSILON:
            current_xz = tuple(v / current_xz_norm for v in current_xz)
            desired_xz = tuple(v / desired_xz_norm for v in desired_xz)

            dot = max(-1.0, min(
                1.0, (current_xz[0] * desired_xz[0]) + (current_xz[1] * desired_xz[1])))

            cross = (current_xz[0] * desired_xz[1]) - (current_xz[1] * desired_xz[0])
            yaw_delta = -math.degrees(math.atan2(cross, dot))

        current_pitch = math.degrees(math.atan2(current_forward[1], current_xz_norm))
        desired_pitch = math.degrees(math.atan2(desired_forward[1], desired_xz_norm))
        pitch_delta = desired_pitch - current_pitch

        if abs(yaw_delta) < _EPSILON and abs(pitch_delta) < _EPSILON:
            return

        walk_cfg = self.config.walk
        step_distance = abs(wheel_delta) * walk_cfg.sensitivity * walk_cfg.speed
        if step_distance < _EPSILON:
            return

        angular_step_size = math.degrees(math.atan2(step_distance, current_norm))
        largest_rotation_component = max(abs(yaw_delta), abs(pitch_delta))

        if largest_rotation_component > angular_step_size > _EPSILON:
            scale = angular_step_size / largest_rotation_component
            yaw_delta *= scale
            pitch_delta *= scale

        camera.PanTilt(yaw_delta / 6, pitch_delta / 6)

    @_check_types.do
    def on_mouse_motion(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the mouse motion event.

        Per-button behavior below is always the *default*: whatever's
        armed on ``canvas.active_handler_obj`` gets first refusal via
        ``_dispatch_to_active_handler`` -- no picking is done here (unlike
        the click-type handlers) since this fires on every pixel of
        movement and an unarmed hover never arms anything new on its own.
        """

        mouse_pos = _qt_pos(evt)

        if self._dispatch_to_active_handler(
            mouse_pos, _interaction.MouseInteraction.MOVE, self._is_motion
        ):
            # A consumed MOVE means a handler is actively armed and just
            # did something with this motion (advanced a drag, updated a
            # rotation gizmo) -- exactly what _is_motion exists to track,
            # so it must be set here too, not just in the raw
            # button-delta fallback below. Without this, _is_motion stays
            # False for a handler's entire drag (every one of its MOVE
            # events returns early right here), so the eventual LEFT_UP
            # reports had_motion=False for a drag that very much had
            # motion -- see Base3D.handle_interaction's own LEFT_UP
            # branch, which returns that had_motion value straight
            # through: a False there both lets the default click-toggle
            # deselect the object that was just dragged, AND (returning
            # False from handle_interaction) stops _dispatch_to_active_
            # handler from ever reaching its own active_handler_obj=None
            # cleanup, leaving the canvas permanently stuck routing every
            # future click back to this now-dead handler instead of
            # whatever gets freshly picked.
            #
            # Only when an actual button is held, though (2026-09-29 fix):
            # an add-handler's own hover-preview (add_handlers.base.
            # AddHandlerBase -- Wire/Transition/Bundle placement) consumes
            # every plain MOVE too, with NO button down at all, to track
            # the growing point/highlight a snap target. That is not a
            # drag, and marking it as "motion" poisoned every later
            # LEFT_UP/RIGHT_UP for the rest of the session (had_motion
            # stays True from the last bit of hover before the click, even
            # though the click itself had none) -- a click could never
            # commit a waypoint and right-click could never finalize the
            # placement, confirmed live 2026-09-29 with bundle placement
            # (BUNDLE_PLACEMENT.md section 3) -- the first of these
            # sessions anyone actually finished exercising end to end.
            if evt.buttons != QtCore.Qt.MouseButton.NoButton:
                self._is_motion = True

            # _apply_move_step has repainted the canvas
            return

        # A handler can still be armed (e.g. the rotation gizmo's outer-
        # ring tick hover) even when it declines to consume this MOVE --
        # that's deliberate, so camera controls keep working while it's
        # up (see BaseVar.handle_interaction's own docstring) -- but a
        # hover highlight change like that still needs a repaint of its
        # own, since with no mouse button held the button-driven refresh
        # below never runs at all.
        refresh = self.canvas.active_handler_obj is not None

        event = _events.GLEvent(_events.EVT_GL_MOUSE_MOVE)
        if not self._send_event(event, evt):
            return

        btns = evt.buttons
        if btns != QtCore.Qt.MouseButton.NoButton:
            if self._mouse_pos is None:
                self._mouse_pos = mouse_pos

            delta = mouse_pos - self._mouse_pos
            self._mouse_pos = mouse_pos

            codes = []

            if btns & QtCore.Qt.MouseButton.LeftButton:
                self._is_motion = True
                codes.append(MOUSE_LEFT)

            if btns & QtCore.Qt.MouseButton.MiddleButton:
                self._is_motion = True
                codes.append(MOUSE_MIDDLE)

            if btns & QtCore.Qt.MouseButton.RightButton:
                self._is_motion = True
                codes.append(MOUSE_RIGHT)

            if btns & QtCore.Qt.MouseButton.XButton1:
                self._is_motion = True
                codes.append(MOUSE_AUX1)

            if btns & QtCore.Qt.MouseButton.XButton2:
                self._is_motion = True
                codes.append(MOUSE_AUX2)

            if codes:
                # One trip to the main thread for the camera moves and the repaint: this runs on every pixel of a drag, and
                # each trip is a wait for the main thread.
                with _scene_gate.SCENE.change():
                    _app.CallAfter(self._move_camera_and_repaint, tuple(codes), *list(delta)[:-1])

                return

        if refresh:
            self.canvas.repaint()

    @_check_types.do
    def _move_camera_and_repaint(self, codes: tuple[int, ...], dx: float, dy: float) -> None:
        """Main thread: apply the camera move of each held button, then repaint once.

        ``with self.canvas`` holds back the ``Refresh`` each camera move asks for, so the repaint after it is the only one.
        """
        with _scene_gate.one_redraw(), self.canvas:
            for code in codes:
                self._process_mouse(code)(dx, dy)

        self.canvas.repaint()

    @_check_types.do
    def on_aux1_up(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the aux 1 up event.
        """

        if not self._is_motion:
            with self.canvas:
                mouse_pos = _qt_pos(evt)
                selected = self._pick_object(mouse_pos)

                if selected:
                    event = _events.GLObjectEvent(
                        _events.EVT_GL_OBJECT_AUX1_CLICK)

                    event.SetGLObject(selected)
                    self._send_event(event, evt)

        _app.CallAfter(self.canvas.releaseMouse)

    @_check_types.do
    def on_aux1_down(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the aux 1 down event.
        """

        self._is_motion = False
        _app.CallAfter(self.canvas.grabMouse)
        self._mouse_pos = _qt_pos(evt)

    @_check_types.do
    def on_aux1_dclick(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the aux 1 dclick event.
        """

        mouse_pos = _qt_pos(evt)
        selected = self._pick_object(mouse_pos)

        with self.canvas:
            if selected:
                event = _events.GLObjectEvent(
                    _events.EVT_GL_OBJECT_AUX1_DCLICK)

                event.SetGLObject(selected)
                self._send_event(event, evt)

    @_check_types.do
    def on_aux2_up(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the aux 2 up event.
        """

        if not self._is_motion:
            with self.canvas:
                mouse_pos = _qt_pos(evt)
                selected = self._pick_object(mouse_pos)

                if selected:
                    event = _events.GLObjectEvent(
                        _events.EVT_GL_OBJECT_AUX2_CLICK)

                    event.SetGLObject(selected)
                    self._send_event(event, evt)

        _app.CallAfter(self.canvas.releaseMouse)

    @_check_types.do
    def on_aux2_down(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the aux 2 down event.
        """

        self._is_motion = False
        _app.CallAfter(self.canvas.grabMouse)
        self._mouse_pos = _qt_pos(evt)

    @_check_types.do
    def on_aux2_dclick(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle the aux 2 dclick event.
        """

        mouse_pos = _qt_pos(evt)
        selected = self._pick_object(mouse_pos)

        with self.canvas:
            if selected:
                event = _events.GLObjectEvent(
                    _events.EVT_GL_OBJECT_AUX2_DCLICK)

                event.SetGLObject(selected)
                self._send_event(event, evt)

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_var.BaseVar":  # NOQA
        # this function needs to be overridden to return the correct view object
        raise NotImplementedError
