# © 2025-2026 Kevin G. Schlosser

"""
A labelled decimal number control with an optional slider.
"""

from PySide6 import QtCore, QtWidgets
from PySide6 import QtCore

from ... import utils as _utils
from ...geometry.decimal import Decimal as _d
from ... import check_types as _check_types


class FloatCtrl(QtWidgets.QWidget):
    """
    Label, double spin box and optional slider composite widget.

    Values are snapped to multiples of the increment, and the number of decimals
    shown is worked out from the increment.

    Public attributes:

    * value_changed: Signal carrying the new value, emitted when the user changes
                     the spin box or the slider.
    * st: The label.
    * ctrl: The :class:`~PySide6.QtWidgets.QDoubleSpinBox`.
    * slider: The :class:`~PySide6.QtWidgets.QSlider`, or ``None``.
    """

    value_changed: QtCore.SignalInstance = QtCore.Signal(float)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str, min_val: float, max_val: float,
                 inc: float, slider: bool = True):
        """
        Build the controls, starting at the middle of the range.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Text of the label.
        :type label: str

        :param min_val: Smallest value.
        :type min_val: float

        :param max_val: Largest value.
        :type max_val: float

        :param inc: Step of the value.
        :type inc: float

        :param slider: ``True`` to add a slider under the spin box.
        :type slider: bool
        """

        super().__init__(parent)

        self.__min_val = min_val
        self.__max_val = max_val
        self.__increment = inc

        # Determine decimal precision from increment
        precision = 0
        d_inc = _d(str(inc))
        while d_inc < 1:
            precision += 1
            d_inc *= _d('10')

        self.__precision = precision

        # Compute a sensible initial value (midpoint snapped to increment)
        value_range = _d(str(max_val)) - _d(str(min_val))
        middle = (value_range / _d('2')) + _d(str(min_val))
        d_inc = _d(str(inc))

        remaining = middle % d_inc
        if remaining:
            middle += d_inc - remaining
        initial = float(middle)

        # Slider scale
        if slider:
            s_inc = _d('10') * _d(str(precision))
            self.__s_max = int(_d('100') * s_inc)
        else:
            self.__s_max = 0

        # --- Build UI ---
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        top = QtWidgets.QHBoxLayout()
        self.st = QtWidgets.QLabel(label, self)
        self.ctrl = QtWidgets.QDoubleSpinBox(self)
        self.ctrl.setDecimals(precision)
        self.ctrl.setSingleStep(inc)
        self.ctrl.setRange(min_val, max_val)
        self.ctrl.setValue(initial)
        top.addWidget(self.st, 1)
        top.addWidget(self.ctrl, 1)
        outer.addLayout(top)

        if slider:
            slider_val = _utils.remap(middle, min_val, max_val, 0, self.__s_max)
            self.slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal, self)
            self.slider.setRange(0, self.__s_max)
            self.slider.setValue(int(slider_val))

            bottom = QtWidgets.QHBoxLayout()
            bottom.addWidget(self.slider)
            outer.addLayout(bottom)

            self.slider.valueChanged.connect(self._on_slider)
            self.ctrl.valueChanged.connect(self._on_spin)
        else:
            self.slider = None
            self.ctrl.valueChanged.connect(self._on_spin)

    @_check_types.do
    def setRange(self, min_val: float, max_val: float) -> None:
        """
        Change the range and move the value to the middle of it.

        No signal is emitted.

        :param min_val: Smallest value.
        :type min_val: float

        :param max_val: Largest value.
        :type max_val: float
        """

        self.__min_val = min_val
        self.__max_val = max_val

        # Compute a sensible initial value (midpoint snapped to increment)
        value_range = _d(str(max_val)) - _d(str(min_val))
        middle = (value_range / _d('2')) + _d(str(min_val))
        d_inc = _d(str(self.__increment))

        remaining = middle % d_inc
        if remaining:
            middle += d_inc - remaining

        initial = float(middle)

        # Slider scale
        if self.slider is not None:
            s_inc = _d('10') * _d(str(self.__precision))
            self.__s_max = int(_d('100') * s_inc)

            slider_val = _utils.remap(middle, min_val, max_val, 0, self.__s_max)
            self.slider.blockSignals(True)
            self.slider.setRange(0, self.__s_max)
            self.slider.setValue(int(slider_val))
            self.slider.blockSignals(False)

        else:
            self.__s_max = 0

        self.ctrl.blockSignals(True)
        self.ctrl.setRange(min_val, max_val)
        self.ctrl.setValue(initial)
        self.ctrl.blockSignals(False)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    @_check_types.do
    def _on_slider(self, slider_val: int) -> None:
        """
        Put the slider position into the spin box and announce the value.

        The position is mapped onto the value range and rounded up to the next
        multiple of the increment.

        :param slider_val: Slider position.
        :type slider_val: int
        """

        spin_value = _utils.remap(slider_val, 0, self.__s_max,
                                  self.__min_val, self.__max_val)

        value = _d(str(spin_value))
        value_inc = _d(str(self.__increment))

        remaining = value % value_inc
        if remaining:
            value += value_inc - remaining

        rounded_value = round(float(value), self.__precision)

        self.ctrl.blockSignals(True)
        self.ctrl.setValue(rounded_value)
        self.ctrl.blockSignals(False)

        self.value_changed.emit(rounded_value)

    @_check_types.do
    def _on_spin(self, spin_value: float) -> None:
        """
        Move the slider to match the spin box and announce the value.

        :param spin_value: New value of the spin box.
        :type spin_value: float
        """

        spin_value = round(spin_value, self.__precision)

        if self.slider is not None:
            sv = _utils.remap(spin_value, self.__min_val, self.__max_val,
                              0, self.__s_max)

            self.slider.blockSignals(True)
            self.slider.setValue(int(sv))
            self.slider.blockSignals(False)

        self.value_changed.emit(spin_value)

    # ------------------------------------------------------------------
    # wx-compatible public API
    # ------------------------------------------------------------------
    @_check_types.do
    def Enable(self, flag: bool = True) -> None:
        """
        Enable or disable the label, spin box and slider.

        :param flag: ``True`` to enable, ``False`` to disable.
        :type flag: bool
        """

        self.ctrl.setEnabled(flag)
        self.st.setEnabled(flag)

        if self.slider is not None:
            self.slider.setEnabled(flag)

    @_check_types.do
    def SetToolTip(self, text: str) -> None:
        """
        Set the tooltip on the label, spin box and slider.

        ``SetToolTipString`` is an alias.

        :param text: Tooltip text.
        :type text: str
        """

        self.ctrl.setToolTip(text)
        self.st.setToolTip(text)

        if self.slider is not None:
            self.slider.setToolTip(text)

    SetToolTipString = SetToolTip

    @_check_types.do
    def SetValue(self, value: float) -> None:
        """
        Show a value without emitting ``value_changed``.

        The value is rounded, snapped up to a multiple of the increment and limited to
        the range.

        :param value: The value.
        :type value: float
        """

        value = round(value, self.__precision)
        d = _d(str(value))
        d_inc = _d(str(self.__increment))

        remaining = d % d_inc
        if remaining:
            d += d_inc - remaining

        d = max(_d(str(self.__min_val)), min(_d(str(self.__max_val)), d))

        self.ctrl.blockSignals(True)
        self.ctrl.setValue(float(d))
        self.ctrl.blockSignals(False)

        if self.slider is not None:
            sv = _utils.remap(float(d), self.__min_val, self.__max_val,
                              0, self.__s_max)

            self.slider.blockSignals(True)
            self.slider.setValue(int(sv))
            self.slider.blockSignals(False)

    @_check_types.do
    def GetValue(self) -> float:
        """
        The value of the spin box.

        :returns: The value, rounded to the control's precision.
        :rtype: float
        """

        value = self.ctrl.value()
        return round(value, self.__precision)

