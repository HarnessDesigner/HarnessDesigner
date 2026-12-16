# © 2025-2026 Kevin G. Schlosser

"""
Seal placement for the 3D editor -- what
``objects.objects_3d.seal.Seal.start_add`` was given (*housing*/
*terminal*/*cavity*) decides which project-wide scope to search, but for
*housing* specifically it's the picked part's own **category** (SWS/
MAT/PLUG/ACC -- see ``database.global_db.seal_type.SealType.category``)
that decides what happens next, not a separate flag chosen before the
part is even known. See TODO.md's own "Seal placement design spec"
entry for the full spec this was built against.

*housing* given, category PLUG
    Preview snaps interactively to this housing's own empty cavities.
*housing* given, category SWS
    Preview snaps interactively to this housing's own terminals that
    are seated in a cavity (never a bare cavity) -- a terminal whose
    seated wire doesn't fit this seal's own opening is still snappable,
    just flagged with a distinct highlight color (see
    ``handlers.seal_handler.wire_seal_fit_ok``).
*housing* given, any other category (MAT/ACC)
    Instant -- seated on the housing's own pre-defined seal slot,
    no interactive session.
*terminal* only
    SWS seal at the midpoint of the terminal's own cavity. Instant.
*cavity* only
    Plug or dummy pin placed on the cavity. Instant.
Nothing given
    Free interactive placement; snaps to housings, terminals, or empty
    cavities project-wide depending on the chosen seal's own category.

Every mode still arms an interactive session and waits for a
confirming click (see ``_finalize``'s own ``is_instant`` branch) --
only the two housing-interactive cases and the free mode actually move
the preview around during hover (see ``hover``'s own early-return on
``self._is_instant``).
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np

from ...gl.canvas_base import interaction as _interaction
from ...handlers import handler_base as _handler_base
from ...geometry import point as _point
from ...objects import housing as _housing
from ...objects import terminal as _terminal
from .. import base as _base
from ... import check_types as _check_types
from ...ui.dialogs import part_search as _part_search
from ... import utils as _utils


if TYPE_CHECKING:
    from ...gl.canvas_3d import canvas_window as _canvas_window
    from ... import objects as _objects
    from ...objects import cavity as _cavity
    from ...database.project_db import pjt_cavity as _pjt_cavity


@_check_types.do
def cavity_midpoint(
    pjt_cavity: "_pjt_cavity.PJTCavity"
) -> tuple[float, float, float]:

    """
    Return the world space midpoint of a cavity along its insertion axis.

    :param pjt_cavity: Project cavity.
    :type pjt_cavity: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`

    :returns: ``(x, y, z)`` of the midpoint.
    :rtype: tuple[float, float, float]
    """

    cpos_np = pjt_cavity.position3d.as_numpy.astype(np.float64)
    cav_ang = pjt_cavity.angle3d
    length = float(pjt_cavity.part.length)
    ref_local = np.array([[0.0, 0.0, length]], dtype=np.float64)
    ref_world = np.asarray(ref_local @ cav_ang, dtype=np.float64)[0] + cpos_np
    mid = (cpos_np + ref_world) / 2.0

    return float(mid[0]), float(mid[1]), float(mid[2])


@_check_types.do
def cavity_midpoint_pegboard(
    pjt_cavity: "_pjt_cavity.PJTCavity"
) -> tuple[float, float, float]:

    """
    Return the midpoint of a cavity in the peg board view.

    The same insertion axis midpoint as :func:`cavity_midpoint`, using the
    cavity's ``position_pegboard`` and ``angle_pegboard`` instead of
    ``position3d`` and ``angle3d``.

    :param pjt_cavity: Project cavity.
    :type pjt_cavity: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`

    :returns: ``(x, y, z)`` of the midpoint.
    :rtype: tuple[float, float, float]
    """

    cpos_np = pjt_cavity.position_pegboard.as_numpy.astype(np.float64)
    cav_ang = pjt_cavity.angle_pegboard
    length = float(pjt_cavity.part.length)
    ref_local = np.array([[0.0, 0.0, length]], dtype=np.float64)
    ref_world = np.asarray(ref_local @ cav_ang, dtype=np.float64)[0] + cpos_np
    mid = (cpos_np + ref_world) / 2.0

    return float(mid[0]), float(mid[1]), float(mid[2])


@_check_types.do
def cavity_plug_search_params(
    max_dim: float
) -> _Union["_part_search.SearchParameters", None]:

    """
    Build the part search seed for a plug or dummy pin that fits a cavity.

    Only ``o_dia`` is seeded, not the ``width`` alternative the old
    ``s.width <= ? OR s.o_dia <= ?`` SQL also checked: the search grammar ANDs
    different columns together and never ORs two of them, so no single expression
    says "fits either dimension". ``o_dia`` is the dominant case (most plugs and
    dummy pins are round); a non-round one sized by width still turns up once that
    bound is cleared or widened in the dialog.

    :param max_dim: The cavity's ``max(width, height)``.
    :type max_dim: float

    :returns: The search parameters, or ``None`` if ``max_dim`` is not positive.
    :rtype: :class:`~harness_designer.ui.dialogs.part_search.SearchParameters` | None
    """

    if max_dim <= 0.0:
        return None

    params = _part_search.SearchParameters()

    params.add('type_id',
               _part_search.SearchTerm(phrase='Plug'))

    params.add('type_id',
               _part_search.SearchTerm(phrase='Dummy Pin'))

    params.add('o_dia',
               _part_search.SearchTerm(operator='<=', value=str(max_dim)))

    return params


class Seal(_base.AddHandlerBase):
    """
    Category-driven seal placement, see the module docstring.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_objects.ObjectBase",
                 housing: _housing.Housing | None, terminal: _terminal.Terminal | None,
                 cavity: _Union["_cavity.Cavity", None], is_instant: bool,
                 snap_targets: list[_Union[_housing.Housing, _terminal.Terminal, "_cavity.Cavity"]],
                 is_dummy_pin: bool):
        """
        Set up the session.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas_window.CanvasWindow`

        :param target: The seal being placed.
        :type target: :class:`~harness_designer.objects.ObjectBase`

        :param housing: Housing the seal was started from, if any.
        :type housing: :class:`~harness_designer.objects.housing.Housing` | None

        :param terminal: Terminal the seal was started from, if any.
        :type terminal: :class:`~harness_designer.objects.terminal.Terminal` | None

        :param cavity: Cavity the seal was started from, if any.
        :type cavity: :class:`~harness_designer.objects.cavity.Cavity` | None

        :param is_instant: The seal is already in place and only waits for the
                           confirming click.
        :type is_instant: bool

        :param snap_targets: Objects the preview can snap to.
        :type snap_targets: list[:class:`~harness_designer.objects.housing.Housing` | :class:`~harness_designer.objects.terminal.Terminal` | :class:`~harness_designer.objects.cavity.Cavity`]

        :param is_dummy_pin: The part is a dummy pin, which sits differently in a
                             male housing's cavity.
        :type is_dummy_pin: bool
        """

        super().__init__(canvas, target)

        self.mainframe = canvas.mainframe
        self.camera = canvas.camera

        self._housing = housing
        self._terminal = terminal
        self._cavity = cavity
        self._is_instant = is_instant
        self._snap_targets = snap_targets
        self._is_dummy_pin = is_dummy_pin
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
        Snap points of the targets shown in the 3D view.

        A housing gives its seal position, a terminal its wire position and a cavity
        its midpoint (its own position for a dummy pin in a male housing).

        :returns: A new pool.
        :rtype: :class:`~harness_designer.utils.SnapPool`
        """

        objects = []
        positions = []

        for target in self._snap_targets:
            if not target.is_in_3dview:
                continue

            if isinstance(target, _housing.Housing):
                positions.append(target.db_obj.seal_position3d)
            elif isinstance(target, _terminal.Terminal):
                positions.append(target.db_obj.wire_position3d)
            else:  # Cavity
                pjt_cav = target.db_obj

                if self._is_dummy_pin:
                    gender = pjt_cav.housing.part.gender.name.lower()

                    if gender == 'male':
                        x, y, z = pjt_cav.position3d.as_float
                    else:
                        x, y, z = cavity_midpoint(pjt_cav)

                else:
                    x, y, z = cavity_midpoint(pjt_cav)

                positions.append(_point.Point(x, y, z))

            objects.append(target)

        return _utils.SnapPool(objects, positions)

    @_check_types.do
    def hover(self, mouse_pos: _point.Point) -> None:
        """
        Move the preview with the mouse, snapping to the target under the ray.

        The preview takes the angle of the snapped target. Nothing moves for an
        instant placement.

        :param mouse_pos: Mouse position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        if self._is_instant:
            return

        # Snap by perpendicular distance from the actual mouse ray, not
        # by distance from a point unprojected onto the camera's own
        # arbitrary focal-plane depth -- see SnapPool.query_ray's own
        # docstring (same fix as add_handlers.editor_3d.terminal.
        # Terminal.hover). Only the free-floating fallback (nothing
        # snapped) still wants a single point.
        snap_pool = self.snap_pool
        origin, direction = self.camera.get_mouse_ray(mouse_pos)

        if origin is not None:
            snapped = snap_pool.query_ray(origin, direction)
        else:
            snapped = None

        prev_snapped = self._snapped

        if snapped is None:
            point = self.camera.get_position_on_focal_plane(mouse_pos)
            self._snapped = None

            if prev_snapped is not None:
                _handler_base.HandlerBase.reset_angle(self.target)

        else:
            if isinstance(snapped, _housing.Housing):
                point = snapped.db_obj.seal_position3d

                if prev_snapped is not snapped:
                    _handler_base.HandlerBase.set_angle_from_housing(
                        self.target, snapped)

            elif isinstance(snapped, _terminal.Terminal):
                point = snapped.db_obj.wire_position3d
                pjt_cav = snapped.db_obj.cavity

                if prev_snapped is not snapped:
                    if pjt_cav is not None:
                        _handler_base.HandlerBase.set_angle_from_cavity(
                            self.target, pjt_cav)
                    else:
                        _handler_base.HandlerBase.reset_angle(self.target)

            else:  # Cavity
                pjt_cav = snapped.db_obj  # NOQA
                if self._is_dummy_pin:
                    gender = pjt_cav.housing.part.gender.name.lower()
                    if gender == 'male':
                        x, y, z = pjt_cav.position3d.as_float
                    else:
                        x, y, z = cavity_midpoint(pjt_cav)
                else:
                    x, y, z = cavity_midpoint(pjt_cav)

                point = _point.Point(x, y, z)

                if prev_snapped is not snapped:
                    _handler_base.HandlerBase.set_angle_from_cavity(
                        self.target, pjt_cav)

            self._snapped = snapped

        position = self.target.db_obj.position3d
        delta = point - position
        position += delta

    @_check_types.do
    def _finalize(self) -> None:
        """
        Attach the seal to what it was snapped to and add it to the project.

        Both the 3D and the peg board positions are set. An interactive placement with
        nothing snapped does nothing.
        """

        if not self._is_instant:
            if self._snapped is None:
                return

            if isinstance(self._snapped, _housing.Housing):
                for h in self.mainframe.project.housings:
                    h.identify(None)

                self._snapped.db_obj.seal_position3d.attach(
                    self.target.db_obj.position3d)

                # Peg-board equivalent -- same shared-point .attach(), just
                # on position_pegboard/seal_position_pegboard instead of
                # position3d/seal_position3d. Confirmed 2026-09-11 (Kevin).
                self._snapped.db_obj.seal_position_pegboard.attach(
                    self.target.db_obj.position_pegboard)

                self.target.db_obj.housing_id = self._snapped.db_obj.db_id

                _handler_base.HandlerBase.set_angle_from_housing(
                    self.target, self._snapped)

            elif isinstance(self._snapped, _terminal.Terminal):
                for t in self.mainframe.project.terminals:
                    t.identify(None)

                pjt_cav = self._snapped.db_obj.cavity
                if pjt_cav is not None:
                    _handler_base.HandlerBase.set_angle_from_cavity(
                        self.target, pjt_cav)

                self.target.db_obj.terminal_id = self._snapped.db_obj.db_id

                # Peg-board equivalent of position3d's own wire_position3d
                # seed (see hover() above) -- position3d already ended up
                # correct via hover(), but nothing tracks position_pegboard
                # during an interactive session. Confirmed 2026-09-11 (Kevin).
                wire_pos_pegboard = self._snapped.db_obj.wire_position_pegboard
                pegboard_position = self.target.db_obj.position_pegboard
                pegboard_position += wire_pos_pegboard - pegboard_position

            else:  # Cavity
                for cav in self.mainframe.project.cavities:
                    cav.identify(None)

                _handler_base.HandlerBase.set_angle_from_cavity(
                    self.target, self._snapped.db_obj)

                self.target.db_obj.cavity_id = self._snapped.db_obj.db_id

                # Peg-board equivalent of hover()'s own dummy-pin/gender
                # branch above.
                pjt_cav = self._snapped.db_obj
                if self._is_dummy_pin:
                    gender = pjt_cav.housing.part.gender.name.lower()
                    if gender == 'male':
                        px, py, pz = pjt_cav.position_pegboard.as_float
                    else:
                        px, py, pz = cavity_midpoint_pegboard(pjt_cav)
                else:
                    px, py, pz = cavity_midpoint_pegboard(pjt_cav)

                pegboard_position = self.target.db_obj.position_pegboard
                pegboard_position += _point.Point(px, py, pz) - pegboard_position

        self._finalized = True
        self.mainframe.project.add_seal(self.target)

    @_check_types.do
    def _clear_highlights(self) -> None:
        """
        Remove the highlight from every snap target.
        """

        for target in self._snap_targets:
            target.identify(None)

    @_check_types.do
    def cancel(self) -> None:
        """
        Remove the highlights and delete the seal being placed.
        """

        self._clear_highlights()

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
