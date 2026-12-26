# © 2025-2026 Kevin G. Schlosser

"""MySQL connector dialogs and connection management classes."""

from typing import TYPE_CHECKING, Union as _Union

import threading
from decimal import Decimal as _Decimal
from time import struct_time as _struct_time
from datetime import (date as _date,
                      datetime as _datetime,
                      time as _time,
                      timedelta as _timedelta)

import pymysql
from pymysql.constants import ER as _ER
from pymysql.cursors import Cursor as _MySQLCursor
from PySide6 import QtCore, QtWidgets

from .. import base as _base
from . import pymysql_setup as _setup
from . import row_id_functions as _row_id_functions
from ....ui.widgets import auto_complete
from .... import logger as _logger
from .... import config as _config
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .... import ui as _ui


Config = _config.Config.database.mysql


_StrOrBytes = _Union[str, bytes]
_ToMysqlInputTypes = _Union[int, float, _Decimal, _StrOrBytes, bool, _datetime, _date, _time, _struct_time, _timedelta] | None
_ToPythonOutputTypes = _Union[float, int, _Decimal, _StrOrBytes, _date, _timedelta, _datetime] | None
_ParamsSequenceType = list | tuple
_ParamsDictType = dict[str, _ToMysqlInputTypes]
_ParamsSequenceOrDictType = _Union[_ParamsDictType, _ParamsSequenceType]
_RowType = tuple[_ToPythonOutputTypes, ...]


class LoginDialog(QtWidgets.QDialog):
    """
    Dialog that asks the user for the MySQL user name and password.

    It also has a Settings button that opens the connection settings dialog.

    Public attributes:

    * username_ctrl: Auto completing user name field offering the recently used
                     names.
    * password_ctrl: Masked password field.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the login dialog widgets.

        :param parent: Parent widget of the dialog.
        :type parent: :class:`PySide6.QtWidgets.QWidget`
        """

        QtWidgets.QDialog.__init__(self, parent, QtCore.Qt.WindowType.Dialog | QtCore.Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle('LOGIN')
        self.resize(400, 250)

        layout = QtWidgets.QVBoxLayout(self)

        user_row = QtWidgets.QHBoxLayout()
        user_label = QtWidgets.QLabel('Username:')
        self.username_ctrl = auto_complete.AutoComplete(
            self, autocomplete_choices=Config.recent_users)
        user_row.addWidget(user_label)
        user_row.addWidget(self.username_ctrl)
        layout.addLayout(user_row)

        pass_row = QtWidgets.QHBoxLayout()
        pass_label = QtWidgets.QLabel('Password:')
        self.password_ctrl = QtWidgets.QLineEdit()
        self.password_ctrl.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        pass_row.addWidget(pass_label)
        pass_row.addWidget(self.password_ctrl)
        layout.addLayout(pass_row)

        layout.addStretch(1)

        btn_row = QtWidgets.QHBoxLayout()
        self._settings_button = QtWidgets.QPushButton('Settings')
        btn_row.addWidget(self._settings_button)
        btn_row.addStretch()

        button_box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        # Rename OK to Login
        ok_btn = button_box.button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
        ok_btn.setText('Login')
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)

        btn_row.addWidget(button_box)
        layout.addLayout(btn_row)

        self._settings_button.clicked.connect(self._on_settings_button)

    @_check_types.do
    def _on_settings_button(self) -> None:
        """
        Open the MySQL settings dialog and save the changes if accepted.

        Each value returned by the settings dialog is assigned to the
        ``database.mysql`` configuration.
        """

        try:
            from . import settings_dialog
        except ImportError:
            import settings_dialog

        dlg = settings_dialog.SQLOptionsDialog(self)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            values = dlg.GetValue()
            for key, value in values.items():
                setattr(Config, key, value)

    @_check_types.do
    def GetValue(self) -> tuple[str, str]:
        """
        Return the user name and password entered in the dialog.

        :returns: The user name and the password.
        :rtype: tuple[str, str]
        """

        return (
            self.username_ctrl.GetValue(),
            self.password_ctrl.text()
        )


class SQLConnector(_base.ConnectorBase):

    """
    Implement database access through :mod:`pymysql`.

    One connection is shared by the whole app. PyMySQL connections cannot be
    used by two threads at once, so every exchange with the server is made
    under a lock, and each thread gets a cursor of its own so that its
    ``execute`` and the ``fetch`` that follows belong together. The cursors
    are buffered: a result is read completely inside ``execute``.
    """
    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame"):
        """
        Set up the connector without connecting yet.

        :param mainframe: Main application frame that owns the connector.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        super().__init__(mainframe, Config.database_name)
        self._connection: pymysql.connections.Connection = None
        self._local = threading.local()
        self._lock = threading.RLock()

    @property
    def _cursor(self) -> _MySQLCursor | None:
        """
        Cursor of the calling thread, made on first use.

        :returns: The cursor, or ``None`` while there is no connection.
        :rtype: :class:`pymysql.cursors.Cursor` | None
        """

        if self._connection is None:
            return None

        local = self._local

        if getattr(local, 'connection', None) is not self._connection:
            local.cursor = self._connection.cursor()
            local.connection = self._connection

        return local.cursor

    @_check_types.do
    def connect(self) -> bool:
        """
        Ask for the login and connect to the configured MySQL database.

        Failures are logged. On success the user name is moved to the front of
        the recent users (at most five are kept), the server side row id
        functions are created and the download manager is started with the
        connection details, since the download threads open connections of their
        own.

        :returns: ``True`` when the connection succeeds, ``False`` when the
                  dialog is cancelled or the connection fails.
        :rtype: bool

        :raises RuntimeError: If showing the login dialog or reading it fails.
        """

        dlg = LoginDialog(self.mainframe)
        try:
            if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                username, password = dlg.GetValue()
            else:
                return False
        except:  # NOQA
            raise RuntimeError('This should not happen')

        try:
            self._connection = _setup.open_connection(
                host=Config.host, port=Config.port, user=username,
                password=password, database=self.db_name)
        except pymysql.MySQLError as err:
            code = err.args[0] if err.args else None

            if code == _ER.ACCESS_DENIED_ERROR:
                _logger.database("Something is wrong with your user name or password")
            elif code == _ER.BAD_DB_ERROR:
                _logger.database("Database does not exist")
            else:
                _logger.traceback(err, 'MYSQL DATABASE')
            return False
        except (OSError, RuntimeError, ValueError) as err:
            # an unreadable certificate file, a bad setting, or a missing
            # "cryptography" package for password authentication without TLS
            _logger.traceback(err, 'MYSQL DATABASE')
            return False

        if username in Config.recent_users:
            Config.recent_users.remove(username)
        Config.recent_users.insert(0, username)

        while len(Config.recent_users) > 5:
            Config.recent_users = Config.recent_users[:-1]

        from .. import CONNECTOR_MYSQL

        self._ensure_row_id_functions()

        # the download threads open connections of their own
        self.mainframe.download_manager.start(
            dict(type=CONNECTOR_MYSQL, host=Config.host, port=Config.port,
                 user=username, password=password, database=self.db_name))

        return True

    @_check_types.do
    def _ensure_row_id_functions(self) -> None:
        """
        Create or replace the server side row id functions.

        Runs
        :data:`~harness_designer.database.db_connectors.mysql_connector.row_id_functions.ROW_ID_STATEMENTS`,
        which make the functions and their state table, and commits. It runs on
        every connect -- cheap (a handful of DDL statements) and keeps every
        seat's schema in sync with the current function bodies, the same way
        table field updates already happen on every startup.
        """

        with self._lock:
            for statement in _row_id_functions.ROW_ID_STATEMENTS:
                self._cursor.execute(statement)

            self._connection.commit()

    @_check_types.do
    def get_tables(self) -> list[str]:
        """
        Return the tables of the configured MySQL schema.

        :returns: A list of table names.
        :rtype: list[str]
        """

        self.execute(f'SELECT table_name FROM information_schema.tables WHERE table_schema = "{self.db_name}";')
        res = self.fetchall()

        return [item[0] for item in res]

    @_check_types.do
    def execute(self, operation: str,
                params: _ParamsSequenceOrDictType | None = None,
                multi: bool = False) -> None:

        """
        Execute a statement with the calling thread's cursor.

        The statement is run while holding the connection lock. With a list or
        tuple of parameters the ``?`` placeholders are first rewritten with
        :func:`~harness_designer.database.db_connectors.mysql_connector.pymysql_setup.to_format_style`.

        :param operation: SQL statement, with ``?`` placeholders for a sequence
                          of parameters (``%(name)s`` for a dict).
        :type operation: str

        :param params: Parameters for the statement.
        :type params: dict | list | tuple | None

        :param multi: Not supported; run the statements one at a time.
        :type multi: bool

        :raises NotImplementedError: If ``multi`` is set.
        """

        if multi:
            raise NotImplementedError('execute one statement at a time')

        if isinstance(params, (list, tuple)):
            operation = _setup.to_format_style(operation)

        with self._lock:
            self._cursor.execute(operation, params)

    @_check_types.do
    def executemany(self, operation: str, seq_params: list | tuple) -> None:

        """
        Execute a statement once for each of several parameter sets.

        Runs under the connection lock. When the parameter sets are lists or
        tuples the ``?`` placeholders are rewritten to PyMySQL's format style
        first.

        :param operation: SQL statement, with ``?`` placeholders for sequences
                          of parameters (``%(name)s`` for dicts).
        :type operation: str

        :param seq_params: Sequence of parameter sets.
        :type seq_params: list | tuple
        """

        if seq_params and isinstance(seq_params[0], (list, tuple)):
            operation = _setup.to_format_style(operation)

        with self._lock:
            self._cursor.executemany(operation, seq_params)

    @property
    @_check_types.do
    def lastrowid(self) -> int | None:

        """
        Return the row id generated by the last insert of this thread's cursor.

        :returns: The row id reported by the cursor.
        :rtype: int | None
        """

        return self._cursor.lastrowid

    @_check_types.do
    def fetchone(self) -> _RowType | None:
        """
        Fetch the next row from this thread's cursor.

        :returns: The next row, or ``None`` when there is none.
        :rtype: :class:`tuple` | None
        """

        return self._cursor.fetchone()

    @_check_types.do
    def fetchmany(self, size: int | None = None) -> list[_RowType]:
        """
        Fetch several rows from this thread's cursor.

        :param size: Largest number of rows; ``None`` uses the cursor's default.
        :type size: int | None

        :returns: The fetched rows.
        :rtype: list[tuple]
        """

        return list(self._cursor.fetchmany(size))

    @_check_types.do
    def fetchall(self) -> list[_RowType]:
        """
        Fetch all remaining rows from this thread's cursor.

        :returns: The remaining rows.
        :rtype: list[tuple]
        """

        return list(self._cursor.fetchall())

    @_check_types.do
    def commit(self) -> None:
        """
        Commit the current transaction, under the connection lock.
        """

        with self._lock:
            self._connection.commit()

    @_check_types.do
    def close(self) -> None:
        """
        Commit, close the connection and forget the cursors.
        """

        with self._lock:
            self.commit()

            self._cursor.close()
            self._connection.close()

            self._local = threading.local()
            self._connection = None
