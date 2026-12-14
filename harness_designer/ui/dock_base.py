# © 2025-2026 Kevin G. Schlosser

"""
The dock widget and the base class shared by the editor docks.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets
from PySide6 import QtCore
from .. import check_types as _check_types

if TYPE_CHECKING:
    from . import mainframe as _mainframe


_DefaultFeatures = (QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetClosable |
                    QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetFloatable |
                    QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetMovable)


class DockWidget(QtWidgets.QDockWidget):
    """
    A ``QDockWidget`` with ``Raise`` and ``Show`` convenience methods.
    """

    @_check_types.do
    def Raise(self) -> None:
        """
        Bring the dock in front of the docks it is tabbed or stacked with.
        """

        self.raise_()

    @_check_types.do
    def Show(self, flag: bool = True) -> None:
        """
        Show and raise the dock, or hide it.

        :param flag: ``True`` to show and raise, ``False`` to hide.
        :type flag: bool
        """

        if flag:
            self.show()
            self.raise_()

        else:
            self.hide()


class DockBase:
    """
    Base class of the editor dock wrappers.

    A subclass sets ``_ui_obj`` to its panel widget before calling
    ``super().__init__()``; this class then wraps the panel in a dock and adds it
    to the main window.

    Public attributes:

    * mainframe: The main window the dock belongs to.
    """

    _ui_obj = None

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame", title: str,
                 name: str, area: QtCore.Qt.DockWidgetArea = None,
                 features: QtWidgets.QDockWidget.DockWidgetFeature = _DefaultFeatures):
        """
        Create the dock, show it and add it to the main window.

        :param mainframe: Main window that receives the dock.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param title: Title shown on the dock.
        :type title: str

        :param name: Qt object name of the dock.
        :type name: str

        :param area: Dock area to add it to; ``None`` means the right side.
        :type area: :class:`~PySide6.QtCore.Qt.DockWidgetArea`

        :param features: Dock features; by default closable, floatable and movable.
        :type features: :class:`~PySide6.QtWidgets.QDockWidget.DockWidgetFeature`
        """

        self.mainframe = mainframe

        self._dock = DockWidget(title, mainframe)

        self._dock.setObjectName(name)
        self._dock.setWindowTitle(title)
        self._dock.setWidget(self._ui_obj)
        self._dock.setFeatures(features)
        self._dock.Show()

        if area is None:
            area = QtCore.Qt.DockWidgetArea.RightDockWidgetArea

        mainframe.addDockWidget(area, self._dock)

    @property
    @_check_types.do
    def dock(self) -> DockWidget:
        """
        The underlying Qt dock widget.

        :returns: The dock.
        :rtype: :class:`DockWidget`
        """

        return self._dock

    @_check_types.do
    def IsShown(self) -> bool:
        """
        Whether the dock is visible.

        :returns: ``True`` when the dock widget is visible.
        :rtype: bool
        """

        return self._dock.isVisible()

    @_check_types.do
    def Show(self, show: bool = True) -> None:
        """
        Show and raise the dock, or hide it.

        Hiding does not close or destroy the dock.

        :param show: ``True`` to show and raise, ``False`` to hide.
        :type show: bool
        """

        if show:
            self._dock.show()
            self._dock.raise_()
        else:
            self._dock.hide()

    @_check_types.do
    def Refresh(self, *_, **__) -> None:
        """
        Call ``Refresh`` on the panel widget.

        :param _: Ignored.

        :param __: Ignored.
        """

        self._ui_obj.Refresh()

    @_check_types.do
    def Destroy(self) -> None:
        """
        Schedule the panel widget for deletion.
        """

        self._ui_obj.deleteLater()
