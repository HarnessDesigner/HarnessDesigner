# © 2025-2026 Kevin G. Schlosser

"""
Dragging a symbol about its housing's box. Its pins move with it, and the traces
joined to them follow.
"""

from typing import TYPE_CHECKING

from .. import editor_schematic as _editor_schematic
from ...geometry import point as _point
from ...handlers import electrical_trace_handler as _traces
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_schematic import canvas_window as _canvas_window
    from ... import objects as _objects


class ElectricalSymbol(_editor_schematic.DragHandlerSchematic):
    """
    One drag of a symbol.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_objects.ObjectBase",
                 mouse_pos: _point.Point):
        """
        Arm the drag.

        :param canvas: The schematic canvas window.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas_window.CanvasWindow`

        :param target: The symbol object.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param mouse_pos: Where the press was.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        super().__init__(canvas, target)

        self._moved = False

        # from the pointer to the symbol's centre, so it moves with the pointer rather than jumping to it
        world = self._world_xz(mouse_pos)
        position = target.db_obj.position2d
        self._offset = (float(position.x) - float(world.x), float(position.z) - float(world.z))

        # last, so a failure above can't leave a gesture open
        canvas.mainframe.project.begin_gesture()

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
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:  # NOQA -- the camera gives an absolute position
        """
        Move the symbol to the pointer.

        :param delta: Not used.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        self._moved = True
        world = self._world_xz(mouse_pos)
        self.target.objschematic.place_at(float(world.x) + self._offset[0], float(world.z) + self._offset[1])

    @_check_types.do
    def delete(self) -> None:
        """
        Finish the drag and clear away waypoints it made unnecessary.
        """

        try:
            if self._moved:
                _traces.tidy(self.canvas.mainframe, self.target.db_obj.housing_id)
        finally:
            self.canvas.mainframe.project.end_gesture()
