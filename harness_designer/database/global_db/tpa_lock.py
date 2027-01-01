# © 2025-2026 Kevin G. Schlosser

"""
Catalog table of TPA (terminal position assurance) locks.

The ``tpa_locks`` table, the :class:`TPALock` row wrapper and
:class:`TPALockControl`, the property editor for a TPA lock.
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
    from ... import splash_screen as _splash_screen


class TPALocksTable(TableBase):
    """
    Table of the ``tpa_locks`` rows.
    """

    __table_name__ = 'tpa_locks'

    _control: "TPALockControl" = None

    @property
    @_check_types.do
    def control(self) -> "TPALockControl":
        """
        Return the property editor of this table.

        Created, hidden, with the main window as its parent on first access.

        :returns: The one editor shared by all rows of the table.
        :rtype: :class:`TPALockControl`
        """

        if self._control is None:
            self._control = TPALockControl(self.db.mainframe)
            self._control.hide()
        return self._control

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``tpa_locks`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        from ..create_database import tpa_locks

        return tpa_locks.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``tpa_locks`` table from its schema definition.

        :param splash: Start-up splash screen; not used.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import tpa_locks

        tpa_locks.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``tpa_locks`` table is missing.
        """

        from ..create_database import tpa_locks

        tpa_locks.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["TPALock"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`TPALock` per row.
        :rtype: Iterable[:class:`TPALock`]
        """

        for db_id in TableBase.__iter__(self):
            yield TPALock(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "TPALock":
        """
        Return the :class:`TPALock` with the given row id or part number.

        An id whose row wrapper is already alive is answered without querying
        the database.

        :param item: Row id, or the value of the ``part_number`` column.
        :type item: int | bytes | str

        :returns: The row wrapper (one shared instance per row).
        :rtype: :class:`TPALock`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a string that matches no ``part_number``.
        """

        if isinstance(item, (int, bytes)):
            if item in TPALock or item in self:
                return TPALock(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', part_number=item)
        if db_id:
            return TPALock(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def get_compat(self, housing: str | None = None) -> list[bytes]:
        """
        Return the ids of the TPA locks compatible with a housing.

        The ``compat_housings`` column is first narrowed with ``LIKE`` and the
        stored list is then split and checked for an exact part number.

        :param housing: Housing part number.
        :type housing: str | None

        :returns: The matching row ids, empty when *housing* is ``None``.
        :rtype: list[bytes]
        """

        res = []

        if housing is not None:
            part_number = housing
            field_name = 'compat_housings'
        else:
            return []

        self.execute(f'SELECT id, {field_name} FROM tpa_locks WHERE {field_name} LIKE ?;', (f'%{part_number}%',))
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
               height: float, terminal_size: float, weight: float) -> "TPALock":
        """
        Add a TPA lock.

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

        :param min_temp_id: Row id of the minimum temperature.
        :type min_temp_id: bytes

        :param max_temp_id: Row id of the maximum temperature.
        :type max_temp_id: bytes

        :param pins: Pins value.
        :type pins: str

        :param color_id: Color row id.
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

        :returns: The new row.
        :rtype: :class:`TPALock`
        """

        db_id = TableBase.insert(self, part_number=part_number, mfg_id=mfg_id, description=description,
                                 family_id=family_id, series_id=series_id, image_id=image_id,
                                 datasheet_id=datasheet_id, cad_id=cad_id, min_temp_id=min_temp_id,
                                 max_temp_id=max_temp_id, pins=pins, color_id=color_id, length=float(length),
                                 width=float(width), height=float(height), terminal_size=float(terminal_size),
                                 weight=float(weight))

        return TPALock(self, db_id)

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


class TPALock(EntryBase, PartNumberMixin, ManufacturerMixin, DescriptionMixin, FamilyMixin,
              SeriesMixin, ResourceMixin, TemperatureMixin, Model3DMixin,
              ColorMixin, DimensionMixin, WeightMixin, CompatHousingsMixin):
    """
    One row of the ``tpa_locks`` table.

    Most properties come from the mixins; this class adds the pins and lock
    type.
    """

    _table: TPALocksTable = None

    _stored_pins: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def pins(self) -> str:
        """
        Return the pins value.

        Read from the database on first access and cached on this instance.

        :returns: The ``pins`` column.
        :rtype: str
        """

        if self._stored_pins is DefaultStoredValue:
            self._stored_pins = self._table.select('pins', id=self._db_id)[0][0]

        return self._stored_pins

    @pins.setter
    @_check_types.do
    def pins(self, value: str) -> None:
        """
        Set the pins value.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'pins'``.

        :param value: New value for the column.
        :type value: str
        """

        self._stored_pins = value
        self._table.update(self._db_id, pins=value)
        self._populate('pins')

    _stored_lock_type: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def lock_type(self) -> str:
        """
        Return the lock type.

        Read from the database on first access and cached on this instance.

        :returns: The ``lock_type`` column.
        :rtype: str
        """

        if self._stored_lock_type is DefaultStoredValue:
            self._stored_lock_type = self._table.select('lock_type', id=self._db_id)[0][0]

        return self._stored_lock_type

    @lock_type.setter
    @_check_types.do
    def lock_type(self, value: str) -> None:
        """
        Set the lock type.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'lock_type'``.

        :param value: New value for the column.
        :type value: str
        """

        self._stored_lock_type = value
        self._table.update(self._db_id, lock_type=value)
        self._populate('lock_type')


class TPALockControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Property editor for a :class:`TPALock`.

    A tab widget with one page per group of TPA lock properties. A page is
    filled in the first time it is shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`),
    so only the visible tab queries the database.
    """

    # TODO: Add lock type and pins

    @_check_types.do
    def set_obj(self, db_obj: TPALock | None) -> None:
        """
        Show a TPA lock in the control.

        Only the current tab is loaded now; the others are loaded when they are
        first selected.

        :param db_obj: The TPA lock to edit.
        :type db_obj: :class:`TPALock`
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
        Build the tab pages and connect their signals.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: TPALock | None = None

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
