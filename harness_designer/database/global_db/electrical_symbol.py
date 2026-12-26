# © 2025-2026 Kevin G. Schlosser

"""
The table of schematic symbols.

:class:`ElectricalSymbolsTable` finds and adds rows and :class:`ElectricalSymbol` wraps one of them.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

import os
import numpy as np

from .bases import EntryBase, TableBase
from .mixins import NameMixin
from . import electrical_symbol_pin as _symbol_pin
from ..create_database import electrical_symbols as _create_symbols
from ..create_database import electrical_symbol_pins as _create_symbol_pins
from ...shapes import symbols as _symbols
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class ElectricalSymbolsTable(TableBase):
    """
    Table of the ``electrical_symbols`` rows.
    """

    __table_name__ = 'electrical_symbols'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``electrical_symbols`` table is missing columns.

        :returns: ``True`` when :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        return _create_symbols.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``electrical_symbols`` table with the supplied symbols in it.

        :param splash: Splash screen used to show progress.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        _create_symbols.table.add_to_db(self)
        _create_symbols.add_records(self._con, splash, _symbols.SYMBOL_DIR)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``electrical_symbols`` table is missing.
        """

        _create_symbols.table.update_fields(self)

    @_check_types.do
    def sync_supplied(self, splash: "_splash_screen.Splash") -> None:
        """
        Add the rows and pins of every supplied symbol that has none.

        :param splash: Splash screen used to show progress.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        _create_symbols.add_records(self._con, splash, _symbols.SYMBOL_DIR)
        _create_symbol_pins.add_records(self._con, splash, _symbols.SYMBOL_DIR)

    @_check_types.do
    def delete(self, db_id: int | bytes) -> None:
        """
        Delete a symbol and its pins.

        :param db_id: The row id.
        :type db_id: int | bytes
        """

        pins_table = self.db.electrical_symbol_pins_table
        for pin in pins_table.for_symbol(db_id):
            pins_table.delete(pin.db_id)

        TableBase.delete(self, db_id)

    @_check_types.do
    def __iter__(self) -> _Iterable["ElectricalSymbol"]:
        """
        Iterate over every row of the table.

        :returns: Yields one :class:`ElectricalSymbol` per row.
        :rtype: Iterable[:class:`ElectricalSymbol`]
        """

        for db_id in TableBase.__iter__(self):
            yield ElectricalSymbol(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "ElectricalSymbol":
        """
        Return the :class:`ElectricalSymbol` with the given row id or ``guid``.

        :param item: Row id, or the value of the ``guid`` column.
        :type item: int | bytes | str

        :returns: The row wrapper.
        :rtype: :class:`ElectricalSymbol`

        :raises IndexError: *item* is an id that is not in the table.
        :raises KeyError: *item* is a string that matches no ``guid``.
        """

        if isinstance(item, (int, bytes)):
            if item in ElectricalSymbol or item in self:
                return ElectricalSymbol(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', guid=item)
        if db_id:
            return ElectricalSymbol(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, guid: str, name: str, is_user: bool) -> "ElectricalSymbol":
        """
        Add a symbol.

        :param guid: What the symbol's files are named.
        :type guid: str

        :param name: Name shown to the user.
        :type name: str

        :param is_user: ``True`` for a symbol the user added.
        :type is_user: bool

        :returns: The new row.
        :rtype: :class:`ElectricalSymbol`
        """

        db_id = TableBase.insert(self, guid=guid, name=name, is_user=int(is_user))
        return ElectricalSymbol(self, db_id)


class ElectricalSymbol(EntryBase, NameMixin):
    """
    One schematic symbol.
    """

    _table: ElectricalSymbolsTable = None

    @property
    @_check_types.do
    def guid(self) -> str:
        """
        What the symbol's files are named.

        :returns: The file name of a supplied symbol, or a user symbol's GUID.
        :rtype: str
        """

        return self._table.select('guid', id=self._db_id)[0][0]

    @property
    @_check_types.do
    def is_user(self) -> bool:
        """
        Whether a user added this symbol.

        :returns: ``False`` for a supplied symbol.
        :rtype: bool
        """

        return bool(self._table.select('is_user', id=self._db_id)[0][0])

    @property
    @_check_types.do
    def pins(self) -> list["_symbol_pin.ElectricalSymbolPin"]:
        """
        The connection points.

        :returns: The symbol's rows of ``electrical_symbol_pins``, in the order they were added.
        :rtype: list[:class:`~harness_designer.database.global_db.electrical_symbol_pin.ElectricalSymbolPin`]
        """

        return self._table.db.electrical_symbol_pins_table.for_symbol(self._db_id)

    @property
    @_check_types.do
    def icon_path(self) -> str:
        """
        The PNG shown for the symbol.

        :returns: A path in the application for a supplied symbol, or in the user
                  symbol path.
        :rtype: str
        """

        if self.is_user:
            return _symbols.user_file(self.guid, '.png')

        return os.path.join(_symbols.SYMBOL_DIR, f'{self.guid}.png')

    @_check_types.do
    def vertices(self) -> np.ndarray:
        """
        The symbol's triangles.

        :returns: ``(N, 2)`` ``float32`` array.
        :rtype: :class:`numpy.ndarray`
        """

        return _symbols.load(self.guid, self.is_user)
