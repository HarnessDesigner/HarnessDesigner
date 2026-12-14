# © 2025-2026 Kevin G. Schlosser

"""
A labelled whole number control with an optional slider.
"""

from PySide6 import QtCore, QtWidgets
from PySide6 import QtCore
from ... import check_types as _check_types


class IntCtrl(QtWidgets.QWidget):
    """
    Label, spin box and optional slider composite widget.

    Public attributes:

    * value_changed: Signal carrying the new value, emitted when the user changes
                     the spin box or the slider.
    * st: The label.
    * ctrl: The :class:`~PySide6.QtWidgets.QSpinBox`.
    * slider: The :class:`~PySide6.QtWidgets.QSlider`, or ``None``.
    """

    value_changed: QtCore.SignalInstance = QtCore.Signal(int)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str, min_val: int,
                 max_val: int, slider: bool = True):
        """
        Build the controls, starting at the largest value.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Text of the label.
        :type label: str

        :param min_val: Smallest value.
        :type min_val: int

        :param max_val: Largest value.
        :type max_val: int

        :param slider: ``True`` to add a slider under the spin box.
        :type slider: bool
        """

        super().__init__(parent)

        self.__min_val = min_val
        self.__max_val = max_val

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        top = QtWidgets.QHBoxLayout()
        self.st = QtWidgets.QLabel(label, self)
        self.ctrl = QtWidgets.QSpinBox(self)
        self.ctrl.setRange(min_val, max_val)
        self.ctrl.setValue(max_val)

        top.addWidget(self.st, 1)
        top.addWidget(self.ctrl, 1)
        outer.addLayout(top)

        if slider:
            self.slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal, self)
            self.slider.setRange(min_val, max_val)
            self.slider.setValue(max_val)

            bottom = QtWidgets.QHBoxLayout()
            bottom.addWidget(self.slider)
            outer.addLayout(bottom)

            self.slider.valueChanged.connect(self._on_slider)
            self.ctrl.valueChanged.connect(self._on_spin)
        else:
            self.slider = None
            self.ctrl.valueChanged.connect(self._on_spin)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    @_check_types.do
    def _on_slider(self, value: int) -> None:
        """
        Put the slider value into the spin box and announce it.

        :param value: Slider value.
        :type value: int
        """

        self.ctrl.blockSignals(True)
        self.ctrl.setValue(value)
        self.ctrl.blockSignals(False)
        self.value_changed.emit(value)

    @_check_types.do
    def _on_spin(self, value: int) -> None:
        """
        Move the slider to match the spin box and announce the value.

        :param value: New value of the spin box.
        :type value: int
        """

        if self.slider is not None:
            self.slider.blockSignals(True)
            self.slider.setValue(value)
            self.slider.blockSignals(False)

        self.value_changed.emit(value)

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
    def SetValue(self, value: int) -> None:
        """
        Show a value without emitting ``value_changed``.

        :param value: The value.
        :type value: int
        """

        self.ctrl.blockSignals(True)
        self.ctrl.setValue(value)
        self.ctrl.blockSignals(False)

        if self.slider is not None:
            self.slider.blockSignals(True)
            self.slider.setValue(value)
            self.slider.blockSignals(False)

    @_check_types.do
    def GetValue(self) -> int:
        """
        The value of the spin box.

        :returns: The value.
        :rtype: int
        """

        return self.ctrl.value()
