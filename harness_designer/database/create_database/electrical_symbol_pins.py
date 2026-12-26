# © 2025-2026 Kevin G. Schlosser

"""
Schema and helpers for the global ``electrical_symbol_pins`` table and the project
table ``pjt_electrical_symbol_pins``.

One row per connection point of a symbol, found by the symbol's row id.
``electrical_symbols`` has to be filled first.
"""

from typing import TYPE_CHECKING

import os
import json

from .. import db_connectors as _con
from .. import id_generator as _id_generator
from . import electrical_symbols as _electrical_symbols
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
    Add the pins of every supplied symbol that has a row and no pins.

    ``symbols.json`` gives a pin as ``x`` and ``y`` in the SVG's view box. It is
    stored like a schematic point, measured from the centre of the view box:
    ``x``, ``y`` = 0.0 and ``z``, which runs the way the SVG's ``y`` does.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param splash: Splash screen used to show progress.
    :type splash: :class:`~harness_designer.splash_screen.Splash`

    :param data_path: Folder that holds ``symbols.json``.
    :type data_path: str
    """

    splash.SetText('Adding schematic symbol pins to db...')

    with open(os.path.join(data_path, 'symbols.json'), 'r', encoding='utf-8') as f:
        content = json.load(f)

    centre_x = content['view_box'][0] / 2.0
    centre_z = content['view_box'][1] / 2.0

    con.execute('SELECT DISTINCT symbol_id FROM electrical_symbol_pins;')
    have_pins = {row[0] for row in con.fetchall()}
    data = []

    for symbol in content['symbols']:
        symbol_id = _electrical_symbols.get_electrical_symbol_id(con, symbol['name'])

        if symbol_id is None or symbol_id in have_pins:
            continue

        for pin in symbol['pins']:
            data.append({'symbol_id': symbol_id, 'name': pin['name'],
                         'x': pin['x'] - centre_x, 'y': 0.0, 'z': pin['y'] - centre_z})

    add_electrical_symbol_pins(con, data)


@_check_types.do
def add_electrical_symbol_pins(con: "_connector_base.ConnectorBase",
                               data: tuple[dict] | list[dict]) -> None:
    """
    Add several pins.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param data: One dict of :func:`add_electrical_symbol_pin` arguments per pin.
    :type data: tuple[dict] | list[dict]
    """

    for line in data:
        add_electrical_symbol_pin(con, commit=False, **line)

    con.commit()


@_check_types.do
def add_electrical_symbol_pin(con: "_connector_base.ConnectorBase", symbol_id: bytes, name: str,
                              x: float = 0.0, y: float = 0.0, z: float = 0.0,
                              commit: bool = True) -> bytes:
    """
    Add a pin to a symbol.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param symbol_id: Row id of the symbol.
    :type symbol_id: bytes

    :param name: Name of the pin.
    :type name: str

    :param x: Across, in the units of the SVG's view box.
    :type x: float

    :param y: Out of the schematic plane.
    :type y: float

    :param z: Down, in the units of the SVG's view box.
    :type z: float

    :param commit: Whether to commit.
    :type commit: bool

    :returns: The id of the new row.
    :rtype: bytes
    """

    db_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO electrical_symbol_pins (id, symbol_id, name, x, y, z) VALUES (?, ?, ?, ?, ?, ?);',
                (db_id, symbol_id, name, x, y, z))

    _logger.database(f'electrical symbol pin added "{name}"')

    if commit:
        con.commit()

    return db_id


@_check_types.do
def add_pjt_electrical_symbol_pin(con: "_connector_base.ConnectorBase", project_id: int,
                                  symbol_id: bytes, part_id: bytes, point2d_id: bytes) -> None:
    """
    Add a pin of a placed symbol to a project.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param project_id: Id of the project.
    :type project_id: int

    :param symbol_id: Row id in ``pjt_electrical_symbols``.
    :type symbol_id: bytes

    :param part_id: Row id in ``electrical_symbol_pins``.
    :type part_id: bytes

    :param point2d_id: Schematic point of the pin.
    :type point2d_id: bytes
    """

    new_id = _id_generator.generate_project_row_id(con, project_id).bytes

    con.execute('INSERT INTO pjt_electrical_symbol_pins (id, symbol_id, part_id, point2d_id) '
                'VALUES (?, ?, ?, ?);', (new_id, symbol_id, part_id, point2d_id))

    con.commit()


id_field = _con.UUIDField('id', is_primary=True)

# The connection points of a symbol, from its centre, in the units of its SVG's view box.
table = _con.SQLTable(
    'electrical_symbol_pins',
    id_field,
    _con.UUIDField('symbol_id', no_null=True,
                   references=_con.SQLFieldReference(_electrical_symbols.table,
                                                     _electrical_symbols.id_field,
                                                     on_delete=_con.REFERENCE_CASCADE,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.TextField('name', default='""', no_null=True),
    _con.FloatField('x', default='0.0', no_null=True),
    _con.FloatField('y', default='0.0', no_null=True),
    _con.FloatField('z', default='0.0', no_null=True)
)

pjt_id_field = _con.UUIDField('id', is_primary=True)

# The pins of the symbols placed in a project.
pjt_table = _con.SQLTable(
    'pjt_electrical_symbol_pins',
    pjt_id_field,
    _con.UUIDField('part_id', no_null=True,
                   references=_con.SQLFieldReference(table,
                                                     id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('symbol_id', no_null=True,
                   references=_con.SQLFieldReference(_electrical_symbols.pjt_table,
                                                     _electrical_symbols.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('point2d_id', no_null=True,
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION))
)
