# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``cavity_locks`` lookup table.

One row per cavity lock style, referenced by the ``cavity_lock_id`` column of
parts.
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
    Refuse to seed the ``cavity_locks`` table.

    The application does not seed the ``cavity_locks`` table any more, so this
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
def get_cavity_lock_id(con: "_connector_base.ConnectorBase", name: str) -> bytes:
    """
    Return the row id of a cavity lock, adding the row when it is missing.

    Looks the name up in the ``cavity_locks`` table. When no row has it, a new
    row is inserted and committed.

    ``None`` or an empty string returns the nil id without touching the
    database.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Name of the cavity lock.
    :type name: str

    :returns: The 16 byte id of the cavity lock row.
    :rtype: bytes
    """

    if not name:
        return _id_generator.NIL_UUID.bytes

    con.execute('SELECT id FROM cavity_locks WHERE name=?;',
                (name,))

    res = con.fetchall()

    if not res:
        _logger.database(f'adding cavity lock ("{name}")')

        db_id = _id_generator.generate_global_row_id(con).bytes

        con.execute('INSERT INTO cavity_locks (id, name) VALUES (?, ?);',
                    (db_id, name))

        con.commit()

        _logger.database(f'cavity lock added "{name}" = {db_id}')

        return db_id
    else:
        return res[0][0]


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'cavity_locks',
    id_field,
    _con.TextField('name', is_unique=True, no_null=True),
    _con.TextField('description', default='""', no_null=True)
)
