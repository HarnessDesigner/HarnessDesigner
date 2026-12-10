# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``materials`` lookup table.

One row per material, referenced by the ``material_id`` column of parts.
"""

from typing import TYPE_CHECKING

from .. import db_connectors as _con
from ... import logger as _logger
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen
    from ..db_connectors import base as _connector_base


@_check_types.do
def add_records(con: "_connector_base.ConnectorBase",  # NOQA
                splash: "_splash_screen.Splash", _: str) -> None:  # NOQA

    """
    Refuse to seed the ``materials`` table.

    The application does not seed the ``materials`` table any more, so this
    always raises. None of the arguments are used.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param splash: Splash screen. Not used.
    :type splash: :class:`~harness_designer.splash_screen.Splash`

    :param _: Not used.
    :type _: str

    :raises NotImplementedError: Always.
    """

    raise NotImplementedError


@_check_types.do
def get_material_id(con: "_connector_base.ConnectorBase", name: str) -> bytes:
    """
    Return the row id of a material, adding the row when it is missing.

    Looks the name up in the ``materials`` table. When no row has it, a new row
    is inserted and committed.

    ``None`` or an empty string returns the nil id without touching the
    database.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Name of the material.
    :type name: str

    :returns: The 16 byte id of the material row.
    :rtype: bytes
    """

    if not name:
        return _id_generator.NIL_UUID.bytes

    con.execute('SELECT id FROM materials WHERE name=?;', (name,))
    res = con.fetchall()

    if not res:
        _logger.database(f'adding material ("{name}")')

        db_id = _id_generator.generate_global_row_id(con).bytes

        con.execute('INSERT INTO materials (id, name) VALUES (?, ?);',
                    (db_id, name))

        con.commit()

        _logger.database(f'material added "{name}" = {db_id}')

        return db_id
    else:
        return res[0][0]


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'materials',
    id_field,
    _con.TextField('name', is_unique=True, no_null=True),
    _con.TextField('description', default='""', no_null=True)
)
