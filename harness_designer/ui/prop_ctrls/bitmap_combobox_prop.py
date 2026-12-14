# © 2025-2026 Kevin G. Schlosser

"""
Property control for a combo box whose entries carry pictures.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore

from ..widgets import bitmap_autocomplete_combobox as _bitmap_autocomplete_combobox
from . import events as _events
from ... import check_types as _check_types


class BitmapComboBoxProperty(QtWidgets.QWidget):
    """
    Captioned auto completing combo box with a picture per entry.

    ``propertyChanged`` is emitted with a
    :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
    whenever the combo box text
    changes, including each typed character, and on Enter.
    """

    propertyChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str):
        """
        Build the caption and combo box.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Caption shown beside the control.
        :type label: str
        """

        self._choices = []
        self._value = ''
        self._units = None
        self._units_st = None
        self._tooltip = None

        super().__init__(parent)
        self._label = label

        self._st = QtWidgets.QLabel(label + ':', self)
        self._ctrl = _bitmap_autocomplete_combobox.BitmapAutoCompleteComboBox(self)

        sizer = QtWidgets.QHBoxLayout(self)
        sizer.setContentsMargins(5, 2, 5, 2)
        sizer.addWidget(self._st)
        sizer.addWidget(self._ctrl, stretch=1)

        if self._units_st:
            sizer.addWidget(self._units_st)

        self.setLayout(sizer)

        self._ctrl.currentTextChanged.connect(self._on_change)

        self._ctrl.lineEdit().returnPressed.connect(
            lambda: self._on_change(self._ctrl.currentText()))

        if self._tooltip is not None:
            self._ctrl.setToolTip(self._tooltip)
            self._st.setToolTip(self._tooltip)

    @_check_types.do
    def _on_change(self, value: str | None = None) -> None:
        """
        Store a changed text and emit ``propertyChanged``.

        :param value: New text; the combo box's current text when ``None``.
        :type value: str | None
        """

        if value is None:
            value = self._ctrl.currentText()

        if value == self._value:
            return

        self._value = value

        evt = _events.PropertyEvent()
        evt.SetValue(self._value)
        evt.SetPropertyType(str)
        evt.SetProperty(self)
        self.propertyChanged.emit(evt)

    @_check_types.do
    def SetValue(self, value: str) -> None:
        """
        Show a value without emitting ``propertyChanged``.

        :param value: Entry to select, or free text for the edit field.
        :type value: str
        """

        self._value = value
        self._ctrl.blockSignals(True)

        items = [self._ctrl.itemText(i) for i in range(self._ctrl.count())]
        if value in items:
            self._ctrl.setCurrentText(value)
        else:
            self._ctrl.lineEdit().setText(value)

        self._ctrl.blockSignals(False)

    @_check_types.do
    def GetValue(self) -> str:
        """
        Return the text now in the combo box.

        :returns: The text.
        :rtype: str
        """

        return self._ctrl.currentText()

    @_check_types.do
    def Clear(self) -> None:  # NOQA
        """
        Remove all entries through ``QComboBox.clear``.
        """

        self._ctrl.clear()

    @_check_types.do
    def GetItems(self) -> list:
        """
        Return the text of every combo box entry.

        :returns: The entry texts.
        :rtype: list[str]
        """

        return [self._ctrl.itemText(i) for i in range(self._ctrl.count())]

    @_check_types.do
    def SetItems(self, items: list[str]) -> None:
        """
        Replace the combo box entries without emitting signals.

        :param items: Entry texts.
        :type items: list[str]
        """

        self._ctrl.blockSignals(True)

        self._ctrl.clear()
        self._ctrl.addItems(items)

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
