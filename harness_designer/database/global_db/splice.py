# © 2025-2026 Kevin G. Schlosser

"""
Catalog table of splices and solder sleeves.

The ``splices`` table, the :class:`Splice` row wrapper and
:class:`SpliceControl`, the property editor for a splice. Solder sleeves,
the shield terminators of shielded cables, are splices too (see
``SHIELD_SLEEVE_DESIGN.md``).
"""

from typing import TYPE_CHECKING, Iterable as _Iterable, Union as _Union

from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import (
    DeratingMixin,
    PartNumberMixin, PartNumberControl,
    DescriptionMixin, DescriptionControl,
    ManufacturerMixin, ManufacturerControl,
    FamilyMixin, FamilyControl,
    SeriesMixin, SeriesControl,
    MaterialMixin, MaterialControl,
    ColorMixin, ColorControl,
    PlatingMixin, PlatingControl,
    ResourceMixin, ResourcesControl,
    Model3DMixin, Model3DControl,
    WeightMixin, WeightControl,
    WireSizeMixin, WireSizeControl,
    TemperatureMixin, TemperatureControl,
    DimensionMixin, DimensionControl
)
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import splice_types as _splice_types
    from ... import splash_screen as _splash_screen
    from ...ui.prop_ctrls import events as _prop_events


class SplicesTable(TableBase):
    """
    Table of the ``splices`` rows.
    """

    __table_name__ = 'splices'

    _control: "SpliceControl" = None

    @property
    @_check_types.do
    def control(self) -> "SpliceControl":
        """
        Return the property editor of this table.

        Created, hidden, with the main window as its parent on first access.

        :returns: The one editor shared by all rows of the table.
        :rtype: :class:`SpliceControl`
        """

        if self._control is None:
            self._control = SpliceControl(self.db.mainframe)
            self._control.hide()
        return self._control

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``splices`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        from ..create_database import splices

        return splices.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``splices`` table from its schema definition.

        :param splash: Start-up splash screen; not used.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import splices

        splices.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``splices`` table is missing.
        """

        from ..create_database import splices

        splices.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Splice"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`Splice` per row.
        :rtype: Iterable[:class:`Splice`]
        """

        for db_id in TableBase.__iter__(self):
            yield Splice(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Splice":
        """
        Return the :class:`Splice` with the given row id or name.

        An id whose row wrapper is already alive is answered without querying
        the database.

        The part's whole derating table is read along with the part.

        :param item: Row id, or the value of the ``name`` column.
        :type item: int | bytes | str

        :returns: The row wrapper (one shared instance per row).
        :rtype: :class:`Splice`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a string that matches no ``name``.
        """

        if isinstance(item, (int, bytes)):
            if item in Splice or item in self:
                splice = Splice(self, item)
            else:
                raise IndexError(str(item))

        else:
            db_id = self.select('id', name=item)
            if not db_id:
                raise KeyError(item)

            splice = Splice(self, db_id[0][0])

        # the part's whole derating table is read now, with the part
        splice.load_deratings()

        return splice

    @_check_types.do
    def insert(self, part_number: str, description: str, mfg_id: bytes, family_id: bytes,
               series_id: bytes, material_id: bytes, color_id: bytes, plating_id: bytes,
               type_id: bytes, min_dia: float, max_dia: float, resistance: float,
               length: float, weight: float) -> "Splice":
        """
        Add a splice.

        :param part_number: Part number.
        :type part_number: str

        :param description: Free text description.
        :type description: str

        :param mfg_id: Manufacturer row id.
        :type mfg_id: bytes

        :param family_id: Family row id.
        :type family_id: bytes

        :param series_id: Series row id.
        :type series_id: bytes

        :param material_id: Material row id.
        :type material_id: bytes

        :param color_id: Color row id.
        :type color_id: bytes

        :param plating_id: Plating row id.
        :type plating_id: bytes

        :param type_id: Splice type row id.
        :type type_id: bytes

        :param min_dia: Smallest diameter in millimeters.
        :type min_dia: float

        :param max_dia: Largest diameter in millimeters.
        :type max_dia: float

        :param resistance: Resistance in ohms.
        :type resistance: float

        :param length: Length in millimeters.
        :type length: float

        :param weight: Weight in grams.
        :type weight: float

        :returns: The new row.
        :rtype: :class:`Splice`
        """

        db_id = TableBase.insert(self, part_number=part_number, description=description,
                                 mfg_id=mfg_id, family_id=family_id, series_id=series_id,
                                 material_id=material_id, color_id=color_id, plating_id=plating_id,
                                 type_id=type_id, min_dia=min_dia, max_dia=max_dia,
                                 resistance=resistance, length=length, weight=weight)

        return Splice(self, db_id)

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
                'label': 'Material',
                'type': [int, str],
                'search_params': ['material_id', 'materials', 'name']
            },
            6: {
                'label': 'Plating',
                'type': [int, str],
                'search_params': ['plating_id', 'platings', 'symbol']
            },
            7: {
                'label': 'Color',
                'type': [int, str],
                'search_params': ['color_id', 'colors', 'name']
            },
            8: {
                'label': 'Type',
                'type': [int, str],
                'search_params': ['type_id', 'splice_types', 'name']
            },
            9: {
                'label': 'Diameter (Min)(mm)',
                'type': [float],
                'search_params': ['min_dia']
            },
            10: {
                'label': 'Diameter (Max)(mm)',
                'type': [float],
                'search_params': ['max_dia']
            },
            11: {
                'label': 'Resistance (ohms)',
                'type': [float],
                'search_params': ['resistance']
            },
            12: {
                'label': 'Length (mm)',
                'type': [float],
                'search_params': ['length']
            },
            13: {
                'label': 'Weight (g)',
                'type': [float],
                'search_params': ['weight']
            }
        }

        return ret


class Splice(EntryBase, PartNumberMixin, DescriptionMixin, ManufacturerMixin,
             FamilyMixin, SeriesMixin, MaterialMixin, ColorMixin, PlatingMixin,
             ResourceMixin, Model3DMixin, WeightMixin, TemperatureMixin,
             DimensionMixin, WireSizeMixin, DeratingMixin):
    """
    One row of the ``splices`` table.

    Most properties come from the mixins. This class adds the splice type,
    resistance and diameters, and the tests used for solder sleeves, which
    are told apart by their type name:

    * ``SLEEVE_TYPE``: ``Solder Sleeve``.
    * ``SLEEVE_PIGTAIL_TYPE``: ``Solder Sleeve w/Pigtail``.
    * ``SLEEVE_SHIELDING_TYPE``: ``Shielding Solder Sleeve``.
    """

    _table: SplicesTable = None

    _stored_type: _Union[DefaultStoredValueType, "_splice_types.SpliceType"] = DefaultStoredValue

    @property
    @_check_types.do
    def type(self) -> "_splice_types.SpliceType":
        """
        Return the splice type.

        Cached after the first read.

        :returns: The splice type row.
        :rtype: :class:`~harness_designer.database.global_db.splice_types.SpliceType`
        """

        if self._stored_type is DefaultStoredValue:
            db_id = self.type_id
            self._stored_type = self._table.db.splice_types_table[db_id]

        return self._stored_type

    _stored_type_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def type_id(self) -> bytes:
        """
        Return the splice type id.

        Read from the database on first access and cached on this instance.

        :returns: Row id in the ``splice_types`` table.
        :rtype: bytes
        """

        if self._stored_type_id is DefaultStoredValue:
            self._stored_type_id = self._table.select('type_id', id=self._db_id)[0][0]

        return self._stored_type_id

    @type_id.setter
    @_check_types.do
    def type_id(self, value: bytes) -> None:
        """
        Set the splice type id.

        Writes the column, drops the cached type and runs the callbacks bound to
        ``'type_id'``.

        :param value: New value for the column.
        :type value: bytes
        """

        self._stored_type_id = value
        self._stored_type = DefaultStoredValue

        self._table.update(self._db_id, type_id=value)
        self._populate('type_id')

    _stored_resistance: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def resistance(self) -> float:
        """
        Return the resistance.

        Read from the database on first access and cached on this instance.

        :returns: Resistance in ohms.
        :rtype: float
        """

        if self._stored_resistance is DefaultStoredValue:
            self._stored_resistance = self._table.select('resistance', id=self._db_id)[0][0]

        return self._stored_resistance

    @resistance.setter
    @_check_types.do
    def resistance(self, value: float) -> None:
        """
        Set the resistance.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'resistance'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_resistance = value
        self._table.update(self._db_id, resistance=value)
        self._populate('resistance')

    _stored_min_dia: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def min_dia(self) -> float:
        """
        Return the smallest diameter.

        Read from the database on first access and cached on this instance.

        :returns: Diameter in millimeters.
        :rtype: float
        """

        if self._stored_min_dia is DefaultStoredValue:
            self._stored_min_dia = self._table.select('min_dia', id=self._db_id)[0][0]

        return self._stored_min_dia

    @min_dia.setter
    @_check_types.do
    def min_dia(self, value: float) -> None:
        """
        Set the smallest diameter.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'min_dia'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_min_dia = value
        self._table.update(self._db_id, min_dia=value)
        self._populate('min_dia')

    _stored_max_dia: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def max_dia(self) -> float:
        """
        Return the largest diameter.

        Read from the database on first access and cached on this instance.

        :returns: Diameter in millimeters.
        :rtype: float
        """

        if self._stored_max_dia is DefaultStoredValue:
            self._stored_max_dia = self._table.select('max_dia', id=self._db_id)[0][0]

        return self._stored_max_dia

    @max_dia.setter
    @_check_types.do
    def max_dia(self, value: float) -> None:
        """
        Set the largest diameter.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'max_dia'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_max_dia = value
        self._table.update(self._db_id, max_dia=value)
        self._populate('max_dia')

    # ------------------------------------------------------------------ solder sleeves (cable shield terminators)
    # (SHIELD_SLEEVE_DESIGN.md in the repo root)

    SLEEVE_TYPE = 'Solder Sleeve'
    SLEEVE_PIGTAIL_TYPE = 'Solder Sleeve w/Pigtail'
    SLEEVE_SHIELDING_TYPE = 'Shielding Solder Sleeve'

    @property
    @_check_types.do
    def is_solder_sleeve(self) -> bool:
        """
        Report whether this splice is a solder sleeve.

        :returns: ``True`` for a solder sleeve (a shield terminator) of any kind,
                  with or without a pigtail.
        :rtype: bool
        """

        return self.type.name in (self.SLEEVE_TYPE, self.SLEEVE_PIGTAIL_TYPE, self.SLEEVE_SHIELDING_TYPE)

    @property
    @_check_types.do
    def is_shielding_sleeve(self) -> bool:
        """
        Report whether this sleeve can go on the end of a shielded cable.

        The types were checked against TE's drawings. The other sleeves of the
        catalog have ends of different diameters, an odd shape or are made for a
        terminal, and are not drawn as a tube.

        :returns: ``True`` for a plain, round sleeve (type
                  ``Shielding Solder Sleeve``).
        :rtype: bool
        """

        return self.type.name == self.SLEEVE_SHIELDING_TYPE

    @property
    @_check_types.do
    def has_pigtail(self) -> bool:
        """
        Report whether a solder sleeve comes with its pigtail fitted.

        The builder gives such a part the type ``Solder Sleeve w/Pigtail``; a
        catalog built before that has them as ``Solder Sleeve`` with
        "Pre-Installed Lead" in the description, which is read as well.

        :returns: ``True`` when the sleeve already has a wire lead.
        :rtype: bool
        """

        name = self.type.name

        if name == self.SLEEVE_PIGTAIL_TYPE:
            return True

        return (name in (self.SLEEVE_TYPE, self.SLEEVE_SHIELDING_TYPE) and
                'pre-installed lead' in (self.description or '').lower())

    @property
    @_check_types.do
    def recovered_dia(self) -> float:
        """
        Return the inside diameter a solder sleeve shrinks to.

        :returns: Millimeters (the ``min_dia`` column); 0.0 when the catalog
                  gives none.
        :rtype: float
        """

        return self.min_dia

    @property
    @_check_types.do
    def expanded_dia(self) -> float:
        """
        Return the inside diameter a solder sleeve slides over.

        :returns: Millimeters (the ``max_dia`` column); 0.0 when the catalog
                  gives none.
        :rtype: float
        """

        return self.max_dia

    @_check_types.do
    def fits_cable(self, diameter: float) -> bool:
        """
        Report whether a cable fits this solder sleeve.

        The sleeve slides over the cable at the expanded diameter and shrinks
        down onto it, so the cable must be between the recovered and the
        expanded diameter. A part with no sizes in the catalog (0.0) fits
        anything.

        :param diameter: The cable's outside diameter in millimeters.
        :type diameter: float

        :returns: ``True`` when the cable fits.
        :rtype: bool
        """

        low, high = self.recovered_dia, self.expanded_dia

        if high <= 0.0:
            return True

        return low <= diameter <= high

    @_check_types.do
    def fits_pigtail(self, cable_diameter: float, pigtail_diameter: float) -> bool:
        """
        Report whether a cable and a user added pigtail both fit the sleeve.

        For a pigtail the USER adds to a sleeve. The two lie side by side, and
        the smallest tube that holds two round wires is as wide as the two
        diameters together, so the sleeve must slide over that at its expanded
        diameter (the cable alone has to fit too). A sleeve that comes with its
        pigtail has it from the catalog and is not asked.

        :param cable_diameter: The cable's outside diameter in millimeters.
        :type cable_diameter: float

        :param pigtail_diameter: The pigtail's outside diameter in millimeters
                                 (0 or less when not known).
        :type pigtail_diameter: float

        :returns: ``True`` when both fit.
        :rtype: bool
        """

        if not self.fits_cable(cable_diameter):
            return False

        return self.fits_cable(cable_diameter + max(pigtail_diameter, 0.0))


class SpliceControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Property editor for a :class:`Splice`.

    A tab widget with one page per group of splice properties. A page is
    filled in the first time it is shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`),
    so only the visible tab queries the database.
    """

    # TODO: Add splice types

    @_check_types.do
    def set_obj(self, db_obj: Splice | None) -> None:
        """
        Show a splice in the control.

        Only the current tab is loaded now; the others are loaded when they are
        first selected.

        :param db_obj: The splice to edit.
        :type db_obj: :class:`Splice`
        """

        self._lazy_set_obj(db_obj)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill one tab page with the current part.

        :param index: Index of the tab.
        :type index: int
        """

        page = self.widget(index)
        if page is self._general_page:
            self.part_number_ctrl.set_obj(self.db_obj)
            self.description_ctrl.set_obj(self.db_obj)
            self.color_ctrl.set_obj(self.db_obj)
            self.weight_ctrl.set_obj(self.db_obj)
            self.material_ctrl.set_obj(self.db_obj)
            if self.db_obj is None:
                self.splice_type_choices = []
                self.splice_type_ctrl.SetItems([])
                self.splice_type_ctrl.SetValue('')
                self.resistance_ctrl.SetValue(0.0)
                self.splice_type_ctrl.setEnabled(False)
                self.resistance_ctrl.setEnabled(False)
            else:
                self.db_obj.table.execute('SELECT name FROM splice_types;')
                rows = self.db_obj.table.fetchall()
                self.splice_type_choices = sorted([row[0] for row in rows])
                self.splice_type_ctrl.SetItems(self.splice_type_choices)
                self.splice_type_ctrl.SetValue(self.db_obj.type.name)
                self.resistance_ctrl.SetValue(self.db_obj.resistance)
                self.splice_type_ctrl.setEnabled(True)
                self.resistance_ctrl.setEnabled(True)
        elif page is self.mfg_page:
            self.mfg_page.set_obj(self.db_obj)
        elif page is self.family_page:
            self.family_page.set_obj(self.db_obj)
        elif page is self.series_page:
            self.series_page.set_obj(self.db_obj)
        elif page is self.temperature_page:
            self.temperature_page.set_obj(self.db_obj)
        elif page is self.dimension_page:
            self.dimension_page.set_obj(self.db_obj)
            self.weight_ctrl.set_obj(self.db_obj)
        elif page is self.resources_page:
            self.resources_page.set_obj(self.db_obj)
        elif page is self._diameter_page:
            if self.db_obj is None:
                self.min_dia_ctrl.SetValue(0.0)
                self.max_dia_ctrl.SetValue(0.0)
                self.min_dia_ctrl.setEnabled(False)
                self.max_dia_ctrl.setEnabled(False)
            else:
                self.min_dia_ctrl.SetValue(self.db_obj.min_dia)
                self.max_dia_ctrl.SetValue(self.db_obj.max_dia)
                self.min_dia_ctrl.setEnabled(True)
                self.max_dia_ctrl.setEnabled(True)
        elif page is self.plating_page:
            self.plating_page.set_obj(self.db_obj)
        elif page is self.model3d_page:
            self.model3d_page.set_obj(self.db_obj)
        elif page is self.wire_size_page:
            self.wire_size_page.set_obj(self.db_obj)
        self._tab_loaded[index] = True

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
    def _on_max_dia(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the largest diameter entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.max_dia = value

    @_check_types.do
    def _on_min_dia(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the smallest diameter entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.min_dia = value

    @_check_types.do
    def _on_splice_type(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the splice type entered in the editor.

        A name that is not in the ``splice_types`` table yet is added to it and
        to the drop down list.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        name = evt.GetValue()

        self.db_obj.table.execute(f'SELECT id FROM splice_types WHERE name="{name}";')
        rows = self.db_obj.table.fetchall()

        if rows:
            db_id = rows[0][0]

        else:
            db_obj = self.db_obj.table.db.splice_types_table.insert(name)
            db_id = db_obj.db_id

            self.splice_type_choices.append(name)
            self.splice_type_choices.sort()
            self.splice_type_ctrl.SetItems(self.splice_type_choices)
            self.splice_type_ctrl.SetValue(name)

        self.db_obj.type_id = db_id

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the tab pages and connect their signals.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Splice | None = None

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')

        self.part_number_ctrl = PartNumberControl(general_page)
        self.description_ctrl = DescriptionControl(general_page)
        self.color_ctrl = ColorControl(general_page)

        self.resistance_ctrl = _prop_ctrls.FloatProperty(
            general_page, 'Resistance', min_value=0.0,
            max_value=100000, increment=0.01, units='Ω')

        self.material_ctrl = MaterialControl(general_page)

        self.splice_type_choices: list[str] = []
        self.splice_type_ctrl = _prop_ctrls.ComboBoxProperty(general_page, 'Type')

        general_page.addWidget(self.part_number_ctrl)
        general_page.addWidget(self.description_ctrl)
        general_page.addWidget(self.color_ctrl)
        general_page.addWidget(self.resistance_ctrl)
        general_page.addWidget(self.material_ctrl)
        general_page.addWidget(self.splice_type_ctrl)

        self.plating_page = PlatingControl(self)

        self._diameter_page = diameter_page = _prop_ctrls.Category(self, 'Diameter')
        self.min_dia_ctrl = _prop_ctrls.FloatProperty(
            diameter_page, 'Minimum', min_value=0.0,
            max_value=99.9, increment=0.01, units='mm')

        self.max_dia_ctrl = _prop_ctrls.FloatProperty(
            diameter_page, 'Maximum', min_value=0.00,
            max_value=99.9, increment=0.01, units='mm')

        diameter_page.addWidget(self.min_dia_ctrl)
        diameter_page.addWidget(self.max_dia_ctrl)

        self.splice_type_ctrl.propertyChanged.connect(self._on_splice_type)
        self.resistance_ctrl.propertyChanged.connect(self._on_resistance)
        self.min_dia_ctrl.propertyChanged.connect(self._on_min_dia)
        self.max_dia_ctrl.propertyChanged.connect(self._on_max_dia)

        self.mfg_page = ManufacturerControl(self)
        self.family_page = FamilyControl(self)
        self.series_page = SeriesControl(self)
        self.temperature_page = TemperatureControl(self)

        self.dimension_page = DimensionControl(self)
        self.weight_ctrl = WeightControl(self.dimension_page)

        self.dimension_page.addWidget(self.weight_ctrl)

        self.resources_page = ResourcesControl(self)

        self.model3d_page = Model3DControl(self)

        self.wire_size_page = WireSizeControl(self)

        for page in (
            general_page,
            self.mfg_page,
            self.family_page,
            self.series_page,
            self.temperature_page,
            self.dimension_page,
            self.resources_page,
            diameter_page,
            self.plating_page,
            self.model3d_page,
            self.wire_size_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
