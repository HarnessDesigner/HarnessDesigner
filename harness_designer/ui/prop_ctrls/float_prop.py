# © 2025-2026 Kevin G. Schlosser

"""
Property control for a decimal number.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore

from ...geometry.decimal import Decimal as _d
from . import events as _events
from ... import check_types as _check_types


@_check_types.do
def _slider_step(value_range: _d, increment: _d, max_steps: int) -> _d:
    """
    Choose how far apart the values are that the slider snaps to.

    The step starts at the increment and is doubled until the range takes no more than
    *max_steps* of them. A range that already fits keeps the increment, the spin box
    cannot go finer than that.

    :param value_range: Distance between the two ends of the range.
    :type value_range: :class:`~harness_designer.geometry.decimal.Decimal`

    :param increment: Step of the spin box.
    :type increment: :class:`~harness_designer.geometry.decimal.Decimal`

    :param max_steps: Most steps the slider may have, at least 1.
    :type max_steps: int

    :returns: The step between two values the slider snaps to.
    :rtype: :class:`~harness_designer.geometry.decimal.Decimal`
    """

    pseudo_increment = increment

    while value_range / pseudo_increment > max_steps:
        pseudo_increment *= _d(2.0)

    return pseudo_increment


class FloatProperty(QtWidgets.QWidget):
    """
    Captioned spin box with a matching slider for a decimal number.

    The slider's left end is *min_value* and its right end is *max_value*, whichever of the
    two is the larger number.

    A slider only holds whole numbers that rise from left to right, so it holds the value
    multiplied by 10 to the power of the increment's decimal places, and negated when
    *min_value* is the larger. When it is moved it snaps to *min_value* plus or minus a
    whole number of steps, or to *max_value*. The step (see :func:`_slider_step`) is the
    increment, doubled until there are no more steps than half the slider's width in
    pixels. The spin box is for the fine adjustment, and the slider follows it exactly.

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

        The number of decimals shown is the number of decimal places of *increment*.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Caption shown beside the control.
        :type label: str

        :param min_value: Value at the left end of the slider.
        :type min_value: float

        :param max_value: Value at the right end of the slider. It may be smaller than
            *min_value*.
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

        precision = max(0, -int(_d(increment).normalize().as_tuple().exponent))
        self._precision = precision
        # what a value is multiplied by to be held by the slider. The slider's numbers rise
        # from left to right, so they are negated when the values fall that way
        self._scale = _d(10) ** precision
        if min_value > max_value:
            self._scale = -self._scale

        self._st = QtWidgets.QLabel(label + ':', self)
        self._ctrl = QtWidgets.QDoubleSpinBox(self)
        self._ctrl.setRange(min(min_value, max_value), max(min_value, max_value))
        self._ctrl.setSingleStep(increment)
        self._ctrl.setDecimals(precision)
        self._ctrl.setValue(min_value)

        self._units_st = None
        if units is not None:
            self._units_st = QtWidgets.QLabel(units, self)

        self._slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal, self)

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

        # the step the slider snaps to depends on how wide the slider is
        self._snap = 1
        self._update_slider()
        self._slider.installEventFilter(self)

        self._slider.valueChanged.connect(self._on_slider_scroll)
        self._ctrl.valueChanged.connect(self._on_spin_changed)

    @_check_types.do
    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        """
        Rework the slider's steps when its width changes.

        :param watched: Object the event is for.
        :type watched: :class:`~PySide6.QtCore.QObject`

        :param event: The event.
        :type event: :class:`~PySide6.QtCore.QEvent`

        :returns: What the base class returns, the event is not consumed here.
        :rtype: bool
        """

        if watched is self._slider and event.type() == QtCore.QEvent.Type.Resize:
            self._update_slider()

        return super().eventFilter(watched, event)

    @_check_types.do
    def _update_slider(self) -> None:
        """
        Set the slider's range and step for its width and show the current value.

        The value is not changed and nothing is emitted.
        """

        max_steps = max(1, int(_d(self._slider.width()) * _d(0.5)))
        value_range = abs(_d(self._max_val) - _d(self._min_val))
        step = _slider_step(value_range, _d(self._inc), max_steps)

        # the step in the slider's own numbers
        self._snap = max(1, abs(self._to_slider(step)))

        self._slider.blockSignals(True)
        self._slider.setRange(self._to_slider(self._min_val), self._to_slider(self._max_val))
        self._slider.setSingleStep(self._snap)
        self._slider.setPageStep(self._snap * 10)
        self._slider.setValue(self._to_slider(self._value))
        self._slider.blockSignals(False)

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

        # the remainder has the sign of the value
        remaining = d % inc
        if remaining > 0:
            d += inc - remaining
        elif remaining < 0:
            d -= remaining

        value = float(d)

        low = min(self._min_val, self._max_val)
        high = max(self._min_val, self._max_val)

        if value > high:
            value = high
        if value < low:
            value = low

        self._value = value

        self._ctrl.blockSignals(True)
        self._slider.blockSignals(True)

        self._ctrl.setValue(value)
        self._slider.setValue(self._to_slider(value))

        self._ctrl.blockSignals(False)
        self._slider.blockSignals(False)

    @_check_types.do
    def _to_slider(self, value: float | _d) -> int:
        """
        A value in the slider's own numbers, see the class description.

        :param value: A value of the control, or a distance between two values.
        :type value: float | :class:`~harness_designer.geometry.decimal.Decimal`

        :returns: The value multiplied by the slider's scale.
        :rtype: int
        """

        return int((_d(value) * self._scale).to_integral_value())

    @_check_types.do
    def _snapped(self, position: int) -> int:
        """
        The place the slider snaps to from a position.

        That is the closest of the left end plus a whole number of steps, and the right
        end.

        :param position: A position of the slider.
        :type position: int

        :returns: The position to move the slider to.
        :rtype: int
        """

        low = self._slider.minimum()
        high = self._slider.maximum()

        steps = int((_d(position - low) / _d(self._snap)).to_integral_value())
        snapped = min(low + steps * self._snap, high)

        if high - position < abs(position - snapped):
            return high

        return snapped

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
        Snap the slider, take the value from it and report it.

        Nothing is reported while the slider stays on the value the control already has.

        :param _: New slider position; the slider is read directly instead.
        :type _: int
        """

        position = self._snapped(self._slider.value())

        self._slider.blockSignals(True)
        self._slider.setValue(position)
        self._slider.blockSignals(False)

        # adding 0.0 turns -0.0 into 0.0
        value = float(_d(position) / self._scale) + 0.0

        if value == self._value:
            return

        self._value = value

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

        self._value = spin_value

        self._slider.blockSignals(True)
        self._slider.setValue(self._to_slider(spin_value))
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
