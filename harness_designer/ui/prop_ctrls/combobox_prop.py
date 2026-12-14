# © 2025-2026 Kevin G. Schlosser

"""
Property control for an editable auto completing drop down.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore

from ..widgets import autocomplete_combobox as _autocomplete_combobox
from . import events as _events
from ... import check_types as _check_types


class ComboBoxProperty(QtWidgets.QWidget):
    """
    Captioned editable combo box with completion.

    The value is committed when the user picks an entry from the list or
    presses Enter, never while typing. An editable combo box emits
    ``currentTextChanged`` for every keystroke, and the handlers behind these
    controls create a database row for a value they have not seen, so typing
    ``new`` used to create the rows ``n``, ``ne`` and ``new``.

    ``propertyChanged`` carries a
    :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`.
    The text is sent exactly as typed,
    never stripped.
    """

    propertyChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str, units: str | None = None):
        """
        Build the caption, combo box and unit label.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Caption shown beside the control.
        :type label: str

        :param units: Unit text shown after the combo box, or ``None``.
        :type units: str | None
        """

        super().__init__(parent)

        self._choices = []
        self._value = ''
        self._label = label

        self._st = QtWidgets.QLabel(label + ':', self)
        self._ctrl = _autocomplete_combobox.AutoCompleteComboBox(self)

        self._units_st = None
        if units is not None:
            self._units_st = QtWidgets.QLabel(units, self)

        sizer = QtWidgets.QHBoxLayout(self)
        sizer.setContentsMargins(5, 2, 5, 2)
        sizer.addWidget(self._st)
        sizer.addWidget(self._ctrl)

        if self._units_st:
            sizer.addWidget(
                self._units_st, alignment=QtCore.Qt.AlignmentFlag.AlignBottom)

        self.setLayout(sizer)

        # The value is committed when the user picks an entry from the list or presses Enter, never while typing. An editable
        # combo box emits currentTextChanged for every keystroke, and the handlers behind these controls create a database
        # row for a value they have not seen, so typing 'new' used to create the rows 'n', 'ne' and 'new'.
        self._ctrl.textActivated.connect(self._on_change)
        self._ctrl.lineEdit().returnPressed.connect(self._on_change_from_enter)

    @_check_types.do
    def _on_change(self, value: str) -> None:
        """
        Commit a new value and emit ``propertyChanged``.

        Nothing happens when the text equals the current value.

        :param value: Committed text.
        :type value: str
        """

        if value == self._value:
            return

        self._value = value

        evt = _events.PropertyEvent()
        evt.SetValue(self._value)
        evt.SetPropertyType(str)
        evt.SetProperty(self)
        self.propertyChanged.emit(evt)

    @_check_types.do
    def _on_change_from_enter(self) -> None:
        """
        Commit the combo box text after Enter.
        """

        self._on_change(self._ctrl.currentText())

    @_check_types.do
    def SetValue(self, value: str) -> None:
        """
        Show a value without emitting ``propertyChanged``.

        :param value: Entry to select, or free text for the edit field.
        :type value: str
        """

        self._value = value
        self._ctrl.blockSignals(True)

        if value in self._choices:
            self._ctrl.setCurrentText(value)
        else:
            self._ctrl.lineEdit().setText(value)

        self._ctrl.blockSignals(False)

    @_check_types.do
    def GetValue(self) -> str:
        """
        Return the last committed or assigned value.

        :returns: The value.
        :rtype: str
        """

        return self._value

    @_check_types.do
    def Clear(self) -> None:
        """
        Remove all entries and completion choices.
        """

        self._choices = []
        self._ctrl.Clear()

    @_check_types.do
    def GetItems(self) -> list[str]:
        """
        Return the entries of the drop down.

        :returns: The list given to :meth:`SetItems`.
        :rtype: list[str]
        """

        return self._choices

    @_check_types.do
    def SetItems(self, items: list[str]) -> None:
        """
        Replace the entries of the drop down and the completer.

        ``AutoCompleteComboBox.SetItems`` is used because it also gives the list to
        the completer; ``clear()``/``addItems()`` would leave it empty.

        :param items: Entry texts.
        :type items: list[str]
        """

        self._choices = items
        self._ctrl.blockSignals(True)

        # AutoCompleteComboBox.SetItems also gives the list to the completer; clear()/addItems() would leave it empty.
        self._ctrl.SetItems(items)

        self._ctrl.blockSignals(False)

    @_check_types.do
    def SetLabel(self, value: str) -> None:
        """
        Change the caption shown beside the control.

        The text is shown exactly as given; no colon is added.

        :param value: New caption.
        :type value: str
        """

        self._label = value
        self._st.setText(value)

    @_check_types.do
    def GetLabel(self) -> str:
        """
        Return the caption of the control.

        :returns: The caption.
        :rtype: str
        """

        return self._label
