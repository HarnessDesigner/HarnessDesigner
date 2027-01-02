# © 2025-2026 Kevin G. Schlosser

"""
Placed wires of a project: the table, the row object and the editor control.

Defines :class:`PJTWiresTable` (the ``pjt_wires`` table),
:class:`PJTWire` (one wire placed in a project) and
:class:`PJTWireControl` (the property tabs the object editor shows for a
selected wire), plus :func:`delete_layouts_at`, which removes the layout
markers at a waypoint.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable, Union as _Union

import weakref
from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from ..global_db import wire as _wire
from ..global_db import wire_conductor as _wire_conductor
from . import pjt_circuit as _pjt_circuit
from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
from ...geometry import line as _line
from .mixins import (
    WireOperatingTempMixin,
    StartStopPosition3DMixin, StartStopPosition3DControl,
    StartStopPosition2DMixin, StartStopPosition2DControl,
    StartStopPositionPegboardMixin, StartStopPositionPegboardControl,
    PartMixin,
    Visible3DMixin, Visible3DControl,
    Visible2DMixin, Visible2DControl,
    VisiblePegboardMixin,
    NameMixin, NameControl,
    NotesMixin, NotesControl,
    SmoothMixin, SmoothControl
)
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_bundle as _pjt_bundle
    from . import pjt_cable_conductor as _pjt_cable_conductor
    from . import pjt_point2d as _pjt_point2d
    from . import pjt_point3d as _pjt_point3d
    from . import pjt_point_pegboard as _pjt_point_pegboard
    from . import pjt_terminal as _pjt_terminal
    from . import pjt_wire_marker as _pjt_wire_marker
    from . import pjt_wire_layout as _pjt_wire_layout
    from . import pjt_wire_path as _pjt_wire_path
    from ...geometry import point as _point
    from ...objects import cable_conductor as _cable_conductor_obj
    from ...objects import wire as _wire_obj
    from ... import ui as _ui


@_check_types.do
def delete_layouts_at(layouts_table: "_pjt_wire_layout.PJTWireLayoutsTable",
                      id_field: str, point_id: bytes) -> None:
    """
    Delete every wire layout that references one waypoint point.

    A layout that has a live object is deleted through that object, so the
    3D and schematic teardown and the project's own ``wire_layouts`` list stay
    consistent. Otherwise the raw row is deleted.

    This is module level (not a :class:`PJTWire` method) so it can be reused
    anywhere a waypoint row is being removed without also deleting the owning
    wire, see ``wire_routing/reroute.py``.

    :param layouts_table: The project's wire layout table.
    :type layouts_table: :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayoutsTable`

    :param id_field: Column of the layout table to match against:

                     * ``point3d_id``: a 3D view waypoint
                     * ``point2d_id``: a schematic view waypoint
                     * ``point_pegboard_id``: a peg board view waypoint
    :type id_field: str

    :param point_id: Row id of the waypoint point.
    :type point_id: bytes
    """

    for row in layouts_table.select('id', **{id_field: point_id}):
        layout_db = layouts_table[row[0]]
        layout_obj = layout_db.get_object()
        if layout_obj is not None:
            layout_obj.delete()
        else:
            layout_db.delete()


class PJTWiresTable(PJTTableBase):
    """
    The ``pjt_wires`` table: every wire placed in the open project.

    Rows are returned as :class:`PJTWire` objects. The table class also owns the
    one :class:`PJTWireControl` editor widget that is shared by all wires (see
    :meth:`start_control`).
    """

    __table_name__ = 'pjt_wires'

    _control: "PJTWireControl" = None

    @property
    @_check_types.do
    def control(self) -> "PJTWireControl":
        """
        The editor control shared by every wire.

        :returns: The control created by :meth:`start_control`.
        :rtype: :class:`PJTWireControl`

        :raises RuntimeError: :meth:`start_control` has not been called yet.
        """

        if self._control is None:
            raise RuntimeError('sanity check')

        return self._control

    @classmethod
    @_check_types.do
    def start_control(cls, mainframe: "_ui.MainFrame") -> None:
        """
        Create the shared wire editor control, hidden.

        Called once when the main window is built.

        :param mainframe: Main application window, the parent of the control.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        cls._control = PJTWireControl(mainframe)
        cls._control.hide()

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Check the stored ``pjt_wires`` table against its schema definition.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import wires

        return wires.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_wires`` table in the database.
        """

        from ..create_database import wires

        wires.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the columns of an existing ``pjt_wires`` table up to date.
        """

        from ..create_database import wires

        wires.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTWire"]:
        """
        Iterate over the wires of the project.

        :returns: A generator that yields one :class:`PJTWire` per row.
        :rtype: Iterable[:class:`PJTWire`]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTWire(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTWire":
        """
        Get the wire with a given row id.

        :param item: Row id of the wire.
        :type item: int | bytes | str

        :returns: The wire row object.
        :rtype: :class:`PJTWire`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a ``str``; lookup by name is not supported.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTWire or item in self:
                return PJTWire(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, part_id: bytes, name: str, circuit_id: bytes | None, start_point3d_id: bytes | None, stop_point3d_id: bytes | None,
               start_point2d_id: bytes | None, stop_point2d_id: bytes | None, is_visible3d: bool, is_visible2d: bool,
               layer_view_point_id: bytes | None, layer_id: bytes | None, is_filler_wire: bool,
               cable_conductor_id: bytes | None = None) -> "PJTWire":
        """
        Add a new wire to the project.

        The columns not covered by the parameters are written with their starting
        values: no bundle or transition, no peg board end points, empty notes,
        visible on the peg board, and no smooth or operating temperature setting.
        The circuit's cached member lists are dropped afterwards.

        :param part_id: Catalog part id of the wire.
        :type part_id: bytes

        :param name: Name of the wire.
        :type name: str

        :param circuit_id: Circuit the wire belongs to, ``None`` for none.
        :type circuit_id: bytes | None

        :param start_point3d_id: 3D point row at the start of the wire.
        :type start_point3d_id: bytes | None

        :param stop_point3d_id: 3D point row at the end of the wire.
        :type stop_point3d_id: bytes | None

        :param start_point2d_id: Schematic point row at the start of the wire.
        :type start_point2d_id: bytes | None

        :param stop_point2d_id: Schematic point row at the end of the wire.
        :type stop_point2d_id: bytes | None

        :param is_visible3d: Whether the wire is shown in the 3D view.
        :type is_visible3d: bool

        :param is_visible2d: Whether the wire is shown in the schematic view.
        :type is_visible2d: bool

        :param layer_view_point_id: Schematic point row used for the wire's
                                    position in the layer view, or ``None``.
        :type layer_view_point_id: bytes | None

        :param layer_id: Concentric layer the wire is in, or ``None``.
        :type layer_id: bytes | None

        :param is_filler_wire: Whether the wire only fills space in a bundle.
        :type is_filler_wire: bool

        :param cable_conductor_id: The ``pjt_cable_conductors`` row this wire is a
                                   lead of, ``None`` for an ordinary wire.
        :type cable_conductor_id: bytes | None

        :returns: The new wire.
        :rtype: :class:`PJTWire`
        """

        db_id = PJTTableBase.insert(
            self, part_id=part_id, name=name, circuit_id=circuit_id,
            start_point3d_id=start_point3d_id, stop_point3d_id=stop_point3d_id,
            start_point2d_id=start_point2d_id, stop_point2d_id=stop_point2d_id,
            is_visible3d=int(is_visible3d), is_visible2d=int(is_visible2d),
            layer_view_point_id=layer_view_point_id, layer_id=layer_id,
            is_filler_wire=int(is_filler_wire), bundle_id=None, transition_id=None,
            start_point_pegboard_id=None, stop_point_pegboard_id=None, notes='',
            is_visible_pegboard=1, smooth=None, operating_temp=None, cable_conductor_id=cable_conductor_id)

        self.db.pjt_circuits_table.members_changed(circuit_id)

        return PJTWire(self, db_id)

    @_check_types.do
    def leads_of(self, conductor_id: bytes) -> list["PJTWire"]:
        """
        Find every wire that is a lead of a cable conductor, or a piece of one.

        A lead with a splice or a wire service loop in it is two or more wires. The
        lead proper of each split end is the one whose stop is the conductor's split
        point.

        :param conductor_id: Row id in ``pjt_cable_conductors``.
        :type conductor_id: bytes

        :returns: The wires that carry this conductor id.
        :rtype: list[:class:`PJTWire`]
        """

        return [self[row[0]] for row in self.select('id', cable_conductor_id=conductor_id)]

    @_check_types.do
    def point_past_loops(self, point3d_id: bytes) -> bytes:
        """
        Find where a wire really goes from one of its 3D end points.

        A wire service loop cuts a wire into pieces, so a piece can end on a loop
        rather than on what the wire is attached to. This follows the loops, and
        the pieces on the far side of them, to the end of the last piece.

        :param point3d_id: Row id of a wire's 3D start or stop point.
        :type point3d_id: bytes

        :returns: The point at that end of the whole wire; *point3d_id* itself
                  when it is not on a loop.
        :rtype: bytes
        """

        loops = self.db.pjt_wire_service_loops_table
        seen = set()

        while point3d_id not in seen:
            seen.add(point3d_id)

            across = (loops.select('stop_point3d_id', start_point3d_id=point3d_id)
                      or loops.select('start_point3d_id', stop_point3d_id=point3d_id))

            if not across:
                break

            other = across[0][0]
            piece = (self.select('start_point3d_id', stop_point3d_id=other)
                     or self.select('stop_point3d_id', start_point3d_id=other))

            if not piece:
                return other

            point3d_id = piece[0][0]

        return point3d_id

    @_check_types.do
    def find_by_start_point3d_id(self, point3d_id: bytes) -> _Union["PJTWire", None]:
        """
        Find the wire whose 3D start point is a given point row.

        Used to find "the next wire in the chain" from a wire's own
        ``stop_point3d_id``. This is a single row lookup, not a chain walk.

        :param point3d_id: 3D point row id.
        :type point3d_id: bytes

        :returns: The first wire that starts there, or ``None`` when no wire does
                  (end of chain, or a bare or terminal-attached endpoint).
        :rtype: :class:`PJTWire` | None
        """

        db_ids = self.select('id', start_point3d_id=point3d_id)

        if not db_ids:
            return None

        return self[db_ids[0][0]]

    @_check_types.do
    def find_by_stop_point3d_id(self, point3d_id: bytes) -> _Union["PJTWire", None]:
        """
        Find the wire whose 3D stop point is a given point row.

        Used at wire creation time to find the predecessor of a new wire's start
        point, that is, whether it continues an existing wire's stripe pattern.

        :param point3d_id: 3D point row id.
        :type point3d_id: bytes

        :returns: The first wire that ends there, or ``None`` when no wire does
                  (a fresh chain start, or a bare or terminal-attached endpoint).
        :rtype: :class:`PJTWire` | None
        """

        db_ids = self.select('id', stop_point3d_id=point3d_id)

        if not db_ids:
            return None

        return self[db_ids[0][0]]


@capturable()
class PJTWire(PJTEntryBase, StartStopPosition3DMixin, PartMixin, StartStopPosition2DMixin,
              StartStopPositionPegboardMixin,
              Visible3DMixin, Visible2DMixin, VisiblePegboardMixin, NameMixin, NotesMixin, SmoothMixin,
              WireOperatingTempMixin):
    """
    One wire placed in a project (a row of ``pjt_wires``).

    A wire runs from a start point to a stop point in each of the 3D, schematic
    and peg board views, through that view's own interior waypoints (kept in
    ``pjt_wire_paths``). Its catalog part gives colour, size and resistance; for
    a cable lead the part is the cable conductor's. A wire can also belong to a
    circuit, run through bundles and carry wire markers.
    """

    _table: PJTWiresTable = None

    @_check_types.do
    def get_object(self) -> _Union["_wire_obj.Wire", "_cable_conductor_obj.CableConductor", None]:
        """
        Get the live scene object of this wire.

        :returns: The wire object, or ``None`` when none is attached.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | :class:`~harness_designer.objects.cable_conductor.CableConductor` | None
        """

        if self._obj is not None:
            return self._obj()

        return self._obj

    @_check_types.do
    def __release_obj_ref(self, _: weakref.ref) -> None:
        """
        Forget the scene object once it has been garbage collected.

        :param _: The dead weak reference, unused.
        :type _: :class:`weakref.ref`
        """

        self._obj = None

    @_check_types.do
    def set_object(self, obj: _Union["_wire_obj.Wire", "_cable_conductor_obj.CableConductor", None]) -> None:
        """
        Attach the live scene object to this row.

        Only a weak reference is kept. Callbacks registered with
        :meth:`bind_object` are run with the new object.

        :param obj: The wire object, or ``None`` to detach.
        :type obj: :class:`~harness_designer.objects.wire.Wire` | :class:`~harness_designer.objects.cable_conductor.CableConductor` | None
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @_check_types.do
    def delete(self) -> None:
        """
        Delete this wire row, its layouts, markers and route.

        The waypoint point rows themselves are left alone, deliberately. A waypoint
        point is not necessarily owned by this wire alone: a terminal's or cavity's
        own back-routing point is tagged as a waypoint on whichever wire is its
        *first* attached wire (see ``Terminal.add_wire`` and
        ``_own_or_cloned_point_id``; the first wire reuses that shared point
        directly, with no clone), so deleting it here would silently corrupt the
        terminal's or cavity's own stored point reference the next time a wire is
        attached. This was confirmed 2026-09-01: deleting a wire left a terminal's
        ``wire_point3d_id`` pointing at a deleted row, crashing the next add-wire
        attempt on that terminal with an ``IndexError`` deep in
        ``Terminal.add_wire``. There is no general way at delete time to tell this
        wire's exclusive waypoint from a shared anchor point borrowed as a
        waypoint, so neither is deleted here.

        Orphaned points are meant to be swept up later instead (see ``TODO.md``) by
        a project-wide pass that checks whether a point is still referenced by
        anything before removing it, run at project close or on an interval. That
        pass is not written yet.

        This wire's route rows (``pjt_wire_paths``) are deleted here, in every view.
        The :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayout`
        markers at its waypoints are also deleted here, because there is no cascade
        delete to rely on and a layout left behind would be a dangling, meaningless
        marker that nothing can ever reuse. Start and stop are never touched: they
        are owned by whatever terminal, splice, service loop or other wire the
        endpoint is attached to.

        Every wire marker on this wire (see :attr:`wire_markers`) is deleted too,
        since a marker means nothing without the wire it labels. A marker's delete
        never touches its own point rows, under the same rule that no object delete
        removes points directly (see ``TODO.md``).

        The circuit's cached member lists are dropped last.
        """

        circuit_id = self.circuit_id
        layouts_table = self._table.db.pjt_wire_layouts_table

        for point in self.waypoints3d:
            delete_layouts_at(layouts_table, 'point3d_id', point.db_id)

        for point in self.waypoints2d:
            delete_layouts_at(layouts_table, 'point2d_id', point.db_id)

        for point in self.waypoints_pegboard:
            delete_layouts_at(layouts_table, 'point_pegboard_id', point.db_id)

        for marker in self.wire_markers:
            marker.delete()

        self._table.db.pjt_wire_paths_table.delete_for_wire(self.db_id)

        super().delete()

        self._table.db.pjt_circuits_table.members_changed(circuit_id)

    @property
    @dump_property(severity=2)
    @_check_types.do
    def terminals(self) -> list["_pjt_terminal.PJTTerminal"]:
        """
        The terminals at the two 3D ends of this wire.

        A terminal is found when its ``wire_point3d_id`` is the wire's start or stop
        point.

        :returns: Zero, one or two terminals, the start end's first.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal`]
        """

        start_position_id = self.start_position3d_id
        stop_position_id = self.stop_position3d_id

        start_position_ids = self.table.db.pjt_terminals_table.select('id', wire_point3d_id=start_position_id)
        stop_position_ids = self.table.db.pjt_terminals_table.select('id', wire_point3d_id=stop_position_id)

        res = []

        if start_position_ids:
            res.append(self.table.db.pjt_terminals_table[start_position_ids[0][0]])

        if stop_position_ids:
            res.append(self.table.db.pjt_terminals_table[stop_position_ids[0][0]])

        return res

    @property
    @_check_types.do
    def wire_markers(self) -> list["_pjt_wire_marker.PJTWireMarker"]:
        """
        The wire markers placed on this wire.

        :returns: Every marker row whose ``wire_id`` is this wire.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_wire_marker.PJTWireMarker`]
        """

        db_ids = self._table.db.pjt_wire_markers_table.select('id', wire_id=self.db_id)
        res = []
        for db_id in db_ids:
            res.append(self._table.db.pjt_wire_markers_table[db_id[0]])

        return res

    _stored_layer_view_position: _Union["_pjt_point2d.PJTPoint2D", None, DefaultStoredValueType] = DefaultStoredValue

    @property
    @_check_types.do
    def layer_view_position(self) -> "_point.Point":
        """
        Position of the wire in the layer view.

        The point row is cached after the first read, and the wire's scene object,
        when there is one, is registered with that row.

        :returns: The point, or ``None`` when the wire has no layer view point.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        if self._stored_layer_view_position is DefaultStoredValue:
            point_id = self.layer_view_position_id

            if point_id is None:
                self._stored_layer_view_position = None
            else:
                self._stored_layer_view_position = self._table.db.pjt_points2d_table[point_id]

        if self._stored_layer_view_position is not None:
            if self._obj is not None:
                self._stored_layer_view_position.add_object(self._obj())

            point = self._stored_layer_view_position.point
        else:
            point = None

        return point

    @property
    @_check_types.do
    def layer_view_position_id(self) -> bytes | None:
        """
        Row id of the schematic point used in the layer view.

        :returns: The ``layer_view_point_id`` column, ``None`` when unset.
        :rtype: bytes | None
        """

        return self._table.select('layer_view_point_id', id=self._db_id)[0][0]

    @layer_view_position_id.setter
    @_check_types.do
    def layer_view_position_id(self, value: bytes) -> None:
        """
        Set the layer view point and drop the cached position.

        :param value: Schematic point row id.
        :type value: bytes
        """

        self._stored_layer_view_position = DefaultStoredValue

        self._table.update(self._db_id, layer_view_point_id=value)
        self._populate('layer_view_position_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def layer_id(self) -> bytes | None:
        """
        Concentric layer the wire is in.

        :returns: The layer row id, ``None`` when the wire is in no layer.
        :rtype: bytes | None
        """

        return self._table.select('layer_id', id=self._db_id)[0][0]

    @layer_id.setter
    @_check_types.do
    def layer_id(self, value: bytes | None) -> None:
        """
        Set the concentric layer the wire is in.

        :param value: Layer row id, or ``None``.
        :type value: bytes | None
        """

        self._table.update(self._db_id, layer_id=value)
        self._populate('layer_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def is_filler_wire(self) -> bool:
        """
        Whether the wire only fills space in a bundle.

        :returns: The stored flag.
        :rtype: bool
        """

        return bool(self._table.select('is_filler_wire', id=self._db_id)[0][0])

    @is_filler_wire.setter
    @_check_types.do
    def is_filler_wire(self, value: bool) -> None:
        """
        Set whether the wire is a filler wire.

        :param value: The new flag.
        :type value: bool
        """

        self._table.update(self._db_id, is_filler_wire=int(value))
        self._populate('is_filler_wire')

    @property
    @_check_types.do
    def route_table(self) -> "_pjt_wire_path.PJTWirePathsTable":
        """
        The table the wire's route is stored in.

        :returns: The wire route table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_wire_path.PJTWirePathsTable`
        """

        return self._table.db.pjt_wire_paths_table

    @property
    @_check_types.do
    def waypoints3d(self) -> list["_pjt_point3d.PJTPoint3D"]:
        """
        Every interior 3D waypoint on this wire, in chain order.

        Start and stop themselves are not included, see ``start_position3d`` and
        ``stop_position3d``.

        :returns: The 3D point rows of the waypoints.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_point3d.PJTPoint3D`]
        """

        points_table = self._table.db.pjt_points3d_table
        point_ids = self._table.db.pjt_wire_paths_table.point_ids(self.db_id, '3d')

        return [points_table[point_id] for point_id in point_ids]

    @property
    @_check_types.do
    def waypoints2d(self) -> list["_pjt_point2d.PJTPoint2D"]:
        """
        Every interior schematic waypoint on this wire, in chain order.

        Start and stop themselves are not included, see ``start_position2d`` and
        ``stop_position2d``.

        :returns: The schematic point rows of the waypoints.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_point2d.PJTPoint2D`]
        """

        points_table = self._table.db.pjt_points2d_table
        point_ids = self._table.db.pjt_wire_paths_table.point_ids(self.db_id, '2d')

        return [points_table[point_id] for point_id in point_ids]

    @property
    @_check_types.do
    def waypoints_pegboard(self) -> list["_pjt_point_pegboard.PJTPointPegboard"]:
        """
        Every interior peg board waypoint on this wire, in chain order.

        Start and stop themselves are not included, see
        ``start_position_pegboard`` and ``stop_position_pegboard``. These are
        independent of :attr:`waypoints3d` and :attr:`waypoints2d`; the number of
        waypoints can differ in each view.

        :returns: The peg board point rows of the waypoints.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_point_pegboard.PJTPointPegboard`]
        """

        points_table = self._table.db.pjt_points_pegboard_table
        point_ids = self._table.db.pjt_wire_paths_table.point_ids(self.db_id, 'pegboard')

        return [points_table[point_id] for point_id in point_ids]

    @property
    @_check_types.do
    def bundles(self) -> list["_pjt_bundle.PJTBundle"]:
        """
        Every bundle this wire runs through.

        A wire is judged the way a bundle judges its own ``wires``: by the
        ``bundle_id`` tag on the wire's route rows, or, for a bundle none of whose
        wires carry the tag, by its concentric layers.

        :returns: The bundles; empty for a wire that is in none (it hangs in free
                  air).
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`]
        """

        db = self._table.db
        bundle_ids = list(db.pjt_wire_paths_table.bundle_ids_for_wire(self.db_id))

        for row in db.pjt_concentric_wires_table.select('layer_id', wire_id=self.db_id):
            concentric_id = db.pjt_concentric_layers_table.select('concentric_id', id=row[0])[0][0]

            for found in db.pjt_concentrics_table.select('bundle_id', id=concentric_id):
                bundle_id = found[0]

                # a bundle whose wires carry the route tag lists only those (PJTBundle.wires), so the
                # concentric layers only make a wire a member of a bundle nobody tagged
                if (bundle_id is not None and bundle_id not in bundle_ids
                        and not db.pjt_wire_paths_table.wire_ids_for_bundle(bundle_id)):
                    bundle_ids.append(bundle_id)

        return [db.pjt_bundles_table[bundle_id] for bundle_id in bundle_ids]

    @property
    @_check_types.do
    def length_mm(self) -> float:
        """
        Routed length of the wire in the 3D view, in millimeters.

        The sum of every segment from the start, through each interior waypoint in
        order, to the stop, not the straight line between the two ends, since a wire
        can have any number of bends between them.

        :returns: The length in millimeters.
        :rtype: float
        """

        points = [self.start_position3d, *(p.point for p in self.waypoints3d), self.stop_position3d]

        total = 0.0
        for a, b in zip(points, points[1:]):
            total += _line.Line(a, b).length()

        return total

    @property
    @_check_types.do
    def length_m(self) -> float:
        """
        Routed length of the wire in meters.

        :returns: :attr:`length_mm` divided by 1000.
        :rtype: float
        """

        return self.length_mm / 1000.0

    @property
    @_check_types.do
    def length_ft(self) -> float:
        """
        Routed length of the wire in feet.

        :returns: :attr:`length_m` converted to feet.
        :rtype: float
        """

        return self.length_m * 3.28084

    @property
    @_check_types.do
    def weight_g(self) -> float:
        """
        Weight of the wire in grams.

        :returns: The part's grams per meter times :attr:`length_m`.
        :rtype: float
        """

        return self.part.weight_g_m * self.length_m

    @property
    @_check_types.do
    def weight_lb(self) -> float:
        """
        Weight of the wire in pounds.

        :returns: The part's pounds per foot times :attr:`length_ft`.
        :rtype: float
        """

        return self.part.weight_lb_ft * self.length_ft

    @property
    @_check_types.do
    def resistance(self) -> float:
        """
        Resistance of the whole routed wire, in ohms.

        The routed length through every waypoint is used, not the straight line
        between the two ends, which is shorter for any wire with a bend.

        :returns: The resistance in ohms.
        :rtype: float
        """

        # The routed length, through every waypoint -- not the straight line
        # between the two ends, which is shorter for any wire with a bend.
        return self._resistance_over(self.length_mm)

    @_check_types.do
    def _resistance_over(self, length_mm: float) -> float:
        """
        Resistance of a given length of this wire, in ohms.

        This is :attr:`resistance` for a length the caller already has: working out
        ``length_mm`` can mean walking the whole route, so ``part_data()`` does it
        once and hands the number to everything that needs it.

        :param length_mm: The length in millimeters.
        :type length_mm: float

        :returns: The resistance in ohms.
        :rtype: float
        """

        resistance = self.part.resistance_1km
        # resistance per millimeter
        resistance /= 1000000.0

        return resistance * length_mm

    @property
    @_check_types.do
    def load(self) -> float:
        """
        The current, in amps, that flows through this wire.

        It is what every load terminal beyond the wire draws, at the voltage that
        actually reaches them (the voltage terminal's voltage less the drop up to
        here). Nothing between the voltage terminal and this wire is part of the
        number.

        :returns: The current in amps; ``0.0`` when the wire is in no circuit or
                  its circuit has no voltage terminal.
        :rtype: float
        """

        circuit_id = self.circuit_id
        if circuit_id is None:
            return 0.0

        return self._table.db.pjt_circuits_table[circuit_id].load_at(self)

    @property
    @_check_types.do
    def table(self) -> PJTWiresTable:
        """
        The table this wire row belongs to.

        :returns: The wires table.
        :rtype: :class:`PJTWiresTable`
        """

        return self._table

    @property
    @dump_property(severity=2)
    @_check_types.do
    def circuit(self) -> _pjt_circuit.PJTCircuit | None:
        """
        The circuit this wire belongs to.

        :returns: The circuit row, or ``None`` when the wire is in no circuit.
        :rtype: :class:`~harness_designer.database.project_db.pjt_circuit.PJTCircuit` | None
        """

        circuit_id = self.circuit_id
        if circuit_id is not None:
            return self._table.db.pjt_circuits_table[circuit_id]

    @property
    @_check_types.do
    def has_stripe(self) -> bool:
        """
        Whether the wire's part has a stripe colour.

        :returns: ``True`` when the part's ``stripe_color_id`` is an ``int``.
        :rtype: bool
        """

        return isinstance(self.part.stripe_color_id, int)

    @property
    @_check_types.do
    def circuit_id(self) -> bytes | None:
        """
        Row id of the circuit the wire belongs to.

        :returns: The circuit id, ``None`` when the wire is in no circuit.
        :rtype: bytes | None
        """

        return self._table.select('circuit_id', id=self._db_id)[0][0]

    @circuit_id.setter
    @_check_types.do
    def circuit_id(self, value: bytes | None) -> None:
        """
        Put the wire in a circuit, or take it out.

        The cached member lists of the old and the new circuit are dropped. A change
        to a circuit also spreads to every object connected to this wire.

        :param value: Circuit row id, or ``None`` for no circuit.
        :type value: bytes | None
        """

        old_circuit_id = self.circuit_id

        self._table.update(self._db_id, circuit_id=value)
        self._populate('circuit_id')

        circuits_table = self._table.db.pjt_circuits_table
        circuits_table.members_changed(old_circuit_id, value)

        # a circuit that is added or changes reaches every connected object
        if value != old_circuit_id:
            circuits_table.propagate(self, value)

    _stored_cable_conductor_id: bytes | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def cable_conductor_id(self) -> bytes | None:
        """
        The cable conductor this wire is a lead of, or a piece of a lead of.

        A lead is the piece of a cable's conductor between a terminal or splice and
        the plane where the conductor leaves the cable's trunk. A splice or a wire
        service loop in a lead splits it, and every piece keeps this id (the lead
        proper is the one that ends on the split plane). The value is cached after
        the first read.

        :returns: The ``pjt_cable_conductors`` row id, ``None`` for an ordinary
                  wire.
        :rtype: bytes | None
        """

        if self._stored_cable_conductor_id is DefaultStoredValue:
            self._stored_cable_conductor_id = self._table.select('cable_conductor_id', id=self._db_id)[0][0]

        return self._stored_cable_conductor_id

    @cable_conductor_id.setter
    @_check_types.do
    def cable_conductor_id(self, value: bytes | None) -> None:
        """
        Make this wire a lead of a conductor, or an ordinary wire again.

        The cached part is dropped, since the part follows the conductor.

        :param value: The conductor row's id, or ``None``.
        :type value: bytes | None
        """

        self._stored_cable_conductor_id = value
        self._stored_part = DefaultStoredValue

        self._table.update(self._db_id, cable_conductor_id=value)
        self._populate('cable_conductor_id')

    @property
    @_check_types.do
    def is_cable_lead(self) -> bool:
        """
        Whether this wire is a lead of a cable's conductor, or a piece of one.

        :returns: ``True`` when :attr:`cable_conductor_id` is set.
        :rtype: bool
        """

        return self.cable_conductor_id is not None

    @property
    @_check_types.do
    def cable_conductor(self) -> "_pjt_cable_conductor.PJTCableConductor | None":
        """
        The conductor this wire is a lead of.

        :returns: The conductor row, ``None`` for an ordinary wire.
        :rtype: :class:`~harness_designer.database.project_db.pjt_cable_conductor.PJTCableConductor` | None
        """

        conductor_id = self.cable_conductor_id

        if conductor_id is None:
            return None

        return self._table.db.pjt_cable_conductors_table[conductor_id]

    _stored_part: _wire.Wire | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def part(self) -> _wire.Wire | _wire_conductor.WireConductor | None:
        """
        The catalog part of the wire.

        For a lead of a cable's conductor this is that conductor's part (a
        :class:`~harness_designer.database.global_db.wire_conductor.WireConductor`,
        which answers what a ``Wire`` does). The part is cached, and the wire's scene
        object, when there is one, is registered with it.

        :returns: The part, or ``None`` when the wire has no part id.
        :rtype: :class:`~harness_designer.database.global_db.wire.Wire` | :class:`~harness_designer.database.global_db.wire_conductor.WireConductor` | None
        """

        if self._stored_part is DefaultStoredValue:
            part_id = self.part_id

            if part_id is None:
                self._stored_part = None
            else:
                conductor = self.cable_conductor

                if conductor is None:
                    self._stored_part = self._table.db.global_db.wires_table[part_id]
                else:
                    self._stored_part = conductor.part

        if self._stored_part is not None:
            if self._obj is not None:
                self._stored_part.add_object(self._obj())

        return self._stored_part


class PJTWireControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor for one wire.

    The tabs are General, Info, Position, Visible, Circuit and Part. Each tab is
    filled from the wire only when it is first shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`).
    Cable conductors are edited with this same control.
    """

    @_check_types.do
    def _update_position3d(self, _: "_point.Point") -> None:
        """
        Refresh the length, weight and resistance readouts.

        Bound to the wire's 3D start and stop points, so it runs when either moves.

        :param _: The point that changed, unused.
        :type _: :class:`~harness_designer.geometry.point.Point`
        """

        self.length_mm_ctrl.SetValue(str(self.db_obj.length_mm))
        self.length_m_ctrl.SetValue(str(self.db_obj.length_m))
        self.length_ft_ctrl.SetValue(str(self.db_obj.length_ft))
        self.weight_g_ctrl.SetValue(str(self.db_obj.weight_g))
        self.weight_lb_ctrl.SetValue(str(self.db_obj.weight_lb))
        self.resistance_ctrl.SetValue(str(self.db_obj.resistance))

    @_check_types.do
    def set_obj(self, db_obj: PJTWire | None) -> None:
        """
        Show a different wire in the control.

        The callbacks bound to the previous wire's end points are removed first.

        :param db_obj: The wire to edit, or ``None`` to clear the control.
        :type db_obj: :class:`PJTWire` | None
        """

        if self.db_obj is not None:
            self.db_obj.start_position3d.unbind(self._update_position3d)
            self.db_obj.stop_position3d.unbind(self._update_position3d)
        self._lazy_set_obj(db_obj)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill one tab from the current wire.

        The Part tab of a cable lead or cable conductor shows the cable's catalog
        wire, whose Conductors tab edits the conductors. Loading the Position tab
        also binds :meth:`_update_position3d` to the wire's end points.

        :param index: Index of the tab to fill.
        :type index: int
        """

        page = self.widget(index)
        if page is self._general_page:
            self.name_ctrl.set_obj(self.db_obj)
            self.note_ctrl.set_obj(self.db_obj)
            self.smooth_ctrl.set_obj(self.db_obj)
            if self.db_obj is None:
                self.is_filler_wire_ctrl.SetValue(False)
                self.is_filler_wire_ctrl.setEnabled(False)
            else:
                self.is_filler_wire_ctrl.SetValue(self.db_obj.is_filler_wire)
                self.is_filler_wire_ctrl.setEnabled(True)
        elif page is self._info_page:
            if self.db_obj is None:
                self.length_mm_ctrl.SetValue('')
                self.length_m_ctrl.SetValue('')
                self.length_ft_ctrl.SetValue('')
                self.weight_g_ctrl.SetValue('')
                self.weight_lb_ctrl.SetValue('')
                self.resistance_ctrl.SetValue('')
            else:
                self.length_mm_ctrl.SetValue(str(self.db_obj.length_mm))
                self.length_m_ctrl.SetValue(str(self.db_obj.length_m))
                self.length_ft_ctrl.SetValue(str(self.db_obj.length_ft))
                self.weight_g_ctrl.SetValue(str(self.db_obj.weight_g))
                self.weight_lb_ctrl.SetValue(str(self.db_obj.weight_lb))
                self.resistance_ctrl.SetValue(str(self.db_obj.resistance))
        elif page is self._position_page:
            self.position2d_ctrl.set_obj(self.db_obj)
            self.position3d_ctrl.set_obj(self.db_obj)
            self.position_pegboard_ctrl.set_obj(self.db_obj)
            if self.db_obj is not None:
                self.db_obj.start_position3d.bind(self._update_position3d)
                self.db_obj.stop_position3d.bind(self._update_position3d)
        elif page is self._visible_page:
            self.visible2d_ctrl.set_obj(self.db_obj)
            self.visible3d_ctrl.set_obj(self.db_obj)
        elif page is self._circuit_page:
            self.circuit_ctrl.set_obj(self.db_obj)
        elif page is self._part_page:
            part = None if self.db_obj is None else self.db_obj.part

            # the part of a lead or of a cable's conductor is one conductor of the cable: the Part tab shows the cable's wire, whose
            # Conductors tab edits the conductors
            if isinstance(part, (_wire_conductor.WireConductor, _wire_conductor.ShieldConductor)):
                part = part.wire

            self.wire_ctrl.set_obj(part)
        self._tab_loaded[index] = True

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the tabs and their property widgets.

        No wire is shown until :meth:`set_obj` is called.

        :param parent: Widget that owns the control.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: PJTWire | None = None

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')
        self.name_ctrl = NameControl(general_page)
        self.note_ctrl = NotesControl(general_page)
        self.smooth_ctrl = SmoothControl(general_page)
        self.is_filler_wire_ctrl = _prop_ctrls.BoolProperty(general_page, 'Is Filler Wire')

        general_page.addWidget(self.name_ctrl)
        general_page.addWidget(self.note_ctrl)
        general_page.addWidget(self.smooth_ctrl)
        general_page.addWidget(self.is_filler_wire_ctrl)

        self._position_page = position_page = _prop_ctrls.Category(self, 'Position')

        self.position2d_ctrl = StartStopPosition2DControl(position_page)
        self.position3d_ctrl = StartStopPosition3DControl(position_page)
        self.position_pegboard_ctrl = StartStopPositionPegboardControl(position_page)

        position_page.addWidget(self.position2d_ctrl)
        position_page.addWidget(self.position3d_ctrl)
        position_page.addWidget(self.position_pegboard_ctrl)

        self._visible_page = visible_page = _prop_ctrls.Category(self, 'Visible')
        self.visible2d_ctrl = Visible2DControl(visible_page)
        self.visible3d_ctrl = Visible3DControl(visible_page)

        visible_page.addWidget(self.visible2d_ctrl)
        visible_page.addWidget(self.visible3d_ctrl)

        self._info_page = info_page = _prop_ctrls.Category(self, 'Info')

        length_group = _prop_ctrls.Property(info_page, 'Length', orientation='vertical')
        info_page.addWidget(length_group)

        self.length_mm_ctrl = _prop_ctrls.StringProperty(length_group, 'Millimeter', read_only=True)
        self.length_m_ctrl = _prop_ctrls.StringProperty(length_group, 'Meter', read_only=True)
        self.length_ft_ctrl = _prop_ctrls.StringProperty(length_group, 'Foot', read_only=True)

        length_group.addWidget(self.length_mm_ctrl)
        length_group.addWidget(self.length_m_ctrl)
        length_group.addWidget(self.length_ft_ctrl)

        weight_group = _prop_ctrls.Property(info_page, 'Weight', orientation='vertical')
        info_page.addWidget(weight_group)

        self.weight_g_ctrl = _prop_ctrls.StringProperty(weight_group, 'Gram', read_only=True)
        self.weight_lb_ctrl = _prop_ctrls.StringProperty(weight_group, 'Pound', read_only=True)

        weight_group.addWidget(self.weight_g_ctrl)
        weight_group.addWidget(self.weight_lb_ctrl)

        electrical_group = _prop_ctrls.Property(info_page, 'Electrical', orientation='vertical')
        info_page.addWidget(electrical_group)

        self.resistance_ctrl = _prop_ctrls.StringProperty(electrical_group, 'Resistance', units='Ω', read_only=True)

        electrical_group.addWidget(self.resistance_ctrl)

        self._circuit_page = circuit_page = _prop_ctrls.Category(self, 'Circuit')
        self.circuit_ctrl = _pjt_circuit.PJTCircuitControl(circuit_page)

        circuit_page.addWidget(self.circuit_ctrl)

        self._part_page = part_page = _prop_ctrls.Category(self, 'Part')
        self.wire_ctrl = _wire.WireControl(part_page)

        part_page.addWidget(self.wire_ctrl)

        for page in (
            general_page,
            info_page,
            position_page,
            visible_page,
            circuit_page,
            part_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
