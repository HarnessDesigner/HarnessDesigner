# © 2025-2026 Kevin G. Schlosser

"""
Single-click housing placement for the 3D editor.

Ported from ``handlers.housing_handler.AddHousingHandler`` -- a housing
floats freely (no attach targets, no snapping, unlike a wire), so this
is the simplest possible add session: every move just follows the
cursor across the camera's focal plane, and the first (non-drag) click
locks it in.
"""

from typing import TYPE_CHECKING, Union as _Union

from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from .. import base as _base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_3d import canvas_window as _canvas_window
    from ... import objects as _objects


class Housing(_base.AddHandlerBase):
    """
    Single-click housing placement, see the module docstring.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow",
                 target: "_objects.ObjectBase"):
        """
        Set up the session.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas_window.CanvasWindow`

        :param target: The housing being placed.
        :type target: :class:`~harness_designer.objects.ObjectBase`
        """

        super().__init__(canvas, target)

        self.mainframe = canvas.mainframe
        self.camera = canvas.camera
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
    def __call__(self, last_pos: _point.Point | None, current_pos: _point.Point,
                 had_motion: bool, interaction_type: _interaction.MouseInteraction,
                 clicked_object: _Union["_objects.ObjectBase", None]) -> bool:
        """
        Handle one mouse event.

        Movement makes the housing follow the mouse; a left click without a drag
        adds it to the project, places it on the peg board and creates its cavities;
        a cancel removes it.

        :param last_pos: Mouse position of the previous event.
        :type last_pos: :class:`~harness_designer.geometry.point.Point` | None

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
            self._follow(current_pos)
            return True

        if (
            interaction_type is _interaction.MouseInteraction.LEFT_UP and
            not had_motion
        ):
            self._follow(current_pos)

            self.mainframe.project.add_housing(self.target)

            # This housing's own peg-board position must be finalized
            # BEFORE update_cavities() runs -- update_cavities() creates
            # every cavity row via PJTCavitiesTable.insert(), which reads
            # this housing's CURRENT position_pegboard to compute each
            # cavity's own peg-board position at creation time. Doing it
            # in the other order (as this used to) meant every cavity was
            # created against the housing's stale pre-placement peg-board
            # position instead of its real, just-finalized one --
            # confirmed 2026-09-07 (Kevin).
            pos = self.target.obj3d.position.copy()
            pos.y = 0.0

            peg_pos = self.target.objpegboard.position
            peg_pos += pos

            self.target.db_obj.update_cavities()  # NOQA
            self.target.obj3d.match_cavity_surfaces()  # NOQA

            # a part with no model gets one built now that the housing is down
            self.target.obj3d.request_model()  # NOQA

            self._finalized = True
            return True

        return False

    @_check_types.do
    def _follow(self, mouse_pos: _point.Point) -> None:
        """
        Move the housing to the mouse position on the camera's focal plane.

        :param mouse_pos: Mouse position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        position = self.target.obj3d.position
        focal_position = self.camera.get_position_on_focal_plane(mouse_pos)
        position += focal_position - position

    @_check_types.do
    def cancel(self) -> None:
        """
        Delete the housing being placed.
        """

        if self.target is not None:
            self.target.delete()

    @_check_types.do
    def delete(self) -> None:
        """
        End the session, cancelling it if it had not finished.
        """

        if not self._finalized:
            self._finalized = True
            self.cancel()
