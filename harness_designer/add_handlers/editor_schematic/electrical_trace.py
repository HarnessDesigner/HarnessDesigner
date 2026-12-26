# © 2025-2026 Kevin G. Schlosser

"""
Drawing a trace in a housing's box in the schematic.

The first left click starts the trace and each further one leaves a waypoint. Each
segment is held horizontal or vertical. The last waypoint is not fixed until the
next click: it slides along its segment to stay in line with the pointer. Starting on a pin, a terminal or another
trace connects to it, and clicking one of those ends the trace there. A right
click or Escape drops the unfinished segment and ends the trace at its last
waypoint. What happens is written to the log. The session is forwarded its events
by the toolbar's tool, or armed on the housing's view.
"""

from typing import TYPE_CHECKING, Union as _Union

from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from ...handlers import electrical_trace_handler as _traces
from .. import base as _base
from ... import logger as _logger
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_schematic import canvas as _canvas
    from ... import objects as _objects
    from ...database.project_db import pjt_electrical_trace as _pjt_trace


class ElectricalTrace(_base.AddHandlerBase):
    """
    One trace being drawn. Its row is made at the first click and grows from there.

    The session's ``target`` is the housing object the trace is in.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas.Canvas", target: "_objects.ObjectBase"):
        """
        Wait for the first click.

        :param canvas: The schematic canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_schematic.canvas.Canvas`

        :param target: The housing object.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        super().__init__(canvas, target)

        self.mainframe = canvas.mainframe
        self.ptables = canvas.mainframe.project.ptables
        self.housing_id: bytes = target.db_obj.db_id

        self._trace: "_pjt_trace.PJTElectricalTrace | None" = None
        self._finalized = False
        # whether the segment that ends at the last waypoint runs horizontally
        self._horizontal = True

    @property
    @_check_types.do
    def is_finished(self) -> bool:
        """
        Whether the trace was ended or dropped.

        :returns: ``True`` once the session takes no more events.
        :rtype: bool
        """

        return self._finalized

    @_check_types.do
    def _cursor(self, mouse_pos: _point.Point) -> tuple[float, float]:
        """
        The position under the pointer, inside the housing.

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: x, z.
        :rtype: tuple[float, float]
        """

        world = self.canvas.camera.screen_to_world(mouse_pos)

        return _traces.clamp(float(world.x), float(world.z),
                             _traces.trace_box(self.ptables, self.housing_id))

    @_check_types.do
    def _level(self, x: float, z: float) -> tuple[float, float]:
        """
        A position moved level with or upright from the last placed point.

        :param x: X coordinate.
        :type x: float

        :param z: Z coordinate.
        :type z: float

        :returns: x, z.
        :rtype: tuple[float, float]
        """

        px, pz = _traces.point_xz(self.ptables, self._trace.point_ids[-2])

        if abs(x - px) >= abs(z - pz):
            return x, pz

        return px, z

    @_check_types.do
    def _aim(self, mouse_pos: _point.Point) -> "tuple[float, float, _traces.Target | None]":
        """
        Where the free end belongs for a pointer position.

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: x, z and what would be connected to.
        :rtype: tuple[float, float, :class:`~harness_designer.handlers.electrical_trace_handler.Target` | None]
        """

        x, z = self._cursor(mouse_pos)
        target = _traces.find_target(self.ptables, self.housing_id, x, z, self._trace.db_id)

        if target is not None:
            return target.x, target.z, target

        # with a waypoint that can slide, any position is reached
        if not self._trace.waypoints:
            x, z = self._level(x, z)

        return x, z, None

    @_check_types.do
    def _follow(self, mouse_pos: _point.Point) -> "tuple[float, float, _traces.Target | None]":
        """
        Move the free end to the pointer, sliding the last waypoint so both of the
        segments that meet there stay level or upright.

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: x, z and what would be connected to.
        :rtype: tuple[float, float, :class:`~harness_designer.handlers.electrical_trace_handler.Target` | None]
        """

        x, z, target = self._aim(mouse_pos)
        waypoints = self._trace.waypoints

        if waypoints:
            px, pz = _traces.point_xz(self.ptables, self._trace.point_ids[-3])

            if self._horizontal:
                corner = (x, pz)
            else:
                corner = (px, z)

            _traces.move_point(self.ptables, waypoints[-1].point2d_id, *corner)

        _traces.move_point(self.ptables, self._trace.stop_position2d_id, x, z)
        return x, z, target

    @_check_types.do
    def __call__(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction,
        clicked_object: _Union["_objects.ObjectBase", None]
    ) -> bool:
        """
        Handle one mouse event.

        :param last_pos: Previous mouse position; not used.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Current mouse position on the canvas.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse was dragged since the button went down.
        :type had_motion: bool

        :param interaction_type: The kind of mouse event.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse; not used.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: ``True`` if the event was used.
        :rtype: bool
        """

        if self._finalized:
            return False

        if interaction_type is _interaction.MouseInteraction.CANCEL:
            self._stop()
            return True

        if interaction_type is _interaction.MouseInteraction.MOVE:
            if self._trace is not None:
                self._follow(current_pos)

            return True

        if interaction_type in (_interaction.MouseInteraction.LEFT_DOWN,
                                _interaction.MouseInteraction.RIGHT_DOWN):
            return True

        if had_motion:
            return False

        if interaction_type is _interaction.MouseInteraction.LEFT_UP:
            if self._trace is None:
                self._start(current_pos)
            elif self._aim(current_pos)[2] is not None:
                self._finish(current_pos)
            else:
                self._add_waypoint(current_pos)

            return True

        if interaction_type is _interaction.MouseInteraction.RIGHT_UP:
            self._stop()
            return True

        return False

    @_check_types.do
    def _start(self, mouse_pos: _point.Point) -> None:
        """
        Make the trace with both ends at the first click.

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        from ...objects import electrical_trace as _trace_facade

        x, z = self._cursor(mouse_pos)
        target = _traces.find_target(self.ptables, self.housing_id, x, z)

        if target is None:
            start_id = _traces.new_point(self.ptables, x, z)
        else:
            x, z = target.x, target.z
            start_id = _traces.connect(self.ptables, target)

        stop_id = _traces.new_point(self.ptables, x, z)
        self._trace = self.ptables.pjt_electrical_traces_table.insert(self.housing_id, start_id, stop_id)

        facade = _trace_facade.ElectricalTrace(self.mainframe, self._trace)
        self.mainframe.project.add_electrical_trace(facade)
        _logger.info(f'schematic trace: started at {x:.1f}, {z:.1f}, on a connection: {target is not None}')

    @_check_types.do
    def _add_waypoint(self, mouse_pos: _point.Point) -> None:
        """
        Leave a waypoint at the free end and carry on from it.

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        x, z, _ = self._follow(mouse_pos)
        px, pz = _traces.point_xz(self.ptables, self._trace.point_ids[-2])
        stop_id = self._trace.stop_position2d_id

        # straight on from the last waypoint: that one has just moved, nothing is added
        if _traces.same(x, px) and _traces.same(z, pz):
            return

        self._horizontal = _traces.same(z, pz)

        self._trace.add_waypoint(len(self._trace.waypoints), stop_id)
        self._trace.stop_position2d_id = _traces.new_point(self.ptables, x, z)
        self.mainframe.project.refresh_electrical_traces(self.housing_id)
        _logger.info(f'schematic trace: waypoint at {x:.1f}, {z:.1f}')

    @_check_types.do
    def _finish(self, mouse_pos: _point.Point) -> None:
        """
        End the trace at the pointer.

        :param mouse_pos: Mouse position on the canvas.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        self._finalized = True

        # a right click before the first left click leaves nothing behind
        if self._trace is None:
            return

        x, z, target = self._follow(mouse_pos)
        stop_id = self._trace.stop_position2d_id

        if target is not None:
            self._trace.stop_position2d_id = _traces.connect(self.ptables, target)
            _traces.drop_point(self.ptables, stop_id)

        px, pz = _traces.point_xz(self.ptables, self._trace.point_ids[-2])

        if not _traces.same(x, px) and not _traces.same(z, pz):
            self._trace.add_waypoint(len(self._trace.waypoints), _traces.new_point(self.ptables, x, pz))

        _traces.join(self.ptables, self._trace)
        _traces.tidy(self.mainframe, self.housing_id)
        _logger.info(f'schematic trace: ended on a connection at {x:.1f}, {z:.1f}')

    @_check_types.do
    def _stop(self) -> None:
        """
        Drop the segment that follows the pointer and end the trace at its last
        waypoint. A trace with no waypoint yet is taken away.
        """

        self._finalized = True

        if self._trace is None:
            return

        waypoints = self._trace.waypoints

        if waypoints:
            last = waypoints[-1]
            free_id = self._trace.stop_position2d_id
            self._trace.stop_position2d_id = last.point2d_id
            last.delete()
            _traces.drop_point(self.ptables, free_id)
            _traces.join(self.ptables, self._trace)
            _logger.info(f'schematic trace: ended with {len(waypoints)} segments')
        else:
            _traces.delete_trace(self._trace)
            _logger.info('schematic trace: dropped, no point was placed after its start')

        _traces.tidy(self.mainframe, self.housing_id)

    @_check_types.do
    def delete(self) -> None:
        """
        End the session, keeping the segments already placed.
        """

        if not self._finalized:
            self._stop()
