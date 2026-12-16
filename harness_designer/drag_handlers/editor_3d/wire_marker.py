# © 2025-2026 Kevin G. Schlosser

"""
Wire marker drag for the 3D editor.

A wire marker can only be moved along the wire it was added to. The object
itself enforces that (``objects.objects_3d.wire_marker.WireMarker.
_update_position``, bound to the marker's live position): any position change is
projected back onto the wire's current line and kept clear of both ends by the
marker's buffer. The handler therefore locks no axis; it moves the marker along
the wire so that it stays under the pointer, and falls back to the plain 3D
screen delta when that cannot be worked out.

Unlike most 3D drags the gizmo is not the axis aligned
:class:`~harness_designer.drag_handlers.move_arrows.MoveArrows` but
:class:`~harness_designer.drag_handlers.wire_marker_arrow.WireMarkerArrow`,
turned to lie along the wire, since "which axis is locked" has no meaning for a
drag that is always held to one arbitrary line.
"""

from typing import TYPE_CHECKING

import numpy as np

from .. import wire_marker_arrow as _wire_marker_arrow
from ...geometry import point as _point
from .. import editor_3d as _editor_3d
from ... import debug as _debug
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_3d import canvas as _canvas
    from ... import objects as _objects


class WireMarker(_editor_3d.DragHandler3D):
    """
    Drag of a wire marker along its wire.

    See the module docstring.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas", target: "_objects.ObjectBase"):
        """
        Take the wire's direction, build the arrows and open a write gesture.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas.Canvas`

        :param target: The wire marker being dragged.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        super().__init__(canvas, target)

        self.last_pos = target.obj3d.position.copy()

        wire = target.db_obj.wire
        direction = (np.asarray(wire.stop_position3d.as_float, dtype=np.float32)
                     - np.asarray(wire.start_position3d.as_float, dtype=np.float32))

        # The wire's direction as a unit vector (all zeros for a wire of no length): the line
        # the marker is dragged along.
        self._direction = direction.astype(np.float64)
        length = float(np.linalg.norm(self._direction))
        if length > 1e-9:
            self._direction /= length

        self._arrows = _wire_marker_arrow.WireMarkerArrow(
            target.obj3d.position, direction, canvas.mainframe, target.obj3d.aabb)

        # Open the move gesture for this drag's whole lifetime -- see
        # drag_handlers.editor_pegboard.generic.Generic.__init__ for the
        # same hook and WRITE_DESIGN.md section 4.12. Closed in delete()
        # below. Without this, every position write this drag makes
        # hits the database immediately and individually on every frame
        # instead of deferring into the gesture's own batched flush --
        # confirmed live, 2026-10-12: this class never opened a gesture
        # at all.
        canvas.mainframe.project.begin_gesture()

    @_check_types.do
    def delete(self) -> None:
        """
        Remove the arrows and close the write gesture.
        """

        try:
            self._arrows.delete()
            super().delete()
        finally:
            # Close the gesture opened in __init__ -- see that method's
            # comment. Must run even if the teardown above raises, or
            # the gesture would silently stay open and defer every later
            # write app-wide until something else closes it.
            self.canvas.mainframe.project.end_gesture()

    @property
    @_check_types.do
    def placement_position(self) -> _point.Point | None:
        """
        The position of the dragged object.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point` or None
        """

        return self.target.obj3d.position

    @_debug.logfunc
    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:
        """
        Move the marker along the wire, following the pointer.

        :param delta: Mouse movement since the last event, in screen pixels.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Current cursor position, in screen space.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        self.cursor = mouse_pos

        position = self.target.obj3d.position

        # Follow the pointer along the wire (keeping the offset it was grabbed with) rather
        # than adding up screen deltas, which drift away from the pointer wherever the wire
        # does not run across the screen.
        distance = self._line_latched_distance(position, self._direction, delta)
        if distance is None:
            delta3d = self._delta3d(position, self.last_pos, delta)
        else:
            delta3d = _point.Point(*(self._direction * distance))

        position += delta3d
        self.last_pos = position.copy()
