# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the ``settings`` table.

Name and value pairs stored in the database, among them the folders the model,
image, CAD and datasheet files are kept in.
"""

from typing import TYPE_CHECKING

import os

from .. import db_connectors as _con
from ... import logger as _logger
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen
    from ..db_connectors import base as _connector_base


@_check_types.do
def get_setting(con: "_connector_base.ConnectorBase", name: str) -> str:  # NOQA
    """
    Return the value of a setting.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Name of the setting.
    :type name: str

    :returns: The stored value.
    :rtype: str

    :raises IndexError: If there is no setting of that name.
    """

    con.execute('SELECT value FROM settings WHERE name=?;', (name,))
    res = con.fetchall()
    return res[0][0]


@_check_types.do
def add_records(con: "_connector_base.ConnectorBase",
                splash: "_splash_screen.Splash", appdata: str) -> None:

    """
    Create the resource folders and record their paths as settings.

    Does nothing when the ``model_path`` setting already exists. Otherwise the
    ``models``, ``images``, ``cads`` and ``datasheets`` folders are made under
    ``appdata``, each with the 256 sub folders ``00`` to ``ff``, and the four
    paths are inserted as settings and committed.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param splash: Splash screen the progress text is shown on.
    :type splash: :class:`~harness_designer.splash_screen.Splash`

    :param appdata: Application data folder the resource folders are made in.
    :type appdata: str
    """

    con.execute('SELECT id FROM settings WHERE name="model_path";')
    if con.fetchall():
        return

    splash.SetText(f'Building settings...')
    splash.flush()

    model_path = os.path.join(appdata, 'models')
    image_path = os.path.join(appdata, 'images')
    cad_path = os.path.join(appdata, 'cads')
    datasheet_path = os.path.join(appdata, 'datasheets')

    if not os.path.exists(model_path):
        os.makedirs(model_path)

    if not os.path.exists(image_path):
        os.makedirs(image_path)

    if not os.path.exists(cad_path):
        os.makedirs(cad_path)

    if not os.path.exists(datasheet_path):
        os.makedirs(datasheet_path)

    for i in range(0x00, 0x100):
        i = f'{i:02x}'
        for pth in (model_path, image_path, cad_path, datasheet_path):
            pth = os.path.join(pth, i)
            if not os.path.exists(pth):
                os.mkdir(pth)

    splash.SetText(f'Adding setting to db [1 | 4]...')
    splash.flush()

    new_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO settings (id, name, value) '
                'VALUES(?, "model_path", ?);',
                (new_id, model_path))

    splash.SetText(f'Adding setting to db [2 | 4]...')
    splash.flush()

    new_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO settings (id, name, value) '
                'VALUES(?, "image_path", ?);',
                (new_id, image_path))

    splash.SetText(f'Adding setting to db [3 | 4]...')
    splash.flush()

    new_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO settings (id, name, value) '
                'VALUES(?, "cad_path", ?);',
                (new_id, cad_path))

    splash.SetText(f'Adding setting to db [4 | 4]...')
    splash.flush()

    new_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO settings (id, name, value) '
                'VALUES(?, "datasheet_path", ?);',
                (new_id, datasheet_path))

    con.commit()


@_check_types.do
def add_setting(con: "_connector_base.ConnectorBase", key: str, value: str,
                commit: bool = True) -> bytes:

    """
    Insert one setting into the ``settings`` table.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param key: Name of the setting, unique within the table.
    :type key: str

    :param value: Value to store.
    :type value: str

    :param commit: Whether to commit the insert.
    :type commit: bool

    :returns: The 16 byte id of the new row. ``None`` is returned when
              ``commit`` is false.
    :rtype: bytes
    """

    new_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO settings (id, name, value) '
                'VALUES (?, ?, ?);',
                (new_id, key, value))

    _logger.database(f'setting added "{key}"')

    if commit:
        con.commit()
        return new_id


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'settings',
    id_field,
    _con.TextField('name', is_unique=True, no_null=True),
    _con.TextField('value', no_null=True)
)
