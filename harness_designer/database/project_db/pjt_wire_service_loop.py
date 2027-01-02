# © 2025-2026 Kevin G. Schlosser

"""
Wire service loops of a project: the table, the row object and the control.

A service loop is a placed loop of spare wire. This module defines
:class:`PJTWireServiceLoopsTable`, :class:`PJTWireServiceLoop` and
:class:`PJTWireServiceLoopControl`.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable, Union as _Union

import math
import numpy as np
import weakref
from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
from . import pjt_circuit as _pjt_circuit
from ..global_db import wire as _wire
from ..global_db import wire_conductor as _wire_conductor
from .mixins import (
    WireOperatingTempMixin,
    Angle3DMixin, Angle3DControl,
    AnglePegboardMixin, AnglePegboardControl,
    StartStopPosition3DMixin, StartStopPosition3DControl,
    StartStopPositionPegboardMixin, StartStopPositionPegboardControl,
    PartMixin,
    Visible3DMixin, Visible3DControl,
    VisiblePegboardMixin,
    NameMixin, NameControl,
    NotesMixin,  NotesControl,
    SmoothMixin, SmoothControl
)
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_terminal as _pjt_terminal
    from . import pjt_wire as _pjt_wire
    from . import pjt_cable_conductor as _pjt_cable_conductor
    from ...objects import wire_service_loop as _wire_service_loop_obj
    from ... import ui as _ui


class PJTWireServiceLoopsTable(PJTTableBase):
    """
    The ``pjt_wire_service_loops`` table: every service loop in the project.

    Rows are returned as :class:`PJTWireServiceLoop` objects. The table class
    also owns the one :class:`PJTWireServiceLoopControl` shared by all loops.
    """

    __table_name__ = 'pjt_wire_service_loops'

    _control: "PJTWireServiceLoopControl" = None

    @property
    @_check_types.do
    def control(self) -> "PJTWireServiceLoopControl":
        """
        The editor control shared by every wire service loop.

        :returns: The control created by :meth:`start_control`.
        :rtype: :class:`PJTWireServiceLoopControl`

        :raises RuntimeError: :meth:`start_control` has not been called yet.
        """

        if self._control is None:
            raise RuntimeError('sanity check')

        return self._control

    @classmethod
    @_check_types.do
    def start_control(cls, mainframe: "_ui.MainFrame") -> None:
        """
        Create the shared service loop editor control, hidden.

        :param mainframe: Main application window, the parent of the control.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        cls._control = PJTWireServiceLoopControl(mainframe)
        cls._control.hide()

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Check the stored table against its schema definition.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import wire_service_loops

        return wire_service_loops.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_wire_service_loops`` table in the database.
        """

        from ..create_database import wire_service_loops

        wire_service_loops.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the columns of an existing table up to date.
        """

        from ..create_database import wire_service_loops

        wire_service_loops.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTWireServiceLoop"]:
        """
        Iterate over the service loops of the project.

        :returns: A generator that yields one :class:`PJTWireServiceLoop` per row.
        :rtype: Iterable[:class:`PJTWireServiceLoop`]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTWireServiceLoop(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTWireServiceLoop":
        """
        Get the service loop with a given row id.

        :param item: Row id of the loop.
        :type item: int | bytes | str

        :returns: The loop row object.
        :rtype: :class:`PJTWireServiceLoop`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a ``str``; lookup by name is not supported.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTWireServiceLoop or item in self:
                return PJTWireServiceLoop(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, part_id: bytes, name: str, start_point3d_id: bytes, stop_point3d_id: bytes,
               circuit_id: bytes | None, is_visible: bool, quat: np.ndarray,
               cable_conductor_id: bytes | None = None) -> "PJTWireServiceLoop":
        """
        Add a wire service loop to the project.

        The loop starts with no peg board end points, zero Euler angles, empty notes
        and no smooth or operating temperature setting. The circuit's cached member
        lists are dropped afterwards.

        :param part_id: Catalog wire part id. For a loop in a cable lead this is the
                        cable's part.
        :type part_id: bytes

        :param name: Name of the loop.
        :type name: str

        :param start_point3d_id: 3D point row at the start of the loop.
        :type start_point3d_id: bytes

        :param stop_point3d_id: 3D point row at the end of the loop.
        :type stop_point3d_id: bytes

        :param circuit_id: Circuit the loop belongs to, ``None`` for none.
        :type circuit_id: bytes | None

        :param is_visible: Whether the loop is shown in the 3D view.
        :type is_visible: bool

        :param quat: 3D orientation quaternion, stored in the ``quat3d`` column.
        :type quat: :class:`numpy.ndarray`

        :param cable_conductor_id: The ``pjt_cable_conductors`` row whose lead the
                                   loop is in (the loop is then that conductor's
                                   wire), or ``None`` for a loop in an ordinary wire.
        :type cable_conductor_id: bytes | None

        :returns: The new service loop.
        :rtype: :class:`PJTWireServiceLoop`
        """

        db_id = PJTTableBase.insert(
            self, part_id=part_id, name=name, circuit_id=circuit_id,
            start_point3d_id=start_point3d_id, stop_point3d_id=stop_point3d_id,
            quat3d=str([float(str(v)) for v in quat.tolist()]), is_visible3d=int(is_visible),
            start_point_pegboard_id=None, stop_point_pegboard_id=None, notes='',
            angle3d='[0.0, 0.0, 0.0]', quat_pegboard='[1.0, 0.0, 0.0, 0.0]',
            angle_pegboard='[0.0, 0.0, 0.0]', is_visible_pegboard=1, smooth=None,
            operating_temp=None, cable_conductor_id=cable_conductor_id)

        self.db.pjt_circuits_table.members_changed(circuit_id)

        return PJTWireServiceLoop(self, db_id)


@capturable()
class PJTWireServiceLoop(PJTEntryBase, Angle3DMixin, AnglePegboardMixin, StartStopPosition3DMixin,
                         StartStopPositionPegboardMixin,
                         PartMixin, Visible3DMixin, VisiblePegboardMixin, NotesMixin, NameMixin, SmoothMixin,
                         WireOperatingTempMixin):
    """
    One wire service loop placed in a project.

    A row of ``pjt_wire_service_loops``: a loop of spare wire with a start and a
    stop point in the 3D and peg board views. Its catalog part gives colour, size
    and resistance; for a loop in a cable lead the part is the cable conductor's.
    """

    _table: PJTWireServiceLoopsTable = None

    @_check_types.do
    def delete(self) -> None:
        """
        Delete this service loop row and update its circuit.

        The circuit's cached member lists are dropped.
        """

        circuit_id = self.circuit_id

        super().delete()

        self._table.db.pjt_circuits_table.members_changed(circuit_id)

    @_check_types.do
    def get_object(self) -> _Union["_wire_service_loop_obj.WireServiceLoop", None]:
        """
        Get the live scene object of this loop.

        :returns: The loop object, or ``None`` when none is attached.
        :rtype: :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop` | None
        """

        if self._obj is not None:
            return self._obj()

        return self._obj

    @_check_types.do
    def __release_obj_ref(self, _: weakref.ref) -> None:
        """
        Forget the scene object once it has been garbage collected.

        :param _: The dead weak reference, unused.
        :type _: :class:`weakref.ref`
        """

        self._obj = None

    @_check_types.do
    def set_object(self, obj: "_wire_service_loop_obj.WireServiceLoop") -> None:
        """
        Attach the live scene object to this row.

        Only a weak reference is kept. Callbacks registered with
        :meth:`bind_object` are run with the new object.

        :param obj: The loop object, or ``None`` to detach.
        :type obj: :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop`
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @property
    @dump_property(severity=2)
    @_check_types.do
    def terminal(self) -> _Union["_pjt_terminal.PJTTerminal", None]:
        """
        The terminal at either end of the loop.

        A terminal is found when its ``wire_point3d_id`` is one of the loop's 3D
        points; the start end is looked at first.

        :returns: The terminal, or ``None`` when neither end is on one.
        :rtype: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal` | None
        """

        start_position_id = self.start_position3d_id
        stop_position_id = self.stop_position3d_id

        start_position_ids = self.table.db.pjt_terminals_table.select(
            'id', wire_point3d_id=start_position_id)

        stop_position_ids = self.table.db.pjt_terminals_table.select(
            'id', wire_point3d_id=stop_position_id)

        if start_position_ids:
            return self.table.db.pjt_terminals_table[start_position_ids[0][0]]

        if stop_position_ids:
            return self.table.db.pjt_terminals_table[stop_position_ids[0][0]]

    @property
    @dump_property(severity=2)
    @_check_types.do
    def wire(self) -> "_pjt_wire.PJTWire":
        """
        A wire that shares an end point with the loop.

        A wire starting at the loop's start point is preferred over a wire stopping
        at the loop's stop point.

        :returns: The wire, or ``None`` when neither is found.
        :rtype: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | None
        """

        start_position_id = self.start_position3d_id
        stop_position_id = self.stop_position3d_id

        start_position_ids = self.table.db.pjt_wires_table.select(
            'id', start_point3d_id=start_position_id)

        stop_position_ids = self.table.db.pjt_wires_table.select(
            'id', stop_point3d_id=stop_position_id)

        if start_position_ids:
            return self.table.db.pjt_wires_table[start_position_ids[0][0]]

        if stop_position_ids:
            return self.table.db.pjt_wires_table[stop_position_ids[0][0]]

    @property
    @_check_types.do
    def length_mm(self) -> float:
        """
        Length of wire in the loop, in millimeters.

        This is the length of the loop that is drawn (``shapes/cylinder_helix.py``),
        measured along the wire's centre line: a straight lead-in and lead-out of one
        wire diameter each, and one turn of a helix whose centre track is two wire
        diameters across (the coil's inside diameter is one wire diameter, its
        outside diameter three) with a pitch of 1.15 wire diameters. Every figure
        scales with the wire's outside diameter.

        :returns: The length in millimeters.
        :rtype: float
        """

        diameter = float(self.part.od_mm)

        # the loop is modelled as a helix of radius _DIAMETER and pitch = height = _LOOP_PITCH (shapes/cylinder_helix.py), so the
        # helix's radius is one wire diameter: the centre line is a circle two wire diameters across
        radius = diameter
        pitch = height = diameter + diameter * 0.15
        num_turns = height / pitch

        total_circumference = 2 * math.pi * radius * num_turns

        length = math.sqrt(total_circumference ** 2 + height ** 2)

        # plus the two straight tails, a wire diameter each
        return length + diameter * 2.0

    @property
    @_check_types.do
    def length_m(self) -> float:
        """
        Length of wire in the loop, in meters.

        :returns: :attr:`length_mm` divided by 1000.
        :rtype: float
        """

        return self.length_mm / 1000.0

    @property
    @_check_types.do
    def length_ft(self) -> float:
        """
        Length of wire in the loop, in feet.

        :returns: :attr:`length_m` converted to feet.
        :rtype: float
        """

        return self.length_m * 3.28084

    @property
    @_check_types.do
    def weight_g(self) -> float:
        """
        Weight of the wire in the loop, in grams.

        :returns: The part's grams per meter times :attr:`length_m`.
        :rtype: float
        """

        return self.part.weight_g_m * self.length_m

    @property
    @_check_types.do
    def weight_lb(self) -> float:
        """
        Weight of the wire in the loop, in pounds.

        :returns: The part's pounds per foot times :attr:`length_ft`.
        :rtype: float
        """

        return self.part.weight_lb_ft * self.length_ft

    @property
    @_check_types.do
    def resistance(self) -> float:
        """
        Resistance of the wire in the loop, in ohms.

        :returns: The resistance in ohms.
        :rtype: float
        """

        return self._resistance_over(self.length_mm)

    @_check_types.do
    def _resistance_over(self, length_mm: float) -> float:
        """
        Resistance of a given length of this loop's wire, in ohms.

        This is :attr:`resistance` for a length the caller already has:
        ``part_data()`` works the length out once and hands the number to everything
        that needs it.

        :param length_mm: The length in millimeters.
        :type length_mm: float

        :returns: The resistance in ohms.
        :rtype: float
        """

        resistance = self.part.resistance_1km
        # resistance per millimeter
        resistance /= 1000000.0

        return resistance * length_mm

    @property
    @_check_types.do
    def load(self) -> float:
        """
        The current, in amps, that flows through this service loop.

        It is what every load terminal beyond the loop draws, at the voltage that
        actually reaches them (the voltage terminal's voltage less the drop up to
        here). Nothing between the voltage terminal and this loop is part of the
        number.

        :returns: The current in amps; ``0.0`` when the loop is in no circuit or its
                  circuit has no voltage terminal.
        :rtype: float
        """

        circuit_id = self.circuit_id
        if circuit_id is None:
            return 0.0

        return self._table.db.pjt_circuits_table[circuit_id].load_at(self)

    @property
    @_check_types.do
    def table(self) -> PJTWireServiceLoopsTable:
        """
        The table this loop row belongs to.

        :returns: The wire service loops table.
        :rtype: :class:`PJTWireServiceLoopsTable`
        """

        return self._table

    @property
    @dump_property(severity=2)
    @_check_types.do
    def circuit(self) -> _pjt_circuit.PJTCircuit:
        """
        The circuit this loop belongs to.

        :returns: The circuit row, or ``None`` when the loop is in no circuit.
        :rtype: :class:`~harness_designer.database.project_db.pjt_circuit.PJTCircuit` | None
        """

        circuit_id = self.circuit_id
        if circuit_id is not None:
            return self._table.db.pjt_circuits_table[circuit_id]

    @property
    @_check_types.do
    def circuit_id(self) -> bytes | None:
        """
        Row id of the circuit the loop belongs to.

        :returns: The circuit id, ``None`` when the loop is in no circuit.
        :rtype: bytes | None
        """

        return self._table.select('circuit_id', id=self._db_id)[0][0]

    @circuit_id.setter
    @_check_types.do
    def circuit_id(self, value: bytes | None) -> None:
        """
        Put the loop in a circuit, or take it out.

        The cached member lists of the old and the new circuit are dropped. A change
        to a circuit also spreads to every object connected to this loop.

        :param value: Circuit row id, or ``None`` for no circuit.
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
    @dump_property(severity=2)
    @_check_types.do
    def is_visible(self) -> bool:
        """
        Whether the loop is visible, the same as :attr:`is_visible3d`.

        :returns: The 3D visibility of the loop.
        :rtype: bool
        """

        return self.is_visible3d

    @is_visible.setter
    @_check_types.do
    def is_visible(self, value: bool) -> None:
        """
        Set whether the loop is visible.

        :param value: The new flag.
        :type value: bool
        """

        self.is_visible3d = value
        self._populate('is_visible')

    _stored_cable_conductor_id: bytes | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def cable_conductor_id(self) -> bytes | None:
        """
        The cable conductor whose lead (or a piece of it) this loop is in.

        The loop is then that conductor's wire, and its part is the conductor's, not
        the cable's. The value is cached after the first read.

        :returns: The ``pjt_cable_conductors`` row id, ``None`` for a loop in an
                  ordinary wire.
        :rtype: bytes | None
        """

        if self._stored_cable_conductor_id is DefaultStoredValue:
            self._stored_cable_conductor_id = self._table.select('cable_conductor_id', id=self._db_id)[0][0]

        return self._stored_cable_conductor_id

    @cable_conductor_id.setter
    @_check_types.do
    def cable_conductor_id(self, value: bytes | None) -> None:
        """
        Make this a loop of a conductor's wire, or of an ordinary wire again.

        The cached part is dropped, since the part follows the conductor.

        :param value: The conductor row's id, or ``None``.
        :type value: bytes | None
        """

        self._stored_cable_conductor_id = value
        self._stored_part = DefaultStoredValue

        self._table.update(self._db_id, cable_conductor_id=value)
        self._populate('cable_conductor_id')

    @property
    @_check_types.do
    def cable_conductor(self) -> "_pjt_cable_conductor.PJTCableConductor | None":
        """
        The conductor whose wire this loop is a part of.

        :returns: The conductor row, ``None`` for a loop in an ordinary wire.
        :rtype: :class:`~harness_designer.database.project_db.pjt_cable_conductor.PJTCableConductor` | None
        """

        conductor_id = self.cable_conductor_id

        if conductor_id is None:
            return None

        return self._table.db.pjt_cable_conductors_table[conductor_id]

    _stored_part: _wire.Wire | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def part(self) -> _wire.Wire | _wire_conductor.WireConductor | None:
        """
        The catalog part of the loop's wire.

        For a loop in the lead of a cable's conductor this is that conductor's part
        (a :class:`~harness_designer.database.global_db.wire_conductor.WireConductor`,
        which answers what a ``Wire`` does). The part is cached, and the loop's scene
        object, when there is one, is registered with it.

        :returns: The part, or ``None`` when the loop has no part id.
        :rtype: :class:`~harness_designer.database.global_db.wire.Wire` | :class:`~harness_designer.database.global_db.wire_conductor.WireConductor` | None
        """

        if self._stored_part is DefaultStoredValue:
            part_id = self.part_id

            if part_id is None:
                self._stored_part = None
            else:
                conductor = self.cable_conductor

                if conductor is None:
                    self._stored_part = self._table.db.global_db.wires_table[part_id]
                else:
                    self._stored_part = conductor.part

        if self._stored_part is not None:
            if self._obj is not None:
                self._stored_part.add_object(self._obj())

        return self._stored_part


class PJTWireServiceLoopControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor for one wire service loop.

    The tabs are General, Angle, Position, Visible, Circuit and Part, each filled
    only when first shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`).
    """

    @_check_types.do
    def set_obj(self, db_obj: PJTWireServiceLoop | None) -> None:
        """
        Show a different service loop in the control.

        :param db_obj: The loop to edit, or ``None`` to clear the control.
        :type db_obj: :class:`PJTWireServiceLoop` | None
        """

        self._lazy_set_obj(db_obj)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill one tab from the current service loop.

        :param index: Index of the tab to fill.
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
        elif page is self._circuit_page:
            self.circuit_ctrl.set_obj(self.db_obj)
        elif page is self._part_page:
            part = None
            if self.db_obj is not None:
                part = self.db_obj.part

            # the part of a loop in a cable's lead is one conductor of the cable: the Part
            # tab shows the cable's wire, as the wire editor does
            if isinstance(part, (_wire_conductor.WireConductor, _wire_conductor.ShieldConductor)):
                part = part.wire

            self.wire_ctrl.set_obj(part)
        self._tab_loaded[index] = True

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the tabs and their property widgets.

        :param parent: Widget that owns the control.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: PJTWireServiceLoop | None = None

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
        self.position3d_ctrl = StartStopPosition3DControl(position_page)
        self.position_pegboard_ctrl = StartStopPositionPegboardControl(position_page)

        position_page.addWidget(self.position3d_ctrl)

        position_page.addWidget(self.position_pegboard_ctrl)

        self._visible_page = visible_page = _prop_ctrls.Category(self, 'Visible')
        self.visible3d_ctrl = Visible3DControl(visible_page)

        visible_page.addWidget(self.visible3d_ctrl)

        self._circuit_page = circuit_page = _prop_ctrls.Category(self, 'Circuit')
        self.circuit_ctrl = _pjt_circuit.PJTCircuitControl(circuit_page)

        circuit_page.addWidget(self.circuit_ctrl)

        self._part_page = part_page = _prop_ctrls.Category(self, 'Part')
        self.wire_ctrl = _wire.WireControl(part_page)

        part_page.addWidget(self.wire_ctrl)

        for page in (
            general_page,
            angle_page,
            position_page,
            visible_page,
            circuit_page,
            part_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
