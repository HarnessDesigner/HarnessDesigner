# © 2025-2026 Kevin G. Schlosser

"""
A labelled autocomplete combo box control.
"""

from PySide6 import QtCore, QtWidgets
from PySide6 import QtCore

from .autocomplete_combobox import AutoCompleteComboBox
from ... import check_types as _check_types


class ComboBoxCtrl(QtWidgets.QWidget):
    """
    Label and autocomplete combo box composite widget.

    Connect to :attr:`currentTextChanged` to follow the value. It is the inner
    combo box's signal, so it fires on every keystroke as well as on a selection,
    and Enter emits it once more.

    Public attributes:

    * st: The label.
    * ctrl: The :class:`~.autocomplete_combobox.AutoCompleteComboBox`.
    * process_enter: The value given to the constructor; not read by this class.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None, label: str = '', choices: list[str] | None = None,
                 process_enter: bool = False):
        """
        Create the label and the combo box side by side.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param label: Text of the label.
        :type label: str

        :param choices: Initial items; ``None`` for none.
        :type choices: list[str] | None

        :param process_enter: Stored in ``process_enter``; it has no effect.
        :type process_enter: bool
        """

        super().__init__(parent)
        self.process_enter = process_enter

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.st = QtWidgets.QLabel(label, self)
        self.ctrl = AutoCompleteComboBox(self, choices=choices or [])

        layout.addWidget(self.st, 0)
        layout.addWidget(self.ctrl, 1)

        # Enter key in the line edit commits the value
        # by firing currentTextChanged
        self.ctrl.lineEdit().returnPressed.connect(self._on_enter)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    @_check_types.do
    def _on_enter(self) -> None:
        """
        Commit the typed text when Enter is pressed.

        A matching item is selected, so that the current index agrees with the text,
        and ``currentTextChanged`` is emitted with the text.
        """

        # Normalise: if the typed text matches an item, select it so
        # currentIndex is consistent.
        text = self.ctrl.currentText()
        idx = self.ctrl.findText(text, QtCore.Qt.MatchFlag.MatchFixedString)
        if idx >= 0:
            self.ctrl.blockSignals(True)
            self.ctrl.setCurrentIndex(idx)
            self.ctrl.blockSignals(False)
        # Emit the signal so downstream handlers fire on Enter just as they
        # did with EVT_COMBOBOX in the original.
        self.ctrl.currentTextChanged.emit(text)

    # ------------------------------------------------------------------
    # wx-compatible API
    # ------------------------------------------------------------------
    @_check_types.do
    def Enable(self, flag: bool = True) -> None:
        """
        Enable or disable both the label and the combo box.

        :param flag: ``True`` to enable, ``False`` to disable.
        :type flag: bool
        """

        self.ctrl.setEnabled(flag)
        self.st.setEnabled(flag)

    @_check_types.do
    def SetToolTip(self, text: str) -> None:
        """
        Set the tooltip on both the label and the combo box.

        ``SetToolTipString`` is an alias.

        :param text: Tooltip text.
        :type text: str
        """

        self.ctrl.setToolTip(text)
        self.st.setToolTip(text)

    SetToolTipString = SetToolTip

    @_check_types.do
    def SetValue(self, value: str) -> None:
        """
        Set the text of the combo box.

        :param value: The text.
        :type value: str
        """

        self.ctrl.SetValue(value)

    @_check_types.do
    def GetValue(self) -> str:
        """
        The text in the combo box.

        :returns: The text, whether picked from the list or typed.
        :rtype: str
        """

        return self.ctrl.GetValue()

    @_check_types.do
    def Clear(self) -> None:
        """
        Remove every item.
        """

        self.ctrl.Clear()

    @_check_types.do
    def Delete(self, n: int) -> None:
        """
        Remove the item at a position.

        :param n: Index of the item.
        :type n: int
        """

        self.ctrl.Delete(n)

    @_check_types.do
    def Insert(self, item: str, pos: int, clientData=None) -> None:
        """
        Insert an item at a position.

        :param item: Text of the item.
        :type item: str

        :param pos: Index to insert it at.
        :type pos: int

        :param clientData: Passed to the combo box, which ignores it.
        """

        self.ctrl.Insert(item, pos, clientData)

    @_check_types.do
    def Set(self, items: list[str]) -> None:
        """
        Replace every item.

        :param items: The new items.
        :type items: list[str]
        """

        self.ctrl.Set(items)

    @_check_types.do
    def GetItems(self) -> list[str]:
        """
        The items in the drop-down list.

        :returns: The text of every item, in order.
        :rtype: list[str]
        """

        return self.ctrl.GetItems()

    @_check_types.do
    def SetItems(self, items: list[str]) -> None:
        """
        Replace every item (same as :meth:`Set`).

        :param items: The new items.
        :type items: list[str]
        """

        self.ctrl.SetItems(items)

    @_check_types.do
    def AppendItems(self, items: list[str]) -> None:
        """
        Add several items to the end of the list.

        :param items: The items to add.
        :type items: list[str]
        """

        self.ctrl.AppendItems(items)

    @_check_types.do
    def Append(self, item: str) -> None:
        """
        Add an item to the end of the list.

        :param item: Text of the item.
        :type item: str
        """

        return self.ctrl.Append(item)

    # Convenience: expose the inner combobox signal so callers can do
    # combobox_ctrl.currentTextChanged.connect(handler)
    @property
    @_check_types.do
    def currentTextChanged(self) -> QtCore.SignalInstance:
        """
        The inner combo box's ``currentTextChanged`` signal.

        :returns: The signal.
        :rtype: :class:`~PySide6.QtCore.SignalInstance`
        """

        return self.ctrl.currentTextChanged
