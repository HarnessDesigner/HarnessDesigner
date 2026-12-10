# © 2025-2026 Kevin G. Schlosser

"""Wire-into-skeleton drag-and-drop for the peg-board editor --
BUNDLE_PLACEMENT.md section 12. Peg-board mirror of
:mod:`~harness_designer.drag_handlers.editor_3d.wire_route` -- see that
module's own docstring for the full rationale; the only difference here
is subclassing this view's own :class:`.wire.Wire` instead of the 3D
one, exactly mirroring how :mod:`.wire` itself only differs from its 3D
counterpart in accessors plus the Y-axis hard-lock, both already
inherited unchanged from that class.
"""

from typing import TYPE_CHECKING

from ...geometry import point as _point
from ...handlers import wire_drag_base as _wire_drag_base
from ...handlers import wire_routing_drag as _wire_routing_drag
from ... import check_types as _check_types
from . import wire as _wire


if TYPE_CHECKING:
    from ...gl.canvas_pegboard import canvas_window as _canvas_window
    from ...objects import wire as _wire_object


class WireRoute(_wire.Wire, _wire_routing_drag.WireRouteMixin):
    """
    Peg-board drag of a wire that can also route it into a bundle skeleton.

    Adds :class:`~harness_designer.handlers.wire_routing_drag.WireRouteMixin` to the
    peg-board :class:`~harness_designer.drag_handlers.editor_pegboard.wire.Wire`
    drag. See the module docstring.
    """

    _view = 'pegboard'

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_wire_object.Wire",
                 plan: _wire_drag_base.WireDragPlan):
        """
        Arm the wire drag and then the routing behaviour.

        :param canvas: The peg-board canvas window the drag happens on.
        :type canvas: :class:`~harness_designer.gl.canvas_pegboard.canvas_window.CanvasWindow`

        :param target: The wire being dragged.
        :type target: :class:`~harness_designer.objects.wire.Wire`

        :param plan: What the click drags.
        :type plan: :class:`~harness_designer.handlers.wire_drag_base.WireDragPlan`
        """

        _wire.Wire.__init__(self, canvas, target, plan)
        self._arm_routing()

    @_check_types.do
    def delete(self) -> None:
        """
        Disarm the routing behaviour and then end the wire drag.
        """

        self._disarm_routing()
        _wire.Wire.delete(self)

    @_check_types.do
    def __call__(self, delta: "_point.Point", mouse_pos: "_point.Point") -> None:
        """
        Move the wire and update which routing target the cursor is over.

        :param delta: The screen-space mouse movement for this event.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: The current screen-space cursor position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        _wire.Wire.__call__(self, delta, mouse_pos)
        self._update_hover(mouse_pos)
