# © 2025-2026 Kevin G. Schlosser

"""
Per-cavity property tabs of the housing editor dialog.

:class:`CavityPanel` holds one :class:`CavityTab` per cavity of the housing,
and each of those holds a :class:`CavityGeneral` page and a size page.
"""

from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtCore
from PySide6 import QtWidgets

from . import cavity_obj as _cavity_obj
from . import analysis_panel as _analysis_panel
from ...widgets import checkbox_ctrl as _checkbox_ctrl
from ...widgets import triple_float_ctrl as _triple_float_ctrl
from ...widgets import editable_tab_ctrl as _editable_tab_ctrl
from ...widgets import list_ctrl as _list_ctrl
from .... import check_types as _check_types


if TYPE_CHECKING:
    from . import housing_editor as _housing_editor
    from . import housing_obj as _housing_obj
    from ....database.global_db import cavity as _cavity


class CavityGeneral(QtWidgets.QWidget):
    """
    "General" page of a cavity tab.

    Edits the cavity name, the "Is Round" flag, the compatible terminal sizes
    and the compatible terminals.

    * cavity3d: The :class:`~.cavity_obj.Cavity3D` being edited.
    * is_round_ctrl: Checkbox for the round flag.
    * terminal_size_ctrl: Editable list of terminal blade sizes.
    * compat_terminal_ctrl: Editable list of compatible terminal part numbers.
    """

    @_check_types.do
    def __init__(self, parent: "CavityTab", cavity3d: _cavity_obj.Cavity3D):
        """
        Build the page and fill it from the cavity.

        The blade size of every compatible terminal is shown in the size list,
        even if the cavity does not record it.

        :param parent: Cavity tab that owns this page.
        :type parent: :class:`CavityTab`

        :param cavity3d: Cavity being edited.
        :type cavity3d: :class:`~harness_designer.ui.dialogs.housing_editor.cavity_obj.Cavity3D`
        """

        self._cavity_tab = parent
        self.cavity3d = cavity3d
        super().__init__(parent)

        outer = QtWidgets.QHBoxLayout()
        left = QtWidgets.QVBoxLayout()

        # ── name row ─────────────────────────────────────────────────────────
        name_row = QtWidgets.QHBoxLayout()
        name_lbl = QtWidgets.QLabel('Name:', self)
        self._name_field = QtWidgets.QLineEdit(cavity3d.name or '', self)
        self._name_ok = QtWidgets.QPushButton('OK', self)
        self._name_ok.setFixedWidth(36)
        name_row.addWidget(name_lbl)
        name_row.addWidget(self._name_field, 1)
        name_row.addWidget(self._name_ok)
        left.addLayout(name_row)

        # ── is-round ─────────────────────────────────────────────────────────
        self.is_round_ctrl = _checkbox_ctrl.CheckboxCtrl(self, 'Is Round:')
        self.is_round_ctrl.SetValue(cavity3d.is_round)
        self.is_round_ctrl.checkStateChanged.connect(
            lambda _: self.on_is_round())

        left.addWidget(self.is_round_ctrl)
        left.addStretch(1)
        outer.addLayout(left)

        terminal_sizes = cavity3d.terminal_sizes
        compat_terminals = []

        for terminal in cavity3d.compat_terminals:
            blade_size = terminal.blade_size
            if blade_size not in terminal_sizes:
                terminal_sizes.append(blade_size)

            compat_terminals.append(terminal.part_number)

        group = QtWidgets.QGroupBox("Compatible Terminal Sizes")
        group_layout = QtWidgets.QVBoxLayout()

        self.terminal_size_ctrl = _list_ctrl.ListCtrl(
            group, terminal_sizes, item_type=float, unique=True)

        self.terminal_size_ctrl.itemAdded.connect(self.on_size_added)
        self.terminal_size_ctrl.itemChanged.connect(self.on_size_edited)
        self.terminal_size_ctrl.itemRemoved.connect(self.on_size_deleted)

        group_layout.addWidget(self.terminal_size_ctrl)
        group.setLayout(group_layout)
        outer.addWidget(group)

        group = QtWidgets.QGroupBox("Compatible Terminals")
        group_layout = QtWidgets.QVBoxLayout()

        self.compat_terminal_ctrl = _list_ctrl.ListCtrl(
            group, compat_terminals, item_type=str, unique=True)

        self.compat_terminal_ctrl.itemAdded.connect(self.on_terminal_added)
        self.compat_terminal_ctrl.itemChanged.connect(self.on_terminal_edited)
        self.compat_terminal_ctrl.itemRemoved.connect(self.on_terminal_deleted)

        group_layout.addWidget(self.compat_terminal_ctrl)
        group.setLayout(group_layout)
        outer.addWidget(group)

        self.setLayout(outer)

        self._name_ok.clicked.connect(self.on_name_ok)
        self._name_field.returnPressed.connect(self.on_name_ok)

    # ── name ──────────────────────────────────────────────────────────────────

    @_check_types.do
    def on_name_ok(self) -> None:
        """
        Rename the cavity from the name field.

        Writes the name to the cavity and updates the tab caption.  A blank name
        is ignored.
        """

        new_name = self._name_field.text().strip()
        if not new_name:
            return
        self.cavity3d.name = new_name
        self._cavity_tab.name = new_name
        panel = self._cavity_tab._panel  # NOQA
        idx = panel.indexOf(self._cavity_tab)
        if idx >= 0:
            panel.setTabText(idx, new_name)

    # ── compatible terminals ───────────────────────────────────────────────────

    @_check_types.do
    def on_terminal_added(self, _: int, part_number: str) -> None:
        """
        React to a part number being added to the compatible terminal list.

        If the part number is one of the cavity's compatible terminals and it
        has a blade size, that size is added to the size list.

        :param _: Row of the new item, not used.
        :type _: int

        :param part_number: Part number that was added.
        :type part_number: str
        """

        self.cavity3d.compat_terminals = self.compat_terminal_ctrl.GetValue()

        for terminal in self.cavity3d.compat_terminals:
            if part_number == terminal.part_number:
                blade_size = terminal.blade_size

                if not blade_size:
                    return

                self.terminal_size_ctrl.add_item(blade_size)
                return

    @_check_types.do
    def on_terminal_edited(self, _: int, old_value: str, new_value: str) -> None:
        """
        React to a part number being changed in the compatible terminal list.

        The blade size of the old terminal is dropped from the size list if no
        other compatible terminal uses it, the blade size of the new terminal is
        added, and the size list is rebuilt.  Nothing happens if the two values
        are equal.

        :param _: Row of the edited item, not used.
        :type _: int

        :param old_value: Part number before the edit.
        :type old_value: str

        :param new_value: Part number after the edit.
        :type new_value: str
        """

        if old_value == new_value:
            return

        old_blade_size = 0.0

        for terminal in self.cavity3d.compat_terminals:
            if terminal.part_number == old_value:
                old_blade_size = terminal.blade_size
                break

        self.cavity3d.compat_terminals = self.compat_terminal_ctrl.GetValue()

        compat_terminals = self.cavity3d.compat_terminals
        terminal_sizes = self.terminal_size_ctrl.GetValue()

        if old_blade_size:
            terminal_size_matches = 0

            for terminal in compat_terminals:
                if terminal.blade_size == old_blade_size:
                    terminal_size_matches += 1

            if terminal_size_matches == 0:
                if old_blade_size in terminal_sizes:
                    terminal_sizes.remove(old_blade_size)

        for terminal in compat_terminals:
            if terminal.part_number == new_value:
                blade_size = terminal.blade_size
                if blade_size and blade_size not in terminal_sizes:
                    terminal_sizes.append(blade_size)

                break

        self.terminal_size_ctrl.clear()
        for blade_size in terminal_sizes:
            self.terminal_size_ctrl.add_item(blade_size)

    @_check_types.do
    def on_terminal_deleted(self, _: int, part_number: str) -> None:
        """
        React to a part number being removed from the compatible terminal list.

        Meant to drop the removed terminal's blade size from the size list when
        no other compatible terminal uses it.

        :param _: Row of the removed item, not used.
        :type _: int

        :param part_number: Part number that was removed.
        :type part_number: str
        """

        compat_terminals = self.cavity3d.compat_terminals

        blade_size = 0.0

        for terminal in compat_terminals:
            if terminal.part_number == part_number:
                blade_size = terminal.blade_size
                break

        self.cavity3d.compat_terminals = self.compat_terminal_ctrl.GetValue()

        if blade_size:
            terminal_size_matches = 0

            for terminal in compat_terminals:
                if terminal.blade_size == blade_size:
                    terminal_size_matches += 1

            terminal_sizes = self.terminal_size_ctrl.GetValue()

            if (
                terminal_size_matches == 0 and
                blade_size in terminal_sizes
            ):
                terminal_sizes.remove(blade_size)

                self.terminal_size_ctrl.clear()
                for blade_size in terminal_sizes:
                    self.terminal_size_ctrl.add_item(blade_size)

    @_check_types.do
    def on_size_added(self, _: int, __: float) -> None:
        """
        Save the terminal size list after a size was added.

        :param _: Row of the new item, not used.
        :type _: int

        :param __: Added size, not used.
        :type __: float
        """

        self.cavity3d.terminal_sizes = self.terminal_size_ctrl.GetValue()

    @_check_types.do
    def on_size_edited(self, _: int, old_value: float, new_value: float) -> None:
        """
        Save the terminal size list after a size was changed.

        :param _: Row of the edited item, not used.
        :type _: int

        :param old_value: One of the two sizes reported for the edit, only
                          compared to skip edits that change nothing.
        :type old_value: float

        :param new_value: The other size reported for the edit.
        :type new_value: float
        """

        if old_value == new_value:
            return

        self.cavity3d.terminal_sizes = self.terminal_size_ctrl.GetValue()

    @_check_types.do
    def on_size_deleted(self, _: int, __: float) -> None:
        """
        Save the terminal size list after a size was removed.

        :param _: Row of the removed item, not used.
        :type _: int

        :param __: Removed size, not used.
        :type __: float
        """

        self.cavity3d.terminal_sizes = self.terminal_size_ctrl.GetValue()

    @_check_types.do
    def on_is_round(self) -> None:
        """
        Save the "Is Round" checkbox state to the cavity.
        """

        value = self.is_round_ctrl.GetValue()
        self.cavity3d.is_round = value


class CavityTab(QtWidgets.QTabWidget):
    """
    Tab widget holding the property pages of one cavity.

    * cavity: The dialog's own :class:`~.cavity_obj.Cavity` scene object.
    * size: The cavity's scale point, as width, height and length.
    * size_ctrl: The three-float size editor.
    * general_ctrl: The :class:`CavityGeneral` page.
    * wire_surf_si: Index of the wire side surface in the surface picker, set
      when the cavity is committed from analysis and ``-1`` for cavities loaded
      from the database.
    * term_surf_si: The same for the terminal side surface.
    """

    @_check_types.do
    def __init__(self, parent: "CavityPanel", cavity: "_cavity.Cavity"):
        """
        Create the cavity scene object and the property pages.

        :param parent: Owning cavity panel.
        :type parent: :class:`CavityPanel`

        :param cavity: Cavity database entry.
        :type cavity: :class:`~harness_designer.database.global_db.cavity.Cavity`
        """

        super().__init__(parent)

        self._panel = parent   # direct reference to the owning CavityPanel

        self.cavity = _cavity_obj.Cavity(parent.dialog, cavity)
        cavity3d = self.cavity.obj3d

        self.size = cavity3d.scale

        self.size_ctrl = _triple_float_ctrl.TripleFloatCtrl(self, self.size, register_events=False)
        self.general_ctrl = CavityGeneral(self, cavity3d)

        self.size_ctrl.x.value_changed.connect(self.on_size_x)
        self.size_ctrl.y.value_changed.connect(self.on_size_y)
        self.size_ctrl.z.value_changed.connect(self.on_size_z)

        self.addTab(self.general_ctrl, 'General')
        self.addTab(self.size_ctrl, 'Size')

        # Surface indices into MeshSurfacePicker.surfaces; set when committed
        # from analysis.  -1 for cavities loaded from the database.
        self.wire_surf_si: int = -1
        self.term_surf_si: int = -1

    @_check_types.do
    def on_size_x(self, value: float) -> None:
        """
        Apply a new cavity width from the size editor.

        A round cavity gets the same value as its height.  The control's
        callback is unbound from the scale point meanwhile so it does not react
        to its own edit.

        :param value: New width.
        :type value: float
        """

        self.size.unbind(self.size_ctrl.on_position_or_angle)
        self.size.x = value
        self.cavity.obj3d.width = value

        if self.cavity.obj3d.is_round:
            self.size.y = value
            self.cavity.obj3d.height = value
            self.size_ctrl.y.SetValue(value)
            self.size_ctrl.y.update()

        self.size.bind(self.size_ctrl.on_position_or_angle)

    @_check_types.do
    def on_size_y(self, value: float) -> None:
        """
        Apply a new cavity height from the size editor.

        A round cavity gets the same value as its width.

        :param value: New height.
        :type value: float
        """

        self.size.unbind(self.size_ctrl.on_position_or_angle)
        self.size.y = value
        self.cavity.obj3d.height = value

        if self.cavity.obj3d.is_round:
            self.size.x = value
            self.cavity.obj3d.width = value
            self.size_ctrl.x.SetValue(value)
            self.size_ctrl.x.update()

        self.size.bind(self.size_ctrl.on_position_or_angle)

    @_check_types.do
    def on_size_z(self, value: float) -> None:
        """
        Apply a new cavity length from the size editor.

        :param value: New length.
        :type value: float
        """

        self.size.unbind(self.size_ctrl.on_position_or_angle)
        self.size.z = value
        self.cavity.obj3d.length = value
        self.size.bind(self.size_ctrl.on_position_or_angle)

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Set the selection state of the cavity.

        :param flag: ``True`` to select, ``False`` to deselect.
        :type flag: bool
        """

        self.cavity.obj3d.set_selected(flag)

    @property
    @_check_types.do
    def is_selected(self) -> bool:
        """
        Whether the cavity is selected.

        :returns: The selection state of the 3D cavity.
        :rtype: bool
        """

        return self.cavity.obj3d.is_selected

    @property
    @_check_types.do
    def name(self) -> str:
        """
        Name of the cavity.

        :returns: The cavity name.
        :rtype: str
        """

        return self.cavity.obj3d.name

    @name.setter
    @_check_types.do
    def name(self, value: str) -> None:
        """
        Set the name of the cavity.

        :param value: New name.
        :type value: str
        """

        self.cavity.obj3d.name = value

    @property
    @_check_types.do
    def index(self) -> int:
        """
        Zero based position of the cavity within the housing.

        :returns: The cavity index.
        :rtype: int
        """

        return self.cavity.obj3d.idx

    @index.setter
    @_check_types.do
    def index(self, value: int) -> None:
        """
        Set the zero based position of the cavity.

        :param value: New index.
        :type value: int
        """

        self.cavity.obj3d.idx = value

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the cavity behind this tab.
        """

        self.cavity.delete()


class CavityPanel(_editable_tab_ctrl.EditableTabCtrl):
    """
    Editable tab control with one tab per cavity of the housing.

    Tabs can be renamed, deleted and dragged into a new order, and new ones are
    created from the database or from surface analysis results.

    * cavities: The :class:`CavityTab` objects in tab order.
    * housing: The dialog's :class:`~.housing_obj.Housing3D`.
    * dialog: The owning housing editor dialog.

    Signals:

    * cavitySelected: Emits ``(wire_surf_si, term_surf_si)`` when the active
      cavity changes.  Both are ``-1`` for cavities loaded from the database
      rather than analyzed in the current session.
    """

    rename_tab_label = 'Rename Cavity'
    add_tab_label = None
    delete_tab_label = 'Delete Cavity'

    tab_bar_tooltip = ('Double click tab to rename a cavity or\n'
                       'right click tab to get a list of actions to perform.')

    # Emits (wire_surf_si, term_surf_si) when the active cavity changes.
    # Both are -1 for cavities loaded from the database rather than analyzed
    # in the current session.
    cavitySelected: QtCore.SignalInstance = QtCore.Signal(int, int)

    @_check_types.do
    def __init__(self, dialog: "_housing_editor.HousingEditorDialog",
                 panel: QtWidgets.QTabWidget,
                 housing: "_housing_obj.Housing3D"):
        """
        Set up the tab control and add a tab for every cavity of the housing.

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

        self.__hold_change = False
        self.cavities: list[CavityTab] = []
        self.housing = housing
        self.dialog = dialog

        self._num_pins = housing.db_obj.num_pins
        self._update_pin_count = self._num_pins == 0

        self.tabDeleteRequested.connect(self.on_cavity_remove)
        self.tabRenamed.connect(self.on_cavity_name_change)

        # Enable drag-to-reorder tabs; tabMoved fires after each drop.
        self.tabBar().setMovable(True)
        self.tabBar().tabMoved.connect(self.on_cavity_moved)
        self.currentChanged.connect(self._on_current_changed)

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

    @_check_types.do
    def on_cavity_remove(self, idx: int, _: str, cavity: CavityTab) -> None:
        """
        Delete a cavity and its tab, then renumber the remaining cavities.

        :param idx: Index of the tab being deleted.
        :type idx: int

        :param _: Caption of the tab, not used.
        :type _: str

        :param cavity: The tab being deleted.
        :type cavity: :class:`CavityTab`
        """

        self.cavities.pop(idx)
        self.removeTab(idx)

        cavity.delete()

        # cavities are deleted straight through CavitiesTable, bypassing any
        # setter on the housing — the housing's cached cavities list (which
        # may be a singleton shared with other open views) must be reset
        # explicitly so it re-queries instead of returning the deleted row.
        self.housing.db_obj.invalidate_cavities()

        for i, cavity in enumerate(self.cavities):
            cavity.index = i

    @_check_types.do
    def on_cavity_name_change(self, _: int, old_name: str,  # NOQA
                              new_name: str, cavity: CavityTab) -> None:
        """
        Store the new name of a renamed tab.

        The name field on the tab's General page is kept in step.

        :param _: Index of the tab, not used.
        :type _: int

        :param old_name: Name before the rename, not used.
        :type old_name: str

        :param new_name: Name after the rename.
        :type new_name: str

        :param cavity: The renamed tab.
        :type cavity: :class:`CavityTab`
        """

        cavity.name = new_name
        # Keep the name field in the General tab in sync.
        cavity.general_ctrl._name_field.setText(new_name)  # NOQA

    @_check_types.do
    def on_cavity_moved(self, from_idx: int, to_idx: int) -> None:
        """
        Update the cavity list and database indexes after a tab drag.

        :param from_idx: Tab index the cavity was dragged from.
        :type from_idx: int

        :param to_idx: Tab index the cavity was dropped at.
        :type to_idx: int
        """

        cavity = self.cavities.pop(from_idx)
        self.cavities.insert(to_idx, cavity)
        for i, c in enumerate(self.cavities):
            c.index = i

    @_check_types.do
    def _on_current_changed(self, index: int) -> None:
        """
        Emit :attr:`cavitySelected` for the newly active tab.

        :param index: Active tab index, ``-1`` when there is none.
        :type index: int
        """

        if 0 <= index < len(self.cavities):
            ct = self.cavities[index]
            self.cavitySelected.emit(ct.wire_surf_si, ct.term_surf_si)
        else:
            self.cavitySelected.emit(-1, -1)

    @_check_types.do
    def on_add_cavity(self, idx: int, cavity: _Union["_cavity.Cavity", None] = None) -> CavityTab | None:
        """
        Add a cavity tab, inserting the database row if there is none yet.

        A cavity without a name is named after its one based position.  A newly
        inserted cavity also becomes the selected one.

        :param idx: Zero based cavity index, matching the database
                    ``cavity.idx``.
        :type idx: int

        :param cavity: Existing database entry, or ``None`` to insert a new one.
        :type cavity: :class:`~harness_designer.database.global_db.cavity.Cavity` | None

        :returns: The new tab, or ``None`` if the pin count limit was reached.
        :rtype: CavityTab | None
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

        cavity_tab = None

        if idx <= num_pins:   # was strict < — must use <= to allow the Nth pin
            if cavity is None:
                cavity = cavities_table.insert(housing_id, db_idx)

                # new row inserted straight through CavitiesTable, bypassing
                # any setter on the housing — reset its cached cavities list
                # (see on_cavity_remove for why).
                self.housing.db_obj.invalidate_cavities()

            if not has_name:
                cavity.name = name

            cavity_tab = CavityTab(self, cavity)
            self.addTab(cavity_tab, name)

            if not has_name:
                for c in self.cavities:
                    if c.is_selected:
                        c.set_selected(False)
                        break

                cavity_tab.set_selected(True)

            self.cavities.append(cavity_tab)

        return cavity_tab

    @_check_types.do
    def commit_cavity(self, idx: int, item: _analysis_panel.AnalysisItem) -> None:
        """
        Commit one analysis result to the database and create its tab.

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

        cavity_tab = self.on_add_cavity(idx)
        if cavity_tab is None:
            return

        cavity_tab.cavity.obj3d.apply_analysis(
            item.kind, item.params, item.d_start, item.d_end)

        # The two sides are independent, however the terminal side came
        # about (picked surface, hand-drawn shape, or detected hole).
        if item.is_manual:
            # No real recessed mesh surface exists for this cavity — render
            # a synthetic circle/rectangle marker from its OBB instead.
            cavity_tab.cavity.obj3d.db_obj.render_terminal_marker = True

        if item.wire_is_shared:
            # The wire side is one continuous surface shared with another
            # cavity — render just the wire side as a synthetic marker (this
            # cavity's footprint projected onto that surface) instead of
            # making the shared real surface the click target. When it's NOT
            # shared, the real wire surface stays the click target.
            cavity_tab.cavity.obj3d.db_obj.render_wire_marker = True

        # Store the surface indices so the overlay can highlight them when
        # this cavity tab is selected.
        cavity_tab.wire_surf_si = item.wire_surf_si
        cavity_tab.term_surf_si = item.term_surf_si

        # Persist the full coplanar groups so match_cavity_surfaces() can
        # skip its OBB nearest-neighbor heuristic on later loads of this
        # catalog part. Manual (synthetic-marker) cavities have no real
        # terminal surface, so term_surf_indices stays empty for them.
        cavity_part = cavity_tab.cavity.obj3d.db_obj
        cavity_part.wire_surf_indices = item.wire_surf_indices
        cavity_part.terminal_surf_indices = item.term_surf_indices

        if item.name:
            cavity_tab.name = item.name
            self.setTabText(self.indexOf(cavity_tab), item.name)
            cavity_tab.general_ctrl._name_field.setText(item.name)  # NOQA
