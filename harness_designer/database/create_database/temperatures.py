# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``temperatures`` lookup table.

Temperatures are stored as text such as ``"+85°C"`` or ``"-40°C"`` and
referenced by the ``min_temp_id`` and ``max_temp_id`` columns of parts.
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
    Refuse to seed the ``temperatures`` table.

    The application does not seed the ``temperatures`` table any more, so this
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
def add_temperature(con: "_connector_base.ConnectorBase", name: str,  # NOQA
                    id: int | None = None, commit: bool = True) -> bytes:  # NOQA

    """
    Insert one temperature into the ``temperatures`` table.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Temperature text, stored as it is given.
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
        'INSERT INTO temperatures (id, name) '
        'VALUES (?, ?);', (id_bytes, name)
        )

    _logger.database(f'temperature added "{name}"')

    if commit:
        con.commit()
        return id


@_check_types.do
def get_temperature_id(con: "_connector_base.ConnectorBase", name: str) -> bytes:
    """
    Return the row id of a temperature, adding the row when it is missing.

    The value is first normalised to the stored form: degree signs and ``C`` are
    removed, the rest is read as an integer, a ``+`` is put in front of positive
    values and ``°C`` is appended. When no row has that name one is inserted and
    committed.

    ``None`` or an empty string returns the nil id without touching the
    database.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Temperature as text (``"85"``, ``"-40°C"``) or as a number of
                 degrees Celsius.
    :type name: str | int | None

    :returns: The 16 byte id of the temperature row.
    :rtype: bytes

    :raises ValueError: If a text value does not hold a whole number.
    """

    if name in ('', None):
        return _id_generator.NIL_UUID.bytes

    if isinstance(name, str):
        if '-' in name:
            name_val = -int(name[1:].replace('°', '').replace('C', ''))
        else:
            name_val = int(name.replace('°', '').replace('C', ''))
    else:
        name_val = name

    if name_val > 0:
        name = '+' + str(name_val) + '°C'
    else:
        name = str(name_val) + '°C'

    con.execute('SELECT id FROM temperatures WHERE name=?;', (name,))
    res = con.fetchall()

    if not res:
        _logger.database(f'adding temperature ("{name}")')
        db_id = _id_generator.generate_global_row_id(con).bytes

        con.execute('INSERT INTO temperatures (id, name) '
                    'VALUES (?, ?);',
                    (db_id, name))

        con.commit()

        _logger.database(f'temperature added "{name}" = {db_id}')

        return db_id
    else:
        return res[0][0]


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'temperatures',
    id_field,
    _con.TextField('name', is_unique=True, no_null=True)
)
