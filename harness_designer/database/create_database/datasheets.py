# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``datasheets`` resource table.

A row records where a part's datasheet came from (URL or file) and, for a local
file, the name it is kept under in the application's datasheet folder and its
file type.
"""

from typing import TYPE_CHECKING

import os
import shutil

from .. import db_connectors as _con
from . import file_types as _file_types
from ... import resource_downloader as _resource_downloader
from ... import logger as _logger
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from ..db_connectors import base as _connector_base


@_check_types.do
def get_datasheet_id(con: "_connector_base.ConnectorBase",  # NOQA
                     path: str) -> bytes | None:  # NOQA

    """
    Return the row id of a datasheet, adding the row when the path is new.

    A URL (a path starting with ``http``) is stored as it is. A local file is
    collected into the folder named by the ``datasheet_path`` setting (see
    :func:`~harness_designer.resource_downloader.collect.collect_resource`), moved into a sub
    folder named by the first two characters of its generated name, and the row
    records that name and the file type. A new row is committed.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param path: URL or file path of the datasheet.
    :type path: str | None

    :returns: The 16 byte id of the datasheet row, or ``None`` when ``path`` is
              empty or the file could not be collected.
    :rtype: bytes | None
    """

    if not path:
        return None

    con.execute('SELECT id FROM datasheets WHERE path=?;', (path,))
    res = con.fetchall()

    if not res:
        _logger.database(f'adding datasheet ("{path}")')

        db_id = _id_generator.generate_global_row_id(con).bytes

        if path.startswith('http'):
            con.execute('INSERT INTO datasheets (id, path) VALUES (?, ?);',
                        (db_id, path))
        else:
            values = _resource_downloader.collect_resource(con, _resource_downloader.RESOURCE_TYPE_DATASHEET, path)
            if values is None:
                return None

            uuid, file_type_id = values
            con.execute('SELECT value FROM settings WHERE name="datasheet_path";')
            datasheet_path = con.fetchall()[0][0]

            con.execute('SELECT extension FROM file_types WHERE id=?;',
                        (file_type_id,))

            ext = con.fetchall()[0][0]

            dst = os.path.join(datasheet_path, uuid[:2])
            if not os.path.isdir(dst):
                os.mkdir(dst)

            dst = os.path.join(dst, f'{uuid}.{ext}')
            src = os.path.join(datasheet_path, f'{uuid}.{ext}')
            shutil.move(src, dst)

            con.execute('INSERT INTO datasheets (id, uuid, path, file_type_id) '
                        'VALUES (?, ?, ?, ?);',
                        (db_id, uuid, path, file_type_id))

        con.commit()

        _logger.database(f'datasheet added "{path}" = {db_id}')

        return db_id
    else:
        return res[0][0]


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'datasheets',
    id_field,
    _con.TextField('uuid', default="NULL"),
    _con.UUIDField('file_type_id', default="NULL",
                   references=_con.SQLFieldReference(_file_types.table,
                                                     _file_types.id_field)),
    _con.BlobField('data', default='NULL'),
    _con.TextField('path', no_null=True)
)
