# © 2025-2026 Kevin G. Schlosser

"""
Placed terminals (``pjt_terminals``) and their property editor.

A terminal is seated in a housing cavity or stands free at a wire end. Its row
holds its positions in all three views, the points wires and seals attach to,
and its electrical settings.
"""

from typing import Any, TYPE_CHECKING, Iterable as _Iterable, Union as _Union

import weakref
from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .pjt_bases import (PJTEntryBase, PJTTableBase,
                        DefaultStoredValue, DefaultStoredValueType)
from . import pjt_point3d as _pjt_point3d
from . import housing_slots as _housing_slots
from . import housing_slots_pegboard as _housing_slots_pegboard
from . import housing_slots_schematic as _housing_slots_schematic
from . import pjt_point2d as _pjt_point2d
from . import pjt_point_pegboard as _pjt_point_pegboard
from . import pjt_seal as _pjt_seal
from ...geometry import point as _point
from . import pjt_circuit as _pjt_circuit
from . import circuit_solver as _circuit_solver
from ..global_db import terminal as _terminal
from ... import logger as _logger
from .mixins import (
    OperatingTempMixin,
    Angle3DMixin, Angle3DControl,
    Angle2DMixin, Angle2DControl,
    AnglePegboardMixin, AnglePegboardControl,
    Position3DMixin, Position3DControl,
    Position2DMixin, Position2DControl,
    PositionPegboardMixin, PositionPegboardControl,
    PartMixin,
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
    from ...ui.prop_ctrls import events as _prop_events
    from . import pjt_cavity as _pjt_cavity
    from ...objects import terminal as _terminal_obj
    from ... import ui as _ui


# What the Load Type field shows for each LoadType.
_LOAD_TYPE_LABELS = {
    _circuit_solver.LoadType.RESISTIVE: 'Resistive',
    _circuit_solver.LoadType.CONSTANT_POWER: 'Constant Power',
    _circuit_solver.LoadType.CONSTANT_CURRENT: 'Constant Current',
}


class PJTTerminalsTable(PJTTableBase):
    """
    Table of the project's placed terminals (``pjt_terminals``).

    It also holds the one property-editor control that all terminal rows share
    (see :meth:`start_control`), and keeps the pooled housing slots in step with
    the terminals' cavities and point columns.
    """

    __table_name__ = 'pjt_terminals'

    _control: "PJTTerminalControl" = None

    @property
    @_check_types.do
    def control(self) -> "PJTTerminalControl":
        """
        Return the shared terminal property-editor control.

        :returns: The control created by :meth:`start_control`.
        :rtype: :class:`PJTTerminalControl`

        :raises RuntimeError: :meth:`start_control` has not been called yet.
        """

        if self._control is None:
            raise RuntimeError('sanity check')

        return self._control

    @classmethod
    @_check_types.do
    def start_control(cls, mainframe: "_ui.MainFrame") -> None:
        """
        Create the shared terminal property-editor control, hidden.

        :param mainframe: Main application window, used as the control's parent.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        cls._control = PJTTerminalControl(mainframe)
        cls._control.hide()

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is out of step with its schema.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import terminals

        return terminals.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_terminals`` table in the database.
        """

        from ..create_database import terminals

        terminals.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the existing table's fields up to the current schema.
        """

        from ..create_database import terminals

        terminals.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTTerminal"]:
        """
        Iterate over the terminals of the open project.

        :returns: Yields one :class:`PJTTerminal` per row.
        :rtype: Iterable[PJTTerminal]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTTerminal(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTTerminal":
        """
        Return the terminal row with the given database id.

        :param item: Row id to look up. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`PJTTerminal`

        :raises KeyError: ``item`` is not an ``int`` or ``bytes``.

        :raises IndexError: No row has that id.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTTerminal or item in self:
                return PJTTerminal(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def update(self, db_id: int | bytes, **kwargs: dict[str, Any]) -> None:
        """
        Write columns of a terminal row and rebind its pooled slots if needed.

        A change of one of its point-id columns rebinds the matching slot of its
        housing's pooled storage (see the module docstring of ``pjt_housing.py``,
        section 6). A terminal that is seated in a cavity (or moves to another one,
        or is taken out) takes its points to the cavity's slots in every view
        (sections 6 and 15).

        :param db_id: The row id.
        :type db_id: int | bytes

        :param kwargs: Column names and their new values.
        :type kwargs: dict[str, Any]
        """

        # A terminal that is seated in a cavity (or moves to another one, or is taken out) takes its points
        # to the cavity's slots in every view (pjt_housing.py docstring, sections 6 and 15).
        old_cavity_id = None
        if 'cavity_id' in kwargs:
            old_cavity_id = self.select('cavity_id', id=db_id)[0][0]

        super().update(db_id, **kwargs)

        if 'cavity_id' in kwargs and old_cavity_id != kwargs['cavity_id']:
            self.db.slot_pools3d.terminal_moved(db_id, old_cavity_id, kwargs['cavity_id'])
            self.db.slot_pools_pegboard.terminal_moved(db_id, old_cavity_id, kwargs['cavity_id'])
            self.db.slot_pools_schematic.terminal_moved(db_id, old_cavity_id, kwargs['cavity_id'])

        columns = {name: value for name, value in kwargs.items()
                   if name in _housing_slots.TERMINAL_POINT_COLUMNS}

        if columns:
            self.db.slot_pools3d.column_changed('pjt_terminals', db_id, columns)

        columns = {name: value for name, value in kwargs.items()
                   if name in _housing_slots_pegboard.TERMINAL_POINT_COLUMNS}

        if columns:
            self.db.slot_pools_pegboard.column_changed('pjt_terminals', db_id, columns)

        columns = {name: value for name, value in kwargs.items()
                   if name in _housing_slots_schematic.TERMINAL_POINT_COLUMNS}

        if columns:
            self.db.slot_pools_schematic.column_changed('pjt_terminals', db_id, columns)

    @_check_types.do
    def insert(self, part_id: bytes, name: str, position2d_id: bytes | None,
               position3d_id: bytes | None, cavity_id: bytes | None) -> "PJTTerminal":
        """
        Add a placed terminal to the project.

        The terminal's point and its cavity's terminal point are ONE row (one slot in
        the housing's pool): the terminal's own row wins, and the cavity's earlier
        guess is deleted when nothing else uses it. With no 3D point given, the
        cavity's point is used. A new terminal has no circuit, is marked as a start
        terminal (``is_start``), has no volts, load or allowed drop, and is visible in
        every view. Its cavity is then told it gained a terminal.

        :param part_id: Catalog terminal id.
        :type part_id: bytes

        :param name: Name of the placed terminal.
        :type name: str

        :param position2d_id: Schematic point row id, or ``None``.
        :type position2d_id: bytes | None

        :param position3d_id: 3D point row id, or ``None``.
        :type position3d_id: bytes | None

        :param cavity_id: Cavity the terminal is seated in, or ``None``.
        :type cavity_id: bytes | None

        :returns: The new row.
        :rtype: :class:`PJTTerminal`
        """

        # The terminal's point and its cavity's terminal point are ONE row (one slot in the housing's pool): the
        # terminal's own row wins, and the cavity's earlier guess is dropped when nothing else uses it.
        if cavity_id is not None:
            cavities = self.db.pjt_cavities_table
            guess = cavities.select('terminal_point3d_id', id=cavity_id)[0][0]

            if position3d_id is None:
                position3d_id = guess

            elif guess != position3d_id:
                cavities.update(cavity_id, terminal_point3d_id=position3d_id)

                if guess is not None:
                    self.db.pjt_points3d_table[guess].delete()

        db_id = PJTTableBase.insert(
            self, part_id=part_id, name=name, cavity_id=cavity_id,
            point2d_id=position2d_id, point3d_id=position3d_id,
            circuit_id=None, wire_point3d_id=None, wire_point_pegboard_id=None,
            attach_point3d_id=None, attach_point_pegboard_id=None, wire_point2d_id=None,
            seal_point3d_id=None, seal_point_pegboard_id=None, point_pegboard_id=None,
            scale3d_id=None, scale_pegboard_id=None, notes='',
            quat3d='[1.0, 0.0, 0.0, 0.0]', angle3d='[0.0, 0.0, 0.0]',
            quat2d='[1.0, 0.0, 0.0, 0.0]', angle2d='[0.0, 0.0, 0.0]',
            quat_pegboard='[1.0, 0.0, 0.0, 0.0]', angle_pegboard='[0.0, 0.0, 0.0]',
            is_start=1, volts=0.0, load=0.0, voltage_drop=0.0,
            is_visible3d=1, is_visible2d=1, is_visible_pegboard=1, smooth=None,
            operating_temp=None, load_type=0)

        # A terminal in a cavity takes the cavity's slot for its point, so it follows the housing
        # (module docstring of pjt_housing.py, "POOLED 3D STORAGE", section 6).
        if cavity_id is not None and position3d_id is not None:
            self.db.slot_pools3d.column_changed('pjt_terminals', db_id, {'point3d_id': position3d_id})

        # and in the schematic (the peg board's columns are made later, through ``update``)
        if cavity_id is not None and position2d_id is not None:
            self.db.slot_pools_schematic.column_changed('pjt_terminals', db_id, {'point2d_id': position2d_id})

        terminal = PJTTerminal(self, db_id)

        # PJTCavity.terminal has no local cache to prime any more (it
        # always reads straight through) -- only the notification below
        # is still needed. See the cavity_id setter below for the
        # move/reassign case.
        if cavity_id is not None:
            cavity = self.db.pjt_cavities_table[cavity_id]
            # 'terminal_id' isn't a real column on pjt_cavities (the FK
            # lives on this row, cavity_id above) -- a synthetic tag so
            # listeners (objects2d.housing.Housing) can react to "this
            # cavity just gained a terminal" the same way they'd react to
            # a real column changing.
            cavity._populate('terminal_id')  # NOQA

        return terminal


@capturable()
class PJTTerminal(PJTEntryBase, Angle3DMixin, Angle2DMixin, AnglePegboardMixin,
                  Position3DMixin, NotesMixin,
                  Position2DMixin, PositionPegboardMixin, PartMixin, Visible3DMixin,
                  Visible2DMixin, VisiblePegboardMixin, NameMixin,
                  SmoothMixin, Scale3DMixin, ScalePegboardMixin, OperatingTempMixin):
    """
    One terminal placed in a project.

    A terminal has a load or a voltage, never both: the voltage terminal of a
    circuit (:attr:`is_start`) carries :attr:`volts`, every other terminal carries
    :attr:`load` and :attr:`voltage_drop`.
    """

    _table: PJTTerminalsTable = None

    @_check_types.do
    def delete(self) -> None:
        """
        Delete this terminal and its seal.

        Cascades first to its own seal (a seal cannot meaningfully exist without the
        terminal it is crimped onto), then deletes the row and tells its circuit and
        its cavity that they changed, so ``PJTCavity.terminal`` listeners do not keep
        showing a deleted terminal.

        The seal's own ``delete()`` (plain ``PJTEntryBase.delete()``) never touches
        the shared point it reuses from this terminal's own
        ``seal_point3d_id``/``seal_point_pegboard_id`` columns -- see
        ``PJTPoint3D.is_referenced()``/``PJTPointPegboard.is_referenced()``'s own
        Phase 3 entries. The seal is deleted before this row itself for the same
        FK-ordering reason ``PJTHousing.delete()`` documents.

        Phase 3 of the point-safety-check rollout (2026-09-02, see TODO.md). Does not
        yet cascade from/to the owning cavity -- later phase.
        """

        seal = self.seal
        if seal is not None:
            seal.delete()

        cavity_id = self.cavity_id
        circuit_id = self.circuit_id

        PJTEntryBase.delete(self)

        self._table.db.pjt_circuits_table.members_changed(circuit_id)

        if cavity_id is not None:
            cavity = self._table.db.pjt_cavities_table[cavity_id]
            cavity._populate('terminal_id')  # see PJTTerminalsTable.insert

    @_check_types.do
    def get_object(self) -> _Union["_terminal_obj.Terminal", None]:
        """
        Return the live scene object of this terminal.

        :returns: The scene object, or ``None`` when none is registered.
        :rtype: :class:`~harness_designer.objects.terminal.Terminal` | None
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
    def set_object(self, obj: "_terminal_obj.Terminal") -> None:
        """
        Register the live scene object of this terminal.

        Only a weak reference is kept, and the row's pending callbacks are bound to
        the object.

        :param obj: Scene object, or ``None`` to clear it.
        :type obj: :class:`~harness_designer.objects.terminal.Terminal`
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @property
    @dump_property(severity=2)
    @_check_types.do
    def is_start(self) -> bool:
        """
        Return whether this is the voltage terminal of its circuit.

        A row that is flagged as start but also has a load is invalid: a warning is
        logged, the flag is cleared and ``False`` is returned.

        :returns: ``True`` for the voltage terminal.
        :rtype: bool
        """

        value = bool(self._table.select('is_start', id=self._db_id)[0][0])
        if value:
            # Read the raw column instead of self.load — that property
            # itself checks is_start, which would recurse right back here.
            raw_load = self._table.select('load', id=self._db_id)[0][0]
            if raw_load:
                _logger.warning('You cannot have a load set for the start terminal of a circuit')

                value = False
                self.is_start = False

        return value

    @is_start.setter
    @_check_types.do
    def is_start(self, value: bool) -> None:
        """
        Make this terminal its circuit's voltage terminal, or stop it being one.

        Setting it clears the flag on any other start terminal of the same circuit.
        The circuit is told its members changed.

        :param value: ``True`` to make this the voltage terminal.
        :type value: bool

        :raises RuntimeError: ``value`` is true while the terminal has a load.
        """

        if value and self.load:
            raise RuntimeError('You cannot have a load for '
                               'the start terminal of a circuit')

        if value:
            self.__check_for_other_starts()

        self._table.update(self._db_id, is_start=int(value))
        self._populate('is_start')

        self._table.db.pjt_circuits_table.members_changed(self.circuit_id)

    @_check_types.do
    def __check_for_other_starts(self) -> None:
        """
        Clear the start flag of every other terminal in this terminal's circuit.

        A circuit cannot have more than one start point. A terminal with no circuit
        has no other starts to clear: a NULL ``circuit_id`` means "not in a circuit",
        not "in the same circuit".
        """

        circuit_id = self.circuit_id

        # A terminal with no circuit has no other starts to clear: NULL
        # circuit_id means "not in a circuit", not "in the same circuit".
        if circuit_id is None:
            return

        db_ids = self._table.select('id', circuit_id=circuit_id, is_start=1)
        for db_id in db_ids:
            if db_id[0] != self.db_id:
                _logger.warning('A circuit cannot have multiple start points. setting '
                                'other terminal so it is not a start point')

                self._table.update(db_id[0], is_start=0)

    @property
    @_check_types.do
    def voltage_drop(self) -> float:
        """
        Return the voltage drop this load terminal allows.

        This is a limit, not an actual drop.

        :returns: The allowed drop, or ``0.0`` on the voltage terminal.
        :rtype: float
        """

        if self.is_start:
            return 0.0

        return self._table.select('voltage_drop', id=self._db_id)[0][0]

    @voltage_drop.setter
    @_check_types.do
    def voltage_drop(self, value: float) -> None:
        """
        Store the voltage drop this load terminal allows.

        :param value: The allowed drop.
        :type value: float

        :raises RuntimeError: This is the voltage terminal.
        """

        if self.is_start:
            raise RuntimeError('voltage from can only be applied '
                               'to the end terminal of a circuit')

        self._table.update(self._db_id, voltage_drop=value)
        self._populate('voltage_drop')

    @property
    @dump_property(severity=1)
    @_check_types.do
    def resistance(self) -> float:
        """
        Return the terminal's resistance, taken from its catalog part.

        :returns: The resistance.
        :rtype: float
        """

        return self.part.resistance

    @_check_types.do
    def _rated_amps(self) -> float | None:
        """
        Return the terminal's rated current, in amps, from its catalog part.

        This is what a derating factor scales.

        :returns: The rated current, or ``None`` when the part gives none.
        :rtype: float | None
        """

        milliamps = self.part.max_current_ma

        return milliamps / 1000.0 if milliamps else None

    @property
    @dump_property(severity=1)
    @_check_types.do
    def volts(self) -> float:
        """
        Return the voltage supplied at this terminal.

        :returns: The voltage, or ``0.0`` on any terminal but the voltage terminal.
        :rtype: float
        """

        if not self.is_start:
            return 0.0

        return self._table.select('volts', id=self._db_id)[0][0]

    @volts.setter
    @_check_types.do
    def volts(self, value: float) -> None:
        """
        Store the voltage supplied at this (voltage) terminal.

        :param value: The voltage.
        :type value: float

        :raises RuntimeError: This is not the voltage terminal.
        """

        if not self.is_start:
            raise RuntimeError('volts can only be applied to the start terminal '
                               'not the end terminals of a circuit')

        self._table.update(self._db_id, volts=value)
        self._populate('volts')

    @property
    @_check_types.do
    def load_type(self) -> _circuit_solver.LoadType:
        """
        Return how the device on this terminal reacts to the voltage it receives.

        As a resistor, drawing constant power, or drawing constant current (see
        :class:`~harness_designer.database.project_db.circuit_solver.LoadType`). Only
        meaningful for a terminal that has a load.

        :returns: The load type.
        :rtype: :class:`~harness_designer.database.project_db.circuit_solver.LoadType`

        :raises ValueError: The stored integer is not a load type.
        """

        return _circuit_solver.LoadType(
            self._table.select('load_type', id=self._db_id)[0][0])

    @load_type.setter
    @_check_types.do
    def load_type(self, value: _circuit_solver.LoadType) -> None:
        """
        Set how the device on this terminal reacts to the voltage that reaches it.

        :param value: The load type.
        :type value: :class:`~harness_designer.database.project_db.circuit_solver.LoadType`
        """

        self._table.update(self._db_id, load_type=int(value))
        self._populate('load_type')

    @property
    @dump_property(severity=1)
    @_check_types.do
    def load(self) -> float:
        """
        Return the current, in amps, the device on this terminal is rated to draw.

        :returns: The load, or ``0.0`` on the voltage terminal.
        :rtype: float
        """

        if self.is_start:
            return 0.0

        return self._table.select('load', id=self._db_id)[0][0]

    @load.setter
    @_check_types.do
    def load(self, value: float) -> None:
        """
        Store the load of this (non-voltage) terminal.

        :param value: The current, in amps.
        :type value: float

        :raises RuntimeError: This is the voltage terminal.
        """

        if self.is_start:
            raise RuntimeError('loads can only be applied to the end terminals '
                               'not the start terminals of a circuit')

        self._table.update(self._db_id, load=value)
        self._populate('load')

    @property
    @_check_types.do
    def table(self) -> PJTTerminalsTable:
        """
        Return the table this row belongs to.

        :returns: The owning table.
        :rtype: :class:`PJTTerminalsTable`
        """

        return self._table

    _stored_cavity: "_pjt_cavity.PJTCavity" = None

    @property
    @dump_property(severity=2)
    @_check_types.do
    def cavity(self) -> "_pjt_cavity.PJTCavity":
        """
        Return the cavity this terminal is seated in.

        The row is cached, until :attr:`cavity_id` is set, once a scene object is
        registered for this terminal and can be registered on it.

        :returns: The cavity row, or ``None`` for a free terminal.
        :rtype: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity` | None
        """

        if self._stored_cavity is None:
            cavity_id = self.cavity_id

            if cavity_id is None:
                return None

            cavity = self._table.db.pjt_cavities_table[cavity_id]

            if self._obj is None:
                return cavity

            self._stored_cavity = cavity
            cavity.add_object(self._obj())

        return self._stored_cavity

    @property
    @_check_types.do
    def cavity_id(self) -> bytes:
        """
        Return the id of the cavity this terminal is seated in.

        :returns: The cavity row id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('cavity_id', id=self._db_id)[0][0]

    @cavity_id.setter
    @_check_types.do
    def cavity_id(self, value: bytes) -> None:
        """
        Seat the terminal in another cavity, or take it out.

        Both the old and the new cavity are told their terminal changed.
        ``PJTCavity.terminal`` keeps no local cache (it always reads straight
        through), so only that notification is needed.

        :param value: The cavity row id, or ``None``.
        :type value: bytes
        """

        old_cavity_id = self.cavity_id

        self._stored_cavity = None

        self._table.update(self._db_id, cavity_id=value)
        self._populate('cavity_id')

        # PJTCavity.terminal has no local cache to keep in sync any more
        # (it always reads straight through) -- only the notification
        # below is still needed, for both the old and new cavity.
        if old_cavity_id is not None and old_cavity_id != value:
            old_cavity = self._table.db.pjt_cavities_table[old_cavity_id]
            old_cavity._populate('terminal_id')  # see PJTTerminalsTable.insert

        if value is not None:
            new_cavity = self._table.db.pjt_cavities_table[value]
            new_cavity._populate('terminal_id')

    _stored_circuit: _pjt_circuit.PJTCircuit = None

    @property
    @dump_property(severity=2)
    @_check_types.do
    def circuit(self) -> _pjt_circuit.PJTCircuit | None:
        """
        Return the circuit this terminal belongs to.

        The row is cached, until :attr:`circuit_id` is set, once a scene object is
        registered for this terminal and can be registered on it.

        :returns: The circuit row, or ``None`` when there is no circuit.
        :rtype: :class:`~harness_designer.database.project_db.pjt_circuit.PJTCircuit` | None
        """

        if self._stored_circuit is None:
            circuit_id = self.circuit_id

            if circuit_id is None:
                return None

            circuit = self._table.db.pjt_circuits_table[circuit_id]

            if self._obj is None:
                return circuit

            self._stored_circuit = circuit
            circuit.add_object(self._obj())

        return self._stored_circuit

    @property
    @_check_types.do
    def circuit_id(self) -> bytes | None:
        """
        Return the id of the circuit this terminal belongs to.

        :returns: The circuit row id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('circuit_id', id=self._db_id)[0][0]

    @circuit_id.setter
    @_check_types.do
    def circuit_id(self, value: bytes | None) -> None:
        """
        Put the terminal in a circuit, or take it out.

        The old and new circuits are told their members changed. A circuit that is
        added or changes reaches every connected object (see
        ``PJTCircuitsTable.propagate``).

        :param value: The circuit row id, or ``None``.
        :type value: bytes | None
        """

        old_circuit_id = self.circuit_id

        self._stored_circuit = None

        self._table.update(self._db_id, circuit_id=value)
        self._populate('circuit_id')

        circuits_table = self._table.db.pjt_circuits_table
        circuits_table.members_changed(old_circuit_id, value)

        # a circuit that is added or changes reaches every connected object
        if value != old_circuit_id:
            circuits_table.propagate(self, value)

    @property
    @dump_property(severity=2)
    @_check_types.do
    def seal(self) -> _pjt_seal.PJTSeal | None:
        """
        Return the seal on this terminal.

        Seal rows that can no longer be loaded are skipped.

        :returns: The first seal naming this terminal, or ``None``.
        :rtype: :class:`~harness_designer.database.project_db.pjt_seal.PJTSeal` | None
        """

        db_ids = self._table.db.pjt_seals_table.select('id', terminal_id=self.db_id)

        for db_id in db_ids:
            try:
                seal = self._table.db.pjt_seals_table[db_id[0]]
            except IndexError:
                continue

            return seal

    @property
    @_check_types.do
    def position2d(self) -> _point.Point | None:
        """
        Return this terminal's own 2D name-anchor point.

        Overrides ``Position2DMixin.position2d``. That mixin's own ``position2d_id``
        getter lazily creates a point at the origin the first time it is read. For
        every OTHER ``Position2DMixin`` user (a cavity/housing, always given a real
        point up front -- see ``PJTHousingsTable.insert``/``PJTCavity``) that
        lazy-create never actually fires in practice. A terminal is different:
        nothing computes its own ``position2d`` until it is actually seated in a
        cavity (see ``objects_schematic/terminal.py``'s
        ``Terminal._rebuild_geometry``), so that same lazy-create-at-origin behavior
        would silently mask "never computed yet" behind a real (wrong) point instead
        of exposing it -- this override returns ``None`` honestly in that case, so a
        caller (:attr:`position2d_id`, or ``Terminal`` itself) knows to compute this
        terminal's real position from scratch rather than trusting a stale origin
        point. Once a real point IS set (via :attr:`position2d_id`'s setter), it is
        left alone -- this override only changes the "nothing set yet" case.

        :returns: The point, or ``None`` if it has never been computed
                  (``point2d_id`` still NULL).
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        if self._stored_position2d is DefaultStoredValue:
            point_id = self.position2d_id

            if point_id is None:
                self._stored_position2d = None
            else:
                self._stored_position2d = self._table.db.pjt_points2d_table[point_id]

        if self._stored_position2d is None:
            return None

        if self._obj is not None:
            self._stored_position2d.add_object(self._obj())

        return self._stored_position2d.point

    @property
    @_check_types.do
    def position2d_id(self) -> bytes | None:
        """
        Return the raw ``point2d_id`` column value.

        Overrides ``Position2DMixin.position2d_id`` -- see :attr:`position2d` for why.
        Never lazily creates a point the way the base mixin's version does; the setter
        is still how a real point gets attached the first time.

        :returns: The point row id, or ``None`` if this terminal's own name-anchor
                  point has never been computed.
        :rtype: bytes | None
        """

        return self._table.select('point2d_id', id=self._db_id)[0][0]

    @position2d_id.setter
    @_check_types.do
    def position2d_id(self, value: bytes) -> None:
        """
        Store the schematic name-anchor point id and drop the cached point.

        The same as ``Position2DMixin``'s own setter, redefined here only because
        overriding the getter also requires redefining the setter (a property
        completely shadows its parent's, setter included).

        :param value: The ``pjt_points2d`` row id.
        :type value: bytes
        """

        self._stored_position2d = DefaultStoredValue

        self._table.update(self._db_id, point2d_id=value)
        self._populate('position2d_id')

    @property
    @_check_types.do
    def wire_position3d_id(self) -> bytes | None:
        """
        Return the ``pjt_points3d`` row id of the wire layout point.

        See :attr:`wire_position3d`. The point is lazily computed and persisted on
        first access when the ``wire_point3d_id`` column is NULL.

        :returns: The row id, or ``None`` only when the terminal has no geometry
                  available.
        :rtype: bytes | None
        """

        if self._stored_wire_position3d is not None:
            return self._stored_wire_position3d.db_id

        wire_point3d_id = self._table.select('wire_point3d_id', id=self._db_id)[0][0]

        if wire_point3d_id is None:
            wire_point3d_id = self._compute_wire_position3d()

        return wire_point3d_id

    _stored_wire_position3d: _pjt_point3d.PJTPoint3D = None

    @property
    @_check_types.do
    def wire_position3d(self) -> _point.Point:
        """
        Return the wire layout point (center of the terminal's back face).

        This is where the terminal's WireLayout point sits, not the crimp point --
        see :attr:`attach_position3d` for the 1/3-up attachment point where the wire
        actually connects.

        Lazily creates and persists the point on first access when the
        ``wire_point3d_id`` column is NULL.

        :returns: The point, or ``None`` only when the terminal has no geometry
                  available.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        if self._stored_wire_position3d is None:
            wire_point3d_id = self.wire_position3d_id
            if wire_point3d_id is None:
                return None

            self._stored_wire_position3d = self._table.db.pjt_points3d_table[wire_point3d_id]

        return self._stored_wire_position3d.point

    @property
    @_check_types.do
    def wire_position3d_id_raw(self) -> bytes | None:
        """
        Return the ``wire_point3d_id`` column value without creating a point.

        Unlike :attr:`wire_position3d_id`, this never lazily creates and persists a
        point -- use it for "has a wire ever attached here" checks that must not force
        a point into existence for every terminal in the project just by asking.

        :returns: The row id, or ``None`` if the layout point has never been
                  computed.
        :rtype: bytes | None
        """

        if self._stored_wire_position3d is not None:
            return self._stored_wire_position3d.db_id

        return self._table.select('wire_point3d_id', id=self._db_id)[0][0]

    _stored_wire_position_pegboard: _pjt_point_pegboard.PJTPointPegboard = None

    @property
    @_check_types.do
    def wire_position_pegboard_id(self) -> bytes:
        """
        Return the ``pjt_points_pegboard`` row id of the peg-board wire point.

        The peg-board mirror of :attr:`wire_position3d_id`. When the
        ``wire_point_pegboard_id`` column is NULL a point is lazily created and
        persisted: the back-face center rotated by this terminal's peg-board angle and
        offset by its peg-board position (Y comes through that rotation and is not
        flattened to 0.0, since a wire routed from here needs to leave at this
        terminal's real height before dropping to the board), or the origin when the
        terminal has no geometry.

        :returns: The row id.
        :rtype: bytes
        """

        if self._stored_wire_position_pegboard is not None:
            return self._stored_wire_position_pegboard.db_id

        point_id = self._table.select('wire_point_pegboard_id', id=self._db_id)[0][0]

        if point_id is None:
            # Mirrors _compute_wire_position3d's own formula exactly (this
            # terminal's own back-face-center local point, rotated by this
            # terminal's own angle and offset by its own position) but in
            # the peg-board frame -- angle_pegboard/position_pegboard in
            # place of angle3d/position3d. Honors Y naturally through that
            # same rotation, not flattened to 0.0, since a wire routed
            # from here needs to leave at this terminal's real height
            # before dropping to the board (see handlers.wire_slack's
            # module docstring / Terminal.add_wire's own peg-board
            # waypoint cascade).
            extent = self._wire_side_extent()
            if extent is None:
                point_id = self._table.db.pjt_points_pegboard_table.insert(x=0.0, y=0.0, z=0.0).db_id
            else:
                _, back_z = extent
                back_pt = _point.Point(0.0, 0.0, back_z)
                back_pt @= self.angle_pegboard
                back_pt += self.position_pegboard
                x, y, z = back_pt.as_float
                point_id = self._table.db.pjt_points_pegboard_table.insert(x=x, y=y, z=z).db_id

            self._table.update(self._db_id, wire_point_pegboard_id=point_id)

        return point_id

    @property
    @_check_types.do
    def wire_position_pegboard(self) -> _point.Point:
        """
        Return the peg-board mirror of :attr:`wire_position3d`.

        The point is lazily created and persisted on first access (see
        :attr:`wire_position_pegboard_id`).

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_wire_position_pegboard is None:
            point_id = self.wire_position_pegboard_id
            self._stored_wire_position_pegboard = self._table.db.pjt_points_pegboard_table[point_id]

        return self._stored_wire_position_pegboard.point

    @property
    @_check_types.do
    def wire_position_pegboard_id_raw(self) -> bytes | None:
        """
        Return ``wire_point_pegboard_id`` without creating a point.

        Mirrors :attr:`wire_position3d_id_raw`.

        :returns: The row id, or ``None`` if the peg-board layout point has never been
                  computed.
        :rtype: bytes | None
        """

        if self._stored_wire_position_pegboard is not None:
            return self._stored_wire_position_pegboard.db_id

        return self._table.select('wire_point_pegboard_id', id=self._db_id)[0][0]

    @property
    @_check_types.do
    def wire_position2d_id(self) -> bytes:
        """
        Return the ``pjt_points2d`` row id of the 2D wire attachment point.

        See :attr:`wire_position2d`. When the ``wire_point2d_id`` column is NULL a
        point is lazily created at the origin and persisted (the caller repositions it
        immediately).

        Unlike :attr:`position2d_id` (this terminal's own name anchor, inside the
        housing body), this is the far end of the wire-stub cylinder drawn past every
        cavity name in the housing -- see ``objects_schematic/terminal.py``'s
        ``Terminal._rebuild_geometry`` (which computes and persists this point, using
        ``objects_schematic/housing.py``'s ``Housing.get_max_cavity_name_width``) and
        ``Terminal.render`` (which draws the cylinder up to it). It is where a wire
        actually connects in the 2D schematic, not :attr:`position2d`.

        :returns: The row id.
        :rtype: bytes
        """

        if self._stored_wire_position2d is not None:
            return self._stored_wire_position2d.db_id

        wire_point2d_id = self._table.select('wire_point2d_id', id=self._db_id)[0][0]

        if wire_point2d_id is None:
            wire_point2d_id = self._table.db.pjt_points2d_table.insert(0.0, 0.0, 0.0).db_id
            self._table.update(self._db_id, wire_point2d_id=wire_point2d_id)

        return wire_point2d_id

    @wire_position2d_id.setter
    @_check_types.do
    def wire_position2d_id(self, value: bytes) -> None:
        """
        Store the ``wire_point2d_id`` column and drop the cached point.

        :param value: The ``pjt_points2d`` row id.
        :type value: bytes
        """

        self._stored_wire_position2d = None

        self._table.update(self._db_id, wire_point2d_id=value)
        self._populate('wire_position2d_id')

    _stored_wire_position2d: _pjt_point2d.PJTPoint2D = None

    @property
    @_check_types.do
    def wire_position2d(self) -> _point.Point:
        """
        Return this terminal's 2D wire attachment point.

        See :attr:`wire_position2d_id`, which creates it when needed.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_wire_position2d is None:
            wire_point2d_id = self.wire_position2d_id
            self._stored_wire_position2d = self._table.db.pjt_points2d_table[wire_point2d_id]

        return self._stored_wire_position2d.point

    @property
    @_check_types.do
    def wire_position2d_id_raw(self) -> bytes | None:
        """
        Return the ``wire_point2d_id`` column value without creating a point.

        Unlike :attr:`wire_position2d_id`, this never lazily creates and persists a
        point -- use it for "has a wire stub point ever been placed here" checks that
        must not force a point into existence for every terminal in the project just
        by asking.

        :returns: The row id, or ``None`` if the wire-stub attachment point has never
                  been placed.
        :rtype: bytes | None
        """

        if self._stored_wire_position2d is not None:
            return self._stored_wire_position2d.db_id

        return self._table.select('wire_point2d_id', id=self._db_id)[0][0]

    @property
    @_check_types.do
    def trace_position2d_id_raw(self) -> bytes | None:
        """
        The ``trace_point2d_id`` column: the point a schematic trace connects to.

        :returns: The ``pjt_points2d`` row id, or ``None`` until the schematic view places it.
        :rtype: bytes | None
        """

        return self._table.select('trace_point2d_id', id=self._db_id)[0][0]

    @_check_types.do
    def place_trace_point2d(self, x: float, z: float) -> None:
        """
        Put the point a schematic trace connects to, making it the first time.

        It is the end of the drawn wire stub at the bracket, away from the end the wire
        attaches to.

        :param x: X coordinate.
        :type x: float

        :param z: Z coordinate.
        :type z: float
        """

        points = self._table.db.pjt_points2d_table
        point_id = self.trace_position2d_id_raw

        if point_id is None:
            self._table.update(self._db_id, trace_point2d_id=points.insert(x, 0.0, z).db_id)
            return

        # the row is held while the point moves: it is what writes the move
        row = points[point_id]
        point = row.point

        if abs(float(point.x) - x) > 1e-6 or abs(float(point.z) - z) > 1e-6:
            point += _point.Point(x - float(point.x), 0.0, z - float(point.z))

    @property
    @_check_types.do
    def attach_position3d_id(self) -> bytes | None:
        """
        Return the ``pjt_points3d`` row id of the wire attachment (crimp) point.

        See :attr:`attach_position3d`. The point is lazily computed and persisted on
        first access when the ``attach_point3d_id`` column is NULL.

        :returns: The row id, or ``None`` only when the terminal has no geometry
                  available.
        :rtype: bytes | None
        """

        if self._stored_attach_position3d is not None:
            return self._stored_attach_position3d.db_id

        attach_point3d_id = self._table.select('attach_point3d_id', id=self._db_id)[0][0]

        if attach_point3d_id is None:
            attach_point3d_id = self._compute_attach_position3d()

        return attach_point3d_id

    @property
    @_check_types.do
    def attach_position3d_id_raw(self) -> bytes | None:
        """
        Return the ``attach_point3d_id`` column value without creating a point.

        Unlike :attr:`attach_position3d_id`, this never lazily creates and persists a
        point -- see :attr:`wire_position3d_id_raw`.

        :returns: The row id, or ``None`` if the crimp point has never been computed.
        :rtype: bytes | None
        """

        if self._stored_attach_position3d is not None:
            return self._stored_attach_position3d.db_id

        return self._table.select('attach_point3d_id', id=self._db_id)[0][0]

    _stored_attach_position3d: _pjt_point3d.PJTPoint3D = None

    @property
    @_check_types.do
    def attach_position3d(self) -> _point.Point:
        """
        Return the wire attachment (crimp) point.

        It lies 1/3 of the terminal's length up from the back toward the front. The
        point is lazily created and persisted on first access when the
        ``attach_point3d_id`` column is NULL.

        :returns: The point, or ``None`` only when the terminal has no geometry
                  available.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        if self._stored_attach_position3d is None:
            attach_point3d_id = self.attach_position3d_id
            if attach_point3d_id is None:
                return None

            self._stored_attach_position3d = self._table.db.pjt_points3d_table[attach_point3d_id]

        return self._stored_attach_position3d.point

    _stored_attach_position_pegboard: _pjt_point_pegboard.PJTPointPegboard = None

    @property
    @_check_types.do
    def attach_position_pegboard_id(self) -> bytes:
        """
        Return the ``pjt_points_pegboard`` row id of the peg-board crimp point.

        The peg-board mirror of :attr:`attach_position3d_id`. When the
        ``attach_point_pegboard_id`` column is NULL a point is lazily created and
        persisted: 1/3 up from the back face, rotated by this terminal's peg-board
        angle and offset by its peg-board position, or the origin when the terminal
        has no geometry. This is the wire's own true outer endpoint
        (``Terminal.add_wire`` uses it directly as start/stop position, never as a
        layout waypoint), so it must land at the terminal's real crimp height, not
        the board surface.

        :returns: The row id.
        :rtype: bytes
        """

        if self._stored_attach_position_pegboard is not None:
            return self._stored_attach_position_pegboard.db_id

        point_id = self._table.select('attach_point_pegboard_id', id=self._db_id)[0][0]

        if point_id is None:
            # Mirrors _compute_attach_position3d's own formula exactly
            # (1/3 up from the back face, rotated by this terminal's own
            # angle and offset by its own position) but in the peg-board
            # frame. This is the wire's own true outer endpoint
            # (Terminal.add_wire uses it directly as start/stop_position,
            # never as a layout waypoint), so it must land at the
            # terminal's real crimp height, not the board surface --
            # honors Y naturally through that same rotation.
            extent = self._wire_side_extent()
            if extent is None:
                point_id = self._table.db.pjt_points_pegboard_table.insert(x=0.0, y=0.0, z=0.0).db_id
            else:
                front_z, back_z = extent
                length = front_z - back_z
                attach_pt = _point.Point(0.0, 0.0, back_z + length / 3.0)
                attach_pt @= self.angle_pegboard
                attach_pt += self.position_pegboard
                x, y, z = attach_pt.as_float
                point_id = self._table.db.pjt_points_pegboard_table.insert(x=x, y=y, z=z).db_id

            self._table.update(self._db_id, attach_point_pegboard_id=point_id)

        return point_id

    @property
    @_check_types.do
    def attach_position_pegboard(self) -> _point.Point:
        """
        Return the peg-board mirror of :attr:`attach_position3d`.

        The point is lazily created and persisted on first access (see
        :attr:`attach_position_pegboard_id`).

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_attach_position_pegboard is None:
            attach_point_pegboard_id = self.attach_position_pegboard_id
            self._stored_attach_position_pegboard = self._table.db.pjt_points_pegboard_table[attach_point_pegboard_id]

        return self._stored_attach_position_pegboard.point

    @property
    @_check_types.do
    def attach_position_pegboard_id_raw(self) -> bytes | None:
        """
        Return ``attach_point_pegboard_id`` without creating a point.

        Mirrors :attr:`attach_position3d_id_raw`.

        :returns: The row id, or ``None`` if the peg-board crimp point has never been
                  computed.
        :rtype: bytes | None
        """

        if self._stored_attach_position_pegboard is not None:
            return self._stored_attach_position_pegboard.db_id

        return self._table.select('attach_point_pegboard_id', id=self._db_id)[0][0]

    @_check_types.do
    def _wire_side_extent(self) -> tuple[float, float] | None:
        """
        Return how far the front and back faces are from the terminal's origin.

        Both are local Z values measured from ``position3d``: the front is the
        mating side (+Z), the back is the wire side (-Z).

        Mirrors ``handlers.terminal_handler._terminal_extent`` (kept as a separate
        implementation there since it is needed before a ``PJTTerminal`` row exists at
        all, during initial placement -- this version runs afterward, for the wire
        attachment point).

        Prefers the converted 3D model's own measured extents. ``model3d.obb`` is the
        model's raw, un-rotated, un-translated OBB; ``Base3D._set_model()`` bakes
        ``model3d.angle3d``/``position3d`` into obb/aabb (and the packed vertex data)
        before ever using them for anything, so this mirrors that exact step. Once
        baked, canonical +Z is always forward by definition (what the one-time
        ``PartOrientationDialog`` rotation exists to guarantee), so no per-part axis
        lookup (``forward_up``) is needed here at all.

        When no model is available yet (still downloading/unassigned) it falls back
        to a symmetric split of the terminal part's own recorded length
        (``Terminal.effective_size``, half the cavity's length when the terminal
        itself is missing any of its own three measurements) -- the best guess
        available without real geometry.

        :returns: ``(front_z, back_z)``, or ``None`` when this terminal has no part.
        :rtype: tuple[float, float] | None
        """

        import numpy as np

        part = self.part
        if part is None:
            return None

        model3d = part.model3d
        if model3d is not None and model3d.obb is not None:
            obb = model3d.obb.astype(np.float64)
            obb @= model3d.angle3d
            obb += model3d.position3d

            z = obb[:, 2]
            return float(z.max()), float(z.min())

        cavity = self.cavity
        if cavity is not None:
            _, _, length = part.effective_size(cavity.part)
        else:
            length = float(part.length)

        return length / 2.0, -length / 2.0

    @_check_types.do
    def _compute_wire_position3d(self) -> bytes | None:
        """
        Compute and persist the wire layout point.

        The position is this terminal's own back face center (see
        :meth:`_wire_side_extent`) rotated into world space by the terminal's current
        angle and offset by its current position.

        :returns: The new ``pjt_points3d`` row id, or ``None`` when the terminal has
                  no part assigned.
        :rtype: bytes | None
        """

        extent = self._wire_side_extent()
        if extent is None:
            return None

        _, back_z = extent

        back_pt = _point.Point(0.0, 0.0, back_z)
        back_pt @= self.angle3d
        back_pt += self.position3d

        x, y, z = back_pt.as_float

        wire_point3d_id = self._table.db.pjt_points3d_table.insert(x=x, y=y, z=z).db_id
        self._table.update(self._db_id, wire_point3d_id=wire_point3d_id)

        return wire_point3d_id

    @_check_types.do
    def _compute_attach_position3d(self) -> bytes | None:
        """
        Compute and persist the wire attachment (crimp) point.

        The position is 1/3 of the terminal's length up from its back face (see
        :meth:`_wire_side_extent`), rotated into world space by the terminal's current
        angle and offset by its current position.

        :returns: The new ``pjt_points3d`` row id, or ``None`` when the terminal has
                  no part assigned.
        :rtype: bytes | None
        """

        extent = self._wire_side_extent()
        if extent is None:
            return None

        front_z, back_z = extent
        length = front_z - back_z

        attach_pt = _point.Point(0.0, 0.0, back_z + length / 3.0)
        attach_pt @= self.angle3d
        attach_pt += self.position3d

        x, y, z = attach_pt.as_float

        attach_point3d_id = self._table.db.pjt_points3d_table.insert(x=x, y=y, z=z).db_id
        self._table.update(self._db_id, attach_point3d_id=attach_point3d_id)

        return attach_point3d_id

    @_check_types.do
    def sync_free_wire_points(self, view: str) -> None:
        """
        Re-place the wire points of a free-standing terminal.

        Moves the crimp point (``attach_position*``) and the back-face point
        (``wire_position*``), plus every per-wire ``parent_point_id`` child of either,
        from the terminal's current position and angle in *view*, so wires attached to
        a free-standing terminal ride along when it is moved or rotated.

        Only for a terminal that is not in a cavity: a seated terminal's points are
        carried by its housing (see
        ``PJTHousing._update_position3d``/``_update_angle3d``). Both points are a
        fixed local offset along the terminal's own Z (see
        :meth:`_compute_attach_position3d`/:meth:`_compute_wire_position3d`), so this
        recomputes them from the current position/angle instead of tracking deltas.
        Never creates a point that does not exist yet.

        :param view: ``'3d'`` for the 3D points; any other value (``'pegboard'``) for
                     the peg-board points.
        :type view: str
        """

        # self.cavity is cached once a terminal is seated, so this guard costs
        # nothing on the (hot) seated path.
        if self.cavity is not None:
            return

        self.sync_wire_points(view)

    @_check_types.do
    def sync_wire_points(self, view: str) -> None:
        """
        Put the terminal's wire and seal points back on its body.

        Moves the crimp point (``attach_position*``), the back-face point
        (``wire_position*``) and the seal point, plus every ``parent_point_id``
        child of the first two, from the terminal's current position, angle and
        size in *view*. A wire end, a layout and a seal that use one of these
        rows move with it. Used by :meth:`sync_free_wire_points`, and once for
        any terminal when its model arrives: the points were worked out from the
        placeholder's size. Never creates a point that does not exist yet.

        :param view: ``'3d'`` for the 3D points, anything else (``'pegboard'``) for
                     the peg-board points.
        :type view: str
        """

        extent = self._wire_side_extent()
        if extent is None:
            return

        front_z, back_z = extent
        length = front_z - back_z

        if view == '3d':
            points_table = self._table.db.pjt_points3d_table
            position = self.position3d
            angle = self.angle3d
            attach_id = self.attach_position3d_id_raw
            wire_id = self.wire_position3d_id_raw
        else:
            points_table = self._table.db.pjt_points_pegboard_table
            position = self.position_pegboard
            angle = self.angle_pegboard
            attach_id = self.attach_position_pegboard_id_raw
            wire_id = self.wire_position_pegboard_id_raw

        for local_z, point_id in ((back_z + length / 3.0, attach_id), (back_z, wire_id)):
            if point_id is None:
                continue

            target = _point.Point(0.0, 0.0, local_z)
            target @= angle
            target += position

            ids = [point_id]
            ids.extend(row[0] for row in points_table.select('id', parent_point_id=point_id))

            for db_id in ids:
                point = points_table[db_id].point
                point += target - point

        column = 'seal_point3d_id' if view == '3d' else 'seal_point_pegboard_id'
        seal_id = self._table.select(column, id=self._db_id)[0][0]
        seal = self.seal

        if seal_id is None and seal is None:
            return

        target = _point.Point(0.0, 0.0, back_z + self._seal_offset())
        target @= angle
        target += position

        if seal_id is not None:
            point = points_table[seal_id].point
            point += target - point

        # on the peg board the seal has a row of its own, on the back face: where adding a seal to a terminal puts it
        if seal is not None and view != '3d':
            target = _point.Point(0.0, 0.0, back_z)
            target @= angle
            target += position

            point = seal.position_pegboard
            point += target - point

    @_check_types.do
    def _seal_offset(self) -> float:
        """
        How far forward of the terminal's back face its seal sits.

        :returns: A tenth of the catalog length, or 3 mm when the catalog has none.
        :rtype: float
        """

        length = self.part.length
        return 3.0 if length <= 0.0 else float(length) * 0.10

    @_check_types.do
    def _compute_seal_position3d(self) -> bytes | None:
        """
        Compute and persist the point the terminal's seal sits on.

        The position is on this terminal's own Z axis, forward of the back face (see
        :meth:`_wire_side_extent`) by 10% of the part's length, or by 3 when the part
        gives no length, rotated into world space by the terminal's current angle and
        offset by its current position.

        :returns: The new ``pjt_points3d`` row id, or ``None`` when the terminal has
                  no part assigned.
        :rtype: bytes | None
        """

        extent = self._wire_side_extent()
        if extent is None:
            return None

        _, back_z = extent

        back_pt = _point.Point(0.0, 0.0, back_z + self._seal_offset())
        back_pt @= self.angle3d
        back_pt += self.position3d

        x, y, z = back_pt.as_float

        seal_point3d_id = self._table.db.pjt_points3d_table.insert(x=x, y=y, z=z).db_id
        self._table.update(self._db_id, seal_point3d_id=seal_point3d_id)

        return seal_point3d_id

    _stored_seal_position3d: _pjt_point3d.PJTPoint3D = None

    @property
    @_check_types.do
    def seal_position3d(self) -> _point.Point:
        """
        Return the point this terminal's seal sits on.

        Computed and persisted on first access when the ``seal_point3d_id`` column is
        NULL (see :attr:`seal_position3d_id`).

        :returns: The point, or ``None`` when it cannot be computed.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        if self._stored_seal_position3d is None:
            seal_position3d_id = self.seal_position3d_id
            if seal_position3d_id is None:
                return None

            self._stored_seal_position3d = self._table.db.pjt_points3d_table[seal_position3d_id]

        return self._stored_seal_position3d.point

    @property
    @_check_types.do
    def seal_position3d_id(self) -> bytes | None:
        """
        Return the ``pjt_points3d`` row id of the seal point.

        When the ``seal_point3d_id`` column is NULL the point is computed and
        persisted first.

        :returns: The row id, or ``None`` when the terminal has no part assigned.
        :rtype: bytes | None
        """

        if self._stored_seal_position3d is not None:
            return self._stored_seal_position3d.db_id

        seal_position3d_id = self._table.select('seal_point3d_id', id=self._db_id)[0][0]

        if seal_position3d_id is None:
            seal_position3d_id = self._compute_seal_position3d()

        return seal_position3d_id

    @seal_position3d_id.setter
    @_check_types.do
    def seal_position3d_id(self, value: bytes) -> None:
        """
        Persist the seal point id and drop the cached point.

        :param value: The ``pjt_points3d`` row id.
        :type value: bytes
        """

        self._stored_seal_position3d = None
        self._table.update(self._db_id, seal_point3d_id=value)

    _stored_seal_position_pegboard: _pjt_point_pegboard.PJTPointPegboard = None

    @property
    @_check_types.do
    def seal_position_pegboard(self) -> _point.Point:
        """
        Return the peg-board mirror of :attr:`seal_position3d`.

        Unlike the 3D point it is never created here.

        :returns: The point, or ``None`` until ``seal_point_pegboard_id`` is set
                  through :attr:`seal_position_pegboard_id`.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        if self._stored_seal_position_pegboard is None:
            seal_position_pegboard_id = self.seal_position_pegboard_id
            if seal_position_pegboard_id is None:
                return None

            self._stored_seal_position_pegboard = self._table.db.pjt_points_pegboard_table[seal_position_pegboard_id]

        return self._stored_seal_position_pegboard.point

    @property
    @_check_types.do
    def seal_position_pegboard_id(self) -> bytes | None:
        """
        Return the ``pjt_points_pegboard`` row id of the seal point.

        :returns: The row id, or ``None`` when none is set.
        :rtype: bytes | None
        """

        if self._stored_seal_position_pegboard is not None:
            return self._stored_seal_position_pegboard.db_id

        return self._table.select('seal_point_pegboard_id', id=self._db_id)[0][0]

    @seal_position_pegboard_id.setter
    @_check_types.do
    def seal_position_pegboard_id(self, value: bytes) -> None:
        """
        Persist the peg-board seal point id and drop the cached point.

        :param value: The ``pjt_points_pegboard`` row id.
        :type value: bytes
        """

        self._stored_seal_position_pegboard = None
        self._table.update(self._db_id, seal_point_pegboard_id=value)

    _stored_part: _terminal.Terminal = None

    @property
    @dump_property(severity=2)
    @_check_types.do
    def part(self) -> _terminal.Terminal:
        """
        Return the catalog terminal of this placed terminal.

        The part is cached once a scene object is registered for this terminal and
        can be registered on it.

        :returns: The catalog part, or ``None`` when the row has no part id.
        :rtype: :class:`~harness_designer.database.global_db.terminal.Terminal` | None
        """

        if self._stored_part is None:
            part_id = self.part_id

            if part_id is None:
                return None

            part = self._table.db.global_db.terminals_table[part_id]

            if self._obj is None:
                return part

            self._stored_part = part
            part.add_object(self._obj())

        return self._stored_part


class PJTTerminalControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor for a placed terminal.

    The pages are General (name, notes, smooth and the electrical settings),
    Angle, Position, Visible, Seal, Circuit and Part. A page's controls are only
    filled when the page is first shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`).
    """

    @_check_types.do
    def set_obj(self, db_obj: PJTTerminal | None) -> None:
        """
        Show a terminal in the editor, or clear the editor.

        :param db_obj: The row to edit, or ``None``.
        :type db_obj: :class:`PJTTerminal` | None
        """

        self._lazy_set_obj(db_obj)

    @_check_types.do
    def _load_electrical(self) -> None:
        """
        Show the terminal's electrical settings.

        A terminal has a voltage or a load, never both. The voltage terminal of a
        circuit (``is_start``) has Volts and nothing else; every other terminal has a
        Load, a Load Type and an Allowed Voltage Drop and no Volts. With no terminal
        every field is cleared and disabled.
        """

        if self.db_obj is None:
            self.is_start_ctrl.SetValue(False)
            self.voltage_drop_ctrl.SetValue(0.0)
            self.volts_ctrl.SetValue(0.0)
            self.load_ctrl.SetValue(0.0)
            self.is_start_ctrl.setEnabled(False)
            self.voltage_drop_ctrl.setEnabled(False)
            self.volts_ctrl.setEnabled(False)
            self.load_ctrl.setEnabled(False)
            self.load_type_ctrl.SetValue('')
            self.load_type_ctrl.setEnabled(False)
            return

        is_start = self.db_obj.is_start

        self.is_start_ctrl.setEnabled(True)
        self.is_start_ctrl.SetValue(is_start)

        self.volts_ctrl.setEnabled(is_start)
        self.voltage_drop_ctrl.setEnabled(not is_start)
        self.load_ctrl.setEnabled(not is_start)
        self.load_type_ctrl.setEnabled(not is_start)

        # The row reads 0.0 for the fields that do not apply to its kind.
        self.volts_ctrl.SetValue(self.db_obj.volts)
        self.voltage_drop_ctrl.SetValue(self.db_obj.voltage_drop)
        self.load_ctrl.SetValue(self.db_obj.load)
        self.load_type_ctrl.SetValue(_LOAD_TYPE_LABELS[self.db_obj.load_type])

    @_check_types.do
    def _on_is_start(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Make this terminal its circuit's voltage terminal, or stop it being one.

        Refused (a warning box is shown) while it has a load, as a terminal never has
        both.

        :param evt: The property event.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        try:
            self.db_obj.is_start = evt.GetValue()
        except RuntimeError as err:
            QtWidgets.QMessageBox.warning(self, 'Terminal', str(err))

        self._load_electrical()

    @_check_types.do
    def _on_volts(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the voltage supplied at this (voltage) terminal.

        :param evt: The property event.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        try:
            self.db_obj.volts = evt.GetValue()
        except RuntimeError as err:
            QtWidgets.QMessageBox.warning(self, 'Terminal', str(err))

        self._load_electrical()

    @_check_types.do
    def _on_voltage_drop(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the voltage drop this (load) terminal allows.

        :param evt: The property event.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        try:
            self.db_obj.voltage_drop = evt.GetValue()
        except RuntimeError as err:
            QtWidgets.QMessageBox.warning(self, 'Terminal', str(err))

        self._load_electrical()

    @_check_types.do
    def _on_load_type(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store how the device on this terminal reacts to the voltage reaching it.

        Anything typed that is not one of the three choices is dropped.

        :param evt: The property event.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        label = evt.GetValue()

        for load_type, name in _LOAD_TYPE_LABELS.items():
            if name == label:
                self.db_obj.load_type = load_type
                break

        self._load_electrical()

    @_check_types.do
    def _on_load(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the load of this (non-voltage) terminal.

        The load is the current, in amps, its connected device is rated to draw.

        :param evt: The property event.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        try:
            self.db_obj.load = evt.GetValue()
        except RuntimeError as err:
            QtWidgets.QMessageBox.warning(self, 'Terminal', str(err))

        self._load_electrical()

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
            self._load_electrical()
        elif page is self._angle_page:
            self.angle2d_ctrl.set_obj(self.db_obj)
            self.angle3d_ctrl.set_obj(self.db_obj)
            self.angle_pegboard_ctrl.set_obj(self.db_obj)
        elif page is self._position_page:
            self.position2d_ctrl.set_obj(self.db_obj)
            self.position3d_ctrl.set_obj(self.db_obj)
            self.position_pegboard_ctrl.set_obj(self.db_obj)
        elif page is self._visible_page:
            self.visible2d_ctrl.set_obj(self.db_obj)
            self.visible3d_ctrl.set_obj(self.db_obj)
        elif page is self._seal_page:
            self.seal_ctrl.set_obj(None if self.db_obj is None else self.db_obj.seal)
        elif page is self._circuit_page:
            self.circuit_ctrl.set_obj(self.db_obj)
        elif page is self._part_page:
            self.terminal_ctrl.set_obj(None if self.db_obj is None else self.db_obj.part)
        self._tab_loaded[index] = True

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the pages and their controls.

        :param parent: Parent widget.
        :type parent: :class:`PySide6.QtWidgets.QWidget`
        """

        self.db_obj: PJTTerminal | None = None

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

        self.is_start_ctrl = _prop_ctrls.BoolProperty(general_page, 'Is Start')
        self.voltage_drop_ctrl = _prop_ctrls.FloatProperty(general_page, 'Allowed Voltage Drop', min_value=0.0, max_value=9999.99, increment=0.01, units='VDC/VAC')
        self.volts_ctrl = _prop_ctrls.FloatProperty(general_page, 'Volts', min_value=0.0, max_value=44000.00, increment=0.01, units='VDC/VAC')
        self.load_ctrl = _prop_ctrls.FloatProperty(general_page, 'Load', min_value=0.0, max_value=9999.99, increment=0.01, units='A')
        self.load_type_ctrl = _prop_ctrls.ComboBoxProperty(general_page, 'Load Type')
        self.load_type_ctrl.SetItems(list(_LOAD_TYPE_LABELS.values()))
        self.load_type_ctrl.setToolTip(
            'How the device on this terminal reacts to the voltage that '
            'reaches it.\nResistive: draws less as the voltage sags.\n'
            'Constant Power: draws more as the voltage sags.\n'
            'Constant Current: draws the same whatever the voltage.')

        general_page.addWidget(self.is_start_ctrl)
        general_page.addWidget(self.voltage_drop_ctrl)
        general_page.addWidget(self.volts_ctrl)
        general_page.addWidget(self.load_ctrl)
        general_page.addWidget(self.load_type_ctrl)

        self.is_start_ctrl.propertyChanged.connect(self._on_is_start)
        self.voltage_drop_ctrl.propertyChanged.connect(self._on_voltage_drop)
        self.volts_ctrl.propertyChanged.connect(self._on_volts)
        self.load_ctrl.propertyChanged.connect(self._on_load)
        self.load_type_ctrl.propertyChanged.connect(self._on_load_type)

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

        self._seal_page = seal_page = _prop_ctrls.Category(self, 'Seal')
        self.seal_ctrl = _pjt_seal.PJTSealControl(seal_page)

        seal_page.addWidget(self.seal_ctrl)

        self._circuit_page = circuit_page = _prop_ctrls.Category(self, 'Circuit')
        self.circuit_ctrl = _pjt_circuit.PJTCircuitControl(circuit_page)

        circuit_page.addWidget(self.circuit_ctrl)

        self._part_page = part_page = _prop_ctrls.Category(self, 'Part')
        self.terminal_ctrl = _terminal.TerminalControl(part_page)

        part_page.addWidget(self.terminal_ctrl)

        for page in (
            general_page,
            angle_page,
            position_page,
            visible_page,
            seal_page,
            circuit_page,
            part_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
