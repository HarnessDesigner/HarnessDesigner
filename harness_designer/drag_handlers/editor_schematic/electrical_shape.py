# © 2025-2026 Kevin G. Schlosser

"""
Dragging a box or line: it moves as a whole and stays inside its housing.
"""

from typing import TYPE_CHECKING

from .. import editor_schematic as _editor_schematic
from ...geometry import point as _point
from ...handlers import electrical_trace_handler as _traces
from ...handlers import electrical_box_handler as _box_rules
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_schematic import canvas_window as _canvas_window
    from ... import objects as _objects


class ElectricalShape(_editor_schematic.DragHandlerSchematic):
    """
    Drag of one box or line.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_objects.ObjectBase",
                 mouse_pos: _point.Point):
        """
        Arm the drag.

        :param canvas: The schematic canvas window.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas_window.CanvasWindow`

        :param target: The shape object.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param mouse_pos: Where it was pressed.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        super().__init__(canvas, target)

        world = self._world_xz(mouse_pos)
        self._press = (float(world.x), float(world.z))
        self._ends = target.objschematic.ends
        self._contents = None
        self._at = (0.0, 0.0)

        # a box takes what is completely inside it
        if target.db_obj.kind:
            self._contents = _box_rules.BoxContents(canvas.mainframe, target.db_obj)

        # last, so a failure above can't leave a gesture open
        canvas.mainframe.project.begin_gesture()

    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:  # NOQA -- the camera gives an absolute position
        """
        Move the shape with the pointer.

        :param delta: Not used.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        ptables = self.canvas.mainframe.project.ptables
        row = self.target.db_obj
        min_x, min_z, max_x, max_z = _traces.housing_box(ptables, row.housing_id)

        world = self._world_xz(mouse_pos)
        (x1, z1), (x2, z2) = self._ends

        dx = min(max(float(world.x) - self._press[0], min_x - min(x1, x2)), max_x - max(x1, x2))
        dz = min(max(float(world.z) - self._press[1], min_z - min(z1, z2)), max_z - max(z1, z2))

        if self._contents is not None:
            # as far as it may go, sliding along one way when the other is barred
            for step in ((dx, dz), (dx, self._at[1]), (self._at[0], dz)):
                if self._contents.allows(*step):
                    self._at = step
                    self._contents.move(*step)
                    break

            return

        _traces.move_point(ptables, row.start_position2d_id, x1 + dx, z1 + dz)
        _traces.move_point(ptables, row.stop_position2d_id, x2 + dx, z2 + dz)

    @_check_types.do
    def delete(self) -> None:
        """
        Finish the drag.
        """

        try:
            if self._contents is not None and self._at != (0.0, 0.0):
                _traces.tidy(self.canvas.mainframe, self.target.db_obj.housing_id)
        finally:
            self.canvas.mainframe.project.end_gesture()
