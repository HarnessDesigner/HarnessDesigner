# © 2025-2026 Kevin G. Schlosser

"""Dialog for re-routing wires between transition output branches via drag-and-drop."""

import math
from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtWidgets, QtCore, QtGui

from . import dialog_base as _dialog_base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui
    from ...database.global_db import color as _global_color
    from ...database.global_db import transition_branch as _global_transition_branch
    from ...database.project_db import pjt_concentric_wire as _pjt_concentric_wire
    from ...database.project_db import pjt_transition as _pjt_transition
    from ...database.project_db import pjt_transition_branch as _pjt_transition_branch
    from ...objects.objects_3d import transition as _transition_3d


# ---------------------------------------------------------------------------
# Wire label helpers
# ---------------------------------------------------------------------------

@_check_types.do
def _color_name(color_obj: _Union["_global_color.Color", None]) -> str:
    """
    Get the display name of a color.

    :param color_obj: The color, or ``None``.
    :type color_obj: :class:`~harness_designer.database.global_db.color.Color` | None

    :returns: The color's name, or ``'None'``.
    :rtype: str
    """

    if color_obj is None:
        return 'None'

    return str(color_obj.name)


@_check_types.do
def _wire_label(conc_wire: "_pjt_concentric_wire.PJTConcentricWire") -> str:
    """
    Build the list text for one wire.

    The text has the circuit name, conductor count, size in mm² and AWG, and the
    primary and stripe colors.

    :param conc_wire: The concentric wire.
    :type conc_wire: :class:`~harness_designer.database.project_db.pjt_concentric_wire.PJTConcentricWire`

    :returns: The label.
    :rtype: str
    """

    pjt_wire = conc_wire.wire
    part = pjt_wire.part

    circuit = pjt_wire.circuit
    circuit_name = circuit.name if circuit is not None else '?'

    nc = part.num_conductors if part is not None else 1
    size_mm2 = part.size_mm2 if part is not None else 0.0
    size_awg = part.size_awg if part is not None else 0

    primary = _color_name(part.color if part is not None else None)
    stripe = _color_name(part.stripe_color if part is not None else None)

    label = f'{circuit_name}  ·  {nc}C  ·  {size_mm2:.2f}mm²({size_awg}AWG)  ·  {primary}/{stripe}'
    return label


@_check_types.do
def _branch_db(transition_db: "_pjt_transition.PJTTransition", branch_id: int) -> _Union["_pjt_transition_branch.PJTTransitionBranch", None]:
    """
    Get the database object of a transition's output branch.

    Each branch property is accessed explicitly (no string built attribute lookup);
    each ``branchN`` property is a lazy, cached row lookup.

    :param transition_db: The transition.
    :type transition_db: :class:`~harness_designer.database.project_db.pjt_transition.PJTTransition`

    :param branch_id: Branch number, 2 to 6.
    :type branch_id: int

    :returns: The branch, or ``None`` for any other number.
    :rtype: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch` | None
    """

    # Explicit per-branch access (no string-built attribute lookup); each
    # branchN property is the same lazy, cached row lookup as before.
    if branch_id == 2:
        return transition_db.branch2
    if branch_id == 3:
        return transition_db.branch3
    if branch_id == 4:
        return transition_db.branch4
    if branch_id == 5:
        return transition_db.branch5
    if branch_id == 6:
        return transition_db.branch6
    return None


@_check_types.do
def _effective_diameter(conc_wires: list["_pjt_concentric_wire.PJTConcentricWire"], g_branch: "_global_transition_branch.TransitionBranch") -> float:
    """
    Estimate the diameter of a branch's packed wires.

    The wires' cross-section areas are summed with 15 percent added for packing
    gaps. The result is never less than the branch's minimum diameter.

    :param conc_wires: The wires in the branch.
    :type conc_wires: list[:class:`~harness_designer.database.project_db.pjt_concentric_wire.PJTConcentricWire`]

    :param g_branch: The catalog branch.
    :type g_branch: :class:`~harness_designer.database.global_db.transition_branch.TransitionBranch`

    :returns: The diameter in mm.
    :rtype: float
    """

    total_area = 0.0
    for cw in conc_wires:
        od = cw.wire.part.od_mm if cw.wire.part else 0.0
        total_area += math.pi * (od / 2.0) ** 2
    if not conc_wires:
        return float(g_branch.min_dia)
    return max(2.0 * math.sqrt(total_area * 1.15 / math.pi), float(g_branch.min_dia))


# ---------------------------------------------------------------------------
# Custom QListWidget with drop-target tracking
# ---------------------------------------------------------------------------

_MIME_TYPE = 'application/x-transition-wire'


class _WireList(QtWidgets.QListWidget):
    """
    A list that accepts wire drops from the other branch lists of the dialog.

    Signals:

    * wire_moved: The concentric wire, the list it came from and the list it was
                  dropped on.
    """

    wire_moved = QtCore.Signal(object, object, object)  # (conc_wire, src_list, dst_list)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None):
        """
        Set up drag and drop.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget | None
        """

        super().__init__(parent)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(QtCore.Qt.DropAction.MoveAction)

    @_check_types.do
    def startDrag(self, supported_actions: QtCore.Qt.DropActions) -> None:
        """
        Start dragging the current item with the dialog's wire MIME type.

        :param supported_actions: Drop actions the model supports, not used; a move is
                                  always offered.
        :type supported_actions: QtCore.Qt.DropActions
        """

        item = self.currentItem()
        if item is None:
            return
        mime = QtCore.QMimeData()
        mime.setData(_MIME_TYPE, b'1')
        drag = QtGui.QDrag(self)
        drag.setMimeData(mime)
        drag.exec(QtCore.Qt.DropAction.MoveAction)

    @_check_types.do
    def dragEnterEvent(self, event: QtGui.QDragEnterEvent) -> None:
        """
        Accept a wire dragged in from another list.

        :param event: The drag enter event.
        :type event: QtGui.QDragEnterEvent
        """

        if event.source() is not self and event.mimeData().hasFormat(_MIME_TYPE):
            event.acceptProposedAction()
        else:
            event.ignore()

    @_check_types.do
    def dragMoveEvent(self, event: QtGui.QDragMoveEvent) -> None:
        """
        Accept a wire dragged over from another list.

        :param event: The drag move event.
        :type event: QtGui.QDragMoveEvent
        """

        if event.source() is not self and event.mimeData().hasFormat(_MIME_TYPE):
            event.acceptProposedAction()
        else:
            event.ignore()

    @_check_types.do
    def dropEvent(self, event: QtGui.QDropEvent) -> None:
        """
        Report a wire dropped from another list with ``wire_moved``.

        The lists are not changed here.

        :param event: The drop event.
        :type event: QtGui.QDropEvent
        """

        src = event.source()
        if src is self or not isinstance(src, _WireList):
            event.ignore()
            return
        item = src.currentItem()
        if item is None:
            event.ignore()
            return
        conc_wire = item.data(QtCore.Qt.ItemDataRole.UserRole)
        if conc_wire is None:
            event.ignore()
            return

        event.acceptProposedAction()
        self.wire_moved.emit(conc_wire, src, self)


# ---------------------------------------------------------------------------
# Branch group box: title bar + capacity label + list
# ---------------------------------------------------------------------------

class _BranchGroup(QtWidgets.QGroupBox):
    """
    The box of one branch: a capacity label and the list of its wires.

    Public attributes:

    * branch_db: The project branch.
    * g_branch: The catalog branch.
    * list_widget: The wire list.
    """

    @_check_types.do
    def __init__(self, branch_idx: int, branch_db: "_pjt_transition_branch.PJTTransitionBranch", g_branch: "_global_transition_branch.TransitionBranch", parent: QtWidgets.QWidget | None = None):
        """
        Build the box of a branch.

        :param branch_idx: Branch number, used in the title.
        :type branch_idx: int

        :param branch_db: The project branch.
        :type branch_db: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`

        :param g_branch: The catalog branch.
        :type g_branch: :class:`~harness_designer.database.global_db.transition_branch.TransitionBranch`

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget | None
        """

        label = f'Branch {branch_idx}'
        super().__init__(label, parent)
        self.branch_db = branch_db
        self.g_branch = g_branch

        inner = QtWidgets.QVBoxLayout(self)
        inner.setContentsMargins(4, 4, 4, 4)
        inner.setSpacing(4)

        self._cap_label = QtWidgets.QLabel(self)
        self._cap_label.setAlignment(
            QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
        inner.addWidget(self._cap_label)

        self.list_widget = _WireList(self)
        inner.addWidget(self.list_widget, 1)

        self._update_capacity_label()

    # ------------------------------------------------------------------

    @_check_types.do
    def _conc_wires(self) -> list:
        """
        Get the wires of all layers of the branch's concentric.

        :returns: The concentric wires, empty when the branch has no concentric.
        :rtype: list
        """

        try:
            conc = self.branch_db.concentric
        except (IndexError, KeyError):
            return []
        if conc is None:
            return []
        wires = []
        for layer in conc.layers:
            wires.extend(layer.wires)
        return wires

    @_check_types.do
    def _update_capacity_label(self) -> None:
        """
        Show the used and maximum diameter of the branch.

        The text is red when the maximum is exceeded and green otherwise.
        """

        cw = self._conc_wires()
        used = _effective_diameter(cw, self.g_branch)
        max_d = float(self.g_branch.max_dia)
        pct = min(100.0, used / max_d * 100.0) if max_d > 0 else 0.0
        self._cap_label.setText(
            f'{used:.2f} mm / {max_d:.2f} mm  ({pct:.0f}%)')
        if used > max_d:
            self._cap_label.setStyleSheet('color: #e84040;')
        else:
            self._cap_label.setStyleSheet('color: #40c040;')

    @_check_types.do
    def rebuild_list(self) -> None:
        """
        Fill the list with the branch's wires and update the capacity label.
        """

        self.list_widget.clear()
        for cw in self._conc_wires():
            item = QtWidgets.QListWidgetItem(_wire_label(cw))
            item.setData(QtCore.Qt.ItemDataRole.UserRole, cw)
            item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsDragEnabled)
            self.list_widget.addItem(item)
        self._update_capacity_label()


# ---------------------------------------------------------------------------
# Main dialog
# ---------------------------------------------------------------------------

class TransitionRoutingDialog(_dialog_base.BaseDialog):
    """
    Show one wire list per output branch and let wires be dragged between them.

    A move is written to the database as soon as it is made.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame", transition_3d: "_transition_3d.Transition"):
        """
        Build the dialog for a transition.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`

        :param transition_3d: The transition to route.
        :type transition_3d: :class:`~harness_designer.objects.objects_3d.transition.Transition`
        """

        super().__init__(parent, 'Route Wires', size=(780, 520))
        self._transition_3d = transition_3d
        self._branch_groups: list[_BranchGroup] = []
        self._build_ui(transition_3d)

    @_check_types.do
    def _build_ui(self, transition_3d: "_transition_3d.Transition") -> None:
        """
        Add a branch box for every output branch of the transition.

        :param transition_3d: The transition to route.
        :type transition_3d: :class:`~harness_designer.objects.objects_3d.transition.Transition`
        """

        transition_db = transition_3d.db_obj
        g_transition = transition_db.part
        g_branches = g_transition.branches  # list, index 0 = trunk (branch_id 1)

        branch_count = g_transition.branch_count

        scroll = QtWidgets.QScrollArea(self.panel)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(
            QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(
            QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        container = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(container)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(8)

        for branch_id in range(2, branch_count + 1):
            # g_branches is 0-indexed; branch_id 2 → index 1, etc.
            g_branch = g_branches[branch_id - 1]

            branch_db = _branch_db(transition_db, branch_id)
            if branch_db is None:
                continue

            grp = _BranchGroup(branch_id, branch_db, g_branch, container)
            grp.list_widget.wire_moved.connect(self._on_wire_moved)
            grp.rebuild_list()
            row.addWidget(grp)
            self._branch_groups.append(grp)

        scroll.setWidget(container)

        panel_layout = QtWidgets.QVBoxLayout(self.panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.addWidget(scroll)

    # ------------------------------------------------------------------

    @_check_types.do
    def _on_wire_moved(self, conc_wire: "_pjt_concentric_wire.PJTConcentricWire", src_list: _WireList, dst_list: _WireList) -> None:
        """
        Move a wire to the branch it was dropped on.

        The wire is put in the first layer of the destination branch's concentric, the
        layer wire counts and branch and layer diameters are updated, the 3D
        transition is rebuilt and both lists are refreshed. Nothing happens when the
        destination has no concentric layer.

        :param conc_wire: The wire that was dropped.
        :type conc_wire: :class:`~harness_designer.database.project_db.pjt_concentric_wire.PJTConcentricWire`

        :param src_list: List it came from.
        :type src_list: _WireList

        :param dst_list: List it was dropped on.
        :type dst_list: _WireList
        """

        # Find destination branch group
        dst_grp = self._group_for_list(dst_list)
        if dst_grp is None:
            return

        # Get the single layer in the destination branch's concentric
        try:
            dst_conc = dst_grp.branch_db.concentric
        except (IndexError, KeyError):
            return
        if dst_conc is None:
            return
        dst_layers = dst_conc.layers
        if not dst_layers:
            return
        dst_layer = dst_layers[0]

        # Update layer counts
        src_layer = conc_wire.layer
        if src_layer is not None:
            new_src_count = max(0, src_layer.num_wires - 1)
            src_layer.num_wires = new_src_count

        conc_wire.layer_id = dst_layer.db_id
        dst_layer.num_wires = dst_layer.num_wires + 1

        # Recalculate branch diameters in DB
        src_grp = self._group_for_list(src_list)
        if src_grp is not None:
            src_wires = src_grp._conc_wires()
            new_src_dia = _effective_diameter(src_wires, src_grp.g_branch)
            src_grp.branch_db.diameter = new_src_dia
            if src_layer is not None:
                src_layer.diameter = new_src_dia

        dst_wires = dst_grp._conc_wires()
        new_dst_dia = _effective_diameter(dst_wires, dst_grp.g_branch)
        dst_grp.branch_db.diameter = new_dst_dia
        dst_layer.diameter = new_dst_dia

        # Update the 3D branch sphere diameters -- one rebuild covers
        # both branches at once, each one reseeding its own diameter
        # fresh from branch_db.diameter (already updated above).
        self._update_branch_3d()

        # Refresh list widgets
        if src_grp is not None:
            src_grp.rebuild_list()
        dst_grp.rebuild_list()

    @_check_types.do
    def _group_for_list(self, list_widget: _WireList) -> _BranchGroup | None:
        """
        Find the branch box that owns a list.

        :param list_widget: The list.
        :type list_widget: _WireList

        :returns: The box, or ``None``.
        :rtype: _BranchGroup | None
        """

        for grp in self._branch_groups:
            if grp.list_widget is list_widget:
                return grp
        return None

    @_check_types.do
    def _update_branch_3d(self) -> None:
        """
        Rebuild the transition's 3D geometry.

        Each ``Branch`` reseeds its diameter from ``db_obj.diameter`` (just updated by
        the caller) on every ``build()``, so nothing has to be pushed to a particular
        branch object. The database write is done by the caller directly on
        ``branch_db``, the source of truth.
        """

        self._transition_3d.build()

    @_check_types.do
    def GetValue(self) -> None:
        """
        Return nothing, since changes are written as they are made.
        """

        return None
