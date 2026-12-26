# © 2025-2026 Kevin G. Schlosser

"""
Schematic symbols placed in the project (``pjt_electrical_symbols``).

A row is one symbol drawn in a housing's box in the schematic: which symbol
(``part_id``, a row of the global ``electrical_symbols`` table), which housing, where
it is and how it is turned. Its pins are in ``pjt_electrical_symbol_pins``: they
are made with the symbol, and moved and turned with it.
"""

import weakref
from typing import TYPE_CHECKING, Iterable as _Iterable

from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue
from .mixins import PartMixin, HousingMixin, Position2DMixin, Angle2DMixin
from ... import check_types as _check_types
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from ...objects import electrical_symbol as _electrical_symbol_obj
    from ..global_db import electrical_symbol as _symbol
    from ..global_db import electrical_symbol_pin as _symbol_pin
    from . import pjt_electrical_symbol_pin as _pjt_symbol_pin


# the size a symbol is placed at, as a part of the size it was drawn
DEFAULT_SCALE = 0.1


class PJTElectricalSymbolsTable(PJTTableBase):
    """
    Table of the symbols placed in the project (``pjt_electrical_symbols``).
    """

    __table_name__ = 'pjt_electrical_symbols'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is out of step with its schema.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import electrical_symbols

        return electrical_symbols.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_electrical_symbols`` table in the database.
        """

        from ..create_database import electrical_symbols

        electrical_symbols.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the existing table's fields up to the current schema.
        """

        from ..create_database import electrical_symbols

        electrical_symbols.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTElectricalSymbol"]:
        """
        Iterate over the placed symbols of the open project.

        :returns: Yields one :class:`PJTElectricalSymbol` per row.
        :rtype: Iterable[PJTElectricalSymbol]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTElectricalSymbol(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTElectricalSymbol":
        """
        Return the placed symbol with the given database id.

        :param item: Row id to look up. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`PJTElectricalSymbol`

        :raises IndexError: There is no row with that id.
        :raises KeyError: *item* is a ``str``.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTElectricalSymbol or item in self:
                return PJTElectricalSymbol(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def for_housing(self, housing_id: bytes) -> list["PJTElectricalSymbol"]:
        """
        Return the symbols placed in one housing.

        :param housing_id: The project housing's row id.
        :type housing_id: bytes

        :returns: The rows.
        :rtype: list[PJTElectricalSymbol]
        """

        return [PJTElectricalSymbol(self, row[0]) for row in self.select('id', housing_id=housing_id)]

    @_check_types.do
    def insert(self, part_id: bytes, housing_id: bytes, point2d_id: bytes) -> "PJTElectricalSymbol":
        """
        Place a symbol, unrotated, and make its pins around it.

        :param part_id: Row id in the global ``electrical_symbols`` table.
        :type part_id: bytes

        :param housing_id: The project housing it is attached to.
        :type housing_id: bytes

        :param point2d_id: Schematic point of the symbol.
        :type point2d_id: bytes

        :returns: The new row.
        :rtype: :class:`PJTElectricalSymbol`
        """

        db_id = PJTTableBase.insert(
            self, part_id=part_id, housing_id=housing_id, point2d_id=point2d_id,
            quat2d='[1.0, 0.0, 0.0, 0.0]', angle2d='[0.0, 0.0, 0.0]', scale=DEFAULT_SCALE)

        symbol = PJTElectricalSymbol(self, db_id)
        symbol.create_pins()
        return symbol


@capturable()
class PJTElectricalSymbol(PJTEntryBase, PartMixin, HousingMixin, Position2DMixin, Angle2DMixin):
    """
    One schematic symbol attached to a housing.
    """

    _table: PJTElectricalSymbolsTable = None

    @_check_types.do
    def get_object(self) -> "_electrical_symbol_obj.ElectricalSymbol | None":
        """
        Return the live scene object of this symbol.

        :returns: The object, or ``None`` when none is registered.
        :rtype: :class:`~harness_designer.objects.electrical_symbol.ElectricalSymbol` | None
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
    def set_object(self, obj: "_electrical_symbol_obj.ElectricalSymbol | None") -> None:
        """
        Register the live scene object of this symbol. Only a weak reference is kept.

        :param obj: Scene object, or ``None`` to clear it.
        :type obj: :class:`~harness_designer.objects.electrical_symbol.ElectricalSymbol` | None
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @property
    @_check_types.do
    def table(self) -> PJTElectricalSymbolsTable:
        """
        The table this row belongs to.

        :returns: The table.
        :rtype: :class:`PJTElectricalSymbolsTable`
        """

        return self._table

    @property
    @dump_property(severity=2)
    @_check_types.do
    def part(self) -> "_symbol.ElectricalSymbol":
        """
        The symbol that is placed.

        :returns: Its row in the global ``electrical_symbols`` table.
        :rtype: :class:`~harness_designer.database.global_db.electrical_symbol.ElectricalSymbol`
        """

        if self._stored_part is DefaultStoredValue:
            self._stored_part = self._table.db.global_db.electrical_symbols_table[self.part_id]

        return self._stored_part

    @property
    @_check_types.do
    def scale(self) -> float:
        """
        How large the symbol is drawn, 1.0 being the size it is placed at.

        :returns: The factor, the same along both axes.
        :rtype: float
        """

        return float(self._table.select('scale', id=self._db_id)[0][0])

    @scale.setter
    @_check_types.do
    def scale(self, value: float) -> None:
        """
        Store a new size and move the pins to match.

        :param value: The factor.
        :type value: float
        """

        self._table.update(self._db_id, scale=value)
        self._populate('scale')
        self._place_pins()

    _bound_position2d: _point.Point | None = None

    @property
    @_check_types.do
    def position2d(self) -> _point.Point | None:
        """
        The centre of the symbol in the schematic.

        Moving the point moves the pins.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        point = super().position2d

        if point is not None and point is not self._bound_position2d:
            point.bind(self._update_position2d)
            self._bound_position2d = point

        return point

    @_check_types.do
    def _update_position2d(self, _: _point.Point) -> None:
        """
        Move the pins after the symbol was moved.

        :param _: The symbol's point.
        :type _: :class:`~harness_designer.geometry.point.Point`
        """

        self._place_pins()

    @_check_types.do
    def _update_angle2d(self, angle: _angle.Angle) -> None:
        """
        Store a new rotation and turn the pins about the symbol's centre.

        A symbol is turned in steps of 90 degrees.

        :param angle: The new rotation.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        super()._update_angle2d(angle)
        self._place_pins()

    @_check_types.do
    def _pin_location(self, part: "_symbol_pin.ElectricalSymbolPin") -> _point.Point:
        """
        Where one pin belongs, from the symbol's position and rotation.

        :param part: The pin of the symbol.
        :type part: :class:`~harness_designer.database.global_db.electrical_symbol_pin.ElectricalSymbolPin`

        :returns: A new point that is not stored anywhere.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        # the global point is the pin of an unrotated symbol; it is never changed here
        pin = part.position
        scale = self.scale
        location = _point.Point(float(pin.x) * scale, float(pin.y), float(pin.z) * scale)
        location @= self.angle2d
        location += self.position2d
        return location

    @_check_types.do
    def _place_pins(self) -> None:
        """
        Put every pin where it belongs and so store it.
        """

        for pin in self.pins:
            point = pin.position2d

            # moving the point in one step writes it to pjt_points2d once
            point += self._pin_location(pin.part) - point

    @_check_types.do
    def create_pins(self) -> int:
        """
        Make the pin rows and their points that the placed symbol does not have yet.

        Called when the symbol is placed, and again when it is loaded: a symbol with a
        pin row missing has nothing for a trace to connect to there.

        :returns: How many pins were made.
        :rtype: int
        """

        pins_table = self._table.db.pjt_electrical_symbol_pins_table
        existing = {pin.part_id for pin in self.pins}
        made = 0

        for part in self.part.pins:
            if part.db_id in existing:
                continue

            location = self._pin_location(part)
            x, y, z = location.as_float
            point = self._table.db.pjt_points2d_table.insert(x=x, y=y, z=z)
            pins_table.insert(symbol_id=self.db_id, part_id=part.db_id, point2d_id=point.db_id)
            made += 1

        return made

    @property
    @_check_types.do
    def pins(self) -> list["_pjt_symbol_pin.PJTElectricalSymbolPin"]:
        """
        The pins of this placed symbol.

        :returns: Its rows of ``pjt_electrical_symbol_pins``.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_electrical_symbol_pin.PJTElectricalSymbolPin`]
        """

        return self._table.db.pjt_electrical_symbol_pins_table.for_symbol(self._db_id)

    @_check_types.do
    def delete(self) -> None:
        """
        Delete this placed symbol and its pins.
        """

        for pin in self.pins:
            pin.delete()

        super().delete()
