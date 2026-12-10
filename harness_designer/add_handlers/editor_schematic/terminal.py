# © 2025-2026 Kevin G. Schlosser

"""Cavity-pick terminal placement for the schematic editor.

Unlike the 3D editor, a schematic terminal has no free position of its
own to preview -- its own ``position2d`` is only ever computed once
it's actually seated in a cavity (see
``objects_schematic.terminal.Terminal.__init__``, which derives it
from that cavity's own ``PJTHousing.cavity_geometry`` entry), so there
is nothing meaningful to show following the cursor before a cavity is
actually picked. The placeholder built by
``objects.objects_schematic.terminal.Terminal.start_add`` stays hidden
the whole session; a click on any of this session's own eligible empty
cavities (every empty cavity project-wide, or -- when *housing* was
given -- just that housing's own, mirroring 3D Terminal's own Mode 2 vs
Mode 3 distinction) seats it there immediately, computing the same
male/female 3D attach position 3D's own Mode 1/2/3 already do (reused
directly, not duplicated).
"""

from typing import TYPE_CHECKING, Union as _Union

from ...gl.canvas_base import interaction as _interaction
from ...gl import object_picker as _object_picker
from ...geometry import point as _point
from .. import base as _base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_schematic import canvas as _canvas
    from ... import objects as _objects
    from ...objects import housing as _housing
    from ...objects import cavity as _cavity
    from ...objects.objects_schematic import base_schematic as _base_schematic
    from ...database.global_db import terminal as _glb_terminal


class Terminal(_base.AddHandlerBase):
    """
    Placement session that seats a new terminal in a clicked cavity.

    Nothing follows the cursor; see the module docstring.
    """

    @_check_types.do
    def __init__(
        self, canvas: "_canvas.Canvas", target: "_objects.ObjectBase", part: "_glb_terminal.Terminal",
        housing: _Union["_housing.Housing", None]
    ):
        """
        Bind the session to the hidden terminal being placed.

        :param canvas: Schematic canvas the session runs on.
        :type canvas:  :class:`~harness_designer.gl.canvas_schematic.canvas.Canvas`

        :param target: The placeholder terminal.
        :type target:  :class:`~harness_designer.objects.object_base.ObjectBase`

        :param part: The global terminal part.
        :type part:  :class:`~harness_designer.database.global_db.terminal.Terminal`

        :param housing: Restrict the pick to this housing's cavities, or None to
                        allow any empty cavity in the project.
        :type housing:  :class:`~harness_designer.objects.housing.Housing` | None
        """

        super().__init__(canvas, target)

        self.mainframe = canvas.mainframe
        self.camera = canvas.camera

        self._part = part
        self._housing = housing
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

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_schematic.BaseSchematic":
        """
        Return the schematic view object of a wrapper object.

        :param obj: Wrapper object.
        :type obj:  :class:`~harness_designer.objects.object_base.ObjectBase`

        :returns: The schematic view object of *obj*.
        :rtype: :class:`~harness_designer.objects.objects_schematic.base_schematic.BaseSchematic`
        """

        return obj.objschematic

    @_check_types.do
    def __call__(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction,
        clicked_object: _Union["_objects.ObjectBase", None]
    ) -> bool:
        """
        Handle one mouse event of the placement session.

        A left click without drag tries to seat the terminal and a cancel event
        deletes the placeholder.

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
                               used, the session does its own picking.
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

        if interaction_type is _interaction.MouseInteraction.LEFT_UP and not had_motion:
            self._finalize(current_pos)
            return True

        return False

    @_check_types.do
    def _finalize(self, mouse_pos: _point.Point) -> None:
        """
        Seat the terminal if the click is on an eligible cavity.

        The click is ignored unless it hits an empty cavity, of the requested
        housing when one was given.

        :param mouse_pos: Mouse position of the click.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        from ...objects.objects_schematic import cavity as _cavity_schematic

        picked = _object_picker.find_object(mouse_pos, self.camera, self.camera.canvas)

        if not isinstance(picked, _cavity_schematic.Cavity):
            return

        cavity_obj = picked.parent

        if cavity_obj.db_obj.terminal is not None:
            return

        if self._housing is not None and cavity_obj.db_obj.housing.db_id != self._housing.db_obj.db_id:
            return

        self._seat(cavity_obj)
        self._finalized = True

    @_check_types.do
    def _seat(self, cavity_obj: "_cavity.Cavity") -> None:
        """
        Put the terminal into a cavity and add it to the project.

        The male or female attach position and the angle are computed from the
        cavity, then loose wires are reconnected to the terminal.

        :param cavity_obj: The empty cavity to seat in.
        :type cavity_obj:  :class:`~harness_designer.objects.cavity.Cavity`
        """

        from ...handlers import terminal_handler as _terminal_handler
        from ...handlers import handler_base as _handler_base

        pjt_cavity = cavity_obj.db_obj
        is_male = _terminal_handler._resolve_is_male(self._part, pjt_cavity.housing.part)  # NOQA

        if is_male:
            tx, ty, tz = _terminal_handler._male_terminal_position(self._part, pjt_cavity)  # NOQA
        else:
            tx, ty, tz = _terminal_handler._female_terminal_position(self._part, pjt_cavity)  # NOQA

        target_point = _point.Point(tx, ty, tz)
        position = self.target.db_obj.position3d
        position += target_point - position

        self.target.db_obj.cavity_id = pjt_cavity.db_id
        _handler_base.HandlerBase.set_angle_from_cavity(self.target, pjt_cavity)

        self.target.obj3d.is_visible = True
        self.mainframe.project.add_terminal(self.target)
        self.target.reconnect_free_wires()

    @_check_types.do
    def cancel(self) -> None:
        """
        Delete the placeholder terminal.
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
