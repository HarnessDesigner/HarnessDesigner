# © 2025-2026 Kevin G. Schlosser

"""
Schema and insert helpers for splices.

Holds the table definition for the catalog table ``splices`` and for the project
table ``pjt_splices``, whose rows are the placed instances of those parts,
together with the functions that insert rows.
"""

from typing import TYPE_CHECKING

import os
import json

from . import manufacturers as _manufacturers
from . import series as _series
from . import families as _families
from . import colors as _colors
from . import materials as _materials
from . import images as _images
from . import datasheets as _datasheets
from . import cads as _cads
from . import platings as _platings
from . import splice_types as _splice_types
from . import temperatures as _temperatures
from . import models3d as _models3d
from . import projects as _projects
from . import points3d as _points3d
from . import points2d as _points2d
from . import points_pegboard as _points_pegboard
from . import circuits as _circuits
from .. import db_connectors as _con
from ... import logger as _logger
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen
    from ..db_connectors import base as _connector_base


@_check_types.do
def add_records(con: "_connector_base.ConnectorBase",  # NOQA
                splash: "_splash_screen.Splash", data_path: str) -> None:  # NOQA

    """
    Refuse to seed the ``splices`` table.

    The application does not seed the ``splices`` table any more, so this always
    raises. None of the arguments are used.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param splash: Splash screen. Not used.
    :type splash: :class:`~harness_designer.splash_screen.Splash`

    :param data_path: Folder of the seed data. Not used.
    :type data_path: str

    :raises NotImplementedError: Always.
    """

    raise NotImplementedError


@_check_types.do
def add_splices(con: "_connector_base.ConnectorBase",
                data: tuple[dict] | list[dict]) -> None:

    """
    Add several splices to the ``splices`` table.

    Calls :func:`add_splice` once per entry, so each row is committed by itself.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param data: One dict of keyword arguments for :func:`add_splice` per row,
                 without ``con``.
    :type data: tuple[dict] | list[dict]
    """

    for line in data:
        add_splice(con, **line)


@_check_types.do
def add_splice(con: "_connector_base.ConnectorBase", part_number: str,
               description: str, mfg: str | None = None, family: str | None = None,
               series: str | None = None, color: str | None = None,
               image: str | None = None, datasheet: str | None = None,
               cad: str | None = None, min_temp: str | None = None,
               max_temp: str | None = None, model3d: str | None = None,  # NOQA
               material: str | None = None, plating: str | None = None,  # NOQA
               type: str | None = None, min_dia: float = 0.0, max_dia: float = 0.0,  # NOQA
               resistance: float = 0.0, length: float = 0.0, weight: float = 0.0,
               wire_size_awg_min: int | None = None,
               wire_size_awg_max: int | None = None,
               wire_size_dia_min: float | None = None,
               wire_size_dia_max: float | None = None,
               wire_size_cross_min: float | None = None,
               wire_size_cross_max: float | None = None,
               num_wires: int | None = None, commit: bool = True) -> bytes:

    """
    Insert one splice into the ``splices`` table.

    Names for the manufacturer and other lookup values are turned into row ids,
    adding lookup rows where needed. The manufacturer, family and series names
    are first cleaned up with
    :func:`~harness_designer.database.create_database.manufacturers.inspect_mfg_fam_series`.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param part_number: Part number, unique within the table.
    :type part_number: str

    :param description: Description of the part.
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

    :param material: Material name, added when missing.
    :type material: str | None

    :param plating: Plating, see
                    :func:`~harness_designer.database.create_database.platings.get_plating_id`.
    :type plating: str | None

    :param type: Name of the splice type, added when missing.
    :type type: str | None

    :param min_dia: Smallest diameter of the splice's range.
    :type min_dia: float

    :param max_dia: Largest diameter of the splice's range.
    :type max_dia: float

    :param resistance: Electrical resistance.
    :type resistance: float

    :param length: Length of the part.
    :type length: float

    :param weight: Weight of the part.
    :type weight: float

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

    :param num_wires: Number of wires of the splice.
    :type num_wires: int | None

    :param commit: Whether to commit the insert.
    :type commit: bool

    :returns: The 16 byte id of the new row. ``None`` is returned when
              ``commit`` is false.
    :rtype: bytes
    """

    mfg, family, series = _manufacturers.inspect_mfg_fam_series(mfg, family, series)

    mfg_id = _manufacturers.get_mfg_id(con, mfg)
    family_id = _families.get_family_id(con, family, mfg_id)
    series_id = _series.get_series_id(con, series, mfg_id)
    color_id = _colors.get_color_id(con, color)
    material_id = _materials.get_material_id(con, material)
    image_id = _images.get_image_id(con, image)
    datasheet_id = _datasheets.get_datasheet_id(con, datasheet)
    cad_id = _cads.get_cad_id(con, cad)
    min_temp_id = _temperatures.get_temperature_id(con, min_temp)
    max_temp_id = _temperatures.get_temperature_id(con, max_temp)
    plating_id = _platings.get_plating_id(con, plating)
    type_id = _splice_types.get_splice_type_id(con, type)
    model3d_id = _models3d.get_model3d_id(con, model3d)

    new_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO splices (id, part_number, description, mfg_id, '
                'family_id, series_id, color_id, image_id, datasheet_id, cad_id, '
                'min_temp_id, max_temp_id, model3d_id, material_id, plating_id, type_id, '
                'min_dia, max_dia, resistance, length, weight, wire_size_awg_min, '
                'wire_size_awg_max, wire_size_dia_min, wire_size_dia_max, '
                'wire_size_cross_min, wire_size_cross_max, num_wires) '
                'VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '
                '?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);',
                (new_id, part_number, description, mfg_id, family_id, series_id,
                 color_id, image_id, datasheet_id, cad_id, min_temp_id, max_temp_id,
                 model3d_id, material_id, plating_id, type_id, min_dia, max_dia,
                 resistance, length, weight, wire_size_awg_min, wire_size_awg_max,
                 wire_size_dia_min, wire_size_dia_max, wire_size_cross_min,
                 wire_size_cross_max, num_wires))

    _logger.database(f'splice added "{part_number}"')

    if commit:
        con.commit()
        return new_id


@_check_types.do
def add_pjt_splice(con: "_connector_base.ConnectorBase", project_id: int,
                   part_id: bytes, start_point3d_id: bytes | None = None,
                   stop_point3d_id: bytes | None = None,
                   branch_point3d_id: bytes | None = None,
                   point2d_id: bytes | None = None,
                   circuit_id: bytes | None = None, name: str = '',
                   notes: str = '', is_visible2d: int = 0,
                   is_visible3d: int = 0) -> None:

    """
    Insert a placed splice into ``pjt_splices`` and commit.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param project_id: Id of the project the row belongs to; it is packed into
                       the new row id.
    :type project_id: int

    :param part_id: Row id of the splice in ``splices``.
    :type part_id: bytes

    :param start_point3d_id: Row id of its 3D start point.
    :type start_point3d_id: bytes | None

    :param stop_point3d_id: Row id of its 3D stop point.
    :type stop_point3d_id: bytes | None

    :param branch_point3d_id: Row id of its 3D branch point.
    :type branch_point3d_id: bytes | None

    :param point2d_id: Row id of its schematic point.
    :type point2d_id: bytes | None

    :param circuit_id: Row id of the circuit it is in.
    :type circuit_id: bytes | None

    :param name: Display name.
    :type name: str

    :param notes: Free text notes.
    :type notes: str

    :param is_visible2d: ``1`` to show it in the schematic, ``0`` to hide it.
    :type is_visible2d: int

    :param is_visible3d: ``1`` to show it in the 3D view, ``0`` to hide it.
    :type is_visible3d: int
    """

    new_id = _id_generator.generate_project_row_id(con, project_id).bytes

    con.execute('INSERT INTO pjt_splices (id, part_id, start_point3d_id, '
                'stop_point3d_id, branch_point3d_id, point2d_id, circuit_id, name, '
                'notes, is_visible2d, is_visible3d) '
                'VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);',
                (new_id, part_id, start_point3d_id, stop_point3d_id,
                 branch_point3d_id, point2d_id, circuit_id, name, notes,
                 is_visible2d, is_visible3d))

    con.commit()


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'splices',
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
    _con.UUIDField('material_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_materials.table,
                                                     _materials.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('plating_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_platings.table,
                                                     _platings.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('type_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_splice_types.table,
                                                     _splice_types.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.FloatField('min_dia', default='"0.0"', no_null=True),
    _con.FloatField('max_dia', default='"0.0"', no_null=True),
    _con.FloatField('resistance', default='"0.0"', no_null=True),
    _con.FloatField('length', default='"0.0"', no_null=True),
    _con.FloatField('weight', default='"0.0"', no_null=True),
    _con.IntField('wire_size_awg_min', default='NULL'),
    _con.IntField('wire_size_awg_max', default='NULL'),
    _con.FloatField('wire_size_dia_min', default='NULL'),
    _con.FloatField('wire_size_dia_max', default='NULL'),
    _con.FloatField('wire_size_cross_min', default='NULL'),
    _con.FloatField('wire_size_cross_max', default='NULL'),
    _con.IntField('num_wires', default='NULL'),
)


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_splices',
    pjt_id_field,
    _con.UUIDField('part_id', no_null=True,
                   references=_con.SQLFieldReference(table,
                                                     id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('start_point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('stop_point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('branch_point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('point2d_id', default="NULL",
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('start_point_pegboard_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('stop_point_pegboard_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('branch_point_pegboard_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('table_point_peg_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.TextField('quat_pegboard', default='"[1.0, 0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('angle_pegboard', default='"[0.0, 0.0, 0.0]"', no_null=True),
    # The shield ring of a solder sleeve in the schematic (user, 2026-11-12; a splice that is not a sleeve leaves all three at 0): the
    # dashed ellipse across the shielded wires. Its connected narrow end is the splice's own ``point2d`` (where the shield wire ends);
    # ``ring_size`` is the semi-long axis in the schematic's units (0 = not placed yet), ``ring_dir`` the direction from the connected
    # end to the far end (0 +X, 1 +Z, 2 -X, 3 -Z), ``ring_hard`` 1 once the user placed or sized it by hand (the auto placement leaves it).
    _con.FloatField('ring_size', default='"0.0"', no_null=True),
    _con.IntField('ring_dir', default='0', no_null=True),
    _con.IntField('ring_hard', default='0', no_null=True),
    _con.UUIDField('circuit_id', default='NULL',
                   references=_con.SQLFieldReference(_circuits.pjt_table,
                                                     _circuits.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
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
    _con.IntField('is_visible2d', default='1', no_null=True),
    _con.IntField('is_visible3d', default='1', no_null=True),
    _con.IntField('is_visible_pegboard', default='1', no_null=True),
    _con.IntField('smooth', default='NULL'),
    _con.FloatField('operating_temp', default='NULL')
)
