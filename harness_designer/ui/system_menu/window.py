# © 2025-2026 Kevin G. Schlosser

"""
The "Window" menu of the menu bar.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui


class WindowMenu(QtWidgets.QMenu):
    """
    The "Window" menu; it has no entries yet.

    Public attributes:

    * mainframe: The main application window.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame"):
        """
        Create the empty menu.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        super().__init__('Window', mainframe)
        self.mainframe = mainframe
