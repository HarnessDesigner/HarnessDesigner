# © 2025-2026 Kevin G. Schlosser

from typing import TYPE_CHECKING

from PySide6 import QtWidgets
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui


class FileMenu(QtWidgets.QMenu):
    """
    Represent a file menu in :mod:`harness_designer.ui.system_menu.file`.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame"):
        """
        Initialise the :class:`FileMenu` instance.

        :param mainframe: Main application frame.
        :type mainframe: :class:`_ui.MainFrame`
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
        Handle the load project action.
        """

        self.mainframe.load_project()

    @_check_types.do
    def on_project_plugins(self) -> None:
        """
        Handle the project plugins action: edit the plugins the open project lists.
        """
        from ..dialogs import project_plugins_dialog as _project_plugins_dialog  # NOQA -- avoid a cycle at import time

        _project_plugins_dialog.edit_project_plugins(self.mainframe)

    @_check_types.do
    def on_print_pegboard(self) -> None:
        """
        Handle the print peg board action.
        """

        self.mainframe.show_pegboard_print()
