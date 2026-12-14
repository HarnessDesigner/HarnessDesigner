# © 2025-2026 Kevin G. Schlosser

"""
Property control for text too long to edit in one line.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore

from . import events as _events
from ... import check_types as _check_types


class LongStringDialog(QtWidgets.QDialog):
    """
    Dialog with a plain text editor and OK/Cancel buttons.

    Public attributes:

    * ctrl: The ``QTextEdit`` holding the text.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, value: str, title: str = 'Enter Text'):
        """
        Build the dialog around the initial text.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param value: Initial text.
        :type value: str

        :param title: Window title.
        :type title: str
        """

        QtWidgets.QDialog.__init__(
            self, parent,
            QtCore.Qt.WindowType.Dialog | QtCore.Qt.WindowType.WindowStaysOnTopHint |
            QtCore.Qt.WindowType.WindowCloseButtonHint | QtCore.Qt.WindowType.WindowTitleHint
        )
        self.setWindowTitle(title)
        self.resize(300, 200)
        self.setSizeGripEnabled(True)

        self.ctrl = QtWidgets.QTextEdit(self)
        self.ctrl.setPlainText(value)

        button_box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel, self)

        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)

        sep = QtWidgets.QFrame(self)
        sep.setFrameShape(QtWidgets.QFrame.Shape.HLine)

        layout = QtWidgets.QVBoxLayout()
        layout.addWidget(self.ctrl, stretch=1)
        layout.addWidget(sep)
        layout.addWidget(button_box)
        self.setLayout(layout)

    @_check_types.do
    def GetValue(self) -> str:
        """
        Return the edited text.

        :returns: The plain text.
        :rtype: str
        """

        return self.ctrl.toPlainText()


class LongStringProperty(QtWidgets.QWidget):
    """
    Read only one line view of a text with an edit button.

    The ``...`` button opens :class:`LongStringDialog`; ``propertyChanged`` is
    emitted with a
    :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
    when the accepted text differs.
    """

    propertyChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str, style: int = 0, units: str | None = None):
        """
        Build the caption, text field and edit button.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Caption shown beside the control.
        :type label: str

        :param style: Not used by this control.
        :type style: int

        :param units: Unit text shown after the button, or ``None``.
        :type units: str | None
        """

        super().__init__(parent)

        self._dialog_title = 'Enter Text'
        self._value = ''
        self._label = label

        self._st = QtWidgets.QLabel(label + ':', self)
        self._ctrl = QtWidgets.QLineEdit(self)
        self._ctrl.setReadOnly(True)
        self._button = QtWidgets.QPushButton('...', self)
        self._button.setFixedWidth(20)

        self._units_st = None
        if units is not None:
            self._units_st = QtWidgets.QLabel(units, self)

        sizer = QtWidgets.QHBoxLayout()
        sizer.setContentsMargins(5, 2, 5, 2)

        sizer.addWidget(self._st)
        sizer.addWidget(self._ctrl, stretch=1)
        sizer.addWidget(self._button)

        if self._units_st:
            sizer.addWidget(
                self._units_st, alignment=QtCore.Qt.AlignmentFlag.AlignBottom)

        self.setLayout(sizer)
        self._button.clicked.connect(self._on_dialog_button)

    @_check_types.do
    def SetDialogTitle(self, value: str) -> None:
        """
        Set the title of the edit dialog.

        :param value: Window title.
        :type value: str
        """

        self._dialog_title = value

    @_check_types.do
    def GetValue(self) -> str:
        """
        Return the current text.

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
    def _on_dialog_button(self) -> None:
        """
        Edit the text in the dialog and report a change.
        """

        dlg = LongStringDialog(self, self._value, self._dialog_title)
        dlg.adjustSize()
        dlg.move(self.mapToGlobal(self.rect().center()) - dlg.rect().center())

        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            value = dlg.GetValue()
            if value == self._value:
                return

            self._value = value
            self._ctrl.setText(value)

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
