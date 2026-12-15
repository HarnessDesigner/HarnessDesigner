# © 2025-2026 Kevin G. Schlosser

"""
The ``wire_markers`` catalog table, its row wrapper and its editor control.

:class:`WireMarkersTable` is the table, :class:`WireMarker` is one row of it
and :class:`WireMarkerControl` is the tabbed property editor for a row.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import (
    PartNumberMixin, PartNumberControl,
    ManufacturerMixin, ManufacturerControl,
    DescriptionMixin, DescriptionControl,
    FamilyMixin, FamilyControl,
    SeriesMixin, SeriesControl,
    ColorMixin, ColorControl,
    TemperatureMixin, TemperatureControl,
    ResourceMixin, ResourcesControl,
    WeightMixin, WeightControl,
    WireSizeMixin, WireSizeControl
)
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen
    from ...ui.prop_ctrls import events as _prop_events


class WireMarkersTable(TableBase):
    """
    The ``wire_markers`` global catalog table.

    Items of the table are :class:`WireMarker` rows. The table also creates and
    holds the one :class:`WireMarkerControl` that edits them.
    """

    __table_name__: str = 'wire_markers'

    _control: "WireMarkerControl" = None

    @property
    @_check_types.do
    def control(self) -> "WireMarkerControl":
        """
        The property editor control for wire marker rows.

        It is created, hidden, the first time it is asked for and reused after that.

        :returns: The editor control.
        :rtype: :class:`WireMarkerControl`
        """

        if self._control is None:
            self._control = WireMarkerControl(self.db.mainframe)
            self._control.hide()
        return self._control

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return the result of the schema's ``is_ok`` check for this table.

        :returns: The value of the ``wire_markers`` table definition's ``is_ok``,
                  which decides whether :meth:`_update_table_in_db` is run.
        :rtype: bool
        """

        from ..create_database import wire_markers

        return wire_markers.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``wire_markers`` table in the database.

        :param splash: Splash screen that shows the progress. Not used.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import wire_markers

        wire_markers.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns that the ``wire_markers`` table is missing.
        """

        from ..create_database import wire_markers

        wire_markers.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["WireMarker"]:
        """
        Iterate over every wire marker in the table.

        :returns: A generator that yields one row wrapper per row.
        :rtype: Iterable[:class:`WireMarker`]
        """

        for db_id in TableBase.__iter__(self):
            yield WireMarker(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "WireMarker":
        """
        Return a wire marker by row id or by part number.

        :param item: Row id (``int`` or ``bytes``), or the part number (``str``).
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`WireMarker`

        :raises IndexError: There is no row with that id.

        :raises KeyError: There is no row with that part number.
        """

        if isinstance(item, (int, bytes)):
            if item in WireMarker or item in self:
                return WireMarker(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', part_number=item)
        if db_id:
            return WireMarker(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, part_number: str, mfg_id: bytes, description: str, image_id: bytes, datasheet_id: bytes,
               cad_id: bytes, color_id: bytes, min_diameter: float, max_diameter: float, length: float) -> "WireMarker":
        """
        Add a wire marker row and return it.

        Columns that are not parameters here get the database's default value.

        :param part_number: Part number, unique within the table.
        :type part_number: str

        :param mfg_id: Row id of the manufacturer.
        :type mfg_id: bytes

        :param description: Description of the part.
        :type description: str

        :param image_id: Row id of the image resource.
        :type image_id: bytes

        :param datasheet_id: Row id of the datasheet resource.
        :type datasheet_id: bytes

        :param cad_id: Row id of the CAD resource.
        :type cad_id: bytes

        :param color_id: Row id of the color.
        :type color_id: bytes

        :param min_diameter: Smallest wire diameter the marker fits, in mm.
        :type min_diameter: float

        :param max_diameter: Largest wire diameter the marker fits, in mm.
        :type max_diameter: float

        :param length: Length of the marker, in mm.
        :type length: float

        :returns: The new row.
        :rtype: :class:`WireMarker`
        """

        db_id = TableBase.insert(self, part_number=part_number, mfg_id=mfg_id, description=description,
                                 image_id=image_id, datasheet_id=datasheet_id, cad_id=cad_id,
                                 color_id=color_id, min_diameter=min_diameter,
                                 max_diameter=max_diameter, length=length)

        return WireMarker(self, db_id)

    @property
    @_check_types.do
    def search_items(self) -> dict:
        """
        Describe the result columns and search filters of the part search.

        The layout is the one
        :meth:`~harness_designer.database.global_db.bases.TableBase.search` documents.

        :returns: Column index mapped to a dict with the column's ``label``,
                  ``type`` and ``out_params`` or ``search_params``.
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
                'label': 'Color',
                'type': [int, str],
                'search_params': ['color_id', 'colors', 'name']
            },
            4: {
                'label': 'Diameter (Min)(AWG)',
                'type': [int],
                'search_params': ['wire_size_awg_min']
            },
            5: {
                'label': 'Diameter (Max)(AWG)',
                'type': [int],
                'search_params': ['wire_size_awg_max']
            },
            6: {
                'label': 'Diameter (Min)(mm)',
                'type': [float],
                'search_params': ['min_diameter']
            },
            7: {
                'label': 'Diameter (Max)(mm)',
                'type': [float],
                'search_params': ['max_diameter']
            },
            8: {
                'label': 'Label',
                'type': [bool],
                'search_params': ['has_label']
            },
            9: {
                'label': 'Length (mm)',
                'type': [float],
                'search_params': ['length']
            },
            10: {
                'label': 'Weight (g)',
                'type': [float],
                'search_params': ['weight']
            }
        }

        return ret


class WireMarker(EntryBase, PartNumberMixin, ManufacturerMixin, DescriptionMixin,
                 FamilyMixin, SeriesMixin, ColorMixin, TemperatureMixin, ResourceMixin,
                 WeightMixin, WireSizeMixin):
    """
    One row of the ``wire_markers`` catalog table.

    The part's own columns (weight, label flag, diameter range and length) are
    properties of this class; everything else comes from the column mixins. Each
    property reads its column the first time and caches it, and each setter writes
    the database and notifies the callbacks bound to that column's name.
    """

    _table: WireMarkersTable = None

    _stored_weight: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def weight(self) -> float:
        """
        The weight of the marker.

        :returns: Weight in grams.
        :rtype: float
        """

        if self._stored_weight is DefaultStoredValue:
            self._stored_weight = self._table.select('weight', id=self._db_id)[0][0]

        return self._stored_weight

    @weight.setter
    @_check_types.do
    def weight(self, value: float) -> None:
        """
        Set the weight of the marker and write it to the database.

        :param value: Weight in grams.
        :type value: float
        """

        self._stored_weight = value
        self._table.update(self._db_id, weight=value)
        self._populate('weight')

    _stored_has_label: bool | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def has_label(self) -> bool:
        """
        Whether the marker carries a label.

        :returns: ``True`` when it has a label.
        :rtype: bool
        """

        if self._stored_has_label is DefaultStoredValue:
            self._stored_has_label = bool(self._table.select('has_label', id=self._db_id)[0][0])

        return self._stored_has_label

    @has_label.setter
    @_check_types.do
    def has_label(self, value: bool) -> None:
        """
        Set whether the marker carries a label and write it to the database.

        :param value: ``True`` when it has a label.
        :type value: bool
        """

        self._stored_has_label = value
        self._table.update(self._db_id, has_label=int(value))
        self._populate('has_label')

    _stored_min_diameter: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def min_diameter(self) -> float:
        """
        The smallest wire diameter the marker fits.

        :returns: Diameter in mm.
        :rtype: float
        """

        if self._stored_min_diameter is DefaultStoredValue:
            self._stored_min_diameter = self._table.select('min_diameter', id=self._db_id)[0][0]

        return self._stored_min_diameter

    @min_diameter.setter
    @_check_types.do
    def min_diameter(self, value: float) -> None:
        """
        Set the smallest wire diameter and write it to the database.

        :param value: Diameter in mm.
        :type value: float
        """

        self._stored_min_diameter = value
        self._table.update(self._db_id, min_diameter=value)
        self._populate('min_diameter')

    _stored_max_diameter: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def max_diameter(self) -> float:
        """
        The largest wire diameter the marker fits.

        :returns: Diameter in mm.
        :rtype: float
        """

        if self._stored_max_diameter is DefaultStoredValue:
            self._stored_max_diameter = self._table.select('max_diameter', id=self._db_id)[0][0]

        return self._stored_max_diameter

    @max_diameter.setter
    @_check_types.do
    def max_diameter(self, value: float) -> None:
        """
        Set the largest wire diameter and write it to the database.

        :param value: Diameter in mm.
        :type value: float
        """

        self._stored_max_diameter = value
        self._table.update(self._db_id, max_diameter=value)
        self._populate('max_diameter')

    _stored_length: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def length(self) -> float:
        """
        The length of the marker.

        :returns: Length in mm.
        :rtype: float
        """

        if self._stored_length is DefaultStoredValue:
            self._stored_length = self._table.select('length', id=self._db_id)[0][0]

        return self._stored_length

    @length.setter
    @_check_types.do
    def length(self, value: float) -> None:
        """
        Set the length of the marker and write it to the database.

        :param value: Length in mm.
        :type value: float
        """

        self._stored_length = value
        self._table.update(self._db_id, length=value)
        self._populate('length')


class WireMarkerControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor for one :class:`WireMarker`.

    The tabs are filled only when first shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`).
    """

    @_check_types.do
    def set_obj(self, db_obj: WireMarker | None) -> None:
        """
        Show a wire marker in the editor.

        :param db_obj: Row to edit, or ``None`` to show nothing.
        :type db_obj: :class:`WireMarker` | None
        """

        self._lazy_set_obj(db_obj)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill the controls of one tab from the current row.

        With no row the controls of the tab show placeholder values and, for the
        length, label and diameter fields, are disabled.

        :param index: Index of the tab to fill.
        :type index: int
        """

        page = self.widget(index)
        if page is self._general_page:
            self.part_number_ctrl.set_obj(self.db_obj)
            self.description_ctrl.set_obj(self.db_obj)
            self.color_ctrl.set_obj(self.db_obj)
            self.weight_ctrl.set_obj(self.db_obj)
            if self.db_obj is None:
                self.length_ctrl.SetValue(0.05)
                self.label_ctrl.SetValue(False)
                self.length_ctrl.setEnabled(False)
                self.label_ctrl.setEnabled(False)
            else:
                self.length_ctrl.SetValue(self.db_obj.length)
                self.label_ctrl.SetValue(self.db_obj.has_label)
                self.length_ctrl.setEnabled(True)
                self.label_ctrl.setEnabled(True)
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
        elif page is self.wire_size_page:
            self.wire_size_page.set_obj(self.db_obj)
        elif page is self._diameter_page:
            if self.db_obj is None:
                self.min_diameter_ctrl.SetValue(0.05)
                self.max_diameter_ctrl.SetValue(0.05)
                self.min_diameter_ctrl.setEnabled(False)
                self.max_diameter_ctrl.setEnabled(False)
            else:
                self.min_diameter_ctrl.SetValue(self.db_obj.min_diameter)
                self.max_diameter_ctrl.SetValue(self.db_obj.max_diameter)
                self.min_diameter_ctrl.setEnabled(True)
                self.max_diameter_ctrl.setEnabled(True)
        self._tab_loaded[index] = True

    @_check_types.do
    def _on_min_diameter(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the minimum diameter the user entered on the row.

        :param evt: Property change event carrying the new diameter.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.min_diameter = value

    @_check_types.do
    def _on_max_diameter(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the maximum diameter the user entered on the row.

        :param evt: Property change event carrying the new diameter.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.max_diameter = value

    @_check_types.do
    def _on_length(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the length the user entered on the row.

        :param evt: Property change event carrying the new length.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.length = value

    @_check_types.do
    def _on_label(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the "Has Label" choice on the row.

        :param evt: Property change event carrying the new flag.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.has_label = value

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the tabs and controls of the wire marker editor.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.db_obj: WireMarker | None = None

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')

        self.part_number_ctrl = PartNumberControl(general_page)
        self.description_ctrl = DescriptionControl(general_page)

        self.color_ctrl = ColorControl(general_page)
        self.weight_ctrl = WeightControl(general_page)

        self.length_ctrl = _prop_ctrls.FloatProperty(
            general_page, 'Length', min_value=0.01,
            max_value=99.99, increment=0.01, units='mm')

        self.label_ctrl = _prop_ctrls.BoolProperty(
            general_page, 'Has Label')

        general_page.addWidget(self.part_number_ctrl)
        general_page.addWidget(self.description_ctrl)
        general_page.addWidget(self.color_ctrl)
        general_page.addWidget(self.weight_ctrl)
        general_page.addWidget(self.length_ctrl)
        general_page.addWidget(self.label_ctrl)

        self.mfg_page = ManufacturerControl(self)
        self.family_page = FamilyControl(self)
        self.series_page = SeriesControl(self)
        self.temperature_page = TemperatureControl(self)

        self.resources_page = ResourcesControl(self)

        self._diameter_page = diameter_page = _prop_ctrls.Category(self, 'Diameter')

        self.min_diameter_ctrl = _prop_ctrls.FloatProperty(
            diameter_page, 'Minimum', min_value=0.05,
            max_value=60.0, increment=0.01, units='mm')

        self.max_diameter_ctrl = _prop_ctrls.FloatProperty(
            diameter_page, 'Maximum', min_value=0.05,
            max_value=60.0, increment=0.01, units='mm')

        diameter_page.addWidget(self.min_diameter_ctrl)
        diameter_page.addWidget(self.max_diameter_ctrl)

        self.wire_size_page = WireSizeControl(self)

        self.min_diameter_ctrl.propertyChanged.connect(self._on_min_diameter)
        self.max_diameter_ctrl.propertyChanged.connect(self._on_max_diameter)

        self.length_ctrl.propertyChanged.connect(self._on_length)
        self.label_ctrl.propertyChanged.connect(self._on_label)

        for page in (
            general_page,
            self.mfg_page,
            self.family_page,
            self.series_page,
            self.temperature_page,
            self.resources_page,
            self.wire_size_page,
            diameter_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
