# © 2025-2026 Kevin G. Schlosser

"""
Schema of the project table ``pjt_electrical_trace_paths``: the waypoints (bends
and splits) of the traces, in order.
"""

from typing import TYPE_CHECKING

from .. import db_connectors as _con
from .. import id_generator as _id_generator
from . import electrical_traces as _electrical_traces
from . import points2d as _points2d
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ..db_connectors import base as _connector_base


@_check_types.do
def add_pjt_electrical_trace_path(con: "_connector_base.ConnectorBase", project_id: int,
        trace_id: bytes, idx: int, point2d_id: bytes) -> None:
    """
    Add a row to ``pjt_electrical_trace_paths``.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param project_id: Id of the project.
    :type project_id: int

    :param trace_id: Row id in ``pjt_electrical_traces``.
    :type trace_id: bytes

    :param idx: Place along the trace, from its start.
    :type idx: int

    :param point2d_id: Schematic point of the waypoint.
    :type point2d_id: bytes
    """

    new_id = _id_generator.generate_project_row_id(con, project_id).bytes

    con.execute('INSERT INTO pjt_electrical_trace_paths (id, trace_id, idx, point2d_id) '
                'VALUES (?, ?, ?, ?);', (new_id, trace_id, idx, point2d_id))

    con.commit()


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_electrical_trace_paths',
    pjt_id_field,
    _con.UUIDField('trace_id', no_null=True,
                   references=_con.SQLFieldReference(_electrical_traces.pjt_table,
                                                     _electrical_traces.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.IntField('idx', no_null=True),
    _con.UUIDField('point2d_id', no_null=True,
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION))
)
