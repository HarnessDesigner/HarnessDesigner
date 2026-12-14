# © 2025-2026 Kevin G. Schlosser

"""
3D editor specialization of the shared wire and bundle chain geometry.

See :mod:`harness_designer.objects.mixins.wire` for the shared part. This
module adds what depends on the free orbit camera: casting a ray under the
mouse and intersecting it with the segments of the path.
"""

from typing import TYPE_CHECKING

import numpy as np

from ....geometry import point as _point
from .... import check_types as _check_types
from ... import mixins as _wire_type_base
from ...mixins import waypoint_handles as _waypoint_handles


if TYPE_CHECKING:
    from ....gl import canvas_3d as _canvas3d


class WireTypeMixin(_wire_type_base.WireTypeMixin):
    """
    3D editor version of the shared wire chain mixin.

    Extends ``objects.mixins.wire.WireTypeMixin`` with this view's own
    ``_waypoints`` and ``_point_on_wire``, and the drag of a waypoint.
    ``_segments``, ``get_closest_point`` and ``get_closest_endpoint`` are
    inherited unchanged. The class that mixes this in supplies ``editor3d``.
    """

    editor3d: "_canvas3d.Canvas3D" = None

    @staticmethod
    @_check_types.do
    def _waypoints(db_obj):
        """
        Return the ordered interior waypoints of a path's 3D route.

        :param db_obj: Project row of the wire, bundle or cable that owns the route.

        :returns: The row's ``waypoints3d`` list.
        :rtype: list
        """

        return db_obj.waypoints3d

    @staticmethod
    @_check_types.do
    def _closest_point_on_segment_to_ray(seg_p1, seg_p2, ray_origin, ray_dir):
        """
        Find the point on a line segment that is closest to a ray.

        Uses the parametric formula for the closest points of two 3D lines, then
        clamps the result to the segment. A segment shorter than 1e-6 gives its
        start point.

        :param seg_p1: Start of the segment.
        :type seg_p1: :class:`numpy.ndarray`

        :param seg_p2: End of the segment.
        :type seg_p2: :class:`numpy.ndarray`

        :param ray_origin: Origin of the ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: Unit direction of the ray.
        :type ray_dir: :class:`numpy.ndarray`

        :returns: Point on the segment.
        :rtype: :class:`numpy.ndarray`
        """

        # Wire segment direction
        w = seg_p2 - seg_p1
        w_len = np.linalg.norm(w)

        if w_len < 1e-6:
            return seg_p1

        w = w / w_len

        # Vector from ray origin to segment start
        u = seg_p1 - ray_origin

        # Calculate parameters for closest points
        a = np.dot(w, w)  # Should be 1 (normalized)
        b = np.dot(w, ray_dir)
        c = np.dot(ray_dir, ray_dir)  # Should be 1 (normalized)
        d = np.dot(w, u)
        e = np.dot(ray_dir, u)

        denom = a * c - b * b

        if abs(denom) < 1e-6:
            # Lines are parallel, use perpendicular projection
            t = np.dot(u, w)
        else:
            t = (b * e - c * d) / denom

        # Clamp t to [0, wire_length]
        t = np.clip(t, 0.0, w_len)

        # Calculate closest point on segment
        closest = seg_p1 + t * w

        return closest

    @_check_types.do
    def _make_waypoint_drag(self, point: _point.Point) -> object | None:
        """
        Create the drag handler of the waypoint at a point.

        Where the waypoint has a layout data object this is the plain 3D drag of that
        object. A cable has no layouts, so its drag moves the point itself. See
        :mod:`harness_designer.objects.mixins.waypoint_handles`.

        :param point: The waypoint's Point.
        :type point: :class:`~harness_designer.geometry.point.Point`

        :returns: The drag handler, or None when the layout cannot be dragged (a
                  terminal's back point, a wire guard).
        :rtype:  | None
        """

        from ....drag_handlers.editor_3d import generic as _drag_generic  # NOQA -- avoid a cycle at import time
        from ....drag_handlers.editor_3d import waypoint as _drag_waypoint  # NOQA -- avoid a cycle at import time

        layout = _waypoint_handles.layout_for(point.db_id)

        if layout is None:
            return _drag_waypoint.Waypoint(self.editor3d.editor, self.parent, point, self)

        if not layout.can_drag():
            return None

        return _drag_generic.Generic(self.editor3d.editor, layout.parent, arrow_object=self)

    @_check_types.do
    def _mouse_ray(self, mouse_pos: _point.Point) -> tuple[np.ndarray, np.ndarray] | tuple[None, None]:
        """
        Build the ray under the mouse.

        :param mouse_pos: Mouse position in viewport coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: Origin on the near plane and unit direction, or ``(None, None)``
                  when the ray cannot be built.
        :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`] | tuple[None, None]
        """

        viewport = self.editor3d.camera.viewport

        vx, vy, vw, vh = viewport

        x = mouse_pos.x
        y = (vh - mouse_pos.y)

        ndc_x = (2.0 * (x - vx) / vw) - 1.0
        ndc_y = (2.0 * (y - vy) / vh) - 1.0

        near_world = self.editor3d.camera.unproject_from_ndc(ndc_x, ndc_y, -1.0)
        far_world = self.editor3d.camera.unproject_from_ndc(ndc_x, ndc_y, 1.0)

        if near_world is None or far_world is None:
            return None, None

        ray_origin = np.array(near_world, dtype=np.float32)
        ray_direction = np.array(far_world, dtype=np.float32) - ray_origin
        ray_direction /= np.linalg.norm(ray_direction)

        return ray_origin, ray_direction

    @_check_types.do
    def get_closest_curve_point(self, mouse_pos: _point.Point) -> np.ndarray | None:
        """
        Find the point on the drawn path that the mouse ray passes closest to.

        The path as drawn has rounded corners (see
        :mod:`harness_designer.objects.mixins.tube`). The placement preview of a
        waypoint rides on this point so it sits on the tube the user sees; the
        waypoint itself is committed on the straight path (see
        :meth:`get_closest_endpoint`).

        :param mouse_pos: Mouse position in viewport coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: The point, or None when there is no ray.
        :rtype: :class:`numpy.ndarray` | None
        """

        ray_origin, ray_direction = self._mouse_ray(mouse_pos)

        if ray_origin is None:
            return None

        best_point = None
        best_dist_sq = None

        for chord_start, chord_end in self._curve_chords():
            candidate = self._closest_point_on_segment_to_ray(chord_start, chord_end, ray_origin, ray_direction)
            perp_vec = np.cross(candidate - ray_origin, ray_direction)
            dist_sq = float(np.dot(perp_vec, perp_vec))

            if best_dist_sq is None or dist_sq < best_dist_sq:
                best_dist_sq = dist_sq
                best_point = candidate

        return best_point

    @_check_types.do
    def _point_on_wire(
        self,
        mouse_pos: _point.Point
    ) -> tuple[np.ndarray, int] | tuple[None, None]:

        """
        Project the mouse ray onto the closest point of the whole path.

        Every segment from the start through each interior waypoint to the stop is
        tried. Segments that the ray touches within the wire's radius are ranked by
        camera depth, because where a bent wire's segments cross on screen the
        perpendicular distance alone cannot tell which one the user sees. If none is
        touched, the segment the ray passes closest to wins, and if there is still no
        point the midpoint of the wire is used.

        The segment index is also the insertion index for a new waypoint at that
        point, since segment i lies between interior waypoint i-1 and waypoint i, so
        callers do not have to walk the segments a second time.

        :param mouse_pos: Mouse position in viewport coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: ``(closest_point, segment_index)``, or ``(None, None)`` when the
                  ray cannot be built.
        :rtype: tuple[:class:`numpy.ndarray`, int] | tuple[None, None]
        """

        ray_origin, ray_direction = self._mouse_ray(mouse_pos)

        if ray_origin is None:
            return None, None

        camera = self.editor3d.camera

        # Radius the wire actually renders at -- the physical tolerance
        # for "the ray touches this segment's surface at all". Needed
        # because perpendicular ray-to-segment distance alone can't tell
        # two of a *bent* wire's own segments apart where they visually
        # cross on screen (impossible on the old always-one-straight-
        # segment model, real now): both can have near-zero perpendicular
        # distance at the crossing point, and picking whichever is merely
        # smaller ignores which one the camera would actually see -- see
        # camera.closest_point below, which resolves that the same way
        # gl.object_picker.find_object resolves whole-object ray hits.
        radius_sq = (float(self._scale.x) / 2.0) ** 2

        # (segment_index, candidate_point) for every segment the ray
        # actually touches within the wire's own radius.
        candidates_by_segment = []

        for i, (seg_p1, seg_p2) in enumerate(self._segments()):
            candidate = self._closest_point_on_segment_to_ray(
                seg_p1, seg_p2, ray_origin, ray_direction)

            # Squared -- only the threshold comparison matters here, never
            # the real distance value, and square root is monotonic (a < b
            # iff sqrt(a) < sqrt(b) for non-negative a, b), so comparing
            # squared distance against a squared threshold gives the
            # identical result without ever paying for a sqrt call.
            perp_vec = np.cross(candidate - ray_origin, ray_direction)
            perp_dist_sq = float(np.dot(perp_vec, perp_vec))
            if perp_dist_sq <= radius_sq:
                candidates_by_segment.append((i, candidate))

        if candidates_by_segment:
            points = [c[1] for c in candidates_by_segment]
            winner, best_point = camera.closest_point(points)
            best_idx = candidates_by_segment[winner][0]
        else:
            best_point = best_idx = None

        if best_point is None:
            # Nothing was within the wire's own radius (e.g. a click just
            # off the tube's surface, still meant for this wire) -- fall
            # back to whichever segment the ray simply passes closest to
            # overall; depth doesn't matter here since nothing actually
            # qualified as "on" the wire in the first place.
            best_dist_sq = None
            for i, (seg_p1, seg_p2) in enumerate(self._segments()):
                candidate = self._closest_point_on_segment_to_ray(
                    seg_p1, seg_p2, ray_origin, ray_direction)
                perp_vec = np.cross(candidate - ray_origin, ray_direction)
                dist_sq = float(np.dot(perp_vec, perp_vec))
                if best_dist_sq is None or dist_sq < best_dist_sq:
                    best_dist_sq = dist_sq
                    best_point = candidate
                    best_idx = i

        if best_point is None:
            # Fallback to wire midpoint (segment 0 -- the only one on a
            # wire with no interior waypoints, still the common case)
            p1 = self.start_position.as_numpy
            p2 = self.stop_position.as_numpy
            best_point = (p1 + p2) / 2.0
            best_idx = 0

        return best_point, best_idx
