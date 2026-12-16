# © 2025-2026 Kevin G. Schlosser

"""
The value type describing one planar surface of a triangle mesh.

Instances are built and consumed by
:mod:`~harness_designer.utils.mesh_surface_picker`.
"""

from dataclasses import dataclass
import numpy as np

from .. import check_types as _check_types


@dataclass
class Surface:
    """
    A group of coplanar triangles in a mesh.

    :param tri_indices: 0-based triangle indices into the triangle soup.
    :type tri_indices: list[int]

    :param normal: ``float32`` unit normal of the plane, pointing in a canonical
                   direction (its first non-zero component is positive).
    :type normal: :class:`numpy.ndarray`

    :param plane_dist: Signed distance of the plane from the origin, measured
                       along *normal*.
    :type plane_dist: float
    """

    tri_indices: list[int]   # 0-based indices into triangle soup
    normal: np.ndarray  # unit normal, float32, canonical direction
    plane_dist: float   # dot(centroid, normal) — signed dist from origin


@_check_types.do
def extrude_to_z(vertices: np.ndarray, end_z: float) -> np.ndarray:
    """
    Make a solid from a surface by extruding it along Z to a plane.

    The solid is the surface itself, a flattened copy of it on the plane
    ``Z = end_z``, and walls joining the two along the surface's outline. An
    edge is on the outline when only one triangle has it.

    :param vertices: ``(N * 3, 3)`` triangle corners, three rows per triangle.
    :type vertices: :class:`numpy.ndarray`

    :param end_z: Z of the far end of the solid.
    :type end_z: float

    :returns: ``(M * 3, 3)`` triangle corners of the solid.
    :rtype: :class:`numpy.ndarray`
    """

    cap = vertices.copy()
    cap[:, 2] = end_z

    ids = np.unique(vertices, axis=0, return_inverse=True)[1].ravel().reshape(-1, 3)
    edges = np.stack([ids[:, [0, 1]], ids[:, [1, 2]], ids[:, [2, 0]]], axis=1).reshape(-1, 2)
    corners = np.arange(len(vertices)).reshape(-1, 3)
    ends = np.stack([corners[:, [0, 1]], corners[:, [1, 2]], corners[:, [2, 0]]], axis=1).reshape(-1, 2)

    _, inverse, counts = np.unique(np.sort(edges, axis=1), axis=0,
                                   return_inverse=True, return_counts=True)
    outline = ends[counts[inverse.ravel()] == 1]

    a, b = outline[:, 0], outline[:, 1]
    walls = np.stack([vertices[a], vertices[b], cap[b],
                      vertices[a], cap[b], cap[a]], axis=1).reshape(-1, 3)

    return np.concatenate([vertices, cap, walls])


@_check_types.do
def nearest_triangle_distance(origin: np.ndarray, direction: np.ndarray,
                              vertices: np.ndarray) -> float:
    """
    Find how far along a ray the nearest of a list of triangles is hit.

    All triangles are tested in one array pass (Moller-Trumbore), from both sides.

    :param origin: Start of the ray, in the same space as *vertices*.
    :type origin: :class:`numpy.ndarray`

    :param direction: Direction of the ray.
    :type direction: :class:`numpy.ndarray`

    :param vertices: ``(N * 3, 3)`` triangle corners, three rows per triangle.
    :type vertices: :class:`numpy.ndarray`

    :returns: Distance in units of *direction*, or ``inf`` when the ray misses.
    :rtype: float
    """

    a = vertices[0::3]
    edge1 = vertices[1::3] - a
    edge2 = vertices[2::3] - a

    p = np.cross(direction, edge2)
    det = np.einsum('ij,ij->i', edge1, p)
    valid = np.abs(det) > 1e-12

    inv = np.zeros_like(det)
    inv[valid] = 1.0 / det[valid]

    s = origin - a
    u = np.einsum('ij,ij->i', s, p) * inv
    q = np.cross(s, edge1)
    v = (q @ direction) * inv
    t = np.einsum('ij,ij->i', edge2, q) * inv

    hit = valid & (u >= -1e-4) & (v >= -1e-4) & ((u + v) <= 1.0 + 1e-4) & (t >= 0.0)
    if not hit.any():
        return float('inf')

    return float(t[hit].min())
