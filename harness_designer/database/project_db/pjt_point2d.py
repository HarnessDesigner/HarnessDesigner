# © 2025-2026 Kevin G. Schlosser

"""
Rows of the schematic's 2D point table (``pjt_points2d``).

A point row is pure geometry shared by whatever references it. Its ``x``,
``y`` and ``z`` columns map one to one onto the axes of a live
:class:`~harness_designer.geometry.point.Point`. The schematic plane is X/Z,
so ``y`` is ``0.0``.
"""

from typing import Iterable as _Iterable

from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
from ...geometry import point as _point
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


class PJTPoints2DTable(PJTTableBase):
    """
    Table of the project's schematic (2D) points (``pjt_points2d``).
    """

    __table_name__ = 'pjt_points2d'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is out of step with its schema.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import points2d

        return points2d.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_points2d`` table in the database.
        """

        from ..create_database import points2d

        points2d.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Update the table's fields, migrating old rows to the ``z`` column.

        One-time migration: before ``z`` existed, the schematic plane's second axis
        lived in ``y`` and was mapped onto ``Point.z`` (with ``Point.y`` locked to
        0.0). When the table had no ``z`` column, every row's ``y`` value is moved
        into ``z`` and ``y`` is zeroed, so a ``Point`` reads the same position it
        always did.
        """

        from ..create_database import points2d

        had_z = 'z' in self._con.get_table_column_names(self.__table_name__)

        points2d.pjt_table.update_fields(self)

        if not had_z:
            # One-time migration. Before ``z`` existed, the schematic
            # plane's second axis lived in ``y`` and was mapped onto
            # ``Point.z`` (with ``Point.y`` locked to 0.0). Move every
            # existing row's value into ``z`` so ``Point`` reads the same
            # position it always did, then zero ``y`` to match.
            self._con.execute(f'UPDATE {self.__table_name__} SET z = y, y = 0.0;')
            self._con.commit()

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTPoint2D"]:
        """
        Iterate over the 2D point rows of the open project.

        :returns: Yields one :class:`PJTPoint2D` per row.
        :rtype: Iterable[PJTPoint2D]
        """

        for db_id in PJTTableBase.__iter__(self):
            point = PJTPoint2D(self, db_id)
            yield point

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTPoint2D":
        """
        Return the point row with the given database id.

        :param item: Row id to look up. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`PJTPoint2D`

        :raises KeyError: ``item`` is not an ``int`` or ``bytes``.

        :raises IndexError: No row has that id.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTPoint2D or item in self:
                return PJTPoint2D(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, x: float | int, y: float | int, z: float | int) -> "PJTPoint2D":
        """
        Add a point row.

        A point is pure geometry: it carries no owner and no order. Which
        wires/bundles use it, and where in their routes, is stored in
        ``pjt_wire_paths``/``pjt_bundle_paths``, not here.

        :param x: X coordinate.
        :type x: float | int

        :param y: Y coordinate.
        :type y: float | int

        :param z: Z coordinate.
        :type z: float | int

        :returns: The new point row.
        :rtype: :class:`PJTPoint2D`
        """

        db_id = PJTTableBase.insert(self, x=float(x), y=float(y), z=float(z), parent_point_id=None)
        return PJTPoint2D(self, db_id)


@capturable()
class PJTPoint2D(PJTEntryBase):
    """
    One schematic (2D) point of a project.

    :attr:`point` gives the live
    :class:`~harness_designer.geometry.point.Point` bound to this row; moving
    that point writes the new coordinates back to the database. The coordinate
    properties cache the stored values on the instance.
    """

    _table: PJTPoints2DTable = None

    @property
    @_check_types.do
    def table(self) -> PJTPoints2DTable:
        """
        Return the table this row belongs to.

        :returns: The owning table.
        :rtype: :class:`PJTPoints2DTable`
        """

        return self._table

    _stored_x: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def x(self) -> float:
        """
        Return the X coordinate, read from the database once and then cached.

        :returns: The X coordinate.
        :rtype: float
        """

        if self._stored_x is DefaultStoredValue:
            self._stored_x = self._table.select('x', id=self._db_id)[0][0]

        return self._stored_x

    @x.setter
    @_check_types.do
    def x(self, value: float) -> None:
        """
        Cache and store the X coordinate.

        :param value: The new X coordinate.
        :type value: float
        """

        self._stored_x = value
        self._table.update(self._db_id, x=value)

    _stored_y: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def y(self) -> float:
        """
        Return the Y coordinate, read from the database once and then cached.

        :returns: The Y coordinate.
        :rtype: float
        """

        if self._stored_y is DefaultStoredValue:
            self._stored_y = self._table.select('y', id=self._db_id)[0][0]

        return self._stored_y

    @y.setter
    @_check_types.do
    def y(self, value: float) -> None:
        """
        Cache and store the Y coordinate.

        :param value: The new Y coordinate.
        :type value: float
        """

        self._stored_y = value
        self._table.update(self._db_id, y=value)

    _stored_z: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def z(self) -> float:
        """
        Return the Z coordinate, read from the database once and then cached.

        :returns: The Z coordinate.
        :rtype: float
        """

        if self._stored_z is DefaultStoredValue:
            self._stored_z = self._table.select('z', id=self._db_id)[0][0]

        return self._stored_z

    @z.setter
    @_check_types.do
    def z(self, value: float) -> None:
        """
        Cache and store the Z coordinate.

        :param value: The new Z coordinate.
        :type value: float
        """

        self._stored_z = value
        self._table.update(self._db_id, z=value)

    _stored_point2d: _point.Point = None

    @property
    @_check_types.do
    def point(self) -> _point.Point:
        """
        Return the live point for this row.

        Built on first access and cached. A row bound to a housing slot gets a
        point over its pool row; any other row gets a normal point (see section 15
        of the module docstring of ``pjt_housing``). The point's ``db_id`` is the
        row id followed by ``b'2d'``, and :meth:`_update_point` is bound to it so
        that moves are written to the database.

        :returns: The shared point of this row.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_point2d is None:
            # A row bound to a housing slot gets a Point over its pool row; any other row gets a
            # normal Point (module docstring of pjt_housing.py, section 15).
            point = self._table.db.slot_pools_schematic.build_point(self._db_id, self.db_id + b'2d')

            if point is None:
                x, y, z = self._table.select('x', 'y', 'z', id=self._db_id)[0]
                point = _point.Point(x, y, z, db_id=self.db_id + b'2d')

            self._stored_point2d = point
            self._stored_point2d.bind(self._update_point)

        return self._stored_point2d

    @_check_types.do
    def _update_point(self, point: _point.Point) -> None:
        """
        Write a moved point's coordinates back to this row.

        Bound as the callback of the point returned by :attr:`point`.

        :param point: The point that changed.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        x, y, z = point.as_float
        self._stored_x = x
        self._stored_y = y
        self._stored_z = z
        self._table.update(self._db_id, x=x, y=y, z=z)

    @_check_types.do
    def is_referenced(self) -> bool:
        """
        Return whether anything still references this point row.

        Checked by :meth:`delete` before actually removing the row.

        **Phased rollout (see TODO.md's "Safe point-deletion / ownership design
        spec" entry) -- wired in so far:**

        * Phase 1 (2026-09-02): ``pjt_concentric_wires``/``pjt_notes``.
        * 2026-12-27: ``pjt_bundle_cables``, a cable's place in a bundle's section.
        * Phase 5 (2026-09-02): the hub tables' own 2D columns --
          ``pjt_housings.point2d_id`` (identity anchor),
          ``pjt_cavities.point2d_id`` (identity anchor),
          ``pjt_terminals.point2d_id`` (identity anchor -- this terminal's own
          name-anchor position, distinct from ``wire_point2d_id`` below) and
          ``pjt_terminals.wire_point2d_id`` (the far end of the wire-stub line in the
          schematic view -- see ``objects/terminal.py``'s own docstring on why that
          is a separate point from ``point2d_id``).
        * Phase 6 (2026-09-02): ``pjt_wires`` -- own start/stop (forward reference)
          plus this point's own ``wire_id`` self-tag (checked for whether that wire
          still actually exists). No ``bundle_id`` here -- bundles have no
          2D/schematic presence at all.
        * Phase 8 (2026-09-02): ``pjt_wire_layouts``/``pjt_wire_markers`` (own
          ``point2d_id``) and ``pjt_splices`` (own ``point2d_id``).

        The route rows (``pjt_wire_paths``) and the cable conductors' start/stop
        points are checked as well.

        See :meth:`pjt_point3d.PJTPoint3D.is_referenced`'s own docstring for the full
        caveat about later phases still to land.

        :returns: ``True`` when some row still uses this point.
        :rtype: bool
        """

        db = self._table.db

        if db.pjt_concentric_wires_table.select('id', point2d_id=self.db_id):
            return True

        if db.pjt_bundle_cables_table.select('id', point2d_id=self.db_id):
            return True

        if db.pjt_electrical_symbols_table.select('id', point2d_id=self.db_id):
            return True

        if db.pjt_electrical_symbol_pins_table.select('id', point2d_id=self.db_id):
            return True

        if db.pjt_electrical_traces_table.select(
            'id', OR=True, start_point2d_id=self.db_id, stop_point2d_id=self.db_id
        ):
            return True

        if db.pjt_electrical_shapes_table.select(
            'id', OR=True, start_point2d_id=self.db_id, stop_point2d_id=self.db_id
        ):
            return True

        if db.pjt_electrical_trace_paths_table.select('id', point2d_id=self.db_id):
            return True

        if db.pjt_notes_table.select(
            'id', OR=True, point2d_id=self.db_id, scale2d_id=self.db_id
        ):
            return True

        if db.pjt_housings_table.select('id', point2d_id=self.db_id):
            return True

        if db.pjt_cavities_table.select('id', point2d_id=self.db_id):
            return True

        if db.pjt_terminals_table.select(
            'id', OR=True, point2d_id=self.db_id, wire_point2d_id=self.db_id, trace_point2d_id=self.db_id
        ):
            return True

        # Interior waypoints: a wire's own ordered waypoint list is stored
        # as rows in pjt_wire_paths that reference this point (any number
        # of wires can share it), not as an owner tag on the point itself.
        # A route row is deleted with its wire (PJTWire.delete), so a row
        # that exists always means the point is still in use. No bundle
        # paths here -- bundles have no 2D/schematic presence at all.
        if db.pjt_wire_paths_table.select('id', point2d_id=self.db_id):
            return True

        if db.pjt_wires_table.select(
            'id', OR=True, start_point2d_id=self.db_id, stop_point2d_id=self.db_id
        ):
            return True

        # A cable conductor is drawn in the schematic like a wire (2026-11-05); the cable itself is not.
        if db.pjt_cable_conductors_table.select(
            'id', OR=True, start_point2d_id=self.db_id, stop_point2d_id=self.db_id
        ):
            return True

        # Phase 8 (2026-09-02): pjt_wire_layouts/pjt_wire_markers (own
        # point2d_id, ordinary forward references) and pjt_splices (own
        # point2d_id -- often the same id as a wire's own start/stop
        # point2d, already caught above, checked again for
        # defensiveness). No bundle_layouts/wire_service_loops here --
        # neither has any 2D/schematic presence at all.
        if db.pjt_wire_layouts_table.select('id', point2d_id=self.db_id):
            return True

        if db.pjt_wire_markers_table.select('id', point2d_id=self.db_id):
            return True

        if db.pjt_splices_table.select('id', point2d_id=self.db_id):
            return True

        return False

    @_check_types.do
    def delete(self) -> None:
        """
        Delete this point row, but only if nothing still needs it.

        Does nothing when :meth:`is_referenced` is ``True``. Otherwise the slot the
        row was bound to is freed (see section 15 of the module docstring of
        ``pjt_housing``) and the row is deleted. See
        :meth:`pjt_point3d.PJTPoint3D.delete`'s own docstring for the full reasoning
        (same safety-checked override, mirrored here).
        """

        if self.is_referenced():
            return

        # Free the slot this row was bound to (module docstring of pjt_housing.py, section 15).
        self._table.db.slot_pools_schematic.point_deleted(self._db_id)

        super().delete()
