# © 2025-2026 Kevin G. Schlosser

"""
Schema and insert helpers for TPA (terminal position assurance) locks.

Holds the table definition for the catalog table ``tpa_locks`` and for the
project table ``pjt_tpa_locks``, whose rows are the placed instances of those
parts, together with the functions that insert rows.
"""

from typing import TYPE_CHECKING

import os
import json

from . import temperatures as _temperatures
from . import manufacturers as _manufacturers
from . import series as _series
from . import families as _families
from . import colors as _colors
from . import images as _images
from . import datasheets as _datasheets
from . import cads as _cads
from . import models3d as _models3d
from . import projects as _projects
from . import points3d as _points3d
from . import housings as _housings
from .. import db_connectors as _con
from ... import logger as _logger
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen
    from ..db_connectors import base as _connector_base


@_check_types.do
def add_tpa_lock(con: "_connector_base.ConnectorBase", part_number: str,
                 description: str, mfg: str | None = None,
                 family: str | None = None, series: str | None = None,
                 color: str | None = None, image: str | None = None,
                 datasheet: str | None = None, cad: str | None = None,
                 min_temp: str | None = None, max_temp: str | None = None,
                 model3d: str | None = None, lock_type: str = '',
                 length: float = 0.0, width: float = 0.0, height: float = 0.0,
                 weight: float = 0.0, pins: int = 0, terminal_size: float = 0.0,
                 compat_housings: list[str] | None = None,
                 commit: bool = True) -> bytes:

    """
    Insert one TPA lock into the ``tpa_locks`` table.

    Names for the manufacturer and other lookup values are turned into row ids,
    adding lookup rows where needed. The manufacturer, family and series names
    are first cleaned up with
    :func:`~harness_designer.database.create_database.manufacturers.inspect_mfg_fam_series`.
    When ``description`` is empty one is built from the manufacturer, family,
    series and colour.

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

    :param lock_type: Free text lock type.
    :type lock_type: str

    :param length: Length of the part.
    :type length: float

    :param width: Width of the part.
    :type width: float

    :param height: Height of the part.
    :type height: float

    :param weight: Weight of the part.
    :type weight: float

    :param pins: Number of pins of the lock.
    :type pins: int

    :param terminal_size: Terminal size of the lock.
    :type terminal_size: float

    :param compat_housings: Compatible housings, stored as one comma separated
                            string. ``None`` means none.
    :type compat_housings: list[str] | None

    :param commit: Whether to commit the insert.
    :type commit: bool

    :returns: The 16 byte id of the new row. ``None`` is returned when
              ``commit`` is false.
    :rtype: bytes
    """

    if compat_housings is None:
        compat_housings = []

    mfg, family, series = _manufacturers.inspect_mfg_fam_series(mfg, family, series)

    mfg_id = _manufacturers.get_mfg_id(con, mfg)
    series_id = _series.get_series_id(con, series, mfg_id)
    family_id = _families.get_family_id(con, family, mfg_id)
    color_id = _colors.get_color_id(con, color)
    image_id = _images.get_image_id(con, image)
    cad_id = _cads.get_cad_id(con, cad)
    datasheet_id = _datasheets.get_datasheet_id(con, datasheet)
    model3d_id = _models3d.get_model3d_id(con, model3d)
    min_temp_id = _temperatures.get_temperature_id(con, min_temp)
    max_temp_id = _temperatures.get_temperature_id(con, max_temp)

    if not description:
        description = mfg

        if family:
            description += f' {family}'

        if series:
            description += f' {series}'

        if color:
            description += f' {color}'

        description += ' TPA Lock'

    compat_housings_str = ', '.join(compat_housings)

    _logger.database(f'adding tpa lock {part_number}, {description}')

    new_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO tpa_locks (id, part_number, description, mfg_id, family_id, '
                'series_id, color_id, image_id, datasheet_id, cad_id, min_temp_id, '
                'max_temp_id, model3d_id, lock_type, length, width, height, weight, '
                'pins, terminal_size, compat_housings) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);',
                (new_id, part_number, description, mfg_id, family_id, series_id, color_id,
                 image_id, datasheet_id, cad_id, min_temp_id, max_temp_id, model3d_id,
                 lock_type, length, width, height, weight, pins, terminal_size,
                 compat_housings_str))

    _logger.database(f'tpa lock added "{part_number}"')

    if commit:
        con.commit()
        return new_id


@_check_types.do
def add_pjt_tpa_lock(con: "_connector_base.ConnectorBase", project_id: int,
                     part_id: bytes, point3d_id: bytes | None = None,
                     housing_id: bytes | None = None, name: str = '',
                     notes: str = '', quat3d: list[float] | None = None,
                     angle3d: list[float] | None = None,
                     is_visible3d: int = 0) -> None:

    """
    Insert a placed TPA lock into ``pjt_tpa_locks`` and commit.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param project_id: Id of the project the row belongs to; it is packed into
                       the new row id.
    :type project_id: int

    :param part_id: Row id of the lock in ``tpa_locks``.
    :type part_id: bytes

    :param point3d_id: Row id of its position in the 3D view.
    :type point3d_id: bytes | None

    :param housing_id: Row id of the placed housing it belongs to.
    :type housing_id: bytes | None

    :param name: Display name.
    :type name: str

    :param notes: Free text notes.
    :type notes: str

    :param quat3d: Orientation quaternion ``[w, x, y, z]`` in the 3D view.
                   ``None`` stores the identity.
    :type quat3d: list[float] | None

    :param angle3d: Euler angles ``[x, y, z]`` in the 3D view.
    :type angle3d: list[float] | None

    :param is_visible3d: ``1`` to show it in the 3D view, ``0`` to hide it.
    :type is_visible3d: int
    """

    if quat3d is None:
        quat3d = [1.0, 0.0, 0.0, 0.0]

    if angle3d is None:
        angle3d = [1.0, 0.0, 0.0, 0.0]

    new_id = _id_generator.generate_project_row_id(con, project_id).bytes

    con.execute('INSERT INTO pjt_tpa_locks (id, part_id, point3d_id, housing_id, '
                'name, notes, quat3d, angle3d, is_visible3d) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);',
                (new_id, part_id, point3d_id, housing_id, name,
                 notes, str(quat3d), str(angle3d), is_visible3d))

    con.commit()


@_check_types.do
def add_tpa_locks(con: "_connector_base.ConnectorBase",
                  data: tuple[dict] | list[dict]) -> None:

    """
    Add several TPA locks to the ``tpa_locks`` table.

    Calls :func:`add_tpa_lock` once per entry, so each row is committed by
    itself.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param data: One dict of keyword arguments for :func:`add_tpa_lock` per row,
                 without ``con``.
    :type data: tuple[dict] | list[dict]
    """

    for line in data:
        add_tpa_lock(con, **line)


@_check_types.do
def add_records(con: "_connector_base.ConnectorBase",  # NOQA
                splash: "_splash_screen.Splash", data_path: str) -> None:  # NOQA

    """
    Refuse to seed the ``tpa_locks`` table.

    The application does not seed the ``tpa_locks`` table any more, so this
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
    'tpa_locks',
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
    _con.TextField('lock_type', default='""', no_null=True),
    _con.FloatField('length', default='"0.0"', no_null=True),
    _con.FloatField('width', default='"0.0"', no_null=True),
    _con.FloatField('height', default='"0.0"', no_null=True),
    _con.FloatField('weight', default='"0.0"', no_null=True),
    _con.TextField('pins', default='""', no_null=True),
    _con.FloatField('terminal_size', default='"0.0"', no_null=True),
    _con.TextField('compat_housings', default='""', no_null=True)
)


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_tpa_locks',
    pjt_id_field,
    _con.UUIDField('part_id', no_null=True,
                   references=_con.SQLFieldReference(table,
                                                     id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),

    _con.UUIDField('point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('scale3d_id', default='NULL',
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('housing_id', default='NULL',
                   references=_con.SQLFieldReference(_housings.pjt_table,
                                                     _housings.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.IntField('idx', no_null=True),
    _con.TextField('name', default='""', no_null=True),
    _con.TextField('notes', default='""', no_null=True),
    _con.TextField('quat3d', default='"[1.0, 0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('angle3d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.IntField('is_visible3d', default='1', no_null=True),
    _con.IntField('smooth', default='NULL')
)
