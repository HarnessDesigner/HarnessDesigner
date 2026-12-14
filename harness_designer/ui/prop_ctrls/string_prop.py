# © 2025-2026 Kevin G. Schlosser

"""
Property control for a single line string.
"""

from PySide6 import QtCore, QtWidgets
from PySide6 import QtWidgets
from . import events as _events
from ... import check_types as _check_types


class StringProperty(QtWidgets.QWidget):
    """
    Captioned single line text entry.

    ``propertyChanged`` is emitted with a
    :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
    when the user presses Enter
    on changed text.
    """

    propertyChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str, style: int = 0,
                 units: str | None = None, read_only: bool = False):
        """
        Build the caption, entry and unit label.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Caption shown beside the control.
        :type label: str

        :param style: Legacy wx style flags from unconverted call sites; only 16
                      (``wx.TE_READONLY``) has an effect and makes the entry read only.
        :type style: int

        :param units: Unit text shown after the entry, or ``None``.
        :type units: str | None

        :param read_only: Make the entry read only.
        :type read_only: bool
        """

        super().__init__(parent)

        self._value = ''
        self._label = label

        self._st = QtWidgets.QLabel(label + ':', self)
        self._ctrl = QtWidgets.QLineEdit(self)

        # Apply read-only state: either via explicit read_only=True or legacy
        # style=wx.TE_READONLY (integer 16) passed from unconverted call sites.
        if read_only or style == 16:
            self._ctrl.setReadOnly(True)

        self._units_st = None
        if units is not None:
            self._units_st = QtWidgets.QLabel(units, self)

        sizer = QtWidgets.QHBoxLayout()
        sizer.setContentsMargins(5, 2, 5, 2)
        sizer.addWidget(self._st)

        inner = QtWidgets.QVBoxLayout()
        inner.setContentsMargins(0, 0, 0, 0)
        inner.addWidget(self._ctrl)
        sizer.addLayout(inner, stretch=1)

        if self._units_st:
            sizer.addWidget(
                self._units_st, alignment=QtCore.Qt.AlignmentFlag.AlignBottom)

        self.setLayout(sizer)
        self._ctrl.returnPressed.connect(self._on_enter)

    @_check_types.do
    def GetValue(self) -> str:
        """
        Return the last committed or assigned text.

        :returns: The text.
        :rtype: str
        """

        return self._value

    @_check_types.do
    def SetValue(self, value: str) -> None:
        """
        Show a text without emitting ``propertyChanged``.

        :param value: New text.
        :type value: str
        """

        self._value = value
        self._ctrl.blockSignals(True)

        self._ctrl.setText(value)

        self._ctrl.blockSignals(False)

    @_check_types.do
    def _on_enter(self) -> None:
        """
        Commit changed text and emit ``propertyChanged``.
        """

        value = self._ctrl.text()
        if value == self._value:
            return

        self._value = value

        evt = _events.PropertyEvent()
        evt.SetValue(self._value)
        evt.SetPropertyType(str)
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
