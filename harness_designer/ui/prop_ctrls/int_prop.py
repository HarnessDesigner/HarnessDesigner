# © 2025-2026 Kevin G. Schlosser

"""
Property control for a whole number.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore

from . import events as _events
from ... import check_types as _check_types


class IntProperty(QtWidgets.QWidget):
    """
    Captioned spin box with a matching slider for a whole number.

    ``propertyChanged`` is emitted with a
    :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
    when the user moves either
    widget.
    """

    propertyChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str, min_value: int, max_value: int, units: str | None = None):
        """
        Build the spin box and slider, starting at the minimum.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Caption shown beside the control.
        :type label: str

        :param min_value: Smallest value.
        :type min_value: int

        :param max_value: Largest value.
        :type max_value: int

        :param units: Unit text shown after the spin box, or ``None``.
        :type units: str | None
        """

        super().__init__(parent)

        self._min_val = min_value
        self._max_val = max_value
        self._value = min_value
        self._label = label

        self._st = QtWidgets.QLabel(label + ':', self)
        self._ctrl = QtWidgets.QSpinBox(self)
        self._ctrl.setRange(min_value, max_value)
        self._ctrl.setValue(min_value)

        self._units_st = None
        if units is not None:
            self._units_st = QtWidgets.QLabel(units, self)

        self._slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal, self)
        self._slider.setRange(min_value, max_value)
        self._slider.setValue(min_value)

        left_col = QtWidgets.QVBoxLayout()
        left_col.setContentsMargins(0, 5, 0, 0)
        left_col.addWidget(self._st)

        spin_row = QtWidgets.QHBoxLayout()
        spin_row.addWidget(self._ctrl, stretch=1)

        if self._units_st:
            spin_row.addWidget(self._units_st)

        right_col = QtWidgets.QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.addLayout(spin_row)
        right_col.addWidget(self._slider)

        sizer = QtWidgets.QHBoxLayout()
        sizer.setContentsMargins(5, 2, 5, 2)
        sizer.addLayout(left_col)
        sizer.addLayout(right_col, stretch=1)

        self.setLayout(sizer)

        self._slider.valueChanged.connect(self._on_slider_scroll)
        self._ctrl.valueChanged.connect(self._on_spin_changed)

    @_check_types.do
    def SetValue(self, value: int) -> None:
        """
        Show a value without emitting ``propertyChanged``.

        The value is clamped to the range.

        :param value: New value.
        :type value: int
        """

        value = max(self._min_val, min(self._max_val, value))
        self._value = value

        self._ctrl.blockSignals(True)
        self._slider.blockSignals(True)

        self._ctrl.setValue(value)
        self._slider.setValue(value)

        self._ctrl.blockSignals(False)
        self._slider.blockSignals(False)

    @_check_types.do
    def GetValue(self) -> int:
        """
        Return the current value.

        :returns: The value.
        :rtype: int
        """

        return self._value

    @_check_types.do
    def _on_slider_scroll(self, value: int) -> None:
        """
        Take the value from the slider and report it.

        :param value: New slider value.
        :type value: int
        """

        self._value = value
        self._ctrl.blockSignals(True)

        self._ctrl.setValue(value)

        self._ctrl.blockSignals(False)

        evt = _events.PropertyEvent()
        evt.SetValue(self._value)
        evt.SetPropertyType(int)
        evt.SetProperty(self)
        self.propertyChanged.emit(evt)

    @_check_types.do
    def _on_spin_changed(self, value: int) -> None:
        """
        Take the value from the spin box and report it.

        :param value: New spin box value.
        :type value: int
        """

        self._value = value
        self._slider.blockSignals(True)

        self._slider.setValue(value)

        self._slider.blockSignals(False)

        evt = _events.PropertyEvent()
        evt.SetValue(self._value)
        evt.SetPropertyType(int)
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
