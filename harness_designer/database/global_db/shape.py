# © 2025-2026 Kevin G. Schlosser

"""
Catalog table of shapes.

The ``shapes`` lookup table: :class:`ShapesTable` finds and adds rows and
:class:`Shape` wraps one of them.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from .bases import EntryBase, TableBase
from .mixins import NameMixin
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class ShapesTable(TableBase):
    """
    Table of the ``shapes`` rows.
    """

    __table_name__ = 'shapes'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``shapes`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        from ..create_database import shapes

        return shapes.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``shapes`` table from its schema definition.

        :param splash: Start-up splash screen; not used.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import shapes

        shapes.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``shapes`` table is missing.
        """

        from ..create_database import shapes

        shapes.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Shape"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`Shape` per row.
        :rtype: Iterable[:class:`Shape`]
        """

        for db_id in TableBase.__iter__(self):
            yield Shape(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Shape":
        """
        Return the :class:`Shape` with the given row id or name.

        An id whose row wrapper is already alive is answered without querying
        the database.

        :param item: Row id, or the value of the ``name`` column.
        :type item: int | bytes | str

        :returns: The row wrapper (one shared instance per row).
        :rtype: :class:`Shape`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a string that matches no ``name``.
        """

        if isinstance(item, (int, bytes)):
            if item in Shape or item in self:
                return Shape(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', name=item)
        if db_id:
            return Shape(self, db_id[0][0])

        raise KeyError(item)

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

    @_check_types.do
    def insert(self, name: str) -> "Shape":
        """
        Add a row to the ``shapes`` table.

        :param name: Name of the new row.
        :type name: str

        :returns: The new row.
        :rtype: :class:`Shape`
        """

        db_id = TableBase.insert(self, name=name)
        return Shape(self, db_id)


class Shape(EntryBase, NameMixin):
    """
    One row of the ``shapes`` table.

    Everything it offers comes from the mixins it inherits.
    """

    _table: ShapesTable = None
