# © 2025-2026 Kevin G. Schlosser

"""
A labelled, non-editable drop-down control.
"""

from PySide6 import QtCore, QtWidgets
from PySide6 import QtCore
from ... import check_types as _check_types


class ChoiceCtrl(QtWidgets.QWidget):
    """
    Label and non-editable drop-down composite widget.

    The user can only select from the presented options; there is no text entry
    field.

    Public attributes:

    * valueChanged: Signal carrying the text of the newly selected item, emitted
                    whenever the selection changes.
    * st: The label.
    * ctrl: The :class:`~PySide6.QtWidgets.QComboBox`.
    """

    valueChanged: QtCore.SignalInstance = QtCore.Signal(str)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None, label: str = '', choices: list[str] | None = None):
        """
        Create the label and the drop-down side by side.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param label: Text shown in the label to the left of the drop-down.
        :type label: str

        :param choices: Initial choices; ``None`` for none.
        :type choices: list[str] | None
        """

        super().__init__(parent)

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.st = QtWidgets.QLabel(label, self)
        self.ctrl = QtWidgets.QComboBox(self)
        self.ctrl.setEditable(False)

        if choices:
            self.ctrl.addItems(choices)

        layout.addWidget(self.st, 0)
        layout.addWidget(self.ctrl, 1)

        self.ctrl.currentIndexChanged.connect(self._on_index_changed)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @_check_types.do
    def _on_index_changed(self, _index: int) -> None:
        """
        Emit ``valueChanged`` with the text of the newly selected item.

        :param _index: New index from ``currentIndexChanged``; unused, the text is
                       read from the combo box instead.
        :type _index: int
        """

        self.valueChanged.emit(self.ctrl.currentText())

    # ------------------------------------------------------------------
    # wx-compatible API
    # ------------------------------------------------------------------

    @_check_types.do
    def Enable(self, flag: bool = True) -> None:
        """
        Enable or disable both the label and the drop-down.

        :param flag: ``True`` to enable, ``False`` to disable.
        :type flag: bool
        """

        self.ctrl.setEnabled(flag)
        self.st.setEnabled(flag)

    @_check_types.do
    def SetToolTip(self, text: str) -> None:
        """
        Set the tooltip on both the label and the drop-down.

        ``SetToolTipString`` is an alias.

        :param text: Tooltip text.
        :type text: str
        """

        self.ctrl.setToolTip(text)
        self.st.setToolTip(text)

    SetToolTipString = SetToolTip

    @_check_types.do
    def SetSelection(self, n: int) -> None:
        """
        Select the item at a zero-based index.

        :param n: Index of the item to select.
        :type n: int
        """

        self.ctrl.setCurrentIndex(n)

    @_check_types.do
    def GetSelection(self) -> int:
        """
        The index of the selected item.

        :returns: Zero-based index, or ``-1`` if nothing is selected.
        :rtype: int
        """

        return self.ctrl.currentIndex()

    @_check_types.do
    def SetStringSelection(self, value: str) -> None:
        """
        Select the first item whose text matches *value*, ignoring case.

        Has no effect if *value* is not present in the list.

        :param value: Item text to select.
        :type value: str
        """

        idx = self.ctrl.findText(value, QtCore.Qt.MatchFlag.MatchFixedString)
        if idx >= 0:
            self.ctrl.setCurrentIndex(idx)

    @_check_types.do
    def GetStringSelection(self) -> str:
        """
        The text of the selected item.

        :returns: The text, or an empty string when nothing is selected.
        :rtype: str
        """

        return self.ctrl.currentText()

    @_check_types.do
    def GetCount(self) -> int:
        """
        The number of items in the drop-down.

        :returns: Item count.
        :rtype: int
        """

        return self.ctrl.count()

    @_check_types.do
    def Clear(self) -> None:
        """
        Remove all items from the drop-down.
        """

        self.ctrl.clear()

    @_check_types.do
    def Delete(self, n: int) -> None:
        """
        Remove the item at a zero-based index.

        :param n: Index of the item to remove.
        :type n: int
        """

        self.ctrl.removeItem(n)

    @_check_types.do
    def Insert(self, item: str, pos: int) -> None:
        """
        Insert an item before the one currently at *pos*.

        :param item: Text of the new item.
        :type item: str

        :param pos: Zero-based insertion index.
        :type pos: int
        """

        self.ctrl.insertItem(pos, item)

    @_check_types.do
    def Append(self, item: str) -> int:
        """
        Add one item to the end of the drop-down.

        :param item: Text of the item.
        :type item: str

        :returns: Zero-based index of the new item.
        :rtype: int
        """

        self.ctrl.addItem(item)
        return self.ctrl.count() - 1

    @_check_types.do
    def AppendItems(self, items: list[str]) -> None:
        """
        Add several items to the end of the drop-down.

        :param items: Items to add.
        :type items: list[str]
        """

        self.ctrl.addItems(list(items))

    @_check_types.do
    def Set(self, items: list[str]) -> None:
        """
        Replace all items.

        :param items: The new items.
        :type items: list[str]
        """

        self.ctrl.clear()
        if items:
            self.ctrl.addItems(list(items))

    @_check_types.do
    def GetItems(self) -> list[str]:
        """
        The text of every item.

        :returns: The item texts in display order.
        :rtype: list[str]
        """

        return [self.ctrl.itemText(i) for i in range(self.ctrl.count())]

    @_check_types.do
    def SetItems(self, items: list[str]) -> None:
        """
        Replace all items (same as :meth:`Set`).

        :param items: The new items.
        :type items: list[str]
        """

        self.Set(items)
