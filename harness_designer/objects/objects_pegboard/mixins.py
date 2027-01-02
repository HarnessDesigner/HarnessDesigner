# © 2025-2026 Kevin G. Schlosser

"""Peg-board-editor specialization of the shared
``objects.mixins.wire.WireTypeMixin`` -- see that module's own module
docstring for the full rationale (shared ``_segments``/
``get_closest_point``/``get_closest_endpoint``, per-view
``_waypoints``/``_point_on_wire`` overrides).

The peg-board's own ``_point_on_wire`` is deliberately NOT the 3D
mixin's ray-cast (``Base3D``'s free-orbit camera makes a screen click
ambiguous in depth, so it has to intersect a ray against the wire's own
tube) -- the peg-board's camera is a locked top-down orthographic
projection, so ``camera.screen_to_world(mouse_pos)`` already gives an
unambiguous world X/Z position directly; the closest point is then just
plain 2D point-to-segment distance in that plane. Ported from
``drag_handlers.editor_pegboard.wire``'s own (now-shared)
``_closest_segment_index`` -- same math, moved here so it's reachable
through the object's own API instead of a free function private to
that module.
"""

from typing import TYPE_CHECKING, Union as _Union

import math

import numpy as np

from ...geometry import point as _point
from .. import mixins as _wire_type_base
from ..mixins import waypoint_handles as _waypoint_handles
from ...rope_pull import offline_store as _offline_store
from ... import check_types as _check_types
from ... import debug as _debug


if TYPE_CHECKING:
    from ...database.project_db import pjt_cable as _pjt_cable
    from ...database.project_db import pjt_wire as _pjt_wire
    from ...database.project_db import pjt_bundle as _pjt_bundle
    from ...database.project_db import pjt_point_pegboard as _pjt_point_pegboard
    from ...ui import editor_pegboard as _editor_pegboard


class WaypointDragMixin:
    """
    The peg board's share of the waypoint drag, for wires, cables and bundles.

    Supplies the ray under the mouse and the drag of a waypoint's layout (see
    :mod:`harness_designer.objects.mixins.waypoint_handles`). The class that mixes
    this in supplies ``pegboard``.
    """

    @_check_types.do
    def _mouse_ray(self, mouse_pos: _point.Point) -> tuple[np.ndarray, np.ndarray]:
        """
        Build the ray under the mouse.

        The board is seen from straight above through an orthographic camera, so the
        ray is the vertical line through the world X/Z point under the mouse.

        :param mouse_pos: Mouse position in screen coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: Ray origin and unit direction.
        :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
        """

        world = self.pegboard.editor.camera.screen_to_world(mouse_pos)

        return (np.array([float(world.x), 1000000.0, float(world.z)], dtype=np.float32),
                np.array([0.0, -1.0, 0.0], dtype=np.float32))

    @_check_types.do
    def _make_waypoint_drag(self, point: _point.Point) -> object | None:
        """
        Create the drag handler of the waypoint at a point.

        This is the peg board drag of the layout's data object.

        :param point: The waypoint's Point.
        :type point: :class:`~harness_designer.geometry.point.Point`

        :returns: The drag handler, or None when the waypoint has no layout or cannot
                  be dragged (a terminal's or cavity's routing point, a wire guard).
        :rtype:  | None
        """

        from ...drag_handlers.editor_pegboard import generic as _drag_generic  # NOQA -- avoid a cycle at import time

        layout = _waypoint_handles.layout_for(point.db_id)

        if layout is None or not layout.can_drag():
            return None

        return _drag_generic.Generic(self.pegboard.editor, layout.parent)


class WireTypeMixin(WaypointDragMixin, _wire_type_base.WireTypeMixin):
    """
    Peg board version of the shared wire chain mixin, for wires and bundles.

    The class that mixes this in supplies ``start_position`` and
    ``stop_position`` (live Points), ``db_obj`` (its row, with
    ``waypoints_pegboard``) and ``pegboard`` (its editor, for the camera).
    """

    pegboard: "_editor_pegboard.EditorPegboard" = None

    @staticmethod
    @_check_types.do
    def _waypoints(db_obj: _Union["_pjt_wire.PJTWire", "_pjt_bundle.PJTBundle", "_pjt_cable.PJTCable"]) -> list["_pjt_point_pegboard.PJTPointPegboard"]:
        """
        Return the ordered interior waypoints of a path's peg board route.

        :param db_obj: Project row of the wire or bundle.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

        :returns: The row's ``waypoints_pegboard`` list.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_point_pegboard.PJTPointPegboard`]
        """

        return db_obj.waypoints_pegboard

    @_check_types.do
    def _live_waypoint_points(self) -> list[_point.Point]:
        """
        Get the interior waypoint Points in route order as they are right now.

        That is the drag overlay (:mod:`harness_designer.rope_pull.offline_store`)
        while a drag has one open, else the saved path.

        A drag frame moves the overlay and gives surplus waypoints up to a store
        without touching the saved path (only the commit on release writes it), so
        for the whole drag the saved path is stale: given up points are frozen where
        they were and new in-memory bends are missing. Drawing from it made the wire
        show its previous shape until the mouse was released.

        :returns: The waypoint Points.
        :rtype: list[:class:`~harness_designer.geometry.point.Point`]
        """

        overlay_points = _offline_store.overlay_points(self.db_obj.db_id)
        if overlay_points is not None:
            return overlay_points

        return [waypoint.point for waypoint in self._waypoints(self.db_obj)]

    @_check_types.do
    def _live_waypoint_ids(self) -> list[bytes | None]:
        """
        Get the row ids that match :meth:`_live_waypoint_points` one for one.

        :returns: The point row ids, None for an in-memory bend made by a drag that
                  has no row yet.
        :rtype: list[bytes | None]
        """

        entries = _offline_store.overlay(self.db_obj.db_id)
        if entries is not None:
            return [entry.point_id for entry in entries]

        return [waypoint.db_id for waypoint in self._waypoints(self.db_obj)]

    @_debug.logfunc
    @_check_types.do
    def _segments(self) -> list[tuple[np.ndarray, np.ndarray]]:
        """
        List the segments of the path as it is right now.

        The base implementation, but over the live waypoints instead of the saved
        path.

        :returns: One ``(p1, p2)`` pair per segment, from the start through each
                  waypoint to the stop.
        :rtype: list[tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]]
        """

        points = [self.start_position.as_numpy]
        for point in self._live_waypoint_points():
            points.append(point.as_numpy)
        points.append(self.stop_position.as_numpy)

        return list(zip(points, points[1:]))

    @staticmethod
    @_check_types.do
    def _closest_point_on_segment_xz(seg_p1: np.ndarray, seg_p2: np.ndarray, click_x: float, click_z: float) -> tuple[float, float]:
        """
        Find the point on a segment closest to a board position.

        Only the X/Z plane is used (Y is always 0.0 on the peg board), and the result
        is clamped to the segment.

        :param seg_p1: Start of the segment.
        :type seg_p1: :class:`numpy.ndarray`

        :param seg_p2: End of the segment.
        :type seg_p2: :class:`numpy.ndarray`

        :param click_x: X of the position.
        :type click_x: float

        :param click_z: Z of the position.
        :type click_z: float

        :returns: X and Z of the closest point.
        :rtype: tuple[float, float]
        """

        ax, az = float(seg_p1[0]), float(seg_p1[2])
        bx, bz = float(seg_p2[0]), float(seg_p2[2])
        dx, dz = bx - ax, bz - az

        seg_len_sq = dx * dx + dz * dz
        if seg_len_sq < 1e-12:
            t = 0.0
        else:
            t = ((click_x - ax) * dx + (click_z - az) * dz) / seg_len_sq
            t = max(0.0, min(1.0, t))

        return ax + t * dx, az + t * dz

    @_check_types.do
    def _point_on_wire(
        self, mouse_pos: _point.Point
    ) -> tuple[np.ndarray, int] | tuple[None, None]:
        """
        Find the point of the path closest to the mouse.

        The peg board version of the 3D mixin's method. There is no ray to cast, the
        locked orthographic camera already gives an unambiguous world X/Z position,
        and the segment closest to it in 2D wins. The segment index means the same as
        in 3D: segment i lies between waypoint i-1 and waypoint i.

        :param mouse_pos: Mouse position in screen coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: ``(closest_point, segment_index)``, or ``(None, None)`` when there
                  are no segments.
        :rtype: tuple[:class:`numpy.ndarray`, int] | tuple[None, None]
        """

        segments = self._segments()
        if not segments:
            return None, None

        world_pos = self.pegboard.editor.camera.screen_to_world(mouse_pos)
        click_x, click_z = float(world_pos.x), float(world_pos.z)

        best_dist = math.inf
        best_point = None
        best_idx = None

        for i, (seg_p1, seg_p2) in enumerate(segments):
            px, pz = self._closest_point_on_segment_xz(seg_p1, seg_p2, click_x, click_z)
            dist = math.hypot(click_x - px, click_z - pz)

            if dist < best_dist:
                best_dist = dist
                best_point = np.array([px, 0.0, pz], dtype=np.float32)
                best_idx = i

        return best_point, best_idx
