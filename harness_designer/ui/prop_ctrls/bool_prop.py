# © 2025-2026 Kevin G. Schlosser

"""
Property control for a boolean.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore

from . import events as _events
from ... import check_types as _check_types


class BoolProperty(QtWidgets.QWidget):
    """
    Captioned check box.

    ``propertyChanged`` is emitted with a
    :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
    when the user changes the
    state.
    """

    propertyChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str):
        """
        Build the caption and check box, unchecked.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Caption shown beside the control.
        :type label: str
        """

        super().__init__(parent)
        self._value = False
        self._label = label

        sizer = QtWidgets.QHBoxLayout()
        sizer.setContentsMargins(5, 2, 5, 2)

        self._st = QtWidgets.QLabel(label + ':', self)
        self._ctrl = QtWidgets.QCheckBox('', self)

        sizer.addWidget(self._st)
        sizer.addWidget(self._ctrl)
        sizer.addStretch(1)
        self.setLayout(sizer)

        self._ctrl.checkStateChanged.connect(self._on_change)

    @_check_types.do
    def _on_change(self, _: QtCore.Qt.CheckState) -> None:
        """
        Report a new check box state.

        :param _: New check state; the check box is read directly instead.
        :type _: :class:`~PySide6.QtCore.Qt.CheckState`
        """

        value = self._ctrl.isChecked()
        if value == self._value:
            return

        self._value = value

        evt = _events.PropertyEvent()
        evt.SetValue(self._value)
        evt.SetPropertyType(bool)
        evt.SetProperty(self)
        self.propertyChanged.emit(evt)

    @_check_types.do
    def SetValue(self, value: bool) -> None:
        """
        Set the check box without emitting ``propertyChanged``.

        :param value: New state.
        :type value: bool
        """

        self._value = value
        self._ctrl.blockSignals(True)

        self._ctrl.setChecked(value)

        self._ctrl.blockSignals(False)

    @_check_types.do
    def GetValue(self) -> bool:
        """
        Return whether the box is checked.

        :returns: The state.
        :rtype: bool
        """

        return self._ctrl.isChecked()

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
