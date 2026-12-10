# © 2025-2026 Kevin G. Schlosser

"""
The ``cavity_locks`` lookup table and its row class.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from .bases import EntryBase, TableBase
from .mixins import NameMixin, DescriptionMixin
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class CavityLocksTable(TableBase):
    """
    Lookup table of cavity lock styles.
    """

    __table_name__ = 'cavity_locks'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``cavity_locks`` table is missing any fields.

        :returns: ``True`` when fields have to be added.
        :rtype: bool
        """

        from ..create_database import cavity_locks

        return cavity_locks.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``cavity_locks`` table.

        :param splash: Splash screen. Not used here.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import cavity_locks

        cavity_locks.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add any missing fields to the ``cavity_locks`` table.
        """

        from ..create_database import cavity_locks

        cavity_locks.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["CavityLock"]:
        """
        Iterate over every cavity lock in the table.

        :returns: A generator that yields each cavity lock.
        :rtype: Iterable[:class:`CavityLock`]
        """

        for db_id in TableBase.__iter__(self):
            yield CavityLock(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "CavityLock":
        """
        Return one cavity lock, looked up by row id or name.

        :param item: The row id (int or bytes), or the name (str).
        :type item: int | bytes | str

        :returns: The cavity lock.
        :rtype: :class:`CavityLock`

        :raises IndexError: When there is no row with that id.

        :raises KeyError: When no row has that name.
        """

        if isinstance(item, (int, bytes)):
            if item in CavityLock or item in self:
                return CavityLock(self, item)
            raise IndexError(str(item))

        db_id = self.select('id', name=item)
        if db_id:
            return CavityLock(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, name: str, description: str) -> "CavityLock":
        """
        Add a cavity lock to the table.

        :param name: Name.
        :type name: str

        :param description: Description.
        :type description: str

        :returns: The new entry.
        :rtype: :class:`CavityLock`
        """

        db_id = TableBase.insert(self, name=name, description=description)
        return CavityLock(self, db_id)

    @property
    @_check_types.do
    def choices(self) -> list[str]:
        """
        The distinct cavity lock names in the table.

        :returns: The names.
        :rtype: list[str]
        """

        return [row[0] for row in self.execute(f'SELECT DISTINCT name FROM {self.__table_name__};')]


class CavityLock(EntryBase, NameMixin, DescriptionMixin):
    """
    One cavity lock style, with a name and a description.
    """

    _table: CavityLocksTable = None

