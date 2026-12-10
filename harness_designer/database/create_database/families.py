# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``families`` lookup table.

A product family belongs to one manufacturer, so rows are matched on both name
and ``mfg_id``.
"""

from typing import TYPE_CHECKING

from .. import db_connectors as _con
from . import manufacturers as _manufacturers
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
    Refuse to seed the ``families`` table.

    The application does not seed the ``families`` table any more, so this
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
def get_family_id(con: "_connector_base.ConnectorBase", name: str,
                  mfg_id: bytes) -> bytes:

    """
    Return the row id of a product family, adding the row when it is missing.

    Looks for a row in ``families`` with this name and manufacturer. When there
    is none, one is inserted and committed.

    ``None`` or an empty string returns the nil id without touching the
    database.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Name of the product family.
    :type name: str

    :param mfg_id: Row id of the manufacturer it belongs to.
    :type mfg_id: bytes

    :returns: The 16 byte id of the product family row.
    :rtype: bytes
    """

    if not name:
        return _id_generator.NIL_UUID.bytes

    con.execute('SELECT id FROM families WHERE name=? AND mfg_id=?;',
                (name, mfg_id))

    res = con.fetchall()

    if not res:
        _logger.database(f'adding family ("{name}")')

        db_id = _id_generator.generate_global_row_id(con).bytes
        con.execute('INSERT INTO families (id, name, mfg_id) '
                    'VALUES (?, ?, ?);',
                    (db_id, name, mfg_id))

        con.commit()

        _logger.database(f'family added "{name}" = {db_id}')

        return db_id
    else:
        return res[0][0]


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'families',
    id_field,
    _con.TextField('name', no_null=True),
    _con.TextField('description', default='""', no_null=True),
    _con.UUIDField('mfg_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_manufacturers.table,
                                                     _manufacturers.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION))
)
