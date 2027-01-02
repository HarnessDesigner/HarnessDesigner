# © 2025-2026 Kevin G. Schlosser

"""
Placed transitions (``pjt_transitions``) and their property editor.

A transition is the junction where bundles split; it owns up to six branches
(see ``pjt_transition_branch``) and moves and rotates them with itself.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable, Union as _Union

import weakref
import numpy as np
from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from ..global_db import transition as _transition
from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
from ...geometry import point as _point
from ...geometry import angle as _angle
from .mixins import (
    Angle3DMixin, Angle3DControl,
    Position3DMixin, Position3DControl,
    PositionPegboardMixin, PositionPegboardControl,
    TablePositionPegMixin,
    AnglePegboardMixin, AnglePegboardControl,
    PartMixin,
    NameMixin, NameControl,
    NotesMixin, NotesControl,
    Visible3DMixin, Visible3DControl,
    VisiblePegboardMixin,
    SmoothMixin, SmoothControl
)
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_transition_branch as _pjt_transition_branch
    from . import pjt_wire as _pjt_wire
    from ...objects import transition as _transition_obj
    from ... import ui as _ui


class PJTTransitionsTable(PJTTableBase):
    """
    Table of the project's placed transitions (``pjt_transitions``).

    It also holds the one property-editor control that all transition rows share
    (see :meth:`start_control`).
    """

    __table_name__ = 'pjt_transitions'

    _control: "PJTTransitionControl" = None

    @property
    @_check_types.do
    def control(self) -> "PJTTransitionControl":
        """
        Return the shared transition property-editor control.

        :returns: The control created by :meth:`start_control`.
        :rtype: :class:`PJTTransitionControl`

        :raises RuntimeError: :meth:`start_control` has not been called yet.
        """

        if self._control is None:
            raise RuntimeError('sanity check')

        return self._control

    @classmethod
    @_check_types.do
    def start_control(cls, mainframe: "_ui.MainFrame") -> None:
        """
        Create the shared transition property-editor control, hidden.

        :param mainframe: Main application window, used as the control's parent.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        cls._control = PJTTransitionControl(mainframe)
        cls._control.hide()

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is out of step with its schema.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import transitions

        return transitions.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_transitions`` table in the database.
        """

        from ..create_database import transitions

        transitions.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the existing table's fields up to the current schema.
        """

        from ..create_database import transitions

        transitions.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTTransition"]:
        """
        Iterate over the transitions of the open project.

        :returns: Yields one :class:`PJTTransition` per row.
        :rtype: Iterable[PJTTransition]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTTransition(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTTransition":
        """
        Return the transition row with the given database id.

        :param item: Row id to look up. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`PJTTransition`

        :raises KeyError: ``item`` is not an ``int`` or ``bytes``.

        :raises IndexError: No row has that id.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTTransition or item in self:
                return PJTTransition(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, part_id: bytes, name: str, center_id: bytes, angle: _angle.Angle) -> "PJTTransition":
        """
        Add a placed transition and its peg-board data table.

        The 3D rotation is taken from *angle*; the peg-board rotation starts at -90
        degrees about X. The new row's peg-board position and table-position point are
        created at the origin, and a data table of the default size is added there.
        The branches are not created here.

        :param part_id: Catalog transition id.
        :type part_id: bytes

        :param name: Name of the placed transition.
        :type name: str

        :param center_id: 3D point row id of the transition's center.
        :type center_id: bytes

        :param angle: Initial 3D rotation.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`

        :returns: The new row.
        :rtype: :class:`PJTTransition`
        """

        db_id = PJTTableBase.insert(
            self, part_id=part_id, name=name, point3d_id=center_id,
            quat3d=str(list(angle.as_quat_float)), angle3d=str(list(angle.as_euler_float)),
            point_pegboard_id=None, table_point_peg_id=None, notes='',
            quat_pegboard='[0.7071067811865476, -0.7071067811865476, 0.0, 0.0]',
            angle_pegboard='[-90.0, 0.0, 0.0]', is_visible3d=1, is_visible_pegboard=1, smooth=None)

        db_obj = PJTTransition(self, db_id)

        # See PJTHousingsTable.insert's own comment -- same wiring.
        from . import pjt_pegboard_table as _pjt_pegboard_table

        position_pegboard = db_obj.position_pegboard  # lazily creates at (0,0,0)
        table_point_id = db_obj.table_position_peg_id
        self.db.pjt_pegboard_tables_table.insert(
            table_point_id, _point.Point(position_pegboard.x, 0.0, position_pegboard.z),
            _pjt_pegboard_table.DEFAULT_TABLE_WIDTH, _pjt_pegboard_table.DEFAULT_TABLE_HEIGHT)

        return db_obj


@capturable()
class PJTTransition(PJTEntryBase, Angle3DMixin, Position3DMixin, PositionPegboardMixin,
                    TablePositionPegMixin, AnglePegboardMixin, PartMixin,
                    NameMixin, Visible3DMixin, VisiblePegboardMixin, NotesMixin, SmoothMixin):
    """
    One transition placed in a project.
    """

    _table: PJTTransitionsTable = None

    @_check_types.do
    def delete(self) -> None:
        """
        Delete this transition row, its branches and its data table.

        Cascades first to every branch it owns (``branch1``..``branch6`` via
        :attr:`branches`) and its own peg-board data-table overlay row, if it has
        one.

        A transition branch is the same "unknown count of children referenced
        backward from the parent" shape as a wire/bundle's own interior waypoints
        (Phase 6), just one level up: instead of a point self-tagging via
        ``wire_id``/``bundle_id``, a whole ``pjt_transition_branches`` ROW
        self-identifies via its own ``transition_id`` column (there is no fixed
        ``branch1_id``..``branch6_id`` set of columns on this row to name each one).
        ``PJTTransitionBranch.delete()`` itself never touches its own
        ``point3d_id``/``point_pegboard_id`` points -- same "no object deletes points
        directly" rule as everywhere else in this design (see TODO.md).

        Phases 4 (2026-09-02, peg-board table overlay) and 7 (2026-09-02, branches)
        of the point-safety-check rollout.
        """

        for branch in self.branches:
            branch.delete()

        self.delete_table_overlay()

        super().delete()

    @_check_types.do
    def get_object(self) -> "_transition_obj.Transition":
        """
        Return the live scene object of this transition.

        :returns: The scene object, or ``None`` when none is registered.
        :rtype: :class:`~harness_designer.objects.transition.Transition` | None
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
    def set_object(self, obj: "_transition_obj.Transition") -> None:
        """
        Register the live scene object of this transition.

        Only a weak reference is kept, and the row's pending callbacks are bound to
        the object.

        :param obj: Scene object, or ``None`` to clear it.
        :type obj: :class:`~harness_designer.objects.transition.Transition`
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @property
    @_check_types.do
    def table(self) -> PJTTransitionsTable:
        """
        Return the table this row belongs to.

        :returns: The owning table.
        :rtype: :class:`PJTTransitionsTable`
        """

        return self._table

    @_check_types.do
    def branch_in_slot(self, slot: int) -> "_pjt_transition_branch.PJTTransitionBranch | None":
        """
        Return the branch in one of the six branch slots.

        :param slot: Slot number, 1 to 6.
        :type slot: int

        :returns: The branch, or ``None`` if that slot is empty.
        :rtype: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch` | None

        :raises ValueError: ``slot`` is not 1 to 6.
        """

        if slot == 1:
            return self.branch1
        if slot == 2:
            return self.branch2
        if slot == 3:
            return self.branch3
        if slot == 4:
            return self.branch4
        if slot == 5:
            return self.branch5
        if slot == 6:
            return self.branch6
        raise ValueError(f'transition has branch slots 1 to 6, not {slot!r}')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def branches(self) -> list["_pjt_transition_branch.PJTTransitionBranch"]:
        """
        Return every existing branch (``branch1``..``branch6``) in slot order.

        Shared by :meth:`_update_position3d`/:meth:`_update_angle3d`/
        :meth:`_update_position_pegboard`/:meth:`_update_angle_pegboard` to gather
        what needs to move or rotate along with the transition.

        :returns: The branches that exist.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`]
        """

        return [b for b in (self.branch1, self.branch2, self.branch3,
                            self.branch4, self.branch5, self.branch6) if b is not None]

    @property
    @dump_property(severity=1)
    @_check_types.do
    def wires(self) -> list["_pjt_wire.PJTWire"]:
        """
        Return the union of every branch's own wires.

        A wire entering through one branch and leaving through another is on both
        branches' lists but is ONE row in this transition's (single) table, so it is
        listed once. See :attr:`PJTHousing.wires` for the shared-API rationale.

        :returns: Wires passing through this transition's branches.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_wire.PJTWire`]
        """

        res = []
        seen = set()

        # A wire entering through one branch and leaving through another
        # is on both branches' lists but is ONE row in this transition's
        # (single) table.
        for branch in self.branches:
            for wire in branch.wires:
                if wire.db_id not in seen:
                    seen.add(wire.db_id)
                    res.append(wire)

        return res

    _o_position3d: _point.Point = None

    @property
    @_check_types.do
    def position3d(self) -> _point.Point:
        """
        Return the live 3D point of the transition's center.

        Overrides :meth:`Position3DMixin.position3d` to additionally bind
        :meth:`_update_position3d` -- the base mixin has no cascade hook of its own
        (see ``mixins.position3d``), so a batch-cascading move needs this override,
        same as ``PJTHousing.position3d``.

        :returns: The center point, or ``None`` when the row has no point id.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        if self._stored_position3d is DefaultStoredValue:
            point_id = self.position3d_id

            if point_id is None:
                self._stored_position3d = None
            else:
                self._stored_position3d = self._table.db.pjt_points3d_table[point_id]

                point = self._stored_position3d.point
                point.bind(self._update_position3d)
                self._o_position3d = point.copy()

        if self._stored_position3d is not None:
            if self._obj is not None:
                self._stored_position3d.add_object(self._obj())

            point = self._stored_position3d.point
        else:
            point = None

        return point

    @_check_types.do
    def _update_position3d(self, point: _point.Point) -> None:
        """
        Move every branch's 3D point by as much as the transition moved.

        A branch's ``position3d`` row is not a clone of anything -- the bundle
        attached to a branch, and every wire inside that bundle, share this exact
        ``pjt_points3d`` row directly (``bundle_db.start_position3d_id =
        branch.position3d_id``, see ``handlers.transition_handler._insert_bundle``),
        so moving the branch's row here is all that is needed for the bundle and
        wires to follow too -- no separate gathering, no ``parent_point_id`` clone
        lookup (unlike ``PJTHousing``'s terminal/wire cascade), since branches have
        no clone mechanism.

        :param point: The transition's moved center point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        delta = point - self._o_position3d
        self._o_position3d = point.copy()

        positions = [b.position3d for b in self.branches]

        if not positions:
            return

        positions_array = np.array([pos.as_float for pos in positions], dtype=np.float32)
        new_pos_arr = positions_array + delta

        f_position_array = [[float(str(axis)) for axis in pt] for pt in new_pos_arr]

        # Set every branch point's new value directly -- no explicit batch
        # DB write here anymore (WRITE_DESIGN.md section 4.12). The move
        # drag handlers open a gesture before touching position3d, so each
        # point's own DB-writing callback (fired by _process_callbacks()
        # below) defers into its table's cache instead of running real
        # SQL; the gesture's end flushes every branch this drag touched in
        # one batched UPDATE. Outside a gesture this runs exactly as it
        # always has.
        for i, pos in enumerate(positions):
            with pos:
                pos.x = f_position_array[i][0]
                pos.y = f_position_array[i][1]
                pos.z = f_position_array[i][2]

            pos._process_callbacks()  # NOQA

    _o_scale3d: _point.Point = None

    @property
    @_check_types.do
    def scale3d(self) -> _point.Point:
        """
        Return the constant scale ``Point(1.0, 1.0, 1.0)``.

        A transition has no whole-object scale of its own (this class mixes in no
        ``Scale3DMixin``, and ``pjt_transitions`` has no ``scale3d_id`` column at
        all): its apparent size comes entirely from its own branches' diameters
        (``PJTTransitionBranch``/its catalog row), never a single uniform scale the
        way e.g. ``PJTHousing.scale3d`` works. A real, bindable ``Point`` (not a bare
        tuple), cached per instance, purely so generic callers that treat every
        placed object the same way -- e.g. ``ui/toolbar/toolbar.py``'s
        ``_on_obj_3d_selected`` -- can ``.bind()``/``.unbind()``/read ``.as_float``
        on it exactly like a real stored scale, even though nothing ever writes to
        it.

        :returns: The scale point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._o_scale3d is None:
            self._o_scale3d = _point.Point(1.0, 1.0, 1.0)

        return self._o_scale3d

    _o_position_pegboard: _point.Point = None

    @property
    @_check_types.do
    def position_pegboard(self) -> _point.Point:
        """
        Return the live peg-board point of the transition's center.

        Overrides :meth:`PositionPegboardMixin.position_pegboard` to additionally
        bind :meth:`_update_position_pegboard` -- see :attr:`position3d` for why.

        :returns: The center point, or ``None`` when the row has no point id.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        if self._stored_position_pegboard is DefaultStoredValue:
            point_id = self.position_pegboard_id

            if point_id is None:
                self._stored_position_pegboard = None
            else:
                self._stored_position_pegboard = self._table.db.pjt_points_pegboard_table[point_id]

                point = self._stored_position_pegboard.point
                point.bind(self._update_position_pegboard)
                self._o_position_pegboard = point.copy()

        if self._stored_position_pegboard is not None:
            if self._obj is not None:
                self._stored_position_pegboard.add_object(self._obj())

            point = self._stored_position_pegboard.point
        else:
            point = None

        return point

    @_check_types.do
    def _update_position_pegboard(self, point: _point.Point) -> None:
        """
        Move every branch's peg-board point by as much as the transition moved.

        Peg-board equivalent of :meth:`_update_position3d` -- see it for the full
        rationale.

        :param point: The transition's moved peg-board point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        delta = point - self._o_position_pegboard
        self._o_position_pegboard = point.copy()

        positions = [b.position_pegboard for b in self.branches]

        if not positions:
            return

        positions_array = np.array([pos.as_float for pos in positions], dtype=np.float32)
        new_pos_arr = positions_array + delta

        f_position_array = [[float(str(axis)) for axis in pt] for pt in new_pos_arr]

        # Set every branch point's new value directly -- see
        # _update_position3d's identical comment (WRITE_DESIGN.md section
        # 4.12). No explicit batch DB write here anymore.
        for i, pos in enumerate(positions):
            with pos:
                pos.x = f_position_array[i][0]
                pos.y = f_position_array[i][1]
                pos.z = f_position_array[i][2]

            pos._process_callbacks()  # NOQA

    _o_quat3d: list | None = None
    _o_euler3d: list | None = None

    @_check_types.do
    def _update_angle3d(self, angle: _angle.Angle) -> None:
        """
        Store a new 3D rotation and swing the branches around the center.

        Branches have no angle of their own (no ``Angle3DMixin`` on
        ``PJTTransitionBranch`` -- a branch's own orientation is derived
        geometrically from its position relative to the transition center by
        ``objects_3d.transition._build_model``), so only positions rotate here -- no
        per-branch OBB face-alignment step (mirrors
        ``PJTHousing._update_angle_pegboard``'s own no-mesh fallback path, since a
        transition has no accessory mesh geometry to align a branch against either).
        Nothing is rotated when the new angle holds a NaN.

        :param angle: The transition's new rotation.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        if self._o_quat3d is None:
            self._o_quat3d = eval(self._table.select('quat3d', id=self._db_id)[0][0])
            self._o_euler3d = eval(self._table.select('angle3d', id=self._db_id)[0][0])

        o_angle = _angle.Angle.from_quat(self._o_quat3d, self._o_euler3d)

        new_quat = list(angle.as_quat_float)
        new_euler = list(angle.as_euler_float)
        quat = str(new_quat)
        euler = str(new_euler)

        self._table.update(self._db_id, quat3d=quat, angle3d=euler)

        if 'nan' in euler or 'nan' in quat:
            return

        self._o_quat3d = new_quat
        self._o_euler3d = new_euler

        actual_delta_q = angle._q - o_angle._q  # NOQA
        position = self.position3d

        positions = [b.position3d for b in self.branches]

        if not positions:
            return

        w_d, x_d, y_d, z_d = actual_delta_q.as_float
        qvec_d = np.array([x_d, y_d, z_d], dtype=np.float32)
        center = position.as_numpy.copy()

        pos_arr = np.array([list(p.as_float) for p in positions], dtype=np.float32)
        rel = pos_arr - center
        t_vec = np.cross(qvec_d, rel)
        new_pos_arr = rel + 2.0 * w_d * t_vec + 2.0 * np.cross(qvec_d, t_vec) + center

        f_position_array = [[float(str(axis)) for axis in pt] for pt in new_pos_arr]

        # Set every branch point's new value directly -- see
        # _update_position3d's identical comment (WRITE_DESIGN.md section
        # 4.12). No explicit batch DB write here anymore.
        for i, pos in enumerate(positions):
            with pos:
                pos.x = f_position_array[i][0]
                pos.y = f_position_array[i][1]
                pos.z = f_position_array[i][2]

            pos._process_callbacks()  # NOQA

    _o_quat_pegboard: list | None = None
    _o_euler_pegboard: list | None = None

    @_check_types.do
    def _update_angle_pegboard(self, angle: _angle.Angle) -> None:
        """
        Store a new peg-board rotation and swing the branches around the center.

        Peg-board equivalent of :meth:`_update_angle3d` -- see it for the full
        rationale.

        :param angle: The transition's new peg-board rotation.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        if self._o_quat_pegboard is None:
            self._o_quat_pegboard = eval(self._table.select('quat_pegboard', id=self._db_id)[0][0])
            self._o_euler_pegboard = eval(self._table.select('angle_pegboard', id=self._db_id)[0][0])

        o_angle = _angle.Angle.from_quat(self._o_quat_pegboard, self._o_euler_pegboard)

        new_quat = list(angle.as_quat_float)
        new_euler = list(angle.as_euler_float)
        quat = str(new_quat)
        euler = str(new_euler)

        self._table.update(self._db_id, quat_pegboard=quat, angle_pegboard=euler)

        if 'nan' in euler or 'nan' in quat:
            return

        self._o_quat_pegboard = new_quat
        self._o_euler_pegboard = new_euler

        actual_delta_q = angle._q - o_angle._q  # NOQA
        position = self.position_pegboard

        positions = [b.position_pegboard for b in self.branches]

        if not positions:
            return

        w_d, x_d, y_d, z_d = actual_delta_q.as_float
        qvec_d = np.array([x_d, y_d, z_d], dtype=np.float32)
        center = position.as_numpy.copy()

        pos_arr = np.array([list(p.as_float) for p in positions], dtype=np.float32)
        rel = pos_arr - center
        t_vec = np.cross(qvec_d, rel)
        new_pos_arr = rel + 2.0 * w_d * t_vec + 2.0 * np.cross(qvec_d, t_vec) + center

        f_position_array = [[float(str(axis)) for axis in pt] for pt in new_pos_arr]

        # Set every branch point's new value directly -- see
        # _update_position3d's identical comment (WRITE_DESIGN.md section
        # 4.12). No explicit batch DB write here anymore.
        for i, pos in enumerate(positions):
            with pos:
                pos.x = f_position_array[i][0]
                pos.y = f_position_array[i][1]
                pos.z = f_position_array[i][2]

            pos._process_callbacks()  # NOQA

    @property
    @_check_types.do
    def branch1(self) -> "_pjt_transition_branch.PJTTransitionBranch":
        """
        Return the branch in slot 1.

        :returns: The branch, or ``None`` if that slot is empty.
        :rtype: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch` | None
        """

        db_ids = self.table.db.pjt_transition_branches_table.select(
            'id', transition_id=self.db_id, branch_id=1)

        if db_ids:
            return self.table.db.pjt_transition_branches_table[db_ids[0][0]]

    @property
    @_check_types.do
    def branch2(self) -> "_pjt_transition_branch.PJTTransitionBranch":
        """
        Return the branch in slot 2.

        :returns: The branch, or ``None`` if that slot is empty.
        :rtype: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch` | None
        """

        db_ids = self.table.db.pjt_transition_branches_table.select(
            'id', transition_id=self.db_id, branch_id=2)

        if db_ids:
            return self.table.db.pjt_transition_branches_table[db_ids[0][0]]

    @property
    @_check_types.do
    def branch3(self) -> "_pjt_transition_branch.PJTTransitionBranch":
        """
        Return the branch in slot 3.

        :returns: The branch, or ``None`` if that slot is empty.
        :rtype: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch` | None
        """

        db_ids = self.table.db.pjt_transition_branches_table.select(
            'id', transition_id=self.db_id, branch_id=3)

        if db_ids:
            return self.table.db.pjt_transition_branches_table[db_ids[0][0]]

    @property
    @_check_types.do
    def branch4(self) -> _Union["_pjt_transition_branch.PJTTransitionBranch", None]:
        """
        Return the branch in slot 4.

        :returns: The branch, or ``None`` if that slot is empty.
        :rtype: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch` | None
        """

        db_ids = self.table.db.pjt_transition_branches_table.select(
            'id', transition_id=self.db_id, branch_id=4)

        if db_ids:
            return self.table.db.pjt_transition_branches_table[db_ids[0][0]]

    @property
    @_check_types.do
    def branch5(self) -> _Union["_pjt_transition_branch.PJTTransitionBranch", None]:
        """
        Return the branch in slot 5.

        :returns: The branch, or ``None`` if that slot is empty.
        :rtype: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch` | None
        """

        db_ids = self.table.db.pjt_transition_branches_table.select(
            'id', transition_id=self.db_id, branch_id=5)

        if db_ids:
            return self.table.db.pjt_transition_branches_table[db_ids[0][0]]

    @property
    @_check_types.do
    def branch6(self) -> _Union["_pjt_transition_branch.PJTTransitionBranch", None]:
        """
        Return the branch in slot 6.

        :returns: The branch, or ``None`` if that slot is empty.
        :rtype: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch` | None
        """

        db_ids = self.table.db.pjt_transition_branches_table.select(
            'id', transition_id=self.db_id, branch_id=6)

        if db_ids:
            return self.table.db.pjt_transition_branches_table[db_ids[0][0]]

    _stored_part: _transition.Transition | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def part(self) -> _transition.Transition:
        """
        Return the catalog transition of this placed transition.

        The part is looked up once and cached. When a scene object is registered it
        is also added to the part's objects on every access.

        :returns: The catalog part, or ``None`` when the row has no part id.
        :rtype: :class:`~harness_designer.database.global_db.transition.Transition` | None
        """

        if self._stored_part is DefaultStoredValue:
            part_id = self.part_id

            if part_id is None:
                self._stored_part = None
            else:
                self._stored_part = self._table.db.global_db.transitions_table[part_id]

        if self._stored_part is not None:
            if self._obj is not None:
                self._stored_part.add_object(self._obj())

        return self._stored_part


class PJTTransitionControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor for a placed transition.

    The pages are General, Angle, Position, Visible and Part. A page's controls
    are only filled when the page is first shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`).
    """

    @_check_types.do
    def set_obj(self, db_obj: PJTTransition | None) -> None:
        """
        Show a transition in the editor, or clear the editor.

        :param db_obj: The row to edit, or ``None``.
        :type db_obj: :class:`PJTTransition` | None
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
        elif page is self._angle_page:
            self.angle3d_ctrl.set_obj(self.db_obj)
            self.angle_pegboard_ctrl.set_obj(self.db_obj)
        elif page is self._position_page:
            self.position3d_ctrl.set_obj(self.db_obj)
            self.position_pegboard_ctrl.set_obj(self.db_obj)
        elif page is self._visible_page:
            self.visible3d_ctrl.set_obj(self.db_obj)
        elif page is self._part_page:
            self.transition_ctrl.set_obj(None if self.db_obj is None else self.db_obj.part)
        self._tab_loaded[index] = True

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the pages and their controls.

        :param parent: Parent widget.
        :type parent: :class:`PySide6.QtWidgets.QWidget`
        """

        self.db_obj: PJTTransition | None = None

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

        self._angle_page = angle_page = _prop_ctrls.Category(self, 'Angle')
        self.angle3d_ctrl = Angle3DControl(angle_page)
        self.angle_pegboard_ctrl = AnglePegboardControl(angle_page)

        angle_page.addWidget(self.angle3d_ctrl)

        angle_page.addWidget(self.angle_pegboard_ctrl)

        self._position_page = position_page = _prop_ctrls.Category(self, 'Position')
        self.position3d_ctrl = Position3DControl(position_page)
        self.position_pegboard_ctrl = PositionPegboardControl(position_page)

        position_page.addWidget(self.position3d_ctrl)

        position_page.addWidget(self.position_pegboard_ctrl)

        self._visible_page = visible_page = _prop_ctrls.Category(self, 'Visible')
        self.visible3d_ctrl = Visible3DControl(visible_page)

        visible_page.addWidget(self.visible3d_ctrl)

        self._part_page = part_page = _prop_ctrls.Category(self, 'Part')
        self.transition_ctrl = _transition.TransitionControl(part_page)

        part_page.addWidget(self.transition_ctrl)

        for page in (
            general_page,
            angle_page,
            position_page,
            visible_page,
            part_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
