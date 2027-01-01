# © 2025-2026 Kevin G. Schlosser

"""Single-click housing placement for the pegboard editor.

Mirrors ``add_handlers.editor_3d.housing.Housing``/``add_handlers.
editor_schematic.housing.Housing`` -- a housing floats freely here too,
following the cursor across the pegboard's own permanently top-down
X/Z plane (see ``objects.objects_pegboard.base_pegboard.BasePegboard.
drag``'s own docstring for why that plane is fixed) until the first
non-drag click locks it in.
"""

from typing import TYPE_CHECKING, Union as _Union

from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from .. import base as _base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_pegboard import canvas as _canvas
    from ... import objects as _objects


class Housing(_base.AddHandlerBase):
    """
    Single-click placement session of a housing on the peg board.

    The housing follows the cursor until a left click without drag locks it in.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas",
                 target: "_objects.ObjectBase"):
        """
        Bind the session to the housing being placed.

        :param canvas: Peg-board canvas the session runs on.
        :type canvas:  :class:`~harness_designer.gl.canvas_pegboard.canvas.Canvas`

        :param target: The housing object being placed.
        :type target:  :class:`~harness_designer.objects.object_base.ObjectBase`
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

        A move drags the housing along, a left click without drag adds it to the
        project and creates its cavities, and a cancel event deletes it.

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
            self._follow(current_pos)
            return True

        if (
            interaction_type is _interaction.MouseInteraction.LEFT_UP and
            not had_motion
        ):
            self._follow(current_pos)

            self.mainframe.project.add_housing(self.target)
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
        Move the housing to the board position under the mouse.

        :param mouse_pos: Current mouse position on the canvas.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        world_pos = self.camera.screen_to_world(mouse_pos)
        position = self.target.objpegboard.position
        position += world_pos - position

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
        Tear down the session, cancelling it first if it is still running.
        """

        if not self._finalized:
            self._finalized = True
            self.cancel()
