# © 2025-2026 Kevin G. Schlosser

"""Fixed-wire service-loop placement for the 3D editor.

Ported from ``handlers.wire_service_loop_handler.AddWireServiceLoopHandler``
-- started only from a wire segment's own context menu, never a toolbar
tool, and the wire is fixed for the life of the session (no picking, no
re-snapping to a different wire mid-placement): the wire is cut live the
moment the session starts (see ``objects.objects_3d.wire_service_loop.
WireServiceLoop.start_add``'s own ``_split_wire_for_loop``), before this
class ever exists, so unlike Splice/Bundle/Transition there is no
placeholder-preview phase here at all -- the real, already-split preview
is the target from the start.
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np

from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...geometry import line as _line
from ...handlers import wire_topology as _wire_topology
from .. import base as _base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_3d import canvas as _canvas
    from ... import objects as _objects
    from ... import ui as _ui
    from ...objects import wire as _wire
    from ...objects import wire_layout as _wire_layout


class SplitState:
    """
    Record of how a wire was cut to make room for a service loop.

    Public attributes:

    * wire1: The piece AFTER the loop (from the loop's start point to the
             original stop).
    * wire2: The piece BEFORE the loop (from the original start to the loop's
             stop point).
    * layout1: Wire layout inserted at the loop's start point.
    * layout2: Wire layout inserted at the loop's stop point.
    * line: The straight wire segment that was clicked; the loop slides along
            it while it is being placed.
    """

    wire1: _Union["_wire.Wire", None] = None
    wire2: _Union["_wire.Wire", None] = None
    layout1: _Union["_wire_layout.WireLayout", None] = None
    layout2: _Union["_wire_layout.WireLayout", None] = None
    line: _line.Line | None = None


@_check_types.do
def wire_segments(wire: "_wire.Wire") -> list[tuple[np.ndarray, np.ndarray]]:
    """
    List the straight sub-segments of a wire's current 3D path.

    The path runs from the start point through every waypoint to the stop point.

    :param wire: The wire to read.
    :type wire:  :class:`~harness_designer.objects.wire.Wire`

    :returns: One ``(p1, p2)`` pair of x, y, z arrays per segment.
    :rtype: list[tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]]
    """

    points = [wire.obj3d.start_position.as_numpy]
    for waypoint in wire.db_obj.waypoints3d:
        points.append(waypoint.point.as_numpy)
    points.append(wire.obj3d.stop_position.as_numpy)

    return list(zip(points, points[1:]))


@_check_types.do
def split_wire_for_loop(
    mainframe: "_ui.MainFrame",
    wire: "_wire.Wire",
    start_point_id: bytes,
    stop_point_id: bytes,
    seg_idx: int
) -> SplitState:

    """
    Cut a wire around the gap a service loop will fill.

    The wire is split at both loop points, the piece in between is deleted and a
    wire layout is inserted at each cut. The clicked segment is remembered
    before anything is changed.

    :param mainframe: Application main frame.
    :type mainframe:  :class:`~harness_designer.ui.MainFrame`

    :param wire: The wire to cut.
    :type wire:  :class:`~harness_designer.objects.wire.Wire`

    :param start_point_id: Id of the 3D point row of the loop's start.
    :type start_point_id:  bytes

    :param stop_point_id: Id of the 3D point row of the loop's stop.
    :type stop_point_id:  bytes

    :param seg_idx: Index of the clicked segment, see :func:`wire_segments`.
    :type seg_idx:  int

    :returns: What is needed to place the loop or to undo the cut.
    :rtype: :class:`SplitState`
    """

    from ...objects import wire_layout as _wire_layout_facade

    project = mainframe.project
    ptables = project.ptables

    state = SplitState()
    seg_p1, seg_p2 = wire_segments(wire)[seg_idx]
    state.line = _line.Line(_point.Point(*seg_p1), _point.Point(*seg_p2))

    wire_b, wire_a = _wire_topology.split_wire_at_point(
        project, wire, start_point_id)

    wire_d, wire_c = _wire_topology.split_wire_at_point(
        project, wire_b, stop_point_id)

    if mainframe.get_selected() is wire_c:
        wire_c.set_selected(False)
    wire_c.delete()

    state.wire1, state.wire2 = wire_a, wire_d

    layout1_db = ptables.pjt_wire_layouts_table.insert(start_point_id)
    layout2_db = ptables.pjt_wire_layouts_table.insert(stop_point_id)
    state.layout1 = _wire_layout_facade.WireLayout(mainframe, layout1_db)
    state.layout2 = _wire_layout_facade.WireLayout(mainframe, layout2_db)
    project.add_wire_layout(state.layout1)
    project.add_wire_layout(state.layout2)

    return state


@_check_types.do
def restore_wire_from_split(
    mainframe: "_ui.MainFrame",
    state: SplitState
) -> None:

    """
    Reverse :func:`split_wire_for_loop`.

    The two wire layouts are deleted and the two remaining pieces are merged
    back into one wire.

    :param mainframe: Application main frame.
    :type mainframe:  :class:`~harness_designer.ui.MainFrame`

    :param state: The record returned by :func:`split_wire_for_loop`.
    :type state:  :class:`SplitState`
    """

    project = mainframe.project

    for layout_obj in (state.layout1, state.layout2):
        layout_obj.delete()

    # wire1 is the wire AFTER the loop (see split_wire_for_loop) and wire2 the one before
    # it, and merge_wires_in_place wants them in running order. It deletes the wire it
    # absorbs (wire1) itself; wire2 is the merged wire and stays.
    _wire_topology.merge_wires_in_place(project, state.wire2, state.wire1)


def closest_on_segment_to_ray(
    p1: np.ndarray, p2: np.ndarray, origin: np.ndarray, direction: np.ndarray, reach: float = 0.0
) -> tuple[np.ndarray, float] | tuple[None, None]:
    """
    Find the point of a wire segment that is nearest to the mouse ray.

    The mouse is a ray through the scene, not a point on the camera's focal
    plane: the wire is at its own depth, and the point of the focal plane under
    the mouse, projected onto the wire, can be far from where the wire is under
    the mouse (more so in perspective). The point of the wire nearest the ray is
    the one that is under the cursor. The result is also kept clear of the
    segment's ends by the loop's own extent.

    :param p1: First end of the segment.
    :type p1:  :class:`numpy.ndarray`

    :param p2: Second end of the segment.
    :type p2:  :class:`numpy.ndarray`

    :param origin: Origin of the mouse ray.
    :type origin:  :class:`numpy.ndarray`

    :param direction: Unit direction of the mouse ray.
    :type direction:  :class:`numpy.ndarray`

    :param reach: The signed distance, along the segment's direction, from the
                  loop's start point to its stop point (negative: the stop is
                  behind the start, toward *p1*). The loop is not a point: its
                  start is kept at least that far from the end the stop points
                  toward, so the whole loop stays on the segment (and out of
                  what the segment ends in, a housing for one).
    :type reach:  float

    :returns: ``(position, distance of position from p1)``, or ``(None, None)``
              for a segment of no length.
    :rtype: tuple[:class:`numpy.ndarray`, float] | tuple[None, None]
    """

    p1 = np.asarray(p1, dtype=np.float64)
    p2 = np.asarray(p2, dtype=np.float64)
    origin = np.asarray(origin, dtype=np.float64)
    direction = np.asarray(direction, dtype=np.float64)

    seg = p2 - p1
    length = float(np.linalg.norm(seg))
    if length < 0.001:
        return None, None

    d = seg / length
    w0 = p1 - origin
    b = float(np.dot(d, direction))
    dd = float(np.dot(d, w0))
    e = float(np.dot(direction, w0))
    denom = 1.0 - b * b

    # nearest point of the segment's line to the ray's line; a ray along the wire has no nearest point: the middle will do
    s = (b * e - dd) / denom if abs(denom) > 1e-9 else length / 2.0

    lo = max(0.0, -reach)
    hi = min(length, length - reach)
    if lo > hi:
        lo = hi = (lo + hi) / 2.0

    s = min(max(s, lo), hi)

    return p1 + d * s, s


class WireServiceLoop(_base.AddHandlerBase):
    """
    Placement session that slides a new service loop along a cut wire.

    The wire is already cut when the session starts, see the module docstring. A
    mouse move slides the loop along the clicked segment, a left click places it
    and a cancel event puts the wire back together.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas", target: "_objects.ObjectBase",
                 split_state: SplitState):
        """
        Bind the session to the preview loop and the record of the cut wire.

        :param canvas: 3D canvas the session runs on.
        :type canvas:  :class:`~harness_designer.gl.canvas_3d.canvas.Canvas`

        :param target: The preview wire service loop.
        :type target:  :class:`~harness_designer.objects.object_base.ObjectBase`

        :param split_state: Record returned by :func:`split_wire_for_loop`.
        :type split_state:  :class:`SplitState`
        """

        super().__init__(canvas, target)

        self.mainframe = canvas.mainframe
        self.camera = canvas.camera

        self._split_state = split_state
        self._finalized = False

    @property
    @_check_types.do
    def is_finished(self) -> bool:
        """
        Whether the session has been committed or cancelled.

        :returns: True once the session no longer accepts events.
        :rtype: bool
        """

        return self._finalized

    @property
    @_check_types.do
    def placement_position(self) -> _point.Point | None:
        """
        The position of the loop on its wire.

        :returns: The point, or ``None`` once there is no preview.
        :rtype: :class:`~harness_designer.geometry.point.Point` or None
        """

        if self.target is None:
            return None

        return self.target.obj3d.start_position

    @_check_types.do
    def __call__(self, last_pos: _point.Point, current_pos: _point.Point,
                 had_motion: bool, interaction_type: _interaction.MouseInteraction,
                 clicked_object: _Union["_objects.ObjectBase", None]) -> bool:
        """
        Handle one mouse event of the placement session.

        A move slides the preview, a left click without drag places the loop and a
        cancel event restores the wire.

        :param last_pos: Previous mouse position; not used.
        :type last_pos:  :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Current mouse position on the canvas.
        :type current_pos:  :class:`~harness_designer.geometry.point.Point`

        :param had_motion: True if the mouse was dragged since the button went down;
                           such a release does not place anything.
        :type had_motion:  bool

        :param interaction_type: The kind of mouse event.
        :type interaction_type:  :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse as picked by the canvas; not
                               used.
        :type clicked_object:  :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: True if the session consumed the event.
        :rtype: bool
        """

        if self._finalized:
            return False

        if interaction_type is _interaction.MouseInteraction.CANCEL:
            self._finalized = True
            self.cancel()
            return True

        if interaction_type is _interaction.MouseInteraction.MOVE:
            self.hover(current_pos)
            return True

        if (
            interaction_type is _interaction.MouseInteraction.LEFT_UP and
            not had_motion
        ):
            self._finalize(current_pos)
            return True

        return False

    @_check_types.do
    def _closest_point_on_line(
        self, line: _line.Line, mouse_pos: _point.Point
    ) -> tuple[_point.Point | None, _angle.Angle | None]:
        """
        Find where on the clicked segment the loop should be for a mouse position.

        The hover position is pinned to the saved segment instead of the (already
        split) wire's own end points: wire1's stop / wire2's start IS the loop's own
        live dragged point, so projecting against them directly would feed the drag
        position back into its own input every frame.

        :param line: The clicked segment as it was before the cut.
        :type line:  :class:`~harness_designer.geometry.line.Line`

        :param mouse_pos: Current mouse position on the canvas.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`

        :returns: ``(position, wire_angle)``, or ``(None, None)`` for a segment of no
                  length.
        :rtype: tuple[:class:`~harness_designer.geometry.point.Point` | None,
                :class:`~harness_designer.geometry.angle.Angle` | None]
        """

        p1 = line.p1.as_numpy.astype(np.float64)
        p2 = line.p2.as_numpy.astype(np.float64)
        direction = p2 - p1
        length = np.linalg.norm(direction)

        if length < 0.001:
            return None, None

        direction = direction / length
        wire_angle = _angle.Angle.from_direction(direction)

        # How far the loop's stop point lies from its start along the wire (it lies behind it): the start is kept that far from
        # the end of the segment the stop points toward.
        reach = 0.0
        if self.target is not None:
            start = self.target.obj3d.start_position.as_numpy.astype(np.float64)
            stop = self.target.obj3d.stop_position.as_numpy.astype(np.float64)
            reach = float(np.dot(stop - start, direction))

        origin, ray = self.camera.get_mouse_ray(mouse_pos)

        if origin is None:
            world_pos = self.camera.get_position_on_focal_plane(mouse_pos)
            return line.project_to_line(world_pos), wire_angle

        position, _distance = closest_on_segment_to_ray(p1, p2, origin, ray, reach)
        if position is None:
            return None, None

        return _point.Point(*[float(v) for v in position]), wire_angle

    @_check_types.do
    def _update_preview(self, position: _point.Point) -> None:
        """
        Move the preview loop's start point to a new position.

        :param position: Where the loop starts.
        :type position:  :class:`~harness_designer.geometry.point.Point`
        """

        if self.target is None:
            return

        start_p = self.target.obj3d.start_position
        start_p += position - start_p

    @_check_types.do
    def hover(self, mouse_pos: _point.Point) -> None:
        """
        Slide the preview loop along the wire to follow the mouse.

        :param mouse_pos: Current mouse position on the canvas.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        if self._split_state is None or self.target is None:
            return

        position, wire_angle = self._closest_point_on_line(
            self._split_state.line, mouse_pos)

        if position is None or wire_angle is None:
            return

        with self.mainframe.editor3d.context:
            self._update_preview(position)

    @_check_types.do
    def _finalize(self, mouse_pos: _point.Point) -> None:
        """
        Place the loop where the click is and add it to the project.

        If no position can be found the preview is torn down instead.

        :param mouse_pos: Mouse position of the click.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        if self._split_state is None or self.target is None:
            return

        state = self._split_state

        position, wire_angle = (
            self._closest_point_on_line(state.line, mouse_pos))

        if position is None or wire_angle is None:
            # Set before _teardown_preview(), not after -- it deletes
            # self.target, which finds its own _active_handler is still
            # this same handler and calls this object's delete() again,
            # re-entrantly, while we're still inside this call. That
            # delete() only tears down a second time when _finalized is
            # still False, so it has to already be True before the
            # teardown ever runs -- see editor_3d.bundle_layout.
            # BundleLayout._finalize's own comment for the full version.
            self._finalized = True
            self._teardown_preview()
            return

        with self.mainframe.editor3d.context:
            self._update_preview(position)
            self.target.obj3d.end_move_session()

        self.target.identify(None)
        self.mainframe.project.add_wire_service_loop(self.target)
        self.target = None
        self._split_state = None
        self._finalized = True

    @_check_types.do
    def _teardown_preview(self) -> None:
        """
        Rejoin the cut wire and delete the preview loop.

        The wires are put back together before the loop is deleted: the loop's own
        ``delete()`` merges the two wires it still has either side of it, and they
        have to be merged exactly once. After the restore the loop no longer has
        both, so its ``delete()`` leaves them be.
        """

        if self.target is not None:
            self.target.obj3d.end_move_session()

        # The wires are put back together BEFORE the loop is deleted: its own delete()
        # merges the two wires it still has either side of it, and they have to be
        # merged exactly once. Once this has merged them the loop no longer has both
        # (the wire it absorbed is gone from its siblings), so its delete() leaves them be.
        if self._split_state is not None:
            with self.mainframe.editor3d.context:
                restore_wire_from_split(self.mainframe, self._split_state)

            self._split_state = None

        if self.target is not None:
            self.target.delete()
            self.target = None

    @_check_types.do
    def cancel(self) -> None:
        """
        Abort the placement and restore the wire.
        """

        self._teardown_preview()

    @_check_types.do
    def delete(self) -> None:
        """
        Tear down the session, cancelling it first if it is still running.
        """

        if not self._finalized:
            self._finalized = True
            self.cancel()
