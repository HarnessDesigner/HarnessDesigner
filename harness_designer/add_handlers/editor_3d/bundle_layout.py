# © 2025-2026 Kevin G. Schlosser

"""Interactive bundle-waypoint placement for the 3D editor.

Ported from ``handlers.bundle_layout_handler.AddBundleLayoutHandler`` --
started only from the target bundle's own "Add Layout" context-menu
action (``objects_3d.bundle.BundleMenu.on_add_handle``), so unlike the
original handler's own project-wide ``_find_bundle`` snap, this session
is pinned to that one bundle for its whole life (there is no toolbar
mode for this, so there is no "which bundle" ambiguity to resolve via
picking). Endpoint-snap detection (dropping the new waypoint exactly on
the bundle's own true start/stop instead of an interior point) is
reused as-is via ``bundle.obj3d.get_closest_endpoint``.
"""

from typing import TYPE_CHECKING, Union as _Union

from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from .. import base as _base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_3d import canvas as _canvas
    from ... import objects as _objects
    from ...objects import bundle as _bundle


class BundleLayout(_base.AddHandlerBase):
    """
    Interactive placement of one waypoint on a bundle in the 3D editor.

    The session is pinned to the bundle whose "Add Layout" action started it, see
    the module docstring. The preview follows the mouse; a click places it.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas", target: "_objects.ObjectBase",
                 bundle: "_bundle.Bundle"):
        """
        Set up the session.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas.Canvas`

        :param target: The preview bundle layout.
        :type target: :class:`~harness_designer.objects.ObjectBase`

        :param bundle: The bundle the waypoint is added to.
        :type bundle: :class:`~harness_designer.objects.bundle.Bundle`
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

        :returns: ``True`` once finished.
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

        return self.target.obj3d.position

    @_check_types.do
    def __call__(self, last_pos: _point.Point, current_pos: _point.Point,
                 had_motion: bool, interaction_type: _interaction.MouseInteraction,
                 clicked_object: _Union["_objects.ObjectBase", None]) -> bool:
        """
        Handle one mouse event.

        Movement moves the preview, a left click without a drag places the waypoint
        and a cancel removes the preview.

        :param last_pos: Mouse position of the previous event.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Mouse position of this event.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse was dragged during this gesture.
        :type had_motion: bool

        :param interaction_type: Which mouse event happened.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse, not used.
        :type clicked_object: :class:`~harness_designer.objects.ObjectBase` | None

        :returns: ``True`` if the event was consumed.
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
        Move the preview sphere to where the mouse points.

        It goes onto the path as drawn (the rounded corners), so that it sits on the
        tube the user sees, or onto the end itself when the mouse is close enough to
        snap there. Where the waypoint really goes (the straight path) is decided on
        the click, see :meth:`_finalize`.

        :param mouse_pos: Mouse position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        raw_pos, is_at_endpoint = (
            self._bundle.obj3d.get_closest_endpoint(mouse_pos))

        if not is_at_endpoint:
            curve_pos = self._bundle.obj3d.get_closest_curve_point(mouse_pos)

            if curve_pos is not None:
                raw_pos = curve_pos

        if not isinstance(raw_pos, _point.Point):
            raw_pos = _point.Point(*raw_pos)

        pos = self.target.obj3d.position
        pos += raw_pos - pos

        self.target.obj3d.is_visible = True

    @_check_types.do
    def _finalize(self, mouse_pos: _point.Point) -> None:
        """
        Place the waypoint where the mouse is and end the session.

        At an end of the bundle the preview layout itself is joined to that end point.
        Anywhere else the preview is deleted and a layout is created on the straight
        path of the bundle.

        :param mouse_pos: Mouse position of the click.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        from ...handlers import bundle_layout_handler as _bundle_layout_handler

        # Set before the self.target.delete() below (the not-at-endpoint
        # branch), not after -- that delete tears down self.target.obj3d,
        # which finds its own _active_handler is still this same handler
        # and calls this object's delete() again, re-entrantly, while
        # we're still inside this call. That delete() only cancels
        # (deleting self.target a second time) when _finalized is still
        # False, so it has to already be True before the delete ever runs.
        self._finalized = True

        raw_pos, is_at_endpoint = (
            self._bundle.obj3d.get_closest_endpoint(mouse_pos))

        if is_at_endpoint:
            if raw_pos is self._bundle.obj3d.start_position:
                self._bundle.obj3d.start_position.attach(
                    self.target.obj3d.position)
            else:
                self._bundle.obj3d.stop_position.attach(
                    self.target.obj3d.position)

            self.target.db_obj.position3d_id = (
                self.target.obj3d.position.db_id[:-2])

            self.target.obj3d.end_preview()
            self.target.obj3d.is_visible = True
            self.mainframe.project.add_bundle_layout(self.target)
        else:
            # the waypoint goes on the straight path (the preview sphere rides on the drawn, rounded one)
            if not isinstance(raw_pos, _point.Point):
                raw_pos = _point.Point(*raw_pos)

            preview_position = _point.Point(*raw_pos.as_float)
            self.target.delete()

            self.target = _bundle_layout_handler._create_bundle_layout_on_bundle(  # NOQA
                self.mainframe.project, self._bundle, preview_position)

            self.target.obj3d.is_visible = True

    @_check_types.do
    def cancel(self) -> None:
        """
        Delete the preview layout.
        """

        if self.target is not None:
            self.target.delete()
            self.target = None

    @_check_types.do
    def delete(self) -> None:
        """
        End the session, cancelling it if it had not finished.
        """

        if not self._finalized:
            self._finalized = True
            self.cancel()
