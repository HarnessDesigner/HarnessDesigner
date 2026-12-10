# © 2025-2026 Kevin G. Schlosser

"""
The ``ip_ratings`` catalog table: complete ingress protection ratings.

A rating refers to one solid rating, one fluid rating and optionally one
supplementary rating, which live in their own tables (see
:mod:`~harness_designer.database.global_db.ip.solid`,
:mod:`~harness_designer.database.global_db.ip.fluid` and
:mod:`~harness_designer.database.global_db.ip.supp`).
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from PySide6 import QtGui

from ..bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from . import solid as _solid
from . import fluid as _fluid
from . import supp as _supp
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .... import splash as _splash


class IPRatingsTable(TableBase):
    """
    The ``ip_ratings`` global catalog table of IP (ingress protection) ratings.

    Items of the table are :class:`IPRating` rows.
    """

    __table_name__ = 'ip_ratings'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return the result of the schema's ``is_ok`` check for this table.

        :returns: The value of the ``ip_ratings`` table definition's ``is_ok``, which
                  decides whether :meth:`_update_table_in_db` is run.
        :rtype: bool
        """

        from ...create_database import ip_ratings

        return ip_ratings.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``ip_ratings`` table in the database and fill it with its
        default rows.

        :param splash: Splash screen that shows the progress.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ...create_database import ip_ratings

        ip_ratings.table.add_to_db(self)
        ip_ratings.add_records(self._con, splash)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns that the ``ip_ratings`` table is missing.
        """

        from ...create_database import ip_ratings

        ip_ratings.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["IPRating"]:
        """
        Iterate over every row of the table.

        :returns: A generator that yields one row wrapper per row.
        :rtype: Iterable[:class:`IPRating`]
        """

        for db_id in TableBase.__iter__(self):
            yield IPRating(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "IPRating":
        """
        Return a row by row id or by name.

        :param item: Row id (``int`` or ``bytes``), or the rating name (``str``).
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`IPRating`

        :raises IndexError: There is no row with that id.

        :raises KeyError: There is no row with that name.
        """

        if isinstance(item, (int, bytes)):
            if item in IPRating or item in self:
                return IPRating(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', name=item)
        if db_id:
            return IPRating(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, name: str, solid_id: bytes, fluid_id: bytes, supp_id: bytes | None) -> "IPRating":
        """
        Add an IP rating and return it.

        :param name: Name of the rating, unique within the table.
        :type name: str

        :param solid_id: Row id of the solid ingress rating.
        :type solid_id: bytes

        :param fluid_id: Row id of the fluid ingress rating.
        :type fluid_id: bytes

        :param supp_id: Row id of the supplementary rating, or ``None`` for none.
        :type supp_id: bytes | None

        :returns: The new row.
        :rtype: :class:`IPRating`
        """

        db_id = TableBase.insert(self, name=name, solid_id=solid_id, fluid_id=fluid_id, supp_id=supp_id)
        return IPRating(self, db_id)


class IPRating(EntryBase):
    """
    One IP rating, made of a solid, a fluid and an optional supplementary part.

    The referenced rows and the combined icon are read when first asked for and
    then cached. The setters write the database and drop whatever cached value
    depends on the changed column.
    """

    _table: IPRatingsTable = None

    _stored_name: str | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def name(self) -> str:
        """
        The name of the rating.

        :returns: The name.
        :rtype: str
        """

        if self._stored_name is DefaultStoredValue:
            self._stored_name = self._table.select('name', id=self._db_id)[0][0]

        return self._stored_name

    _stored_ip_solid: DefaultStoredValueType | _solid.IPSolid = DefaultStoredValue

    @property
    @_check_types.do
    def ip_solid(self) -> _solid.IPSolid:
        """
        The solid ingress part of the rating.

        :returns: The referenced row.
        :rtype: :class:`~harness_designer.database.global_db.ip.solid.IPSolid`
        """

        if self._stored_ip_solid is DefaultStoredValue:
            ip_solid_id = self.ip_solid_id
            self._stored_ip_solid = self._table.db.ip_solids_table[ip_solid_id]

        return self._stored_ip_solid

    @ip_solid.setter
    @_check_types.do
    def ip_solid(self, value: _solid.IPSolid) -> None:
        """
        Set the solid ingress part of the rating and write it to the database.

        :param value: Row to refer to.
        :type value: :class:`~harness_designer.database.global_db.ip.solid.IPSolid`
        """

        self._stored_ip_solid = value
        self._stored_ip_solid_id = value.db_id
        self._stored_pixmap = DefaultStoredValue

        self._table.update(self._db_id, solid_id=value.db_id)

    _stored_ip_solid_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def ip_solid_id(self) -> bytes:
        """
        Row id of the solid ingress part of the rating.

        :returns: The referenced row id.
        :rtype: bytes
        """

        if self._stored_ip_solid_id is DefaultStoredValue:
            self._stored_ip_solid_id = self._table.select('solid_id', id=self._db_id)[0][0]

        return self._stored_ip_solid_id

    @ip_solid_id.setter
    @_check_types.do
    def ip_solid_id(self, value: bytes) -> None:
        """
        Set the solid ingress row id and write it to the database.

        :param value: Row id to refer to.
        :type value: bytes
        """

        self._stored_ip_solid_id = value
        self._stored_ip_solid = DefaultStoredValue
        self._stored_pixmap = DefaultStoredValue

        self._table.update(self._db_id, solid_id=value)

    _stored_ip_fluid: DefaultStoredValueType | _fluid.IPFluid = DefaultStoredValue

    @property
    @_check_types.do
    def ip_fluid(self) -> _fluid.IPFluid:
        """
        The fluid ingress part of the rating.

        :returns: The referenced row.
        :rtype: :class:`~harness_designer.database.global_db.ip.fluid.IPFluid`
        """

        if self._stored_ip_fluid is DefaultStoredValue:
            ip_fluid_id = self.ip_fluid_id
            self._stored_ip_fluid = self._table.db.ip_fluids_table[ip_fluid_id]

        return self._stored_ip_fluid

    @ip_fluid.setter
    @_check_types.do
    def ip_fluid(self, value: _fluid.IPFluid) -> None:
        """
        Set the fluid ingress part of the rating and write it to the database.

        :param value: Row to refer to.
        :type value: :class:`~harness_designer.database.global_db.ip.fluid.IPFluid`
        """

        self._stored_ip_fluid = value
        self._stored_ip_fluid_id = value.db_id
        self._stored_pixmap = DefaultStoredValue

        self._table.update(self._db_id, fluid_id=value.db_id)

    _stored_ip_fluid_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def ip_fluid_id(self) -> bytes:
        """
        Row id of the fluid ingress part of the rating.

        :returns: The referenced row id.
        :rtype: bytes
        """

        if self._stored_ip_fluid_id is DefaultStoredValue:
            self._stored_ip_fluid_id = self._table.select('fluid_id', id=self._db_id)[0][0]

        return self._stored_ip_fluid_id

    @ip_fluid_id.setter
    @_check_types.do
    def ip_fluid_id(self, value: bytes) -> None:
        """
        Set the fluid ingress row id and write it to the database.

        :param value: Row id to refer to.
        :type value: bytes
        """

        self._stored_ip_fluid_id = value
        self._stored_ip_fluid = DefaultStoredValue
        self._stored_pixmap = DefaultStoredValue

        self._table.update(self._db_id, fluid_id=value)

    _stored_ip_supp: DefaultStoredValueType | _supp.IPSupp | None = DefaultStoredValue

    @property
    @_check_types.do
    def ip_supp(self) -> _supp.IPSupp | None:
        """
        The supplementary part of the rating.

        :returns: The referenced row, or ``None`` when the rating has none.
        :rtype: :class:`~harness_designer.database.global_db.ip.supp.IPSupp` | None
        """

        if self._stored_ip_supp is DefaultStoredValue:
            ip_supp_id = self.ip_supp_id
            if ip_supp_id is None:
                self._stored_ip_supp = None
            else:
                self._stored_ip_supp = self._table.db.ip_supps_table[ip_supp_id]

        return self._stored_ip_supp

    @ip_supp.setter
    @_check_types.do
    def ip_supp(self, value: _supp.IPSupp | None) -> None:
        """
        Set the supplementary part of the rating and write it to the database.

        :param value: Row to refer to, or ``None`` for none.
        :type value: :class:`~harness_designer.database.global_db.ip.supp.IPSupp` | None
        """

        self._stored_ip_supp = value

        if value is None:
            self._stored_ip_supp_id = None
            self._table.update(self._db_id, supp_id=None)
        else:
            self._stored_ip_supp_id = value.db_id
            self._table.update(self._db_id, supp_id=value.db_id)

    _stored_ip_supp_id: bytes | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def ip_supp_id(self) -> bytes | None:
        """
        Row id of the supplementary part of the rating.

        :returns: The referenced row id, or ``None`` when the rating has none.
        :rtype: bytes | None
        """

        if self._stored_ip_supp_id is DefaultStoredValue:
            self._stored_ip_supp_id = self._table.select('supp_id', id=self._db_id)[0][0]

        return self._stored_ip_supp_id

    @ip_supp_id.setter
    @_check_types.do
    def ip_supp_id(self, value: bytes | None) -> None:
        """
        Set the supplementary row id and write it to the database.

        :param value: Row id to refer to, or ``None`` for none.
        :type value: bytes | None
        """

        self._stored_ip_supp_id = value
        self._stored_ip_supp = DefaultStoredValue

        self._table.update(self._db_id, supp_id=value)

    @property
    @_check_types.do
    def short_desc(self) -> str:
        """
        Short description built from the parts of the rating.

        :returns: The solid and fluid short descriptions, and the supplementary
                  description when there is one, on separate lines.
        :rtype: str
        """

        supp = self.ip_supp
        if supp is None:
            return f'{self.ip_solid.short_desc}\n{self.ip_fluid.short_desc}'

        return f'{self.ip_solid.short_desc}\n{self.ip_fluid.short_desc}\n{supp.description}'

    @property
    @_check_types.do
    def description(self) -> str:
        """
        Full description built from the parts of the rating.

        :returns: The descriptions of the parts, separated by blank lines.
        :rtype: str
        """

        supp = self.ip_supp
        if supp is None:
            return f'{self.ip_solid.description}\n\n{self.ip_fluid.description}'

        return f'{self.ip_solid.description}\n\n{self.ip_fluid.description}\n\n{supp.description}'

    _stored_pixmap: DefaultStoredValueType | QtGui.QPixmap = DefaultStoredValue

    @property
    @_check_types.do
    def pixmap(self) -> QtGui.QPixmap:
        """
        Icon of the rating: the solid and fluid icons combined into one picture.

        The supplementary part adds nothing to it.

        :returns: The combined icon.
        :rtype: PySide6.QtGui.QPixmap
        """

        if self._stored_pixmap is DefaultStoredValue:
            simg = self.ip_solid.icon
            fimg = self.ip_fluid.icon

            img = simg | fimg

            self._stored_pixmap = img.pixmap

        return self._stored_pixmap
