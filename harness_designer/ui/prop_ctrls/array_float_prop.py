# © 2025-2026 Kevin G. Schlosser

"""
Property control for a list of decimal numbers.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore

from ._array_dialog_base import _ArrayDialog
from . import events as _events
from ... import check_types as _check_types


@_check_types.do
def _float_char_ok(key: int) -> bool:
    """
    Tell whether a character may be typed into a decimal entry.

    Digits, minus, the decimal point and non-printable codes are allowed.

    :param key: Character code.
    :type key: int

    :returns: ``True`` if the character is allowed.
    :rtype: bool
    """

    # digits 0-9, minus, decimal point, or non-printable
    return key < 32 or (48 <= key <= 57) or key in (45, 46)


class ArrayFloatDialog(_ArrayDialog):
    """
    List editing dialog for decimal numbers.
    """

    _char_filter = staticmethod(_float_char_ok)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, values: list[float],
                 title: str = 'Modify Array'):
        """
        Build the dialog.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param values: Initial entries.
        :type values: list[float]

        :param title: Window title.
        :type title: str
        """

        _ArrayDialog.__init__(self, parent, values, title)

    @_check_types.do
    def GetValue(self) -> list:
        """
        Return the entries converted to ``float``.

        Empty entries and text that does not convert are left out.

        :returns: The values in list order.
        :rtype: list[float]
        """

        result = []
        for v in self._raw_values():
            try:
                result.append(float(v))
            except ValueError:
                pass
        return result


class ArrayFloatProperty(QtWidgets.QWidget):
    """
    Read only summary of a list of decimal numbers with an edit button.

    The ``...`` button opens :class:`ArrayFloatDialog`; ``propertyChanged`` is
    emitted with a
    :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
    when the accepted list differs from the current one.
    """

    propertyChanged: QtCore.SignalInstance = QtCore.Signal(list)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str):
        """
        Build the caption, summary field and edit button.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Caption shown beside the control.
        :type label: str
        """

        self._dialog_title = 'Enter Decimal Values'
        super().__init__(parent)
        self._value = []
        self._label = label

        self._st = QtWidgets.QLabel(label + ':', self)
        self._ctrl = QtWidgets.QLineEdit(self)
        self._ctrl.setReadOnly(True)
        self._button = QtWidgets.QPushButton('...', self)
        self._button.setFixedWidth(20)

        sizer = QtWidgets.QHBoxLayout(self)
        sizer.setContentsMargins(5, 2, 5, 2)

        sizer.addWidget(self._st)
        sizer.addWidget(self._ctrl, stretch=1)
        sizer.addWidget(self._button)

        self.setLayout(sizer)

        self._button.clicked.connect(self._on_dialog_button)

    @_check_types.do
    def GetValue(self) -> list:
        """
        Return the current list.

        :returns: The values.
        :rtype: list[float]
        """

        return self._value

    @_check_types.do
    def SetValue(self, value: list) -> None:
        """
        Show a new list without emitting ``propertyChanged``.

        :param value: New values; the list itself is kept, not a copy.
        :type value: list
        """

        self._value = value
        self._ctrl.setText(', '.join(str(v) for v in value))

    @_check_types.do
    def SetDialogTitle(self, value: str) -> None:
        """
        Set the title of the edit dialog.

        :param value: Window title.
        :type value: str
        """

        self._dialog_title = value

    @_check_types.do
    def _on_dialog_button(self) -> None:
        """
        Edit the list in the dialog and report a change.
        """

        dlg = ArrayFloatDialog(self, self._value, self._dialog_title)
        dlg.adjustSize()
        dlg.move(self.mapToGlobal(self.rect().center()) - dlg.rect().center())
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            value = dlg.GetValue()
            if value == self._value:
                return

            self._value = value
            self._ctrl.setText(', '.join(str(v) for v in value))

            evt = _events.PropertyEvent()
            evt.SetValue(self._value)
            evt.SetPropertyType(list)
            evt.SetProperty(self)
            self.propertyChanged.emit(evt)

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
