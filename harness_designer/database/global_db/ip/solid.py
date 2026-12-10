# © 2025-2026 Kevin G. Schlosser

"""
The ``ip_solids`` lookup table: the solid ingress digit of an IP rating.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from ..bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from ..mixins import (NameMixin, DescriptionMixin)
from .... import image as _image
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .... import splash as _splash


class IPSolidsTable(TableBase):
    """
    The ``ip_solids`` global catalog table of solid ingress ratings.

    Items of the table are :class:`IPSolid` rows.
    """

    __table_name__ = 'ip_solids'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return the result of the schema's ``is_ok`` check for this table.

        :returns: The value of the ``ip_solids`` table definition's ``is_ok``, which
                  decides whether :meth:`_update_table_in_db` is run.
        :rtype: bool
        """

        from ...create_database import ip_solids

        return ip_solids.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``ip_solids`` table in the database and fill it with its
        default rows.

        :param splash: Splash screen that shows the progress.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ...create_database import ip_solids

        ip_solids.table.add_to_db(self)
        ip_solids.add_records(self._con, splash)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns that the ``ip_solids`` table is missing.
        """

        from ...create_database import ip_solids

        ip_solids.table.update_fields(self)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "IPSolid":
        """
        Return a row by row id or by name.

        :param item: Row id (``int`` or ``bytes``), or the rating name (``str``).
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`IPSolid`

        :raises IndexError: There is no row with that id.

        :raises KeyError: There is no row with that name.
        """

        if isinstance(item, (int, bytes)):
            if item in IPSolid or item in self:
                return IPSolid(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', name=item)
        if db_id:
            return IPSolid(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def __iter__(self) -> _Iterable["IPSolid"]:
        """
        Iterate over every row of the table.

        :returns: A generator that yields one row wrapper per row.
        :rtype: Iterable[:class:`IPSolid`]
        """

        for db_id in TableBase.__iter__(self):
            yield IPSolid(self, db_id)

    @_check_types.do
    def insert(self, name: str, short_desc: str, description: str, icon_data: bytes | None) -> "IPSolid":
        """
        Add a solid ingress rating and return it.

        :param name: Name of the rating, unique within the table.
        :type name: str

        :param short_desc: One line description.
        :type short_desc: str

        :param description: Full description.
        :type description: str

        :param icon_data: Image data of the icon, passed on as the ``icon_data``
                          column.
        :type icon_data: bytes | None

        :returns: The new row.
        :rtype: :class:`IPSolid`
        """

        db_id = TableBase.insert(self, name=name, short_desc=short_desc, description=description, icon_data=icon_data)
        return IPSolid(self, db_id)


class IPSolid(EntryBase, NameMixin, DescriptionMixin):
    """
    One solid ingress rating.

    The name and description come from the column mixins.
    """

    _table: IPSolidsTable = None

    _stored_short_desc: str | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def short_desc(self) -> str:
        """
        One line description of the rating.

        :returns: The short description.
        :rtype: str
        """

        if self._stored_short_desc is DefaultStoredValue:
            self._stored_short_desc = self._table.select('short_desc', id=self._db_id)[0][0]

        return self._stored_short_desc

    @short_desc.setter
    @_check_types.do
    def short_desc(self, value: str) -> None:
        """
        Set the short description and write it to the database.

        :param value: New short description.
        :type value: str
        """

        self._stored_short_desc = value
        self._table.update(self._db_id, short_desc=value)

    @property
    @_check_types.do
    def icon(self) -> _image.Image:
        """
        The built-in icon of the rating, ``IP<name>X`` in
        :mod:`harness_designer.image`.

        :returns: The icon image.
        :rtype: :class:`~harness_designer.image.Image`
        """

        return getattr(_image.ip, f'IP{self.name}X')
