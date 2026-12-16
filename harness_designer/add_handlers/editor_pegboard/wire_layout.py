# © 2025-2026 Kevin G. Schlosser

"""Interactive wire-waypoint placement for the pegboard editor.

Mirrors ``add_handlers.editor_3d.wire_layout`` -- started from the
target wire's own "Add Waypoint" context-menu action
(``objects_pegboard.wire.WireMenu.on_add_waypoint``), pinned to that
one wire for the whole session. Plain left-click-drag on a wire's own
rendered strand already does segment-dragging (see
``objects_pegboard.wire.Wire.handle_interaction``), so unlike the 3D/
schematic editors this session is reached only through the context
menu, never a bare click -- see ``ui.mainframe._on_obj_right_click_
pegboard``.
"""

from typing import TYPE_CHECKING, Union as _Union

import math
import numpy as np

from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from .. import base as _base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_pegboard import canvas as _canvas
    from ... import objects as _objects
    from ...objects import bundle as _bundle
    from ...objects import project as _project
    from ...objects import wire as _wire
    from ...objects import wire_layout as _wire_layout_facade


_SNAP_THRESHOLD_MM = 5.0


@_check_types.do
def closest_point_on_chain(
    wire_or_bundle: _Union["_wire.Wire", "_bundle.Bundle"],
    world_pos: np.ndarray
) -> tuple[np.ndarray, bool, str | None]:

    """
    Find the point of a peg-board path that is closest to a world position.

    The path is that of ``objpegboard._segments()``. A result within
    ``_SNAP_THRESHOLD_MM`` of an end of the path is snapped to that end. The
    return value has the same shape as that of
    ``WireTypeMixin.get_closest_endpoint`` in the 3D view, plus the end's name.

    :param wire_or_bundle: Wire or bundle whose peg-board path is searched.
    :type wire_or_bundle:  :class:`~harness_designer.objects.wire.Wire` | :class:`~harness_designer.objects.bundle.Bundle`

    :param world_pos: World position as an x, y, z array.
    :type world_pos:  :class:`numpy.ndarray`

    :returns: ``(position, is_at_endpoint, endpoint)`` where *endpoint* is
              ``'start'``, ``'stop'`` or None.
    :rtype: tuple[:class:`numpy.ndarray`, bool, str | None]
    """

    objpegboard = wire_or_bundle.objpegboard
    segments = objpegboard._segments()  # NOQA

    best_point = None
    best_dist = math.inf

    for p1, p2 in segments:
        seg = p2 - p1
        seg_len_sq = float(np.dot(seg, seg))
        if seg_len_sq < 1e-12:
            continue

        t = max(0.0, min(1.0, float(np.dot(world_pos - p1, seg)) / seg_len_sq))
        candidate = p1 + t * seg
        dist = float(np.sum((world_pos - candidate) ** 2))

        if dist < best_dist:
            best_dist = dist
            best_point = candidate

    if best_point is None:
        best_point = objpegboard.start_position.as_numpy

    p1 = objpegboard.start_position.as_numpy
    p2 = objpegboard.stop_position.as_numpy

    if float(np.linalg.norm(best_point - p1)) < _SNAP_THRESHOLD_MM:
        return p1, True, 'start'

    if float(np.linalg.norm(best_point - p2)) < _SNAP_THRESHOLD_MM:
        return p2, True, 'stop'

    return best_point, False, None


@_check_types.do
def segment_insertion_index(
    wire_or_bundle: _Union["_wire.Wire", "_bundle.Bundle"],
    world_pos: np.ndarray
) -> int:

    """
    Find which segment of a peg-board path a world position is closest to.

    The index equals the number of existing peg-board waypoints that come before
    a new one inserted there. This is the peg-board equivalent of
    ``handlers.wire_layout_handler._find_insertion_index``, which walks the 3D
    path; the peg board has its own independent waypoint set (see
    ``PJTWire.waypoints_pegboard``), so the index has to come from this view's
    own geometry.

    :param wire_or_bundle: Wire or bundle whose peg-board path is searched.
    :type wire_or_bundle:  :class:`~harness_designer.objects.wire.Wire` | :class:`~harness_designer.objects.bundle.Bundle`

    :param world_pos: World position as an x, y, z array.
    :type world_pos:  :class:`numpy.ndarray`

    :returns: Zero-based index of the closest segment.
    :rtype: int
    """

    objpegboard = wire_or_bundle.objpegboard
    segments = objpegboard._segments()  # NOQA

    best_idx = 0
    best_dist = math.inf

    for i, (p1, p2) in enumerate(segments):
        seg = p2 - p1
        seg_len_sq = float(np.dot(seg, seg))
        if seg_len_sq < 1e-12:
            continue

        t = max(0.0, min(1.0, float(np.dot(world_pos - p1, seg)) / seg_len_sq))
        closest = p1 + t * seg
        dist = float(np.sum((world_pos - closest) ** 2))

        if dist < best_dist:
            best_dist = dist
            best_idx = i

    return best_idx


@_check_types.do
def create_wire_layout_on_wire_pegboard(
    project: "_project.Project",
    wire: "_wire.Wire",
    position: _point.Point,
    insert_idx: int
) -> "_wire_layout_facade.WireLayout":

    """
    Insert a new peg-board waypoint into a wire and mark it with a layout.

    This is the peg-board equivalent of
    ``handlers.wire_layout_handler._create_wire_layout_on_wire``, against
    ``pjt_points_pegboard`` instead of ``pjt_points3d``.

    A ``PJTWireLayout`` row is exclusive to exactly one view and a layout is
    added specific to the view it was added in (explicit direction), so this
    never reuses or maps onto the wire's 3D chord. The new row gets its own
    peg-board-only point, with no 3D or schematic counterpart at all.

    :param project: The open project.
    :type project:  :class:`~harness_designer.objects.project.Project`

    :param wire: Wire receiving the waypoint.
    :type wire:  :class:`~harness_designer.objects.wire.Wire`

    :param position: Peg-board position of the waypoint; only x and z are used.
    :type position:  :class:`~harness_designer.geometry.point.Point`

    :param insert_idx: How many of the wire's peg-board waypoints come before
                       the new one.
    :type insert_idx:  int

    :returns: The new layout object, already added to the project.
    :rtype: :class:`~harness_designer.objects.wire_layout.WireLayout`
    """

    # avoid a cycle at import time
    from ...objects import wire_layout as _wire_layout_facade  # NOQA

    ptables = project.ptables

    pos_db = ptables.pjt_points_pegboard_table.insert(
        float(position.x), 0.0, float(position.z))

    ptables.pjt_wire_paths_table.add(
        wire.db_obj.db_id, 'pegboard', insert_idx, pos_db.db_id)

    db_obj = ptables.pjt_wire_layouts_table.insert(
        point_pegboard_id=pos_db.db_id)

    layout_obj = _wire_layout_facade.WireLayout(project.mainframe, db_obj)
    project.add_wire_layout(layout_obj)

    wire.objpegboard.refresh_waypoints()

    return layout_obj


class WireLayout(_base.AddHandlerBase):
    """
    Placement session for one new peg-board waypoint on a given wire.

    The preview marker follows the mouse along the wire's peg-board path and a
    left click places the waypoint.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas", target: "_objects.ObjectBase",
                 wire: "_wire.Wire"):
        """
        Bind the session to the preview marker and the wire it belongs to.

        :param canvas: Peg-board canvas the session runs on.
        :type canvas:  :class:`~harness_designer.gl.canvas_pegboard.canvas.Canvas`

        :param target: The preview wire layout object.
        :type target:  :class:`~harness_designer.objects.object_base.ObjectBase`

        :param wire: The wire that receives the waypoint.
        :type wire:  :class:`~harness_designer.objects.wire.Wire`
        """

        super().__init__(canvas, target)

        self.mainframe = canvas.mainframe
        self.camera = canvas.camera
        self._wire = wire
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
        The position of the object being placed, the snap location while snapped.

        :returns: The point, bound to the preview object.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self.target.objpegboard.position

    @_check_types.do
    def __call__(self, last_pos: _point.Point, current_pos: _point.Point,
                 had_motion: bool, interaction_type: _interaction.MouseInteraction,
                 clicked_object: _Union["_objects.ObjectBase", None]) -> bool:
        """
        Handle one mouse event of the placement session.

        A move updates the preview, a left click without drag places the waypoint
        and a cancel event removes the preview.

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
    def hover(self, mouse_pos: _point.Point) -> None:
        """
        Move the preview marker to the nearest point of the wire's path.

        :param mouse_pos: Current mouse position on the canvas.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        world_pos = self.camera.screen_to_world(mouse_pos)

        raw_pos, _is_at_endpoint, _endpoint = closest_point_on_chain(
            self._wire, world_pos.as_numpy)

        pos = self.target.objpegboard.position
        pos += _point.Point(*raw_pos.tolist()) - pos

        self.target.objpegboard.is_visible = True

    @_check_types.do
    def _finalize(self, mouse_pos: _point.Point) -> None:
        """
        Place the waypoint and end the session.

        At a wire end the preview layout itself is kept and attached to that end
        point. Anywhere else the preview is replaced by a new waypoint and layout
        with their own peg-board point (see
        :func:`create_wire_layout_on_wire_pegboard`).

        :param mouse_pos: Mouse position of the click.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        # Set before the self.target.delete() below (the not-at-endpoint
        # branch), not after -- see editor_3d.bundle_layout.BundleLayout.
        # _finalize's own comment for why.
        self._finalized = True

        world_pos = self.camera.screen_to_world(mouse_pos)
        raw_pos, is_at_endpoint, endpoint = closest_point_on_chain(
            self._wire, world_pos.as_numpy)

        if is_at_endpoint:
            if endpoint == 'start':
                self._wire.objpegboard.start_position.attach(
                    self.target.objpegboard.position)
            else:
                self._wire.objpegboard.stop_position.attach(
                    self.target.objpegboard.position)

            self.target.db_obj.position_pegboard_id = (
                self.target.objpegboard.position.db_id[:-2])

            self.target.objpegboard.end_preview()
            self.target.objpegboard.is_visible = True
            self.mainframe.project.add_wire_layout(self.target)
        else:
            # A new interior waypoint gets its own peg-board-only point
            # (see create_wire_layout_on_wire_pegboard's own docstring --
            # "a layout gets added ... specific to the view it was added
            # in", explicit direction) -- never the wire's 3D chord the
            # way an earlier version of this branch mapped onto.
            insert_idx = segment_insertion_index(self._wire, raw_pos)

            self.target.delete()

            new_obj = create_wire_layout_on_wire_pegboard(
                self.mainframe.project, self._wire,
                _point.Point(*raw_pos.tolist()), insert_idx)

            new_obj.objpegboard.is_visible = True

            self.target = new_obj

    @_check_types.do
    def cancel(self) -> None:
        """
        Delete the preview marker.
        """

        if self.target is not None:
            self.target.delete()
            self.target = None

    @_check_types.do
    def delete(self) -> None:
        """
        Tear down the session, cancelling it first if it is still running.
        """

        if not self._finalized:
            self._finalized = True
            self.cancel()
