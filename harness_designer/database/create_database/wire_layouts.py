# © 2025-2026 Kevin G. Schlosser

"""
Schema for ``pjt_wire_layouts``.

One row per wire waypoint placement. A row has exactly one of a schematic, 3D or
peg-board point, since a waypoint belongs to the view it was placed in.
"""

from typing import TYPE_CHECKING

from . import projects as _projects
from . import points3d as _points3d
from . import points2d as _points2d
from . import points_pegboard as _points_pegboard
from .. import db_connectors as _con
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from ..db_connectors import base as _connector_base


pjt_id_field = _con.UUIDField('id', is_primary=True)


@_check_types.do
def add_pjt_wire_layout(con: "_connector_base.ConnectorBase", project_id: int,
                        point2d_id: bytes | None = None,
                        point3d_id: bytes | None = None, notes: str = '',
                        is_visible2d: int = 0, is_visible3d: int = 0) -> None:

    """
    Insert a wire waypoint into ``pjt_wire_layouts`` and commit.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param project_id: Id of the project the row belongs to; it is packed into
                       the new row id.
    :type project_id: int

    :param point2d_id: Row id of the schematic point.
    :type point2d_id: bytes | None

    :param point3d_id: Row id of the 3D point.
    :type point3d_id: bytes | None

    :param notes: Free text notes.
    :type notes: str

    :param is_visible2d: ``1`` to show it in the schematic, ``0`` to hide it.
    :type is_visible2d: int

    :param is_visible3d: ``1`` to show it in the 3D view, ``0`` to hide it.
    :type is_visible3d: int
    """

    new_id = _id_generator.generate_project_row_id(con, project_id).bytes

    con.execute('INSERT INTO pjt_wire_layouts (id, point2d_id, point3d_id, '
                'notes, is_visible2d, is_visible3d) VALUES (?, ?, ?, ?, ?, ?);',
                (new_id, point2d_id, point3d_id, notes, is_visible2d, is_visible3d))

    con.commit()


pjt_table = _con.SQLTable(
    'pjt_wire_layouts',
    pjt_id_field,
    _con.UUIDField('point2d_id', default='NULL',
                   references=_con.SQLFieldReference(_points2d.pjt_table,
                                                     _points2d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),

    _con.UUIDField('point3d_id', default='NULL',
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    # Exactly one of point2d_id/point3d_id/point_pegboard_id is ever
    # non-NULL per row -- a waypoint's layout is keyed to the specific
    # view it was placed in, since waypoint counts differ per view (see
    # PJTWireLayout's own exclusive position handling).
    _con.UUIDField('point_pegboard_id', default='NULL',
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.TextField('notes', default='""', no_null=True),
    _con.IntField('is_visible2d', default='1', no_null=True),
    _con.IntField('is_visible3d', default='1', no_null=True),
    _con.IntField('is_visible_pegboard', default='1', no_null=True),
    _con.IntField('smooth', default='NULL')
)
