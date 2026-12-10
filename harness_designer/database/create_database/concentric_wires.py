# © 2025-2026 Kevin G. Schlosser

"""
Schema of the project table ``pjt_concentric_wires``.

One row per wire or filler in a concentric layer, saying which layer it is in
and where it sits in it.
"""

from . import projects as _projects
from . import concentric_layers as _concentric_layers
from . import wires as _wires
from . import points2d as _points2d
from .. import db_connectors as _con


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_concentric_wires',
    pjt_id_field,
    _con.UUIDField('layer_id', no_null=True,
                   references=_con.SQLFieldReference(_concentric_layers.pjt_table,
                                                     _concentric_layers.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),

    _con.UUIDField('wire_id', no_null=True,
                   references=_con.SQLFieldReference(_wires.pjt_table,
                                                     _wires.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('point2d_id', no_null=True,
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.IntField('idx', no_null=True),
    _con.IntField('is_filler', no_null=True),
    _con.TextField('notes', default='""', no_null=True)
)
