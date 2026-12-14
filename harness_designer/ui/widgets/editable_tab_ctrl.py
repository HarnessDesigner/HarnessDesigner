# © 2025-2026 Kevin G. Schlosser

"""
A tab widget whose tabs can be renamed, added and deleted by the user.
"""

from typing import cast

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui
from ... import check_types as _check_types


class EditableTabBar(QtWidgets.QTabBar):
    """
    Tab bar with in-place renaming and a context menu for the tabs.

    The widget only asks for tabs to be added or deleted through its signals; the
    owner does it. Renaming changes the tab text here and then reports it.

    Public attributes:

    * tabRenamed: Signal (index, old name, new name, page widget).
    * tabDeleteRequested: Signal (index, name, page widget).
    * tabAddRequested: Signal carrying the index a new tab would get (the tab
                       count).
    """

    # index, old_name, new_name, widget
    tabRenamed: QtCore.SignalInstance = (
        QtCore.Signal(int, str, str, QtWidgets.QWidget))

    # index, name, widget
    tabDeleteRequested: QtCore.SignalInstance = (
        QtCore.Signal(int, str, QtWidgets.QWidget))

    # new tab index (last + 1)
    tabAddRequested: QtCore.SignalInstance = QtCore.Signal(int)

    @_check_types.do
    def __init__(self, parent: "EditableTabCtrl"):
        """
        Create the bar and its hidden pop-up line edit used for renaming.

        :param parent: The tab widget that owns the bar; it supplies the menu labels
                       and the tooltip.
        :type parent: :class:`EditableTabCtrl`
        """

        self._tab_widget = parent
        super().__init__(parent)
        self._editor = QtWidgets.QLineEdit(self)
        self._editor.setWindowFlags(QtCore.Qt.WindowType.Popup)
        self._editor.hide()
        self._editor.editingFinished.connect(self._finish_editing)
        self._editing_index = -1

        if parent.tab_bar_tooltip:
            self.setToolTip(parent.tab_bar_tooltip)

    @_check_types.do
    def contextMenuEvent(self, event: QtGui.QContextMenuEvent) -> None:
        """
        Show the menu of tab actions for the clicked place.

        Over empty space there is only the add action. Over any tab but the first
        there are rename, add and delete. An action whose label is empty is left out.
        The first tab gets no actions.

        :param event: The context menu event.
        :type event: :class:`~PySide6.QtGui.QContextMenuEvent`
        """

        index = self.tabAt(event.pos())

        menu = QtWidgets.QMenu(self)

        if index < 0 and self._tab_widget.add_tab_label:
            action = QtGui.QAction(self._tab_widget.add_tab_label, self)
            action.triggered.connect(
                lambda checked=False, i=index: self._request_add(i)
            )

            menu.addAction(action)
        elif index > 0:
            if self._tab_widget.rename_tab_label:
                action = QtGui.QAction(self._tab_widget.rename_tab_label, self)
                action.triggered.connect(
                    lambda checked=False, i=index: self._start_editing(i))

                menu.addAction(action)

                if (
                    self._tab_widget.add_tab_label or
                    self._tab_widget.delete_tab_label
                ):
                    menu.addSeparator()

            if self._tab_widget.add_tab_label:
                action = QtGui.QAction(self._tab_widget.add_tab_label, self)
                action.triggered.connect(
                    lambda checked=False, i=index: self._request_add(i))

                menu.addAction(action)

            if self._tab_widget.delete_tab_label:
                action = QtGui.QAction(self._tab_widget.delete_tab_label, self)
                action.triggered.connect(
                    lambda checked=False, i=index: self._request_delete(i))

                menu.addAction(action)

        menu.exec(event.globalPos())

    @_check_types.do
    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Start renaming the double-clicked tab.

        :param event: The mouse event.
        :type event: :class:`~PySide6.QtGui.QMouseEvent`
        """

        index = self.tabAt(event.pos())
        if index >= 0:
            self._start_editing(index)

    @_check_types.do
    def _start_editing(self, index: int) -> None:
        """
        Show the line edit over a tab, holding its name selected.

        :param index: Index of the tab.
        :type index: int
        """

        self._editing_index = index
        rect = self.tabRect(index)
        self._editor.setGeometry(rect)
        self._editor.setText(self.tabText(index))
        self._editor.selectAll()
        self._editor.show()
        self._editor.setFocus()

    @_check_types.do
    def _finish_editing(self) -> None:
        """
        Apply the typed name, emit ``tabRenamed`` and hide the line edit.
        """

        if self._editing_index >= 0:
            old_name = self.tabText(self._editing_index)
            new_name = self._editor.text()
            tab_widget = cast(QtWidgets.QTabWidget, self.parent())
            widget = tab_widget.widget(self._editing_index)
            self.setTabText(self._editing_index, new_name)
            self.tabRenamed.emit(self._editing_index, old_name, new_name, widget)
            self._editing_index = -1
        self._editor.hide()

    @_check_types.do
    def _request_delete(self, index: int) -> None:
        """
        Emit ``tabDeleteRequested`` for a tab.

        :param index: Index of the tab.
        :type index: int
        """

        tab_widget = cast(QtWidgets.QTabWidget, self.parent())
        name = self.tabText(index)
        widget = tab_widget.widget(index)
        self.tabDeleteRequested.emit(index, name, widget)

    @_check_types.do
    def _request_add(self, _: int) -> None:
        """
        Emit ``tabAddRequested`` with the current tab count.

        :param _: Tab the menu was opened on; not used.
        :type _: int
        """

        tab_widget = cast(QtWidgets.QTabWidget, self.parent())
        new_index = tab_widget.count()
        self.tabAddRequested.emit(new_index)


class EditableTabCtrl(QtWidgets.QTabWidget):
    """
    A tab widget that uses :class:`EditableTabBar`.

    The bar's signals are passed on as signals of this widget.

    Public attributes:

    * tabRenamed: Signal (index, old name, new name, page widget).
    * tabDeleteRequested: Signal (index, name, page widget).
    * tabAddRequested: Signal carrying the index a new tab would get.
    * rename_tab_label: Context menu text for renaming; override it in a subclass.
    * add_tab_label: Context menu text for adding; override it in a subclass.
    * delete_tab_label: Context menu text for deleting; override it in a subclass.
    * tab_bar_tooltip: Tooltip of the tab bar, ``None`` for none; override it in a
                       subclass.
    """

    # index, old_name, new_name, widget
    tabRenamed: QtCore.SignalInstance = (
        QtCore.Signal(int, str, str, QtWidgets.QWidget))

    # index, name, widget
    tabDeleteRequested: QtCore.SignalInstance = (
        QtCore.Signal(int, str, QtWidgets.QWidget))

    # new tab index
    tabAddRequested: QtCore.SignalInstance = QtCore.Signal(int)

    # override these class attributes to alter the labels
    # used in the context menu for the tabs
    rename_tab_label = 'Rename Tab'
    add_tab_label = 'Add Tab'
    delete_tab_label = 'Delete Tab'

    # override this attribute to set a custom tooltip for the tab bar
    tab_bar_tooltip = None

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None):
        """
        Install the editable tab bar and forward its signals.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None
        """

        super().__init__(parent)
        tab_bar = EditableTabBar(self)
        tab_bar.tabRenamed.connect(self.tabRenamed)
        tab_bar.tabDeleteRequested.connect(self.tabDeleteRequested)
        tab_bar.tabAddRequested.connect(self.tabAddRequested)
        self.setTabBar(tab_bar)
