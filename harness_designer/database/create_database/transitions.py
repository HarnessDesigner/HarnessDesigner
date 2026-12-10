# © 2025-2026 Kevin G. Schlosser

"""
Schema and insert helpers for transitions.

Holds the table definition for the catalog table ``transitions`` and for the
project table ``pjt_transitions``, whose rows are the placed instances of those
parts, together with the functions that insert rows.

The branches of a catalog transition are rows of ``transition_branches``.
"""

from typing import TYPE_CHECKING

import os
import json

from . import manufacturers as _manufacturers
from . import series as _series
from . import families as _families
from . import temperatures as _temperatures
from . import colors as _colors
from . import materials as _materials
from . import shapes as _shapes
from . import protections as _protections
from . import images as _images
from . import datasheets as _datasheets
from . import cads as _cads
from . import transition_branches as _transition_branches
from . import projects as _projects
from . import points3d as _points3d
from . import points_pegboard as _points_pegboard
from .. import db_connectors as _con
from ... import logger as _logger
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen
    from ..db_connectors import base as _connector_base


@_check_types.do
def add_transition(con: "_connector_base.ConnectorBase", part_number: str,
                   description: str, mfg: str | None = None,
                   family: str | None = None, series: str | None = None,
                   color: str | None = None, image: str | None = None,
                   datasheet: str | None = None, cad: str | None = None,
                   min_temp: str | None = None, max_temp: str | None = None,
                   material: str | None = None, shape: str | None = None,
                   protection: str | None = None, branch_count: int = 0,
                   adhesive_ids: list[bytes] | None = None, weight: float = 0.0,
                   branches: list[dict] | None = None, commit: bool = True) -> bytes | None:

    """
    Insert one transition and its branches into the catalog.

    Names for the manufacturer and other lookup values are turned into row ids,
    adding lookup rows where needed. The manufacturer, family and series names
    are first cleaned up with
    :func:`~harness_designer.database.create_database.manufacturers.inspect_mfg_fam_series`.
    The ``transitions`` row is always committed. Each entry of ``branches`` is
    then added with
    :func:`~harness_designer.database.create_database.transition_branches.add_transition_branch`,
    numbered in list order; a branch that fails is logged and skipped.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param part_number: Part number, unique within the table.
    :type part_number: str

    :param description: Description of the part.
    :type description: str

    :param mfg: Manufacturer name; the manufacturer row is added when it is
                missing.
    :type mfg: str | None

    :param family: Product family of that manufacturer, added when missing.
    :type family: str | None

    :param series: Product series of that manufacturer, added when missing.
    :type series: str | None

    :param color: Colour name looked up in ``colors``. A name that is not there
                  is logged and stored as the nil id.
    :type color: str | None

    :param image: Image URL or local file, see
                  :func:`~harness_designer.database.create_database.images.get_image_id`.
    :type image: str | None

    :param datasheet: Datasheet URL or local file.
    :type datasheet: str | None

    :param cad: CAD file URL or local file.
    :type cad: str | None

    :param min_temp: Minimum temperature such as ``"-40°C"``; the temperature
                     row is added when missing.
    :type min_temp: str | None

    :param max_temp: Maximum temperature such as ``"+125°C"``; the temperature
                     row is added when missing.
    :type max_temp: str | None

    :param material: Material name, added when missing.
    :type material: str | None

    :param shape: Shape name, added when missing.
    :type shape: str | None

    :param protection: Protection name, added when missing.
    :type protection: str | None

    :param branch_count: Number of branches.
    :type branch_count: int

    :param adhesive_ids: Row ids of the adhesives, stored as the text of the
                         list.
    :type adhesive_ids: list[bytes] | None

    :param weight: Weight of the part.
    :type weight: float

    :param branches: One dict of keyword arguments per branch for
                     ``add_transition_branch``, without ``con``, ``idx``,
                     ``transition_id`` and ``commit``.
    :type branches: list[dict] | None

    :param commit: Passed on to the branch inserts, and controls whether the new
                   id is returned.
    :type commit: bool

    :returns: The new row's id when ``commit`` is set, otherwise ``None``.
    :rtype: bytes | None
    """

    if adhesive_ids is None:
        adhesive_ids = []

    if branches is None:
        branches = []

    mfg, family, series = _manufacturers.inspect_mfg_fam_series(mfg, family, series)

    mfg_id = _manufacturers.get_mfg_id(con, mfg)
    series_id = _series.get_series_id(con, series, mfg_id)
    family_id = _families.get_family_id(con, family, mfg_id)
    color_id = _colors.get_color_id(con, color)
    material_id = _materials.get_material_id(con, material)
    shape_id = _shapes.get_shape_id(con, shape)
    min_temp_id = _temperatures.get_temperature_id(con, min_temp)
    max_temp_id = _temperatures.get_temperature_id(con, max_temp)
    protection_id = _protections.get_protection_id(con, protection)
    image_id = _images.get_image_id(con, image)
    cad_id = _cads.get_cad_id(con, cad)
    datasheet_id = _datasheets.get_datasheet_id(con, datasheet)

    transition_id = _id_generator.generate_global_row_id(con).bytes
    con.execute('INSERT INTO transitions (id, part_number, description, mfg_id, '
                'family_id, series_id, color_id, image_id, datasheet_id, cad_id, '
                'min_temp_id, max_temp_id, material_id, shape_id, protection_id, '
                'branch_count, adhesive_ids, weight) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);',
                (transition_id, part_number, description, mfg_id, family_id, series_id, color_id,
                 image_id, datasheet_id, cad_id, min_temp_id, max_temp_id, material_id,
                 shape_id, protection_id, branch_count,
                 str(adhesive_ids), weight))

    con.commit()
    _logger.database(f'transition added "{part_number}"')

    for i, branch in enumerate(branches):
        try:
            _transition_branches.add_transition_branch(con, i, transition_id, commit=commit, **branch)
        except Exception as err:
            _logger.traceback(err)

    if commit:
        return transition_id


@_check_types.do
def add_pjt_transition(con: "_connector_base.ConnectorBase", project_id: int,
                       part_id: bytes, point3d_id: bytes | None = None,
                       name: str = '', notes: str = '',
                       quat3d: list[float] | None = None,
                       angle3d: list[float] | None = None,
                       is_visible3d: int = 1) -> None:

    """
    Insert a placed transition into ``pjt_transitions`` and commit.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param project_id: Id of the project the row belongs to; it is packed into
                       the new row id.
    :type project_id: int

    :param part_id: Row id of the transition in ``transitions``.
    :type part_id: bytes

    :param point3d_id: Row id of its 3D position.
    :type point3d_id: bytes | None

    :param name: Display name.
    :type name: str

    :param notes: Free text notes.
    :type notes: str

    :param quat3d: Orientation quaternion ``[w, x, y, z]`` in the 3D view.
                   ``None`` stores the identity.
    :type quat3d: list[float] | None

    :param angle3d: Euler angles ``[x, y, z]`` in the 3D view. ``None`` stores
                    all zeros.
    :type angle3d: list[float] | None

    :param is_visible3d: ``1`` to show it in the 3D view, ``0`` to hide it.
    :type is_visible3d: int
    """

    if quat3d is None:
        quat3d = [1.0, 0.0, 0.0, 0.0]

    if angle3d is None:
        angle3d = [0.0, 0.0, 0.0]

    new_id = _id_generator.generate_project_row_id(con, project_id).bytes

    con.execute('INSERT INTO pjt_transitions (id, part_id, point3d_id, name, '
                'notes, quat3d, angle3d, is_visible3d) VALUES (?, ?, ?, ?, ?, ?, ?, ?);',
                (new_id, part_id, point3d_id, name, notes, quat3d, angle3d, is_visible3d))

    con.commit()


@_check_types.do
def add_transitions(con: "_connector_base.ConnectorBase",
                    data: tuple[dict] | list[dict]) -> None:

    """
    Add several transitions to the ``transitions`` table.

    Calls :func:`add_transition` once per entry, so each row is committed by
    itself.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param data: One dict of keyword arguments for :func:`add_transition` per
                 row, without ``con``.
    :type data: tuple[dict] | list[dict]
    """

    for line in data:
        add_transition(con, **line)


@_check_types.do
def add_records(con: "_connector_base.ConnectorBase",  # NOQA
                splash: "_splash_screen.Splash", data_path: str) -> None:  # NOQA

    """
    Refuse to seed the ``transitions`` table.

    The application does not seed the ``transitions`` table any more, so this
    always raises. None of the arguments are used.

    :param con: Database connector the statements are run on.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param splash: Splash screen. Not used.
    :type splash: :class:`~harness_designer.splash_screen.Splash`

    :param data_path: Folder of the seed data. Not used.
    :type data_path: str

    :raises NotImplementedError: Always.
    """

    raise NotImplementedError


id_field = _con.UUIDField('id', is_primary=True)

table = _con.SQLTable(
    'transitions',
    id_field,
    _con.TextField('part_number', is_unique=True, no_null=True),
    _con.TextField('description', default='""', no_null=True),
    _con.UUIDField('mfg_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_manufacturers.table,
                                                     _manufacturers.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('family_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_families.table,
                                                     _families.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('series_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_series.table,
                                                     _series.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('color_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_colors.table,
                                                     _colors.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('image_id', default='NULL',
                   references=_con.SQLFieldReference(_images.table,
                                                     _images.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('datasheet_id', default='NULL',
                   references=_con.SQLFieldReference(_datasheets.table,
                                                     _datasheets.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('cad_id', default='NULL',
                   references=_con.SQLFieldReference(_cads.table,
                                                     _cads.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),

    _con.UUIDField('min_temp_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_temperatures.table,
                                                     _temperatures.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('max_temp_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_temperatures.table,
                                                     _temperatures.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('material_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_materials.table,
                                                     _materials.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('shape_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_shapes.table,
                                                     _shapes.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('protection_id', default="X'00000000000000000000000000000000'", no_null=True,
                   references=_con.SQLFieldReference(_protections.table,
                                                     _protections.id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.IntField('branch_count', default='0', no_null=True),
    _con.TextField('adhesive_ids', default='"[]"', no_null=True),
    _con.FloatField('weight', default='"0.0"', no_null=True)
)


pjt_id_field = _con.UUIDField('id', is_primary=True)

pjt_table = _con.SQLTable(
    'pjt_transitions',
    pjt_id_field,
    _con.UUIDField('part_id', no_null=True,
                   references=_con.SQLFieldReference(table,
                                                     id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('point3d_id', default="NULL",
                   references=_con.SQLFieldReference(_points3d.pjt_table,
                                                     _points3d.pjt_id_field,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('point_pegboard_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.UUIDField('table_point_peg_id', default="NULL",
                   references=_con.SQLFieldReference(_points_pegboard.pjt_table,
                                                     _points_pegboard.pjt_id_field,
                                                     on_delete=_con.REFERENCE_NO_ACTION,
                                                     on_update=_con.REFERENCE_NO_ACTION)),
    _con.TextField('name', default='""', no_null=True),
    _con.TextField('notes', default='""', no_null=True),
    _con.TextField('quat3d', default='"[1.0, 0.0, 0.0, 0.0]"', no_null=True),
    _con.TextField('angle3d', default='"[0.0, 0.0, 0.0]"', no_null=True),
    # Defaulted to a -90-degree X rotation (quat [w, x, y, z] =
    # [0.7071067811865476, -0.7071067811865476, 0.0, 0.0], confirmed via
    # Angle.from_euler(-90.0, 0.0, 0.0)._q -- NOT identity, unlike every
    # other pegboard-placed table's own quat_pegboard/angle_pegboard
    # default) -- a transition's own branch geometry is built in the
    # SAME native/catalog orientation the 3D view uses (no separate
    # "flatten" transform anywhere in objects_pegboard/transition.py),
    # so this default is what makes it render flat on the peg-board
    # right out of the gate. The peg-board's own rotation UI only ever
    # touches Y (see TRANSITION_DESIGN.md), so this X component is never
    # written again after a transition is first placed. See
    # TRANSITION_DESIGN.md's own record of this decision.
    _con.TextField(
        'quat_pegboard',
        default='"[0.7071067811865476, -0.7071067811865476, 0.0, 0.0]"', no_null=True),
    _con.TextField('angle_pegboard', default='"[-90.0, 0.0, 0.0]"', no_null=True),
    _con.IntField('is_visible3d', default='1', no_null=True),
    _con.IntField('is_visible_pegboard', default='1', no_null=True),
    _con.IntField('smooth', default='NULL')
)
