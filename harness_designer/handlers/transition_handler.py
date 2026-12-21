# © 2025-2026 Kevin G. Schlosser

"""
Transition placement helpers and the handlers for routed wire placement.

The placement helper functions are reused by
``objects.objects_3d.transition.Transition.start_add`` (see
``add_handlers.editor_3d.transition`` for the actual interactive placement
session, which replaced this module's own former ``AddTransitionHandler``).
:class:`RouteThroughTransitionHandler`, :class:`RouteThroughBundleHandler` and
:class:`RoutedWireHandler` have no UI entry point anywhere in the app. They are
kept as-is and are not part of that migration.

The branch highlighting and clearing of
:class:`RouteThroughTransitionHandler` and :class:`RoutedWireHandler` were
updated (2026-09-28) to use ``Transition.highlight_branch``/``branch_fits``
instead of a branch's own (now removed) ``identify()``, since a branch is no
longer its own pickable ``Base3D`` object (see the module docstring of
``objects_3d.transition``). ``RouteThroughTransitionHandler.release_capture``
was updated the same way, using ``Transition.hit_test_branch_ray`` in place of
the generic canvas picker to resolve the branch.

``RoutedWireHandler``'s own branch picking (``_handle_routing_click`` and
``_handle_exit_click``, ``isinstance(selected, _Branch3D)`` against a plain
``gl.object_picker.find_object`` result) was left AS IS. It was already dead
and is now structurally unreachable rather than just unwired (``find_object``
can never resolve to a branch any more, so that ``isinstance`` is always
``False``). Fixing it needs the same ``_object_picker.build_ray``/
``hit_test_branch_ray`` swap the other two handlers got, folded into its own
mixed wire/bundle/branch pick logic. It is left for whoever revives this
handler, since there is still no way to exercise or verify it.
"""

from typing import TYPE_CHECKING, Union as _Union

import math
import numpy as np

from . import handler_base as _handler_base
from ..geometry import point as _point
from ..gl import object_picker as _object_picker
from ..objects import bundle as _bundle
from ..objects.objects_pegboard import base_pegboard as _base_pegboard
from ..objects import wire as _wire
from ..objects import wire_layout as _wire_layout
from .. import utils as _utils
from ..gl import materials as _materials
from .. import config as _config
from .. import color as _color
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..database.project_db import pjt_bases as _pjt_bases
    from ..database.project_db import pjt_wire as _pjt_wire
    from ..database.project_db import pjt_bundle as _pjt_bundle
    from ..database.project_db import pjt_transition as _pjt_transition
    from ..database.project_db import pjt_transition_branch as _pjt_transition_branch
    from ..database.global_db import transition_branch as _global_transition_branch
    from ..objects import transition as _transition_obj
    from ..gl.canvas_3d import camera as _camera
    from .. import ui as _ui
    from ..objects import project as _project
    from ..objects.objects_3d import transition as _transition_3d


Config = _config.Config.colors
_SNAP_THRESHOLD = 5.0

# Public (not module-private): used by several other modules directly
# (add_handlers.editor_3d.bundle/transition, handlers.wire_routing_drag)
# for the same green/orange/blue fit-highlight materials this module's
# own branch-highlighting code uses.
HOVER_HIGHLIGHT = _materials.Plastic(_color.Color(0.2, 0.6, 1.0, 0.8))
BRANCH_FIT = _materials.Plastic(_color.Color(0.3, 1.0, 0.3, 1.0))
BRANCH_NO_FIT = _materials.Plastic(_color.Color(1.0, 0.4, 0.0, 1.0))


# ---------------------------------------------------------------------------
# Point / DB helpers
# ---------------------------------------------------------------------------

@_check_types.do
def _repoint_all_references(
    ptables: "_pjt_bases.PJTTables",
    old_point_id: int,
    new_point_id: int
) -> None:

    """
    Move every project table reference from one 3D point to another.

    Every column of every project table whose name ends in ``point3d_id`` is looked at, the
    same rule ``PJTTableBase.find_unreferenced_point3d_ids`` uses, so a table added to the
    schema is covered without a list here. The rows that hold the old point are found with a
    read and changed with ``PJTTableBase.batch_update``, which writes through the table's
    cache, or holds the change in it while a gesture is open (the read does not see a
    change a gesture is still holding). Raw ``UPDATE`` statements are not used: they would
    leave the cache pointing at the old point until the project was reloaded.

    :param ptables: The project database tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param old_point_id: The point row id to replace.
    :type old_point_id: bytes

    :param new_point_id: The point row id to use instead.
    :type new_point_id: bytes
    """

    for table in ptables.tables:
        for col in table.field_names:
            if not col.endswith('point3d_id'):
                continue

            table.execute(f'SELECT id FROM {table.__table_name__} WHERE {col} = ?;',
                          (old_point_id,))

            row_ids = [row[0] for row in table.fetchall()]

            if not row_ids:
                continue

            table.batch_update([col], [(new_point_id, row_id) for row_id in row_ids])


@_check_types.do
def _delete_point_if_orphaned(ptables: "_pjt_bases.PJTTables", point_id: int) -> None:
    """
    Delete a 3D point row if nothing refers to it any more.

    The row's own ``is_referenced`` decides, and the delete goes through the row (and so the
    table and its cache), not a ``DELETE`` statement.

    :param ptables: The project database tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param point_id: The ``pjt_points3d`` row id.
    :type point_id: bytes
    """

    table = ptables.pjt_points3d_table

    if point_id not in table:
        return

    point = table[point_id]

    if point.is_referenced():
        return

    point.delete()


@_check_types.do
def _insert_wire(
    ptables: "_pjt_bases.PJTTables",
    part_id: bytes,
    name: str,
    circuit_id: bytes | None,
    start_id: bytes | None,
    stop_id: bytes | None,
    visible: bool
) -> "_pjt_wire.PJTWire":
    """
    Insert a new project wire row between two points.

    :param ptables: The project database tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param part_id: Catalog wire part id.
    :type part_id: bytes

    :param name: Name of the wire.
    :type name: str

    :param circuit_id: Circuit the wire belongs to, if any.
    :type circuit_id: bytes | None

    :param start_id: 3D point row id of the wire's start.
    :type start_id: bytes | None

    :param stop_id: 3D point row id of the wire's stop.
    :type stop_id: bytes | None

    :param visible: Whether the wire is shown in the 3D view.
    :type visible: bool

    :returns: The new wire row.
    :rtype: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`
    """

    return ptables.pjt_wires_table.insert(
        part_id, name, circuit_id, start_id, stop_id,
        None, None, visible, False, None, None, False)


@_check_types.do
def _insert_bundle(
    ptables: "_pjt_bases.PJTTables", part_id: bytes, name: str, start_id: bytes, stop_id: bytes
) -> "_pjt_bundle.PJTBundle":
    """
    Insert a new project bundle row between two points.

    :param ptables: The project database tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param part_id: Catalog bundle cover part id.
    :type part_id: bytes

    :param name: Name of the bundle.
    :type name: str

    :param start_id: 3D point row id of the bundle's start.
    :type start_id: bytes

    :param stop_id: 3D point row id of the bundle's stop.
    :type stop_id: bytes

    :returns: The new bundle row.
    :rtype: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`
    """

    return ptables.pjt_bundles_table.insert(part_id, name, start_id, stop_id)


@_check_types.do
def _walk_bundle_chain(bundle_db_obj: "_pjt_bundle.PJTBundle", ptables: "_pjt_bases.PJTTables") -> list[bytes]:
    """
    Walk a chain of bundle sections from one free end to the other.

    Starting at the given section it follows, in both directions, every point that
    has a bundle layout on it to the next bundle section that starts or stops
    there.

    :param bundle_db_obj: Any section of the chain.
    :type bundle_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :param ptables: The project database tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :returns: The ordered point row ids, from one end of the chain through each
              layout point to the other end.
    :rtype: list[bytes]
    """

    @_check_types.do
    def _has_layout(point_id: bytes) -> bool:
        """
        Test whether a bundle layout sits on a point.

        :param point_id: A 3D point row id.
        :type point_id: bytes

        :returns: ``True`` when a layout uses the point.
        :rtype: bool
        """

        return bool(ptables.pjt_bundle_layouts_table.select(
            'id', position3d_id=point_id))

    @_check_types.do
    def _next_section(current_id: bytes, from_point_id: bytes, visited: set[bytes]) -> bytes | None:
        """
        Find the bundle section that continues the chain past a point.

        :param current_id: Row id of the section being left.
        :type current_id: bytes

        :param from_point_id: Point the next section has to start or stop at.
        :type from_point_id: bytes

        :param visited: Row ids of sections already walked, which are skipped.
        :type visited: set[bytes]

        :returns: The next section's row id, or ``None`` at the end of the chain.
        :rtype: bytes | None
        """

        rows = (ptables.pjt_bundles_table.select(
            'id', start_point3d_id=from_point_id) +
                ptables.pjt_bundles_table.select(
                    'id', stop_point3d_id=from_point_id))

        for row in rows:
            bid = row[0]
            if bid != current_id and bid not in visited:
                return bid

        return None

    @_check_types.do
    def _walk_direction(start_section_id: bytes, leaving_point_id: bytes) -> list[bytes]:
        """
        Collect the point ids from one end of a section to the end of the chain.

        :param start_section_id: Row id of the section to start from.
        :type start_section_id: bytes

        :param leaving_point_id: The end of that section to walk out through.
        :type leaving_point_id: bytes

        :returns: The point ids in walking order, starting with *leaving_point_id*.
        :rtype: list[bytes]
        """

        pts, current_id, current_pt = [], start_section_id, leaving_point_id
        visited = {start_section_id}
        while True:
            pts.append(current_pt)
            if not _has_layout(current_pt):
                break

            next_id = _next_section(current_id, current_pt, visited)
            if next_id is None:
                break

            visited.add(next_id)
            next_db = ptables.pjt_bundles_table[next_id]
            next_start = next_db.start_position3d_id
            next_stop = next_db.stop_position3d_id
            current_pt = next_stop if next_start == current_pt else next_start
            current_id = next_id

        return pts

    section_id = bundle_db_obj.db_id
    start_id = bundle_db_obj.start_position3d_id
    stop_id = bundle_db_obj.stop_position3d_id
    toward_start = _walk_direction(section_id, start_id)
    toward_stop = _walk_direction(section_id, stop_id)

    return list(reversed(toward_start)) + toward_stop


@_check_types.do
def _wire_area(conc_wire: "_pjt_wire.PJTWire") -> float:
    """
    Cross-sectional area of a wire, including its insulation.

    :param conc_wire: A concentric wire row; its ``wire.part.od_mm`` is read.
    :type conc_wire: :class:`~harness_designer.database.project_db.pjt_concentric_wire.PJTConcentricWire`

    :returns: The area in mm², or ``0.0`` when the part has no outside diameter.
    :rtype: float
    """

    od = conc_wire.wire.part.od_mm

    return math.pi * (od / 2.0) ** 2 if od else 0.0


@_check_types.do
def effective_diameter(conc_wires: list["_pjt_wire.PJTWire"], global_branch: "_global_transition_branch.TransitionBranch") -> float:
    """
    Packed diameter of the wires in a branch, never below its minimum.

    The area of the wires is increased by 15% for the air gaps between them.

    This is not the bundle diameter rule, which is
    ``handlers.bundle_diameter.effective_diameter``.

    :param conc_wires: Concentric wire rows carried by the branch.
    :type conc_wires: list[:class:`~harness_designer.database.project_db.pjt_concentric_wire.PJTConcentricWire`]

    :param global_branch: The catalog branch, for its ``min_dia``.
    :type global_branch: :class:`~harness_designer.database.global_db.transition_branch.TransitionBranch`

    :returns: The diameter in mm.
    :rtype: float
    """

    if not conc_wires:
        return float(global_branch.min_dia)

    total_area = sum(_wire_area(cw) for cw in conc_wires)
    raw = 2.0 * math.sqrt(total_area * 1.15 / math.pi)

    return max(raw, float(global_branch.min_dia))


@_check_types.do
def assign_wires_to_branches(conc_wires: list, global_output_branches: list) -> list:
    """
    Distribute wires over a transition's output branches.

    First come, first served: each wire goes into the first branch that stays
    within its ``max_dia`` with the wire added. A wire that fits nowhere is put in
    the last branch.

    :param conc_wires: Concentric wire rows to distribute.
    :type conc_wires: list

    :param global_output_branches: The catalog output branches.
    :type global_output_branches: list

    :returns: One list of wires per output branch, in branch order.
    :rtype: list
    """

    assignments = [[] for _ in global_output_branches]
    for cw in conc_wires:
        placed = False
        for i, (g_br, assigned) in enumerate(zip(global_output_branches, assignments)):
            if effective_diameter(assigned + [cw], g_br) <= float(g_br.max_dia):
                assigned.append(cw)
                placed = True
                break

        if not placed:
            assignments[-1].append(cw)

    return assignments


@_check_types.do
def _set_angle_from_bundle(
    transition_db_obj: "_pjt_transition.PJTTransition",  # NOQA
    bundle: _bundle.Bundle
) -> None:
    """
    Turn a transition so its local X axis follows a bundle's direction.

    The direction runs from the bundle's start to its stop. World +Z is used as the
    up direction (+Y when the bundle is nearly vertical). Nothing changes when the
    bundle has no length.

    :param transition_db_obj: The transition row whose ``angle3d`` is set.
    :type transition_db_obj: :class:`~harness_designer.database.project_db.pjt_transition.PJTTransition`

    :param bundle: The bundle to align with.
    :type bundle: :class:`~harness_designer.objects.bundle.Bundle`
    """

    p1 = bundle.obj3d.start_position.as_numpy
    p2 = bundle.obj3d.stop_position.as_numpy
    seg = p2 - p1
    seg_len = float(np.linalg.norm(seg))
    if seg_len < 1e-8:
        return

    x_axis = seg / seg_len

    world_up = np.array([0.0, 0.0, 1.0], dtype=float)
    if abs(float(np.dot(x_axis, world_up))) > 0.99:
        world_up = np.array([0.0, 1.0, 0.0], dtype=float)

    z_axis = np.cross(x_axis, world_up)  # NOQA
    z_len = float(np.linalg.norm(z_axis))
    if z_len < 1e-8:
        return

    z_axis /= z_len
    y_axis = np.cross(z_axis, x_axis)  # NOQA
    rot_mat = np.column_stack([x_axis, y_axis, z_axis]).astype(np.float64)

    # Shepperd stable quaternion from rotation matrix
    trace = rot_mat[0, 0] + rot_mat[1, 1] + rot_mat[2, 2]
    if trace > 0:
        s = math.sqrt(trace + 1.0) * 2
        qw = 0.25 * s
        qx = (rot_mat[2, 1] - rot_mat[1, 2]) / s
        qy = (rot_mat[0, 2] - rot_mat[2, 0]) / s
        qz = (rot_mat[1, 0] - rot_mat[0, 1]) / s

    elif rot_mat[0, 0] > rot_mat[1, 1] and rot_mat[0, 0] > rot_mat[2, 2]:
        s = math.sqrt(1.0 + rot_mat[0, 0] - rot_mat[1, 1] - rot_mat[2, 2]) * 2
        qw = (rot_mat[2, 1] - rot_mat[1, 2]) / s
        qx = 0.25 * s
        qy = (rot_mat[0, 1] + rot_mat[1, 0]) / s
        qz = (rot_mat[0, 2] + rot_mat[2, 0]) / s

    elif rot_mat[1, 1] > rot_mat[2, 2]:
        s = math.sqrt(1.0 + rot_mat[1, 1] - rot_mat[0, 0] - rot_mat[2, 2]) * 2
        qw = (rot_mat[0, 2] - rot_mat[2, 0]) / s
        qx = (rot_mat[0, 1] + rot_mat[1, 0]) / s
        qy = 0.25 * s
        qz = (rot_mat[1, 2] + rot_mat[2, 1]) / s

    else:
        s = math.sqrt(1.0 + rot_mat[2, 2] - rot_mat[0, 0] - rot_mat[1, 1]) * 2
        qw = (rot_mat[1, 0] - rot_mat[0, 1]) / s
        qx = (rot_mat[0, 2] + rot_mat[2, 0]) / s
        qy = (rot_mat[1, 2] + rot_mat[2, 1]) / s
        qz = 0.25 * s

    obj_angle = transition_db_obj.angle3d
    old_euler = obj_angle.as_euler_float

    new_euler = (
        _handler_base.HandlerBase.euler_from_matrix_continuous(rot_mat, old_euler))

    obj_angle._q.w, obj_angle._q.x = float(qw), float(qx)  # NOQA
    obj_angle._q.y, obj_angle._q.z = float(qy), float(qz)  # NOQA
    cache = obj_angle._Angle__euler_angles  # NOQA
    if cache is not None:
        cache[0], cache[1], cache[2] = new_euler[0], new_euler[1], new_euler[2]

    obj_angle._matrix[:] = obj_angle._q.as_matrix  # NOQA
    obj_angle._process_callbacks()  # NOQA


@_check_types.do
def _create_branch_concentric(ptables: "_pjt_bases.PJTTables", branch_db: "_pjt_transition_branch.PJTTransitionBranch", conc_wires: list["_pjt_wire.PJTWire"], diameter: float) -> None:
    """
    Create the concentric, layer and wire rows for one transition branch.

    A concentric row is always created. A single layer holding every wire is only
    added when there are wires, after which the transition's wire table is told
    that its wires changed.

    :param ptables: The project database tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param branch_db: The transition branch row.
    :type branch_db: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`

    :param conc_wires: Wire entries to put in the layer; ``wire_id`` of each is
                       used.
    :type conc_wires: list[:class:`~harness_designer.database.project_db.pjt_concentric_wire.PJTConcentricWire`]

    :param diameter: Diameter of the layer in mm.
    :type diameter: float
    """

    conc_db = ptables.pjt_concentrics_table.insert(None, branch_db.db_id)
    if not conc_wires:
        return

    layer_db = ptables.pjt_concentric_layers_table.insert(
        0, len(conc_wires), 0, conc_db.db_id, diameter)

    for idx, cw in enumerate(conc_wires):
        point2d = ptables.pjt_points2d_table.insert(0.0, 0.0, 0.0)
        ptables.pjt_concentric_wires_table.insert(
            layer_db.db_id, idx, cw.wire_id, point2d.db_id, False)

    # The transition's one table lists every branch's wires
    # (PJTTransition.wires is the union of its branches' own).
    _base_pegboard.notify_table_wires_changed(branch_db.transition)


@_check_types.do
def _find_bundle(mouse_pos: _point.Point, camera: "_camera.Camera",
                  project: "_project.Project") -> _bundle.Bundle | None:
    """
    Find the bundle under, or close to, the mouse.

    A bundle the object picker hits wins. Otherwise the bundle in the 3D view
    whose start to stop line is nearest the mouse (on the focal plane) is taken,
    if it is within the snap threshold.

    :param mouse_pos: Mouse position on screen.
    :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

    :param camera: The 3D view's camera.
    :type camera: :class:`~harness_designer.gl.canvas_3d.camera.Camera`

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :returns: The bundle, or ``None``.
    :rtype: :class:`~harness_designer.objects.bundle.Bundle` | None
    """

    selected = _object_picker.find_object(mouse_pos, camera, camera.canvas)

    if isinstance(selected, _bundle.Bundle):
        return selected

    world_pos = camera.get_position_on_focal_plane(mouse_pos).as_numpy
    best, best_dist_sq = None, _SNAP_THRESHOLD ** 2

    for bndl in project.bundles:
        if not bndl.is_in_3dview:
            continue

        p1 = bndl.obj3d.start_position.as_numpy
        p2 = bndl.obj3d.stop_position.as_numpy
        seg = p2 - p1
        seg_len_sq = float(np.dot(seg, seg))
        if seg_len_sq < 1e-8:
            continue

        t = max(0.0, min(1.0, float(np.dot(world_pos - p1, seg)) / seg_len_sq))
        dist_sq = float(np.sum((world_pos - (p1 + t * seg)) ** 2))
        if dist_sq < best_dist_sq:
            best_dist_sq, best = dist_sq, bndl

    return best


@_check_types.do
def is_bundle_end_free(ptables: "_pjt_bases.PJTTables", bundle: _bundle.Bundle, endpoint: str) -> bool:
    """
    Test whether nothing is attached to one end of a bundle.

    BUNDLE_PLACEMENT.md section 5/8 calls for "free-end/free-branch helpers" for
    placement and says that which source of truth defines "free" had to be settled
    while writing them. It is settled here as: a point row that no transition
    branch already references. This mirrors the by-point-id lookup that
    ``PJTTransitionBranch.bundle`` does in the other direction (branch to attached
    bundle, by matching ``start_point3d_id``/``stop_point3d_id``). Public because
    ``handlers.wire_routing_drag`` calls it from outside this module.

    :param ptables: The project database tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param bundle: The bundle to check.
    :type bundle: :class:`~harness_designer.objects.bundle.Bundle`

    :param endpoint: ``'start'`` or ``'stop'``.
    :type endpoint: str

    :returns: ``True`` when no transition branch uses that end's point.
    :rtype: bool
    """

    point_id = (bundle.db_obj.start_position3d_id if endpoint == 'start'
                else bundle.db_obj.stop_position3d_id)

    rows = ptables.pjt_transition_branches_table.select('id', point3d_id=point_id)
    return not rows


@_check_types.do
def _find_free_bundle_end(
    mouse_pos: _point.Point, camera: "_camera.Camera", project: "_project.Project"
) -> tuple[_bundle.Bundle, _point.Point] | None:
    """
    Find the closest free bundle end within snapping distance of the mouse.

    BUNDLE_PLACEMENT.md section 4: "no mid-bundle placement... a transition is
    never snapped onto the middle of a bundle". Unlike :func:`_find_bundle` (kept
    for whatever still-reachable code uses it), only the two real endpoints of each
    bundle are considered, and one already attached to a transition branch is
    skipped.

    :param mouse_pos: Mouse position on screen.
    :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

    :param camera: The 3D view's camera.
    :type camera: :class:`~harness_designer.gl.canvas_3d.camera.Camera`

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :returns: The bundle and the end point itself (not a ``'start'``/``'stop'``
              label; the caller tells which end it is with ``is`` against the
              bundle's ``start_position``/``stop_position``), or ``None``.
    :rtype: tuple[:class:`~harness_designer.objects.bundle.Bundle`,
            :class:`~harness_designer.geometry.point.Point`] | None
    """

    world_pos = camera.get_position_on_focal_plane(mouse_pos).as_numpy
    ptables = project.ptables

    best = None
    best_dist_sq = _SNAP_THRESHOLD ** 2

    for bndl in project.bundles:
        if not bndl.is_in_3dview:
            continue

        # 'start'/'stop' here only ever select which of the bundle's two
        # DB columns is_bundle_end_free checks -- the two real candidate
        # points themselves are what actually gets compared/returned.
        for endpoint, point in (
            ('start', bndl.obj3d.start_position), ('stop', bndl.obj3d.stop_position)
        ):
            if not is_bundle_end_free(ptables, bndl, endpoint):
                continue

            dist_sq = float(np.sum((world_pos - point.as_numpy) ** 2))
            if dist_sq < best_dist_sq:
                best_dist_sq, best = dist_sq, (bndl, point)

    return best


@_check_types.do
def _find_free_branch_ray(
    origin: np.ndarray, direc: np.ndarray, project: "_project.Project",
    exclude_transition: _Union["_transition_obj.Transition", None] = None
) -> tuple["_transition_obj.Transition", "_transition_3d.Branch"] | None:
    """
    Find the first free transition branch a world-space ray hits.

    This is the bundle placement mirror of :func:`_find_free_bundle_end`, which
    finds a free bundle end for a transition being placed; this finds a free branch
    (no bundle attached) for a bundle being placed. It is the same
    first-hit-wins scan that ``RouteThroughTransitionHandler.release_capture`` and
    ``RoutedWireHandler._highlight_exit_branches`` use: there is no "closest"
    comparison between transitions, since a real ray-sphere intersection
    (``Transition.hit_test_branch_ray``) makes a hit unambiguous and transitions
    essentially never overlap along one ray.

    :param origin: Ray origin from ``gl.object_picker.build_ray``.
    :type origin: :class:`~numpy.ndarray`

    :param direc: Ray direction from ``gl.object_picker.build_ray``.
    :type direc: :class:`~numpy.ndarray`

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param exclude_transition: A transition to skip entirely. BUNDLE_PLACEMENT.md
                               section 5's hard rule is that "a bundle cannot have
                               both of its ends connected to the same transition",
                               so a bundle's start transition is never offered
                               again for its stop end.
    :type exclude_transition: :class:`~harness_designer.objects.transition.Transition` | None

    :returns: The transition and the branch, or ``None``.
    :rtype: tuple[:class:`~harness_designer.objects.transition.Transition`,
            :class:`~harness_designer.objects.objects_3d.transition.Branch`] | None
    """

    for t_obj in project.transitions:
        if t_obj is exclude_transition:
            continue

        branch = t_obj.obj3d.hit_test_branch_ray(origin, direc)
        if branch is None:
            continue

        if branch.db_obj is not None and branch.db_obj.bundle is not None:
            continue  # already occupied

        return t_obj, branch

    return None


@_check_types.do
def _rotation_matrix_between(v_from: np.ndarray, v_to: np.ndarray) -> np.ndarray:
    """
    Rotation matrix that turns one direction onto another.

    Rodrigues' rotation formula. This is plain linear algebra, not the matrix to
    Euler decomposition that :func:`_apply_rotation` has to do (see that function
    for why THAT part is the delicate one).

    :param v_from: Direction to rotate from; normalized here.
    :type v_from: :class:`~numpy.ndarray`

    :param v_to: Direction to rotate onto; normalized here.
    :type v_to: :class:`~numpy.ndarray`

    :returns: A 3x3 rotation matrix.
    :rtype: :class:`~numpy.ndarray`
    """

    norm_from = float(np.linalg.norm(v_from))
    norm_to = float(np.linalg.norm(v_to))
    v_from = v_from / (norm_from or 1.0)
    v_to = v_to / (norm_to or 1.0)

    axis = np.cross(v_from, v_to)
    axis_len = float(np.linalg.norm(axis))
    cos_angle = float(np.clip(np.dot(v_from, v_to), -1.0, 1.0))

    if axis_len < 1e-8:
        if cos_angle > 0:
            return np.eye(3, dtype=np.float64)

        # 180 degrees -- v_from and v_to are anti-parallel, so any axis
        # perpendicular to v_from is a valid rotation axis.
        perp = np.array([1.0, 0.0, 0.0]) if abs(v_from[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        axis = np.cross(v_from, perp)
        axis /= np.linalg.norm(axis)
        angle = math.pi
    else:
        axis = axis / axis_len
        angle = math.acos(cos_angle)

    k = np.array([
        [0.0, -axis[2], axis[1]],
        [axis[2], 0.0, -axis[0]],
        [-axis[1], axis[0], 0.0],
    ], dtype=np.float64)

    return np.eye(3, dtype=np.float64) + math.sin(angle) * k + (1.0 - math.cos(angle)) * (k @ k)


@_check_types.do
def _apply_rotation(transition_db_obj: "_pjt_transition.PJTTransition", rot_mat: np.ndarray) -> None:
    """
    Set a transition's ``angle3d`` from a rotation matrix without a jump.

    The same technique :func:`_set_angle_from_bundle` uses (a Shepperd stable
    quaternion plus ``euler_from_matrix_continuous``), duplicated rather than
    factored out to avoid touching that already working function while it still
    has its own caller. Decomposing a matrix into Euler angles is the delicate half
    of this: TRANSITION_DESIGN.md's Euler-versus-quaternion decision is about never
    needing to do it for a *stored* branch angle. This is the one place in the
    transition feature that still does, because there is no other way to persist
    "the transition as a whole is rotated this way" as Euler degrees.

    :param transition_db_obj: The transition row whose ``angle3d`` is set.
    :type transition_db_obj: :class:`~harness_designer.database.project_db.pjt_transition.PJTTransition`

    :param rot_mat: A 3x3 rotation matrix.
    :type rot_mat: :class:`~numpy.ndarray`
    """

    trace = rot_mat[0, 0] + rot_mat[1, 1] + rot_mat[2, 2]
    if trace > 0:
        s = math.sqrt(trace + 1.0) * 2
        qw = 0.25 * s
        qx = (rot_mat[2, 1] - rot_mat[1, 2]) / s
        qy = (rot_mat[0, 2] - rot_mat[2, 0]) / s
        qz = (rot_mat[1, 0] - rot_mat[0, 1]) / s
    elif rot_mat[0, 0] > rot_mat[1, 1] and rot_mat[0, 0] > rot_mat[2, 2]:
        s = math.sqrt(1.0 + rot_mat[0, 0] - rot_mat[1, 1] - rot_mat[2, 2]) * 2
        qw = (rot_mat[2, 1] - rot_mat[1, 2]) / s
        qx = 0.25 * s
        qy = (rot_mat[0, 1] + rot_mat[1, 0]) / s
        qz = (rot_mat[0, 2] + rot_mat[2, 0]) / s
    elif rot_mat[1, 1] > rot_mat[2, 2]:
        s = math.sqrt(1.0 + rot_mat[1, 1] - rot_mat[0, 0] - rot_mat[2, 2]) * 2
        qw = (rot_mat[0, 2] - rot_mat[2, 0]) / s
        qx = (rot_mat[0, 1] + rot_mat[1, 0]) / s
        qy = 0.25 * s
        qz = (rot_mat[1, 2] + rot_mat[2, 1]) / s
    else:
        s = math.sqrt(1.0 + rot_mat[2, 2] - rot_mat[0, 0] - rot_mat[1, 1]) * 2
        qw = (rot_mat[1, 0] - rot_mat[0, 1]) / s
        qx = (rot_mat[0, 2] + rot_mat[2, 0]) / s
        qy = (rot_mat[1, 2] + rot_mat[2, 1]) / s
        qz = 0.25 * s

    obj_angle = transition_db_obj.angle3d
    old_euler = obj_angle.as_euler_float

    new_euler = _handler_base.HandlerBase.euler_from_matrix_continuous(rot_mat, old_euler)

    obj_angle._q.w, obj_angle._q.x = float(qw), float(qx)  # NOQA
    obj_angle._q.y, obj_angle._q.z = float(qy), float(qz)  # NOQA
    cache = obj_angle._Angle__euler_angles  # NOQA
    if cache is not None:
        cache[0], cache[1], cache[2] = new_euler[0], new_euler[1], new_euler[2]

    obj_angle._matrix[:] = obj_angle._q.as_matrix  # NOQA
    obj_angle._process_callbacks()  # NOQA


@_check_types.do
def _branch_local_direction(branch: "_global_transition_branch.TransitionBranch") -> np.ndarray:
    """
    Direction of a catalog branch in the transition's local space.

    Local +X rotated by the branch's own 3-axis Euler angle. It is the same
    definition ``objects_3d.transition._branch_direction`` (and its peg board
    equivalent) uses, duplicated rather than imported: the user's own steer
    (2026-09-27) was that this belongs directly in each consumer rather than in a
    shared module.

    :param branch: The catalog transition branch.
    :type branch: :class:`~harness_designer.database.global_db.transition_branch.TransitionBranch`

    :returns: The unit direction vector.
    :rtype: :class:`~numpy.ndarray`
    """

    direction = np.array([1.0, 0.0, 0.0], dtype=np.float32) @ branch.angle
    direction = np.asarray(direction, dtype=np.float64)
    norm = float(np.linalg.norm(direction))
    if norm > 1e-9:
        direction /= norm

    return direction


@_check_types.do
def _align_branch_to_bundle(
    transition_db_obj: "_pjt_transition.PJTTransition", branch_local_direction: np.ndarray, bundle: _bundle.Bundle,
    end_position: _point.Point
) -> None:
    """
    Rotate a transition so a chosen branch points back along a bundle.

    BUNDLE_PLACEMENT.md section 4: "the branch's outward axis points back along the
    bundle, so the bundle runs straight into the branch mouth". This generalizes
    the "align local X to the bundle" special case of
    :func:`_set_angle_from_bundle` (which assumed the trunk's local direction was
    always local +X) to whichever branch the user picked. Nothing changes when the
    bundle has no length.

    :param transition_db_obj: The transition row to rotate.
    :type transition_db_obj: :class:`~harness_designer.database.project_db.pjt_transition.PJTTransition`

    :param branch_local_direction: The picked branch's direction in the
                                   transition's local space.
    :type branch_local_direction: :class:`~numpy.ndarray`

    :param bundle: The bundle the branch is attached to.
    :type bundle: :class:`~harness_designer.objects.bundle.Bundle`

    :param end_position: The bundle end ``Point`` the branch sits on (the object
                         itself, not a ``'start'``/``'stop'`` label).
    :type end_position: :class:`~harness_designer.geometry.point.Point`
    """

    p1 = bundle.obj3d.start_position.as_numpy
    p2 = bundle.obj3d.stop_position.as_numpy
    seg = p2 - p1
    seg_len = float(np.linalg.norm(seg))
    if seg_len < 1e-8:
        return

    bundle_direction = seg / seg_len
    is_stop = end_position is bundle.obj3d.stop_position
    target_direction = bundle_direction if is_stop else -bundle_direction

    rot_mat = _rotation_matrix_between(branch_local_direction, target_direction)
    _apply_rotation(transition_db_obj, rot_mat)


class RouteThroughTransitionHandler(_handler_base.HandlerBase):
    """
    Reconnect an existing wire or bundle endpoint to a transition branch.

    The branch has to be compatible in diameter with the wire or bundle. Nothing in
    the application creates this handler.

    :ivar target: The wire or bundle being reconnected.
    :ivar is_start: Whether its start (rather than its stop) is moved.
    :ivar diameter: Diameter of the target in mm.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame", target: _Union[_wire.Wire, _bundle.Bundle],
                 is_start: bool):
        """
        Remember which end of which object is to be reconnected.

        :param mainframe: The application main frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param target: The wire or bundle to reconnect.
        :type target: :class:`~harness_designer.objects.wire.Wire` |
                      :class:`~harness_designer.objects.bundle.Bundle`

        :param is_start: ``True`` to move the start, ``False`` to move the stop.
        :type is_start: bool
        """

        super().__init__(mainframe, None)
        self.target = target
        self.is_start = is_start
        self.diameter = self._diameter_of(target)
        self._highlighted = []

    @staticmethod
    @_check_types.do
    def _diameter_of(obj: _Union[_wire.Wire, _bundle.Bundle]) -> float:
        """
        Diameter of a wire or bundle.

        :param obj: The wire or bundle.
        :type obj: :class:`~harness_designer.objects.wire.Wire` |
                   :class:`~harness_designer.objects.bundle.Bundle`

        :returns: The wire's outside diameter or the bundle's drawn diameter in mm, or
                  ``1.0`` when it has none.
        :rtype: float
        """

        if isinstance(obj, _wire.Wire):
            od = obj.db_obj.part.od_mm

            if od:
                return float(od)

            return 1.0

        if isinstance(obj, _bundle.Bundle):
            d = obj.obj3d.diameter

            if d:
                return float(d)

            return 1.0

        return 1.0

    @staticmethod
    @_check_types.do
    def _fits(diameter: float, branch: "_transition_3d.Branch") -> bool:
        """
        Test whether a diameter is within a branch's range.

        :param diameter: Diameter in mm.
        :type diameter: float

        :param branch: The transition branch.
        :type branch: :class:`~harness_designer.objects.objects_3d.transition.Branch`

        :returns: ``True`` when the diameter fits.
        :rtype: bool
        """

        return branch.min_diameter <= diameter <= branch.max_diameter

    @_check_types.do
    def _highlight_branches(self) -> None:
        """
        Color every branch of every transition by whether the target fits it.

        The highlighted branches are remembered for :meth:`_clear_highlights`.
        """

        # (obj3d, branch) pairs, not bare branches -- clearing a branch's
        # own highlight override (2026-09-28: Transition.highlight_branch/
        # clear_branch_highlight, a branch is no longer its own pickable
        # Base3D object with its own identify()) needs the OWNING
        # transition, not just the branch.
        for t_obj in self.mainframe.project.transitions:
            for branch in t_obj.obj3d.branches:
                mat = (BRANCH_FIT if t_obj.obj3d.branch_fits(branch, self.diameter)
                       else BRANCH_NO_FIT)
                t_obj.obj3d.highlight_branch(branch, mat)
                self._highlighted.append((t_obj.obj3d, branch))

    @_check_types.do
    def _clear_highlights(self) -> None:
        """
        Remove the branch highlights this handler applied.
        """

        for obj3d, branch in self._highlighted:
            obj3d.clear_branch_highlight(branch)

        self._highlighted.clear()

    @_check_types.do
    def hover(self, mouse_pos: _point.Point) -> None:
        """
        Do nothing; this handler gives no hover feedback.

        :param mouse_pos: Mouse position on screen.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        pass

    @_check_types.do
    def release_capture(self) -> None:
        """
        Move the target's end onto the branch that was clicked.

        The branch is resolved with a ray-sphere test against each transition's own
        branches (``Transition.hit_test_branch_ray``) rather than the canvas object
        picker, since a branch is not a pickable object of its own (2026-09-28).

        When the clicked branch fits, every reference to the old end point is moved to
        the branch's point, the old point is deleted if nothing else uses it and the 3D
        view is refreshed. The handler is finished after one click, whether or not a
        branch was hit.
        """

        if self._finalized or self._captured_position is None:
            return

        # Real ray-sphere test against each transition's own branches
        # (Transition.hit_test_branch_ray), not the generic canvas
        # object picker -- a branch is no longer its own pickable
        # Base3D object the picker could resolve to (2026-09-28).
        origin, direc = _object_picker.build_ray(self._captured_position, self.camera)

        selected = None
        if origin is not None:
            for t_obj in self.mainframe.project.transitions:
                selected = t_obj.obj3d.hit_test_branch_ray(origin, direc)
                if selected is not None:
                    break

        self._clear_highlights()
        self._finalized = True

        if selected is None:
            return

        if not self._fits(self.diameter, selected):
            return

        if self.is_start:
            old_point_id = self.target.db_obj.start_position3d_id
        else:
            old_point_id = self.target.db_obj.stop_position3d_id

        branch_p_id = selected.db_obj.position3d.db_id[:-2]
        if old_point_id == branch_p_id:
            return

        _repoint_all_references(self.ptables, old_point_id, branch_p_id)
        _delete_point_if_orphaned(self.ptables, old_point_id)
        self.mainframe.editor3d.Refresh(False)

    @_check_types.do
    def cancel(self) -> None:
        """
        Remove the branch highlights.
        """

        self._clear_highlights()


class RouteThroughBundleHandler(_handler_base.HandlerBase):
    """
    Reconnect an existing wire endpoint so it shares a bundle endpoint.

    Nothing in the application creates this handler.

    :ivar target: The wire being reconnected.
    :ivar is_start: Whether its start (rather than its stop) is moved.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 target: _wire.Wire, is_start: bool):
        """
        Remember which end of which wire is to be reconnected.

        :param mainframe: The application main frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param target: The wire to reconnect.
        :type target: :class:`~harness_designer.objects.wire.Wire`

        :param is_start: ``True`` to move the start, ``False`` to move the stop.
        :type is_start: bool
        """

        super().__init__(mainframe, None)
        self.target = target
        self.is_start = is_start
        self._hovered_bundle = None

    @_check_types.do
    def hover(self, mouse_pos: _point.Point) -> None:
        """
        Highlight the bundle under the mouse.

        :param mouse_pos: Mouse position on screen.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        selected = _object_picker.find_object(mouse_pos, self.camera, self.camera.canvas)

        if not isinstance(selected, _bundle.Bundle):
            if self._hovered_bundle is not None:
                self._hovered_bundle.identify(None)
                self._hovered_bundle = None

            return

        if selected is not self._hovered_bundle:
            if self._hovered_bundle is not None:
                self._hovered_bundle.identify(None)

            selected.identify(HOVER_HIGHLIGHT)
            self._hovered_bundle = selected

    @_check_types.do
    def release_capture(self) -> None:
        """
        Move the wire's end onto the nearer end of the clicked bundle.

        Every reference to the old point is moved to the bundle's point and the 3D view
        is refreshed. The handler is finished after one click, whether or not a bundle
        was hit.
        """

        if self._finalized or self._captured_position is None:
            return

        if self._hovered_bundle is not None:
            self._hovered_bundle.identify(None)
            self._hovered_bundle = None

        selected = _object_picker.find_object(self._captured_position, self.camera, self.camera.canvas)

        self._finalized = True

        if not isinstance(selected, _bundle.Bundle):
            return

        if self.is_start:
            old_point_id = self.target.db_obj.start_position3d_id
            wire_p = self.target.obj3d.start_position
        else:
            old_point_id = self.target.db_obj.stop_position3d_id
            wire_p = self.target.obj3d.stop_position

        start_np = selected.obj3d.start_position.as_numpy
        stop_np = selected.obj3d.stop_position.as_numpy
        wire_np = wire_p.as_numpy
        d_start = float(np.linalg.norm(wire_np - start_np))
        d_stop = float(np.linalg.norm(wire_np - stop_np))

        bundle_start_id = selected.obj3d.start_position.db_id[:-2]
        bundle_stop_id = selected.obj3d.stop_position.db_id[:-2]

        if d_start <= d_stop:
            bundle_p_id = bundle_start_id
        else:
            bundle_p_id = bundle_stop_id

        if old_point_id == bundle_p_id:
            return

        _repoint_all_references(self.ptables, old_point_id, bundle_p_id)
        self.mainframe.editor3d.Refresh(False)

    @_check_types.do
    def cancel(self) -> None:
        """
        Remove the hover highlight.
        """

        if self._hovered_bundle is not None:
            self._hovered_bundle.identify(None)
            self._hovered_bundle = None


class RoutedWireHandler(_handler_base.HandlerBase):
    """
    Create a new wire that passes through bundle chains and transitions.

    The first click starts the wire. Clicking a bundle or a transition branch
    routes the wire through it, and any other click places the end of the wire.
    The handler moves between the states idle, routing and inside a transition.

    Nothing in the application creates this handler, and several of its steps
    cannot work as written (see the module docstring and the TODO comments in the
    code).
    """

    _IDLE = 'idle'
    _ROUTING = 'routing'
    _IN_TRANS = 'in_transition'

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame", part_id: bytes):
        """
        Start in the idle state for one wire part.

        :param mainframe: The application main frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param part_id: Catalog wire part id.
        :type part_id: bytes
        """

        super().__init__(mainframe, part_id)
        self._state = self._IDLE
        self._segments = []
        self._seg_start_id = None
        self._entry_branch = None
        self._preview = None
        self._highlighted = []

    @_check_types.do
    def _clear_highlights(self) -> None:
        """
        Remove the branch highlights this handler applied.
        """

        # (obj3d, branch) pairs, not bare branches -- see
        # RouteThroughTransitionHandler._clear_highlights's own comment
        # for why (a branch is no longer its own pickable Base3D object
        # with its own identify()).
        for obj3d, branch in self._highlighted:
            obj3d.clear_branch_highlight(branch)

        self._highlighted.clear()

    @_check_types.do
    def _delete_preview(self) -> None:
        """
        Delete the preview wire, if there is one.
        """

        if self._preview is not None:
            self._preview.delete()
            self._preview = None

    @_check_types.do
    def _wire_od(self) -> float:
        """
        Outside diameter of the wire part being routed.

        :returns: The diameter in mm, or ``1.0`` when the part has none.
        :rtype: float
        """

        od = self.mainframe.global_db.wires_table[self.part_id].od_mm

        return float(od) if od else 1.0

    @_check_types.do
    def _wire_name(self) -> str:
        """
        Name given to the wires this handler creates.

        :returns: The manufacturer name and part number.
        :rtype: str
        """

        part = self.mainframe.global_db.wires_table[self.part_id]

        return f'{part.manufacturer.name} {part.part_number}'

    @_check_types.do
    def _fits(self, diameter: float, branch: "_transition_3d.Branch") -> bool:
        """
        Test whether a diameter is within a branch's range.

        :param diameter: Diameter in mm.
        :type diameter: float

        :param branch: The transition branch.
        :type branch: :class:`~harness_designer.objects.objects_3d.transition.Branch`

        :returns: ``True`` when the diameter fits.
        :rtype: bool
        """

        return branch.min_diameter <= diameter <= branch.max_diameter

    @_check_types.do
    def _highlight_exit_branches(self, diameter: float, exclude_branch: "_transition_3d.Branch") -> None:
        """
        Color the possible exit branches by whether the wire fits them.

        :param diameter: Wire diameter in mm.
        :type diameter: float

        :param exclude_branch: The entry branch, which is not highlighted.
        :type exclude_branch: :class:`~harness_designer.objects.objects_3d.transition.Branch`
        """

        for t_obj in self.mainframe.project.transitions:
            for branch in t_obj.obj3d.branches:
                if branch is exclude_branch:
                    continue

                mat = BRANCH_FIT if self._fits(diameter, branch) else BRANCH_NO_FIT
                t_obj.obj3d.highlight_branch(branch, mat)
                self._highlighted.append((t_obj.obj3d, branch))

    @_check_types.do
    def hover(self, mouse_pos: _point.Point) -> None:
        """
        Move the preview wire's end with the mouse while routing.

        :param mouse_pos: Mouse position on screen.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        if self._state == self._ROUTING:
            self._update_preview(mouse_pos)

    @_check_types.do
    def release_capture(self) -> None:
        """
        Pass a click on to the step that belongs to the current state.
        """

        if self._finalized or self._captured_position is None:
            return

        if self._state == self._IDLE:
            self._begin(self._captured_position)
        elif self._state == self._ROUTING:
            self._handle_routing_click(self._captured_position)
        elif self._state == self._IN_TRANS:
            self._handle_exit_click(self._captured_position)

    @_check_types.do
    def _begin(self, mouse_pos: _point.Point) -> None:
        """
        Create the wire's start point at the clicked position.

        :param mouse_pos: Mouse position on screen.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        pos = self.camera.get_position_on_focal_plane(mouse_pos)
        if pos is None:
            return

        p3d = self.ptables.pjt_points3d_table.insert(
            float(pos.x), float(pos.y), float(pos.z))

        self._seg_start_id = p3d.db_id
        self._state = self._ROUTING

    @_check_types.do
    def _update_preview(self, mouse_pos: _point.Point) -> None:
        """
        Create the preview wire, or move its end to the mouse position.

        :param mouse_pos: Mouse position on screen.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        target = _object_picker.find_object(mouse_pos, self.camera, self.camera.canvas)

        if isinstance(target, (_wire.Wire, _bundle.Bundle)):
            # TODO: locate missig get_closest_point_on_wire_endpoint function
            pos, _ = _utils.get_closest_point_on_wire_endpoint(
                mouse_pos, self.camera, target)[:2]

            if not isinstance(pos, _point.Point):
                pos = _point.Point(*pos)
        else:
            pos = self.camera.get_position_on_focal_plane(mouse_pos)

        if pos is None:
            return

        if self._preview is None:
            end_p3d = self.ptables.pjt_points3d_table.insert(
                float(pos.x), float(pos.y), float(pos.z))

            wire_db = _insert_wire(
                self.ptables, self.part_id, self._wire_name(), None,
                self._seg_start_id, end_p3d.db_id, visible=True)

            self._preview = _wire.Wire(self.mainframe, wire_db)
            self.mainframe.add_object(self._preview)
        else:
            end_pos = self._preview.obj3d.stop_position
            end_pos += pos - end_pos

    @_check_types.do
    def _handle_routing_click(self, mouse_pos: _point.Point) -> None:
        """
        Handle a click while routing.

        A bundle adds a visible segment up to the nearer end of its chain and hidden
        segments through the chain. A branch the wire fits adds a visible segment up to
        it and waits for an exit branch. Anything else places the wire.

        :param mouse_pos: Mouse position on screen.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        from ..objects.objects_3d.transition import Branch as _Branch3D

        selected = _object_picker.find_object(mouse_pos, self.camera, self.camera.canvas)

        diameter = self._wire_od()

        if isinstance(selected, _bundle.Bundle):
            chain = _walk_bundle_chain(selected.db_obj, self.ptables)
            # Entry end: whichever bundle end is closer to current position
            cur_p3d = self.ptables.pjt_points3d_table[self._seg_start_id]

            cur_np = np.array(
                [cur_p3d.x, cur_p3d.y, cur_p3d.z], dtype=float)

            end_a_db = self.ptables.pjt_points3d_table[chain[0]]

            end_a_np = np.array(
                [end_a_db.x, end_a_db.y, end_a_db.z], dtype=float)

            end_b_db = self.ptables.pjt_points3d_table[chain[-1]]

            end_b_np = np.array(
                [end_b_db.x, end_b_db.y, end_b_db.z], dtype=float)

            if (
                float(np.linalg.norm(cur_np - end_b_np)) <
                float(np.linalg.norm(cur_np - end_a_np))
            ):
                chain = list(reversed(chain))

            # Visible segment up to bundle entry, then invisible through bundle
            self._segments.append((self._seg_start_id, chain[0], True))

            for i in range(len(chain) - 1):
                self._segments.append((chain[i], chain[i + 1], False))

            self._seg_start_id = chain[-1]
            self._delete_preview()

        elif isinstance(selected, _Branch3D):
            if not self._fits(diameter, selected):
                return

            entry_p_id = selected.db_obj.position3d.db_id[:-2]
            self._segments.append((self._seg_start_id, entry_p_id, True))
            self._seg_start_id = entry_p_id
            self._delete_preview()
            self._clear_highlights()
            self._entry_branch = selected
            self._highlight_exit_branches(diameter, exclude_branch=selected)
            self._state = self._IN_TRANS

        else:
            self._place_all(mouse_pos)

    @_check_types.do
    def _handle_exit_click(self, mouse_pos: _point.Point) -> None:
        """
        Take the exit branch of the transition being routed through.

        Clicks on anything but a branch the wire fits are ignored.

        :param mouse_pos: Mouse position on screen.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        from ..objects.objects_3d.transition import Branch as _Branch3D

        selected = _object_picker.find_object(mouse_pos, self.camera, self.camera.canvas)

        if not isinstance(selected, _Branch3D):
            return

        if not self._fits(self._wire_od(), selected):
            return

        self._clear_highlights()
        exit_p_id = selected.db_obj.position3d.db_id[:-2]
        self._segments.append((self._seg_start_id, exit_p_id, False))
        self._seg_start_id = exit_p_id
        self._entry_branch = None
        self._state = self._ROUTING

    @_check_types.do
    def _place_all(self, mouse_pos: _point.Point) -> None:
        """
        Create the wire rows and objects for every routed segment.

        Each segment becomes its own wire. Points where two hidden segments meet get a
        hidden wire layout. The handler is reset afterwards.

        :param mouse_pos: Mouse position of the final click.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        self._delete_preview()
        self._clear_highlights()

        target = _object_picker.find_object(mouse_pos, self.camera, self.camera.canvas)

        if isinstance(target, (_wire.Wire, _bundle.Bundle)):
            # TODO: locate missing get_closest_point_on_wire_endpoint function
            pos, _ = _utils.get_closest_point_on_wire_endpoint(
                mouse_pos, self.camera, target)[:2]

            if not isinstance(pos, _point.Point):
                pos = _point.Point(*pos)
        else:
            pos = self.camera.get_position_on_focal_plane(mouse_pos)

        if pos is None or self._seg_start_id is None:
            self._reset()
            return

        end_p3d = self.ptables.pjt_points3d_table.insert(
            float(pos.x), float(pos.y), float(pos.z))

        self._segments.append((self._seg_start_id, end_p3d.db_id, True))

        intermediate_layout_points = set()
        name = self._wire_name()

        # NOTE: each routed segment still becomes its own pjt_wires row
        # here (pre-dating the single-wire/waypoint model -- see
        # handlers.wire_handler.AddWireHandler._commit_waypoint for the
        # up-to-date equivalent); stripe continuity across these rows is
        # no longer stitched via a persisted/cascaded value or a runtime
        # sibling link (both removed), so consecutive segments' stripes
        # each start fresh rather than visually continuing -- a follow-up
        # to fold this tool onto the same one-wire-plus-waypoints model
        # would fix that as a side effect.
        for i, (start_id, stop_id, visible) in enumerate(self._segments):
            wire_db = _insert_wire(
                self.ptables, self.part_id, name,
                None, start_id, stop_id, visible=visible)

            wire_obj = _wire.Wire(self.mainframe, wire_db)
            self.mainframe.project.add_wire(wire_obj)

            if (
                not visible and
                i + 1 < len(self._segments) and
                not self._segments[i + 1][2]
            ):

                intermediate_layout_points.add(stop_id)

        for point_id in intermediate_layout_points:
            layout_db = self.ptables.pjt_wire_layouts_table.insert(point_id)
            layout_db.is_visible3d = False
            layout_db.is_visible2d = False

            self.mainframe.project.add_wire_layout(
                _wire_layout.WireLayout(self.mainframe, layout_db))

        self._reset()

    @_check_types.do
    def _reset(self) -> None:
        """
        Return to the idle state and mark the handler finished.
        """

        self._state = self._IDLE
        self._segments = []
        self._seg_start_id = None
        self._entry_branch = None
        self._preview = None
        self._finalized = True

    @_check_types.do
    def cancel(self) -> None:
        """
        Delete the preview wire, remove the highlights and reset.
        """

        self._delete_preview()
        self._clear_highlights()
        self._reset()
