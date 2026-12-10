# © 2025-2026 Kevin G. Schlosser

"""
The ``bundle_covers`` catalog table (heat-shrink tubing and similar bundle-wrap
parts), its row class and its editor.
"""

from typing import Iterable as _Iterable, TYPE_CHECKING, Union as _Union

from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import (
    PartNumberMixin, PartNumberControl,
    ManufacturerMixin, ManufacturerControl,
    DescriptionMixin, DescriptionControl,
    ResourceMixin, ResourcesControl,
    TemperatureMixin, TemperatureControl,
    ColorMixin, ColorControl,
    SeriesMixin, SeriesControl,
    MaterialMixin, MaterialControl,
    ProtectionMixin, ProtectionControl,
    AdhesiveMixin, AdhesiveControl,
    WeightMixin, WeightControl,
    FamilyMixin, FamilyControl
)
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import temperature as _temperature
    from ... import splash_screen as _splash_screen
    from ...ui.prop_ctrls import events as _prop_events


class BundleCoversTable(TableBase):
    """
    The catalog table of bundle covers.
    """

    __table_name__ = 'bundle_covers'

    _control: "BundleCoverControl" = None

    @property
    @_check_types.do
    def control(self) -> "BundleCoverControl":
        """
        The property editor for rows of this table.

        Created the first time it is asked for, and kept hidden until it is put somewhere.

        :returns: The bundle cover editor.
        :rtype: :class:`BundleCoverControl`
        """

        if self._control is None:
            self._control = BundleCoverControl(self.db.mainframe)
            self._control.hide()
        return self._control

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``bundle_covers`` table is missing any fields.

        :returns: ``True`` when fields have to be added.
        :rtype: bool
        """

        from ..create_database import bundle_covers

        return bundle_covers.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``bundle_covers`` table.

        :param splash: Splash screen. Not used here.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import bundle_covers

        bundle_covers.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add any missing fields to the ``bundle_covers`` table.
        """

        from ..create_database import bundle_covers

        bundle_covers.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["BundleCover"]:
        """
        Iterate over every bundle cover in the table.

        :returns: A generator that yields each bundle cover.
        :rtype: Iterable[:class:`BundleCover`]
        """

        for db_id in TableBase.__iter__(self):
            yield BundleCover(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "BundleCover":
        """
        Return one bundle cover, looked up by row id or part number.

        :param item: The row id (int or bytes), or the part number (str).
        :type item: int | bytes | str

        :returns: The bundle cover.
        :rtype: :class:`BundleCover`

        :raises IndexError: When there is no row with that id.

        :raises KeyError: When no row has that part number.
        """

        if isinstance(item, (int, bytes)):
            if item in BundleCover or item in self:
                return BundleCover(self, item)
            raise IndexError(str(item))

        db_id = self.select('id', part_number=item)
        if db_id:
            return BundleCover(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, part_number: str, mfg_id: bytes, description: str, series_id: bytes, image_id: bytes,
               datasheet_id: bytes, cad_id: bytes, min_temp_id: bytes, max_temp_id: bytes, color_id: bytes,
               min_size: float, max_size: float, wall: str, shrink_ratio: str, protections: str,
               material_id: bytes, rigidity: str, shrink_temp_id: bytes, adhesives: list[str],
               weight: float) -> "BundleCover":
        """
        Add a bundle cover to the table.

        :param part_number: Part number.
        :type part_number: str

        :param mfg_id: Id of the manufacturer.
        :type mfg_id: bytes

        :param description: Description of the part.
        :type description: str

        :param series_id: Id of the series.
        :type series_id: bytes

        :param image_id: Id of the image.
        :type image_id: bytes

        :param datasheet_id: Id of the datasheet.
        :type datasheet_id: bytes

        :param cad_id: Id of the CAD file.
        :type cad_id: bytes

        :param min_temp_id: Id of the minimum temperature.
        :type min_temp_id: bytes

        :param max_temp_id: Id of the maximum temperature.
        :type max_temp_id: bytes

        :param color_id: Id of the color.
        :type color_id: bytes

        :param min_size: Minimum size of the cover.
        :type min_size: float

        :param max_size: Maximum size of the cover.
        :type max_size: float

        :param wall: Wall type.
        :type wall: str

        :param shrink_ratio: Shrink ratio.
        :type shrink_ratio: str

        :param protections: Protection the cover gives.
        :type protections: str

        :param material_id: Id of the material.
        :type material_id: bytes

        :param rigidity: Rigidity.
        :type rigidity: str

        :param shrink_temp_id: Id of the shrink temperature.
        :type shrink_temp_id: bytes

        :param adhesives: Adhesive codes.
        :type adhesives: list[str]

        :param weight: Weight of the part.
        :type weight: float

        :returns: The new entry.
        :rtype: :class:`BundleCover`
        """
        
        db_id = TableBase.insert(self, part_number=part_number, mfg_id=mfg_id, description=description, 
                                 series_id=series_id, image_id=image_id, datasheet_id=datasheet_id, 
                                 cad_id=cad_id, min_temp_id=min_temp_id, max_temp_id=max_temp_id,
                                 color_id=color_id, min_size=min_size, max_size=max_size, wall=wall,
                                 shrink_ratio=shrink_ratio, protections=protections,
                                 material_id=material_id, rigidity=rigidity, shrink_temp_id=shrink_temp_id,
                                 adhesives=f"[{', '.join(adhesives)}]", weight=weight)

        return BundleCover(self, db_id)

    @property
    @_check_types.do
    def search_items(self) -> dict:
        """
        Description of the columns this table can be searched and listed by.

        See :meth:`~harness_designer.database.global_db.bases.TableBase.search` for
        the layout.

        :returns: Column index mapped to that column description.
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
                'label': 'Material',
                'type': [int, str],
                'search_params': ['material_id', 'materials', 'name']
            },
            7: {
                'label': 'Diameter (Min)',
                'type': [float],
                'search_params': ['min_dia']
            },
            8: {
                'label': 'Diameter (Max)',
                'type': [float],
                'search_params': ['max_dia']
            },
            9: {
                'label': 'Temperature (Min)',
                'type': [int, str],
                'search_params': ['min_temp_id', 'temperatures', 'name']
            },
            10: {
                'label': 'Temperature (Max)',
                'type': [int, str],
                'search_params': ['max_temp_id', 'temperatures', 'name']
            },
            11: {
                'label': 'Temperature (Shrink)',
                'type': [int, str],
                'search_params': ['shrink_temp_id', 'temperatures', 'name']
            },
            12: {
                'label': 'Weight',
                'type': [float],
                'search_params': ['weight']
            },
            13: {
                'label': 'Rigidity',
                'type': [str],
                'search_params': ['rigidity']
            },
            14: {
                'label': 'Wall',
                'type': [str],
                'search_params': ['wall']
            },
            15: {
                'label': 'Shrink Ratio',
                'type': [str],
                'search_params': ['shrink_ratio']
            },
            16: {
                'label': 'Protection',
                'type': [int, str],
                'search_params': ['protection_id', 'protections', 'name']
            },
        }

        return ret


class BundleCover(EntryBase, PartNumberMixin, ManufacturerMixin, DescriptionMixin, 
                  ResourceMixin, TemperatureMixin, ColorMixin, SeriesMixin,
                  MaterialMixin, ProtectionMixin, AdhesiveMixin, WeightMixin,
                  FamilyMixin):
    """
    One bundle cover of the catalog.

    Adds the wall, shrink and diameter columns to those of its mixins.
    """
    
    _table: BundleCoversTable = None

    _stored_rigidity: str | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def rigidity(self) -> str:
        """
        The rigidity.

        :returns: The rigidity.
        :rtype: str
        """

        if self._stored_rigidity is DefaultStoredValue:
            self._stored_rigidity = self._table.select('rigidity', id=self._db_id)[0][0]

        return self._stored_rigidity

    @rigidity.setter
    @_check_types.do
    def rigidity(self, value: str) -> None:
        """
        Set the rigidity and save it.

        :param value: The new rigidity.
        :type value: str
        """

        self._stored_rigidity = value
        self._table.update(self._db_id, rigidity=value)
        self._populate('rigidity')

    _stored_shrink_temp: _Union[DefaultStoredValueType, "_temperature.Temperature"] = DefaultStoredValue

    @property
    @_check_types.do
    def shrink_temp(self) -> "_temperature.Temperature":
        """
        The temperature at which the cover shrinks.

        :returns: The temperature entry.
        :rtype: :class:`~harness_designer.database.global_db.temperature.Temperature`
        """

        if self._stored_shrink_temp is DefaultStoredValue:
            shrink_temp_id = self.shrink_temp_id
            from .temperature import Temperature

            self._stored_shrink_temp = Temperature(self._table.db.temperatures_table, shrink_temp_id)

        return self._stored_shrink_temp

    _stored_shrink_temp_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def shrink_temp_id(self) -> bytes:
        """
        The id of the shrink temperature.

        :returns: The temperature row id.
        :rtype: bytes
        """

        if self._stored_shrink_temp_id is DefaultStoredValue:
            self._stored_shrink_temp_id = self._table.select('shrink_temp_id', id=self._db_id)[0][0]

        return self._stored_shrink_temp_id

    @shrink_temp_id.setter
    @_check_types.do
    def shrink_temp_id(self, value: bytes) -> None:
        """
        Set the shrink temperature id and save it.

        :param value: Row id in the ``temperatures`` table.
        :type value: bytes
        """

        self._stored_shrink_temp_id = value
        self._stored_shrink_temp = DefaultStoredValue

        self._table.update(self._db_id, shrink_temp_id=value)
        self._populate('shrink_temp_id')

    _stored_shrink_ratio: str | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def shrink_ratio(self) -> str:
        """
        The shrink ratio.

        :returns: The shrink ratio.
        :rtype: str
        """

        if self._stored_shrink_ratio is DefaultStoredValue:
            self._stored_shrink_ratio = self._table.select('shrink_ratio', id=self._db_id)[0][0]

        return self._stored_shrink_ratio

    @shrink_ratio.setter
    @_check_types.do
    def shrink_ratio(self, value: str) -> None:
        """
        Set the shrink ratio and save it.

        :param value: The new shrink ratio.
        :type value: str
        """

        self._stored_shrink_ratio = value
        self._table.update(self._db_id, shrink_ratio=value)
        self._populate('shrink_ratio')

    _stored_wall: str | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def wall(self) -> str:
        """
        The wall type.

        :returns: The wall type.
        :rtype: str
        """

        if self._stored_wall is DefaultStoredValue:
            self._stored_wall = self._table.select('wall', id=self._db_id)[0][0]

        return self._stored_wall

    @wall.setter
    @_check_types.do
    def wall(self, value: str) -> None:
        """
        Set the wall type and save it.

        :param value: The new wall type.
        :type value: str
        """

        self._stored_wall = value
        self._table.update(self._db_id, wall=value)
        self._populate('wall')

    _stored_min_dia: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def min_dia(self) -> float:
        """
        The minimum diameter.

        :returns: The minimum diameter.
        :rtype: float
        """

        if self._stored_min_dia is DefaultStoredValue:
            self._stored_min_dia = self._table.select('min_dia', id=self._db_id)[0][0]

        return self._stored_min_dia

    @min_dia.setter
    @_check_types.do
    def min_dia(self, value: float) -> None:
        """
        Set the minimum diameter, rounded to 6 places, and save it.

        :param value: The new minimum diameter.
        :type value: float
        """

        self._stored_min_dia = round(value, 6)
        self._table.update(self._db_id, min_dia=round(value, 6))
        self._populate('min_dia')

    _stored_max_dia: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def max_dia(self) -> float:
        """
        The maximum diameter.

        :returns: The maximum diameter.
        :rtype: float
        """

        if self._stored_max_dia is DefaultStoredValue:
            self._stored_max_dia = self._table.select('max_dia', id=self._db_id)[0][0]

        return self._stored_max_dia

    @max_dia.setter
    @_check_types.do
    def max_dia(self, value: float) -> None:
        """
        Set the maximum diameter, rounded to 6 places, and save it.

        :param value: The new maximum diameter.
        :type value: float
        """

        self._stored_max_dia = round(value, 6)
        self._table.update(self._db_id, max_dia=round(value, 6))
        self._populate('max_dia')


class BundleCoverControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor for a catalog bundle cover.
    """

    @_check_types.do
    def set_obj(self, db_obj: BundleCover | None) -> None:
        """
        Show a bundle cover in the editor.

        Only the visible tab is filled now; each other tab is filled when it is first
        shown.

        :param db_obj: The bundle cover to edit, or ``None`` to clear the editor.
        :type db_obj: :class:`BundleCover` | None
        """

        self._lazy_set_obj(db_obj)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill the controls of one tab from the current database object.

        :param index: Index of the tab.
        :type index: int
        """

        page = self.widget(index)
        if page is self._general_page:
            self.part_number_ctrl.set_obj(self.db_obj)
            self.description_ctrl.set_obj(self.db_obj)
            self.color_ctrl.set_obj(self.db_obj)
            self.material_ctrl.set_obj(self.db_obj)
            self.weight_ctrl.set_obj(self.db_obj)
            self.adhesive_ctrl.set_obj(self.db_obj)
            self.protection_ctrl.set_obj(self.db_obj)
            if self.db_obj is None:
                self.rigidity_ctrl.SetValue('')
                self.shrink_ratio_ctrl.SetValue('')
                self.wall_ctrl.SetValue('')
                self.min_dia_ctrl.SetValue(0.0)
                self.max_dia_ctrl.SetValue(0.0)
                self.rigidity_ctrl.setEnabled(False)
                self.shrink_ratio_ctrl.setEnabled(False)
                self.wall_ctrl.setEnabled(False)
                self.min_dia_ctrl.setEnabled(False)
                self.max_dia_ctrl.setEnabled(False)
            else:
                self.rigidity_ctrl.SetValue(self.db_obj.rigidity)
                self.shrink_ratio_ctrl.SetValue(self.db_obj.shrink_ratio)
                self.wall_ctrl.SetValue(self.db_obj.wall)
                self.min_dia_ctrl.SetValue(self.db_obj.min_dia)
                self.max_dia_ctrl.SetValue(self.db_obj.max_dia)
                self.rigidity_ctrl.setEnabled(True)
                self.shrink_ratio_ctrl.setEnabled(True)
                self.wall_ctrl.setEnabled(True)
                self.min_dia_ctrl.setEnabled(True)
                self.max_dia_ctrl.setEnabled(True)
        elif page is self.mfg_page:
            self.mfg_page.set_obj(self.db_obj)
        elif page is self.family_page:
            self.family_page.set_obj(self.db_obj)
        elif page is self.series_page:
            self.series_page.set_obj(self.db_obj)
        elif page is self.temperature_page:
            self.temperature_page.set_obj(self.db_obj)
            if self.db_obj is None:
                self.shrink_temp_choices = []
                self.shrink_temp_ctrl.SetItems(self.shrink_temp_choices)
                self.shrink_temp_ctrl.SetValue('')
                self.shrink_temp_ctrl.setEnabled(False)
            else:
                self.db_obj.table.execute('SELECT name FROM temperatures;')
                rows = self.db_obj.table.fetchall()
                self.shrink_temp_choices = sorted([row[0] for row in rows])
                self.shrink_temp_ctrl.SetItems(self.shrink_temp_choices)
                self.shrink_temp_ctrl.SetValue(self.db_obj.min_temp.name)
                self.shrink_temp_ctrl.setEnabled(True)
        elif page is self.resources_page:
            self.resources_page.set_obj(self.db_obj)
        self._tab_loaded[index] = True

    @_check_types.do
    def _on_rigidity(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save an edited rigidity to the cover.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.rigidity = value

    @_check_types.do
    def _on_shrink_ratio(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save an edited shrink ratio to the cover.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.shrink_ratio = value

    @_check_types.do
    def _on_wall(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save an edited wall type to the cover.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.wall = value

    @_check_types.do
    def _on_min_dia(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save an edited minimum diameter to the cover.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.min_dia = value

    @_check_types.do
    def _on_max_dia(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save an edited maximum diameter to the cover.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.max_dia = value

    @_check_types.do
    def _on_shrink_temp(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Apply the shrink temperature chosen or typed in the editor.

        A name that is not in the ``temperatures`` table yet is added to it and to
        the choices.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.rigidity = value

        name = evt.GetValue()

        self.db_obj.table.execute(f'SELECT id FROM temperatures WHERE name="{name}";')
        rows = self.db_obj.table.fetchall()

        if rows:
            db_id, desc = rows[0]
        else:
            db_obj = self.db_obj.table.db.temperatures_table.insert(name)
            db_id = db_obj.db_id

            self.shrink_temp_choices.append(name)
            self.shrink_temp_choices.sort()

            self.shrink_temp_ctrl.SetItems(self.shrink_temp_choices)
            self.shrink_temp_ctrl.SetValue(name)

        self.db_obj.shrink_temp_id = db_id

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the tabs and controls of the editor.

        :param parent: Parent widget.
        :type parent: :class:`PySide6.QtWidgets.QWidget`
        """

        self.db_obj: BundleCover | None = None

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')

        self.part_number_ctrl = PartNumberControl(general_page)
        self.description_ctrl = DescriptionControl(general_page)
        self.color_ctrl = ColorControl(general_page)
        self.material_ctrl = MaterialControl(general_page)
        self.adhesive_ctrl = AdhesiveControl(general_page)
        self.weight_ctrl = WeightControl(general_page)
        self.protection_ctrl = ProtectionControl(general_page)

        general_page.addWidget(self.part_number_ctrl)
        general_page.addWidget(self.description_ctrl)
        general_page.addWidget(self.color_ctrl)
        general_page.addWidget(self.material_ctrl)
        general_page.addWidget(self.adhesive_ctrl)
        general_page.addWidget(self.weight_ctrl)
        general_page.addWidget(self.protection_ctrl)

        self.rigidity_ctrl = _prop_ctrls.StringProperty(general_page, 'Rigidity')
        self.shrink_ratio_ctrl = _prop_ctrls.StringProperty(general_page, 'Shrink Ratio')
        self.wall_ctrl = _prop_ctrls.StringProperty(general_page, 'Wall')

        general_page.addWidget(self.rigidity_ctrl)
        general_page.addWidget(self.shrink_ratio_ctrl)
        general_page.addWidget(self.wall_ctrl)

        self.rigidity_ctrl.propertyChanged.connect(self._on_rigidity)
        self.shrink_ratio_ctrl.propertyChanged.connect(self._on_shrink_ratio)
        self.wall_ctrl.propertyChanged.connect(self._on_wall)

        self.diameter_page = _prop_ctrls.Property(self, 'Diameter')

        self.min_dia_ctrl = _prop_ctrls.FloatProperty(
            self.diameter_page, 'Minimum', min_value=0.00,
            max_value=999.9, increment=0.01, units='mm')

        self.max_dia_ctrl = _prop_ctrls.FloatProperty(
            self.diameter_page, 'Maximum', min_value=0.00,
            max_value=999.9, increment=0.01, units='mm')

        self.diameter_page.addWidget(self.min_dia_ctrl)
        self.diameter_page.addWidget(self.max_dia_ctrl)

        self.min_dia_ctrl.propertyChanged.connect(self._on_min_dia)
        self.max_dia_ctrl.propertyChanged.connect(self._on_max_dia)

        self.mfg_page = ManufacturerControl(self)
        self.family_page = FamilyControl(self)
        self.series_page = SeriesControl(self)
        self.temperature_page = TemperatureControl(self)
        self.resources_page = ResourcesControl(self)

        self.shrink_temp_choices: list[str] = []
        self.shrink_temp_ctrl = _prop_ctrls.ComboBoxProperty(self.temperature_page, 'Shrink Temperature')

        self.temperature_page.addWidget(self.shrink_temp_ctrl)

        self.shrink_temp_ctrl.propertyChanged.connect(self._on_shrink_temp)

        for page in (
            general_page,
            self.mfg_page,
            self.family_page,
            self.series_page,
            self.temperature_page,
            self.resources_page,
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
