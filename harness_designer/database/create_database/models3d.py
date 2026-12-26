# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``models3d`` resource table.

A row holds a 3D model's source path together with its file type, mesh reduction
settings, placement (position, orientation, scale) and bounding boxes. A
``NULL`` orientation is meaningful: it makes the part orientation dialog appear
on the first download.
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
def get_model3d_id(con: "_connector_base.ConnectorBase",  # NOQA
                   path: str) -> bytes | None:  # NOQA

    """
    Return the row id of a 3D model, adding the row when the path is new.

    A URL (a path starting with ``http``) is stored as it is. A local file is
    moved into the folder named by the ``model_path`` setting and the row stores
    its new location; if that location is already registered, its row id is
    returned and the file is not moved. A new row is committed.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param path: URL or file path of the model.
    :type path: str | None

    :returns: The 16 byte id of the model row, or ``None`` when ``path`` is
              empty.
    :rtype: bytes | None
    """

    if not path:
        return None

    con.execute('SELECT id FROM models3d WHERE path=?;', (path,))
    res = con.fetchall()

    if not res:
        _logger.database(f'adding model3d ("{path}")')

        db_id = _id_generator.generate_global_row_id(con).bytes

        if path.startswith('http'):
            con.execute('INSERT INTO models3d (id, path) VALUES (?, ?);',
                        (db_id, path))
        else:

            con.execute('SELECT value FROM settings WHERE name="model_path";')
            model_path = con.fetchall()[0][0]

            src = path
            dst = os.path.join(model_path, os.path.split(path)[-1])

            con.execute('SELECT id FROM models3d WHERE path=?;',
                        (dst,))

            res = con.fetchall()

            if res:
                return res[0][0]

            shutil.move(src, dst)

            con.execute('INSERT INTO models3d (id, path) VALUES (?, ?);',
                        (db_id, dst))

        con.commit()

        _logger.database(f'model3d added "{path}" = {db_id}')

        return db_id
    else:
        return res[0][0]


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'models3d',
    id_field,
    _con.TextField('uuid', default="NULL"),
    _con.UUIDField('file_type_id', default="NULL",
                   references=_con.SQLFieldReference(_file_types.table,
                                                     _file_types.id_field)),
    _con.IntField('target_count', default='25000', no_null=True),
    _con.FloatField('aggressiveness', default='"5.0"', no_null=True),
    _con.IntField('update_rate', default='150', no_null=True),
    _con.IntField('iterations', default='1', no_null=True),
    _con.TextField('quat3d', default='NULL'),
    _con.TextField('angle3d', default='NULL'),
    _con.TextField('point3d', default='NULL'),
    _con.TextField('scale', default='"[1.0, 1.0, 1.0]"', no_null=True),
    _con.IntField('simplify', default='0', no_null=True),
    _con.IntField('vertex_count', default="NULL"),
    _con.TextField('aabb', default='NULL'),
    _con.TextField('obb', default='NULL'),
    _con.TextField('forward_up', default='"-1, -1"', no_null=True),
    _con.TextField('path', no_null=True)
)
