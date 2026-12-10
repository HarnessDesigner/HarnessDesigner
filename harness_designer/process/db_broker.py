# © 2025-2026 Kevin G. Schlosser

from typing import TYPE_CHECKING, Any, Union as _Union


if TYPE_CHECKING:
    import sqlite3
    from pymysql.connections import Connection as MySQLConnection
    from pymysql.cursors import Cursor as MySQLCursor


class BaseConnector:
    """
    Wrap a low-level database connection used by monitor workers.
    """

    def __init__(self, con: _Union["sqlite3.Connection", "MySQLConnection"],
                 cur: _Union["sqlite3.Cursor", "MySQLCursor"]):

        """
        Initialize the connection and cursor wrapper.

        :param con: Open database connection.
        :type con: UNKNOWN

        :param cur: Open cursor associated with ``con``.
        :type cur: UNKNOWN
        """

        self._connection = con
        self._cursor = cur

    def execute(self, cmd: str, params: tuple | list | None = None) -> None:
        """
        Execute a SQL statement with the wrapped cursor.

        :param cmd: SQL command string to execute.
        :type cmd: UNKNOWN

        :param params: Bound parameters for ``cmd``, if any.
        :type params: UNKNOWN

        :returns: The connector-specific cursor result, if one is returned.
        :rtype: UNKNOWN
        """

        if params is None:
            self._cursor.execute(cmd)
        else:
            self._cursor.execute(cmd, params)

    def fetchall(self) -> list[tuple]:
        """
        Fetch all rows from the wrapped cursor.

        :returns: All remaining rows from the cursor.
        :rtype: list[tuple]
        """

        return self._cursor.fetchall()

    def commit(self) -> None:
        """
        Commit the wrapped database transaction.

        :returns: ``None``.
        :rtype: None
        """

        self._connection.commit()

    def close(self) -> None:
        """
        Close the wrapped cursor and connection if possible.

        :returns: ``None``.
        :rtype: None
        """

        try:
            self._cursor.close()
            self._connection.close()
        except:  # NOQA
            pass


class MySQLConnector(BaseConnector):
    """
    Open a monitor-side connection to a MySQL database.
    """

    def __init__(self, host: str, port: int, user: str,
                 password: str, database: str):

        """
        Initialize the MySQL monitor connector.

        :param host: MySQL host name or address.
        :type host: UNKNOWN

        :param port: MySQL server port.
        :type port: UNKNOWN

        :param user: MySQL user name.
        :type user: UNKNOWN

        :param password: MySQL password.
        :type password: UNKNOWN

        :param database: MySQL database name.
        :type database: UNKNOWN
        """

        from ..database.db_connectors.mysql_connector import pymysql_setup as _setup

        # every statement commits by itself: a transaction left open by a
        # SELECT would go on showing the worker the tables as they were then
        con = _setup.open_connection(host=host, port=port, user=user, password=password,
                                     database=database, autocommit=True)

        super().__init__(con, con.cursor())

        self._to_format_style = _setup.to_format_style

    def execute(self, cmd: str, params: tuple | list | None = None) -> None:
        """
        Execute a SQL statement written with ``?`` placeholders.

        :param cmd: SQL command string to execute.
        :type cmd: str

        :param params: Bound parameters for ``cmd``, if any.
        :type params: tuple | list | None

        :returns: ``None``.
        :rtype: None
        """

        if params is not None:
            cmd = self._to_format_style(cmd)

        super().execute(cmd, params)

    def fetchall(self) -> list[tuple]:
        """
        Fetch all rows from the wrapped cursor.

        :returns: All remaining rows from the cursor.
        :rtype: list[tuple]
        """

        return list(super().fetchall())


class SQLiteConnector(BaseConnector):
    """
    Open a monitor-side connection to a SQLite database.
    """

    def __init__(self, path: str):
        """
        Initialize the SQLite monitor connector.

        :param path: Path to the SQLite database file.
        :type path: UNKNOWN
        """

        import sqlite3

        con = sqlite3.connect(path)
        cur = con.cursor()

        super().__init__(con, cur)


def connect_to_database(credentials: dict[str, Any]) -> _Union[BaseConnector, None]:
    """
    Create a connector for a worker thread from the app's credentials.

    :param credentials: The connection details the app's own connector was opened with.
    :type credentials: UNKNOWN

    :returns: A connector instance for the supplied credentials.
    :rtype: BaseConnector | None
    """

    from ..database import db_connectors as _db_connectors

    if credentials['type'] == _db_connectors.CONNECTOR_SQLITE:
        return SQLiteConnector(credentials['database_path'])

    elif credentials['type'] == _db_connectors.CONNECTOR_MYSQL:
        return MySQLConnector(
            host=credentials['host'],
            port=credentials['port'],
            user=credentials['user'],
            password=credentials['password'],
            database=credentials['database']
        )
