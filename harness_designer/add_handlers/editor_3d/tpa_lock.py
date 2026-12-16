# © 2025-2026 Kevin G. Schlosser

"""
Housing-snapping TPA lock placement for the 3D editor.

Ported from ``handlers.tpa_lock_handler.AddTPALockHandler`` -- same
shape as :class:`add_handlers.editor_3d.cover.Cover`, except a housing
carries up to two independent TPA lock slots (``tpa_lock1``/
``tpa_lock2``), so the free-placement snap has to pick whichever slot
is still open on each candidate housing.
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


class TPALock(_base.AddHandlerBase):
    """
    Placement session of a TPA lock that snaps onto a housing.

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

        :param target: The TPA lock being placed.
        :type target: :class:`~harness_designer.objects.ObjectBase`

        :param housing: Housing the TPA lock was started from, or ``None`` to pick one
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

        return self.target.obj3d.position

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
        Snap points of the open TPA lock slots of the housings in the 3D view.

        A housing appears once for each of its two slots that is still empty.

        :returns: A new pool of those slot positions.
        :rtype: :class:`~harness_designer.utils.SnapPool`
        """

        housings = []
        positions = []

        for housing in self._project_housings:
            if not housing.is_in_3dview:
                continue

            if housing.db_obj.tpa_lock1 is None:
                positions.append(housing.db_obj.tpa_lock_1_position3d)
                housings.append(housing)

            if housing.db_obj.tpa_lock2 is None:
                positions.append(housing.db_obj.tpa_lock_2_position3d)
                housings.append(housing)

        return _utils.SnapPool(housings, positions, threshold=10.0)

    @_check_types.do
    def hover(self, mouse_pos: _point.Point) -> None:
        """
        Move the TPA lock with the mouse, snapping to a nearby open slot.

        Snapped to a housing it goes to the first slot of that housing that is empty
        and takes the housing's angle; on leaving, its angle is reset. Nothing moves
        when the housing was given.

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
            if housing.db_obj.tpa_lock1 is None:
                point = housing.db_obj.tpa_lock_1_position3d
            else:
                point = housing.db_obj.tpa_lock_2_position3d

            self._snapped = housing

            if prev_snapped is not housing:
                _handler_base.HandlerBase.set_angle_from_housing(
                    self.target, housing)

        position = self.target.obj3d.position
        delta = point - position
        position += delta

    @_check_types.do
    def _finalize(self) -> None:
        """
        Register the TPA lock with the project.

        With no housing given nothing happens until the lock is snapped to one; it
        then takes the first empty slot of that housing and is attached to it.
        """

        if self._housing is None:
            if self._snapped is None:
                return

            for housing in self.mainframe.project.housings:
                housing.identify(None)

            if self._snapped.db_obj.tpa_lock1 is None:
                point = self._snapped.db_obj.tpa_lock_1_position3d
                idx = 1
            else:
                point = self._snapped.db_obj.tpa_lock_2_position3d
                idx = 2

            self.target.db_obj.housing_id = self._snapped.db_obj.db_id
            point.attach(self.target.obj3d.position)
            self.target.db_obj.idx = idx

        self._finalized = True
        self.mainframe.project.add_tpa_lock(self.target)

    @_check_types.do
    def cancel(self) -> None:
        """
        Delete the TPA lock being placed, clearing the housing highlights first when
        no housing was given.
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
