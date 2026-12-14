# © 2025-2026 Kevin G. Schlosser

"""
Shared dialog for editing a list of values in the array property controls.
"""

from PySide6 import QtCore, QtGui, QtWidgets
from ... import check_types as _check_types


class _ArrayDialog(QtWidgets.QDialog):
    """
    Base dialog that edits a list as a column of line edits.

    Buttons add, remove and reorder entries, and OK/Cancel close the dialog.
    Subclasses set ``_char_filter`` to a callable taking a character code and
    returning ``True`` for characters that may be typed; ``None`` allows all.
    Each subclass provides ``GetValue`` to convert the typed text.

    Public attributes:

    * selected_item: The line edit that has the focus, or ``None``.
    * add_item_button, remove_item_button: Buttons that add and remove entries.
    * move_item_up_button, move_item_down_button: Buttons that reorder entries.
    """

    _char_filter = None  # subclass sets to a callable(key_int) -> bool

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget,
                 values: list[float] | list[int] | list[str],
                 title: str = 'Modify Array'):
        """
        Build the dialog with one line edit per value.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param values: Initial entries; each is shown as ``str(value)``.
        :type values: list[float] | list[int] | list[str]

        :param title: Window title.
        :type title: str
        """

        QtWidgets.QDialog.__init__(
            self, parent,
            QtCore.Qt.Dialog | QtCore.Qt.WindowStaysOnTopHint |
            QtCore.Qt.WindowCloseButtonHint | QtCore.Qt.WindowTitleHint
        )
        self.setWindowTitle(title)
        self.resize(300, 500)
        self.setSizeGripEnabled(True)

        # toolbar buttons
        self.add_item_button = QtWidgets.QPushButton('+', self)
        self.remove_item_button = QtWidgets.QPushButton('-', self)
        self.move_item_up_button = QtWidgets.QPushButton('\u25b2', self)
        self.move_item_down_button = QtWidgets.QPushButton('\u25bc', self)
        for btn in (self.add_item_button, self.remove_item_button):
            f = btn.font()
            f.setPointSize(f.pointSize() + 4)
            btn.setFont(f)
        self.add_item_button.setFixedSize(30, 30)
        self.remove_item_button.setFixedSize(30, 30)
        self.move_item_up_button.setFixedSize(30, 30)
        self.move_item_down_button.setFixedSize(30, 30)
        self.add_item_button.setToolTip('Add Item')
        self.remove_item_button.setToolTip('Remove Item')
        self.move_item_up_button.setToolTip('Move Item Up')
        self.move_item_down_button.setToolTip('Move Item Down')
        self.move_item_up_button.setEnabled(False)
        self.move_item_down_button.setEnabled(False)
        self.remove_item_button.setEnabled(False)

        self.add_item_button.clicked.connect(self._on_add_item)
        self.remove_item_button.clicked.connect(self._on_remove_item)
        self.move_item_up_button.clicked.connect(self._on_move_item_up)
        self.move_item_down_button.clicked.connect(self._on_move_item_down)

        # scroll area
        self._scroll_container = QtWidgets.QWidget()
        self._item_layout = QtWidgets.QVBoxLayout(self._scroll_container)
        self._item_layout.setContentsMargins(5, 5, 5, 5)
        self._item_layout.addStretch(1)

        scroll = QtWidgets.QScrollArea(self)
        scroll.setWidget(self._scroll_container)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Panel)
        scroll.setFrameShadow(QtWidgets.QFrame.Sunken)

        self.selected_item = None
        self._items = []

        for v in values:
            self._add_ctrl(str(v))

        # button bar
        btn_bar = QtWidgets.QHBoxLayout()
        btn_bar.addStretch(1)
        for b in (self.add_item_button, self.remove_item_button,
                  self.move_item_up_button, self.move_item_down_button):
            btn_bar.addWidget(b)

        sep = QtWidgets.QFrame(self)
        sep.setFrameShape(QtWidgets.QFrame.HLine)

        dialog_btns = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, self)
        dialog_btns.accepted.connect(self.accept)
        dialog_btns.rejected.connect(self.reject)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(btn_bar)
        layout.addWidget(sep)
        layout.addWidget(scroll, stretch=1)
        layout.addWidget(dialog_btns)
        self.setLayout(layout)

    @_check_types.do
    def _add_ctrl(self, text: str = '') -> QtWidgets.QLineEdit:
        """
        Append a line edit to the list.

        The character filter is attached when the class has one, and the focus
        events are hooked so the toolbar buttons follow the selected entry.

        :param text: Initial text of the entry.
        :type text: str

        :returns: The new line edit.
        :rtype: :class:`~PySide6.QtWidgets.QLineEdit`
        """

        ctrl = QtWidgets.QLineEdit(text, self._scroll_container)
        if self._char_filter:
            ctrl.textEdited.connect(self._filter_input)
        ctrl.focusInEvent = lambda e, c=ctrl: self._on_item_focus(c, e)
        ctrl.focusOutEvent = lambda e, c=ctrl: self._on_item_kill_focus(c, e)
        # insert before the trailing stretch
        pos = self._item_layout.count() - 1
        self._item_layout.insertWidget(pos, ctrl)
        self._items.append(ctrl)
        return ctrl

    @_check_types.do
    def _filter_input(self, text: str) -> None:
        """
        Strip disallowed characters from the entry being typed in.

        :param text: Current text of the line edit that sent the signal.
        :type text: str
        """

        ctrl = self.sender()
        filtered = ''.join(ch for ch in text if self._char_filter(ord(ch)))
        if filtered != text:
            ctrl.blockSignals(True)
            ctrl.setText(filtered)
            ctrl.blockSignals(False)

    @_check_types.do
    def _on_item_focus(self, ctrl: QtWidgets.QLineEdit, event: QtGui.QFocusEvent) -> None:
        """
        Select an entry when it gets the focus.

        Its text is selected and the move and remove buttons are enabled to match
        its position.

        :param ctrl: The line edit that got the focus.
        :type ctrl: :class:`~PySide6.QtWidgets.QLineEdit`

        :param event: The focus event.
        :type event: :class:`~PySide6.QtGui.QFocusEvent`
        """

        QtWidgets.QLineEdit.focusInEvent(ctrl, event)
        self.selected_item = ctrl
        ctrl.selectAll()
        idx = self._items.index(ctrl)
        n = len(self._items)
        self.move_item_up_button.setEnabled(idx > 0)
        self.move_item_down_button.setEnabled(idx < n - 1)
        self.remove_item_button.setEnabled(True)

    @_check_types.do
    def _on_item_kill_focus(self, ctrl: QtWidgets.QLineEdit, event: QtGui.QFocusEvent) -> None:
        """
        Disable the entry buttons when focus leaves the list.

        Nothing changes when the focus goes to another entry or to one of the four
        list buttons.

        :param ctrl: The line edit that lost the focus.
        :type ctrl: :class:`~PySide6.QtWidgets.QLineEdit`

        :param event: The focus event.
        :type event: :class:`~PySide6.QtGui.QFocusEvent`
        """

        QtWidgets.QLineEdit.focusOutEvent(ctrl, event)
        fw = self.focusWidget()
        if fw not in self._items and fw not in (
            self.add_item_button, self.remove_item_button,
            self.move_item_up_button, self.move_item_down_button
        ):
            self.move_item_up_button.setEnabled(False)
            self.move_item_down_button.setEnabled(False)
            self.remove_item_button.setEnabled(False)
            self.selected_item = None

    @_check_types.do
    def _on_move_item_up(self) -> None:
        """
        Swap the selected entry with the one above and follow it.
        """

        if self.selected_item is None:
            return
        idx = self._items.index(self.selected_item)
        if idx == 0:
            return
        v1 = self.selected_item.text()
        v2 = self._items[idx - 1].text()
        self.selected_item.setText(v2)
        self._items[idx - 1].setText(v1)
        self._items[idx - 1].setFocus()

    @_check_types.do
    def _on_move_item_down(self) -> None:
        """
        Swap the selected entry with the one below and follow it.
        """

        if self.selected_item is None:
            return
        idx = self._items.index(self.selected_item)
        if idx >= len(self._items) - 1:
            return
        v1 = self.selected_item.text()
        v2 = self._items[idx + 1].text()
        self.selected_item.setText(v2)
        self._items[idx + 1].setText(v1)
        self._items[idx + 1].setFocus()

    @_check_types.do
    def _on_remove_item(self) -> None:
        """
        Delete the selected entry and disable the entry buttons.
        """

        if self.selected_item is None:
            return
        idx = self._items.index(self.selected_item)
        ctrl = self._items.pop(idx)
        self._item_layout.removeWidget(ctrl)
        ctrl.deleteLater()
        self.selected_item = None
        self.move_item_up_button.setEnabled(False)
        self.move_item_down_button.setEnabled(False)
        self.remove_item_button.setEnabled(False)

    @_check_types.do
    def _on_add_item(self) -> None:
        """
        Append an empty entry and give it the focus.
        """

        ctrl = self._add_ctrl('')
        ctrl.setFocus()

    @_check_types.do
    def _raw_values(self) -> list:
        """
        Return the text of every entry that is not empty.

        :returns: The entry texts in list order.
        :rtype: list[str]
        """

        return [c.text() for c in self._items if c.text() != '']
