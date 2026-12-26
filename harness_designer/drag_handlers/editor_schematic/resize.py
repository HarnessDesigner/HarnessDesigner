# © 2025-2026 Kevin G. Schlosser

"""
Resizing in the schematic: a symbol or box by one of its corner handles (the
opposite corner stays where it is and the result stays inside the housing), and a
housing by one of the edges away from its terminals.
"""

from typing import TYPE_CHECKING

from .. import editor_schematic as _editor_schematic
from ...geometry import point as _point
from ...handlers import electrical_trace_handler as _traces
from ...handlers import electrical_box_handler as _box_rules
from ...objects.objects_schematic import resize_handles as _handles
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_schematic import canvas_window as _canvas_window
    from ... import objects as _objects


# how far a symbol can be shrunk or grown from the size it is placed at
MIN_SCALE = 0.025
MAX_SCALE = 4.0

# a box cannot be resized narrower or lower than this: the size of the smallest symbol
MIN_BOX_WIDTH = 2.5
MIN_BOX_HEIGHT = 1.5


class SymbolResize(_editor_schematic.DragHandlerSchematic):
    """
    Drag of a symbol's corner. The symbol keeps its proportions.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_objects.ObjectBase", corner: int):
        """
        Arm the drag.

        :param canvas: The schematic canvas window.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas_window.CanvasWindow`

        :param target: The symbol object.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param corner: Handle that was pressed, 0 to 3.
        :type corner: int
        """

        super().__init__(canvas, target)

        points = _handles.corners(target.objschematic.get_bounds())
        position = target.db_obj.position2d

        self._corner = points[corner]
        self._fixed = points[(corner + 2) % 4]
        self._centre = (float(position.x), float(position.z))
        self._scale = target.db_obj.scale
        self._moved = False

        # last, so a failure above can't leave a gesture open
        canvas.mainframe.project.begin_gesture()

    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:  # NOQA -- the camera gives an absolute position
        """
        Size the symbol so that its corner follows the pointer.

        :param delta: Not used.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        ptables = self.canvas.mainframe.project.ptables
        housing_id = self.target.db_obj.housing_id
        box = _traces.housing_box(ptables, housing_id)

        fx, fz = self._fixed
        dx, dz = self._corner[0] - fx, self._corner[1] - fz

        if not dx or not dz:
            return

        world = self._world_xz(mouse_pos)

        # how far along the diagonal the pointer is
        factor = ((float(world.x) - fx) * dx + (float(world.z) - fz) * dz) / (dx * dx + dz * dz)

        # the most that fits between the fixed corner and the housing's edges
        room_x = (box[2] if dx > 0 else box[0]) - fx
        room_z = (box[3] if dz > 0 else box[1]) - fz
        # a symbol that already reaches past the box keeps its size rather than collapsing
        factor = min(factor, max(1.0, room_x / dx), max(1.0, room_z / dz), MAX_SCALE / self._scale)
        factor = max(factor, min(1.0, MIN_SCALE / self._scale))

        # the size it would take from the fixed corner; a symbol may not grow across a box border
        far_x, far_z = fx + dx * factor, fz + dz * factor
        grown = (min(fx, far_x), min(fz, far_z), max(fx, far_x), max(fz, far_z))

        if any(_box_rules.straddles(rectangle, grown, clearance)
               for _, rectangle, clearance in _box_rules.boxes_of(ptables, housing_id)):
            return

        self._moved = True
        self.target.objschematic.resize(self._scale * factor,
                                        fx + (self._centre[0] - fx) * factor,
                                        fz + (self._centre[1] - fz) * factor)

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


class BoxResize(_editor_schematic.DragHandlerSchematic):
    """
    Drag of a box's corner.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_objects.ObjectBase", corner: int):
        """
        Arm the drag.

        :param canvas: The schematic canvas window.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas_window.CanvasWindow`

        :param target: The box object.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param corner: Handle that was pressed, 0 to 3.
        :type corner: int
        """

        super().__init__(canvas, target)

        (x1, z1), (x2, z2) = target.objschematic.ends
        points = _handles.corners((min(x1, x2), min(z1, z2), max(x1, x2), max(z1, z2)))

        self._corner = points[corner]
        self._fixed = points[(corner + 2) % 4]

        # the symbols it holds, which it cannot be made too small for, and the others
        rectangle = (min(x1, x2), min(z1, z2), max(x1, x2), max(z1, z2))
        ptables = canvas.mainframe.project.ptables
        self._clearance = target.db_obj.width * 0.05
        self._held = []
        self._others = []

        for symbol in ptables.pjt_electrical_symbols_table.for_housing(target.db_obj.housing_id):
            bounds = symbol.get_object().objschematic.get_bounds()

            if _box_rules.contains(rectangle, bounds):
                self._held.append(bounds)
            elif not _box_rules.straddles(rectangle, bounds, self._clearance):
                self._others.append(bounds)

        # last, so a failure above can't leave a gesture open
        canvas.mainframe.project.begin_gesture()

    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:  # NOQA -- the camera gives an absolute position
        """
        Take the dragged corner to the pointer.

        :param delta: Not used.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        ptables = self.canvas.mainframe.project.ptables
        row = self.target.db_obj
        world = self._world_xz(mouse_pos)
        x, z = _traces.clamp(float(world.x), float(world.z), _traces.housing_box(ptables, row.housing_id))

        fx, fz = self._fixed

        # the corner stays on its own side of the fixed one
        if self._corner[0] > fx:
            x = max(x, fx + MIN_BOX_WIDTH)
        else:
            x = min(x, fx - MIN_BOX_WIDTH)

        if self._corner[1] > fz:
            z = max(z, fz + MIN_BOX_HEIGHT)
        else:
            z = min(z, fz - MIN_BOX_HEIGHT)

        # no smaller than what is inside needs
        for bounds in self._held:
            if self._corner[0] > fx:
                x = max(x, bounds[2] + self._clearance)
            else:
                x = min(x, bounds[0] - self._clearance)

            if self._corner[1] > fz:
                z = max(z, bounds[3] + self._clearance)
            else:
                z = min(z, bounds[1] - self._clearance)

        rectangle = (min(fx, x), min(fz, z), max(fx, x), max(fz, z))

        # and its border may not come to lie across a symbol outside it
        if any(_box_rules.straddles(rectangle, bounds, self._clearance) for bounds in self._others):
            return

        _traces.move_point(ptables, row.start_position2d_id, fx, fz)
        _traces.move_point(ptables, row.stop_position2d_id, x, z)

    @_check_types.do
    def delete(self) -> None:
        """
        Finish the drag.
        """

        self.canvas.mainframe.project.end_gesture()


class HousingResize(_editor_schematic.DragHandlerSchematic):
    """
    Drag of a housing's edge, or of two at a corner. Nothing in the housing moves.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_objects.ObjectBase",
                 edges: tuple[bool, bool, bool], mouse_pos: _point.Point):
        """
        Arm the drag.

        :param canvas: The schematic canvas window.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas_window.CanvasWindow`

        :param target: The housing object.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param edges: Whether the right, top and bottom edge are being dragged.
        :type edges: tuple[bool, bool, bool]

        :param mouse_pos: Where the press was.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        super().__init__(canvas, target)

        view = target.objschematic

        self._edges = edges
        self._grow = view.grow
        self._start = self._local(mouse_pos)

        # nothing in the housing changes during the drag, so this is read once
        self._limits = view.content_limits()

        # last, so a failure above can't leave a gesture open
        canvas.mainframe.project.begin_gesture()

    @_check_types.do
    def _local(self, mouse_pos: _point.Point) -> tuple[float, float]:
        """
        Where the pointer is as the unturned housing sees it.

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: Local x and z.
        :rtype: tuple[float, float]
        """

        world = self._world_xz(mouse_pos)
        return self.target.objschematic.to_local(float(world.x), float(world.z))

    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:  # NOQA -- the camera gives an absolute position
        """
        Move the held edges with the pointer, no further in than allowed.

        :param delta: Not used.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        x, z = self._local(mouse_pos)
        dx, dz = x - self._start[0], z - self._start[1]

        # the top edge grows towards negative z
        wanted = (self._grow[0] + dx, self._grow[1] - dz, self._grow[2] + dz)

        self.target.objschematic.resize(tuple(
            max(limit, value) if held else now
            for held, value, limit, now in zip(self._edges, wanted, self._limits, self._grow)))

    @_check_types.do
    def delete(self) -> None:
        """
        Finish the drag.
        """

        self.canvas.mainframe.project.end_gesture()

