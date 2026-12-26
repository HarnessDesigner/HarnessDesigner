# © 2025-2026 Kevin G. Schlosser

"""
Schema of the project table ``pjt_electrical_traces``: the lines that connect
schematic symbols and housing terminals.
"""

from typing import TYPE_CHECKING

from .. import db_connectors as _con
from .. import id_generator as _id_generator
from . import housings as _housings
from . import points2d as _points2d
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ..db_connectors import base as _connector_base


@_check_types.do
def add_pjt_electrical_trace(con: "_connector_base.ConnectorBase", project_id: int,
        housing_id: bytes, start_point2d_id: bytes, stop_point2d_id: bytes) -> None:
    """
    Add a row to ``pjt_electrical_traces``.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param project_id: Id of the project.
    :type project_id: int

    :param housing_id: Project housing whose box the trace is in.
    :type housing_id: bytes

    :param start_point2d_id: Schematic point the trace starts at.
    :type start_point2d_id: bytes

    :param stop_point2d_id: Schematic point the trace ends at.
    :type stop_point2d_id: bytes
    """

    new_id = _id_generator.generate_project_row_id(con, project_id).bytes

    con.execute('INSERT INTO pjt_electrical_traces (id, housing_id, start_point2d_id, stop_point2d_id) '
                'VALUES (?, ?, ?, ?);', (new_id, housing_id, start_point2d_id, stop_point2d_id))

    con.commit()


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_electrical_traces',
    pjt_id_field,
    _con.UUIDField('housing_id', no_null=True,
                   references=_con.SQLFieldReference(_housings.pjt_table,
                                                     _housings.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('start_point2d_id', no_null=True,
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('stop_point2d_id', no_null=True,
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION))
)
