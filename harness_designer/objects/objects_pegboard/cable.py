# © 2025-2026 Kevin G. Schlosser

"""
The peg-board view of a placed cable (``TWISTED_WIRE_DESIGN.md`` section 8a,
step 8).

A cable's trunk is drawn on the board as a wire is, so this subclasses the
peg-board wire view and reuses all of it: the path through the cable's own
peg-board waypoints, the mitred bends, the picking. What differs is small:

* it is drawn at the cable's trunk size (a ribbon is its width by its
  thickness, any other cable round), in the jacket colour (for a twisted or
  ribbon cable, which has none, the colour of its first conductor), with no
  stripe;
* its ends are always free (the facade has no sibling), so a wire's crimp-end
  look never shows;
* a split end of the cable lies at the split plane, the conductors leaving it
  as the cable's leads (ordinary wires);
* its length is the 3D length: it starts that way (:meth:`Cable.seed_from_3d`)
  and the cable's slack handler keeps it so (the rope-pull solver treats the
  cable as a chain: the far end is pulled when the near one is dragged too
  far, slack is bowed in when the ends are closer);
* a press on the already selected cable can drag it, see
  :meth:`Cable.handle_interaction`.

A cable is placed in the 3D editor, as a bundle is, and seeded into the board
afterwards: the 3D route is unfolded into the board plane with every segment
keeping its real length, so the cable's length on the board is exactly its
length in 3D. Where its conductors leave the trunk, and where their ends
land, is worked out here on the board's flat plane
(:meth:`Cable.split_positions`, :meth:`Cable.fan_out_positions`): the
conductors sit side by side across the trunk at the split plane (a twisted
cable's where its twist has carried them by there) and spread out across the
cable's true end.
"""

from typing import TYPE_CHECKING, Union as _Union

import math

import numpy as np

from ...geometry import point as _point
from ...geometry import angle as _angle
from ...shapes import twisted_wire as _twisted_wire
from ...database import id_generator as _id_generator
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ...handlers import rope_board as _rope_board
from ..objects_3d import cable as _cable_3d
from . import wire as _wire_pegboard
from ... import check_types as _check_types
from ...crash_dump import capturable


if TYPE_CHECKING:
    from .. import ObjectBase as _ObjectBase
    from .. import cable as _cable
    from ...database.project_db import pjt_cable as _pjt_cable
    from ...ui.editor_pegboard import editor_pegboard as _editor_pegboard


@capturable()
class Cable(_wire_pegboard.Wire):
    """
    The peg-board view of a placed cable.
    """

    parent: "_cable.Cable" = None
    db_obj: "_pjt_cable.PJTCable" = None

    _uses_stripe = False

    _start_split: float = 0.0
    _stop_split: float = 0.0

    # a ribbon cable: its segments with its flat side in their angle (cleared by _recalculate_geometry)
    _ribbon: bool = False
    _rolled: list = None

    # a ribbon's look is the 3D view's: a row of touching round conductors through the same shader at rate 0
    _build_ribbon = _cable_3d.Cable._build_ribbon
    # the conductors' places in the cross-section of a twisted cable, the 3D view's as well
    _build_slots = _cable_3d.Cable._build_slots

    @_check_types.do
    def _make_look(self, diameter: float) -> object:
        """
        Build the look of the cable's conductors, as the 3D view draws them.

        A twisted pair or triple looks as a wire's, a ribbon is a row of conductors,
        and any other cable is one plain tube in the jacket colour.

        :param diameter: The cable's diameter in mm.
        :type diameter: float

        :returns: The look, or None for a plain tube.
        :rtype: 
        """

        if self._part.is_ribbon:
            return self._build_ribbon()

        return super()._make_look(diameter)

    @staticmethod
    @_check_types.do
    def _trunk_size(part) -> tuple[float, float]:
        """
        Get how wide and how thick the trunk is drawn.

        A ribbon is ``count * pitch`` by one pitch, any other cable is round.

        :param part: The cable's catalog wire.
        :type part: 

        :returns: The catalog wire's ``trunk_size``, (width, thickness) in mm.
        :rtype: tuple[float, float]
        """

        return part.trunk_size

    @_check_types.do
    def _jacket_color(self, part) -> object:
        """
        Get the color of the trunk.

        A cable with no jacket color (a twisted or ribbon cable has the "no color"
        jacket) takes the color of its first conductor, else the part's own.

        :param part: The cable's catalog wire.
        :type part: 

        :returns: The color in its UI form (``color.ui``).
        :rtype: 
        """

        if part.color_id == _id_generator.NO_COLOR_UUID.bytes:
            conductors = part.conductors

            if conductors:
                return conductors[0].color.ui

        return part.color.ui

    @_check_types.do
    def reload_look(self) -> None:
        """
        Draw the trunk again after the part's colours were edited.

        The colours are the catalog's, so the change is global.
        """

        self._material = _materials.Plastic(self._jacket_color(self._part))
        self._ribbon = False
        self._twist = self._make_look(self._trunk_size(self._part)[0])
        self._recalculate_geometry()
        self.pegboard.Refresh()

    @_check_types.do
    def _recalculate_geometry(self) -> None:
        """
        Recalculate as the wire does, dropping a ribbon's cached flat side.
        """

        self._rolled = None
        super()._recalculate_geometry()

    @_check_types.do
    def _segment_transforms(self, ray: tuple[np.ndarray, np.ndarray] | None = None):
        """
        Yield the placement of each segment of the trunk.

        As the wire's. For a ribbon each segment's angle is also turned about its
        direction, so the flat side keeps its direction round every bend (parallel
        transport), as in the 3D view. Every bend on the board is in the board's
        plane, so the strip lies flat with its width across the path, which is how a
        ribbon cable is laid on a board.

        :param ray: ``(origin, direction)`` of a pick ray, as for the wire. A ribbon's
                    placements are kept between calls, so all of them are yielded.
        :type ray: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`] | None

        :returns: A generator of ``(position, angle, scale, length)`` tuples.
        :rtype: Iterator[tuple]
        """

        if not self._ribbon:
            yield from super()._segment_transforms(ray)
            return

        if self._rolled is None:
            self._rolled = self._carry_flat_side(list(super()._segment_transforms()))

        yield from self._rolled

    @_check_types.do
    def _carry_flat_side(self, segments: list[tuple]) -> list[tuple]:
        """
        Turn each segment's angle by the ribbon's twist phase there.

        No roll is applied, so the strip lies flat.

        :param segments: ``(position, angle, scale, length)`` per segment, as the wire
                         view yields them.
        :type segments: list[tuple]

        :returns: The segments with adjusted angles.
        :rtype: list[tuple]
        """

        if not segments:
            return []

        rotations = [angle.as_matrix_numpy for _position, angle, _scale, _length in segments]
        lengths = [length for _position, _angle_, _scale, length in segments]
        twists = _twisted_wire.plan(rotations, lengths, self._segment_joins(segments), 0.0, self._twist.outer_radius, 0.0)
        result = []

        for (position, angle, scale, length), rotation, twist in zip(segments, rotations, twists):
            if twist.phase != 0.0:
                angle = _angle.Angle.from_matrix(_twisted_wire.rolled(rotation, twist.phase))

            result.append((position, angle, scale, length))

        return result

    @_check_types.do
    def __init__(self, parent: "_cable.Cable", db_obj: "_pjt_cable.PJTCable"):
        """
        Build the peg board view of a placed cable.

        :param parent: The cable this view shows.
        :type parent: :class:`~harness_designer.objects.cable.Cable`

        :param db_obj: The cable's database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`
        """

        # set first: building the view binds the points that call _update_position
        self._splits_pending = False

        super().__init__(parent, db_obj)

    @_check_types.do
    def _update_position(self, _: _Union[_point.Point, None]) -> None:
        """
        Move as the wire does, then keep the board's split points in place.

        The split points of a split end stay on the trunk's split plane (see the 3D
        view). While updates are suspended that is left to
        :meth:`settle_split_ends`, so it is done once however many points moved.

        :param _: The Point that moved, or None.
        :type _: :class:`~harness_designer.geometry.point.Point` | None
        """

        super()._update_position(_)

        if self._suspend_depth:
            self._splits_pending = True
            return

        self.parent.sync_board_split_ends()

    @_check_types.do
    def settle_split_ends(self) -> None:
        """
        Lay the split points of the split ends if a suspended move left that to do.
        """

        if not self._splits_pending:
            return

        # cleared afterwards: moving the split points calls _update_position again
        self.parent.sync_board_split_ends()
        self._splits_pending = False

    @_check_types.do
    def resume_updates(self, recalculate: bool = True) -> None:
        """
        As the wire's; the outermost block also lays the split points left to do.

        :param recalculate: Rebuild the geometry if a rebuild was asked for while
                            suspended.
        :type recalculate: bool
        """

        if self._suspend_depth == 1:
            self.settle_split_ends()

        super().resume_updates(recalculate)

    @_check_types.do
    def reload_splits(self) -> None:
        """
        Read the split distances again after a split or a join.

        A split end lies at the split plane, and the distance is how far beyond it the
        end was before the split.
        """

        self._start_split = float(self.db_obj.start_split_mm)
        self._stop_split = float(self.db_obj.stop_split_mm)

        self._recalculate_geometry()
        self.pegboard.Refresh()

    @_check_types.do
    def _end_frame(self, start: bool) -> _Union[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray], None]:
        """
        Build the flat frame at one end of the cable.

        :param start: True for the start end, False for the stop end.
        :type start: bool

        :returns: ``(end, inward, lateral, plane)``, or None while the end segment has
                  no length on the board. The four arrays are:

                  * end: where the cable's true end is (the split distance beyond the
                    end it has now, when the end is split).
                  * inward: direction from that end into the trunk.
                  * lateral: direction across the trunk, the same side at both ends.
                  * plane: centre of the split plane (the end the cable has now).
        :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`, :class:`numpy.ndarray`, :class:`numpy.ndarray`] | None
        """

        segments = list(self._segments())

        if not segments:
            return None

        if start:
            p1, p2 = segments[0]
            end = p1
        else:
            p1, p2 = segments[-1]
            end = p2

        forward = np.array([p2[0] - p1[0], 0.0, p2[2] - p1[2]], dtype=np.float64)
        length = float(np.linalg.norm(forward))

        if length < 1e-9:
            return None

        forward /= length
        lateral = np.array([-forward[2], 0.0, forward[0]], dtype=np.float64)
        inward = forward if start else -forward
        split = self._start_split if start else self._stop_split
        plane = np.array([end[0], 0.0, end[2]], dtype=np.float64)

        return plane - inward * split, inward, lateral, plane

    @_check_types.do
    def _spacings(self, count: int, split: float) -> tuple[float, float]:
        """
        Get the conductor spacing at the split plane and at the true end.

        At the split plane the trunk's width is shared out. At the end that is
        projected *split* mm beyond the plane from a light behind it (see
        :func:`~harness_designer.objects.objects_3d.cable.fan_scale`), as in 3D.

        :param count: Number of conductors, the shield included.
        :type count: int

        :param split: Distance from the split plane to the cable's true end in mm.
        :type split: float

        :returns: The spacing at the split plane and the spacing of the ends.
        :rtype: tuple[float, float]
        """

        inner = float(self._part.trunk_size[0]) / max(1, count)
        outer = inner * _cable_3d.fan_scale((count - 1) / 2.0 * inner, split)

        return inner, outer

    @_check_types.do
    def split_positions(self, start: bool) -> list[np.ndarray]:
        """
        Get where each conductor leaves the trunk at one end's split plane.

        The conductors sit side by side across the trunk in conductor order (shield
        last). A twisted cable's sit where its drawn twist has carried them by that
        end (:meth:`_twisted_offsets`), so that each lead meets its conductor. Only
        meaningful while that end is split.

        :param start: True for the start end, False for the stop end.
        :type start: bool

        :returns: One position per conductor, empty when there is no end frame or no
                  conductor.
        :rtype: list[:class:`numpy.ndarray`]
        """

        frame = self._end_frame(start)
        count = len(_rope_board.board_for(self.db_obj.table.db).cable(self.db_obj).conductors)

        if frame is None or not count:
            return []

        _end, _inward, lateral, plane = frame

        if self._twist is not None and self._twist.rate != 0.0:
            return [plane + offset for offset in self._twisted_offsets(start)]

        inner, _outer = self._spacings(count, 0.0)

        return [plane + lateral * ((index - (count - 1) / 2.0) * inner) for index in range(count)]

    @_check_types.do
    def _twisted_offsets(self, start: bool) -> list[np.ndarray]:
        """
        Get where the drawn twist has carried each conductor by one end of the trunk.

        The offsets are those of the cross-section there, flattened onto the board.

        :param start: True for the start end, False for the stop end.
        :type start: bool

        :returns: One offset from the trunk's axis per conductor, in conductor order.
        :rtype: list[:class:`numpy.ndarray`]
        """

        segments = self._twist_segments()

        if start:
            piece = segments[0]
            theta = piece.twist.phase
        else:
            piece = segments[-1]
            theta = piece.twist.phase + self._twist.rate * piece.length

        cosine = math.cos(theta)
        sine = math.sin(theta)
        offsets = []

        for slot in self._build_slots():
            offset = (piece.matrix[:, 0] * (cosine * slot.x - sine * slot.y)
                      + piece.matrix[:, 1] * (sine * slot.x + cosine * slot.y))

            offsets.append(np.array([offset[0], 0.0, offset[2]], dtype=np.float64))

        return offsets

    @_check_types.do
    def fan_out_positions(self, start: bool) -> list[np.ndarray]:
        """
        Get where each conductor's end lands when one end is split.

        The places are fixed, side by side across the cable's true end. Which
        conductor takes which is its ``start_order`` or ``stop_order`` (by default its
        ``idx``, so each lands straight out from where it sits). An order that is not
        a permutation of the places is ignored.

        :param start: True for the start end, False for the stop end.
        :type start: bool

        :returns: One position per conductor in conductor order, empty when there is no
                  end frame or no conductor.
        :rtype: list[:class:`numpy.ndarray`]
        """

        frame = self._end_frame(start)
        conductors = self.db_obj.conductors
        count = len(conductors)

        if frame is None or not count:
            return []

        end, _inward, lateral, _plane = frame

        split = self._start_split
        if not start:
            split = self._stop_split

        _inner, outer = self._spacings(count, split)

        places = [end + lateral * ((index - (count - 1) / 2.0) * outer) for index in range(count)]
        orders = [conductor.start_order if start else conductor.stop_order for conductor in conductors]

        # an order that is not a permutation of the places is ignored rather than guessed at
        if sorted(orders) == list(range(count)):
            return [places[order] for order in orders]

        return places

    @_check_types.do
    def needs_seed(self) -> bool:
        """
        Tell whether the cable has no presence on the board yet.

        True for a cable with a length in 3D, no peg board waypoints of its own and
        both ends on the same spot (placed before the board knew cables, or new).

        :returns: True if :meth:`seed_from_3d` is needed.
        :rtype: bool
        """

        db_obj = self.db_obj

        if db_obj.length_mm < 0.001 or db_obj.waypoints_pegboard:
            return False

        return bool(np.allclose(self.start_position.as_numpy, self.stop_position.as_numpy))

    @_check_types.do
    def seed_from_3d(self) -> None:
        """
        Give the cable its board presence by unfolding its 3D path.

        The walk starts at the board start (the 3D start's X and Z) and steps out each
        3D segment by its real length along its X/Z direction (a vertical segment
        keeps the previous direction, +X for the first), adding one board waypoint per
        interior 3D waypoint. The board stop is where the walk ends, so the length on
        the board is exactly the length in 3D. The slack handler is held off
        meanwhile, as the route is right as a whole but not step by step.
        """

        with self.parent._slack_handler.suspended():  # NOQA -- the route is right as a whole, not step by step
            self._seed_from_3d()

    @_check_types.do
    def _seed_from_3d(self) -> None:
        """
        Walk the 3D path, the body of :meth:`seed_from_3d`.
        """

        ptables = self.parent.mainframe.project.ptables
        db_obj = self.db_obj

        points3d = [db_obj.start_position3d, *(w.point for w in db_obj.waypoints3d), db_obj.stop_position3d]

        start = self.start_position
        first = points3d[0]
        start += _point.Point(float(first.x), 0.0, float(first.z)) - start

        current = np.array([float(start.x), 0.0, float(start.z)], dtype=np.float64)
        previous = np.array([1.0, 0.0], dtype=np.float64)
        walked = []

        for a, b in zip(points3d[:-1], points3d[1:]):
            segment = b.as_numpy - a.as_numpy
            length = float(np.linalg.norm(segment))

            if length < 1e-9:
                continue

            planar = np.array([segment[0], segment[2]], dtype=np.float64)
            planar_length = float(np.linalg.norm(planar))

            if planar_length > 1e-9:
                previous = planar / planar_length

            current = current + np.array([previous[0] * length, 0.0, previous[1] * length], dtype=np.float64)
            walked.append(current.copy())

        stop_at = walked.pop() if walked else current

        for position in walked:
            row = ptables.pjt_points_pegboard_table.insert(float(position[0]), 0.0, float(position[2]))
            ptables.pjt_cable_paths_table.append(db_obj.db_id, 'pegboard', row.db_id)

        stop = self.stop_position
        stop += _point.Point(float(stop_at[0]), 0.0, float(stop_at[2])) - stop

        self.refresh_waypoints()

    @_check_types.do
    def _delete_waypoint(self, point: _point.Point) -> None:
        """
        Remove one waypoint of the cable's board route.

        A cable has no layouts at its waypoints, so the point is taken out of the
        route and deleted, then the cable is refreshed.

        :param point: The waypoint's Point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        from ...handlers import wire_topology as _wire_topology  # NOQA -- avoid a cycle at import time

        ptables = self.parent.mainframe.project.ptables
        point_id = point.db_id[:-2]

        # a point shared with a bundle, or the stub beside one, is the route through that bundle
        if point_id in _wire_topology.locked_point_ids(self.db_obj, 'pegboard'):
            return

        ptables.pjt_cable_paths_table.remove(self.db_obj.db_id, 'pegboard', point_id)
        ptables.pjt_points_pegboard_table[point_id].delete()

        self.refresh_waypoints()

    @_check_types.do
    def refresh_waypoints(self) -> None:
        """
        Catch up after the cable's waypoint rows changed.

        The callbacks are bound again, the geometry recalculated, and the slack
        handler (if the facade has one yet) told which points to watch.
        """

        self._bind_waypoints()
        self._recalculate_geometry()
        self.pegboard.Refresh()

        handler = getattr(self.parent, '_slack_handler', None)  # not there yet while the facade is still being built

        if handler is not None:
            handler.register_pegboard()

    @_check_types.do
    def _make_waypoint_drag(self, point: _point.Point) -> object | None:
        """
        Refuse to drag a point the cable shares with a bundle, or the stub beside one.

        :param point: The waypoint's point.
        :type point: :class:`~harness_designer.geometry.point.Point`

        :returns: The drag handler, or ``None`` when the point cannot be dragged.
        :rtype: object | None
        """

        from ...handlers import wire_topology as _wire_topology  # NOQA -- avoid a cycle at import time

        if point.db_id[:-2] in _wire_topology.locked_point_ids(self.db_obj, 'pegboard'):
            return None

        return super()._make_waypoint_drag(point)

    @_check_types.do
    def get_context_menu(self) -> "CableMenu":
        """
        Build the right click menu for this cable.

        :returns: New menu for this cable.
        :rtype: :class:`CableMenu`
        """

        return CableMenu(self.pegboard.editor, self)

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Drag the cable as a wire is dragged.

        A press and drag on the selected cable's body moves what the press is near: a
        free end, the two waypoints round the segment, or the whole cable (see
        :mod:`harness_designer.drag_handlers.editor_pegboard.cable`). A press on a
        waypoint handle drags that waypoint. A plain click falls through to the
        default select toggle. A cable is placed in 3D and seeded, so there is no
        placement session here.

        :param last_pos: Previous mouse position.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Current mouse position.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse moved since the button went down.
        :type had_motion: bool

        :param interaction_type: Kind of mouse event.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse, or None.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: True if the event was consumed.
        :rtype: bool
        """

        from ...drag_handlers.editor_pegboard import cable as _drag_cable  # NOQA -- avoid a cycle at import time
        from ...handlers import wire_routing_drag as _wire_routing_drag  # NOQA -- avoid a cycle at import time

        if self._waypoint_drag:
            return self._handle_waypoint_drag(last_pos, current_pos, interaction_type)

        handler = self._active_handler

        if isinstance(handler, _wire_routing_drag.RouteSession):
            # the branches of the transitions are being clicked through
            handled = handler(last_pos, current_pos, had_motion, interaction_type, clicked_object)

            if handler.is_finished and self._active_handler is handler:
                self._active_handler = None

            return handled

        if handler is not None:
            if interaction_type is _interaction.MouseInteraction.MOVE:
                handler(current_pos - last_pos, current_pos)
                return True

            if interaction_type is _interaction.MouseInteraction.LEFT_UP:
                if isinstance(handler, _drag_cable.Cable) and handler.drop_hit is not None:
                    # dropped on a bundle end or a transition branch: route into it, as a wire does
                    hit = handler.drop_hit
                    grabbed_position = handler.anchor.as_numpy
                    canvas = handler.canvas
                    handler.delete()
                    self._active_handler = None

                    session = _wire_routing_drag.begin_route(canvas, self.parent, grabbed_position, hit, 'pegboard')
                    if session is not None:
                        self._active_handler = session

                    return True

                handler.delete()
                self._active_handler = None
                # no real drag happened: let a plain click-release fall through to the default select / deselect
                return had_motion

            return False

        if (
            interaction_type is not _interaction.MouseInteraction.LEFT_DOWN or
            clicked_object is not self.parent or
            self.parent.mainframe.get_selected() is not self.parent
        ):
            return False

        # a press on one of this object's waypoint handles drags that waypoint (objects/mixins/waypoint_handles.py)
        if self._arm_waypoint_drag(current_pos):
            return True

        plan = _drag_cable.Cable.plan_wire_drag(self.parent.mainframe.project, self.parent, current_pos)

        if plan is None:
            return False

        self._active_handler = _drag_cable.Cable(self.pegboard.editor, self.parent, plan)
        return True


class CableMenu(_cable_3d.CableMenu):
    """
    Context menu of a cable on the peg board.

    The 3D cable menu without the roll, Add Layout and solder sleeve items.
    """

    _has_roll = False
    _has_add_layout = False
    _has_sleeve = False
