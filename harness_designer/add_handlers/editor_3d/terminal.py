# © 2025-2026 Kevin G. Schlosser

"""
Interactive cavity-snapping terminal placement for the 3D editor.

Ported from ``handlers.terminal_handler.AddTerminalHandler`` -- only its
Mode 2 ("housing given, snap to that housing's own empty cavities") and
Mode 3 ("nothing given, snap to any compatible cavity in the project")
ever need an interactive session; Mode 1 (housing AND cavity both given)
finalizes synchronously inside ``objects.objects_3d.terminal.Terminal.
start_add`` itself and never arms one of these at all -- see that
classmethod's own docstring.

The male/female positioning geometry (``_male_terminal_position``/
``_female_terminal_position``/``_resolve_is_male``) stays put in
``handlers.terminal_handler`` and is imported from there rather than
duplicated -- it's also used by ``objects.objects_3d.terminal.Terminal.
_set_model`` (``reposition_from_model``, once a first-time model
download completes), independent of which placement flow created the
terminal.
"""

from typing import TYPE_CHECKING, Union as _Union

from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from ...handlers import handler_base as _handler_base
from ...handlers import terminal_handler as _terminal_handler
from ... import utils as _utils
from .. import base as _base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_3d import canvas as _canvas
    from ... import objects as _objects
    from ...objects import cavity as _cavity
    from ...database.global_db import terminal as _glb_terminal


class Terminal(_base.AddHandlerBase):
    """
    Cavity-snapping terminal placement, see the module docstring.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas", target: "_objects.ObjectBase",
                 part: "_glb_terminal.Terminal",
                 project_cavities: list["_cavity.Cavity"],
                 is_male: bool):
        """
        Set up the session.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas.Canvas`

        :param target: The terminal being placed.
        :type target: :class:`~harness_designer.objects.ObjectBase`

        :param part: The terminal part.
        :type part: :class:`~harness_designer.database.global_db.terminal.Terminal`

        :param project_cavities: Cavities the terminal can be snapped to.
        :type project_cavities: list[:class:`~harness_designer.objects.cavity.Cavity`]

        :param is_male: Whether the terminal is male, which decides where it sits in a
                        cavity.
        :type is_male: bool
        """

        super().__init__(canvas, target)

        self.mainframe = canvas.mainframe
        self.camera = canvas.camera

        self._part = part
        self._project_cavities = project_cavities
        self._is_male = is_male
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

        Movement hovers, a left click without a drag commits and a cancel removes the
        preview.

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
        Where the terminal would sit in each cavity shown in the 3D view.

        :returns: A new pool of cavities and positions.
        :rtype: :class:`~harness_designer.utils.SnapPool`
        """

        objects = []
        positions = []

        for cavity in self._project_cavities:
            if not cavity.is_in_3dview:
                continue

            if self._is_male:
                x, y, z = _terminal_handler._male_terminal_position(  # NOQA
                    self._part, cavity.db_obj)
            else:
                x, y, z = _terminal_handler._female_terminal_position(  # NOQA
                    self._part, cavity.db_obj)

            positions.append(_point.Point(x, y, z))
            objects.append(cavity)

        return _utils.SnapPool(objects, positions)

    @_check_types.do
    def hover(self, mouse_pos: _point.Point) -> None:
        """
        Move the preview with the mouse, snapping to the cavity under the ray.

        It takes the angle of the snapped cavity.

        :param mouse_pos: Mouse position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        # Snap by perpendicular distance from the actual mouse ray, not
        # by distance from a point unprojected onto the camera's own
        # (arbitrary, generally unrelated to any cavity's real depth)
        # focal plane -- see SnapPool.query_ray's own docstring. Only
        # the free-floating fallback (nothing snapped) still wants a
        # single point, since there's nothing else to place the preview
        # against.
        snap_pool = self.snap_pool
        origin, direction = self.camera.get_mouse_ray(mouse_pos)

        if origin is None:
            snapped = None
        else:
            snapped = snap_pool.query_ray(origin, direction)

        prev_snapped = self._snapped

        if snapped is None:
            point = self.camera.get_position_on_focal_plane(mouse_pos)
            self._snapped = None

            if prev_snapped is not None:
                _handler_base.HandlerBase.reset_angle(self.target)
        else:
            if self._is_male:
                x, y, z = _terminal_handler._male_terminal_position(  # NOQA
                    self._part, snapped.db_obj)
            else:
                x, y, z = _terminal_handler._female_terminal_position(  # NOQA
                    self._part, snapped.db_obj)

            point = _point.Point(x, y, z)
            self._snapped = snapped

            if prev_snapped is not snapped:
                _handler_base.HandlerBase.set_angle_from_cavity(
                    self.target, snapped.db_obj)

        position = self.target.db_obj.position3d  # NOQA
        position += point - position

    @_check_types.do
    def _finalize(self) -> None:
        """
        Seat the terminal in the snapped cavity and add it to the project.

        The peg board position is set as well and free wires are reconnected. Nothing
        happens without a snapped cavity.
        """

        if self._snapped is None:
            return

        for cavity in self._project_cavities:
            cavity.identify(None)

        self.target.db_obj.cavity_id = self._snapped.db_obj.db_id

        _handler_base.HandlerBase.set_angle_from_cavity(
            self.target, self._snapped.db_obj)

        # Peg-board equivalent of position3d's own live-tracked hover
        # position above -- position3d already ended up correct via
        # hover()'s own _male_terminal_position/_female_terminal_position
        # calls, but nothing tracks position_pegboard during an
        # interactive session (the pegboard view isn't even shown while
        # placing from the 3D editor), so it needs this one absolute seed
        # at finalize time instead. Confirmed 2026-09-11 (Kevin).
        if self._is_male:
            px, py, pz = _terminal_handler._male_terminal_position_pegboard(  # NOQA
                self._part, self._snapped.db_obj)
        else:
            px, py, pz = _terminal_handler._female_terminal_position_pegboard(  # NOQA
                self._part, self._snapped.db_obj)

        pegboard_position = self.target.db_obj.position_pegboard  # NOQA
        pegboard_position += _point.Point(px, py, pz) - pegboard_position

        self.target.identify(None)
        self.mainframe.project.add_terminal(self.target)
        self.target.reconnect_free_wires()  # NOQA

        self._finalized = True

    @_check_types.do
    def cancel(self) -> None:
        """
        Remove the highlights and delete the terminal being placed.
        """

        for cavity in self._project_cavities:
            cavity.identify(None)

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
