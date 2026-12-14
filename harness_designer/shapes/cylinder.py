# © 2025-2026 Kevin G. Schlosser

"""Cylinder mesh generation helpers.

The generated mesh's local Z axis runs from the origin (the cylinder's
*start*/base end, local Z=0) to ``length`` (the *tip* end, local Z=``length``)
-- despite this module's raw per-ring vertex math (see ``create()``) building
a Z-centered range first, ``create()`` then shifts every vertex by
``+length / 2`` before returning, so the mesh actually cached and shared
by :func:`create_vbo` (and any other caller) is base-anchored, not centered.
A caller placing this mesh via a (position, rotation, scale) transform is
therefore positioning the cylinder's *base*, not its middle -- code that
wants the mesh centered on a given world point needs to offset that point
back by ``length / 2`` along the mesh's own local +Z (post-rotation) before
using it as the render position.
"""

import math
import numpy as np

from .. import utils as _utils
from ..gl import vbo as _vbo_handler
from .. import check_types as _check_types


_vbo: _vbo_handler.PooledVBOHandler = None


@_check_types.do
def create_vbo() -> _vbo_handler.PooledVBOHandler:
    """
    Create or return the cached cylinder VBO.

    The cached cylinder has radius 0.5 and length 1, is based at the origin and
    runs along +Z, so it is scaled by ``(diameter, diameter, length)``.

    :returns: Cached VBO for the unit cylinder mesh.
    :rtype: :class:`~harness_designer.gl.vbo.PooledVBOHandler`
    """

    global _vbo

    if _vbo is None:
        vertices, faces = create(0.5, 1.0, 360, 1)

        packed, count = _utils.compute_normals(vertices, faces)

        unpacked_verts = packed[:count * 3].reshape(-1, 3)
        aabb1, aabb2 = _utils.compute_aabb(unpacked_verts)
        aabb = np.array([aabb1.as_float, aabb2.as_float], dtype=np.float32)
        obb = _utils.compute_obb(aabb1, aabb2)

        _vbo = _vbo_handler.PooledVBOHandler(
            'cylinder', packed, count, aabb=aabb, obb=obb,
            arena_kind=_vbo_handler.VBO_TYPE_PRIMITIVE)

    return _vbo


@_check_types.do
def create(radius: float, length: float, resolution: int | None = None, split: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    """
    Create vertices and faces for a cylindrical side wall.

    Only the curved surface is generated; end caps are not added. The mesh is
    base-anchored: it runs from ``z = 0`` to ``z = length``.

    :param radius: Cylinder radius.
    :type radius: float

    :param length: Cylinder length along the Z axis.
    :type length: float

    :param resolution: Number of samples around each ring. If ``None``, a value
                       derived from ``radius`` is used.
    :type resolution: int or None

    :param split: Number of axial subdivisions. If ``None``, a value derived from
                  ``length`` is used.
    :type split: int or None

    :returns: Vertex and triangle index arrays for the cylindrical mesh.
    :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
    """

    if resolution is None:
        resolution = int(max(15.0, _utils.remap(radius, 0.0, 2.0, 0.0, 20.0)))

    if split is None:
        split = int(max(1.0, _utils.remap(length, 0.0, 10.0, 0.0, 10.0)))

    count = resolution * (split + 1) + 2
    vertices = np.full((count, 3), [0.0, 0.0, 0.0], dtype=np.float32)

    vertices[0] = np.array([0.0, 0.0, length * 0.5], dtype=np.float32)
    vertices[1] = np.array([0.0, 0.0, -length * 0.5], dtype=np.float32)

    step = math.pi * 2.0 / float(resolution)
    h_step = length / float(split)

    for i in range(split + 1):
        for j in range(resolution):
            theta = float(step) * float(j)
            vertices[2 + resolution * i + j] = np.array(
                [math.cos(theta) * radius,
                 math.sin(theta) * radius,
                 length * 0.5 - h_step * i], dtype=np.float32)

    vertices += np.array([0.0, 0.0, length / 2.0], dtype=np.float32)

    faces = []
    for i in range(split):
        base1 = 2 + resolution * i
        base2 = base1 + resolution

        for j in range(resolution):
            j1 = int((j + 1) % resolution)
            faces.append([base2 + j, base1 + j1, base1 + j])
            faces.append([base2 + j, base2 + j1, base1 + j1])

    faces = np.array(faces, dtype=np.int32)

    return vertices, faces
