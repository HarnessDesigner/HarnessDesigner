# © 2025-2026 Kevin G. Schlosser

"""
Property control for a decimal number.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore

from ... import utils as _utils
from ...geometry.decimal import Decimal as _d
from . import events as _events
from ... import check_types as _check_types


class FloatProperty(QtWidgets.QWidget):
    """
    Captioned spin box with a matching slider for a decimal number.

    ``propertyChanged`` is emitted with a
    :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
    when the user moves either
    widget.
    """

    propertyChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str, min_value: float, max_value: float,
                 increment: float, units: str | None = None):
        """
        Build the spin box and slider, starting at the minimum.

        The number of decimals shown is derived from *increment*.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Caption shown beside the control.
        :type label: str

        :param min_value: Smallest value.
        :type min_value: float

        :param max_value: Largest value.
        :type max_value: float

        :param increment: Step of the spin box; values are kept on multiples of it.
        :type increment: float

        :param units: Unit text shown after the spin box, or ``None``.
        :type units: str | None
        """

        super().__init__(parent)

        self._min_val = min_value
        self._max_val = max_value
        self._value = min_value
        self._inc = increment
        self._label = label

        precision = 0
        inc = _d(increment)
        while inc < 1:
            precision += 1
            inc *= _d(10.0)
        self._precision = precision

        s_inc = _d(10) * _d(precision)
        slider_max = _d(100) * s_inc
        self._s_max = max(1, int(slider_max))

        self._st = QtWidgets.QLabel(label + ':', self)
        self._ctrl = QtWidgets.QDoubleSpinBox(self)
        self._ctrl.setRange(min_value, max_value)
        self._ctrl.setSingleStep(increment)
        self._ctrl.setDecimals(precision)
        self._ctrl.setValue(min_value)

        self._units_st = None
        if units is not None:
            self._units_st = QtWidgets.QLabel(units, self)

        slider_value = _utils.remap(
            min_value, min_value, max_value, 0, self._s_max)

        self._slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal, self)
        self._slider.setRange(0, self._s_max)
        self._slider.setValue(int(slider_value))

        # layout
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
    def SetValue(self, value: float) -> None:
        """
        Show a value without emitting ``propertyChanged``.

        The value is rounded to the control's precision, moved up to the next
        multiple of the increment and clamped to the range.

        :param value: New value.
        :type value: float
        """

        value = round(value, self._precision)
        d = _d(value)
        inc = _d(self._inc)

        remaining = d % inc
        if remaining:
            d += inc - remaining

        value = float(d)

        if value > self._max_val:
            value = self._max_val
        if value < self._min_val:
            value = self._min_val

        self._value = value

        self._ctrl.blockSignals(True)
        self._slider.blockSignals(True)

        self._ctrl.setValue(value)

        sv = _utils.remap(
            value, self._min_val, self._max_val, 0, self._s_max)

        self._slider.setValue(int(sv))

        self._ctrl.blockSignals(False)
        self._slider.blockSignals(False)

    @_check_types.do
    def GetValue(self) -> float:
        """
        Return the current value.

        :returns: The value.
        :rtype: float
        """

        return self._value

    @_check_types.do
    def _on_slider_scroll(self, _: int) -> None:
        """
        Take the value from the slider and report it.

        The slider position is mapped onto the range and moved up to a multiple of
        the increment.

        :param _: New slider position; the slider is read directly instead.
        :type _: int
        """

        sv = self._slider.value()

        spin_value = _utils.remap(
            sv, 0, self._s_max, self._min_val, self._max_val)

        inc = _d(self._inc)

        remaining = spin_value % inc
        if remaining:
            spin_value += inc - remaining

        self._value = float(spin_value)

        self._ctrl.blockSignals(True)
        self._ctrl.setValue(self._value)
        self._ctrl.blockSignals(False)

        evt = _events.PropertyEvent()
        evt.SetValue(self._value)
        evt.SetPropertyType(float)
        evt.SetProperty(self)
        self.propertyChanged.emit(evt)

    @_check_types.do
    def _on_spin_changed(self, spin_value: float) -> None:
        """
        Take the value from the spin box and report it.

        :param spin_value: New spin box value.
        :type spin_value: float
        """

        sv = _utils.remap(
            spin_value, self._min_val, self._max_val, 0, self._s_max)

        self._value = spin_value

        self._slider.blockSignals(True)
        self._slider.setValue(int(sv))
        self._slider.blockSignals(False)

        evt = _events.PropertyEvent()
        evt.SetValue(self._value)
        evt.SetPropertyType(float)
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
