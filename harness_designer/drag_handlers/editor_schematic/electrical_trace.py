# © 2025-2026 Kevin G. Schlosser

"""
Dragging a trace.

A segment between two waypoints moves sideways on its own
(:class:`ElectricalTraceSegment`). The segments at the start and the stop only
move when the drag starts on the trace's very end (:class:`ElectricalTraceEnd`),
which disconnects that end from whatever it was on.
"""

from typing import TYPE_CHECKING

from .. import editor_schematic as _editor_schematic
from ...geometry import point as _point
from ...handlers import electrical_trace_handler as _traces
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_schematic import canvas_window as _canvas_window
    from ... import objects as _objects


class ElectricalTraceSegment(_editor_schematic.DragHandlerSchematic):
    """
    Drag of a segment between two waypoints.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_objects.ObjectBase",
                 segment: int | None):
        """
        Arm the drag.

        :param canvas: The schematic canvas window.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas_window.CanvasWindow`

        :param target: The trace object.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param segment: Segment to move, or ``None`` for one that may not be moved:
                        the drag then does nothing.
        :type segment: int | None
        """

        super().__init__(canvas, target)

        self._segment = segment
        self._horizontal = False
        self._moved = False

        # last, so a failure above can't leave a gesture open
        canvas.mainframe.project.begin_gesture()

    @_check_types.do
    def _prepare(self) -> None:
        """
        Give the piece waypoints of its own, so it can move and stay level or upright.

        An end that is connected stays where it is: a waypoint beside it follows the
        piece, and the step between the two keeps the connection. A loose end moves
        with its piece. A neighbour in line with the piece gets a second waypoint at
        the shared place, which stretches into the step between them.
        """

        ptables = self.canvas.mainframe.project.ptables
        trace = self.target.db_obj
        i = self._segment
        point_ids = trace.point_ids
        points = [_traces.point_xz(ptables, point_id) for point_id in point_ids]

        first = i == 0
        last = i == len(point_ids) - 2

        # a pin or terminal in the middle of a trace holds its pieces
        if ((not first and _traces.is_pinned(ptables, point_ids[i])) or
                (not last and _traces.is_pinned(ptables, point_ids[i + 1]))):
            self._segment = None
            return

        self._horizontal = _traces.same(points[i][1], points[i + 1][1])
        axis = 1 if self._horizontal else 0

        def connected(point_id: bytes) -> bool:
            return (_traces.is_pinned(ptables, point_id) or
                    _traces.is_shared(ptables, point_id, trace.db_id))

        # the far side first: a waypoint put there leaves the earlier numbers alone
        if last:
            if connected(point_ids[i + 1]):
                trace.add_waypoint(i, _traces.new_point(ptables, *points[i + 1]))

        elif _traces.same(points[i + 2][axis], points[i + 1][axis]):
            trace.add_waypoint(i + 1, _traces.new_point(ptables, *points[i + 1]))

        if first:
            if connected(point_ids[i]):
                trace.add_waypoint(0, _traces.new_point(ptables, *points[i]))
                self._segment = 1

        elif _traces.same(points[i - 1][axis], points[i][axis]):
            trace.add_waypoint(i - 1, _traces.new_point(ptables, *points[i]))
            self._segment = i + 1

    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:  # NOQA -- the camera gives an absolute position
        """
        Move the segment to the pointer.

        :param delta: Not used.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        if self._segment is None:
            return

        if not self._moved:
            self._prepare()

            if self._segment is None:
                return

            self._moved = True

        mainframe = self.canvas.mainframe
        ptables = mainframe.project.ptables
        trace = self.target.db_obj
        housing_id = trace.housing_id

        world = self._world_xz(mouse_pos)
        x, z = _traces.clamp(float(world.x), float(world.z), _traces.trace_box(ptables, housing_id))
        point_ids = trace.point_ids

        for point_id in point_ids[self._segment:self._segment + 2]:
            px, pz = _traces.point_xz(ptables, point_id)

            if self._horizontal:
                _traces.move_point(ptables, point_id, px, z)
            else:
                _traces.move_point(ptables, point_id, x, pz)

        # a branch on a moved waypoint bends to stay on it
        _traces.square_off_housing(ptables, housing_id, trace.db_id)
        mainframe.project.refresh_electrical_traces(housing_id)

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


class ElectricalTraceEnd(_editor_schematic.DragHandlerSchematic):
    """
    Drag of one end of a trace, taking the end segment with it.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_objects.ObjectBase",
                 at_start: bool):
        """
        Arm the drag.

        :param canvas: The schematic canvas window.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas_window.CanvasWindow`

        :param target: The trace object.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param at_start: ``True`` for the start, ``False`` for the stop.
        :type at_start: bool
        """

        super().__init__(canvas, target)

        self._at_start = at_start
        self._horizontal = False
        self._moved = False

        # last, so a failure above can't leave a gesture open
        canvas.mainframe.project.begin_gesture()

    @_check_types.do
    def _ends(self) -> tuple[bytes, bytes]:
        """
        The point being dragged and the one next to it.

        :returns: Two point row ids.
        :rtype: tuple[bytes, bytes]
        """

        point_ids = self.target.db_obj.point_ids

        if self._at_start:
            return point_ids[0], point_ids[1]

        return point_ids[-1], point_ids[-2]

    @_check_types.do
    def _set_end(self, point_id: bytes) -> None:
        """
        Put the dragged end on another point.

        :param point_id: The point's row id.
        :type point_id: bytes
        """

        if self._at_start:
            self.target.db_obj.start_position2d_id = point_id
        else:
            self.target.db_obj.stop_position2d_id = point_id

    @_check_types.do
    def _prepare(self) -> None:
        """
        Disconnect the end and give the end segment a waypoint that can follow it.
        """

        ptables = self.canvas.mainframe.project.ptables
        trace = self.target.db_obj
        end_id, next_id = self._ends()

        ex, ez = _traces.point_xz(ptables, end_id)
        nx, nz = _traces.point_xz(ptables, next_id)
        self._horizontal = _traces.same(ez, nz)

        if _traces.is_shared(ptables, end_id, trace.db_id):
            self._set_end(_traces.new_point(ptables, ex, ez))

        point_ids = trace.point_ids
        follows = len(point_ids) > 2 and not _traces.is_shared(ptables, next_id, trace.db_id)

        if follows:
            # a waypoint the trace runs straight through stays where it is
            beyond_id = point_ids[2] if self._at_start else point_ids[-3]
            bx, bz = _traces.point_xz(ptables, beyond_id)

            if self._horizontal:
                follows = not _traces.same(bz, nz)
            else:
                follows = not _traces.same(bx, nx)

        if not follows:
            segment = 0 if self._at_start else len(point_ids) - 2
            trace.add_waypoint(segment, _traces.new_point(ptables, nx, nz))

    @_check_types.do
    def _move(self, x: float, z: float) -> None:
        """
        Put the end at a position, with its segment still straight.

        :param x: X coordinate.
        :type x: float

        :param z: Z coordinate.
        :type z: float
        """

        ptables = self.canvas.mainframe.project.ptables
        end_id, next_id = self._ends()
        nx, nz = _traces.point_xz(ptables, next_id)

        _traces.move_point(ptables, end_id, x, z)

        if self._horizontal:
            _traces.move_point(ptables, next_id, nx, z)
        else:
            _traces.move_point(ptables, next_id, x, nz)

    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:  # NOQA -- the camera gives an absolute position
        """
        Move the end to the pointer, or onto what it would connect to there.

        :param delta: Not used.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        if not self._moved:
            self._prepare()
            self._moved = True

        mainframe = self.canvas.mainframe
        ptables = mainframe.project.ptables
        trace = self.target.db_obj
        housing_id = trace.housing_id

        world = self._world_xz(mouse_pos)
        x, z = _traces.clamp(float(world.x), float(world.z), _traces.trace_box(ptables, housing_id))
        found = _traces.find_target(ptables, housing_id, x, z, trace.db_id)

        if found is not None:
            x, z = found.x, found.z

        self._move(x, z)
        mainframe.project.refresh_electrical_traces(housing_id)

    @_check_types.do
    def delete(self) -> None:
        """
        Finish the drag, connecting the end to what it was left on.
        """

        try:
            if self._moved:
                self._connect()
        finally:
            self.canvas.mainframe.project.end_gesture()

    @_check_types.do
    def _connect(self) -> None:
        """
        Share the point of whatever the end was dropped on, then tidy.
        """

        mainframe = self.canvas.mainframe
        ptables = mainframe.project.ptables
        trace = self.target.db_obj
        end_id = self._ends()[0]

        x, z = _traces.point_xz(ptables, end_id)
        found = _traces.find_target(ptables, trace.housing_id, x, z, trace.db_id)

        if found is not None:
            self._set_end(_traces.connect(ptables, found))
            _traces.drop_point(ptables, end_id)

        _traces.join(ptables, trace)
        _traces.tidy(mainframe, trace.housing_id)
