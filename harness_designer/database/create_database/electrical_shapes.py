# © 2025-2026 Kevin G. Schlosser

"""
Schema of the project table ``pjt_electrical_shapes``: the boxes and plain lines
drawn in a housing's box in the schematic. They connect nothing.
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
def add_pjt_electrical_shape(con: "_connector_base.ConnectorBase", project_id: int,
        housing_id: bytes, start_point2d_id: bytes, stop_point2d_id: bytes, kind: int, outline: int, width: int = 2, fill: int = 25,
        arrows: int = 0, relief: int = 0) -> None:
    """
    Add a row to ``pjt_electrical_shapes``.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param project_id: Id of the project.
    :type project_id: int

    :param housing_id: Project housing whose box the shape is in.
    :type housing_id: bytes

    :param start_point2d_id: One end of a line, or one corner of a box.
    :type start_point2d_id: bytes

    :param stop_point2d_id: The other end or the opposite corner.
    :type stop_point2d_id: bytes

    :param kind: 0 for a line, 1 for a box.
    :type kind: int

    :param outline: 0 none, 1 dotted, 2 dashed, 3 solid.
    :type outline: int

    :param width: Width of the line or outline, in width steps of the drawing.
    :type width: int

    :param fill: How opaque a box's fill is, in percent.
    :type fill: int

    :param arrows: Arrow heads of a line: 0 none, 1 at the start, 2 at the end, 3 both.
    :type arrows: int

    :param relief: 0 flat, 1 raised, 2 recessed.
    :type relief: int
    """

    new_id = _id_generator.generate_project_row_id(con, project_id).bytes

    con.execute('INSERT INTO pjt_electrical_shapes '
                '(id, housing_id, start_point2d_id, stop_point2d_id, kind, outline, width, fill, arrows, relief) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);',
                (new_id, housing_id, start_point2d_id, stop_point2d_id, kind, outline, width, fill, arrows, relief))

    con.commit()


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_electrical_shapes',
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
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.IntField('kind', no_null=True),
    _con.IntField('outline', no_null=True),
    _con.IntField('width', no_null=True, default='"2"'),
    _con.IntField('fill', no_null=True, default='"25"'),
    _con.IntField('arrows', no_null=True, default='"0"'),
    _con.IntField('relief', no_null=True, default='"0"')
)
