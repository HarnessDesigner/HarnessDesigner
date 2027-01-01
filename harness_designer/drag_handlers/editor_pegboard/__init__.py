# © 2025-2026 Kevin G. Schlosser

"""
Common base of the Peg Board Editor drag handlers.

Peg board dragging never shows a move arrows gizmo and is never axis locked.
The camera is a locked top down orthographic projection (see
``gl.canvas_pegboard.camera.Camera.screen_to_world``), so a screen position maps
to a world X and Z position with no depth ambiguity, unlike the free orbit 3D
camera (see :mod:`~harness_designer.drag_handlers.editor_3d`).

The base also holds the older length budget clamp: never stretch an attached
wire or bundle segment past its remaining length, and never pull whatever is at
its other end along ("it will not pull the things that are at the other ends of
the wires and bundles"). The budgets come from the dragged object's own
:meth:`~harness_designer.objects.objectsvar.base_var.BaseVar.touching_budgets`
(see :mod:`harness_designer.objects.objects_pegboard.chain_edges`); this module
only has the clamp math, not what is attached or its budget. A second mechanism,
the rope pull solver in :mod:`~harness_designer.handlers.rope_pull_handler`,
exists alongside it and the handlers choose between them themselves.
"""

from typing import TYPE_CHECKING

import math

from ...geometry import point as _point
from .. import base as _base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_pegboard import canvas_window as _canvas_window
    from ... import objects as _objects


class DragHandlerPegboard(_base.DragHandlerBase):
    """
    Base of the peg board drags, with the length budget clamp.

    See the module docstring.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_objects.ObjectBase"):
        """
        Cache the length budgets of the edges touching the dragged object.

        They are read once, when the drag starts: reading them on every move would make
        the edge touching the dragged point chase its own tail.

        :param canvas: The peg board canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_pegboard.canvas_window.CanvasWindow`

        :param target: The object being dragged.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        super().__init__(canvas, target)

        # Cached once at drag-arm, never rebuilt per move -- recomputing
        # continuously would make the edge touching the very point being
        # dragged chase its own tail (see touching_budgets's own
        # docstring for why the budget is recomputed fresh on every
        # *call* to it, but that call itself only ever happens once here).
        self._touching = target.objpegboard.touching_budgets()

    @property
    @_check_types.do
    def behind(self) -> bool:
        """
        Whether the drag still has some of the mouse's way to go.

        :returns: ``True`` when calling the handler again with the same mouse position would take it further.
        :rtype: bool
        """

        return False

    @property
    @_check_types.do
    def runs_on_rope_thread(self) -> bool:
        """
        Whether this drag's mouse moves run on the rope pull thread.

        :returns: ``False``; the drags that pull say ``True``.
        :rtype: bool
        """

        return False

    @staticmethod
    @_check_types.do
    def _clamp_to_edge(cand_x: float, cand_z: float, neighbor_x: float,
                       neighbor_z: float, max_length_mm: float) -> tuple[float, float]:
        """
        Keep a candidate position within a length of a neighbour.

        Applied once per touching edge, independently; the edges are never solved
        together.

        :param cand_x: Candidate world X.
        :type cand_x: float

        :param cand_z: Candidate world Z.
        :type cand_z: float

        :param neighbor_x: World X of the other end of the edge.
        :type neighbor_x: float

        :param neighbor_z: World Z of the other end of the edge.
        :type neighbor_z: float

        :param max_length_mm: The most the distance to the neighbour may be.
        :type max_length_mm: float

        :returns: The candidate, pulled toward the neighbour if it was too far.
        :rtype: tuple[float, float]
        """

        dx = cand_x - neighbor_x
        dz = cand_z - neighbor_z
        dist = math.hypot(dx, dz)

        if dist <= max_length_mm or dist < 1e-9:
            return cand_x, cand_z

        scale = max_length_mm / dist
        return neighbor_x + dx * scale, neighbor_z + dz * scale

    @_check_types.do
    def _apply_local_clamp(self, cand_x: float, cand_z: float) -> tuple[float, float]:
        """
        Clamp a candidate position against every cached edge budget.

        The edges are applied one after the other, each to the result of the one before;
        the neighbours never move.

        :param cand_x: Candidate world X.
        :type cand_x: float

        :param cand_z: Candidate world Z.
        :type cand_z: float

        :returns: The clamped position.
        :rtype: tuple[float, float]
        """

        for neighbor_x, neighbor_z, max_length_mm in self._touching:
            cand_x, cand_z = self._clamp_to_edge(
                cand_x, cand_z, neighbor_x, neighbor_z, max_length_mm)

        return cand_x, cand_z
