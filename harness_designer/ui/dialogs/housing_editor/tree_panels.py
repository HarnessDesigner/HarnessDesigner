# © 2025-2026 Kevin G. Schlosser

"""
The three tree controls of the housing editor's "Cavity Detection" tab.

:class:`PlaneTreePanel` lists the picked wire side or terminal side surfaces
and :class:`CavityTreePanel` lists the detected cavities that have not been
accepted yet.
"""

from typing import TYPE_CHECKING

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from . import analysis_panel as _analysis_panel
from .... import check_types as _check_types


if TYPE_CHECKING:
    from ....utils import mesh_surface as _mesh_surface


# Relative tolerance for the "group by size" tree view: two surfaces with
# the same triangle count are bucketed together when their areas are within
# this fraction of the bucket's reference (first/smallest) member.
_SIZE_GROUP_AREA_TOL = 0.05


@_check_types.do
def _compute_size_buckets(
    surf_idxs: list[int], surfaces: list, areas: dict[int, float],
) -> list[list[int]]:
    """
    Group surfaces of the same size.

    A surface joins a bucket only when its triangle count exactly matches the
    bucket's reference member and its area is within ``_SIZE_GROUP_AREA_TOL`` of
    that member's area.

    Sorting by (triangle count, area) first makes every run of equal triangle
    counts contiguous with non-decreasing area, so a simple forward scan against
    each bucket's first (smallest area) member is sufficient.

    :param surf_idxs: Indexes of the surfaces to group.
    :type surf_idxs: list[int]

    :param surfaces: All surfaces, indexed by surface index.
    :type surfaces: list

    :param areas: Area of every surface named in ``surf_idxs``.
    :type areas: dict[int, float]

    :returns: One list of surface indexes per bucket.
    :rtype: list[list[int]]
    """

    ordered = sorted(
        surf_idxs, key=lambda si: (len(surfaces[si].tri_indices), areas[si]))

    buckets: list[list[int]] = []

    for si in ordered:
        n_tris = len(surfaces[si].tri_indices)
        area = areas[si]

        if buckets:
            ref_si = buckets[-1][0]
            ref_tris = len(surfaces[ref_si].tri_indices)
            ref_area = areas[ref_si]

            if (n_tris == ref_tris and
                    abs(area - ref_area) <= _SIZE_GROUP_AREA_TOL * max(ref_area, 1e-9)):
                buckets[-1].append(si)
                continue

        buckets.append([si])

    return buckets


@_check_types.do
def _make_caption_label(parent: QtWidgets.QWidget, text: str) -> QtWidgets.QLabel:
    """
    Create the sunken caption strip shown above a tree.

    The background is a horizontal gradient from light blue to black.

    :param parent: Parent widget.
    :type parent: :class:`~PySide6.QtWidgets.QWidget`

    :param text: Caption text.
    :type text: str

    :returns: The styled label.
    :rtype: :class:`~PySide6.QtWidgets.QLabel`
    """

    label = QtWidgets.QLabel(text, parent)
    label.setFrameShape(QtWidgets.QFrame.Shape.Panel)
    label.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)
    label.setLineWidth(2)
    label.setAlignment(
        QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter)
    label.setStyleSheet(
        'QLabel {'
        '  background: qlineargradient(x1:0, y1:0, x2:1, y2:0,'
        '    stop:0 #6fa8dc, stop:1 #000000);'
        '  color: #10263d;'
        '  font-weight: bold;'
        '  padding: 1px 8px;'
        # A stylesheet targeting this widget's own background/border takes
        # over ALL of its box-model rendering, so the native
        # setFrameShadow(Sunken) bevel above never actually shows through --
        # border-style: inset is what actually produces a sunken look once
        # a stylesheet is in play.
        '  border-style: inset;'
        '  border-width: 2px;'
        '  border-color: #303030;'
        '}')

    return label


class _TreeControlBase(QtWidgets.QWidget):
    """
    Shared shell of a tree control on the detection tab.

    A gradient caption, a toolbar row filled by the subclass, a sunken multi
    select tree with Delete key removal, reselection of the next row after a
    removal and a small info label.  Arrow key navigation is native to Qt's
    extended selection mode and needs no extra code.

    Subclasses implement:

    * _build_toolbar: Create and return the toolbar widget, placing
                      ``self._btn_remove`` wherever they want it.
    * _flatten_item: Turn a tree item into the integer indexes it stands for.  A
                     leaf is one index, a group node is every index it contains.
    * _perform_removal: Remove those indexes and refresh the tree.

    Signals:

    * selectionChanged: Emits the list of selected indexes.
    * removeRequested: Asks the owner to remove the listed indexes.
    """

    selectionChanged: QtCore.SignalInstance = QtCore.Signal(list)
    removeRequested: QtCore.SignalInstance = QtCore.Signal(list)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, caption: str):
        """
        Build the caption, toolbar, tree and info label.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param caption: Text of the caption strip.
        :type caption: str
        """

        super().__init__(parent)

        self._pending_reselect_index: int | None = None

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(3)

        layout.addWidget(_make_caption_label(self, caption))

        self._btn_remove = QtWidgets.QPushButton('Remove', self)
        self._btn_remove.setEnabled(False)
        self._btn_remove.clicked.connect(self._on_remove)

        layout.addWidget(self._build_toolbar())

        self._tree = QtWidgets.QTreeWidget(self)
        self._tree.setHeaderHidden(True)
        self._tree.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self._tree.setFrameShape(QtWidgets.QFrame.Shape.Panel)
        self._tree.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)
        self._tree.setLineWidth(2)
        self._tree.itemSelectionChanged.connect(self._on_selection_changed)

        layout.addWidget(self._tree, 1)

        self._info_label = QtWidgets.QLabel('', self)
        self._info_label.setWordWrap(True)
        self._info_label.setAlignment(
            QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop)
        # Reserve room for 2 lines up front, rather than sizing to whatever
        # the current text needs -- otherwise a message that happens to
        # wrap to a 2nd line grows this label and, since the tree above it
        # is the only stretchable item in this layout, steals that height
        # back from the tree even though there was already room to spare.
        info_metrics = self._info_label.fontMetrics()
        self._info_label.setMinimumHeight(2 * info_metrics.lineSpacing() + 16)
        layout.addWidget(self._info_label)

        shortcut = QtGui.QShortcut(
            QtGui.QKeySequence(QtCore.Qt.Key.Key_Delete), self._tree)
        shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetShortcut)
        shortcut.activated.connect(self._on_remove)

    # ── subclass hooks ───────────────────────────────────────────────────────

    @_check_types.do
    def _build_toolbar(self) -> QtWidgets.QWidget:
        """
        Create the toolbar widget.  Subclasses must override this.

        :returns: The toolbar widget.
        :rtype: :class:`~PySide6.QtWidgets.QWidget`

        :raises NotImplementedError: Always, in the base class.
        """

        raise NotImplementedError

    @_check_types.do
    def _flatten_item(self, item: QtWidgets.QTreeWidgetItem) -> list[int]:
        """
        Return the indexes a tree item stands for.  Subclasses must override
        this.

        :param item: Tree item.
        :type item: :class:`~PySide6.QtWidgets.QTreeWidgetItem`

        :returns: The indexes.
        :rtype: list[int]

        :raises NotImplementedError: Always, in the base class.
        """

        raise NotImplementedError

    @_check_types.do
    def _perform_removal(self, units: list[int]) -> None:
        """
        Remove the given indexes.  Subclasses must override this.

        :param units: Indexes to remove.
        :type units: list[int]

        :raises NotImplementedError: Always, in the base class.
        """

        raise NotImplementedError

    # ── shared selection / remove / reselect mechanics ──────────────────────

    @_check_types.do
    def _flattened_items(self) -> list[QtWidgets.QTreeWidgetItem]:
        """
        Return the tree items in display order.

        Covers the two levels the trees use, top level items and their children.

        :returns: Each top level item followed by its children.
        :rtype: list[:class:`~PySide6.QtWidgets.QTreeWidgetItem`]
        """

        items: list[QtWidgets.QTreeWidgetItem] = []

        for i in range(self._tree.topLevelItemCount()):
            top = self._tree.topLevelItem(i)
            items.append(top)

            for c in range(top.childCount()):
                items.append(top.child(c))

        return items

    @_check_types.do
    def _selected_units(self) -> list[int]:
        """
        Return the indexes covered by the current selection, without duplicates.

        :returns: The selected indexes.
        :rtype: list[int]
        """

        result: list[int] = []
        seen: set[int] = set()

        for item in self._tree.selectedItems():
            for unit in self._flatten_item(item):
                if unit not in seen:
                    seen.add(unit)
                    result.append(unit)

        return result

    @_check_types.do
    def _on_selection_changed(self) -> None:
        """
        Update the Remove button and emit :attr:`selectionChanged`.
        """

        units = self._selected_units()
        self._btn_remove.setEnabled(bool(units))
        self.selectionChanged.emit(units)

    @_check_types.do
    def has_selection(self) -> bool:
        """
        Test whether any tree row is selected, placeholder rows included.

        :returns: ``True`` if something is selected.
        :rtype: bool
        """

        return bool(self._tree.selectedItems())

    @_check_types.do
    def clear_tree_selection(self) -> None:
        """
        Deselect every tree row.
        """

        self._tree.clearSelection()

    @_check_types.do
    def _on_remove(self) -> None:
        """
        Remove everything that is selected.

        The position of the first selected row is remembered so that the row
        taking its place can be selected after the rebuild.
        """

        units = self._selected_units()
        if not units:
            return

        flat = self._flattened_items()
        selected = set(self._tree.selectedItems())
        positions = [i for i, it in enumerate(flat) if it in selected]
        self._pending_reselect_index = min(positions) if positions else None

        self._perform_removal(units)

    @_check_types.do
    def _restore_selection_after_rebuild(self) -> None:
        """
        Select the row that took the place of the removed selection.
        """

        if self._pending_reselect_index is None:
            return

        flat = self._flattened_items()
        if flat:
            idx = min(self._pending_reselect_index, len(flat) - 1)
            flat[idx].setSelected(True)
            self._tree.setCurrentItem(flat[idx])

        self._pending_reselect_index = None

    @_check_types.do
    def set_info(self, text: str) -> None:
        """
        Show a message in the info label.

        :param text: Message, an empty string clears the label.
        :type text: str
        """

        self._info_label.setText(text)


class PlaneTreePanel(_TreeControlBase):
    """
    Surface tree of one side, either wire side or terminal side.

    "By Plane" view: top level (bold) nodes are one plane group per coplanar
    click, labelled "Plane N - X surfaces", each expanding to its individual
    surfaces ("Surface M - Y tris").

    "By Size" view: plane grouping is ignored.  Top level (bold) nodes are
    buckets of surfaces with the same triangle count and a close (within
    tolerance) area, labelled "Size N - X surfaces (...)", each expanding to its
    members.

    Selection follows the standard Qt extended selection rules: click selects
    only that item, ctrl+click toggles one item and shift+click selects a range.
    Remove removes every surface covered by the selection (a selected group or
    bucket node covers every surface it contains).

    The terminal side also lists the hand drawn cavities and offers drawing,
    hole selection and individual terminal picking.

    Signals:

    * drawCavitiesRequested: Emits a plane group index to open the 2D paint
                             dialog (:mod:`~.cavity_paint_dialog`) on that
                             plane.
    * removeManualRequested: Emits indexes into the dialog's manual cavity list.
    * invertHolesRequested: Emits plane group indexes whose "select holes
                            instead of the surface" state should be toggled.
    * removeAllRequested: "Remove All" was clicked on the wire side.
    * clearTerminalsRequested: "Remove All" was clicked on the terminal side.
    * addTerminalToggled: Emits the state of the "Add Terminal" button.
    """

    # Emitted with a term_plane_groups index when the user asks to open the
    # 2-D paint dialog (cavity_paint_dialog.CavityPaintDialog) on that plane.
    drawCavitiesRequested: QtCore.SignalInstance = QtCore.Signal(int)
    # Indices into the dialog's manual_cavities list, from a selection in
    # this tree's "Manually Drawn Cavities" section.
    removeManualRequested: QtCore.SignalInstance = QtCore.Signal(list)
    # Plane-group indices whose "select holes instead of the surface" state
    # should be toggled (terminal side only).
    invertHolesRequested: QtCore.SignalInstance = QtCore.Signal(list)
    removeAllRequested: QtCore.SignalInstance = QtCore.Signal()
    clearTerminalsRequested: QtCore.SignalInstance = QtCore.Signal()
    addTerminalToggled: QtCore.SignalInstance = QtCore.Signal(bool)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, is_terminal: bool, caption: str):
        """
        Build the tree for one side of the housing.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param is_terminal: ``True`` for the terminal side tree.
        :type is_terminal: bool

        :param caption: Text of the caption strip.
        :type caption: str
        """

        self._is_terminal = is_terminal
        self._view_mode: str = 'plane'  # 'plane' | 'size'

        # Cached from the last load() call, so switching view modes can
        # rebuild the tree locally without asking the dialog again.
        self._groups: list[list[int]] = []
        self._surfaces: list["_mesh_surface.Surface"] = []
        self._areas: dict[int, float] = {}
        # group index -> number of holes selected in place of that plane's
        # surface(s); a group appears here only while it is inverted.
        self._group_holes: dict[int, int] = {}
        # Manually-drawn (paint-dialog) cavities, terminal side only --
        # shown as their own "Manually Drawn Cavities" section so each one
        # can be selected/removed individually instead of only via the
        # whole-side "Remove All".
        self._manual_cavities: list[dict] = []

        # Populated by _build_toolbar(); terminal-only widgets stay None on
        # the wire instance.
        self._btn_by_plane: QtWidgets.QPushButton | None = None
        self._btn_by_size: QtWidgets.QPushButton | None = None
        self._btn_remove_all: QtWidgets.QPushButton | None = None
        self._btn_draw_cavities: QtWidgets.QPushButton | None = None
        self._btn_terminal: QtWidgets.QPushButton | None = None
        self._btn_clear_terminals: QtWidgets.QPushButton | None = None

        super().__init__(parent, caption)

        self._tree.setContextMenuPolicy(
            QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._on_ctx_menu)

    # ── toolbar ───────────────────────────────────────────────────────────────

    @_check_types.do
    def _build_toolbar(self) -> QtWidgets.QWidget:
        """
        Create the view mode, remove and terminal side buttons.

        :returns: The toolbar widget.
        :rtype: :class:`~PySide6.QtWidgets.QWidget`
        """

        container = QtWidgets.QWidget(self)
        outer = QtWidgets.QVBoxLayout(container)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(2)

        row1 = QtWidgets.QHBoxLayout()
        self._btn_by_plane = QtWidgets.QPushButton('By Plane', container)
        self._btn_by_size = QtWidgets.QPushButton('By Size', container)

        for btn in (self._btn_by_plane, self._btn_by_size):
            btn.setCheckable(True)
            btn.setAutoExclusive(True)

        self._btn_by_plane.setChecked(True)
        self._btn_by_plane.toggled.connect(self._on_view_mode_toggled)
        self._btn_by_size.toggled.connect(self._on_view_mode_toggled)

        row1.addWidget(self._btn_by_plane)
        row1.addWidget(self._btn_by_size)
        row1.addStretch(1)
        row1.addWidget(self._btn_remove)

        if self._is_terminal:
            # "Remove All" here clears every terminal plane, individual
            # terminal, and manual cavity draw -- kept under the same
            # attribute/signal name (clearTerminalsRequested) as before,
            # just relabeled and moved up next to Remove for parity with
            # the wire panel's own Remove All.
            self._btn_clear_terminals = QtWidgets.QPushButton('Remove All', container)
            self._btn_clear_terminals.clicked.connect(self.clearTerminalsRequested)
            row1.addWidget(self._btn_clear_terminals)
        else:
            self._btn_remove_all = QtWidgets.QPushButton('Remove All', container)
            self._btn_remove_all.clicked.connect(self.removeAllRequested)
            row1.addWidget(self._btn_remove_all)

        outer.addLayout(row1)

        if self._is_terminal:
            row2 = QtWidgets.QHBoxLayout()

            self._btn_draw_cavities = QtWidgets.QPushButton('Draw Cavities...', container)
            self._btn_terminal = QtWidgets.QPushButton('Add Terminal', container)

            self._btn_draw_cavities.setEnabled(False)
            self._btn_terminal.setCheckable(True)

            self._btn_draw_cavities.clicked.connect(self._emit_draw_cavities)
            self._btn_terminal.toggled.connect(self.addTerminalToggled)

            row2.addWidget(self._btn_draw_cavities)
            row2.addWidget(self._btn_terminal)
            row2.addStretch(1)
            outer.addLayout(row2)

        return container

    @_check_types.do
    def set_add_terminal_checked(self, flag: bool) -> None:
        """
        Set the "Add Terminal" button state from code.

        Used by the dialog to coordinate its pick modes.  Signals are blocked so
        that :attr:`addTerminalToggled` is not emitted.  Does nothing on the
        wire side.

        :param flag: New checked state.
        :type flag: bool
        """

        if self._btn_terminal is None:
            return

        self._btn_terminal.blockSignals(True)
        self._btn_terminal.setChecked(flag)
        self._btn_terminal.blockSignals(False)

    @_check_types.do
    def _emit_draw_cavities(self) -> None:
        """
        Ask to draw cavities on the selected plane, if exactly one is selected.
        """

        g = self._single_selected_plane_group()
        if g is not None:
            self.drawCavitiesRequested.emit(g)

    @_check_types.do
    def _single_selected_plane_group(self) -> int | None:
        """
        Return the index of the only selected plane group node.

        Used for the enabled state of the "Draw Cavities..." button and for its
        click handler.

        :returns: The group index, or ``None`` unless the view is "By Plane" and
                  exactly one row, a plane group, is selected.
        :rtype: int | None
        """

        if self._view_mode != 'plane':
            return None

        items = self._tree.selectedItems()
        if len(items) != 1:
            return None

        kind, payload = items[0].data(0, QtCore.Qt.ItemDataRole.UserRole)
        if kind != 'plane_group':
            return None

        return payload

    # ── load / rebuild ───────────────────────────────────────────────────────

    @_check_types.do
    def load(
        self,
        groups: list[list[int]],
        surfaces: list["_mesh_surface.Surface"],
        areas: dict[int, float],
        group_holes: dict[int, int] | None = None,
        manual_cavities: list[dict] | None = None,
    ) -> None:
        """
        Rebuild the tree from the plane groups.

        The data is cached so that the view mode can be switched without asking
        the dialog again.

        :param groups: ``groups[g]`` is the list of surface indexes of plane
                       group g.
        :type groups: list[list[int]]

        :param surfaces: The full surface list of the picker, for the triangle
                         counts.
        :type surfaces: list[:class:`~harness_designer.utils.mesh_surface.Surface`]

        :param areas: World space area of every surface index in ``groups``,
                      used by the "By Size" view.
        :type areas: dict[int, float]

        :param group_holes: Number of holes selected in place of the surface(s),
                            keyed by the index of each inverted plane group.
        :type group_holes: dict[int, int] | None

        :param manual_cavities: Terminal side only.  The dialog's hand drawn
                                cavities, shown in their own section below the
                                plane groups.
        :type manual_cavities: list[dict] | None
        """

        self._groups = groups
        self._surfaces = surfaces
        self._areas = areas

        if group_holes is None:
            self._group_holes = {}
        else:
            self._group_holes = dict(group_holes)

        self._manual_cavities = list(manual_cavities) if manual_cavities else []

        self._rebuild_tree()
        self._restore_selection_after_rebuild()
        self._on_selection_changed()

    @_check_types.do
    def _rebuild_tree(self) -> None:
        """
        Refill the tree for the current view mode.

        A placeholder row is shown when there is nothing to list.
        """

        self._tree.clear()

        if not self._groups and not self._manual_cavities:
            self._add_placeholder()
            return

        if self._groups:
            if self._view_mode == 'size':
                self._build_size_tree()
            else:
                self._build_plane_tree()

        if self._is_terminal and self._manual_cavities:
            self._build_manual_cavity_tree()

    @_check_types.do
    def _add_placeholder(self) -> None:
        """
        Add the "Click me to add surfaces." row.

        Selecting it is how pick mode is entered while the tree is still empty.
        """

        item = QtWidgets.QTreeWidgetItem(self._tree, ['Click me to add surfaces.'])
        item.setData(0, QtCore.Qt.ItemDataRole.UserRole, ('placeholder', None))

        font = item.font(0)
        font.setItalic(True)
        item.setFont(0, font)

    @_check_types.do
    def select_last_top_level(self) -> None:
        """
        Select the last top level row.

        Keeps this tree "active" right after a pick on the 3D canvas adds or
        removes a plane.  The dialog's pick mode is derived from tree selection,
        so without this the rebuilt, unselected tree would drop back out of pick
        mode after one click.
        """

        n = self._tree.topLevelItemCount()
        if n:
            item = self._tree.topLevelItem(n - 1)
            item.setSelected(True)
            self._tree.setCurrentItem(item)

    @_check_types.do
    def select_groups(self, group_idxs: list[int]) -> None:
        """
        Reselect the nodes of the given plane groups.

        Used after a rebuild that would otherwise drop the selection.  Does
        nothing in the "By Size" view.

        :param group_idxs: Plane group indexes.
        :type group_idxs: list[int]
        """

        if self._view_mode != 'plane':
            return

        for g in group_idxs:
            if 0 <= g < self._tree.topLevelItemCount():
                item = self._tree.topLevelItem(g)
                item.setSelected(True)
                self._tree.setCurrentItem(item)

    @_check_types.do
    def _build_plane_tree(self) -> None:
        """
        Add one expanded node per plane group with a child per surface.
        """

        for g, group in enumerate(self._groups):
            n = len(group)

            label = f'Plane {g + 1}  —  {n} surface{"s" if n != 1 else ""}'

            if g in self._group_holes:
                n_holes = self._group_holes[g]
                label += f'  —  {n_holes} hole{"s" if n_holes != 1 else ""} selected'

            parent_item = QtWidgets.QTreeWidgetItem(self._tree, [label])

            parent_item.setData(
                0, QtCore.Qt.ItemDataRole.UserRole, ('plane_group', g))

            font = parent_item.font(0)
            font.setBold(True)
            parent_item.setFont(0, font)

            for s, si in enumerate(group):
                n_tris = len(self._surfaces[si].tri_indices)

                if self._is_terminal:
                    area = self._areas.get(si, 0.0)
                    label = (f'  Surface {s + 1}  —  {n_tris}'
                             f' tri{"s" if n_tris != 1 else ""}, area ≈ {area:.3g}')
                else:
                    label = (f'  Surface {s + 1}  —  {n_tris}'
                             f' tri{"s" if n_tris != 1 else ""}')

                child = QtWidgets.QTreeWidgetItem(parent_item, [label])

                child.setData(
                    0, QtCore.Qt.ItemDataRole.UserRole, ('surface', si))

            parent_item.setExpanded(True)

    @_check_types.do
    def _build_size_tree(self) -> None:
        """
        Add one expanded node per size bucket with a child per surface.
        """

        all_idxs = [si for group in self._groups for si in group]
        buckets = _compute_size_buckets(all_idxs, self._surfaces, self._areas)

        for b, bucket in enumerate(buckets):
            n = len(bucket)
            n_tris = len(self._surfaces[bucket[0]].tri_indices)
            area = self._areas[bucket[0]]

            parent_item = QtWidgets.QTreeWidgetItem(
                self._tree,
                [f'Size {b + 1}  —  {n} surface{"s" if n != 1 else ""}'
                 f'  ({n_tris} tri{"s" if n_tris != 1 else ""}, area ≈ {area:.3g})'])

            parent_item.setData(
                0, QtCore.Qt.ItemDataRole.UserRole, ('size_bucket', list(bucket)))

            font = parent_item.font(0)
            font.setBold(True)
            parent_item.setFont(0, font)

            for s, si in enumerate(bucket):
                child = QtWidgets.QTreeWidgetItem(
                    parent_item, [f'  Surface {s + 1}'])

                child.setData(
                    0, QtCore.Qt.ItemDataRole.UserRole, ('surface', si))

            parent_item.setExpanded(True)

    @staticmethod
    @_check_types.do
    def _manual_cavity_label(i: int, m: dict) -> str:
        """
        Build the row text of a hand drawn cavity.

        :param i: Index of the cavity, shown one based.
        :type i: int

        :param m: Cavity as a ``{'kind', 'params'}`` dict.
        :type m: dict

        :returns: Label with the shape, number and dimensions.
        :rtype: str
        """

        p = m['params']

        if m['kind'] == 'circle':
            dims = f"r={float(p['radius']):.3f}"
            shape = 'Circle'
        else:
            dims = f"{float(p['half_w']) * 2:.3f} x {float(p['half_h']) * 2:.3f}"
            shape = 'Rectangle'

        return f'  {shape} {i + 1}  —  {dims}'

    @_check_types.do
    def _build_manual_cavity_tree(self) -> None:
        """
        Add the "Manually Drawn Cavities" section.
        """

        header = QtWidgets.QTreeWidgetItem(self._tree, ['Manually Drawn Cavities'])
        header.setData(0, QtCore.Qt.ItemDataRole.UserRole, ('manual_header', None))

        font = header.font(0)
        font.setBold(True)
        header.setFont(0, font)

        for i, m in enumerate(self._manual_cavities):
            child = QtWidgets.QTreeWidgetItem(header, [self._manual_cavity_label(i, m)])
            child.setData(0, QtCore.Qt.ItemDataRole.UserRole, ('manual_cavity', i))

        header.setExpanded(True)

    # ── base-class hooks ─────────────────────────────────────────────────────

    @_check_types.do
    def _flatten_item(self, item: QtWidgets.QTreeWidgetItem) -> list[int]:
        """
        Return the indexes a tree item stands for.

        Surface indexes are zero or positive.  A hand drawn cavity is returned
        as ``-(index + 1)`` so that it can travel through the same list and
        signal plumbing as the surface indexes without colliding with one.
        :meth:`_perform_removal` decodes it again.

        :param item: Tree item.
        :type item: :class:`~PySide6.QtWidgets.QTreeWidgetItem`

        :returns: The indexes, empty for the placeholder and section header
                  rows.
        :rtype: list[int]
        """

        kind, payload = item.data(0, QtCore.Qt.ItemDataRole.UserRole)

        if kind == 'surface':
            return [payload]
        if kind == 'plane_group':
            return list(self._groups[payload])
        if kind == 'size_bucket':
            return list(payload)
        if kind == 'manual_cavity':
            # Negative-encoded so it can travel through the same
            # int-list units/removeRequested plumbing as real surface
            # indices (always >= 0) without ever colliding with one --
            # _perform_removal below decodes it back out.
            return [-(payload + 1)]

        return []

    @_check_types.do
    def _perform_removal(self, units: list[int]) -> None:
        """
        Ask the dialog to remove surfaces and hand drawn cavities.

        :param units: Indexes as produced by :meth:`_flatten_item`.
        :type units: list[int]
        """

        surface_units = [u for u in units if u >= 0]
        manual_idxs = sorted({-(u + 1) for u in units if u < 0}, reverse=True)

        if surface_units:
            self.removeRequested.emit(surface_units)
        if manual_idxs:
            self.removeManualRequested.emit(manual_idxs)

    # ── misc handlers ────────────────────────────────────────────────────────

    @_check_types.do
    def _on_view_mode_toggled(self, _checked: bool) -> None:
        """
        Switch between the "By Plane" and "By Size" views.

        :param _checked: New state of the button that toggled.  Not used.
        :type _checked: bool
        """

        if self._btn_by_size is not None and self._btn_by_size.isChecked():
            self._view_mode = 'size'
        else:
            self._view_mode = 'plane'

        self._rebuild_tree()
        self._on_selection_changed()

    @_check_types.do
    def _on_selection_changed(self) -> None:
        """
        Handle a selection change and update the draw button.
        """

        super()._on_selection_changed()
        self._update_draw_cavities_enabled()

    @_check_types.do
    def _update_draw_cavities_enabled(self) -> None:
        """
        Enable "Draw Cavities..." only while a single plane group is selected.
        """

        if self._btn_draw_cavities is None:
            return

        self._btn_draw_cavities.setEnabled(
            self._single_selected_plane_group() is not None)

    @_check_types.do
    def _selected_plane_groups(self) -> list[int]:
        """
        Return the indexes of every selected plane group node.

        :returns: Sorted group indexes.
        :rtype: list[int]
        """

        result: list[int] = []

        for item in self._tree.selectedItems():
            kind, payload = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
            if kind == 'plane_group':
                result.append(payload)

        return sorted(result)

    @_check_types.do
    def _on_ctx_menu(self, pos: QtCore.QPoint) -> None:
        """
        Show the right click menu of the tree.

        Right clicking outside the selection replaces the selection with that
        row, right clicking inside a multi selection keeps it so that "Remove"
        acts on all of it.  In the terminal side "By Plane" view the menu also
        offers drawing cavities on the plane and switching between surface and
        hole selection.

        :param pos: Position of the click in tree coordinates.
        :type pos: :class:`~PySide6.QtCore.QPoint`
        """

        item = self._tree.itemAt(pos)
        if item is None:
            return

        # Right-clicking an item outside the current selection replaces the
        # selection with just that item; right-clicking within an existing
        # multi-selection leaves it intact so "Remove" acts on all of it.
        if item not in self._tree.selectedItems():
            self._tree.clearSelection()
            item.setSelected(True)
            self._tree.setCurrentItem(item)

        kind, payload = item.data(0, QtCore.Qt.ItemDataRole.UserRole)

        menu = QtWidgets.QMenu(self._tree)
        act = menu.addAction('Remove')
        act.triggered.connect(self._on_remove)

        if (self._is_terminal and self._view_mode == 'plane' and
                kind == 'plane_group'):
            menu.addSeparator()
            act = menu.addAction('Draw Cavities on Surface...')
            act.triggered.connect(
                lambda: self.drawCavitiesRequested.emit(payload))

        if self._is_terminal and self._view_mode == 'plane':
            group_idxs = self._selected_plane_groups()

            if group_idxs:
                menu.addSeparator()

                if all(g in self._group_holes for g in group_idxs):
                    act = menu.addAction('Select Surface (Undo Hole Selection)')
                else:
                    act = menu.addAction('Select Holes Instead of Surface')

                act.triggered.connect(
                    lambda: self.invertHolesRequested.emit(group_idxs))

        menu.exec(self._tree.mapToGlobal(pos))


class CavityTreePanel(_TreeControlBase):
    """
    Flat list of detected cavities that have not been committed yet.

    One row per :class:`~.analysis_panel.AnalysisItem`.  There is no plane or
    size grouping, a handful of finished cavities has nothing to be grouped by.

    Signals:

    * removeAllRequested: "Remove All" was clicked.
    """

    removeAllRequested: QtCore.SignalInstance = QtCore.Signal()

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, caption: str):
        """
        Build an empty cavity list.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param caption: Text of the caption strip.
        :type caption: str
        """

        self._items: list[_analysis_panel.AnalysisItem] = []

        super().__init__(parent, caption)

    # ── toolbar ───────────────────────────────────────────────────────────────

    @_check_types.do
    def _build_toolbar(self) -> QtWidgets.QWidget:
        """
        Create the "Remove" and "Remove All" buttons.

        :returns: The toolbar widget.
        :rtype: :class:`~PySide6.QtWidgets.QWidget`
        """

        container = QtWidgets.QWidget(self)
        row = QtWidgets.QHBoxLayout(container)
        row.setContentsMargins(0, 0, 0, 0)

        btn_remove_all = QtWidgets.QPushButton('Remove All', container)
        btn_remove_all.clicked.connect(self.removeAllRequested)

        row.addStretch(1)
        row.addWidget(self._btn_remove)
        row.addWidget(btn_remove_all)

        return container

    # ── public ────────────────────────────────────────────────────────────────

    @_check_types.do
    def load(self, items: list[_analysis_panel.AnalysisItem]) -> None:
        """
        Replace the list and select the first item.

        :param items: Detected cavities.
        :type items: list[:class:`~harness_designer.ui.dialogs.housing_editor.analysis_panel.AnalysisItem`]
        """

        self._items = list(items)
        self._pending_reselect_index = None
        self._rebuild_tree()

        if self._items:
            first = self._tree.topLevelItem(0)
            first.setSelected(True)
            self._tree.setCurrentItem(first)

        self._on_selection_changed()

    @_check_types.do
    def items(self) -> list[_analysis_panel.AnalysisItem]:
        """
        Return the listed cavities.

        :returns: A copy of the list.
        :rtype: list[:class:`~harness_designer.ui.dialogs.housing_editor.analysis_panel.AnalysisItem`]
        """

        return list(self._items)

    # ── rebuild ───────────────────────────────────────────────────────────────

    @staticmethod
    @_check_types.do
    def _label(i: int, item: _analysis_panel.AnalysisItem) -> str:
        """
        Build the row text of a detected cavity.

        :param i: Row index, shown one based.
        :type i: int

        :param item: Detected cavity.
        :type item: :class:`~harness_designer.ui.dialogs.housing_editor.analysis_panel.AnalysisItem`

        :returns: Label with the number, name, shape and dimensions.
        :rtype: str
        """

        if item.kind == 'circle':
            dims = f'r={item.radius:.3f}'
        else:
            dims = f'{item.half_w * 2:.3f} × {item.half_h * 2:.3f}'

        return f'[{i + 1}]  {item.name} — {item.kind}  ({dims})'

    @_check_types.do
    def _rebuild_tree(self) -> None:
        """
        Refill the tree from the item list.
        """

        self._tree.clear()

        for i, item in enumerate(self._items):
            row = QtWidgets.QTreeWidgetItem(self._tree, [self._label(i, item)])
            row.setData(0, QtCore.Qt.ItemDataRole.UserRole, ('item', i))

    @_check_types.do
    def refresh_labels(self) -> None:
        """
        Rewrite the row texts after items were edited in place.
        """

        for i in range(self._tree.topLevelItemCount()):
            row = self._tree.topLevelItem(i)
            row.setText(0, self._label(i, self._items[i]))

    # ── base-class hooks ─────────────────────────────────────────────────────

    @_check_types.do
    def _flatten_item(self, item: QtWidgets.QTreeWidgetItem) -> list[int]:
        """
        Return the item index of a row.

        :param item: Tree row.
        :type item: :class:`~PySide6.QtWidgets.QTreeWidgetItem`

        :returns: A list holding that one index.
        :rtype: list[int]
        """

        _kind, payload = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
        return [payload]

    @_check_types.do
    def _perform_removal(self, units: list[int]) -> None:
        """
        Delete rows from the list and keep a sensible selection.

        :param units: Item indexes to delete.
        :type units: list[int]
        """

        for i in sorted(set(units), reverse=True):
            if 0 <= i < len(self._items):
                self._items.pop(i)

        self._rebuild_tree()
        self._restore_selection_after_rebuild()
        self._on_selection_changed()
