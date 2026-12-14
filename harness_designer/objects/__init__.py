# © 2025-2026 Kevin G. Schlosser

"""
Scene objects: one wrapper class per kind of harness part.

Only the common base class, :class:`~harness_designer.objects.object_base.ObjectBase`,
is exported here; each wrapper lives in its own module of this package.
"""

from . import object_base as _object_base


ObjectBase = _object_base.ObjectBase


del _object_base
