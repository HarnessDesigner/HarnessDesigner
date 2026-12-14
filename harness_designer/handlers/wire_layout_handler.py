# © 2025-2026 Kevin G. Schlosser

"""
Insert wire layout points (bends) into a wire's 3D path.

Used by the "Add Layout" add session of the 3D view
(``add_handlers.editor_3d.wire_layout``).
"""

from typing import TYPE_CHECKING

import numpy as np

from ..geometry import point as _point
from ..gl import object_picker as _object_picker
from ..objects import wire_layout as _wire_layout
from ..objects import wire as _wire
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..gl.canvas_3d import camera as _camera
    from ..objects import project as _project


_SNAP_THRESHOLD = 5.0


@_check_types.do
def _wire_segments(wire: _wire.Wire) -> list[tuple[np.ndarray, np.ndarray]]:
    """
    Every straight sub-segment of a wire's current 3D path.

    The path runs from the start, through each interior waypoint in index order, to
    the stop. It mirrors ``_segments`` of
    ``objects.objects_3d.mixins.wire_type.WireTypeMixin``, kept as a small local
    helper rather than reaching into that mixin, matching this module's style of
    self-contained helpers.

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :returns: One ``(p1, p2)`` pair of coordinate arrays per segment.
    :rtype: list[tuple[:class:`~numpy.ndarray`, :class:`~numpy.ndarray`]]
    """

    points = [wire.obj3d.start_position.as_numpy]
    for waypoint in wire.db_obj.waypoints3d:
        points.append(waypoint.point.as_numpy)
    points.append(wire.obj3d.stop_position.as_numpy)

    return list(zip(points, points[1:]))


@_check_types.do
def _find_wire(
    mouse_pos: _point.Point,
    camera: "_camera.Camera",
    project: "_project.Project"
) -> _wire.Wire | None:
    """
    Return the wire under the mouse, or the closest one within snapping range.

    A wire the object picker hits wins. Otherwise the wire in the 3D view with the
    segment nearest the mouse (on the focal plane) is taken.

    :param mouse_pos: Mouse position on screen.
    :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

    :param camera: The 3D view's camera.
    :type camera: :class:`~harness_designer.gl.canvas_3d.camera.Camera`

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :returns: The wire, or ``None``.
    :rtype: :class:`~harness_designer.objects.wire.Wire` | None
    """

    selected = _object_picker.find_object(mouse_pos, camera, camera.canvas)

    if isinstance(selected, _wire.Wire):
        return selected

    world_pos = camera.get_position_on_focal_plane(mouse_pos).as_numpy
    best_wire = None
    best_dist_sq = _SNAP_THRESHOLD ** 2

    for w in project.wires:
        if not w.is_in_3dview:
            continue

        for p1, p2 in _wire_segments(w):
            seg = p2 - p1
            seg_len_sq = float(np.dot(seg, seg))
            if seg_len_sq < 1e-8:
                continue

            t = max(0.0, min(1.0, float(np.dot(world_pos - p1, seg)) / seg_len_sq))
            closest = p1 + t * seg
            dist_sq = float(np.sum((world_pos - closest) ** 2))

            if dist_sq < best_dist_sq:
                best_dist_sq = dist_sq
                best_wire = w

    return best_wire


@_check_types.do
def _find_insertion_index(wire: _wire.Wire, position: np.ndarray) -> int:
    """
    Find the segment of a wire's path that a position is closest to.

    The result is also the number of existing interior waypoints that come before a
    new one inserted there. It is the same technique as
    ``handlers.wire_topology.segment_index``, duplicated locally rather than
    imported: that module is for the splice and service loop fork/merge case, and
    this one never forks a wire's row.

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param position: World coordinates of the position.
    :type position: :class:`~numpy.ndarray`

    :returns: The segment index, ``0`` when no segment has any length.
    :rtype: int
    """

    best_idx = 0
    best_dist = None

    for i, (p1, p2) in enumerate(_wire_segments(wire)):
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
def _create_wire_layout_at_endpoint(
    project: "_project.Project",
    wire: _wire.Wire,
    endpoint: str
) -> _wire_layout.WireLayout:
    """
    Mark one end of a wire with a new wire layout.

    The layout uses the end's existing point, so the wire's path is not changed.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wire: The wire.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param endpoint: ``'start'`` for the start; any other value is the stop.
    :type endpoint: str

    :returns: The new wire layout object.
    :rtype: :class:`~harness_designer.objects.wire_layout.WireLayout`
    """

    if endpoint == 'start':
        point = wire.obj3d.start_position
    else:
        point = wire.obj3d.stop_position

    coord_id = point.db_id[:-2]
    db_obj = project.ptables.pjt_wire_layouts_table.insert(coord_id)
    layout_obj = _wire_layout.WireLayout(project.mainframe, db_obj)
    project.add_wire_layout(layout_obj)

    return layout_obj


@_check_types.do
def _create_wire_layout_on_wire(
    project: "_project.Project",
    wire: _wire.Wire,
    position: _point.Point,
    insert_idx: int | None = None,
) -> _wire_layout.WireLayout:
    """
    Insert a new bend into a wire's 3D path and mark it with a wire layout.

    No new ``pjt_wires`` row is created: an ordinary bend is just a tagged waypoint
    (``wire_id``/``idx``) on the same wire, inserted at an index of the wire's 3D
    route.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wire: The wire to bend.
    :type wire: :class:`~harness_designer.objects.wire.Wire`

    :param position: Where the bend goes.
    :type position: :class:`~harness_designer.geometry.point.Point`

    :param insert_idx: The segment index ``wire.obj3d.get_closest_point`` already
                       found the position on, which saves a second walk over the
                       same segments. When ``None`` it is computed with
                       :func:`_find_insertion_index`, for a position that did not
                       come from ``get_closest_point`` (the wire's midpoint when no
                       click was captured).
    :type insert_idx: int | None

    :returns: The new wire layout object.
    :rtype: :class:`~harness_designer.objects.wire_layout.WireLayout`
    """

    ptables = project.ptables

    if insert_idx is None:
        insert_idx = _find_insertion_index(wire, position.as_numpy)

    pos_db = ptables.pjt_points3d_table.insert(
        float(position.x), float(position.y), float(position.z))

    ptables.pjt_wire_paths_table.add(
        wire.db_obj.db_id, '3d', insert_idx, pos_db.db_id)

    db_obj = ptables.pjt_wire_layouts_table.insert(pos_db.db_id)
    layout_obj = _wire_layout.WireLayout(project.mainframe, db_obj)
    project.add_wire_layout(layout_obj)

    wire.obj3d.refresh_waypoints()

    return layout_obj
