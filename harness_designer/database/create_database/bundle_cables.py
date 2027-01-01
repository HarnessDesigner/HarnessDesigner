# © 2025-2026 Kevin G. Schlosser

"""
Schema of the project table ``pjt_bundle_cables``.

One row per cable per bundle it runs through, saying which layer of the
bundle's concentric layout it is in and where. A cable has a table of its own
here because ``pjt_concentric_wires`` can only name a row of ``pjt_wires``.
"""

# cables first: it imports transition_branches before wires, which the schema walk needs (see cables.py)
from . import cables as _cables
from . import bundle_covers as _bundle_covers
from . import concentric_layers as _concentric_layers
from . import points2d as _points2d
from .. import db_connectors as _con


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_bundle_cables',
    pjt_id_field,
    _con.UUIDField('bundle_id', no_null=True,
                   references=_con.SQLFieldReference(_bundle_covers.pjt_table,
                                                     _bundle_covers.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('cable_id', no_null=True,
                   references=_con.SQLFieldReference(_cables.pjt_table,
                                                     _cables.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    # NULL while the cable is in the bundle and in no layer of its layout
    _con.UUIDField('layer_id', default='NULL',
                   references=_con.SQLFieldReference(_concentric_layers.pjt_table,
                                                     _concentric_layers.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('point2d_id', no_null=True,
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.IntField('idx', default='0', no_null=True)
)
