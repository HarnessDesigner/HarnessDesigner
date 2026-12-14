# © 2025-2026 Kevin G. Schlosser

"""
A labelled text input control with an optional Apply button.
"""

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6 import QtCore
from ... import check_types as _check_types


class TextCtrl(QtWidgets.QWidget):
    """
    Label, text input and optional Apply button composite widget.

    With an Apply button, the button is enabled while the text differs from the
    value last given to :meth:`SetValue`, and pressing it emits ``apply_clicked``.
    Without one, a single line control emits ``text_committed`` on Enter.

    Public attributes:

    * apply_clicked: Signal for the Apply button.
    * text_committed: Signal for Enter (no Apply button, single line only).
    * text_changed: Signal carrying the text on every change.
    * st: The label.
    * ctrl: The :class:`~PySide6.QtWidgets.QLineEdit`, or
            :class:`~PySide6.QtWidgets.QTextEdit` when multiline.
    * apply_button: The Apply button, or ``None``.
    """

    apply_clicked: QtCore.SignalInstance = QtCore.Signal()
    text_committed: QtCore.SignalInstance = QtCore.Signal()
    text_changed: QtCore.SignalInstance = QtCore.Signal(str)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None, label: str = '', size: tuple[int, int] | None = None,
                 style: int = 0, apply_button: bool = True, # NOQA
                 hslider: bool = True, readonly: bool = False,
                 multiline: bool = False):
        """
        Build the label, the input and the Apply button.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param label: Text of the label.
        :type label: str

        :param size: ``(width, height)`` to fix the input to; ``-1`` leaves a
                     dimension free.
        :type size: tuple[int, int] | None

        :param style: Not used.
        :type style: int

        :param apply_button: ``True`` to add an Apply button.
        :type apply_button: bool

        :param hslider: Multiline only: ``True`` for no line wrapping (scroll
                        sideways), ``False`` to wrap at the widget width.
        :type hslider: bool

        :param readonly: ``True`` to make the text read-only.
        :type readonly: bool

        :param multiline: ``True`` for a multi-line input.
        :type multiline: bool
        """

        super().__init__(parent)
        self._show_apply_button = apply_button
        self._original_text = ''
        self._multiline = multiline

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.st = QtWidgets.QLabel(label, self)

        if multiline:
            self.ctrl = QtWidgets.QTextEdit(self)
            self.ctrl.setReadOnly(readonly)

            if not hslider:
                self.ctrl.setLineWrapMode(
                    QtWidgets.QTextEdit.LineWrapMode.WidgetWidth)
            else:
                self.ctrl.setLineWrapMode(
                    QtWidgets.QTextEdit.LineWrapMode.NoWrap)

            layout.addWidget(self.st, 1, QtCore.Qt.AlignmentFlag.AlignTop)
            layout.addWidget(self.ctrl, 4)
        else:
            self.ctrl = QtWidgets.QLineEdit(self)
            self.ctrl.setReadOnly(readonly)

            layout.addWidget(self.st, 1)
            layout.addWidget(self.ctrl, 4)
            self.ctrl.returnPressed.connect(self._on_enter)

        if apply_button:
            self.apply_button = QtWidgets.QPushButton('Apply', self)
            self.apply_button.setEnabled(False)
            layout.addWidget(self.apply_button, 1)
            self.apply_button.clicked.connect(self._on_apply)

            if multiline:
                self.ctrl.textChanged.connect(self._on_text_changed_multi)
            else:
                self.ctrl.textChanged.connect(self._on_text_changed)

        else:
            self.apply_button = None

        if size is not None:
            w, h = size

            if w > -1:
                self.ctrl.setFixedWidth(w)
            if h > -1:
                self.ctrl.setFixedHeight(w)

        # Always forward the inner control's text-change to our public signal
        # so callers never need to reach inside via .ctrl
        if multiline:
            self.ctrl.textChanged.connect(
                lambda: self.text_changed.emit(self.ctrl.toPlainText()))
        else:
            self.ctrl.textChanged.connect(self.text_changed.emit)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    @_check_types.do
    def _on_text_changed(self, text: str) -> None:
        """
        Update the Apply button after a single line edit.

        The update is deferred to the next pass of the event loop.

        :param text: The new text.
        :type text: str
        """

        QtCore.QTimer.singleShot(
            0, lambda: self.apply_button.setEnabled(text != self._original_text))

    @_check_types.do
    def _on_text_changed_multi(self) -> None:
        """
        Update the Apply button after a multi-line edit.

        The update is deferred to the next pass of the event loop.
        """

        if isinstance(self.ctrl, QtWidgets.QTextEdit):
            text = self.ctrl.toPlainText()

            QtCore.QTimer.singleShot(
                0, lambda: self.apply_button.setEnabled(text != self._original_text))

    @_check_types.do
    def _on_enter(self) -> None:
        """
        Emit ``text_committed``, unless the control has an Apply button.
        """

        if self._show_apply_button:
            # In single-line + apply_button mode, Enter inserts a newline in
            # the original code.  Replicate that behaviour.
            pass
        else:
            self.text_committed.emit()

    @_check_types.do
    def _on_apply(self) -> None:
        """
        Emit ``apply_clicked``.
        """

        self.apply_clicked.emit()

    # ------------------------------------------------------------------
    # wx-compatible public API
    # ------------------------------------------------------------------
    @_check_types.do
    def Enable(self, flag: bool = True) -> None:
        """
        Enable or disable the label and the input.

        The Apply button is enabled only if the text also differs from the stored
        value.

        :param flag: ``True`` to enable, ``False`` to disable.
        :type flag: bool
        """

        self.ctrl.setEnabled(flag)
        self.st.setEnabled(flag)

        if self._show_apply_button:
            if flag:
                cur = self.GetValue()
                self.apply_button.setEnabled(cur != self._original_text)
            else:
                self.apply_button.setEnabled(False)

    @_check_types.do
    def SetToolTip(self, text: str) -> None:
        """
        Set the tooltip on the label and the input.

        ``SetToolTipString`` is an alias.

        :param text: Tooltip text.
        :type text: str
        """

        self.ctrl.setToolTip(text)
        self.st.setToolTip(text)

    SetToolTipString = SetToolTip

    @_check_types.do
    def SetValue(self, value: str) -> None:
        """
        Set the text as the new unchanged value.

        No signal is emitted and the Apply button is disabled.

        :param value: The text.
        :type value: str
        """

        self._original_text = value
        if isinstance(self.ctrl, QtWidgets.QTextEdit):
            self.ctrl.blockSignals(True)
            self.ctrl.setPlainText(value)
            self.ctrl.blockSignals(False)
        else:
            self.ctrl.blockSignals(True)
            self.ctrl.setText(value)
            self.ctrl.blockSignals(False)

        if self.apply_button is not None:
            self.apply_button.setEnabled(False)

    @_check_types.do
    def GetValue(self) -> str:
        """
        The text in the input.

        :returns: The text.
        :rtype: str
        """

        if isinstance(self.ctrl, QtWidgets.QTextEdit):
            return self.ctrl.toPlainText()

        return self.ctrl.text()

    # ------------------------------------------------------------------
    # Forwarding helpers — let callers interact with appearance / completion
    # without reaching into the private .ctrl attribute directly
    # ------------------------------------------------------------------
    @_check_types.do
    def setCompleter(self, completer: QtWidgets.QCompleter) -> None:
        """
        Give the inner line edit a completer; ignored when multiline.

        :param completer: The completer.
        :type completer: :class:`~PySide6.QtWidgets.QCompleter`
        """

        if not self._multiline:
            self.ctrl.setCompleter(completer)

    @_check_types.do
    def inputPalette(self) -> QtGui.QPalette:
        """
        The palette of the inner input control.

        :returns: The palette.
        :rtype: :class:`~PySide6.QtGui.QPalette`
        """

        return self.ctrl.palette()

    @_check_types.do
    def setInputPalette(self, palette: QtGui.QPalette) -> None:
        """
        Apply a palette to the inner input control.

        :param palette: The palette.
        :type palette: :class:`~PySide6.QtGui.QPalette`
        """

        self.ctrl.setPalette(palette)
