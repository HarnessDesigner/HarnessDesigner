# © 2025-2026 Kevin G. Schlosser

"""
SQLite-backed table wrappers for a configuration database.

The application's settings are handled by :mod:`harness_designer.config`,
which has its own wrappers; nothing in the package imports this module.
"""

from typing import Any
from typing import TYPE_CHECKING

import os
import sqlite3

from .. import check_types as _check_types


if TYPE_CHECKING:
    from .db_connectors import base as _connector_base


class ConfigTable:
    """
    One settings table of the SQLite database.

    It mimics part of a dictionary, so the saved entries can be accessed with the
    attribute name as the key.

    Public attributes:

    * name: The table name.
    """

    @_check_types.do
    def __init__(self, con: "_connector_base.ConnectorBase", name: str):
        """
        Wrap a table of an open database.

        :param con: SQLite connection used for all table operations (the
                    :class:`sqlite3.Connection` that :class:`ConfigDB` opens).
        :type con:  :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

        :param name: Table name.
        :type name:  str
        """

        self._con = con
        self.name = name

    @_check_types.do
    def __contains__(self, item: str) -> bool:
        """
        Return whether a key exists in the table.

        :param item: Setting name.
        :type item:  str

        :returns: True when the key exists.
        :rtype: bool
        """

        with self._con:
            cur = self._con.cursor()
            cur.execute(f'SELECT id FROM {self.name} WHERE key = "{item}";')
            if cur.fetchall():
                cur.close()
                return True

            cur.close()

        return False

    @_check_types.do
    def __getitem__(self, item: str) -> Any:
        """
        Fetch a stored value.

        The stored text is evaluated back into a Python value; text that does not
        evaluate is returned as the string it is.

        :param item: Setting name.
        :type item:  str

        :returns: The stored value.
        :rtype: Any

        :raises IndexError: The key is not in the table.
        """

        with self._con:
            cur = self._con.cursor()
            cur.execute(f'SELECT value FROM {self.name} WHERE key = "{item}";')
            value = cur.fetchall()[0][0]
            cur.close()

        try:
            return eval(value)
        except:  # NOQA
            return value

    @_check_types.do
    def __setitem__(self, key: str, value: Any) -> None:
        """
        Insert or update a value; it is stored as its ``str``.

        :param key: Setting name.
        :type key:  str

        :param value: Value to persist.
        :type value:  Any
        """

        value = str(value)

        if key not in self:
            with self._con:
                cur = self._con.cursor()
                cur.execute(f'INSERT INTO {self.name} (key, value) VALUES(?, ?);', (key, value))
                self._con.commit()
                cur.close()
        else:
            with self._con:
                cur = self._con.cursor()
                cur.execute(f'UPDATE {self.name} SET value = "{value}" WHERE key = "{key}";')

                self._con.commit()
                cur.close()

    @_check_types.do
    def __delitem__(self, key: str) -> None:
        """
        Delete a key from the table.

        :param key: Setting name.
        :type key:  str
        """

        with self._con:
            cur = self._con.cursor()
            cur.execute(f'DELETE FROM {self.name} WHERE key = "{key}"')
            self._con.commit()
            cur.close()


class ConfigDB:
    """
    The connection to the SQLite configuration database.

    It hands out the table wrappers and creates tables on demand. Loaded values
    are not cached here, since settings are mostly read when the application
    starts and written when one changes and when the application exits.

    Public attributes:

    * lock: A :class:`threading.Lock` for the caller; the methods of this class
            do not take it.
    """

    @_check_types.do
    def __init__(self, app_data: str):

        """
        Open ``config.db``, creating the file if needed.

        :param app_data: Directory where ``config.db`` is stored.
        :type app_data:  str
        """

        import threading

        self.lock = threading.Lock()

        config_db_file = os.path.join(app_data, 'config.db')

        self._con = sqlite3.connect(config_db_file, check_same_thread=False)

    @_check_types.do
    def __contains__(self, item: str) -> bool:
        """
        Return whether a table exists in the database.

        :param item: Table name.
        :type item:  str

        :returns: True when the table exists.
        :rtype: bool
        """

        with self._con:
            cur = self._con.cursor()
            cur.execute('SELECT name FROM sqlite_master WHERE type="table";')
            tables = [row[0] for row in cur.fetchall()]
            cur.close()

        return item in tables

    @_check_types.do
    def __getitem__(self, item: str) -> "ConfigTable":
        """
        Return the wrapper of a table, creating the table if it is missing.

        :param item: Table name.
        :type item:  str

        :returns: The table wrapper.
        :rtype: :class:`ConfigTable`
        """

        if item not in self:
            with self._con:
                cur = self._con.cursor()
                cur.execute(f'CREATE TABLE {item}('
                            'id INTEGER PRIMARY KEY AUTOINCREMENT, '
                            'key TEXT UNIQUE NOT NULL, '
                            'value TEXT NOT NULL);')

                self._con.commit()
                cur.close()

        return ConfigTable(self._con, item)

    @_check_types.do
    def close(self) -> None:
        """
        Close the database connection.
        """

        self._con.close()
