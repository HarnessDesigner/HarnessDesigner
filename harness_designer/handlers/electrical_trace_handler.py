# © 2025-2026 Kevin G. Schlosser

"""
The editing rules of the schematic traces.

A trace runs from a start point through waypoints to a stop point, in horizontal
and vertical segments. Whatever shares one of its ``pjt_points2d`` rows is
connected to it: a symbol pin, a housing terminal or another trace.
"""

from typing import TYPE_CHECKING

import math

from ..geometry import point as _point
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database import project_db as _project_db
    from ..database.project_db import pjt_electrical_trace as _pjt_trace


# How close, in schematic units, the pointer has to be to something to take it.
SNAP = 3.0

# Coordinates closer than this are the same.
_TOLERANCE = 1e-6


class Target:
    """
    Something a trace can connect to under the pointer.

    :attr:`point_id` is the point to share. It is ``None`` on the middle of a
    segment of :attr:`trace`, where a waypoint has to be made first.
    """

    @_check_types.do
    def __init__(self, x: float, z: float, point_id: bytes | None = None,
                 trace: "_pjt_trace.PJTElectricalTrace | None" = None, segment: int = 0):
        """
        Keep what was found.

        :param x: X coordinate to connect at.
        :type x: float

        :param z: Z coordinate to connect at.
        :type z: float

        :param point_id: Existing point to share.
        :type point_id: bytes | None

        :param trace: Trace whose segment was hit.
        :type trace: :class:`~harness_designer.database.project_db.pjt_electrical_trace.PJTElectricalTrace` | None

        :param segment: Segment of *trace* that was hit.
        :type segment: int
        """

        self.x = x
        self.z = z
        self.point_id = point_id
        self.trace = trace
        self.segment = segment


@_check_types.do
def same(a: float, b: float) -> bool:
    """
    Whether two coordinates are the same.

    :param a: First coordinate.
    :type a: float

    :param b: Second coordinate.
    :type b: float

    :returns: ``True`` when they are.
    :rtype: bool
    """

    return abs(a - b) < _TOLERANCE


@_check_types.do
def clamp(x: float, z: float, box: tuple[float, float, float, float]) -> tuple[float, float]:
    """
    Keep a position inside a box.

    :param x: X coordinate.
    :type x: float

    :param z: Z coordinate.
    :type z: float

    :param box: Lowest x, lowest z, highest x, highest z.
    :type box: tuple[float, float, float, float]

    :returns: The position inside the box.
    :rtype: tuple[float, float]
    """

    return min(max(x, box[0]), box[2]), min(max(z, box[1]), box[3])


@_check_types.do
def housing_box(ptables: "_project_db.PJTTables", housing_id: bytes) -> tuple[float, float, float, float]:
    """
    The box in the schematic that a housing's symbols and traces stay inside.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param housing_id: The project housing's row id.
    :type housing_id: bytes

    :returns: Lowest x, lowest z, highest x, highest z.
    :rtype: tuple[float, float, float, float]
    """

    return ptables.pjt_housings_table[housing_id].get_object().objschematic.get_bounds()


@_check_types.do
def terminal_points(ptables: "_project_db.PJTTables", housing_id: bytes) -> list[bytes]:
    """
    The points a trace can connect to on a housing's terminals.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param housing_id: The project housing's row id.
    :type housing_id: bytes

    :returns: Point row ids of the terminals the schematic has drawn.
    :rtype: list[bytes]
    """

    point_ids = []
    for cavity in ptables.pjt_housings_table[housing_id].cavities:
        terminal = cavity.terminal

        if terminal is not None and terminal.trace_position2d_id_raw is not None:
            point_ids.append(terminal.trace_position2d_id_raw)

    return point_ids


@_check_types.do
def trace_box(ptables: "_project_db.PJTTables", housing_id: bytes) -> tuple[float, float, float, float]:
    """
    The box a trace stays inside: the housing's, reaching out to its terminals' stubs.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param housing_id: The project housing's row id.
    :type housing_id: bytes

    :returns: Lowest x, lowest z, highest x, highest z.
    :rtype: tuple[float, float, float, float]
    """

    min_x, min_z, max_x, max_z = housing_box(ptables, housing_id)

    for point_id in terminal_points(ptables, housing_id):
        x, z = point_xz(ptables, point_id)
        min_x, min_z, max_x, max_z = min(min_x, x), min(min_z, z), max(max_x, x), max(max_z, z)

    return min_x, min_z, max_x, max_z


@_check_types.do
def point_xz(ptables: "_project_db.PJTTables", point_id: bytes) -> tuple[float, float]:
    """
    Where a point is.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param point_id: The point's row id.
    :type point_id: bytes

    :returns: x, z.
    :rtype: tuple[float, float]
    """

    point = ptables.pjt_points2d_table[point_id].point
    return float(point.x), float(point.z)


@_check_types.do
def move_point(ptables: "_project_db.PJTTables", point_id: bytes, x: float, z: float) -> None:
    """
    Move a point, in one write.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param point_id: The point's row id.
    :type point_id: bytes

    :param x: New x.
    :type x: float

    :param z: New z.
    :type z: float
    """

    # Held until the move is made: the point only holds its row weakly, and it is
    # the row that writes the move to the database.
    row = ptables.pjt_points2d_table[point_id]
    point = row.point

    if same(float(point.x), x) and same(float(point.z), z):
        return

    point += _point.Point(x - float(point.x), 0.0, z - float(point.z))


@_check_types.do
def new_point(ptables: "_project_db.PJTTables", x: float, z: float) -> bytes:
    """
    Make a point.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param x: X coordinate.
    :type x: float

    :param z: Z coordinate.
    :type z: float

    :returns: Its row id.
    :rtype: bytes
    """

    return ptables.pjt_points2d_table.insert(x, 0.0, z).db_id


@_check_types.do
def drop_point(ptables: "_project_db.PJTTables", point_id: bytes) -> None:
    """
    Delete a point row, unless something still uses it.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param point_id: The point's row id.
    :type point_id: bytes
    """

    ptables.pjt_points2d_table[point_id].delete()


@_check_types.do
def is_pinned(ptables: "_project_db.PJTTables", point_id: bytes) -> bool:
    """
    Whether a point belongs to a symbol pin or a terminal, so a trace may not move it.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param point_id: The point's row id.
    :type point_id: bytes

    :returns: ``True`` for a pin's or a terminal's point.
    :rtype: bool
    """

    if ptables.pjt_electrical_symbol_pins_table.select('id', point2d_id=point_id):
        return True

    return bool(ptables.pjt_terminals_table.select(
        'id', OR=True, point2d_id=point_id, wire_point2d_id=point_id, trace_point2d_id=point_id))


@_check_types.do
def is_shared(ptables: "_project_db.PJTTables", point_id: bytes, trace_id: bytes) -> bool:
    """
    Whether anything other than one trace uses a point.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param point_id: The point's row id.
    :type point_id: bytes

    :param trace_id: The trace to leave out.
    :type trace_id: bytes

    :returns: ``True`` for a pin, a terminal or another trace.
    :rtype: bool
    """

    if is_pinned(ptables, point_id):
        return True

    for row in ptables.pjt_electrical_trace_paths_table.select('trace_id', point2d_id=point_id):
        if row[0] != trace_id:
            return True

    for row in ptables.pjt_electrical_traces_table.select(
            'id', OR=True, start_point2d_id=point_id, stop_point2d_id=point_id):
        if row[0] != trace_id:
            return True

    return False


@_check_types.do
def nearest_on_trace(ptables: "_project_db.PJTTables", trace: "_pjt_trace.PJTElectricalTrace",
                     x: float, z: float) -> tuple[float, float, float, int]:
    """
    The place on a trace closest to a position.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param trace: The trace.
    :type trace: :class:`~harness_designer.database.project_db.pjt_electrical_trace.PJTElectricalTrace`

    :param x: X coordinate.
    :type x: float

    :param z: Z coordinate.
    :type z: float

    :returns: The distance, the x and z of the place and its segment.
    :rtype: tuple[float, float, float, int]
    """

    points = [point_xz(ptables, point_id) for point_id in trace.point_ids]
    best = None

    for i, ((x1, z1), (x2, z2)) in enumerate(zip(points, points[1:])):
        # a slanted pair is drawn as a horizontal piece and then a vertical one
        for ax, az, bx, bz in ((x1, z1, x2, z1), (x2, z1, x2, z2)):
            px = min(max(x, min(ax, bx)), max(ax, bx))
            pz = min(max(z, min(az, bz)), max(az, bz))
            distance = math.hypot(px - x, pz - z)

            if best is None or distance < best[0]:
                best = (distance, px, pz, i)

    return best


@_check_types.do
def find_target(ptables: "_project_db.PJTTables", housing_id: bytes, x: float, z: float,
                exclude_trace_id: bytes | None = None) -> Target | None:
    """
    What a trace would connect to at a position: a pin, then a terminal, then a
    point of a trace, then the middle of a trace.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param housing_id: The housing to look in.
    :type housing_id: bytes

    :param x: X coordinate.
    :type x: float

    :param z: Z coordinate.
    :type z: float

    :param exclude_trace_id: The trace being edited.
    :type exclude_trace_id: bytes | None

    :returns: The closest thing within :data:`SNAP`, or ``None``.
    :rtype: :class:`Target` | None
    """

    pins = []
    for symbol in ptables.pjt_electrical_symbols_table.for_housing(housing_id):
        pins.extend(pin.position2d_id for pin in symbol.pins)

    terminals = terminal_points(ptables, housing_id)

    traces = [trace for trace in ptables.pjt_electrical_traces_table.for_housing(housing_id)
              if trace.db_id != exclude_trace_id]

    trace_points = []
    for trace in traces:
        trace_points.extend(trace.point_ids)

    for point_ids in (pins, terminals, trace_points):
        found = None

        for point_id in point_ids:
            px, pz = point_xz(ptables, point_id)
            distance = math.hypot(px - x, pz - z)

            if distance <= SNAP and (found is None or distance < found[0]):
                found = (distance, Target(px, pz, point_id))

        if found is not None:
            return found[1]

    found = None

    for trace in traces:
        distance, px, pz, segment = nearest_on_trace(ptables, trace, x, z)

        if distance <= SNAP and (found is None or distance < found[0]):
            found = (distance, Target(px, pz, None, trace, segment))

    if found is None:
        return None

    return found[1]


@_check_types.do
def connect(ptables: "_project_db.PJTTables", target: Target) -> bytes:
    """
    The point to use to connect to a target.

    The middle of a trace gets a waypoint, which is where that trace splits.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param target: What to connect to.
    :type target: :class:`Target`

    :returns: Point row id.
    :rtype: bytes
    """

    if target.point_id is not None:
        return target.point_id

    point_id = new_point(ptables, target.x, target.z)
    target.trace.add_waypoint(target.segment, point_id)
    return point_id


@_check_types.do
def square_off(ptables: "_project_db.PJTTables", trace: "_pjt_trace.PJTElectricalTrace") -> None:
    """
    Make every segment of a trace horizontal or vertical again after a point moved.

    The waypoint next to a moved end follows it; where no waypoint can, a new one
    makes a bend.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param trace: The trace.
    :type trace: :class:`~harness_designer.database.project_db.pjt_electrical_trace.PJTElectricalTrace`
    """

    i = 0

    while True:
        point_ids = trace.point_ids
        last = len(point_ids) - 1

        if i >= last:
            return

        ax, az = point_xz(ptables, point_ids[i])
        bx, bz = point_xz(ptables, point_ids[i + 1])

        if same(ax, bx) or same(az, bz):
            i += 1
            continue

        # (waypoint, moved end, the point on the waypoint's other side)
        if i + 1 == last and i > 0:
            waypoint, end, other = i, i + 1, i - 1
        elif i == 0 and last > 1:
            waypoint, end, other = 1, 0, 2
        else:
            waypoint = None

        if waypoint is not None and not is_shared(ptables, point_ids[waypoint], trace.db_id):
            wx, wz = point_xz(ptables, point_ids[waypoint])
            ex, ez = point_xz(ptables, point_ids[end])
            ox, oz = point_xz(ptables, point_ids[other])

            if same(ox, wx) and not same(oz, wz):
                move_point(ptables, point_ids[waypoint], wx, ez)
                i += 1
                continue

            if same(oz, wz) and not same(ox, wx):
                move_point(ptables, point_ids[waypoint], ex, wz)
                i += 1
                continue

        trace.add_waypoint(i, new_point(ptables, bx, az))


@_check_types.do
def square_off_housing(ptables: "_project_db.PJTTables", housing_id: bytes,
                       exclude_trace_id: bytes | None = None) -> None:
    """
    :func:`square_off` every trace of a housing.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param housing_id: The project housing's row id.
    :type housing_id: bytes

    :param exclude_trace_id: A trace to leave alone.
    :type exclude_trace_id: bytes | None
    """

    for trace in ptables.pjt_electrical_traces_table.for_housing(housing_id):
        if trace.db_id != exclude_trace_id:
            square_off(ptables, trace)


@_check_types.do
def delete_trace(trace: "_pjt_trace.PJTElectricalTrace") -> None:
    """
    Delete a trace, from the screen too when it is on it.

    :param trace: The trace.
    :type trace: :class:`~harness_designer.database.project_db.pjt_electrical_trace.PJTElectricalTrace`
    """

    obj = trace.get_object()

    if obj is None:
        trace.delete()
    else:
        obj.delete()


@_check_types.do
def tidy(mainframe: "_ui.MainFrame", housing_id: bytes) -> None:
    """
    Remove what an edit left behind and draw the housing's traces again.

    Waypoints that neither bend a trace nor connect anything go, and so do traces
    of no length.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param housing_id: The project housing's row id.
    :type housing_id: bytes
    """

    ptables = mainframe.project.ptables
    table = ptables.pjt_electrical_traces_table

    for trace in table.for_housing(housing_id):
        trace.remove_redundant_waypoints()

    for trace in table.for_housing(housing_id):
        points = [point_xz(ptables, point_id) for point_id in trace.point_ids]

        if all(same(x, points[0][0]) and same(z, points[0][1]) for x, z in points):
            delete_trace(trace)

    # a split that lost its branch is an ordinary waypoint now
    for trace in table.for_housing(housing_id):
        trace.remove_redundant_waypoints()

    mainframe.project.refresh_electrical_traces(housing_id)


@_check_types.do
def join(ptables: "_project_db.PJTTables", trace: "_pjt_trace.PJTElectricalTrace") -> None:
    """
    Make one trace of a trace and any other that only continues it from an end.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param trace: The trace that was just drawn or moved; it is the one kept.
    :type trace: :class:`~harness_designer.database.project_db.pjt_electrical_trace.PJTElectricalTrace`
    """

    for at_start in (True, False):
        point_ids = trace.point_ids
        point_id = point_ids[0] if at_start else point_ids[-1]

        others = [other for other in ptables.pjt_electrical_traces_table.for_housing(trace.housing_id)
                  if other.db_id != trace.db_id and
                  point_id in (other.start_position2d_id, other.stop_position2d_id)]

        if len(others) != 1 or is_pinned(ptables, point_id):
            continue

        if ptables.pjt_electrical_trace_paths_table.select('id', point2d_id=point_id):
            continue

        other_ids = others[0].point_ids

        if at_start:
            if other_ids[0] == point_id:
                other_ids.reverse()

            merged = other_ids + point_ids[1:]
        else:
            if other_ids[-1] == point_id:
                other_ids.reverse()

            merged = point_ids + other_ids[1:]

        delete_trace(others[0])

        for waypoint in trace.waypoints:
            waypoint.delete()

        trace.start_position2d_id = merged[0]
        trace.stop_position2d_id = merged[-1]

        for idx, waypoint_id in enumerate(merged[1:-1]):
            ptables.pjt_electrical_trace_paths_table.insert(
                trace_id=trace.db_id, idx=idx, point2d_id=waypoint_id)


@_check_types.do
def _trace_points(ptables: "_project_db.PJTTables", housing_id: bytes) -> list[bytes]:
    """
    The points of a housing's traces that nothing else moves.

    Pin points move with their symbol and terminal points with their housing.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param housing_id: The project housing's row id.
    :type housing_id: bytes

    :returns: Point row ids, each once.
    :rtype: list[bytes]
    """

    point_ids = {}
    for trace in ptables.pjt_electrical_traces_table.for_housing(housing_id):
        point_ids.update(dict.fromkeys(trace.point_ids))

    return [point_id for point_id in point_ids if not is_pinned(ptables, point_id)]


@_check_types.do
def _shape_points(ptables: "_project_db.PJTTables", housing_id: bytes) -> list[bytes]:
    """
    The points of a housing's boxes and lines.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param housing_id: The project housing's row id.
    :type housing_id: bytes

    :returns: Point row ids.
    :rtype: list[bytes]
    """

    point_ids = []
    for shape in ptables.pjt_electrical_shapes_table.for_housing(housing_id):
        point_ids.extend((shape.start_position2d_id, shape.stop_position2d_id))

    return point_ids


@_check_types.do
def content_points(ptables: "_project_db.PJTTables", housing_id: bytes) -> list[tuple[float, float]]:
    """
    The outermost positions of what has been drawn in a housing: symbols, traces, boxes and lines.

    :param ptables: The project tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param housing_id: The project housing's row id.
    :type housing_id: bytes

    :returns: x, z positions.
    :rtype: list[tuple[float, float]]
    """

    # a trace's end on a terminal is the housing's own: the cavities already have their room
    terminals = set(terminal_points(ptables, housing_id))
    points = [point_xz(ptables, point_id)
              for point_id in _trace_points(ptables, housing_id) + _shape_points(ptables, housing_id)
              if point_id not in terminals]

    for symbol in ptables.pjt_electrical_symbols_table.for_housing(housing_id):
        min_x, min_z, max_x, max_z = symbol.get_object().objschematic.get_bounds()
        points.extend(((min_x, min_z), (max_x, max_z)))

    return points


@_check_types.do
def carry_move(mainframe: "_ui.MainFrame", housing_id: bytes, dx: float, dz: float) -> None:
    """
    Move a housing's symbols, traces, boxes and lines along with the housing.

    The housing has already moved, its terminals with it.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param housing_id: The project housing's row id.
    :type housing_id: bytes

    :param dx: How far the housing moved in x.
    :type dx: float

    :param dz: How far the housing moved in z.
    :type dz: float
    """

    ptables = mainframe.project.ptables
    symbols = ptables.pjt_electrical_symbols_table.for_housing(housing_id)
    point_ids = _trace_points(ptables, housing_id) + _shape_points(ptables, housing_id)

    if not symbols and not point_ids:
        return

    mainframe.project.begin_gesture()
    try:
        for point_id in point_ids:
            x, z = point_xz(ptables, point_id)
            move_point(ptables, point_id, x + dx, z + dz)

        for symbol in symbols:
            # asking the symbol for its point is what makes its pins follow it
            point = symbol.position2d
            point += _point.Point(dx, 0.0, dz)

        mainframe.project.refresh_electrical_traces(housing_id)
    finally:
        mainframe.project.end_gesture()


@_check_types.do
def carry_turn(mainframe: "_ui.MainFrame", housing_id: bytes, centre_x: float, centre_z: float,
               cos: int, sin: int) -> None:
    """
    Turn a housing's symbols, traces, boxes and lines along with the housing.

    The housing has already turned, its terminals with it. The turn is a multiple
    of 90 degrees, given as where it takes the x axis, so that positions stay exact.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param housing_id: The project housing's row id.
    :type housing_id: bytes

    :param centre_x: X coordinate of the housing.
    :type centre_x: float

    :param centre_z: Z coordinate of the housing.
    :type centre_z: float

    :param cos: X of the turned x axis: -1, 0 or 1.
    :type cos: int

    :param sin: Z of the turned x axis: -1, 0 or 1.
    :type sin: int
    """

    ptables = mainframe.project.ptables
    symbols = ptables.pjt_electrical_symbols_table.for_housing(housing_id)
    point_ids = _trace_points(ptables, housing_id) + _shape_points(ptables, housing_id)

    if not symbols and not point_ids:
        return

    def turned(x: float, z: float) -> tuple[float, float]:
        x -= centre_x
        z -= centre_z
        return centre_x + cos * x - sin * z, centre_z + sin * x + cos * z

    degrees = math.degrees(math.atan2(-sin, cos))

    mainframe.project.begin_gesture()
    try:
        for point_id in point_ids:
            move_point(ptables, point_id, *turned(*point_xz(ptables, point_id)))

        for symbol in symbols:
            point = symbol.position2d
            x, z = turned(float(point.x), float(point.z))
            point += _point.Point(x - float(point.x), 0.0, z - float(point.z))

            angle = symbol.angle2d
            y = angle.y + degrees

            if y > 180.0:
                y -= 360.0
            elif y < -180.0:
                y += 360.0

            angle.y = y

        # a terminal is not always where a plain turn would put it (see 180 degrees)
        square_off_housing(ptables, housing_id)
        tidy(mainframe, housing_id)
    finally:
        mainframe.project.end_gesture()
