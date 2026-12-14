# © 2025-2026 Kevin G. Schlosser

"""
A single-line text control with inline autocomplete.

:class:`AutoComplete` is the control; :class:`_AutoCompleter` holds its list of
choices.
"""

from PySide6 import QtCore, QtWidgets
from PySide6 import QtCore
from ... import check_types as _check_types


class _AutoCompleter:
    """
    The list of choices behind an autocomplete widget.

    It holds no Qt objects.

    Public attributes:

    * choices: The strings offered for completion.
    """

    @_check_types.do
    def __init__(self, choices: list[str]):
        """
        Start with a copy of the given choices.

        :param choices: The strings offered for completion.
        :type choices: list[str]
        """

        self.choices = list(choices)

    @_check_types.do
    def SetChoices(self, choices: list[str]) -> None:
        """
        Replace every choice with a copy of *choices*.

        :param choices: The new choices.
        :type choices: list[str]
        """

        self.choices = list(choices)

    @_check_types.do
    def GetChoices(self) -> list[str]:
        """
        The current choices.

        :returns: A copy of the choice list.
        :rtype: list[str]
        """

        return self.choices[:]

    @_check_types.do
    def AppendChoices(self, choices: list[str]) -> None:
        """
        Add several choices to the end of the list.

        :param choices: The choices to add.
        :type choices: list[str]
        """

        self.choices.extend(choices)

    @_check_types.do
    def InsertChoice(self, item: str, pos: int) -> None:
        """
        Insert one choice at a position.

        :param item: The choice.
        :type item: str

        :param pos: Index to insert it at.
        :type pos: int
        """

        self.choices.insert(pos, item)

    @_check_types.do
    def RemoveChoice(self, pos: int) -> None:
        """
        Remove the choice at a position.

        :param pos: Index of the choice.
        :type pos: int

        :raises IndexError: There is no choice at *pos*.
        """

        self.choices.pop(pos)


@_check_types.do
def _attach_completer(widget: QtWidgets.QLineEdit, ac: _AutoCompleter) -> QtWidgets.QCompleter:
    """
    Give a line edit a case-insensitive inline completer.

    :param widget: The line edit.
    :type widget: :class:`~PySide6.QtWidgets.QLineEdit`

    :param ac: Source of the choices.
    :type ac: :class:`_AutoCompleter`

    :returns: The completer that was attached.
    :rtype: :class:`~PySide6.QtWidgets.QCompleter`
    """

    completer = QtWidgets.QCompleter(ac.choices, widget)
    completer.setCaseSensitivity(QtCore.Qt.CaseSensitivity.CaseInsensitive)

    completer.setCompletionMode(
        QtWidgets.QCompleter.CompletionMode.InlineCompletion)

    widget.setCompleter(completer)
    return completer


@_check_types.do
def _refresh_completer(widget: QtWidgets.QLineEdit, ac: _AutoCompleter) -> None:
    """
    Rebuild a line edit's completion list from the current choices.

    A completer is attached first if the widget has none.

    :param widget: The line edit.
    :type widget: :class:`~PySide6.QtWidgets.QLineEdit`

    :param ac: Source of the choices.
    :type ac: :class:`_AutoCompleter`
    """

    completer = widget.completer()
    if completer is None:
        _attach_completer(widget, ac)
    else:
        completer.setModel(QtCore.QStringListModel(ac.choices, completer))


class AutoComplete(QtWidgets.QLineEdit):
    """
    A :class:`~PySide6.QtWidgets.QLineEdit` with inline autocomplete.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None, value: str = '', autocomplete_choices: list[str] | None = None):
        """
        Create the control with its initial text and choices.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param value: Initial text.
        :type value: str

        :param autocomplete_choices: Strings offered for completion; ``None`` for
                                     none.
        :type autocomplete_choices: list[str] | None
        """

        super().__init__(parent)
        self.setText(value)
        self._ac = _AutoCompleter(autocomplete_choices or [])
        _attach_completer(self, self._ac)

    @_check_types.do
    def SetAutoCompleteChoices(self, choices: list[str]) -> None:
        """
        Replace the strings offered for completion.

        :param choices: The new choices.
        :type choices: list[str]
        """

        self._ac.SetChoices(choices)
        _refresh_completer(self, self._ac)

    @_check_types.do
    def GetAutoCompleteChoices(self) -> list[str]:
        """
        The strings offered for completion.

        :returns: A copy of the choice list.
        :rtype: list[str]
        """

        return self._ac.GetChoices()
