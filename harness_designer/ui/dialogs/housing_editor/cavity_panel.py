# © 2025-2026 Kevin G. Schlosser

"""
The "Cavities" page of the housing editor dialog.

:class:`CavityPanel` lists the housing's cavities and their compatible terminals
in a :class:`~.cavity_tree.CavityTree`, and edits the shape of the current cavity
beside it.
"""

from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtCore
from PySide6 import QtWidgets

from . import cavity_obj as _cavity_obj
from . import cavity_tree as _cavity_tree
from . import analysis_panel as _analysis_panel
from .. import dialog_base as _dialog_base
from ...widgets import autocomplete_combobox as _autocomplete_combobox
from ...widgets import checkbox_ctrl as _checkbox_ctrl
from ...widgets import triple_float_ctrl as _triple_float_ctrl
from ...widgets import list_ctrl as _list_ctrl
from ....geometry import point as _point
from .... import check_types as _check_types


if TYPE_CHECKING:
    from . import housing_editor as _housing_editor
    from . import housing_obj as _housing_obj
    from ....database.global_db import cavity as _cavity


class AddTerminalDialog(_dialog_base.BaseDialog):
    """
    Asks for the part number of a terminal to add to a cavity.

    The control completes the housing's compatible terminals as they are typed,
    and takes any other part number too.
    """

    @_check_types.do
    def __init__(self, parent: "_housing_editor.HousingEditorDialog", part_numbers: list[str]):
        """
        Build the dialog with an empty part number.

        :param parent: The housing editor dialog.
        :type parent: :class:`~harness_designer.ui.dialogs.housing_editor.housing_editor.HousingEditorDialog`

        :param part_numbers: The housing's compatible terminals.
        :type part_numbers: list[str]
        """

        super().__init__(parent, 'Add Compatible Terminal', size=(420, 170))

        self._part_number_ctrl = _autocomplete_combobox.AutoCompleteComboBox(self.panel, sorted(part_numbers))
        self._part_number_ctrl.setCurrentIndex(-1)

        layout = QtWidgets.QVBoxLayout(self.panel)
        layout.addWidget(QtWidgets.QLabel('Part number:', self.panel))
        layout.addWidget(self._part_number_ctrl)
        layout.addStretch(1)

        self._part_number_ctrl.setFocus()

    @_check_types.do
    def GetValue(self) -> str:
        """
        The part number picked or typed.

        :returns: The text of the control.
        :rtype: str
        """

        return self._part_number_ctrl.GetValue()


class CavityEntry:
    """
    One cavity of the housing: its object in the editor's scene, and what the
    tree shows of it.

    * cavity: The dialog's own :class:`~.cavity_obj.Cavity` scene object.
    * wire_surf_si: Index of the wire side surface in the surface picker, set
      when the cavity is committed from analysis and ``-1`` for cavities loaded
      from the database.
    * term_surf_si: The same for the terminal side surface.
    """

    @_check_types.do
    def __init__(self, panel: "CavityPanel", cavity: "_cavity.Cavity"):
        """
        Create the cavity's scene object.

        :param panel: Owning cavity panel.
        :type panel: :class:`CavityPanel`

        :param cavity: Cavity database entry.
        :type cavity: :class:`~harness_designer.database.global_db.cavity.Cavity`
        """

        self._panel = panel
        self.cavity = _cavity_obj.Cavity(panel.dialog, cavity)

        self.wire_surf_si: int = -1
        self.term_surf_si: int = -1

    @property
    @_check_types.do
    def obj3d(self) -> _cavity_obj.Cavity3D:
        """
        The 3D cavity.

        :returns: The 3D object.
        :rtype: :class:`~.cavity_obj.Cavity3D`
        """

        return self.cavity.obj3d

    @property
    @_check_types.do
    def name(self) -> str:
        """
        Name of the cavity.

        :returns: The cavity name.
        :rtype: str
        """

        return self.obj3d.name

    @name.setter
    @_check_types.do
    def name(self, value: str) -> None:
        """
        Set the name of the cavity.

        :param value: New name.
        :type value: str
        """

        self.obj3d.name = value

    @_check_types.do
    def size_label(self) -> str:
        """
        The width and height as shown after the name.

        :returns: ``(W, H)``, to two decimal places.
        :rtype: str
        """

        return f'({round(float(self.obj3d.width), 2):g}, {round(float(self.obj3d.height), 2):g})'

    @_check_types.do
    def size_key(self) -> tuple[bool, float, float]:
        """
        What two cavities share when they are the same size.

        :returns: Whether it is round, and the width and height as shown.
        :rtype: tuple[bool, float, float]
        """

        return (self.obj3d.is_round,
                round(float(self.obj3d.width), 2),
                round(float(self.obj3d.height), 2))

    @_check_types.do
    def part_numbers(self) -> list[str]:
        """
        Part numbers of the cavity's compatible terminals.

        :returns: A new list, in the stored order.
        :rtype: list[str]
        """

        return self.obj3d.compat_part_numbers

    @_check_types.do
    def add_part_numbers(self, part_numbers: list[str]) -> list[str]:
        """
        Add compatible terminals, skipping the ones the cavity already has.

        :param part_numbers: Part numbers to add.
        :type part_numbers: list[str]

        :returns: The part numbers that were added.
        :rtype: list[str]
        """

        existing = self.part_numbers()
        added = _cavity_tree.merge_part_numbers(existing, part_numbers)[len(existing):]

        if added:
            self.set_part_numbers(existing + added)

        return added

    @_check_types.do
    def set_part_numbers(self, part_numbers: list[str]) -> None:
        """
        Save the compatible terminals and keep the terminal sizes in step.

        A terminal that joins the cavity is added to the housing's list if it is
        not on it.  Nothing is ever removed from the housing's list.

        The blade size of a terminal that joins the cavity is added to its sizes.
        The blade size of one that leaves is removed, unless a terminal that stays
        has it too.

        :param part_numbers: The new list, in the order to keep it.
        :type part_numbers: list[str]
        """

        existing = self.part_numbers()
        removed = [part_number for part_number in existing if part_number not in part_numbers]
        added = [part_number for part_number in part_numbers if part_number not in existing]

        # looked up in one query; a part number the catalog lacks has no size
        blade_sizes = self._panel.blade_sizes(removed + part_numbers)

        self.obj3d.compat_part_numbers = part_numbers
        self._panel.list_on_housing(added)

        kept = {blade_sizes[part_number] for part_number in part_numbers if part_number in blade_sizes}
        dropped = {blade_sizes[part_number] for part_number in removed if part_number in blade_sizes}
        dropped -= kept

        stored = list(self.obj3d.terminal_sizes)
        terminal_sizes = [size for size in stored if size not in dropped]

        for part_number in added:
            blade_size = blade_sizes.get(part_number)

            if blade_size and blade_size not in terminal_sizes:
                terminal_sizes.append(blade_size)

        if terminal_sizes != stored:
            self.obj3d.terminal_sizes = terminal_sizes


class CavityPanel(QtWidgets.QWidget):
    """
    The cavity tree and the shape editor of the current cavity.

    Cavities can be renamed, reordered and deleted, and new ones are created from
    the database or from surface analysis results.  Each has its own list of
    compatible terminals.

    * cavities: The :class:`CavityEntry` objects in tree order.
    * housing: The dialog's :class:`~.housing_obj.Housing3D`.
    * dialog: The owning housing editor dialog.
    * tree: The :class:`~.cavity_tree.CavityTree`.

    Signals:

    * cavitySelected: Emits ``(wire_surf_si, term_surf_si)`` when the current
      cavity changes.  Both are ``-1`` for cavities loaded from the database
      rather than analyzed in the current session.
    """

    cavitySelected: QtCore.SignalInstance = QtCore.Signal(int, int)

    @_check_types.do
    def __init__(self, dialog: "_housing_editor.HousingEditorDialog",
                 panel: QtWidgets.QTabWidget,
                 housing: "_housing_obj.Housing3D"):
        """
        Build the controls and list every cavity of the housing.

        A housing whose pin count is zero has it counted up as cavities are
        added.

        :param dialog: Owning housing editor dialog.
        :type dialog: :class:`~harness_designer.ui.dialogs.housing_editor.housing_editor.HousingEditorDialog`

        :param panel: Tab widget used as the parent of this control.
        :type panel: :class:`~PySide6.QtWidgets.QTabWidget`

        :param housing: Housing being edited.
        :type housing: :class:`~harness_designer.ui.dialogs.housing_editor.housing_obj.Housing3D`
        """

        super().__init__(panel)

        self.cavities: list[CavityEntry] = []
        self.housing = housing
        self.dialog = dialog
        self._current: _Union[CavityEntry, None] = None

        self._num_pins = housing.db_obj.num_pins
        self._update_pin_count = self._num_pins == 0

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal, self)

        self.tree = _cavity_tree.CavityTree(self, housing.db_obj.part_number)
        splitter.addWidget(self.tree)

        # ── the current cavity ────────────────────────────────────────────────
        # side by side: the dialog leaves this page too little height to stack them
        self._details = QtWidgets.QWidget(splitter)
        details_layout = QtWidgets.QHBoxLayout(self._details)
        shape_layout = QtWidgets.QVBoxLayout()

        self._is_round_ctrl = _checkbox_ctrl.CheckboxCtrl(self._details, 'Is Round:')
        self._is_round_ctrl.checkStateChanged.connect(self._on_is_round)
        shape_layout.addWidget(self._is_round_ctrl)

        # the point only feeds the size controls, it is not the shape's scale
        self._size_point: _Union[_point.Point, None] = None
        self._size_ctrl = _triple_float_ctrl.TripleFloatCtrl(
            self._details, None, register_events=False, label='Size (width, height, length)')

        self._size_ctrl.x.value_changed.connect(self._on_width)
        self._size_ctrl.y.value_changed.connect(self._on_height)
        self._size_ctrl.z.value_changed.connect(self._on_length)
        shape_layout.addWidget(self._size_ctrl)
        shape_layout.addStretch(1)
        details_layout.addLayout(shape_layout, 3)

        group = QtWidgets.QGroupBox('Compatible Terminal Sizes', self._details)
        group_layout = QtWidgets.QVBoxLayout(group)

        self._size_list = _list_ctrl.ListCtrl(group, [], item_type=float, unique=True)
        self._size_list.itemAdded.connect(self._on_size_added)
        self._size_list.itemChanged.connect(self._on_size_changed)
        self._size_list.itemRemoved.connect(self._on_size_removed)

        group_layout.addWidget(self._size_list)
        details_layout.addWidget(group, 2)

        splitter.addWidget(self._details)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)

        self._show_details(None)

        for cavity in housing.db_obj.cavities:
            if cavity is None:
                continue

            self.on_add_cavity(cavity.idx, cavity)

    @_check_types.do
    def set_cavity(self, cavity: _cavity_obj.Cavity3D | None) -> None:
        """
        Accept a cavity selection change and do nothing.

        :class:`~.cavity_obj.Cavity3D` calls this when it is selected or
        deselected.

        :param cavity: Selected cavity, or ``None``.
        :type cavity: :class:`~harness_designer.ui.dialogs.housing_editor.cavity_obj.Cavity3D` | None
        """

        pass

    # ── adding cavities ───────────────────────────────────────────────────────

    @_check_types.do
    def on_add_cavity(self, idx: int, cavity: _Union["_cavity.Cavity", None] = None) -> CavityEntry | None:
        """
        Add a cavity to the tree, inserting the database row if there is none yet.

        A cavity without a name is named after its one based position.  A newly
        inserted cavity also becomes the selected one in the 3D view.

        :param idx: Zero based cavity index, matching the database
                    ``cavity.idx``.
        :type idx: int

        :param cavity: Existing database entry, or ``None`` to insert a new one.
        :type cavity: :class:`~harness_designer.database.global_db.cavity.Cavity` | None

        :returns: The new entry, or ``None`` if the pin count limit was reached.
        :rtype: CavityEntry | None
        """

        db_idx = idx       # keep 0-based for DB storage
        idx += 1           # 1-based for display label and pin-count comparison

        if cavity is None:
            has_name = False
            name = str(idx)
        else:
            name = cavity.name
            if not name:
                name = str(idx)
                cavity.name = str(idx)

            has_name = True

        housing_id = self.housing.db_obj.db_id
        cavities_table = self.housing.db_obj.table.db.cavities_table

        num_pins = self._num_pins

        if self._update_pin_count:
            self.housing.db_obj.num_pins += 1
            self._num_pins += 1
            num_pins += 1

        entry = None

        if idx <= num_pins:   # <= so the Nth pin is allowed
            if cavity is None:
                cavity = cavities_table.insert(housing_id, db_idx)

                # new row inserted straight through CavitiesTable, bypassing
                # any setter on the housing — reset its cached cavities list
                # (see delete_entry for why).
                self.housing.db_obj.invalidate_cavities()

            if not has_name:
                cavity.name = name

            entry = CavityEntry(self, cavity)
            self.cavities.append(entry)
            self.tree.add_cavity(entry)

            if not has_name:
                for other in self.cavities:
                    if other is not entry and other.obj3d.is_selected:
                        other.obj3d.set_selected(False)
                        break

                entry.obj3d.set_selected(True)

            if self._current is None:
                self.tree.setCurrentItem(self.tree.item_of(entry))

        return entry

    @_check_types.do
    def commit_cavity(self, idx: int, item: _analysis_panel.AnalysisItem) -> None:
        """
        Commit one analysis result to the database and add it to the tree.

        Sets the cavity geometry from the result, flags synthetic markers for
        the sides that have no surface of their own to click, and records the
        surface indexes and name.  Nothing is done if the pin count limit is
        reached.

        :param idx: Zero based cavity index, the next free one after the
                    existing cavities.
        :type idx: int

        :param item: Analysis result to commit.
        :type item: :class:`~harness_designer.ui.dialogs.housing_editor.analysis_panel.AnalysisItem`
        """

        entry = self.on_add_cavity(idx)
        if entry is None:
            return

        entry.obj3d.apply_analysis(item.kind, item.params, item.d_start, item.d_end)

        # The two sides are independent, however the terminal side came
        # about (picked surface, hand-drawn shape, or detected hole).
        if item.is_manual:
            # No real recessed mesh surface exists for this cavity — render
            # a synthetic circle/rectangle marker from its OBB instead.
            entry.obj3d.db_obj.render_terminal_marker = True

        if item.wire_is_shared:
            # The wire side is one continuous surface shared with another
            # cavity — render just the wire side as a synthetic marker (this
            # cavity's footprint projected onto that surface) instead of
            # making the shared real surface the click target. When it's NOT
            # shared, the real wire surface stays the click target.
            entry.obj3d.db_obj.render_wire_marker = True

        # Store the surface indices so the overlay can highlight them when
        # this cavity is selected.
        entry.wire_surf_si = item.wire_surf_si
        entry.term_surf_si = item.term_surf_si

        # Persist the full coplanar groups so match_cavity_surfaces() can
        # skip its OBB nearest-neighbor heuristic on later loads of this
        # catalog part. Manual (synthetic-marker) cavities have no real
        # terminal surface, so term_surf_indices stays empty for them.
        cavity_part = entry.obj3d.db_obj
        cavity_part.wire_surf_indices = item.wire_surf_indices
        cavity_part.terminal_surf_indices = item.term_surf_indices

        if item.name:
            entry.name = item.name

        # the name and size have changed since the row was made
        self.tree.refresh_cavity(entry)

        if entry is self._current:
            self._show_details(entry)
            self.cavitySelected.emit(entry.wire_surf_si, entry.term_surf_si)

    # ── what the tree asks for ────────────────────────────────────────────────

    @_check_types.do
    def entry_selected(self, entry: _Union[CavityEntry, None]) -> None:
        """
        Show the cavity that became current and announce its surfaces.

        :param entry: The current cavity, ``None`` when there is none.
        :type entry: :class:`CavityEntry` | None
        """

        if entry is self._current:
            return

        self._show_details(entry)

        if entry is None:
            self.cavitySelected.emit(-1, -1)
        else:
            self.cavitySelected.emit(entry.wire_surf_si, entry.term_surf_si)

    @_check_types.do
    def terminals_changed(self, entry: CavityEntry) -> None:
        """
        Show the terminal sizes again after a cavity's terminals changed.

        :param entry: The changed cavity.
        :type entry: :class:`CavityEntry`
        """

        if entry is self._current:
            self._size_list.set_items(entry.obj3d.terminal_sizes)

    @_check_types.do
    def entries_reordered(self, entries: list[CavityEntry]) -> None:
        """
        Save the order the cavities were dragged into.

        :param entries: Every cavity, in its new order.
        :type entries: list[:class:`CavityEntry`]
        """

        self.cavities = list(entries)
        self._renumber()

    @_check_types.do
    def delete_entry(self, entry: CavityEntry, remaining: list[CavityEntry]) -> None:
        """
        Delete a cavity and renumber the others.

        :param entry: The cavity, already gone from the tree.
        :type entry: :class:`CavityEntry`

        :param remaining: The cavities left, in tree order.
        :type remaining: list[:class:`CavityEntry`]
        """

        if entry is self._current:
            self.entry_selected(None)

        self.cavities = list(remaining)
        entry.cavity.delete()
        self._renumber()

    @_check_types.do
    def _renumber(self) -> None:
        """
        Store every cavity's position as its index.

        Cavities are deleted and reindexed straight through their rows, bypassing
        any setter on the housing, so the housing's cached cavity list (which may
        be shared with other open views) is reset to be read again.
        """

        for i, entry in enumerate(self.cavities):
            entry.obj3d.idx = i

        self.housing.db_obj.invalidate_cavities()

    @_check_types.do
    def housing_part_numbers(self) -> list[str]:
        """
        Part numbers of the terminals listed for the housing.

        :returns: The part numbers.
        :rtype: list[str]
        """

        return [part_number for part_number in self.housing.db_obj.compat_terminals_array if part_number]

    @_check_types.do
    def list_on_housing(self, part_numbers: list[str]) -> None:
        """
        Add terminals to the housing's compatible list, skipping the listed ones.

        :param part_numbers: Terminals that have been added to a cavity.
        :type part_numbers: list[str]
        """

        listed = self.housing_part_numbers()
        merged = _cavity_tree.merge_part_numbers(listed, part_numbers)

        if len(merged) != len(listed):
            self.housing.db_obj.compat_terminals_array = merged

    @_check_types.do
    def ask_part_number(self) -> str | None:
        """
        Ask the user for a terminal to add.

        :returns: The part number to add, or ``None`` if there is none.
        :rtype: str | None
        """

        dialog = AddTerminalDialog(self.dialog, self.housing_part_numbers())
        accepted = dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted
        text = dialog.GetValue()
        dialog.deleteLater()

        if not accepted:
            return None

        return self.resolve_part_number(text)

    @_check_types.do
    def resolve_part_number(self, text: str) -> str | None:
        """
        Turn typed text into the part number to store.

        A terminal listed for the housing is used as listed.  Any other is looked
        up in the catalog, and the user is asked about one that is not there.

        :param text: What the user typed or picked.
        :type text: str

        :returns: The part number, or ``None`` if nothing should be added.
        :rtype: str | None
        """

        part_number = text.strip()

        if not part_number:
            return None

        if ', ' in part_number:
            QtWidgets.QMessageBox.warning(
                self.dialog, 'Invalid Part Number',
                'A part number cannot contain a comma followed by a space.')
            return None

        listed = self.housing_part_numbers()

        for existing in listed:
            if existing.upper() == part_number.upper():
                return existing

        found = self._catalog_part_number(part_number)

        if found is None:
            answer = QtWidgets.QMessageBox.question(
                self.dialog, 'Terminal Not Found',
                f'The terminal part number "{part_number}" was not found.\n\n'
                f'Add it to the list of compatible terminals anyway?',
                QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
                QtWidgets.QMessageBox.StandardButton.No)

            if answer != QtWidgets.QMessageBox.StandardButton.Yes:
                return None

            found = part_number

        return found

    @_check_types.do
    def _catalog_part_number(self, part_number: str) -> str | None:
        """
        Look a terminal up in the catalog, exactly first and then ignoring case.

        :param part_number: Part number to look for.
        :type part_number: str

        :returns: The part number as the catalog has it, or ``None``.
        :rtype: str | None
        """

        table = self.housing.db_obj.table.db.terminals_table
        table.execute('SELECT part_number FROM terminals WHERE part_number = ?;', (part_number,))
        rows = table.fetchall()

        if not rows:
            table.execute('SELECT part_number FROM terminals WHERE UPPER(part_number) = UPPER(?) LIMIT 1;',
                          (part_number,))
            rows = table.fetchall()

        if not rows:
            return None

        return rows[0][0]

    @_check_types.do
    def blade_sizes(self, part_numbers: list[str]) -> dict[str, float]:
        """
        Blade sizes of terminals, read with one query.

        :param part_numbers: Terminals to look up.
        :type part_numbers: list[str]

        :returns: Blade size by part number, for those in the catalog.
        :rtype: dict[str, float]
        """

        if not part_numbers:
            return {}

        table = self.housing.db_obj.table.db.terminals_table
        placeholders = ', '.join('?' * len(part_numbers))
        table.execute(f'SELECT part_number, blade_size FROM terminals WHERE part_number IN ({placeholders});',
                      part_numbers)

        return dict(table.fetchall())

    @_check_types.do
    def confirm_delete_all(self) -> bool:
        """
        Ask before every cavity loses its terminals.

        :returns: ``True`` to go ahead.
        :rtype: bool
        """

        answer = QtWidgets.QMessageBox.question(
            self.dialog, 'Delete All Terminals',
            'Delete all terminals from all cavities?',
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
            QtWidgets.QMessageBox.StandardButton.No)

        return answer == QtWidgets.QMessageBox.StandardButton.Yes

    # ── the current cavity's controls ─────────────────────────────────────────

    @_check_types.do
    def _show_details(self, entry: _Union[CavityEntry, None]) -> None:
        """
        Fill the controls beside the tree from a cavity.

        :param entry: The cavity, ``None`` to empty and disable them.
        :type entry: :class:`CavityEntry` | None
        """

        self._current = entry
        self._details.setEnabled(entry is not None)

        if entry is None:
            self._is_round_ctrl.SetValue(False)
            self._size_point = None
            self._size_ctrl.set_obj(None)
            self._size_list.set_items([])
            return

        cavity3d = entry.obj3d

        self._is_round_ctrl.SetValue(cavity3d.is_round)
        self._size_point = _point.Point(float(cavity3d.width), float(cavity3d.height), float(cavity3d.length))
        self._size_ctrl.set_obj(self._size_point)
        self._size_list.set_items(cavity3d.terminal_sizes)

    @_check_types.do
    def _on_is_round(self, _: QtCore.Qt.CheckState) -> None:
        """
        Make the current cavity round or rectangular.

        A round cavity's diameter is its width, so the height is set to match.

        :param _: New state of the check box, not used.
        :type _: QtCore.Qt.CheckState
        """

        entry = self._current
        cavity3d = entry.obj3d
        value = self._is_round_ctrl.GetValue()

        if value:
            cavity3d.height = cavity3d.width

        cavity3d.is_round = value

        self._show_details(entry)
        self.tree.refresh_cavity(entry)

    @_check_types.do
    def _on_width(self, value: float) -> None:
        """
        Set the current cavity's width, and the height too if it is round.

        :param value: New width.
        :type value: float
        """

        cavity3d = self._current.obj3d
        cavity3d.width = value

        if cavity3d.is_round:
            cavity3d.height = value
            self._size_ctrl.y.SetValue(value)

        self.tree.refresh_cavity(self._current)

    @_check_types.do
    def _on_height(self, value: float) -> None:
        """
        Set the current cavity's height, and the width too if it is round.

        :param value: New height.
        :type value: float
        """

        cavity3d = self._current.obj3d
        cavity3d.height = value

        if cavity3d.is_round:
            cavity3d.width = value
            self._size_ctrl.x.SetValue(value)

        self.tree.refresh_cavity(self._current)

    @_check_types.do
    def _on_length(self, value: float) -> None:
        """
        Set the current cavity's length.

        :param value: New length.
        :type value: float
        """

        self._current.obj3d.length = value

    @_check_types.do
    def _save_sizes(self) -> None:
        """
        Save the terminal size list to the current cavity.
        """

        self._current.obj3d.terminal_sizes = self._size_list.GetValue()

    @_check_types.do
    def _on_size_added(self, _: int, __: float) -> None:
        """
        Save the terminal sizes after one was added.

        :param _: Row of the new item, not used.
        :type _: int

        :param __: Added size, not used.
        :type __: float
        """

        self._save_sizes()

    @_check_types.do
    def _on_size_changed(self, _: int, __: float, ___: float) -> None:
        """
        Save the terminal sizes after one was changed.

        :param _: Row of the edited item, not used.
        :type _: int

        :param __: New size, not used.
        :type __: float

        :param ___: Old size, not used.
        :type ___: float
        """

        self._save_sizes()

    @_check_types.do
    def _on_size_removed(self, _: int, __: float) -> None:
        """
        Save the terminal sizes after one was removed.

        :param _: Row of the removed item, not used.
        :type _: int

        :param __: Removed size, not used.
        :type __: float
        """

        self._save_sizes()
