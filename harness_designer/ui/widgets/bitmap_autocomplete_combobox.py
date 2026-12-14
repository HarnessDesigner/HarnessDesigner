# © 2025-2026 Kevin G. Schlosser

"""
An editable combo box whose items carry icons, with inline autocomplete.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui
from ... import check_types as _check_types


class BitmapAutoCompleteComboBox(QtWidgets.QComboBox):
    """
    Editable, icon-bearing combo box with inline autocomplete.

    Each item is a ``(label, pixmap, client data)`` tuple; the client data is shown
    as the control's tooltip when the item is selected. The control keeps its own
    copy of the items, so change them only through the methods of this class.

    Text typed into the control is never added to the list. To follow the value,
    connect to Qt's ``currentTextChanged``; it also fires on every keystroke.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None, choices: list[tuple[str, QtGui.QPixmap | None, str | None]] | None = None):
        """
        Create the combo box, its completer and the initial items.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param choices: Initial items as ``(label, pixmap, client data)`` tuples;
                        ``None`` for none.
        :type choices: list[tuple[str, QPixmap | None, str | None]] | None
        """

        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)

        self._choices: list[tuple[str, QtGui.QPixmap | None, str | None]] = []
        self._ac_labels: list[str] = []

        self._completer = QtWidgets.QCompleter([], self)
        self._completer.setCaseSensitivity(
            QtCore.Qt.CaseSensitivity.CaseInsensitive)

        self._completer.setCompletionMode(
            QtWidgets.QCompleter.CompletionMode.InlineCompletion)

        self.lineEdit().setCompleter(self._completer)

        self.currentIndexChanged.connect(self._on_index_changed)
        self.lineEdit().returnPressed.connect(self._on_enter)

        for item in (choices or []):
            self.Append(*item)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    @_check_types.do
    def _rebuild_completer(self) -> None:
        """
        Give the completer a new model made from the current labels.
        """

        self._completer.setModel(
            QtCore.QStringListModel(self._ac_labels, self._completer))

    @_check_types.do
    def _on_index_changed(self, index: int) -> None:
        """
        Show the selected item's client data as the tooltip.

        Nothing changes when the item has no client data.

        :param index: Index of the newly selected item, ``-1`` for none.
        :type index: int
        """

        if 0 <= index < len(self._choices):
            tooltip = self._choices[index][2]
            if tooltip:
                self.setToolTip(tooltip)

    @_check_types.do
    def _on_enter(self) -> None:
        """
        Refresh the tooltip from the current item when Enter is pressed.
        """

        index = self.currentIndex()
        if 0 <= index < len(self._choices):
            tooltip = self._choices[index][2]
            if tooltip:
                self.setToolTip(tooltip)

    # ------------------------------------------------------------------
    # wx-compatible item management
    # ------------------------------------------------------------------
    @_check_types.do
    def Clear(self) -> None:
        """
        Remove every item.
        """

        super().clear()
        self._choices.clear()
        self._ac_labels.clear()
        self._rebuild_completer()

    @_check_types.do
    def Delete(self, n: int) -> None:
        """
        Remove the item at a position.

        :param n: Index of the item.
        :type n: int

        :raises IndexError: There is no item at *n*.
        """

        self.removeItem(n)
        self._choices.pop(n)
        self._ac_labels.pop(n)
        self._rebuild_completer()

    @_check_types.do
    def Insert(self, item: str, bitmap: QtGui.QPixmap | None = None, pos: int = 0, clientData: str | None = None) -> None:
        """
        Insert an item at a position.

        :param item: Label of the item.
        :type item: str

        :param bitmap: Icon of the item; anything that is not a pixmap gives no icon.
        :type bitmap: :class:`~PySide6.QtGui.QPixmap` | None

        :param pos: Index to insert it at.
        :type pos: int

        :param clientData: Text shown as the tooltip while the item is selected.
        :type clientData: str | None
        """

        pixmap = bitmap if isinstance(bitmap, QtGui.QPixmap) else None
        icon = QtGui.QIcon(pixmap) if pixmap else QtGui.QIcon()
        self.insertItem(pos, icon, item)
        self._choices.insert(pos, (item, pixmap, clientData))
        self._ac_labels.insert(pos, item)
        self._rebuild_completer()

    @_check_types.do
    def Set(self, items: list[tuple[str, QtGui.QPixmap | None, str | None]]) -> None:
        """
        Replace every item.

        :param items: The new items as ``(label, pixmap, client data)`` tuples.
        :type items: list[tuple[str, QPixmap | None, str | None]]
        """

        self.Clear()
        for entry in items:
            self.Append(*entry)

    @_check_types.do
    def SetItems(self, items: list[tuple[str, QtGui.QPixmap | None, str | None]]) -> None:
        """
        Replace every item (same as :meth:`Set`).

        :param items: The new items as ``(label, pixmap, client data)`` tuples.
        :type items: list[tuple[str, QPixmap | None, str | None]]
        """

        self.Set(items)

    @_check_types.do
    def Append(self, item: str, bitmap: QtGui.QPixmap | None = None, clientData: str | None = None) -> int:
        """
        Add an item to the end of the list.

        :param item: Label of the item.
        :type item: str

        :param bitmap: Icon of the item; anything that is not a pixmap gives no icon.
        :type bitmap: :class:`~PySide6.QtGui.QPixmap` | None

        :param clientData: Text shown as the tooltip while the item is selected.
        :type clientData: str | None

        :returns: Index of the new item.
        :rtype: int
        """

        pixmap = bitmap if isinstance(bitmap, QtGui.QPixmap) else None
        icon = QtGui.QIcon(pixmap) if pixmap else QtGui.QIcon()
        super().addItem(icon, item)
        self._choices.append((item, pixmap, clientData))
        self._ac_labels.append(item)
        self._rebuild_completer()
        return self.count() - 1

    # ------------------------------------------------------------------
    # Value access
    # ------------------------------------------------------------------
    @_check_types.do
    def GetValue(self) -> str:
        """
        The text currently in the control.

        :returns: The text, whether picked from the list or typed.
        :rtype: str
        """

        return self.currentText()

    @_check_types.do
    def SetValue(self, value: str) -> None:
        """
        Set the text of the control.

        When an item matches *value* (ignoring case) it is selected; otherwise the
        text is just put into the edit field.

        :param value: The text.
        :type value: str
        """

        idx = self.findText(value, QtCore.Qt.MatchFlag.MatchFixedString)
        if idx >= 0:
            self.setCurrentIndex(idx)
        else:
            self.lineEdit().setText(value)

    @_check_types.do
    def GetItems(self) -> list[str]:
        """
        The labels of the items.

        :returns: A copy of the label list, in order.
        :rtype: list[str]
        """

        return self._ac_labels[:]

    @_check_types.do
    def GetClientData(self, n: int) -> str | None:
        """
        The client data (tooltip text) stored with an item.

        :param n: Index of the item.
        :type n: int

        :returns: The client data, or ``None`` when the item has none or *n* is out of
                  range.
        :rtype: str | None
        """

        if 0 <= n < len(self._choices):
            return self._choices[n][2]
        return None

    @_check_types.do
    def GetSelection(self) -> int:
        """
        The index of the selected item.

        :returns: The index, ``-1`` when nothing is selected.
        :rtype: int
        """

        return self.currentIndex()
