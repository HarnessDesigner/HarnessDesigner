# © 2025-2026 Kevin G. Schlosser

"""
Placed splices (``pjt_splices``) and their property editor.

A splice joins wires at its start, stop and branch points. A row can also be
the solder sleeve that finishes a shielded cable's end.
"""

# TODO: Rewrite the splices so they accept models and a set number
#       of splice points. It also needs to be written so there can be a
#       single splice point and the number of connected wires would be
#       dictated by the diameter of the splice

from typing import TYPE_CHECKING, Iterable as _Iterable, Union as _Union

import weakref
from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from ..global_db import splice as _splice
from . import pjt_circuit as _pjt_circuit
from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
from ...geometry import point as _point
from .mixins import (
    OperatingTempMixin,
    PartMixin,
    Position2DMixin, Position2DControl,
    AnglePegboardMixin,
    StartStopPosition3DMixin, StartStopPosition3DControl,
    StartStopPositionPegboardMixin, StartStopPositionPegboardControl,
    TablePositionPegMixin,
    Visible3DMixin, Visible3DControl,
    Visible2DMixin, Visible2DControl,
    VisiblePegboardMixin,
    NameMixin, NameControl,
    NotesMixin, NotesControl,
    SmoothMixin, SmoothControl,
    Scale3DMixin, Scale3DControl,
    ScalePegboardMixin, ScalePegboardControl
)
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_wire as _pjt_wire
    from . import pjt_point3d as _pjt_point3d
    from . import pjt_point_pegboard as _pjt_point_pegboard
    from ...objects import splice as _splice_obj
    from ... import ui as _ui


class PJTSplicesTable(PJTTableBase):
    """
    Table of the project's placed splices (``pjt_splices``).

    It also holds the one property-editor control that all splice rows share (see
    :meth:`start_control`).
    """

    __table_name__ = 'pjt_splices'

    _control: "PJTSpliceControl" = None

    @property
    @_check_types.do
    def control(self) -> "PJTSpliceControl":
        """
        Return the shared splice property-editor control.

        :returns: The control created by :meth:`start_control`.
        :rtype: :class:`PJTSpliceControl`

        :raises RuntimeError: :meth:`start_control` has not been called yet.
        """

        if self._control is None:
            raise RuntimeError('sanity check')

        return self._control

    @classmethod
    @_check_types.do
    def start_control(cls, mainframe: "_ui.MainFrame") -> None:
        """
        Create the shared splice property-editor control, hidden.

        :param mainframe: Main application window, used as the control's parent.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        cls._control = PJTSpliceControl(mainframe)
        cls._control.hide()

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is out of step with its schema.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import splices

        return splices.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_splices`` table in the database.
        """

        from ..create_database import splices

        splices.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the existing table's fields up to the current schema.
        """

        from ..create_database import splices

        splices.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTSplice"]:
        """
        Iterate over the splices of the open project.

        :returns: Yields one :class:`PJTSplice` per row.
        :rtype: Iterable[PJTSplice]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTSplice(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTSplice":
        """
        Return the splice row with the given database id.

        :param item: Row id to look up. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`PJTSplice`

        :raises KeyError: ``item`` is not an ``int`` or ``bytes``.

        :raises IndexError: No row has that id.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTSplice or item in self:
                return PJTSplice(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, part_id: bytes, name: str, start_point3d_id: bytes, stop_point3d_id: bytes,
               branch_point3d_id: bytes, point2d_id: bytes, circuit_id: bytes | None) -> "PJTSplice":
        """
        Add a placed splice to the project.

        It starts visible in every view, with no peg-board points, scale, notes,
        operating temperature or shield ring. The circuit it joins is told its
        members changed.

        :param part_id: Catalog splice id.
        :type part_id: bytes

        :param name: Name of the placed splice.
        :type name: str

        :param start_point3d_id: 3D point row id of the start point.
        :type start_point3d_id: bytes

        :param stop_point3d_id: 3D point row id of the stop point.
        :type stop_point3d_id: bytes

        :param branch_point3d_id: 3D point row id of the branch point.
        :type branch_point3d_id: bytes

        :param point2d_id: Schematic point row id.
        :type point2d_id: bytes

        :param circuit_id: Circuit the splice belongs to, or ``None``.
        :type circuit_id: bytes | None

        :returns: The new row.
        :rtype: :class:`PJTSplice`
        """

        db_id = PJTTableBase.insert(
            self, part_id=part_id, name=name, circuit_id=circuit_id,
            start_point3d_id=start_point3d_id, stop_point3d_id=stop_point3d_id,
            branch_point3d_id=branch_point3d_id, point2d_id=point2d_id,
            start_point_pegboard_id=None, stop_point_pegboard_id=None,
            branch_point_pegboard_id=None, table_point_peg_id=None,
            quat_pegboard='[1.0, 0.0, 0.0, 0.0]', angle_pegboard='[0.0, 0.0, 0.0]',
            scale3d_id=None, scale_pegboard_id=None, notes='',
            is_visible2d=1, is_visible3d=1, is_visible_pegboard=1, smooth=None,
            operating_temp=None, ring_size=0.0, ring_dir=0, ring_hard=0)

        self.db.pjt_circuits_table.members_changed(circuit_id)

        return PJTSplice(self, db_id)


@capturable()
class PJTSplice(PJTEntryBase, PartMixin, StartStopPosition3DMixin, Position2DMixin,
                StartStopPositionPegboardMixin, TablePositionPegMixin, AnglePegboardMixin,
                Visible3DMixin, Visible2DMixin, VisiblePegboardMixin,
                NameMixin, NotesMixin, SmoothMixin, Scale3DMixin, ScalePegboardMixin,
                OperatingTempMixin):
    """
    One splice placed in a project.
    """

    _table: PJTSplicesTable = None

    @_check_types.do
    def delete(self) -> None:
        """
        Delete this splice row.

        Cascades first to its own peg-board data-table overlay row, if it has one
        (Phase 4 of the point-safety-check rollout, 2026-09-02, see TODO.md and
        ``TablePositionPegMixin.delete_table_overlay``'s own docstring). A solder
        sleeve that finishes a cable's shield is also cleared from that cable's
        column, which references this row. The circuit is told its members changed.
        """

        circuit_id = self.circuit_id

        self.delete_table_overlay()

        # a solder sleeve that finishes a cable's shield: the cable no longer has it (its column references this row)
        cables_table = self._table.db.pjt_cables_table

        for column in ('start_shield_splice_id', 'stop_shield_splice_id'):
            for row in cables_table.select('id', **{column: self._db_id}):
                cables_table.update(row[0], **{column: None})

        super().delete()

        self._table.db.pjt_circuits_table.members_changed(circuit_id)

    @property
    @_check_types.do
    def ring_size(self) -> float:
        """
        Return the shield ring's semi-long axis, in the schematic's units.

        ``0.0`` means the ring is not placed yet; see ``create_database/splices.py``.

        :returns: The semi-long axis.
        :rtype: float
        """

        return float(self._table.select('ring_size', id=self._db_id)[0][0] or 0.0)

    @ring_size.setter
    @_check_types.do
    def ring_size(self, value: float) -> None:
        """
        Store the shield ring's semi-long axis.

        :param value: The semi-long axis, in the schematic's units.
        :type value: float
        """

        self._table.update(self._db_id, ring_size=float(value))
        self._populate('ring_size')

    @property
    @_check_types.do
    def ring_dir(self) -> int:
        """
        Return the direction the shield ring runs from its connected narrow end.

        The direction points to the far end: 0 +X, 1 +Z, 2 -X, 3 -Z.

        :returns: The direction code.
        :rtype: int
        """

        return int(self._table.select('ring_dir', id=self._db_id)[0][0] or 0)

    @ring_dir.setter
    @_check_types.do
    def ring_dir(self, value: int) -> None:
        """
        Store the shield ring's direction (0 +X, 1 +Z, 2 -X, 3 -Z).

        :param value: The direction code.
        :type value: int

        :raises ValueError: ``value`` is not 0, 1, 2 or 3.
        """

        if value not in (0, 1, 2, 3):
            raise ValueError(f'ring_dir must be 0, 1, 2 or 3, got {value!r}')

        self._table.update(self._db_id, ring_dir=int(value))
        self._populate('ring_dir')

    @property
    @_check_types.do
    def ring_hard(self) -> bool:
        """
        Return whether the user placed or sized the shield ring by hand.

        The automatic placement leaves such a ring alone.

        :returns: ``True`` when the ring is hard set.
        :rtype: bool
        """

        return bool(self._table.select('ring_hard', id=self._db_id)[0][0])

    @ring_hard.setter
    @_check_types.do
    def ring_hard(self, value: bool) -> None:
        """
        Store whether the shield ring is hard set.

        :param value: ``True`` when the user's placement must be kept.
        :type value: bool
        """

        self._table.update(self._db_id, ring_hard=int(bool(value)))
        self._populate('ring_hard')

    @property
    @_check_types.do
    def shield_cable(self) -> tuple | None:
        """
        Return the cable this splice is the solder sleeve of.

        Found through ``pjt_cables.start_shield_splice_id`` /
        ``stop_shield_splice_id``.

        :returns: ``(the cable's row, True for its start end / False for its stop
                  end)``, or ``None`` for a splice that is not a sleeve on a cable.
        :rtype: tuple | None
        """

        cables_table = self._table.db.pjt_cables_table

        for start, column in ((True, 'start_shield_splice_id'), (False, 'stop_shield_splice_id')):
            rows = cables_table.select('id', **{column: self._db_id})

            if rows:
                return cables_table[rows[0][0]], start

        return None

    @_check_types.do
    def get_object(self) -> "_splice_obj.Splice":
        """
        Return the live scene object of this splice.

        :returns: The scene object, or ``None`` when none is registered.
        :rtype: :class:`~harness_designer.objects.splice.Splice` | None
        """

        if self._obj is not None:
            return self._obj()

        return self._obj

    @_check_types.do
    def __release_obj_ref(self, _: weakref.ref) -> None:
        """
        Forget the scene object once it has been garbage collected.

        :param _: The dead weak reference (unused).
        :type _: weakref.ref
        """

        self._obj = None

    @_check_types.do
    def set_object(self, obj: "_splice_obj.Splice") -> None:
        """
        Register the live scene object of this splice.

        Only a weak reference is kept, and the row's pending callbacks are bound to
        the object.

        :param obj: Scene object, or ``None`` to clear it.
        :type obj: :class:`~harness_designer.objects.splice.Splice`
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @property
    @_check_types.do
    def table(self) -> PJTSplicesTable:
        """
        Return the table this row belongs to.

        :returns: The owning table.
        :rtype: :class:`PJTSplicesTable`
        """

        return self._table

    @property
    @dump_property(severity=1)
    @_check_types.do
    def wires(self) -> list[list["_pjt_wire.PJTWire"], list["_pjt_wire.PJTWire"], list["_pjt_wire.PJTWire"]]:
        """
        Return the wires that end on this splice, grouped by splice point.

        A wire is listed under a point when its start or stop 3D point is that point.

        :returns: Three lists: the wires on the start point, on the stop point and on
                  the branch point.
        :rtype: list[list[:class:`~harness_designer.database.project_db.pjt_wire.PJTWire`]]
        """

        start_db_ids1 = self._table.db.pjt_wires_table.select('id', stop_point3d_id=self.start_position3d_id)
        start_db_ids2 = self._table.db.pjt_wires_table.select('id', start_point3d_id=self.start_position3d_id)

        stop_db_ids1 = self._table.db.pjt_wires_table.select('id', stop_point3d_id=self.stop_position3d_id)
        stop_db_ids2 = self._table.db.pjt_wires_table.select('id', start_point3d_id=self.stop_position3d_id)

        branch_db_ids1 = self._table.db.pjt_wires_table.select('id', stop_point3d_id=self.branch_position3d_id)
        branch_db_ids2 = self._table.db.pjt_wires_table.select('id', start_point3d_id=self.branch_position3d_id)

        @_check_types.do
        def _get_wires(rows: list[tuple]) -> list["_pjt_wire.PJTWire"]:
            """
            Turn selected id rows into wire row objects.

            :param rows: ``select('id', ...)`` result rows from ``pjt_wires``.
            :type rows: list[tuple]

            :returns: One wire row per id, in order.
            :rtype: list[:class:`~harness_designer.database.project_db.pjt_wire.PJTWire`]
            """

            ret_ = []
            for row in rows:
                ret_.append(self._table.db.pjt_wires_table[row[0]])

            return ret_

        start_wires = _get_wires(start_db_ids1)
        start_wires.extend(_get_wires(start_db_ids2))

        stop_wires = _get_wires(stop_db_ids1)
        stop_wires.extend(_get_wires(stop_db_ids2))

        branch_wires = _get_wires(branch_db_ids1)
        branch_wires.extend(_get_wires(branch_db_ids2))

        return [start_wires, stop_wires, branch_wires]

    _stored_branch_position3d: _Union["_pjt_point3d.PJTPoint3D", None, DefaultStoredValueType] = DefaultStoredValue

    @property
    @_check_types.do
    def branch_position3d(self) -> _point.Point:
        """
        Return the live 3D point of the splice's branch.

        The point row is cached, and the scene object (when there is one) is
        registered with it.

        :returns: The branch point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_branch_position3d is DefaultStoredValue:
            point_id = self.branch_position3d_id
            self._stored_branch_position3d = self._table.db.pjt_points3d_table[point_id]

        if self._obj is not None:
            self._stored_branch_position3d.add_object(self._obj())

        return self._stored_branch_position3d.point

    @property
    @dump_property(severity=2)
    @_check_types.do
    def branch_position3d_id(self) -> bytes:
        """
        Return the 3D point row id of the branch point.

        When the column is empty a point is created at the origin and stored first.

        :returns: The ``pjt_points3d`` row id.
        :rtype: bytes
        """

        point_id = self._table.select('branch_point3d_id', id=self._db_id)[0][0]

        if point_id is None:
            point = self._table.db.pjt_points3d_table.insert(x=0.0, y=0.0, z=0.0)
            point_id = point.db_id
            self._table.update(self._db_id, branch_point3d_id=point_id)
            self._populate('branch_position3d_id')

        return point_id

    @branch_position3d_id.setter
    @_check_types.do
    def branch_position3d_id(self, value: bytes) -> None:
        """
        Store the 3D point row id of the branch point and drop the cached point.

        :param value: The ``pjt_points3d`` row id.
        :type value: bytes
        """

        self._stored_branch_position3d = DefaultStoredValue

        self._table.update(self._db_id, branch_point3d_id=value)
        self._populate('branch_position3d_id')

    _stored_branch_position_pegboard: _Union["_pjt_point_pegboard.PJTPointPegboard", None, DefaultStoredValueType] = DefaultStoredValue

    @property
    @_check_types.do
    def branch_position_pegboard(self) -> _point.Point:
        """
        Return the live peg-board point of the splice's branch.

        Peg-board mirror of :attr:`branch_position3d`.

        :returns: The branch point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_branch_position_pegboard is DefaultStoredValue:
            point_id = self.branch_position_pegboard_id
            self._stored_branch_position_pegboard = self._table.db.pjt_points_pegboard_table[point_id]

        if self._obj is not None:
            self._stored_branch_position_pegboard.add_object(self._obj())

        return self._stored_branch_position_pegboard.point

    @property
    @dump_property(severity=2)
    @_check_types.do
    def branch_position_pegboard_id(self) -> bytes:
        """
        Return the peg-board point row id of the branch point.

        The peg-board mirror of :attr:`branch_position3d_id`; when the column is
        empty a point is lazily created at the origin and stored first.

        :returns: The ``pjt_points_pegboard`` row id.
        :rtype: bytes
        """

        point_id = self._table.select('branch_point_pegboard_id', id=self._db_id)[0][0]

        if point_id is None:
            point = self._table.db.pjt_points_pegboard_table.insert(x=0.0, y=0.0, z=0.0)
            point_id = point.db_id
            self._table.update(self._db_id, branch_point_pegboard_id=point_id)
            self._populate('branch_position_pegboard_id')

        return point_id

    @branch_position_pegboard_id.setter
    @_check_types.do
    def branch_position_pegboard_id(self, value: bytes) -> None:
        """
        Store the peg-board point row id of the branch and drop the cached point.

        :param value: The ``pjt_points_pegboard`` row id.
        :type value: bytes
        """

        self._stored_branch_position_pegboard = DefaultStoredValue

        self._table.update(self._db_id, branch_point_pegboard_id=value)
        self._populate('branch_position_pegboard_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def circuit(self) -> _pjt_circuit.PJTCircuit:
        """
        Return the circuit this splice belongs to.

        :returns: The circuit row looked up from :attr:`circuit_id`.
        :rtype: :class:`~harness_designer.database.project_db.pjt_circuit.PJTCircuit`
        """

        return self._table.db.pjt_circuits_table[self.circuit_id]

    @property
    @_check_types.do
    def circuit_id(self) -> bytes | None:
        """
        Return the id of the circuit this splice belongs to.

        :returns: The circuit row id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('circuit_id', id=self._db_id)[0][0]

    @circuit_id.setter
    @_check_types.do
    def circuit_id(self, value: bytes | None) -> None:
        """
        Put the splice in a circuit, or take it out.

        The old and new circuits are told their members changed. A circuit that is
        added or changes reaches every connected object (see
        ``PJTCircuitsTable.propagate``).

        :param value: The circuit row id, or ``None``.
        :type value: bytes | None
        """

        old_circuit_id = self.circuit_id

        self._table.update(self._db_id, circuit_id=value)

        circuits_table = self._table.db.pjt_circuits_table
        circuits_table.members_changed(old_circuit_id, value)
        self._populate('circuit_id')

        # a circuit that is added or changes reaches every connected object
        if value != old_circuit_id:
            circuits_table.propagate(self, value)

    @property
    @_check_types.do
    def resistance(self) -> float:
        """
        Return the splice's resistance, taken from its catalog part.

        :returns: The resistance.
        :rtype: float
        """

        return self.part.resistance

    @property
    @_check_types.do
    def load(self) -> float:
        """
        Return the current, in amps, that flows through this splice.

        This is what every load terminal beyond it draws, at the voltage that
        actually reaches them (the voltage terminal's voltage less the drop up to
        here). Everything between the voltage terminal and this splice is not part of
        the number. ``0.0`` when it is in no circuit, or its circuit has no voltage
        terminal.

        :returns: The current in amps.
        :rtype: float
        """

        circuit_id = self.circuit_id
        if circuit_id is None:
            return 0.0

        return self._table.db.pjt_circuits_table[circuit_id].load_at(self)

    _stored_part: _splice.Splice | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def part(self) -> _splice.Splice:
        """
        Return the catalog splice of this placed splice, cached after first use.

        :returns: The catalog part, or ``None`` when the row has no part id.
        :rtype: :class:`~harness_designer.database.global_db.splice.Splice` | None
        """

        if self._stored_part is DefaultStoredValue:
            part_id = self.part_id

            if part_id is None:
                self._stored_part = None
            else:
                self._stored_part = self._table.db.global_db.splices_table[part_id]

        return self._stored_part


class PJTSpliceControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor for a placed splice.

    The pages are General, Position, Visible, Circuit and Part. A page's controls
    are only filled when the page is first shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`).
    """

    @_check_types.do
    def set_obj(self, db_obj: PJTSplice | None) -> None:
        """
        Show a splice in the editor, or clear the editor.

        :param db_obj: The row to edit, or ``None``.
        :type db_obj: :class:`PJTSplice` | None
        """

        self._lazy_set_obj(db_obj)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill the controls of one page from the current row and mark it loaded.

        :param index: Index of the page to fill.
        :type index: int
        """

        page = self.widget(index)
        if page is self._general_page:
            self.name_ctrl.set_obj(self.db_obj)
            self.note_ctrl.set_obj(self.db_obj)
            self.smooth_ctrl.set_obj(self.db_obj)
        elif page is self._position_page:
            self.position2d_ctrl.set_obj(self.db_obj)
            self.position3d_ctrl.set_obj(self.db_obj)
            if self.db_obj is None:
                self.branch_position3d_ctrl.SetValue(None)
            else:
                self.branch_position3d_ctrl.SetValue(self.db_obj.branch_position3d)
        elif page is self._visible_page:
            self.visible2d_ctrl.set_obj(self.db_obj)
            self.visible3d_ctrl.set_obj(self.db_obj)
        elif page is self._circuit_page:
            self.circuit_ctrl.set_obj(self.db_obj)
        elif page is self._part_page:
            self.splice_ctrl.set_obj(None if self.db_obj is None else self.db_obj.part)
        self._tab_loaded[index] = True

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the pages and their controls.

        :param parent: Parent widget.
        :type parent: :class:`PySide6.QtWidgets.QWidget`
        """

        self.db_obj: PJTSplice | None = None

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')
        self.name_ctrl = NameControl(general_page)
        self.note_ctrl = NotesControl(general_page)
        self.smooth_ctrl = SmoothControl(general_page)

        general_page.addWidget(self.name_ctrl)
        general_page.addWidget(self.note_ctrl)
        general_page.addWidget(self.smooth_ctrl)

        self._position_page = position_page = _prop_ctrls.Category(self, 'Position')

        self.position2d_ctrl = Position2DControl(position_page)
        self.branch_position3d_ctrl = _prop_ctrls.PositionProperty(position_page, '3D Branch Position', axes='xyz')
        self.position3d_ctrl = StartStopPosition3DControl(position_page)

        position_page.addWidget(self.position2d_ctrl)
        position_page.addWidget(self.branch_position3d_ctrl)
        position_page.addWidget(self.position3d_ctrl)

        self._visible_page = visible_page = _prop_ctrls.Category(self, 'Visible')
        self.visible2d_ctrl = Visible2DControl(visible_page)
        self.visible3d_ctrl = Visible3DControl(visible_page)

        visible_page.addWidget(self.visible2d_ctrl)
        visible_page.addWidget(self.visible3d_ctrl)

        self._circuit_page = circuit_page = _prop_ctrls.Category(self, 'Circuit')
        self.circuit_ctrl = _pjt_circuit.PJTCircuitControl(circuit_page)

        circuit_page.addWidget(self.circuit_ctrl)

        self._part_page = part_page = _prop_ctrls.Category(self, 'Part')
        self.splice_ctrl = _splice.SpliceControl(part_page)

        part_page.addWidget(self.splice_ctrl)

        for page in (
            general_page,
            position_page,
            visible_page,
            circuit_page,
            part_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
