# © 2025-2026 Kevin G. Schlosser

"""
Database connections for the download worker threads.

Each thread gets a connection of its own, so a commit on one never commits
another's half-done work. Both kinds of database are used through the same
``execute`` / ``fetchall`` / ``commit`` / ``close`` methods.
"""

from typing import TYPE_CHECKING, Any, Union as _Union


if TYPE_CHECKING:
    import sqlite3
    from pymysql.connections import Connection as MySQLConnection
    from pymysql.cursors import Cursor as MySQLCursor


class BaseConnector:
    """
    Wrap a low-level database connection used by a worker thread.
    """

    def __init__(self, con: _Union["sqlite3.Connection", "MySQLConnection"],
                 cur: _Union["sqlite3.Cursor", "MySQLCursor"]):

        """
        Store the connection and cursor.

        :param con: Open database connection.
        :type con: :class:`~sqlite3.Connection` | :class:`~pymysql.connections.Connection`

        :param cur: Open cursor of *con*.
        :type cur: :class:`~sqlite3.Cursor` | :class:`~pymysql.cursors.Cursor`
        """

        self._connection = con
        self._cursor = cur

    def execute(self, cmd: str, params: tuple | list | None = None) -> None:
        """
        Execute a SQL statement with the wrapped cursor.

        :param cmd: SQL statement.
        :type cmd: str

        :param params: Values bound to the placeholders in *cmd*.
        :type params: tuple | list | None
        """

        if params is None:
            self._cursor.execute(cmd)
        else:
            self._cursor.execute(cmd, params)

    def fetchall(self) -> list[tuple]:
        """
        Return all remaining rows of the last statement.

        :returns: The rows.
        :rtype: list[tuple]
        """

        return self._cursor.fetchall()

    def commit(self) -> None:
        """
        Commit the current transaction.
        """

        self._connection.commit()

    def close(self) -> None:
        """
        Close the cursor and the connection, ignoring any error.
        """

        try:
            self._cursor.close()
            self._connection.close()
        except:  # NOQA
            pass


class MySQLConnector(BaseConnector):
    """
    A worker thread's connection to a MySQL database.

    It is in autocommit mode, so that a transaction left open by a ``SELECT``
    does not go on showing the worker the tables as they were then.
    """

    def __init__(self, host: str, port: int, user: str,
                 password: str, database: str):

        """
        Open the connection with the same settings the application uses.

        :param host: MySQL host name or address.
        :type host: str

        :param port: MySQL server port.
        :type port: int

        :param user: MySQL user name.
        :type user: str

        :param password: MySQL password.
        :type password: str

        :param database: MySQL database name.
        :type database: str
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

        When there are parameters the placeholders are rewritten to PyMySQL's
        ``%s`` style first.

        :param cmd: SQL statement.
        :type cmd: str

        :param params: Values bound to the placeholders in *cmd*.
        :type params: tuple | list | None
        """

        if params is not None:
            cmd = self._to_format_style(cmd)

        super().execute(cmd, params)

    def fetchall(self) -> list[tuple]:
        """
        Return all remaining rows of the last statement as a list.

        :returns: The rows.
        :rtype: list[tuple]
        """

        return list(super().fetchall())


class SQLiteConnector(BaseConnector):
    """
    A worker thread's connection to a SQLite database.
    """

    def __init__(self, path: str):
        """
        Open the database file.

        :param path: Path to the SQLite database file.
        :type path: str
        """

        import sqlite3

        con = sqlite3.connect(path)
        cur = con.cursor()

        super().__init__(con, cur)


def connect_to_database(credentials: dict[str, Any]) -> _Union[BaseConnector, None]:
    """
    Create a connector for a worker thread from the application's credentials.

    :param credentials: The connection details the application's own connector
                        was opened with: ``type`` plus either ``database_path``
                        or ``host``, ``port``, ``user``, ``password`` and
                        ``database``.
    :type credentials: dict[str, Any]

    :returns: A connector, or ``None`` when the database type is unknown.
    :rtype: :class:`BaseConnector` | None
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
