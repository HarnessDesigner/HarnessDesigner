# © 2025-2026 Kevin G. Schlosser

"""
The pins of the schematic symbols placed in the project (``pjt_electrical_symbol_pins``).

A row is one pin of one placed symbol: ``symbol_id`` is the row of
``pjt_electrical_symbols``, ``part_id`` the row of the global
``electrical_symbol_pins`` table and ``point2d_id`` where it is in the schematic.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable

from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue
from .mixins import PartMixin, Position2DMixin
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from ..global_db import electrical_symbol_pin as _symbol_pin
    from . import pjt_electrical_symbol as _pjt_symbol


class PJTElectricalSymbolPinsTable(PJTTableBase):
    """
    Table of the pins of the symbols placed in the project (``pjt_electrical_symbol_pins``).
    """

    __table_name__ = 'pjt_electrical_symbol_pins'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is out of step with its schema.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import electrical_symbol_pins

        return electrical_symbol_pins.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_electrical_symbol_pins`` table in the database.
        """

        from ..create_database import electrical_symbol_pins

        electrical_symbol_pins.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the existing table's fields up to the current schema.
        """

        from ..create_database import electrical_symbol_pins

        electrical_symbol_pins.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTElectricalSymbolPin"]:
        """
        Iterate over the placed symbol pins of the open project.

        :returns: Yields one :class:`PJTElectricalSymbolPin` per row.
        :rtype: Iterable[PJTElectricalSymbolPin]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTElectricalSymbolPin(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTElectricalSymbolPin":
        """
        Return the placed symbol pin with the given database id.

        :param item: Row id to look up. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`PJTElectricalSymbolPin`

        :raises IndexError: There is no row with that id.
        :raises KeyError: *item* is a ``str``.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTElectricalSymbolPin or item in self:
                return PJTElectricalSymbolPin(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def for_symbol(self, symbol_id: bytes) -> list["PJTElectricalSymbolPin"]:
        """
        Return the pins of one placed symbol.

        :param symbol_id: The placed symbol's row id.
        :type symbol_id: bytes

        :returns: The rows.
        :rtype: list[PJTElectricalSymbolPin]
        """

        return [PJTElectricalSymbolPin(self, row[0]) for row in self.select('id', symbol_id=symbol_id)]

    @_check_types.do
    def insert(self, symbol_id: bytes, part_id: bytes, point2d_id: bytes) -> "PJTElectricalSymbolPin":
        """
        Add a pin of a placed symbol.

        :param symbol_id: Row id in ``pjt_electrical_symbols``.
        :type symbol_id: bytes

        :param part_id: Row id in the global ``electrical_symbol_pins`` table.
        :type part_id: bytes

        :param point2d_id: Schematic point of the pin.
        :type point2d_id: bytes

        :returns: The new row.
        :rtype: :class:`PJTElectricalSymbolPin`
        """

        db_id = PJTTableBase.insert(self, symbol_id=symbol_id, part_id=part_id, point2d_id=point2d_id)

        return PJTElectricalSymbolPin(self, db_id)


@capturable()
class PJTElectricalSymbolPin(PJTEntryBase, PartMixin, Position2DMixin):
    """
    One pin of a placed schematic symbol.
    """

    _table: PJTElectricalSymbolPinsTable = None

    @property
    @_check_types.do
    def table(self) -> PJTElectricalSymbolPinsTable:
        """
        The table this row belongs to.

        :returns: The table.
        :rtype: :class:`PJTElectricalSymbolPinsTable`
        """

        return self._table

    @property
    @dump_property(severity=2)
    @_check_types.do
    def part(self) -> "_symbol_pin.ElectricalSymbolPin":
        """
        The pin of the symbol that this is.

        :returns: Its row in the global ``electrical_symbol_pins`` table.
        :rtype: :class:`~harness_designer.database.global_db.electrical_symbol_pin.ElectricalSymbolPin`
        """

        if self._stored_part is DefaultStoredValue:
            self._stored_part = self._table.db.global_db.electrical_symbol_pins_table[self.part_id]

        return self._stored_part

    @property
    @_check_types.do
    def symbol_id(self) -> bytes:
        """
        Row id of the placed symbol this pin belongs to.

        :returns: The id.
        :rtype: bytes
        """

        return self._table.select('symbol_id', id=self._db_id)[0][0]

    @property
    @_check_types.do
    def symbol(self) -> "_pjt_symbol.PJTElectricalSymbol":
        """
        The placed symbol this pin belongs to.

        :returns: The row.
        :rtype: :class:`~harness_designer.database.project_db.pjt_electrical_symbol.PJTElectricalSymbol`
        """

        return self._table.db.pjt_electrical_symbols_table[self.symbol_id]
