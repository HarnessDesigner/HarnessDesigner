# © 2025-2026 Kevin G. Schlosser

"""
The table of the schematic symbols' connection points.

:class:`ElectricalSymbolPinsTable` finds and adds rows and :class:`ElectricalSymbolPin` wraps one of
them.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from .bases import EntryBase, TableBase
from .mixins.base import DefaultStoredValue, DefaultStoredValueType
from .mixins import NameMixin
from ..create_database import electrical_symbol_pins as _create_symbol_pins
from ...shapes import symbols as _symbols
from ...geometry import point as _point
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class ElectricalSymbolPinsTable(TableBase):
    """
    Table of the ``electrical_symbol_pins`` rows.
    """

    __table_name__ = 'electrical_symbol_pins'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``electrical_symbol_pins`` table is missing columns.

        :returns: ``True`` when :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        return _create_symbol_pins.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``electrical_symbol_pins`` table with the supplied symbols' pins in it.

        The ``electrical_symbols`` table has to exist already.

        :param splash: Splash screen used to show progress.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        _create_symbol_pins.table.add_to_db(self)
        _create_symbol_pins.add_records(self._con, splash, _symbols.SYMBOL_DIR)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``electrical_symbol_pins`` table is missing.
        """

        _create_symbol_pins.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["ElectricalSymbolPin"]:
        """
        Iterate over every row of the table.

        :returns: Yields one :class:`ElectricalSymbolPin` per row.
        :rtype: Iterable[:class:`ElectricalSymbolPin`]
        """

        for db_id in TableBase.__iter__(self):
            yield ElectricalSymbolPin(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "ElectricalSymbolPin":
        """
        Return the :class:`ElectricalSymbolPin` with the given row id.

        :param item: Row id. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The row wrapper.
        :rtype: :class:`ElectricalSymbolPin`

        :raises IndexError: *item* is an id that is not in the table.
        :raises KeyError: *item* is a ``str``.
        """

        if isinstance(item, (int, bytes)):
            if item in ElectricalSymbolPin or item in self:
                return ElectricalSymbolPin(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def for_symbol(self, symbol_id: bytes) -> list["ElectricalSymbolPin"]:
        """
        Return the pins of one symbol.

        :param symbol_id: The symbol's row id.
        :type symbol_id: bytes

        :returns: The pins, in the order they were added.
        :rtype: list[:class:`ElectricalSymbolPin`]
        """

        self.execute(f'SELECT id FROM {self.__table_name__} WHERE symbol_id = ? ORDER BY id;',
                     (symbol_id,))

        return [ElectricalSymbolPin(self, row[0]) for row in self.fetchall()]

    @_check_types.do
    def insert(self, symbol_id: bytes, name: str, x: float, y: float, z: float) -> "ElectricalSymbolPin":
        """
        Add a pin to a symbol.

        :param symbol_id: The symbol's row id.
        :type symbol_id: bytes

        :param name: Name of the pin.
        :type name: str

        :param x: Across, in the units of the SVG's view box.
        :type x: float

        :param y: Out of the schematic plane, ``0.0``.
        :type y: float

        :param z: Down, in the units of the SVG's view box.
        :type z: float

        :returns: The new row.
        :rtype: :class:`ElectricalSymbolPin`
        """

        db_id = TableBase.insert(self, symbol_id=symbol_id, name=name,
                                 x=float(x), y=float(y), z=float(z))
        return ElectricalSymbolPin(self, db_id)


class ElectricalSymbolPin(EntryBase, NameMixin):
    """
    One connection point of a schematic symbol.
    """

    _table: ElectricalSymbolPinsTable = None

    @property
    @_check_types.do
    def symbol_id(self) -> bytes:
        """
        Row id of the symbol this pin belongs to.

        :returns: The id.
        :rtype: bytes
        """

        return self._table.select('symbol_id', id=self._db_id)[0][0]

    _stored_position: _point.Point | DefaultStoredValueType = DefaultStoredValue

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Save the coordinates after the position was changed.

        Bound to the point returned by :attr:`position`.

        :param position: The changed point.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        x, y, z = position.as_float
        self._table.update(self._db_id, x=x, y=y, z=z)
        self._populate('position')

    @property
    @_check_types.do
    def position(self) -> _point.Point:
        """
        Where the pin is from the centre of its symbol, in the units of the SVG's view box.

        ``x`` is across, ``z`` is down and ``y`` is 0.0. The point is made once;
        changing it writes the row.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_position is DefaultStoredValue:
            x, y, z = self._table.select('x', 'y', 'z', id=self._db_id)[0]
            position = _point.Point(float(x), float(y), float(z), db_id=self._db_id + b'pin')
            position.bind(self._update_position)
            self._stored_position = position

        return self._stored_position
