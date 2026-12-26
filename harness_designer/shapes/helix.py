# © 2025-2026 Kevin G. Schlosser

"""Helical stripe mesh generation helpers.

The stripe is modeled as a swept solid around a cylinder and converted into a
mesh for use by the OpenGL renderer.
"""

import numpy as np

from .. import utils as _utils
from .. import ocp_ops as _ocp_ops
from ..gl import vbo as _vbo_handler
from .. import check_types as _check_types


# Real-world mm per full helix turn. Fixed regardless of wire diameter or
# segment length -- this is the whole point of the shared, fixed-pitch
# canonical mesh + per-instance GPU clip (see objects_3d.wire.WireStripe):
# every wire segment shows the same turn spacing no matter how long or
# short it is. Purely a visual-tuning constant -- adjust to taste.
PITCH_MM = 60.0

# The canonical mesh is always generated at this fixed radius -- create_vbo
# always calls create(0.5, ...) below. Larger-diameter wires don't get their
# own, more finely tessellated mesh: the GPU shader scales this one fixed
# mesh up per-instance instead. So the triangle count baked in here has to
# be high enough that the facets stay invisible once magnified for the
# largest wire diameters -- an absolute chordal tolerance sized off
# `radius` alone would under-tessellate for that purpose. But this sweep
# spans the *entire* shared mesh length (grown to the longest wire in the
# project, potentially meters), so going too fine makes generation very
# slow -- these are a balance between the two, not the finest tolerance
# that looks good in isolation.
_LIN_DEFLECTION_MM = 0.05
_ANG_DEFLECTION_RAD = 0.15

# Radial protrusion of the stripe above the wire's surface. This used to be
# remapped from wire diameter to fight z-fighting bleed-through (the wire's
# color showing through the coincident stripe surface) -- radius is always
# 0.5 here (create_vbo always calls create(0.5, ...); larger diameters are a
# GPU-side scale, see create_vbo), so that remap always produced the same
# constant anyway. Bleed-through is now handled by rendering the stripe with
# a polygon offset (see objects_3d.wire.WireStripe.render), so this only
# needs to be large enough for OCCT to build a non-degenerate solid -- kept
# small to keep the stripe visually flush with the wire.
_STRIPE_THICKNESS_MM = 0.01

# How far the stripe reaches around the wire.
_STRIPE_ARC_RAD = 2.0 / 3.0

_vbo: _vbo_handler.PooledVBOHandler = None
_current_length: float = 0.0


# TODO: old style wire stripe mesh. Only the schematic wire (objects/objects_schematic/wire.py)
#       still draws it; update that to the new style of rendering (objects/mixins/tube.py).
#       PITCH_MM above is also used by the new style, so it has to stay.
@_check_types.do
def create_vbo(min_length: float | int) -> _vbo_handler.PooledVBOHandler:
    """
    Return the shared helix stripe VBO, growing it to cover a length.

    The mesh is grown in place (never shrunk) so that it covers at least
    ``min_length`` mm. Every
    :class:`~harness_designer.objects.objects_3d.wire.WireStripe` instance shares
    this single mesh and shows only the portion of it up to its own wire segment's
    length -- clipped per instance in the shader -- instead of stretching a
    fixed-turn-count mesh to fit, which is what used to make the stripe's pitch
    vary with segment length.

    :param min_length: Minimum length, in mm, the mesh must cover.
    :type min_length: float or int

    :returns: The shared stripe VBO.
    :rtype: :class:`~harness_designer.gl.vbo.PooledVBOHandler`
    """

    global _vbo, _current_length

    if _vbo is not None and min_length <= _current_length:
        return _vbo

    new_length = max(min_length, _current_length)
    vertices, faces = create(0.5, new_length, PITCH_MM)

    packed, count = _utils.compute_normals(vertices, faces)

    if _vbo is None:
        unpacked_verts = packed[:count * 3].reshape(-1, 3)
        aabb1, aabb2 = _utils.compute_aabb(unpacked_verts)
        aabb = np.array([aabb1.as_float, aabb2.as_float], dtype=np.float32)
        obb = _utils.compute_obb(aabb1, aabb2)

        _vbo = _vbo_handler.PooledVBOHandler(
            'helix', packed, count, aabb=aabb, obb=obb,
            arena_kind=_vbo_handler.VBO_TYPE_PRIMITIVE)
    else:
        _vbo.update(packed, count)

    _current_length = new_length

    return _vbo


@_check_types.do
def create(radius: float, length: float, pitch: float) -> tuple[np.ndarray, np.ndarray]:
    """
    Create a mesh for a helical stripe wrapped around a cylinder.

    The mesh is built by
    :func:`~harness_designer.ocp_ops.build_helix_stripe_mesh` with a fixed
    absolute deflection.

    :param radius: Radius of the underlying wire or cylinder.
    :type radius: float

    :param length: Length of the stripe sweep.
    :type length: float

    :param pitch: Real-world distance, in mm, per full helix turn.
    :type pitch: float

    :returns: Vertex and face arrays for the stripe mesh.
    :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
    """

    # The stripe is a shared mesh grown to cover the longest wire in the
    # project (see create_vbo), so its bounding box is dominated by length,
    # not by the small-radius curvature that actually needs tessellating
    # smoothly. A relative deflection scales off that bounding box and ends
    # up far coarser than the stripe itself, so the deflection used here is
    # a fixed absolute one (see _LIN_DEFLECTION_MM above).
    return _ocp_ops.build_helix_stripe_mesh(
        radius, length, pitch, _STRIPE_THICKNESS_MM, _STRIPE_ARC_RAD,
        _LIN_DEFLECTION_MM, _ANG_DEFLECTION_RAD)
