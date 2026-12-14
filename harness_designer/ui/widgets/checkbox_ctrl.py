# © 2025-2026 Kevin G. Schlosser

"""
A labelled check box control.
"""

from PySide6 import QtCore, QtWidgets
from ... import check_types as _check_types


class CheckboxCtrl(QtWidgets.QWidget):
    """
    Label and check box composite widget.

    Public attributes:

    * st: The label.
    * ctrl: The :class:`~PySide6.QtWidgets.QCheckBox`.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None, label: str = ''):
        """
        Create the label and the check box side by side.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param label: Text of the label.
        :type label: str
        """

        super().__init__(parent)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.st = QtWidgets.QLabel(label, self)
        self.ctrl = QtWidgets.QCheckBox(self)

        layout.addWidget(self.st, 1)
        layout.addWidget(self.ctrl, 1)

    # ------------------------------------------------------------------
    # wx-compatible API
    # ------------------------------------------------------------------
    @_check_types.do
    def Enable(self, flag: bool = True) -> None:
        """
        Enable or disable both the label and the check box.

        :param flag: ``True`` to enable, ``False`` to disable.
        :type flag: bool
        """

        self.ctrl.setEnabled(flag)
        self.st.setEnabled(flag)

    @_check_types.do
    def SetToolTip(self, text: str) -> None:
        """
        Set the tooltip on both the label and the check box.

        ``SetToolTipString`` is an alias, kept for call site compatibility.

        :param text: Tooltip text.
        :type text: str
        """

        self.ctrl.setToolTip(text)
        self.st.setToolTip(text)

    # kept for call-site compatibility
    SetToolTipString = SetToolTip

    @_check_types.do
    def SetValue(self, value: bool) -> None:
        """
        Check or uncheck the box without emitting its signals.

        :param value: ``True`` to check it.
        :type value: bool
        """

        self.ctrl.blockSignals(True)
        self.ctrl.setChecked(value)
        self.ctrl.blockSignals(False)

    @_check_types.do
    def GetValue(self) -> bool:
        """
        Whether the box is checked.

        :returns: ``True`` when checked.
        :rtype: bool
        """

        return self.ctrl.isChecked()

    # Expose the inner checkbox's signals so callers can do
    # ctrl.ctrl.checkStateChanged.connect(handler) or use the
    # convenience property below.
    @property
    @_check_types.do
    def checkStateChanged(self) -> QtCore.SignalInstance:
        """
        The check box's ``checkStateChanged`` signal.

        :returns: The signal of the inner check box.
        :rtype: :class:`~PySide6.QtCore.SignalInstance`
        """

        return self.ctrl.checkStateChanged
