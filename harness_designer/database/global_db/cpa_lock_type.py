# © 2025-2026 Kevin G. Schlosser

"""
The ``cpa_lock_types`` lookup table and its row class.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from .bases import EntryBase, TableBase
from .mixins import NameMixin
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class CPALockTypesTable(TableBase):
    """
    Lookup table of CPA lock types.
    """

    __table_name__ = 'cpa_lock_types'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``cpa_lock_types`` table is missing any fields.

        :returns: ``True`` when fields have to be added.
        :rtype: bool
        """

        from ..create_database import cpa_lock_types

        return cpa_lock_types.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``cpa_lock_types`` table.

        :param splash: Splash screen. Not used here.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import cpa_lock_types

        cpa_lock_types.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add any missing fields to the ``cpa_lock_types`` table.
        """

        from ..create_database import cpa_lock_types

        cpa_lock_types.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["CPALockType"]:
        """
        Iterate over every CPA lock type in the table.

        :returns: A generator that yields each CPA lock type.
        :rtype: Iterable[:class:`CPALockType`]
        """

        for db_id in TableBase.__iter__(self):
            yield CPALockType(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "CPALockType":
        """
        Return one CPA lock type, looked up by row id or name.

        :param item: The row id (int or bytes), or the name (str).
        :type item: int | bytes | str

        :returns: The CPA lock type.
        :rtype: :class:`CPALockType`

        :raises IndexError: When there is no row with that id.

        :raises KeyError: When no row has that name.
        """

        if isinstance(item, (int, bytes)):
            if item in CPALockType or item in self:
                return CPALockType(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', name=item)
        if db_id:
            return CPALockType(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, name: str) -> "CPALockType":
        """
        Add a CPA lock type to the table.

        :param name: Name.
        :type name: str

        :returns: The new entry.
        :rtype: :class:`CPALockType`
        """

        db_id = TableBase.insert(self, name=name)
        return CPALockType(self, db_id)

    @property
    @_check_types.do
    def choices(self) -> list[str]:
        """
        The distinct CPA lock type names in the table.

        :returns: The names.
        :rtype: list[str]
        """

        return [row[0] for row in self.execute(f'SELECT DISTINCT name FROM {self.__table_name__};')]


class CPALockType(EntryBase, NameMixin):
    """
    One CPA lock type.
    """

    _table: CPALockTypesTable = None

