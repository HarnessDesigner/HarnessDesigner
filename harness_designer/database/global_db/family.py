# © 2025-2026 Kevin G. Schlosser

"""
The ``families`` lookup table and its row class.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from .bases import EntryBase, TableBase
from .mixins import NameMixin, DescriptionMixin, ManufacturerMixin
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class FamiliesTable(TableBase):
    """
    Lookup table of part families.
    """

    __table_name__ = 'families'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``families`` table is missing any fields.

        :returns: ``True`` when fields have to be added.
        :rtype: bool
        """

        from ..create_database import families

        return families.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``families`` table.

        :param splash: Splash screen. Not used here.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import families

        families.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add any missing fields to the ``families`` table.
        """

        from ..create_database import families

        families.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Family"]:
        """
        Iterate over every family in the table.

        :returns: A generator that yields each family.
        :rtype: Iterable[:class:`Family`]
        """

        for db_id in TableBase.__iter__(self):
            yield Family(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Family":
        """
        Return one family, looked up by row id or name.

        :param item: The row id (int or bytes), or the name (str).
        :type item: int | bytes | str

        :returns: The family.
        :rtype: :class:`Family`

        :raises IndexError: When there is no row with that id.

        :raises KeyError: When no row has that name.
        """

        if isinstance(item, (int, bytes)):
            if item in Family or item in self:
                return Family(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', name=item)
        if db_id:
            return Family(self, db_id[0][0])

        raise KeyError(item)

    @property
    @_check_types.do
    def choices(self) -> list[str]:
        """
        The distinct family names in the table.

        :returns: The names.
        :rtype: list[str]
        """

        return [row[0] for row in self.execute(f'SELECT DISTINCT name FROM {self.__table_name__};')]

    @_check_types.do
    def insert(self, name: str, mfg_id: bytes, description: str) -> "Family":
        """
        Add a family to the table.

        :param name: Name.
        :type name: str

        :param mfg_id: Id of the manufacturer.
        :type mfg_id: bytes

        :param description: Description.
        :type description: str

        :returns: The new entry.
        :rtype: :class:`Family`
        """

        db_id = TableBase.insert(self, name=name, mfg_id=mfg_id, description=description)
        return Family(self, db_id)


class Family(EntryBase, NameMixin, DescriptionMixin, ManufacturerMixin):
    """
    One part family of a manufacturer.
    """

    _table: FamiliesTable = None

