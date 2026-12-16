# © 2025-2026 Kevin G. Schlosser

"""
The tree of a housing's cavities and their compatible terminals.

The root holds one item per cavity, in the housing's order, and each cavity holds
one item per terminal part number.  A cavity row reads ``name (W, H)``; the size
is only painted, the item's text stays the bare name, so that is what the in
place editor shows.

The tree touches no database.  It works on the *entries* it is given (one per
cavity, see :class:`~.cavity_panel.CavityEntry`) and asks its *host*
(:class:`~.cavity_panel.CavityPanel`) for everything that needs the catalog or
the user.
"""

from typing import TYPE_CHECKING

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from .... import check_types as _check_types


if TYPE_CHECKING:
    from . import cavity_panel as _cavity_panel


ROOT_ITEM = int(QtWidgets.QTreeWidgetItem.ItemType.UserType) + 1
CAVITY_ITEM = ROOT_ITEM + 1
TERMINAL_ITEM = ROOT_ITEM + 2

# item data holding the "(W, H)" painted after a cavity's name
SIZE_ROLE = int(QtCore.Qt.ItemDataRole.UserRole) + 1

_MIME_TYPE = 'application/x-harness-designer-cavity-items'


@_check_types.do
def merge_part_numbers(existing: list[str], new: list[str]) -> list[str]:
    """
    Add part numbers to a list, skipping the ones it already has.

    Part numbers are compared ignoring case.

    :param existing: The list being added to.  It is not changed.
    :type existing: list[str]

    :param new: The part numbers to add.
    :type new: list[str]

    :returns: *existing* followed by the part numbers of *new* it did not have.
    :rtype: list[str]
    """

    merged = list(existing)
    seen = {part_number.upper() for part_number in merged}

    for part_number in new:
        if part_number and part_number.upper() not in seen:
            seen.add(part_number.upper())
            merged.append(part_number)

    return merged


class CavityItem(QtWidgets.QTreeWidgetItem):
    """
    The row of one cavity.

    * entry: The :class:`~.cavity_panel.CavityEntry` shown by the row.
    """

    @_check_types.do
    def __init__(self, entry: "_cavity_panel.CavityEntry"):
        """
        Create the row.

        :param entry: Cavity shown by the row.
        :type entry: :class:`~.cavity_panel.CavityEntry`
        """

        super().__init__(CAVITY_ITEM)
        self.entry = entry

        self.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled |
                      QtCore.Qt.ItemFlag.ItemIsSelectable |
                      QtCore.Qt.ItemFlag.ItemIsEditable |
                      QtCore.Qt.ItemFlag.ItemIsDragEnabled |
                      QtCore.Qt.ItemFlag.ItemIsDropEnabled)


class TerminalItem(QtWidgets.QTreeWidgetItem):
    """
    The row of one compatible terminal; its text is the part number.
    """

    @_check_types.do
    def __init__(self, part_number: str):
        """
        Create the row.

        :param part_number: Part number of the terminal.
        :type part_number: str
        """

        super().__init__(TERMINAL_ITEM)
        self.setText(0, part_number)

        self.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled |
                      QtCore.Qt.ItemFlag.ItemIsSelectable |
                      QtCore.Qt.ItemFlag.ItemIsEditable |
                      QtCore.Qt.ItemFlag.ItemIsDragEnabled)


class _DeferredRename:
    """
    A finished in place edit, applied once the editor is gone.

    Renaming a terminal can open a message box, which must not happen while Qt is
    still closing the editor.
    """

    @_check_types.do
    def __init__(self, tree: "CavityTree", index: QtCore.QPersistentModelIndex, text: str):
        """
        Remember the edit.

        :param tree: The tree that was edited.
        :type tree: :class:`CavityTree`

        :param index: The edited row.
        :type index: QtCore.QPersistentModelIndex

        :param text: Text the editor was left with.
        :type text: str
        """

        self.tree = tree
        self.index = index
        self.text = text

    @_check_types.do
    def __call__(self) -> None:
        """
        Apply the edit, unless the row has gone in the meantime.
        """

        if not self.index.isValid():
            return

        index = self.tree.model().index(self.index.row(), self.index.column(), self.index.parent())
        self.tree.commit_rename(self.tree.itemFromIndex(index), self.text)


class _CavityDelegate(QtWidgets.QStyledItemDelegate):
    """
    Paints a cavity's size after its name and hands finished edits to the tree.
    """

    @_check_types.do
    def __init__(self, tree: "CavityTree"):
        """
        :param tree: The tree the delegate draws.
        :type tree: :class:`CavityTree`
        """

        super().__init__(tree)
        self.tree = tree

    @_check_types.do
    def initStyleOption(self, option: QtWidgets.QStyleOptionViewItem, index: QtCore.QModelIndex) -> None:
        """
        Append the size to the painted text.

        :param option: Style option being filled.
        :type option: QtWidgets.QStyleOptionViewItem

        :param index: Row being painted.
        :type index: QtCore.QModelIndex
        """

        super().initStyleOption(option, index)

        size = index.data(SIZE_ROLE)

        if size:
            option.text = f'{option.text} {size}'

    @_check_types.do
    def setModelData(self, editor: QtWidgets.QWidget, model: QtCore.QAbstractItemModel,  # NOQA
                     index: QtCore.QModelIndex) -> None:
        """
        Pass the edited text to the tree instead of writing it into the model.

        :param editor: The line edit.
        :type editor: QtWidgets.QWidget

        :param model: Model of the tree, not used.
        :type model: QtCore.QAbstractItemModel

        :param index: Row that was edited.
        :type index: QtCore.QModelIndex
        """

        rename = _DeferredRename(self.tree, QtCore.QPersistentModelIndex(index), editor.text())
        QtCore.QTimer.singleShot(0, rename)


class CavityTree(QtWidgets.QTreeWidget):
    """
    Cavities and their compatible terminals.

    Cavities are renamed, reordered by dragging and deleted here.  Terminals are
    added, renamed, deleted, copied and pasted, and dragged onto other cavities:
    a drag copies, a drag with Shift held moves.  A part number is never in one
    cavity twice; whatever would repeat one is skipped.

    * host: The :class:`~.cavity_panel.CavityPanel` owning the tree.
    * root: The item holding the cavities.
    """

    @_check_types.do
    def __init__(self, host: "_cavity_panel.CavityPanel", title: str):
        """
        Create the tree with its root and no cavities.

        :param host: Owning cavity panel, also the parent widget.
        :type host: :class:`~.cavity_panel.CavityPanel`

        :param title: Text of the root item.
        :type title: str
        """

        super().__init__(host)
        self.host = host
        self._clipboard: list[str] = []
        self._dragged: list[QtWidgets.QTreeWidgetItem] = []

        self.setColumnCount(1)
        self.setHeaderHidden(True)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.DragDrop)
        self.setDropIndicatorShown(True)
        self.setItemDelegate(_CavityDelegate(self))
        self.setToolTip('Right click an item for its actions.\n'
                        'Drag a cavity to move it. Drag a terminal onto another\n'
                        'cavity to copy it there, hold Shift to move it.')

        self.root = QtWidgets.QTreeWidgetItem(ROOT_ITEM)
        self.root.setText(0, title)
        self.root.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled |
                           QtCore.Qt.ItemFlag.ItemIsSelectable |
                           QtCore.Qt.ItemFlag.ItemIsDropEnabled)

        self.addTopLevelItem(self.root)
        self.root.setExpanded(True)

        self.currentItemChanged.connect(self._on_current_item_changed)

    # ── cavities ──────────────────────────────────────────────────────────────

    @_check_types.do
    def cavity_items(self) -> list[CavityItem]:
        """
        The cavity rows in their displayed order.

        :returns: The rows.
        :rtype: list[:class:`CavityItem`]
        """

        return [self.root.child(i) for i in range(self.root.childCount())]

    @_check_types.do
    def item_of(self, entry: "_cavity_panel.CavityEntry") -> CavityItem | None:
        """
        Find the row of a cavity.

        :param entry: Cavity to find.
        :type entry: :class:`~.cavity_panel.CavityEntry`

        :returns: The row, or ``None``.
        :rtype: :class:`CavityItem` | None
        """

        for item in self.cavity_items():
            if item.entry is entry:
                return item

        return None

    @_check_types.do
    def add_cavity(self, entry: "_cavity_panel.CavityEntry") -> None:
        """
        Add a cavity and its terminals to the end of the list.

        :param entry: Cavity to add.
        :type entry: :class:`~.cavity_panel.CavityEntry`
        """

        item = CavityItem(entry)
        self.root.addChild(item)
        self.refresh_cavity(entry)
        self.root.setExpanded(True)

    @_check_types.do
    def refresh_cavity(self, entry: "_cavity_panel.CavityEntry") -> None:
        """
        Show a cavity's current name, size and terminals.

        :param entry: Cavity to refresh.
        :type entry: :class:`~.cavity_panel.CavityEntry`
        """

        item = self.item_of(entry)

        if item is None:
            return

        item.setText(0, entry.name)
        item.setData(0, SIZE_ROLE, entry.size_label())
        self._load_terminals(item)

    @_check_types.do
    def _load_terminals(self, item: CavityItem) -> None:
        """
        Rebuild the terminal rows of a cavity, if they are out of date.

        :param item: The cavity row.
        :type item: :class:`CavityItem`
        """

        part_numbers = item.entry.part_numbers()
        shown = [item.child(i).text(0) for i in range(item.childCount())]

        if shown == part_numbers:
            return

        current = self.currentItem()
        kept = None

        if current is not None and current.parent() is item:
            kept = current.text(0)
            self.setCurrentItem(item)

        item.takeChildren()

        for part_number in part_numbers:
            item.addChild(TerminalItem(part_number))

        if kept in part_numbers:
            self.setCurrentItem(item.child(part_numbers.index(kept)))

    @staticmethod
    @_check_types.do
    def cavity_of(item: QtWidgets.QTreeWidgetItem | None) -> CavityItem | None:
        """
        The cavity row an item is, or belongs to.

        :param item: Any row, or ``None``.
        :type item: QtWidgets.QTreeWidgetItem | None

        :returns: The cavity row; ``None`` for the root and for no item.
        :rtype: :class:`CavityItem` | None
        """

        if item is None or item.type() == ROOT_ITEM:
            return None

        if item.type() == TERMINAL_ITEM:
            return item.parent()

        return item

    @_check_types.do
    def _on_current_item_changed(self, current: QtWidgets.QTreeWidgetItem | None,
                                 _: QtWidgets.QTreeWidgetItem | None) -> None:
        """
        Tell the host which cavity is the current one.

        :param current: The new current row.
        :type current: QtWidgets.QTreeWidgetItem | None

        :param _: The previous one, not used.
        :type _: QtWidgets.QTreeWidgetItem | None
        """

        item = self.cavity_of(current)

        if item is None:
            self.host.entry_selected(None)
        else:
            self.host.entry_selected(item.entry)

    # ── terminals ─────────────────────────────────────────────────────────────

    @_check_types.do
    def _changed(self, item: CavityItem) -> None:
        """
        Redraw a cavity's terminals after its list changed.

        :param item: The cavity row.
        :type item: :class:`CavityItem`
        """

        self._load_terminals(item)
        self.host.terminals_changed(item.entry)

    @_check_types.do
    def missing_in(self, item: CavityItem, part_numbers: list[str]) -> list[str]:
        """
        The part numbers a cavity does not have yet.

        :param item: The cavity row.
        :type item: :class:`CavityItem`

        :param part_numbers: Part numbers to look for.
        :type part_numbers: list[str]

        :returns: Those that could be added to the cavity.
        :rtype: list[str]
        """

        existing = item.entry.part_numbers()

        return merge_part_numbers(existing, part_numbers)[len(existing):]

    @_check_types.do
    def add_terminals(self, item: CavityItem, part_numbers: list[str],
                      expand: bool = True) -> None:
        """
        Add terminals to a cavity, skipping the ones it already has.

        :param item: The cavity row.
        :type item: :class:`CavityItem`

        :param part_numbers: Terminals to add.
        :type part_numbers: list[str]

        :param expand: Whether to open the cavity so the terminals show.
        :type expand: bool
        """

        if not item.entry.add_part_numbers(part_numbers):
            return

        self._changed(item)

        if expand:
            item.setExpanded(True)

    @_check_types.do
    def remove_terminals(self, item: CavityItem, part_numbers: list[str]) -> None:
        """
        Remove terminals from a cavity.

        :param item: The cavity row.
        :type item: :class:`CavityItem`

        :param part_numbers: Terminals to remove.
        :type part_numbers: list[str]
        """

        existing = item.entry.part_numbers()
        remaining = [part_number for part_number in existing if part_number not in part_numbers]

        if len(remaining) == len(existing):
            return

        item.entry.set_part_numbers(remaining)
        self._changed(item)

    @_check_types.do
    def selected_terminal_items(self) -> list[TerminalItem]:
        """
        The selected terminal rows, in their displayed order.

        :returns: The rows.
        :rtype: list[:class:`TerminalItem`]
        """

        res = []

        for cavity in self.cavity_items():
            for i in range(cavity.childCount()):
                terminal = cavity.child(i)

                if terminal.isSelected():
                    res.append(terminal)

        return res

    @_check_types.do
    def delete_terminals(self, items: list[TerminalItem]) -> None:
        """
        Remove terminal rows from their cavities.

        :param items: The rows.
        :type items: list[:class:`TerminalItem`]
        """

        # the rows are destroyed as their cavity is redrawn, so read them all first
        doomed: list[tuple[CavityItem, list[str]]] = []

        for cavity in self.cavity_items():
            part_numbers = [item.text(0) for item in items if item.parent() is cavity]

            if part_numbers:
                doomed.append((cavity, part_numbers))

        for cavity, part_numbers in doomed:
            self.remove_terminals(cavity, part_numbers)

    @_check_types.do
    def delete_all_terminals(self, items: list[CavityItem]) -> None:
        """
        Remove every terminal of the cavities.

        :param items: The cavity rows.
        :type items: list[:class:`CavityItem`]
        """

        for item in items:
            self.remove_terminals(item, item.entry.part_numbers())

    @_check_types.do
    def apply_to_same_size(self, source: CavityItem) -> None:
        """
        Add a cavity's terminals to every other cavity of the same size.

        :param source: Cavity whose terminals are copied.
        :type source: :class:`CavityItem`
        """

        part_numbers = source.entry.part_numbers()

        for item in self._same_size(source):
            self.add_terminals(item, part_numbers, expand=False)

    @_check_types.do
    def _same_size(self, source: CavityItem) -> list[CavityItem]:
        """
        The other cavities of the same shape and size.

        :param source: Cavity to compare with.
        :type source: :class:`CavityItem`

        :returns: The cavity rows.
        :rtype: list[:class:`CavityItem`]
        """

        key = source.entry.size_key()

        return [item for item in self.cavity_items() if item is not source and item.entry.size_key() == key]

    # ── clipboard ─────────────────────────────────────────────────────────────

    @_check_types.do
    def copy(self) -> None:
        """
        Remember the part numbers of the selected terminals for pasting.

        Nothing changes if no terminal is selected.
        """

        part_numbers = [item.text(0) for item in self.selected_terminal_items()]

        if part_numbers:
            self._clipboard = merge_part_numbers([], part_numbers)

    @_check_types.do
    def paste_targets(self, item: QtWidgets.QTreeWidgetItem | None) -> list[CavityItem]:
        """
        The cavities a paste on a row goes to.

        That is every cavity with something selected when the row is part of the
        selection, and only the row's own cavity otherwise.

        :param item: Row the paste was asked for.
        :type item: QtWidgets.QTreeWidgetItem | None

        :returns: The cavity rows.
        :rtype: list[:class:`CavityItem`]
        """

        own = self.cavity_of(item)

        if own is None:
            return []

        if not item.isSelected():
            return [own]

        selected = [self.cavity_of(selected_item) for selected_item in self.selectedItems()]

        return [cavity for cavity in self.cavity_items() if cavity in selected]

    @_check_types.do
    def can_paste(self, items: list[CavityItem]) -> bool:
        """
        Whether pasting would add anything.

        :param items: The cavity rows to paste into.
        :type items: list[:class:`CavityItem`]

        :returns: ``True`` when one of them lacks a copied part number.
        :rtype: bool
        """

        return any(self.missing_in(item, self._clipboard) for item in items)

    @_check_types.do
    def paste(self, items: list[CavityItem]) -> None:
        """
        Add the copied terminals to cavities.

        :param items: The cavity rows.
        :type items: list[:class:`CavityItem`]
        """

        for item in items:
            self.add_terminals(item, self._clipboard)

    # ── renaming ──────────────────────────────────────────────────────────────

    @_check_types.do
    def commit_rename(self, item: QtWidgets.QTreeWidgetItem, text: str) -> None:
        """
        Apply a finished in place edit.

        A blank value is ignored.  A new part number is checked like an added one,
        and is dropped when the cavity already has it.

        :param item: The edited row.
        :type item: QtWidgets.QTreeWidgetItem

        :param text: Text the editor was left with.
        :type text: str
        """

        text = text.strip()

        if not text or text == item.text(0):
            return

        if item.type() == CAVITY_ITEM:
            item.entry.name = text
            item.setText(0, text)
            return

        cavity = item.parent()
        old = item.text(0)
        part_number = self.host.resolve_part_number(text)

        if part_number is None or part_number == old:
            return

        part_numbers = cavity.entry.part_numbers()

        if old not in part_numbers:
            return

        if part_number.upper() != old.upper() and not self.missing_in(cavity, [part_number]):
            return

        row = part_numbers.index(old)
        part_numbers[row] = part_number
        cavity.entry.set_part_numbers(part_numbers)
        self._changed(cavity)
        self.setCurrentItem(cavity.child(row))

    # ── menu ──────────────────────────────────────────────────────────────────

    @_check_types.do
    def menu_entries(self, item: QtWidgets.QTreeWidgetItem) -> list[tuple[str, str, bool] | None]:
        """
        The context menu of a row.

        :param item: The row.
        :type item: QtWidgets.QTreeWidgetItem

        :returns: ``(action, label, enabled)`` per menu item, ``None`` for a
                  separator.
        :rtype: list[tuple[str, str, bool] | None]
        """

        if item.type() == ROOT_ITEM:
            has_terminals = any(cavity.entry.part_numbers() for cavity in self.cavity_items())

            return [('delete_everywhere', 'Delete All Terminals in All Cavities', has_terminals)]

        paste = ('paste', 'Paste', self.can_paste(self.paste_targets(item)))

        if item.type() == TERMINAL_ITEM:
            if item.isSelected() and len(self.selected_terminal_items()) > 1:
                delete_label = 'Delete Terminals'
            else:
                delete_label = 'Delete Terminal'

            return [
                ('rename', 'Change Part Number', True),
                None,
                ('copy', 'Copy', True),
                paste,
                None,
                ('delete', delete_label, True)
            ]

        part_numbers = item.entry.part_numbers()
        can_apply = any(self.missing_in(other, part_numbers) for other in self._same_size(item))

        return [
            ('rename', 'Change Name', True),
            None,
            ('add', 'Add Compat Terminals...', True),
            ('add_housing', 'Add All Housing Compat Terminals', bool(self.host.housing_part_numbers())),
            ('apply', 'Apply Terminals to Same Size Cavities', can_apply),
            None,
            paste,
            ('delete_all', 'Delete All Terminals', bool(part_numbers)),
            None,
            ('delete_cavity', 'Delete Cavity', True)
        ]

    @_check_types.do
    def run_action(self, action: str, item: QtWidgets.QTreeWidgetItem) -> None:
        """
        Do what a context menu item says.

        :param action: Action name from :meth:`menu_entries`.
        :type action: str

        :param item: Row the menu was opened on.
        :type item: QtWidgets.QTreeWidgetItem
        """

        if action == 'rename':
            self.editItem(item, 0)
        elif action == 'add':
            part_number = self.host.ask_part_number()

            if part_number is not None:
                self.add_terminals(item, [part_number])

        elif action == 'add_housing':
            self.add_terminals(item, self.host.housing_part_numbers())
        elif action == 'apply':
            self.apply_to_same_size(item)
        elif action == 'copy':
            if item.isSelected():
                self.copy()
            else:
                self._clipboard = [item.text(0)]

        elif action == 'paste':
            self.paste(self.paste_targets(item))
        elif action == 'delete':
            if item.isSelected():
                self.delete_terminals(self.selected_terminal_items())
            else:
                self.delete_terminals([item])

        elif action == 'delete_all':
            self.delete_all_terminals([item])
        elif action == 'delete_everywhere':
            if self.host.confirm_delete_all():
                self.delete_all_terminals(self.cavity_items())

        elif action == 'delete_cavity':
            self.root.removeChild(item)
            self.host.delete_entry(item.entry, [cavity.entry for cavity in self.cavity_items()])

    @_check_types.do
    def contextMenuEvent(self, event: QtGui.QContextMenuEvent) -> None:
        """
        Show the menu of the row under the pointer, or of the current row when
        the menu key was used.

        :param event: The context menu event.
        :type event: QtGui.QContextMenuEvent
        """

        if event.reason() == QtGui.QContextMenuEvent.Reason.Keyboard:
            item = self.currentItem()
        else:
            item = self.itemAt(event.pos())

        if item is None:
            return

        menu = QtWidgets.QMenu(self)
        actions = {}

        for entry in self.menu_entries(item):
            if entry is None:
                menu.addSeparator()
                continue

            name, label, enabled = entry
            action = menu.addAction(label)
            action.setEnabled(enabled)
            actions[action] = name

        chosen = menu.exec(event.globalPos())
        menu.deleteLater()

        if chosen is not None:
            self.run_action(actions[chosen], item)

    # ── keyboard ──────────────────────────────────────────────────────────────

    @_check_types.do
    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        """
        F2 renames, Delete removes the selected terminals, and copy and paste
        work as usual.

        Enter is taken here so that it does not press the dialog's OK button.

        :param event: Key event.
        :type event: QtGui.QKeyEvent
        """

        item = self.currentItem()

        if event.key() in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
            event.accept()
        elif event.key() == QtCore.Qt.Key.Key_F2:
            if item is not None and item.type() != ROOT_ITEM:
                self.editItem(item, 0)

        elif event.key() == QtCore.Qt.Key.Key_Delete:
            self.delete_terminals(self.selected_terminal_items())
        elif event.matches(QtGui.QKeySequence.StandardKey.Copy):
            self.copy()
        elif event.matches(QtGui.QKeySequence.StandardKey.Paste):
            self.paste(self.paste_targets(item))
        else:
            super().keyPressEvent(event)

    # ── drag and drop ─────────────────────────────────────────────────────────

    @_check_types.do
    def mimeTypes(self) -> list[str]:
        """
        The only thing that can be dragged over the tree is its own rows.

        :returns: The private mime type.
        :rtype: list[str]
        """

        return [_MIME_TYPE]

    @_check_types.do
    def startDrag(self, _: QtCore.Qt.DropAction) -> None:
        """
        Drag the selected rows of the kind that was grabbed.

        Qt is not left to do this because it would remove the dragged rows itself.

        :param _: Actions the model supports, not used.
        :type _: QtCore.Qt.DropAction
        """

        current = self.currentItem()

        if current is None or current.type() == ROOT_ITEM:
            return

        if current.type() == CAVITY_ITEM:
            self._dragged = [item for item in self.cavity_items() if item.isSelected()]
        else:
            self._dragged = self.selected_terminal_items()

        if not self._dragged:
            return

        data = QtCore.QMimeData()
        data.setData(_MIME_TYPE, QtCore.QByteArray(b'1'))

        drag = QtGui.QDrag(self)
        drag.setMimeData(data)
        drag.exec(QtCore.Qt.DropAction.CopyAction | QtCore.Qt.DropAction.MoveAction,
                  QtCore.Qt.DropAction.CopyAction)

        self._dragged = []

    @_check_types.do
    def can_drop(self, dragged: list[QtWidgets.QTreeWidgetItem],
                 target: QtWidgets.QTreeWidgetItem | None) -> bool:
        """
        Whether dropping rows on a row would do something.

        Cavities can go anywhere but onto themselves.  Terminals go to a cavity
        that lacks at least one of them, or to a new place within their own
        cavity.

        :param dragged: Rows being dragged, all of one kind.
        :type dragged: list[QtWidgets.QTreeWidgetItem]

        :param target: Row under the pointer, ``None`` below the last one.
        :type target: QtWidgets.QTreeWidgetItem | None

        :returns: ``True`` when the drop is allowed.
        :rtype: bool
        """

        if not dragged:
            return False

        cavity = self.cavity_of(target)

        if dragged[0].type() == CAVITY_ITEM:
            return cavity is None or cavity not in dragged

        if cavity is None:
            return False

        foreign = [item.text(0) for item in dragged if item.parent() is not cavity]

        if not foreign:
            return target.type() == TERMINAL_ITEM and target not in dragged

        return bool(self.missing_in(cavity, foreign))

    @_check_types.do
    def drop_items(self, dragged: list[QtWidgets.QTreeWidgetItem],
                   target: QtWidgets.QTreeWidgetItem | None, after: bool, move: bool) -> None:
        """
        Carry out a drop that :meth:`can_drop` allows.

        :param dragged: Rows being dragged, all of one kind.
        :type dragged: list[QtWidgets.QTreeWidgetItem]

        :param target: Row under the pointer, ``None`` below the last one.
        :type target: QtWidgets.QTreeWidgetItem | None

        :param after: Whether the pointer is in the lower half of *target*.
        :type after: bool

        :param move: Whether terminals leave the cavities they come from.
        :type move: bool
        """

        if dragged[0].type() == CAVITY_ITEM:
            self._move_cavities(dragged, target, after)
        else:
            self._drop_terminals(dragged, target, after, move)

    @_check_types.do
    def _move_cavities(self, dragged: list[CavityItem],
                       target: QtWidgets.QTreeWidgetItem | None, after: bool) -> None:
        """
        Put cavities at a new place in the order.

        :param dragged: Cavity rows being moved.
        :type dragged: list[:class:`CavityItem`]

        :param target: Row they are dropped on, ``None`` for the end.
        :type target: QtWidgets.QTreeWidgetItem | None

        :param after: Whether they go after *target*.
        :type after: bool
        """

        order = self.cavity_items()
        moving = [item for item in order if item in dragged]
        rest = [item for item in order if item not in dragged]

        if target is None:
            row = len(rest)
        elif target is self.root:
            row = 0
        else:
            row = rest.index(self.cavity_of(target))

            # below a terminal of a cavity is below that cavity
            if after or target.type() == TERMINAL_ITEM:
                row += 1

        new_order = rest[:row] + moving + rest[row:]

        if new_order == order:
            return

        expanded = [item for item in order if item.isExpanded()]

        self.blockSignals(True)
        self.root.takeChildren()
        self.root.addChildren(new_order)

        for item in expanded:
            item.setExpanded(True)

        self.clearSelection()
        self.setCurrentItem(moving[0])

        for item in moving:
            item.setSelected(True)

        self.blockSignals(False)

        self.host.entries_reordered([item.entry for item in new_order])
        self.host.entry_selected(moving[0].entry)

    @_check_types.do
    def _drop_terminals(self, dragged: list[TerminalItem],
                        target: QtWidgets.QTreeWidgetItem, after: bool, move: bool) -> None:
        """
        Copy or move terminals to a cavity, or reorder them within their own.

        :param dragged: Terminal rows being dragged.
        :type dragged: list[:class:`TerminalItem`]

        :param target: A cavity, or a terminal of it.
        :type target: QtWidgets.QTreeWidgetItem

        :param after: Whether the pointer is in the lower half of *target*.
        :type after: bool

        :param move: Whether they leave the cavities they come from.
        :type move: bool
        """

        cavity = self.cavity_of(target)
        foreign = [item for item in dragged if item.parent() is not cavity]

        if not foreign:
            moving = [item.text(0) for item in dragged]
            rest = [part_number for part_number in cavity.entry.part_numbers()
                    if part_number not in moving]

            row = rest.index(target.text(0))

            if after:
                row += 1

            cavity.entry.set_part_numbers(rest[:row] + moving + rest[row:])
            self._changed(cavity)
            return

        # read the rows before any cavity is redrawn
        sources: list[tuple[CavityItem, list[str]]] = []

        for source in self.cavity_items():
            part_numbers = [item.text(0) for item in foreign if item.parent() is source]

            if part_numbers:
                sources.append((source, part_numbers))

        added = self.missing_in(cavity, [item.text(0) for item in foreign])
        self.add_terminals(cavity, added)

        if not move:
            return

        # only what arrived leaves its source, a skipped duplicate stays where it was
        arrived = {part_number.upper() for part_number in added}

        for source, part_numbers in sources:
            self.remove_terminals(source, [part_number for part_number in part_numbers
                                           if part_number.upper() in arrived])

    @_check_types.do
    def dragEnterEvent(self, event: QtGui.QDragEnterEvent) -> None:
        """
        Accept only drags of this tree's own rows.

        :param event: Drag event.
        :type event: QtGui.QDragEnterEvent
        """

        super().dragEnterEvent(event)

        if event.source() is not self:
            event.ignore()

    @_check_types.do
    def dragMoveEvent(self, event: QtGui.QDragMoveEvent) -> None:
        """
        Show whether a drop is allowed where the pointer is.

        :param event: Drag event.
        :type event: QtGui.QDragMoveEvent
        """

        # scrolls the view and draws the drop indicator
        super().dragMoveEvent(event)

        if event.source() is not self or not self.can_drop(self._dragged, self.itemAt(event.position().toPoint())):
            event.ignore()
            return

        event.setDropAction(self._drop_action(event))
        event.accept()

    @_check_types.do
    def _drop_action(self, event: QtGui.QDropEvent) -> QtCore.Qt.DropAction:
        """
        Whether the drag in progress moves or copies.

        :param event: Drag or drop event.
        :type event: QtGui.QDropEvent

        :returns: Move for cavities, and for terminals with Shift held.
        :rtype: QtCore.Qt.DropAction
        """

        if (self._dragged[0].type() == CAVITY_ITEM or
                event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier):
            return QtCore.Qt.DropAction.MoveAction

        return QtCore.Qt.DropAction.CopyAction

    @_check_types.do
    def dropEvent(self, event: QtGui.QDropEvent) -> None:
        """
        Carry out the drop.

        :param event: Drop event.
        :type event: QtGui.QDropEvent
        """

        pos = event.position().toPoint()
        target = self.itemAt(pos)

        if event.source() is self and self.can_drop(self._dragged, target):
            action = self._drop_action(event)
            after = target is None or pos.y() > self.visualItemRect(target).center().y()

            self.drop_items(self._dragged, target, after, action == QtCore.Qt.DropAction.MoveAction)

            event.setDropAction(action)
            event.accept()
        else:
            event.ignore()

        # the base class is not called, so end its drag state here
        self.stopAutoScroll()
        self.setState(QtWidgets.QAbstractItemView.State.NoState)
        self.viewport().update()
