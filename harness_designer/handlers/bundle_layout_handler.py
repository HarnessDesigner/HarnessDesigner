# © 2025-2026 Kevin G. Schlosser

"""
Handler logic for adding and removing bundle layout points.

A bundle layout marks a waypoint in a bundle's route. This module finds the
bundle and path section under a click, inserts a waypoint there, and takes a
waypoint out again when its layout is deleted.
"""

from typing import TYPE_CHECKING

import numpy as np

from ..geometry import point as _point
from ..gl import object_picker as _object_picker
from ..objects import bundle_layout as _bundle_layout
from ..objects import bundle as _bundle
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..gl.canvas_3d import camera as _camera
    from ..objects import project as _project
    from ..database.project_db import pjt_transition_branch as _pjt_transition_branch


_SNAP_THRESHOLD = 5.0


@_check_types.do
def _bundle_segments(bundle: _bundle.Bundle) -> list[tuple[np.ndarray, np.ndarray]]:
    """
    Get every straight sub-segment of a bundle's current 3D path.

    The path runs from the start, through each interior waypoint in ``idx`` order,
    to the stop. Mirrors ``_wire_segments`` in
    :mod:`~harness_designer.handlers.wire_layout_handler`.

    :param bundle: The bundle whose path is split up.
    :type bundle: :class:`~harness_designer.objects.bundle.Bundle`

    :returns: One ``(p1, p2)`` pair of numpy positions per sub-segment.
    :rtype: list[tuple[np.ndarray, np.ndarray]]
    """

    points = [bundle.obj3d.start_position.as_numpy]

    for waypoint in bundle.db_obj.waypoints3d:
        points.append(waypoint.point.as_numpy)

    points.append(bundle.obj3d.stop_position.as_numpy)

    return list(zip(points, points[1:]))


@_check_types.do
def _find_bundle(
    mouse_pos: _point.Point,
    camera: "_camera.Camera",
    project: "_project.Project"
) -> _bundle.Bundle | None:
    """
    Find the bundle under the mouse.

    The object picker is tried first. When it does not return a bundle, the
    bundle shown in the 3D view whose path passes closest to the mouse's point on
    the focal plane is used, provided it is closer than ``_SNAP_THRESHOLD`` (5.0).

    :param mouse_pos: Mouse position in screen coordinates.
    :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

    :param camera: The 3D editor's camera.
    :type camera: :class:`~harness_designer.gl.canvas_3d.camera.Camera`

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :returns: The bundle, or ``None`` if none is under or near the mouse.
    :rtype: :class:`~harness_designer.objects.bundle.Bundle` | None
    """

    selected = _object_picker.find_object(mouse_pos, camera, camera.canvas)

    if isinstance(selected, _bundle.Bundle):
        return selected

    world_pos = camera.get_position_on_focal_plane(mouse_pos).as_numpy
    best_bundle = None
    best_dist_sq = _SNAP_THRESHOLD ** 2

    for bndl in project.bundles:
        if not bndl.is_in_3dview:
            continue

        for p1, p2 in _bundle_segments(bndl):
            seg = p2 - p1
            seg_len_sq = float(np.dot(seg, seg))
            if seg_len_sq < 1e-8:
                continue

            t = max(
                0.0, min(1.0, float(np.dot(world_pos - p1, seg)) / seg_len_sq))

            closest = p1 + t * seg
            dist_sq = float(np.sum((world_pos - closest) ** 2))

            if dist_sq < best_dist_sq:
                best_dist_sq = dist_sq
                best_bundle = bndl

    return best_bundle


@_check_types.do
def _find_insertion_index(bundle: _bundle.Bundle, position: np.ndarray) -> int:
    """
    Find which sub-segment of a bundle's path a position is closest to.

    The segment index is also the number of existing interior waypoints that come
    before a new waypoint inserted there. Mirrors ``_find_insertion_index`` in
    :mod:`~harness_designer.handlers.wire_layout_handler`.

    :param bundle: The bundle whose path is searched.
    :type bundle: :class:`~harness_designer.objects.bundle.Bundle`

    :param position: World position ``(x, y, z)`` of the new waypoint.
    :type position: np.ndarray

    :returns: Index of the closest sub-segment, 0 when every sub-segment has no
              length.
    :rtype: int
    """

    best_idx = 0
    best_dist = None

    for i, (p1, p2) in enumerate(_bundle_segments(bundle)):
        seg = p2 - p1
        seg_len_sq = float(np.dot(seg, seg))
        if seg_len_sq < 1e-12:
            continue

        t = max(0.0, min(1.0, float(np.dot(position - p1, seg)) / seg_len_sq))
        closest = p1 + t * seg
        dist = float(np.sum((position - closest) ** 2))

        if best_dist is None or dist < best_dist:
            best_dist = dist
            best_idx = i

    return best_idx


@_check_types.do
def _create_bundle_layout_at_endpoint(
    project: "_project.Project",
    bundle: _bundle.Bundle,
    endpoint: str,
) -> _bundle_layout.BundleLayout:
    """
    Create a bundle layout on one of a bundle's two end points.

    No waypoint is added: the new layout row references the end point the bundle
    already has, and the layout object is added to the project.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param bundle: The bundle the layout is put on.
    :type bundle: :class:`~harness_designer.objects.bundle.Bundle`

    :param endpoint: ``'start'`` for the start point; any other value selects the
                     stop point.
    :type endpoint: str

    :returns: The new bundle layout object.
    :rtype: :class:`~harness_designer.objects.bundle_layout.BundleLayout`
    """

    if endpoint == 'start':
        point = bundle.obj3d.start_position
    else:
        point = bundle.obj3d.stop_position

    coord_id = point.db_id[:-2]
    db_obj = project.ptables.pjt_bundle_layouts_table.insert(point3d_id=coord_id)
    layout_obj = _bundle_layout.BundleLayout(project.mainframe, db_obj)
    project.add_bundle_layout(layout_obj)

    return layout_obj


@_check_types.do
def ensure_branch_layouts(
    project: "_project.Project",
    branch: "_pjt_transition_branch.PJTTransitionBranch",
) -> None:
    """
    Draw the joint on a covered transition branch's point, making its layouts if there are none.

    A branch with a bundle cover on it has one layout in each view, on the branch's own point row: it moves and turns with
    the transition, no bundle offers it as a waypoint to drag, and it is drawn as the joint between the branch and the
    cover. Called when a bundle is attached to a branch and when a project is loaded.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param branch: Row of the branch the bundle is attached to.
    :type branch: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`
    """

    table = project.ptables.pjt_bundle_layouts_table
    points = (('point3d_id', branch.position3d_id), ('point_pegboard_id', branch.position_pegboard_id))

    for id_field, point_id in points:
        rows = table.select('id', **{id_field: point_id})

        # a row can be there already: a transition placed on a bundle end takes that end's point, and the layout on it
        if rows:
            layout_obj = table[rows[0][0]].get_object()
        else:
            layout_db = table.insert(**{id_field: point_id})
            layout_obj = _bundle_layout.BundleLayout(project.mainframe, layout_db)
            project.add_bundle_layout(layout_obj)

        if id_field == 'point3d_id':
            layout_obj.obj3d.show_branch_joint()
        else:
            layout_obj.objpegboard.show_branch_joint()


@_check_types.do
def resize_branch_layouts(branch: "_pjt_transition_branch.PJTTransitionBranch") -> None:
    """
    Size the joints on a transition branch to the branch.

    Called when the branch's diameter changes.

    :param branch: Row of the branch.
    :type branch: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`
    """

    table = branch.table.db.pjt_bundle_layouts_table
    points = (('point3d_id', branch.position3d_id), ('point_pegboard_id', branch.position_pegboard_id))

    for id_field, point_id in points:
        for row in table.select('id', **{id_field: point_id}):
            layout_obj = table[row[0]].get_object()

            # a load stores branch diameters before it has made every layout; ensure_branch_layouts sizes those
            if layout_obj is None:
                continue

            if id_field == 'point3d_id':
                layout_obj.obj3d.resize_branch_joint()
            else:
                layout_obj.objpegboard.resize_branch_joint()


@_check_types.do
def _create_bundle_layout_on_bundle(
    project: "_project.Project",
    bundle: _bundle.Bundle,
    position: _point.Point,
    insert_idx: int | None = None,
) -> _bundle_layout.BundleLayout:
    """
    Insert a new interior waypoint into a bundle and mark it with a layout.

    No new ``pjt_bundles`` row is created: an ordinary bend is just a waypoint in
    the same bundle's ``pjt_bundle_paths`` list, and every existing waypoint at or
    past the insertion point moves up by one index. The bundle's 3D waypoints are
    refreshed afterwards. Mirrors ``_create_wire_layout_on_wire`` in
    :mod:`~harness_designer.handlers.wire_layout_handler`.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param bundle: The bundle that gets the waypoint.
    :type bundle: :class:`~harness_designer.objects.bundle.Bundle`

    :param position: World position of the new waypoint.
    :type position: :class:`~harness_designer.geometry.point.Point`

    :param insert_idx: Segment index that ``bundle.obj3d.get_closest_point``
                       already found ``position`` on. ``None`` computes it with
                       :func:`_find_insertion_index`, for a caller that has none
                       on hand (e.g. the bundle's midpoint, when no click was
                       captured).
    :type insert_idx: int | None

    :returns: The new bundle layout object.
    :rtype: :class:`~harness_designer.objects.bundle_layout.BundleLayout`
    """

    ptables = project.ptables

    if insert_idx is None:
        insert_idx = _find_insertion_index(bundle, position.as_numpy)

    pos_db = ptables.pjt_points3d_table.insert(
        float(position.x), float(position.y), float(position.z))

    ptables.pjt_bundle_paths_table.add(
        bundle.db_obj.db_id, '3d', insert_idx, pos_db.db_id)

    db_obj = ptables.pjt_bundle_layouts_table.insert(point3d_id=pos_db.db_id)
    layout_obj = _bundle_layout.BundleLayout(project.mainframe, db_obj)
    project.add_bundle_layout(layout_obj)

    bundle.obj3d.refresh_waypoints()

    return layout_obj


@_check_types.do
def remove_waypoint(project: "_project.Project", layout_db, view: str) -> None:
    """
    Remove the waypoint a bundle layout marks from its bundle's route.

    The waypoint is taken out of the route of the given view and its point is
    deleted. The caller deletes the layout's own row afterwards; without this call
    the bundle would keep the waypoint (its ``pjt_bundle_paths`` row and the
    point) with nothing left to show it.

    As for a wire's layout (see
    :class:`~harness_designer.objects.objects_3d.wire_layout.WireLayout`), nothing
    happens for a layout that is not a waypoint of exactly one bundle (an end, or
    a seam between two bundles, which is not merged back here). The wires routed
    through the bundle carry the same point in their own routes, so it comes out of
    those first (a point is not deleted while a route references it), and every
    owner is refreshed.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param layout_db: The layout's database row, a
                      :class:`~harness_designer.database.project_db.pjt_bundle_layout.PJTBundleLayout`.
    :type layout_db: 

    :param view: ``'3d'`` for the 3D route; any other value selects the peg-board
                 route (callers pass ``'pegboard'``).
    :type view: str
    """

    ptables = project.ptables

    if view == '3d':
        point_id = layout_db.position3d_id
        points_table = ptables.pjt_points3d_table
    else:
        point_id = layout_db.position_pegboard_id
        points_table = ptables.pjt_points_pegboard_table

    if point_id is None:
        return

    bundles = layout_db.attached_bundles

    if len(bundles) != 1:
        return

    bundle_db = bundles[0]

    if bundle_db.db_id not in ptables.pjt_bundle_paths_table.bundle_ids_for_point(view, point_id):
        return

    bundle_obj = bundle_db.get_object()
    wire_ids = ptables.pjt_wire_paths_table.wire_ids_for_point(view, point_id)

    for wire_id in wire_ids:
        ptables.pjt_wire_paths_table.remove(wire_id, view, point_id)

    cable_ids = ptables.pjt_cable_paths_table.wire_ids_for_point(view, point_id)

    for cable_id in cable_ids:
        ptables.pjt_cable_paths_table.remove(cable_id, view, point_id)

    ptables.pjt_bundle_paths_table.remove(bundle_db.db_id, view, point_id)
    points_table[point_id].delete()

    owners = [bundle_obj]

    for wire_id in wire_ids:
        owners.append(ptables.pjt_wires_table[wire_id].get_object())

    for cable_id in cable_ids:
        owners.append(ptables.pjt_cables_table[cable_id].get_object())

    for owner in owners:
        if owner is None:
            continue

        if view == '3d':
            owner.obj3d.refresh_waypoints()
        else:
            owner.objpegboard.refresh_waypoints()
