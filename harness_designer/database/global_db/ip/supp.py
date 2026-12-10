# © 2025-2026 Kevin G. Schlosser

"""
The ``ip_supps`` lookup table: supplementary letters of an IP rating.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from ..bases import EntryBase, TableBase
from ..mixins import (NameMixin, DescriptionMixin)
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .... import splash as _splash


class IPSuppsTable(TableBase):
    """
    The ``ip_supps`` global catalog table of supplementary ratings.

    Items of the table are :class:`IPSupp` rows.
    """

    __table_name__ = 'ip_supps'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return the result of the schema's ``is_ok`` check for this table.

        :returns: The value of the ``ip_supps`` table definition's ``is_ok``, which
                  decides whether :meth:`_update_table_in_db` is run.
        :rtype: bool
        """

        from ...create_database import ip_supps

        return ip_supps.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``ip_supps`` table in the database and fill it with its
        default rows.

        :param splash: Splash screen that shows the progress.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ...create_database import ip_supps

        ip_supps.table.add_to_db(self)
        ip_supps.add_records(self._con, splash)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns that the ``ip_supps`` table is missing.
        """

        from ...create_database import ip_supps

        ip_supps.table.update_fields(self)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "IPSupp":
        """
        Return a row by row id or by name.

        :param item: Row id (``int`` or ``bytes``), or the rating name (``str``).
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`IPSupp`

        :raises IndexError: There is no row with that id.

        :raises KeyError: There is no row with that name.
        """

        if isinstance(item, (int, bytes)):
            if item in IPSupp or item in self:
                return IPSupp(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', name=item)
        if db_id:
            return IPSupp(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def __iter__(self) -> _Iterable["IPSupp"]:
        """
        Iterate over every row of the table.

        :returns: A generator that yields one row wrapper per row.
        :rtype: Iterable[:class:`IPSupp`]
        """

        for db_id in TableBase.__iter__(self):
            yield IPSupp(self, db_id)

    @_check_types.do
    def insert(self, name: str, short_desc: str, description: str, icon_data: bytes | None) -> "IPSupp":
        """
        Add a supplementary rating and return it.

        Only the name and the description are stored.

        :param name: Name of the rating, unique within the table.
        :type name: str

        :param short_desc: Not used; the table has no such column.
        :type short_desc: str

        :param description: Full description.
        :type description: str

        :param icon_data: Not used; the table has no such column.
        :type icon_data: bytes | None

        :returns: The new row.
        :rtype: :class:`IPSupp`
        """

        db_id = TableBase.insert(self, name=name, description=description)
        return IPSupp(self, db_id)


class IPSupp(EntryBase, NameMixin, DescriptionMixin):
    """
    One supplementary rating.

    The name and description come from the column mixins.
    """

    _table: IPSuppsTable = None
