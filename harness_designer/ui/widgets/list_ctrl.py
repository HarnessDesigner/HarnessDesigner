# © 2025-2026 Kevin G. Schlosser

"""
A widget for managing a short list of values.

:class:`ListCtrl` is a compact scrollable list, one item per row, with:

* An inline edit bar, disabled until Add or Edit is active.
* A live preview in the list while an existing item is being edited.
* OK / Cancel to confirm or revert; signals for the user's edits are emitted
  only on OK and on Remove.
* Double-click on a row to edit it.
* A right-click menu: Add, Edit and Remove.
* Optional exact (case-sensitive) uniqueness of the values.
* Typed values through ``item_type``: signals carry ``int``, ``float`` or
  ``str``, not the raw text, and input is validated against the type before OK
  is enabled.
"""

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui
from ... import check_types as _check_types


class ListCtrl(QtWidgets.QWidget):
    """
    A list of values the user can add to, edit and remove from.

    Public attributes:

    * itemAdded: Signal (index, value).
    * itemRemoved: Signal (index, value).
    * itemChanged: Signal (index, new value, old value).
    """

    itemAdded: QtCore.SignalInstance = QtCore.Signal(int, object)
    itemRemoved: QtCore.SignalInstance = QtCore.Signal(int, object)
    itemChanged: QtCore.SignalInstance = QtCore.Signal(int, object, object)

    _MODE_NONE = "none"
    _MODE_ADD = "add"
    _MODE_EDIT = "edit"

    @_check_types.do
    def __init__(
        self,
        parent: QtWidgets.QWidget,
        items: list[str | float | int] | None = None,
        unique: bool = False,
        item_type: type[str | int | float] = str,
    ):
        """
        Build the list, the edit bar and the buttons and fill the list.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param items: Initial values, shown in sorted order; ``None`` for none.
        :type items: list[str | float | int] | None

        :param unique: ``True`` to refuse a value that is already in the list.
        :type unique: bool

        :param item_type: Type every value is converted to.
        :type item_type: type[str | int | float]
        """

        super().__init__(parent)

        self._item_type = item_type
        self._unique = unique
        self._mode = self._MODE_NONE
        self._edit_row = -1
        self._edit_original = ""

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        # --- Compact scrollable list ------------------------------------
        self._list = QtWidgets.QListWidget()
        self._list.setAlternatingRowColors(True)

        self._list.setSelectionMode(
            QtWidgets.QListWidget.SelectionMode.SingleSelection)

        self._list.setSortingEnabled(False)

        self._list.setContextMenuPolicy(
            QtCore.Qt.ContextMenuPolicy.CustomContextMenu)

        self._list.setSpacing(0)
        self._list.setUniformItemSizes(True)

        self._list.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,
                                 QtWidgets.QSizePolicy.Policy.Expanding)

        self._list.setMinimumHeight(80)
        root.addWidget(self._list, stretch=1)

        # --- Inline edit bar (disabled until Add / Edit activated) ------
        self._edit_bar = QtWidgets.QWidget()
        bar_layout = QtWidgets.QHBoxLayout(self._edit_bar)
        bar_layout.setContentsMargins(0, 0, 0, 0)
        bar_layout.setSpacing(4)

        self._line_edit = QtWidgets.QLineEdit()
        self._line_edit.setPlaceholderText("Enter value…")
        bar_layout.addWidget(self._line_edit)

        self._btn_ok = QtWidgets.QPushButton("OK")
        self._btn_cancel = QtWidgets.QPushButton("Cancel")
        self._btn_ok.setFixedWidth(56)
        self._btn_cancel.setFixedWidth(56)
        # Prevent these buttons from stealing Return keypresses that belong
        # to the parent dialog's default button.
        self._btn_ok.setAutoDefault(False)
        self._btn_ok.setDefault(False)
        self._btn_cancel.setAutoDefault(False)
        self._btn_cancel.setDefault(False)
        bar_layout.addWidget(self._btn_ok)
        bar_layout.addWidget(self._btn_cancel)

        self._edit_bar.setEnabled(False)
        root.addWidget(self._edit_bar)

        # --- Main button bar --------------------------------------------
        btn_bar = QtWidgets.QHBoxLayout()
        btn_bar.setSpacing(6)

        self._btn_add = QtWidgets.QPushButton("Add")
        self._btn_edit = QtWidgets.QPushButton("Edit")
        self._btn_remove = QtWidgets.QPushButton("Remove")
        self._btn_edit.setEnabled(False)
        self._btn_remove.setEnabled(False)

        btn_bar.addWidget(self._btn_add)
        btn_bar.addWidget(self._btn_edit)
        btn_bar.addStretch()
        btn_bar.addWidget(self._btn_remove)
        root.addLayout(btn_bar)

        self._btn_add.clicked.connect(self._enter_add_mode)
        self._btn_edit.clicked.connect(lambda: self._enter_edit_mode())
        self._btn_remove.clicked.connect(lambda: self._do_remove())

        self._btn_ok.clicked.connect(self._on_ok)
        self._btn_cancel.clicked.connect(self._on_cancel)
        self._line_edit.textChanged.connect(self._on_text_changed)

        self._list.itemSelectionChanged.connect(self._on_selection_changed)
        self._list.itemDoubleClicked.connect(
            lambda itm: self._enter_edit_mode(self._list.row(itm)))
        self._list.customContextMenuRequested.connect(self._show_context_menu)

        for item in sorted(items or []):
            self._list.addItem(str(item))

    @_check_types.do
    def _validate(self, value: str) -> tuple[bool, float | str | None]:
        """
        Convert a text to the item type.

        :param value: The text.
        :type value: str

        :returns: ``(True, converted value)``, or ``(False, None)`` when the text is
                  empty or cannot be converted.
        :rtype: tuple[bool, float | str | None]
        """

        if value == '':
            return False, None

        try:
            return True, self._item_type(value)

        except ValueError:
            return False, None

    @_check_types.do
    def _existing_values(self, exclude_row: int = -1) -> set[str]:
        """
        The texts of the items in the list.

        :param exclude_row: Row to leave out, ``-1`` for none.
        :type exclude_row: int

        :returns: The texts.
        :rtype: set[str]
        """

        return {
            self._list.item(i).text()
            for i in range(self._list.count())
            if i != exclude_row
        }

    @_check_types.do
    def _is_duplicate(self, text: str, exclude_row: int = -1) -> bool:
        """
        Whether a text is refused because the list must be unique.

        :param text: The text.
        :type text: str

        :param exclude_row: Row not to compare against, ``-1`` for none.
        :type exclude_row: int

        :returns: ``True`` when uniqueness is on and another row has the text.
        :rtype: bool
        """

        return self._unique and text in self._existing_values(exclude_row)

    @_check_types.do
    def _enter_add_mode(self) -> None:
        """
        Open the edit bar empty, ready for a new value.
        """

        self._mode = self._MODE_ADD
        self._edit_row = -1
        self._edit_original = ""
        self._list.clearSelection()
        self._line_edit.clear()
        self._line_edit.setStyleSheet("")
        self._edit_bar.setEnabled(True)
        self._line_edit.setFocus()
        self._set_main_buttons_enabled(False)
        self._btn_ok.setEnabled(False)

    @_check_types.do
    def _enter_edit_mode(self, row: int | None = None) -> None:
        """
        Open the edit bar on an existing item.

        :param row: Row to edit; ``None`` means the selected one. Nothing happens when
                    there is no such item.
        :type row: int | None
        """

        if row is None:
            sel = self._list.selectedItems()
            if not sel:
                return
            row = self._list.row(sel[0])

        item = self._list.item(row)
        if item is None:
            return

        self._mode = self._MODE_EDIT
        self._edit_row = row
        self._edit_original = item.text()

        self._line_edit.blockSignals(True)
        self._line_edit.setText(self._edit_original)
        self._line_edit.blockSignals(False)

        self._line_edit.setStyleSheet("")
        self._edit_bar.setEnabled(True)
        self._line_edit.setFocus()
        self._line_edit.selectAll()
        self._set_main_buttons_enabled(False)
        self._btn_ok.setEnabled(False)

    @_check_types.do
    def _exit_edit_mode(self) -> None:
        """
        Revert any live preview and disable the edit bar.
        """

        if self._mode == self._MODE_EDIT and self._edit_row >= 0:
            item = self._list.item(self._edit_row)
            if item:
                item.setText(self._edit_original)
                item.setForeground(QtGui.QColor("black"))

        self._mode = self._MODE_NONE
        self._edit_row = -1
        self._edit_original = ""
        self._edit_bar.setEnabled(False)
        self._line_edit.clear()
        self._line_edit.setStyleSheet("")
        self._set_main_buttons_enabled(True)
        self._on_selection_changed()

    @_check_types.do
    def _set_main_buttons_enabled(self, enabled: bool) -> None:
        """
        Enable or disable the Add button.

        When disabling, Edit and Remove are disabled too; they are enabled again by
        :meth:`_on_selection_changed`.

        :param enabled: ``True`` to enable Add.
        :type enabled: bool
        """

        self._btn_add.setEnabled(enabled)
        if not enabled:
            self._btn_edit.setEnabled(False)
            self._btn_remove.setEnabled(False)

    @_check_types.do
    def _on_text_changed(self, text: str) -> None:
        """
        Validate the typed text and preview it.

        Invalid or duplicate text is shown in red. In edit mode the item being edited
        shows the value as it would be committed. OK is enabled only for a valid,
        non-duplicate and changed value.

        :param text: The text in the edit bar.
        :type text: str
        """

        stripped = text.strip()
        is_valid_type, typed = self._validate(stripped)

        if self._mode == self._MODE_EDIT:
            exclude = self._edit_row
        else:
            exclude = -1

        is_duplicate = self._is_duplicate(stripped, exclude_row=exclude)
        is_unchanged = (self._mode == self._MODE_EDIT and
                        stripped == self._edit_original)

        is_ok = is_valid_type and not is_duplicate and not is_unchanged

        # Red text for duplicate or invalid type, normal otherwise
        if not is_valid_type or is_duplicate:
            self._line_edit.setStyleSheet("QLineEdit { color: red; }")
        else:
            self._line_edit.setStyleSheet("")

        # Live preview in the list while in edit mode.
        # Show the normalised display string (e.g. "10.0" not "10" for float)
        # so the preview matches what will actually be committed.
        if self._mode == self._MODE_EDIT and self._edit_row >= 0:
            item = self._list.item(self._edit_row)
            if item:
                if is_valid_type and stripped:
                    preview = str(typed)
                else:
                    preview = stripped if stripped else self._edit_original

                item.setText(preview)

                if is_duplicate or not is_valid_type:
                    item.setForeground(QtGui.QColor("red"))
                elif is_unchanged or not stripped:
                    item.setForeground(QtGui.QColor("gray"))
                else:
                    item.setForeground(QtGui.QColor("black"))

        self._btn_ok.setEnabled(is_ok)

    @_check_types.do
    def _on_ok(self) -> None:
        """
        Commit the value in the edit bar.

        A new value is appended and ``itemAdded`` is emitted; an edit emits
        ``itemChanged``. Does nothing while OK is disabled.
        """

        if not self._btn_ok.isEnabled():
            return

        stripped = self._line_edit.text().strip()
        _, typed_value = self._validate(stripped)

        # Normalise: cast to target type and back so "10" -> "10.0" for float
        display = str(typed_value)

        if self._mode == self._MODE_ADD:
            row = self._list.count()
            self._list.addItem(display)
            self._list.setCurrentRow(row)
            self._exit_edit_mode()
            self.itemAdded.emit(row, typed_value)

        elif self._mode == self._MODE_EDIT:
            row = self._edit_row
            _, old_typed = self._validate(self._edit_original)

            # leaving edit mode puts the "original" text back, which is now this one
            self._edit_original = display

            item = self._list.item(row)
            if item:
                item.setText(display)
                item.setForeground(QtGui.QColor("black"))

            self._exit_edit_mode()
            self.itemChanged.emit(row, typed_value, old_typed)

    @_check_types.do
    def _on_cancel(self) -> None:
        """
        Leave the add or edit mode without committing.
        """

        self._exit_edit_mode()

    @_check_types.do
    def _on_selection_changed(self) -> None:
        """
        Enable Edit and Remove only while an item is selected.

        Ignored while adding or editing.
        """

        if self._mode != self._MODE_NONE:
            return

        has_selection = bool(self._list.selectedItems())
        self._btn_edit.setEnabled(has_selection)
        self._btn_remove.setEnabled(has_selection)

    @_check_types.do
    def _do_remove(self, row: int | None = None) -> None:
        """
        Remove an item and emit ``itemRemoved``.

        :param row: Row to remove; ``None`` means the selected one.
        :type row: int | None
        """

        if row is None:
            sel = self._list.selectedItems()
            if not sel:
                return
            row = self._list.row(sel[0])

        if 0 <= row < self._list.count():
            item = self._list.takeItem(row)
            _, typed_value = self._validate(item.text())
            self.itemRemoved.emit(row, typed_value)

    @_check_types.do
    def _show_context_menu(self, pos: QtCore.QPoint) -> None:
        """
        Show the Add / Edit / Remove menu.

        Edit and Remove act on the item under the pointer and are disabled when there
        is none. No menu is shown while adding or editing.

        :param pos: Position of the request within the list.
        :type pos: :class:`~PySide6.QtCore.QPoint`
        """

        if self._mode != self._MODE_NONE:
            return

        item = self._list.itemAt(pos)
        has_item = item is not None

        menu = QtWidgets.QMenu(self)
        act_add = QtGui.QAction("Add",    self)
        act_edit = QtGui.QAction("Edit",   self)
        act_rem = QtGui.QAction("Remove", self)

        act_edit.setEnabled(has_item)
        act_rem.setEnabled(has_item)

        menu.addAction(act_add)
        menu.addAction(act_edit)
        menu.addSeparator()
        menu.addAction(act_rem)

        act_add.triggered.connect(self._enter_add_mode)
        act_edit.triggered.connect(
            lambda: self._enter_edit_mode(self._list.row(item)) if item else None)

        act_rem.triggered.connect(
            lambda: self._do_remove(self._list.row(item)) if item else None)

        menu.exec(self._list.mapToGlobal(pos))

    @property
    @_check_types.do
    def unique(self) -> bool:
        """
        Whether duplicate values are refused.

        :returns: ``True`` when values must be unique.
        :rtype: bool
        """

        return self._unique

    @unique.setter
    @_check_types.do
    def unique(self, value: bool) -> None:
        """
        Turn the uniqueness check on or off; existing items are not re-checked.

        :param value: ``True`` to refuse duplicates.
        :type value: bool
        """

        self._unique = value

    @property
    @_check_types.do
    def item_type(self) -> type:
        """
        The type the values are converted to.

        :returns: The type.
        :rtype: type
        """

        return self._item_type

    @_check_types.do
    def add_item(self, value: str | int | float) -> bool:
        """
        Append a value from code and emit ``itemAdded``.

        :param value: The value.
        :type value: str | int | float

        :returns: ``False`` when uniqueness blocks it.
        :rtype: bool
        """

        text = str(value)
        if self._is_duplicate(text):
            return False

        row = self._list.count()
        self._list.addItem(text)
        _, typed = self._validate(text)
        self.itemAdded.emit(row, typed)

        return True

    @_check_types.do
    def remove_item(self, index: int) -> None:
        """
        Remove an item from code and emit ``itemRemoved``.

        An index out of range is ignored.

        :param index: Row to remove.
        :type index: int
        """

        if 0 <= index < self._list.count():
            item = self._list.takeItem(index)
            _, typed = self._validate(item.text())
            self.itemRemoved.emit(index, typed)

    @_check_types.do
    def set_item(self, index: int, value: str | int | float) -> bool:
        """
        Replace an item from code and emit ``itemChanged``.

        :param index: Row to replace.
        :type index: int

        :param value: The new value.
        :type value: str | int | float

        :returns: ``False`` when there is no such row or uniqueness blocks the value.
        :rtype: bool
        """

        text = str(value)

        item = self._list.item(index)
        if item is None:
            return False

        if self._is_duplicate(text, exclude_row=index):
            return False

        _, old_typed = self._validate(item.text())
        _, new_typed = self._validate(text)
        item.setText(text)
        self.itemChanged.emit(index, new_typed, old_typed)

        return True

    @_check_types.do
    def GetValue(self) -> list[str | int | float]:
        """
        All the values, converted to the item type.

        :returns: The values in list order; texts that do not convert are left out.
        :rtype: list[str | int | float]
        """

        res = []

        for i in range(self._list.count()):
            value = self._validate(self._list.item(i).text())[1]
            if value is None:
                continue

            res.append(value)

        return res

    @_check_types.do
    def set_items(self, items: list[str | float | int]) -> None:
        """
        Replace every value without emitting signals.

        An add or edit in progress is abandoned, so it cannot land in the new list.

        :param items: The new values, shown in sorted order.
        :type items: list[str | float | int]
        """

        self._exit_edit_mode()
        self._list.clear()

        for item in sorted(items):
            self._list.addItem(str(item))

    @_check_types.do
    def clear(self) -> None:
        """
        Remove all items without emitting signals.
        """

        self._list.clear()

    @_check_types.do
    def count(self) -> int:
        """
        The number of items.

        :returns: Item count.
        :rtype: int
        """

        return self._list.count()
