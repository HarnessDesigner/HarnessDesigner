# © 2025-2026 Kevin G. Schlosser

"""
The 3D view of a wire, its placement entry points and its context menu.

A wire is drawn as one tube per section of its path (start, interior waypoints,
stop). This module holds:

* :class:`Wire`: The view, including drawing bounds, hit testing, dragging and
                 every way a 3D wire placement session can start.
* :class:`WireMenu`: The wire's right click menu.
"""

from typing import TYPE_CHECKING, Union as _Union

import math
from collections.abc import Iterator

import numpy as np
from PySide6 import QtWidgets
from PySide6 import QtCore

from ...geometry import point as _point
from ...geometry import angle as _angle
from ...geometry import line as _line
from . import base_3d as _base_3d
from . import menu_ops as _menu_ops
from ...gl.canvas_base import interaction as _interaction
from ...shapes import cylinder as _cylinder
from ...shapes import sphere as _sphere
from ...gl import materials as _materials
from ... import color as _color
from ... import config as _config
from ... import utils as _utils
from . import mixins as _mixins
from ..mixins import tube as _tube
from ..mixins import waypoint_handles as _handles
from ... import check_types as _check_types
from ... import step_batch as _step_batch
from ...crash_dump import Attr, capturable

if TYPE_CHECKING:
    from ...ui.editor_3d import editor_3d as _editor_3d
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_cable as _pjt_cable
    from ...database.project_db import pjt_wire as _pjt_wire
    from .. import cable as _cable
    from .. import wire as _wire
    from ...gl import shaders as _shaders
    from ... import ui as _ui
    from .. import terminal as _terminal_facade
    from .. import splice as _splice_facade
    from . import bundle as _bundle_3d


Config = _config.Config.editor_3d

_CABLE_NOT_ATTACHED = ('A cable is not attached to a terminal or a splice itself: its conductors are, once the cable has '
                       'been split. Place the cable in free space.')


@capturable()
class Wire(_base_3d.Base3D, _mixins.WireTypeMixin, _tube.TubeMixin, _handles.WaypointOwnerMixin):
    """
    The 3D view of a wire.

    The path runs from the start point through the waypoints to the stop point, and
    each section is drawn as its own tube. Sections that run through a bundle or a
    transition are left out. Drawing, stripes and twisted conductors come from
    :class:`~harness_designer.objects.mixins.tube.TubeMixin`, waypoint handles from
    :class:`~harness_designer.objects.mixins.waypoint_handles.WaypointOwnerMixin`.

    ``_has_bare_ends`` is set so an end that crimps into a terminal is drawn as the
    bare conductor. ``_floor_projection_enabled`` is off because a wire casts the
    outline of its drawn path on the floor, not a rectangle per section.

    ``bundle`` is the bundle view holding the wire, if any.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_p1', severity=2),
        Attr('_p2', severity=2),
        Attr('_length', severity=2),
        Attr('_bundle', severity=2),
        Attr('_stripe_material', severity=2),
    )

    parent: "_wire.Wire" = None
    db_obj: "_pjt_wire.PJTWire" = None

    # the end of a wire that crimps into a terminal is drawn as the bare conductor (objects/mixins/tube.py)
    _has_bare_ends = True

    # it casts the outline of its drawn path on the floor, not a rectangle per section
    _floor_projection_enabled = False

    @_check_types.do
    def __init__(self, parent: _Union["_wire.Wire", "_cable.Cable"],
                 db_obj: _Union["_pjt_wire.PJTWire", "_pjt_cable.PJTCable"]):
        """
        Read the wire's part and path and build its view.

        The waypoints are bound and the real geometry computed last, since ``db_obj``
        is only usable once the base initialiser has run.

        :param parent: The wire wrapper object this view belongs to.
        :type parent: :class:`~harness_designer.objects.wire.Wire` | :class:`~harness_designer.objects.cable.Cable`

        :param db_obj: The wire's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` | :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`
        """

        with parent.mainframe.editor3d.context:
            self._stripe_material = None
            # the sections' corners while _update_scale makes both boxes from them
            self._corners = None

            # None for a wire that is not a twisted pair / triple, else a TwistLook
            self._twist = None
            self._init_tubes()

            self._part = db_obj.part
            color = self._part.color.ui
            stripe_color = self._part.stripe_color

            # across and through the cross-section: the same for a wire (a round tube at its od_mm); a cable view sizes a flat
            # ribbon differently
            width, thickness = self._trunk_size(self._part)
            diameter = width

            # Wires hold strong references to bundles as a sanity check
            self._bundle = None

            material = _materials.Plastic(color)

            # Bare-conductor look for whichever end segment(s) crimp into a
            # terminal (see render()) -- conductor_dia_mm already falls back
            # to an AWG-derived estimate when the wire_size_dia column is
            # NULL; od_mm * 2/3 is the final fallback for a part missing both,
            # per the same ratio a stranded conductor's copper core typically
            # is of its own fully-insulated OD.
            conductor_dia = self._part.conductor_dia_mm
            if not conductor_dia:
                conductor_dia = diameter * (2.0 / 3.0)

            self._conductor_dia = conductor_dia
            self._conductor_material = _materials.Polished(self._part.core_material.color.ui)

            self._twist = self._make_look(diameter)

            self._p1 = db_obj.start_position3d
            self._p2 = db_obj.stop_position3d

            # Live Point objects for every interior waypoint (idx order),
            # kept in sync with the DB via refresh_waypoints() -- called by
            # whichever handler adds/removes/reorders this wire's own
            # waypoints (handlers.wire_layout_handler, handlers.wire_handler,
            # objects.terminal.Terminal.add_wire).
            self._waypoint_points: list[_point.Point] = []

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

            vbo = _cylinder.create_vbo()
            angle = _angle.Angle()

            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

            # the stripe is a material of the conductor, drawn by the tube mixin (objects/mixins/tube.py), not an object
            if stripe_color is not None:
                self._stripe_material = _materials.Plastic(stripe_color.ui)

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

        :returns: The row's own setting, or the editor's ``smooth_wires`` default when
                  the row has none.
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
        Store the smoothing setting on the view and on the database row.

        :param value: ``True`` or ``False``, or ``None`` to follow the editor's
                      default.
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
        The length of the wire along its whole path.

        :returns: Length in mm.
        :rtype: float
        """

        return self._length

    @_check_types.do
    def _calc_length(self) -> float:
        """
        The straight line distance from start to stop.

        This only sizes the wire's initial scale before the base initialiser runs
        (``db_obj`` is not usable yet, so the waypoints can't be read).
        :meth:`_recalculate_geometry` replaces it with the true length of the path.

        :returns: Distance in mm.
        :rtype: float
        """

        x1, y1, z1 = self._p1.as_numpy.tolist()
        x2, y2, z2 = self._p2.as_numpy.tolist()

        dx = x2 - x1
        dy = y2 - y1
        dz = z2 - z1

        return math.sqrt(dx * dx + dy * dy + dz * dz)

    @_check_types.do
    def _bind_waypoints(self) -> None:
        """
        Bind the position callback to the current waypoints.

        The callback is removed from the previously bound points first. The waypoint
        rows are kept referenced, since a point writes its moves back to its row through
        a weak callback: a move is only saved while something holds the row, and a
        cable's waypoints have no layout to hold them. The ids of the waypoints hidden
        inside a bundle or transition are refreshed here too, so never per frame.
        """

        for point in self._waypoint_points:
            point.unbind(self._update_position)

        # The rows are kept: a point writes its moves back to its row through a weak callback, so a move is saved only while
        # something holds the row. A waypoint that has a layout is held by it; a cable's has none, so this is what saves its moves.
        self._waypoint_rows = list(self.db_obj.waypoints3d)
        self._waypoint_points = [row.point for row in self._waypoint_rows]

        for point in self._waypoint_points:
            point.bind(self._update_position)

        from ...handlers import wire_topology as _wire_topology  # NOQA -- avoid a cycle at import time

        self._hidden_waypoint_ids = _wire_topology.hidden_waypoint_ids(self.db_obj, '3d')

    @_check_types.do
    def refresh_waypoints(self) -> None:
        """
        Catch up after the wire's waypoint rows changed.

        Handlers call this after adding, removing or reordering waypoints. It rebinds
        the callbacks, recomputes the geometry, repaints and registers the wire's slack
        handler again.
        """

        self._bind_waypoints()
        self._recalculate_geometry()
        self.editor3d.Refresh()

        # The wire's own slack-handler safety net needs the same
        # refresh -- its own bound callbacks must match whatever is
        # actually in the route now, same reason _bind_waypoints()
        # itself just re-ran (see handlers.wire_slack_handler).
        self.parent._slack_handler.register_3d()  # NOQA

    @property
    @_check_types.do
    def start_position(self) -> _point.Point:
        """
        The wire's start point.

        :returns: The live point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._p1

    @property
    @_check_types.do
    def stop_position(self) -> _point.Point:
        """
        The wire's stop point.

        :returns: The live point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._p2

    @_check_types.do
    def is_housing_attached(self) -> bool:
        """
        Test whether either end sits on a cavity's or terminal's wire point.

        The points compared are every cavity's wire position and every terminal's wire
        and attach positions in the project. Such a wire's position comes from its
        housing, so it must not be dragged on its own. The ``*_raw`` ids are used so
        that asking never creates a point that does not exist yet.

        :returns: ``True`` when an end is one of those points.
        :rtype: bool
        """

        start_id = self._p1.db_id[:-2]
        stop_id = self._p2.db_id[:-2]
        ids = {start_id, stop_id}

        project = self.mainframe.project

        for cavity in project.cavities:
            if cavity.db_obj.wire_position3d_id_raw in ids:
                return True

        for terminal in project.terminals:
            if terminal.db_obj.wire_position3d_id_raw in ids:
                return True
            if terminal.db_obj.attach_position3d_id_raw in ids:
                return True

        return False

    @_check_types.do
    def set_start_position(self, point: _point.Point) -> None:
        """
        Repoint the wire's start to another point.

        This is not a merge (see ``Point.attach`` for that): the old point is left on
        its own, for example about to become a permanent interior waypoint, and
        ``point`` must already be where the start should be, since nothing moves it.

        :param point: The new start point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._p1.unbind(self._update_position)
        self._p1 = point
        self._p1.bind(self._update_position)
        self._recalculate_geometry()

    @_check_types.do
    def set_stop_position(self, point: _point.Point) -> None:
        """
        Repoint the wire's stop to another point.

        See :meth:`set_start_position`.

        :param point: The new stop point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._p2.unbind(self._update_position)
        self._p2 = point
        self._p2.bind(self._update_position)
        self._recalculate_geometry()

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
        """
        Recompute the geometry as for a moved point.

        :param angle: The angle that changed; not used.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        self._update_position(None)

    @staticmethod
    @_check_types.do
    def _trunk_size(part) -> tuple[float, float]:
        """
        How wide and how thick the tube is drawn.

        A wire is round at its part's ``od_mm``. A cable view overrides this, since a
        ribbon is flat.

        :param part: The wire's catalog part.
        :type part: 

        :returns: ``(width, thickness)`` in mm.
        :rtype: tuple[float, float]
        """

        return part.od_mm, part.od_mm

    @_check_types.do
    def reload_conductor_colors(self) -> None:
        """
        Draw a cable lead again after its conductor's colours were edited.

        A lead takes its colour and stripe colour from its conductor row through
        ``PJTWire.part``. A stripe that was added or removed needs the wire made again.
        """

        part = self.db_obj.part
        self._part = part
        self._material = _materials.Plastic(part.color.ui)
        self._gpu_look = None
        self._twist_plan = None

        stripe_color = part.stripe_color

        if self._stripe_material is not None and stripe_color is not None:
            self._stripe_material = _materials.Plastic(stripe_color.ui)

        self.editor3d.Refresh()

    @_check_types.do
    def reload_part(self) -> None:
        """
        Draw the wire again after its row was given another catalog part.
        """

        part = self.db_obj.part
        self._part = part

        width, thickness = self._trunk_size(part)

        conductor_dia = part.conductor_dia_mm
        if not conductor_dia:
            conductor_dia = width * (2.0 / 3.0)

        self._conductor_dia = conductor_dia
        self._conductor_material = _materials.Polished(part.core_material.color.ui)
        self._material = _materials.Plastic(part.color.ui)

        stripe_color = part.stripe_color
        if stripe_color is None:
            self._stripe_material = None
        else:
            self._stripe_material = _materials.Plastic(stripe_color.ui)

        self._twist = self._make_look(width)
        self._gpu_look = None

        self._scale.x = width
        self._scale.y = thickness
        self._recalculate_geometry()

        self.editor3d.Refresh()

    @_check_types.do
    def _endpoint_diameter(self) -> float:
        """
        The diameter used at the wire's ends.

        :returns: The part's outside diameter in mm.
        :rtype: float
        """

        return self.db_obj.part.od_mm

    @_check_types.do
    def _recalculate_geometry(self) -> None:
        """
        Recompute the total length, overall angle, OBB and AABB from the path.

        Each section's own position, angle and scale are computed when drawing and hit
        testing; this only maintains the aggregate values other code reads (``length``,
        ``scale``, ``angle``, ``obb``, ``aabb``). The angle is that of the straight
        line from start to stop. Nothing is changed when the path is shorter than
        0.001 mm.
        """

        self._twist_plan = None

        segments = self._segments()

        total_length = 0.0
        for seg_p1, seg_p2 in segments:
            total_length += float(np.linalg.norm(seg_p2 - seg_p1))

        if total_length < 0.001:
            return

        self._length = total_length
        # Setting the length also computes the OBB and AABB: it fires _update_scale. (Calling _compute_obb and
        # _compute_aabb here as well did all of it a second time.)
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

    @_check_types.do
    def _update_scale(self, scale: _point.Point) -> None:
        """
        Do the base scale update, computing the section corners only once.

        Both bounding boxes are made from the same corners.

        :param scale: The scale point that changed.
        :type scale: :class:`~harness_designer.geometry.point.Point`
        """

        if self._vbo is not None:
            self._corners = self._segment_world_corners()

        try:
            super()._update_scale(scale)
        finally:
            self._corners = None

    @_check_types.do
    def _box_corners(self) -> np.ndarray:
        """
        The corners of every section's box.

        Those :meth:`_update_scale` has just worked out are reused when present.

        :returns: ``(N, 3)`` corner array.
        :rtype: :class:`numpy.ndarray`
        """

        if self._corners is not None:
            return self._corners

        return self._segment_world_corners()

    @_check_types.do
    def _update_position(self, _: _point.Point | None) -> None:
        """
        Recompute the geometry after an end or waypoint moved.

        This is immediate, not deferred to the next render, so the length, boxes and
        stripe capacity are right before the repaint. During a drag step
        (``step_batch.one_pass``) the rebuild is made once, when the step ends, however
        many of the points moved.

        :param _: The point that moved; not used.
        :type _: :class:`~harness_designer.geometry.point.Point` | None
        """

        if _step_batch.later(self._recalculate_geometry):
            return

        self._recalculate_geometry()

    @_check_types.do
    def _segment_transforms(self) -> Iterator[tuple[_point.Point, _angle.Angle, _point.Point, float]]:
        """
        Yield the placement of every section of the path that is drawn.

        Computed on each call, since the waypoints can change at any time. A section
        whose two ends are both waypoints hidden inside a bundle or transition is
        skipped, as that geometry already shows it (BUNDLE_PLACEMENT.md section 12).
        The guard waypoints around such a stretch are never hidden, so the open air
        stubs outside it are drawn. Sections of no length are skipped.

        :returns: ``(position, angle, scale, length)`` tuples.
        :rtype: Iterator[tuple[:class:`~harness_designer.geometry.point.Point`,
                :class:`~harness_designer.geometry.angle.Angle`,
                :class:`~harness_designer.geometry.point.Point`, float]]
        """

        width = self._scale.x
        thickness = self._scale.y
        hidden_ids = self._hidden_waypoint_ids

        point_ids = [self.start_position.db_id[:-2]]
        for wp in self._waypoints(self.db_obj):
            point_ids.append(wp.db_id)
        point_ids.append(self.stop_position.db_id[:-2])

        for (seg_p1, seg_p2), id1, id2 in zip(self._segments(), point_ids, point_ids[1:]):
            if hidden_ids and id1 in hidden_ids and id2 in hidden_ids:
                continue

            seg_vec = seg_p2 - seg_p1
            seg_len = float(np.linalg.norm(seg_vec))
            if seg_len < 1e-6:
                continue

            direction = seg_vec / seg_len
            seg_angle = self._rotation_from_direction(direction)
            seg_position = _point.Point(*seg_p1)
            seg_scale = _point.Point(width, thickness, seg_len)

            yield seg_position, seg_angle, seg_scale, seg_len

    @_check_types.do
    def _compute_obb(self) -> None:
        """
        Set the OBB to the envelope of every section.

        A single oriented box has no meaningful orientation for a wire with more than
        one bend, so this is the same envelope as the AABB, written in the bounds
        pool's corner order. It is generous (a click near an elbow but off the tube can
        pass) but never misses; :meth:`hit_test_step3` does the exact test.
        """

        if self._is_deleted:
            # the pool slot may belong to another object by now
            return

        if self._vbo is None:
            return

        corners = self._box_corners()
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

    @_check_types.do
    def _compute_aabb(self) -> None:
        """
        Set the AABB to the envelope of every section.

        See :meth:`_compute_obb`.
        """

        if self._is_deleted:
            # the pool slot may belong to another object by now
            return

        if self._vbo is None:
            return

        corners = self._box_corners()
        if corners is None:
            return

        aabb = _utils.adjust_aabb(corners)
        self._aabb[:] = aabb

    @_check_types.do
    def segment_obbs(self) -> np.ndarray:
        """
        The world space oriented box of every section.

        Corners are in the bounds pool's OBB order (0 is the minimum corner, 1 toggles
        x, 3 toggles y, 4 toggles z), so code written for a pool row works on one of
        these boxes. Unlike ``obb``, the envelope of the whole wire, each box is tight
        to its own section, which is what a collision test against a wire needs (see
        ``objects_3d.wire_service_loop.WireServiceLoop``).

        :returns: ``(S, 8, 3)`` array, with S of 0 when every section is degenerate.
        :rtype: :class:`numpy.ndarray`
        """

        local_min = self._vbo.local_aabb[0]
        local_max = self._vbo.local_aabb[1]
        x1, y1, z1 = local_min
        x2, y2, z2 = local_max

        local_corners = np.array([
            [x1, y1, z1], [x2, y1, z1], [x2, y2, z1], [x1, y2, z1],
            [x1, y1, z2], [x2, y1, z2], [x2, y2, z2], [x1, y2, z2]
        ], dtype=np.float32)

        boxes = []
        for seg_position, seg_angle, seg_scale, _seg_len in self._segment_transforms():
            corners = local_corners * seg_scale.as_numpy
            corners = corners @ seg_angle
            corners = corners + seg_position.as_numpy
            boxes.append(corners)

        if not boxes:
            return np.empty((0, 8, 3), dtype=np.float32)

        return np.stack(boxes, axis=0)

    @_check_types.do
    def _segment_world_corners(self) -> np.ndarray:
        """
        The corners of every section's box as one list of points.

        When every section is degenerate (a state a wire can pass through, such as a
        service loop's short lived placeholder wire) eight copies of the start point
        are returned, so the wire still has a (point sized) bound.

        :returns: ``(N, 3)`` corner array.
        :rtype: :class:`numpy.ndarray`
        """

        boxes = self.segment_obbs()

        if not len(boxes):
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

        return boxes.reshape(-1, 3)

    @_check_types.do
    def hit_test_step3(self, ray_origin: np.ndarray, ray_dir: np.ndarray) -> bool:
        """
        Test a ray against the triangles of every section's tube.

        Each section is tested with its own transform; when none is hit the waypoint
        handles are tested.

        :param ray_origin: Ray origin in world space.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: Ray direction.
        :type ray_dir: :class:`numpy.ndarray`

        :returns: ``True`` when the ray hits the wire or one of its handles.
        :rtype: bool
        """

        if self._vbo is None:
            return False

        vertices_local = self._vbo.vertices.reshape(-1, 3)
        if len(vertices_local) % 3:
            return False

        for seg_position, seg_angle, seg_scale, _seg_len in self._segment_transforms():
            ray_object = ray_origin - seg_position.as_numpy

            vertices = (vertices_local * seg_scale.as_numpy) @ seg_angle
            verts = vertices.reshape(-1, 3, 3)

            if self._ray_triangles_intersect_vectorized(ray_object, ray_dir, verts):
                return True

        return self._handle_hit(ray_origin, ray_dir)

    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the wire by handing it to the frame's batch.

        Called once per wire per frame, so it is not wrapped in ``check_types.do``.

        :param shaders: The canvas's shader programs; not used.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        self._render_tubes()

    @_check_types.do
    def render_selected_overlay(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the selection overlays of the wire when it is selected.

        The canvas calls this once per frame, after the floor, so it walks the sections
        itself. The wire's position, angle and scale are swapped to each section's in
        turn around the base implementation and restored afterwards. The waypoint
        markers' overlays and the floor outline are drawn too.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        if not self.is_selected:
            return

        real_position, real_angle, real_scale = (
            self._position, self._angle, self._scale)

        for seg_position, seg_angle, seg_scale, _seg_len in self._segment_transforms():
            self._position, self._angle, self._scale = seg_position, seg_angle, seg_scale
            super().render_selected_overlay(shaders)

        self._position, self._angle, self._scale = (
            real_position, real_angle, real_scale)

        self._render_waypoint_layouts(shaders)
        self._render_floor_outline(shaders)

    @_check_types.do
    def _render_waypoint_layouts(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the overlays of a sphere at every waypoint.

        The section overlays don't cover the joint at a sharp bend. These are drawn
        because the wire is selected, not any one layout. The vbo, position, angle and
        scale are swapped to each sphere in turn and restored afterwards.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        if not self._waypoint_points:
            return

        real_vbo, real_position, real_angle, real_scale = (
            self._vbo, self._position, self._angle, self._scale)

        diameter = (self._part.od_mm if self._part is not None else 3.0) * _handles.HANDLE_SCALE

        self._vbo = _sphere.create_vbo()
        self._angle = _angle.Angle()
        self._scale = _point.Point(diameter, diameter, diameter)

        for point in self._waypoint_points:
            self._position = point
            self._render_overlay_group(shaders)

        self._vbo, self._position, self._angle, self._scale = (
            real_vbo, real_position, real_angle, real_scale)

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Set the selection state using the base behaviour.

        :param flag: ``True`` to select.
        :type flag: bool
        """

        super().set_selected(flag)

    @staticmethod
    @_check_types.do
    def _rotation_from_direction(direction: np.ndarray) -> _angle.Angle:
        """
        The rotation that turns the +Z axis onto a direction.

        The unit cylinder points along +Z.

        :param direction: Unit direction vector.
        :type direction: :class:`numpy.ndarray`

        :returns: The rotation.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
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
    def bundle(self) -> _Union["_bundle_3d.Bundle", None]:
        """
        The bundle view this wire belongs to.

        :returns: The bundle view, or ``None``.
        :rtype: :class:`~harness_designer.objects.objects_3d.bundle.Bundle` | None
        """

        return self._bundle

    @bundle.setter
    @_check_types.do
    def bundle(self, value: _Union["_bundle_3d.Bundle", None]) -> None:
        """
        Set the bundle this wire belongs to.

        The wire holds a strong reference to it as a sanity check.

        :param value: The bundle view, or ``None``.
        :type value: :class:`~harness_designer.objects.objects_3d.bundle.Bundle` | None
        """

        self._bundle = value

    @property
    @_check_types.do
    def is_visible(self) -> bool:
        """
        Whether the wire is shown in the 3D view.

        :returns: The visibility flag.
        :rtype: bool
        """

        return self._is_visible

    @is_visible.setter
    @_check_types.do
    def is_visible(self, value: bool) -> None:
        """
        Show or hide the wire and store that in its row.

        :param value: ``True`` to show the wire.
        :type value: bool
        """

        self._is_visible = value
        self.db_obj.is_visible = value

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame", terminal: _Union["_terminal_facade.Terminal", None] = None,
        splice: _Union["_splice_facade.Splice", None] = None,
        extend_wire: tuple | None = None, add_to_wire: tuple | None = None,
        preset_part_id: bytes | None = None, mouse_pos: _point.Point | None = None
    ) -> _Union["_wire.Wire", None]:
        """
        Start a 3D wire placement session, however it was asked for.

        With no starting object (the toolbar mode) the wire starts in free space;
        otherwise exactly one of ``terminal``, ``splice``, ``extend_wire`` and
        ``add_to_wire`` is given. The part is resolved first (and checked for a
        terminal or splice start), the wire object is built or, to extend or continue,
        taken as it is, and the session is armed on it and on the canvas.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param terminal: Terminal the wire starts on.
        :type terminal: :class:`~harness_designer.objects.terminal.Terminal` | None

        :param splice: Splice the wire starts on.
        :type splice: :class:`~harness_designer.objects.splice.Splice` | None

        :param extend_wire: ``(wire, end_point)`` to move a free end of a wire.
        :type extend_wire: tuple | None

        :param add_to_wire: ``(wire, end_point)`` to continue a wire from a free end.
        :type add_to_wire: tuple | None

        :param preset_part_id: Part to use for a free space placement, skipping the
                               selection and the search dialog ("Add Wire" on an
                               existing wire).
        :type preset_part_id: bytes | None

        :param mouse_pos: Canvas position of the empty space click, used as the first
                          point of a free space placement.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point` | None

        :returns: The wire being placed, or ``None`` when nothing was started (a
                  dialog cancelled, an incompatible part declined or a part that can't
                  be used).
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        canvas = mainframe.editor3d.editor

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

            _add_base.click_at(canvas, facade.obj3d, mouse_pos)

        return facade

    @classmethod
    @_check_types.do
    def _start_from_terminal(
            cls, mainframe: "_ui.MainFrame", canvas: "_editor_3d.Editor3DPanel", terminal: "_terminal_facade.Terminal",
            part_id: bytes) -> _Union["_wire.Wire", None]:
        """
        Build a wire pinned to a terminal and arm the session at its stop end.

        A cable part is refused. An incompatible wire is offered to the user to use
        anyway.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param canvas: The 3D editor's canvas panel.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param terminal: Terminal the wire starts on.
        :type terminal: :class:`~harness_designer.objects.terminal.Terminal`

        :param part_id: Database id of the catalog wire.
        :type part_id: bytes

        :returns: The new wire, or ``None``.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        from ...handlers import wire_snap as _wire_snap
        from .. import wire as _wire_facade

        ptables = mainframe.project.ptables
        wire_part = mainframe.global_db.wires_table[part_id]

        if wire_part.is_cable:
            QtWidgets.QMessageBox.information(mainframe, 'Cable', _CABLE_NOT_ATTACHED)
            return None

        ok, block_msg, _warning_msg = _wire_snap.check_terminal_compat(terminal, wire_part)
        if not ok:
            block_msg += '\n\nDo you want to use this wire?'
            button = QtWidgets.QMessageBox.question(mainframe, 'Incompatible Wire', block_msg)
            if button == QtWidgets.QMessageBox.StandardButton.No:
                return None

        start_circuit_id = terminal.db_obj.circuit_id

        placeholder_id = ptables.pjt_points3d_table.insert(0.0, 0.0, 0.0).db_id

        initial_pos = terminal.db_obj.attach_position3d
        stop_db = ptables.pjt_points3d_table.insert(
            float(initial_pos.x), float(initial_pos.y), float(initial_pos.z))

        name = f'{wire_part.manufacturer.name} {wire_part.part_number}'

        wire_db = ptables.pjt_wires_table.insert(
            part_id, name, start_circuit_id,
            placeholder_id, stop_db.db_id,
            None, None, True, False, None, None, False)

        facade = _wire_facade.Wire(mainframe, wire_db)

        terminal.add_wire(facade, 'start')
        ptables.pjt_points3d_table[placeholder_id].delete()

        return cls._arm(canvas, facade, part_id, phase=1, growing_point=facade.obj3d.stop_position,
                        start_circuit_id=start_circuit_id)

    @classmethod
    @_check_types.do
    def _start_from_splice(
            cls, mainframe: "_ui.MainFrame", canvas: "_editor_3d.Editor3DPanel", splice: "_splice_facade.Splice",
            part_id: bytes) -> _Union["_wire.Wire", None]:
        """
        Build a wire starting on a splice's branch point and arm the session.

        A cable part is refused. An incompatible wire is offered to the user to use
        anyway.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param canvas: The 3D editor's canvas panel.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param splice: Splice the wire starts on.
        :type splice: :class:`~harness_designer.objects.splice.Splice`

        :param part_id: Database id of the catalog wire.
        :type part_id: bytes

        :returns: The new wire, or ``None``.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        from ...handlers import wire_snap as _wire_snap
        from .. import wire as _wire_facade

        ptables = mainframe.project.ptables
        wire_part = mainframe.global_db.wires_table[part_id]

        if wire_part.is_cable:
            QtWidgets.QMessageBox.information(mainframe, 'Cable', _CABLE_NOT_ATTACHED)
            return None

        ok, block_msg, _warning_msg = _wire_snap.check_splice_compat(splice, wire_part)
        if not ok:
            block_msg += '\n\nDo you want to use this wire?'
            button = QtWidgets.QMessageBox.question(mainframe, 'Incompatible Wire', block_msg)
            if button == QtWidgets.QMessageBox.StandardButton.No:
                return None

        start_point_id = splice.db_obj.branch_position3d_id
        initial_pos = splice.obj3d.wire_position

        stop_db = ptables.pjt_points3d_table.insert(
            float(initial_pos.x), float(initial_pos.y), float(initial_pos.z))

        name = f'{wire_part.manufacturer.name} {wire_part.part_number}'

        wire_db = ptables.pjt_wires_table.insert(
            part_id, name, None,
            start_point_id, stop_db.db_id,
            None, None, True, False, None, None, False)

        facade = _wire_facade.Wire(mainframe, wire_db)

        splice.add_wire(facade)
        facade.set_sibling(splice, facade.obj3d.start_position)

        return cls._arm(
            canvas, facade, part_id, phase=1, growing_point=facade.obj3d.stop_position,
            start_circuit_id=None)

    @classmethod
    @_check_types.do
    def _start_extend_from_wire(
            cls, mainframe: "_ui.MainFrame", canvas: "_editor_3d.Editor3DPanel", wire_obj: "_wire.Wire",
            end_point: _point.Point) -> _Union["_wire.Wire", None]:
        """
        Arm a session that moves a wire's free end along its current direction.

        No preview wire is made: the wire's own end is moved.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param canvas: The 3D editor's canvas panel.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param wire_obj: Wire to extend.
        :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

        :param end_point: The actual point of the end that was picked.
        :type end_point: :class:`~harness_designer.geometry.point.Point`

        :returns: The wire, or ``None`` when its two ends coincide.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        obj3d = wire_obj.obj3d
        start_np = obj3d.start_position.as_numpy
        stop_np = obj3d.stop_position.as_numpy
        is_start = end_point is obj3d.start_position

        if is_start:
            endpoint_np = start_np
            seg = start_np - stop_np
        else:
            endpoint_np = stop_np
            seg = stop_np - start_np

        seg_len = float(np.linalg.norm(seg))
        if seg_len < 1e-8:
            return None

        from ...add_handlers.editor_3d import wire as _add_wire

        handler = _add_wire.Wire(
            canvas, wire_obj, wire_obj.db_obj.part_id, phase=1,
            start_circuit_id=wire_obj.db_obj.circuit_id,
            extension_mode=True, source_wire=wire_obj, source_point=end_point)

        handler._extension_dir = seg / seg_len  # NOQA
        handler._extension_origin = endpoint_np.copy()  # NOQA
        handler._extension_original_pos = endpoint_np.copy()  # NOQA

        wire_obj.obj3d._active_handler = handler  # NOQA
        canvas.active_handler_obj = wire_obj.obj3d

        return wire_obj

    @classmethod
    @_check_types.do
    def _start_add_to_wire(
            cls, mainframe: "_ui.MainFrame", canvas: "_editor_3d.Editor3DPanel", wire_obj: "_wire.Wire",
            end_point: _point.Point) -> _Union["_wire.Wire", None]:
        """
        Arm a session that continues a placed wire from one of its free ends.

        The end becomes a permanent interior waypoint and the preview continues from a
        new point there.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param canvas: The 3D editor's canvas panel.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param wire_obj: Wire to continue.
        :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

        :param end_point: The actual point of the end that was picked.
        :type end_point: :class:`~harness_designer.geometry.point.Point`

        :returns: The wire.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        from ...add_handlers.editor_3d import wire as _add_wire

        handler = _add_wire.Wire(
            canvas, wire_obj, wire_obj.db_obj.part_id, phase=1, growing_point=end_point,
            preexisting_wire=True, start_circuit_id=wire_obj.db_obj.circuit_id)

        wire_obj.obj3d._active_handler = handler  # NOQA
        canvas.active_handler_obj = wire_obj.obj3d

        handler._commit_growing_point_as_waypoint()  # NOQA

        return wire_obj

    @classmethod
    @_check_types.do
    def _start_free_space(cls, mainframe: "_ui.MainFrame", canvas: "_editor_3d.Editor3DPanel", part_id: bytes) -> _Union["_wire.Wire", None]:
        """
        Build a hidden preview wire and arm a free space placement.

        Both ends start at placeholder points that the hover moves to the cursor. The
        wire stays hidden until the first click has set its start, since the stop point
        sits at the origin until then. A part that is a cable is placed by the cable
        view instead (TWISTED_WIRE_DESIGN.md section 8a).

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param canvas: The 3D editor's canvas panel.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param part_id: Database id of the catalog wire.
        :type part_id: bytes

        :returns: The wire being placed, or ``None``.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        from .. import wire as _wire_facade

        ptables = mainframe.project.ptables
        wire_part = mainframe.global_db.wires_table[part_id]

        # A shielded wire, or one with more than one conductor, is placed as a cable (TWISTED_WIRE_DESIGN.md, section 8a)
        if wire_part.is_cable:
            from . import cable as _cable_3d  # NOQA -- avoid a cycle at import time

            return _cable_3d.Cable.start_add_cable(mainframe, canvas, part_id)

        start_db = ptables.pjt_points3d_table.insert(0.0, 0.0, 0.0)
        stop_db = ptables.pjt_points3d_table.insert(0.0, 0.0, 0.0)

        name = f'{wire_part.manufacturer.name} {wire_part.part_number}'

        wire_db = ptables.pjt_wires_table.insert(
            part_id, name, None,
            start_db.db_id, stop_db.db_id,
            None, None, True, False, None, None, False)

        facade = _wire_facade.Wire(mainframe, wire_db)
        facade.obj3d.is_visible = False

        return cls._arm(
            canvas, facade, part_id, phase=0, growing_point=facade.obj3d.start_position,
            start_circuit_id=None)

    @classmethod
    @_check_types.do
    def _arm(cls, canvas: "_editor_3d.Editor3DPanel", facade: "_wire.Wire", part_id: bytes, phase: int,
             growing_point: _point.Point, start_circuit_id: bytes | None) -> "_wire.Wire":
        """
        Create the placement session and make it the active one.

        :param canvas: The 3D editor's canvas panel.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param facade: The wire being placed.
        :type facade: :class:`~harness_designer.objects.wire.Wire`

        :param part_id: Database id of the catalog wire.
        :type part_id: bytes

        :param phase: Session phase: 0 places the start, 1 places the growing end.
        :type phase: int

        :param growing_point: The point that follows the cursor.
        :type growing_point: :class:`~harness_designer.geometry.point.Point`

        :param start_circuit_id: Circuit of the object the wire starts on, if any.
        :type start_circuit_id: bytes | None

        :returns: ``facade``.
        :rtype: :class:`~harness_designer.objects.wire.Wire`
        """

        from ...add_handlers.editor_3d import wire as _add_wire

        handler = _add_wire.Wire(
            canvas, facade, part_id, phase=phase, growing_point=growing_point,
            start_circuit_id=start_circuit_id)

        facade.obj3d._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.obj3d

        return facade

    @_check_types.do
    def get_context_menu(self) -> "WireMenu":
        """
        Build the right click menu for this wire.

        :returns: A new menu bound to this view.
        :rtype: :class:`WireMenu`
        """

        return WireMenu(self.mainframe.editor3d.editor, self)

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Route a mouse event to a waypoint drag, a session or a wire drag.

        This replaces the generic single position drag of ``Base3D``. In order:

        * waypoint drag: A dragged waypoint handle gets the event.
        * placement or routing session: A wire placement session or a routing
                                        continuation
                                        (``handlers.wire_routing_drag.RouteSession``,
                                        BUNDLE_PLACEMENT.md section 12) gets the whole
                                        event and is dropped once finished.
        * armed wire drag: Moves follow the mouse. On release a drop on a bundle end
                           or transition branch starts a routing session, and a snap
                           made during the drag is committed.
        * left press on the selected wire: A waypoint handle drag, else the drag that
                                           ``WireRoute.plan_wire_drag`` allows.

        The three uses of ``_active_handler`` are told apart by its type, since their
        call shapes differ.

        :param last_pos: Mouse position at the previous event.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Mouse position of this event.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse moved since the button went down.
        :type had_motion: bool

        :param interaction_type: Which mouse event this is.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Wrapper object under the mouse, or ``None``.
        :type clicked_object: :class:`~harness_designer.objects.ObjectBase` | None

        :returns: ``True`` when the event was consumed.
        :rtype: bool
        """

        from ...add_handlers.editor_3d import wire as _add_wire  # NOQA -- avoid a cycle at import time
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
            from ...drag_handlers.editor_3d import wire_route as _wire_route  # NOQA -- avoid a cycle at import time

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
                        canvas, self.parent, grabbed_position, hit, '3d')
                    if session is not None:
                        self._active_handler = session

                    return True

                try:
                    if handler.snap_point is not None and handler.snapped_kind is not None:
                        from ...handlers import wire_snap as _wire_snap  # NOQA -- avoid a cycle at import time
                        # commit_snap's own `end` parameter stays a string --
                        # reconstruct it here, once, right at this boundary.
                        end = 'start' if handler.snap_point is self.start_position else 'stop'
                        _wire_snap.commit_snap(
                            self.mainframe, self.parent, end,
                            handler.snapped_kind, handler.snapped_target)
                finally:
                    # a commit that raises must not leave the drag armed (its gesture open, and the next release committing again)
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

        from ...drag_handlers.editor_3d import wire_route as _wire_route  # NOQA -- avoid a cycle at import time

        plan = _wire_route.WireRoute.plan_wire_drag(self.mainframe.project, self.parent, current_pos)
        if plan is None:
            return False

        self._active_handler = _wire_route.WireRoute(self.editor3d.editor, self.parent, plan)
        return True


class WireMenu(QtWidgets.QMenu):
    """
    The right click menu of a wire in the 3D editor.

    Offers Add Layout, Delete Layout, Add Marker, Add Splice, Add Wire, Add Wire
    Service Loop, Extend Wire, Add to Wire, Add Terminal, Add to Bundle, Trace
    Circuit, Select, Delete and Properties. Entries that need a free end are
    disabled without one. On the lead of a cable conductor only the entries in
    ``_NOT_ON_A_LEAD`` are disabled.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_3d.Editor3DPanel", selected: Wire):
        """
        Build the menu entries.

        :param canvas: The 3D editor's canvas panel.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param selected: The wire view the menu was opened on.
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

        action = self.addAction('Add Splice')
        action.triggered.connect(self.on_add_splice)

        action = self.addAction('Add Wire')
        action.triggered.connect(self.on_add_wire)

        action = self.addAction('Add Wire Service Loop')
        action.triggered.connect(self.on_add_wire_service_loop)

        self.addSeparator()

        from ...drag_handlers.editor_3d import wire as _wire_3d  # NOQA -- avoid a cycle at import time

        wire = selected.parent
        click_pos = selected._context_menu_click_pos  # NOQA
        free_end = _wire_3d.Wire.pick_free_end(selected.mainframe, wire, click_pos)

        action = self.addAction('Extend Wire')
        action.setEnabled(free_end is not None)
        action.triggered.connect(self.on_extend_wire)

        action = self.addAction('Add to Wire')
        action.setEnabled(free_end is not None)
        action.triggered.connect(self.on_add_to_wire)

        can_add_terminal = False
        if free_end is wire.obj3d.start_position:
            can_add_terminal = wire.start_sibling is None
        elif free_end is wire.obj3d.stop_position:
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

        # A lead of a cable's conductor is a wire with its own route: Add Layout, Extend Wire, Add Terminal, Add to Wire, Add Splice and
        # Add Wire Service Loop work as on any wire (a splice or a loop splits it in two, and both halves stay that conductor's wire,
        # see handlers.wire_topology.split_wire_at_point). Only 'Add Wire' makes no sense: it would place a new, free wire of the
        # CABLE's part, which is not a conductor.
        if wire.db_obj.is_cable_lead:
            for action in self.actions():
                if action.text() in self._NOT_ON_A_LEAD:
                    action.setEnabled(False)
                    action.setToolTip('Not available on the lead of a cable conductor')

    _NOT_ON_A_LEAD = ('Add Wire',)

    @_check_types.do
    def _midpoint(self) -> _point.Point:
        """
        The middle of the straight line from the wire's start to its stop.

        :returns: World space point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        line = _line.Line(self.selected.start_position,
                          self.selected.stop_position)

        return line.point_from_start(line.length() / 2.0)

    @_check_types.do
    def on_add_handle(self) -> None:
        """
        Start placing a waypoint layout on this wire.

        It starts at the point that was right clicked (the wire's midpoint when none
        was captured) and follows the cursor until the next click commits it.
        """

        from . import wire_layout as _wire_layout_3d

        mainframe = self.selected.mainframe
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
            Run the layout's placement start for this wire.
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
        Add a wire marker at the right clicked point of the wire.

        The wire's midpoint is used when no click point was captured. It is deferred
        until the menu has closed.
        """

        @_check_types.do
        def _do() -> None:
            """
            Choose the marker part and create the marker.
            """

            from .. import wire_marker as _wire_marker_obj

            mainframe = self.selected.mainframe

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

            ptables = mainframe.project.ptables
            p3d = ptables.pjt_points3d_table.insert(*position.as_float)

            db_obj = ptables.pjt_wire_markers_table.insert(
                None, p3d.db_id, self.selected.db_obj.db_id, part_id, '')

            marker = _wire_marker_obj.WireMarker(mainframe, db_obj)
            mainframe.project.add_wire_marker(marker)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_splice(self) -> None:
        """
        Start the interactive placement of a splice on this wire.
        """

        from . import splice as _splice_3d

        mainframe = self.selected.mainframe
        wire = self.selected.parent

        # Deferred past the menu closing since it may open a modal
        # part-search dialog, same reasoning menu_ops.start_handler exists
        # for.
        @_check_types.do
        def _do() -> None:
            """
            Run the splice's placement start on this wire.
            """

            _splice_3d.Splice.start_add(mainframe, wire=wire)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_wire(self) -> None:
        """
        Start placing another wire of the same part.
        """

        mainframe = self.selected.mainframe
        part_id = self.selected.db_obj.part_id

        @_check_types.do
        def _do() -> None:
            """
            Run the wire placement start with this wire's part.
            """

            Wire.start_add(mainframe, preset_part_id=part_id)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_extend_wire(self) -> None:
        """
        Lengthen this wire's free end in its current direction.

        No waypoint or layout is added. The end is the free one picked by the right
        click.
        """

        from ...drag_handlers.editor_3d import wire as _wire_3d  # NOQA -- avoid a cycle at import time

        mainframe = self.selected.mainframe
        wire = self.selected.parent
        click_pos = self.selected._context_menu_click_pos  # NOQA

        end_point = _wire_3d.Wire.pick_free_end(mainframe, wire, click_pos)
        if end_point is None:
            return

        @_check_types.do
        def _do() -> None:
            """
            Run the wire placement start in extension mode.
            """

            Wire.start_add(mainframe, extend_wire=(wire, end_point))

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_terminal(self) -> None:
        """
        Crimp a new terminal, not in a cavity, onto this wire's free end.

        See
        :meth:`~harness_designer.objects.objects_3d.terminal.Terminal.add_at_wire_end`.
        """

        from ...drag_handlers.editor_3d import wire as _wire_3d  # NOQA -- avoid a cycle at import time
        from . import terminal as _terminal_3d

        mainframe = self.selected.mainframe
        wire = self.selected.parent
        click_pos = self.selected._context_menu_click_pos  # NOQA

        end_point = _wire_3d.Wire.pick_free_end(mainframe, wire, click_pos)
        if end_point is None:
            return

        @_check_types.do
        def _do() -> None:
            """
            Add the terminal on the picked end.
            """

            _terminal_3d.Terminal.add_at_wire_end(mainframe, wire, end_point)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_to_wire(self) -> None:
        """
        Put a waypoint at this wire's free end and continue the wire from it.
        """

        from ...drag_handlers.editor_3d import wire as _wire_3d  # NOQA -- avoid a cycle at import time

        mainframe = self.selected.mainframe
        wire = self.selected.parent
        click_pos = self.selected._context_menu_click_pos  # NOQA

        end_point = _wire_3d.Wire.pick_free_end(mainframe, wire, click_pos)
        if end_point is None:
            return

        @_check_types.do
        def _do() -> None:
            """
            Run the wire placement start in continue mode.
            """

            Wire.start_add(mainframe, add_to_wire=(wire, end_point))

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_wire_service_loop(self) -> None:
        """
        Start placing a service loop on this wire at the right clicked point.
        """

        from . import wire_service_loop as _wire_service_loop_3d

        mainframe = self.selected.mainframe
        wire = self.selected.parent
        click_pos = self.selected._context_menu_click_pos  # NOQA

        @_check_types.do
        def _do() -> None:
            """
            Run the service loop's placement start.
            """

            _wire_service_loop_3d.WireServiceLoop.start_add(mainframe, wire, click_pos)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_to_bundle(self) -> None:
        """
        Add this wire to the nearest bundle in the project.

        Nearest is by the distance between the midpoints of the straight lines of the
        wire and of each bundle. Nothing happens when there is no bundle.
        """

        mainframe = self.selected.mainframe
        midpoint = self._midpoint()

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

        closest.obj3d.add_wire(self.selected)
        self.selected.bundle = closest.obj3d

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
        Open the properties dialog for this wire.
        """

        _menu_ops.show_properties(self.selected)
