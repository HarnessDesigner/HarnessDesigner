# © 2025-2026 Kevin G. Schlosser

"""
The schematic toolbar's armed tool.

It stays armed until another tool is picked: a left click in a housing's box
starts an item there, and the events that follow go to that item's session until
it is finished. It is armed as the canvas's active handler object itself, since
no view object owns it, and so has the few members the canvas asks of one.
"""

from typing import TYPE_CHECKING, Union as _Union
from collections.abc import Callable

from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from ...handlers import electrical_trace_handler as _traces
from .. import base as _base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_schematic import canvas as _canvas
    from ... import objects as _objects


class HousingPick:
    """
    One armed tool. Escape drops only what is unfinished.
    """

    # the canvas looks for a drag or turn handler here
    _active_handler = None
    placement_position = None

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas",
                 on_pick: "Callable[[_objects.ObjectBase, float, float, _point.Point], _base.AddHandlerBase | None]",
                 on_end: Callable[[], None], on_hover: "Callable | None" = None):
        """
        Arm the tool.

        :param canvas: The schematic canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas.Canvas`

        :param on_pick: Called with the housing object, the x and z clicked and
                        the mouse position. It returns the session that takes the
                        following events, or ``None`` when the click was enough.
        :type on_pick: Callable

        :param on_end: Called once when the tool is put away.
        :type on_end: Callable[[], None]

        :param on_hover: Called as the pointer moves with nothing unfinished, with what is
                         under it as :meth:`_housing_at` gives it.
        :type on_hover: Callable | None
        """

        self.canvas = canvas
        self._on_pick = on_pick
        self._on_end = on_end
        self._on_hover = on_hover
        self._waiting = True
        self._session: "_base.AddHandlerBase | None" = None

    @property
    @_check_types.do
    def is_handler_active(self) -> bool:
        """
        Whether the tool is still armed.

        :returns: ``False`` once it is put away.
        :rtype: bool
        """

        return self._waiting

    @_check_types.do
    def end(self) -> None:
        """
        Put the tool away, finishing what it was drawing; nothing happens when it
        already was.
        """

        if not self._waiting:
            return

        self._waiting = False

        if self._session is not None:
            self._session.delete()
            self._session = None

        # ended other than by an event, the canvas would go on offering events here
        if self.canvas.active_handler_obj is self:
            self.canvas.active_handler_obj = None

        self._on_end()

    @_check_types.do
    def _housing_at(self, mouse_pos: _point.Point) -> "tuple[_objects.ObjectBase, float, float] | None":
        """
        The housing whose box is under the pointer.

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: The housing object and the x and z under the pointer, or ``None``.
        :rtype: tuple[:class:`~harness_designer.objects.object_base.ObjectBase`, float, float] | None
        """

        world = self.canvas.camera.screen_to_world(mouse_pos)
        x, z = float(world.x), float(world.z)
        project = self.canvas.mainframe.project

        for housing in project.housings:
            min_x, min_z, max_x, max_z = _traces.trace_box(project.ptables, housing.db_obj.db_id)

            if min_x <= x <= max_x and min_z <= z <= max_z:
                return housing, x, z

        return None

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point | None, current_pos: _point.Point | None, had_motion: bool,
        interaction_type: _interaction.MouseInteraction,
        clicked_object: _Union["_objects.ObjectBase", None]
    ) -> bool:
        """
        Feed the item being drawn, or start one with a left click in a housing.

        :param last_pos: Previous mouse position.
        :type last_pos: :class:`~harness_designer.geometry.point.Point` | None

        :param current_pos: Mouse position, ``None`` for a cancel.
        :type current_pos: :class:`~harness_designer.geometry.point.Point` | None

        :param had_motion: Whether the mouse was dragged since the button went down.
        :type had_motion: bool

        :param interaction_type: The kind of mouse event.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: ``True`` if the event was used.
        :rtype: bool
        """

        if not self._waiting:
            return False

        if self._session is not None:
            used = self._session(last_pos, current_pos, had_motion, interaction_type, clicked_object)

            if self._session is not None and self._session.is_finished:
                self._session = None

            return used

        # a move is only watched, so the view can still be dragged
        if interaction_type is _interaction.MouseInteraction.MOVE:
            if self._on_hover is not None:
                self._on_hover(self._housing_at(current_pos))

            return False

        # Escape with nothing unfinished leaves the tool armed
        if interaction_type is _interaction.MouseInteraction.CANCEL:
            return True

        if interaction_type is _interaction.MouseInteraction.LEFT_DOWN:
            return self._housing_at(current_pos) is not None

        if interaction_type is _interaction.MouseInteraction.LEFT_UP and not had_motion:
            hit = self._housing_at(current_pos)

            if hit is None:
                return False

            self._session = self._on_pick(hit[0], hit[1], hit[2], current_pos)
            return True

        return False

    @_check_types.do
    def handle_wheel(self, *_: object) -> bool:
        """
        Leave the wheel to the camera.

        :returns: ``False``.
        :rtype: bool
        """

        return False
