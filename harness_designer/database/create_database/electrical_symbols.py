# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``electrical_symbols`` table and the project
table ``pjt_electrical_symbols``.

One row per schematic symbol (see ``SCHEMATIC_SYMBOL_DESIGN.md``). ``guid`` is
what identifies a symbol's files: the file name for a supplied symbol, a GUID for
one a user added. The global table is created by the application itself; it is
NOT part of the downloaded catalog build, as it holds the user's own symbols too.
"""

from typing import TYPE_CHECKING

import os
import json

from .. import db_connectors as _con
from .. import id_generator as _id_generator
from . import housings as _housings
from . import points2d as _points2d
from ... import logger as _logger
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen
    from ..db_connectors import base as _connector_base


@_check_types.do
def add_records(con: "_connector_base.ConnectorBase",  # NOQA
                splash: "_splash_screen.Splash", data_path: str) -> None:  # NOQA
    """
    Add a row for every supplied symbol that has none. Rows that exist are left
    as they are.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param splash: Splash screen used to show progress.
    :type splash: :class:`~harness_designer.splash_screen.Splash`

    :param data_path: Folder that holds ``symbols.json``.
    :type data_path: str
    """

    splash.SetText('Adding schematic symbols to db...')

    with open(os.path.join(data_path, 'symbols.json'), 'r', encoding='utf-8') as f:
        data = json.load(f)['symbols']

    add_electrical_symbols(con, data)


@_check_types.do
def add_electrical_symbols(con: "_connector_base.ConnectorBase",
                           data: tuple[dict] | list[dict]) -> None:
    """
    Add the supplied symbols that have no row.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param data: Entries of ``symbols.json``. Only ``name`` is used here.
    :type data: tuple[dict] | list[dict]
    """

    for line in data:
        add_electrical_symbol(con, line['name'], line['name'], commit=False)

    con.commit()


@_check_types.do
def add_electrical_symbol(con: "_connector_base.ConnectorBase", guid: str, name: str,
                          is_user: bool | int = 0, commit: bool = True) -> bytes:
    """
    Add a symbol, unless one has that ``guid`` already.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param guid: What the symbol's files are named.
    :type guid: str

    :param name: Name shown to the user.
    :type name: str

    :param is_user: Whether a user added the symbol.
    :type is_user: bool | int

    :param commit: Whether to commit.
    :type commit: bool

    :returns: The id of the new or existing row.
    :rtype: bytes
    """

    db_id = get_electrical_symbol_id(con, guid)

    if db_id is not None:
        return db_id

    db_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO electrical_symbols (id, guid, name, is_user) VALUES (?, ?, ?, ?);',
                (db_id, guid, name, int(is_user)))

    _logger.database(f'electrical symbol added "{name}"')

    if commit:
        con.commit()

    return db_id


@_check_types.do
def get_electrical_symbol_id(con: "_connector_base.ConnectorBase", guid: str) -> bytes | None:
    """
    Return the row id of a symbol.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param guid: What the symbol's files are named.
    :type guid: str

    :returns: The 16 byte id, or ``None`` when no symbol has that ``guid``.
    :rtype: bytes | None
    """

    con.execute('SELECT id FROM electrical_symbols WHERE guid=?;', (guid,))
    res = con.fetchall()

    if res:
        return res[0][0]

    return None


@_check_types.do
def add_pjt_electrical_symbol(con: "_connector_base.ConnectorBase", project_id: int,
                              part_id: bytes, housing_id: bytes, point2d_id: bytes,
                              quat2d: list[float] | None = None,
                              angle2d: list[float] | None = None) -> None:
    """
    Add a placed symbol to a project.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param project_id: Id of the project.
    :type project_id: int

    :param part_id: Row id in ``electrical_symbols``.
    :type part_id: bytes

    :param housing_id: Project housing the symbol is attached to.
    :type housing_id: bytes

    :param point2d_id: Schematic point of the symbol.
    :type point2d_id: bytes

    :param quat2d: Rotation as a quaternion, identity when ``None``.
    :type quat2d: list[float] | None

    :param angle2d: Rotation as Euler angles, zero when ``None``.
    :type angle2d: list[float] | None
    """

    if quat2d is None:
        quat2d = [1.0, 0.0, 0.0, 0.0]

    if angle2d is None:
        angle2d = [0.0, 0.0, 0.0]

    new_id = _id_generator.generate_project_row_id(con, project_id).bytes

    con.execute('INSERT INTO pjt_electrical_symbols (id, part_id, housing_id, point2d_id, quat2d, angle2d) '
                'VALUES (?, ?, ?, ?, ?, ?);',
                (new_id, part_id, housing_id, point2d_id, str(quat2d), str(angle2d)))

    con.commit()


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'electrical_symbols',
    id_field,
    _con.TextField('guid', is_unique=True, no_null=True),
    _con.TextField('name', no_null=True),
    _con.IntField('is_user', default='0', no_null=True)
)

pjt_id_field = _con.UUIDField('id', is_primary=True)

# One row per symbol placed in a housing's box in the schematic.
pjt_table = _con.SQLTable(
    'pjt_electrical_symbols',
    pjt_id_field,
    _con.UUIDField('part_id', no_null=True,
                   references=_con.SQLFieldReference(table,
                                                     id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('housing_id', no_null=True,
                   references=_con.SQLFieldReference(_housings.pjt_table,
                                                     _housings.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('point2d_id', no_null=True,
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.TextField('quat2d', default='"[1.0, 0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('angle2d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.FloatField('scale', default='"1.0"', no_null=True)
)
