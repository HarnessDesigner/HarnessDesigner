# © 2025-2026 Kevin G. Schlosser

"""
The oriented bounding box pool.
"""

import numpy as np

from . import array_pool as _array_pool
from .. import check_types as _check_types


class OBB(_array_pool.ArrayPool):
    """
    Pool of oriented bounding boxes.

    Each row is an ``(8, 3)`` array of corners, ordered as by
    ``utils.bounding_boxes.compute_obb``: corner 0 is ``(x1, y1, z1)``, corner 1
    toggles x, corner 3 toggles y and corner 4 toggles z.
    """

    @_check_types.do
    def __init__(self):
        """
        Create an empty pool whose released rows are all zeros.
        """

        super().__init__([[0.0] * 3] * 8)

    @_check_types.do
    def _vectorized_ray_test(
        self,
        rows: np.ndarray,
        origin: np.ndarray,
        direc: np.ndarray,
        t0: float,
        t1: float
    ) -> tuple[np.ndarray, np.ndarray]:

        """
        Slab test of a ray against many oriented boxes at once.

        Each box is tested against its own edge axes; the math is that of
        ``gl.object_picker._ray_intersect_obb``, batched over every row instead of
        looping in Python. A box with a near zero length edge never hits.

        :param rows: ``(N, 8, 3)`` array of box corners.
        :type rows:  :class:`numpy.ndarray`

        :param origin: Ray origin in world space.
        :type origin:  :class:`numpy.ndarray`

        :param direc: Ray direction in world space.
        :type direc:  :class:`numpy.ndarray`

        :param t0: Minimum accepted distance along the ray.
        :type t0:  float

        :param t1: Maximum accepted distance along the ray.
        :type t1:  float

        :returns: ``(hit_mask, t_vals)``, both of shape ``(N,)``; *t_vals* is only
                  meaningful where *hit_mask* is True.
        :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
        """

        n = rows.shape[0]
        c0 = rows[:, 0, :]
        c1 = rows[:, 1, :]
        c3 = rows[:, 3, :]
        c4 = rows[:, 4, :]

        edges = (c1 - c0, c3 - c0, c4 - c0)
        center = c0 + 0.5 * (edges[0] + edges[1] + edges[2])

        tmin = np.full(n, t0, dtype=np.float64)
        tmax = np.full(n, t1, dtype=np.float64)
        hit = np.ones(n, dtype=bool)

        p = center - origin  # (N, 3)

        for edge in edges:
            length = np.linalg.norm(edge, axis=1)
            degenerate = length < 1e-8

            axis = np.zeros_like(edge)
            safe_length = np.where(degenerate, 1.0, length)
            axis[~degenerate] = edge[~degenerate] / safe_length[~degenerate, None]
            half_extent = length * 0.5

            e = np.einsum('ij,ij->i', axis, p)
            f = axis.dot(direc)

            parallel = np.abs(f) <= 1e-8
            safe_f = np.where(parallel, 1.0, f)

            t_a = (e - half_extent) / safe_f
            t_b = (e + half_extent) / safe_f
            t_near = np.minimum(t_a, t_b)
            t_far = np.maximum(t_a, t_b)

            tmin = np.where(parallel, tmin, np.maximum(tmin, t_near))
            tmax = np.where(parallel, tmax, np.minimum(tmax, t_far))

            # Parallel to this slab and outside it -- dead on arrival.
            hit &= ~(parallel & (np.abs(e) > half_extent))

            # A degenerate (near-zero-length) edge can't define an axis.
            hit &= ~degenerate

        hit &= (tmin <= tmax) & (tmax >= 0.0)
        return hit, tmin
