# © 2025-2026 Kevin G. Schlosser

"""
Mixins used by the 3D editor's view objects.

Exposes :class:`~harness_designer.objects.objects_3d.mixins.wire_type.WireTypeMixin`
as ``WireTypeMixin``.
"""

from . import wire_type as _wire_type


WireTypeMixin = _wire_type.WireTypeMixin


del _wire_type
