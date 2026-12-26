# © 2025-2026 Kevin G. Schlosser

"""Square outline (picture-frame) mesh generation.

Built as a CAD solid: one box minus a second, taller box
punched through its middle -- the frame equivalent of
:mod:`harness_designer.shapes.box`. Meant to be scaled non-uniformly at
render time (X = length, Y = thickness, Z = width) to trace an outline
around an arbitrary rectangle, e.g. an object's OBB footprint projected
onto the floor.
"""

import numpy as np

from .. import utils as _utils
from .. import ocp_ops as _ocp_ops
from ..gl import vbo as _vbo_handler
from .. import check_types as _check_types


_vbo: _vbo_handler.PooledVBOHandler = None

# Inner box's width/depth as a fraction of the outer box's -- controls
# how thick the frame's border reads relative to its own footprint.
_INNER_FRACTION = 0.9


@_check_types.do
def create_vbo() -> _vbo_handler.PooledVBOHandler:
    """
    Create or return the cached unit square outline VBO.

    The geometry is one ``1 x 1 x 1`` box with a second, taller
    (``0.9 x 1.2 x 0.9``) box subtracted from its middle -- since the inner box is
    taller than the outer one, the subtraction punches straight through along Y,
    leaving a hollow picture frame. It is built by
    :func:`~harness_designer.ocp_ops.build_box_frame_mesh` on first use and held in
    memory; it takes a few milliseconds, so it is not saved to disk.

    :returns: Cached VBO for a ``1 x 1 x 1`` square outline frame.
    :rtype: :class:`~harness_designer.gl.vbo.PooledVBOHandler`
    """

    global _vbo

    if _vbo is not None:
        return _vbo

    vertices, faces = _ocp_ops.build_box_frame_mesh(
        (1.0, 1.0, 1.0), (_INNER_FRACTION, 1.2, _INNER_FRACTION))
    packed, count = _utils.compute_normals(vertices, faces)

    unpacked_verts = packed[:count * 3].reshape(-1, 3)
    aabb1, aabb2 = _utils.compute_aabb(unpacked_verts)
    aabb = np.array([aabb1.as_float, aabb2.as_float], dtype=np.float32)
    obb = _utils.compute_obb(aabb1, aabb2)

    _vbo = _vbo_handler.PooledVBOHandler(
        'square_outline', packed, count, aabb=aabb, obb=obb,
        arena_kind=_vbo_handler.VBO_TYPE_PRIMITIVE)

    return _vbo
