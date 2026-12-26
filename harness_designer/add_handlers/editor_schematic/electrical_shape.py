# © 2025-2026 Kevin G. Schlosser

"""
Drawing a box or line in a housing's box in the schematic.

The first left click sets one corner or end, the pointer then stretches the shape
and a second left click leaves it. A line within a few degrees of level or upright
is made exactly so, and the next one starts where it ended. A right click or Escape drops only the unfinished one.
The toolbar's tool forwards the events to this session.
"""

from typing import TYPE_CHECKING, Union as _Union

import math

from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from ...handlers import electrical_trace_handler as _traces
from ...handlers import electrical_box_handler as _box_rules
from .. import base as _base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_schematic import canvas as _canvas
    from ... import objects as _objects


# a line this close to level or upright, in degrees, is made exactly so
_SNAP_ANGLE = 3.0


class ElectricalShape(_base.AddHandlerBase):
    """
    One box or line being drawn. Its row is made at the first click.

    The session's ``target`` is the housing object the shape is in.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas", target: "_objects.ObjectBase", kind: int, outline: int,
                 width: int = 2, fill: int = 25, arrows: int = 0,
                 relief: int = 0):
        """
        Wait for the first click.

        :param canvas: The schematic canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas.Canvas`

        :param target: The housing object.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param kind: Line or box.
        :type kind: int

        :param outline: Outline style.
        :type outline: int

        :param width: Width of the line or outline, in width steps of the drawing.
        :type width: int

        :param fill: How opaque a box's fill is, in percent.
        :type fill: int

        :param arrows: Which ends of a line have an arrow head.
        :type arrows: int

        :param relief: How a box's edge looks: 0 flat, 1 raised, 2 recessed.
        :type relief: int
        """

        super().__init__(canvas, target)

        self.mainframe = canvas.mainframe
        self.ptables = canvas.mainframe.project.ptables
        self.housing_id: bytes = target.db_obj.db_id
        self._kind = kind
        self._outline = outline
        self._width = width
        self._fill = fill
        self._arrows = arrows
        self._relief = relief

        self._shape: "_objects.ObjectBase | None" = None
        self._finalized = False

    @property
    @_check_types.do
    def is_finished(self) -> bool:
        """
        Whether the shape was left or dropped.

        :returns: ``True`` once the session takes no more events.
        :rtype: bool
        """

        return self._finalized

    @_check_types.do
    def _cursor(self, mouse_pos: _point.Point) -> tuple[float, float]:
        """
        The position under the pointer, inside the housing.

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: x, z.
        :rtype: tuple[float, float]
        """

        world = self.canvas.camera.screen_to_world(mouse_pos)

        return _traces.clamp(float(world.x), float(world.z),
                             _traces.housing_box(self.ptables, self.housing_id))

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
            self._drop()
            return True

        if interaction_type is _interaction.MouseInteraction.MOVE:
            self._stretch(current_pos)
            return True

        if interaction_type in (_interaction.MouseInteraction.LEFT_DOWN,
                                _interaction.MouseInteraction.RIGHT_DOWN):
            return True

        if had_motion:
            return False

        if interaction_type is _interaction.MouseInteraction.LEFT_UP:
            if self._shape is None:
                self._start(current_pos)
            else:
                self._finish(current_pos)

            return True

        if interaction_type is _interaction.MouseInteraction.RIGHT_UP:
            self._drop()
            return True

        return False

    @_check_types.do
    def _start(self, mouse_pos: _point.Point) -> None:
        """
        Make the shape with both points at the first click.

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        self._start_at(*self._cursor(mouse_pos))

    @_check_types.do
    def _start_at(self, x: float, z: float) -> None:
        """
        Make the shape with both points at a position.

        :param x: X coordinate.
        :type x: float

        :param z: Z coordinate.
        :type z: float
        """

        from ...objects import electrical_shape as _facade

        start_id = _traces.new_point(self.ptables, x, z)
        stop_id = _traces.new_point(self.ptables, x, z)
        row = self.ptables.pjt_electrical_shapes_table.insert(
            self.housing_id, start_id, stop_id, self._kind, self._outline, self._width, self._fill,
            self._arrows, self._relief)

        self._shape = _facade.ElectricalShape(self.mainframe, row)
        self.mainframe.project.add_electrical_shape(self._shape)

    @_check_types.do
    def _stretch(self, mouse_pos: _point.Point) -> None:
        """
        Take the free point to the pointer.

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        if self._shape is None:
            return

        x, z = self._cursor(mouse_pos)

        if not self._kind:
            (sx, sz), _ = self._shape.objschematic.ends
            slope = math.degrees(math.atan2(abs(z - sz), abs(x - sx)))

            if slope <= _SNAP_ANGLE:
                z = sz
            elif slope >= 90.0 - _SNAP_ANGLE:
                x = sx

        _traces.move_point(self.ptables, self._shape.db_obj.stop_position2d_id, x, z)

    @_check_types.do
    def _finish(self, mouse_pos: _point.Point) -> None:
        """
        Leave the shape. A second click that would give it no size is ignored.

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        self._stretch(mouse_pos)
        (x1, z1), (x2, z2) = self._shape.objschematic.ends
        flat_x, flat_z = _traces.same(x1, x2), _traces.same(z1, z2)

        # a box needs both a width and a height, a line only a length
        if self._kind:
            empty = flat_x or flat_z
        else:
            empty = flat_x and flat_z

        if empty:
            return

        # a box's border may not lie across a symbol: the box goes on following the pointer
        if self._kind and self._crosses_symbol():
            return

        if self._kind:
            self._finalized = True
            return

        # the next line starts where this one ended
        _, (x, z) = self._shape.objschematic.ends
        self._shape = None
        self._start_at(x, z)

    @_check_types.do
    def _crosses_symbol(self) -> bool:
        """
        Whether the box being drawn has a symbol lying across its border.

        :returns: ``True`` when it does.
        :rtype: bool
        """

        rectangle = _box_rules.box_rectangle(self.ptables, self._shape.db_obj)

        return any(_box_rules.straddles(rectangle, symbol.get_object().objschematic.get_bounds(), self._width * 0.05)
                   for symbol in self.ptables.pjt_electrical_symbols_table.for_housing(self.housing_id))

    @_check_types.do
    def _drop(self) -> None:
        """
        Take the unfinished shape away.
        """

        self._finalized = True

        if self._shape is not None:
            self._shape.delete()

    @_check_types.do
    def delete(self) -> None:
        """
        End the session, dropping the shape if it was never finished.
        """

        if not self._finalized:
            self._drop()
