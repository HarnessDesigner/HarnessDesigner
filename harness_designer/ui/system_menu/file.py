# © 2025-2026 Kevin G. Schlosser

"""
The "File" menu of the menu bar.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui


class FileMenu(QtWidgets.QMenu):
    """
    Menu to load a project, edit its plugins and print the peg board.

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

        super().__init__('File', mainframe)
        self.mainframe = mainframe

        self.addAction('Load Project...').triggered.connect(self.on_load_project)
        self.addAction('Project Plugins...').triggered.connect(self.on_project_plugins)
        self.addSeparator()
        self.addAction('Print Peg Board...').triggered.connect(self.on_print_pegboard)

    @_check_types.do
    def on_load_project(self) -> None:
        """
        Start loading a project.
        """

        self.mainframe.load_project()

    @_check_types.do
    def on_project_plugins(self) -> None:
        """
        Edit the plugins the open project lists.
        """

        from ..dialogs import project_plugins_dialog as _project_plugins_dialog  # NOQA -- avoid a cycle at import time

        _project_plugins_dialog.edit_project_plugins(self.mainframe)

    @_check_types.do
    def on_print_pegboard(self) -> None:
        """
        Open the peg board printing window.
        """

        self.mainframe.show_pegboard_print()
