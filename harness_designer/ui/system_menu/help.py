# © 2025-2026 Kevin G. Schlosser

"""
The "Help" menu of the menu bar.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets

from ..dialogs import about_dialog as _about_dialog
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui


class HelpMenu(QtWidgets.QMenu):
    """
    Menu with the About entry.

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

        super().__init__('Help', mainframe)
        self.mainframe = mainframe

        self.addAction('About Harness Designer').triggered.connect(self.on_about)

    @_check_types.do
    def on_about(self) -> None:
        """
        Open the About dialog.
        """

        dlg = _about_dialog.AboutDialog(self.mainframe)
        dlg.exec()
