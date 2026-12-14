# © 2025-2026 Kevin G. Schlosser

"""
Wire and bundle chain geometry shared by the 3D and peg board editors.

A wire's or bundle's path is a chain of straight segments: start, through each
interior waypoint in ``idx`` order, to stop. Working out which point on this
chain is closest to a screen click breaks into two view specific pieces:

* Waypoints: which interior waypoints to walk
  (:meth:`WireTypeMixin._waypoints`). Each view has its own independent
  waypoint set (``PJTWire.waypoints3d`` and ``waypoints_pegboard``, whose
  counts can differ), so this is a required override.
* Point on the chain: how a screen position resolves to a point on it
  (:meth:`WireTypeMixin._point_on_wire`), also a required override and a
  different algorithm per view. The 3D editor's free orbit camera makes a
  screen click ambiguous in depth, so it casts a ray and intersects it with
  each segment's tube radius (breaking ties by camera depth where a bent
  wire's segments cross on screen). The peg board's locked top down
  orthographic camera already resolves a screen position to one world X/Z
  point, so plain 2D point to segment distance is enough.

This mirrors the ``_move_delta`` split of
:class:`~harness_designer.handlers.wire_drag_base.WireDragMixin` (shared
skeleton, one step differs by view).

With those two supplied, :meth:`WireTypeMixin._segments`,
:meth:`WireTypeMixin.get_closest_point` and
:meth:`WireTypeMixin.get_closest_endpoint` are the same for every view. The
per view mixins (``objects_3d.mixins.wire_type.WireTypeMixin``,
``objects_pegboard.mixins.WireTypeMixin``) extend this class.
"""

from typing import TYPE_CHECKING

import numpy as np

from ...geometry import point as _point
from ...geometry import angle as _angle
from ... import check_types as _check_types


if TYPE_CHECKING:
    pass


class WireTypeMixin:
    """
    Closest point queries on a wire or bundle path, shared by the views.

    Public attributes:

    * start_position: Live point of the start of the path.
    * stop_position: Live point of the end of the path.
    * db_obj: The wire's or bundle's project database row.
    """

    start_position: _point.Point = None
    stop_position: _point.Point = None
    db_obj = None

    # ------------------------------------------------------------------
    # View-specific accessors -- every concrete per-view mixin MUST
    # override both of these. Never getattr/duck-typing, so IDE
    # navigation and static type-checking keep working.
    # ------------------------------------------------------------------

    @_check_types.do
    def _waypoints(self, db_obj) -> None:
        """
        The ordered interior waypoints of a row for this view.

        For example ``db_obj.waypoints3d`` or ``db_obj.waypoints_pegboard``. The
        return annotation says ``None``, but overrides return the waypoints.

        :param db_obj: The wire's or bundle's row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`
                      | :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

        :returns: The waypoint rows, each with a ``point``.
        :rtype: list

        :raises NotImplementedError: The view does not override this.
        """

        raise NotImplementedError

    @_check_types.do
    def _point_on_wire(
        self, mouse_pos: _point.Point
    ) -> tuple[np.ndarray, int] | tuple[None, None]:
        """
        Resolve a mouse position to a point on this object's current path.

        See the module docstring for why each view has its own version.

        :param mouse_pos: The mouse position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: ``(closest_point, segment_index)``, or ``(None, None)`` when the
                  position is not on the path.
        :rtype: tuple[np.ndarray, int] | tuple[None, None]

        :raises NotImplementedError: The view does not override this.
        """

        raise NotImplementedError

    @_check_types.do
    def _endpoint_diameter(self) -> float:
        """
        This object's diameter in mm, used to size the endpoint snap tolerance.

        A wire reads its catalog part's ``od_mm``, but a bundle's part is a bundle
        cover (no ``od_mm``), so each wire or bundle class supplies its own.

        :returns: The diameter.
        :rtype: float

        :raises NotImplementedError: The class does not override this.
        """

        raise NotImplementedError

    # ------------------------------------------------------------------
    # Shared chain geometry.
    # ------------------------------------------------------------------

    @_check_types.do
    def _segments(self) -> list[tuple[np.ndarray, np.ndarray]]:
        """
        Every segment of the path, from start to stop.

        It runs through each interior waypoint (see :meth:`_waypoints`) in ``idx``
        order; with no interior waypoints it is the single ``(start, stop)`` pair.

        :returns: ``(p1, p2)`` of each segment.
        :rtype: list[tuple[np.ndarray, np.ndarray]]
        """

        points = [self.start_position.as_numpy]
        for waypoint in self._waypoints(self.db_obj):
            points.append(waypoint.point.as_numpy)
        points.append(self.stop_position.as_numpy)

        return list(zip(points, points[1:]))

    @_check_types.do
    def get_closest_point(
        self, mouse_pos: _point.Point
    ) -> tuple[_point.Point | None, _angle.Angle | None, int | None]:
        """
        Find the closest point on the path to where the user clicked.

        The segment index is the insertion index a caller needs to add a new waypoint
        at this point (segment ``i`` sits between waypoint ``i - 1`` and waypoint
        ``i``, see :meth:`_segments`), for example
        ``handlers.wire_layout_handler._create_wire_layout_on_wire`` or
        ``handlers.wire_topology.split_wire_at_point``.

        :param mouse_pos: The mouse position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: ``(closest_point, wire_angle, segment_index)``, or
                  ``(None, None, None)`` when the position is not on the path or the
                  segment has no length.
        :rtype: tuple[:class:`~harness_designer.geometry.point.Point` | None,
                :class:`~harness_designer.geometry.angle.Angle` | None, int | None]
        """

        closest_point, seg_idx = self._point_on_wire(mouse_pos)

        if closest_point is None:
            return None, None, None

        seg_p1, seg_p2 = self._segments()[seg_idx]

        wire_direction = seg_p2 - seg_p1
        wire_length = np.linalg.norm(wire_direction)

        if wire_length < 0.001:
            return None, None, None

        wire_direction = wire_direction / wire_length
        wire_angle = _angle.Angle.from_direction(wire_direction)

        return _point.Point(*closest_point), wire_angle, seg_idx

    @_check_types.do
    def get_closest_endpoint(self, mouse_pos: _point.Point, endpoint_tolerance=5.0):
        """
        Find whether a picked location lands on a true endpoint of the path.

        Only the true start and stop count as an endpoint: every interior bend
        already has its own pickable wire or bundle layout, which callers hit test
        before falling back to this.

        :param mouse_pos: The mouse position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param endpoint_tolerance: Smallest snap distance in mm; the object's
                                   diameter is used when it is larger.
        :type endpoint_tolerance: float

        :returns: ``(position, is_endpoint)``. When *is_endpoint* is true, *position*
                  is the object's own live ``start_position`` or ``stop_position``
                  (compare with ``is`` to tell which). Otherwise it is a new point
                  copied from a place along the path, or the start position when the
                  mouse is not on the path at all.
        :rtype: tuple[:class:`~harness_designer.geometry.point.Point`, bool]
        """

        p1 = self.start_position.as_numpy
        p2 = self.stop_position.as_numpy

        closest_point, _seg_idx = self._point_on_wire(mouse_pos)
        if closest_point is None:
            return _point.Point(*p1), False

        dist_to_p1 = np.linalg.norm(closest_point - p1)
        dist_to_p2 = np.linalg.norm(closest_point - p2)

        wire_diameter = self._endpoint_diameter()
        tolerance = max(wire_diameter, endpoint_tolerance)

        if dist_to_p1 < tolerance:
            return self.start_position, True
        elif dist_to_p2 < tolerance:
            return self.stop_position, True
        else:
            return _point.Point(*closest_point), False
