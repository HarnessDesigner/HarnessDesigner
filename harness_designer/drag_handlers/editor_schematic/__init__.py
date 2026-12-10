# © 2025-2026 Kevin G. Schlosser

"""Shared locked-plane mechanics for every 2D Schematic Editor drag
handler.

Like the peg board (:mod:`~harness_designer.drag_handlers.editor_pegboard`),
this view's camera is a locked top-down orthographic projection (see
``gl.canvas_schematic.camera.Camera.screen_to_world``), so a screen
position maps unambiguously to a world X/Z position -- no directional-
arrows gizmo, no axis lock. Unlike the peg board, schematic dragging is
never length-budget clamped (a schematic wire's path is entirely
auto-routed around whatever's connected to it, not a fixed-length
physical run -- see :mod:`~harness_designer.wire_routing.routing`/
``reroute``), so this base owns only the screen<->
world projection, nothing else.
"""

from typing import TYPE_CHECKING

from .. import base as _base
from ...geometry import point as _point
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_schematic import canvas_window as _canvas_window
    from ... import objects as _objects


class DragHandlerSchematic(_base.DragHandlerBase):
    """
    Base class of every schematic drag handler.

    Owns only the screen to world projection of the locked top-down view; see the
    module docstring.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_objects.ObjectBase"):
        """
        Remember the canvas and the object being dragged.

        :param canvas: The schematic canvas window the drag happens on.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas_window.CanvasWindow`

        :param target: The object being dragged.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        super().__init__(canvas, target)

    @_check_types.do
    def _world_xz(self, mouse_pos: _point.Point) -> _point.Point:
        """
        Return the locked top-down world position under a screen position.

        :param mouse_pos: Screen-space cursor position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: The world position under the cursor.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self.canvas.camera.screen_to_world(mouse_pos)
