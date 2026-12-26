# © 2025-2026 Kevin G. Schlosser

"""
Placing a symbol in a housing's box in the schematic.

The symbol follows the pointer, kept inside the box, until a left click leaves it
there. Escape takes it away again. The session is armed on the housing's view.
"""

from typing import TYPE_CHECKING, Union as _Union

from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from .. import base as _base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_schematic import canvas as _canvas
    from ... import objects as _objects


class ElectricalSymbol(_base.AddHandlerBase):
    """
    One click placement session of a symbol.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas", target: "_objects.ObjectBase"):
        """
        Bind the session to the symbol being placed.

        :param canvas: The schematic canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas.Canvas`

        :param target: The symbol object.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        super().__init__(canvas, target)

        self._finalized = False

    @property
    @_check_types.do
    def is_finished(self) -> bool:
        """
        Whether the symbol was placed or taken away.

        :returns: ``True`` once the session takes no more events.
        :rtype: bool
        """

        return self._finalized

    @property
    @_check_types.do
    def placement_position(self) -> _point.Point | None:
        """
        Where the symbol is.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        return self.target.objschematic.position

    @_check_types.do
    def __call__(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction,
        clicked_object: _Union["_objects.ObjectBase", None]
    ) -> bool:
        """
        Handle one mouse event.

        :param last_pos: Previous mouse position; not used.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Current mouse position on the canvas.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse was dragged since the button went down.
        :type had_motion: bool

        :param interaction_type: The kind of mouse event.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse; not used.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: ``True`` if the event was used.
        :rtype: bool
        """

        if self._finalized:
            return False

        if interaction_type is _interaction.MouseInteraction.CANCEL:
            self._finalized = True
            self.target.delete()
            return True

        if interaction_type is _interaction.MouseInteraction.MOVE:
            self._follow(current_pos)
            return True

        if interaction_type is _interaction.MouseInteraction.LEFT_DOWN:
            return True

        if interaction_type is _interaction.MouseInteraction.LEFT_UP and not had_motion:
            self._follow(current_pos)
            self._finalized = True
            return True

        return False

    @_check_types.do
    def _follow(self, mouse_pos: _point.Point) -> None:
        """
        Put the symbol under the pointer.

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        world = self.canvas.camera.screen_to_world(mouse_pos)
        self.target.objschematic.centre_at(float(world.x), float(world.z))

    @_check_types.do
    def delete(self) -> None:
        """
        End the session, taking the symbol away if it was never placed.
        """

        if not self._finalized:
            self._finalized = True
            self.target.delete()
