# © 2025-2026 Kevin G. Schlosser

"""
Catalog table of part manufacturers.

The ``manufacturers`` lookup table: :class:`ManufacturersTable` finds and
adds rows and :class:`Manufacturer` wraps one of them.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import NameMixin, DescriptionMixin
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class ManufacturersTable(TableBase):
    """
    Table of the ``manufacturers`` rows.
    """

    __table_name__ = 'manufacturers'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``manufacturers`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        from ..create_database import manufacturers

        return manufacturers.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``manufacturers`` table from its schema definition.

        :param splash: Start-up splash screen; not used.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import manufacturers

        manufacturers.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``manufacturers`` table is missing.
        """

        from ..create_database import manufacturers

        manufacturers.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Manufacturer"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`Manufacturer` per row.
        :rtype: Iterable[:class:`Manufacturer`]
        """

        for db_id in TableBase.__iter__(self):
            yield Manufacturer(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Manufacturer":
        """
        Return the :class:`Manufacturer` with the given row id or name.

        An id whose row wrapper is already alive is answered without querying
        the database.

        :param item: Row id, or the value of the ``name`` column.
        :type item: int | bytes | str

        :returns: The row wrapper (one shared instance per row).
        :rtype: :class:`Manufacturer`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a string that matches no ``name``.
        """

        if isinstance(item, (int, bytes)):
            if item in Manufacturer or item in self:
                return Manufacturer(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', name=item)
        if db_id:
            return Manufacturer(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, name: str, description: str, address: str, contact_person: str,
               phone: str, ext: str, email: str, website: str) -> "Manufacturer":
        """
        Add a manufacturer.

        :param name: Company name.
        :type name: str

        :param description: Free text description.
        :type description: str

        :param address: Postal address.
        :type address: str

        :param contact_person: Name of the contact.
        :type contact_person: str

        :param phone: Phone number.
        :type phone: str

        :param ext: Phone extension.
        :type ext: str

        :param email: E-mail address.
        :type email: str

        :param website: Web site address.
        :type website: str

        :returns: The new row.
        :rtype: :class:`Manufacturer`
        """

        db_id = TableBase.insert(self, name=name, description=description, address=address,
                                 contact_person=contact_person, phone=phone, ext=ext, email=email,
                                 website=website)

        return Manufacturer(self, db_id)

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


class Manufacturer(EntryBase, NameMixin, DescriptionMixin):
    """
    One row of the ``manufacturers`` table.

    Name and description come from the mixins; this class adds the contact
    information.
    """

    _table: ManufacturersTable = None

    _stored_address: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def address(self) -> str:
        """
        Return the postal address.

        Read from the database on first access and cached on this instance.

        :returns: The ``address`` column.
        :rtype: str
        """

        if self._stored_address is DefaultStoredValue:
            self._stored_address = self._table.select('address', id=self._db_id)[0][0]

        return self._stored_address

    @address.setter
    @_check_types.do
    def address(self, value: str) -> None:
        """
        Set the postal address.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'address'``.

        :param value: New value for the column.
        :type value: str
        """

        self._stored_address = value
        self._table.update(self._db_id, address=value)
        self._populate('address')

    _stored_contact_person: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def contact_person(self) -> str:
        """
        Return the contact person.

        Read from the database on first access and cached on this instance.

        :returns: The ``contact_person`` column.
        :rtype: str
        """

        if self._stored_contact_person is DefaultStoredValue:
            self._stored_contact_person = self._table.select('contact_person', id=self._db_id)[0][0]

        return self._stored_contact_person

    @contact_person.setter
    @_check_types.do
    def contact_person(self, value: str) -> None:
        """
        Set the contact person.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'contact_person'``.

        :param value: New value for the column.
        :type value: str
        """

        self._stored_contact_person = value
        self._table.update(self._db_id, contact_person=value)
        self._populate('contact_person')

    _stored_phone: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def phone(self) -> str:
        """
        Return the phone number.

        Read from the database on first access and cached on this instance.

        :returns: The ``phone`` column.
        :rtype: str
        """

        if self._stored_phone is DefaultStoredValue:
            self._stored_phone = self._table.select('phone', id=self._db_id)[0][0]

        return self._stored_phone

    @phone.setter
    @_check_types.do
    def phone(self, value: str) -> None:
        """
        Set the phone number.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'phone'``.

        :param value: New value for the column.
        :type value: str
        """

        self._stored_phone = value
        self._table.update(self._db_id, phone=value)
        self._populate('phone')

    _stored_ext: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def ext(self) -> str:
        """
        Return the phone extension.

        Read from the database on first access and cached on this instance.

        :returns: The ``ext`` column.
        :rtype: str
        """

        if self._stored_ext is DefaultStoredValue:
            self._stored_ext = self._table.select('ext', id=self._db_id)[0][0]

        return self._stored_ext

    @ext.setter
    @_check_types.do
    def ext(self, value: str) -> None:
        """
        Set the phone extension.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'ext'``.

        :param value: New value for the column.
        :type value: str
        """

        self._stored_ext = value
        self._table.update(self._db_id, ext=value)
        self._populate('ext')

    _stored_email: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def email(self) -> str:
        """
        Return the e-mail address.

        Read from the database on first access and cached on this instance.

        :returns: The ``email`` column.
        :rtype: str
        """

        if self._stored_email is DefaultStoredValue:
            self._stored_email = self._table.select('email', id=self._db_id)[0][0]

        return self._stored_email

    @email.setter
    @_check_types.do
    def email(self, value: str) -> None:
        """
        Set the e-mail address.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'email'``.

        :param value: New value for the column.
        :type value: str
        """

        self._stored_email = value
        self._table.update(self._db_id, email=value)
        self._populate('email')

    _stored_website: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def website(self) -> str:
        """
        Return the web site address.

        Read from the database on first access and cached on this instance.

        :returns: The ``website`` column.
        :rtype: str
        """

        if self._stored_website is DefaultStoredValue:
            self._stored_website = self._table.select('website', id=self._db_id)[0][0]

        return self._stored_website

    @website.setter
    @_check_types.do
    def website(self, value: str) -> None:
        """
        Set the web site address.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'website'``.

        :param value: New value for the column.
        :type value: str
        """

        self._stored_website = value
        self._table.update(self._db_id, website=value)
        self._populate('website')
