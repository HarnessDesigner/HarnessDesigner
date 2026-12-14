# © 2025-2026 Kevin G. Schlosser

"""
Scrollable page that stacks property controls.
"""

from PySide6 import QtWidgets

from ... import check_types as _check_types


class Category(QtWidgets.QScrollArea):
    """
    Scroll area holding a vertical stack of property controls.

    Used as one page of the property panels; controls are added with
    :meth:`addWidget` and stay packed at the top.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str):
        """
        Build the empty scrollable stack.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Name of the category.
        :type label: str
        """

        QtWidgets.QScrollArea.__init__(self, parent)
        self._label = label

        self._container = QtWidgets.QWidget()
        self._sizer = QtWidgets.QVBoxLayout()
        self._sizer.setContentsMargins(3, 3, 3, 3)
        self._sizer.addStretch(1)
        self._container.setLayout(self._sizer)

        self.setWidget(self._container)
        self.setWidgetResizable(True)

    @_check_types.do
    def GetLabel(self) -> str:
        """
        Return the name of the category.

        :returns: The name.
        :rtype: str
        """

        return self._label

    @_check_types.do
    def SetLabel(self, value: str) -> None:
        """
        Store a new name for the category.

        Only the stored name changes; nothing on screen is updated here.

        :param value: New name.
        :type value: str
        """

        self._label = value

    @_check_types.do
    def addWidget(self, widget: QtWidgets.QWidget) -> None:
        """
        Add a property widget below those already in this category.

        :param widget: Widget to add.
        :type widget: :class:`~PySide6.QtWidgets.QWidget`
        """

        pos = self._sizer.count() - 1
        self._sizer.insertWidget(pos, widget)

