# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for boots: the ``boots`` and ``pjt_boots`` tables.
"""

from typing import TYPE_CHECKING

import os
import json

from . import manufacturers as _manufacturers
from . import series as _series
from . import families as _families
from . import colors as _colors
from . import materials as _materials
from . import models3d as _models3d
from . import directions as _directions
from . import temperatures as _temperatures
from . import images as _images
from . import datasheets as _datasheets
from . import cads as _cads
from . import protections as _protections
from . import projects as _projects
from . import points3d as _points3d
from . import housings as _housings
from harness_designer.database import db_connectors as _con
from ... import logger as _logger
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen
    from ..db_connectors import base as _connector_base


@_check_types.do
def add_boots(con: "_connector_base.ConnectorBase",
              data: tuple[dict] | list[dict]) -> None:

    """
    Insert several boots.

    :param con: Database connector the statements are run on.
    :type con:  :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param data: One dictionary of :func:`add_boot` arguments per boot.
    :type data:  tuple[dict] | list[dict]
    """

    for line in data:
        add_boot(con, **line)


@_check_types.do
def add_boot(con: "_connector_base.ConnectorBase", part_number: str,
             description: str, mfg: str | None = None, family: str | None = None,
             series: str | None = None, color: str | None = None,
             material: str | None = None, direction: str | None = None,
             image: str | None = None, datasheet: str | None = None,
             cad: str | None = None, min_temp: str | None = None,
             max_temp: str | None = None, model3d: str | None = None,
             length: float = 0.0, width: float = 0.0, height: float = 0.0,
             weight: float = 0.0, compat_housings: list[str] | None = None,
             min_dia: float = 0.0, max_dia: float = 0.0,
             protection: str | None = None, commit: bool = True) -> bytes:

    """
    Insert one boot into the ``boots`` table.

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

    :param direction: Direction name (the exit direction of the boot).
    :type direction:  str | None

    :param image: URL or file path of an image.
    :type image:  str | None

    :param datasheet: URL or file path of the datasheet.
    :type datasheet:  str | None

    :param cad: URL or file path of the CAD drawing.
    :type cad:  str | None

    :param min_temp: Lowest temperature, such as ``'-40°C'``.
    :type min_temp:  str | None

    :param max_temp: Highest temperature, such as ``'+125°C'``.
    :type max_temp:  str | None

    :param model3d: URL or file path of the 3D model.
    :type model3d:  str | None

    :param length: Length of the part.
    :type length:  float

    :param width: Width of the part.
    :type width:  float

    :param height: Height of the part.
    :type height:  float

    :param weight: Weight of the part.
    :type weight:  float

    :param compat_housings: Part numbers of the housings the boot fits; stored as
                            a comma separated list.
    :type compat_housings:  list[str] | None

    :param min_dia: Smallest diameter the boot takes.
    :type min_dia:  float

    :param max_dia: Largest diameter the boot takes.
    :type max_dia:  float

    :param protection: Protection name.
    :type protection:  str | None

    :param commit: Commit after the insert.
    :type commit:  bool

    :returns: Row id of the new boot, when *commit* is True.
    :rtype: bytes
    """

    if compat_housings is None:
        compat_housings = []

    mfg, family, series = _manufacturers.inspect_mfg_fam_series(mfg, family, series)

    mfg_id = _manufacturers.get_mfg_id(con, mfg)
    family_id = _families.get_family_id(con, family, mfg_id)
    series_id = _series.get_series_id(con, series, mfg_id)
    color_id = _colors.get_color_id(con, color)
    material_id = _materials.get_material_id(con, material)
    direction_id = _directions.get_direction_id(con, direction)
    image_id = _images.get_image_id(con, image)
    datasheet_id = _datasheets.get_datasheet_id(con, datasheet)
    cad_id = _cads.get_cad_id(con, cad)
    min_temp_id = _temperatures.get_temperature_id(con, min_temp)
    max_temp_id = _temperatures.get_temperature_id(con, max_temp)
    model3d_id = _models3d.get_model3d_id(con, model3d)

    protection_id = _protections.get_protection_id(con, protection)

    compat_housings_str = (', '.join(compat_housings))

    new_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO boots (id, part_number, description, mfg_id, family_id, '
                'series_id, color_id, material_id, direction_id, image_id, '
                'datasheet_id, cad_id, min_temp_id, max_temp_id, model3d_id, length, '
                'width, height, weight, compat_housings, min_dia, max_dia, protection_id) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);',
                (new_id, part_number, description, mfg_id, family_id, series_id, color_id,
                 material_id, direction_id, image_id, datasheet_id, cad_id, min_temp_id,
                 max_temp_id, model3d_id, length, width, height, weight,
                 compat_housings_str, min_dia, max_dia, protection_id))

    _logger.database(f'boot added "{part_number}"')

    if commit:
        con.commit()
        return new_id


@_check_types.do
def add_records(con: "_connector_base.ConnectorBase",  # NOQA
                splash: "_splash_screen.Splash", data_path: str) -> None:  # NOQA

    """
    Refuse to seed the ``boots`` table.

    The application does not seed the ``boots`` table any more, so this always
    raises. None of the arguments are used.

    :param con: Database connector (unused).
    :type con:  :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param splash: Splash screen (unused).
    :type splash:  :class:`~harness_designer.splash_screen.Splash`

    :param data_path: Data path (unused).
    :type data_path:  str

    :raises NotImplementedError: Always.
    """

    raise NotImplementedError


id_field = _con.UUIDField('id', is_primary=True)


table = _con.SQLTable(
    'boots',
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
    _con.UUIDField('direction_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_directions.table,
                                                     _directions.id_field,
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
    _con.UUIDField('protection_id', default='NULL',
                   references=_con.SQLFieldReference(_protections.table,
                                                     _protections.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),

    _con.FloatField('length', default='"0.0"', no_null=True),
    _con.FloatField('width', default='"0.0"', no_null=True),
    _con.FloatField('height', default='"0.0"', no_null=True),
    _con.FloatField('weight', default='"0.0"', no_null=True),
    _con.TextField('compat_housings', default='""', no_null=True),
    _con.FloatField('min_dia', default='"0.0"', no_null=True),
    _con.FloatField('max_dia', default='"0.0"', no_null=True),
)


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_boots',
    pjt_id_field,
    _con.UUIDField('part_id', no_null=True,
                   references=_con.SQLFieldReference(table,
                                                     id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('point3d_id', no_null=True,
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('housing_id', default='NULL',
                   references=_con.SQLFieldReference(_housings.pjt_table,
                                                     _housings.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('scale3d_id', default='NULL',
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.TextField('name', default='""', no_null=True),
    _con.TextField('notes', default='""', no_null=True),
    _con.TextField('quat3d', default='"[1.0, 0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('angle3d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.IntField('is_visible3d', default='1', no_null=True),
    _con.IntField('is_visible_pegboard', default='1', no_null=True),
    _con.IntField('smooth', default='NULL')
)

