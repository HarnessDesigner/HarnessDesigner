# © 2025-2026 Kevin G. Schlosser

"""
Owner of the bounding box and segment pools of the three views.
"""

from . import aabb as _aabb
from . import obb as _obb
from . import segment_pool as _segment_pool
from .. import check_types as _check_types


class View:
    """
    The pools of one editor view.
    """

    @_check_types.do
    def __init__(self):
        """
        Create the AABB, OBB and segment pools of the view.
        """

        self._aabb = _aabb.AABB()
        self._obb = _obb.OBB()
        self._segments = _segment_pool.SegmentPool()

    @_check_types.do
    def reset(self) -> None:
        """
        Empty every pool of this view, in place.
        """

        self._aabb.reset()
        self._obb.reset()
        self._segments.reset()

    @property
    @_check_types.do
    def aabb(self) -> _aabb.AABB:
        """
        Axis-aligned box pool of this view.

        :returns: The pool.
        :rtype: :class:`~harness_designer.bounds.aabb.AABB`
        """

        return self._aabb

    @property
    @_check_types.do
    def obb(self) -> _obb.OBB:
        """
        Oriented box pool of this view.

        :returns: The pool.
        :rtype: :class:`~harness_designer.bounds.obb.OBB`
        """

        return self._obb

    @property
    @_check_types.do
    def segments(self) -> _segment_pool.SegmentPool:
        """
        Wire path segment pool of this view.

        :returns: The pool.
        :rtype: :class:`~harness_designer.bounds.segment_pool.SegmentPool`
        """

        return self._segments


class Manager:
    """
    Holder of one :class:`View` for each of the three editors.
    """

    @_check_types.do
    def __init__(self):
        """
        Create the 3D, schematic and peg-board views.
        """

        self._editor_3d = View()
        self._editor_schematic = View()
        self._editor_pegboard = View()

    @_check_types.do
    def reset(self) -> None:
        """
        Empty every view's pools, in place.

        The :class:`View` objects (and the pools inside them) are what canvases and
        objects hold references to, so they must stay the same objects. Called when
        a project unloads.
        """

        self._editor_3d.reset()
        self._editor_schematic.reset()
        self._editor_pegboard.reset()

    @property
    @_check_types.do
    def editor_3d(self) -> View:
        """
        Pools of the 3D editor.

        :returns: The view.
        :rtype: :class:`View`
        """

        return self._editor_3d

    @property
    @_check_types.do
    def editor_schematic(self) -> View:
        """
        Pools of the schematic editor.

        :returns: The view.
        :rtype: :class:`View`
        """

        return self._editor_schematic

    @property
    @_check_types.do
    def editor_pegboard(self) -> View:
        """
        Pools of the peg-board editor.

        :returns: The view.
        :rtype: :class:`View`
        """

        return self._editor_pegboard
