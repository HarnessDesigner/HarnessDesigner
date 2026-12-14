# © 2025-2026 Kevin G. Schlosser

"""Torus mesh generation helpers.

This module creates torus geometry procedurally and converts it into a cached
:class:`harness_designer.gl.vbo.PooledVBOHandler`.
"""

import math
import numpy as np

from .. import utils as _utils
from ..gl import vbo as _vbo_handler
from .. import check_types as _check_types


_vbo: _vbo_handler.PooledVBOHandler = None
_flat_ring_vbo: _vbo_handler.PooledVBOHandler = None

# Proportions of the flat ring below: outer diameter is exactly 1.0
# (2 * (FLAT_RING_RADIUS + FLAT_RING_TUBE_RADIUS)), so a scale of `d` renders
# a ring `d` across; the hole is 2 * (FLAT_RING_RADIUS - FLAT_RING_TUBE_RADIUS).
FLAT_RING_RADIUS = 0.41
FLAT_RING_TUBE_RADIUS = 0.09


@_check_types.do
def create_vbo() -> _vbo_handler.PooledVBOHandler:
    """
    Create or return the cached torus VBO.

    The cached torus has a ring radius and a tube radius of 0.5 and lies in the XY
    plane, with 360 samples in each direction.

    :returns: Cached VBO for the default torus mesh.
    :rtype: :class:`~harness_designer.gl.vbo.PooledVBOHandler`
    """

    global _vbo

    if _vbo is None:
        vertices, faces = create(0.5, 0.5, 360, 360)

        packed, count = _utils.compute_normals(vertices, faces)

        unpacked_verts = packed[:count * 3].reshape(-1, 3)
        aabb1, aabb2 = _utils.compute_aabb(unpacked_verts)
        aabb = np.array([aabb1.as_float, aabb2.as_float], dtype=np.float32)
        obb = _utils.compute_obb(aabb1, aabb2)

        _vbo = _vbo_handler.PooledVBOHandler(
            'torus', packed, count, aabb=aabb, obb=obb,
            arena_kind=_vbo_handler.VBO_TYPE_PRIMITIVE)

    return _vbo


@_check_types.do
def create_flat_ring_vbo() -> _vbo_handler.PooledVBOHandler:
    """
    Create or return the cached flat ring VBO of the schematic terminal glyph.

    It is used for the schematic's free-standing terminals, built once and shared
    by every one of them (the schematic draws them all the same size, so there is
    never a reason to build another). Unlike the torus of :func:`create_vbo`,
    which lies in the XY plane with its axis on +Z, this one is rotated to lie
    flat in the XZ plane with its axis on +Y -- the plane the schematic is drawn
    in. It is unit sized (see ``FLAT_RING_RADIUS`` and
    ``FLAT_RING_TUBE_RADIUS``) and coarse: about a thousand grid vertices, not
    the 360 x 360 of the general torus.

    :returns: Cached VBO for the flat ring mesh.
    :rtype: :class:`~harness_designer.gl.vbo.PooledVBOHandler`
    """

    global _flat_ring_vbo

    if _flat_ring_vbo is None:
        vertices, faces = create(FLAT_RING_RADIUS, FLAT_RING_TUBE_RADIUS, 64, 16)

        # Rotate +90 degrees about X: (x, y, z) -> (x, -z, y). A pure
        # rotation, so the faces' winding is unchanged.
        vertices = np.column_stack((vertices[:, 0], -vertices[:, 2], vertices[:, 1])).astype(np.float32)

        packed, count = _utils.compute_normals(vertices, faces)

        unpacked_verts = packed[:count * 3].reshape(-1, 3)
        aabb1, aabb2 = _utils.compute_aabb(unpacked_verts)
        aabb = np.array([aabb1.as_float, aabb2.as_float], dtype=np.float32)
        obb = _utils.compute_obb(aabb1, aabb2)

        _flat_ring_vbo = _vbo_handler.PooledVBOHandler(
            'terminal_flat_ring', packed, count, aabb=aabb, obb=obb,
            arena_kind=_vbo_handler.VBO_TYPE_PRIMITIVE)

    return _flat_ring_vbo


@_check_types.do
def create(torus_radius: float = 1.0, tube_radius: float = 0.5, radial_resolution: int = 20, tubular_resolution: int = 20) -> tuple[np.ndarray, np.ndarray]:
    """
    Create vertices and faces for a torus mesh.

    The torus is centred on the origin, lies in the XY plane and has its axis on
    +Z.

    :param torus_radius: Distance from the origin to the centre of the tube.
    :type torus_radius: float

    :param tube_radius: Radius of the torus tube.
    :type tube_radius: float

    :param radial_resolution: Number of samples around the main torus ring.
    :type radial_resolution: int

    :param tubular_resolution: Number of samples around the tube cross-section.
    :type tubular_resolution: int

    :returns: Vertex and triangle index arrays for the torus mesh.
    :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
    """

    count = radial_resolution * tubular_resolution
    vertices = np.full((count, 3), [0.0, 0.0, 0.0], dtype=np.float32)
    faces = np.full((count * 2, 3), [0, 0, 0], dtype=np.int32)

    @_check_types.do
    def vert_idx(uidx_: int, vidx_: int) -> int:
        """
        Return the flattened vertex index for torus grid coordinates.

        :param uidx_: Radial ring index.
        :type uidx_: int

        :param vidx_: Tube segment index.
        :type vidx_: int

        :returns: Flattened vertex index into ``vertices``.
        :rtype: int
        """

        return uidx_ * tubular_resolution + vidx_

    u_step = 2.0 * math.pi / float(radial_resolution)
    v_step = 2.0 * math.pi / float(tubular_resolution)
    for uidx in range(radial_resolution):
        u = uidx * u_step
        w = np.array([math.cos(u), math.sin(u), 0.0], dtype=np.float32)
        for vidx in range(tubular_resolution):
            v = vidx * v_step

            vertices[vert_idx(uidx, vidx)] = (
                (torus_radius * w) + ((tube_radius * math.cos(v)) * w) +
                np.array([0, 0, tube_radius * math.sin(v)], dtype=np.float32)
            )

            tri_idx = int((uidx * tubular_resolution + vidx) * 2)
            faces[tri_idx + 0] = np.array([
                    vert_idx((uidx + 1) % radial_resolution, vidx),
                    vert_idx((uidx + 1) % radial_resolution, (vidx + 1) % tubular_resolution),
                    vert_idx(uidx, vidx)], dtype=np.int32)
            faces[tri_idx + 1] = np.array([
                    vert_idx(uidx, vidx),
                    vert_idx((uidx + 1) % radial_resolution, (vidx + 1) % tubular_resolution),
                    vert_idx(uidx, (vidx + 1) % tubular_resolution)], dtype=np.int32)

    return vertices, faces
