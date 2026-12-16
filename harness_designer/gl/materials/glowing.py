# © 2025-2026 Kevin G. Schlosser

"""
Emissive, LED-like material.
"""

import numpy as np

from . import material as _material
from ... import color as _color
from ... import check_types as _check_types


class GlowingMaterial(_material.GLMaterial):
    """
    LED-like emissive material.

    The fragment shader's emissive branch (``gl/shaders/faces/
    fragment.frag``) replaces ambient/diffuse/specular shading entirely
    once ``materialEmissive`` is non-zero, so this class only needs to
    add the emissive term itself on top of a plain :class:`GenericMaterial`-like
    fill -- that fill is effectively unused while glowing, but keeps
    this material sane if something ever reads it before the emissive
    branch takes over.
    """

    _ambient_weight = 0.35
    _diffuse_weight = 0.55
    _specular_weight = 0.25

    @_check_types.do
    def set_color(self, color: _color.Color) -> None:
        """
        Recompute the shading terms, and glow in the same color.

        :param color: Base and emissive RGBA color of the material.
        :type color: :class:`~harness_designer.color.Color`
        """

        super().set_color(color)

        self.emissive = np.array(color.rgba_scalar, dtype=np.float32)
