# © 2025-2026 Kevin G. Schlosser

"""Composite cylinder-and-helix mesh generation helpers.

The wire service loop (a straight lead-in, one turn of helix and a straight
lead-out) and the twist stripe that overlays it, each stored in a cached
:class:`harness_designer.gl.vbo.PooledVBOHandler`. The solids themselves are
built by :mod:`harness_designer.ocp_ops`.
"""

import math
import numpy as np

from .. import utils as _utils
from .. import ocp_ops as _ocp_ops
from ..geometry import point as _point
from ..gl import vbo as _vbo_handler
from . import mesh_cache as _mesh_cache
from .. import check_types as _check_types


_vbo: _vbo_handler.PooledVBOHandler = None
_stripe_vbo: _vbo_handler.PooledVBOHandler = None

# Bump if either mesh's geometry or tessellation (here or in ocp_ops)
# changes -- a mismatch means the cache on disk was written by
# different logic than what's running now, so it's discarded and
# rebuilt rather than trusted.
_MESH_CACHE_VERSION = 2

# The part is modelled for a wire of unit diameter and scaled per instance.
# PJTWireServiceLoop.length_mm is worked out from THESE numbers (a lead-in and
# a lead-out of _DIAMETER each, and one turn of a helix whose radius is
# _DIAMETER and whose pitch and height are _LOOP_PITCH): if any of them
# changes, change PJTWireServiceLoop.length_mm in
# database/project_db/pjt_wire_service_loop.py to match.
_WIRE_RADIUS = 0.5
_DIAMETER = 1.0
_LOOP_PITCH = _DIAMETER + _DIAMETER * 0.15

# Visual tuning for the decorative twist stripe -- pitch kept in sync with
# shapes.helix.PITCH_MM so straight wire segments and this part's stripe
# spiral at the same real-world rate.
_STRIPE_PITCH_MM = 60.0
_STRIPE_THICKNESS_MM = 0.075
# How far the stripe reaches around the wire.
_STRIPE_ARC_RAD = 2.0 / 3.0
_STRIPE_ARC_WIDTH_DEG = math.degrees(_STRIPE_ARC_RAD)

# Extra starting rotation (about the wire's own centerline) applied to each
# straight segment's stripe so its arc picks up where the loop's stripe
# left off at their shared joint, one arc-width further around than a
# naive "outward-facing" match alone would land it. Segment 2 gets the
# opposite sign of segment 1 -- it sits behind an extra half turn about Y
# that segment 1 doesn't, which flips which way "one
# arc-width further around" means.
_SEGMENT1_STRIPE_OFFSET_DEG = -90.0 - _STRIPE_ARC_WIDTH_DEG
# Plus a small hand-tuned nudge -- the arc-width match above gets segment 2
# close, but not pixel-perfect, at its joint with the loop stripe.
_SEGMENT2_STRIPE_OFFSET_DEG = -90.0 + _STRIPE_ARC_WIDTH_DEG + 1.0
# The loop's stripe starts on the inside face of the loop by default (the
# path's Frenet normal points toward the loop's own axis there) -- this
# flips it to the outside, visible face.
_LOOP_STRIPE_OFFSET_DEG = 180.0


# TODO: old style wire meshes. The wire service loop needs to be updated to the new style
#       of rendering (objects/mixins/tube.py).
@_check_types.do
def create_vbo() -> "_vbo_handler.VBOHandlerBase":
    """
    Create or return the cached cylinder-helix (wire service loop) VBO.

    The part is a straight lead-in, one turn of helix and a straight lead-out,
    built by :func:`~harness_designer.ocp_ops.build_service_loop_mesh`. The twist
    stripe is not part of it (see :func:`create_stripe_vbo`). The returned VBO
    also stores a second connection point, the far end of the lead-out, passed as
    its ``endpoint``. The tessellated mesh itself (skipping the OCCT work, not the
    VBO upload) is also cached to disk across app launches -- see
    ``shapes/mesh_cache.py``.

    :returns: Cached VBO for the composite cylinder/helix part.
    :rtype: :class:`~harness_designer.gl.vbo.PooledVBOHandler`
    """

    global _vbo

    if _vbo is not None:
        return _vbo

    cached = _mesh_cache.load('cylinder_helix', _MESH_CACHE_VERSION)
    if cached is not None:
        packed, count, aabb, obb, extra = cached
        cn = _point.Point(*[float(v) for v in extra])

        _vbo = _vbo_handler.PooledVBOHandler(
            'cylinder_helix', packed, count, aabb=aabb, obb=obb,
            arena_kind=_vbo_handler.VBO_TYPE_PRIMITIVE, endpoint=cn)

        return _vbo

    vertices, faces, end = _ocp_ops.build_service_loop_mesh(_WIRE_RADIUS, _DIAMETER, _LOOP_PITCH)
    cn = _point.Point(*end)

    packed, count = _utils.compute_normals(vertices, faces)

    unpacked_verts = packed[:count * 3].reshape(-1, 3)
    aabb1, aabb2 = _utils.compute_aabb(unpacked_verts)
    aabb = np.array([aabb1.as_float, aabb2.as_float], dtype=np.float32)
    obb = _utils.compute_obb(aabb1, aabb2)

    _vbo = _vbo_handler.PooledVBOHandler(
        'cylinder_helix', packed, count, aabb=aabb, obb=obb,
        arena_kind=_vbo_handler.VBO_TYPE_PRIMITIVE, endpoint=cn)

    _mesh_cache.save('cylinder_helix', _MESH_CACHE_VERSION, packed, count,
                     aabb, obb, extra=[cn.x, cn.y, cn.z])

    return _vbo


@_check_types.do
def create_stripe_vbo() -> "_vbo_handler.VBOHandlerBase":
    """
    Create or return the cached cylinder-helix stripe VBO.

    This is the decorative twist stripe rendered as its own mesh, overlaid on top
    of the plain body from :func:`create_vbo` (see
    ``objects_3d.wire_service_loop.WireServiceLoopStripe``). The tessellated mesh
    itself (skipping the OCCT work, not the VBO upload) is also cached to disk
    across app launches -- see ``shapes/mesh_cache.py``.

    :returns: Cached VBO for the stripe part.
    :rtype: :class:`~harness_designer.gl.vbo.PooledVBOHandler`
    """

    global _stripe_vbo

    if _stripe_vbo is not None:
        return _stripe_vbo

    cached = _mesh_cache.load('cylinder_helix_stripe', _MESH_CACHE_VERSION)
    if cached is not None:
        packed, count, aabb, obb, _extra = cached

        _stripe_vbo = _vbo_handler.PooledVBOHandler(
            'stripe_cylinder_helix', packed, count, aabb=aabb, obb=obb,
            arena_kind=_vbo_handler.VBO_TYPE_PRIMITIVE)

        return _stripe_vbo

    vertices, faces = _ocp_ops.build_service_loop_stripe_mesh(
        _WIRE_RADIUS, _DIAMETER, _LOOP_PITCH, _STRIPE_PITCH_MM, _STRIPE_THICKNESS_MM, _STRIPE_ARC_RAD,
        _SEGMENT1_STRIPE_OFFSET_DEG, _LOOP_STRIPE_OFFSET_DEG, _SEGMENT2_STRIPE_OFFSET_DEG)

    packed, count = _utils.compute_normals(vertices, faces)

    unpacked_verts = packed[:count * 3].reshape(-1, 3)
    aabb1, aabb2 = _utils.compute_aabb(unpacked_verts)
    aabb = np.array([aabb1.as_float, aabb2.as_float], dtype=np.float32)
    obb = _utils.compute_obb(aabb1, aabb2)

    _stripe_vbo = _vbo_handler.PooledVBOHandler(
        'stripe_cylinder_helix', packed, count, aabb=aabb, obb=obb,
        arena_kind=_vbo_handler.VBO_TYPE_PRIMITIVE)

    _mesh_cache.save('cylinder_helix_stripe', _MESH_CACHE_VERSION,
                     packed, count, aabb, obb)

    return _stripe_vbo



