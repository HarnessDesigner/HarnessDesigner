# © 2025-2026 Kevin G. Schlosser

"""
Schema and insert helper for ``pjt_wire_service_loops``.

A wire service loop is a placed loop of spare wire. Only the project table is
defined here.
"""

from typing import TYPE_CHECKING

from . import projects as _projects
from . import points3d as _points3d
from . import points_pegboard as _points_pegboard
from . import circuits as _circuits
from . import wires as _wires
from .. import db_connectors as _con
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from ..db_connectors import base as _connector_base


pjt_id_field = _con.UUIDField('id', is_primary=True)


@_check_types.do
def add_pjt_wire_service_loop(con: "_connector_base.ConnectorBase",
                              project_id: int, part_id: bytes, name: str = '',
                              start_point3d_id: bytes | None = None,
                              stop_point3d_id: bytes | None = None,
                              circuit_id: bytes | None = None, notes: str = '',
                              quat3d: list[float] | None = [1.0, 0.0, 0.0, 0.0],
                              angle3d: list[float] | None = [0.0, 0.0, 0.0],
                              is_visible3d: int = 1) -> None:

    """
    Insert a placed wire service loop and commit.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param project_id: Id of the project the row belongs to; it is packed into
                       the new row id.
    :type project_id: int

    :param part_id: Row id of the part of the loop.
    :type part_id: bytes

    :param name: Display name.
    :type name: str

    :param start_point3d_id: Row id of its 3D start point.
    :type start_point3d_id: bytes | None

    :param stop_point3d_id: Row id of its 3D stop point.
    :type stop_point3d_id: bytes | None

    :param circuit_id: Row id of the circuit it is in.
    :type circuit_id: bytes | None

    :param notes: Free text notes.
    :type notes: str

    :param quat3d: Orientation quaternion ``[w, x, y, z]`` in the 3D view.
    :type quat3d: list[float] | None

    :param angle3d: Euler angles ``[x, y, z]`` in the 3D view.
    :type angle3d: list[float] | None

    :param is_visible3d: ``1`` to show it in the 3D view, ``0`` to hide it.
    :type is_visible3d: int
    """

    new_id = _id_generator.generate_project_row_id(con, project_id).bytes

    con.execute('INSERT INTO pjt_wire_service_loops (id, part_id, name, '
                'start_point3d_id, stop_point3d_id, circuit_id, notes, quat3d, '
                'angle3d, is_visible3d) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?);',
                (new_id, part_id, name, start_point3d_id, stop_point3d_id, circuit_id,
                 notes, quat3d, angle3d, is_visible3d))
    con.commit()


pjt_table = _con.SQLTable(
    'pjt_wire_service_loops',
    pjt_id_field,
    _con.UUIDField('part_id', no_null=True,
                   references=_con.SQLFieldReference(_wires.table,
                                                     _wires.id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.TextField('name', default='""', no_null=True),
    _con.UUIDField('start_point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('stop_point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('start_point_pegboard_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('stop_point_pegboard_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('circuit_id', default='NULL',
                   references=_con.SQLFieldReference(_circuits.pjt_table,
                                                     _circuits.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.TextField('notes', default='""', no_null=True),
    _con.TextField('quat3d', default='"[1.0, 0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('angle3d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('quat_pegboard', default='"[1.0, 0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('angle_pegboard', default='"[0.0, 0.0, 0.0]"', no_null=True),
    _con.IntField('is_visible3d', default='1', no_null=True),
    _con.IntField('is_visible_pegboard', default='1', no_null=True),
    _con.IntField('smooth', default='NULL'),
    _con.FloatField('operating_temp', default='NULL'),
    # the cable conductor whose lead this loop is in (part_id is then the CABLE's part; the loop is that conductor's wire)
    _con.UUIDField('cable_conductor_id', default='NULL')
)
