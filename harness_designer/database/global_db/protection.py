# © 2025-2026 Kevin G. Schlosser

"""
Catalog table of protections.

The ``protections`` table and the :class:`Protection` row wrapper. A
protection row is a name only.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from .bases import EntryBase, TableBase
from .mixins import NameMixin
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class ProtectionsTable(TableBase):
    """
    Table of the ``protections`` rows.
    """

    __table_name__ = 'protections'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``protections`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        from ..create_database import protections

        return protections.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``protections`` table from its schema definition.

        :param splash: Start-up splash screen; not used.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import protections

        protections.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``protections`` table is missing.
        """

        from ..create_database import protections

        protections.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Protection"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`Protection` per row.
        :rtype: Iterable[:class:`Protection`]
        """

        for db_id in TableBase.__iter__(self):
            yield Protection(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Protection":
        """
        Return the protection with the given row id or name.

        :param item: Row id, or the name of the protection.
        :type item: int | bytes | str

        :returns: The row wrapper.
        :rtype: :class:`Protection`

        :raises IndexError: No row has that id.

        :raises KeyError: No row has that name.
        """

        if isinstance(item, (int, bytes)):
            if item in Protection or item in self:
                return Protection(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', name=item)
        if db_id:
            return Protection(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, name: str) -> "Protection":
        """
        Add a protection.

        :param name: Name of the protection.
        :type name: str

        :returns: The new row.
        :rtype: :class:`Protection`
        """

        db_id = TableBase.insert(self, name=name)
        return Protection(self, db_id)

    @property
    @_check_types.do
    def choices(self) -> list[str]:
        """
        Return the protection names in the table.

        :returns: The distinct ``name`` values.
        :rtype: list[str]
        """

        return [row[0] for row in self.execute(f'SELECT DISTINCT name FROM {self.__table_name__};')]


class Protection(EntryBase, NameMixin):
    """
    One row of the ``protections`` table.

    The name comes from the name mixin.
    """

    _table: ProtectionsTable = None
