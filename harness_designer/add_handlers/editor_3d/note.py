# © 2025-2026 Kevin G. Schlosser

"""Single-click note placement for the 3D editor.

Ported from ``handlers.note_handler.AddNoteHandler`` -- same shape as
housing placement (floats freely, no attach targets), plus a highlight
material shown while placing and cleared on commit.
"""

from typing import TYPE_CHECKING, Union as _Union

from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from .. import base as _base
from ... import check_types as _check_types
from ...shapes import text as _text


if TYPE_CHECKING:
    from ...gl.canvas_3d import canvas as _canvas
    from ... import objects as _objects


class Note(_base.AddHandlerBase):
    """
    Single-click note placement, see the module docstring.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas",
                 target: "_objects.ObjectBase"):
        """
        Set up the session.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas.Canvas`

        :param target: The note being placed.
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

        return self.target.db_obj.position3d

    @_check_types.do
    def __call__(self, last_pos: _point.Point, current_pos: _point.Point,
                 had_motion: bool, interaction_type: _interaction.MouseInteraction,
                 clicked_object: _Union["_objects.ObjectBase", None]) -> bool:
        """
        Handle one mouse event.

        Movement makes the note follow the mouse; a left click without a drag adds it
        to the project, removes its highlight and turns it to face the camera; a
        cancel removes it.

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
            self._follow(current_pos)
            return True

        if (
            interaction_type is _interaction.MouseInteraction.LEFT_UP and
            not had_motion
        ):
            self._follow(current_pos)

            self.mainframe.project.add_note(self.target)
            self.target.identify(None)

            # A freshly placed note starts unlocked (see the notes.py
            # schema's own angle3d_lock default) and already registered
            # for camera tracking (see objects_3d.note.Note.__init__'s
            # own call to _start_camera_tracking), but hasn't had a real
            # billboard angle computed for it yet -- that only happens
            # the next time the camera moves (see shapes.text.
            # update_camera_tracking). Running that same recompute once,
            # right here, means it faces the camera correctly starting
            # with its very first rendered frame instead of however it
            # happens to be oriented until the user next nudges the
            # camera.
            _text.update_camera_tracking(self.camera)

            self._finalized = True
            return True

        return False

    @_check_types.do
    def _follow(self, mouse_pos: _point.Point) -> None:
        """
        Move the note to the mouse position on the camera's focal plane.

        :param mouse_pos: Mouse position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        position = self.target.db_obj.position3d  # NOQA
        world_pos = self.camera.get_position_on_focal_plane(mouse_pos)
        position += world_pos - position

    @_check_types.do
    def cancel(self) -> None:
        """
        Remove the highlight and delete the note being placed.
        """

        if self.target is not None:
            self.target.identify(None)
            self.target.delete()

    @_check_types.do
    def delete(self) -> None:
        """
        End the session, cancelling it if it had not finished.
        """

        if not self._finalized:
            self._finalized = True
            self.cancel()
