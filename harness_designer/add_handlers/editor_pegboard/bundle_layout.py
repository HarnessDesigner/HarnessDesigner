# © 2025-2026 Kevin G. Schlosser

"""Interactive bundle-waypoint placement for the pegboard editor.

Mirrors ``add_handlers.editor_pegboard.wire_layout`` -- see its own
module docstring for the full reasoning (context-menu-only entry
point). Started from the target bundle's own "Add Waypoint" context-
menu action (``objects_pegboard.bundle.BundleMenu.on_add_waypoint``),
pinned to that one bundle for the whole session.
"""

from typing import TYPE_CHECKING, Union as _Union

from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from .. import base as _base
from ... import check_types as _check_types
from . import wire_layout as _wire_layout_pegboard


if TYPE_CHECKING:
    from ...gl.canvas_pegboard import canvas as _canvas
    from ... import objects as _objects
    from ...objects import bundle as _bundle
    from ...objects import bundle_layout as _bundle_layout_facade
    from ...objects import project as _project


@_check_types.do
def create_bundle_layout_on_bundle_pegboard(
    project: "_project.Project",
    bundle: "_bundle.Bundle",
    position: _point.Point,
    insert_idx: int
) -> "_bundle_layout_facade.BundleLayout":

    """
    Insert a new peg-board waypoint into a bundle and mark it with a layout.

    This is the peg-board equivalent of
    ``handlers.bundle_layout_handler._create_bundle_layout_on_bundle``, against
    ``pjt_points_pegboard`` instead of ``pjt_points3d``. It mirrors
    :func:`~harness_designer.add_handlers.editor_pegboard.wire_layout.create_wire_layout_on_wire_pegboard`
    exactly, see that function for the rationale: a ``PJTBundleLayout`` row is
    exclusive to one view, so this never maps onto the bundle's 3D chord. The
    new row gets its own peg-board-only point, and its diameter is derived from
    the bundle it is attached to (see ``PJTBundleLayout.diameter``), so it is
    never passed in here.

    :param project: The open project.
    :type project:  :class:`~harness_designer.objects.project.Project`

    :param bundle: Bundle receiving the waypoint.
    :type bundle:  :class:`~harness_designer.objects.bundle.Bundle`

    :param position: Peg-board position of the waypoint; only x and z are used.
    :type position:  :class:`~harness_designer.geometry.point.Point`

    :param insert_idx: How many of the bundle's peg-board waypoints come before
                       the new one.
    :type insert_idx:  int

    :returns: The new layout object, already added to the project.
    :rtype: :class:`~harness_designer.objects.bundle_layout.BundleLayout`
    """

    # avoid a cycle at import time
    from ...objects import bundle_layout as _bundle_layout_facade  # NOQA

    ptables = project.ptables

    pos_db = ptables.pjt_points_pegboard_table.insert(
        float(position.x), 0.0, float(position.z))

    ptables.pjt_bundle_paths_table.add(
        bundle.db_obj.db_id, 'pegboard', insert_idx, pos_db.db_id)

    db_obj = ptables.pjt_bundle_layouts_table.insert(
        point_pegboard_id=pos_db.db_id)

    layout_obj = _bundle_layout_facade.BundleLayout(project.mainframe, db_obj)
    project.add_bundle_layout(layout_obj)

    bundle.objpegboard.refresh_waypoints()

    return layout_obj


class BundleLayout(_base.AddHandlerBase):
    """
    Placement session for one new peg-board waypoint on a given bundle.

    The preview marker follows the mouse along the bundle's peg-board path and a
    left click places the waypoint.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas", target: "_objects.ObjectBase",
                 bundle: "_bundle.Bundle"):
        """
        Bind the session to the preview marker and the bundle it belongs to.

        :param canvas: Peg-board canvas the session runs on.
        :type canvas:  :class:`~harness_designer.gl.canvas_pegboard.canvas.Canvas`

        :param target: The preview bundle layout object.
        :type target:  :class:`~harness_designer.objects.object_base.ObjectBase`

        :param bundle: The bundle that receives the waypoint.
        :type bundle:  :class:`~harness_designer.objects.bundle.Bundle`
        """

        super().__init__(canvas, target)

        self.mainframe = canvas.mainframe
        self.camera = canvas.camera
        self._bundle = bundle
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
        Move the preview marker to the nearest point of the bundle's path.

        :param mouse_pos: Current mouse position on the canvas.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        world_pos = self.camera.screen_to_world(mouse_pos)

        raw_pos, _is_at_endpoint, _endpoint = (
            _wire_layout_pegboard.closest_point_on_chain(
                self._bundle, world_pos.as_numpy))

        pos = self.target.objpegboard.position
        pos += _point.Point(*raw_pos.tolist()) - pos

        self.target.objpegboard.is_visible = True

    @_check_types.do
    def _finalize(self, mouse_pos: _point.Point) -> None:
        """
        Place the waypoint and end the session.

        At a bundle end the preview layout itself is kept and attached to that end
        point. Anywhere else the preview is replaced by a new waypoint and layout
        with their own peg-board point (see
        :func:`create_bundle_layout_on_bundle_pegboard`).

        :param mouse_pos: Mouse position of the click.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        # Set before the self.target.delete() below (the not-at-endpoint
        # branch), not after -- see editor_3d.bundle_layout.BundleLayout.
        # _finalize's own comment for why.
        self._finalized = True

        world_pos = self.camera.screen_to_world(mouse_pos)
        raw_pos, is_at_endpoint, endpoint = (
            _wire_layout_pegboard.closest_point_on_chain(
                self._bundle, world_pos.as_numpy))

        if is_at_endpoint:
            if endpoint == 'start':
                self._bundle.objpegboard.start_position.attach(
                    self.target.objpegboard.position)
            else:
                self._bundle.objpegboard.stop_position.attach(
                    self.target.objpegboard.position)

            self.target.db_obj.position_pegboard_id = (
                self.target.objpegboard.position.db_id[:-2])

            self.target.objpegboard.end_preview()
            self.target.objpegboard.is_visible = True
            self.mainframe.project.add_bundle_layout(self.target)
        else:
            # A new interior waypoint gets its own peg-board-only point
            # (see create_bundle_layout_on_bundle_pegboard's own
            # docstring -- "a layout gets added ... specific to the view
            # it was added in", explicit direction) -- never the
            # bundle's 3D chord the way an earlier version of this
            # branch mapped onto.
            insert_idx = _wire_layout_pegboard.segment_insertion_index(
                self._bundle, raw_pos)

            self.target.delete()

            new_obj = create_bundle_layout_on_bundle_pegboard(
                self.mainframe.project, self._bundle,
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
