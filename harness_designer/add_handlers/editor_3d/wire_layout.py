# © 2025-2026 Kevin G. Schlosser

"""Interactive wire-waypoint placement for the 3D editor.

Ported from ``handlers.wire_layout_handler.AddWireLayoutHandler`` --
started only from the target wire's own "Add Layout" context-menu
action (``objects_3d.wire.WireMenu.on_add_handle``), pinned to that one
wire for the whole session -- see
``add_handlers.editor_3d.bundle_layout``'s own module docstring for the
identical reasoning (no toolbar mode exists for this, so there's no
"which wire" ambiguity to resolve via picking).
"""

from typing import TYPE_CHECKING, Union as _Union

from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from .. import base as _base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_3d import canvas_window as _canvas_window
    from ... import objects as _objects
    from ...objects import wire as _wire


class WireLayout(_base.AddHandlerBase):
    """
    Placement session for one new waypoint on a given wire or cable.

    The preview sphere (*target*) follows the mouse along the wire's drawn path
    and a left click places the waypoint. See the module docstring for how a
    session is started.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_objects.ObjectBase",
                 wire: "_wire.Wire"):
        """
        Bind the session to the preview marker and the wire it belongs to.

        :param canvas: 3D canvas wrapper the session runs on.
        :type canvas:  :class:`~harness_designer.gl.canvas_3d.canvas_window.CanvasWindow`

        :param target: The preview wire layout object.
        :type target:  :class:`~harness_designer.objects.object_base.ObjectBase`

        :param wire: The wire or cable that receives the waypoint.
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

        return self.target.obj3d.position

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
        Move the preview sphere to where the mouse points.

        The sphere goes onto the path AS DRAWN (the rounded corners), so it sits on
        the tube the user sees, or onto the wire end itself when the mouse is close
        enough to snap there. Where the waypoint will really go (the straight path)
        is decided on the click, see :meth:`_finalize`.

        :param mouse_pos: Current mouse position on the canvas.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        raw_pos, is_at_endpoint = self._closest_endpoint(mouse_pos)

        if not is_at_endpoint:
            curve_pos = self._wire.obj3d.get_closest_curve_point(mouse_pos)

            if curve_pos is not None:
                raw_pos = curve_pos

        if not isinstance(raw_pos, _point.Point):
            raw_pos = _point.Point(*raw_pos)

        pos = self.target.obj3d.position
        pos += raw_pos - pos

        self.target.obj3d.is_visible = True

    @_check_types.do
    def _closest_endpoint(self, mouse_pos: _point.Point) -> tuple:
        """
        Ask the wire for the point under the mouse and whether it is a wire end.

        This is ``get_closest_endpoint`` of the wire. A cable's ends are free and
        take no layout, so for a cable the mouse is never reported as being at an
        end point; its closest point on the route is all there is.

        :param mouse_pos: Current mouse position on the canvas.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`

        :returns: ``(position, is_at_endpoint)``. When *is_at_endpoint* is True the
                  position is the wire's own live start or stop point.
        :rtype: tuple[:class:`~harness_designer.geometry.point.Point`, bool]
        """

        raw_pos, is_at_endpoint = self._wire.obj3d.get_closest_endpoint(mouse_pos)

        if self._wire.is_cable:
            return raw_pos, False

        return raw_pos, is_at_endpoint

    @_check_types.do
    def _finalize_cable(self, mouse_pos: _point.Point) -> None:
        """
        Add the waypoint to a cable's route where the click is.

        The preview sphere is only a marker: it is deleted, and the cable draws its
        own rounded corner at the new point.

        :param mouse_pos: Mouse position of the click.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        position, _angle, insert_idx = self._wire.obj3d.get_closest_point(mouse_pos)

        self.target.delete()
        self.target = None

        if position is not None:
            self._wire.obj3d.add_waypoint(position, insert_idx)

    @_check_types.do
    def _finalize(self, mouse_pos: _point.Point) -> None:
        """
        Place the waypoint and end the session.

        At a wire end the preview layout itself is kept and attached to that end
        point. Anywhere else the preview is replaced by a new waypoint and layout on
        the straight path. A cable is handled by :meth:`_finalize_cable`.

        :param mouse_pos: Mouse position of the click.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        from ...handlers import wire_layout_handler as _wire_layout_handler

        # Set before the self.target.delete() below (the not-at-endpoint
        # branch), not after -- see editor_3d.bundle_layout.BundleLayout.
        # _finalize's own comment for why.
        self._finalized = True

        if self._wire.is_cable:
            self._finalize_cable(mouse_pos)
            return

        raw_pos, is_at_endpoint = (
            self._wire.obj3d.get_closest_endpoint(mouse_pos))

        if is_at_endpoint:
            if raw_pos is self._wire.obj3d.start_position:
                self._wire.obj3d.start_position.attach(
                    self.target.obj3d.position)
            else:
                self._wire.obj3d.stop_position.attach(
                    self.target.obj3d.position)

            self.target.db_obj.position3d_id = (
                self.target.obj3d.position.db_id[:-2])

            self.target.obj3d.end_preview()
            self.target.obj3d.is_visible = True
            self.mainframe.project.add_wire_layout(self.target)
        else:
            # the waypoint goes on the straight path (the preview sphere rides on the drawn, rounded one)
            if not isinstance(raw_pos, _point.Point):
                raw_pos = _point.Point(*raw_pos)

            preview_position = _point.Point(*raw_pos.as_float)

            self.target.delete()

            self.target = _wire_layout_handler._create_wire_layout_on_wire(  # NOQA
                self.mainframe.project, self._wire, preview_position)

            self.target.obj3d.is_visible = True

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
