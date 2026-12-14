# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``adhesives`` table.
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
    Refuse to seed the ``adhesives`` table.

    The application does not seed the ``adhesives`` table any more, so this
    always raises. None of the arguments are used.

    :param con: Database connector (unused).
    :type con:  :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param splash: Splash screen (unused).
    :type splash:  :class:`~harness_designer.splash_screen.Splash`

    :param _: Data path (unused).
    :type _:  str

    :raises NotImplementedError: Always.
    """

    raise NotImplementedError


@_check_types.do
def get_adhesive_id(con: "_connector_base.ConnectorBase", code: str) -> bytes:
    """
    Return the row id of an adhesive, adding the row when it is missing.

    A new row is committed. An empty code returns the nil id without touching the
    database.

    :param con: Database connector the statements are run on.
    :type con:  :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param code: Code of the adhesive.
    :type code:  str

    :returns: The 16 byte id of the adhesive row.
    :rtype: bytes
    """

    if not code:
        return _id_generator.NIL_UUID.bytes

    con.execute('SELECT id FROM adhesives WHERE code=?;', (code,))
    res = con.fetchall()

    if not res:
        _logger.database(f'adding adhesive ("{code}")')

        db_id = _id_generator.generate_global_row_id(con).bytes
        con.execute('INSERT INTO adhesives (id, code) VALUES (?, ?);',
                    (db_id, code))

        con.commit()

        _logger.database(f'adhesive added "{code}" = {db_id}')

        return db_id
    else:
        return res[0][0]


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'adhesives',
    id_field,
    _con.TextField('code', is_unique=True, no_null=True),
    _con.TextField('description', default='""', no_null=True),
    _con.TextField('accessory_part_nums', default='""', no_null=True)
)
