# © 2025-2026 Kevin G. Schlosser

"""
Mixins shared by the object wrappers and views of the scene.

Only :class:`~harness_designer.objects.mixins.wire.WireTypeMixin` is
re-exported here; the other mixins are imported from their own modules.
"""

from . import wire as _wire


WireTypeMixin = _wire.WireTypeMixin


del _wire
