# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``file_types`` table.

Maps a file extension and mimetype to flags saying whether such a file is a 3D
model, an image, a datasheet or a CAD file. It is used by the image, datasheet,
CAD and 3D model resource tables.
"""

from typing import TYPE_CHECKING

import os
import json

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
    Refuse to seed the ``file_types`` table.

    The application does not seed the ``file_types`` table any more, so this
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


@_check_types.do
def add_file_type(con: "_connector_base.ConnectorBase", name: str, extension: str,
                  is_model: bool | int = 0, is_image: bool | int = 0,
                  is_datasheet: bool | int = 0, is_cad: bool | int = 0,
                  mimetype: str = '', commit: bool = True) -> bytes:

    """
    Insert one file type into the ``file_types`` table.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Name of the file type.
    :type name: str

    :param extension: File name extension.
    :type extension: str

    :param is_model: Whether files of this type are 3D models.
    :type is_model: bool | int

    :param is_image: Whether they are images.
    :type is_image: bool | int

    :param is_datasheet: Whether they are datasheets.
    :type is_datasheet: bool | int

    :param is_cad: Whether they are CAD files.
    :type is_cad: bool | int

    :param mimetype: MIME type of the files.
    :type mimetype: str

    :param commit: Whether to commit the insert.
    :type commit: bool

    :returns: The 16 byte id of the new row. ``None`` is returned when
              ``commit`` is false.
    :rtype: bytes
    """

    new_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO file_types (id, mimetype, extension, name, '
                'is_model, is_image, is_datasheet, is_cad) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?);',
                (new_id, mimetype, extension, name, int(is_model),
                 int(is_image), int(is_datasheet), int(is_cad)))

    _logger.database(f'file type added "{extension}"')

    if commit:
        con.commit()
        return new_id


@_check_types.do
def get_file_type(con: "_connector_base.ConnectorBase",
                  extension: str | None = None,
                  mimetype: str | None = None) -> bytes | None:

    """
    Return the row id of a file type by extension and/or mimetype.

    With both values, or only an extension, a missing type is inserted and
    committed. With only a mimetype nothing is added.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param extension: File name extension to match.
    :type extension: str | None

    :param mimetype: MIME type to match.
    :type mimetype: str | None

    :returns: The 16 byte id of the file type row, or ``None`` when neither
              value is given or when only a mimetype is given and it is not
              known.
    :rtype: bytes | None
    """

    if extension is None and mimetype is None:
        return None

    if extension is not None and mimetype is not None:
        con.execute('SELECT id FROM file_types WHERE extension=? AND mimetype=?;',
                    (extension, mimetype))

        res = con.fetchall()

        if res:
            return res[0][0]

        _logger.database(f'adding file type ("{extension}", "{mimetype}")')

        db_id = _id_generator.generate_global_row_id(con).bytes
        con.execute('INSERT INTO file_types (id, extension, mimetype) '
                    'VALUES (?, ?, ?);',
                    (db_id, extension, mimetype))

        con.commit()

        _logger.database(f'file type added "{extension}" = {db_id}')

        return db_id

    elif extension is not None:
        con.execute('SELECT id FROM file_types WHERE extension=?;',
                    (extension,))

        res = con.fetchall()

        if res:
            return res[0][0]

        _logger.database(f'adding file type ("{extension}")')

        db_id = _id_generator.generate_global_row_id(con).bytes

        con.execute('INSERT INTO file_types (id, extension) VALUES (?, ?);',
                    (db_id, extension))

        con.commit()

        _logger.database(f'file type added "{extension}" = {db_id}')

        return db_id

    elif mimetype is not None:
        con.execute('SELECT id FROM file_types WHERE mimetype=?;',
                    (mimetype,))

        res = con.fetchall()

        if res:
            return res[0][0]

        return None


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'file_types',
    id_field,
    _con.TextField('extension', no_null=True),
    _con.TextField('name', default='""', no_null=True),
    _con.TextField('mimetype', default='""', no_null=True),
    _con.IntField('is_model', default='0', no_null=True),
    _con.IntField('is_image', default='0', no_null=True),
    _con.IntField('is_datasheet', default='0', no_null=True),
    _con.IntField('is_cad', default='0', no_null=True)
)
