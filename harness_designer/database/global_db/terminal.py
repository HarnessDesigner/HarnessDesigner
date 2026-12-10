# © 2025-2026 Kevin G. Schlosser

"""
Catalog table of connector terminals.

The ``terminals`` table, the :class:`Terminal` row wrapper and
:class:`TerminalControl`, the property editor for a terminal.
"""

from typing import Iterable as _Iterable, TYPE_CHECKING

from PySide6 import QtWidgets
import uuid

from ...ui import prop_ctrls as _prop_ctrls
from ... import utils as _utils
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from ...geometry import point as _point
from .mixins import (
    DeratingMixin,
    PartNumberMixin, PartNumberControl,
    ManufacturerMixin, ManufacturerControl,
    DescriptionMixin, DescriptionControl,
    ColorMixin, ColorControl,
    FamilyMixin, FamilyControl,
    SeriesMixin, SeriesControl,
    ResourceMixin, ResourcesControl,
    WeightMixin, WeightControl,
    TemperatureMixin, TemperatureControl,
    Model3DMixin, Model3DControl,
    WireSizeMixin, WireSizeControl,
    CompatSealsMixin, CompatSealsControl,
    CavityLockMixin, CavityLockControl,
    GenderMixin, GenderControl,
    PlatingMixin, PlatingControl,
    DimensionMixin, DimensionControl,
    CompatHousingsMixin, CompatHousingsControl,
)
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import seal as _seal
    from . import cavity as _cavity
    from ... import splash_screen as _splash_screen
    from ...ui.prop_ctrls import events as _prop_events


@_check_types.do
def _seal_eff_dia(wire_dia: float | None, wire_size_dia: float | None,
                  wire_size_cross: float | None, wire_size_awg: float | None) -> float | None:
    """
    Resolve a seal's effective wire diameter.

    The first value that is not ``None`` wins, in the order the parameters
    are listed; an area or gauge is converted to a diameter.

    :param wire_dia: Wire diameter in millimeters.
    :type wire_dia: float | None

    :param wire_size_dia: Wire size as a diameter in millimeters.
    :type wire_size_dia: float | None

    :param wire_size_cross: Wire size as a cross section in mm².
    :type wire_size_cross: float | None

    :param wire_size_awg: Wire size as an AWG gauge.
    :type wire_size_awg: float | None

    :returns: Diameter in millimeters, or ``None`` when every value is
              ``None``.
    :rtype: float | None
    """

    if wire_dia is not None:
        return wire_dia
    if wire_size_dia is not None:
        return wire_size_dia
    if wire_size_cross is not None:
        return _utils.mm2_to_d_mm(wire_size_cross)
    if wire_size_awg is not None:
        return _utils.awg_to_d_mm(wire_size_awg)
    return None


class TerminalsTable(TableBase):
    """
    Table of the ``terminals`` rows.
    """

    __table_name__: str = 'terminals'

    _control: "TerminalControl" = None

    @property
    @_check_types.do
    def control(self) -> "TerminalControl":
        """
        Return the property editor of this table.

        Created, hidden, with the main window as its parent on first access.

        :returns: The one editor shared by all rows of the table.
        :rtype: :class:`TerminalControl`
        """

        if self._control is None:
            self._control = TerminalControl(self.db.mainframe)
            self._control.hide()
        return self._control

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``terminals`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        from ..create_database import terminals

        return terminals.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``terminals`` table from its schema definition.

        :param splash: Start-up splash screen; not used.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import terminals

        terminals.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``terminals`` table is missing.
        """

        from ..create_database import terminals

        terminals.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Terminal"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`Terminal` per row.
        :rtype: Iterable[:class:`Terminal`]
        """

        for db_id in TableBase.__iter__(self):
            yield Terminal(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Terminal":
        """
        Return the :class:`Terminal` with the given row id or part number.

        An id whose row wrapper is already alive is answered without querying
        the database.

        The part's whole derating table is read along with the part.

        :param item: Row id, or the value of the ``part_number`` column.
        :type item: int | bytes | str

        :returns: The row wrapper (one shared instance per row).
        :rtype: :class:`Terminal`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a string that matches no ``part_number``.
        """

        if isinstance(item, (int, bytes)):
            if item in Terminal or item in self:
                terminal = Terminal(self, item)
            else:
                raise IndexError(str(item))

        else:
            db_id = self.select('id', part_number=item)
            if not db_id:
                raise KeyError(item)

            terminal = Terminal(self, db_id[0][0])

        # the part's whole derating table is read now, with the part
        terminal.load_deratings()

        return terminal

    @_check_types.do
    def get_compat(self, seal: str | None = None, housing: str | None = None) -> list[bytes]:
        """
        Return the ids of the terminals compatible with a part number.

        Only one of the two arguments is used; *seal* takes precedence. The
        matching column is first narrowed with ``LIKE`` and the stored list is
        then split and checked for an exact part number.

        :param seal: Seal part number.
        :type seal: str | None

        :param housing: Housing part number.
        :type housing: str | None

        :returns: The matching terminal row ids, empty when neither argument is
                  given.
        :rtype: list[bytes]
        """

        res = []

        if seal is not None:
            part_number = seal
            field_name = 'compat_seals'
        elif housing is not None:
            part_number = housing
            field_name = 'compat_housings'
        else:
            return []

        self.execute(f'SELECT id, {field_name} FROM terminals WHERE {field_name} LIKE ?;', (f'%{part_number}%',))
        rows = self.fetchall()
        for db_id, compat in rows:
            compat = compat[1:-1].split(', ')

            if part_number not in compat:
                continue

            res.append(db_id)

        return res

    @_check_types.do
    def insert(self, part_number: str, mfg_id: bytes, description: str, gender_id: bytes,
               series_id: bytes, family_id: bytes, sealing: bool, cavity_lock_id: bytes,
               image_id: bytes, datasheet_id: bytes, cad_id: bytes, material_id: bytes,
               blade_size: float, resistance: int, mating_cycles: int,
               max_vibration_g: int, max_current_ma: int, wire_size_min_awg: int,
               wire_size_max_awg: int, wire_dia_min: float, wire_dia_max: float,
               min_wire_cross: float, max_wire_cross: float, plating_id: bytes,
               weight: float, length: float, width: float, height: float) -> "Terminal":
        """
        Add a terminal.

        :param part_number: Part number.
        :type part_number: str

        :param mfg_id: Manufacturer row id.
        :type mfg_id: bytes

        :param description: Free text description.
        :type description: str

        :param gender_id: Gender row id.
        :type gender_id: bytes

        :param series_id: Series row id.
        :type series_id: bytes

        :param family_id: Family row id.
        :type family_id: bytes

        :param sealing: Whether the terminal takes a wire seal.
        :type sealing: bool

        :param cavity_lock_id: Cavity lock row id.
        :type cavity_lock_id: bytes

        :param image_id: Image row id.
        :type image_id: bytes

        :param datasheet_id: Datasheet row id.
        :type datasheet_id: bytes

        :param cad_id: CAD file row id.
        :type cad_id: bytes

        :param material_id: Material row id.
        :type material_id: bytes

        :param blade_size: Blade size in millimeters.
        :type blade_size: float

        :param resistance: Contact resistance.
        :type resistance: int

        :param mating_cycles: Rated mating cycles.
        :type mating_cycles: int

        :param max_vibration_g: Maximum vibration in G.
        :type max_vibration_g: int

        :param max_current_ma: Maximum current in milliamps.
        :type max_current_ma: int

        :param wire_size_min_awg: Smallest wire gauge in AWG.
        :type wire_size_min_awg: int

        :param wire_size_max_awg: Largest wire gauge in AWG.
        :type wire_size_max_awg: int

        :param wire_dia_min: Smallest wire diameter in millimeters.
        :type wire_dia_min: float

        :param wire_dia_max: Largest wire diameter in millimeters.
        :type wire_dia_max: float

        :param min_wire_cross: Smallest wire cross section in mm².
        :type min_wire_cross: float

        :param max_wire_cross: Largest wire cross section in mm².
        :type max_wire_cross: float

        :param plating_id: Plating row id.
        :type plating_id: bytes

        :param weight: Weight in grams.
        :type weight: float

        :param length: Length in millimeters.
        :type length: float

        :param width: Width in millimeters.
        :type width: float

        :param height: Height in millimeters.
        :type height: float

        :returns: The new row.
        :rtype: :class:`Terminal`
        """

        db_id = TableBase.insert(self, part_number=part_number, mfg_id=mfg_id, description=description,
                                 gender_id=gender_id, series_id=series_id, family_id=family_id, sealing=int(sealing),
                                 cavity_lock_id=cavity_lock_id, image_id=image_id, datasheet_id=datasheet_id,
                                 cad_id=cad_id, material_id=material_id, blade_size=float(blade_size),
                                 resistance=resistance, mating_cycles=mating_cycles,
                                 max_vibration_g=max_vibration_g, max_current_ma=max_current_ma,
                                 wire_size_min_awg=wire_size_min_awg, wire_size_max_awg=wire_size_max_awg,
                                 wire_dia_min=float(wire_dia_min), wire_dia_max=float(wire_dia_max),
                                 min_wire_cross=float(min_wire_cross), max_wire_cross=float(max_wire_cross),
                                 plating_id=plating_id, weight=float(weight), length=float(length), width=float(width),
                                 height=float(height))

        return Terminal(self, db_id)

    @property
    @_check_types.do
    def search_items(self) -> dict:
        """
        Return the column description used by the part search.

        :returns: Column index to a dict with the label, value type and database
                  fields of that column, in the form taken by
                  ``TableBase.search``.
        :rtype: dict
        """

        ret = {
            0: {
                'label': 'Part Number',
                'type': [str],
                'out_params': 'part_number'
            },
            1: {
                'label': 'Description',
                'type': [str],
                'out_params': 'description'
            },
            2: {
                'label': 'Manufacturer',
                'type': [int, str],
                'search_params': ['mfg_id', 'manufacturers', 'name']
            },
            3: {
                'label': 'Family',
                'type': [int, str],
                'search_params': ['family_id', 'families', 'name']
            },
            4: {
                'label': 'Series',
                'type': [int, str],
                'search_params': ['series_id', 'series', 'name']
            },
            5: {
                'label': 'Plating',
                'type': [int, str],
                'search_params': ['plating_id', 'platings', 'symbol']
            },
            6: {
                'label': 'Gender',
                'type': [int, str],
                'search_params': ['gender_id', 'genders', 'name']
            },
            7: {
                'label': 'Current (ma)',
                'type': [int],
                'search_params': ['max_current_ma']
            },
            8: {
                'label': 'Blade Size (mm)',
                'type': [float],
                'search_params': ['blade_size']
            },
            9: {
                'label': 'Wire Size (Min)(AWG)',
                'type': [int],
                'search_params': ['wire_size_min_awg']
            },
            10: {
                'label': 'Wire Size (Max)(AWG)',
                'type': [int],
                'search_params': ['wire_size_max_awg']
            },
            11: {
                'label': 'Wire Size (Min)(mm2)',
                'type': [float],
                'search_params': ['min_wire_cross']
            },
            12: {
                'label': 'Wire Size (Max)(mm2)',
                'type': [float],
                'search_params': ['max_wire_cross']
            },
            13: {
                'label': 'Sealable',
                'type': [bool],
                'search_params': ['sealing']
            },
            14: {
                'label': 'Resistance',
                'type': [float],
                'out_params': 'resistance'
            },
            15: {
                'label': 'Mating Cycles',
                'type': [int],
                'out_params': 'mating_cycles'
            },
            16: {
                'label': 'Cavity Lock',
                'type': [int, str],
                'search_params': ['cavity_lock_id', 'cavity_locks', 'name']
            },
            17: {
                'label': 'Length (mm)',
                'type': [float],
                'search_params': ['length']
            },
            18: {
                'label': 'Width (mm)',
                'type': [float],
                'search_params': ['width']
            },
            19: {
                'label': 'Height (mm)',
                'type': [float],
                'search_params': ['height']
            },
            20: {
                'label': 'Weight (g)',
                'type': [float],
                'search_params': ['weight']
            }
        }

        return ret


class Terminal(EntryBase, PartNumberMixin, ManufacturerMixin, DescriptionMixin,
               GenderMixin, SeriesMixin, FamilyMixin, ResourceMixin, TemperatureMixin,
               WeightMixin, CavityLockMixin, PlatingMixin, Model3DMixin, DimensionMixin,
               CompatHousingsMixin, CompatSealsMixin, ColorMixin, WireSizeMixin, DeratingMixin):
    """
    One row of the ``terminals`` table.

    Most properties come from the mixins. This class adds the electrical and
    mechanical ratings, the outer dimensions and the editable scale used by
    the 3D view. A round terminal keeps its width and height equal.
    """

    _table: TerminalsTable = None

    @property
    @_check_types.do
    def compat_seals(self) -> list["_seal.Seal"]:
        """
        Return the single wire seals that fit this terminal.

        Computed on every access from the seals of type SWS (single wire seal).
        A seal size with no diameter is worked out from its cross section or
        gauge, and a seal with no size at all is left out.

        :returns: The seals whose wire diameter range covers that of the
                  terminal; empty when the terminal is not sealing or has no
                  wire diameter range.
        :rtype: list[:class:`~harness_designer.database.global_db.seal.Seal`]
        """

        if not self.sealing:
            return []

        term_min = self.wire_size_dia_min
        term_max = self.wire_size_dia_max

        if not term_min or not term_max:
            return []

        from . import seal as _seal_module

        seals_table = self._table.db.seals_table
        seals_table.execute(
            'SELECT seals.id, seals.wire_dia_min, seals.wire_dia_max, '
            'seals.wire_size_dia_min, seals.wire_size_dia_max, '
            'seals.wire_size_cross_min, seals.wire_size_cross_max, '
            'seals.wire_size_awg_min, seals.wire_size_awg_max '
            'FROM seals JOIN seal_types ON seals.type_id = seal_types.id '
            'WHERE LOWER(seal_types.name) IN (?, ?);',
            ('sws', 'single wire seal')
        )
        rows = seals_table.fetchall()

        res = []
        for (seal_id, wire_dia_min, wire_dia_max, wire_size_dia_min, wire_size_dia_max,
             wire_size_cross_min, wire_size_cross_max, wire_size_awg_min, wire_size_awg_max) in rows:

            seal_min = _seal_eff_dia(wire_dia_min, wire_size_dia_min, wire_size_cross_min, wire_size_awg_min)
            seal_max = _seal_eff_dia(wire_dia_max, wire_size_dia_max, wire_size_cross_max, wire_size_awg_max)

            if seal_min is None and seal_max is None:
                continue

            if seal_min is not None and seal_min > term_min:
                continue

            if seal_max is not None and seal_max < term_max:
                continue

            res.append(_seal_module.Seal(seals_table, seal_id))

        return res

    _stored_sealing: bool | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def sealing(self) -> bool:
        """
        Return whether the terminal takes a wire seal.

        Read from the database on first access and cached on this instance.

        :returns: The ``sealing`` column.
        :rtype: bool
        """

        if self._stored_sealing is DefaultStoredValue:
            self._stored_sealing = bool(self._table.select('sealing', id=self._db_id)[0][0])

        return self._stored_sealing

    @sealing.setter
    @_check_types.do
    def sealing(self, value: bool) -> None:
        """
        Set whether the terminal takes a wire seal.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'sealing'``.

        :param value: New value for the column.
        :type value: bool
        """

        self._stored_sealing = bool(value)
        self._table.update(self._db_id, sealing=int(value))
        self._populate('sealing')

    _stored_blade_size: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def blade_size(self) -> float:
        """
        Return the blade size.

        Read from the database on first access and cached on this instance.

        :returns: Millimeters.
        :rtype: float
        """

        if self._stored_blade_size is DefaultStoredValue:
            self._stored_blade_size = self._table.select('blade_size', id=self._db_id)[0][0]

        return self._stored_blade_size

    @blade_size.setter
    @_check_types.do
    def blade_size(self, value: float) -> None:
        """
        Set the blade size.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'blade_size'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_blade_size = value
        self._table.update(self._db_id, blade_size=value)
        self._populate('blade_size')

    _stored_resistance: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def resistance(self) -> float:
        """
        Return the contact resistance.

        Read from the database on first access and cached on this instance.

        :returns: The ``resistance`` column.
        :rtype: float
        """

        if self._stored_resistance is DefaultStoredValue:
            self._stored_resistance = self._table.select('resistance', id=self._db_id)[0][0]

        return self._stored_resistance

    @resistance.setter
    @_check_types.do
    def resistance(self, value: float) -> None:
        """
        Set the contact resistance.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'resistance'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_resistance = value
        self._table.update(self._db_id, resistance=value)
        self._populate('resistance')

    _stored_mating_cycles: int | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def mating_cycles(self) -> int:
        """
        Return the rated mating cycles.

        Read from the database on first access and cached on this instance.

        :returns: Number of cycles.
        :rtype: int
        """

        if self._stored_mating_cycles is DefaultStoredValue:
            self._stored_mating_cycles = self._table.select('mating_cycles', id=self._db_id)[0][0]

        return self._stored_mating_cycles

    @mating_cycles.setter
    @_check_types.do
    def mating_cycles(self, value: int) -> None:
        """
        Set the rated mating cycles.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'mating_cycles'``.

        :param value: New value for the column.
        :type value: int
        """

        self._stored_mating_cycles = value
        self._table.update(self._db_id, mating_cycles=value)
        self._populate('mating_cycles')

    _stored_max_vibration_g: int | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def max_vibration_g(self) -> int:
        """
        Return the maximum vibration.

        Read from the database on first access and cached on this instance.

        :returns: Vibration in G.
        :rtype: int
        """

        if self._stored_max_vibration_g is DefaultStoredValue:
            self._stored_max_vibration_g = self._table.select('max_vibration_g', id=self._db_id)[0][0]

        return self._stored_max_vibration_g

    @max_vibration_g.setter
    @_check_types.do
    def max_vibration_g(self, value: int) -> None:
        """
        Set the maximum vibration.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'max_vibration_g'``.

        :param value: New value for the column.
        :type value: int
        """

        self._stored_max_vibration_g = value
        self._table.update(self._db_id, max_vibration_g=value)
        self._populate('max_vibration_g')

    _stored_max_current_ma: int | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def max_current_ma(self) -> int:
        """
        Return the maximum current.

        Read from the database on first access and cached on this instance.

        :returns: Current in milliamps.
        :rtype: int
        """

        if self._stored_max_current_ma is DefaultStoredValue:
            self._stored_max_current_ma = self._table.select('max_current_ma', id=self._db_id)[0][0]

        return self._stored_max_current_ma

    @max_current_ma.setter
    @_check_types.do
    def max_current_ma(self, value: int) -> None:
        """
        Set the maximum current.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'max_current_ma'``.

        :param value: New value for the column.
        :type value: int
        """

        self._stored_max_current_ma = value
        self._table.update(self._db_id, max_current_ma=value)
        self._populate('max_current_ma')

    _stored_round_terminal: bool | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def round_terminal(self) -> bool:
        """
        Return whether the terminal is round.

        Read from the database on first access and cached on this instance.

        :returns: The ``round_terminal`` column.
        :rtype: bool
        """

        if self._stored_round_terminal is DefaultStoredValue:
            self._stored_round_terminal = bool(self._table.select('round_terminal', id=self._db_id)[0][0])

        return self._stored_round_terminal

    @round_terminal.setter
    @_check_types.do
    def round_terminal(self, value: bool) -> None:
        """
        Set whether the terminal is round.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'round_terminal'``.

        :param value: New value for the column.
        :type value: bool
        """

        self._stored_round_terminal = bool(value)
        self._table.update(self._db_id, round_terminal=int(value))
        self._populate('round_terminal')

    _stored_length: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def length(self) -> float:
        """
        Return the length.

        Read from the database on first access and cached on this instance.

        :returns: Millimeters.
        :rtype: float
        """

        if self._stored_length is DefaultStoredValue:
            self._stored_length = self._table.select('length', id=self._db_id)[0][0]

        return self._stored_length

    @length.setter
    @_check_types.do
    def length(self, value: float) -> None:
        """
        Set the length.

        Rounds to 6 places, writes the column and runs the callbacks bound to
        ``'length'``.

        :param value: New value for the column.
        :type value: float
        """

        value = round(value, 6)
        self._stored_length = value
        self._table.update(self._db_id, length=value)
        self._populate('length')

    _stored_width: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def width(self) -> float:
        """
        Return the width.

        Cached after the first read. For a round terminal whose stored width and
        height differ, the smaller one is written to both.

        :returns: Millimeters.
        :rtype: float
        """

        if self._stored_width is DefaultStoredValue:
            if self.round_terminal:
                width, height = self._table.select('width', 'height', id=self._db_id)[0]
                if width != height:
                    width = min(width, height)
                    self._table.update(self._db_id, width=width, height=width)

                self._stored_width = width
                self._stored_height = width
            else:
                self._stored_width = self._table.select('width', id=self._db_id)[0][0]

        return self._stored_width

    @width.setter
    @_check_types.do
    def width(self, value: float) -> None:
        """
        Set the width.

        The value is rounded to 6 places. For a round terminal the height is set
        to the same value. Runs the callbacks bound to ``'width'``.

        :param value: New value for the column.
        :type value: float
        """

        value = round(value, 6)

        if self.round_terminal:
            self._stored_width = value
            self._stored_height = value
            self._table.update(self._db_id, width=value, height=value)
        else:
            self._stored_width = value
            self._table.update(self._db_id, width=value)

        self._populate('width')

    _stored_height: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def height(self) -> float:
        """
        Return the height.

        Cached after the first read. For a round terminal whose stored width and
        height differ, the smaller one is written to both.

        :returns: Millimeters.
        :rtype: float
        """

        if self._stored_height is DefaultStoredValue:
            if self.round_terminal:
                width, height = self._table.select('width', 'height', id=self._db_id)[0]
                if width != height:
                    height = min(width, height)
                    self._table.update(self._db_id, width=height, height=height)

                self._stored_height = height
                self._stored_width = height
            else:
                self._stored_height = self._table.select('height', id=self._db_id)[0][0]

        return self._stored_height

    @height.setter
    @_check_types.do
    def height(self, value: float) -> None:
        """
        Set the height.

        The value is rounded to 6 places. For a round terminal the width is set
        to the same value. Runs the callbacks bound to ``'height'``.

        :param value: New value for the column.
        :type value: float
        """

        value = round(value, 6)

        if self.round_terminal:
            self._stored_width = value
            self._stored_height = value
            self._table.update(self._db_id, width=value, height=value)
        else:
            self._stored_height = value
            self._table.update(self._db_id, height=value)

        self._populate('height')

    @_check_types.do
    def effective_size(self, cavity: "_cavity.Cavity") -> tuple[float, float, float]:
        """
        Return the size to use for placeholder geometry.

        This is for the primitive box or cylinder shown while the 3D model of
        the part is downloading or unassigned, and any other calculation that
        needs an approximate pin size before then.

        Falls back to the dimensions of *cavity* (with the length halved, since
        a terminal only occupies about half the depth of the cavity) whenever
        this part is missing any one of its own three measurements.

        :param cavity: Catalog cavity the terminal is being placed into.
        :type cavity: :class:`~harness_designer.database.global_db.cavity.Cavity`

        :returns: ``(width, height, length)`` in millimeters.
        :rtype: tuple[float, float, float]
        """

        width, height, length = self.width, self.height, self.length
        if (
            width not in (None, 0.0) and
            height not in (None, 0.0) and
            length not in (None, 0.0)
        ):
            return width, height, length

        return cavity.width, cavity.height, cavity.length / 2.0

    _scale_id: bytes | None = None
    _stored_scale: _point.Point | DefaultStoredValueType = DefaultStoredValue

    @_check_types.do
    def _update_scale(self, scale: _point.Point) -> None:
        """
        Save the dimensions after the scale was changed.

        Bound to the point returned by :attr:`scale`. A round terminal gets the
        smaller of width and height for both.

        :param scale: The changed scale point.
        :type scale: :class:`~harness_designer.geometry.point.Point`
        """

        width, height, length = scale.as_float

        if self.round_terminal and width != height:
            width = height = min(width, height)

        self._stored_width = width
        self._stored_height = height
        self._stored_length = length

        self._table.update(self._db_id, width=width, height=height, length=length)

    @property
    @_check_types.do
    def scale(self) -> _point.Point:
        """
        Return the dimensions as a scale point.

        A dimension of zero or less is replaced (a round terminal borrows its
        other cross dimension, otherwise 1.0 is used) and written to the row.
        The point is cached, and changes made to it are saved back.

        :returns: x is the width, y the height and z the length.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_scale is DefaultStoredValue:
            if self._scale_id is None:
                self._scale_id = uuid.uuid4().bytes + b'3d'

            x = self.width
            y = self.height
            z = self.length

            if x <= 0:
                if self.round_terminal:
                    if y > 0:
                        x = y
                        self._stored_width = y
                        self._table.update(self._db_id, width=y)
                    else:
                        self._stored_width = 1.0
                        self._stored_height = 1.0
                        self._table.update(self._db_id, width=1.0, height=1.0)
                        x = y = 1.0
                else:
                    self._stored_width = 1.0
                    self._table.update(self._db_id, width=1.0)
                    x = 1.0

            if y <= 0:
                if self.round_terminal:
                    if x > 0:
                        y = x
                        self._stored_height = x
                        self._table.update(self._db_id, height=x)
                    else:
                        self._stored_width = 1.0
                        self._stored_height = 1.0
                        self._table.update(self._db_id, width=1.0, height=1.0)
                        x = y = 1.0
                else:
                    self._stored_height = 1.0
                    self._table.update(self._db_id, height=1.0)
                    y = 1.0

            if z <= 0:
                self._stored_length = 1.0
                self._table.update(self._db_id, length=1.0)
                z = 1.0

            scale = _point.Point(x, y, z, db_id=self._scale_id)
            scale.bind(self._update_scale)
            self._stored_scale = scale

        return self._stored_scale


class TerminalControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Property editor for a :class:`Terminal`.

    A tab widget with one page per group of terminal properties. A page is
    filled in the first time it is shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`),
    so only the visible tab queries the database.

    Unlike the other part editors every page is filled as soon as the part
    is set.
    """

    @_check_types.do
    def set_obj(self, db_obj: Terminal | None) -> None:
        """
        Show a terminal in the control.

        All pages are loaded at once. With ``None`` the fields owned by this
        class are cleared and disabled.

        :param db_obj: The terminal to edit.
        :type db_obj: :class:`Terminal` | None
        """

        self.db_obj = db_obj

        self.mfg_page.set_obj(db_obj)
        self.family_page.set_obj(db_obj)
        self.series_page.set_obj(db_obj)
        self.temperature_page.set_obj(db_obj)
        self.dimension_page.set_obj(db_obj)
        self.resources_page.set_obj(db_obj)
        self.model3d_page.set_obj(db_obj)
        self.plating_page.set_obj(db_obj)
        self.wire_size_page.set_obj(db_obj)

        self.part_number_ctrl.set_obj(db_obj)
        self.description_ctrl.set_obj(db_obj)
        self.color_ctrl.set_obj(db_obj)
        self.cavity_lock_ctrl.set_obj(db_obj)
        self.weight_ctrl.set_obj(db_obj)
        self.compat_housing_ctrl.set_obj(db_obj)

        if db_obj is None:
            self.sealing_ctrl.SetValue(False)
            self.blade_size_ctrl.SetValue(0.0)
            self.resistance_ctrl.SetValue(0.0)
            self.mating_cycles_ctrl.SetValue(0)
            self.max_vibration_g_ctrl.SetValue(0)
            self.max_current_ma_ctrl.SetValue(0)

            self.sealing_ctrl.setEnabled(False)
            self.blade_size_ctrl.setEnabled(False)
            self.resistance_ctrl.setEnabled(False)
            self.mating_cycles_ctrl.setEnabled(False)
            self.max_vibration_g_ctrl.setEnabled(False)
            self.max_current_ma_ctrl.setEnabled(False)
        else:
            self.sealing_ctrl.SetValue(db_obj.sealing)
            self.blade_size_ctrl.SetValue(db_obj.blade_size)
            self.resistance_ctrl.SetValue(db_obj.resistance)
            self.mating_cycles_ctrl.SetValue(db_obj.mating_cycles)
            self.max_vibration_g_ctrl.SetValue(db_obj.max_vibration_g)
            self.max_current_ma_ctrl.SetValue(db_obj.max_current_ma)

            self.sealing_ctrl.setEnabled(True)
            self.blade_size_ctrl.setEnabled(True)
            self.resistance_ctrl.setEnabled(True)
            self.mating_cycles_ctrl.setEnabled(True)
            self.max_vibration_g_ctrl.setEnabled(True)
            self.max_current_ma_ctrl.setEnabled(True)

    @_check_types.do
    def _on_sealing(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the sealing flag entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.sealing = value

    @_check_types.do
    def _on_blade_size(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the blade size entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.blade_size = value

    @_check_types.do
    def _on_resistance(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the resistance entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.resistance = value

    @_check_types.do
    def _on_mating_cycles(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the mating cycles entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.mating_cycles = value

    @_check_types.do
    def _on_vibration(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the maximum vibration entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.max_vibration_g = value

    @_check_types.do
    def _on_current(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the maximum current entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.max_current_ma = value

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the tab pages and connect their signals.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Terminal | None = None

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        general_page = _prop_ctrls.Category(self, 'General')

        self.part_number_ctrl = PartNumberControl(general_page)
        self.description_ctrl = DescriptionControl(general_page)
        self.color_ctrl = ColorControl(general_page)
        self.gender_ctrl = GenderControl(general_page)
        self.cavity_lock_ctrl = CavityLockControl(general_page)

        self.sealing_ctrl = _prop_ctrls.BoolProperty(general_page, 'Sealing')

        self.blade_size_ctrl = _prop_ctrls.FloatProperty(
            general_page, 'Blade Size',
            min_value=0.0, max_value=99.00, increment=0.01, units='mm')

        self.resistance_ctrl = _prop_ctrls.FloatProperty(
            general_page, 'Resistance',
            min_value=0.0, max_value=10000000.00, increment=0.1, units='Ω')

        self.mating_cycles_ctrl = _prop_ctrls.IntProperty(
            general_page, 'Mating Cycles',
            min_value=0, max_value=100000)

        self.max_vibration_g_ctrl = _prop_ctrls.IntProperty(
            general_page, 'Maximum Vibration',
            min_value=0, max_value=100000, units='G')

        self.max_current_ma_ctrl = _prop_ctrls.IntProperty(
            general_page, 'Maximum Current',
            min_value=0, max_value=100000, units='ma')

        general_page.addWidget(self.part_number_ctrl)
        general_page.addWidget(self.description_ctrl)
        general_page.addWidget(self.color_ctrl)
        general_page.addWidget(self.gender_ctrl)
        general_page.addWidget(self.cavity_lock_ctrl)
        general_page.addWidget(self.sealing_ctrl)
        general_page.addWidget(self.blade_size_ctrl)
        general_page.addWidget(self.resistance_ctrl)
        general_page.addWidget(self.mating_cycles_ctrl)
        general_page.addWidget(self.max_vibration_g_ctrl)
        general_page.addWidget(self.max_current_ma_ctrl)

        self.sealing_ctrl.propertyChanged.connect(self._on_sealing)
        self.blade_size_ctrl.propertyChanged.connect(self._on_blade_size)
        self.resistance_ctrl.propertyChanged.connect(self._on_resistance)
        self.mating_cycles_ctrl.propertyChanged.connect(self._on_mating_cycles)
        self.max_vibration_g_ctrl.propertyChanged.connect(self._on_vibration)
        self.max_current_ma_ctrl.propertyChanged.connect(self._on_current)

        self.mfg_page = ManufacturerControl(self)
        self.family_page = FamilyControl(self)
        self.series_page = SeriesControl(self)
        self.temperature_page = TemperatureControl(self)

        self.dimension_page = DimensionControl(self)
        self.weight_ctrl = WeightControl(self.dimension_page)

        self.dimension_page.addWidget(self.weight_ctrl)

        self.plating_page = PlatingControl(self)

        self.resources_page = ResourcesControl(self)

        compat_parts_page = _prop_ctrls.Category(self, 'Compatible Parts')
        self.compat_housing_ctrl = CompatHousingsControl(compat_parts_page)
        self.compat_seal_ctrl = CompatSealsControl(compat_parts_page)

        compat_parts_page.addWidget(self.compat_housing_ctrl)
        compat_parts_page.addWidget(self.compat_seal_ctrl)

        self.model3d_page = Model3DControl(self)

        self.wire_size_page = WireSizeControl(self)

        for page in (
            general_page,
            self.mfg_page,
            self.family_page,
            self.series_page,
            self.temperature_page,
            self.dimension_page,
            self.wire_size_page,
            self.plating_page,
            self.resources_page,
            compat_parts_page,
            self.model3d_page
        ):
            self.addTab(page, page.GetLabel())
