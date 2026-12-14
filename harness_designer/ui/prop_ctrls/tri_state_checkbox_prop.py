# © 2025-2026 Kevin G. Schlosser

"""
Property control for a yes, no or unset value.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore

from ..widgets import tri_state_checkbox_ctrl as _tri_state_checkbox_ctrl
from . import events as _events
from ... import check_types as _check_types


class TriStateCheckboxProperty(QtWidgets.QWidget):
    """
    Captioned three state check box.

    The value is ``True`` (checked), ``False`` (crossed) or ``None`` (empty).
    ``propertyChanged`` is emitted with a
    :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
    when the user changes it.
    """

    propertyChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str):
        """
        Build the labelled check box.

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

        self._ctrl = _tri_state_checkbox_ctrl.TriStateCheckboxCtrl(self, label + ':')
        sizer.addWidget(self._ctrl)
        sizer.addStretch(1)
        self.setLayout(sizer)

        self._ctrl.checkStateChanged.connect(self._on_change)

    @_check_types.do
    def _on_change(self, value: bool | None) -> None:
        """
        Report a new check box state.

        :param value: New state.
        :type value: bool | None
        """

        if value == self._value:
            return

        self._value = value

        evt = _events.PropertyEvent()
        evt.SetValue(self._value)
        evt.SetPropertyType(object)
        evt.SetProperty(self)
        self.propertyChanged.emit(evt)

    @_check_types.do
    def SetValue(self, value: bool | None) -> None:
        """
        Set the state without emitting ``propertyChanged``.

        :param value: New state.
        :type value: bool | None
        """

        self._value = value
        self._ctrl.SetValue(value)

    @_check_types.do
    def GetValue(self) -> bool | None:
        """
        Return the state of the check box.

        :returns: The state.
        :rtype: bool | None
        """

        return self._ctrl.GetValue()

    @_check_types.do
    def SetLabel(self, value: str) -> None:
        """
        Change the caption shown beside the control.

        The text is shown exactly as given; no colon is added.

        :param value: New caption.
        :type value: str
        """

        self._label = value
        self._ctrl.SetLabel(value)

    @_check_types.do
    def GetLabel(self) -> str:
        """
        Return the caption of the control.

        :returns: The caption.
        :rtype: str
        """

        return self._label
