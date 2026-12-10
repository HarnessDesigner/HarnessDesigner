# © 2025-2026 Kevin G. Schlosser

"""
The ``app_users`` table and its row class: the identities of the application's
users.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

import time
import uuid

from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from .. import id_generator as _id_generator
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class AppUsersTable(TableBase):

    """Lookup table mapping a MySQL login account to a compact app-level user id.

    Used by the row-id generation mechanism to resolve CURRENT_USER() to the
    16-bit author value embedded in every migrated row's id (the trailing
    2 bytes -- see database/id_generator.py) -- kept separate from MySQL's
    own account system since the two serve different purposes (authorization
    vs. a compact, display-friendly identity).

    This table's own row ids follow the exact same 128-bit layout as every
    other migrated table, with project_id fixed at 0 (an app user doesn't
    belong to a project) -- so the row is, in effect, mostly zero bytes with
    a real timestamp in the middle and the row's own trailing 2-byte user_id
    being the actual user identity being defined. See insert() below for how
    that user_id is chosen. User id 0 is reserved for rows inserted before
    any real user identity exists (single-seat / initial setup) -- see
    id_generator._LOCAL_USER_ID.
    """
    __table_name__ = 'app_users'

    # False because this table's id generation is bespoke (see insert()
    # below), not because the id itself is still a plain AUTO_INCREMENT
    # int -- TableBase.insert()'s generic __uses_uuid_id__ path would embed
    # id_generator._LOCAL_USER_ID (0) as this row's own trailing user_id,
    # which is wrong here: this row's whole purpose is to define a *new*,
    # never-before-used user_id, not record who authored the row.
    __uses_uuid_id__ = False

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``app_users`` table is missing any fields.

        :returns: ``True`` when fields have to be added.
        :rtype: bool
        """

        from ..create_database import app_users

        return app_users.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``app_users`` table.

        :param splash: Splash screen. Not used here.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import app_users

        app_users.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add any missing fields to the ``app_users`` table.
        """

        from ..create_database import app_users

        app_users.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["AppUser"]:
        """
        Iterate over every user in the table.

        :returns: A generator that yields each user.
        :rtype: Iterable[:class:`AppUser`]
        """

        for db_id in TableBase.__iter__(self):
            yield AppUser(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "AppUser":
        """
        Return one user, looked up by row id or MySQL account.

        :param item: The row id (int or bytes), or the MySQL account (str).
        :type item: int | bytes | str

        :returns: The user.
        :rtype: :class:`AppUser`

        :raises IndexError: When there is no row with that id.

        :raises KeyError: When no row has that MySQL account.
        """

        if isinstance(item, (int, bytes)):
            if item in AppUser or item in self:
                return AppUser(self, item)
            raise IndexError(str(item))

        db_id = self.select('id', mysql_account=item)
        if db_id:
            return AppUser(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, mysql_account: str, display_name: str = '') -> "AppUser":
        """
        Add a new app-level user identity.

        Deliberately does not go through :meth:`TableBase.insert
        <harness_designer.database.global_db.bases.TableBase.insert>`'s generic
        ``__uses_uuid_id__`` path -- that path embeds
        ``id_generator._LOCAL_USER_ID`` (0) as the row's own trailing user_id, meaning
        "authored by the local/no-identity user". This row's whole point is the
        opposite: to mint a *new* user_id that has never been used before, so it picks
        the next one itself by scanning every existing row's trailing user_id and
        taking the highest + 1 (starting from 0, so the first real user becomes 1 -- 0
        stays reserved, see the class docstring). New users are only ever added in
        multi-seat setups and very rarely, so scanning the whole (small) table
        client-side instead of a server-side locked counter is an acceptable trade for
        not needing MySQL-specific coordination here.

        :param mysql_account: The MySQL login account this identity maps to.
        :type mysql_account: str

        :param display_name: Friendly name shown in the UI.
        :type display_name: str

        :returns: The new entry.
        :rtype: :class:`AppUser`
        """

        max_user_id = 0
        for row_id in TableBase.__iter__(self):
            max_user_id = max(max_user_id, _id_generator.unpack_user_id(row_id))

        new_id = _id_generator.pack_global_row_id(time.time_ns(), max_user_id + 1)

        self._con.execute(
            f'INSERT INTO {self.__table_name__} (id, mysql_account, display_name) VALUES (?, ?, ?);',
            (new_id, mysql_account, display_name))
        self._con.commit()

        return AppUser(self, new_id)


class AppUser(EntryBase):

    """
    One app-level user identity.
    """

    _table: AppUsersTable = None

    _stored_mysql_account: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def mysql_account(self) -> str:
        """
        The MySQL login account this identity maps to.

        :returns: The account name.
        :rtype: str
        """

        if self._stored_mysql_account is DefaultStoredValue:
            self._stored_mysql_account = self._table.select('mysql_account', id=self._db_id)[0][0]

        return self._stored_mysql_account

    _stored_display_name: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def display_name(self) -> str:
        """
        The friendly name shown in the UI.

        :returns: The display name.
        :rtype: str
        """

        if self._stored_display_name is DefaultStoredValue:
            self._stored_display_name = self._table.select('display_name', id=self._db_id)[0][0]

        return self._stored_display_name

    @display_name.setter
    @_check_types.do
    def display_name(self, value: str) -> None:
        """
        Set the display name and save it.

        :param value: The new name.
        :type value: str
        """

        self._stored_display_name = value
        self._table.update(self._db_id, display_name=value)
        self._populate('display_name')
