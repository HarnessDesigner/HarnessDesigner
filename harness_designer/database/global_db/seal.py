# © 2025-2026 Kevin G. Schlosser

"""
Catalog table of wire and connector seals.

The ``seals`` table, the :class:`Seal` row wrapper and
:class:`SealControl`, the property editor for a seal.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable, Union as _Union

from PySide6 import QtWidgets
import uuid

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from ...geometry import point as _point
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
    WireSizeMixin, WireSizeControl,
    DimensionMixin, DimensionControl,
    CompatHousingsMixin, CompatHousingsControl,
    CompatTerminalsMixin, CompatTerminalsControl
)
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import seal_type as _seal_type
    from ... import splash_screen as _splash_screen
    from ...ui.prop_ctrls import events as _prop_events


class SealsTable(TableBase):
    """
    Table of the ``seals`` rows.
    """

    __table_name__ = 'seals'

    _control: "SealControl" = None

    @property
    @_check_types.do
    def control(self) -> "SealControl":
        """
        Return the property editor of this table.

        Created, hidden, with the main window as its parent on first access.

        :returns: The one editor shared by all rows of the table.
        :rtype: :class:`SealControl`
        """

        if self._control is None:
            self._control = SealControl(self.db.mainframe)
            self._control.hide()
        return self._control

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``seals`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        from ..create_database import seals

        return seals.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``seals`` table from its schema definition.

        :param splash: Start-up splash screen; not used.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import seals

        seals.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``seals`` table is missing.
        """

        from ..create_database import seals

        seals.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Seal"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`Seal` per row.
        :rtype: Iterable[:class:`Seal`]
        """

        for db_id in TableBase.__iter__(self):
            yield Seal(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Seal":
        """
        Return the :class:`Seal` with the given row id or part number.

        An id whose row wrapper is already alive is answered without querying
        the database.

        :param item: Row id, or the value of the ``part_number`` column.
        :type item: int | bytes | str

        :returns: The row wrapper (one shared instance per row).
        :rtype: :class:`Seal`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a string that matches no ``part_number``.
        """

        if isinstance(item, (int, bytes)):
            if item in Seal or item in self:
                return Seal(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', part_number=item)
        if db_id:
            return Seal(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def get_compat(self, terminal: str | None = None, housing: str | None = None) -> list[bytes]:
        """
        Return the ids of the seals compatible with a part number.

        Only one of the two arguments is used; *terminal* takes precedence. The
        matching column is first narrowed with ``LIKE`` and the stored list is
        then split and checked for an exact part number.

        :param terminal: Terminal part number.
        :type terminal: str | None

        :param housing: Housing part number.
        :type housing: str | None

        :returns: The matching seal row ids, empty when neither argument is
                  given.
        :rtype: list[bytes]
        """

        res = []

        if terminal is not None:
            part_number = terminal
            field_name = 'compat_terminals'
        elif housing is not None:
            part_number = housing
            field_name = 'compat_housings'
        else:
            return []

        self.execute(f'SELECT id, {field_name} FROM seals WHERE {field_name} LIKE ?;', (f'%{part_number}%',))
        rows = self.fetchall()
        for db_id, compat in rows:
            compat = compat[1:-1].split(', ')

            if part_number not in compat:
                continue

            res.append(db_id)

        return res

    @_check_types.do
    def insert(self, part_number: str, mfg_id: bytes, description: str, series_id: bytes, type: str, hardness: int,  # NOQA
               color_id: bytes, lubricant: str, min_temp_id: bytes, max_temp_id: bytes, length: float, o_dia: float,
               i_dia: float, wire_dia_min: float, wire_dia_max: float, image_id: bytes, datasheet_id: bytes,
               cad_id: bytes, weight: float) -> "Seal":
        """
        Add a seal.

        :param part_number: Part number.
        :type part_number: str

        :param mfg_id: Manufacturer row id.
        :type mfg_id: bytes

        :param description: Free text description.
        :type description: str

        :param series_id: Series row id.
        :type series_id: bytes

        :param type: Seal type.
        :type type: str

        :param hardness: Shore hardness.
        :type hardness: int

        :param color_id: Color row id.
        :type color_id: bytes

        :param lubricant: Lubricant.
        :type lubricant: str

        :param min_temp_id: Row id of the minimum temperature.
        :type min_temp_id: bytes

        :param max_temp_id: Row id of the maximum temperature.
        :type max_temp_id: bytes

        :param length: Length in millimeters.
        :type length: float

        :param o_dia: Outside diameter in millimeters.
        :type o_dia: float

        :param i_dia: Inside diameter in millimeters.
        :type i_dia: float

        :param wire_dia_min: Smallest wire diameter in millimeters.
        :type wire_dia_min: float

        :param wire_dia_max: Largest wire diameter in millimeters.
        :type wire_dia_max: float

        :param image_id: Image row id.
        :type image_id: bytes

        :param datasheet_id: Datasheet row id.
        :type datasheet_id: bytes

        :param cad_id: CAD file row id.
        :type cad_id: bytes

        :param weight: Weight in grams.
        :type weight: float

        :returns: The new row.
        :rtype: :class:`Seal`
        """

        db_id = TableBase.insert(self, part_number=part_number, mfg_id=mfg_id, description=description,
                                 series_id=series_id, type=type, hardness=hardness, color_id=color_id,
                                 lubricant=lubricant, min_temp_id=min_temp_id, max_temp_id=max_temp_id,
                                 length=length, o_dia=o_dia, i_dia=i_dia, wire_dia_min=wire_dia_min,
                                 wire_dia_max=wire_dia_max, image_id=image_id, datasheet_id=datasheet_id,
                                 cad_id=cad_id, weight=weight)
        return Seal(self, db_id)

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
                'label': 'Series',
                'type': [int, str],
                'search_params': ['series_id', 'series', 'name']
            },
            4: {
                'label': 'Color',
                'type': [int, str],
                'search_params': ['color_id', 'colors', 'name']
            },
            5: {
                'label': 'Temperature (Min)',
                'type': [int, str],
                'search_params': ['min_temp_id', 'temperatures', 'name']
            },
            6: {
                'label': 'Temperature (Max)',
                'type': [int, str],
                'search_params': ['max_temp_id', 'temperatures', 'name']
            },
            7: {
                'label': 'Type',
                'type': [int, str],
                'search_params': ['type_id', 'seal_types', 'name']
            },
            8: {
                'label': 'Hardness (shore)',
                'type': [int],
                'search_params': ['hardness']
            },
            9: {
                'label': 'Lubricant',
                'type': [str],
                'out_params': 'lubricant'
            },
            10: {
                'label': 'Length (mm)',
                'type': [float],
                'search_params': ['length']
            },
            11: {
                'label': 'Diameter (OD)(mm)',
                'type': [float],
                'search_params': ['o_dia']
            },
            12: {
                'label': 'Diameter (ID)(mm)',
                'type': [float],
                'search_params': ['i_dia']
            },
            13: {
                'label': 'Wire Diameter (Min)(mm)',
                'type': [float],
                'search_params': ['wire_dia_min']
            },
            14: {
                'label': 'Wire Diameter (Max)(mm)',
                'type': [float],
                'search_params': ['wire_dia_max']
            },
            15: {
                'label': 'Weight (g)',
                'type': [float],
                'search_params': ['weight']
            }
        }

        return ret


class Seal(EntryBase, PartNumberMixin, ManufacturerMixin, DescriptionMixin,
           SeriesMixin, ColorMixin, TemperatureMixin, ResourceMixin, WeightMixin,
           Model3DMixin, DimensionMixin, FamilyMixin, WireSizeMixin, CompatHousingsMixin,
           CompatTerminalsMixin):
    """
    One row of the ``seals`` table.

    Most properties come from the mixins; this class adds the dimensions
    specific to a seal, its type, hardness and lubricant, and the editable
    scale used by the 3D view.
    """

    _table: SealsTable = None

    _scale_id: bytes | None = None

    @_check_types.do
    def _update_scale(self, scale: _point.Point) -> None:
        """
        Save the dimensions after the scale was changed.

        Bound to the point returned by :attr:`scale`. For a single wire seal
        (SWS) the larger of x and y becomes the outside diameter; otherwise x, y
        and z are the width, height and length.

        :param scale: The changed scale point.
        :type scale: :class:`~harness_designer.geometry.point.Point`
        """

        width, height, length = scale.as_float

        is_sws = self.type.name.lower() in ('sws', 'single wire seal')
        if is_sws:
            o_dia = max(width, height)
            self._stored_o_dia = o_dia
            self._table.update(self._db_id, o_dia=o_dia, length=length)
        else:
            self._stored_width = width
            self._stored_height = height
            self._table.update(self._db_id, width=width, height=height, length=length)

        self._stored_length = length

    _stored_scale: _point.Point | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def scale(self) -> _point.Point:
        """
        Return the dimensions of the seal as a scale point.

        A dimension of zero or less is set to 1.0 and written to the row. The
        point is cached, and changes made to it are saved back.

        :returns: x and y are the outside diameter for a single wire seal, else
                  width and height; z is the length.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_scale is DefaultStoredValue:
            if self._scale_id is None:
                self._scale_id = uuid.uuid4().bytes + b'3d'

            is_sws = self.type.name.lower() in ('sws', 'single wire seal')

            if is_sws:
                x = y = self.o_dia
            else:
                x = self.width
                y = self.height

            z = self.length

            if x <= 0:
                if is_sws:
                    self._table.update(self._db_id, o_dia=1.0)
                    x = y = 1.0
                    self._stored_o_dia = 1.0
                else:
                    self._table.update(self._db_id, width=1.0)
                    x = 1.0
                    self._stored_width = 1.0

            if y <= 0:
                if is_sws:
                    self._table.update(self._db_id, o_dia=1.0)
                    x = y = 1.0
                    self._stored_o_dia = 1.0
                else:
                    self._table.update(self._db_id, height=1.0)
                    y = 1.0
                    self._stored_height = 1.0

            if z <= 0:
                self._table.update(self._db_id, length=1.0)
                z = 1.0
                self._stored_length = 1.0

            scale = _point.Point(x, y, z, db_id=self._scale_id)
            scale.bind(self._update_scale)
            self._stored_scale = scale

        return self._stored_scale

    _stored_o_dia: DefaultStoredValueType | float = DefaultStoredValue

    @property
    @_check_types.do
    def o_dia(self) -> float:
        """
        Return the outside diameter.

        Read from the database on first access and cached on this instance.

        :returns: Diameter in millimeters.
        :rtype: float
        """

        if self._stored_o_dia is DefaultStoredValue:
            self._stored_o_dia = self._table.select('o_dia', id=self._db_id)[0][0]

        return self._stored_o_dia

    @o_dia.setter
    @_check_types.do
    def o_dia(self, value: float) -> None:
        """
        Set the outside diameter.

        Rounds to 6 places, writes the column and runs the callbacks bound to
        ``'o_dia'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_o_dia = round(value, 6)
        self._table.update(self._db_id, o_dia=self._stored_o_dia)
        self._populate('o_dia')

    _stored_i_dia: DefaultStoredValueType | float = DefaultStoredValue

    @property
    @_check_types.do
    def i_dia(self) -> float:
        """
        Return the inside diameter.

        Read from the database on first access and cached on this instance.

        :returns: Diameter in millimeters.
        :rtype: float
        """

        if self._stored_i_dia is DefaultStoredValue:
            self._stored_i_dia = self._table.select('i_dia', id=self._db_id)[0][0]

        return self._stored_i_dia

    @i_dia.setter
    @_check_types.do
    def i_dia(self, value: float) -> None:
        """
        Set the inside diameter.

        Rounds to 6 places, writes the column and runs the callbacks bound to
        ``'i_dia'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_i_dia = round(value, 6)
        self._table.update(self._db_id, i_dia=self._stored_i_dia)
        self._populate('i_dia')

    _stored_type: _Union[DefaultStoredValueType, "_seal_type.SealType"] = DefaultStoredValue

    @property
    @_check_types.do
    def type(self) -> "_seal_type.SealType":
        """
        Return the seal type.

        Cached after the first read.

        :returns: The seal type row.
        :rtype: :class:`~harness_designer.database.global_db.seal_type.SealType`
        """

        if self._stored_type is DefaultStoredValue:
            self._stored_type = self.table.db.seal_types_table[self.type_id]

        return self._stored_type

    _stored_type_id: DefaultStoredValueType | bytes = DefaultStoredValue

    @property
    @_check_types.do
    def type_id(self) -> bytes:
        """
        Return the seal type id.

        Read from the database on first access and cached on this instance.

        :returns: Row id in the ``seal_types`` table.
        :rtype: bytes
        """

        if self._stored_type_id is DefaultStoredValue:
            self._stored_type_id = self._table.select('type_id', id=self._db_id)[0][0]

        return self._stored_type_id

    @type_id.setter
    @_check_types.do
    def type_id(self, value: bytes) -> None:
        """
        Set the seal type id.

        Writes the column, drops the cached type and runs the callbacks bound to
        ``'type_id'``.

        :param value: New value for the column.
        :type value: bytes
        """

        self._stored_type_id = value
        self._stored_type = DefaultStoredValue

        self._table.update(self._db_id, type_id=value)
        self._populate('type_id')

    _stored_hardness: DefaultStoredValueType | int = DefaultStoredValue

    @property
    @_check_types.do
    def hardness(self) -> int:
        """
        Return the hardness.

        Read from the database on first access and cached on this instance.

        :returns: Shore hardness, ``-1`` when not given.
        :rtype: int
        """

        if self._stored_hardness is DefaultStoredValue:
            self._stored_hardness = self._table.select('hardness', id=self._db_id)[0][0]

        return self._stored_hardness

    @hardness.setter
    @_check_types.do
    def hardness(self, value: int) -> None:
        """
        Set the hardness.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'hardness'``.

        :param value: New value for the column.
        :type value: int
        """

        self._stored_hardness = value
        self._table.update(self._db_id, hardness=value)
        self._populate('hardness')

    _stored_lubricant: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def lubricant(self) -> str:
        """
        Return the lubricant.

        Read from the database on first access and cached on this instance.

        :returns: The ``lubricant`` column.
        :rtype: str
        """

        if self._stored_lubricant is DefaultStoredValue:
            self._stored_lubricant = self._table.select('lubricant', id=self._db_id)[0][0]

        return self._stored_lubricant

    @lubricant.setter
    @_check_types.do
    def lubricant(self, value: str) -> None:
        """
        Set the lubricant.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'lubricant'``.

        :param value: New value for the column.
        :type value: str
        """

        self._stored_lubricant = value
        self._table.update(self._db_id, lubricant=value)
        self._populate('lubricant')

    _stored_wire_dia_min: DefaultStoredValueType | float | None = DefaultStoredValue

    @property
    @_check_types.do
    def wire_dia_min(self) -> float:
        """
        Return the smallest wire diameter.

        Read from the database on first access and cached on this instance.

        :returns: Diameter in millimeters.
        :rtype: float
        """

        if self._stored_wire_dia_min is DefaultStoredValue:
            self._stored_wire_dia_min = self._table.select('wire_dia_min', id=self._db_id)[0][0]

        return self._stored_wire_dia_min

    @wire_dia_min.setter
    @_check_types.do
    def wire_dia_min(self, value: float) -> None:
        """
        Set the smallest wire diameter.

        Rounds to 6 places, writes the column and runs the callbacks bound to
        ``'wire_dia_min'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_wire_dia_min = round(value, 6)
        self._table.update(self._db_id, wire_dia_min=self._stored_wire_dia_min)
        self._populate('wire_dia_min')

    _stored_wire_dia_max: DefaultStoredValueType | float | None = DefaultStoredValue

    @property
    @_check_types.do
    def wire_dia_max(self) -> float:
        """
        Return the largest wire diameter.

        Read from the database on first access and cached on this instance.

        :returns: Diameter in millimeters.
        :rtype: float
        """

        if self._stored_wire_dia_max is DefaultStoredValue:
            self._stored_wire_dia_max = self._table.select('wire_dia_max', id=self._db_id)[0][0]

        return self._stored_wire_dia_max

    @wire_dia_max.setter
    @_check_types.do
    def wire_dia_max(self, value: float) -> None:
        """
        Set the largest wire diameter.

        Rounds to 6 places, writes the column and runs the callbacks bound to
        ``'wire_dia_max'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_wire_dia_max = round(value, 6)
        self._table.update(self._db_id, wire_dia_max=self._stored_wire_dia_max)
        self._populate('wire_dia_max')


class SealControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Property editor for a :class:`Seal`.

    A tab widget with one page per group of seal properties. A page is
    filled in the first time it is shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`),
    so only the visible tab queries the database.
    """

    # TODO: Add seal type

    @_check_types.do
    def set_obj(self, db_obj: Seal) -> None:
        """
        Show a seal in the control.

        Only the current tab is loaded now; the others are loaded when they are
        first selected.

        :param db_obj: The seal to edit.
        :type db_obj: :class:`Seal`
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
            if self.db_obj is None:
                self.hardness_ctrl.SetValue(0)
                self.lubricant_ctrl.SetValue('')
                self.o_dia_ctrl.SetValue(0.0)
                self.i_dia_ctrl.SetValue(0.0)
                self.hardness_ctrl.setEnabled(False)
                self.lubricant_ctrl.setEnabled(False)
                self.o_dia_ctrl.setEnabled(False)
                self.i_dia_ctrl.setEnabled(False)
            else:
                self.hardness_ctrl.SetValue(self.db_obj.hardness)
                self.lubricant_ctrl.SetValue(self.db_obj.lubricant)
                self.o_dia_ctrl.SetValue(self.db_obj.o_dia)
                self.i_dia_ctrl.SetValue(self.db_obj.i_dia)
                self.hardness_ctrl.setEnabled(True)
                self.lubricant_ctrl.setEnabled(True)
                self.o_dia_ctrl.setEnabled(True)
                self.i_dia_ctrl.setEnabled(True)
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
        elif page is self.wire_size_page:
            self.wire_size_page.set_obj(self.db_obj)
        elif page is self.resources_page:
            self.resources_page.set_obj(self.db_obj)
        elif page is self._compat_parts_page:
            self.compat_housing_ctrl.set_obj(self.db_obj)
            self.compat_terminals_ctrl.set_obj(self.db_obj)
        elif page is self.model3d_page:
            self.model3d_page.set_obj(self.db_obj)
        self._tab_loaded[index] = True

    @_check_types.do
    def _on_hardness(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the hardness entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.hardness = value

    @_check_types.do
    def _on_lubricant(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the lubricant entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.lubricant = value

    @_check_types.do
    def _on_o_dia(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the outside diameter entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.o_dia = value

    @_check_types.do
    def _on_i_dia(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the inside diameter entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.i_dia = value

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the tab pages and connect their signals.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Seal = None

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')

        self.part_number_ctrl = PartNumberControl(general_page)
        self.description_ctrl = DescriptionControl(general_page)
        self.color_ctrl = ColorControl(general_page)

        self.hardness_ctrl = _prop_ctrls.IntProperty(
            general_page, 'Hardness', min_value=-1, max_value=999, units='shore')

        self.lubricant_ctrl = _prop_ctrls.StringProperty(general_page, 'Lubricant')

        self.o_dia_ctrl = _prop_ctrls.FloatProperty(
            general_page, 'Outside Diameter', min_value=0.0,
            max_value=99.9, increment=0.01, units='mm')

        self.i_dia_ctrl = _prop_ctrls.FloatProperty(
            general_page, 'Inside Diameter', min_value=0.00,
            max_value=99.9, increment=0.01, units='mm')

        general_page.addWidget(self.part_number_ctrl)
        general_page.addWidget(self.description_ctrl)
        general_page.addWidget(self.color_ctrl)
        general_page.addWidget(self.hardness_ctrl)
        general_page.addWidget(self.lubricant_ctrl)
        general_page.addWidget(self.o_dia_ctrl)
        general_page.addWidget(self.i_dia_ctrl)

        self.hardness_ctrl.propertyChanged.connect(self._on_hardness)
        self.lubricant_ctrl.propertyChanged.connect(self._on_lubricant)
        self.o_dia_ctrl.propertyChanged.connect(self._on_o_dia)
        self.i_dia_ctrl.propertyChanged.connect(self._on_i_dia)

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
        self.compat_terminals_ctrl = CompatTerminalsControl(compat_parts_page)

        compat_parts_page.addWidget(self.compat_housing_ctrl)
        compat_parts_page.addWidget(self.compat_terminals_ctrl)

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
            self.resources_page,
            compat_parts_page,
            self.model3d_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
