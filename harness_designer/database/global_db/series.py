# © 2025-2026 Kevin G. Schlosser

"""
Catalog table of part series.

The ``series`` lookup table: :class:`SeriesTable` finds and adds rows and
:class:`Series` wraps one of them.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from .bases import EntryBase, TableBase
from .mixins import NameMixin, DescriptionMixin, ManufacturerMixin
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class SeriesTable(TableBase):
    """
    Table of the ``series`` rows.
    """

    __table_name__ = 'series'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``series`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        from ..create_database import series

        return series.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``series`` table from its schema definition.

        :param splash: Start-up splash screen; not used.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import series

        series.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``series`` table is missing.
        """

        from ..create_database import series

        series.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Series"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`Series` per row.
        :rtype: Iterable[:class:`Series`]
        """

        for db_id in TableBase.__iter__(self):
            yield Series(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Series":
        """
        Return the :class:`Series` with the given row id or name.

        An id whose row wrapper is already alive is answered without querying
        the database.

        :param item: Row id, or the value of the ``name`` column.
        :type item: int | bytes | str

        :returns: The row wrapper (one shared instance per row).
        :rtype: :class:`Series`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a string that matches no ``name``.
        """

        if isinstance(item, (int, bytes)):
            if item in Series or item in self:
                return Series(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', name=item)
        if db_id:
            return Series(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, name: str, mfg_id: bytes, description: str, ) -> "Series":
        """
        Add a row to the ``series`` table.

        :param name: Name of the new row.
        :type name: str

        :param mfg_id: Manufacturer row id.
        :type mfg_id: bytes

        :param description: Free text description.
        :type description: str

        :returns: The new row.
        :rtype: :class:`Series`
        """

        db_id = TableBase.insert(self, name=name, mfg_id=mfg_id, description=description)
        return Series(self, db_id)

    @property
    @_check_types.do
    def choices(self) -> list[str]:
        """
        Return the names of all rows.

        Queries the database on every access.

        :returns: The distinct values of the ``name`` column.
        :rtype: list[str]
        """

        return [row[0] for row in self.execute(f'SELECT DISTINCT name FROM {self.__table_name__};')]


class Series(EntryBase, NameMixin, DescriptionMixin, ManufacturerMixin):
    """
    One row of the ``series`` table.

    Everything it offers comes from the mixins it inherits.
    """

    _table: SeriesTable = None
