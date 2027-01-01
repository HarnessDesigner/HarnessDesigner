# © 2025-2026 Kevin G. Schlosser

"""Segment-local drag for a Cable in the 3D editor: the wire's drag, for a cable.

A cable is dragged as a wire is (:class:`~harness_designer.drag_handlers.editor_3d.wire.Wire`, see its module and
:mod:`~harness_designer.handlers.wire_drag_base` for the rule): a click near a free end drags that end, a click between two
waypoints drags both, and a click on a cable with no waypoints and both ends free drags the whole cable. As with a wire, a
section between two waypoints dropped on a bundle end or a transition branch routes the cable into it. Two things differ:

* a cable never snaps. Its ends are always free (a terminal or splice is attached to a conductor's lead, after the cable is
  split), so the plan has no snap point: no snap probes are built and nothing is committed when the mouse is released;
* the conductors follow. A conductor's end point is a child of the cable's end, so an end that is not split carries them with
  it; for a split end the split points are laid on the new split plane and the leads' free ends that nothing is attached to move
  with the cable's end (:meth:`~harness_designer.objects.cable.Cable.follow_drag`). A lead with a terminal or splice on it
  stays where it is, as an attached wire end does.
"""

from typing import TYPE_CHECKING

import numpy as np

from ...handlers import wire_drag_base as _wire_drag_base
from ...handlers import wire_routing_drag as _wire_routing_drag
from . import wire as _wire
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...geometry import point as _point
    from ...gl.canvas_3d import canvas_window as _canvas_window
    from ...objects import cable as _cable_object
    from ...objects import project as _project


class Cable(_wire.Wire, _wire_routing_drag.WireRouteMixin):
    """
    Segment local drag of a cable in the 3D editor.

    See the module docstring.
    """

    _view = '3d'

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_cable_object.Cable",  # NOQA
                 plan: "_wire_drag_base.WireDragPlan"):
        """
        Arm the wire's drag, then find and highlight the bundles the cable fits.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas_window.CanvasWindow`

        :param target: The cable being dragged.
        :type target: :class:`~harness_designer.objects.cable.Cable`

        :param plan: What the click drags.
        :type plan: :class:`~harness_designer.handlers.wire_drag_base.WireDragPlan`
        """

        _wire.Wire.__init__(self, canvas, target, plan)
        self._arm_routing()

    @_check_types.do
    def delete(self) -> None:
        """
        Clear the target highlights, then end the drag.
        """

        self._disarm_routing()
        _wire.Wire.delete(self)

    @classmethod
    @_check_types.do
    def plan_wire_drag(cls, project: "_project.Project", wire_obj: "_cable_object.Cable",
                       mouse_pos: "_point.Point") -> "_wire_drag_base.WireDragPlan | None":
        """
        What a click on the cable's body drags: the wire's plan without the snap.

        A cable's ends are always free and it is never connected to a terminal or
        splice itself.

        :param project: The project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param wire_obj: The cable.
        :type wire_obj: :class:`~harness_designer.objects.cable.Cable`

        :param mouse_pos: Where the mouse went down.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: The plan, or ``None`` when nothing at the click can be dragged.
        :rtype: :class:`~harness_designer.handlers.wire_drag_base.WireDragPlan` | None
        """

        plan = super().plan_wire_drag(project, wire_obj, mouse_pos)

        if plan is not None:
            plan.snap_point = None

        return plan

    @_check_types.do
    def __call__(self, delta: "_point.Point", mouse_pos: "_point.Point") -> None:
        """
        Drag as the wire does, then let the cable's conductors follow the move.

        :param delta: Mouse movement since the last event, in screen pixels.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Current cursor position, in screen space.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        view = self.target.obj3d
        before_start = np.array(view.start_position.as_numpy, dtype=np.float64)
        before_stop = np.array(view.stop_position.as_numpy, dtype=np.float64)

        _wire.Wire.__call__(self, delta, mouse_pos)
        self._update_hover(mouse_pos)
        self._snap_to_hovered_bundle(mouse_pos)

        self.target.follow_drag('3d', before_start, before_stop)
