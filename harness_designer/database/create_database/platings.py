# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``platings`` lookup table.

Each row is a short symbol with a description. Platings are used for terminal
and splice plating and for the core material of wires.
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
    Refuse to seed the ``platings`` table.

    The application does not seed the ``platings`` table any more, so this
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
def add_plating(con: "_connector_base.ConnectorBase", symbol: str,  # NOQA
                description: str = '', id: int | None = None,  # NOQA
                commit: bool = True) -> bytes:  # NOQA

    """
    Insert one plating into the ``platings`` table.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param symbol: Short symbol of the plating, unique within the table.
    :type symbol: str

    :param description: Longer name of the plating.
    :type description: str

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

    con.execute('INSERT INTO platings (id, symbol, description) '
                'VALUES (?, ?, ?);', (id_bytes, symbol, description))

    _logger.database(f'plating added "{symbol}" - "{description}"')

    if commit:
        con.commit()
        return id


@_check_types.do
def get_plating_id(con: "_connector_base.ConnectorBase", symbol: str) -> bytes:
    """
    Return the row id of a plating, adding the row when it is missing.

    The text is matched against the symbols, then against the descriptions.
    Failing that, every known description found inside the text is replaced by
    its symbol and the symbols are joined with ``/`` in the order they appear
    (the original text becomes the description); that symbol is looked up too.
    Only then is a new row inserted and committed.

    An empty value returns the nil id without touching the database.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param symbol: Plating symbol, description or free text naming one or more
                   platings.
    :type symbol: str

    :returns: The 16 byte id of the plating row.
    :rtype: bytes
    """

    if not symbol:
        return _id_generator.NIL_UUID.bytes

    con.execute('SELECT id FROM platings WHERE symbol=?;',
                (symbol,))

    rows = con.fetchall()

    if not rows:
        con.execute('SELECT id FROM platings WHERE description=?;',
                    (symbol,))

        rows = con.fetchall()

    if not rows:
        con.execute('SELECT symbol, description FROM platings;')
        rows = con.fetchall()

        items = {}

        platings = {row[1]: row[0] for row in rows}

        for key, value in platings.items():
            if key.lower() in symbol.lower():
                items[symbol.lower().find(key.lower())] = value

        if items:
            description = symbol
            symbol_parts = []
            for key in sorted(list(items.keys())):
                symbol_parts.append(items[key])

            symbol = '/'.join(symbol_parts)

            con.execute('SELECT id FROM platings WHERE symbol=?;',
                        (symbol,))

            rows = con.fetchall()

            if rows:
                return rows[0][0]

        else:
            description = ''

        _logger.database(f'adding plating ("{symbol}", "{description}")')

        db_id = _id_generator.generate_global_row_id(con).bytes
        con.execute('INSERT INTO platings (id, symbol, description) '
                    'VALUES (?, ?, ?);',
                    (db_id, symbol, description))

        con.commit()

        _logger.database(f'plating added "{symbol}" = {db_id}')

        return db_id
    else:
        return rows[0][0]


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'platings',
    id_field,
    _con.TextField('symbol', is_unique=True, no_null=True),
    _con.TextField('description', default='""', no_null=True)
)
