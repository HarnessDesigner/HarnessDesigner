# © 2025-2026 Kevin G. Schlosser

"""
The ``cpa_locks`` catalog table, its row class and the CPA lock editor.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable, Union as _Union

from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import (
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
    DimensionMixin, DimensionControl,
    CompatHousingsMixin, CompatHousingsControl
)
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import cpa_lock_type as _cpa_lock_type
    from ... import splash_screen as _splash_screen


class CPALocksTable(TableBase):
    """
    The catalog table of CPA locks.
    """

    __table_name__ = 'cpa_locks'

    _control: "CPALockControl" = None

    @property
    @_check_types.do
    def control(self) -> "CPALockControl":
        """
        The property editor for rows of this table.

        Created the first time it is asked for, and kept hidden until it is put somewhere.

        :returns: The CPA lock editor.
        :rtype: :class:`CPALockControl`
        """

        if self._control is None:
            self._control = CPALockControl(self.db.mainframe)
            self._control.hide()
        return self._control

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``cpa_locks`` table is missing any fields.

        :returns: ``True`` when fields have to be added.
        :rtype: bool
        """

        from ..create_database import cpa_locks

        return cpa_locks.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``cpa_locks`` table.

        :param splash: Splash screen. Not used here.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import cpa_locks

        cpa_locks.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add any missing fields to the ``cpa_locks`` table.
        """

        from ..create_database import cpa_locks

        cpa_locks.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["CPALock"]:
        """
        Iterate over every CPA lock in the table.

        :returns: A generator that yields each CPA lock.
        :rtype: Iterable[:class:`CPALock`]
        """

        for db_id in TableBase.__iter__(self):
            yield CPALock(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "CPALock":
        """
        Return one CPA lock, looked up by row id or part number.

        :param item: The row id (int or bytes), or the part number (str).
        :type item: int | bytes | str

        :returns: The CPA lock.
        :rtype: :class:`CPALock`

        :raises IndexError: When there is no row with that id.

        :raises KeyError: When no row has that part number.
        """

        if isinstance(item, (int, bytes)):
            if item in CPALock or item in self:
                return CPALock(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', part_number=item)
        if db_id:
            return CPALock(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def get_compat(self, housing: str | None = None) -> list[bytes]:
        """
        Return the ids of the CPA locks listed as compatible with a part.

        :param housing: Part number of a housing.
        :type housing: str | None

        :returns: The matching row ids; empty when no part number is given.
        :rtype: list[bytes]
        """

        res = []

        if housing is not None:
            part_number = housing
            field_name = 'compat_housings'
        else:
            return []

        self.execute(f'SELECT id, {field_name} FROM cpa_locks WHERE {field_name} LIKE ?;', (f'%{part_number}%',))
        rows = self.fetchall()
        for db_id, compat in rows:
            if compat.startswith('['):
                compat = compat[1:-1]

            compat = compat.split(', ')

            if part_number not in compat:
                continue

            res.append(db_id)

        return res

    @_check_types.do
    def insert(self, part_number: str, mfg_id: bytes, description: str, family_id: bytes,
               series_id: bytes, image_id: bytes, datasheet_id: bytes, cad_id: bytes, min_temp_id: bytes,
               max_temp_id: bytes, pins: str, color_id: bytes, length: float, width: float,
               height: float, terminal_size: float, weight: float) -> "CPALock":
        """
        Add a CPA lock to the table.

        :param part_number: Part number.
        :type part_number: str

        :param mfg_id: Id of the manufacturer.
        :type mfg_id: bytes

        :param description: Description of the part.
        :type description: str

        :param family_id: Id of the family.
        :type family_id: bytes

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

        :param pins: Pin information.
        :type pins: str

        :param color_id: Id of the color.
        :type color_id: bytes

        :param length: Length in millimeters.
        :type length: float

        :param width: Width in millimeters.
        :type width: float

        :param height: Height in millimeters.
        :type height: float

        :param terminal_size: Terminal size.
        :type terminal_size: float

        :param weight: Weight in grams.
        :type weight: float

        :returns: The new entry.
        :rtype: :class:`CPALock`
        """

        db_id = TableBase.insert(self, part_number=part_number, mfg_id=mfg_id, description=description,
                                 family_id=family_id, series_id=series_id, image_id=image_id,
                                 datasheet_id=datasheet_id, cad_id=cad_id, min_temp_id=min_temp_id,
                                 max_temp_id=max_temp_id, pins=pins, color_id=color_id, length=float(length),
                                 width=float(width), height=float(height), terminal_size=float(terminal_size), weight=float(weight))

        return CPALock(self, db_id)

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
                'label': 'Direction',
                'type': [int, str],
                'search_params': ['direction_id', 'directions', 'name']
            },
            7: {
                'label': 'Temperature (Min)',
                'type': [int, str],
                'search_params': ['min_temp_id', 'temperatures', 'name']
            },
            8: {
                'label': 'Temperature (Max)',
                'type': [int, str],
                'search_params': ['max_temp_id', 'temperatures', 'name']
            },
            9: {
                'label': 'Length (mm)',
                'type': [float],
                'search_params': ['length']
            },
            10: {
                'label': 'Width (mm)',
                'type': [float],
                'search_params': ['width']
            },
            11: {
                'label': 'Height (mm)',
                'type': [float],
                'search_params': ['height']
            },
            12: {
                'label': 'Weight (g)',
                'type': [float],
                'search_params': ['weight']
            }
        }

        return ret


class CPALock(EntryBase, PartNumberMixin, ManufacturerMixin, DescriptionMixin, FamilyMixin,
              SeriesMixin, ResourceMixin, TemperatureMixin, WeightMixin,
              ColorMixin, DimensionMixin, Model3DMixin, CompatHousingsMixin):
    """
    One CPA lock of the catalog.

    Most of its properties come from the column mixins it inherits.
    """

    _table: CPALocksTable = None

    _stored_type: _Union[DefaultStoredValueType, "_cpa_lock_type.CPALockType"] = DefaultStoredValue

    @property
    @_check_types.do
    def type(self) -> "_cpa_lock_type.CPALockType":
        """
        The type of the CPA lock.

        :returns: The type entry.
        :rtype: :class:`~harness_designer.database.global_db.cpa_lock_type.CPALockType`
        """

        if self._stored_type is DefaultStoredValue:
            type_id = self.type_id
            self._stored_type = self._table.db.cpa_lock_types_table[type_id]

        return self._stored_type

    _stored_type_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def type_id(self) -> bytes:
        """
        The id of the CPA lock type.

        :returns: The type row id.
        :rtype: bytes
        """

        if self._stored_type_id is DefaultStoredValue:
            self._stored_type_id = self._table.select('type_id', id=self._db_id)[0][0]

        return self._stored_type_id

    @type_id.setter
    @_check_types.do
    def type_id(self, value: bytes) -> None:
        """
        Set the CPA lock type id and save it.

        :param value: Row id in the ``cpa_lock_types`` table.
        :type value: bytes
        """

        self._stored_type_id = value
        self._stored_type = DefaultStoredValue

        self._table.update(self._db_id, type_id=value)
        self._populate('type_id')


class CPALockControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor for a catalog CPA lock.
    """

    @_check_types.do
    def set_obj(self, db_obj: CPALock | None) -> None:
        """
        Show a CPA lock in the editor.

        Only the visible tab is filled now; each other tab is filled when it is first
        shown.

        :param db_obj: The CPA lock to edit, or ``None`` to clear the editor.
        :type db_obj: :class:`CPALock` | None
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
        elif page is self._compat_parts_page:
            self.compat_housing_ctrl.set_obj(self.db_obj)
        elif page is self.model3d_page:
            self.model3d_page.set_obj(self.db_obj)
        self._tab_loaded[index] = True

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the tabs and controls of the editor.

        :param parent: Parent widget.
        :type parent: :class:`PySide6.QtWidgets.QWidget`
        """

        self.db_obj: CPALock | None = None

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')

        self.part_number_ctrl = PartNumberControl(general_page)
        self.description_ctrl = DescriptionControl(general_page)
        self.color_ctrl = ColorControl(general_page)

        general_page.addWidget(self.part_number_ctrl)
        general_page.addWidget(self.description_ctrl)
        general_page.addWidget(self.color_ctrl)

        self.mfg_page = ManufacturerControl(self)
        self.family_page = FamilyControl(self)
        self.series_page = SeriesControl(self)
        self.temperature_page = TemperatureControl(self)

        self.dimension_page = DimensionControl(self)
        self.weight_ctrl = WeightControl(self.dimension_page)

        self.dimension_page.addWidget(self.weight_ctrl)

        self.resources_page = ResourcesControl(self)

        self._compat_parts_page = compat_parts_page = _prop_ctrls.Category(self, 'Compatible Parts')
        self.compat_housing_ctrl = CompatHousingsControl(compat_parts_page)

        compat_parts_page.addWidget(self.compat_housing_ctrl)

        self.model3d_page = Model3DControl(self)

        for page in (
            general_page,
            self.mfg_page,
            self.family_page,
            self.series_page,
            self.temperature_page,
            self.dimension_page,
            self.resources_page,
            compat_parts_page,
            self.model3d_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
