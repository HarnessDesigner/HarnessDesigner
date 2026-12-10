# © 2025-2026 Kevin G. Schlosser

"""
Bounding-box math for vertex data.

Builds axis-aligned bounding boxes (AABB) and the eight corners of a box,
as used by :mod:`~harness_designer.bounds` and the OpenGL culling code.
"""

import numpy as np

from ..geometry import point as _point
from .. import check_types as _check_types


@_check_types.do
def compute_aabb(verts: np.ndarray) -> tuple[_point.Point, _point.Point]:
    """
    Compute the axis-aligned bounding box of a set of vertices.

    :param verts: Vertex positions, one ``(x, y, z)`` row per vertex.
    :type verts: :class:`numpy.ndarray`

    :returns: The minimum corner followed by the maximum corner.
    :rtype: tuple[:class:`~harness_designer.geometry.point.Point`,
            :class:`~harness_designer.geometry.point.Point`]
    """

    p1 = _point.Point(*verts.min(axis=0))
    p2 = _point.Point(*verts.max(axis=0))
    return p1, p2


@_check_types.do
def compute_obb(p1: _point.Point, p2: _point.Point) -> np.ndarray:
    """
    Build the eight corners of a box from two opposite corner points.

    The corners are ordered front face first (``z`` of *p1*), then back face
    (``z`` of *p2*), each face running bottom-left, bottom-right, top-right,
    top-left.

    :param p1: Minimum corner of the box.
    :type p1: :class:`~harness_designer.geometry.point.Point`

    :param p2: Maximum corner of the box.
    :type p2: :class:`~harness_designer.geometry.point.Point`

    :returns: ``(8, 3)`` ``float32`` array of corner coordinates.
    :rtype: :class:`numpy.ndarray`
    """

    x1, y1, z1 = p1.as_float
    x2, y2, z2 = p2.as_float

    corners = np.array([
                [x1, y1, z1],  # 0: bottom-left-front
                [x2, y1, z1],  # 1: bottom-right-front
                [x2, y2, z1],  # 2: top-right-front
                [x1, y2, z1],  # 3: top-left-front
                [x1, y1, z2],  # 4: bottom-left-back
                [x2, y1, z2],  # 5: bottom-right-back
                [x2, y2, z2],  # 6: top-right-back
                [x1, y2, z2],  # 7: top-left-back
            ], dtype=np.float32)
    return corners


@_check_types.do
def adjust_aabb(aabb: np.ndarray) -> np.ndarray:
    """
    Reduce a set of box coordinates to its minimum and maximum rows.

    :param aabb: Coordinates to enclose, one ``(x, y, z)`` row per point.
    :type aabb: :class:`numpy.ndarray`

    :returns: ``(2, 3)`` ``float32`` array holding the minimum row followed by
              the maximum row.
    :rtype: :class:`numpy.ndarray`
    """

    return np.array([aabb.min(axis=0), aabb.max(axis=0)], dtype=np.float32)
