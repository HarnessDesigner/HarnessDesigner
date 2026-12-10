# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``colors`` lookup table.

Each row is a colour name with its RGB value. The nil id row is "Black", which
foreign keys default to.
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
    Refuse to seed the ``colors`` table.

    The application does not seed the ``colors`` table any more, so this always
    raises. None of the arguments are used.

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
def add_color(con: "_connector_base.ConnectorBase", name: str, rgb: int,  # NOQA
              id: int | None = None, commit: bool = True) -> bytes:  # NOQA

    """
    Insert one colour into the ``colors`` table.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Colour name.
    :type name: str

    :param rgb: Colour value stored in the ``rgb`` column.
    :type rgb: int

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

    con.execute('INSERT INTO colors (id, name, rgb) '
                'VALUES (?, ?, ?);', (id_bytes, name, rgb))

    _logger.database(f'color added "{name}"')

    if commit:
        con.commit()
        return id


@_check_types.do
def get_color_id(con: "_connector_base.ConnectorBase", name: str | None,
                 unset: bytes | None = None) -> bytes:
    """
    Return the row id of a colour.

    The name is looked up as given and then title cased. A name that is not in
    the table is not added: a warning is logged and ``unset`` is returned.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Colour name. ``None`` or an empty string returns ``unset``.
    :type name: str | None

    :param unset: The id returned when no color is named or the name is not
                  known; the nil row ("Black") by default. A wire passes
                  ``id_generator.NO_COLOR_UUID.bytes`` so that "not given" means
                  no jacket / no stripe.
    :type unset: bytes | None

    :returns: The 16 byte id of the colour row, or ``unset``.
    :rtype: bytes
    """

    if unset is None:
        unset = _id_generator.NIL_UUID.bytes

    if not name:
        return unset

    con.execute('SELECT id FROM colors WHERE name=?;', (name,))
    res = con.fetchall()

    if not res:
        con.execute('SELECT id FROM colors WHERE name=?;',
                    (name.title(),))

        res = con.fetchall()

    if not res:
        _logger.warning(f'MISSING COLOR: "{name}"')
        return unset

    return res[0][0]


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'colors',
    id_field,
    _con.TextField('name', no_null=True),
    _con.IntField('rgb', default='""', no_null=True)
)
