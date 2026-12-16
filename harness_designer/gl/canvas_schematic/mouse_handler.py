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
from ...geometry import point as _point
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import canvas as _canvas
    from ... import objects as _objects
    from ...objects.objectsvar import base_var as _base_var


# how long the pointer has to rest before the wires are tested
_POPUP_DELAY_MS = 400

_CAMERA_EVENTS = (
    _events.EVT_GL_CAMERA_ZOOM, _events.EVT_GL_CAMERA_ORBIT, _events.EVT_GL_CAMERA_WALK,
    _events.EVT_GL_CAMERA_TRUCKPEDISTAL, _events.EVT_GL_CAMERA_ROTATE, _events.EVT_GL_CAMERA_RESET,
    _events.EVT_GL_CAMERA_DOLLY)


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
