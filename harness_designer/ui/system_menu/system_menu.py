# © 2025-2026 Kevin G. Schlosser

"""
The main window's menu bar, assembled from one class per menu.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets

from . import file as _file
from . import edit as _edit
from . import database as _database
from . import settings as _settings
from . import view as _view
from . import window as _window
from . import help as _help
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui


class SystemMenu(QtWidgets.QMenuBar):
    """
    Menu bar holding the top level menus of the application.

    Public attributes:

    * mainframe: The main application window.
    * file, edit, view, database, settings, window, help: The menus.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame"):
        """
        Create and add every menu.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        super().__init__(mainframe)
        self.mainframe = mainframe

        self.file = _file.FileMenu(mainframe)
        self.addMenu(self.file)

        self.edit = _edit.EditMenu(mainframe)
        self.addMenu(self.edit)

        self.view = _view.ViewMenu(mainframe)
        self.addMenu(self.view)

        self.database = _database.DatabaseMenu(mainframe)
        self.addMenu(self.database)

        self.settings = _settings.SettingsMenu(mainframe)
        self.addMenu(self.settings)

        self.window = _window.WindowMenu(mainframe)
        self.addMenu(self.window)

        self.help = _help.HelpMenu(mainframe)
        self.addMenu(self.help)
