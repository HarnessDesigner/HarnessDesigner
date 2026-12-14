# © 2025-2026 Kevin G. Schlosser

"""
The peg board position of a row's data table overlay.

Defines :class:`TablePositionPegMixin`.
"""

from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....geometry import point as _point
from .. import pjt_point_pegboard as _pjt_point_pegboard
from .... import check_types as _check_types


class TablePositionPegMixin(BaseMixin):
    """
    Position of a row's data table overlay on the peg board.

    It mirrors ``PositionPegboardMixin``: a live, bindable point backed by a
    shared ``pjt_points_pegboard`` row through the ``table_point_peg_id`` column,
    created the first time it is needed.

    It is distinct from ``PositionPegboardMixin.position_pegboard``. That one holds
    where the *anchor itself* sits on the peg board; this one holds where the
    anchor's floating data table overlay
    (``gl.canvas_pegboard.tables_overlay.PegboardTableWidget``) sits, draggable
    independently of its anchor.
    """

    _stored_table_position_peg: _pjt_point_pegboard.PJTPointPegboard | DefaultStoredValueType | None = DefaultStoredValue

    @property
    @_check_types.do
    def table_position_peg(self) -> _point.Point:
        """
        The data table overlay's peg board position, as a live shared point.

        The point row is looked up once and cached; a row without one gets a new
        point at ``(0, 0, 0)``.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_table_position_peg is DefaultStoredValue:
            point_id = self.table_position_peg_id

            if point_id is None:
                self._stored_table_position_peg = None
            else:
                self._stored_table_position_peg = self._table.db.pjt_points_pegboard_table[point_id]

        if self._stored_table_position_peg is not None:
            if self._obj is not None:
                self._stored_table_position_peg.add_object(self._obj())

            point = self._stored_table_position_peg.point
        else:
            point = None

        return point

    @property
    @_check_types.do
    def table_position_peg_id(self) -> bytes:
        """
        Row id of the point holding the overlay's position.

        Reading it creates and stores the point when the column is ``NULL``; use
        :attr:`table_position_peg_id_raw` where that must not happen.

        :returns: The point row id.
        :rtype: bytes
        """

        rows = self._table.select('table_point_peg_id', id=self._db_id)
        point_id = rows[0][0] if rows else None

        if point_id is None:
            point = self._table.db.pjt_points_pegboard_table.insert(x=0.0, y=0.0, z=0.0)
            point_id = point.db_id
            self._table.update(self._db_id, table_point_peg_id=point_id)
            self._populate('table_position_peg_id')

        return point_id

    @table_position_peg_id.setter
    @_check_types.do
    def table_position_peg_id(self, value: bytes) -> None:
        """
        Point the overlay position at another point row and drop the cached point.

        :param value: Point row id.
        :type value: bytes
        """

        self._stored_table_position_peg = DefaultStoredValue

        self._table.update(self._db_id, table_point_peg_id=value)
        self._populate('table_position_peg_id')

    @property
    @_check_types.do
    def table_position_peg_id_raw(self) -> bytes | None:
        """
        The raw ``table_point_peg_id`` column value.

        Unlike :attr:`table_position_peg_id`, this never lazily creates and persists a
        point. Use it anywhere a ``NULL`` must stay ``NULL``, e.g. in
        :meth:`delete_table_overlay`, called during the anchor's own ``delete()``:
        creating a fresh point just to look up a table overlay row keyed by it would
        always find nothing.

        :returns: The point row id, ``None`` if the overlay position has never been
                  computed (or the row cannot be found).
        :rtype: bytes | None
        """

        # Same defensive shape as every other single-row-by-id lookup in
        # this codebase that turned out to need it this session
        # (PJTTransitionBranch.concentric/.bundle): an empty result used
        # to be indexed straight into with [0][0], crashing with
        # IndexError instead of falling back to this property's own
        # documented "never been computed" meaning.
        rows = self._table.select('table_point_peg_id', id=self._db_id)
        return rows[0][0] if rows else None

    @_check_types.do
    def delete_table_overlay(self) -> None:
        """
        Delete this anchor's peg board data table overlay row, if there is one.

        Call it from each mixing in class's own ``delete()``, before deleting itself,
        since the overlay (a ``pjt_pegboard_tables`` row) is meaningless without its
        anchor (Phase 4 of the point safety check rollout, 2026-09-02, see
        ``TODO.md``).

        The underlying shared point (``table_point_peg_id``) is never touched; that is
        left for ``PJTPointPegboard.is_referenced()`` and ``delete()``, as for every
        other shared point. :attr:`table_position_peg_id_raw` is used, so calling this
        on an anchor that never had an overlay does not create a point just to find
        nothing keyed by it.

        The live object is deleted when there is one, so its views and GL texture are
        freed; the bare row is deleted only when no view was ever built for it.
        """

        point_id = self.table_position_peg_id_raw
        if point_id is None:
            return

        table_row = self._table.db.pjt_pegboard_tables_table.get_from_point_pegboard_id(point_id)
        if table_row is None:
            return

        # Go through the live facade when one exists (objects.pegboard_
        # table.PegboardTable.delete(), whose own docstring says exactly
        # this: "its owning anchor's own delete() is responsible for
        # calling this") -- calling table_row.delete() directly here
        # skips that facade's own teardown entirely (its per-view
        # widgets, the MDI sub-window/host, the GL texture allocated in
        # objects_pegboard.table.Table.__init__), which
        # leaves a real, un-freed resource leak and an orphaned floating
        # table widget still on screen after its anchor is long gone.
        # Only fall back to deleting the bare row when no view was ever
        # built for it (e.g. loaded but never displayed this session).
        table_obj = table_row.get_object()
        if table_obj is not None:
            table_obj.delete()
        else:
            table_row.delete()
