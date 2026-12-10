# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``protections`` lookup table.

One row per kind of protection, referenced by the ``protection_id`` column of
``transitions``.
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
    Refuse to seed the ``protections`` table.

    The application does not seed the ``protections`` table any more, so this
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
def add_protection(con: "_connector_base.ConnectorBase", name: str,  # NOQA
                   id: bytes | None = None, commit: bool = True) -> bytes | None:  # NOQA

    """
    Insert one protection into the ``protections`` table.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Name of the protection.
    :type name: str

    :param id: Row id to use; one is generated when it is ``None``.
    :type id: bytes | None

    :param commit: Whether to commit the insert.
    :type commit: bool

    :returns: The id of the new row, or ``None`` when ``commit`` is false.
    :rtype: bytes | None
    """

    if id is None:
        id = _id_generator.generate_global_row_id(con).bytes

    con.execute(
        'INSERT INTO protections (id, name) '
        'VALUES (?, ?);', (id, name)
        )

    _logger.database(f'protection added "{repr(name)}"')

    if commit:
        con.commit()
        return id


@_check_types.do
def get_protection_id(con: "_connector_base.ConnectorBase", name: str) -> bytes:
    """
    Return the row id of a protection, adding the row when it is missing.

    Looks the name up in the ``protections`` table. When no row has it, a new
    row is inserted and committed.

    ``None`` or an empty string returns the nil id without touching the
    database.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Name of the protection.
    :type name: str

    :returns: The 16 byte id of the protection row.
    :rtype: bytes
    """

    if not name:
        return _id_generator.NIL_UUID.bytes

    con.execute('SELECT id FROM protections WHERE name=?;',
                (name,))

    res = con.fetchall()

    if not res:
        _logger.database(f'adding protection ("{name}")')

        db_id = _id_generator.generate_global_row_id(con).bytes
        con.execute('INSERT INTO protections (id, name) '
                    'VALUES (?, ?);',
                    (db_id, name))

        con.commit()

        _logger.database(f'protection added "{name}" = {db_id}')

        return db_id
    else:
        return res[0][0]


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'protections',
    id_field,
    _con.TextField('name', is_unique=True, no_null=True)
)
