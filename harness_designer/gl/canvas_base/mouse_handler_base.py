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
from ... import app as _real_app
from ... import mouse_log as _mouse_log
from ... import event_records as _event_records
from ...geometry import point as _point
from ... import config as _config
from .. import events as _events
from . import drag_pointer as _drag_pointer
from . import hover_popup as _hover_popup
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


# Every CallAfter is timed while the mouse log is on (Config.debug.mouse_log.enabled); the app module itself while it is off
_app = _mouse_log.MOUSE_LOG.wrap_app(_real_app)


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

# The wheel moves the camera once per wheel event, straight away (see on_mouse_wheel/_wheel_apply). There is no easing
# timer: a timer's ticks came on the main thread's own schedule, each one a separate camera move that a render thread could
# draw half of. No timer is used for the wheel at all.


@_check_types.do
def _qt_pos(qt_event: _event_records.MouseEvent | _event_records.WheelEvent) -> _point.Point:
    """
    Get the widget position of a copied mouse or wheel event.

    :param qt_event: Copy of the Qt event.
    :type qt_event: :class:`~harness_designer.event_records.MouseEvent` |
                    :class:`~harness_designer.event_records.WheelEvent`

    :returns: Mouse position in the widget.
    :rtype: :class:`~harness_designer.geometry.point.Point`
    """

    return _point.Point(qt_event.x, qt_event.y)


@_check_types.do
def _qt_buttons_flag(qt_event: _event_records.MouseEvent | _event_records.WheelEvent) -> int:
    """
    Convert the held Qt mouse buttons to the canvas event ``BTN_*`` flags.

    :param qt_event: Copy of the Qt event.
    :type qt_event: :class:`~harness_designer.event_records.MouseEvent` |
                    :class:`~harness_designer.event_records.WheelEvent`

    :returns: Bitwise or of the ``BTN_*`` flags of the held buttons.
    :rtype: int
    """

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


# The wheel speeds up while it keeps turning one way, in every view. A notch on its own moves the camera by its own step. Each
# notch that follows within the view's ``input.wheel_reset_time`` is bigger than the one before by its
# ``input.wheel_speed_up`` percent, up to _WHEEL_MAX_SCALE times the plain step. A longer pause, or a turn the other way,
# starts again from the plain step.
_WHEEL_MAX_SCALE = 20.0

# the most of its distance one notch may take off a top down view's camera while zooming in (never less than a plain notch):
# a sped up wheel must not jump past what it is closing in on
_WHEEL_MAX_ZOOM_IN = 0.25


class _WheelCell:
    """
    The newest turn of the wheel waiting for the controlling worker.

    A turn that arrives before the worker has taken the one queued just before it replaces it, and the one replaced is
    thrown away: it moves nothing and does not speed the wheel up. So however slow a camera move is, there is never more
    than one turn waiting behind it, and the camera stops when the wheel does.
    """

    @_check_types.do
    def __init__(self, record: _event_records.WheelEvent, gap: int):
        """
        :param record: The event.
        :type record: :class:`~harness_designer.event_records.WheelEvent`

        :param gap: Time since the turn that arrived before it, in milliseconds.
        :type gap: int
        """

        self.record = record
        # the longest time between two turns that this one stands for
        self.gap = gap
        self.taken = False


class _WheelSpeed:
    """
    How much the wheel's step is multiplied by, from how it has been turning.

    Each turn that moves the camera and follows closely on the one before adds to it; a turn that was thrown away while
    waiting adds nothing. How closely is the time between the events as they arrived, so a slow camera move does not look
    like a pause.
    """

    def __init__(self):
        """
        Start at the plain step.
        """

        self._scale = 1.0
        self._direction = 0.0

    def stop(self) -> None:
        """
        Have the next turn start again at the plain step.
        """

        self._direction = 0.0

    @_check_types.do
    def scale(self, direction: float, notches: float, gap: int, speed_up: int | float, reset_time: int | float) -> float:
        """
        Take one turn of the wheel into account and get the multiplier for its step.

        :param direction: 1.0 for a turn up, -1.0 for a turn down.
        :type direction: float

        :param notches: Size of the turn; a whole notch is 1.0, a touch pad or a fine wheel sends parts of one.
        :type notches: float

        :param gap: Longest time between two turns of the wheel since the last one that counted, in milliseconds.
        :type gap: int

        :param speed_up: Percent each further quick notch adds to the step; 0 never speeds up.
        :type speed_up: int | float

        :param reset_time: A gap longer than this many milliseconds starts again from the plain step.
        :type reset_time: int | float

        :returns: 1.0 up to ``_WHEEL_MAX_SCALE``.
        :rtype: float
        """

        if direction == self._direction and 0 <= gap <= reset_time:
            self._scale = min(self._scale * (1.0 + speed_up / 100.0) ** notches, _WHEEL_MAX_SCALE)
        else:
            self._scale = 1.0

        self._direction = direction

        return self._scale


class _MoveCell:
    """
    The newest mouse move waiting for the controlling worker.

    A move that arrives before the worker has taken the one queued just before it
    replaces it: a move carries only a position, and it is the newest that is
    wanted.

    * record: the newest move.
    * taken: whether the worker has taken it, after which it is not replaced.
    """

    @_check_types.do
    def __init__(self, record: _event_records.MouseEvent):
        """
        Hold a move that has not been taken yet.

        :param record: Copy of the Qt mouse move event.
        :type record: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.record = record
        self.taken = False


class MouseHandlerBase:
    """
    Mouse input of one canvas, shared by every editor.

    Events are copied on the main thread and handled on the controlling worker.
    Each one is first offered to whatever view object is armed on the canvas, and
    otherwise runs the default behaviour: picking, selection, emitting the canvas
    signals and moving the camera according to the mouse bindings.

    Each editor's subclass must override :meth:`_get_view_object`.

    * canvas: the canvas whose input is handled.
    * config: the canvas's input configuration, holding the mouse bindings.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_base.CanvasBase"):
        """
        Set up the event queue, the drag state and the wheel easing timers.

        :param canvas: Canvas whose mouse input is handled.
        :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`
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

        # set while a view's popup is waiting to show or showing (_create_popup_timer)
        self._popup_timer: QtCore.QTimer | None = None
        self._popup: _hover_popup.HoverPopup | None = None

        # Last position handed to an active/newly-armed handler via
        # _dispatch_to_active_handler -- independent of _mouse_pos (which
        # is cleared on button-up and serves the older click/drag-distance
        # bookkeeping below), so a handler always gets a real previous
        # position even across a plain hover with no button held.
        self._last_dispatch_pos: _point.Point | None = None

        # the turn of the wheel still waiting for the worker: only the newest one is kept
        self._last_wheel_cell: _WheelCell | None = None
        # when the last turn arrived (main thread), and the time since then of the one being handled
        self._wheel_timestamp: int | None = None
        self._wheel_gap = 0

        # repeated turns of the wheel move the camera further
        self._wheel_speed = _WheelSpeed()

    # ------------------------------------------------------------------
    # Qt event filter entry: copy, then handle on the controlling worker
    # ------------------------------------------------------------------

    @_mouse_log.MOUSE_LOG.input_arrival
    @_check_types.do
    def queue_event(self, event: QtGui.QMouseEvent | QtGui.QWheelEvent) -> None:
        """
        Copy a Qt mouse or wheel event and hand it to the controlling worker.

        Called on the main thread by the canvas's event filter. The Qt event is gone
        when that returns, so only the copy (``event_records``) travels. Events are
        handled in the order they arrived, and a run of moves is collapsed to its
        newest. A canvas in a dialog is not queued: its events are handled here, on the
        main thread.

        :param event: Qt event to copy.
        :type event: :class:`~PySide6.QtGui.QMouseEvent` |
                     :class:`~PySide6.QtGui.QWheelEvent`
        """

        t = event.type()

        if t == QtCore.QEvent.Type.Wheel:
            record = _event_records.wheel_event_from_qt(event)
        else:
            record = _event_records.mouse_event_from_qt(event)

        if isinstance(self.canvas.mainframe, QtWidgets.QDialog):
            # a canvas in a dialog (housing editor, part orientation, transition editor) stays on the main thread
            if t == QtCore.QEvent.Type.Wheel:
                self._wheel_gap = self._time_since_wheel(record)

            self._apply(record)
            return

        if t == QtCore.QEvent.Type.MouseMove:
            self._queue_move(record)
            return

        if t == QtCore.QEvent.Type.Wheel:
            self._queue_wheel(record)
            return

        with self._queue_lock:
            # whatever is queued from here on comes after this event, so a later move or turn of the wheel must not
            # join an earlier one
            self._last_move_cell = None
            self._last_wheel_cell = None

        _app.CallOnWorker(self._handle_queued, record)

    @_check_types.do
    def _queue_move(self, record: _event_records.MouseEvent) -> None:
        """
        Queue a mouse move, replacing one the worker has not taken yet.

        :param record: Copy of the Qt mouse move event.
        :type record: :class:`~harness_designer.event_records.MouseEvent`
        """

        with self._queue_lock:
            cell = self._last_move_cell

            if cell is not None and not cell.taken:
                cell.record = record
                return

            cell = _MoveCell(record)
            self._last_move_cell = cell

        _app.CallOnWorker(self._handle_queued_move, cell)

    @_check_types.do
    def _time_since_wheel(self, record: _event_records.WheelEvent) -> int:
        """
        The time between a turn of the wheel and the one that arrived before it. Main thread.

        :param record: The turn that has arrived.
        :type record: :class:`~harness_designer.event_records.WheelEvent`

        :returns: Milliseconds, 0 for the first turn.
        :rtype: int
        """

        previous, self._wheel_timestamp = self._wheel_timestamp, record.timestamp

        if previous is None:
            return 0

        return record.timestamp - previous

    @_mouse_log.MOUSE_LOG.wheel_arrive
    @_check_types.do
    def _queue_wheel(self, record: _event_records.WheelEvent) -> bool:
        """
        Queue a turn of the wheel, or have it take the place of the one still waiting. Main thread.

        A move of the mouse queued in between does not matter: the turn carries its own position.

        :param record: The turn that has arrived.
        :type record: :class:`~harness_designer.event_records.WheelEvent`

        :returns: ``False`` if it took the place of a waiting turn, which is thrown away.
        :rtype: bool
        """

        gap = self._time_since_wheel(record)

        with self._queue_lock:
            cell = self._last_wheel_cell

            if cell is not None and not cell.taken:
                cell.record = record
                cell.gap = max(cell.gap, gap)
                return False

            cell = _WheelCell(record, gap)
            self._last_wheel_cell = cell
            # a move that arrives after this turn must not join one queued before it
            self._last_move_cell = None

        _app.CallOnWorker(self._handle_queued_wheel, cell)
        return True

    @_check_types.do
    def _handle_queued_wheel(self, cell: _WheelCell) -> None:
        """
        Handle the newest turn of the wheel. Controlling worker.

        :param cell: The waiting turn.
        :type cell: _WheelCell
        """

        with self._queue_lock:
            cell.taken = True
            record = cell.record
            self._wheel_gap = cell.gap

        # a turn of the wheel may read or end what a drag step still running is changing
        self._wait_for_moves()
        self._apply(record)

    @_check_types.do
    def _handle_queued(self, record: _event_records.MouseEvent) -> None:
        """
        Handle a button event. Controlling worker.

        :param record: Copy of the Qt event.
        :type record: :class:`~harness_designer.event_records.MouseEvent`
        """

        # anything but a move may read or end what a drag step still running is changing
        self._wait_for_moves()
        self._apply(record)

    @_check_types.do
    def _handle_queued_move(self, cell: _MoveCell) -> None:
        """
        Take the newest waiting move and handle it on the controlling worker.

        :param cell: Cell holding the move.
        :type cell: :class:`_MoveCell`
        """

        with self._queue_lock:
            cell.taken = True
            record = cell.record

        self._apply(record)

    @_mouse_log.MOUSE_LOG.input_event
    @_check_types.do
    def _apply(self, record: _event_records.MouseEvent | _event_records.WheelEvent) -> None:
        """
        Handle one event and time it for the frame rate HUD.

        The HUD shows events per second and milliseconds per event.

        The handlers run here, off the main thread. What only the main thread may touch
        (widgets, the mouse grab, timers, the camera, the scene objects, the signals
        the editors listen to) goes through ``app.CallAfter``, which runs it on the
        main thread and, called from here, waits for it and returns its result.

        :param record: Copy of the Qt event.
        :type record: :class:`~harness_designer.event_records.MouseEvent` |
                      :class:`~harness_designer.event_records.WheelEvent`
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
        Dispatch an event to the handler method for its type and button.

        :param event: Copy of the Qt event.
        :type event: :class:`~harness_designer.event_records.MouseEvent` |
                     :class:`~harness_designer.event_records.WheelEvent`

        :returns: Always ``False``.
        :rtype: bool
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
        Whether an object currently has its rotation gizmo up.

        While it does, a click that lands back on the object itself (which would
        normally toggle the selection off) or on open space should not also drop the
        selection out from under it. Closing the gizmo is still entirely the rotation
        handler's own call; this only stops a click the gizmo consumed the press of (a
        torus pick, an outer tick snap) from additionally deselecting on its release. A
        click off that missed the gizmo has already closed it by the time this runs (on
        its left button release), so it deselects like any other click on open space.

        :param obj: Object to check, or ``None``.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: ``True`` if the object's view object has a rotation gizmo armed.
        :rtype: bool
        """

        from ...rotation_handlers import rotation_rings as _rotation_rings

        view_obj = self._get_view_object(obj)
        if view_obj is None:
            return False

        return isinstance(view_obj._active_handler, _rotation_rings.RotationRings)

    @property
    @_check_types.do
    def _is_loading(self) -> bool:
        """
        Whether a project is loading.

        While it is, the views can be looked around, but nothing in them can be picked
        or edited. A canvas in a dialog, such as the housing editor, has a dialog for
        its ``mainframe``, which loads no project.

        :returns: The ``project_loading`` flag of the mainframe, ``False`` if it has
                  none.
        :rtype: bool
        """

        # (a canvas in a dialog, such as the housing editor, has a dialog for its ``mainframe``, which loads no project)
        return getattr(self.canvas.mainframe, 'project_loading', False)

    @_mouse_log.MOUSE_LOG.timed('pick_object')
    @_check_types.do
    def _pick_object(self, mouse_pos: "_point.Point", current_selection: _Union["_objects.ObjectBase", None] = None) -> _Union["_objects.ObjectBase", None]:
        """
        Pick the scene object under a mouse position.

        Gizmo overlays (the focal target indicator, the rotation rings) never come
        back: they set a negative ``_pick_priority``, which
        ``gl.object_picker.find_object`` honors.

        :param mouse_pos: Mouse position in the widget.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_selection: Object that is selected now, passed on to the picker.
        :type current_selection:
            :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: The object picked, or ``None`` if there is none or a project is
                  loading.
        :rtype: :class:`~harness_designer.objects.object_base.ObjectBase` | None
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
        Offer a mouse event to whatever is armed on the canvas.

        With nothing armed, a freshly picked object gets the event so that it has a
        chance to arm. This is called before any of the default click, drag and
        selection behaviour; see ``objectsvar.base_var.BaseVar.handle_interaction`` for
        the object side of the contract. When the event is consumed the caller must
        return at once without running its own behaviour for it, including its own
        ``_send_event`` call.

        ``handle_interaction`` and ``is_handler_active`` live on the view object
        (``obj.obj3d`` and so on, which is what ``active_handler_obj`` stores), so a
        picked object is resolved to its view object with :meth:`_get_view_object`. The
        handler is still given the object itself as *clicked_object*.

        A move is one drag step: it is drawn once, and the next event is not taken
        until its picture is on the screen.

        :param mouse_pos: Mouse position in the widget.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param interaction_type: What the mouse did.
        :type interaction_type:
            :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param had_motion: Whether the mouse has moved with a button held.
        :type had_motion: bool

        :param clicked_object: Object under the mouse, or ``None``.
        :type clicked_object:
            :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: ``True`` if the event was consumed.
        :rtype: bool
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
            if self._hand_off_move(target, last_pos, mouse_pos, had_motion, clicked_object):
                consumed = True
            else:
                # a drag step: it is drawn once, when all of it is done
                with _scene_gate.SCENE.change():
                    step = _app.CallAfter(
                        self._apply_move_step, target, last_pos, mouse_pos, had_motion, interaction_type, clicked_object)

                # None: the call failed, which has been logged
                consumed = False

                if step is not None:
                    consumed = step[0]

            # The step has asked the render thread for a picture (_apply_move_step) and that is all: the next mouse position
            # is not held until the picture is drawn. The render thread may drop a request that a newer one makes obsolete,
            # and it is the render thread that has the canvas painted when a picture is finished (CanvasBase._show_frame).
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
    def _hand_off_move(self, target: "_base_var.BaseVar", last_pos: _point.Point | None, mouse_pos: _point.Point,
                       had_motion: bool, clicked_object: _Union["_objects.ObjectBase", None]) -> bool:
        """
        Give a drag step to a thread of its own, in a view that has one for it.

        :param target: View object whose handler takes the move.
        :type target: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`

        :param last_pos: Mouse position before this move.
        :type last_pos: :class:`~harness_designer.geometry.point.Point` or None

        :param mouse_pos: Mouse position now.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the drag has moved.
        :type had_motion: bool

        :param clicked_object: Object under the pointer, if the caller looked for one.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` or None

        :returns: ``False``: this view has no such thread, the step runs on the main thread.
        :rtype: bool
        """

        return False

    @_check_types.do
    def _wait_for_moves(self) -> None:
        """
        Wait for the drag steps :meth:`_hand_off_move` gave away. This view gives none.
        """

    @_check_types.do
    def _apply_move_step(self, target, last_pos: _Union[_point.Point, None], mouse_pos: _point.Point,
                         had_motion: bool, interaction_type: _interaction.MouseInteraction,
                         clicked_object: _Union["_objects.ObjectBase", None] = None) -> tuple:
        """
        Let the handler take one move, then ask for its picture.

        Runs on the main thread. The picture is asked for once, however much the step
        changed.

        :param target: View object that is being dragged or turned.
        :type target: :class:`object`

        :param last_pos: Previous mouse position given to a handler, or ``None``.
        :type last_pos: :class:`~harness_designer.geometry.point.Point` | None

        :param mouse_pos: Current mouse position in the widget.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse has moved with a button held.
        :type had_motion: bool

        :param interaction_type: What the mouse did.
        :type interaction_type:
            :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse, or ``None``.
        :type clicked_object:
            :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: ``(consumed, picture)``, where *picture* is the number of the
                  request made to the render thread, or ``None`` if none was made.
                  Nothing waits for it.
        :rtype: tuple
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
                # the render thread has been asked for the picture; a second request from the end of one_redraw is not wanted
                held.discard(self.canvas)

        # a canvas in a dialog draws on this thread
        if consumed and picture is None:
            self.canvas.repaint()

        return consumed, picture

    @_check_types.do
    def _find_drag_pointer(self, target, mouse_pos: _point.Point) -> _Union[_drag_pointer.Pointer, None]:
        """
        Make the pointer for the drag or turn an object is in the middle of.

        Runs on the main thread.

        :param target: View object whose armed handler is looked at.
        :type target: :class:`object`

        :param mouse_pos: Mouse position in the widget.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: The pointer to draw, or ``None`` if the object is neither being
                  dragged nor turned.
        :rtype: :class:`~harness_designer.gl.canvas_base.drag_pointer.Pointer` | None
        """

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

    @_mouse_log.MOUSE_LOG.timed('wheel.dispatch_to_handler')
    @_check_types.do
    def _dispatch_wheel_to_active_handler(self, mouse_pos: _point.Point,
                                          qt_wheel_event: _event_records.WheelEvent,
                                          clicked_object: _Union["_objects.ObjectBase", None] = None) -> bool:

        """
        Offer a wheel event to whatever is armed on the canvas.

        With nothing armed, the view object of the freshly picked object gets it, via
        ``BaseVar.handle_wheel``. The target is chosen the same way as in
        :meth:`_dispatch_to_active_handler`. It is a separate method because the wheel
        has no "arm on press, forward until release" lifecycle of its own: every notch
        is a standalone event, so there is no ``active_handler_obj`` bookkeeping to do
        afterwards.

        :param mouse_pos: Mouse position in the widget.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param qt_wheel_event: Copy of the Qt wheel event.
        :type qt_wheel_event: :class:`~harness_designer.event_records.WheelEvent`

        :param clicked_object: Object under the mouse, or ``None``.
        :type clicked_object:
            :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: ``True`` if the event was consumed.
        :rtype: bool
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
        Get the camera movement bound to a mouse button or the wheel.

        The bindings are checked in this order and the first that includes *code* wins:
        truck/pedestal, rotate, pan/tilt, dolly, reset, walk, zoom. If both dolly and
        walk include it, one function handles the two.

        :param code: ``MOUSE_*`` flag of the button, or ``MOUSE_WHEEL``.
        :type code: int

        :returns: Function taking the horizontal and vertical movement that applies the
                  bound camera movement. It does nothing if nothing is bound.
        :rtype: :class:`~collections.abc.Callable`
        """

        if (
            self.config.truck_pedestal.mouse is not None and
            self.config.truck_pedestal.mouse & code
        ):

            @_check_types.do
            def _wrapper(dx: float, dy: float) -> None:
                """
                Truck and pedestal the camera, honouring the swap and reverse flags.

                :param dx: Horizontal movement.
                :type dx: float

                :param dy: Vertical movement.
                :type dy: float
                """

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
                """
                Rotate the camera, honouring the swap and reverse flags.

                :param dx: Horizontal movement.
                :type dx: float

                :param dy: Vertical movement.
                :type dy: float
                """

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
                """
                Pan and tilt the camera, honouring the swap and reverse flags.

                :param dx: Horizontal movement.
                :type dx: float

                :param dy: Vertical movement.
                :type dy: float
                """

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
                    """
                    Move the camera for a code bound to both dolly and walk.

                    A *dy* of 0.0 is taken to be a wheel tick, which only ever
                    passes ``(step, 0.0)``. In the 3D editor dolly and walk are
                    both bound to the wheel and dolly claims the code first, so
                    the overlap is handled here: the camera dollies and turns
                    together on the same tick. The turn is driven by where the
                    cursor sits now relative to the middle of the viewport, not
                    by *dx*, which only sets the dolly distance. It needs no
                    easing of its own, since this is reached once per already
                    eased tick.

                    Any other movement walks the camera and pans it with the
                    horizontal part.

                    :param dx: Horizontal movement, or the wheel step.
                    :type dx: float

                    :param dy: Vertical movement, 0.0 for a wheel tick.
                    :type dy: float
                    """

                    if dy == 0.0:
                        # dy == 0.0 here means this call came from the
                        # wheel (see on_mouse_wheel/_wheel_apply, which
                        # only ever pass (step, 0.0)) -- dolly and walk
                        # are BOTH bound to MOUSE_WHEEL in editor_3d's
                        # config, dolly claims the code first (checked
                        # above walk in this if/elif chain), so this is
                        # where that overlap has to be handled explicitly:
                        # dolly the camera AND turn it, together, on the
                        # same wheel event.
                        #
                        # Edge-relative turn: driven by where the cursor
                        # CURRENTLY sits relative to the viewport's own
                        # center, not by dx (the wheel's own step, which
                        # only drives the dolly amount below) -- scaled by
                        # walk.sensitivity, same as every other movement
                        # type in this file. This branch is now reached once
                        # per wheel event (see _wheel_apply), so the turn is
                        # made in one step per notch, not spread over
                        # several ticks as it was with the easing timer.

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
                    """
                    Dolly the camera by the horizontal movement.

                    :param dx: Horizontal movement, or the wheel step.
                    :type dx: float

                    :param dy: Vertical movement, only used if the axes are swapped.
                    :type dy: float
                    """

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
                """
                Reset the camera.

                :param _: Horizontal movement, not used.
                :type _: float

                :param __: Vertical movement, not used.
                :type __: float
                """

                self.canvas.camera.Reset()

            return _wrapper

        if (
            self.config.walk.mouse is not None and
            self.config.walk.mouse & code
        ):
            @_check_types.do
            def _wrapper(dx: float, dy: float) -> None:
                """
                Walk the camera, panning it with the horizontal part.

                A *dy* of 0.0 (such as a wheel tick) only pans.

                :param dx: Horizontal movement, or the wheel step.
                :type dx: float

                :param dy: Vertical movement, 0.0 for a wheel tick.
                :type dy: float
                """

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
                """
                Zoom the camera.

                A permanently top down 2D camera (schematic, peg board) keeps
                the point under the cursor fixed on screen while zooming, much
                as the 3D view's wheel turns to face wherever the cursor points
                (see :meth:`_orient_to_mouse_on_focal_plane`). The cursor
                position is read live because this runs from the eased wheel
                tick, well after the original wheel event is gone.

                :param dx: Horizontal movement, or the wheel step.
                :type dx: float

                :param dy: Vertical movement, only used if the axes are swapped.
                :type dy: float
                """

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
                    step = dx * sens

                    if step > 0.0:
                        step = min(step, max(abs(sens), camera.distance * _WHEEL_MAX_ZOOM_IN))

                    camera.zoom_at_point(_point.Point(local_pos.x(), local_pos.y()), step)
                    return

                camera.Zoom(dx * sens)

            return _wrapper

        @_check_types.do
        def _do_nothing_func(_: float, __: float) -> None:
            """
            Ignore a movement that nothing is bound to.

            :param _: Horizontal movement, not used.
            :type _: float

            :param __: Vertical movement, not used.
            :type __: float
            """

            pass

        return _do_nothing_func

    @property
    @_check_types.do
    def active_event(self) -> _events.GLEvent | _events.GLObjectEvent | None:
        """
        The last canvas event sent while a mouse button was held.

        :returns: The event, or ``None`` if no button was held at the last one.
        :rtype: :class:`~harness_designer.gl.events.GLEvent` |
                :class:`~harness_designer.gl.events.GLObjectEvent` | None
        """

        return self._gl_mouse_event

    @_mouse_log.MOUSE_LOG.emit_event
    @_check_types.do
    def _emit_event(self, event: _events.GLEvent | _events.GLObjectEvent) -> None:
        """
        Emit a canvas event to its listeners.

        Runs on the main thread. The listeners are the editors, the add handlers and
        the drag handlers. If the canvas has already been deleted nothing is emitted.

        :param event: Event to emit.
        :type event: :class:`~harness_designer.gl.events.GLEvent` |
                     :class:`~harness_designer.gl.events.GLObjectEvent`
        """

        try:
            self.canvas.event_signal(event.GetType()).emit(event)

        except RuntimeError as err:
            # The canvas was taken down (a project unloaded, the window closing) after this event was queued to the main thread.
            # There is nobody left to hear it.
            if 'has been deleted' not in str(err):
                raise

    @_check_types.do
    def _send_event(self, new_event: _events.GLEvent | _events.GLObjectEvent,
                    qt_event: _event_records.MouseEvent) -> bool:
        """
        Fill in a canvas event from a mouse event and emit it.

        :param new_event: Canvas event to fill in and emit.
        :type new_event: :class:`~harness_designer.gl.events.GLEvent` |
                         :class:`~harness_designer.gl.events.GLObjectEvent`

        :param qt_event: Copy of the Qt event giving the position and buttons.
        :type qt_event: :class:`~harness_designer.event_records.MouseEvent`

        :returns: ``False`` if a listener stopped the propagation of the event.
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
        Emit the capture lost signal.

        It is unconditional: every listener, including any active drag or rotation
        handler through its own ``gl_capture_lost`` connection, is expected to hard
        reset itself whether or not anything calls ``StopPropagation``.
        """

        event = _events.GLCaptureLostEvent(_events.EVT_GL_CAPTURE_LOST)
        event.SetId(id(self.canvas))
        event.SetEventObject(self.canvas)
        _app.CallAfter(self.canvas.gl_capture_lost.emit, event)

        self._is_motion = False

    @_check_types.do
    def on_left_down(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle a left button press.

        Offers the press to the armed handler, otherwise emits the left down event. The
        mouse is grabbed unless a listener stops the propagation of that event.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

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
        Handle a left button release.

        Offers the release to the armed handler, otherwise emits the left up event and,
        for a click without motion, changes the selection: it selects the object
        clicked, or clears the selection on a click on the selected object or on open
        space. A click on a cavity face of a housing selects the cavity. A selection
        change is undone if a listener stops the propagation of its event.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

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
        Handle a left button double click.

        Offers it to the armed handler, otherwise emits the left double click event
        and, when an object is under the mouse, the object activated event.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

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
        Handle a middle button release.

        Offers it to the armed handler, otherwise emits the middle up event and, for a
        click without motion on an object, the object middle click event.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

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
        Handle a middle button press.

        Offers it to the armed handler, otherwise emits the middle down event. The
        mouse is grabbed either way.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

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
        Handle a middle button double click.

        Emits the middle double click event and, when an object is under the mouse, the
        object middle double click event.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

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
        Handle a right button release.

        Offers it to the armed handler, otherwise emits the right up event. For a click
        without motion it then emits the object right click event, for the selected
        cavity under the mouse or for an object that is not selected, or the empty
        space right click event when nothing is under the mouse.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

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
        Handle a right button press.

        Entering angle mode for the selected object (if this editor's rotation handler
        decides to) is driven entirely by the picked object's own
        ``handle_interaction`` override, see :meth:`_dispatch_to_active_handler`. This
        method's only remaining job is emitting the event and establishing the mouse
        grab when nothing claims the interaction.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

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
        Handle a right button double click.

        Emits the right double click event and, when an object is under the mouse, the
        object right double click event.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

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
        Handle a turn of the mouse wheel.

        Offers it to the armed handler or the object under the mouse, otherwise passes
        one notch, up or down, to the main thread for the camera, with how much the
        repeated turning has sped it up.

        :param evt: Copy of the Qt wheel event.
        :type evt: :class:`~harness_designer.event_records.WheelEvent`
        """

        self.cancel_popup_timer()

        mouse_pos = _qt_pos(evt)
        clicked_object = self._pick_object(mouse_pos)

        if self._dispatch_wheel_to_active_handler(
            mouse_pos, evt, clicked_object
        ):
            # a turn something else took does not carry the camera's speed-up on
            self._wheel_speed.stop()
            self.canvas.repaint()
            return

        delta = 1.0 if evt.angle_delta_y > 0 else -1.0
        scale = self._wheel_speed.scale(delta, abs(evt.angle_delta_y) / 120.0, self._wheel_gap,
                                        self.config.wheel_speed_up, self.config.wheel_reset_time)

        # the camera is the main thread's; no frame is drawn while it moves, the same as for a drag of the camera
        with _scene_gate.SCENE.change():
            _app.CallAfter(self._wheel_apply, mouse_pos, delta, scale)

    @_check_types.do
    def _wheel_apply(self, mouse_pos: _point.Point, delta: float, scale: float) -> None:
        """
        Move the camera for one wheel notch.

        Runs on the main thread. If walk is bound to the wheel the camera is first
        turned towards the pointer, then the wheel's own movement is made. They are
        done together: the armed handler refreshes once at the end, and one picture is
        asked for.

        :param mouse_pos: Mouse position in the widget.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param delta: 1.0 for a notch up, -1.0 for a notch down.
        :type delta: float

        :param scale: What the movement is multiplied by. The turn towards the pointer is not.
        :type scale: float
        """

        camera = self.canvas.camera
        camera.hold_hover_refresh()

        try:
            with _scene_gate.one_redraw(), self.canvas:
                if (
                    self.config.walk.mouse is not None and
                    self.config.walk.mouse & MOUSE_WHEEL
                ):
                    self._orient_to_mouse_on_focal_plane(mouse_pos, delta)

                self._process_mouse(MOUSE_WHEEL)(delta * scale, 0.0)
        finally:
            camera.release_hover_refresh()

        self.canvas.repaint()

    @_check_types.do
    def _orient_to_mouse_on_focal_plane(self, mouse_pos: _point.Point,
                                        wheel_delta: float) -> None:
        """
        Turn the camera a step towards the point under the mouse.

        The point is taken on the focal plane. The yaw and pitch still needed to face
        it are limited to a step sized by the walk sensitivity and speed.

        :param mouse_pos: Mouse position in the widget.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param wheel_delta: Wheel movement; only its size is used.
        :type wheel_delta: float
        """

        @_check_types.do
        def _norm(values: Iterable[float]) -> float:
            """
            Get the Euclidean length of a vector.

            :param values: Components of the vector.
            :type values: :class:`~collections.abc.Iterable` [float]

            :returns: Length of the vector.
            :rtype: float
            """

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
    def _create_popup_timer(self, mouse_pos: _point.Point) -> None:
        """
        Start the timer of the popup shown under a resting pointer.

        Does nothing here; a view that has such a popup overrides it and sets
        ``_popup_timer``. Called for a move no handler consumed, with no button
        held.

        :param mouse_pos: Where the pointer is on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

    @_check_types.do
    def cancel_popup_timer(self) -> None:
        """
        Cancel the popup timer, if there is one. Every mouse callback starts with this.
        """

        if self._popup_timer is not None:
            # the callbacks run on the controlling worker, the timer lives on the main thread
            _app.CallAfter(self._stop_popup_timer)

    @_check_types.do
    def _stop_popup_timer(self) -> None:
        """
        Stop and drop the popup timer and close the popup.
        """

        if self._popup_timer is not None:
            self._popup_timer.stop()
            self._popup_timer = None

        if self._popup is not None:
            self._popup.hide()

    @_check_types.do
    def _show_popup(self, text: str, mouse_pos: _point.Point) -> None:
        """
        Show the popup beside the pointer. Runs on the main thread.

        :param text: What the popup says.
        :type text: str

        :param mouse_pos: Where the pointer is on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        if self._popup is None:
            # made on first use: the canvas has no window around it when the handler is created
            self._popup = _hover_popup.HoverPopup(self.canvas.parentWidget())

        pointer = QtCore.QPoint(int(mouse_pos.x), int(mouse_pos.y))
        self._popup.show_text(text, self.canvas.mapTo(self._popup.parentWidget(), pointer))

    @_check_types.do
    def _send_object_drag(self, evt: _event_records.MouseEvent) -> None:
        """
        Emit the object drag event for the object being dragged.

        Only while a handler is still armed after the move step.

        :param evt: Copy of the Qt mouse event of the move.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        # a toolbar's armed tool is a handler that belongs to no object
        parent = getattr(self.canvas.active_handler_obj, 'parent', None)
        if parent is None:
            return

        event = _events.GLObjectEvent(_events.EVT_GL_OBJECT_DRAG)
        event.SetGLObject(parent)
        self._send_event(event, evt)

    @_check_types.do
    def on_mouse_motion(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle a mouse move.

        The armed handler gets first refusal. No picking is done here, unlike the click
        handlers, since this fires on every pixel of movement and an unarmed hover
        never arms anything new. If the move is not consumed the move event is emitted,
        and with a button held the camera is moved according to the bindings.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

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
                self._send_object_drag(evt)
            else:
                # a placement session takes plain moves too: still report the pointer, so the coordinates follow it
                self._send_event(_events.GLEvent(_events.EVT_GL_MOUSE_MOVE), evt)

            # _apply_move_step has repainted the canvas
            return

        # no handler took the move, so the pointer may be coming to rest over something
        if evt.buttons == QtCore.Qt.MouseButton.NoButton:
            self._create_popup_timer(mouse_pos)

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
        """
        Apply the camera move of each held button, then repaint once.

        Runs on the main thread. ``with self.canvas`` holds back the ``Refresh`` each
        camera move asks for, so the repaint after it is the only one.

        :param codes: ``MOUSE_*`` flags of the held buttons.
        :type codes: tuple[int, ...]

        :param dx: Horizontal mouse movement in pixels.
        :type dx: float

        :param dy: Vertical mouse movement in pixels.
        :type dy: float
        """

        with _scene_gate.one_redraw(), self.canvas:
            for code in codes:
                self._process_mouse(code)(dx, dy)

        self.canvas.repaint()

    @_check_types.do
    def on_aux1_up(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle a release of the first auxiliary button.

        For a click without motion on an object, emits the object aux 1 click event.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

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
        Handle a press of the first auxiliary button.

        Grabs the mouse and records where the press was.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

        self._is_motion = False
        _app.CallAfter(self.canvas.grabMouse)
        self._mouse_pos = _qt_pos(evt)

    @_check_types.do
    def on_aux1_dclick(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle a double click of the first auxiliary button.

        When an object is under the mouse, emits the object aux 1 double click event.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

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
        Handle a release of the second auxiliary button.

        For a click without motion on an object, emits the object aux 2 click event.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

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
        Handle a press of the second auxiliary button.

        Grabs the mouse and records where the press was.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

        self._is_motion = False
        _app.CallAfter(self.canvas.grabMouse)
        self._mouse_pos = _qt_pos(evt)

    @_check_types.do
    def on_aux2_dclick(self, evt: _event_records.MouseEvent) -> None:
        """
        Handle a double click of the second auxiliary button.

        When an object is under the mouse, emits the object aux 2 double click event.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self.cancel_popup_timer()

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
        """
        Get the view object of an object for this editor.

        Each editor's subclass must override this.

        :param obj: Object to get the view object of.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`

        :returns: The editor's view object.
        :rtype: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`

        :raises NotImplementedError: Always, in this base class.
        """

        # this function needs to be overridden to return the correct view object
        raise NotImplementedError
