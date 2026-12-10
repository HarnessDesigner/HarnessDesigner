# © 2025-2026 Kevin G. Schlosser

"""
Schema of the project table ``pjt_concentric_layers``.

One row per layer of a concentric-twist cable. The lay ratio, length and
direction are written by the layer solver and stay at 0 / empty until a layout
has been solved.
"""

from . import projects as _projects
from . import concentrics as _concentrics
from .. import db_connectors as _con


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_concentric_layers',
    pjt_id_field,
    _con.UUIDField('concentric_id', no_null=True,
                   references=_con.SQLFieldReference(_concentrics.pjt_table,
                                                     _concentrics.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.IntField('idx', no_null=True),
    _con.FloatField('diameter', default='"0.0"', no_null=True),
    _con.IntField('num_wires', default='0', no_null=True),
    _con.IntField('num_fillers', default='0', no_null=True),
    # Written by the layer solver (concentric/pack.py); 0 / empty until a layout was solved. The lay length is
    # lay_ratio times the layer's envelope diameter; the direction is 'left' or 'right' (the outermost layer is left).
    _con.FloatField('lay_ratio', default='"0.0"', no_null=True),
    _con.FloatField('lay_length', default='"0.0"', no_null=True),
    _con.TextField('lay_direction', default='""', no_null=True),
    _con.TextField('notes', default='""', no_null=True)
)
