# © 2025-2026 Kevin G. Schlosser

"""Arrow mesh generation helpers.

The mesh built here is converted into a cached
:class:`harness_designer.gl.vbo.PooledVBOHandler` for reuse by the OpenGL layer.
"""

import numpy as np

from .. import utils as _utils
from .. import ocp_ops as _ocp_ops
from ..gl import vbo as _vbo_handler
from . import mesh_cache as _mesh_cache
from .. import check_types as _check_types


_vbo: _vbo_handler.PooledVBOHandler = None

# Bump if the arrow's geometry or tessellation (ocp_ops.build_arrow_mesh)
# changes -- a mismatch means the cache on disk was written by
# different logic than what's running now, so it's discarded and
# rebuilt rather than trusted.
_MESH_CACHE_VERSION = 2


@_check_types.do
def create_vbo() -> _vbo_handler.PooledVBOHandler:
    """
    Create or return the cached arrow VBO.

    The geometry is built and triangulated by
    :func:`~harness_designer.ocp_ops.build_arrow_mesh` and wrapped in a
    :class:`~harness_designer.gl.vbo.PooledVBOHandler`. The tessellated mesh
    itself (skipping the OCCT work, not the VBO upload) is also cached to disk
    across app launches -- see ``shapes/mesh_cache.py``.

    :returns: Cached vertex buffer object for the move arrow mesh.
    :rtype: :class:`~harness_designer.gl.vbo.PooledVBOHandler`
    """

    global _vbo

    if _vbo is not None:
        return _vbo

    cached = _mesh_cache.load('arrow', _MESH_CACHE_VERSION)
    if cached is not None:
        packed, count, aabb, obb, _extra = cached
        _vbo = _vbo_handler.PooledVBOHandler(
            'move_arrow', packed, count, aabb=aabb, obb=obb,
            arena_kind=_vbo_handler.VBO_TYPE_PRIMITIVE)
        return _vbo

    vertices, faces = _ocp_ops.build_arrow_mesh()
    packed, count = _utils.compute_normals(vertices, faces)

    unpacked_verts = packed[:count * 3].reshape(-1, 3)
    aabb1, aabb2 = _utils.compute_aabb(unpacked_verts)
    aabb = np.array([aabb1.as_float, aabb2.as_float], dtype=np.float32)
    obb = _utils.compute_obb(aabb1, aabb2)

    _vbo = _vbo_handler.PooledVBOHandler(
        'move_arrow', packed, count, aabb=aabb, obb=obb,
        arena_kind=_vbo_handler.VBO_TYPE_PRIMITIVE)

    _mesh_cache.save('arrow', _MESH_CACHE_VERSION, packed, count, aabb, obb)

    return _vbo
