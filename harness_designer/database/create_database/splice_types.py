# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``splice_types`` lookup table.

One row per kind of splice, referenced by the ``type_id`` column of ``splices``.
"""

from typing import TYPE_CHECKING

import json
import os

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
    Refuse to seed the ``splice_types`` table.

    The application does not seed the ``splice_types`` table any more, so this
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
def add_splice_type(con: "_connector_base.ConnectorBase", name: str,  # NOQA
                    id: int | None = None, commit: bool = True) -> bytes:  # NOQA

    """
    Insert one splice type into the ``splice_types`` table.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Name of the splice type.
    :type name: str

    :param id: ``None`` generates a new row id. Any other value (the catalog
               JSON uses ``0``) stores the nil UUID, the "none" row that
               unassigned foreign keys default to.
    :type id: int | None

    :param commit: Whether to commit the insert.
    :type commit: bool

    :returns: A value only when ``commit`` is true; ``None`` otherwise.
    :rtype: bytes
    """

    if id is None:
        id_bytes = _id_generator.generate_global_row_id(con).bytes
    else:
        id_bytes = _id_generator.NIL_UUID.bytes

    con.execute(
        'INSERT INTO splice_types (id, name) '
        'VALUES (?, ?);', (id_bytes, name)
        )

    _logger.database(f'splice type added "{name}"')

    if commit:
        con.commit()
        return id


@_check_types.do
def get_splice_type_id(con: "_connector_base.ConnectorBase", name: str) -> bytes:
    """
    Return the row id of a splice type, adding the row when it is missing.

    Looks the name up in the ``splice_types`` table. When no row has it, a new
    row is inserted and committed.

    ``None`` or an empty string returns the nil id without touching the
    database.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Name of the splice type.
    :type name: str

    :returns: The 16 byte id of the splice type row.
    :rtype: bytes
    """

    if not name:
        return _id_generator.NIL_UUID.bytes

    con.execute('SELECT id FROM splice_types WHERE name=?;', (name,))
    res = con.fetchall()

    if not res:
        _logger.database(f'adding splice type ("{name}")')

        db_id = _id_generator.generate_global_row_id(con).bytes

        con.execute('INSERT INTO splice_types (id, name) '
                    'VALUES (?, ?);',
                    (db_id, name))

        con.commit()

        _logger.database(f'splice type added "{name}" = {db_id}')

        return db_id
    else:
        return res[0][0]


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'splice_types',
    id_field,
    _con.TextField('name', is_unique=True, no_null=True)
)
