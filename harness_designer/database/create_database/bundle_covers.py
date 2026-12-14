# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for bundle covers and bundles.

The ``bundle_covers`` table is the catalog part (heat shrink tubing and
similar wraps); ``pjt_bundles`` is a bundle placed in a project.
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
from . import protections as _protections
from . import temperatures as _temperatures
from . import projects as _projects
from . import points3d as _points3d
from . import points_pegboard as _points_pegboard
from .. import db_connectors as _con
from ... import logger as _logger
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen
    from ..db_connectors import base as _connector_base


@_check_types.do
def add_bundle_covers(con: "_connector_base.ConnectorBase",
                      data: tuple[dict] | list[dict]) -> None:

    """
    Insert several bundle covers.

    :param con: Database connector the statements are run on.
    :type con:  :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param data: One dictionary of :func:`add_bundle_cover` arguments per cover.
    :type data:  tuple[dict] | list[dict]
    """

    for line in data:
        add_bundle_cover(con, **line)


@_check_types.do
def add_records(con: "_connector_base.ConnectorBase",  # NOQA
                splash: "_splash_screen.Splash", data_path: str) -> None:  # NOQA

    """
    Refuse to seed the ``bundle_covers`` table.

    The application does not seed the ``bundle_covers`` table any more, so this
    always raises. None of the arguments are used.

    :param con: Database connector (unused).
    :type con:  :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param splash: Splash screen (unused).
    :type splash:  :class:`~harness_designer.splash_screen.Splash`

    :param data_path: Data path (unused).
    :type data_path:  str

    :raises NotImplementedError: Always.
    """

    raise NotImplementedError


@_check_types.do
def add_bundle_cover(con: "_connector_base.ConnectorBase", part_number: str,
                     description: str, mfg: str | None = None,
                     family: str | None = None, series: str | None = None,
                     color: str | None = None, material: str | None = None,
                     image: str | None = None, datasheet: str | None = None,
                     cad: str | None = None, shrink_temp: str | None = None,
                     min_temp: str | None = None, max_temp: str | None = None,
                     protection: str | None = None, rigidity: str = '',
                     shrink_ratio: str = '', wall: str = '', min_dia: float = 0.0,
                     max_dia: float = 0.0, adhesive_ids: list[bytes] | None = None,
                     weight: float = 0.0, commit: bool = True) -> bytes:

    """
    Insert one bundle cover into the ``bundle_covers`` table.

    The manufacturer, family and series names are cleaned up first, and names
    that are not in their lookup tables yet are added (a colour is only looked
    up).

    :param con: Database connector the statements are run on.
    :type con:  :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param part_number: Part number; unique in the table.
    :type part_number:  str

    :param description: Description of the part.
    :type description:  str

    :param mfg: Manufacturer name.
    :type mfg:  str | None

    :param family: Family name.
    :type family:  str | None

    :param series: Series name.
    :type series:  str | None

    :param color: Colour name.
    :type color:  str | None

    :param material: Material name.
    :type material:  str | None

    :param image: URL or file path of an image.
    :type image:  str | None

    :param datasheet: URL or file path of the datasheet.
    :type datasheet:  str | None

    :param cad: URL or file path of the CAD drawing.
    :type cad:  str | None

    :param shrink_temp: Temperature at which the cover shrinks.
    :type shrink_temp:  str | None

    :param min_temp: Lowest operating temperature.
    :type min_temp:  str | None

    :param max_temp: Highest operating temperature.
    :type max_temp:  str | None

    :param protection: Protection name.
    :type protection:  str | None

    :param rigidity: Rigidity text.
    :type rigidity:  str

    :param shrink_ratio: Shrink ratio text.
    :type shrink_ratio:  str

    :param wall: Wall type text.
    :type wall:  str

    :param min_dia: Smallest diameter of the cover.
    :type min_dia:  float

    :param max_dia: Largest diameter of the cover.
    :type max_dia:  float

    :param adhesive_ids: Row ids of the adhesives of the cover.
    :type adhesive_ids:  list[bytes] | None

    :param weight: Weight of the part.
    :type weight:  float

    :param commit: Commit after the insert.
    :type commit:  bool

    :returns: Row id of the new bundle cover, when *commit* is True.
    :rtype: bytes
    """

    if adhesive_ids is None:
        adhesive_ids = []

    mfg, family, series = _manufacturers.inspect_mfg_fam_series(mfg, family, series)

    mfg_id = _manufacturers.get_mfg_id(con, mfg)
    family_id = _families.get_family_id(con, family, mfg_id)
    series_id = _series.get_series_id(con, series, mfg_id)
    color_id = _colors.get_color_id(con, color)
    material_id = _materials.get_material_id(con, material)
    image_id = _images.get_image_id(con, image)
    datasheet_id = _datasheets.get_datasheet_id(con, datasheet)
    cad_id = _cads.get_cad_id(con, cad)
    shrink_temp_id = _temperatures.get_temperature_id(con, shrink_temp)
    min_temp_id = _temperatures.get_temperature_id(con, min_temp)
    max_temp_id = _temperatures.get_temperature_id(con, max_temp)
    protection_id = _protections.get_protection_id(con, protection)

    adhesive_ids_str = ', '.join(adhesive_ids)

    new_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO bundle_covers (id, part_number, description, '
                'mfg_id, family_id, series_id, color_id, material_id, image_id, '
                'datasheet_id, cad_id, shrink_temp_id, min_temp_id, max_temp_id, '
                'protection_id, rigidity, shrink_ratio, wall, min_dia, max_dia, '
                'adhesive_ids, weight) '
                'VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);',
                (new_id, part_number, description, mfg_id, family_id, series_id,
                 color_id, material_id, image_id, datasheet_id, cad_id, shrink_temp_id,
                 min_temp_id, max_temp_id, protection_id, rigidity, shrink_ratio, wall,
                 min_dia, max_dia, adhesive_ids_str, weight))

    _logger.database(f'bundle cover added "{part_number}"')

    if commit:
        con.commit()
        return new_id


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'bundle_covers',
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
    _con.UUIDField('material_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_materials.table,
                                                     _materials.id_field,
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
    _con.UUIDField('shrink_temp_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_temperatures.table,
                                                     _temperatures.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),

    _con.UUIDField('min_temp_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_temperatures.table,
                                                     _temperatures.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('max_temp_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_temperatures.table,
                                                     _temperatures.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('protection_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_protections.table,
                                                     _protections.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.IntField('rigidity', default='""', no_null=True),
    _con.IntField('shrink_ratio', default='""', no_null=True),
    _con.IntField('wall', default='""', no_null=True),
    _con.FloatField('min_dia', default='"0.0"', no_null=True),
    _con.FloatField('max_dia', default='"0.0"', no_null=True),
    _con.IntField('adhesive_ids', default='""', no_null=True),
    _con.FloatField('weight', default='"0.0"', no_null=True)
)


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_bundles',
    pjt_id_field,
    _con.UUIDField('part_id', no_null=True,
                   references=_con.SQLFieldReference(table,
                                                     id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('start_point3d_id', no_null=True,
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('stop_point3d_id', no_null=True,
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('start_point_pegboard_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('stop_point_pegboard_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.TextField('name', default='""', no_null=True),
    _con.TextField('notes', default='""', no_null=True),
    _con.IntField('is_visible3d', default='1', no_null=True),
    _con.IntField('is_visible_pegboard', default='1', no_null=True),
    _con.IntField('smooth', default='NULL'),
    # No SQLFieldReference to pjt_points_pegboard here (unlike the same
    # column on pjt_housings/pjt_transition_branches) -- pjt_points_pegboard
    # does not reference pjt_bundles either (see points_pegboard.py's own
    # comment: no real FK on wire_id/bundle_id there, to avoid a circular
    # module import with wires.py/bundle_covers.py). Still holds a
    # pjt_points_pegboard row id -- just without a DB-enforced constraint.
    _con.UUIDField('table_point_peg_id', default="NULL"),
    _con.IntField('table_hidden', default='0', no_null=True)
)
