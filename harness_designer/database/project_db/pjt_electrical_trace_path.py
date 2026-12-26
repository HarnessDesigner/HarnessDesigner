# © 2025-2026 Kevin G. Schlosser

"""
The waypoints of the schematic traces (``pjt_electrical_trace_paths``).
"""

from typing import TYPE_CHECKING, Iterable as _Iterable

from .pjt_bases import PJTEntryBase, PJTTableBase
from .mixins import Position2DMixin
from ... import check_types as _check_types
from ...crash_dump import capturable


if TYPE_CHECKING:
    from . import pjt_electrical_trace as _pjt_trace


class PJTElectricalTracePathsTable(PJTTableBase):
    """
    Table of the trace waypoints of the project (``pjt_electrical_trace_paths``).
    """

    __table_name__ = 'pjt_electrical_trace_paths'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is out of step with its schema.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import electrical_trace_paths

        return electrical_trace_paths.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_electrical_trace_paths`` table in the database.
        """

        from ..create_database import electrical_trace_paths

        electrical_trace_paths.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the existing table's fields up to the current schema.
        """

        from ..create_database import electrical_trace_paths

        electrical_trace_paths.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTElectricalTracePath"]:
        """
        Iterate over the trace waypoints of the open project.

        :returns: Yields one :class:`PJTElectricalTracePath` per row.
        :rtype: Iterable[PJTElectricalTracePath]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTElectricalTracePath(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTElectricalTracePath":
        """
        Return the trace waypoint with the given database id.

        :param item: Row id to look up. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`PJTElectricalTracePath`

        :raises IndexError: There is no row with that id.
        :raises KeyError: *item* is a ``str``.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTElectricalTracePath or item in self:
                return PJTElectricalTracePath(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def for_trace(self, trace_id: bytes) -> list["PJTElectricalTracePath"]:
        """
        Return the waypoints of one trace, from its start.

        :param trace_id: The trace's row id.
        :type trace_id: bytes

        :returns: The rows.
        :rtype: list[PJTElectricalTracePath]
        """

        rows = sorted(self.select('idx', 'id', trace_id=trace_id))
        return [PJTElectricalTracePath(self, row[1]) for row in rows]

    @_check_types.do
    def insert(self, trace_id: bytes, idx: int, point2d_id: bytes) -> "PJTElectricalTracePath":
        """
        Add a waypoint row. Use ``PJTElectricalTrace.add_waypoint`` to keep the order.

        :param trace_id: The trace's row id.
        :type trace_id: bytes

        :param idx: Place along the trace.
        :type idx: int

        :param point2d_id: Point of the waypoint.
        :type point2d_id: bytes

        :returns: The new row.
        :rtype: :class:`PJTElectricalTracePath`
        """

        db_id = PJTTableBase.insert(self, trace_id=trace_id, idx=idx, point2d_id=point2d_id)

        return PJTElectricalTracePath(self, db_id)


@capturable()
class PJTElectricalTracePath(PJTEntryBase, Position2DMixin):
    """
    One row.
    """

    _table: PJTElectricalTracePathsTable = None

    @property
    @_check_types.do
    def table(self) -> PJTElectricalTracePathsTable:
        """
        The table this row belongs to.

        :returns: The table.
        :rtype: :class:`PJTElectricalTracePathsTable`
        """

        return self._table

    @property
    @_check_types.do
    def trace_id(self) -> bytes:
        """
        Row id of the trace.

        :returns: The column's value.
        :rtype: bytes
        """

        return self._table.select('trace_id', id=self._db_id)[0][0]

    @property
    @_check_types.do
    def point2d_id(self) -> bytes:
        """
        Row id of the waypoint's point.

        :returns: The column's value.
        :rtype: bytes
        """

        return self._table.select('point2d_id', id=self._db_id)[0][0]

    @property
    @_check_types.do
    def idx(self) -> int:
        """
        Place along the trace, from its start.

        :returns: The column's value.
        :rtype: int
        """

        return self._table.select('idx', id=self._db_id)[0][0]

    @idx.setter
    @_check_types.do
    def idx(self, value: int) -> None:
        """
        Store the place along the trace.

        :param value: New place.
        :type value: int
        """

        self._table.update(self._db_id, idx=value)
        self._populate('idx')
