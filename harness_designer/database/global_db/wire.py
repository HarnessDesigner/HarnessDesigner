# © 2025-2026 Kevin G. Schlosser

"""
Catalog table of wires and the editors for a wire.

The ``wires`` table, the :class:`Wire` row wrapper, :class:`WireControl`
(the property editor of a wire) and the editors for the individual
conductors of a multi-conductor wire. For a cable the ``wires`` row
describes the outside and the ``wire_conductors`` rows each conductor.
"""

from typing import Iterable as _Iterable, TYPE_CHECKING, Union as _Union

from PySide6 import QtWidgets

from ... import utils as _utils
from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .. import id_generator as _id_generator
from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import (
    DeratingMixin,
    WireConductorMixin,
    PartNumberMixin, PartNumberControl,
    ManufacturerMixin, ManufacturerControl,
    DescriptionMixin, DescriptionControl,
    SeriesMixin, SeriesControl,
    ResourceMixin, ResourcesControl,
    ColorMixin, ColorControl,
    FamilyMixin, FamilyControl,
    MaterialMixin, MaterialControl,
    TemperatureMixin, TemperatureControl,
    PlatingControl,
    WireTypeMixin, WireTypeControl
)
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import color as _color
    from . import plating as _plating
    from . import wire_conductor as _wire_conductor
    from ... import splash_screen as _splash_screen
    from ...ui.prop_ctrls import events as _prop_events


class WiresTable(TableBase):
    """
    Table of the ``wires`` rows.
    """

    __table_name__: str = 'wires'

    _control: "WireControl" = None

    @property
    @_check_types.do
    def control(self) -> "WireControl":
        """
        Return the property editor of this table.

        Created, hidden, with the main window as its parent on first access.

        :returns: The one editor shared by all rows of the table.
        :rtype: :class:`WireControl`
        """

        if self._control is None:
            self._control = WireControl(self.db.mainframe)
            self._control.hide()
        return self._control

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``wires`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        from ..create_database import wires

        return wires.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``wires`` table from its schema definition.

        :param splash: Start-up splash screen; not used.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import wires

        wires.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``wires`` table is missing.
        """

        from ..create_database import wires

        wires.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Wire"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`Wire` per row.
        :rtype: Iterable[:class:`Wire`]
        """

        for db_id in TableBase.__iter__(self):
            yield Wire(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Wire":
        """
        Return the :class:`Wire` with the given row id or part number.

        An id whose row wrapper is already alive is answered without querying
        the database.

        The part's derating table and its conductors are read along with the
        part.

        :param item: Row id, or the value of the ``part_number`` column.
        :type item: int | bytes | str

        :returns: The row wrapper (one shared instance per row).
        :rtype: :class:`Wire`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a string that matches no ``part_number``.
        """

        if isinstance(item, (int, bytes)):
            if item in Wire or item in self:
                wire = Wire(self, item)
            else:
                raise IndexError(str(item))

        else:
            db_id = self.select('id', part_number=item)
            if not db_id:
                raise KeyError(item)

            wire = Wire(self, db_id[0][0])

        # the part's whole derating table and its conductors are read now, with the part
        wire.load_deratings()
        wire.load_conductors()

        return wire

    @_check_types.do
    def insert(self, part_number: str, mfg_id: bytes, description: str, family_id: bytes, series_id: bytes,
               image_id: bytes, datasheet_id: bytes, cad_id: bytes, color_id: bytes, addl_color_ids: list,
               material_id: bytes, num_conductors: int, shielded: bool, tpi: int, conductor_dia_mm: float,
               size_mm2: float, size_awg: int, od_mm: float, max_temp_id: bytes, weight: float) -> "Wire":
        """
        Add a wire.

        :param part_number: Part number.
        :type part_number: str

        :param mfg_id: Manufacturer row id.
        :type mfg_id: bytes

        :param description: Free text description.
        :type description: str

        :param family_id: Family row id.
        :type family_id: bytes

        :param series_id: Series row id.
        :type series_id: bytes

        :param image_id: Image row id.
        :type image_id: bytes

        :param datasheet_id: Datasheet row id.
        :type datasheet_id: bytes

        :param cad_id: CAD file row id.
        :type cad_id: bytes

        :param color_id: Primary color row id.
        :type color_id: bytes

        :param addl_color_ids: Row ids of additional colors; stored as text.
        :type addl_color_ids: list

        :param material_id: Jacket material row id.
        :type material_id: bytes

        :param num_conductors: Number of conductors.
        :type num_conductors: int

        :param shielded: Whether the wire is shielded.
        :type shielded: bool

        :param tpi: Twists per inch.
        :type tpi: int

        :param conductor_dia_mm: Conductor diameter in millimeters.
        :type conductor_dia_mm: float

        :param size_mm2: Conductor cross section in mm².
        :type size_mm2: float

        :param size_awg: Conductor size in AWG.
        :type size_awg: int

        :param od_mm: Outside diameter in millimeters.
        :type od_mm: float

        :param max_temp_id: Row id of the maximum temperature.
        :type max_temp_id: bytes

        :param weight: Weight.
        :type weight: float

        :returns: The new row.
        :rtype: :class:`Wire`
        """

        db_id = TableBase.insert(self, part_number=part_number, mfg_id=mfg_id, description=description,
                                 family_id=family_id, series_id=series_id, image_id=image_id,
                                 datasheet_id=datasheet_id, cad_id=cad_id, color_id=color_id,
                                 addl_color_ids=str(addl_color_ids), material_id=material_id,
                                 num_conductors=num_conductors, shielded=int(shielded), tpi=tpi,
                                 conductor_dia_mm=conductor_dia_mm, size_mm2=size_mm2, size_awg=size_awg,
                                 od_mm=od_mm, max_temp_id=max_temp_id, weight=weight)

        return Wire(self, db_id)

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
                'label': 'Color',
                'type': [int, str],
                'search_params': ['color_id', 'colors', 'name']
            },
            6: {
                'label': 'Stripe Color',
                'type': [int, str],
                'search_params': ['stripe_color_id', 'colors', 'name']
            },
            7: {
                'label': 'Material',
                'type': [int, str],
                'search_params': ['material_id', 'materials', 'name']
            },
            8: {
                'label': 'Temperature (Min)',
                'type': [int, str],
                'search_params': ['min_temp_id', 'temperatures', 'name']
            },
            9: {
                'label': 'Temperature (Max)',
                'type': [int, str],
                'search_params': ['max_temp_id', 'temperatures', 'name']
            },
            10: {
                'label': 'Conductors',
                'type': [int],
                'search_params': ['num_conductors']
            },
            11: {
                'label': 'Shielded',
                'type': [bool],
                'search_params': ['shielded']
            },
            12: {
                'label': 'TPI',
                'type': [float],
                'search_params': ['tpi']
            },
            13: {
                'label': 'Conductor Diameter (mm)',
                'type': [float],
                'out_params': 'conductor_dia_mm'
            },
            14: {
                'label': 'Size (AWG)',
                'type': [int],
                'search_params': ['size_awg']
            },
            15: {
                'label': 'Size (mm2)',
                'type': [float],
                'search_params': ['size_mm2']
            },
            16: {
                'label': 'Diameter (OD)(mm)',
                'type': [float],
                'search_params': ['od_mm']
            },
            17: {
                'label': 'Core Material',
                'type': [int, str],
                'search_params': ['core_material_id', 'platings', 'symbol']
            },
            18: {
                'label': 'Volts',
                'type': [float],
                'search_params': ['volts']
            },
            19: {
                'label': 'Weight (1km)(g)',
                'type': [float],
                'search_params': ['weight_1km']
            },
            20: {
                'label': 'Wire Type',
                'type': [int, str],
                'search_params': ['wire_type_id', 'wire_types', 'name']
            }
        }

        return ret


class Wire(EntryBase, PartNumberMixin, ManufacturerMixin, DescriptionMixin,
           FamilyMixin, SeriesMixin, ResourceMixin, ColorMixin, MaterialMixin,
           TemperatureMixin, WireTypeMixin, DeratingMixin, WireConductorMixin):
    """
    One row of the ``wires`` table.

    Most identifying properties come from the mixins; this class adds the
    electrical and physical data. Sizes, resistance and weight are available
    in several units, all worked out from the stored metric values.
    """

    _table: WiresTable = None

    _stored_resistance_1km: DefaultStoredValueType | float = DefaultStoredValue

    @property
    @_check_types.do
    def resistance_1km(self) -> float:
        """
        Return the resistance per kilometer.

        Read from the database on first access and cached on this instance.

        :returns: Ohms per kilometer.
        :rtype: float
        """

        if self._stored_resistance_1km is DefaultStoredValue:
            self._stored_resistance_1km = self._table.select('resistance_1km', id=self._db_id)[0][0]

        return self._stored_resistance_1km

    @resistance_1km.setter
    @_check_types.do
    def resistance_1km(self, value: float) -> None:
        """
        Set the resistance per kilometer.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'resistance_1km'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_resistance_1km = value
        self._table.update(self._db_id, resistance_1km=value)
        self._populate('resistance_1km')

    @property
    @_check_types.do
    def resistance_1kft(self) -> float:
        """
        Return the resistance per thousand feet.

        Worked out from :attr:`resistance_ft`.

        :returns: Ohms.
        :rtype: float
        """

        return self.resistance_ft * 1000

    @resistance_1kft.setter
    @_check_types.do
    def resistance_1kft(self, value: float) -> None:
        """
        Set the resistance per thousand feet.

        Stored through :attr:`resistance_ft`.

        :param value: Ohms.
        :type value: float
        """

        self.resistance_ft = value / 1000

    @property
    @_check_types.do
    def resistance_m(self) -> float:
        """
        Return the resistance per meter.

        Worked out from :attr:`resistance_1km`.

        :returns: Ohms.
        :rtype: float
        """

        resistance = self.resistance_1km
        return resistance / 1000

    @resistance_m.setter
    @_check_types.do
    def resistance_m(self, value: float) -> None:
        """
        Set the resistance per meter.

        Stored through :attr:`resistance_1km`.

        :param value: Ohms.
        :type value: float
        """

        value *= 1000
        self.resistance_1km = value

    @property
    @_check_types.do
    def resistance_ft(self) -> float:
        """
        Return the resistance per foot.

        Worked out from :attr:`resistance_m`.

        :returns: Ohms.
        :rtype: float
        """

        resistance = self.resistance_m
        return resistance * 3.28084

    @resistance_ft.setter
    @_check_types.do
    def resistance_ft(self, value: float) -> None:
        """
        Set the resistance per foot.

        Stored through :attr:`resistance_m`.

        :param value: Ohms.
        :type value: float
        """

        value /= 3.28084
        self.resistance_m = value

    _stored_weight_1km: DefaultStoredValueType | float = DefaultStoredValue

    @property
    @_check_types.do
    def weight_1km(self) -> float:
        """
        Return the weight per kilometer.

        Read from the database on first access and cached on this instance.

        :returns: Grams per kilometer.
        :rtype: float
        """

        if self._stored_weight_1km is DefaultStoredValue:
            self._stored_weight_1km = self._table.select('weight_1km', id=self._db_id)[0][0]

        return self._stored_weight_1km

    @weight_1km.setter
    @_check_types.do
    def weight_1km(self, value: float) -> None:
        """
        Set the weight per kilometer.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'weight_1km'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_weight_1km = value
        self._table.update(self._db_id, weight_1km=value)
        self._populate('weight_1km')

    @property
    @_check_types.do
    def weight_1kft(self) -> float:
        """
        Return the weight per thousand feet.

        Worked out from :attr:`weight_lb_ft`.

        :returns: Pounds.
        :rtype: float
        """

        return self.weight_lb_ft * 1000

    @weight_1kft.setter
    @_check_types.do
    def weight_1kft(self, value: float) -> None:
        """
        Set the weight per thousand feet.

        Stored through :attr:`weight_lb_ft`.

        :param value: Pounds.
        :type value: float
        """

        self.weight_lb_ft = value / 1000

    @property
    @_check_types.do
    def weight_g_m(self) -> float:
        """
        Return the weight per meter.

        Worked out from :attr:`weight_1km`.

        :returns: Grams.
        :rtype: float
        """

        weight = self.weight_1km
        return weight / 1000

    @weight_g_m.setter
    @_check_types.do
    def weight_g_m(self, value: float) -> None:
        """
        Set the weight per meter.

        Stored through :attr:`weight_1km`.

        :param value: Grams.
        :type value: float
        """

        value *= 1000
        self.weight_1km = value

    @property
    @_check_types.do
    def weight_g_ft(self) -> float:
        """
        Return the weight per foot in grams.

        Worked out from :attr:`weight_g_m`.

        :returns: Grams.
        :rtype: float
        """

        weight = self.weight_g_m
        return weight * 3.28084

    @weight_g_ft.setter
    @_check_types.do
    def weight_g_ft(self, value: float) -> None:
        """
        Set the weight per foot in grams.

        Stored through :attr:`weight_g_m`.

        :param value: Grams.
        :type value: float
        """

        value /= 3.28084
        self.weight_g_m = value

    @property
    @_check_types.do
    def weight_lb_ft(self) -> float:
        """
        Return the weight per foot in pounds.

        Worked out from :attr:`weight_g_ft`.

        :returns: Pounds.
        :rtype: float
        """

        weight = self.weight_g_ft
        return weight / 453.592

    @weight_lb_ft.setter
    @_check_types.do
    def weight_lb_ft(self, value: float) -> None:
        """
        Set the weight per foot in pounds.

        Stored through :attr:`weight_g_ft`.

        :param value: Pounds.
        :type value: float
        """

        value *= 453.592
        self.weight_g_ft = value

    _stored_volts: DefaultStoredValueType | float = DefaultStoredValue

    @property
    @_check_types.do
    def volts(self) -> float:
        """
        Return the voltage rating.

        Read from the database on first access and cached on this instance.

        :returns: Volts.
        :rtype: float
        """

        if self._stored_volts is DefaultStoredValue:
            self._stored_volts = self._table.select('volts', id=self._db_id)[0][0]

        return self._stored_volts

    @volts.setter
    @_check_types.do
    def volts(self, value: float) -> None:
        """
        Set the voltage rating.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'volts'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_volts = value
        self._table.update(self._db_id, volts=value)
        self._populate('volts')

    _stored_od_mm: DefaultStoredValueType | float = DefaultStoredValue

    @property
    @_check_types.do
    def od_mm(self) -> float:
        """
        Return the outside diameter.

        Read from the database on first access and cached on this instance.

        :returns: Millimeters.
        :rtype: float
        """

        if self._stored_od_mm is DefaultStoredValue:
            self._stored_od_mm = self._table.select('od_mm', id=self._db_id)[0][0]

        return self._stored_od_mm

    @od_mm.setter
    @_check_types.do
    def od_mm(self, value: float) -> None:
        """
        Set the outside diameter.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'od_mm'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_od_mm = value
        self._table.update(self._db_id, od_mm=value)
        self._populate('od_mm')

    _stored_shielded: DefaultStoredValueType | bool = DefaultStoredValue

    @property
    @_check_types.do
    def shielded(self) -> bool:
        """
        Return whether the wire is shielded.

        Read from the database on first access and cached on this instance.

        :returns: The ``shielded`` column.
        :rtype: bool
        """

        if self._stored_shielded is DefaultStoredValue:
            self._stored_shielded = bool(self._table.select('shielded', id=self._db_id)[0][0])

        return self._stored_shielded

    @shielded.setter
    @_check_types.do
    def shielded(self, value: bool) -> None:
        """
        Set whether the wire is shielded.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'shielded'``.

        :param value: New value for the column.
        :type value: bool
        """

        self._stored_shielded = value
        self._table.update(self._db_id, shielded=int(value))
        self._populate('shielded')

    _stored_strands: DefaultStoredValueType | int = DefaultStoredValue

    @property
    @_check_types.do
    def strands(self) -> int:
        """
        Return the number of strands.

        Read from the database on first access and cached on this instance.

        :returns: The ``strands`` column.
        :rtype: int
        """

        if self._stored_strands is DefaultStoredValue:
            self._stored_strands = self._table.select('strands', id=self._db_id)[0][0]

        return self._stored_strands

    @strands.setter
    @_check_types.do
    def strands(self, value: int) -> None:
        """
        Set the number of strands.

        The conductor diameter, cross section and AWG fall back to strand based
        conversions when their own column is NULL, so their caches are dropped
        too. Writes the column and runs the callbacks bound to ``'strands'``.

        :param value: New value for the column.
        :type value: int
        """

        self._stored_strands = value

        # conductor_dia_mm/size_mm2/size_awg fall back to strand-based
        # conversions when their own DB column is NULL, so a strand count
        # change can change what those cached properties should resolve to.
        self._stored_conductor_dia_mm = DefaultStoredValue
        self._stored_size_mm2 = DefaultStoredValue
        self._stored_size_awg = DefaultStoredValue

        self._table.update(self._db_id, strands=value)
        self._populate('strands')

    _stored_tpi: DefaultStoredValueType | float = DefaultStoredValue

    @property
    @_check_types.do
    def tpi(self) -> float:
        """
        Return the twists (turns) per inch of the wire's conductors.

        Cached after the first read.

        :returns: Twists per inch. A lay length in mm is ``25.4 / tpi``.
        :rtype: float
        """

        if self._stored_tpi is DefaultStoredValue:
            self._stored_tpi = self._table.select('tpi', id=self._db_id)[0][0]

        return self._stored_tpi

    @tpi.setter
    @_check_types.do
    def tpi(self, value: float) -> None:
        """
        Set the twists (turns) per inch of the wire's conductors.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'tpi'``.

        :param value: Twists per inch.
        :type value: float
        """

        self._stored_tpi = value
        self._table.update(self._db_id, tpi=value)
        self._populate('tpi')

    _stored_num_conductors: DefaultStoredValueType | int = DefaultStoredValue

    @property
    @_check_types.do
    def num_conductors(self) -> int:
        """
        Return the number of conductors.

        Read from the database on first access and cached on this instance.

        :returns: The ``num_conductors`` column.
        :rtype: int
        """

        if self._stored_num_conductors is DefaultStoredValue:
            self._stored_num_conductors = self._table.select('num_conductors', id=self._db_id)[0][0]

        return self._stored_num_conductors

    @num_conductors.setter
    @_check_types.do
    def num_conductors(self, value: int) -> None:
        """
        Set the number of conductors.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'num_conductors'``.

        :param value: New value for the column.
        :type value: int
        """

        self._stored_num_conductors = value
        self._table.update(self._db_id, num_conductors=value)
        self._populate('num_conductors')

    _stored_core_material: _Union[DefaultStoredValueType, "_plating.Plating"] = DefaultStoredValue

    @property
    @_check_types.do
    def core_material(self) -> "_plating.Plating":
        """
        Return the core (conductor metal) plating.

        Cached after the first read.

        :returns: The plating row.
        :rtype: :class:`~harness_designer.database.global_db.plating.Plating`
        """

        if self._stored_core_material is DefaultStoredValue:
            self._stored_core_material = self._table.db.platings_table[self.core_material_id]

        return self._stored_core_material

    _stored_core_material_id: DefaultStoredValueType | bytes = DefaultStoredValue

    @property
    @_check_types.do
    def core_material_id(self) -> bytes:
        """
        Return the core material id.

        Read from the database on first access and cached on this instance.

        :returns: Row id in the ``platings`` table.
        :rtype: bytes
        """

        if self._stored_core_material_id is DefaultStoredValue:
            self._stored_core_material_id = self._table.select('core_material_id', id=self._db_id)[0][0]

        return self._stored_core_material_id

    @core_material_id.setter
    @_check_types.do
    def core_material_id(self, value: bytes) -> None:
        """
        Set the core material id.

        Writes the column, drops the cached core material and runs the callbacks
        bound to ``'core_material_id'``.

        :param value: New value for the column.
        :type value: bytes
        """

        self._stored_core_material_id = value
        self._stored_core_material = DefaultStoredValue

        self._table.update(self._db_id, core_material_id=value)
        self._populate('core_material_id')

    _stored_conductor_dia_mm: DefaultStoredValueType | float = DefaultStoredValue

    @property
    @_check_types.do
    def conductor_dia_mm(self) -> float:
        """
        Return the conductor diameter in mm.

        The ``wire_size_dia`` column; when NULL it is worked out from the AWG
        size and the strand count. Cached.

        :returns: Millimeters.
        :rtype: float
        """

        if self._stored_conductor_dia_mm is DefaultStoredValue:
            mm = self._table.select('wire_size_dia', id=self._db_id)[0][0]

            if mm is None:
                mm = _utils.d_in_to_d_mm(self.conductor_dia_in, self.strands)

            self._stored_conductor_dia_mm = mm

        return self._stored_conductor_dia_mm

    @conductor_dia_mm.setter
    @_check_types.do
    def conductor_dia_mm(self, value: float) -> None:
        """
        Set the conductor diameter in mm.

        Also writes the AWG and cross section columns converted from this
        diameter, drops their caches and runs the callbacks bound to
        ``'conductor_dia_mm'``.

        :param value: Millimeters.
        :type value: float
        """

        self._stored_conductor_dia_mm = value
        self._stored_size_awg = DefaultStoredValue
        self._stored_size_mm2 = DefaultStoredValue

        self._table.update(self._db_id, wire_size_dia=value)
        self._table.update(self._db_id, wire_size_awg=_utils.d_mm_to_awg(value, self.strands))
        self._table.update(self._db_id, wire_size_cross=_utils.d_mm_to_mm2(value, self.strands))

        self._populate('conductor_dia_mm')

    @property
    @_check_types.do
    def conductor_dia_in(self) -> float:
        """
        Return the conductor diameter in inches.

        Worked out from :attr:`size_awg` and the strand count.

        :returns: Inches.
        :rtype: float
        """

        return _utils.awg_to_d_in(self.size_awg, self.strands)

    @conductor_dia_in.setter
    @_check_types.do
    def conductor_dia_in(self, value: float) -> None:
        """
        Set the conductor diameter in inches.

        Stored through :attr:`conductor_dia_mm`.

        :param value: Inches.
        :type value: float
        """

        self.conductor_dia_mm = value * 25.4

    _stored_size_mm2: DefaultStoredValueType | float = DefaultStoredValue

    @property
    @_check_types.do
    def size_mm2(self) -> float:
        """
        Return the conductor cross section in mm².

        The ``wire_size_cross`` column; when NULL it is converted from the AWG
        size, or from the diameter. Cached.

        :returns: Cross section in mm².
        :rtype: float

        :raises RuntimeError: There is no AWG size and no diameter to convert
                              from.
        """

        if self._stored_size_mm2 is DefaultStoredValue:
            mm2 = self._table.select('wire_size_cross', id=self._db_id)[0][0]

            if mm2 is None:
                awg = self.size_awg

                if awg is None:
                    mm = self.conductor_dia_mm

                    if mm is None:
                        raise RuntimeError('sanity check')

                    mm2 = _utils.d_mm_to_mm2(mm, self.strands)
                else:
                    mm2 = _utils.awg_to_mm2(awg, self.strands)

            self._stored_size_mm2 = mm2

        return self._stored_size_mm2

    @size_mm2.setter
    @_check_types.do
    def size_mm2(self, value: float) -> None:
        """
        Set the conductor cross section in mm².

        Also writes the AWG and diameter columns converted from this area, drops
        their caches and runs the callbacks bound to ``'size_mm2'``.

        :param value: Cross section in mm².
        :type value: float
        """

        self._stored_size_mm2 = value
        self._stored_size_awg = DefaultStoredValue
        self._stored_conductor_dia_mm = DefaultStoredValue

        self._table.update(self._db_id, wire_size_cross=value)
        self._table.update(self._db_id, wire_size_awg=_utils.mm2_to_awg(value, self.strands))
        self._table.update(self._db_id, wire_size_dia=_utils.mm2_to_d_mm(value, self.strands))
        self._populate('size_mm2')

    _stored_size_awg: DefaultStoredValueType | int = DefaultStoredValue

    @property
    @_check_types.do
    def size_awg(self) -> int:
        """
        Return the conductor size in AWG.

        The ``wire_size_awg`` column; when NULL it is converted from the cross
        section, or from the diameter. Cached.

        :returns: AWG gauge.
        :rtype: int

        :raises RuntimeError: There is no cross section and no diameter to
                              convert from.
        """

        if self._stored_size_awg is DefaultStoredValue:
            awg = self._table.select('wire_size_awg', id=self._db_id)[0][0]

            if awg is None:
                mm2 = self.size_mm2

                if mm2 is None:
                    mm = self.conductor_dia_mm

                    if mm is None:
                        raise RuntimeError('sanity check')

                    awg = _utils.d_mm_to_awg(mm, self.strands)
                else:
                    awg = _utils.mm2_to_awg(mm2, self.strands)

            self._stored_size_awg = awg

        return self._stored_size_awg

    @size_awg.setter
    @_check_types.do
    def size_awg(self, value: int) -> None:
        """
        Set the conductor size in AWG.

        Also writes the diameter and cross section columns converted from this
        gauge, drops their caches and runs the callbacks bound to ``'size_awg'``.

        :param value: AWG gauge.
        :type value: int
        """

        self._stored_size_awg = value
        self._stored_size_mm2 = DefaultStoredValue
        self._stored_conductor_dia_mm = DefaultStoredValue

        self._table.update(self._db_id, wire_size_awg=value)
        self._table.update(self._db_id, wire_size_dia=_utils.awg_to_d_mm(value, self.strands))
        self._table.update(self._db_id, wire_size_cross=_utils.awg_to_mm2(value, self.strands))
        self._populate('size_awg')

    @property
    @_check_types.do
    def size_in2(self) -> float:
        """
        Return the conductor cross section in in².

        Worked out from :attr:`size_mm2`.

        :returns: Square inches.
        :rtype: float
        """

        return _utils.mm2_to_in2(self.size_mm2, self.strands)

    @size_in2.setter
    @_check_types.do
    def size_in2(self, value: float) -> None:
        """
        Set the conductor cross section in in².

        Stored through :attr:`size_mm2`.

        :param value: Square inches.
        :type value: float
        """

        self.size_mm2 = _utils.in2_to_mm2(value, self.strands)

    @property
    @_check_types.do
    def in2_symbol(self) -> str:
        """
        Return the unit symbol for square inches.

        :returns: ``'in²'``.
        :rtype: str
        """

        return 'in²'

    @property
    @_check_types.do
    def mm2_symbol(self) -> str:
        """
        Return the unit symbol for square millimeters.

        :returns: ``'mm²'``.
        :rtype: str
        """

        return 'mm²'

    _stored_stripe_color: _Union[DefaultStoredValueType, "_color.Color", None] = DefaultStoredValue

    @property
    @_check_types.do
    def stripe_color(self) -> _Union["_color.Color", None]:
        """
        Return the stripe color.

        Cached after the first read.

        :returns: The color row, or ``None`` when the stripe is "no color".
        :rtype: :class:`~harness_designer.database.global_db.color.Color` | None
        """

        if self._stored_stripe_color is DefaultStoredValue:
            stripe_color_id = self.stripe_color_id

            if stripe_color_id == _id_generator.NO_COLOR_UUID.bytes:
                self._stored_stripe_color = None
            else:
                self._stored_stripe_color = self._table.db.colors_table[stripe_color_id]

        return self._stored_stripe_color

    _stored_stripe_color_id: bytes | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def stripe_color_id(self) -> bytes | None:
        """
        Return the stripe color id.

        Cached after the first read.

        :returns: The ``stripe_color_id`` column.
        :rtype: bytes | None
        """

        if self._stored_stripe_color_id is DefaultStoredValue:
            self._stored_stripe_color_id = self._table.select('stripe_color_id', id=self._db_id)[0][0]

        return self._stored_stripe_color_id

    @stripe_color_id.setter
    @_check_types.do
    def stripe_color_id(self, value: bytes | None) -> None:
        """
        Set the stripe color id.

        Writes the column, drops the cached color and runs the callbacks bound
        to ``'stripe_color_id'``.

        :param value: Row id in the ``colors`` table.
        :type value: bytes | None
        """

        self._stored_stripe_color_id = value
        self._stored_stripe_color = DefaultStoredValue

        self._table.update(self._db_id, stripe_color_id=value)
        self._populate('stripe_color_id')


@_check_types.do
def _stripe_color_of(db_obj: "Wire") -> _Union["_color.Color", None]:
    """
    Return the stripe color of a wire.

    Hooks a color or plating control to a column other than its default one.

    :param db_obj: The row being edited.
    :type db_obj: :class:`Wire`

    :returns: The color row, or ``None``.
    :rtype: :class:`~harness_designer.database.global_db.color.Color` | None
    """

    return db_obj.stripe_color


@_check_types.do
def _set_stripe_color_id(db_obj: "Wire", db_id: bytes | None) -> None:
    """
    Set the stripe color of a wire.

    Hooks a color or plating control to a column other than its default one.

    :param db_obj: The row being edited.
    :type db_obj: :class:`Wire`

    :param db_id: Row id chosen in the control.
    :type db_id: bytes | None
    """

    db_obj.stripe_color_id = db_id


@_check_types.do
def _core_material_of(db_obj: "Wire") -> "_plating.Plating":
    """
    Return the core plating of a wire.

    Hooks a color or plating control to a column other than its default one.

    :param db_obj: The row being edited.
    :type db_obj: :class:`Wire`

    :returns: The plating row.
    :rtype: :class:`~harness_designer.database.global_db.plating.Plating`
    """

    return db_obj.core_material


@_check_types.do
def _set_core_material_id(db_obj: "Wire", db_id: bytes) -> None:
    """
    Set the core plating of a wire.

    Hooks a color or plating control to a column other than its default one.

    :param db_obj: The row being edited.
    :type db_obj: :class:`Wire`

    :param db_id: Row id chosen in the control.
    :type db_id: bytes
    """

    db_obj.core_material_id = db_id


@_check_types.do
def _conductor_stripe_color_of(conductor: "_wire_conductor.WireConductor") -> "_color.Color":
    """
    Return the stripe color of a conductor as a color row.

    "No color" is a row of its own in the ``colors`` table, so there is
    always one.

    :param conductor: The conductor being edited.
    :type conductor: :class:`~harness_designer.database.global_db.wire_conductor.WireConductor`

    :returns: The color row.
    :rtype: :class:`~harness_designer.database.global_db.color.Color`
    """

    return conductor.table.db.colors_table[conductor.stripe_color_id]


@_check_types.do
def _set_conductor_stripe_color_id(conductor: "_wire_conductor.WireConductor", db_id: bytes) -> None:
    """
    Set the stripe color of a conductor.

    Hooks a color or plating control to a column other than its default one.

    :param conductor: The row being edited.
    :type conductor: :class:`~harness_designer.database.global_db.wire_conductor.WireConductor`

    :param db_id: Row id chosen in the control.
    :type db_id: bytes
    """

    conductor.stripe_color_id = db_id


@_check_types.do
def _conductor_core_material_of(conductor: "_wire_conductor.WireConductor") -> "_plating.Plating":
    """
    Return the core plating of a conductor.

    Hooks a color or plating control to a column other than its default one.

    :param conductor: The row being edited.
    :type conductor: :class:`~harness_designer.database.global_db.wire_conductor.WireConductor`

    :returns: The plating row.
    :rtype: :class:`~harness_designer.database.global_db.plating.Plating`
    """

    return conductor.core_material


@_check_types.do
def _set_conductor_core_material_id(conductor: "_wire_conductor.WireConductor", db_id: bytes) -> None:
    """
    Set the core plating of a conductor.

    Hooks a color or plating control to a column other than its default one.

    :param conductor: The row being edited.
    :type conductor: :class:`~harness_designer.database.global_db.wire_conductor.WireConductor`

    :param db_id: Row id chosen in the control.
    :type db_id: bytes
    """

    conductor.core_material_id = db_id


class WireConductorControl(_prop_ctrls.Category):
    """
    Property editor for one conductor of a multi-conductor wire.

    One ``wire_conductors`` row: color, stripe color, the insulation and the
    metal, the size, strands, outside diameter and resistance. It edits the
    catalog row, so a change is made to the part itself and shows in every
    placed cable of it (``Project.reload_cable_looks`` redraws them).
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the property fields and connect their signals.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: "_wire_conductor.WireConductor | None" = None

        super().__init__(parent, 'Conductor')

        self.place_ctrl = _prop_ctrls.StringProperty(self, 'Place in Cable', read_only=True)

        self.color_ctrl = ColorControl(self)
        self.color_ctrl.SetLabel('Primary')

        self.stripe_color_ctrl = ColorControl(self)
        self.stripe_color_ctrl.SetLabel('Stripe')
        self.stripe_color_ctrl.SetTarget(_conductor_stripe_color_of, _set_conductor_stripe_color_id)

        self.material_ctrl = MaterialControl(self)
        self.material_ctrl.SetLabel('Insulation')

        self.core_material_ctrl = PlatingControl(self)
        self.core_material_ctrl.SetLabel('Core')
        self.core_material_ctrl.SetTarget(_conductor_core_material_of, _set_conductor_core_material_id)

        self.conductor_dia_mm_ctrl = _prop_ctrls.FloatProperty(
            self, 'Conductor Diameter', min_value=0.0, max_value=60.0, increment=0.01, units='mm')
        self.size_mm2_ctrl = _prop_ctrls.FloatProperty(
            self, 'Conductor Cross Section', min_value=0.00, max_value=99.9999, increment=0.0001, units='mm²')
        self.size_awg_ctrl = _prop_ctrls.IntProperty(
            self, 'Conductor Size', min_value=-4, max_value=40, units='awg')
        self.strands_ctrl = _prop_ctrls.IntProperty(self, 'Strand Count', min_value=0, max_value=5000)
        self.od_mm_ctrl = _prop_ctrls.FloatProperty(
            self, 'Outside Diameter', min_value=0.0, max_value=99.9999, increment=0.0001, units='mm')
        self.resistance_1km_ctrl = _prop_ctrls.FloatProperty(
            self, 'Resistance', min_value=0.0, max_value=99999.99, increment=0.01, units='Ω/km')

        for ctrl in (self.place_ctrl, self.color_ctrl, self.stripe_color_ctrl, self.material_ctrl, self.core_material_ctrl,
                     self.conductor_dia_mm_ctrl, self.size_mm2_ctrl, self.size_awg_ctrl, self.strands_ctrl,
                     self.od_mm_ctrl, self.resistance_1km_ctrl):
            self.addWidget(ctrl)

        # the colour controls write the row themselves; these only redraw what uses the part afterwards
        self.color_ctrl.propertyChanged.connect(self._changed)
        self.stripe_color_ctrl.propertyChanged.connect(self._changed)

        self.conductor_dia_mm_ctrl.propertyChanged.connect(self._on_dia)
        self.size_mm2_ctrl.propertyChanged.connect(self._on_mm2)
        self.size_awg_ctrl.propertyChanged.connect(self._on_awg)
        self.strands_ctrl.propertyChanged.connect(self._on_strands)
        self.od_mm_ctrl.propertyChanged.connect(self._on_od)
        self.resistance_1km_ctrl.propertyChanged.connect(self._on_resistance)

    @_check_types.do
    def set_obj(self, db_obj: "_wire_conductor.WireConductor | None") -> None:
        """
        Show one conductor in the control.

        :param db_obj: The conductor's catalog row; ``None`` clears the control.
        :type db_obj: :class:`~harness_designer.database.global_db.wire_conductor.WireConductor`
                      | None
        """

        self.db_obj = db_obj

        self.color_ctrl.set_obj(db_obj)
        self.stripe_color_ctrl.set_obj(db_obj)
        self.material_ctrl.set_obj(db_obj)
        self.core_material_ctrl.set_obj(db_obj)
        self._show_size()

        self.place_ctrl.SetValue('' if db_obj is None else str(db_obj.idx + 1))

    @_check_types.do
    def _show_size(self) -> None:
        """
        Fill the size fields from the conductor.

        With no conductor they are zeroed and disabled.
        """

        controls = (self.conductor_dia_mm_ctrl, self.size_mm2_ctrl, self.size_awg_ctrl, self.strands_ctrl, self.od_mm_ctrl,
                    self.resistance_1km_ctrl)
        row = self.db_obj

        if row is None:
            self.conductor_dia_mm_ctrl.SetValue(0.0)
            self.size_mm2_ctrl.SetValue(0.0)
            self.size_awg_ctrl.SetValue(0)
            self.strands_ctrl.SetValue(0)
            self.od_mm_ctrl.SetValue(0.0)
            self.resistance_1km_ctrl.SetValue(0.0)

            for ctrl in controls:
                ctrl.setEnabled(False)

            return

        awg = row.size_awg

        self.conductor_dia_mm_ctrl.SetValue(row.conductor_dia_mm)
        self.size_mm2_ctrl.SetValue(row.size_mm2)
        self.size_awg_ctrl.SetValue(0 if awg is None else int(awg))
        self.strands_ctrl.SetValue(row.strands)
        self.od_mm_ctrl.SetValue(row.stored_od_mm)
        self.resistance_1km_ctrl.SetValue(row.resistance_1km)

        for ctrl in controls:
            ctrl.setEnabled(True)

    @_check_types.do
    def _changed(self, *_) -> None:
        """
        Redraw every placed cable of the part.

        The colors and sizes drawn are those of the catalog, so this runs after
        an edit. Does nothing without a conductor or an open project.

        :param _: Ignored; receives the arguments of the signal when used as a
                  slot.
        """

        row = self.db_obj

        if row is None:
            return

        mainframe = row.table.db.mainframe
        project = getattr(mainframe, 'project', None)

        if project is not None:
            project.reload_cable_looks(row.wire_id)

    @_check_types.do
    def _on_dia(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the conductor diameter entered in the editor.

        The other size fields are refreshed and the placed cables redrawn.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        if self.db_obj is not None:
            self.db_obj.conductor_dia_mm = evt.GetValue()
            self._show_size()
            self._changed()

    @_check_types.do
    def _on_mm2(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the cross section entered in the editor.

        The other size fields are refreshed and the placed cables redrawn.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        if self.db_obj is not None:
            self.db_obj.size_mm2 = evt.GetValue()
            self._show_size()
            self._changed()

    @_check_types.do
    def _on_awg(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the AWG size entered in the editor.

        The other size fields are refreshed and the placed cables redrawn.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        if self.db_obj is not None:
            self.db_obj.size_awg = int(evt.GetValue())
            self._show_size()
            self._changed()

    @_check_types.do
    def _on_strands(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the strand count entered in the editor.

        The other size fields are refreshed and the placed cables redrawn.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        if self.db_obj is not None:
            self.db_obj.strands = int(evt.GetValue())
            self._show_size()
            self._changed()

    @_check_types.do
    def _on_od(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the outside diameter entered in the editor.

        The placed cables are redrawn.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        if self.db_obj is not None:
            self.db_obj.od_mm = evt.GetValue()
            self._changed()

    @_check_types.do
    def _on_resistance(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the resistance entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        if self.db_obj is not None:
            self.db_obj.resistance_1km = evt.GetValue()


class WireConductorsControl(QtWidgets.QTabWidget):
    """
    Notebook with one tab per conductor of a multi-conductor wire.

    Each tab is a :class:`WireConductorControl`.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Create the empty notebook.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        super().__init__(parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        # the controls are made as they are first needed and kept: a wire has as many tabs as it has conductors
        self._controls: list[WireConductorControl] = []

    @_check_types.do
    def set_obj(self, db_obj: "Wire | None") -> None:
        """
        Show the conductors of a wire.

        The conductor editors are created as they are first needed and then
        reused.

        :param db_obj: The wire; a wire with no conductors, or ``None``, clears
                       the notebook.
        :type db_obj: :class:`Wire` | None
        """

        conductors = () if db_obj is None else db_obj.conductors

        self.clear()

        for control in self._controls:
            control.set_obj(None)

        for i, conductor in enumerate(conductors):
            if i >= len(self._controls):
                self._controls.append(WireConductorControl(self))

            control = self._controls[i]
            control.set_obj(conductor)
            self.addTab(control, f'Conductor {conductor.idx + 1}')


class WireControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Property editor for a :class:`Wire`.

    A tab widget with one page per group of wire properties. A page is
    filled in the first time it is shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`),
    so only the visible tab queries the database.

    A Conductors page is shown only for a wire that has ``wire_conductors``
    rows.
    """

    @_check_types.do
    def set_obj(self, db_obj: Wire | None) -> None:
        """
        Show a wire in the control.

        Only the current tab is loaded now. The Conductors tab is made visible
        only when the wire has conductors of its own.

        :param db_obj: The wire to edit.
        :type db_obj: :class:`Wire` | None
        """

        self._lazy_set_obj(db_obj)

        # the Conductors tab is there only for a wire that has conductors of its own
        self.setTabVisible(self.indexOf(self._conductors_page), db_obj is not None and len(db_obj.conductors) > 0)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill one tab page with the current part.

        :param index: Index of the tab.
        :type index: int
        """

        page = self.widget(index)
        if page is self._conductors_page:
            self.conductors_ctrl.set_obj(self.db_obj)
        elif page is self._general_page:
            self.part_number_ctrl.set_obj(self.db_obj)
            self.description_ctrl.set_obj(self.db_obj)
            self.wire_type_ctrl.set_obj(self.db_obj)
            if self.db_obj is None:
                self.tpi_ctrl.SetValue(0.0)
                self.weight_1km_ctrl.SetValue(0.0)
                self.volts_ctrl.SetValue(0.0)
                self.resistance_1km_ctrl.SetValue(0.0)
                self.num_conductors_ctrl.SetValue(1)
                self.shielded_ctrl.SetValue(False)
                self.tpi_ctrl.setEnabled(False)
                self.weight_1km_ctrl.setEnabled(False)
                self.volts_ctrl.setEnabled(False)
                self.resistance_1km_ctrl.setEnabled(False)
                self.num_conductors_ctrl.setEnabled(False)
                self.shielded_ctrl.setEnabled(False)
            else:
                self.tpi_ctrl.SetValue(self.db_obj.tpi)
                self.weight_1km_ctrl.SetValue(self.db_obj.weight_1km)
                self.volts_ctrl.SetValue(self.db_obj.volts)
                self.resistance_1km_ctrl.SetValue(self.db_obj.resistance_1km)
                self.num_conductors_ctrl.SetValue(self.db_obj.num_conductors)
                self.shielded_ctrl.SetValue(self.db_obj.shielded)
                self.tpi_ctrl.setEnabled(True)
                self.weight_1km_ctrl.setEnabled(True)
                self.volts_ctrl.setEnabled(True)
                self.resistance_1km_ctrl.setEnabled(True)
                self.num_conductors_ctrl.setEnabled(True)
                self.shielded_ctrl.setEnabled(True)
        elif page is self.mfg_page:
            self.mfg_page.set_obj(self.db_obj)
        elif page is self.family_page:
            self.family_page.set_obj(self.db_obj)
        elif page is self.series_page:
            self.series_page.set_obj(self.db_obj)
        elif page is self.temperature_page:
            self.temperature_page.set_obj(self.db_obj)
        elif page is self.resources_page:
            self.resources_page.set_obj(self.db_obj)
        elif page is self._size_page:
            if self.db_obj is None:
                self.conductor_dia_mm_ctrl.SetValue(0.05)
                self.size_mm2_ctrl.SetValue(0.05)
                self.size_awg_ctrl.SetValue(30.0)
                self.od_mm_ctrl.SetValue(0.05)
                self.conductor_dia_mm_ctrl.setEnabled(False)
                self.size_mm2_ctrl.setEnabled(False)
                self.size_awg_ctrl.setEnabled(False)
                self.od_mm_ctrl.setEnabled(False)
            else:
                self.conductor_dia_mm_ctrl.SetValue(self.db_obj.conductor_dia_mm)
                self.size_mm2_ctrl.SetValue(self.db_obj.size_mm2)
                self.size_awg_ctrl.SetValue(self.db_obj.size_awg)
                self.od_mm_ctrl.SetValue(self.db_obj.od_mm)
                self.conductor_dia_mm_ctrl.setEnabled(True)
                self.size_mm2_ctrl.setEnabled(True)
                self.size_awg_ctrl.setEnabled(True)
                self.od_mm_ctrl.setEnabled(True)
        elif page is self._color_page:
            self.color_ctrl.set_obj(self.db_obj)
            self.stripe_color_ctrl.set_obj(self.db_obj)
        elif page is self._materials_page:
            self.material_ctrl.set_obj(self.db_obj)
            self.core_material_ctrl.set_obj(self.db_obj)
        self._tab_loaded[index] = True

    @_check_types.do
    def _on_tpi(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the twists per inch entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.tpi = value

    @_check_types.do
    def _on_weight_1km(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the weight per kilometer entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.weight_1km = value

    @_check_types.do
    def _on_volts(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the voltage rating entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.volts = value

    @_check_types.do
    def _on_resistance_1km(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the resistance per kilometer entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.resistance_1km = value

    @_check_types.do
    def _on_num_conductors(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the conductor count entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.num_conductors = value

    @_check_types.do
    def _on_strands(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the strand count entered in the editor.

        The AWG size shown is written again afterwards, which recalculates the
        cross section and diameter for the new strand count.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        awg = self.size_awg_ctrl.GetValue()
        self.db_obj.strands = value
        self.db_obj.size_awg = awg

        self.size_mm2_ctrl.SetValue(self.db_obj.size_mm2)
        self.conductor_dia_mm_ctrl.SetValue(self.db_obj.conductor_dia_mm)

    @_check_types.do
    def _on_shielded(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the shielded flag entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.shielded = value

    @_check_types.do
    def _on_conductor_dia_mm(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the conductor diameter entered in the editor.

        The other two size fields are refreshed to match.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.conductor_dia_mm = value
        self.size_mm2_ctrl.SetValue(self.db_obj.size_mm2)
        self.size_awg_ctrl.SetValue(self.db_obj.size_awg)

    @_check_types.do
    def _on_size_mm2(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the cross section entered in the editor.

        The other two size fields are refreshed to match.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.size_mm2 = value

        self.conductor_dia_mm_ctrl.SetValue(self.db_obj.conductor_dia_mm)
        self.size_awg_ctrl.SetValue(self.db_obj.size_awg)

    @_check_types.do
    def _on_size_awg(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the AWG size entered in the editor.

        The other two size fields are refreshed to match.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.size_awg = value
        self.conductor_dia_mm_ctrl.SetValue(self.db_obj.conductor_dia_mm)
        self.size_mm2_ctrl.SetValue(self.db_obj.size_mm2)

    @_check_types.do
    def _on_od_mm(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the outside diameter entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.od_mm = value

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the tab pages and connect their signals.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Wire | None = None

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')

        self.part_number_ctrl = PartNumberControl(general_page)
        self.description_ctrl = DescriptionControl(general_page)
        self.wire_type_ctrl = WireTypeControl(general_page)

        self.tpi_ctrl = _prop_ctrls.FloatProperty(
            general_page, 'Twists per Inch',
            min_value=0.00, max_value=5.0, increment=0.5, units='tpi')

        self.weight_1km_ctrl = _prop_ctrls.FloatProperty(
            general_page, 'Weight',
            min_value=0.0, max_value=500.0, increment=0.01, units='g/km')

        self.volts_ctrl = _prop_ctrls.FloatProperty(
            general_page, 'Volts',
            min_value=0.00, max_value=44000.00, increment=0.1, units='V')

        self.resistance_1km_ctrl = _prop_ctrls.FloatProperty(
            general_page, 'Resistance',
            min_value=0.0, max_value=99999.99, increment=0.01, units='Ω/km')

        self.num_conductors_ctrl = _prop_ctrls.IntProperty(
            general_page, 'Conductor Count', min_value=1, max_value=10)

        self.strands_ctrl = _prop_ctrls.IntProperty(
            general_page, 'Strand Count', min_value=0, max_value=5000)

        self.shielded_ctrl = _prop_ctrls.BoolProperty(
            general_page, 'Shielded')

        general_page.addWidget(self.part_number_ctrl)
        general_page.addWidget(self.description_ctrl)
        general_page.addWidget(self.wire_type_ctrl)
        general_page.addWidget(self.tpi_ctrl)
        general_page.addWidget(self.weight_1km_ctrl)
        general_page.addWidget(self.volts_ctrl)
        general_page.addWidget(self.resistance_1km_ctrl)
        general_page.addWidget(self.num_conductors_ctrl)
        general_page.addWidget(self.strands_ctrl)
        general_page.addWidget(self.shielded_ctrl)

        self._color_page = color_page = _prop_ctrls.Category(self, 'Color')
        self.color_ctrl = ColorControl(color_page)
        self.color_ctrl.SetLabel('Primary')

        self.stripe_color_ctrl = ColorControl(color_page)
        self.stripe_color_ctrl.SetLabel('Stripe')
        self.stripe_color_ctrl.SetTarget(_stripe_color_of, _set_stripe_color_id)

        color_page.addWidget(self.color_ctrl)
        color_page.addWidget(self.stripe_color_ctrl)

        self.mfg_page = ManufacturerControl(self)
        self.family_page = FamilyControl(self)
        self.series_page = SeriesControl(self)
        self.temperature_page = TemperatureControl(self)

        self.resources_page = ResourcesControl(self)

        self._materials_page = materials_page = _prop_ctrls.Category(self, 'Materials')
        self.material_ctrl = MaterialControl(materials_page)
        self.material_ctrl.SetLabel('Jacket')

        self.core_material_ctrl = PlatingControl(materials_page)
        self.core_material_ctrl.SetLabel('Core')
        self.core_material_ctrl.SetTarget(_core_material_of, _set_core_material_id)

        materials_page.addWidget(self.material_ctrl)
        materials_page.addWidget(self.core_material_ctrl)

        self._size_page = size_page = _prop_ctrls.Category(self, 'Size')

        self.conductor_dia_mm_ctrl = _prop_ctrls.FloatProperty(
            size_page, 'Conductor Diameter',
            min_value=0.05, max_value=60.0, increment=0.01, units='mm')

        self.size_mm2_ctrl = _prop_ctrls.FloatProperty(
            size_page, 'Conductor Cross Section',
            min_value=0.00, max_value=99.9999, increment=0.0001, units='mm²')

        self.size_awg_ctrl = _prop_ctrls.IntProperty(
            size_page, 'Conductor Size', min_value=-4,
            max_value=30, units='awg')

        self.od_mm_ctrl = _prop_ctrls.FloatProperty(
            size_page, 'Outside Diameter',
            min_value=0.0, max_value=99.9999, increment=0.0001, units='mm')

        size_page.addWidget(self.conductor_dia_mm_ctrl)
        size_page.addWidget(self.size_mm2_ctrl)
        size_page.addWidget(self.size_awg_ctrl)
        size_page.addWidget(self.od_mm_ctrl)

        self.tpi_ctrl.propertyChanged.connect(self._on_tpi)
        self.weight_1km_ctrl.propertyChanged.connect(self._on_weight_1km)
        self.volts_ctrl.propertyChanged.connect(self._on_volts)
        self.resistance_1km_ctrl.propertyChanged.connect(self._on_resistance_1km)
        self.num_conductors_ctrl.propertyChanged.connect(self._on_num_conductors)
        self.strands_ctrl.propertyChanged.connect(self._on_strands)
        self.shielded_ctrl.propertyChanged.connect(self._on_shielded)
        self.conductor_dia_mm_ctrl.propertyChanged.connect(self._on_conductor_dia_mm)
        self.size_mm2_ctrl.propertyChanged.connect(self._on_size_mm2)
        self.size_awg_ctrl.propertyChanged.connect(self._on_size_awg)
        self.od_mm_ctrl.propertyChanged.connect(self._on_od_mm)

        for page in (
            general_page,
            self.mfg_page,
            self.family_page,
            self.series_page,
            self.temperature_page,
            self.resources_page,
            size_page,
            color_page,
            materials_page
        ):
            self.addTab(page, page.GetLabel())

        self._conductors_page = conductors_page = _prop_ctrls.Category(self, 'Conductors')
        self.conductors_ctrl = WireConductorsControl(conductors_page)
        conductors_page.addWidget(self.conductors_ctrl)

        self.addTab(conductors_page, conductors_page.GetLabel())
        self.setTabVisible(self.indexOf(conductors_page), False)

        self._init_lazy_tabs()
