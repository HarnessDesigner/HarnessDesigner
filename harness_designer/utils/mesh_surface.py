# © 2025-2026 Kevin G. Schlosser

"""
The value type describing one planar surface of a triangle mesh.

Instances are built and consumed by
:mod:`~harness_designer.utils.mesh_surface_picker`.
"""

from dataclasses import dataclass
import numpy as np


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
