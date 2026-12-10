# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``wire_types`` lookup table.

The nil row, "Wire", is the default row; "Coaxial" and "Ribbon" are further
types. The ``wire_type_id`` column of ``wires`` refers to this table.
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
    Refuse to seed the ``wire_types`` table.

    The nil row, "Wire", is what a wire's ``wire_type_id`` defaults to, so a
    plain wire never needs a type set.

    The application does not seed the ``wire_types`` table any more, so this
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
def add_wire_type(con: "_connector_base.ConnectorBase", name: str,  # NOQA
                  id: bytes | None = None, commit: bool = True) -> bytes | None:  # NOQA

    """
    Insert one wire type into the ``wire_types`` table.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Name of the wire type ("Wire", "Coaxial", "Ribbon", ...).
    :type name: str

    :param id: Row id to use, the nil UUID for the default row; one is generated
               when it is ``None``.
    :type id: bytes | None

    :param commit: Whether to commit the insert.
    :type commit: bool

    :returns: The new row id, or ``None`` when ``commit`` is false.
    :rtype: bytes | None
    """

    if id is None:
        id = _id_generator.generate_global_row_id(con).bytes

    con.execute(
        'INSERT INTO wire_types (id, name) '
        'VALUES (?, ?);', (id, name)
        )

    _logger.database(f'wire type added "{repr(name)}"')

    if commit:
        con.commit()
        return id


@_check_types.do
def get_wire_type_id(con: "_connector_base.ConnectorBase",
                     name: str | None) -> bytes:

    """
    Return the id of a wire type, adding the row when it is missing.

    A new row is committed as soon as it is inserted.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param name: Wire type name; blank or ``None`` is the default row ("Wire").
    :type name: str | None

    :returns: The wire type row id.
    :rtype: bytes
    """

    if not name:
        return _id_generator.NIL_UUID.bytes

    con.execute('SELECT id FROM wire_types WHERE name=?;', (name,))
    res = con.fetchall()

    if not res:
        _logger.database(f'adding wire type ("{name}")')

        db_id = _id_generator.generate_global_row_id(con).bytes
        con.execute('INSERT INTO wire_types (id, name) VALUES (?, ?);', (db_id, name))

        con.commit()

        _logger.database(f'wire type added "{name}" = {db_id}')

        return db_id
    else:
        return res[0][0]


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'wire_types',
    id_field,
    _con.TextField('name', is_unique=True, no_null=True)
)
