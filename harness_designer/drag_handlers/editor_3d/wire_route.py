# © 2025-2026 Kevin G. Schlosser

"""
Wire into skeleton drag and drop for the 3D editor.

``BUNDLE_PLACEMENT.md`` section 12. Thin per view glue around
:class:`~harness_designer.handlers.wire_routing_drag.WireRouteMixin`, just as
:mod:`.wire` is a thin shell around
:class:`~harness_designer.handlers.wire_drag_base.WireDragMixin`: the
eligibility scan, two tier highlight and drop tracking live there once, shared
with :mod:`~harness_designer.drag_handlers.editor_pegboard.wire_route`.

:class:`WireRoute` subclasses this view's ordinary :class:`.wire.Wire` rather
than ``DragHandler3D`` and ``WireDragMixin``, so the bend drag behaviour
(segment planning, axis locked move, snap probes for a true end) is inherited
unchanged. Layered on top are only the eligibility scan (on arm), the hover
highlight (on every move) and tracking which eligible target is under the cursor
at release (``drop_hit``). By section 12's rule this is the same gesture as an
ordinary bend, classified by what is under the cursor when it is dropped.

The caller chooses between :class:`.wire.Wire` and :class:`WireRoute` for a
click, in ``objects.objects_3d.wire.Wire.handle_interaction``.
"""

from typing import TYPE_CHECKING

from ...geometry import point as _point
from ...handlers import wire_drag_base as _wire_drag_base
from ...handlers import wire_routing_drag as _wire_routing_drag
from ... import check_types as _check_types
from . import wire as _wire


if TYPE_CHECKING:
    from ...gl.canvas_3d import canvas_window as _canvas_window
    from ...objects import wire as _wire_object


class WireRoute(_wire.Wire, _wire_routing_drag.WireRouteMixin):
    """
    3D wire drag that can also drop the wire into a bundle or transition.

    See the module docstring.
    """

    _view = '3d'

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_wire_object.Wire",
                 plan: _wire_drag_base.WireDragPlan):
        """
        Arm the ordinary wire drag, then find and highlight the eligible targets.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas_window.CanvasWindow`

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
        Clear the target highlights, then end the wire drag.
        """

        self._disarm_routing()
        _wire.Wire.delete(self)

    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:
        """
        Drag the wire, update the hovered target and snap onto a hovered bundle.

        :param delta: Mouse movement since the last event, in screen pixels.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Current cursor position, in screen space.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        _wire.Wire.__call__(self, delta, mouse_pos)
        self._update_hover(mouse_pos)
        self._snap_to_hovered_bundle(mouse_pos)
