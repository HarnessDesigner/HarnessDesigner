# © 2025-2026 Kevin G. Schlosser

"""
Schema and insert helpers for wires.

Holds the table definition for the catalog table ``wires`` and for the project
table ``pjt_wires``, whose rows are the placed instances of those parts,
together with the functions that insert rows.

A wire row describes the outside of a wire or cable; the individual conductors
of a multi conductor wire are in ``wire_conductors``. The colour and stripe
colour default to the "no color" id, not the nil id (which is Black).
"""

from typing import TYPE_CHECKING

import os
import json

from . import families as _families
from . import manufacturers as _manufacturers
from . import series as _series
from . import colors as _colors
from . import materials as _materials
from . import images as _images
from . import datasheets as _datasheets
from . import cads as _cads
from . import temperatures as _temperatures
from . import platings as _platings
from . import wire_types as _wire_types
from . import projects as _projects
from . import points2d as _points2d
from . import points3d as _points3d
from . import points_pegboard as _points_pegboard
from . import circuits as _circuits
from . import bundle_covers as _bundle_covers
from . import transitions as _transitions
from . import concentric_layers as _concentric_layers
from harness_designer.database import db_connectors as _con
from ... import logger as _logger
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen
    from ..db_connectors import base as _connector_base


@_check_types.do
def add_wires(con: "_connector_base.ConnectorBase",
              data: tuple[dict] | list[dict]) -> None:

    """
    Add several wires to the ``wires`` table.

    Calls :func:`add_wire` once per entry, so each row is committed by itself.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param data: One dict of keyword arguments for :func:`add_wire` per row,
                 without ``con``.
    :type data: tuple[dict] | list[dict]
    """

    for line in data:
        add_wire(con, **line)


@_check_types.do
def add_records(con: "_connector_base.ConnectorBase",  # NOQA
                splash: "_splash_screen.Splash", data_path: str) -> None:  # NOQA

    """
    Refuse to seed the ``wires`` table.

    The application does not seed the ``wires`` table any more, so this always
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
def add_wire(con: "_connector_base.ConnectorBase", part_number: str,
             description: str, mfg: str | None = None, family: str | None = None,
             series: str | None = None, color: str | None = None,
             image: str | None = None, datasheet: str | None = None,
             cad: str | None = None, min_temp: str | None = None,
             max_temp: str | None = None, material: str | None = None,
             stripe_color: str | None = None, core_material: str | None = None,
             num_conductors: int = 1, shielded: int = 0, tpi: float = 0.0,
             wire_size_dia: float | None = None,
             wire_size_cross: float | None = None,
             wire_size_awg: int | None = None, od_mm: float = 0.0,
             weight_1km: float = 0.0, resistance_1km: float = 0.0,
             volts: float = 0.0, strands: int = 1, wire_type: str | None = None,
             commit: bool = True) -> bytes:

    """
    Insert one wire into the ``wires`` table.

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

    :param color: Jacket colour name; the "no color" id is stored when it is
                  empty or unknown.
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

    :param material: Insulation material name, added when missing.
    :type material: str | None

    :param stripe_color: Stripe colour name; the "no color" id is stored when it
                         is empty or unknown.
    :type stripe_color: str | None

    :param core_material: Conductor material, looked up as a plating (see
                          :func:`~harness_designer.database.create_database.platings.get_plating_id`).
    :type core_material: str | None

    :param num_conductors: Number of conductors.
    :type num_conductors: int

    :param shielded: Whether the wire is shielded, stored as an integer.
    :type shielded: int

    :param tpi: Twists per inch.
    :type tpi: float

    :param wire_size_dia: Conductor diameter in mm.
    :type wire_size_dia: float | None

    :param wire_size_cross: Conductor cross section in mm².
    :type wire_size_cross: float | None

    :param wire_size_awg: Conductor size, AWG.
    :type wire_size_awg: int | None

    :param od_mm: Outer diameter over the insulation, in mm.
    :type od_mm: float

    :param weight_1km: Weight of one kilometre.
    :type weight_1km: float

    :param resistance_1km: Resistance of one kilometre.
    :type resistance_1km: float

    :param volts: Voltage rating.
    :type volts: float

    :param strands: Number of strands.
    :type strands: int

    :param wire_type: Name of the wire type ("Wire", "Coaxial", "Ribbon", ...);
                      blank is "Wire".
    :type wire_type: str | None

    :param commit: Whether to commit the insert.
    :type commit: bool

    :returns: The 16 byte id of the new row. ``None`` is returned when
              ``commit`` is false.
    :rtype: bytes
    """

    mfg, family, series = _manufacturers.inspect_mfg_fam_series(mfg, family, series)

    mfg_id = _manufacturers.get_mfg_id(con, mfg)
    core_material_id = _platings.get_plating_id(con, core_material)
    series_id = _series.get_series_id(con, series, mfg_id)
    family_id = _families.get_family_id(con, family, mfg_id)
    color_id = _colors.get_color_id(con, color, _id_generator.NO_COLOR_UUID.bytes)
    stripe_color_id = _colors.get_color_id(con, stripe_color, _id_generator.NO_COLOR_UUID.bytes)
    material_id = _materials.get_material_id(con, material)
    min_temp_id = _temperatures.get_temperature_id(con, min_temp)
    max_temp_id = _temperatures.get_temperature_id(con, max_temp)
    datasheet_id = _datasheets.get_datasheet_id(con, datasheet)
    image_id = _images.get_image_id(con, image)
    cad_id = _cads.get_cad_id(con, cad)
    wire_type_id = _wire_types.get_wire_type_id(con, wire_type)

    new_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO wires (id, part_number, description, mfg_id, family_id, '
                'series_id, color_id, image_id, datasheet_id, cad_id, min_temp_id, '
                'max_temp_id, material_id, stripe_color_id, core_material_id, '
                'num_conductors, shielded, tpi, wire_size_dia, wire_size_cross, wire_size_awg, '
                'od_mm, weight_1km, resistance_1km, volts, strands, wire_type_id) '
                'VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);',
                (new_id, part_number, description, mfg_id, family_id, series_id, color_id,
                 image_id, datasheet_id, cad_id, min_temp_id, max_temp_id, material_id,
                 stripe_color_id, core_material_id, num_conductors, shielded, tpi,
                 wire_size_dia, wire_size_cross, wire_size_awg, od_mm, weight_1km, resistance_1km,
                 volts, strands, wire_type_id))

    _logger.database(f'wire added "{part_number}"')

    if commit:
        con.commit()
        return new_id


# A wire's colour and stripe colour start out as "no color" (no jacket, no stripe), not as the nil row, which is Black.
_NO_COLOR_DEFAULT = f"X'{_id_generator.NO_COLOR_UUID.hex}'"

id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'wires',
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
    _con.UUIDField('color_id', default=_NO_COLOR_DEFAULT, no_null=True,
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
    _con.UUIDField('material_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_materials.table,
                                                     _materials.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('stripe_color_id', default=_NO_COLOR_DEFAULT, no_null=True,
                   references=_con.SQLFieldReference(_colors.table,
                                                     _colors.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('core_material_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_platings.table,
                                                     _platings.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.IntField('num_conductors', default='1', no_null=True),
    _con.IntField('shielded', default='0', no_null=True),
    _con.FloatField('tpi', default='"0.0"', no_null=True),
    _con.FloatField('wire_size_dia', default='NULL'),
    _con.FloatField('wire_size_cross', default='NULL'),
    _con.IntField('wire_size_awg', default='NULL'),
    _con.FloatField('od_mm', no_null=True),
    _con.FloatField('weight_1km', default='"0.0"', no_null=True),
    _con.FloatField('resistance_1km', default='"0.0"', no_null=True),
    _con.FloatField('volts', default='"0.0"', no_null=True),
    _con.IntField('strands', default='1'),
    _con.UUIDField('wire_type_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_wire_types.table,
                                                     _wire_types.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
)


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_wires',
    pjt_id_field,
    _con.UUIDField('part_id', no_null=True,
                   references=_con.SQLFieldReference(table,
                                                     id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('circuit_id', default='NULL',
                   references=_con.SQLFieldReference(_circuits.pjt_table,
                                                     _circuits.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('bundle_id', default='NULL',
                   references=_con.SQLFieldReference(_bundle_covers.pjt_table,
                                                     _bundle_covers.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('transition_id', default='NULL',
                   references=_con.SQLFieldReference(_transitions.pjt_table,
                                                     _transitions.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('start_point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('stop_point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('start_point2d_id', default="NULL",
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('stop_point2d_id', default="NULL",
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('start_point_pegboard_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('stop_point_pegboard_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('layer_view_point_id', default="NULL",
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('layer_id', default="NULL",
                   references=_con.SQLFieldReference(_concentric_layers.pjt_table,
                                                     _concentric_layers.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.IntField('is_filler_wire', default='0', no_null=True),
    _con.TextField('notes', default='""', no_null=True),
    _con.IntField('is_visible2d', default='1', no_null=True),
    _con.IntField('is_visible3d', default='1', no_null=True),
    _con.IntField('is_visible_pegboard', default='1', no_null=True),
    _con.IntField('smooth', default='NULL'),
    _con.TextField('name', default='""', no_null=True),
    _con.FloatField('operating_temp', default='NULL'),
    # NOT NULL for a LEAD: the piece of a cable's conductor between a terminal or splice and the plane where the conductor
    # leaves the cable's trunk. The id of its pjt_cable_conductors row (no reference: that table imports this one).
    _con.UUIDField('cable_conductor_id', default='NULL')
)
