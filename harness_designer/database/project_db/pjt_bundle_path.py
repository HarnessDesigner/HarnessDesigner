# © 2025-2026 Kevin G. Schlosser

"""
Database layer for the waypoint lists of placed bundles.

:class:`PJTBundlePathsTable` wraps ``pjt_bundle_paths`` and
:class:`PJTBundlePath` is one interior waypoint of one bundle in one view
(3D or peg board; bundles are never shown in the schematic).
"""

from typing import TYPE_CHECKING, Iterable as _Iterable

from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
from ...geometry import point as _point
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_bundle as _pjt_bundle


# Which point column holds a route row's point, per view. No schematic view:
# bundles are never shown there.
_VIEW_COLUMNS = {
    '3d': 'point3d_id',
    'pegboard': 'point_pegboard_id'
}


class PJTBundlePathsTable(PJTTableBase):
    """
    The table of the waypoint lists of bundles.

    It holds one row per interior point, per bundle, per view.

    A bundle's waypoints in one view are its rows for that view ordered by ``idx``;
    the bundle's own start and stop stay columns on ``pjt_bundles``, exterior to
    this list. Every row always has ``bundle_id``, ``idx`` and exactly one of
    ``point3d_id``/``point_pegboard_id`` (enforced by :meth:`insert`). Mirrors
    :class:`~harness_designer.database.project_db.pjt_wire_path.PJTWirePathsTable`,
    see BUNDLE_DESIGN.md, section 2.6.
    """

    __table_name__ = 'pjt_bundle_paths'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``pjt_bundle_paths`` table lacks any field of its schema.

        :returns: ``True`` when the table has to be updated.
        :rtype: bool
        """

        from ..create_database import bundle_paths

        return bundle_paths.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_bundle_paths`` table.
        """

        from ..create_database import bundle_paths

        bundle_paths.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the missing fields to the ``pjt_bundle_paths`` table.
        """

        from ..create_database import bundle_paths

        bundle_paths.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTBundlePath"]:
        """
        Iterate over every waypoint row of the project.

        :returns: A generator that yields one :class:`PJTBundlePath` per row.
        :rtype: Iterable[PJTBundlePath]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTBundlePath(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTBundlePath":
        """
        Return the waypoint row with a given row id.

        :param item: Row id.
        :type item: int | bytes | str

        :returns: The row.
        :rtype: :class:`PJTBundlePath`

        :raises IndexError: There is no row with that id.

        :raises KeyError: ``item`` is a string.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTBundlePath or item in self:
                return PJTBundlePath(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(
        self, bundle_id: bytes, idx: int, point3d_id: bytes | None = None,
        point_pegboard_id: bytes | None = None
    ) -> "PJTBundlePath":
        """
        Add one point to a bundle's waypoint list.

        Exactly one of ``point3d_id`` and ``point_pegboard_id`` must be given; it
        decides which view's list the row belongs to. Does not renumber anything; use
        :meth:`add`.

        :param bundle_id: Bundle the waypoint belongs to.
        :type bundle_id: bytes

        :param idx: Position of the point in the list.
        :type idx: int

        :param point3d_id: Row id of a 3D point.
        :type point3d_id: bytes | None

        :param point_pegboard_id: Row id of a peg-board point.
        :type point_pegboard_id: bytes | None

        :returns: The new row.
        :rtype: :class:`PJTBundlePath`

        :raises ValueError: Not exactly one point id was given.
        """

        if (point3d_id is None) == (point_pegboard_id is None):
            raise ValueError('insert() takes exactly one of point3d_id/point_pegboard_id')

        db_id = PJTTableBase.insert(
            self, bundle_id=bundle_id, idx=idx, point3d_id=point3d_id,
            point_pegboard_id=point_pegboard_id)

        return PJTBundlePath(self, db_id)

    @_check_types.do
    def _route_rows(self, bundle_id: bytes, view: str) -> list[tuple]:
        """
        Return a bundle's rows for one view, ordered by ``idx``.

        :param bundle_id: The bundle.
        :type bundle_id: bytes

        :param view: ``'3d'`` or ``'pegboard'``.
        :type view: str

        :returns: ``(id, idx, point_id)`` tuples in ascending ``idx`` order.
        :rtype: list[tuple]
        """

        column = _VIEW_COLUMNS[view]
        rows = self.select('id', 'idx', column, bundle_id=bundle_id)

        route = []
        for row in rows:
            if row[2] is not None:
                route.append(row)

        route.sort(key=lambda row: row[1])

        return route

    @_check_types.do
    def _renumber(self, pairs: list[tuple[int, bytes]]) -> None:
        """
        Write new ``idx`` values for many rows in ONE transaction.

        ``idx`` has no local cache to refresh (its getter always reads straight
        through), so nothing further is needed once the batch write lands.

        :param pairs: ``(new_idx, row_id)`` for each row to change.
        :type pairs: list[tuple[int, bytes]]
        """

        self.batch_update(['idx'], pairs)

    @_check_types.do
    def for_bundle(self, bundle_id: bytes, view: str) -> list["PJTBundlePath"]:
        """
        Return a bundle's waypoint rows for one view, in order.

        :param bundle_id: The bundle.
        :type bundle_id: bytes

        :param view: ``'3d'`` or ``'pegboard'``.
        :type view: str

        :returns: The rows in ascending ``idx`` order.
        :rtype: list[PJTBundlePath]
        """

        return [self[row[0]] for row in self._route_rows(bundle_id, view)]

    @_check_types.do
    def point_ids(self, bundle_id: bytes, view: str) -> list[bytes]:
        """
        Return the point ids of a bundle's waypoint list for one view, in order.

        This is one query and builds no row objects.

        :param bundle_id: The bundle.
        :type bundle_id: bytes

        :param view: ``'3d'`` or ``'pegboard'``.
        :type view: str

        :returns: The point row ids.
        :rtype: list[bytes]
        """

        return [row[2] for row in self._route_rows(bundle_id, view)]

    @_check_types.do
    def _notify_waypoints_changed(self, bundle_id: bytes, view: str) -> None:
        """
        Fire the waypoint callback tag on the bundle's own row.

        The tag is ``waypoints3d`` or ``waypoints_pegboard``
        (``CallbackMixin.bind``/``_populate``, the same generic tag mechanism
        ``is_visible3d``/``start_position_pegboard_id`` etc. use elsewhere; the tag
        need not be a real column). This table is the ONE place a bundle's waypoint
        list actually changes shape (add/remove a point), so anything that needs to
        know WHICH point is "first" right now (e.g. ``objects_pegboard.table.Table``'s
        connector line, anchored on ``PJTBundle.position_pegboard``) binds to this tag
        instead of polling.

        A no-op if the bundle is no longer a live row: add/remove/set_route never fail
        on this notify step, matching this table's own "never let exceptions
        propagate" rule for cross-cutting glue that isn't the actual write being made.

        :param bundle_id: The bundle whose list changed.
        :type bundle_id: bytes

        :param view: ``'3d'`` or ``'pegboard'``.
        :type view: str
        """

        if bundle_id not in self.db.pjt_bundles_table:
            return

        tag = 'waypoints3d' if view == '3d' else 'waypoints_pegboard'
        self.db.pjt_bundles_table[bundle_id]._populate(tag)  # NOQA

    @_check_types.do
    def add(self, bundle_id: bytes, view: str, index: int, point_id: bytes) -> "PJTBundlePath":
        """
        Insert a point into a bundle's waypoint list at a position.

        THE way to add a point to a bundle's list: nothing else should write ``idx`` by
        hand. The rows from ``index`` on move up by one in a single ``batch_update``,
        then the waypoint callbacks of the bundle are fired.

        :param bundle_id: The bundle.
        :type bundle_id: bytes

        :param view: ``'3d'`` or ``'pegboard'``.
        :type view: str

        :param index: Position the new point takes, from 0 to the length of the list.
        :type index: int

        :param point_id: Row id of the point in that view's point table.
        :type point_id: bytes

        :returns: The new row.
        :rtype: :class:`PJTBundlePath`

        :raises ValueError: ``index`` is outside the list.
        """

        route = self._route_rows(bundle_id, view)

        if index < 0 or index > len(route):
            raise ValueError(f'index {index} is outside a list of {len(route)} points')

        pairs = []
        for position in range(index, len(route)):
            pairs.append((position + 1, route[position][0]))

        self._renumber(pairs)

        if view == '3d':
            result = self.insert(bundle_id, index, point3d_id=point_id)
        else:
            result = self.insert(bundle_id, index, point_pegboard_id=point_id)

        self._notify_waypoints_changed(bundle_id, view)

        return result

    @_check_types.do
    def append(self, bundle_id: bytes, view: str, point_id: bytes) -> "PJTBundlePath":
        """
        Add a point to the end of a bundle's waypoint list.

        :param bundle_id: The bundle.
        :type bundle_id: bytes

        :param view: ``'3d'`` or ``'pegboard'``.
        :type view: str

        :param point_id: Row id of the point in that view's point table.
        :type point_id: bytes

        :returns: The new row.
        :rtype: :class:`PJTBundlePath`
        """

        index = len(self._route_rows(bundle_id, view))

        return self.add(bundle_id, view, index, point_id)

    @_check_types.do
    def remove(self, bundle_id: bytes, view: str, point_id: bytes) -> None:
        """
        Remove a point from a bundle's waypoint list.

        The rows after it are renumbered. The shared point row itself is left alone.

        :param bundle_id: The bundle.
        :type bundle_id: bytes

        :param view: ``'3d'`` or ``'pegboard'``.
        :type view: str

        :param point_id: Row id of the point to take out.
        :type point_id: bytes

        :raises ValueError: The point is not in the bundle's list.
        """

        route = self._route_rows(bundle_id, view)

        position = None
        for i, row in enumerate(route):
            if row[2] == point_id:
                position = i
                break

        if position is None:
            raise ValueError("that point is not in the bundle's waypoint list")

        self[route[position][0]].delete()

        pairs = []
        for i in range(position + 1, len(route)):
            pairs.append((i - 1, route[i][0]))

        self._renumber(pairs)
        self._notify_waypoints_changed(bundle_id, view)

    @_check_types.do
    def set_route(self, bundle_id: bytes, view: str, point_ids: list[bytes]) -> None:
        """
        Replace a bundle's whole waypoint list for one view.

        Used when bundles are merged.

        :param bundle_id: The bundle.
        :type bundle_id: bytes

        :param view: ``'3d'`` or ``'pegboard'``.
        :type view: str

        :param point_ids: Point row ids of the new list, in order.
        :type point_ids: list[bytes]
        """

        for row in self._route_rows(bundle_id, view):
            self[row[0]].delete()

        for index, point_id in enumerate(point_ids):
            self.add(bundle_id, view, index, point_id)

        # add() above already notifies once per point -- fire once more so
        # the empty-list case (every point removed, no add() call at all)
        # still notifies.
        self._notify_waypoints_changed(bundle_id, view)

    @_check_types.do
    def for_point(self, view: str, point_id: bytes) -> list["PJTBundlePath"]:
        """
        Return every row, of any bundle, that references a point in one view.

        :param view: ``'3d'`` or ``'pegboard'``.
        :type view: str

        :param point_id: Row id of the point.
        :type point_id: bytes

        :returns: The matching rows.
        :rtype: list[PJTBundlePath]
        """

        column = _VIEW_COLUMNS[view]
        rows = self.select('id', **{column: point_id})

        return [self[row[0]] for row in rows]

    @_check_types.do
    def bundle_ids_for_point(self, view: str, point_id: bytes) -> list[bytes]:
        """
        Return the id of every bundle whose waypoint list contains a point.

        :param view: ``'3d'`` or ``'pegboard'``.
        :type view: str

        :param point_id: Row id of the point.
        :type point_id: bytes

        :returns: The bundle ids, each once.
        :rtype: list[bytes]
        """

        column = _VIEW_COLUMNS[view]
        rows = self.select('bundle_id', **{column: point_id})

        found = []
        for row in rows:
            if row[0] not in found:
                found.append(row[0])

        return found

    @_check_types.do
    def delete_for_bundle(self, bundle_id: bytes) -> None:
        """
        Delete every waypoint row of a bundle, in every view.

        The shared point rows they referenced are NOT deleted.

        :param bundle_id: The bundle.
        :type bundle_id: bytes
        """

        rows = self.select('id', bundle_id=bundle_id)
        for row in rows:
            self[row[0]].delete()


@capturable()
class PJTBundlePath(PJTEntryBase):
    """
    One row of a bundle's waypoint list, see :class:`PJTBundlePathsTable`.
    """

    _table: PJTBundlePathsTable = None

    @property
    @_check_types.do
    def table(self) -> PJTBundlePathsTable:
        """
        The table this row belongs to.

        :returns: The table.
        :rtype: :class:`PJTBundlePathsTable`
        """

        return self._table

    @property
    @dump_property(severity=2)
    @_check_types.do
    def bundle_id(self) -> bytes:
        """
        Row id of the bundle this waypoint belongs to.

        :returns: The id.
        :rtype: bytes
        """

        return self._table.select('bundle_id', id=self._db_id)[0][0]

    @bundle_id.setter
    @_check_types.do
    def bundle_id(self, value: bytes) -> None:
        """
        Move the row to another bundle.

        :param value: The new value.
        :type value: bytes
        """

        self._table.update(self._db_id, bundle_id=value)
        self._populate('bundle_id')

    @property
    @_check_types.do
    def bundle(self) -> "_pjt_bundle.PJTBundle":
        """
        The bundle this row belongs to.

        :returns: The bundle row.
        :rtype: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`
        """

        return self._table.db.pjt_bundles_table[self.bundle_id]

    _stored_idx: int | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def idx(self) -> int:
        """
        This row's position in its bundle's list for its view.

        :returns: The position.
        :rtype: int
        """

        return self._table.select('idx', id=self._db_id)[0][0]

    @idx.setter
    @_check_types.do
    def idx(self, value: int) -> None:
        """
        Set the position. This does not move any other row.

        :param value: The new value.
        :type value: int
        """

        self._table.update(self._db_id, idx=value)
        self._populate('idx')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def point3d_id(self) -> bytes | None:
        """
        The shared 3D point this row references.

        :returns: The id, or ``None`` when the row belongs to the peg-board list.
        :rtype: bytes | None
        """

        return self._table.select('point3d_id', id=self._db_id)[0][0]

    @point3d_id.setter
    @_check_types.do
    def point3d_id(self, value: bytes) -> None:
        """
        Point this row at a 3D point.

        The peg-board column is cleared so exactly one stays populated.

        :param value: The new value.
        :type value: bytes | None
        """

        self._table.update(self._db_id, point3d_id=value, point_pegboard_id=None)
        self._populate('point3d_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def point_pegboard_id(self) -> bytes | None:
        """
        The shared peg-board point this row references.

        :returns: The id, or ``None`` when the row belongs to the 3D list.
        :rtype: bytes | None
        """

        return self._table.select('point_pegboard_id', id=self._db_id)[0][0]

    @point_pegboard_id.setter
    @_check_types.do
    def point_pegboard_id(self, value: bytes) -> None:
        """
        Point this row at a peg-board point.

        The 3D column is cleared so exactly one stays populated.

        :param value: The new value.
        :type value: bytes | None
        """

        self._table.update(self._db_id, point_pegboard_id=value, point3d_id=None)
        self._populate('point_pegboard_id')

    @property
    @dump_property(severity=1)
    @_check_types.do
    def view(self) -> str:
        """
        Which view's list this row belongs to.

        :returns: ``'3d'`` or ``'pegboard'``.
        :rtype: str
        """

        if self.point3d_id is not None:
            return '3d'

        return 'pegboard'

    @property
    @_check_types.do
    def point(self) -> _point.Point:
        """
        The live shared point this row references.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        db = self._table.db

        if self.view == '3d':
            return db.pjt_points3d_table[self.point3d_id].point

        return db.pjt_points_pegboard_table[self.point_pegboard_id].point
