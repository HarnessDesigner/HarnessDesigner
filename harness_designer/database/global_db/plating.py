# © 2025-2026 Kevin G. Schlosser

"""
Catalog table of contact and conductor platings.

The ``platings`` lookup table, plus the mapping from a plating symbol to
the named color used to draw it.
"""

from typing import Iterable as _Iterable, TYPE_CHECKING

from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import DescriptionMixin
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import color as _color
    from ... import splash_screen as _splash_screen


# Plating symbol prefix -> named-color lookup key (this same db's own
# colors_table). Mirrors the finish colors a plated conductor/terminal
# actually looks like under this app's material rendering (Sn/Tin,
# Cu/Copper, ...).
_PLATING_PREFIX_COLOR_NAMES = (
    ('Sn', 'Tin'),
    ('Cu', 'Copper'),
    ('Al', 'Aluminum'),
    ('Ti', 'Titanium'),
    ('Zn', 'Zinc'),
    ('Au', 'Gold'),
    ('Ag', 'Silver'),
    ('Ni', 'Nickel'),
)

_DEFAULT_PLATING_COLOR_NAME = 'Tin'


class PlatingsTable(TableBase):
    """
    Table of the ``platings`` rows.
    """

    __table_name__ = 'platings'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``platings`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        from ..create_database import platings

        return platings.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``platings`` table from its schema definition.

        :param splash: Start-up splash screen; not used.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import platings

        platings.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``platings`` table is missing.
        """

        from ..create_database import platings

        platings.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Plating"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`Plating` per row.
        :rtype: Iterable[:class:`Plating`]
        """

        for db_id in TableBase.__iter__(self):
            yield Plating(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Plating":
        """
        Return the :class:`Plating` with the given row id or symbol.

        An id whose row wrapper is already alive is answered without querying
        the database.

        :param item: Row id, or the value of the ``symbol`` column.
        :type item: int | bytes | str

        :returns: The row wrapper (one shared instance per row).
        :rtype: :class:`Plating`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a string that matches no ``symbol``.
        """

        if isinstance(item, (int, bytes)):
            if item in Plating or item in self:
                return Plating(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', symbol=item)
        if db_id:
            return Plating(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, symbol: str, description: str) -> "Plating":
        """
        Add a plating.

        :param symbol: Short symbol, for example ``Sn60/Pb40``.
        :type symbol: str

        :param description: Free text description.
        :type description: str

        :returns: The new row.
        :rtype: :class:`Plating`
        """

        db_id = TableBase.insert(self, symbol=symbol, description=description)
        return Plating(self, db_id)

    @property
    @_check_types.do
    def choices(self) -> list[str]:
        """
        Return the symbols of all rows.

        Queries the database on every access.

        :returns: The distinct values of the ``symbol`` column.
        :rtype: list[str]
        """

        return [row[0] for row in self.execute(f'SELECT DISTINCT symbol FROM {self.__table_name__};')]


class Plating(EntryBase, DescriptionMixin):
    """
    One row of the ``platings`` table.
    """

    _table: PlatingsTable = None

    _stored_symbol: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def symbol(self) -> str:
        """
        Return the plating symbol.

        Read from the database on first access and cached on this instance.

        :returns: The ``symbol`` column.
        :rtype: str
        """

        if self._stored_symbol is DefaultStoredValue:
            self._stored_symbol = self._table.select('symbol', id=self._db_id)[0][0]

        return self._stored_symbol

    @symbol.setter
    @_check_types.do
    def symbol(self, value: str) -> None:
        """
        Set the plating symbol.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'symbol'``.

        :param value: New value for the column.
        :type value: str
        """

        self._stored_symbol = value

        self._table.update(self._db_id, symbol=value)
        self._populate('symbol')

    @property
    @_check_types.do
    def color_name(self) -> str:
        """
        Return the color name that visually represents this plating.

        The name is a lookup key into the ``colors`` table of this database.

        :returns: The name matching the prefix of :attr:`symbol` (``Sn60/Pb40``
                  gives ``Tin``), or ``Tin`` when no known prefix matches.
        :rtype: str
        """

        symbol = self.symbol
        for prefix, name in _PLATING_PREFIX_COLOR_NAMES:
            if symbol.startswith(prefix):
                return name

        return _DEFAULT_PLATING_COLOR_NAME

    @property
    @_check_types.do
    def color(self) -> "_color.Color":
        """
        Return the color that visually represents this plating.

        :returns: The color row named by :attr:`color_name`.
        :rtype: :class:`~harness_designer.database.global_db.color.Color`
        """

        return self._table.db.colors_table[self.color_name]
