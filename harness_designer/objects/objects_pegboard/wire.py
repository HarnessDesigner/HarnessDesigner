# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a wire: its drawing, hit testing, dragging and menu.
"""

from typing import TYPE_CHECKING, Union as _Union

from collections.abc import Iterator

import numpy as np
import math

from PySide6 import QtCore, QtWidgets

from ...geometry import point as _point
from ...geometry import angle as _angle
from ...geometry import line as _line
from . import base_pegboard as _base_pegboard
from ..mixins import tube as _tube
from ..mixins import waypoint_handles as _handles
from ..objects_3d import menu_ops as _menu_ops
from ...gl.canvas_base import interaction as _interaction
from ...shapes import cylinder as _cylinder
from ...gl import materials as _materials
from ... import color as _color
from ... import config as _config
from ... import utils as _utils
from ... import debug as _debug
from . import mixins as _mixins
from ... import check_types as _check_types
from ... import step_batch as _step_batch
from ...rope_pull import offline_store as _offline_store
from ...crash_dump import Attr, capturable

if TYPE_CHECKING:
    from ..objects_3d import bundle as _bundle_3d
    from .. import terminal as _terminal_facade
    from .. import splice as _splice_facade
    from ...ui.editor_pegboard import editor_pegboard as _editor_pegboard
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_cable as _pjt_cable
    from ...database.project_db import pjt_wire as _pjt_wire
    from .. import cable as _cable
    from .. import wire as _wire
    from ...gl import shaders as _shaders
    from ... import ui as _ui


Config = _config.Config.editor_pegboard

# Tolerance, in mm, for Wire.is_tight's straight-line-vs-3D-length check.
_TIGHT_TOLERANCE_MM = 0.001


@capturable()
class Wire(_base_pegboard.BasePegboard, _mixins.WireTypeMixin, _tube.TubeMixin, _handles.WaypointOwnerMixin):
    """
    Peg board view of a wire, drawn as a tube along its route.

    The route runs from the start point through the interior peg board waypoints to
    the stop point. The wire is drawn by :class:`~harness_designer.objects.mixins.tube.TubeMixin`
    in the same way as in the 3D editor, including its stripe, and each sub-segment
    is hit tested on its own. Stretches that run inside a bundle or transition are
    not drawn. A cable's view overrides :meth:`_trunk_size`, :meth:`_jacket_color`
    and ``_uses_stripe``.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_p2', severity=2),
        Attr('_waypoint_points', severity=2),
        Attr('_bundle', severity=2),
        Attr('_stripe_material', severity=1),
        Attr('_stripe_plain', severity=1),
        Attr('_hidden_waypoint_ids', severity=1),
    )

    parent: "_wire.Wire" = None
    db_obj: "_pjt_wire.PJTWire" = None

    # Whether the part's stripe colour is drawn (a cable's jacket has none; see objects_pegboard.cable).
    _uses_stripe: bool = True

    # the end of a wire that crimps into a terminal is drawn as the bare conductor (objects/mixins/tube.py)
    _has_bare_ends = True

    @staticmethod
    @_check_types.do
    def _trunk_size(part) -> tuple[float, float]:
        """
        Get how wide and how thick the wire is drawn.

        A wire is round, at the part's ``od_mm``; a cable's view overrides this.

        :param part: The catalog wire.
        :type part: 

        :returns: The width and the thickness in mm.
        :rtype: tuple[float, float]
        """

        return part.od_mm, part.od_mm

    @_check_types.do
    def _jacket_color(self, part) -> object:
        """
        Get the color the wire is drawn in.

        It is the part's own color; a cable's view overrides this.

        :param part: The catalog wire.
        :type part: 

        :returns: The color, as a Qt color.
        :rtype: 
        """

        return part.color.ui

    @_check_types.do
    def reload_conductor_colors(self) -> None:
        """
        Rebuild the material after the part's color was edited in the catalog.

        An edit of a part is global, so a cable's lead has to be drawn in its
        conductor's new color. It mirrors the 3D view's method of the same name.
        """

        self._material = _materials.Plastic(self._jacket_color(self._part))
        self.pegboard.Refresh()

    @_check_types.do
    def reload_part(self) -> None:
        """
        Draw the wire again after its row was given another catalog part.

        It mirrors the 3D view's method of the same name.
        """

        part = self.db_obj.part
        self._part = part
        self._material = _materials.Plastic(self._jacket_color(part))

        self._stripe_plain = None
        if self._uses_stripe and part.stripe_color is not None:
            self._stripe_plain = _materials.Plastic(part.stripe_color.ui)

        self._stripe_material = self._stripe_plain

        width, thickness = self._trunk_size(part)
        self._twist = self._make_look(width)
        self._gpu_look = None

        self._scale.x = width
        self._scale.y = thickness
        self._recalculate_geometry()

        self.pegboard.Refresh()

    @_check_types.do
    def __init__(self, parent: _Union["_wire.Wire", "_cable.Cable"],
                 db_obj: _Union["_pjt_wire.PJTWire", "_pjt_cable.PJTCable"]):
        """
        Build the peg board view of a wire.

        The end points and waypoints are bound so that moving any of them rebuilds the
        geometry. The waypoints can only be read once the base class has set
        ``db_obj``, so they are bound and the real geometry computed last.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.wire.Wire` | :class:`~harness_designer.objects.cable.Cable`

        :param db_obj: Project database row of the wire.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`
        """

        with parent.mainframe.editor_pegboard.context:
            self._stripe_material = None
            self._stripe_plain = None

            # None for a wire that is not a twisted pair / triple (or a cable drawn by its conductors), else a TwistLook. The
            # board is the same scene as the 3D editor seen from above through an orthographic camera, so a wire is drawn
            # exactly as there (objects/mixins/tube.py)
            self._twist = None
            self._init_tubes()

            # Cached result of Wire.is_tight (None = not computed yet).
            self._is_tight = None

            self._part = db_obj.part
            color = self._jacket_color(self._part)
            stripe_color = self._part.stripe_color if self._uses_stripe else None
            width, thickness = self._trunk_size(self._part)
            diameter = width

            self._twist = self._make_look(diameter)

            # Wires hold strong references to bundles as a sanity check
            self._bundle = None

            material = _materials.Plastic(color)

            self._p1 = db_obj.start_position_pegboard
            self._p2 = db_obj.stop_position_pegboard

            # Live Point objects for every interior waypoint (idx order),
            # kept in sync with the DB via refresh_waypoints() -- called by
            # whichever handler adds/removes/reorders this wire's own
            # waypoints (handlers.wire_layout_handler, handlers.wire_handler,
            # objects.terminal.Terminal.add_wire).
            self._waypoint_points: list[_point.Point] = []

            # See suspend_updates/resume_updates/_recalculate_geometry.
            self._suspend_depth = 0
            self._update_pending = False

            # Raw point ids (see handlers.wire_topology.hidden_waypoint_ids)
            # that sit inside a bundle/transition this wire is routed
            # through -- recomputed only in _bind_waypoints (waypoint-
            # change time), never per frame, and read by
            # _segment_transforms to skip drawing that stretch
            # (BUNDLE_PLACEMENT.md section 12).
            self._hidden_waypoint_ids: set = set()

            self._length = self._calc_length()

            position = self._p1

            scale = _point.Point(width, thickness, self._length)

            # Track wires in this bundle using weak references
            # Wires hold strong references to bundles; bundles use weak refs to wires
            self._wires = []  # List of weak references to Wire objects

            self._p2.bind(self._update_position)
            self._p1.bind(self._invalidate_is_tight)
            self._p2.bind(self._invalidate_is_tight)

            vbo = _cylinder.create_vbo()
            angle = _angle.Angle.from_points(self._p1, self._p2)

            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

            # the stripe is a material of the conductor, drawn by the tube mixin (objects/mixins/tube.py), not an object; the
            # plain one is kept for identify(None)
            if stripe_color is not None:
                self._stripe_plain = _materials.Plastic(stripe_color.ui)
                self._stripe_material = self._stripe_plain

            # _update_angle just calls _update_position(None) — redundant since
            # both endpoints already drive recalculation via their point bindings.
            self._angle.unbind(self._update_angle)

            # self.db_obj is only valid from here on (set by Base3D.__init__
            # above) -- this is the first point waypoints3d/for_wire can be
            # queried, so the initial waypoint bind and the real (possibly
            # multi-segment) geometry recompute both happen here, not earlier.
            self._bind_waypoints()
            self._recalculate_geometry()

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the wire is drawn with smooth shading.

        :returns: The row's setting, or the configured default for wires when it has
                  none.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_wires

        return smooth

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        """
        Set the smooth shading flag and save it to the database row if it can be.

        :param value: True for smooth shading, None for the configured default.
        :type value: bool | None
        """

        self._smooth = value

        try:
            self.db_obj.smooth = value
        except AttributeError:
            pass

    @property
    @_check_types.do
    def length(self) -> float:
        """
        Total length of the wire's drawn route.

        :returns: Length of the path through all waypoints in mm.
        :rtype: float
        """

        return self._length

    @_check_types.do
    def _calc_length(self) -> float:
        """
        Get the straight line distance between the end points.

        It only seeds the wire's initial scale before the base class is set up, when the
        waypoints cannot be queried yet; a new wire row has none anyway.
        :meth:`_recalculate_geometry` replaces it with the true length of the route.

        :returns: Distance in mm.
        :rtype: float
        """

        x1, y1, z1 = self._p1.as_numpy.tolist()
        x2, y2, z2 = self._p2.as_numpy.tolist()

        dx = x2 - x1
        dy = y2 - y1
        dz = z2 - z1

        return math.sqrt(dx * dx + dy * dy + dz * dz)

    @_debug.logfunc
    @_check_types.do
    def _bind_waypoints(self) -> None:
        """
        Bind the position callback to this wire's current interior waypoints.

        The previous set is unbound first. It runs at construction and again through
        :meth:`refresh_waypoints` whenever waypoints are added, removed or reordered.
        While a drag overlay is open for the wire its points are used instead of the
        saved rows. The ids of waypoints hidden inside bundles and transitions are
        cached here too.

        Only one point of each rigidly coupled group of housing stubs is bound at each
        end, not every stub. A housing move shifts all of them by the same amount, so
        binding each one rebuilt the geometry once per stub for one move (2026-10-16).
        This matches ``WireSlackHandler.register_pegboard``.
        """

        for point in self._waypoint_points:
            point.unbind(self._update_position)

        overlay_points = _offline_store.overlay_points(self.db_obj.db_id)
        if overlay_points is None:
            # kept: a point's write-back to its row is a weak callback (see objects_3d/wire.py _bind_waypoints)
            self._waypoint_rows = list(self.db_obj.waypoints_pegboard)
            waypoints = [row.point for row in self._waypoint_rows]
        else:
            waypoints = overlay_points

        from ...handlers import rope_pull_handler as _rope_pull_handler  # NOQA -- avoid a cycle at import time

        ptables = self.parent.mainframe.project.ptables
        leading, trailing = _rope_pull_handler.stub_boundary_for_chain(ptables, self.db_obj)
        bound_start = leading - 1 if leading else 0
        bound_end = (len(waypoints) - trailing + 1) if trailing else len(waypoints)
        self._waypoint_points = waypoints[bound_start:bound_end]

        for point in self._waypoint_points:
            point.bind(self._update_position)

        from ...handlers import wire_topology as _wire_topology  # NOQA -- avoid a cycle at import time

        self._hidden_waypoint_ids = _wire_topology.hidden_waypoint_ids(self.db_obj, 'pegboard')

    @_debug.logfunc
    @_check_types.do
    def suspend_updates(self) -> None:
        """
        Defer geometry rebuilds while several of this wire's points are moved.

        May be nested; the rebuild is made when the outermost block ends.

        While suspended, :meth:`_recalculate_geometry` only records that an update is
        pending. The caller moves its points and then calls :meth:`resume_updates`,
        which makes the one real rebuild however many points moved. Without this a
        single housing drag rebuilt the geometry several times over (2026-10-17).
        """

        self._suspend_depth += 1

    @_debug.logfunc
    @_check_types.do
    def resume_updates(self, recalculate: bool = True) -> None:
        """
        Stop deferring geometry rebuilds started by :meth:`suspend_updates`.

        :param recalculate: True to run the deferred rebuild if one is pending. Pass
                            False when :meth:`refresh_waypoints` is about to be called
                            anyway, which would only redo it.
        :type recalculate: bool
        """

        self._suspend_depth -= 1
        if self._suspend_depth:
            return

        was_pending = self._update_pending
        self._update_pending = False
        if recalculate and was_pending and not _step_batch.later(self._recalculate_geometry):
            self._recalculate_geometry()

    @_debug.logfunc
    @_check_types.do
    def refresh_waypoints(self) -> None:
        """
        Catch up after this wire's waypoint rows changed.

        Handlers call it after waypoints are added, removed or reordered. The waypoint
        set is read again, the geometry rebuilt, the canvas refreshed and the wire's
        slack handler registered again for the new route. To move existing waypoints
        without changing the set, use :meth:`suspend_updates` and
        :meth:`resume_updates` instead.
        """

        self._bind_waypoints()
        self._recalculate_geometry()
        self.pegboard.Refresh()

        # The wire's own slack-handler safety net needs the same
        # refresh -- its own bound callbacks must match whatever is
        # actually in the route now, same reason _bind_waypoints()
        # itself just re-ran (see handlers.wire_slack_handler).
        self.parent._slack_handler.register_pegboard()  # NOQA

    @property
    @_check_types.do
    def start_position(self) -> _point.Point:
        """
        Start point of the wire.

        :returns: The start point on the peg board.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._p1

    @property
    @_check_types.do
    def stop_position(self) -> _point.Point:
        """
        Stop point of the wire.

        :returns: The stop point on the peg board.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._p2

    @_check_types.do
    def is_housing_attached(self) -> bool:
        """
        Whether either end of the wire sits on a housing's wire routing point.

        Those are the wire points of the project's cavities and terminals and the
        attach points of its terminals. Such an end gets its position from the housing,
        so it must not be dragged on its own; the user moves the housing or drags one
        of the wire's layouts instead. Only the raw id columns are read, so asking does
        not create a routing point that never existed.

        :returns: True when either end is on such a point.
        :rtype: bool
        """

        start_id = self._p1.db_id[:-2]
        stop_id = self._p2.db_id[:-2]
        ids = {start_id, stop_id}

        project = self.parent.mainframe.project

        for cavity in project.cavities:
            if cavity.db_obj.wire_position_pegboard_id_raw in ids:
                return True

        for terminal in project.terminals:
            if terminal.db_obj.wire_position_pegboard_id_raw in ids:
                return True
            if terminal.db_obj.attach_position_pegboard_id_raw in ids:
                return True

        return False

    @property
    @_check_types.do
    def is_tight(self) -> bool:
        """
        Whether the wire has no slack left on the peg board.

        It is tight when the straight line from start to stop already spans the wire's
        whole length. The result is cached until an end point moves or is replaced.

        :returns: True when there is no slack to pull into.
        :rtype: bool
        """

        if self._is_tight is None:
            straight = math.hypot(
                float(self._p2.x) - float(self._p1.x),
                float(self._p2.z) - float(self._p1.z))
            self._is_tight = bool(
                straight >= self.db_obj.length_mm - _TIGHT_TOLERANCE_MM)

        return self._is_tight

    @_check_types.do
    def _invalidate_is_tight(self, _: _point.Point | None) -> None:
        """
        Forget the cached :attr:`is_tight` result.

        :param _: The point that moved, or None. Not used.
        :type _: :class:`~harness_designer.geometry.point.Point` | None
        """

        self._is_tight = None

    @_check_types.do
    def set_start_position(self, point: _point.Point) -> None:
        """
        Make a different point the start of this wire.

        Nothing is merged or moved: the old start point stays as an independent point,
        typically becoming an interior waypoint, and *point* must already be where the
        wire is to start.

        :param point: The new start point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._p1.unbind(self._update_position)
        self._p1.unbind(self._invalidate_is_tight)
        self._p1 = point
        self._p1.bind(self._update_position)
        self._p1.bind(self._invalidate_is_tight)
        self._invalidate_is_tight(None)
        self._recalculate_geometry()

    @_check_types.do
    def set_stop_position(self, point: _point.Point) -> None:
        """
        Make a different point the stop of this wire.

        See :meth:`set_start_position`; nothing is merged or moved.

        :param point: The new stop point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._p2.unbind(self._update_position)
        self._p2.unbind(self._invalidate_is_tight)
        self._p2 = point
        self._p2.bind(self._update_position)
        self._p2.bind(self._invalidate_is_tight)
        self._invalidate_is_tight(None)
        self._recalculate_geometry()

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
        """
        Rebuild the geometry when the angle changes.

        :param angle: The angle. Not used.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

        self._update_position(None)

    @_check_types.do
    def _endpoint_diameter(self) -> float:
        """
        Get the drawn diameter at the ends of the wire.

        :returns: The drawn width in mm.
        :rtype: float
        """

        return self._trunk_size(self.db_obj.part)[0]

    @_debug.logfunc
    @_check_types.do
    def _recalculate_geometry(self) -> None:
        """
        Update the length, the overall angle and the boxes from the current route.

        Drawing and hit testing work out each sub-segment themselves, so this only
        keeps the values that other code reads: ``length``, the scale, the angle and
        the OBB and AABB. Setting the scale's Z already recomputes the boxes through
        its callback, so they must not be computed again here.

        While :meth:`suspend_updates` is in effect it only records that an update is
        pending; the gate is here so that every caller honors it. A route shorter than
        0.001 mm is ignored.
        """

        self._twist_plan = None

        if self._suspend_depth:
            self._update_pending = True
            return

        segments = self._segments()

        total_length = 0.0
        for seg_p1, seg_p2 in segments:
            total_length += float(np.linalg.norm(seg_p2 - seg_p1))

        if total_length < 0.001:
            return

        self._length = total_length

        # This assignment ALREADY computes the OBB/AABB: Point.z's setter
        # unconditionally fires _process_callbacks(), and BaseVar's own
        # _update_scale (bound to self._scale) calls self._compute_obb()/
        # self._compute_aabb() itself (inside self.editor.context, with
        # its own Refresh() after -- a more complete job than a bare call
        # would do). An explicit self._compute_obb()/_compute_aabb() call
        # after this point used to run the exact same computation AGAIN
        # -- confirmed live, 2026-10-17, via a logged call stack: every
        # _recalculate_geometry() call fired _compute_obb() twice, once
        # through this assignment and once from its own old trailing
        # calls, doubling the real cost (a GL-stripe-capacity-adjacent
        # rebuild, not a cheap one) of every waypoint move during a drag.
        # Safe to rely on this one alone because _compute_obb/_compute_aabb
        # only ever read _segment_transforms()'s own fresh-each-call
        # segment data (never self._scale or self._angle, both still
        # unset for this call at this point) -- see _segment_transforms's
        # own docstring.
        self._scale.z = total_length

        # Aggregate angle: the overall start->stop chord direction. Not
        # used for drawing (each segment computes its own), kept only for
        # any other code reading .angle on a wire.
        a = self._p1.as_numpy
        b = self._p2.as_numpy
        chord = b - a
        chord_length = float(np.linalg.norm(chord))
        if chord_length >= 0.001:
            angle = self._rotation_from_direction(chord / chord_length)
            self._angle._q = angle._q  # NOQA

    @_debug.logfunc
    @_check_types.do
    def _update_position(self, _: _point.Point) -> None:
        """
        Rebuild the geometry after an end point or waypoint moved.

        It is done right away rather than at the next render, except during a drag step
        (``step_batch.one_pass``), where one rebuild is made when the step ends however
        many points moved.

        :param _: The point that moved. Not used.
        :type _: :class:`~harness_designer.geometry.point.Point`
        """

        if _step_batch.later(self._recalculate_geometry):
            return

        self._recalculate_geometry()

    @_check_types.do
    def _segment_transforms(self, ray: tuple[np.ndarray, np.ndarray] | None = None) -> Iterator[tuple[_point.Point, _angle.Angle, _point.Point, float]]:
        """
        Get the placement of every drawn sub-segment of the wire.

        The values are computed fresh each time because the waypoints can change at any
        time. A sub-segment whose two ends are both hidden waypoints runs through a
        bundle's or transition's own geometry and is skipped, so it is not drawn twice
        (``BUNDLE_PLACEMENT.md`` section 12). The guard waypoints around such a stretch
        are never hidden, so the open air stub beside them is still drawn. Zero length
        sub-segments are skipped as well.

        :param ray: ``(origin, direction)`` of a pick ray. Sub-segments the ray cannot hit
                    are then left out, before their placement is built. None yields all.
        :type ray: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`] | None

        :returns: Yields ``(position, angle, scale, length)`` for each sub-segment.
        :rtype: collections.abc.Iterator[tuple[~harness_designer.geometry.point.Point, ~harness_designer.geometry.angle.angle.Angle, ~harness_designer.geometry.point.Point, float]]
        """

        width = self._scale.x
        thickness = self._scale.y
        hidden_ids = self._hidden_waypoint_ids

        reach = 0.0
        if ray is not None:
            (x1, y1, _z1), (x2, y2, _z2) = self._vbo.local_aabb
            # the farthest the drawn cross section gets from the segment, with a margin for rounding
            reach = 1.01 * math.hypot(float(max(abs(x1), abs(x2)) * width), float(max(abs(y1), abs(y2)) * thickness))

        # Aligned with self._segments() below -- both read the live drag
        # overlay while one is open, not the saved path (see
        # mixins.WireTypeMixin._live_waypoint_points).
        point_ids = [self.start_position.db_id[:-2]]
        point_ids.extend(self._live_waypoint_ids())
        point_ids.append(self.stop_position.db_id[:-2])

        for (seg_p1, seg_p2), id1, id2 in zip(self._segments(), point_ids, point_ids[1:]):
            if hidden_ids and id1 in hidden_ids and id2 in hidden_ids:
                continue

            seg_vec = seg_p2 - seg_p1
            seg_len = float(np.linalg.norm(seg_vec))
            if seg_len < 1e-6:
                continue

            if ray is not None and not self._ray_passes_near(ray[0], ray[1], seg_p1, seg_p2, reach):
                continue

            direction = seg_vec / seg_len
            seg_angle = self._rotation_from_direction(direction)
            seg_position = _point.Point(*seg_p1)
            seg_scale = _point.Point(width, thickness, seg_len)

            yield seg_position, seg_angle, seg_scale, seg_len

    @_debug.logfunc
    @_check_types.do
    def _compute_obb(self) -> None:
        """
        Set the oriented bounding box to the envelope of all sub-segments.

        A rotated box has no meaningful orientation for a bent wire, so this is the
        same axis aligned envelope as :meth:`_compute_aabb`, written as eight corners.
        It is conservative; :meth:`hit_test_step3` does the precise test.
        """

        if self._is_deleted:
            # the pool slot may belong to another object by now
            return

        if self._vbo is None:
            return

        corners = self._segment_world_corners()
        if corners is None:
            return

        mins = corners.min(axis=0)
        maxs = corners.max(axis=0)

        # Pool corner order (utils.bounding_boxes.compute_obb): 1 toggles x,
        # 3 toggles y, 4 toggles z -- see objects_schematic.wire.Wire.
        # _store_obb for what the AABB corner order did to picking.
        obb = np.array([
            [mins[0], mins[1], mins[2]], [maxs[0], mins[1], mins[2]],
            [maxs[0], maxs[1], mins[2]], [mins[0], maxs[1], mins[2]],
            [mins[0], mins[1], maxs[2]], [maxs[0], mins[1], maxs[2]],
            [maxs[0], maxs[1], maxs[2]], [mins[0], maxs[1], maxs[2]],
        ], dtype=np.float32)

        if self._obb is None:
            self._obb = self._obb_manager.read(self._obb_index)
            self._obb[:] = obb
        else:
            self._obb[:] = obb

    @_debug.logfunc
    @_check_types.do
    def _compute_aabb(self) -> None:
        """
        Set the axis aligned bounding box to the envelope of all sub-segments.
        """

        if self._is_deleted:
            # the pool slot may belong to another object by now
            return

        if self._vbo is None:
            return

        corners = self._segment_world_corners()
        if corners is None:
            return

        aabb = _utils.adjust_aabb(corners)
        self._aabb[:] = aabb

    @_check_types.do
    def _segment_world_corners(self) -> np.ndarray:
        """
        Get the world space box corners of every drawn sub-segment.

        When no sub-segment is drawable, such as for a wire whose points all coincide,
        the wire's start point is used so that the boxes are never left unset.

        :returns: Array of shape ``(8 * n, 3)``.
        :rtype: :class:`numpy.ndarray`
        """

        local_min = self._vbo.local_aabb[0]
        local_max = self._vbo.local_aabb[1]
        x1, y1, z1 = local_min
        x2, y2, z2 = local_max

        local_corners = np.array([
            [x1, y1, z1], [x1, y1, z2],
            [x1, y2, z1], [x1, y2, z2],
            [x2, y1, z1], [x2, y1, z2],
            [x2, y2, z1], [x2, y2, z2]
        ], dtype=np.float32)

        all_corners = []
        for seg_position, seg_angle, seg_scale, _seg_len in self._segment_transforms():
            corners = local_corners * seg_scale.as_numpy
            corners = corners @ seg_angle
            corners = corners + seg_position.as_numpy
            all_corners.append(corners)

        if not all_corners:
            # Every sub-segment is degenerate (start and stop, and any
            # waypoints between them, all coincide) -- a real state a
            # wire can transiently be in (e.g. a wire service loop's own
            # placeholder "gap" wire, deleted a moment after construction
            # -- see handlers.wire_service_loop_handler._split_wire_for_
            # loop). A point-sized box at the wire's own position is
            # still a valid, if trivial, bound -- returning None left obb/
            # aabb permanently unset (None) instead.
            point = self._p1.as_numpy
            return np.tile(point, (8, 1)).astype(np.float32)

        return np.concatenate(all_corners, axis=0)

    @_check_types.do
    def hit_test_step3(self, ray_origin: np.ndarray, ray_dir: np.ndarray) -> bool:
        """
        Test a ray against the mesh of every sub-segment.

        Each sub-segment is transformed on its own, since the wire has no single rigid
        transform.

        :param ray_origin: Start of the pick ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: Direction of the pick ray.
        :type ray_dir: :class:`numpy.ndarray`

        :returns: True when the ray hits the wire.
        :rtype: bool
        """

        if self._vbo is None:
            return False

        vertices_local = self._vbo.vertices.reshape(-1, 3)
        if len(vertices_local) % 3:
            return False

        for seg_position, seg_angle, seg_scale, _seg_len in self._segment_transforms((ray_origin, ray_dir)):
            ray_object = ray_origin - seg_position.as_numpy

            vertices = (vertices_local * seg_scale.as_numpy) @ seg_angle
            verts = vertices.reshape(-1, 3, 3)

            if self._ray_triangles_intersect_vectorized(ray_object, ray_dir, verts):
                return True

        return self._handle_hit(ray_origin, ray_dir)

    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Add the wire to the frame's tube batch.

        The batch (``objects/mixins/tube.py``) draws all wires of a frame in one call
        once the canvas has drawn its objects. This runs once per wire per frame, so it
        is not type checked.

        :param shaders: The canvas's compiled shader programs. Not used.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        self._render_tubes()

    @_check_types.do
    def identify(self, material: _materials.GLMaterial | None) -> None:
        """
        Override the display material of the wire and of its stripe.

        The stripe is drawn over the wire, so without this a striped wire would keep its
        stripe color under a highlight.

        :param material: Highlight material, or None to restore the normal ones.
        :type material: :class:`~harness_designer.gl.materials.material.GLMaterial` | None
        """

        super().identify(material)

        if self._stripe_material is not None:
            if material is None:
                self._stripe_material = self._stripe_plain
            else:
                self._stripe_material = material

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Select or deselect the wire.

        :param flag: True to select.
        :type flag: bool
        """

        super().set_selected(flag)

    @staticmethod
    @_check_types.do
    def _rotation_from_direction(direction: np.ndarray) -> _angle.Angle:
        """
        Get the rotation that turns the +Z axis to a direction.

        The unit cylinder points along +Z.

        :param direction: Unit vector to align with.
        :type direction: :class:`numpy.ndarray`

        :returns: The rotation.
        :rtype: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

        # Unit cylinder points along +Z, rotate it to point along 'direction'
        z_axis = np.array([0.0, 0.0, 1.0], dtype=np.float32)

        # Handle special case: direction already aligned with Z (tight
        # epsilon -- this only exists to dodge the near-zero-length cross
        # product below, not to treat "close to vertical" as "vertical")
        dot = np.dot(z_axis, direction)
        if abs(dot - 1.0) < 1e-6:
            return _angle.Angle.from_quat([1.0, 0.0, 0.0, 0.0])  # Identity

        if abs(dot + 1.0) < 1e-6:
            # 180 degree rotation around X axis
            return _angle.Angle.from_quat([0.0, 1.0, 0.0, 0.0])

        # Calculate rotation axis and angle
        axis = np.cross(z_axis, direction)  # NOQA
        axis = axis / np.linalg.norm(axis)

        angle = math.acos(np.clip(dot, -1.0, 1.0))

        return _angle.Angle.from_axis_angle(axis, angle)

    @property
    @_check_types.do
    def bundle(self) -> "_bundle_3d.Bundle":
        """
        Bundle this wire belongs to.

        :returns: The bundle, or None.
        :rtype: :class:`~harness_designer.objects.objects_3d.bundle.Bundle`
        """

        return self._bundle

    @bundle.setter
    @_check_types.do
    def bundle(self, value: "_bundle_3d.Bundle") -> None:
        """
        Set the bundle this wire belongs to.

        Wires hold strong references to bundles as a sanity check.

        :param value: The bundle.
        :type value: :class:`~harness_designer.objects.objects_3d.bundle.Bundle`
        """

        self._bundle = value

    @property
    @_check_types.do
    def is_visible(self) -> bool:
        """
        Whether the wire is drawn.

        :returns: True when visible.
        :rtype: bool
        """

        return self._is_visible

    @is_visible.setter
    @_check_types.do
    def is_visible(self, value: bool) -> None:
        """
        Show or hide the wire.

        :param value: True to show the wire.
        :type value: bool
        """

        self._is_visible = value
        self.db_obj.is_visible_pegboard = value

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame", terminal: _Union["_terminal_facade.Terminal", None]=None, splice: _Union["_splice_facade.Splice", None]=None,
        extend_wire: tuple | None = None, add_to_wire: tuple | None = None, preset_part_id: bytes | None = None,
        mouse_pos: _point.Point | None = None
    ) -> _Union["_wire.Wire", None]:
        """
        Start a peg board wire placement session.

        This is the entry point for every way a session starts: the toolbar (all
        targets None, free space) or one context menu action (exactly one of
        *terminal*, *splice*, *extend_wire* or *add_to_wire*). The part is resolved
        first, asking through the part search dialog when needed and checking
        compatibility for a terminal or splice start. The new or existing wire then has
        its add session armed (see ``add_handlers.editor_pegboard.wire``).

        :param mainframe: The application main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param terminal: Terminal to start the wire on.
        :type terminal: :class:`~harness_designer.objects.terminal.Terminal` | None

        :param splice: Splice to start the wire on.
        :type splice: :class:`~harness_designer.objects.splice.Splice` | None

        :param extend_wire: ``(wire, end_point)`` to drag an existing wire's free end
                            further.
        :type extend_wire: tuple | None

        :param add_to_wire: ``(wire, end_point)`` to continue an existing wire from its
                            free end.
        :type add_to_wire: tuple | None

        :param preset_part_id: Part id to place in free space without asking, used by
                               "Add Wire" on an existing wire's menu.
        :type preset_part_id: bytes | None

        :param mouse_pos: Click position of the empty space menu; the wire's first point
                          is dropped there.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point` | None

        :returns: The wire, or None when nothing was started, such as after a cancelled
                  dialog or a declined compatibility question.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        canvas = mainframe.editor_pegboard.editor

        if preset_part_id is not None:
            return cls._start_free_space(mainframe, canvas, preset_part_id)

        from ...handlers import wire_handler as _wire_handler
        from ...ui.dialogs import part_search as _part_search
        from ...ui import editor_db as _editor_db

        if terminal is not None:
            initial_params = _wire_handler.terminal_wire_search_params(terminal)
            dlg = _part_search.SearchDialog(
                mainframe, _editor_db.WiresPage, mainframe.global_db.wires_table, 'Add Wire',
                initial_params=initial_params)

            if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                part_id = dlg.GetValue()
            else:
                part_id = None

            dlg.deleteLater()

            if part_id is None:
                return None

            return cls._start_from_terminal(mainframe, canvas, terminal, part_id)

        if splice is not None:
            initial_params = _wire_handler.splice_wire_search_params(splice)
            dlg = _part_search.SearchDialog(
                mainframe, _editor_db.WiresPage, mainframe.global_db.wires_table, 'Add Wire',
                initial_params=initial_params)

            if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                part_id = dlg.GetValue()
            else:
                part_id = None

            dlg.deleteLater()

            if part_id is None:
                return None

            return cls._start_from_splice(mainframe, canvas, splice, part_id)

        if extend_wire is not None:
            wire_obj, end_point = extend_wire
            return cls._start_extend_from_wire(mainframe, canvas, wire_obj, end_point)

        if add_to_wire is not None:
            wire_obj, end_point = add_to_wire
            return cls._start_add_to_wire(mainframe, canvas, wire_obj, end_point)

        part_id = mainframe.editor_db.editor.wires.GetSelection()
        if part_id is None:
            dlg = _part_search.SearchDialog(
                mainframe, _editor_db.WiresPage, mainframe.global_db.wires_table, 'Add Wire')

            if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                part_id = dlg.GetValue()
            else:
                part_id = None

            dlg.deleteLater()

            if part_id is None:
                return None

        facade = cls._start_free_space(mainframe, canvas, part_id)

        # Free-space start only: *mouse_pos* (the empty-space context menu's
        # own click) is where the wire's first point is dropped; the session
        # is then left armed for its second click as usual.
        if facade is not None and mouse_pos is not None:
            from ...add_handlers import base as _add_base

            _add_base.click_at(canvas, facade.objpegboard, mouse_pos)

        return facade

    @classmethod
    @_check_types.do
    def _start_from_terminal(cls, mainframe: "_ui.MainFrame", canvas: "_editor_pegboard.EditorPegboardPanel", terminal: "_terminal_facade.Terminal", part_id: bytes) -> _Union["_wire.Wire", None]:
        """
        Make a wire starting on a terminal and arm placement of its other end.

        It is the peg board counterpart of
        ``handlers.wire_handler.AddWireHandler._start_from_terminal``. An incompatible
        part is only used when the user confirms it.

        :param mainframe: The application main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param canvas: Peg board canvas the session runs on.
        :type canvas: :class:`~harness_designer.ui.editor_pegboard.editor_pegboard.EditorPegboardPanel`

        :param terminal: Terminal the wire starts on.
        :type terminal: :class:`~harness_designer.objects.terminal.Terminal`

        :param part_id: Catalog wire part id.
        :type part_id: bytes

        :returns: The new wire, or None when the user declined it.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        from ...handlers import wire_snap as _wire_snap
        from .. import wire as _wire_facade

        ptables = mainframe.project.ptables
        wire_part = mainframe.global_db.wires_table[part_id]

        ok, block_msg, _warning_msg = _wire_snap.check_terminal_compat(terminal, wire_part)
        if not ok:
            block_msg += '\n\nDo you want to use this wire?'
            button = QtWidgets.QMessageBox.question(mainframe, 'Incompatible Wire', block_msg)
            if button == QtWidgets.QMessageBox.StandardButton.No:
                return None

        start_circuit_id = terminal.db_obj.circuit_id

        placeholder_id = ptables.pjt_points_pegboard_table.insert(0.0, 0.0, 0.0).db_id

        initial_pos = terminal.db_obj.attach_position_pegboard
        stop_db = ptables.pjt_points_pegboard_table.insert(
            float(initial_pos.x), float(initial_pos.y), float(initial_pos.z))

        name = f'{wire_part.manufacturer.name} {wire_part.part_number}'

        # TODO: fix this so the start and stop points get properly set for the pegboard view
        wire_db = ptables.pjt_wires_table.insert(
            part_id, name, start_circuit_id,
            placeholder_id, stop_db.db_id,
            None, None, True, False, None, None, False)

        facade = _wire_facade.Wire(mainframe, wire_db)

        terminal.add_wire(facade, 'start')
        ptables.pjt_points_pegboard_table[placeholder_id].delete()

        return cls._arm(
            canvas, facade, part_id, phase=1, growing_point=facade.objpegboard.stop_position,
            start_circuit_id=start_circuit_id)

    @classmethod
    @_check_types.do
    def _start_from_splice(cls, mainframe: "_ui.MainFrame", canvas: "_editor_pegboard.EditorPegboardPanel", splice: "_splice_facade.Splice", part_id: bytes) -> _Union["_wire.Wire", None]:
        """
        Make a wire starting on a splice and arm placement of its other end.

        An incompatible part is only used when the user confirms it.

        :param mainframe: The application main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param canvas: Peg board canvas the session runs on.
        :type canvas: :class:`~harness_designer.ui.editor_pegboard.editor_pegboard.EditorPegboardPanel`

        :param splice: Splice the wire starts on.
        :type splice: :class:`~harness_designer.objects.splice.Splice`

        :param part_id: Catalog wire part id.
        :type part_id: bytes

        :returns: The new wire, or None when the user declined it.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        from ...handlers import wire_snap as _wire_snap
        from .. import wire as _wire_facade

        ptables = mainframe.project.ptables
        wire_part = mainframe.global_db.wires_table[part_id]

        ok, block_msg, _warning_msg = _wire_snap.check_splice_compat(splice, wire_part)
        if not ok:
            block_msg += '\n\nDo you want to use this wire?'
            button = QtWidgets.QMessageBox.question(mainframe, 'Incompatible Wire', block_msg)
            if button == QtWidgets.QMessageBox.StandardButton.No:
                return None

        start_point_id = splice.db_obj.branch_position_pegboard_id
        initial_pos = splice.objpegboard.wire_position

        stop_db = ptables.pjt_points_pegboard_table.insert(
            float(initial_pos.x), float(initial_pos.y), float(initial_pos.z))

        name = f'{wire_part.manufacturer.name} {wire_part.part_number}'

        # TODO: fix this so the start and stop points get properly set for the pegboard view
        wire_db = ptables.pjt_wires_table.insert(
            part_id, name, None,
            start_point_id, stop_db.db_id,
            None, None, True, False, None, None, False)

        facade = _wire_facade.Wire(mainframe, wire_db)

        splice.add_wire(facade)
        facade.set_sibling(splice, facade.objpegboard.start_position)

        return cls._arm(
            canvas, facade, part_id, phase=1, growing_point=facade.objpegboard.stop_position,
            start_circuit_id=None)

    @classmethod
    @_check_types.do
    def _start_extend_from_wire(cls, mainframe: "_ui.MainFrame", canvas: "_editor_pegboard.EditorPegboardPanel", wire_obj: "_wire.Wire", end_point: _point.Point) -> _Union["_wire.Wire", None]:
        """
        Arm a session that drags an existing wire's free end further out.

        No preview wire is made; the end moves along the direction of the wire.

        :param mainframe: The application main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param canvas: Peg board canvas the session runs on.
        :type canvas: :class:`~harness_designer.ui.editor_pegboard.editor_pegboard.EditorPegboardPanel`

        :param wire_obj: Wire being extended.
        :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

        :param end_point: The free end point, one of the wire's own end points.
        :type end_point: :class:`~harness_designer.geometry.point.Point`

        :returns: The wire, or None when it has no length to take a direction from.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        objpegboard = wire_obj.objpegboard
        start_np = objpegboard.start_position.as_numpy
        stop_np = objpegboard.stop_position.as_numpy
        is_start = end_point is objpegboard.start_position

        if is_start:
            endpoint_np = start_np
            seg = start_np - stop_np
        else:
            endpoint_np = stop_np
            seg = stop_np - start_np

        seg_len = float(np.linalg.norm(seg))
        if seg_len < 1e-8:
            return None

        from ...add_handlers.editor_pegboard import wire as _add_wire

        handler = _add_wire.Wire(
            canvas, wire_obj, wire_obj.db_obj.part_id, phase=1,
            start_circuit_id=wire_obj.db_obj.circuit_id,
            extension_mode=True, source_wire=wire_obj, source_point=end_point)

        handler._extension_dir = seg / seg_len  # NOQA
        handler._extension_origin = endpoint_np.copy()  # NOQA
        handler._extension_original_pos = endpoint_np.copy()  # NOQA

        wire_obj.objpegboard._active_handler = handler  # NOQA
        canvas.active_handler_obj = wire_obj.objpegboard

        return wire_obj

    @classmethod
    @_check_types.do
    def _start_add_to_wire(cls, mainframe: "_ui.MainFrame", canvas: "_editor_pegboard.EditorPegboardPanel", wire_obj: "_wire.Wire", end_point: _point.Point) -> _Union["_wire.Wire", None]:
        """
        Arm a session that continues an existing wire from its free end.

        That end becomes a permanent interior waypoint and the live preview goes on from
        a new point there. The wire is real and registered the whole time.

        :param mainframe: The application main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param canvas: Peg board canvas the session runs on.
        :type canvas: :class:`~harness_designer.ui.editor_pegboard.editor_pegboard.EditorPegboardPanel`

        :param wire_obj: Wire being continued.
        :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

        :param end_point: The free end point, one of the wire's own end points.
        :type end_point: :class:`~harness_designer.geometry.point.Point`

        :returns: The wire.
        :rtype: :class:`~harness_designer.objects.wire.Wire`
        """

        from ...add_handlers.editor_pegboard import wire as _add_wire

        handler = _add_wire.Wire(
            canvas, wire_obj, wire_obj.db_obj.part_id, phase=1, growing_point=end_point,
            preexisting_wire=True, start_circuit_id=wire_obj.db_obj.circuit_id)

        wire_obj.objpegboard._active_handler = handler  # NOQA
        canvas.active_handler_obj = wire_obj.objpegboard

        handler._commit_growing_point_as_waypoint()  # NOQA

        return wire_obj

    @classmethod
    @_check_types.do
    def _start_free_space(cls, mainframe: "_ui.MainFrame", canvas: "_editor_pegboard.EditorPegboardPanel", part_id: bytes) -> _Union["_wire.Wire", None]:
        """
        Make a preview wire in free space and arm placement of its start.

        The rows are made right away at placeholder points; the wire stays hidden until
        the first click sets the start, or it would be drawn from the origin to the
        pointer.

        :param mainframe: The application main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param canvas: Peg board canvas the session runs on.
        :type canvas: :class:`~harness_designer.ui.editor_pegboard.editor_pegboard.EditorPegboardPanel`

        :param part_id: Catalog wire part id.
        :type part_id: bytes

        :returns: The new wire.
        :rtype: :class:`~harness_designer.objects.wire.Wire`
        """

        from .. import wire as _wire_facade

        ptables = mainframe.project.ptables
        wire_part = mainframe.global_db.wires_table[part_id]

        start_db = ptables.pjt_points_pegboard_table.insert(0.0, 0.0, 0.0)
        stop_db = ptables.pjt_points_pegboard_table.insert(0.0, 0.0, 0.0)

        name = f'{wire_part.manufacturer.name} {wire_part.part_number}'

        # TODO: fix this so the start and stop points get properly set for the pegboard vi
        wire_db = ptables.pjt_wires_table.insert(
            part_id, name, None,
            start_db.db_id, stop_db.db_id,
            None, None, True, False, None, None, False)

        facade = _wire_facade.Wire(mainframe, wire_db)

        # hidden until the first click sets the start: the stop point stays at the origin through phase 0, so a visible
        # wire would be drawn from the origin to the cursor (the session shows it once the end being placed follows the cursor)
        facade.objpegboard.is_visible = False

        return cls._arm(
            canvas, facade, part_id, phase=0, growing_point=facade.objpegboard.start_position,
            start_circuit_id=None)

    @classmethod
    @_check_types.do
    def _arm(cls, canvas: "_editor_pegboard.EditorPegboardPanel", facade: "_wire.Wire", part_id: bytes, phase: int,
             growing_point: _point.Point, start_circuit_id) -> "_wire.Wire":
        """
        Create an add session for a wire and make it the canvas's active one.

        :param canvas: Peg board canvas the session runs on.
        :type canvas: :class:`~harness_designer.ui.editor_pegboard.editor_pegboard.EditorPegboardPanel`

        :param facade: Wire being placed.
        :type facade: :class:`~harness_designer.objects.wire.Wire`

        :param part_id: Catalog wire part id.
        :type part_id: bytes

        :param phase: Session phase: 0 places the start, 1 places the far end.
        :type phase: int

        :param growing_point: End point that follows the pointer.
        :type growing_point: :class:`~harness_designer.geometry.point.Point`

        :param start_circuit_id: Circuit of the wire's start, or None.

        :returns: The wire.
        :rtype: :class:`~harness_designer.objects.wire.Wire`
        """

        from ...add_handlers.editor_pegboard import wire as _add_wire

        handler = _add_wire.Wire(
            canvas, facade, part_id, phase=phase, growing_point=growing_point,
            start_circuit_id=start_circuit_id)

        facade.objpegboard._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.objpegboard

        return facade

    @_check_types.do
    def get_context_menu(self) -> "WireMenu":
        """
        Build the right click menu of this wire.

        :returns: The menu.
        :rtype: :class:`WireMenu`
        """

        return WireMenu(self.pegboard.editor, self)

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Handle a mouse event while dragging, placing or routing this wire.

        It replaces the generic single position drag. A drag on a waypoint handle moves
        that waypoint. A press on the body of the selected wire plans a segment local
        drag (see ``drag_handlers.editor_pegboard.wire_route``), which moves a free end,
        a waypoint pair or nothing. A drop on an eligible bundle end or transition
        branch starts a routing session, and a snap made during the drag is committed on
        release (the commit still writes the 3D columns only).

        The add session, the routing session and the drag share the one
        ``_active_handler`` slot and are told apart by its type, since they are called
        differently.

        :param last_pos: Mouse position of the previous event, in canvas pixels.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Mouse position of this event, in canvas pixels.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: True when the mouse moved while the button was held.
        :type had_motion: bool

        :param interaction_type: Which button action happened.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the pointer, or None.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` |
                              None

        :returns: True when the event was consumed.
        :rtype: bool
        """

        from ...add_handlers.editor_pegboard import wire as _add_wire  # NOQA -- avoid a cycle at import time
        from ...handlers import wire_routing_drag as _wire_routing_drag  # NOQA -- avoid a cycle at import time

        if self._waypoint_drag:
            return self._handle_waypoint_drag(last_pos, current_pos, interaction_type)

        if isinstance(self._active_handler, (_add_wire.Wire, _wire_routing_drag.RouteSession)):
            # A local reference, not another read of self._active_handler below
            # -- a right click with nothing left to undo cancels the session,
            # which deletes this wire's own facade; BaseVar's generic delete()
            # sees self._active_handler is this same handler and clears it AND
            # calls its own delete() (idempotent -- cancel() already ran) right
            # there, all before this call even returns. Reading self.
            # _active_handler again afterward would find None -- checked
            # AttributeError, confirmed live 2026-09-21 (Kevin) -- ask the
            # handler itself, and only clear the slot if nothing already did.
            handler = self._active_handler
            handled = handler(
                last_pos, current_pos, had_motion, interaction_type, clicked_object)

            if handler.is_finished and self._active_handler is handler:
                self._active_handler = None

            return handled

        if self._active_handler is not None:
            from ...drag_handlers.editor_pegboard import wire_route as _wire_route  # NOQA -- avoid a cycle at import time

            if interaction_type is _interaction.MouseInteraction.MOVE:
                self._active_handler(current_pos - last_pos, current_pos)
                return True

            if interaction_type is _interaction.MouseInteraction.LEFT_UP:
                handler = self._active_handler

                if isinstance(handler, _wire_route.WireRoute) and handler.drop_hit is not None:
                    # Dropped on an eligible bundle end/transition branch
                    # (BUNDLE_PLACEMENT.md section 12) -- route instead of
                    # just leaving the ordinary bend in place. anchor is
                    # the path point nearest the original click, moved
                    # rigidly with the dragged pair all drag long -- still
                    # resolves to the originally-grabbed section (see
                    # handlers.wire_routing_handler.route_wire's own
                    # docstring on what grabbed_position needs to be).
                    hit = handler.drop_hit
                    grabbed_position = handler.anchor.as_numpy
                    canvas = handler.canvas
                    handler.delete()
                    self._active_handler = None

                    session = _wire_routing_drag.begin_route(
                        canvas, self.parent, grabbed_position, hit, 'pegboard')
                    if session is not None:
                        self._active_handler = session

                    return True

                if handler.snap_point is not None and handler.snapped_kind is not None:
                    # KNOWN GAP (see handlers.wire_drag_base's own module
                    # docstring): commit_snap/Terminal.add_wire/Splice.
                    # add_wire are still 3D-only -- this writes the
                    # connection via *_position3d columns regardless of
                    # which view's drag produced the snap. The live
                    # in-drag teleport-onto-a-probe already works
                    # correctly for peg-board; only this final commit
                    # step doesn't yet.
                    from ...handlers import wire_snap as _wire_snap  # NOQA -- avoid a cycle at import time
                    # commit_snap's own `end` parameter stays a string --
                    # reconstruct it here, once, right at this boundary.
                    end = 'start' if handler.snap_point is self.start_position else 'stop'
                    _wire_snap.commit_snap(
                        self.parent.mainframe, self.parent, end,
                        handler.snapped_kind, handler.snapped_target)

                handler.delete()
                self._active_handler = None
                # No real drag happened -- let a plain click-release fall
                # through to the default select/deselect toggle instead of
                # being eaten here (see objects_3d.base_3d.handle_interaction).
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

        from ...drag_handlers.editor_pegboard import wire_route as _wire_route  # NOQA -- avoid a cycle at import time

        plan = _wire_route.WireRoute.plan_wire_drag(self.parent.mainframe.project, self.parent, current_pos)
        if plan is None:
            return False

        self._active_handler = _wire_route.WireRoute(self.pegboard.editor, self.parent, plan)
        return True


class WireMenu(QtWidgets.QMenu):
    """
    Right click menu of a wire on the peg board.

    It offers adding and deleting layouts, adding a marker or another wire,
    extending or continuing a free end, adding a terminal, bundling, circuit
    tracing, selection, deletion and properties. Splices and service loops are left
    out because their peg board views have no placement flow yet.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_pegboard.EditorPegboardPanel", selected: "Wire"):
        """
        Build the menu entries for a wire.

        The entries that act on a free end are only enabled when the right click was
        near one.

        :param canvas: Peg board canvas the menu belongs to.
        :type canvas: :class:`~harness_designer.ui.editor_pegboard.editor_pegboard.EditorPegboardPanel`

        :param selected: Wire view that was right clicked.
        :type selected: :class:`Wire`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        action = self.addAction('Add Layout')
        action.triggered.connect(self.on_add_handle)

        action = self.addAction('Delete Layout')
        action.setEnabled(bool(selected._waypoint_points))  # NOQA
        action.setToolTip('Remove the waypoint nearest the right click')
        action.triggered.connect(self.on_delete_layout)

        action = self.addAction('Add Marker')
        action.triggered.connect(self.on_add_marker)

        # 'Add Splice'/'Add Wire Service Loop' deliberately omitted here --
        # objects_pegboard.splice.Splice/objects_pegboard.wire_service_loop.
        # WireServiceLoop have no start_add of their own yet (unlike their
        # objects_3d counterparts), so offering these actions in the
        # peg-board view would crash immediately on click. Add them back
        # once those classes gain a peg-board placement flow.

        action = self.addAction('Add Wire')
        action.triggered.connect(self.on_add_wire)

        self.addSeparator()

        from ...drag_handlers.editor_pegboard import wire as _wire_pegboard  # NOQA -- avoid a cycle at import time

        wire = selected.parent
        click_pos = selected._context_menu_click_pos  # NOQA
        free_end = _wire_pegboard.Wire.pick_free_end(wire.mainframe, wire, click_pos)

        action = self.addAction('Extend Wire')
        action.setEnabled(free_end is not None)
        action.triggered.connect(self.on_extend_wire)

        action = self.addAction('Add to Wire')
        action.setEnabled(free_end is not None)
        action.triggered.connect(self.on_add_to_wire)

        can_add_terminal = False
        if free_end is wire.objpegboard.start_position:
            can_add_terminal = wire.start_sibling is None
        elif free_end is wire.objpegboard.stop_position:
            can_add_terminal = wire.stop_sibling is None

        action = self.addAction('Add Terminal')
        action.setEnabled(can_add_terminal)
        action.triggered.connect(self.on_add_terminal)

        self.addSeparator()
        action = self.addAction('Add to Bundle')
        action.triggered.connect(self.on_add_to_bundle)

        self.addSeparator()
        action = self.addAction('Trace Circuit')
        action.triggered.connect(self.on_trace_circuit)

        action = self.addAction('Select')
        action.triggered.connect(self.on_select)

        self.addSeparator()
        action = self.addAction('Delete')
        action.triggered.connect(self.on_delete)

        self.addSeparator()
        action = self.addAction('Properties')
        action.triggered.connect(self.on_properties)

    @_check_types.do
    def _midpoint(self) -> _point.Point:
        """
        Get the middle of the straight line between the wire's end points.

        :returns: The midpoint.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        line = _line.Line(self.selected.start_position,
                          self.selected.stop_position)

        return line.point_from_start(line.length() / 2.0)

    @_check_types.do
    def on_add_handle(self) -> None:
        """
        Start placing a new waypoint on this wire.

        The preview starts at the point of the wire that was right clicked, or at the
        midpoint when no click was recorded, and follows the pointer until the next
        click.
        """

        from . import wire_layout as _wire_layout_3d

        mainframe = self.selected.parent.mainframe
        wire = self.selected.parent

        click_pos = self.selected._context_menu_click_pos  # NOQA
        initial_pos = None
        if click_pos is not None:
            initial_pos, _angle, _insert_idx = self.selected.get_closest_point(click_pos)

        if initial_pos is None:
            # No click captured -- fall back to the wire's own midpoint.
            initial_pos = self._midpoint()

        @_check_types.do
        def _do() -> None:
            """
            Start the layout placement once the menu has closed.
            """

            _wire_layout_3d.WireLayout.start_add(mainframe, wire, initial_pos)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_delete_layout(self) -> None:
        """
        Remove the waypoint nearest the right click that opened this menu.
        """

        self.selected.delete_closest_waypoint(self.selected._context_menu_click_pos)  # NOQA

    @_check_types.do
    def on_add_marker(self) -> None:
        """
        Add a wire marker to this wire.

        It goes at the point that was right clicked, or at the midpoint when no click
        was recorded.
        """

        @_check_types.do
        def _do() -> None:
            """
            Ask for the marker part and create the marker once the menu has closed.
            """

            from .. import wire_marker as _wire_marker_obj

            mainframe = self.selected.parent.mainframe

            part_id = _menu_ops.get_part_id(
                mainframe, mainframe.editor_db.editor.wire_markers,
                mainframe.global_db.wire_markers_table, 'Add Wire Marker')

            if part_id is None:
                return

            click_pos = self.selected._context_menu_click_pos  # NOQA
            position = None
            if click_pos is not None:
                position, _angle, _idx = self.selected.get_closest_point(click_pos)

            if position is None:
                position = self._midpoint()

            from ...handlers import wire_topology as _wire_topology

            # *position* is on the board; the 3D and schematic points go the same
            # fraction of the way along the wire's route in those views
            wire_row = self.selected.db_obj

            board_path = [self.selected.start_position.as_numpy]
            board_path.extend(point.as_numpy for point in self.selected._live_waypoint_points())  # NOQA
            board_path.append(self.selected.stop_position.as_numpy)

            path_3d = [wire_row.start_position3d.as_numpy]
            path_3d.extend(waypoint.point.as_numpy for waypoint in wire_row.waypoints3d)
            path_3d.append(wire_row.stop_position3d.as_numpy)

            path_2d = [wire_row.start_position2d.as_numpy]
            path_2d.extend(waypoint.point.as_numpy for waypoint in wire_row.waypoints2d)
            path_2d.append(wire_row.stop_position2d.as_numpy)

            board_length = _wire_topology.path_length(board_path)
            fraction = 0.0

            if board_length > 0.0:
                fraction = _wire_topology.distance_along(board_path, position.as_numpy) / board_length

            point_3d = _wire_topology.point_along(path_3d, fraction * _wire_topology.path_length(path_3d))
            point_2d = _wire_topology.point_along(path_2d, fraction * _wire_topology.path_length(path_2d))

            ptables = mainframe.project.ptables
            p3d = ptables.pjt_points3d_table.insert(*point_3d.tolist())
            p2d = ptables.pjt_points2d_table.insert(*point_2d.tolist())

            db_obj = ptables.pjt_wire_markers_table.insert(
                p2d.db_id, p3d.db_id, wire_row.db_id, part_id, '')

            board_point = db_obj.position_pegboard

            with board_point:
                board_point.x, board_point.y, board_point.z = position.as_float

            marker = _wire_marker_obj.WireMarker(mainframe, db_obj)
            mainframe.project.add_wire_marker(marker)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_wire(self) -> None:
        """
        Start placing another wire of the same part.
        """

        mainframe = self.selected.parent.mainframe
        part_id = self.selected.db_obj.part_id

        @_check_types.do
        def _do() -> None:
            """
            Start the placement once the menu has closed.
            """

            Wire.start_add(mainframe, preset_part_id=part_id)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_extend_wire(self) -> None:
        """
        Drag this wire's free end further in its own direction.

        No waypoint or layout is added.
        """

        from ...drag_handlers.editor_pegboard import wire as _wire_pegboard  # NOQA -- avoid a cycle at import time

        mainframe = self.selected.parent.mainframe
        wire = self.selected.parent
        click_pos = self.selected._context_menu_click_pos  # NOQA

        end_point = _wire_pegboard.Wire.pick_free_end(mainframe, wire, click_pos)
        if end_point is None:
            return

        @_check_types.do
        def _do() -> None:
            """
            Start the extension once the menu has closed.
            """

            Wire.start_add(mainframe, extend_wire=(wire, end_point))

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_terminal(self) -> None:
        """
        Put a new terminal, not in a cavity, on this wire's free end.
        """

        from ...drag_handlers.editor_pegboard import wire as _wire_pegboard  # NOQA -- avoid a cycle at import time
        from ..objects_3d import terminal as _terminal_3d

        mainframe = self.selected.parent.mainframe
        wire = self.selected.parent
        click_pos = self.selected._context_menu_click_pos  # NOQA

        end_point = _wire_pegboard.Wire.pick_free_end(mainframe, wire, click_pos)
        if end_point is None:
            return

        @_check_types.do
        def _do() -> None:
            """
            Add the terminal once the menu has closed.
            """

            _terminal_3d.Terminal.add_at_wire_end(mainframe, wire, end_point)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_to_wire(self) -> None:
        """
        Continue this wire from its free end, leaving a waypoint there.
        """

        from ...drag_handlers.editor_pegboard import wire as _wire_pegboard  # NOQA -- avoid a cycle at import time

        mainframe = self.selected.parent.mainframe
        wire = self.selected.parent
        click_pos = self.selected._context_menu_click_pos  # NOQA

        end_point = _wire_pegboard.Wire.pick_free_end(mainframe, wire, click_pos)
        if end_point is None:
            return

        @_check_types.do
        def _do() -> None:
            """
            Start the continuation once the menu has closed.
            """

            Wire.start_add(mainframe, add_to_wire=(wire, end_point))

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_to_bundle(self) -> None:
        """
        Add this wire to the closest bundle in the project.

        Membership only exists on a wire's 3D view, since the peg board bundle has no
        way to add wires, so the 3D views of the wire and the bundle are used.
        """

        mainframe = self.selected.parent.mainframe
        midpoint = self._midpoint()
        wire_obj3d = self.selected.parent.obj3d

        closest = None
        closest_distance = None

        for bundle in mainframe.project.bundles:
            b_line = _line.Line(bundle.obj3d.start_position,
                                bundle.obj3d.stop_position)
            b_mid = b_line.point_from_start(b_line.length() / 2.0)

            distance = _line.Line(midpoint, b_mid).length()

            if closest_distance is None or distance < closest_distance:
                closest_distance = distance
                closest = bundle

        if closest is None:
            return

        closest.obj3d.add_wire(wire_obj3d)
        wire_obj3d.bundle = closest.obj3d

        mainframe.editor3d.Refresh()

    @_check_types.do
    def on_trace_circuit(self) -> None:
        """
        Highlight every object on this wire's circuit.
        """

        _menu_ops.trace_circuit(self.selected)

    @_check_types.do
    def on_select(self) -> None:
        """
        Make this wire the active selection.
        """

        _menu_ops.select_object(self.selected)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this wire from the project.
        """

        _menu_ops.delete_object(self.selected)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Show this wire's properties in the object editor.
        """

        _menu_ops.show_properties(self.selected)
