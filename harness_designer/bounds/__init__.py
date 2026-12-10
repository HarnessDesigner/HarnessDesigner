# © 2025-2026 Kevin G. Schlosser

"""
Pooled bounding box and wire path storage, one set of pools per view.

Exports :class:`~harness_designer.bounds.manager.Manager`,
:class:`~harness_designer.bounds.manager.View`,
:class:`~harness_designer.bounds.aabb.AABB`,
:class:`~harness_designer.bounds.obb.OBB`,
:class:`~harness_designer.bounds.segment_pool.SegmentPool` and the slot tag
constants. Picking, frustum culling and wire routing read these pools
directly.
"""

from . import manager as _manager
from . import aabb as _aabb
from . import obb as _obb
from . import array_pool as _array_pool
from . import segment_pool as _segment_pool


Manager = _manager.Manager
View = _manager.View
AABB = _aabb.AABB
OBB = _obb.OBB
SegmentPool = _segment_pool.SegmentPool
TAG_NONE = _array_pool.TAG_NONE
TAG_OBSTACLE = _array_pool.TAG_OBSTACLE


del _manager
del _aabb
del _obb
del _array_pool
del _segment_pool

