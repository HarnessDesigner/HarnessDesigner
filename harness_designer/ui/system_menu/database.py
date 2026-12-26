# © 2025-2026 Kevin G. Schlosser

"""
The "Database" menu of the menu bar.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets
from ... import check_types as _check_types


try:
    import pymysql
except ImportError:
    pymysql = None


from ... import config as _config


if TYPE_CHECKING:
    from ... import ui as _ui


DBConfig = _config.Config.database
MySQLConfig = _config.Config.database.mysql
SQLiteConfig = _config.Config.database.sqlite


class DatabaseMenu(QtWidgets.QMenu):
    """
    Menu with the database connection settings.

    The MySQL entry is only added when ``pymysql`` can be imported.

    Public attributes:

    * mainframe: The main application window.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame"):
        """
        Build the menu entries.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        super().__init__('Database', mainframe)
        self.mainframe = mainframe

        self.addAction('SQLite Settings').triggered.connect(self.on_sqlite_settings)

        if pymysql is not None:
            self.addAction('MySQL Settings').triggered.connect(self.on_mysql_settings)

        self.addSeparator()

        self.addAction('Add Schematic Symbol...').triggered.connect(self.on_add_schematic_symbol)

    @_check_types.do
    def on_add_schematic_symbol(self, *_: object) -> None:
        """
        Add a schematic symbol of the user's own.
        """

        from ...handlers import electrical_symbol_handler as _symbol_handler

        _symbol_handler.add_symbol(self.mainframe, self.mainframe)

    @_check_types.do
    def on_sqlite_settings(self) -> None:
        """
        Placeholder for the "SQLite Settings" entry; does nothing.
        """


        pass

    if pymysql is None:
        @_check_types.do
        def on_mysql_settings(self) -> None:
            """
            Stand-in used when ``pymysql`` is missing; does nothing.
            """

            pass

    else:
        @_check_types.do
        def on_mysql_settings(self) -> None:
            """
            Edit the MySQL connection settings.

            When the options dialog is accepted its values are written to the MySQL
            section of the configuration.
            """

            from ...database.db_connectors.mysql_connector import settings_dialog as _mysql_settings

            dlg = _mysql_settings.SQLOptionsDialog(self.mainframe)
            if dlg.exec() == dlg.Accepted:
                settings = dlg.GetValue()
                for key, value in settings.items():
                    setattr(MySQLConfig, key, value)
