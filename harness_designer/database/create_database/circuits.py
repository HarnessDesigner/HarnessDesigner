# © 2025-2026 Kevin G. Schlosser

"""
Schema of the project table ``pjt_circuits``.

One row per circuit of a project. ``return_type`` holds
``circuit_solver.ReturnType``: 0 for a chassis return (not modelled), 1 for a
mirrored one.
"""

from . import projects as _projects
from .. import db_connectors as _con


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_circuits',
    pjt_id_field,
    _con.IntField('circuit_num', no_null=True),
    _con.TextField('name', default='""', no_null=True),
    _con.TextField('notes', default='""', no_null=True),
    _con.TextField('description', default='""', no_null=True),
    # circuit_solver.ReturnType: 0 = chassis return (not modelled), 1 = mirrored
    _con.IntField('return_type', default='0', no_null=True)
)
