# © 2025-2026 Kevin G. Schlosser

"""
Database layer for the cavities of the housings placed in a project.

:class:`PJTCavitiesTable` wraps ``pjt_cavities``, :class:`PJTCavity` is one
cavity of one placed housing and :class:`PJTCavityControl` is its property
editor.
"""

from typing import Any, Iterable as _Iterable, TYPE_CHECKING, Union as _Union

import uuid
import weakref
import numpy as np
from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
from . import housing_slots as _housing_slots
from . import housing_slots_pegboard as _housing_slots_pegboard
from . import housing_slots_schematic as _housing_slots_schematic
from ...geometry import angle as _angle
from ...geometry import point as _point
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .mixins import (
    Position3DMixin, Position3DControl,
    Position2DMixin, Position2DControl,
    PositionPegboardMixin, PositionPegboardControl,
    HousingMixin,
    PartMixin,
    NameMixin, NameControl,
    NotesMixin, NotesControl,
    Visible2DMixin, Visible2DControl,
    Visible3DMixin, Visible3DControl,
    VisiblePegboardMixin,
    Angle2DMixin, Angle2DControl,
    Angle3DMixin, Angle3DControl,
    AnglePegboardMixin, AnglePegboardControl
)
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_seal as _pjt_seal
    from . import pjt_terminal as _pjt_terminal
    from . import pjt_point3d as _pjt_point3d
    from . import pjt_point_pegboard as _pjt_point_pegboard
    from ..global_db import cavity as _cavity
    from ...objects import cavity as _cavity_obj
    from ... import ui as _ui


class PJTCavitiesTable(PJTTableBase):
    """
    The ``pjt_cavities`` table: the cavities of every placed housing.
    """

    __table_name__ = 'pjt_cavities'
    _control: "PJTCavityControl" = None

    @property
    @_check_types.do
    def control(self) -> "PJTCavityControl":
        """
        The shared cavity editor.

        :returns: The editor made by :meth:`start_control`.
        :rtype: :class:`PJTCavityControl`

        :raises RuntimeError: :meth:`start_control` has not been called.
        """

        if self._control is None:
            raise RuntimeError('sanity check')

        return self._control

    @classmethod
    @_check_types.do
    def start_control(cls, mainframe: "_ui.MainFrame") -> None:
        """
        Create the hidden shared cavity editor.

        :param mainframe: The main window, used as the editor's parent.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        cls._control = PJTCavityControl(mainframe)
        cls._control.hide()
        #
        # for i in range(20):
        #     control = PJTCavityControl(mainframe)
        #     control.hide()
        #     control.SetIndex(i + 1)
        #     cls._controls.append(control)

    _controls: list["PJTCavityControl"] = []

    @_check_types.do
    def get_control(self, index: int) -> "PJTCavityControl":
        """
        Return the numbered cavity editor, creating the missing ones up to it.

        The editors are kept in a class-level list and reused; each is hidden and
        labelled with its number when it is made.

        :param index: Number of the editor, from 0.
        :type index: int

        :returns: The editor.
        :rtype: :class:`PJTCavityControl`
        """

        while len(self._controls) < index + 1:
            ctrl = PJTCavityControl(self.db.mainframe)
            ctrl.SetIndex(len(self._controls))
            ctrl.hide()
            self._controls.append(ctrl)

        return self._controls[index]

    @_check_types.do
    def get_from_position3d_id(self, position3d_id: bytes) -> "PJTCavity":
        """
        Return the cavity that uses a 3D point as its position or terminal point.

        :param position3d_id: Row id of the 3D point.
        :type position3d_id: bytes

        :returns: The first matching cavity, or ``None``.
        :rtype: :class:`PJTCavity` | None
        """

        rows = self.select('id', position3d_id=position3d_id)
        if rows:
            return self[rows[0][0]]

        rows = self.select('id', terminal_position3d_id=position3d_id)
        if rows:
            return self[rows[0][0]]

    @_check_types.do
    def get_from_position2d_id(self, position2d_id: bytes) -> "PJTCavity":
        """
        Return the cavity that uses a schematic point as its position.

        :param position2d_id: Row id of the schematic point.
        :type position2d_id: bytes

        :returns: The first matching cavity, or ``None``.
        :rtype: :class:`PJTCavity` | None
        """

        rows = self.select('id', position2d_id=position2d_id)
        if rows:
            return self[rows[0][0]]

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``pjt_cavities`` table lacks any field of its schema.

        :returns: ``True`` when the table has to be updated.
        :rtype: bool
        """

        from ..create_database import cavities

        return cavities.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_cavities`` table.
        """

        from ..create_database import cavities

        cavities.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the missing fields to the ``pjt_cavities`` table.
        """

        from ..create_database import cavities

        cavities.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTCavity"]:
        """
        Iterate over the project's cavities.

        :returns: A generator that yields one :class:`PJTCavity` per row.
        :rtype: Iterable[PJTCavity]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTCavity(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTCavity":
        """
        Return the cavity with a given row id.

        :param item: Row id.
        :type item: int | bytes | str

        :returns: The row.
        :rtype: :class:`PJTCavity`

        :raises IndexError: There is no row with that id.

        :raises KeyError: ``item`` is a string.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTCavity or item in self:
                return PJTCavity(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def update(self, db_id: int | bytes, **kwargs: dict[str, Any]) -> None:
        """
        Write columns of a cavity row.

        A change of one of its point-id columns rebinds the matching slot of its
        housing's pooled storage in each view (see the module docstring of
        ``pjt_housing.py``, "POOLED 3D STORAGE", sections 6 and 15).

        :param db_id: The row id.
        :type db_id: int | bytes

        :param kwargs: Column names and their new values.
        :type kwargs: dict[str, Any]
        """

        super().update(db_id, **kwargs)

        columns = {name: value for name, value in kwargs.items()
                   if name in _housing_slots.CAVITY_POINT_COLUMNS}

        if columns:
            self.db.slot_pools3d.column_changed('pjt_cavities', db_id, columns)

        columns = {name: value for name, value in kwargs.items()
                   if name in _housing_slots_pegboard.CAVITY_POINT_COLUMNS}

        if columns:
            self.db.slot_pools_pegboard.column_changed('pjt_cavities', db_id, columns)

        columns = {name: value for name, value in kwargs.items()
                   if name in _housing_slots_schematic.CAVITY_POINT_COLUMNS}

        if columns:
            self.db.slot_pools_schematic.column_changed('pjt_cavities', db_id, columns)

    @_check_types.do
    def insert(self, part_id: bytes, housing_id: bytes, name: str = "") -> "PJTCavity":
        """
        Add one cavity to a placed housing from its catalog cavity.

        Points are created for the 3D, schematic and peg-board views from the catalog
        positions offset by the housing's. The cavity starts hidden. No rotation is
        applied in 3D or on the peg board, since a housing has no rotation yet at the
        point its cavities are first created.

        :param part_id: Catalog cavity.
        :type part_id: bytes

        :param housing_id: Placed housing the cavity belongs to.
        :type housing_id: bytes

        :param name: Name of the cavity.
        :type name: str

        :returns: The new row.
        :rtype: :class:`PJTCavity`
        """

        g_cavity = self.db.global_db.cavities_table[part_id]

        aabb = g_cavity.aabb
        obb = g_cavity.obb

        c_position2d = g_cavity.position2d
        c_position3d = g_cavity.position3d

        c_angle2d = g_cavity.angle2d

        housing = self.db.pjt_housings_table[housing_id]

        h_angle2d = housing.angle2d

        h_position2d = housing.position2d
        h_position3d = housing.position3d
        h_position_pegboard = housing.position_pegboard

        # 2D is left alone -- unchanged from before.
        position2d = h_position2d + c_position2d
        angle2d = h_angle2d + c_angle2d

        # No rotation applied for 3D/peg-board -- a housing has no
        # rotation yet at the point its cavities are first created
        # (confirmed 2026-09-07, Kevin), so this is a plain translate,
        # not the `@= h_angle3d` rotate-then-translate the old code did.
        position3d = c_position3d + h_position3d

        # Peg-board: X/Z pick up the housing's own peg-board X/Z, but Y
        # is NOT combined with the housing's peg-board Y (always 0.0,
        # board-locked) -- a cavity's real local height relative to its
        # housing is honored as-is, per pjt_points_pegboard's own schema
        # docs and objects_pegboard.cavity.Cavity's own docstring.
        position_pegboard = c_position3d.copy()
        position_pegboard.x += float(h_position_pegboard.x)
        position_pegboard.z += float(h_position_pegboard.z)

        aabb += h_position3d
        obb += h_position3d

        aabb = [[float(str(item)) for item in items]
                for items in aabb.tolist()]

        obb = [[float(str(item)) for item in items]
               for items in obb.tolist()]

        quat2d = list(angle2d.as_quat_float)
        angle2d = list(angle2d.as_euler_float)

        position2d = self.db.pjt_points2d_table.insert(*position2d.as_float)
        position3d = self.db.pjt_points3d_table.insert(*position3d.as_float)
        position_pegboard = self.db.pjt_points_pegboard_table.insert(*position_pegboard.as_float)

        db_id = PJTTableBase.insert(
            self, part_id=part_id, housing_id=housing_id, name=name,
            quat2d=str(quat2d), angle2d=str(angle2d), point3d_id=position3d.db_id,
            point2d_id=position2d.db_id, point_pegboard_id=position_pegboard.db_id,
            aabb=str(aabb), obb=str(obb), is_visible3d=0, terminal_point3d_id=None,
            wire_point3d_id=None, notes='', quat3d='[1.0, 0.0, 0.0, 0.0]',
            angle3d='[0.0, 0.0, 0.0]', terminal_point_pegboard_id=None,
            wire_point_pegboard_id=None, quat_pegboard='[1.0, 0.0, 0.0, 0.0]',
            angle_pegboard='[0.0, 0.0, 0.0]', is_visible2d=0, is_visible_pegboard=0)

        return PJTCavity(self, db_id)


@capturable()
class PJTCavity(PJTEntryBase, Position3DMixin, Position2DMixin, PositionPegboardMixin,
                HousingMixin, PartMixin, NameMixin, NotesMixin, Visible2DMixin,
                Visible3DMixin, VisiblePegboardMixin,
                Angle2DMixin, Angle3DMixin, AnglePegboardMixin):
    """
    One cavity of a placed housing.

    A cavity is fixed by its housing's part definition. It may hold a terminal, or a
    seal that plugs it. It has a position and an angle in the 3D, schematic and
    peg-board views, a bounding box, and, in 3D and on the peg board, a point for
    its seated terminal and one where a wire leaves it.
    """

    _table: PJTCavitiesTable = None

    @_check_types.do
    def delete(self) -> None:
        """
        Delete this cavity row, and first its seated terminal if it has one.

        ``PJTTerminal.delete()`` in turn cascades to that terminal's own seal. A cavity
        is structural (fixed by its housing's own part definition) and is never
        independently deletable by the user; in practice the only caller is
        ``PJTHousing.delete()``'s own cascade, but this stays correct regardless of
        caller. The owning housing's cached cavity and terminal lists are reset.

        Phase 5 of the point-safety-check rollout (2026-09-02, see TODO.md). It does not
        yet cascade to or from any wire attached through this cavity's terminal: that
        is a later phase (wires survive a cavity or terminal delete, dangling; see the
        design spec's "Housing delete cascade, wires survive" worked example).
        """

        # Read before the row goes: the housing caches its cavity and
        # terminal lists (PJTHousing.cavities/.terminals), and a deleted
        # cavity has to come out of them. Without that, PJTHousing.delete()
        # -- which runs after Housing.delete() has already deleted every
        # cavity through its own facades -- walked the stale list and deleted
        # each cavity a second time (RowDeletedError).
        housing = self.housing

        terminal = self.terminal
        if terminal is not None:
            terminal.delete()

        super().delete()

        housing._stored_cavities = None  # NOQA
        housing._stored_terminals = None  # NOQA

    @_check_types.do
    def get_object(self) -> "_cavity_obj.Cavity":
        """
        Return the live scene object of this cavity.

        :returns: The object, or ``None`` when none is bound.
        :rtype: :class:`~harness_designer.objects.cavity.Cavity` | None
        """

        if self._obj is not None:
            return self._obj()

        return self._obj

    @_check_types.do
    def __release_obj_ref(self, _: weakref.ref) -> None:
        """
        Forget the scene object once it has been collected.

        :param _: The dead weak reference. Unused.
        :type _: weakref.ref
        """

        self._obj = None

    @_check_types.do
    def set_object(self, obj: "_cavity_obj.Cavity") -> None:
        """
        Bind the live scene object, keeping only a weak reference to it.

        Binding an object also runs the callbacks waiting on
        :meth:`~harness_designer.database.project_db.pjt_bases.PJTEntryBase.bind_object`.

        :param obj: The scene object, or ``None`` to unbind.
        :type obj: :class:`~harness_designer.objects.cavity.Cavity` | None
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @property
    @_check_types.do
    def table(self) -> PJTCavitiesTable:
        """
        The table this row belongs to.

        :returns: The table.
        :rtype: :class:`PJTCavitiesTable`
        """

        return self._table

    _stored_aabb: np.ndarray | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=1)
    @_check_types.do
    def aabb(self) -> np.ndarray:
        """
        The cavity's axis-aligned bounding box in world space.

        :returns: A float32 array, read from the row once and kept.
        :rtype: :class:`numpy.ndarray`
        """

        if self._stored_aabb is DefaultStoredValue:
            value = self._table.select('aabb', id=self._db_id)[0][0]

            self._stored_aabb = np.array(eval(value), dtype=np.float32)

        return self._stored_aabb

    @aabb.setter
    @_check_types.do
    def aabb(self, value: np.ndarray) -> None:
        """
        Set and store the axis-aligned bounding box.

        :param value: The new corner points.
        :type value: :class:`numpy.ndarray`
        """

        self._stored_aabb = value

        value_list = [[float(str(item)) for item in items]
                 for items in value.tolist()]

        self._table.update(self._db_id, aabb=str(value_list))
        self._populate('aabb')

    _stored_obb: np.ndarray | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=1)
    @_check_types.do
    def obb(self) -> np.ndarray:
        """
        The cavity's oriented bounding box in world space.

        :returns: A float32 array, read from the row once and kept.
        :rtype: :class:`numpy.ndarray`
        """

        if self._stored_obb is DefaultStoredValue:
            value = self._table.select('obb', id=self._db_id)[0][0]

            self._stored_obb = np.array(eval(value), dtype=np.float32)

        return self._stored_obb

    @obb.setter
    @_check_types.do
    def obb(self, value: np.ndarray) -> None:
        """
        Set and store the oriented bounding box.

        :param value: The new corner points.
        :type value: :class:`numpy.ndarray`
        """

        self._stored_obb = value

        value_list = [[float(str(item)) for item in items]
                 for items in value.tolist()]

        self._table.update(self._db_id, obb=str(value_list))
        self._populate('obb')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def terminal(self) -> _Union["_pjt_terminal.PJTTerminal", None]:
        """
        The terminal seated in this cavity.

        :returns: The terminal row, or ``None``.
        :rtype: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal` | None
        """

        terminal_ids = self._table.db.pjt_terminals_table.select('id', cavity_id=self._db_id)

        if terminal_ids:
            return self._table.db.pjt_terminals_table[terminal_ids[0][0]]
    
    _stored_terminal_position3d: _Union["_pjt_point3d.PJTPoint3D", None, DefaultStoredValueType] = DefaultStoredValue

    @property
    @_check_types.do
    def terminal_position3d(self) -> _point.Point:
        """
        The 3D point of the terminal seated, or to be seated, in the cavity.

        :returns: The point; it is created on first use, see :attr:`terminal_position3d_id`.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_terminal_position3d is DefaultStoredValue:
            point_id = self.terminal_position3d_id

            if point_id is None:
                self._stored_terminal_position3d = None
            else:
                self._stored_terminal_position3d = self._table.db.pjt_points3d_table[point_id]

        if self._stored_terminal_position3d is not None:
            if self._obj is not None:
                self._stored_terminal_position3d.add_object(self._obj())

            return self._stored_terminal_position3d.point

    @property
    @_check_types.do
    def terminal_position3d_id(self) -> bytes:
        """
        Row id of the cavity's 3D terminal point.

        When the column is NULL it is filled on first access. A terminal seated here
        has a point of its own, and that row IS the cavity's terminal point (one row,
        one slot), so it is used; otherwise a new point is created halfway along the
        cavity's length in front of its position.

        :returns: The point row id.
        :rtype: bytes
        """

        point_id = self._table.select('terminal_point3d_id', id=self._db_id)[0][0]

        if point_id is None:
            # A terminal seated here has a point of its own, and that row IS the cavity's terminal point
            # (one row, one slot): a second row for the same place would be a second allocation.
            seated = self._table.db.pjt_terminals_table.select('point3d_id', cavity_id=self._db_id)

            if seated and seated[0][0] is not None:
                point_id = seated[0][0]
                self._table.update(self._db_id, terminal_point3d_id=point_id)
                self._populate('terminal_position3d_id')

                return point_id

            cavity = self.part

            length = cavity.length

            ref = _point.Point(0.0, 0.0, length)

            position = self.position3d

            ref @= self.angle3d
            ref += position

            x, y, z = (position + ((ref - position) / 2.0)).as_float

            point = self._table.db.pjt_points3d_table.insert(x=x, y=y, z=z)
            point_id = point.db_id
            self._table.update(self._db_id, terminal_point3d_id=point_id)
            self._populate('terminal_position3d_id')

        return point_id

    @terminal_position3d_id.setter
    @_check_types.do
    def terminal_position3d_id(self, value: bytes) -> None:
        """
        Set the 3D terminal point.

        :param value: A ``pjt_points3d`` row id.
        :type value: bytes
        """

        self._stored_terminal_position3d = DefaultStoredValue

        self._table.update(self._db_id, terminal_point3d_id=value)
        self._populate('terminal_position3d_id')

    _stored_wire_position3d: _Union["_pjt_point3d.PJTPoint3D", None, DefaultStoredValueType] = DefaultStoredValue

    @property
    @_check_types.do
    def wire_position3d(self) -> _point.Point:
        """
        The wire-side layout point of the cavity.

        This is where a wire's layout attaches on the cavity's wire-exit side. It is
        lazily created and persisted on first access, see :attr:`wire_position3d_id`.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_wire_position3d is DefaultStoredValue:
            point_id = self.wire_position3d_id

            if point_id is None:
                self._stored_wire_position3d = None
            else:
                self._stored_wire_position3d = self._table.db.pjt_points3d_table[point_id]

        if self._stored_wire_position3d is not None:
            if self._obj is not None:
                self._stored_wire_position3d.add_object(self._obj())

            return self._stored_wire_position3d.point

    @property
    @_check_types.do
    def wire_position3d_id(self) -> bytes:
        """
        Row id of the wire-side layout point in ``pjt_points3d``.

        It is created and persisted on first access when the ``wire_point3d_id``
        column is NULL.

        The real wire-side mesh surface's own centroid is preferred (from the live 3D
        object, when one exists: ``wire_surface_center()``, the same location
        ``match_cavity_surfaces()`` resolved for this cavity's wire side). The fallback
        is a point derived from the cavity's own length and angle (its wire-side back
        face centre, local -Z per the cavity-frame convention, see
        ``terminal_handler._female_terminal_position`` for the explanation of that
        sign), used when no live 3D object is available yet (e.g. still mid project
        load, before the owning housing's model has finished setting up its mesh
        picker).

        :returns: The point row id.
        :rtype: bytes
        """

        point_id = self._table.select('wire_point3d_id', id=self._db_id)[0][0]

        if point_id is None:
            center = None

            cavity_obj = self.get_object()
            if cavity_obj is not None and cavity_obj.obj3d is not None:
                center = cavity_obj.obj3d.wire_surface_center()

            if center is None:
                cav_length = float(self.part.length)
                center = _point.Point(0.0, 0.0, -cav_length / 2.0)
                center @= self.angle3d
                center += self.position3d

            x, y, z = center.as_float

            point = self._table.db.pjt_points3d_table.insert(x=x, y=y, z=z)
            point_id = point.db_id
            self._table.update(self._db_id, wire_point3d_id=point_id)
            self._populate('wire_position3d_id')

        return point_id

    @wire_position3d_id.setter
    @_check_types.do
    def wire_position3d_id(self, value: bytes) -> None:
        """
        Set the wire-side layout point's row id.

        :param value: A ``pjt_points3d`` row id.
        :type value: bytes
        """

        self._stored_wire_position3d = DefaultStoredValue

        self._table.update(self._db_id, wire_point3d_id=value)
        self._populate('wire_position3d_id')

    @property
    @_check_types.do
    def wire_position3d_id_raw(self) -> bytes | None:
        """
        The raw ``wire_point3d_id`` column value.

        Unlike :attr:`wire_position3d_id`, this never creates and persists a point. Use
        it for "has a wire ever attached here" checks (e.g. is this wire
        housing-attached) that must not force a point into existence for every cavity
        in the project just by asking.

        :returns: The id, or ``None`` if no wire has been routed to the cavity.
        :rtype: bytes | None
        """
     
        return self._table.select('wire_point3d_id', id=self._db_id)[0][0]

    _stored_terminal_position_pegboard: _Union["_pjt_point_pegboard.PJTPointPegboard", None, DefaultStoredValueType] = DefaultStoredValue

    @property
    @_check_types.do
    def terminal_position_pegboard(self) -> _point.Point:
        """
        Peg-board mirror of :attr:`terminal_position3d`.

        :returns: The point; it is created on first use, see
                  :attr:`terminal_position_pegboard_id`.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_terminal_position_pegboard is DefaultStoredValue:
            point_id = self.terminal_position_pegboard_id

            if point_id is None:
                self._stored_terminal_position_pegboard = None
            else:
                self._stored_terminal_position_pegboard = self._table.db.pjt_points_pegboard_table[point_id]

        if self._stored_terminal_position_pegboard is not None:
            if self._obj is not None:
                self._stored_terminal_position_pegboard.add_object(self._obj())

            return self._stored_terminal_position_pegboard.point

    @property
    @_check_types.do
    def terminal_position_pegboard_id(self) -> bytes:
        """
        Peg-board mirror of :attr:`terminal_position3d_id`.

        When the ``terminal_point_pegboard_id`` column is NULL a point is created and
        persisted on first access, with the same formula as the 3D one but in the
        peg-board frame (``angle_pegboard`` and ``position_pegboard``). Y is honoured
        through that rotation.

        :returns: The point row id.
        :rtype: bytes
        """
        
        point_id = self._table.select('terminal_point_pegboard_id', id=self._db_id)[0][0]
        if point_id is None:
            # Mirrors terminal_position3d_id's own formula exactly
            # (this cavity's own seated-terminal midpoint, rotated by
            # this cavity's own angle and offset by its own position)
            # but in the peg-board frame -- angle_pegboard/
            # position_pegboard in place of angle3d/position3d.
            # Honors Y naturally through that same rotation, same as
            # position_pegboard's own seed in objects_pegboard/
            # cavity.py.
            length = float(self.part.length)
            ref = _point.Point(0.0, 0.0, length)
            position = self.position_pegboard
            ref @= self.angle_pegboard
            ref += position
            x, y, z = (position + ((ref - position) / 2.0)).as_float
            point = self._table.db.pjt_points_pegboard_table.insert(x=x, y=y, z=z)
            point_id = point.db_id
            self._table.update(self._db_id, terminal_point_pegboard_id=point_id)
            self._populate('terminal_position_pegboard_id')

        return point_id

    @terminal_position_pegboard_id.setter
    @_check_types.do
    def terminal_position_pegboard_id(self, value: bytes) -> None:
        """
        Set the peg-board terminal point.

        :param value: A ``pjt_points_pegboard`` row id.
        :type value: bytes
        """

        self._stored_terminal_position_pegboard = DefaultStoredValue

        self._table.update(self._db_id, terminal_point_pegboard_id=value)
        self._populate('terminal_position_pegboard_id')

    _stored_wire_position_pegboard: _Union["_pjt_point_pegboard.PJTPointPegboard", None, DefaultStoredValueType] = DefaultStoredValue

    @property
    @_check_types.do
    def wire_position_pegboard(self) -> _point.Point:
        """
        Peg-board mirror of :attr:`wire_position3d`.

        It is where a wire's layout attaches on this cavity's wire-exit side.

        :returns: The point; it is created on first use, see
                  :attr:`wire_position_pegboard_id`.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_wire_position_pegboard is DefaultStoredValue:
            point_id = self.wire_position_pegboard_id

            if point_id is None:
                self._stored_wire_position_pegboard = None
            else:
                self._stored_wire_position_pegboard = self._table.db.pjt_points_pegboard_table[point_id]

        if self._stored_wire_position_pegboard is not None:
            if self._obj is not None:
                self._stored_wire_position_pegboard.add_object(self._obj())

            return self._stored_wire_position_pegboard.point

    @property
    @_check_types.do
    def wire_position_pegboard_id(self) -> bytes:
        """
        Peg-board mirror of :attr:`wire_position3d_id`.

        When the ``wire_point_pegboard_id`` column is NULL a point is created and
        persisted on first access, with the same formula as the 3D fallback (the
        cavity's wire-side back face centre, local -Z) in the peg-board frame. This is
        the waypoint where a wire exits the back plane of the cavity
        (``Terminal.add_wire`` gives it its own ``pjt_wire_layouts`` row, as for the
        terminal's own ``wire_position_pegboard``). Y is honoured through that
        rotation; the next waypoint on the wire past this one is free space and gets
        Y=0 from ``Camera.screen_to_world()`` as usual.

        :returns: The point row id.
        :rtype: bytes
        """

        point_id = self._table.select('wire_point_pegboard_id', id=self._db_id)[0][0]
        if point_id is None:
            # Mirrors wire_position3d_id's own no-live-object fallback
            # formula exactly (this cavity's own wire-side/back face
            # center, local -Z per the cavity-frame convention,
            # rotated by this cavity's own angle and offset by its
            # own position) but in the peg-board frame --
            # angle_pegboard/position_pegboard in place of angle3d/
            # position3d. This is the waypoint where a wire exits the
            # back plane of the cavity (Terminal.add_wire gives it its
            # own pjt_wire_layouts row, same as the terminal's own
            # wire_position_pegboard) -- honors Y naturally through
            # that same rotation; the very next waypoint made on the
            # wire past this one is free-space and gets Y=0 from
            # Camera.screen_to_world() as usual.
            cav_length = float(self.part.length)
            center = _point.Point(0.0, 0.0, -cav_length / 2.0)
            center @= self.angle_pegboard
            center += self.position_pegboard
            x, y, z = center.as_float
            point = self._table.db.pjt_points_pegboard_table.insert(x=x, y=y, z=z)
            point_id = point.db_id
            self._table.update(self._db_id, wire_point_pegboard_id=point_id)
            self._populate('wire_position_pegboard_id')

        return point_id

    @wire_position_pegboard_id.setter
    @_check_types.do
    def wire_position_pegboard_id(self, value: bytes) -> None:
        """
        Set the peg-board wire-side point.

        :param value: A ``pjt_points_pegboard`` row id.
        :type value: bytes
        """

        self._stored_wire_position_pegboard = DefaultStoredValue

        self._table.update(self._db_id, wire_point_pegboard_id=value)
        self._populate('wire_position_pegboard_id')

    @property
    @_check_types.do
    def wire_position_pegboard_id_raw(self) -> bytes | None:
        """
        The raw ``wire_point_pegboard_id`` column value.

        Unlike :attr:`wire_position_pegboard_id`, this never creates and persists a
        point; it mirrors :attr:`wire_position3d_id_raw`.

        :returns: The id, or ``None`` if no wire has been routed to the cavity on the peg
                  board.
        :rtype: bytes | None
        """

        return self._table.select('wire_point_pegboard_id', id=self._db_id)[0][0]

    @property
    @_check_types.do
    def terminal_position2d(self) -> _point.Point:
        """
        The schematic point of the cavity's terminal: the cavity's own point.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self.position2d

    @property
    @_check_types.do
    def terminal_position2d_id(self) -> bytes:
        """
        Row id of the schematic terminal point: the cavity's own ``position2d_id``.

        :returns: The point row id.
        :rtype: bytes
        """

        return self.position2d_id

    @terminal_position2d_id.setter
    @_check_types.do
    def terminal_position2d_id(self, value: bytes) -> None:
        """
        Set the schematic terminal point, which is the cavity's own point.

        :param value: A ``pjt_points2d`` row id.
        :type value: bytes
        """

        self.position2d_id = value
        self._populate('terminal_position2d_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def seal(self) -> _Union["_pjt_seal.PJTSeal", None]:
        """
        The seal assigned to this cavity.

        :returns: The seal row, or ``None``.
        :rtype: :class:`~harness_designer.database.project_db.pjt_seal.PJTSeal` | None
        """

        seal_ids = self._table.db.pjt_seals_table.select('id', cavity_id=self._db_id)

        if seal_ids:
            return self._table.db.pjt_seals_table[seal_ids[0][0]]

    @property
    @_check_types.do
    def seal_position3d(self) -> _point.Point:
        """
        The 3D point of a seal here: the cavity's terminal point.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self.terminal_position3d

    @property
    @_check_types.do
    def seal_position3d_id(self) -> bytes:
        """
        Row id of the seated terminal's 3D point, used for a seal.

        A terminal has to be seated in the cavity.

        :returns: The point row id.
        :rtype: bytes
        """

        return self.terminal.position3d_id

    _stored_part: _Union["_cavity.Cavity", None, DefaultStoredValueType] = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def part(self) -> "_cavity.Cavity":
        """
        The catalog cavity of this row.

        Looked up once and kept. When a scene object is bound it is registered with the
        part so that it reloads when the part changes.

        :returns: The part, or ``None`` when the row has no part id.
        :rtype: :class:`~harness_designer.database.global_db.cavity.Cavity`
        """

        if self._stored_part is DefaultStoredValue:
            part_id = self.part_id

            if part_id is None:
                self._stored_part = None
            else:
                self._stored_part = self._table.db.global_db.cavities_table[part_id]

        if self._stored_part is not None:
            if self._obj is not None:
                self._stored_part.add_object(self._obj())

        return self._stored_part

    @_check_types.do
    def _update_angle2d(self, angle: _angle.Angle) -> None:
        """
        Store a new schematic angle and turn the seated terminal with it.

        Nothing is written if the angle holds a NaN.

        :param angle: The cavity's new schematic angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        quat = eval(self._table.select('quat2d', id=self._db_id)[0][0])
        euler = eval(self._table.select('angle2d', id=self._db_id)[0][0])

        o_angle = _angle.Angle.from_quat(quat, euler)

        quat = str(list(angle.as_quat_float))
        euler = str(list(angle.as_euler_float))

        if 'nan' in euler or 'nan' in quat:
            return

        self._table.update(self._db_id, quat2d=quat)
        self._table.update(self._db_id, angle2d=euler)

        delta = angle - o_angle

        terminal = self.terminal
        if terminal is not None:
            t_angle = terminal.angle2d
            t_angle += delta

        self._populate('angle2d')

    @_check_types.do
    def _update_angle3d(self, angle: _angle.Angle) -> None:
        """
        Store a new 3D angle and carry the cavity's contents round with it.

        The seated terminal, or else the seal, is rotated about the cavity's position
        and given the same angle; the bounding boxes are rotated too. Nothing is written
        if the angle holds a NaN. Bound to the angle returned by :attr:`angle3d`.

        :param angle: The cavity's new 3D angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        quat = eval(self._table.select('quat3d', id=self._db_id)[0][0])
        euler = eval(self._table.select('angle3d', id=self._db_id)[0][0])

        o_angle = _angle.Angle.from_quat(quat, euler)
        inverse_angle = o_angle.inverse
        position = self.position3d

        quat = str(list(angle.as_quat_float))
        euler = str(list(angle.as_euler_float))

        if 'nan' in euler or 'nan' in quat:
            return

        self._table.update(self._db_id, quat3d=quat)
        self._table.update(self._db_id, angle3d=euler)

        accessory = self.terminal or self.seal
        if accessory is not None:
            a_position = accessory.position3d
            pos = a_position.copy()
            pos -= position
            pos @= inverse_angle
            pos @= angle
            pos += position

            delta = pos - a_position
            a_position += delta

            old_angle = accessory.angle3d
            quat = angle.as_quat_numpy

            with old_angle:
                old_angle._q.w = quat[0]  # NOQA
                old_angle._q.x = quat[1]  # NOQA
                old_angle._q.y = quat[2]  # NOQA
                old_angle._q.z = quat[3]  # NOQA

                old_angle.x = angle.x
                old_angle.y = angle.y
                old_angle.z = angle.z

                old_angle._matrix[:] = angle.as_matrix_numpy.copy()  # NOQA

            old_angle._process_callbacks()  # NOQA

        aabb = self.aabb
        obb = self.obb

        aabb -= position
        obb -= position

        aabb @= inverse_angle
        obb @= inverse_angle

        aabb @= angle
        obb @= angle

        aabb += position
        obb += position

        self.aabb = aabb
        self.obb = obb

        self._populate('angle3d')

    @_check_types.do
    def _update_angle_pegboard(self, angle: _angle.Angle) -> None:
        """
        Store a new peg-board angle and carry the seated terminal round with it.

        Mirrors :meth:`_update_angle3d`, minus the aabb/obb rotation (peg-board
        cavities have no such 3D-mesh geometry) and minus the ``or self.seal``
        accessory fallback: a seal is not viewable in the peg-board editor, so only a
        seated terminal's position and angle ride along with this cavity's rotation.

        :param angle: The cavity's new peg-board angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        quat = eval(self._table.select('quat_pegboard', id=self._db_id)[0][0])
        euler = eval(self._table.select('angle_pegboard', id=self._db_id)[0][0])

        o_angle = _angle.Angle.from_quat(quat, euler)
        inverse_angle = o_angle.inverse
        position = self.position_pegboard

        quat = str(list(angle.as_quat_float))
        euler = str(list(angle.as_euler_float))

        if 'nan' in euler or 'nan' in quat:
            return

        self._table.update(self._db_id, quat_pegboard=quat)
        self._table.update(self._db_id, angle_pegboard=euler)

        terminal = self.terminal
        if terminal is not None:
            t_position = terminal.position_pegboard
            pos = t_position.copy()
            pos -= position
            pos @= inverse_angle
            pos @= angle
            pos += position

            delta = pos - t_position
            t_position += delta

            old_angle = terminal.angle_pegboard
            quat_arr = angle.as_quat_numpy

            with old_angle:
                old_angle._q.w = quat_arr[0]  # NOQA
                old_angle._q.x = quat_arr[1]  # NOQA
                old_angle._q.y = quat_arr[2]  # NOQA
                old_angle._q.z = quat_arr[3]  # NOQA

                old_angle.x = angle.x
                old_angle.y = angle.y
                old_angle.z = angle.z

                old_angle._matrix[:] = angle.as_matrix_numpy.copy()  # NOQA

            old_angle._process_callbacks()  # NOQA

        self._populate('angle_pegboard')

    @property
    @_check_types.do
    def angle3d(self) -> _angle.Angle:
        """
        The cavity's 3D angle, a view of the angle pool.

        It is built once and cached on this row object (see the module docstring of
        ``pjt_housing.py``, "POOLED 3D STORAGE", section 7), with
        :meth:`_update_angle3d` bound to it.

        :returns: The angle.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        if self._stored_angle3d is DefaultStoredValue:
            if self._angle3d_db_id is None:
                self._angle3d_db_id = uuid.uuid4().bytes

            angle = self._table.db.slot_pools3d.build_angle('pjt_cavities', self._db_id, self._angle3d_db_id)
            angle.bind(self._update_angle3d)
            self._stored_angle3d = angle

        return self._stored_angle3d


class PJTCavityControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor of a cavity.

    A housing loads all of its cavities as tabs in a notebook (see
    ``PJTHousingControl``), so this is itself a notebook, like every other
    per-part-type control (``PJTTerminalControl`` is the reference), rather than a
    ``Category`` page wrapping a second, nested notebook.

    The pages are General, Angle, Position, Visible, Terminal, Seal and Part. A page
    is filled in only when it is shown.
    """

    _label = 'Cavity'

    @_check_types.do
    def GetLabel(self) -> str:
        """
        Return the tab label a parent notebook should use for this control.

        :returns: The label.
        :rtype: str
        """

        return self._label

    @_check_types.do
    def SetLabel(self, value: str) -> None:
        """
        Set the tab label a parent notebook should use for this control.

        :param value: The label.
        :type value: str
        """

        self._label = value

    @_check_types.do
    def SetIndex(self, index: int) -> None:
        """
        Label the control ``Cavity`` followed by a number.

        :param index: The number to show.
        :type index: int
        """

        self.SetLabel(f'Cavity {index}')

    @_check_types.do
    def set_obj(self, db_obj: PJTCavity | None) -> None:
        """
        Point the editor at a cavity row, or clear it.

        :param db_obj: The row to edit, or ``None``.
        :type db_obj: :class:`PJTCavity` | None
        """

        self._lazy_set_obj(db_obj)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill the controls of one page from the current row.

        :param index: Index of the page to load.
        :type index: int
        """

        page = self.widget(index)
        db_obj = self.db_obj

        if page is self._general_page:
            self.name_ctrl.set_obj(db_obj)
            self.notes_ctrl.set_obj(db_obj)
        elif page is self._angle_page:
            self.angle2d_ctrl.set_obj(db_obj)
            self.angle3d_ctrl.set_obj(db_obj)
            self.angle_pegboard_ctrl.set_obj(db_obj)
        elif page is self._position_page:
            self.position2d_ctrl.set_obj(db_obj)
            self.position3d_ctrl.set_obj(db_obj)
            self.position_pegboard_ctrl.set_obj(db_obj)
        elif page is self._visible_page:
            self.visible2d_ctrl.set_obj(db_obj)
            self.visible3d_ctrl.set_obj(db_obj)
        elif page is self._terminal_page:
            self.terminal_ctrl.set_obj(None if db_obj is None else db_obj.terminal)
        elif page is self._seal_page:
            self.seal_ctrl.set_obj(None if db_obj is None else db_obj.seal)
        elif page is self._part_page:
            self.part_ctrl.set_obj(None if db_obj is None else db_obj.part)

        self._tab_loaded[index] = True

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the editor pages and their controls.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget
        """

        self.db_obj: PJTCavity | None = None
        self._label = 'Cavity'

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')
        self.name_ctrl = NameControl(general_page)
        self.notes_ctrl = NotesControl(general_page)

        general_page.addWidget(self.name_ctrl)
        general_page.addWidget(self.notes_ctrl)

        self._angle_page = angle_page = _prop_ctrls.Category(self, 'Angle')
        self.angle2d_ctrl = Angle2DControl(angle_page)
        self.angle3d_ctrl = Angle3DControl(angle_page)
        self.angle_pegboard_ctrl = AnglePegboardControl(angle_page)

        angle_page.addWidget(self.angle2d_ctrl)
        angle_page.addWidget(self.angle3d_ctrl)
        angle_page.addWidget(self.angle_pegboard_ctrl)

        self._position_page = position_page = _prop_ctrls.Category(self, 'Position')
        self.position2d_ctrl = Position2DControl(position_page)
        self.position3d_ctrl = Position3DControl(position_page)
        self.position_pegboard_ctrl = PositionPegboardControl(position_page)

        position_page.addWidget(self.position2d_ctrl)
        position_page.addWidget(self.position3d_ctrl)
        position_page.addWidget(self.position_pegboard_ctrl)

        self._visible_page = visible_page = _prop_ctrls.Category(self, 'Visible')
        self.visible2d_ctrl = Visible2DControl(visible_page)
        self.visible3d_ctrl = Visible3DControl(visible_page)

        visible_page.addWidget(self.visible2d_ctrl)
        visible_page.addWidget(self.visible3d_ctrl)

        self._terminal_page = terminal_page = _prop_ctrls.Category(self, 'Terminal')

        from . import pjt_terminal as _pjt_terminal  # NOQA

        self.terminal_ctrl = _pjt_terminal.PJTTerminalControl(terminal_page)

        terminal_page.addWidget(self.terminal_ctrl)

        self._seal_page = seal_page = _prop_ctrls.Category(self, 'Seal')

        from . import pjt_seal as _pjt_seal  # NOQA

        self.seal_ctrl = _pjt_seal.PJTSealControl(seal_page)

        seal_page.addWidget(self.seal_ctrl)

        self._part_page = part_page = _prop_ctrls.Category(self, 'Part')
        from ..global_db import cavity as _cavity  # NOQA

        self.part_ctrl = _cavity.CavityControl(part_page)

        part_page.addWidget(self.part_ctrl)

        for page in (
            general_page,
            angle_page,
            position_page,
            visible_page,
            terminal_page,
            seal_page,
            part_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
