# © 2025-2026 Kevin G. Schlosser

"""
The traces of the schematic (``pjt_electrical_traces``).

A trace is a line of horizontal and vertical segments inside a housing's box. It
runs from a start point through its waypoints (``pjt_electrical_trace_paths``) to
a stop point. Whatever uses the same point is connected: a symbol pin, a housing
terminal or another trace. Traces that only cross share no point.
"""

import weakref
from typing import TYPE_CHECKING, Iterable as _Iterable

from .pjt_bases import PJTEntryBase, PJTTableBase
from .mixins import HousingMixin, StartStopPosition2DMixin
from ... import check_types as _check_types
from ...crash_dump import capturable


if TYPE_CHECKING:
    from ...objects import electrical_trace as _electrical_trace_obj
    from . import pjt_electrical_trace_path as _pjt_trace_path


# Coordinates closer than this are the same.
_TOLERANCE = 1e-6


class PJTElectricalTracesTable(PJTTableBase):
    """
    Table of the traces of the project (``pjt_electrical_traces``).
    """

    __table_name__ = 'pjt_electrical_traces'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is out of step with its schema.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import electrical_traces

        return electrical_traces.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_electrical_traces`` table in the database.
        """

        from ..create_database import electrical_traces

        electrical_traces.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the existing table's fields up to the current schema.
        """

        from ..create_database import electrical_traces

        electrical_traces.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTElectricalTrace"]:
        """
        Iterate over the traces of the open project.

        :returns: Yields one :class:`PJTElectricalTrace` per row.
        :rtype: Iterable[PJTElectricalTrace]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTElectricalTrace(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTElectricalTrace":
        """
        Return the trace with the given database id.

        :param item: Row id to look up. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`PJTElectricalTrace`

        :raises IndexError: There is no row with that id.
        :raises KeyError: *item* is a ``str``.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTElectricalTrace or item in self:
                return PJTElectricalTrace(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def for_housing(self, housing_id: bytes) -> list["PJTElectricalTrace"]:
        """
        Return the traces in one housing's box.

        :param housing_id: The project housing's row id.
        :type housing_id: bytes

        :returns: The rows.
        :rtype: list[PJTElectricalTrace]
        """

        return [PJTElectricalTrace(self, row[0]) for row in self.select('id', housing_id=housing_id)]

    @_check_types.do
    def insert(self, housing_id: bytes, start_point2d_id: bytes, stop_point2d_id: bytes) -> "PJTElectricalTrace":
        """
        Add a trace with no waypoints.

        :param housing_id: The project housing whose box it is in.
        :type housing_id: bytes

        :param start_point2d_id: Point it starts at.
        :type start_point2d_id: bytes

        :param stop_point2d_id: Point it ends at.
        :type stop_point2d_id: bytes

        :returns: The new row.
        :rtype: :class:`PJTElectricalTrace`
        """

        db_id = PJTTableBase.insert(self, housing_id=housing_id, start_point2d_id=start_point2d_id,
                                    stop_point2d_id=stop_point2d_id)

        return PJTElectricalTrace(self, db_id)


@capturable()
class PJTElectricalTrace(PJTEntryBase, HousingMixin, StartStopPosition2DMixin):
    """
    One row.
    """

    _table: PJTElectricalTracesTable = None

    @_check_types.do
    def get_object(self) -> "_electrical_trace_obj.ElectricalTrace | None":
        """
        Return the live scene object of this trace.

        :returns: The object, or ``None`` when none is registered.
        :rtype: :class:`~harness_designer.objects.electrical_trace.ElectricalTrace` | None
        """

        if self._obj is not None:
            return self._obj()

        return self._obj

    @_check_types.do
    def __release_obj_ref(self, _: weakref.ref) -> None:
        """
        Forget the scene object once it has been garbage collected.

        :param _: The dead weak reference (unused).
        :type _: weakref.ref
        """

        self._obj = None

    @_check_types.do
    def set_object(self, obj: "_electrical_trace_obj.ElectricalTrace | None") -> None:
        """
        Register the live scene object of this trace. Only a weak reference is kept.

        :param obj: Scene object, or ``None`` to clear it.
        :type obj: :class:`~harness_designer.objects.electrical_trace.ElectricalTrace` | None
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @property
    @_check_types.do
    def table(self) -> PJTElectricalTracesTable:
        """
        The table this row belongs to.

        :returns: The table.
        :rtype: :class:`PJTElectricalTracesTable`
        """

        return self._table

    @property
    @_check_types.do
    def waypoints(self) -> list["_pjt_trace_path.PJTElectricalTracePath"]:
        """
        The waypoints, from the start of the trace.

        :returns: Rows of ``pjt_electrical_trace_paths``.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_electrical_trace_path.PJTElectricalTracePath`]
        """

        return self._table.db.pjt_electrical_trace_paths_table.for_trace(self._db_id)

    @property
    @_check_types.do
    def point_ids(self) -> list[bytes]:
        """
        Every point of the trace in order: start, waypoints, stop.

        :returns: Point row ids.
        :rtype: list[bytes]
        """

        return ([self.start_position2d_id] +
                [waypoint.point2d_id for waypoint in self.waypoints] +
                [self.stop_position2d_id])

    @_check_types.do
    def add_waypoint(self, segment: int, point2d_id: bytes) -> "_pjt_trace_path.PJTElectricalTracePath":
        """
        Put a waypoint on a segment.

        :param segment: Segment to split, 0 being the one at the start.
        :type segment: int

        :param point2d_id: Point of the waypoint.
        :type point2d_id: bytes

        :returns: The new waypoint.
        :rtype: :class:`~harness_designer.database.project_db.pjt_electrical_trace_path.PJTElectricalTracePath`
        """

        waypoints = self.waypoints

        for i in range(len(waypoints) - 1, segment - 1, -1):
            waypoints[i].idx = i + 1

        return self._table.db.pjt_electrical_trace_paths_table.insert(
            trace_id=self._db_id, idx=segment, point2d_id=point2d_id)

    @_check_types.do
    def _is_connection(self, point2d_id: bytes) -> bool:
        """
        Whether anything besides one waypoint uses a point.

        :param point2d_id: The point.
        :type point2d_id: bytes

        :returns: ``True`` where the trace splits or touches a pin or terminal.
        :rtype: bool
        """

        db = self._table.db

        if len(db.pjt_electrical_trace_paths_table.select('id', point2d_id=point2d_id)) > 1:
            return True

        if self._table.select('id', OR=True, start_point2d_id=point2d_id, stop_point2d_id=point2d_id):
            return True

        if db.pjt_electrical_symbol_pins_table.select('id', point2d_id=point2d_id):
            return True

        return bool(db.pjt_terminals_table.select(
            'id', OR=True, trace_point2d_id=point2d_id, point2d_id=point2d_id, wire_point2d_id=point2d_id))

    @_check_types.do
    def remove_redundant_waypoints(self) -> None:
        """
        Remove the waypoints that are not needed to draw or connect the trace.

        A waypoint goes when the trace runs straight through it, or it lies on its
        neighbour, unless something else is connected there.
        """

        points_table = self._table.db.pjt_points2d_table

        while True:
            waypoints = self.waypoints
            points = [points_table[point_id].point for point_id in self.point_ids]

            for i, waypoint in enumerate(waypoints):
                before, here, after = points[i], points[i + 1], points[i + 2]

                same_x = abs(before.x - here.x) < _TOLERANCE and abs(here.x - after.x) < _TOLERANCE
                same_z = abs(before.z - here.z) < _TOLERANCE and abs(here.z - after.z) < _TOLERANCE
                doubled = any(abs(other.x - here.x) < _TOLERANCE and abs(other.z - here.z) < _TOLERANCE
                              for other in (before, after))

                if (same_x or same_z or doubled) and not self._is_connection(waypoint.point2d_id):
                    point_id = waypoint.point2d_id
                    waypoint.delete()
                    # leaves the point alone if anything still uses it
                    points_table[point_id].delete()
                    break
            else:
                return

    @_check_types.do
    def delete(self) -> None:
        """
        Delete this trace and its waypoints.

        The points are left to the point cleanup, which removes the unused ones.
        """

        for waypoint in self.waypoints:
            waypoint.delete()

        super().delete()
