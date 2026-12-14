# © 2025-2026 Kevin G. Schlosser

"""
An editable combo box with inline autocomplete.
"""

from PySide6 import QtCore, QtWidgets
from PySide6 import QtCore
from ... import check_types as _check_types


class AutoCompleteComboBox(QtWidgets.QComboBox):
    """
    A :class:`~PySide6.QtWidgets.QComboBox` with inline autocomplete.

    The control keeps its own copy of the choice list and rebuilds the completer
    from it. Use the methods of this class to change the choices: Qt's own
    ``clear()`` and ``addItems()`` do not feed the completer.

    Text typed into the control is never added to the list.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None, choices: list[str] | None = None):
        """
        Create the editable combo box, its items and its completer.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param choices: Initial items; ``None`` for none.
        :type choices: list[str] | None
        """

        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)

        self._choices = list(choices or [])
        if self._choices:
            self.addItems(self._choices)

        self._completer = QtWidgets.QCompleter(self._choices, self)
        self._completer.setCaseSensitivity(
            QtCore.Qt.CaseSensitivity.CaseInsensitive)

        self._completer.setCompletionMode(
            QtWidgets.QCompleter.CompletionMode.InlineCompletion)

        self.lineEdit().setCompleter(self._completer)

    # ------------------------------------------------------------------
    # Internal helper
    # ------------------------------------------------------------------
    @_check_types.do
    def _rebuild_completer(self) -> None:
        """
        Give the completer a new model made from the current choices.
        """

        self._completer.setModel(
            QtCore.QStringListModel(self._choices, self._completer))

    # ------------------------------------------------------------------
    # Mirrored list mutation API
    # ------------------------------------------------------------------
    @_check_types.do
    def Clear(self) -> None:
        """
        Remove every item.
        """

        super().clear()
        self._choices.clear()
        self._rebuild_completer()

    @_check_types.do
    def Delete(self, n: int) -> None:
        """
        Remove the item at a position.

        :param n: Index of the item.
        :type n: int

        :raises IndexError: There is no choice at *n*.
        """

        self.removeItem(n)
        self._choices.pop(n)
        self._rebuild_completer()

    @_check_types.do
    def Insert(self, item: str, pos: int, _=None) -> None:
        """
        Insert an item at a position.

        :param item: Text of the item.
        :type item: str

        :param pos: Index to insert it at.
        :type pos: int

        :param _: Ignored.
        """

        self.insertItem(pos, item)
        self._choices.insert(pos, item)
        self._rebuild_completer()

    @_check_types.do
    def Set(self, items: list[str]) -> None:
        """
        Replace every item.

        :param items: The new items.
        :type items: list[str]
        """

        self.Clear()
        self._choices = list(items)
        self.addItems(self._choices)
        self._rebuild_completer()

    @_check_types.do
    def SetItems(self, items: list[str]) -> None:
        """
        Replace every item (same as :meth:`Set`).

        :param items: The new items.
        :type items: list[str]
        """

        self.Set(items)

    @_check_types.do
    def AppendItems(self, items: list[str]) -> None:
        """
        Add several items to the end of the list.

        :param items: The items to add.
        :type items: list[str]
        """

        for item in items:
            self.Append(item)

    @_check_types.do
    def Append(self, item: str) -> None:
        """
        Add an item, or each item of a list, to the end of the list.

        :param item: Text of the item, or a list of texts.
        :type item: str
        """

        if isinstance(item, list):
            for i in item:
                self.Append(i)
            return
        super().addItem(item)
        self._choices.append(item)
        self._rebuild_completer()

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
        The items in the drop-down list.

        :returns: The text of every item, in order.
        :rtype: list[str]
        """

        return [self.itemText(i) for i in range(self.count())]
