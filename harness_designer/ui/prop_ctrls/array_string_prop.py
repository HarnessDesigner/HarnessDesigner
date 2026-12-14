# © 2025-2026 Kevin G. Schlosser

"""
Property control for a list of strings.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore

from ._array_dialog_base import _ArrayDialog
from . import events as _events
from ... import check_types as _check_types


class ArrayStringDialog(_ArrayDialog):
    """
    List editing dialog for strings.

    Any character may be typed.
    """

    _char_filter = None  # all characters allowed

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, values: list[str],
                 title: str = 'Modify Array'):
        """
        Build the dialog.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param values: Initial entries.
        :type values: list[str]

        :param title: Window title.
        :type title: str
        """

        _ArrayDialog.__init__(self, parent, values, title)

    @_check_types.do
    def GetValue(self) -> list:
        """
        Return the non-empty entries.

        :returns: The strings in list order.
        :rtype: list[str]
        """

        return self._raw_values()


class ArrayStringProperty(QtWidgets.QWidget):
    """
    Read only summary of a list of strings with an edit button.

    The ``...`` button opens :class:`ArrayStringDialog`; ``propertyChanged``
    is emitted with a
    :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
    when the accepted list differs from the current
    one.
    """

    propertyChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str):
        """
        Build the caption, summary field and edit button.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Caption shown beside the control.
        :type label: str
        """

        self._dialog_title = 'Enter Values'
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
        :rtype: list[str]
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
        self._ctrl.setText(', '.join(value))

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

        dlg = ArrayStringDialog(self, self._value, self._dialog_title)
        dlg.adjustSize()
        dlg.move(self.mapToGlobal(self.rect().center()) - dlg.rect().center())
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            value = dlg.GetValue()
            if value == self._value:
                return

            self._value = value
            self._ctrl.setText(', '.join(value))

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
