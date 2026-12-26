# © 2025-2026 Kevin G. Schlosser

"""
Mouse handling for the Schematic Editor canvas.
"""

from typing import TYPE_CHECKING

from PySide6 import QtCore

from ..canvas_base import mouse_handler_base as _mouse_handler_base
from .. import events as _events
from .. import object_picker as _object_picker
from ... import app as _app
from ...objects import electrical_shape as _shape
from ...objects import electrical_symbol as _symbol
from ...objects import electrical_trace as _trace
from ...objects import housing as _housing
from ...geometry import point as _point
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import canvas as _canvas
    from ... import objects as _objects
    from ...objects.objectsvar import base_var as _base_var
    from ... import event_records as _event_records


# how long the pointer has to rest before the wires are tested
_POPUP_DELAY_MS = 400

_CAMERA_EVENTS = (
    _events.EVT_GL_CAMERA_ZOOM, _events.EVT_GL_CAMERA_ORBIT, _events.EVT_GL_CAMERA_WALK,
    _events.EVT_GL_CAMERA_TRUCKPEDISTAL, _events.EVT_GL_CAMERA_ROTATE, _events.EVT_GL_CAMERA_RESET,
    _events.EVT_GL_CAMERA_DOLLY)


# pixels the pointer may move during a press that is still a click
_CLICK_SLACK = 4


@_check_types.do
def wire_details(wire: "_objects.ObjectBase") -> str:
    """
    The popup text of a wire.

    :param wire: A schematic wire or cable conductor run.
    :type wire: :class:`~harness_designer.objects.object_base.ObjectBase`

    :returns: One detail per line.
    :rtype: str
    """

    from ...database.global_db import wire as _wire_part

    db_obj = wire.db_obj
    part = db_obj.part
    lines = []

    if db_obj.name:
        lines.append(db_obj.name)

    # a cable's shield is the one conductor with no size
    if part.size_awg is None:
        lines.append('Shield')
    else:
        lines.append(f'Size: {part.size_awg} AWG / {part.size_mm2:.2f} mm²')

    color = part.color.name
    if part.stripe_color is not None:
        color = f'{color} / {part.stripe_color.name}'

    lines.append(f'Color: {color}')

    circuit = db_obj.circuit
    if circuit is not None:
        lines.append(f'Circuit: {circuit.label}')

    # a cable conductor takes its part number from the cable's wire part
    if isinstance(part, _wire_part.Wire):
        part_number = part.part_number
    else:
        part_number = part.wire.part_number

    lines.append(f'Part: {part_number}')
    lines.append(f'Length: {db_obj.length_mm:.1f} mm')

    return '\n'.join(lines)


class MouseHandler(_mouse_handler_base.MouseHandlerBase):
    """
    Schematic version of the shared mouse handler.

    Selects which view of an object is picked and dragged, and shows the details
    of the wire the pointer rests on: every wire is drawn at one size here, so
    this is where the real conductor size is read.
    """

    # set while a left release is being handled
    _releasing_left: bool = False

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas"):
        """
        Create the handler.

        :param canvas: The schematic canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas.Canvas`
        """

        super().__init__(canvas)

        self._popup_pos: _point.Point | None = None

        # a view change by keyboard or toolbar runs no mouse callback
        for event_type in _CAMERA_EVENTS:
            canvas.event_signal(event_type).connect(self._on_view_changed)

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_var.BaseVar":
        """
        Get the view of an object that mouse interaction works on.

        :param obj: Project object.
        :type obj: :class:`~harness_designer.objects.ObjectBase`

        :returns: The object's schematic view.
        :rtype: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`
        """

        return obj.objschematic

    @_check_types.do
    def _pick_object(self, mouse_pos: _point.Point,
                     current_selection: "_objects.ObjectBase | None" = None) -> "_objects.ObjectBase | None":
        """
        Pick as the base does, but give the selected object's resize handles first
        say: they reach past its bounds.

        :param mouse_pos: Mouse position in the widget.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_selection: Object that is selected now, passed on to the picker.
        :type current_selection: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: The object under the mouse, or ``None``.
        :rtype: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        selected = self.canvas.get_selected()

        if selected is not None:
            view = self._get_view_object(selected)

            # not every selectable thing has a view with handles
            if getattr(view, 'handle_at', None) is not None:
                world = self.canvas.camera.screen_to_world(mouse_pos)

                if view.handle_at(float(world.x), float(world.z)) is not None:
                    return selected

        # no cycling to what lies underneath: a click on the selected object only deselects it
        picked = super()._pick_object(mouse_pos)

        # nor does a click that just misses something drawn in a housing select the housing
        if (current_selection is not None and self._releasing_left and picked is not None and
                isinstance(current_selection, (_symbol.ElectricalSymbol, _trace.ElectricalTrace, _shape.ElectricalShape)) and
                isinstance(picked, _housing.Housing) and
                current_selection.db_obj.housing_id == picked.db_obj.db_id):
            return current_selection

        return picked

    @_check_types.do
    def on_mouse_motion(self, evt: "_event_records.MouseEvent") -> None:
        """
        Handle a move as the base does, then set the pointer for what it is over.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        # a hand that wobbles during a click is not dragging yet
        if (evt.buttons == QtCore.Qt.MouseButton.LeftButton and not self._is_motion and
                self._mouse_pos is not None and
                abs(evt.x - float(self._mouse_pos.x)) + abs(evt.y - float(self._mouse_pos.y)) < _CLICK_SLACK):
            return

        super().on_mouse_motion(evt)

        # with a button held, whatever the press started keeps its pointer
        if evt.buttons == QtCore.Qt.MouseButton.NoButton:
            self._update_hover_cursor(_point.Point(evt.x, evt.y))

    @_check_types.do
    def on_left_up(self, evt: "_event_records.MouseEvent") -> None:
        """
        Handle a release as the base does; it may have changed the selection.

        :param evt: Copy of the Qt mouse event.
        :type evt: :class:`~harness_designer.event_records.MouseEvent`
        """

        self._releasing_left = True

        try:
            super().on_left_up(evt)
        finally:
            self._releasing_left = False

        self._update_hover_cursor(_point.Point(evt.x, evt.y))

    @_check_types.do
    def on_mouse_wheel(self, evt: "_event_records.WheelEvent") -> None:
        """
        Handle the wheel as the base does; a zoom moves things under the pointer.

        :param evt: Copy of the Qt wheel event.
        :type evt: :class:`~harness_designer.event_records.WheelEvent`
        """

        super().on_mouse_wheel(evt)
        self._update_hover_cursor(_point.Point(evt.x, evt.y))

    @_check_types.do
    def _update_hover_cursor(self, mouse_pos: _point.Point) -> None:
        """
        Show resize or move arrows where a press and drag would do that.

        Nothing but the usual pointer while a tool, a placement or the rotation
        gizmo is armed.

        :param mouse_pos: Mouse position in the widget.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        shape = None

        if self.canvas.active_handler_obj is None:
            obj = self._pick_object(mouse_pos)

            if obj is not None:
                world = self.canvas.camera.screen_to_world(mouse_pos)
                shape = self._get_view_object(obj).drag_cursor(float(world.x), float(world.z))

        if shape != self.canvas.hover_cursor:
            _app.CallAfter(self.canvas.set_hover_cursor, shape)

    @_check_types.do
    def _create_popup_timer(self, mouse_pos: _point.Point) -> None:
        """
        Start the wire popup timer, when the option is on.

        :param mouse_pos: Where the pointer is on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        if self.canvas.config.wire_hover_info:
            _app.CallAfter(self._start_popup_timer, mouse_pos)

    @_check_types.do
    def _start_popup_timer(self, mouse_pos: _point.Point) -> None:
        """
        Make and start the timer. Runs on the main thread.

        :param mouse_pos: Where the pointer is on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        self._popup_pos = mouse_pos

        self._popup_timer = QtCore.QTimer()
        self._popup_timer.setSingleShot(True)
        self._popup_timer.timeout.connect(self._on_popup_timer)  # NOQA
        self._popup_timer.start(_POPUP_DELAY_MS)

    @_check_types.do
    def _on_view_changed(self, _event: _events.GLCameraEvent) -> None:
        """
        Close the popup when the camera moves.

        :param _event: The camera event.
        :type _event: :class:`~harness_designer.gl.events.GLCameraEvent`
        """

        self.cancel_popup_timer()

    @_check_types.do
    def _on_popup_timer(self) -> None:
        """
        Test the wires in view against the resting pointer and show the popup.

        Only while nothing is selected and nothing is being placed.
        """

        mainframe = self.canvas.mainframe

        if mainframe.get_selected() is not None or self.canvas.active_handler_obj is not None:
            return

        in_view = set(self.canvas.objects_in_view)
        if not in_view:
            return

        wires = [wire for wire in mainframe.project.schematic_wires
                 if wire in in_view and wire.objschematic.is_visible]

        wire = _object_picker.find_object_in_list(
            self._popup_pos, wires, self.canvas.camera, get_view=self._get_view_object)

        if wire is not None:
            self._show_popup(wire_details(wire), self._popup_pos)
