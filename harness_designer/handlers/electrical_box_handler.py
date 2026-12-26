# © 2025-2026 Kevin G. Schlosser

"""
The rules of the schematic's boxes: what is inside one, where a symbol may lie, and
what a box carries with it when it moves.

A box holds whatever is completely inside it. A symbol may never lie across a
box's edge: it is wholly inside a box or wholly outside it.

A rectangle here is (lowest x, lowest z, highest x, highest z).
"""

from typing import TYPE_CHECKING

from . import electrical_trace_handler as _traces
from ..geometry import point as _point
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database import project_db as _project_db


# schematic units in one step of a border's width, see electrical_shape.WIDTH_UNIT
_WIDTH_UNIT = 0.1

_KIND_BOX = 1

_TOLERANCE = 1e-4

_Rect = tuple[float, float, float, float]


@_check_types.do
def contains(outer: _Rect, inner: _Rect) -> bool:
    """
    Whether one rectangle is completely inside another.

    :param outer: The holding rectangle.
    :type outer: tuple[float, float, float, float]

    :param inner: The held rectangle.
    :type inner: tuple[float, float, float, float]

    :returns: ``True`` when no part of *inner* is outside *outer*.
    :rtype: bool
    """

    return (inner[0] >= outer[0] - _TOLERANCE and inner[1] >= outer[1] - _TOLERANCE and
            inner[2] <= outer[2] + _TOLERANCE and inner[3] <= outer[3] + _TOLERANCE)


@_check_types.do
def straddles(box: _Rect, item: _Rect, clearance: float) -> bool:
    """
    Whether an item lies across a box's border.

    :param box: The box.
    :type box: tuple[float, float, float, float]

    :param item: The item.
    :type item: tuple[float, float, float, float]

    :param clearance: How far the item has to stay from the middle of the border.
    :type clearance: float

    :returns: ``True`` when the item is neither wholly inside nor wholly outside.
    :rtype: bool
    """

    reach = clearance - _TOLERANCE

    outside = (item[2] <= box[0] - reach or item[0] >= box[2] + reach or
               item[3] <= box[1] - reach or item[1] >= box[3] + reach)

    if outside:
        return False

    return not contains((box[0] + clearance, box[1] + clearance,
                         box[2] - clearance, box[3] - clearance), item)


@_check_types.do
def nearest_clear(x: float, z: float, half_x: float, half_z: float, room: _Rect,
                  boxes: list) -> tuple[float, float] | None:
    """
    The position nearest a wanted one where a symbol lies across no box border.

    :param x: X wanted for the middle.
    :type x: float

    :param z: Z wanted for the middle.
    :type z: float

    :param half_x: Half the symbol's width.
    :type half_x: float

    :param half_z: Half the symbol's height.
    :type half_z: float

    :param room: The rectangle the symbol has to stay in.
    :type room: tuple[float, float, float, float]

    :param boxes: ``(rectangle, clearance)`` of each box.
    :type boxes: list

    :returns: X and z, or ``None`` when there is no such position.
    :rtype: tuple[float, float] | None
    """

    def clear(cx: float, cz: float) -> bool:
        item = (cx - half_x, cz - half_z, cx + half_x, cz + half_z)
        return not any(straddles(box, item, clearance) for box, clearance in boxes)

    if clear(x, z):
        return x, z

    # the nearest clear place is at the wanted x or z, or against a border
    xs, zs = {x}, {z}

    for box, clearance in boxes:
        for edge, half, values in ((box[0], half_x, xs), (box[2], half_x, xs),
                                   (box[1], half_z, zs), (box[3], half_z, zs)):
            values.update((edge - half - clearance, edge + half + clearance))

    xs = [value for value in xs if room[0] + half_x <= value + _TOLERANCE and value - _TOLERANCE <= room[2] - half_x]
    zs = [value for value in zs if room[1] + half_z <= value + _TOLERANCE and value - _TOLERANCE <= room[3] - half_z]
    places = sorted(((cx, cz) for cx in xs for cz in zs),
                    key=lambda place: (place[0] - x) ** 2 + (place[1] - z) ** 2)

    for place in places:
        if clear(*place):
            return place

    return None


@_check_types.do
def box_rectangle(ptables: "_project_db.PJTTables", row: object) -> _Rect:
    """
    The rectangle of a box or line.

    :param ptables: The project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param row: The shape's database row.
    :type row: :class:`~harness_designer.database.project_db.pjt_electrical_shape.PJTElectricalShape`

    :returns: The rectangle between its two points.
    :rtype: tuple[float, float, float, float]
    """

    x1, z1 = _traces.point_xz(ptables, row.start_position2d_id)
    x2, z2 = _traces.point_xz(ptables, row.stop_position2d_id)
    return min(x1, x2), min(z1, z2), max(x1, x2), max(z1, z2)


@_check_types.do
def boxes_of(ptables: "_project_db.PJTTables", housing_id: bytes) -> list:
    """
    The boxes of a housing.

    :param ptables: The project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param housing_id: The project housing's row id.
    :type housing_id: bytes

    :returns: ``(row, rectangle, clearance)`` of each box.
    :rtype: list
    """

    return [(row, box_rectangle(ptables, row), row.width * _WIDTH_UNIT / 2.0)
            for row in ptables.pjt_electrical_shapes_table.for_housing(housing_id) if row.kind == _KIND_BOX]


class BoxContents:
    """
    What a box holds as a move of it begins, and how it is moved.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame", row: object):
        """
        Note everything completely inside a box.

        :param mainframe: The main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param row: The box's database row.
        :type row: :class:`~harness_designer.database.project_db.pjt_electrical_shape.PJTElectricalShape`
        """

        ptables = mainframe.project.ptables
        self.mainframe = mainframe
        self.housing_id = row.housing_id
        self.rectangle = box_rectangle(ptables, row)

        # point id -> where it was; a point shared by two things moves once
        self.points: dict[bytes, tuple[float, float]] = {}
        # (the point of a symbol or note, where it was)
        self.symbols: list = []
        self.notes: list = []
        # (rectangle, clearance, whether it moves) of each box
        self.boxes: list = []
        # (rectangle, whether it moves) of each symbol
        self.symbol_rectangles: list = []

        for shape in ptables.pjt_electrical_shapes_table.for_housing(self.housing_id):
            rectangle = box_rectangle(ptables, shape)
            held = shape.db_id == row.db_id or contains(self.rectangle, rectangle)

            if shape.kind == _KIND_BOX:
                self.boxes.append((rectangle, shape.width * _WIDTH_UNIT / 2.0, held))

            if held:
                for point_id in (shape.start_position2d_id, shape.stop_position2d_id):
                    self.points[point_id] = _traces.point_xz(ptables, point_id)

        for symbol in ptables.pjt_electrical_symbols_table.for_housing(self.housing_id):
            rectangle = symbol.get_object().objschematic.get_bounds()
            held = contains(self.rectangle, rectangle)
            self.symbol_rectangles.append((rectangle, held))

            if held:
                point = symbol.position2d
                self.symbols.append((point, float(point.x), float(point.z)))

        # a trace all inside goes as it is; any other is only pulled by the symbols that move
        for trace in ptables.pjt_electrical_traces_table.for_housing(self.housing_id):
            places = {point_id: _traces.point_xz(ptables, point_id) for point_id in trace.point_ids}

            if all(contains(self.rectangle, (x, z, x, z)) for x, z in places.values()):
                self.points.update((point_id, place) for point_id, place in places.items()
                                   if not _traces.is_pinned(ptables, point_id))

        for note in mainframe.project.notes:
            view = note.objschematic

            if view is None or note.db_obj.position2d_id is None:
                continue

            if contains(self.rectangle, view.get_bounds()):
                point_id = note.db_obj.position2d_id
                self.notes.append((point_id, *_traces.point_xz(ptables, point_id)))

    @_check_types.do
    def allows(self, dx: float, dz: float) -> bool:
        """
        Whether moving this far leaves every symbol clear of every box border.

        :param dx: How far along x from where it began.
        :type dx: float

        :param dz: How far along z from where it began.
        :type dz: float

        :returns: ``True`` when it does.
        :rtype: bool
        """

        for box, clearance, box_moves in self.boxes:
            for item, item_moves in self.symbol_rectangles:
                # two that move together stay as they were, and one already across stays allowed
                if box_moves == item_moves or straddles(box, item, clearance):
                    continue

                if box_moves:
                    box_at = (box[0] + dx, box[1] + dz, box[2] + dx, box[3] + dz)
                    item_at = item
                else:
                    box_at = box
                    item_at = (item[0] + dx, item[1] + dz, item[2] + dx, item[3] + dz)

                if straddles(box_at, item_at, clearance):
                    return False

        return True

    @_check_types.do
    def move(self, dx: float, dz: float) -> None:
        """
        Put the box and what it holds this far from where they began.

        :param dx: How far along x.
        :type dx: float

        :param dz: How far along z.
        :type dz: float
        """

        ptables = self.mainframe.project.ptables

        for point_id, (x, z) in self.points.items():
            _traces.move_point(ptables, point_id, x + dx, z + dz)

        for point, x, z in self.symbols:
            # the symbol's own point, so that its pins follow
            point += _point.Point(x + dx - float(point.x), 0.0, z + dz - float(point.z))

        for point_id, x, z in self.notes:
            _traces.move_point(ptables, point_id, x + dx, z + dz)

        _traces.square_off_housing(ptables, self.housing_id)
        self.mainframe.project.refresh_electrical_traces(self.housing_id)
