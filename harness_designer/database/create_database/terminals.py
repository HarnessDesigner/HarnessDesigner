# © 2025-2026 Kevin G. Schlosser

"""
Schema and insert helpers for terminals.

Holds the table definition for the catalog table ``terminals`` and for the
project table ``pjt_terminals``, whose rows are the placed instances of those
parts, together with the functions that insert rows.
"""

from typing import TYPE_CHECKING

import os
import json

from . import manufacturers as _manufacturers
from . import series as _series
from . import families as _families
from . import images as _images
from . import datasheets as _datasheets
from . import cads as _cads
from . import genders as _genders
from . import platings as _platings
from . import cavity_locks as _cavity_locks
from . import temperatures as _temperatures
from . import colors as _colors
from . import models3d as _models3d
from . import projects as _projects
from . import points3d as _points3d
from . import points2d as _points2d
from . import points_pegboard as _points_pegboard
from . import circuits as _circuits
from . import cavities as _cavities
from .. import db_connectors as _con
from ... import logger as _logger
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen
    from ..db_connectors import base as _connector_base


@_check_types.do
def add_terminal(con: "_connector_base.ConnectorBase", part_number: str,
                 description: str, mfg: str | None = None,
                 family: str | None = None, series: str | None = None,
                 color: str | None = None, image: str | None = None,
                 datasheet: str | None = None, cad: str | None = None,
                 min_temp: str | None = None, max_temp: str | None = None,
                 model3d: str | None = None, plating: str | None = None,
                 gender: str | None = None, cavity_lock: str | None = None,
                 sealing: int = 0, round_terminal: int = 0, blade_size: float = 0.0,
                 resistance: float = 0.0, mating_cycles: int = 0,
                 max_vibration_g: int = 0, max_current_ma: int = 0,
                 wire_size_awg_min: int | None = None,
                 wire_size_awg_max: int | None = None,
                 wire_size_dia_min: float | None = None,
                 wire_size_dia_max: float | None = None,
                 wire_size_cross_min: float | None = None,
                 wire_size_cross_max: float | None = None, length: float = 0.0,
                 width: float = 0.0, height: float = 0.0, weight: float = 0.0,
                 compat_housings: list[str] | None = None,
                 compat_seals: list[str] | None = None,
                 commit: bool = True) -> bytes:

    """
    Insert one terminal into the ``terminals`` table.

    Names for the manufacturer and other lookup values are turned into row ids,
    adding lookup rows where needed. The manufacturer, family and series names
    are first cleaned up with
    :func:`~harness_designer.database.create_database.manufacturers.inspect_mfg_fam_series`.
    When ``description`` is empty one is built from the manufacturer, series,
    gender, blade size, plating and wire cross section range.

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

    :param plating: Plating, see
                    :func:`~harness_designer.database.create_database.platings.get_plating_id`.
    :type plating: str | None

    :param gender: Gender name, added when missing.
    :type gender: str | None

    :param cavity_lock: Cavity lock name, added when missing.
    :type cavity_lock: str | None

    :param sealing: Whether the terminal is sealed, stored as an integer.
    :type sealing: int

    :param round_terminal: 1 for a pin / socket contact (``blade_size`` is then
                           its mating diameter), 0 for a blade.
    :type round_terminal: int

    :param blade_size: Blade width, or mating diameter of a round contact, in
                       mm.
    :type blade_size: float

    :param resistance: Contact resistance.
    :type resistance: float

    :param mating_cycles: Number of mating cycles it is rated for.
    :type mating_cycles: int

    :param max_vibration_g: Highest vibration it is rated for, in g.
    :type max_vibration_g: int

    :param max_current_ma: Highest current it is rated for, in mA.
    :type max_current_ma: int

    :param wire_size_awg_min: Smallest wire gauge accepted, AWG.
    :type wire_size_awg_min: int | None

    :param wire_size_awg_max: Largest wire gauge accepted, AWG.
    :type wire_size_awg_max: int | None

    :param wire_size_dia_min: Smallest wire diameter accepted, in mm.
    :type wire_size_dia_min: float | None

    :param wire_size_dia_max: Largest wire diameter accepted, in mm.
    :type wire_size_dia_max: float | None

    :param wire_size_cross_min: Smallest wire cross section accepted, in mm².
    :type wire_size_cross_min: float | None

    :param wire_size_cross_max: Largest wire cross section accepted, in mm².
    :type wire_size_cross_max: float | None

    :param length: Length of the part.
    :type length: float

    :param width: Width of the part. ``blade_size`` is used when this is zero.
    :type width: float

    :param height: Height of the part. ``blade_size`` is used when this is zero.
    :type height: float

    :param weight: Weight of the part.
    :type weight: float

    :param compat_housings: Compatible housings, stored as one comma separated
                            string. ``None`` means none.
    :type compat_housings: list[str] | None

    :param compat_seals: Compatible seals, stored as one comma separated string.
                         ``None`` means none.
    :type compat_seals: list[str] | None

    :param commit: Whether to commit the insert.
    :type commit: bool

    :returns: The 16 byte id of the new row. ``None`` is returned when
              ``commit`` is false.
    :rtype: bytes
    """

    if compat_housings is None:
        compat_housings = []

    if compat_seals is None:
        compat_seals = []

    mfg, family, series = _manufacturers.inspect_mfg_fam_series(mfg, family, series)

    mfg_id = _manufacturers.get_mfg_id(con, mfg)
    series_id = _series.get_series_id(con, series, mfg_id)
    family_id = _families.get_family_id(con, family, mfg_id)
    color_id = _colors.get_color_id(con, color)
    cavity_lock_id = _cavity_locks.get_cavity_lock_id(con, cavity_lock)
    plating_id = _platings.get_plating_id(con, plating)
    gender_id = _genders.get_gender_id(con, gender)
    min_temp_id = _temperatures.get_temperature_id(con, min_temp)
    max_temp_id = _temperatures.get_temperature_id(con, max_temp)
    image_id = _images.get_image_id(con, image)
    cad_id = _cads.get_cad_id(con, cad)
    datasheet_id = _datasheets.get_datasheet_id(con, datasheet)
    model3d_id = _models3d.get_model3d_id(con, model3d)

    if not width and blade_size:
        width = blade_size

    if not height and blade_size:
        height = blade_size

    if not description:
        description = mfg
        if series:
            description += f' {series}'

        if gender:
            description += f' {gender}'

        if blade_size:
            description += f' {blade_size}mm'

        if plating:
            description += f' {plating}'

        if wire_size_cross_min:
            description += f' {wire_size_cross_min}mm²'

        if wire_size_cross_max:
            if wire_size_cross_min:
                description += f' -'

            description += f' {wire_size_cross_max}mm²'

        description += ' Terminal'

    compat_housings_str = ', '.join(compat_housings)
    compat_seals_str = ', '.join(compat_seals)

    _logger.database(f'adding terminal {part_number}, {description}')

    new_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO terminals (id, part_number, description, '
                'mfg_id, family_id, series_id, color_id, image_id, datasheet_id, '
                'cad_id, min_temp_id, max_temp_id, model3d_id, plating_id, '
                'gender_id, cavity_lock_id, sealing, round_terminal, blade_size, resistance, '
                'mating_cycles, max_vibration_g, max_current_ma, wire_size_awg_min, '
                'wire_size_awg_max, wire_size_dia_min, wire_size_dia_max, '
                'wire_size_cross_min, wire_size_cross_max, length, width, height, '
                'weight, compat_housings, compat_seals) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '
                '?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);',
                (new_id, part_number, description, mfg_id, family_id, series_id,
                 color_id, image_id, datasheet_id, cad_id, min_temp_id, max_temp_id,
                 model3d_id, plating_id, gender_id, cavity_lock_id, sealing, round_terminal,
                 blade_size, resistance, mating_cycles, max_vibration_g, max_current_ma,
                 wire_size_awg_min, wire_size_awg_max, wire_size_dia_min,
                 wire_size_dia_max, wire_size_cross_min, wire_size_cross_max, length,
                 width, height, weight, compat_housings_str, compat_seals_str))

    _logger.database(f'terminal added "{part_number}"')

    if commit:
        con.commit()
        return new_id


@_check_types.do
def add_pjt_terminal(con: "_connector_base.ConnectorBase", project_id: int,
                     part_id: bytes, cavity_id: bytes | None = None,
                     circuit_id: bytes | None = None,
                     wire_point3d_id: bytes | None = None,
                     point3d_id: bytes | None = None,
                     point2d_id: bytes | None = None,
                     wire_point2d_id: bytes | None = None, name: str = '',
                     notes: str = '', quat3d: list[float] | None = None,
                     angle3d: list[float] | None = None,
                     quat2d: list[float] | None = None,
                     angle2d: list[float] | None = None, is_start: int = 0,
                     volts: float = 0.0, load: float = 0.0,
                     voltage_drop: float = 0.0, is_visible3d: int = 0,
                     is_visible2d: int = 0) -> None:

    """
    Insert a placed terminal into ``pjt_terminals`` and commit.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param project_id: Id of the project the row belongs to; it is packed into
                       the new row id.
    :type project_id: int

    :param part_id: Row id of the terminal in ``terminals``.
    :type part_id: bytes

    :param cavity_id: Row id of the cavity it sits in.
    :type cavity_id: bytes | None

    :param circuit_id: Row id of the circuit it is in.
    :type circuit_id: bytes | None

    :param wire_point3d_id: Row id of the 3D wire point.
    :type wire_point3d_id: bytes | None

    :param point3d_id: Row id of its 3D position.
    :type point3d_id: bytes | None

    :param point2d_id: Row id of its schematic position.
    :type point2d_id: bytes | None

    :param wire_point2d_id: Row id of the schematic wire point.
    :type wire_point2d_id: bytes | None

    :param name: Display name.
    :type name: str

    :param notes: Free text notes.
    :type notes: str

    :param quat3d: Orientation quaternion ``[w, x, y, z]`` in the 3D view.
                   ``None`` stores the identity.
    :type quat3d: list[float] | None

    :param angle3d: Euler angles ``[x, y, z]`` in the 3D view. ``None`` stores
                    all zeros.
    :type angle3d: list[float] | None

    :param quat2d: Schematic orientation quaternion ``[w, x, y, z]``. ``None``
                   stores the identity.
    :type quat2d: list[float] | None

    :param angle2d: Schematic Euler angles ``[x, y, z]``. ``None`` stores all
                    zeros.
    :type angle2d: list[float] | None

    :param is_start: ``1`` when this terminal is the start of its circuit.
    :type is_start: int

    :param volts: Voltage at the terminal.
    :type volts: float

    :param load: Electrical load at the terminal.
    :type load: float

    :param voltage_drop: Voltage drop at the terminal.
    :type voltage_drop: float

    :param is_visible3d: ``1`` to show it in the 3D view, ``0`` to hide it.
    :type is_visible3d: int

    :param is_visible2d: ``1`` to show it in the schematic, ``0`` to hide it.
    :type is_visible2d: int
    """

    if quat3d is None:
        quat3d = [1.0, 0.0, 0.0, 0.0]

    if angle3d is None:
        angle3d = [0.0, 0.0, 0.0]

    if quat2d is None:
        quat2d = [1.0, 0.0, 0.0, 0.0]

    if angle2d is None:
        angle2d = [0.0, 0.0, 0.0]

    new_id = _id_generator.generate_project_row_id(con, project_id).bytes

    con.execute('INSERT INTO pjt_terminals (id, part_id, cavity_id, circuit_id, '
                'wire_point3d_id, point3d_id, point2d_id, wire_point2d_id, name, notes, '
                'quat3d, angle3d, quat2d, angle2d, is_start, volts, load, voltage_drop, '
                'is_visible3d, is_visible2d) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);',
                (new_id, part_id, cavity_id, circuit_id, wire_point3d_id, point3d_id,
                 point2d_id, wire_point2d_id, name, notes, str(quat3d), str(angle3d),
                 str(quat2d), str(angle2d), is_start, volts, load, voltage_drop,
                 is_visible3d, is_visible2d))

    con.commit()


@_check_types.do
def add_terminals(con: "_connector_base.ConnectorBase",
                  data: tuple[dict] | list[dict]) -> None:

    """
    Add several terminals to the ``terminals`` table.

    Calls :func:`add_terminal` once per entry, so each row is committed by
    itself.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param data: One dict of keyword arguments for :func:`add_terminal` per row,
                 without ``con``.
    :type data: tuple[dict] | list[dict]
    """

    for line in data:
        add_terminal(con, **line)


@_check_types.do
def add_records(con: "_connector_base.ConnectorBase",  # NOQA
                splash: "_splash_screen.Splash", data_path: str) -> None:  # NOQA

    """
    Refuse to seed the ``terminals`` table.

    The application does not seed the ``terminals`` table any more, so this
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
    'terminals',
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
    _con.UUIDField('plating_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_platings.table,
                                                     _platings.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('gender_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_genders.table,
                                                     _genders.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('cavity_lock_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_cavity_locks.table,
                                                     _cavity_locks.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.IntField('sealing', default='0', no_null=True),
    _con.IntField('round_terminal', default='0'),
    _con.FloatField('blade_size', default='"0.0"', no_null=True),
    _con.FloatField('resistance', default='"0.0"', no_null=True),
    _con.IntField('mating_cycles', default='0', no_null=True),
    _con.IntField('max_vibration_g', default='0', no_null=True),
    _con.IntField('max_current_ma', default='0', no_null=True),
    _con.IntField('wire_size_awg_min', default='NULL'),
    _con.IntField('wire_size_awg_max', default='NULL'),
    _con.FloatField('wire_size_dia_min', default='NULL'),
    _con.FloatField('wire_size_dia_max', default='NULL'),
    _con.FloatField('wire_size_cross_min', default='NULL'),
    _con.FloatField('wire_size_cross_max', default='NULL'),
    _con.FloatField('length', default='"0.0"', no_null=True),
    _con.FloatField('width', default='"0.0"', no_null=True),
    _con.FloatField('height', default='"0.0"', no_null=True),
    _con.FloatField('weight', default='"0.0"', no_null=True),
    _con.TextField('compat_housings', default='""', no_null=True),
    _con.TextField('compat_seals', default='""', no_null=True)
)


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_terminals',
    pjt_id_field,
    _con.UUIDField('part_id', no_null=True,
                   references=_con.SQLFieldReference(table,
                                                     id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('cavity_id', default='NULL',
                   references=_con.SQLFieldReference(_cavities.pjt_table,
                                                     _cavities.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('circuit_id', default='NULL',
                   references=_con.SQLFieldReference(_circuits.pjt_table,
                                                     _circuits.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('wire_point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    # Peg-board mirror of wire_point3d_id -- same lazily-created-on-first-
    # access shape, just against pjt_points_pegboard.
    _con.UUIDField('wire_point_pegboard_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    # Wire-attachment/crimp point -- 1/3 up from the back of the terminal,
    # where the wire's WireLayout actually attaches. Lazily computed (via
    # PJTTerminal._wire_side_extent()) and persisted the first time it's
    # needed; see PJTTerminal.attach_position3d. Distinct from
    # wire_point3d_id, which is the layout point at the very back of the
    # terminal.
    _con.UUIDField('attach_point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    # Peg-board mirror of attach_point3d_id.
    _con.UUIDField('attach_point_pegboard_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('point2d_id', default="NULL",
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('wire_point2d_id', default="NULL",
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('trace_point2d_id', default="NULL",
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('seal_point3d_id', default='NULL',
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('seal_point_pegboard_id', default='NULL',
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('point_pegboard_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('scale3d_id', default='NULL',
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('scale_pegboard_id', default='NULL',
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.TextField('name', default='""', no_null=True),
    _con.TextField('notes', default='""', no_null=True),
    _con.TextField('quat3d', default='"[1.0, 0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('angle3d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('quat2d', default='"[1.0, 0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('angle2d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('quat_pegboard', default='"[1.0, 0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('angle_pegboard', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.IntField('is_start', default='1', no_null=True),
    _con.FloatField('volts', default='"0.0"', no_null=True),
    _con.FloatField('load', default='"0.0"', no_null=True),
    _con.FloatField('voltage_drop', default='"0.0"', no_null=True),
    _con.IntField('is_visible3d', default='1', no_null=True),
    _con.IntField('is_visible2d', default='1', no_null=True),
    _con.IntField('is_visible_pegboard', default='1', no_null=True),
    _con.IntField('smooth', default='NULL'),
    _con.FloatField('operating_temp', default='NULL'),
    _con.IntField('load_type', default='0', no_null=True)
)
