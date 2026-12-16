# © 2025-2026 Kevin G. Schlosser

"""
A labelled drop-down list whose items are ticked on and off.
"""

from typing import Any

from PySide6 import QtCore, QtGui, QtWidgets

from ... import check_types as _check_types


class CheckChoiceItem(QtCore.QObject):
    """
    One item of a :class:`CheckChoiceCtrl`.

    Items are made by the control, with :meth:`CheckChoiceCtrl.add_item` or
    :meth:`CheckChoiceCtrl.add_items`. The label is set once, when the item is made. Each
    item can also carry anything the caller wants kept with it, the user data.

    Public attributes:

    * changed: Signal carrying this item, emitted when its ticked state changes, whether
               the user or code changed it. Connect to it to follow this one item.
    """

    changed: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, ctrl: "CheckChoiceCtrl", label: str, checked: bool, user_data: Any):
        """
        Make the item and its row for the control's list.

        :param ctrl: The control the item belongs to.
        :type ctrl: :class:`CheckChoiceCtrl`

        :param label: Text of the item.
        :type label: str

        :param checked: Whether the item starts ticked.
        :type checked: bool

        :param user_data: The item's user data.
        :type user_data: typing.Any
        """

        super().__init__(ctrl)

        self._ctrl = ctrl
        self._label = label
        self._checked = checked
        self._user_data = user_data

        # the row is not user-checkable: the control toggles the item itself
        self._row = QtGui.QStandardItem(label)
        self._row.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
        self._show_state()

    @_check_types.do
    def get_label(self) -> str:
        """
        The text of the item.

        :returns: The label.
        :rtype: str
        """

        return self._label

    @_check_types.do
    def get_user_data(self) -> Any:
        """
        What the caller attached to the item.

        :returns: The user data, ``None`` when none was given.
        :rtype: typing.Any
        """

        return self._user_data

    @_check_types.do
    def set_user_data(self, user_data: Any) -> None:
        """
        Attach something to the item. Nothing is shown or emitted for this.

        :param user_data: Anything, such as a database row or a flag constant.
        :type user_data: typing.Any
        """

        self._user_data = user_data

    @_check_types.do
    def get_checked(self) -> bool:
        """
        Whether the item is ticked.

        :returns: ``True`` if it is ticked.
        :rtype: bool
        """

        return self._checked

    @_check_types.do
    def set_checked(self, checked: bool) -> None:
        """
        Tick or untick the item.

        The control shows the new state, then :attr:`changed` and the control's
        ``itemChanged`` are emitted. Nothing happens when the state is already *checked*.
        An item that was removed from the control only emits :attr:`changed`.

        :param checked: The new state.
        :type checked: bool
        """

        if checked == self._checked:
            return

        self._checked = checked
        self._show_state()
        self.changed.emit(self)
        self._ctrl.item_state_changed(self)

    @_check_types.do
    def _show_state(self) -> None:
        """
        Put the ticked state on the item's row in the list.
        """

        if self._checked:
            state = QtCore.Qt.CheckState.Checked
        else:
            state = QtCore.Qt.CheckState.Unchecked

        self._row.setData(state, QtCore.Qt.ItemDataRole.CheckStateRole)

    @property
    def row(self) -> QtGui.QStandardItem:
        """
        The item's row, for the control's list model.

        :returns: The row.
        :rtype: :class:`~PySide6.QtGui.QStandardItem`
        """

        return self._row


class _CheckComboBox(QtWidgets.QComboBox):
    """
    A combo box whose list stays open while rows are ticked.

    The closed box shows the text it is given with :meth:`set_text`, not the current row.

    Public attributes:

    * rowClicked: Signal carrying the row number the user clicked, or pressed Space on.
    """

    rowClicked: QtCore.SignalInstance = QtCore.Signal(int)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Make an empty combo box.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        super().__init__(parent)

        self._text = ''
        self._widest_text = ''
        self._pressed_row = -1

        self.setModel(QtGui.QStandardItemModel(self))
        # the plain item delegate draws a tick box for every row
        self.setItemDelegate(QtWidgets.QStyledItemDelegate(self))

        # installed after the combo's own filters, so these see the events first
        self.view().installEventFilter(self)
        self.view().viewport().installEventFilter(self)

    @_check_types.do
    def set_text(self, text: str, widest_text: str) -> None:
        """
        Set what the closed box shows.

        :param text: Text to show.
        :type text: str

        :param widest_text: The longest text that can be shown, the box asks for room for it.
        :type widest_text: str
        """

        self._text = text

        if widest_text != self._widest_text:
            self._widest_text = widest_text
            self.updateGeometry()

        self.update()

    @_check_types.do
    def _size_for(self, text: str) -> QtCore.QSize:
        """
        The size of the box when it shows a text in full.

        :param text: The text.
        :type text: str

        :returns: The size.
        :rtype: :class:`~PySide6.QtCore.QSize`
        """

        option = QtWidgets.QStyleOptionComboBox()
        self.initStyleOption(option)

        metrics = self.fontMetrics()
        contents = QtCore.QSize(metrics.horizontalAdvance(text) + 12, metrics.height())

        return self.style().sizeFromContents(
            QtWidgets.QStyle.ContentsType.CT_ComboBox, option, contents, self)

    @_check_types.do
    def sizeHint(self) -> QtCore.QSize:
        """
        Room for the longest text the box can show.

        :returns: The size.
        :rtype: :class:`~PySide6.QtCore.QSize`
        """

        return self._size_for(self._widest_text)

    @_check_types.do
    def minimumSizeHint(self) -> QtCore.QSize:
        """
        The smallest useful size, a longer text is cut off with an ellipsis.

        :returns: The size.
        :rtype: :class:`~PySide6.QtCore.QSize`
        """

        return self._size_for('None…')

    @_check_types.do
    def _shown_text(self) -> str:
        """
        The text as it fits in the box.

        :returns: The text, cut off with an ellipsis when the box is too narrow.
        :rtype: str
        """

        option = QtWidgets.QStyleOptionComboBox()
        self.initStyleOption(option)

        field = self.style().subControlRect(
            QtWidgets.QStyle.ComplexControl.CC_ComboBox, option,
            QtWidgets.QStyle.SubControl.SC_ComboBoxEditField, self)

        return self.fontMetrics().elidedText(
            self._text, QtCore.Qt.TextElideMode.ElideRight, field.width() - 4)

    @_check_types.do
    def paintEvent(self, _: QtGui.QPaintEvent) -> None:
        """
        Draw the box with its own text.

        :param _: The paint event, not used.
        :type _: :class:`~PySide6.QtGui.QPaintEvent`
        """

        painter = QtWidgets.QStylePainter(self)
        option = QtWidgets.QStyleOptionComboBox()
        self.initStyleOption(option)
        option.currentText = self._shown_text()
        option.currentIcon = QtGui.QIcon()

        painter.drawComplexControl(QtWidgets.QStyle.ComplexControl.CC_ComboBox, option)
        painter.drawControl(QtWidgets.QStyle.ControlElement.CE_ComboBoxLabel, option)

    @_check_types.do
    def event(self, event: QtCore.QEvent) -> bool:
        """
        Show the whole text as the tooltip while it is cut off.

        :param event: The event.
        :type event: :class:`~PySide6.QtCore.QEvent`

        :returns: ``True`` if the event was handled.
        :rtype: bool
        """

        if event.type() == QtCore.QEvent.Type.ToolTip and self._shown_text() != self._text:
            QtWidgets.QToolTip.showText(event.globalPos(), self._text, self)
            return True

        return super().event(event)

    @_check_types.do
    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:
        """
        Leave the wheel to whatever is around the box.

        :param event: The wheel event.
        :type event: :class:`~PySide6.QtGui.QWheelEvent`
        """

        event.ignore()

    @_check_types.do
    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        """
        Turn clicks and Space in the open list into :attr:`rowClicked`, keeping it open.

        A click counts when it was pressed and released on the same row, so the release of
        the click that opened the list ticks nothing.

        :param watched: The list or its viewport.
        :type watched: :class:`~PySide6.QtCore.QObject`

        :param event: The event.
        :type event: :class:`~PySide6.QtCore.QEvent`

        :returns: ``True`` for an event used here.
        :rtype: bool
        """

        kind = event.type()

        if watched is self.view().viewport():
            if kind in (QtCore.QEvent.Type.MouseButtonPress, QtCore.QEvent.Type.MouseButtonDblClick):
                self._pressed_row = self.view().indexAt(event.position().toPoint()).row()

            elif kind == QtCore.QEvent.Type.MouseButtonRelease:
                row = self.view().indexAt(event.position().toPoint()).row()
                pressed_row, self._pressed_row = self._pressed_row, -1

                if row >= 0 and row == pressed_row:
                    self.rowClicked.emit(row)

                return True

        elif (watched is self.view() and kind == QtCore.QEvent.Type.KeyPress
                and event.key() == QtCore.Qt.Key.Key_Space):
            row = self.view().currentIndex().row()

            if row >= 0:
                self.rowClicked.emit(row)

            return True

        return super().eventFilter(watched, event)


class CheckChoiceCtrl(QtWidgets.QWidget):
    """
    Label and drop-down list whose items are ticked on and off.

    The open list has a tick box for every item and stays open while items are ticked.
    The closed control shows the labels of the ticked items in list order, or ``None``
    when nothing is ticked. Labels are unique.

    Public attributes:

    * itemChanged: Signal carrying a :class:`CheckChoiceItem`, emitted when that item's
                   ticked state changes, whether the user or code changed it.
    * st: The label.
    * ctrl: The combo box.
    """

    itemChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None, label: str = ''):
        """
        Make the control with no items.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param label: Text shown to the left of the drop-down, empty for none.
        :type label: str
        """

        super().__init__(parent)

        self._items = []

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.st = QtWidgets.QLabel(label, self)
        self.ctrl = _CheckComboBox(self)

        layout.addWidget(self.st, 0)
        layout.addWidget(self.ctrl, 1)
        self.st.setVisible(bool(label))

        self.ctrl.rowClicked.connect(self._on_row_clicked)
        self._show_text()

    @_check_types.do
    def add_item(self, label: str, checked: bool = False, user_data: Any = None) -> CheckChoiceItem:
        """
        Add an item to the end of the list.

        :param label: Text of the item.
        :type label: str

        :param checked: Whether the item starts ticked. No signal is emitted for this.
        :type checked: bool

        :param user_data: Anything to attach to the item.
        :type user_data: typing.Any

        :returns: The new item.
        :rtype: :class:`CheckChoiceItem`

        :raises ValueError: The control already has an item with this label.
        """

        return self.add_items([label], checked, [user_data])[0]

    @_check_types.do
    def add_items(self, labels: list[str] | tuple[str, ...], checked: bool = False,
                  user_data: list[Any] | tuple[Any, ...] | None = None) -> list[CheckChoiceItem]:
        """
        Add items to the end of the list.

        :param labels: Texts of the items.
        :type labels: list[str] | tuple[str, ...]

        :param checked: Whether the items start ticked. No signal is emitted for this.
        :type checked: bool

        :param user_data: What to attach to each label's item, in the same order; ``None``
            attaches nothing.
        :type user_data: list[typing.Any] | tuple[typing.Any, ...] | None

        :returns: The new items, in the order of *labels*.
        :rtype: list[:class:`CheckChoiceItem`]

        :raises ValueError: A label is given twice, or the control already has an item with
            it, or *user_data* does not have one value for each label. No item is added
            then.
        """

        if user_data is None:
            user_data = [None] * len(labels)

        if len(user_data) != len(labels):
            raise ValueError(f'{len(labels)} labels but {len(user_data)} user data values')

        used = {item.get_label() for item in self._items}

        for label in labels:
            if label in used:
                raise ValueError(f'there is already an item labelled {label!r}')

            used.add(label)

        items = []

        for label, value in zip(labels, user_data):
            item = CheckChoiceItem(self, label, checked, value)
            self._items.append(item)
            self.ctrl.model().appendRow(item.row)
            items.append(item)

        self._show_text()

        return items

    @_check_types.do
    def get_items(self) -> list[CheckChoiceItem]:
        """
        All the items.

        :returns: A new list of the items, in list order.
        :rtype: list[:class:`CheckChoiceItem`]
        """

        return list(self._items)

    @_check_types.do
    def get_checked_items(self) -> list[CheckChoiceItem]:
        """
        The ticked items.

        :returns: A new list of the ticked items, in list order.
        :rtype: list[:class:`CheckChoiceItem`]
        """

        return [item for item in self._items if item.get_checked()]

    @_check_types.do
    def remove_item(self, item: CheckChoiceItem) -> None:
        """
        Take an item out of the list. No signal is emitted.

        :param item: An item of this control.
        :type item: :class:`CheckChoiceItem`

        :raises ValueError: The item is not in this control.
        """

        row = self._items.index(item)
        del self._items[row]

        # the taken row belongs to the item again, and the item to whoever holds it
        self.ctrl.model().takeRow(row)
        item.setParent(None)

        self._show_text()

    @_check_types.do
    def clear(self) -> None:
        """
        Take every item out of the list. No signal is emitted.
        """

        for item in self.get_items():
            self.remove_item(item)

    @_check_types.do
    def item_state_changed(self, item: CheckChoiceItem) -> None:
        """
        Show the new ticked state of an item and emit ``itemChanged``.

        Called by the item; use :meth:`CheckChoiceItem.set_checked` to change a state.

        :param item: The item whose state changed.
        :type item: :class:`CheckChoiceItem`
        """

        # a removed item still points here
        if item not in self._items:
            return

        self._show_text()
        self.itemChanged.emit(item)

    @_check_types.do
    def _on_row_clicked(self, row: int) -> None:
        """
        Toggle the item the user clicked.

        :param row: Row of the item.
        :type row: int
        """

        item = self._items[row]
        item.set_checked(not item.get_checked())

    @_check_types.do
    def _show_text(self) -> None:
        """
        Write the ticked labels in the closed control.
        """

        text = ', '.join(item.get_label() for item in self.get_checked_items())
        widest_text = ', '.join(item.get_label() for item in self._items)

        if not text:
            text = 'None'

        if len(widest_text) < len('None'):
            widest_text = 'None'

        self.ctrl.set_text(text, widest_text)
