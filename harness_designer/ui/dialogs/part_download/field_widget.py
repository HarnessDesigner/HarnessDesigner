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
    """
    Editor of one field, framed in the color of its state.

    A combo box is used for choice and boolean fields, a line edit for all
    others. A check button is shown while the value needs review.

    * spec: Description of the field.
    * choices: Choices of a choice field.

    Signals:

    * edited: The user changed the field.  It is not emitted by
              :meth:`set_text`.
    """

    #: the user changed the field (not emitted for :meth:`set_text`)
    edited = QtCore.Signal()

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, spec: _part_types.FieldSpec, choices: list[str]):
        """
        Build the editor and set it to its default.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param spec: Description of the field.
        :type spec: :class:`~harness_designer.ui.dialogs.part_download.part_types.FieldSpec`

        :param choices: Choices of a choice field, empty for other kinds.
        :type choices: list[str]
        """

        super().__init__(parent)

        self.spec = spec
        self.choices = choices
        self._source = _values.SOURCE_DEFAULT
        self._by_hand = False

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
        """
        Return the text in the editor.

        :returns: The text.
        :rtype: str
        """

        if self._combo is not None:
            return self._combo.currentText()

        return self._line.text()

    @_check_types.do
    def _show_text(self, text: str) -> None:
        """
        Put text into the editor without changing its source.

        A combo box that is not editable falls back to the empty entry when the
        text is not one of its items.

        :param text: Text to show.
        :type text: str
        """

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
        """
        Show a text and record where it came from.

        :param text: Text to show.
        :type text: str

        :param source: One of the ``SOURCE_*`` values of
                       :mod:`~.field_values`.
        :type source: str

        :returns: ``False`` when the field only takes its own choices and
                  ``text`` is not one of them, ``True`` otherwise.
        :rtype: bool
        """

        if (text and self.spec.kind == _part_types.CHOICE and not self.spec.open_choice and
                _values.match_choice(text, self.choices) is None):
            return False

        self._show_text(text)
        self._source = source
        self._by_hand = False
        self._refresh()
        return True

    @_check_types.do
    def reset(self) -> None:
        """
        Go back to the default value, or to empty.
        """

        self.set_text(_values.format_value(self.spec, self.spec.default), _values.SOURCE_DEFAULT)

    @property
    def source(self) -> str:
        """
        Where the current text came from.

        :returns: One of the ``SOURCE_*`` values.
        :rtype: str
        """

        return self._source

    @property
    @_check_types.do
    def by_hand(self) -> bool:
        """
        Whether the user typed, picked or accepted the current value.

        :returns: ``False`` for a default or a value filled in by code.
        :rtype: bool
        """

        return self._by_hand

    @_check_types.do
    def carry_over(self, text: str, source: str, by_hand: bool) -> None:
        """
        Take the value of the same field of another part type.

        :param text: Text to show.
        :type text: str

        :param source: Where the text came from.
        :type source: str

        :param by_hand: Whether it was the user's own value.
        :type by_hand: bool
        """

        if self.set_text(text, source):
            self._by_hand = by_hand

    @_check_types.do
    def state(self) -> _values.State:
        """
        Return the state of the field.

        :returns: The state.
        :rtype: :class:`~harness_designer.ui.dialogs.part_download.field_values.State`
        """

        return _values.state_of(self.spec, self.text(), self._source)

    @_check_types.do
    def value(self) -> Any:
        """
        Return the value of the field.

        :returns: The value, or ``None`` when empty.
        :rtype: typing.Any

        :raises ValueError: If the text does not fit the field.
        """

        return _values.parse_value(self.spec, self.text(), self.choices)

    @_check_types.do
    def _on_user_edit(self, *_: tuple[Any]) -> None:
        """
        Record a change made by the user.

        Emptying the field makes it count as default again.

        :param _: Signal arguments, not used.
        :type _: tuple[typing.Any]
        """

        if self.text().strip():
            self._source = _values.SOURCE_ENTERED
            self._by_hand = True
        else:
            self._source = _values.SOURCE_DEFAULT
            self._by_hand = False

        self._refresh()
        self.edited.emit()

    @_check_types.do
    def _on_checked(self, *_: tuple[Any]) -> None:
        """
        Accept a value that needed review.

        :param _: Signal arguments, not used.
        :type _: tuple[typing.Any]
        """

        self._source = _values.SOURCE_ENTERED
        self._by_hand = True
        self._refresh()
        self.edited.emit()

    @_check_types.do
    def _refresh(self) -> None:
        """
        Update the frame color, tooltip and check button.

        A value that does not fit the field is framed like a missing one and the
        reason is shown as the tooltip.
        """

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
