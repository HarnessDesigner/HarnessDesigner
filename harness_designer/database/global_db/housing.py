# © 2025-2026 Kevin G. Schlosser

"""
The ``housings`` catalog table, its row class and the housing editor.
"""

from typing import Iterable as _Iterable, TYPE_CHECKING

import operator as _operator
import uuid
import numpy as np
from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from . import cpa_lock as _cpa_lock
from . import tpa_lock as _tpa_lock
from . import boot as _boot
from . import cover as _cover
from . import ip as _ip
from . import cavity_lock as _cavity_lock
from . import seal_type as _seal_type
from . import cpa_lock_type as _cpa_lock_type
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...shapes import generic_housing as _generic_housing
from .mixins import (
    PartNumberMixin, PartNumberControl,
    ManufacturerMixin, ManufacturerControl,
    DescriptionMixin, DescriptionControl,
    FamilyMixin, FamilyControl,
    SeriesMixin, SeriesControl,
    GenderMixin, GenderControl,
    ResourceMixin, ResourcesControl,
    WeightMixin, WeightControl,
    CavityLockMixin, CavityLockControl,
    TemperatureMixin, TemperatureControl,
    DirectionMixin, DirectionControl,
    DimensionMixin, DimensionControl,
    ColorMixin, ColorControl,
    Model3DMixin, Model3DControl,
    CompatHousingsMixin, CompatHousingsControl,
    CompatSealsMixin, CompatSealsControl,
    CompatTerminalsMixin, CompatTerminalsControl
)
from ... import check_types as _check_types

if TYPE_CHECKING:
    from . import cavity as _cavity
    from . import model3d as _model3d
    from ... import splash_screen as _splash_screen
    from ...ui.prop_ctrls import events as _prop_events


class HousingsTable(TableBase):
    """
    The catalog table of connector housings.
    """

    __table_name__ = 'housings'

    _control: "HousingControl" = None

    @property
    @_check_types.do
    def control(self) -> "HousingControl":
        """
        The property editor for rows of this table.

        Created the first time it is asked for, and kept hidden until it is put somewhere.

        :returns: The housing editor.
        :rtype: :class:`HousingControl`
        """

        if self._control is None:
            self._control = HousingControl(self.db.mainframe)
            self._control.hide()
        return self._control

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``housings`` table is missing any fields.

        :returns: ``True`` when fields have to be added.
        :rtype: bool
        """

        from ..create_database import housings

        return housings.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``housings`` table.

        :param splash: Splash screen. Not used here.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import housings

        housings.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add any missing fields to the ``housings`` table.
        """

        from ..create_database import housings

        housings.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Housing"]:
        """
        Iterate over every housing in the table.

        :returns: A generator that yields each housing.
        :rtype: Iterable[:class:`Housing`]
        """

        for db_id in TableBase.__iter__(self):
            yield Housing(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Housing":
        """
        Return one housing, looked up by row id or part number.

        :param item: The row id (int or bytes), or the part number (str).
        :type item: int | bytes | str

        :returns: The housing.
        :rtype: :class:`Housing`

        :raises IndexError: When there is no row with that id.

        :raises KeyError: When no row has that part number.
        """

        if isinstance(item, (int, bytes)):
            if item in Housing or item in self:
                return Housing(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', part_number=item)
        if db_id:
            return Housing(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def get_compat(self, seal: str | None = None, terminal: str | None = None,
                   cpa_lock: str | None = None, tpa_lock: str | None = None,
                   cover: str | None = None) -> list[bytes]:
        """
        Return the ids of the housings that list a part as compatible.

        Only the first part number given, in the order of the parameters, is
        searched for.

        :param seal: Part number of a seal.
        :type seal: str | None

        :param terminal: Part number of a terminal.
        :type terminal: str | None

        :param cpa_lock: Part number of a CPA lock.
        :type cpa_lock: str | None

        :param tpa_lock: Part number of a TPA lock.
        :type tpa_lock: str | None

        :param cover: Part number of a cover.
        :type cover: str | None

        :returns: The matching row ids; empty when no part number is given.
        :rtype: list[bytes]
        """

        res = []

        if seal is not None:
            part_number = seal
            field_name = 'compat_seals'

        elif terminal is not None:
            part_number = terminal
            field_name = 'compat_terminals'

        elif cpa_lock is not None:
            part_number = cpa_lock
            field_name = 'compat_cpas'

        elif tpa_lock is not None:
            part_number = tpa_lock
            field_name = 'compat_tpas'

        elif cover is not None:
            part_number = cover
            field_name = 'compat_covers'
        else:
            return []

        self.execute(f'SELECT id, {field_name} FROM housings WHERE {field_name} LIKE ?;', (f'%{part_number}%',))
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
    def insert(self, part_number: str, mfg_id: bytes, description: str, family_id: bytes, series_id: bytes,
               gender_id: bytes, ip_rating_id: bytes, image_id: bytes, datasheet_id: bytes, cad_id: bytes,
               min_temp_id: bytes, max_temp_id: bytes, cavity_lock_id: bytes, direction_id: bytes, sealed: bool,
               length: float, width: float, height: float, centerline: float, color_id: bytes, rows: int,
               num_pins: int, terminal_sizes: list[float], compat_cpas: list[str], compat_tpas: list[str],
               compat_covers: list[str], compat_terminals: list[str], compat_seals: list[str],
               compat_housings: list[str], weight: float) -> "Housing":
        """
        Add a housing to the table.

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

        :param gender_id: Id of the gender.
        :type gender_id: bytes

        :param ip_rating_id: Id of the IP rating.
        :type ip_rating_id: bytes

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

        :param cavity_lock_id: Id of the cavity lock style.
        :type cavity_lock_id: bytes

        :param direction_id: Id of the direction.
        :type direction_id: bytes

        :param sealed: Whether the housing is sealed.
        :type sealed: bool

        :param length: Length in millimeters.
        :type length: float

        :param width: Width in millimeters.
        :type width: float

        :param height: Height in millimeters.
        :type height: float

        :param centerline: Cavity pitch in millimeters.
        :type centerline: float

        :param color_id: Id of the color.
        :type color_id: bytes

        :param rows: Number of cavity rows.
        :type rows: int

        :param num_pins: Number of pins.
        :type num_pins: int

        :param terminal_sizes: Terminal sizes the housing takes.
        :type terminal_sizes: list[float]

        :param compat_cpas: Part numbers of compatible CPA locks.
        :type compat_cpas: list[str]

        :param compat_tpas: Part numbers of compatible TPA locks.
        :type compat_tpas: list[str]

        :param compat_covers: Part numbers of compatible covers.
        :type compat_covers: list[str]

        :param compat_terminals: Part numbers of compatible terminals.
        :type compat_terminals: list[str]

        :param compat_seals: Part numbers of compatible seals.
        :type compat_seals: list[str]

        :param compat_housings: Part numbers of compatible (mating) housings.
        :type compat_housings: list[str]

        :param weight: Weight in grams.
        :type weight: float

        :returns: The new entry.
        :rtype: :class:`Housing`
        """

        db_id = TableBase.insert(self, part_number=part_number, mfg_id=mfg_id, description=description,
                                 family_id=family_id, series_id=series_id, gender_id=gender_id, 
                                 ip_rating_id=ip_rating_id, image_id=image_id, datasheet_id=datasheet_id,
                                 cad_id=cad_id, min_temp_id=min_temp_id, max_temp_id=max_temp_id, 
                                 cavity_lock_id=cavity_lock_id, direction_id=direction_id, sealing=int(sealed),
                                 length=length, width=width, height=height, centerline=centerline,
                                 color_id=color_id, rows=rows, num_pins=num_pins, terminal_sizes=str(terminal_sizes),
                                 compat_cpas=', '.join(compat_cpas), compat_tpas=', '.join(compat_tpas),
                                 compat_covers=', '.join(compat_covers), compat_terminals=', '.join(compat_terminals),
                                 compat_seals=', '.join(compat_seals), compat_housings=', '.join(compat_housings), weight=weight)

        return Housing(self, db_id)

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
                'label': 'Gender',
                'type': [int, str],
                'search_params': ['gender_id', 'genders', 'name']
            },
            6: {
                'label': 'Rows',
                'type': [int],
                'search_params': ['rows']
            },
            7: {
                'label': 'Pins',
                'type': [int],
                'search_params': ['num_pins']
            },
            8: {
                'label': 'Centerline (mm)',
                'type': [float],
                'search_params': ['centerline']
            },
            9: {
                'label': 'Sealable',
                'type': [bool],
                'search_params': ['sealing']
            },
            10: {
                'label': 'Direction',
                'type': [int, str],
                'search_params': ['direction_id', 'directions', 'name']
            },
            11: {
                'label': 'Color',
                'type': [int, str],
                'search_params': ['color_id', 'colors', 'name']
            },
            12: {
                'label': 'Temperature (Min)',
                'type': [int, str],
                'search_params': ['min_temp_id', 'temperatures', 'name']
            },
            13: {
                'label': 'Temperature (Max)',
                'type': [int, str],
                'search_params': ['max_temp_id', 'temperatures', 'name']
            },
            14: {
                'label': 'Cavity Lock',
                'type': [int, str],
                'search_params': ['cavity_lock_id', 'cavity_locks', 'name']
            },
            15: {
                'label': 'IP Rating',
                'type': [int, str],
                'search_params': ['ip_rating_id', 'ip_ratings', 'name']
            },
            16: {
                'label': 'Length (mm)',
                'type': [float],
                'search_params': ['length']
            },
            17: {
                'label': 'Width (mm)',
                'type': [float],
                'search_params': ['width']
            },
            18: {
                'label': 'Height (mm)',
                'type': [float],
                'search_params': ['height']
            },
            19: {
                'label': 'Weight (g)',
                'type': [float],
                'search_params': ['weight']
            }
        }

        return ret


class Housing(EntryBase, PartNumberMixin, ManufacturerMixin, DescriptionMixin, FamilyMixin, 
              SeriesMixin, ColorMixin, TemperatureMixin, ResourceMixin, GenderMixin,
              DirectionMixin, DimensionMixin, WeightMixin, CavityLockMixin, Model3DMixin,
              CompatHousingsMixin, CompatSealsMixin, CompatTerminalsMixin):
    """
    One connector housing of the catalog.

    Most of its properties come from the column mixins it inherits. There is a
    single instance per row, so values cached on it are shared by every placement of
    the part.
    """

    _table: HousingsTable = None

    _stored_compat_covers: DefaultStoredValueType | list[_cover.Cover] = DefaultStoredValue

    @property
    @_check_types.do
    def compat_covers(self) -> list[_cover.Cover]:
        """
        The compatible covers.

        :returns: A copy of the list. Part numbers with no row in the catalog are left out.
        :rtype: list[:class:`~harness_designer.database.global_db.cover.Cover`]
        """

        if self._stored_compat_covers is DefaultStoredValue:
            part_numbers = [pn for pn in self.compat_covers_array if pn]

            if not part_numbers:
                self._stored_compat_covers = []
            else:
                covers_table = self._table.db.covers_table
                placeholders = ', '.join('?' * len(part_numbers))
                covers_table.execute(
                    f'SELECT id, part_number FROM covers WHERE part_number IN ({placeholders});',
                    part_numbers
                )
                found = {part_number: db_id for db_id, part_number in covers_table.fetchall()}

                self._stored_compat_covers = [
                    _cover.Cover(covers_table, found[pn])
                    for pn in part_numbers if pn in found
                ]

        return list(self._stored_compat_covers)

    _stored_compat_covers_array: DefaultStoredValueType | list[str] = DefaultStoredValue

    @property
    @_check_types.do
    def compat_covers_array(self) -> list[str]:
        """
        The part numbers of the compatible covers.

        :returns: A copy of the part number list. It holds one empty string when none are recorded.
        :rtype: list[str]
        """

        if self._stored_compat_covers_array is DefaultStoredValue:
            value = self._table.select('compat_covers', id=self._db_id)[0][0]

            if value.startswith('['):
                value = value[1:-1]

            self._stored_compat_covers_array = value.split(', ')

        return list(self._stored_compat_covers_array)

    @compat_covers_array.setter
    @_check_types.do
    def compat_covers_array(self, value: list[str]) -> None:
        """
        Set the compatible covers by part number and save them.

        :param value: The new part numbers.
        :type value: list[str]
        """

        self._stored_compat_covers_array = value
        self._stored_compat_covers = DefaultStoredValue
        value_str = ", ".join(value)
        self._table.update(self._db_id, compat_covers=value_str)
        self._populate('compat_covers_array')

    _stored_compat_boots: DefaultStoredValueType | list[_boot.Boot] = DefaultStoredValue

    @property
    @_check_types.do
    def compat_boots(self) -> list[_boot.Boot]:
        """
        The compatible boots.

        :returns: A copy of the list. Part numbers with no row in the catalog are left out.
        :rtype: list[:class:`~harness_designer.database.global_db.boot.Boot`]
        """

        if self._stored_compat_boots is DefaultStoredValue:
            part_numbers = [pn for pn in self.compat_boots_array if pn]

            if not part_numbers:
                self._stored_compat_boots = []
            else:
                boots_table = self._table.db.boots_table
                placeholders = ', '.join('?' * len(part_numbers))
                boots_table.execute(
                    f'SELECT id, part_number FROM boots WHERE part_number IN ({placeholders});',
                    part_numbers
                )
                found = {part_number: db_id for db_id, part_number in boots_table.fetchall()}

                self._stored_compat_boots = [
                    _boot.Boot(boots_table, found[pn])
                    for pn in part_numbers if pn in found
                ]

        return list(self._stored_compat_boots)

    _stored_compat_boots_array: DefaultStoredValueType | list[str] = DefaultStoredValue

    @property
    @_check_types.do
    def compat_boots_array(self) -> list[str]:
        """
        The part numbers of the compatible boots.

        :returns: A copy of the part number list. It holds one empty string when none are recorded.
        :rtype: list[str]
        """

        if self._stored_compat_boots_array is DefaultStoredValue:
            value = self._table.select('compat_boots', id=self._db_id)[0][0]

            if value.startswith('['):
                value = value[1:-1]

            self._stored_compat_boots_array = value.split(', ')

        return list(self._stored_compat_boots_array)

    @compat_boots_array.setter
    @_check_types.do
    def compat_boots_array(self, value: list[str]) -> None:
        """
        Set the compatible boots by part number and save them.

        :param value: The new part numbers.
        :type value: list[str]
        """

        self._stored_compat_boots_array = value
        self._stored_compat_boots = DefaultStoredValue
        value_str = ", ".join(value)
        self._table.update(self._db_id, compat_boots=value_str)
        self._populate('compat_boots_array')

    _stored_compat_cpas: DefaultStoredValueType | list[_cpa_lock.CPALock] = DefaultStoredValue

    @property
    @_check_types.do
    def compat_cpas(self) -> list[_cpa_lock.CPALock]:
        """
        The compatible CPA locks.

        :returns: A copy of the list. Part numbers with no row in the catalog are left out.
        :rtype: list[:class:`~harness_designer.database.global_db.cpa_lock.CPALock`]
        """

        if self._stored_compat_cpas is DefaultStoredValue:
            part_numbers = [pn for pn in self.compat_cpas_array if pn]

            if not part_numbers:
                self._stored_compat_cpas = []
            else:
                cpa_locks_table = self._table.db.cpa_locks_table
                placeholders = ', '.join('?' * len(part_numbers))
                cpa_locks_table.execute(
                    f'SELECT id, part_number FROM cpa_locks WHERE part_number IN ({placeholders});',
                    part_numbers
                )
                found = {part_number: db_id for db_id, part_number in cpa_locks_table.fetchall()}

                self._stored_compat_cpas = [
                    _cpa_lock.CPALock(cpa_locks_table, found[pn])
                    for pn in part_numbers if pn in found
                ]

        return list(self._stored_compat_cpas)

    _stored_compat_cpas_array: DefaultStoredValueType | list[str] = DefaultStoredValue

    @property
    @_check_types.do
    def compat_cpas_array(self) -> list[str]:
        """
        The part numbers of the compatible CPA locks.

        :returns: A copy of the part number list. It holds one empty string when none are recorded.
        :rtype: list[str]
        """

        if self._stored_compat_cpas_array is DefaultStoredValue:
            value = self._table.select('compat_cpas', id=self._db_id)[0][0]

            if value.startswith('['):
                value = value[1:-1]

            self._stored_compat_cpas_array = value.split(', ')

        return list(self._stored_compat_cpas_array)

    @compat_cpas_array.setter
    @_check_types.do
    def compat_cpas_array(self, value: list[str]) -> None:
        """
        Set the compatible CPA locks by part number and save them.

        :param value: The new part numbers.
        :type value: list[str]
        """

        self._stored_compat_cpas_array = value
        self._stored_compat_cpas = DefaultStoredValue

        value_str = ', '.join(value)
        self._table.update(self._db_id, compat_cpas=value_str)

        self._populate('compat_cpas_array')

    _stored_compat_tpas: DefaultStoredValueType | list[_tpa_lock.TPALock] = DefaultStoredValue

    @property
    @_check_types.do
    def compat_tpas(self) -> list[_tpa_lock.TPALock]:
        """
        The compatible TPA locks.

        :returns: A copy of the list. Part numbers with no row in the catalog are left out.
        :rtype: list[:class:`~harness_designer.database.global_db.tpa_lock.TPALock`]
        """

        if self._stored_compat_tpas is DefaultStoredValue:
            part_numbers = [pn for pn in self.compat_tpas_array if pn]

            if not part_numbers:
                self._stored_compat_tpas = []
            else:
                tpa_locks_table = self._table.db.tpa_locks_table
                placeholders = ', '.join('?' * len(part_numbers))
                tpa_locks_table.execute(
                    f'SELECT id, part_number FROM tpa_locks WHERE part_number IN ({placeholders});',
                    part_numbers
                )
                found = {part_number: db_id for db_id, part_number in tpa_locks_table.fetchall()}

                self._stored_compat_tpas = [
                    _tpa_lock.TPALock(tpa_locks_table, found[pn])
                    for pn in part_numbers if pn in found
                ]

        return list(self._stored_compat_tpas)

    _stored_compat_tpas_array: DefaultStoredValueType | list[str] = DefaultStoredValue

    @property
    @_check_types.do
    def compat_tpas_array(self) -> list[str]:
        """
        The part numbers of the compatible TPA locks.

        :returns: A copy of the part number list. It holds one empty string when none are recorded.
        :rtype: list[str]
        """

        if self._stored_compat_tpas_array is DefaultStoredValue:
            value = self._table.select('compat_tpas', id=self._db_id)[0][0]

            if value.startswith('['):
                value = value[1:-1]

            self._stored_compat_tpas_array = value.split(', ')

        return list(self._stored_compat_tpas_array)

    @compat_tpas_array.setter
    @_check_types.do
    def compat_tpas_array(self, value: list[str]) -> None:
        """
        Set the compatible TPA locks by part number and save them.

        :param value: The new part numbers.
        :type value: list[str]
        """

        self._stored_compat_tpas_array = value
        self._stored_compat_tpas = DefaultStoredValue

        value_str = ', '.join(value)
        self._table.update(self._db_id, compat_tpas=value_str)
        self._populate('compat_tpas_array')

    _stored_ip_rating: DefaultStoredValueType | _ip.IPRating = DefaultStoredValue

    @property
    @_check_types.do
    def ip_rating(self) -> _ip.IPRating:
        """
        The ingress protection rating of the housing.

        :returns: The rating entry.
        :rtype: :class:`~harness_designer.database.global_db.ip.IPRating`
        """

        if self._stored_ip_rating is DefaultStoredValue:
            self._stored_ip_rating = _ip.IPRating(self._table.db.ip_ratings_table, self.ip_rating_id)

        return self._stored_ip_rating

    _stored_ip_rating_id: DefaultStoredValueType | bytes = DefaultStoredValue

    @property
    @_check_types.do
    def ip_rating_id(self) -> bytes:
        """
        The id of the IP rating.

        :returns: The rating row id.
        :rtype: bytes
        """

        if self._stored_ip_rating_id is DefaultStoredValue:
            self._stored_ip_rating_id = self._table.select('ip_rating_id', id=self._db_id)[0][0]

        return self._stored_ip_rating_id

    @ip_rating_id.setter
    @_check_types.do
    def ip_rating_id(self, value: bytes) -> None:
        """
        Set the IP rating id and save it.

        :param value: Row id in the ``ip_ratings`` table.
        :type value: bytes
        """

        self._stored_ip_rating_id = value
        self._stored_ip_rating = DefaultStoredValue

        self._table.update(self._db_id, ip_rating_id=value)
        self._populate('ip_rating_id')

    _stored_cavity_lock: DefaultStoredValueType | _cavity_lock.CavityLock = DefaultStoredValue

    @property
    @_check_types.do
    def cavity_lock(self) -> _cavity_lock.CavityLock:
        """
        The cavity lock style of the housing.

        :returns: The cavity lock entry.
        :rtype: :class:`~harness_designer.database.global_db.cavity_lock.CavityLock`
        """

        if self._stored_cavity_lock is DefaultStoredValue:
            self._stored_cavity_lock = self._table.db.cavity_locks_table[self.cavity_lock_id]

        return self._stored_cavity_lock

    _stored_cavity_lock_id: DefaultStoredValueType | bytes = DefaultStoredValue

    @property
    @_check_types.do
    def cavity_lock_id(self) -> bytes:
        """
        The id of the cavity lock style.

        :returns: The cavity lock row id.
        :rtype: bytes
        """

        if self._stored_cavity_lock_id is DefaultStoredValue:
            self._stored_cavity_lock_id = self._table.select('cavity_lock_id', id=self._db_id)[0][0]

        return self._stored_cavity_lock_id

    @cavity_lock_id.setter
    @_check_types.do
    def cavity_lock_id(self, value: bytes) -> None:
        """
        Set the cavity lock style id and save it.

        :param value: Row id in the ``cavity_locks`` table.
        :type value: bytes
        """

        self._stored_cavity_lock_id = value
        self._stored_cavity_lock = DefaultStoredValue

        self._table.update(self._db_id, cavity_lock_id=value)
        self._populate('cavity_lock_id')

    _stored_seal_type: DefaultStoredValueType | _seal_type.SealType = DefaultStoredValue

    @property
    @_check_types.do
    def seal_type(self) -> _seal_type.SealType | None:
        """
        The seal type of the housing.

        A housing's own seal type is genuinely optional -- see :attr:`seal_type_id`.

        :returns: The seal type entry, or ``None`` when none is set.
        :rtype: :class:`~harness_designer.database.global_db.seal_type.SealType` | None
        """

        if self._stored_seal_type is DefaultStoredValue:
            seal_type_id = self.seal_type_id
            if seal_type_id is None:
                self._stored_seal_type = None
            else:
                self._stored_seal_type = self._table.db.seal_types_table[seal_type_id]

        return self._stored_seal_type

    _stored_seal_type_id: DefaultStoredValueType | bytes | None = DefaultStoredValue

    @property
    @_check_types.do
    def seal_type_id(self) -> bytes | None:
        """
        The id of the seal type.

        A housing's seal type is genuinely optional, unlike this table's other lookup
        FKs -- see the field's own definition in ``create_database.housings``.

        :returns: The seal type row id, or ``None`` when this housing has none set.
        :rtype: bytes | None
        """

        if self._stored_seal_type_id is DefaultStoredValue:
            self._stored_seal_type_id = self._table.select('seal_type_id', id=self._db_id)[0][0]

        return self._stored_seal_type_id

    @seal_type_id.setter
    @_check_types.do
    def seal_type_id(self, value: bytes | None) -> None:
        """
        Set the seal type id and save it.

        :param value: Row id in the ``seal_types`` table, or ``None`` for no seal type.
        :type value: bytes | None
        """

        self._stored_seal_type_id = value
        self._stored_seal_type = DefaultStoredValue

        self._table.update(self._db_id, seal_type_id=value)
        self._populate('seal_type_id')

    _stored_cpa_lock_type: DefaultStoredValueType | _cpa_lock_type.CPALockType = DefaultStoredValue

    @property
    @_check_types.do
    def cpa_lock_type(self) -> _cpa_lock_type.CPALockType:
        """
        The type of CPA lock the housing takes.

        :returns: The CPA lock type entry.
        :rtype: :class:`~harness_designer.database.global_db.cpa_lock_type.CPALockType`
        """

        if self._stored_cpa_lock_type is DefaultStoredValue:
            self._stored_cpa_lock_type = self._table.db.cpa_lock_types_table[self.cpa_lock_type_id]

        return self._stored_cpa_lock_type

    _stored_cpa_lock_type_id: DefaultStoredValueType | bytes = DefaultStoredValue

    @property
    @_check_types.do
    def cpa_lock_type_id(self) -> bytes:
        """
        The id of the CPA lock type.

        :returns: The type row id.
        :rtype: bytes
        """

        if self._stored_cpa_lock_type_id is DefaultStoredValue:
            self._stored_cpa_lock_type_id = self._table.select('cpa_lock_type_id', id=self._db_id)[0][0]

        return self._stored_cpa_lock_type_id

    @cpa_lock_type_id.setter
    @_check_types.do
    def cpa_lock_type_id(self, value: bytes) -> None:
        """
        Set the CPA lock type id and save it.

        :param value: Row id in the ``cpa_lock_types`` table.
        :type value: bytes
        """

        self._stored_cpa_lock_type_id = value
        self._stored_cpa_lock_type = DefaultStoredValue

        self._table.update(self._db_id, cpa_lock_type_id=value)
        self._populate('cpa_lock_type_id')

    _stored_terminal_sizes: DefaultStoredValueType | list[float] = DefaultStoredValue

    @property
    @_check_types.do
    def terminal_sizes(self) -> list[float]:
        """
        The terminal sizes the housing takes.

        :returns: The sizes.
        :rtype: list[float]
        """

        if self._stored_terminal_sizes is DefaultStoredValue:
            value = self._table.select('terminal_sizes', id=self._db_id)[0][0]

            if not value.startswith('['):
                value = f'[{value}]'

            self._stored_terminal_sizes = eval(value)

        return list(self._stored_terminal_sizes)

    @terminal_sizes.setter
    @_check_types.do
    def terminal_sizes(self, value: list[float]) -> None:
        """
        Set the terminal sizes and save them.

        :param value: The new sizes.
        :type value: list[float]
        """

        self._stored_terminal_sizes = value
        self._table.update(self._db_id, terminal_sizes=str(value)[1:-1])
        self._populate('terminal_sizes')

    _stored_terminal_size_counts: DefaultStoredValueType | list[int] = DefaultStoredValue

    @property
    @_check_types.do
    def terminal_size_counts(self) -> list[int]:
        """
        The number of terminals of each size.

        :returns: The counts.
        :rtype: list[int]
        """

        if self._stored_terminal_size_counts is DefaultStoredValue:
            value = self._table.select('terminal_size_counts', id=self._db_id)[0][0]

            if not value.startswith('['):
                value = f'[{value}]'

            self._stored_terminal_size_counts = eval(value)

        return list(self._stored_terminal_size_counts)

    @terminal_size_counts.setter
    @_check_types.do
    def terminal_size_counts(self, value: list[int]) -> None:
        """
        Set the number of terminals of each size and save it.

        :param value: The new counts.
        :type value: list[int]
        """

        self._stored_terminal_size_counts = value
        self._table.update(self._db_id, terminal_size_counts=str(value)[1:-1])
        self._populate('terminal_size_counts')

    _stored_sealing: DefaultStoredValueType | bool = DefaultStoredValue

    @property
    @_check_types.do
    def sealing(self) -> bool:
        """
        Whether the housing is sealed.

        :returns: ``True`` when it is sealed.
        :rtype: bool
        """

        if self._stored_sealing is DefaultStoredValue:
            self._stored_sealing = bool(self._table.select('sealing', id=self._db_id)[0][0])

        return self._stored_sealing

    @sealing.setter
    @_check_types.do
    def sealing(self, value: bool) -> None:
        """
        Set whether the housing is sealed and save it.

        :param value: ``True`` when it is sealed.
        :type value: bool
        """

        self._stored_sealing = value
        self._table.update(self._db_id, sealing=int(value))
        self._populate('sealing')

    _stored_centerline: DefaultStoredValueType | float = DefaultStoredValue

    @property
    @_check_types.do
    def centerline(self) -> float:
        """
        The cavity pitch (centerline) in millimeters.

        :returns: The pitch.
        :rtype: float
        """

        if self._stored_centerline is DefaultStoredValue:
            self._stored_centerline = self._table.select('centerline', id=self._db_id)[0][0]

        return self._stored_centerline

    @centerline.setter
    @_check_types.do
    def centerline(self, value: float) -> None:
        """
        Set the cavity pitch and save it.

        :param value: The new pitch in millimeters.
        :type value: float
        """

        self._stored_centerline = value
        self._table.update(self._db_id, centerline=value)
        self._populate('centerline')

    _stored_rows: DefaultStoredValueType | int = DefaultStoredValue

    @property
    @_check_types.do
    def rows(self) -> int:
        """
        The number of cavity rows.

        :returns: The row count.
        :rtype: int
        """

        if self._stored_rows is DefaultStoredValue:
            self._stored_rows = self._table.select('rows', id=self._db_id)[0][0]

        return self._stored_rows

    @rows.setter
    @_check_types.do
    def rows(self, value: int) -> None:
        """
        Set the number of cavity rows and save it.

        :param value: The new count.
        :type value: int
        """

        self._stored_rows = value
        self._table.update(self._db_id, rows=value)
        self._populate('rows')

    _stored_num_pins: DefaultStoredValueType | int = DefaultStoredValue

    @property
    @_check_types.do
    def num_pins(self) -> int:
        """
        The number of pins.

        :returns: The pin count.
        :rtype: int
        """

        if self._stored_num_pins is DefaultStoredValue:
            self._stored_num_pins = self._table.select('num_pins', id=self._db_id)[0][0]

        return self._stored_num_pins

    @num_pins.setter
    @_check_types.do
    def num_pins(self, value: int) -> None:
        """
        Set the number of pins and save it.

        :param value: The new count.
        :type value: int
        """

        self._stored_num_pins = value
        self._table.update(self._db_id, num_pins=value)
        self._populate('num_pins')

    _stored_cavities: DefaultStoredValueType | list["_cavity.Cavity"] = DefaultStoredValue

    @property
    @_check_types.do
    def cavities(self) -> list["_cavity.Cavity"]:
        """
        The cavities of the housing, in ``idx`` order.

        Read once and cached; see :meth:`invalidate_cavities`.

        :returns: The cavity entries.
        :rtype: list[:class:`~harness_designer.database.global_db.cavity.Cavity`]
        """

        if self._stored_cavities is DefaultStoredValue:
            from . import cavity as _cavity_module

            cavities_table = self._table.db.cavities_table
            rows = cavities_table.select("id", "idx", housing_id=self._db_id)

            self._stored_cavities = [
                _cavity_module.Cavity(cavities_table, row[0])
                for row in sorted(rows, key=_operator.itemgetter(1))
            ]

        return list(self._stored_cavities)

    @_check_types.do
    def invalidate_cavities(self) -> None:
        """Force the next ``cavities`` access to re-query the database.

        Cavities are inserted/deleted directly through ``CavitiesTable``
        (see the housing editor dialog), not through a setter on this
        class, so anything that adds or removes a cavity row for this
        housing must call this afterward to keep the cached list in
        sync — including on a singleton reference obtained separately
        from the one that performed the mutation.
        """
        self._stored_cavities = DefaultStoredValue

    _stored_mesh_surfaces: DefaultStoredValueType | list = DefaultStoredValue

    @_check_types.do
    def build_model3d(self) -> _Union["_model3d.Model3D", None]:
        """
        Give a part that has no model one stitched from the piece files.

        The pieces (see :mod:`~harness_designer.shapes.generic_housing`) are
        stretched to the part's width, height and length, centered on that box and
        saved the way a downloaded model is, so a part is built once. A built
        model whose file is gone is built again.

        :returns: The new model, or ``None`` when nothing was built: the part has
                  its model, or lacks a gender, a pin count or a full size.
        :rtype: :class:`~harness_designer.database.global_db.model3d.Model3D` | None
        """

        model = self.model3d
        if model is not None and not (model.is_built and model.data_path is None):
            return None

        size = (self.width, self.height, self.length)
        # an unknown gender is stored as no gender at all
        gender = self.gender
        if gender is None or not self.num_pins or 0.0 in size:
            return None

        if gender.name not in ('Female', 'Male'):
            return None

        vertices, faces = _generic_housing.create(
            gender.name == 'Male', self.num_pins, self.rows)

        # 0 to 1 on every axis first, so the box comes out at exactly the part's size
        low = vertices.min(axis=0)
        vertices = (vertices - low) / (vertices.max(axis=0) - low)
        vertices = (vertices - 0.5) * np.array(size, dtype=np.float32)

        model = self._table.db.models3d_table.insert_built(
            f'generated://housing/{self.db_id.hex()}', vertices, faces)
        self.model3d_id = model.db_id

        return model

    @property
    @_check_types.do
    def mesh_surfaces(self) -> list | None:
        """
        Cached ``mesh_surface_picker.Surface`` list for this part's 3D model, or
        ``None`` if not yet computed this session.

        Purely an in-memory cache slot -- this class has no idea what a Surface even is,
        and doesn't compute anything itself.
        ``objects.objects_3d.housing.Housing.match_cavity_surfaces`` owns the
        compute-once/reuse logic; this property just gives it somewhere to put the
        result that's naturally shared across every placement of this same catalog part,
        since ``Housing`` instances are singletons per db_id (see ``_EntrySingleton`` in
        ``bases.py``) and the surface list is purely a function of the part's mesh
        geometry -- identical for every placement regardless of its own
        position/angle/scale.

        :returns: The cached surfaces, or ``None``.
        :rtype: list | None
        """

        if self._stored_mesh_surfaces is DefaultStoredValue:
            return None
        return self._stored_mesh_surfaces

    @mesh_surfaces.setter
    @_check_types.do
    def mesh_surfaces(self, value: list) -> None:
        """
        Keep the surface list computed for this part's 3D model.

        :param value: The surfaces. Nothing is written to the database.
        :type value: list
        """

        self._stored_mesh_surfaces = value

    _cover_position3d: bytes | None = None
    _stored_cover_position3d: DefaultStoredValueType | _point.Point = DefaultStoredValue

    @_check_types.do
    def __update_cover_position3d(self, point: _point.Point) -> None:
        """
        Save the cover position after the point has changed.

        :param point: The changed point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._table.update(self._db_id, cover_point3d=str(list(point.as_float)))
        self._populate('cover_position3d')

    @property
    @_check_types.do
    def cover_position3d(self) -> _point.Point:
        """
        Where the cover sits on the housing.

        Changing the returned point saves it.

        :returns: The position, relative to the housing.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_cover_position3d is DefaultStoredValue:
            if self._cover_position3d is None:
                self._cover_position3d = uuid.uuid4().bytes + b'3d'

            coords = eval(self._table.select('cover_point3d', id=self._db_id)[0][0])
            position = _point.Point(*coords, db_id=self._cover_position3d)
            position.bind(self.__update_cover_position3d)

            self._stored_cover_position3d = position

        return self._stored_cover_position3d

    _seal_position3d: bytes | None = None
    _stored_seal_position3d: DefaultStoredValueType | _point.Point = DefaultStoredValue

    @_check_types.do
    def __update_seal_position3d(self, point: _point.Point) -> None:
        """
        Save the seal position after the point has changed.

        :param point: The changed point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._table.update(self._db_id, seal_point3d=str(list(point.as_float)))
        self._populate('seal_position3d')

    @property
    @_check_types.do
    def seal_position3d(self) -> _point.Point:
        """
        Where the seal sits on the housing.

        Changing the returned point saves it.

        :returns: The position, relative to the housing.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_seal_position3d is DefaultStoredValue:
            if self._seal_position3d is None:
                self._seal_position3d = uuid.uuid4().bytes + b'3d'

            coords = eval(self._table.select('seal_point3d', id=self._db_id)[0][0])
            position = _point.Point(*coords, db_id=self._seal_position3d)
            position.bind(self.__update_seal_position3d)

            self._stored_seal_position3d = position

        return self._stored_seal_position3d
    
    _boot_position3d: bytes | None = None
    _stored_boot_position3d: DefaultStoredValueType | _point.Point = DefaultStoredValue

    @_check_types.do
    def __update_boot_position3d(self, point: _point.Point) -> None:
        """
        Save the boot position after the point has changed.

        :param point: The changed point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._table.update(self._db_id, boot_point3d=str(list(point.as_float)))
        self._populate('boot_position3d')

    @property
    @_check_types.do
    def boot_position3d(self) -> _point.Point:
        """
        Where the boot sits on the housing.

        Changing the returned point saves it.

        :returns: The position, relative to the housing.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_boot_position3d is DefaultStoredValue:
            if self._boot_position3d is None:
                self._boot_position3d = uuid.uuid4().bytes + b'3d'

            coords = eval(self._table.select('boot_point3d', id=self._db_id)[0][0])
            position = _point.Point(*coords, db_id=self._boot_position3d)
            position.bind(self.__update_boot_position3d)

            self._stored_boot_position3d = position

        return self._stored_boot_position3d
    
    _tpa_lock_1_position3d: bytes | None = None
    _stored_tpa_lock_1_position3d: DefaultStoredValueType | _point.Point = DefaultStoredValue

    @_check_types.do
    def __update_tpa_lock_1_position3d(self, point: _point.Point) -> None:
        """
        Save the first TPA lock position after the point has changed.

        :param point: The changed point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._table.update(self._db_id, tpa_lock_1_point3d=str(list(point.as_float)))
        self._populate('tpa_lock_1_position3d')

    @property
    @_check_types.do
    def tpa_lock_1_position3d(self) -> _point.Point:
        """
        Where the first TPA lock sits on the housing.

        Changing the returned point saves it.

        :returns: The position, relative to the housing.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_tpa_lock_1_position3d is DefaultStoredValue:
            if self._tpa_lock_1_position3d is None:
                self._tpa_lock_1_position3d = uuid.uuid4().bytes + b'3d'

            coords = eval(self._table.select('tpa_lock_1_point3d', id=self._db_id)[0][0])
            position = _point.Point(*coords, db_id=self._tpa_lock_1_position3d)
            position.bind(self.__update_tpa_lock_1_position3d)

            self._stored_tpa_lock_1_position3d = position

        return self._stored_tpa_lock_1_position3d

    _tpa_lock_2_position3d: bytes | None = None
    _stored_tpa_lock_2_position3d: DefaultStoredValueType | _point.Point = DefaultStoredValue

    @_check_types.do
    def __update_tpa_lock_2_position3d(self, point: _point.Point) -> None:
        """
        Save the second TPA lock position after the point has changed.

        :param point: The changed point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._table.update(self._db_id, tpa_lock_2_point3d=str(list(point.as_float)))
        self._populate('tpa_lock_2_position3d')

    @property
    @_check_types.do
    def tpa_lock_2_position3d(self) -> _point.Point:
        """
        Where the second TPA lock sits on the housing.

        Changing the returned point saves it.

        :returns: The position, relative to the housing.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_tpa_lock_2_position3d is DefaultStoredValue:
            if self._tpa_lock_2_position3d is None:
                self._tpa_lock_2_position3d = uuid.uuid4().bytes + b'3d'

            coords = eval(self._table.select('tpa_lock_2_point3d', id=self._db_id)[0][0])
            position = _point.Point(*coords, db_id=self._tpa_lock_2_position3d)
            position.bind(self.__update_tpa_lock_2_position3d)

            self._stored_tpa_lock_2_position3d = position

        return self._stored_tpa_lock_2_position3d

    _cpa_lock_position3d: bytes | None = None
    _stored_cpa_lock_position3d: DefaultStoredValueType | _point.Point = DefaultStoredValue

    @_check_types.do
    def __update_cpa_lock_position3d(self, point: _point.Point) -> None:
        """
        Save the CPA lock position after the point has changed.

        :param point: The changed point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._table.update(self._db_id, cpa_lock_point3d=str(list(point.as_float)))
        self._populate('cpa_lock_position3d')

    @property
    @_check_types.do
    def cpa_lock_position3d(self) -> _point.Point:
        """
        Where the CPA lock sits on the housing.

        Changing the returned point saves it.

        :returns: The position, relative to the housing.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_cpa_lock_position3d is DefaultStoredValue:
            if self._cpa_lock_position3d is None:
                self._cpa_lock_position3d = uuid.uuid4().bytes + b'3d'

            coords = eval(self._table.select('cpa_lock_point3d', id=self._db_id)[0][0])
            position = _point.Point(*coords, db_id=self._cpa_lock_position3d)
            position.bind(self.__update_cpa_lock_position3d)

            self._stored_cpa_lock_position3d = position

        return self._stored_cpa_lock_position3d

    _angle3d_db_id: bytes | None = None
    _stored_angle3d: DefaultStoredValueType | _angle.Angle = DefaultStoredValue

    @_check_types.do
    def __update_angle3d(self, angle: _angle.Angle) -> None:
        """
        Save the 3D angle after it has changed.

        Nothing is written when the angle holds a NaN.

        :param angle: The changed angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        quat = str(list(angle.as_quat_float))
        euler = str(list(angle.as_euler_float))

        if 'nan' in euler or 'nan' in quat:
            return

        self._table.update(self._db_id, quat3d=quat)
        self._table.update(self._db_id, angle3d=euler)
        self._populate('angle3d')

    @property
    @_check_types.do
    def angle3d(self) -> _angle.Angle:
        """
        The 3D angle stored for the housing part.

        Changing the returned angle saves it.

        :returns: The angle.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        if self._stored_angle3d is DefaultStoredValue:
            if self._angle3d_db_id is None:
                self._angle3d_db_id = uuid.uuid4().bytes

            quat = eval(self._table.select('quat3d', id=self._db_id)[0][0])
            euler_angle = eval(self._table.select('angle3d', id=self._db_id)[0][0])

            angle = _angle.Angle.from_quat(quat, euler_angle, db_id=self._angle3d_db_id)
            angle.bind(self.__update_angle3d)

            self._stored_angle3d = angle

        return self._stored_angle3d


class HousingControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor for a catalog housing.
    """

    @_check_types.do
    def set_obj(self, db_obj: Housing | None) -> None:
        """
        Show a housing in the editor.

        Only the visible tab is filled now; each other tab is filled when it is first
        shown.

        :param db_obj: The housing to edit, or ``None`` to clear the editor.
        :type db_obj: :class:`Housing` | None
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
            self.weight_ctrl.set_obj(self.db_obj)
            self.part_number_ctrl.set_obj(self.db_obj)
            self.description_ctrl.set_obj(self.db_obj)
            self.gender_ctrl.set_obj(self.db_obj)
            self.color_ctrl.set_obj(self.db_obj)
            self.direction_ctrl.set_obj(self.db_obj)
        elif page is self.manufacturer_page:
            self.manufacturer_page.set_obj(self.db_obj)
        elif page is self.family_page:
            self.family_page.set_obj(self.db_obj)
        elif page is self.series_page:
            self.series_page.set_obj(self.db_obj)
        elif page is self.dimensions_page:
            self.dimensions_page.set_obj(self.db_obj)
        elif page is self.temperature_page:
            self.temperature_page.set_obj(self.db_obj)
        elif page is self.cavity_lock_page:
            self.cavity_lock_page.set_obj(self.db_obj)
        elif page is self.resources_page:
            self.resources_page.set_obj(self.db_obj)
        elif page is self.model3d_page:
            self.model3d_page.set_obj(self.db_obj)
        elif page is self._housings_page:
            self.compat_housings_ctrl.set_obj(self.db_obj)
        elif page is self._terminal_page:
            self.compat_terminals_ctrl.set_obj(self.db_obj)
            if self.db_obj is not None:
                self.terminal_sizes_ctrl.SetValue(self.db_obj.terminal_sizes)
                self.terminal_size_count_ctrl.SetValue(self.db_obj.terminal_size_counts)
                self.pitch_ctrl.SetValue(self.db_obj.centerline)
                self.rows_ctrl.SetValue(self.db_obj.rows)
                self.pin_count_ctrl.SetValue(self.db_obj.num_pins)
        elif page is self._seals_page:
            self.compat_seals_ctrl.set_obj(self.db_obj)
            if self.db_obj is not None:
                self.db_obj.table.execute('SELECT name FROM seal_types;')
                rows = self.db_obj.table.fetchall()
                self.seal_type_choices = sorted([item[0] for item in rows])
                self.seal_type_ctrl.SetItems(self.seal_type_choices)
                self.seal_type_ctrl.SetValue(self.db_obj.seal_type.name)
                self.sealing_ctrl.SetValue(self.db_obj.sealing)
                self.seal_ctrl.SetValue(self.db_obj.seal_position3d)
        elif page is self._tpas_page:
            if self.db_obj is not None:
                self.compat_tpas_ctrl.SetValue(self.db_obj.compat_tpas_array)
                self.tpa_lock_1_ctrl.SetValue(self.db_obj.tpa_lock_1_position3d)
                self.tpa_lock_2_ctrl.SetValue(self.db_obj.tpa_lock_2_position3d)
        elif page is self._cpas_page:
            if self.db_obj is not None:
                self.compat_cpas_ctrl.SetValue(self.db_obj.compat_cpas_array)
                self.cpa_lock_ctrl.SetValue(self.db_obj.cpa_lock_position3d)
        elif page is self._boots_page:
            if self.db_obj is not None:
                self.compat_boots_ctrl.SetValue(self.db_obj.compat_boots_array)
                self.boot_ctrl.SetValue(self.db_obj.boot_position3d)
        elif page is self._covers_page:
            if self.db_obj is not None:
                self.compat_covers_ctrl.SetValue(self.db_obj.compat_covers_array)
                self.cover_ctrl.SetValue(self.db_obj.cover_position3d)
        elif page is self._cavities_page:
            while self.cavities_notebook.count():
                self.cavities_notebook.removeTab(0)
            for p in self.cavity_pages:
                p.setParent(self.db_obj.table.db.mainframe)
                p.hide()
            self.cavity_pages = []
            if self.db_obj is not None:
                for i, cavity in enumerate(self.db_obj.cavities):
                    if cavity is None:
                        continue
                    ctrl = self.db_obj.table.db.cavities_table.get_control(i)
                    ctrl.setParent(self.cavities_notebook)
                    self.cavities_notebook.addTab(ctrl, ctrl.GetLabel())
                    ctrl.set_obj(cavity)
                    self.cavity_pages.append(ctrl)
        self._tab_loaded[index] = True

    @_check_types.do
    def _on_seal_type(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Apply the seal type chosen or typed in the editor.

        A name that is not found in the ``seal_types`` table is added to it and to
        the choices.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        name = evt.GetValue()
        self.db_obj.table.execute('SELECT id FROM seal_types WHERE name="{name}";')
        rows = self.db_obj.table.fetchall()

        if rows:
            db_id = rows[0][0]
        else:
            from ..create_database.seal_types import CATEGORIES as _seal_categories
            from PySide6 import QtWidgets

            category, ok = QtWidgets.QInputDialog.getItem(
                self.seal_type_ctrl, 'New Seal Type',
                f'"{name}" is a new seal type -- what category is it?',
                list(_seal_categories), editable=False)

            if not ok:
                return

            db_obj = self.db_obj.table.db.seal_types_table.insert(name, category)
            db_id = db_obj.db_id

            self.seal_type_choices.append(name)
            self.seal_type_choices.sort()

            self.seal_type_ctrl.SetItems(self.seal_type_choices)
            self.seal_type_ctrl.SetValue(name)

        self.db_obj.seal_type_id = db_id

    @_check_types.do
    def _on_sealing(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save an edited sealed flag to the housing.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.sealing = value

    @_check_types.do
    def _on_compat_tpas(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Save an edited list of compatible TPA locks to the housing.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        compat_tpas = evt.GetValue()
        self.db_obj.compat_tpas_array = compat_tpas

    @_check_types.do
    def _on_compat_cpas(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Save an edited list of compatible CPA locks to the housing.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        compat_cpas = evt.GetValue()
        self.db_obj.compat_cpas_array = compat_cpas

    @_check_types.do
    def _on_compat_boots(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Save an edited list of compatible boots to the housing.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        compat_boots = evt.GetValue()
        self.db_obj.compat_boots_array = compat_boots

    @_check_types.do
    def _on_compat_covers(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Save an edited list of compatible covers to the housing.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        compat_covers = evt.GetValue()
        self.db_obj.compat_covers_array = compat_covers

    @_check_types.do
    def _on_terminal_sizes(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save edited terminal sizes to the housing.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self.db_obj.terminal_sizes = evt.GetValue()

    @_check_types.do
    def _on_terminal_size_count(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save edited terminal size counts to the housing.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self.db_obj.terminal_size_counts = evt.GetValue()

    @_check_types.do
    def _on_pitch(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save an edited cavity pitch to the housing.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self.db_obj.centerline = evt.GetValue()

    @_check_types.do
    def _on_rows(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save an edited row count to the housing.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self.db_obj.rows = evt.GetValue()

    @_check_types.do
    def _on_pin_count(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save an edited pin count to the housing.

        :param evt: Property change event holding the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self.db_obj.num_pins = evt.GetValue()

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the tabs and controls of the editor.

        :param parent: Parent widget.
        :type parent: :class:`PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Housing | None = None

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self.manufacturer_page = ManufacturerControl(self)
        self.family_page = FamilyControl(self)
        self.series_page = SeriesControl(self)
        self.resources_page = ResourcesControl(self)
        self.dimensions_page = DimensionControl(self)
        self.cavity_lock_page = CavityLockControl(self)
        self.temperature_page = TemperatureControl(self)

        self.weight_ctrl = WeightControl(self.dimensions_page)

        self.dimensions_page.addWidget(self.weight_ctrl)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')
        self.part_number_ctrl = PartNumberControl(general_page)
        self.description_ctrl = DescriptionControl(general_page)
        self.gender_ctrl = GenderControl(general_page)
        self.color_ctrl = ColorControl(general_page)
        self.direction_ctrl = DirectionControl(general_page)

        general_page.addWidget(self.part_number_ctrl)
        general_page.addWidget(self.description_ctrl)
        general_page.addWidget(self.gender_ctrl)
        general_page.addWidget(self.color_ctrl)
        general_page.addWidget(self.direction_ctrl)

        self._housings_page = housings_page = _prop_ctrls.Category(self, 'Housings')
        self.compat_housings_ctrl = CompatHousingsControl(housings_page)

        housings_page.addWidget(self.compat_housings_ctrl)

        self._terminal_page = terminal_page = _prop_ctrls.Category(self, 'Terminals')
        self.compat_terminals_ctrl = CompatTerminalsControl(terminal_page)

        terminal_page.addWidget(self.compat_terminals_ctrl)

        self.terminal_sizes_ctrl = _prop_ctrls.ArrayFloatProperty(
            terminal_page, 'Terminal Sizes')

        terminal_page.addWidget(self.terminal_sizes_ctrl)

        self.terminal_sizes_ctrl.propertyChanged.connect(self._on_terminal_sizes)

        self.terminal_size_count_ctrl = _prop_ctrls.ArrayIntProperty(
            terminal_page, 'Terminal Size Counts')

        terminal_page.addWidget(self.terminal_size_count_ctrl)

        self.terminal_size_count_ctrl.propertyChanged.connect(self._on_terminal_size_count)

        self.pitch_ctrl = _prop_ctrls.FloatProperty(
            terminal_page, 'Pitch', min_value=0.01,
            max_value=999.9, increment=0.01, units='mm')

        terminal_page.addWidget(self.pitch_ctrl)

        self.pitch_ctrl.propertyChanged.connect(self._on_pitch)

        self.rows_ctrl = _prop_ctrls.IntProperty(
            terminal_page, 'Rows', min_value=1, max_value=999)

        terminal_page.addWidget(self.rows_ctrl)

        self.rows_ctrl.propertyChanged.connect(self._on_rows)

        self.pin_count_ctrl = _prop_ctrls.IntProperty(
            terminal_page, 'Pin Count', min_value=1, max_value=999)

        terminal_page.addWidget(self.pin_count_ctrl)

        self.pin_count_ctrl.propertyChanged.connect(self._on_pin_count)

        self._seals_page = seals_page = _prop_ctrls.Category(self, 'Seals')

        self.compat_seals_ctrl = CompatSealsControl(seals_page)

        seals_page.addWidget(self.compat_seals_ctrl)

        self.sealing_ctrl = _prop_ctrls.BoolProperty(seals_page, 'Sealing')

        seals_page.addWidget(self.sealing_ctrl)

        self.sealing_ctrl.propertyChanged.connect(self._on_sealing)

        self.seal_type_choices: list[str] = []
        self.seal_type_ctrl = _prop_ctrls.ComboBoxProperty(
            seals_page, 'Seal Type')

        seals_page.addWidget(self.seal_type_ctrl)

        self.seal_type_ctrl.propertyChanged.connect(self._on_seal_type)

        self.seal_ctrl = _prop_ctrls.PositionProperty(seals_page, 'Seal', axes='xyz')

        seals_page.addWidget(self.seal_ctrl)

        self._tpas_page = tpas_page = _prop_ctrls.Category(self, 'TPA Locks')

        self.compat_tpas_ctrl = _prop_ctrls.ArrayStringProperty(tpas_page, 'Compatible TPA Locks')

        tpas_page.addWidget(self.compat_tpas_ctrl)

        self.compat_tpas_ctrl.propertyChanged.connect(self._on_compat_tpas)

        self.tpa_lock_1_ctrl = _prop_ctrls.PositionProperty(tpas_page, 'TPA Lock 1', axes='xyz')

        tpas_page.addWidget(self.tpa_lock_1_ctrl)

        self.tpa_lock_2_ctrl = _prop_ctrls.PositionProperty(tpas_page, 'TPA Lock 2', axes='xyz')

        tpas_page.addWidget(self.tpa_lock_2_ctrl)

        self._cpas_page = cpas_page = _prop_ctrls.Category(self, 'CPA Locks')

        self.compat_cpas_ctrl = _prop_ctrls.ArrayStringProperty(cpas_page, 'Compatible CPA Locks')

        cpas_page.addWidget(self.compat_cpas_ctrl)

        self.compat_cpas_ctrl.propertyChanged.connect(self._on_compat_cpas)

        self.cpa_lock_ctrl = _prop_ctrls.PositionProperty(cpas_page, 'CPA Lock', axes='xyz')

        cpas_page.addWidget(self.cpa_lock_ctrl)

        self._boots_page = boots_page = _prop_ctrls.Category(self, 'Boots')

        self.compat_boots_ctrl = _prop_ctrls.ArrayStringProperty(boots_page, 'Compatible Boots')

        boots_page.addWidget(self.compat_boots_ctrl)

        self.compat_boots_ctrl.propertyChanged.connect(self._on_compat_boots)
        self.boot_ctrl = _prop_ctrls.PositionProperty(boots_page, 'Boot', axes='xyz')

        boots_page.addWidget(self.boot_ctrl)

        self._covers_page = covers_page = _prop_ctrls.Category(self, 'Covers')

        self.compat_covers_ctrl = _prop_ctrls.ArrayStringProperty(covers_page, 'Compatible Covers')

        covers_page.addWidget(self.compat_covers_ctrl)

        self.compat_covers_ctrl.propertyChanged.connect(self._on_compat_covers)
        self.cover_ctrl = _prop_ctrls.PositionProperty(covers_page, 'Cover', axes='xyz')

        covers_page.addWidget(self.cover_ctrl)

        self._cavities_page = cavities_page = _prop_ctrls.Category(self, 'Cavities')
        self.cavities_notebook = QtWidgets.QTabWidget(cavities_page)
        self.cavities_notebook.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.cavities_notebook.setUsesScrollButtons(True)
        self.cavity_pages = []

        cavities_page.addWidget(self.cavities_notebook)

        self.model3d_page = Model3DControl(self)

        for page in (
            general_page,
            self.manufacturer_page,
            self.series_page,
            self.family_page,
            self.dimensions_page,
            self.temperature_page,
            self.cavity_lock_page,
            self.resources_page,
            housings_page,
            terminal_page,
            seals_page,
            tpas_page,
            cpas_page,
            boots_page,
            covers_page,
            cavities_page,
            self.model3d_page
        ):

            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
