# © 2025-2026 Kevin G. Schlosser

"""
The stored routes of wires: which points each wire runs through, per view.

Defines :class:`PJTWirePathsTable` and :class:`PJTWirePath` for
``pjt_wire_paths``, one row per interior point per wire per view, and the
route listeners that are told when a stored route changes.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable
from collections.abc import Callable

from .pjt_bases import PJTEntryBase, PJTTableBase
from ...geometry import point as _point
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_wire as _pjt_wire


# Called as ``listener(table, wire_id, view)`` after the STORED route of a wire (or cable) was changed through the table (a point added or
# removed, the whole route replaced, the rows deleted). The rope-pull handler listens: a drag keeps an in-memory copy of the board route
# (its overlay), and a route that something else edited under it (a terminal attached, a waypoint added) must not be written back over
# the edit when the drag releases. ``view`` is ``'3d'``, ``'pegboard'``, ``'2d'``, or ``None`` when every view changed.
_route_listeners: list[Callable] = []


def add_route_listener(listener: Callable) -> None:
    """
    Register a function to be called after a stored wire route changed.

    The listener is called as ``listener(table, wire_id, view)`` after the route
    of a wire (or cable) was changed through the table: a point added or
    removed, the whole route replaced, or the rows deleted. ``view`` is
    ``'3d'``, ``'pegboard'``, ``'2d'``, or ``None`` when every view changed.
    Registering the same listener twice does nothing.

    :param listener: The function to register.
    :type listener: :class:`~collections.abc.Callable`
    """

    if listener not in _route_listeners:
        _route_listeners.append(listener)


# Which point column holds a route row's point, per view.
_VIEW_COLUMNS = {
    '3d': 'point3d_id',
    'pegboard': 'point_pegboard_id',
    '2d': 'point2d_id'
}


class PJTWirePathsTable(PJTTableBase):
    """
    The table of wire routes: one row per point per wire per view.

    A wire's route in one view is its rows for that view ordered by ``idx``. The
    rows reference shared point rows (a bundle waypoint, a transition branch
    position, a transition centre or a housing point is one point row used by
    every wire routed through it), so ``idx`` lives here, per wire and per view,
    and not on the point row.

    Every row always has ``wire_id``, ``idx`` and exactly one of
    ``point3d_id``, ``point_pegboard_id`` and ``point2d_id`` (enforced by
    :meth:`insert`). ``bundle_id``, ``concentric_id``, ``transition_id`` and
    ``transition_branch_id`` are optional tags describing what the row is, see
    ``BUNDLE_DESIGN.md``, section 2.6.
    """

    __table_name__ = 'pjt_wire_paths'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Check the stored ``pjt_wire_paths`` table against its schema definition.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import wire_paths

        return wire_paths.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_wire_paths`` table in the database.
        """

        from ..create_database import wire_paths

        wire_paths.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the columns of an existing ``pjt_wire_paths`` table up to date.
        """

        from ..create_database import wire_paths

        wire_paths.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTWirePath"]:
        """
        Iterate over every route row of the project.

        :returns: A generator that yields one :class:`PJTWirePath` per row.
        :rtype: Iterable[:class:`PJTWirePath`]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTWirePath(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTWirePath":
        """
        Get the route row with a given row id.

        :param item: Row id.
        :type item: int | bytes | str

        :returns: The route row object.
        :rtype: :class:`PJTWirePath`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a ``str``; lookup by name is not supported.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTWirePath or item in self:
                return PJTWirePath(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(
        self, wire_id: bytes, idx: int, point3d_id: bytes | None = None,
        point_pegboard_id: bytes | None = None, point2d_id: bytes | None = None,
        bundle_id: bytes | None = None, concentric_id: bytes | None = None,
        transition_id: bytes | None = None, transition_branch_id: bytes | None = None
    ) -> "PJTWirePath":
        """
        Add one point to a wire's route.

        Exactly one of *point3d_id*, *point_pegboard_id* and *point2d_id* must be
        given; it decides which view's route the row belongs to. Inserting does not
        renumber anything: the caller picks *idx* and is responsible for making room
        (see :meth:`PJTWirePath.idx`).

        :param wire_id: The wire whose route this row belongs to.
        :type wire_id: bytes

        :param idx: The row's position in the wire's route for its view.
        :type idx: int

        :param point3d_id: The shared 3D point, for a 3D route row.
        :type point3d_id: bytes | None

        :param point_pegboard_id: The shared peg board point, for a peg board route
                                  row.
        :type point_pegboard_id: bytes | None

        :param point2d_id: The shared schematic point, for a schematic route row.
        :type point2d_id: bytes | None

        :param bundle_id: The bundle whose span this row lies inside.
        :type bundle_id: bytes | None

        :param concentric_id: The concentric twist this row belongs to.
        :type concentric_id: bytes | None

        :param transition_id: The transition this row is the centre of, or a branch
                              position of.
        :type transition_id: bytes | None

        :param transition_branch_id: The transition branch this row is the position
                                     of.
        :type transition_branch_id: bytes | None

        :returns: The new row.
        :rtype: :class:`PJTWirePath`

        :raises ValueError: Not exactly one point id was given.
        """

        point_ids = (point3d_id, point_pegboard_id, point2d_id)
        given = 0
        for point_id in point_ids:
            if point_id is not None:
                given += 1

        if given != 1:
            raise ValueError(
                'insert() takes exactly one of point3d_id/point_pegboard_id/point2d_id')

        db_id = PJTTableBase.insert(
            self, wire_id=wire_id, idx=idx, point3d_id=point3d_id,
            point_pegboard_id=point_pegboard_id, point2d_id=point2d_id,
            bundle_id=bundle_id, concentric_id=concentric_id,
            transition_id=transition_id, transition_branch_id=transition_branch_id)

        return PJTWirePath(self, db_id)

    @_check_types.do
    def _route_rows(self, wire_id: bytes, view: str) -> list[tuple]:
        """
        A wire's route rows for one view, in route order.

        :param wire_id: The wire whose route is wanted.
        :type wire_id: bytes

        :param view: ``'3d'``, ``'pegboard'`` or ``'2d'``.
        :type view: str

        :returns: ``(id, idx, point_id)`` tuples ordered by ``idx`` ascending.
        :rtype: list[tuple]
        """

        column = _VIEW_COLUMNS[view]
        rows = self.select('id', 'idx', column, wire_id=wire_id)

        route = []
        for row in rows:
            if row[2] is not None:
                route.append(row)

        route.sort(key=lambda row: row[1])

        return route

    @_check_types.do
    def _renumber(self, pairs: list[tuple[int, bytes]]) -> None:
        """
        Write new ``idx`` values for many rows in one transaction.

        ``idx`` has no local cache to refresh, its getter always reads straight
        through, so nothing further is needed once the batch write lands.

        :param pairs: ``(new_idx, row_id)`` for each row to change.
        :type pairs: list[tuple[int, bytes]]
        """

        self.batch_update(['idx'], pairs)

    @_check_types.do
    def for_wire(self, wire_id: bytes, view: str) -> list["PJTWirePath"]:
        """
        A wire's route row objects for one view.

        :param wire_id: The wire whose route is wanted.
        :type wire_id: bytes

        :param view: ``'3d'``, ``'pegboard'`` or ``'2d'``.
        :type view: str

        :returns: The rows ordered by ``idx`` ascending.
        :rtype: list[:class:`PJTWirePath`]
        """

        return [self[row[0]] for row in self._route_rows(wire_id, view)]

    @_check_types.do
    def point_ids(self, wire_id: bytes, view: str) -> list[bytes]:
        """
        The point ids of a wire's route for one view, in order.

        One query and no row objects, for readers that only want the points.

        :param wire_id: The wire whose route is wanted.
        :type wire_id: bytes

        :param view: ``'3d'``, ``'pegboard'`` or ``'2d'``.
        :type view: str

        :returns: The point row ids ordered by ``idx``.
        :rtype: list[bytes]
        """

        return [row[2] for row in self._route_rows(wire_id, view)]

    @_check_types.do
    def add(
        self, wire_id: bytes, view: str, index: int, point_id: bytes,
        bundle_id: bytes | None = None, concentric_id: bytes | None = None,
        transition_id: bytes | None = None, transition_branch_id: bytes | None = None
    ) -> "PJTWirePath":
        """
        Insert a point into a wire's route, renumbering the rows after it.

        This is THE way to add a point to a route: nothing else should write ``idx``
        by hand. The rows at and after *index* move up by one in a single
        ``batch_update``. The route listeners are told afterwards.

        :param wire_id: The wire whose route to change.
        :type wire_id: bytes

        :param view: ``'3d'``, ``'pegboard'`` or ``'2d'``.
        :type view: str

        :param index: Where the point goes; ``0`` puts it first, the route's length
                      puts it last.
        :type index: int

        :param point_id: The shared point row (in the point table of *view*).
        :type point_id: bytes

        :param bundle_id: Optional tag, see :meth:`insert`.
        :type bundle_id: bytes | None

        :param concentric_id: Optional tag, see :meth:`insert`.
        :type concentric_id: bytes | None

        :param transition_id: Optional tag, see :meth:`insert`.
        :type transition_id: bytes | None

        :param transition_branch_id: Optional tag, see :meth:`insert`.
        :type transition_branch_id: bytes | None

        :returns: The new row.
        :rtype: :class:`PJTWirePath`

        :raises ValueError: *index* is outside the route.
        """

        route = self._route_rows(wire_id, view)

        if index < 0 or index > len(route):
            raise ValueError(f'index {index} is outside a route of {len(route)} points')

        pairs = []
        for position in range(index, len(route)):
            pairs.append((position + 1, route[position][0]))

        self._renumber(pairs)

        points = {'3d': None, 'pegboard': None, '2d': None}
        points[view] = point_id

        row = self.insert(
            wire_id, index, points['3d'], points['pegboard'], points['2d'],
            bundle_id, concentric_id, transition_id, transition_branch_id)

        self._route_changed(wire_id, view)
        return row

    @_check_types.do
    def _route_changed(self, wire_id: bytes, view: str | None) -> None:
        """
        Tell the route listeners that a wire's stored route changed.

        :param wire_id: The wire whose route changed.
        :type wire_id: bytes

        :param view: The view that changed, ``None`` for every view.
        :type view: str | None
        """

        for listener in list(_route_listeners):
            listener(self, wire_id, view)

    @_check_types.do
    def append(
        self, wire_id: bytes, view: str, point_id: bytes,
        bundle_id: bytes | None = None, concentric_id: bytes | None = None,
        transition_id: bytes | None = None, transition_branch_id: bytes | None = None
    ) -> "PJTWirePath":
        """
        Add a point to the end of a wire's route.

        :param wire_id: The wire whose route to change.
        :type wire_id: bytes

        :param view: ``'3d'``, ``'pegboard'`` or ``'2d'``.
        :type view: str

        :param point_id: The shared point row (in the point table of *view*).
        :type point_id: bytes

        :param bundle_id: Optional tag, see :meth:`insert`.
        :type bundle_id: bytes | None

        :param concentric_id: Optional tag, see :meth:`insert`.
        :type concentric_id: bytes | None

        :param transition_id: Optional tag, see :meth:`insert`.
        :type transition_id: bytes | None

        :param transition_branch_id: Optional tag, see :meth:`insert`.
        :type transition_branch_id: bytes | None

        :returns: The new row.
        :rtype: :class:`PJTWirePath`
        """

        index = len(self._route_rows(wire_id, view))

        return self.add(
            wire_id, view, index, point_id, bundle_id, concentric_id,
            transition_id, transition_branch_id)

    @_check_types.do
    def remove(self, wire_id: bytes, view: str, point_id: bytes) -> None:
        """
        Remove a point from a wire's route, keeping the route contiguous.

        The rows after it are renumbered. The shared point row itself is left alone.
        The route listeners are told afterwards.

        :param wire_id: The wire whose route to change.
        :type wire_id: bytes

        :param view: ``'3d'``, ``'pegboard'`` or ``'2d'``.
        :type view: str

        :param point_id: The point row to take out of the route.
        :type point_id: bytes

        :raises ValueError: The point is not in the wire's route.
        """

        route = self._route_rows(wire_id, view)

        position = None
        for i, row in enumerate(route):
            if row[2] == point_id:
                position = i
                break

        if position is None:
            raise ValueError("that point is not in the wire's route")

        self[route[position][0]].delete()

        pairs = []
        for i in range(position + 1, len(route)):
            pairs.append((i - 1, route[i][0]))

        self._renumber(pairs)
        self._route_changed(wire_id, view)

    @_check_types.do
    def set_route(self, wire_id: bytes, view: str, point_ids: list[bytes]) -> None:
        """
        Replace a wire's whole route in one view.

        Used when a wire is split or merged. The existing rows of that view are
        deleted, and any optional tags on them are lost.

        :param wire_id: The wire whose route to replace.
        :type wire_id: bytes

        :param view: ``'3d'``, ``'pegboard'`` or ``'2d'``.
        :type view: str

        :param point_ids: The new route's point row ids, in order.
        :type point_ids: list[bytes]
        """

        for row in self._route_rows(wire_id, view):
            self[row[0]].delete()

        for index, point_id in enumerate(point_ids):
            self.add(wire_id, view, index, point_id)

        self._route_changed(wire_id, view)

    @_check_types.do
    def for_point(self, view: str, point_id: bytes) -> list["PJTWirePath"]:
        """
        Every route row, of any wire, that references a point.

        :param view: ``'3d'``, ``'pegboard'`` or ``'2d'``.
        :type view: str

        :param point_id: The point row id.
        :type point_id: bytes

        :returns: The matching rows.
        :rtype: list[:class:`PJTWirePath`]
        """

        column = _VIEW_COLUMNS[view]
        rows = self.select('id', **{column: point_id})

        return [self[row[0]] for row in rows]

    @_check_types.do
    def wire_ids_for_point(self, view: str, point_id: bytes) -> list[bytes]:
        """
        The id of every wire whose route goes through a point.

        :param view: ``'3d'``, ``'pegboard'`` or ``'2d'``.
        :type view: str

        :param point_id: The point row id.
        :type point_id: bytes

        :returns: The wire ids, without duplicates.
        :rtype: list[bytes]
        """

        column = _VIEW_COLUMNS[view]

        return self._distinct('wire_id', column, point_id)

    @_check_types.do
    def for_wire3d(self, wire_id: bytes) -> list["PJTWirePath"]:
        """
        A wire's 3D route.

        :param wire_id: The wire whose route is wanted.
        :type wire_id: bytes

        :returns: The rows ordered by ``idx`` ascending.
        :rtype: list[:class:`PJTWirePath`]
        """

        return self.for_wire(wire_id, '3d')

    @_check_types.do
    def for_wire_pegboard(self, wire_id: bytes) -> list["PJTWirePath"]:
        """
        A wire's peg board route.

        :param wire_id: The wire whose route is wanted.
        :type wire_id: bytes

        :returns: The rows ordered by ``idx`` ascending.
        :rtype: list[:class:`PJTWirePath`]
        """

        return self.for_wire(wire_id, 'pegboard')

    @_check_types.do
    def for_wire2d(self, wire_id: bytes) -> list["PJTWirePath"]:
        """
        A wire's schematic route.

        :param wire_id: The wire whose route is wanted.
        :type wire_id: bytes

        :returns: The rows ordered by ``idx`` ascending.
        :rtype: list[:class:`PJTWirePath`]
        """

        return self.for_wire(wire_id, '2d')

    @_check_types.do
    def _rows_where(self, column: str, value: bytes) -> list["PJTWirePath"]:
        """
        Route rows with a given value in one column.

        :param column: Column to match.
        :type column: str

        :param value: Value the column must hold.
        :type value: bytes

        :returns: The matching rows, ordered by wire id and then ``idx``.
        :rtype: list[:class:`PJTWirePath`]
        """

        rows = self.select('id', 'wire_id', 'idx', **{column: value})
        rows.sort(key=lambda row: (row[1], row[2]))

        return [self[row[0]] for row in rows]

    @_check_types.do
    def for_bundle(self, bundle_id: bytes) -> list["PJTWirePath"]:
        """
        Every route row, of any wire and view, tagged with a bundle.

        :param bundle_id: The bundle row id.
        :type bundle_id: bytes

        :returns: The matching rows, ordered by wire id and then ``idx``.
        :rtype: list[:class:`PJTWirePath`]
        """

        return self._rows_where('bundle_id', bundle_id)

    @_check_types.do
    def for_concentric(self, concentric_id: bytes) -> list["PJTWirePath"]:
        """
        Every route row, of any wire and view, tagged with a concentric twist.

        :param concentric_id: The concentric row id.
        :type concentric_id: bytes

        :returns: The matching rows, ordered by wire id and then ``idx``.
        :rtype: list[:class:`PJTWirePath`]
        """

        return self._rows_where('concentric_id', concentric_id)

    @_check_types.do
    def for_transition(self, transition_id: bytes) -> list["PJTWirePath"]:
        """
        Every route row, of any wire and view, tagged with a transition.

        :param transition_id: The transition row id.
        :type transition_id: bytes

        :returns: The matching rows, ordered by wire id and then ``idx``.
        :rtype: list[:class:`PJTWirePath`]
        """

        return self._rows_where('transition_id', transition_id)

    @_check_types.do
    def for_transition_branch(self, transition_branch_id: bytes) -> list["PJTWirePath"]:
        """
        Every route row, of any wire and view, tagged with a transition branch.

        :param transition_branch_id: The transition branch row id.
        :type transition_branch_id: bytes

        :returns: The matching rows, ordered by wire id and then ``idx``.
        :rtype: list[:class:`PJTWirePath`]
        """

        return self._rows_where('transition_branch_id', transition_branch_id)

    @_check_types.do
    def _distinct(self, return_column: str, match_column: str, value: bytes) -> list[bytes]:
        """
        The distinct non-``NULL`` values of one column among the matching rows.

        :param return_column: Column whose values are returned.
        :type return_column: str

        :param match_column: Column to match.
        :type match_column: str

        :param value: Value *match_column* must hold.
        :type value: bytes

        :returns: The values in the order first seen.
        :rtype: list[bytes]
        """

        rows = self.select(return_column, **{match_column: value})

        found = []
        for row in rows:
            if row[0] is not None and row[0] not in found:
                found.append(row[0])

        return found

    @_check_types.do
    def wire_ids_for_bundle(self, bundle_id: bytes) -> list[bytes]:
        """
        The id of every wire routed through a bundle.

        :param bundle_id: The bundle row id.
        :type bundle_id: bytes

        :returns: The wire ids, without duplicates.
        :rtype: list[bytes]
        """

        return self._distinct('wire_id', 'bundle_id', bundle_id)

    @_check_types.do
    def bundle_ids_for_wire(self, wire_id: bytes) -> list[bytes]:
        """
        The id of every bundle a wire is routed through.

        Judged by the ``bundle_id`` tag on the wire's route rows.

        :param wire_id: The wire row id.
        :type wire_id: bytes

        :returns: The bundle ids, without duplicates.
        :rtype: list[bytes]
        """

        return self._distinct('bundle_id', 'wire_id', wire_id)

    @_check_types.do
    def wire_ids_for_transition(self, transition_id: bytes) -> list[bytes]:
        """
        The id of every wire routed through a transition.

        :param transition_id: The transition row id.
        :type transition_id: bytes

        :returns: The wire ids, without duplicates.
        :rtype: list[bytes]
        """

        return self._distinct('wire_id', 'transition_id', transition_id)

    @_check_types.do
    def wire_ids_for_concentric(self, concentric_id: bytes) -> list[bytes]:
        """
        The id of every wire that is part of a concentric twist.

        :param concentric_id: The concentric row id.
        :type concentric_id: bytes

        :returns: The wire ids, without duplicates.
        :rtype: list[bytes]
        """

        return self._distinct('wire_id', 'concentric_id', concentric_id)

    @_check_types.do
    def bundle_ids_for_wire(self, wire_id: bytes) -> list[bytes]:
        """
        The id of every bundle a wire is routed through.

        Judged by the ``bundle_id`` tag on the wire's route rows.

        :param wire_id: The wire row id.
        :type wire_id: bytes

        :returns: The bundle ids, without duplicates.
        :rtype: list[bytes]
        """

        return self._distinct('bundle_id', 'wire_id', wire_id)

    @_check_types.do
    def transition_ids_for_wire(self, wire_id: bytes) -> list[bytes]:
        """
        The id of every transition a wire is routed through.

        :param wire_id: The wire row id.
        :type wire_id: bytes

        :returns: The transition ids, without duplicates.
        :rtype: list[bytes]
        """

        return self._distinct('transition_id', 'wire_id', wire_id)

    @_check_types.do
    def transition_branch_ids_for_wire(self, wire_id: bytes) -> list[bytes]:
        """
        The id of every transition branch a wire is routed through.

        :param wire_id: The wire row id.
        :type wire_id: bytes

        :returns: The transition branch ids, without duplicates.
        :rtype: list[bytes]
        """

        return self._distinct('transition_branch_id', 'wire_id', wire_id)

    @_check_types.do
    def concentric_ids_for_wire(self, wire_id: bytes) -> list[bytes]:
        """
        The id of every concentric twist a wire is part of.

        :param wire_id: The wire row id.
        :type wire_id: bytes

        :returns: The concentric ids, without duplicates.
        :rtype: list[bytes]
        """

        return self._distinct('concentric_id', 'wire_id', wire_id)

    @_check_types.do
    def concentric_ids_for_bundle(self, bundle_id: bytes) -> list[bytes]:
        """
        The id of every concentric twist used by a bundle.

        :param bundle_id: The bundle row id.
        :type bundle_id: bytes

        :returns: The concentric ids, without duplicates.
        :rtype: list[bytes]
        """

        return self._distinct('concentric_id', 'bundle_id', bundle_id)

    @_check_types.do
    def bundle_ids_for_concentric(self, concentric_id: bytes) -> list[bytes]:
        """
        The id of every bundle that uses a concentric twist.

        :param concentric_id: The concentric row id.
        :type concentric_id: bytes

        :returns: The bundle ids, without duplicates.
        :rtype: list[bytes]
        """

        return self._distinct('bundle_id', 'concentric_id', concentric_id)

    @_check_types.do
    def delete_for_wire(self, wire_id: bytes) -> None:
        """
        Delete every route row of a wire, in every view.

        The shared point rows the rows referenced are NOT deleted: other wires, a
        bundle, a transition or a housing may still use them. The route listeners
        are told with a view of ``None``.

        :param wire_id: The wire row id.
        :type wire_id: bytes
        """

        rows = self.select('id', wire_id=wire_id)
        for row in rows:
            self[row[0]].delete()

        self._route_changed(wire_id, None)


@capturable()
class PJTWirePath(PJTEntryBase):
    """
    One row of a wire's route, see :class:`PJTWirePathsTable`.
    """

    _table: PJTWirePathsTable = None

    @property
    @_check_types.do
    def table(self) -> PJTWirePathsTable:
        """
        The table this route row belongs to.

        :returns: The wire paths table.
        :rtype: :class:`PJTWirePathsTable`
        """

        return self._table

    @property
    @dump_property(severity=2)
    @_check_types.do
    def wire_id(self) -> bytes:
        """
        Row id of the wire this route row belongs to.

        :returns: The ``wire_id`` column.
        :rtype: bytes
        """

        return self._table.select('wire_id', id=self._db_id)[0][0]

    @wire_id.setter
    @_check_types.do
    def wire_id(self, value: bytes) -> None:
        """
        Set the wire this row belongs to.

        :param value: Wire row id.
        :type value: bytes
        """

        self._table.update(self._db_id, wire_id=value)
        self._populate('wire_id')

    @property
    @_check_types.do
    def wire(self) -> "_pjt_wire.PJTWire":
        """
        The wire this row belongs to.

        :returns: The wire row.
        :rtype: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`
        """

        return self._table.db.pjt_wires_table[self.wire_id]

    @property
    @dump_property(severity=2)
    @_check_types.do
    def idx(self) -> int:
        """
        This row's position in its wire's route for its view.

        :returns: The ``idx`` column.
        :rtype: int
        """

        return self._table.select('idx', id=self._db_id)[0][0]

    @idx.setter
    @_check_types.do
    def idx(self, value: int) -> None:
        """
        Set this row's position in the route.

        No other row is moved; the caller keeps the wire's route contiguous.

        :param value: The new position.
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

        :returns: The point row id, or ``None`` when the row belongs to another
                  view's route.
        :rtype: bytes | None
        """

        return self._table.select('point3d_id', id=self._db_id)[0][0]

    @point3d_id.setter
    @_check_types.do
    def point3d_id(self, value: bytes) -> None:
        """
        Point this row at a 3D point.

        The other views' point columns are cleared so exactly one stays populated.

        :param value: 3D point row id.
        :type value: bytes
        """

        self._table.update(
            self._db_id, point3d_id=value, point_pegboard_id=None, point2d_id=None)
        self._populate('point3d_id')
        self._populate('point_pegboard_id')
        self._populate('point2d_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def point_pegboard_id(self) -> bytes | None:
        """
        The shared peg board point this row references.

        :returns: The point row id, or ``None`` when the row belongs to another
                  view's route.
        :rtype: bytes | None
        """

        return self._table.select('point_pegboard_id', id=self._db_id)[0][0]

    @point_pegboard_id.setter
    @_check_types.do
    def point_pegboard_id(self, value: bytes) -> None:
        """
        Point this row at a peg board point.

        The other views' point columns are cleared so exactly one stays populated.

        :param value: Peg board point row id.
        :type value: bytes
        """

        self._table.update(
            self._db_id, point_pegboard_id=value, point3d_id=None, point2d_id=None)
        self._populate('point_pegboard_id')
        self._populate('point3d_id')
        self._populate('point2d_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def point2d_id(self) -> bytes | None:
        """
        The shared schematic point this row references.

        :returns: The point row id, or ``None`` when the row belongs to another
                  view's route.
        :rtype: bytes | None
        """

        return self._table.select('point2d_id', id=self._db_id)[0][0]

    @point2d_id.setter
    @_check_types.do
    def point2d_id(self, value: bytes) -> None:
        """
        Point this row at a schematic point.

        The other views' point columns are cleared so exactly one stays populated.

        :param value: Schematic point row id.
        :type value: bytes
        """

        self._table.update(
            self._db_id, point2d_id=value, point3d_id=None, point_pegboard_id=None)
        self._populate('point2d_id')
        self._populate('point3d_id')
        self._populate('point_pegboard_id')

    @property
    @dump_property(severity=1)
    @_check_types.do
    def view(self) -> str:
        """
        Which view's route this row belongs to.

        :returns: ``'3d'``, ``'pegboard'`` or ``'2d'``, from whichever point column
                  is set (``'2d'`` when neither of the other two is).
        :rtype: str
        """

        if self.point3d_id is not None:
            return '3d'

        if self.point_pegboard_id is not None:
            return 'pegboard'

        return '2d'

    @property
    @_check_types.do
    def point_id(self) -> bytes:
        """
        The id of the one point row this row references, whatever its view.

        :returns: The point row id.
        :rtype: bytes
        """

        view = self.view

        if view == '3d':
            return self.point3d_id

        if view == 'pegboard':
            return self.point_pegboard_id

        return self.point2d_id

    @property
    @_check_types.do
    def point(self) -> _point.Point:
        """
        The live shared point this row references.

        It is the same object every other route through this point sees.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        view = self.view
        db = self._table.db

        if view == '3d':
            return db.pjt_points3d_table[self.point3d_id].point

        if view == 'pegboard':
            return db.pjt_points_pegboard_table[self.point_pegboard_id].point

        return db.pjt_points2d_table[self.point2d_id].point

    @property
    @_check_types.do
    def bundle_id(self) -> bytes | None:
        """
        The bundle whose span this row lies inside.

        :returns: The bundle row id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('bundle_id', id=self._db_id)[0][0]

    @bundle_id.setter
    @_check_types.do
    def bundle_id(self, value: bytes | None) -> None:
        """
        Tag this row as lying inside a bundle.

        :param value: Bundle row id, or ``None`` to remove the tag.
        :type value: bytes | None
        """

        self._table.update(self._db_id, bundle_id=value)
        self._populate('bundle_id')

    @property
    @_check_types.do
    def concentric_id(self) -> bytes | None:
        """
        The concentric twist this row belongs to.

        :returns: The concentric row id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('concentric_id', id=self._db_id)[0][0]

    @concentric_id.setter
    @_check_types.do
    def concentric_id(self, value: bytes | None) -> None:
        """
        Tag this row as part of a concentric twist.

        :param value: Concentric row id, or ``None`` to remove the tag.
        :type value: bytes | None
        """

        self._table.update(self._db_id, concentric_id=value)
        self._populate('concentric_id')

    @property
    @_check_types.do
    def transition_id(self) -> bytes | None:
        """
        The transition this row is the centre of, or a branch position of.

        :returns: The transition row id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('transition_id', id=self._db_id)[0][0]

    @transition_id.setter
    @_check_types.do
    def transition_id(self, value: bytes | None) -> None:
        """
        Tag this row as a transition's centre or branch position.

        :param value: Transition row id, or ``None`` to remove the tag.
        :type value: bytes | None
        """

        self._table.update(self._db_id, transition_id=value)
        self._populate('transition_id')

    @property
    @_check_types.do
    def transition_branch_id(self) -> bytes | None:
        """
        The transition branch this row is the position of.

        :returns: The transition branch row id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('transition_branch_id', id=self._db_id)[0][0]

    @transition_branch_id.setter
    @_check_types.do
    def transition_branch_id(self, value: bytes | None) -> None:
        """
        Tag this row as the position of a transition branch.

        :param value: Transition branch row id, or ``None`` to remove the tag.
        :type value: bytes | None
        """

        self._table.update(self._db_id, transition_branch_id=value)
        self._populate('transition_branch_id')
