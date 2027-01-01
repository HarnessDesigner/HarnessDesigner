"""
The rope pull's own copy of the peg board.

A drag asks the same questions at every step: where each point is, which points a
wire or bundle runs through, which of those a bundle or transition holds, how
long it is, what is plugged into what. Only the positions change while something
is being dragged, so the rest is asked of the project tables once and kept here
until the project changes.

Positions are never copied. The board holds the point rows, whose
:class:`~harness_designer.geometry.point.Point` objects are the one live copy of
a position that every view draws from.

The tables say when a row is added, removed or changed (see
:meth:`~harness_designer.database.project_db.pjt_bases.PJTTables.add_change_listener`).
A change of a position or an angle leaves what is kept here good; anything else
makes it be asked again when it is next wanted. Loading a project starts over.
"""

from typing import TYPE_CHECKING, Callable

import functools
import threading

from .. import check_types as _check_types
from ..rope_pull import offline_store as _offline_store
from ..database.project_db import pjt_bundle_path as _pjt_bundle_path


if TYPE_CHECKING:
    from ..database.project_db import pjt_bases as _pjt_bases
    from ..database.project_db import pjt_bundle as _pjt_bundle
    from ..database.project_db import pjt_wire as _pjt_wire
    from ..database.project_db import pjt_cable as _pjt_cable
    from ..database.project_db import pjt_wire_path as _pjt_wire_path
    from ..database.project_db import pjt_cable_path as _pjt_cable_path
    from ..database.project_db import pjt_point_pegboard as _pjt_point_pegboard
    from ..database.project_db import pjt_cable_conductor as _pjt_cable_conductor
    from ..database.project_db import pjt_splice as _pjt_splice
    from ..database.global_db import wire as _wire
    from ..geometry import point as _point


# changes of only these leave everything kept here good
_ANGLE_COLUMNS = frozenset(('angle3d', 'quat3d', 'angle2d', 'quat2d', 'angle_pegboard', 'quat_pegboard'))
_POSITION_COLUMNS = frozenset(('x', 'y', 'z'))
# the tables whose positions no length is worked out from: a 3D position is not one of them
_POSITION_TABLES = frozenset(('pjt_points_pegboard', 'pjt_points2d'))


class RouteNode:
    """One point of a wire's, cable's or bundle's route on the peg board."""

    __slots__ = ('point_id', 'point', 'pseudo_layout', 'bundle_id', 'concentric_id', 'transition_id', 'transition_branch_id')

    @_check_types.do
    def __init__(
        self, point_id: bytes | None, point: "_point.Point", bundle_id: bytes | None = None,
        concentric_id: bytes | None = None, transition_id: bytes | None = None, transition_branch_id: bytes | None = None,
        pseudo_layout: object = None
    ):
        """
        Initialise the node.

        :param point_id: The point's row id; ``None`` for a bend a drag has made and not stored yet.
        :type point_id: bytes | None

        :param point: The point.
        :type point: :class:`~harness_designer.geometry.point.Point`

        :param bundle_id: The bundle the route is inside here.
        :type bundle_id: bytes | None

        :param concentric_id: The concentric twist the route is part of here.
        :type concentric_id: bytes | None

        :param transition_id: The transition the route is inside here.
        :type transition_id: bytes | None

        :param transition_branch_id: The transition branch the route is inside here.
        :type transition_branch_id: bytes | None

        :param pseudo_layout: What stands in for the layout of a bend that is not stored yet.
        :type pseudo_layout: object
        """

        self.point_id = point_id
        self.point = point
        self.bundle_id = bundle_id
        self.concentric_id = concentric_id
        self.transition_id = transition_id
        self.transition_branch_id = transition_branch_id
        self.pseudo_layout = pseudo_layout

    @property
    @_check_types.do
    def tagged(self) -> bool:
        """
        Whether a bundle or a transition holds this point of the route.

        :returns: ``True`` when it does.
        :rtype: bool
        """

        return self.bundle_id is not None or self.transition_id is not None or self.transition_branch_id is not None


class SplitConductor:
    """One conductor of a cable, as its split ends on the board need it."""

    __slots__ = ('row', 'is_shield', '_start_point_id', '_stop_point_id')

    @_check_types.do
    def __init__(
        self, row: "_pjt_cable_conductor.PJTCableConductor", is_shield: bool, start_point_id: bytes | None,
        stop_point_id: bytes | None
    ):
        """
        Initialise the conductor.

        :param row: The conductor.
        :type row: :class:`~harness_designer.database.project_db.pjt_cable_conductor.PJTCableConductor`

        :param is_shield: Whether it is the cable's shield.
        :type is_shield: bool

        :param start_point_id: Its board split point at the start end; ``None`` when it has none.
        :type start_point_id: bytes | None

        :param stop_point_id: Its board split point at the stop end; ``None`` when it has none.
        :type stop_point_id: bytes | None
        """

        self.row = row
        self.is_shield = is_shield
        self._start_point_id = start_point_id
        self._stop_point_id = stop_point_id

    @_check_types.do
    def split_point_id(self, start: bool) -> bytes | None:
        """
        The conductor's board split point at one end.

        :param start: ``True`` for the start end.
        :type start: bool

        :returns: The point's row id, or ``None``.
        :rtype: bytes | None
        """

        if start:
            return self._start_point_id

        return self._stop_point_id


class CableNotes:
    """What drawing a cable's split ends needs to know."""

    __slots__ = ('conductors', 'part', '_start_split', '_stop_split', '_start_sleeve_id', '_stop_sleeve_id')

    @_check_types.do
    def __init__(
        self, conductors: list[SplitConductor], part: "_wire.Wire", start_split: bool, stop_split: bool,
        start_sleeve_id: bytes | None, stop_sleeve_id: bytes | None
    ):
        """
        Initialise the notes.

        :param conductors: The conductors in order.
        :type conductors: list[SplitConductor]

        :param part: The cable's catalog part. The row is kept, not what it says, so an edit of the part shows.
        :type part: :class:`~harness_designer.database.global_db.wire.Wire`

        :param start_split: Whether the start end is split.
        :type start_split: bool

        :param stop_split: Whether the stop end is split.
        :type stop_split: bool

        :param start_sleeve_id: The solder sleeve on the start end; ``None`` when there is none.
        :type start_sleeve_id: bytes | None

        :param stop_sleeve_id: The solder sleeve on the stop end; ``None`` when there is none.
        :type stop_sleeve_id: bytes | None
        """

        self.conductors = conductors
        self.part = part
        self._start_split = start_split
        self._stop_split = stop_split
        self._start_sleeve_id = start_sleeve_id
        self._stop_sleeve_id = stop_sleeve_id

    @_check_types.do
    def is_split(self, start: bool) -> bool:
        """
        Whether the conductors are split out of one end.

        :param start: ``True`` for the start end.
        :type start: bool

        :returns: ``True`` when they are.
        :rtype: bool
        """

        if start:
            return self._start_split

        return self._stop_split

    @_check_types.do
    def sleeve_id(self, start: bool) -> bytes | None:
        """
        The solder sleeve on one end.

        :param start: ``True`` for the start end.
        :type start: bool

        :returns: The splice's row id, or ``None``.
        :rtype: bytes | None
        """

        if start:
            return self._start_sleeve_id

        return self._stop_sleeve_id


class SpliceNotes:
    """The points a solder sleeve lies on."""

    __slots__ = ('start_id', 'stop_id', 'branch_id', 'branch3d_id')

    @_check_types.do
    def __init__(self, start_id: bytes, stop_id: bytes, branch_id: bytes, branch3d_id: bytes):
        """
        Initialise the notes.

        :param start_id: The board point of the sleeve's start.
        :type start_id: bytes

        :param stop_id: The board point of the sleeve's stop.
        :type stop_id: bytes

        :param branch_id: The board point of the sleeve's branch.
        :type branch_id: bytes

        :param branch3d_id: The 3D point of the sleeve's branch.
        :type branch3d_id: bytes
        """

        self.start_id = start_id
        self.stop_id = stop_id
        self.branch_id = branch_id
        self.branch3d_id = branch3d_id


@_check_types.do
def _read_cable(cable_db_obj: "_pjt_cable.PJTCable") -> CableNotes:
    """
    Read what drawing a cable's split ends needs.

    :param cable_db_obj: The cable.
    :type cable_db_obj: :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :returns: The notes.
    :rtype: CableNotes
    """

    conductors = [
        SplitConductor(
            conductor, conductor.is_shield, conductor.start_split_point_pegboard_id,
            conductor.stop_split_point_pegboard_id)
        for conductor in cable_db_obj.conductors]

    return CableNotes(
        conductors, cable_db_obj.part, cable_db_obj.start_split_mm > 0.0, cable_db_obj.stop_split_mm > 0.0,
        cable_db_obj.shield_splice_id(True), cable_db_obj.shield_splice_id(False))


@_check_types.do
def _read_splice(splice_db_obj: "_pjt_splice.PJTSplice") -> SpliceNotes:
    """
    Read the points a solder sleeve lies on.

    :param splice_db_obj: The sleeve.
    :type splice_db_obj: :class:`~harness_designer.database.project_db.pjt_splice.PJTSplice`

    :returns: The notes.
    :rtype: SpliceNotes
    """

    return SpliceNotes(
        splice_db_obj.start_position_pegboard_id, splice_db_obj.stop_position_pegboard_id,
        splice_db_obj.branch_position_pegboard_id, splice_db_obj.branch_position3d_id)


@_check_types.do
def _read_stop3d(wire_db_obj: "_pjt_wire.PJTWire") -> bytes:
    """
    Read the 3D point a wire stops at.

    :param wire_db_obj: The wire.
    :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :returns: The point's row id.
    :rtype: bytes
    """

    return wire_db_obj.stop_position3d_id


@_check_types.do
def _read_ends(chain_db_obj: "_pjt_bundle.PJTBundle | _pjt_wire.PJTWire | _pjt_cable.PJTCable") -> tuple[bytes, bytes]:
    """
    Read the board points a bundle, wire or cable runs between.

    :param chain_db_obj: The row.

    :returns: The start and stop point ids.
    :rtype: tuple[bytes, bytes]
    """

    return chain_db_obj.start_position_pegboard_id, chain_db_obj.stop_position_pegboard_id


class RopeBoard:
    """What the rope pull knows about the loaded project's peg board."""

    @_check_types.do
    def __init__(self, ptables: "_pjt_bases.PJTTables"):
        """
        Initialise an empty board over a project's tables.

        :param ptables: The project's tables.
        :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`
        """

        self.ptables = ptables
        self._points_table = None
        self._points: dict[bytes, "_pjt_point_pegboard.PJTPointPegboard"] = {}
        self._values: dict = {}
        self._stale = False
        ptables.add_change_listener(self._changed)

    @_check_types.do
    def _changed(self, table_name: str, kind: str, row_ids: tuple, columns: frozenset | None) -> None:
        """
        A project table changed.

        :param table_name: The table.
        :type table_name: str

        :param kind: ``'insert'``, ``'change'`` or ``'delete'``.
        :type kind: str

        :param row_ids: The rows.
        :type row_ids: tuple

        :param columns: The columns changed; ``None`` unless *kind* is ``'change'``.
        :type columns: frozenset | None

        :returns: Nothing.
        :rtype: None
        """

        if table_name == 'projects':
            return

        if table_name == 'pjt_points_pegboard' and kind == 'delete':
            for row_id in row_ids:
                self._points.pop(row_id, None)

        if kind == 'change':
            if columns <= _ANGLE_COLUMNS:
                return

            if table_name in _POSITION_TABLES and columns <= _POSITION_COLUMNS:
                return

        self._stale = True

    @_check_types.do
    def _catch_up(self) -> None:
        """
        Drop what a change, or the loading of another project, has made out of date.

        :returns: Nothing.
        :rtype: None
        """

        if self._points_table is not self.ptables.pjt_points_pegboard_table:
            self._points_table = self.ptables.pjt_points_pegboard_table
            self._points = {}
            self._stale = True

        if self._stale:
            self._stale = False
            # a new dict, so that a value being worked out on another thread lands in the old one
            self._values = {}

    @_check_types.do
    def value(self, key: tuple, read: Callable) -> object:
        """
        Something about the project that does not change while things are only moved.

        :param key: What is asked for.
        :type key: tuple

        :param read: Works it out from the project tables; called only when it is not kept yet.
        :type read: Callable

        :returns: What *read* returned, now or earlier. It is shared: do not change it.
        """

        self._catch_up()
        values = self._values

        try:
            return values[key]
        except KeyError:
            value = values[key] = read()
            return value

    @_check_types.do
    def ends(self, chain_db_obj: "_pjt_bundle.PJTBundle | _pjt_wire.PJTWire | _pjt_cable.PJTCable") -> tuple[bytes, bytes]:
        """
        The board points a bundle, wire or cable runs between.

        :param chain_db_obj: The row.

        :returns: The start and stop point ids.
        :rtype: tuple[bytes, bytes]
        """

        return self.value(('ends', chain_db_obj.db_id), functools.partial(_read_ends, chain_db_obj))

    @_check_types.do
    def cable(self, cable_db_obj: "_pjt_cable.PJTCable") -> CableNotes:
        """
        What drawing a cable's split ends needs.

        :param cable_db_obj: The cable.
        :type cable_db_obj: :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

        :returns: The notes.
        :rtype: CableNotes
        """

        return self.value(('cable_notes', cable_db_obj.db_id), functools.partial(_read_cable, cable_db_obj))

    @_check_types.do
    def splice(self, splice_db_obj: "_pjt_splice.PJTSplice") -> SpliceNotes:
        """
        The points a solder sleeve lies on.

        :param splice_db_obj: The sleeve.
        :type splice_db_obj: :class:`~harness_designer.database.project_db.pjt_splice.PJTSplice`

        :returns: The notes.
        :rtype: SpliceNotes
        """

        return self.value(('splice_notes', splice_db_obj.db_id), functools.partial(_read_splice, splice_db_obj))

    @_check_types.do
    def stop_point3d_id(self, wire_db_obj: "_pjt_wire.PJTWire") -> bytes:
        """
        The 3D point a wire stops at.

        :param wire_db_obj: The wire.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: The point's row id.
        :rtype: bytes
        """

        return self.value(('wire_stop3d', wire_db_obj.db_id), functools.partial(_read_stop3d, wire_db_obj))

    @_check_types.do
    def point(self, point_id: bytes) -> "_point.Point":
        """
        The live position of a peg board point.

        The row is kept, not only its point: it is the row that writes a move of the point back.

        :param point_id: The point's row id.
        :type point_id: bytes

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        self._catch_up()
        row = self._points.get(point_id)

        if row is None:
            row = self._points[point_id] = self._points_table[point_id]

        return row.point

    @_check_types.do
    def xz(self, point_id: bytes) -> tuple[float, float]:
        """
        Where a peg board point is.

        :param point_id: The point's row id.
        :type point_id: bytes

        :returns: ``(x, z)``.
        :rtype: tuple[float, float]
        """

        point = self.point(point_id)
        return float(point.x), float(point.z)

    @_check_types.do
    def _read_route(self, chain_id: bytes, path_table: "_pjt_bundle_path.PJTBundlePathsTable | _pjt_wire_path.PJTWirePathsTable | _pjt_cable_path.PJTCablePathsTable") -> list[RouteNode]:
        """
        A chain's peg board route as the project stores it.

        :param chain_id: The bundle, wire or cable.
        :type chain_id: bytes

        :param path_table: The route table of the chain's kind.

        :returns: The route, without the two ends.
        :rtype: list[RouteNode]
        """

        if isinstance(path_table, _pjt_bundle_path.PJTBundlePathsTable):
            return [RouteNode(point_id, self.point(point_id)) for point_id in path_table.point_ids(chain_id, 'pegboard')]

        return [
            RouteNode(
                row.point_id, self.point(row.point_id), row.bundle_id, row.concentric_id, row.transition_id,
                row.transition_branch_id)
            for row in path_table.for_wire(chain_id, 'pegboard')]

    @_check_types.do
    def stored_route(self, chain_id: bytes, path_table: "_pjt_bundle_path.PJTBundlePathsTable | _pjt_wire_path.PJTWirePathsTable | _pjt_cable_path.PJTCablePathsTable") -> list[RouteNode]:
        """
        A chain's peg board route as the project stores it.

        :param chain_id: The bundle, wire or cable.
        :type chain_id: bytes

        :param path_table: The route table of the chain's kind.

        :returns: The route, without the two ends. Do not change the list.
        :rtype: list[RouteNode]
        """

        self._catch_up()
        values = self._values
        key = ('route', chain_id)
        nodes = values.get(key)

        if nodes is None:
            nodes = values[key] = self._read_route(chain_id, path_table)

        return nodes

    @_check_types.do
    def route(self, chain_id: bytes, path_table: "_pjt_bundle_path.PJTBundlePathsTable | _pjt_wire_path.PJTWirePathsTable | _pjt_cable_path.PJTCablePathsTable") -> list[RouteNode]:
        """
        A chain's peg board route as it is now: a drag's own version of it while one is changing it.

        :param chain_id: The bundle, wire or cable.
        :type chain_id: bytes

        :param path_table: The route table of the chain's kind.

        :returns: The route, without the two ends. Do not change the list.
        :rtype: list[RouteNode]
        """

        overlay = _offline_store.overlay(chain_id)

        if overlay is not None:
            return overlay

        return self.stored_route(chain_id, path_table)


_board: RopeBoard | None = None
_board_lock = threading.Lock()


@_check_types.do
def board_for(ptables: "_pjt_bases.PJTTables") -> RopeBoard:
    """
    The board over a project's tables, made the first time it is asked for.

    :param ptables: The project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :returns: The board.
    :rtype: RopeBoard
    """

    global _board

    board = _board

    if board is None or board.ptables is not ptables:
        with _board_lock:
            board = _board

            if board is None or board.ptables is not ptables:
                board = _board = RopeBoard(ptables)

    return board
