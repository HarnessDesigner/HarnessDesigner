# © 2025-2026 Kevin G. Schlosser
# © 2025-2026 Kevin G. Schlosser

"""
Nearest-point lookup used for snapping the cursor to objects.
"""

from typing import TYPE_CHECKING, Generic, TypeVar

import numpy as np

from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..geometry import point as _point


_T = TypeVar('_T')


class SnapPool(Generic[_T]):
    """
    A fixed set of snap points, each belonging to an object.

    The points are held in one numpy array so that a query is a single vectorized
    distance test.  The pool takes a copy of the point values when it is built;
    points that move afterwards are not followed.
    """

    @_check_types.do
    def __init__(self, objects: list[_T], snap_points: list["_point.Point"],
                 threshold: float = 5.00):
        """
        Build the pool from objects and their snap points.

        :param objects: Objects to snap to.  ``objects[i]`` owns ``snap_points[i]``.
        :type objects: list[_T]

        :param snap_points: One snap point per object.
        :type snap_points: list[:class:`~harness_designer.geometry.point.Point`]

        :param threshold: Largest distance, in world units, that still snaps.
        :type threshold: float
        """

        self.objects = objects
        self.numpy_points = np.array([point.as_float for point in snap_points], dtype=np.float32).reshape(-1, 3)
        self.threshold_sq = threshold ** 2

    @_check_types.do
    def query(self, pos: "_point.Point") -> _T | None:
        """
        Return the object whose snap point is closest to a position.

        :param pos: World position to snap from.
        :type pos: :class:`~harness_designer.geometry.point.Point`

        :returns: The closest object within the threshold, otherwise None.
        :rtype: _T | None
        """

        if not self.objects:
            return None

        world_pos = pos.as_numpy

        diff = self.numpy_points - world_pos
        dist_sq = (diff * diff).sum(axis=1)
        idx = int(dist_sq.argmin())

        if dist_sq[idx] <= self.threshold_sq:
            return self.objects[idx]

    @_check_types.do
    def query_ray(self, origin: np.ndarray, direction: np.ndarray) -> _T | None:
        """
        Return the object whose snap point is closest to a ray.

        Distance is measured perpendicular to the ray instead of to a single point.
        Point-to-point snapping (see :meth:`query`) only works when the estimate of
        the current position is at the same depth as the geometry being snapped to.
        For a screen cursor over a perspective view that is only true if the estimate
        was unprojected onto that geometry's own depth.  An arbitrary focal-plane
        depth (see :meth:`~harness_designer.gl.canvas_base.camera_base.CameraBase.get_position_on_focal_plane`)
        is not that; use the ray from
        :meth:`~harness_designer.gl.canvas_base.camera_base.CameraBase.get_mouse_ray`.

        Measuring against the ray needs no depth at all: a point can be any distance
        along the view direction and still count as under the cursor, as long as it
        is laterally close to the ray.

        :param origin: World-space start of the ray.
        :type origin: :class:`numpy.ndarray`

        :param direction: World-space unit direction of the ray.
        :type direction: :class:`numpy.ndarray`

        :returns: The closest object within the threshold, otherwise None.
        :rtype: _T | None
        """

        if not self.objects:
            return None

        to_points = self.numpy_points - origin
        t = to_points @ direction
        closest_on_ray = origin + np.outer(t, direction)

        diff = self.numpy_points - closest_on_ray
        dist_sq = (diff * diff).sum(axis=1)
        idx = int(dist_sq.argmin())

        if dist_sq[idx] <= self.threshold_sq:
            return self.objects[idx]
