# © 2025-2026 Kevin G. Schlosser

"""
Schema and insert helpers for connector housings.

Holds the table definition for the catalog table ``housings`` and for the
project table ``pjt_housings``, whose rows are the placed instances of those
parts, together with the functions that insert rows.

The ``housings`` table is the largest and most referenced catalog table. Lookup
columns that have no value hold the nil id; ``seal_type_id`` is the exception
and may be ``NULL``.
"""

from typing import TYPE_CHECKING

import os
import json

from . import manufacturers as _manufacturers
from . import series as _series
from . import families as _families
from . import colors as _colors
from . import images as _images
from . import datasheets as _datasheets
from . import cads as _cads
from . import models3d as _models3d
from . import directions as _directions
from . import temperatures as _temperatures
from . import cavity_locks as _cavity_locks
from . import genders as _genders
from . import ip_ratings as _ip_ratings
from . import cpa_lock_types as _cpa_lock_types
from . import seal_types as _seal_types
from . import projects as _projects
from . import points3d as _points3d
from . import points2d as _points2d
from . import points_pegboard as _points_pegboard
from .. import db_connectors as _con
from ... import logger as _logger
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen
    from ..db_connectors import base as _connector_base


@_check_types.do
def add_housing(con: "_connector_base.ConnectorBase", part_number: str,
                description: str, mfg: str | None = None,
                family: str | None = None, series: str | None = None,
                color: str | None = None, image: str | None = None,
                datasheet: str | None = None, cad: str | None = None,
                min_temp: str | None = None, max_temp: str | None = None,
                model3d: str | None = None, direction: str | None = None,
                gender: str | None = None, cavity_lock: str | None = None,
                ip_rating: str = 'IP00', seal_type: str | None = None,
                cpa_lock_type: str | None = None, sealing: int = 0, rows: int = 0,
                num_pins: int = 0, terminal_sizes: list[float] | None = None,
                terminal_size_counts: list[int] | None = None,
                centerline: float = 0.0, compat_cpas: list[str] | None = None,
                compat_tpas: list[str] | None = None,
                compat_covers: list[str] | None = None,
                compat_terminals: list[str] | None = None,
                compat_seals: list[str] | None = None,
                compat_housings: list[str] | None = None,
                compat_boots: list[str] | None = None, length: float = 0.0,
                width: float = 0.0, height: float = 0.0, weight: float = 0.0,
                cover_point3d: list[float] | None = None,
                seal_point3d: list[float] | None = None,
                boot_point3d: list[float] | None = None,
                tpa_lock_1_point3d: list[float] | None = None,
                tpa_lock_2_point3d: list[float] | None = None,
                cpa_lock_point3d: list[float] | None = None,
                commit: bool = True) -> bytes:

    """
    Insert one connector housing into the ``housings`` table.

    Names for the manufacturer and other lookup values are turned into row ids,
    adding lookup rows where needed. The manufacturer, family and series names
    are first cleaned up with
    :func:`~harness_designer.database.create_database.manufacturers.inspect_mfg_fam_series`.
    When ``description`` is empty one is built from the manufacturer, family,
    series, cavity count, gender and terminal sizes.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param part_number: Part number, unique within the table.
    :type part_number: str

    :param description: Description of the part. Built from the other values
                        when empty.
    :type description: str

    :param mfg: Manufacturer name; the manufacturer row is added when it is
                missing.
    :type mfg: str | None

    :param family: Product family of that manufacturer, added when missing.
    :type family: str | None

    :param series: Product series of that manufacturer, added when missing.
    :type series: str | None

    :param color: Colour name looked up in ``colors``. A name that is not there
                  is logged and stored as the nil id.
    :type color: str | None

    :param image: Image URL or local file, see
                  :func:`~harness_designer.database.create_database.images.get_image_id`.
    :type image: str | None

    :param datasheet: Datasheet URL or local file.
    :type datasheet: str | None

    :param cad: CAD file URL or local file.
    :type cad: str | None

    :param min_temp: Minimum temperature such as ``"-40°C"``; the temperature
                     row is added when missing.
    :type min_temp: str | None

    :param max_temp: Maximum temperature such as ``"+125°C"``; the temperature
                     row is added when missing.
    :type max_temp: str | None

    :param model3d: 3D model URL or local file.
    :type model3d: str | None

    :param direction: Direction name, added when missing.
    :type direction: str | None

    :param gender: Gender name, added when missing.
    :type gender: str | None

    :param cavity_lock: Cavity lock name, added when missing.
    :type cavity_lock: str | None

    :param ip_rating: IP rating text; an unknown rating is stored as the nil id.
    :type ip_rating: str

    :param seal_type: Name of the seal type, or ``None`` when the housing has
                      none.
    :type seal_type: str | None

    :param cpa_lock_type: Name of the CPA lock type, added when missing.
    :type cpa_lock_type: str | None

    :param sealing: Whether the housing is sealed, stored as an integer.
    :type sealing: int

    :param rows: Number of cavity rows.
    :type rows: int

    :param num_pins: Number of cavities.
    :type num_pins: int

    :param terminal_sizes: Terminal sizes in mm the housing takes.
    :type terminal_sizes: list[float] | None

    :param terminal_size_counts: Counts that go with ``terminal_sizes``.
    :type terminal_size_counts: list[int] | None

    :param centerline: Centerline value.
    :type centerline: float

    :param compat_cpas: Compatible CPA locks, stored as one comma separated
                        string.
    :type compat_cpas: list[str] | None

    :param compat_tpas: Compatible TPA locks, stored as one comma separated
                        string.
    :type compat_tpas: list[str] | None

    :param compat_covers: Compatible covers, stored as one comma separated
                          string.
    :type compat_covers: list[str] | None

    :param compat_terminals: Compatible terminals, stored as one comma separated
                             string. ``None`` means none.
    :type compat_terminals: list[str] | None

    :param compat_seals: Compatible seals, stored as one comma separated string.
    :type compat_seals: list[str] | None

    :param compat_housings: Compatible housings, stored as one comma separated
                            string. ``None`` means none.
    :type compat_housings: list[str] | None

    :param compat_boots: Compatible boots, stored as one comma separated string.
    :type compat_boots: list[str] | None

    :param length: Length of the part.
    :type length: float

    :param width: Width of the part.
    :type width: float

    :param height: Height of the part.
    :type height: float

    :param weight: Weight of the part.
    :type weight: float

    :param cover_point3d: Position ``[x, y, z]`` of the cover on the housing.
                          ``None`` stores the origin, as for the other accessory
                          positions.
    :type cover_point3d: list[float] | None

    :param seal_point3d: Position of the seal on the housing.
    :type seal_point3d: list[float] | None

    :param boot_point3d: Position of the boot on the housing.
    :type boot_point3d: list[float] | None

    :param tpa_lock_1_point3d: Position of the first TPA lock.
    :type tpa_lock_1_point3d: list[float] | None

    :param tpa_lock_2_point3d: Position of the second TPA lock.
    :type tpa_lock_2_point3d: list[float] | None

    :param cpa_lock_point3d: Position of the CPA lock.
    :type cpa_lock_point3d: list[float] | None

    :param commit: Whether to commit the insert.
    :type commit: bool

    :returns: The 16 byte id of the new row. ``None`` is returned when
              ``commit`` is false.
    :rtype: bytes
    """

    mfg, family, series = _manufacturers.inspect_mfg_fam_series(mfg, family, series)

    if terminal_size_counts is None:
        terminal_size_counts = []

    if terminal_sizes is None:
        terminal_sizes = []

    if compat_cpas is None:
        compat_cpas = []

    if compat_tpas is None:
        compat_tpas = []

    if compat_covers is None:
        compat_covers = []

    if compat_terminals is None:
        compat_terminals = []

    if compat_seals is None:
        compat_seals = []

    if compat_housings is None:
        compat_housings = []

    if compat_boots is None:
        compat_boots = []

    if cover_point3d is None:
        cover_point3d = [0.0, 0.0, 0.0]

    if seal_point3d is None:
        seal_point3d = [0.0, 0.0, 0.0]

    if boot_point3d is None:
        boot_point3d = [0.0, 0.0, 0.0]

    if tpa_lock_1_point3d is None:
        tpa_lock_1_point3d = [0.0, 0.0, 0.0]

    if tpa_lock_2_point3d is None:
        tpa_lock_2_point3d = [0.0, 0.0, 0.0]

    if cpa_lock_point3d is None:
        cpa_lock_point3d = [0.0, 0.0, 0.0]

    mfg_id = _manufacturers.get_mfg_id(con, mfg)
    family_id = _families.get_family_id(con, family, mfg_id)
    series_id = _series.get_series_id(con, series, mfg_id)
    direction_id = _directions.get_direction_id(con, direction)
    color_id = _colors.get_color_id(con, color)

    min_temp_id = _temperatures.get_temperature_id(con, min_temp)
    max_temp_id = _temperatures.get_temperature_id(con, max_temp)

    cavity_lock_id = _cavity_locks.get_cavity_lock_id(con, cavity_lock)
    gender_id = _genders.get_gender_id(con, gender)
    image_id = _images.get_image_id(con, image)
    cad_id = _cads.get_cad_id(con, cad)
    datasheet_id = _datasheets.get_datasheet_id(con, datasheet)
    model3d_id = _models3d.get_model3d_id(con, model3d)
    ip_rating_id = _ip_ratings.get_ip_rating_id(con, ip_rating)
    seal_type_id = _seal_types.get_seal_type_id(con, seal_type)
    cpa_lock_type_id = _cpa_lock_types.get_cpa_lock_type_id(con, cpa_lock_type)

    if not description:
        description = mfg

        if family:
            description += f' {family}'

        if series:
            description += f' {series}'

        if num_pins:
            description += f' {num_pins} cavity'

        if gender:
            description += f' {gender}'

        if terminal_sizes:
            for t_size in terminal_sizes:
                description += f' {t_size}mm'

        description += ' Housing'

    compat_cpas_str = ', '.join(compat_cpas)
    compat_tpas_str = ', '.join(compat_tpas)
    compat_covers_str = ', '.join(compat_covers)
    compat_terminals_str = ', '.join(compat_terminals)
    compat_seals_str = ', '.join(compat_seals)
    compat_housings_str = ', '.join(compat_housings)
    compat_boots_str = ', '.join(compat_boots)

    new_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO housings (id, part_number, description, mfg_id, '
                'family_id, series_id, color_id, image_id, datasheet_id, cad_id, '
                'min_temp_id, max_temp_id, model3d_id, direction_id, gender_id, '
                'cavity_lock_id, ip_rating_id, seal_type_id, cpa_lock_type_id, sealing, '
                'rows, num_pins, terminal_sizes, terminal_size_counts, centerline, '
                'compat_cpas, compat_tpas, compat_covers, compat_terminals, '
                'compat_seals, compat_housings, compat_boots, length, width, height, '
                'weight, cover_point3d, seal_point3d, boot_point3d, tpa_lock_1_point3d, '
                'tpa_lock_2_point3d, cpa_lock_point3d) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '
                '?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);',
                (new_id, part_number, description, mfg_id, family_id, series_id,
                 color_id, image_id, datasheet_id, cad_id, min_temp_id, max_temp_id,
                 model3d_id, direction_id, gender_id, cavity_lock_id, ip_rating_id,
                 seal_type_id, cpa_lock_type_id, sealing, rows, num_pins,
                 str(terminal_sizes), str(terminal_size_counts), centerline,
                 compat_cpas_str, compat_tpas_str, compat_covers_str,
                 compat_terminals_str, compat_seals_str, compat_housings_str,
                 compat_boots_str, length, width, height, weight, str(cover_point3d),
                 str(seal_point3d), str(boot_point3d), str(tpa_lock_1_point3d),
                 str(tpa_lock_2_point3d), str(cpa_lock_point3d)))

    _logger.database(f'housing added "{part_number}"')

    if commit:
        con.commit()
        return new_id


@_check_types.do
def add_housings(con: "_connector_base.ConnectorBase",
                 data: tuple[dict] | list[dict]) -> None:

    """
    Add several housings to the ``housings`` table.

    Calls :func:`add_housing` once per entry, so each row is committed by
    itself.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param data: One dict of keyword arguments for :func:`add_housing` per row,
                 without ``con``.
    :type data: tuple[dict] | list[dict]
    """

    for line in data:
        add_housing(con, **line)


@_check_types.do
def add_records(con: "_connector_base.ConnectorBase",  # NOQA
                splash: "_splash_screen.Splash", data_path: str) -> None:  # NOQA

    """
    Refuse to seed the ``housings`` table.

    The application does not seed the ``housings`` table any more, so this
    always raises. None of the arguments are used.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param splash: Splash screen. Not used.
    :type splash: :class:`~harness_designer.splash_screen.Splash`

    :param data_path: Folder of the seed data. Not used.
    :type data_path: str

    :raises NotImplementedError: Always.
    """

    raise NotImplementedError


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'housings',
    id_field,
    _con.TextField('part_number', is_unique=True, no_null=True),
    _con.TextField('description', default='""', no_null=True),
    _con.UUIDField('mfg_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_manufacturers.table,
                                                     _manufacturers.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('family_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_families.table,
                                                     _families.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('series_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_series.table,
                                                     _series.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('color_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_colors.table,
                                                     _colors.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('image_id', default='NULL',
                   references=_con.SQLFieldReference(_images.table,
                                                     _images.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('datasheet_id', default='NULL',
                   references=_con.SQLFieldReference(_datasheets.table,
                                                     _datasheets.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('cad_id', default='NULL',
                   references=_con.SQLFieldReference(_cads.table,
                                                     _cads.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('min_temp_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_temperatures.table,
                                                     _temperatures.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('max_temp_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_temperatures.table,
                                                     _temperatures.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('model3d_id', default='NULL',
                   references=_con.SQLFieldReference(_models3d.table,
                                                     _models3d.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('gender_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_genders.table,
                                                     _genders.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('direction_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_directions.table,
                                                     _directions.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('cavity_lock_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_cavity_locks.table,
                                                     _cavity_locks.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('ip_rating_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_ip_ratings.table,
                                                     _ip_ratings.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    # Genuinely nullable (SQL NULL, no nil-UUID sentinel default) --
    # unlike this table's other lookup FKs, a housing legitimately may
    # have no seal type at all, and seal_types no longer carries a
    # placeholder "None"/"Unknown" row for a sentinel to point at (see
    # create_database.seal_types.get_seal_type_id's own docstring).
    _con.UUIDField('seal_type_id',
                   references=_con.SQLFieldReference(_seal_types.table,
                                                     _seal_types.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('cpa_lock_type_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_cpa_lock_types.table,
                                                     _cpa_lock_types.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.IntField('sealing', default='0', no_null=True),
    _con.IntField('rows', default='0', no_null=True),
    _con.IntField('num_pins', default='0', no_null=True),
    _con.TextField('terminal_sizes', default='""', no_null=True),
    _con.TextField('terminal_size_counts', default='""', no_null=True),
    _con.FloatField('centerline', default='"0.0"', no_null=True),
    _con.TextField('compat_cpas', default='""', no_null=True),
    _con.TextField('compat_tpas', default='""', no_null=True),
    _con.TextField('compat_covers', default='""', no_null=True),
    _con.TextField('compat_terminals', default='""', no_null=True),
    _con.TextField('compat_seals', default='""', no_null=True),
    _con.TextField('compat_housings', default='""', no_null=True),
    _con.TextField('compat_boots', default='""', no_null=True),
    _con.FloatField('length', default='"0.0"', no_null=True),
    _con.FloatField('width', default='"0.0"', no_null=True),
    _con.FloatField('height', default='"0.0"', no_null=True),
    _con.FloatField('weight', default='"0.0"', no_null=True),
    _con.TextField('cover_point3d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('seal_point3d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('boot_point3d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('tpa_lock_1_point3d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('tpa_lock_2_point3d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('cpa_lock_point3d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('quat3d', default='"[1.0, 0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('angle3d', default='"[0.0, 0.0, 0.0]"', no_null=True)
)


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_housings',
    pjt_id_field,
    _con.UUIDField('part_id', no_null=True,
                   references=_con.SQLFieldReference(table,
                                                     id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('cover_point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('seal_point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('seal_point_pegboard_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('boot_point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('tpa_lock_1_point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('tpa_lock_2_point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('cpa_lock_point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('point3d_id', no_null=True,
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('point2d_id', no_null=True,
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('point_pegboard_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('table_point_peg_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.IntField('table_hidden', default='0', no_null=True),
    _con.TextField('quat_pegboard', default='"[1.0, 0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('angle_pegboard', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.UUIDField('scale3d_id', default='NULL',
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('scale_pegboard_id', default='NULL',
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.TextField('name', default='""', no_null=True),
    _con.TextField('notes', default='""', no_null=True),
    _con.TextField('quat2d', default='"[1.0, 0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('angle2d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('size2d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('quat3d', default='"[1.0, 0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('angle3d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.IntField('is_visible2d', default='1', no_null=True),
    _con.IntField('is_visible3d', default='1', no_null=True),
    _con.IntField('is_visible_pegboard', default='1', no_null=True),
    _con.IntField('smooth', default='NULL')
)
