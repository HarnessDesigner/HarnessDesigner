# © 2025-2026 Kevin G. Schlosser

"""One field of the Add Part dialog: an editor framed in the color of its state."""

from typing import Any

from PySide6 import QtWidgets
from PySide6 import QtCore

from . import part_types as _part_types
from . import field_values as _values
from .... import check_types as _check_types


STATE_COLORS = {
    _values.State.ENTERED: '#2e9d46',
    _values.State.DEFAULT: '#ef8a00',
    _values.State.MISSING: '#d32f2f',
    _values.State.REVIEW: '#8e44d6',
}

STATE_TEXT = {
    _values.State.ENTERED: 'Entered',
    _values.State.DEFAULT: 'Default value',
    _values.State.MISSING: 'Not entered',
    _values.State.REVIEW: 'Taken from the description: check it',
}


class FieldWidget(QtWidgets.QFrame):
    #: the user changed the field (not emitted for :meth:`set_text`)
    edited = QtCore.Signal()

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, spec: _part_types.FieldSpec, choices: list[str]):
        super().__init__(parent)

        self.spec = spec
        self.choices = choices
        self._source = _values.SOURCE_DEFAULT

        self.setObjectName('partField')

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(4)

        self._combo: QtWidgets.QComboBox | None = None
        self._line: QtWidgets.QLineEdit | None = None

        if spec.kind in (_part_types.CHOICE, _part_types.BOOL):
            self._combo = QtWidgets.QComboBox(self)

            if spec.kind == _part_types.BOOL:
                self._combo.addItems(['', 'No', 'Yes'])
            else:
                self._combo.addItems([''] + choices)
                self._combo.setEditable(spec.open_choice)

            self._combo.setMinimumContentsLength(12)
            self._combo.setSizeAdjustPolicy(
                QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            self._combo.textActivated.connect(self._on_user_edit)

            if self._combo.isEditable():
                self._combo.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)
                self._combo.lineEdit().textEdited.connect(self._on_user_edit)

            layout.addWidget(self._combo, 1)

        else:
            self._line = QtWidgets.QLineEdit(self)

            if spec.kind in (_part_types.FLOAT_LIST, _part_types.INT_LIST, _part_types.TEXT_LIST):
                self._line.setPlaceholderText('separate with commas')

            self._line.textEdited.connect(self._on_user_edit)
            layout.addWidget(self._line, 1)

        if spec.unit:
            layout.addWidget(QtWidgets.QLabel(spec.unit, self))

        self._check = QtWidgets.QPushButton('✓', self)
        self._check.setToolTip('Mark as checked')
        self._check.setFixedWidth(28)
        self._check.setAutoDefault(False)
        self._check.clicked.connect(self._on_checked)
        layout.addWidget(self._check)

        self.reset()

    @_check_types.do
    def text(self) -> str:
        if self._combo is not None:
            return self._combo.currentText()

        return self._line.text()

    @_check_types.do
    def _show_text(self, text: str) -> None:
        if self._combo is None:
            self._line.setText(text)
            self._line.setCursorPosition(0)
            return

        index = self._combo.findText(text, QtCore.Qt.MatchFlag.MatchFixedString)

        if index >= 0:
            self._combo.setCurrentIndex(index)
        elif self._combo.isEditable():
            self._combo.setEditText(text)
        else:
            self._combo.setCurrentIndex(0)

    @_check_types.do
    def set_text(self, text: str, source: str) -> bool:
        """Show ``text``. ``False`` when this field only takes its own choices and ``text`` is not one."""
        if (text and self.spec.kind == _part_types.CHOICE and not self.spec.open_choice and
                _values.match_choice(text, self.choices) is None):
            return False

        self._show_text(text)
        self._source = source
        self._refresh()
        return True

    @_check_types.do
    def reset(self) -> None:
        """Back to the default value, or empty."""
        self.set_text(_values.format_value(self.spec, self.spec.default), _values.SOURCE_DEFAULT)

    @property
    def source(self) -> str:
        return self._source

    @_check_types.do
    def state(self) -> _values.State:
        return _values.state_of(self.spec, self.text(), self._source)

    @_check_types.do
    def value(self) -> Any:
        """The value, ``None`` when empty. Raises ``ValueError`` when the text does not fit."""
        return _values.parse_value(self.spec, self.text(), self.choices)

    @_check_types.do
    def _on_user_edit(self, *_: tuple[Any]) -> None:
        if self.text().strip():
            self._source = _values.SOURCE_ENTERED
        else:
            self._source = _values.SOURCE_DEFAULT

        self._refresh()
        self.edited.emit()

    @_check_types.do
    def _on_checked(self, *_: tuple[Any]) -> None:
        self._source = _values.SOURCE_ENTERED
        self._refresh()
        self.edited.emit()

    @_check_types.do
    def _refresh(self) -> None:
        state = self.state()
        color = STATE_COLORS[state]
        tooltip = STATE_TEXT[state]

        try:
            self.value()
        except ValueError as err:
            color = STATE_COLORS[_values.State.MISSING]
            tooltip = str(err)

        self.setStyleSheet(f'QFrame#partField {{ border: 2px solid {color}; border-radius: 4px; }}')
        self.setToolTip(tooltip)
        self._check.setVisible(state is _values.State.REVIEW)
