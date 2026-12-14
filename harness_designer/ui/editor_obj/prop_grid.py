# © 2025-2026 Kevin G. Schlosser

"""
A tab widget that holds one page of property controls per category.
"""

from PySide6 import QtWidgets
from ... import check_types as _check_types


class PropertyGrid(QtWidgets.QTabWidget):
    """
    Tabbed container for the property pages of an object editing control.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None):
        """
        Create an empty grid with its tabs on top.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget | None
        """

        super().__init__(parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

    @_check_types.do
    def Clear(self) -> None:
        """
        Remove every tab.
        """

        self.clear()

    @_check_types.do
    def Append(self, item: QtWidgets.QWidget) -> None:
        """
        Realize a property page and add it as a tab under its label.

        :param item: The page; it must have ``Realize`` and ``GetLabel`` methods.
        :type item: QtWidgets.QWidget
        """

        item.Realize()
        self.addTab(item, item.GetLabel())
