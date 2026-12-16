# © 2025-2026 Kevin G. Schlosser

"""Housing-snapping cover placement for the 3D editor.

Ported from ``handlers.cover_handler.AddCoverHandler``. Even the
housing-given case (the cover's position already shares the housing's
own ``cover_position3d`` point from the moment ``start_add`` builds it,
so nothing needs to move) still waits for a click to actually register
the cover with the project -- ``hover`` only ever moves anything in the
free-placement case.
"""

from typing import TYPE_CHECKING, Union as _Union

from ...gl.canvas_base import interaction as _interaction
from ...handlers import handler_base as _handler_base
from ...geometry import point as _point
from .. import base as _base
from ... import check_types as _check_types
from ... import utils as _utils


if TYPE_CHECKING:
    from ...gl.canvas_3d import canvas as _canvas
    from ... import objects as _objects
    from ...objects import housing as _housing


class Cover(_base.AddHandlerBase):
    """
    Placement session of a cover that snaps onto a housing.

    See the module docstring.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas", target: "_objects.ObjectBase",
                 housing: _Union["_housing.Housing", None],
                 project_housings: list["_housing.Housing"]):
        """
        Set up the session.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas.Canvas`

        :param target: The cover being placed.
        :type target: :class:`~harness_designer.objects.ObjectBase`

        :param housing: Housing the cover was started from, or ``None`` to pick one
                        with the mouse.
        :type housing: :class:`~harness_designer.objects.housing.Housing` | None

        :param project_housings: Housings that can be snapped to.
        :type project_housings: list[:class:`~harness_designer.objects.housing.Housing`]
        """

        super().__init__(canvas, target)

        self.mainframe = canvas.mainframe
        self.camera = canvas.camera

        self._housing = housing
        self._project_housings = project_housings
        self._snapped = None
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

        Movement hovers, a left click without a drag places the part and a cancel
        removes it.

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
            self._finalize()
            return True

        return False

    @property
    @_check_types.do
    def snap_pool(self) -> _utils.SnapPool:
        """
        Snap points of the housings shown in the 3D view.

        :returns: A new pool of each such housing's cover position.
        :rtype: :class:`~harness_designer.utils.SnapPool`
        """

        housings = []
        positions = []

        for housing in self._project_housings:
            if not housing.is_in_3dview:
                continue

            positions.append(housing.db_obj.cover_position3d)
            housings.append(housing)

        return _utils.SnapPool(housings, positions)

    @_check_types.do
    def hover(self, mouse_pos: _point.Point) -> None:
        """
        Move the cover with the mouse, snapping to a nearby housing.

        On snapping the cover takes the housing's angle, on leaving its angle is
        reset. Nothing moves when the housing was given.

        :param mouse_pos: Mouse position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        if self._housing is not None:
            return

        snap_pool = self.snap_pool
        world_pos = self.camera.get_position_on_focal_plane(mouse_pos)
        housing = snap_pool.query(world_pos)

        prev_snapped = self._snapped

        if housing is None:
            point = world_pos
            self._snapped = None

            if prev_snapped is not None:
                _handler_base.HandlerBase.reset_angle(self.target)
        else:
            point = housing.db_obj.cover_position3d
            self._snapped = housing

            if prev_snapped is not housing:
                _handler_base.HandlerBase.set_angle_from_housing(
                    self.target, housing)

        position = self.target.db_obj.position3d
        delta = point - position
        position += delta

    @_check_types.do
    def _finalize(self) -> None:
        """
        Register the cover with the project.

        With no housing given nothing happens until the cover is snapped to one; it
        is then attached to that housing and takes its angle.
        """

        if self._housing is None:
            if self._snapped is None:
                return

            for housing in self.mainframe.project.housings:
                housing.identify(None)

            self._snapped.db_obj.cover_position3d.attach(
                self.target.db_obj.position3d)

            self.target.db_obj.housing_id = self._snapped.db_obj.db_id

            _handler_base.HandlerBase.set_angle_from_housing(
                self.target, self._snapped)

        self._finalized = True
        self.mainframe.project.add_cover(self.target)

    @_check_types.do
    def cancel(self) -> None:
        """
        Delete the cover being placed, clearing the housing highlights first when no
        housing was given.
        """

        if self._housing is None:
            for housing in self.mainframe.project.housings:
                housing.identify(None)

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
