# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a bundle and its context menu.

Holds :class:`Bundle`, which draws a bundle as one tube along its peg board
path, and :class:`BundleMenu`.
"""

from typing import TYPE_CHECKING, Union as _Union

from collections.abc import Iterator

import math
import numpy as np


from PySide6 import QtCore, QtWidgets

from . import base_pegboard as _base_pegboard
from . import chain_edges as _chain_edges
from . import mixins as _mixins
from ..mixins import tube as _tube
from ..mixins import waypoint_handles as _handles
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ...shapes import cylinder as _cylinder
from ... import utils as _utils
from ...handlers import bundle_diameter as _bundle_diameter
from ... import check_types as _check_types
from ... import step_batch as _step_batch
from ...rope_pull import offline_store as _offline_store
from ... import config as _config
from ... import debug as _debug
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ...ui.editor_pegboard import editor_pegboard as _editor_pegboard
    from ...gl import shaders as _shaders
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_bundle as _pjt_bundle
    from ...database.project_db import pjt_concentric as _pjt_concentric
    from .. import bundle as _bundle


Config =_config.Config.editor_pegboard


@capturable()
class Bundle(_base_pegboard.BasePegboard, _mixins.WaypointDragMixin, _tube.TubeMixin, _handles.WaypointOwnerMixin):
    """
    Peg board view of a bundle.

    The path is a chain of straight segments from the start point, through every
    interior waypoint (``db_obj.waypoints_pegboard``, in order), to the stop
    point. It follows ``objects.objects_3d.bundle.Bundle`` closely (union of
    segments bounding boxes), using the peg board columns
    ``start_position_pegboard``, ``stop_position_pegboard`` and
    ``waypoints_pegboard``, and its own VBO, scale and material rather than those
    of ``obj3d`` (see :meth:`BasePegboard.__init__` for why). It is drawn as one
    plain tube through :mod:`harness_designer.objects.mixins.tube`.

    The full start to stop span is drawn. There is no "leader" concept (a cover
    stopping short of the wires' real ends, with their exposed tails drawn) in
    either editor yet; see the "Wire/bundle leader feature" entry in TODO.md. When
    that changes what the start and stop points are, this class needs no rework,
    since it always draws whatever those points and waypoints currently are.

    Like ``Wire``, it has no single anchor point (no ``point3d_id``): it is a
    chain, not a point.
    """

    __dump_schema__ = (
        Attr('_diameter', severity=2),
        Attr('_p2', severity=2),
        Attr('_waypoint_points', severity=2),
        Attr('_is_tight', severity=1),
    )

    _parent: "_bundle.Bundle" = None
    db_obj: "_pjt_bundle.PJTBundle"

    # A wire routed through the bundle lies inside it: without this the wire wins the pick
    # (and a click on an already selected bundle cycles to the wire), so the bundle could
    # never be selected and dragged.
    _pick_priority = 1

    # A bundle is one plain tube: no conductors of its own (objects/mixins/tube.py draws it from the single-tube look) and no stripe
    _twist = None
    _stripe_material = None

    # Cached result of :attr:`is_tight` (None = not computed yet).
    _is_tight: bool | None = None
    _TIGHT_TOLERANCE_MM: float = 0.001

    @_check_types.do
    def __init__(self, parent: "_bundle.Bundle",
                 db_obj: "_pjt_bundle.PJTBundle"):
        """
        Build the tube along the bundle's peg board path and bind to its points.

        The diameter comes from
        :func:`~harness_designer.handlers.bundle_diameter.effective_diameter`: the
        larger of what the bundle's wires need and the catalog minimum of any
        transition branch it is plugged into (that branch grows to match when the
        wires need more).

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.bundle.Bundle`

        :param db_obj: Project database row of the bundle.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`
        """

        self.db_obj = db_obj
        self._init_tubes()

        # scale/material built fresh from the catalog part's own data,
        # mirroring objects_3d.bundle.Bundle.__init__'s own construction
        # exactly (outermost concentric layer's diameter when the bundle
        # actually has wires in it, falling back to the part's own
        # min_dia otherwise) -- never borrowed from obj3d.
        self._part = db_obj.part

        # See handlers.bundle_diameter's own module docstring: the
        # larger of what this bundle's own wires need and the catalog
        # minimum of any transition branch it's plugged into (growing
        # that branch's own diameter to match as a side effect, when
        # the wires need more room than the branch's own minimum
        # allows) -- replaces the previous concentric-or-part-min-dia-
        # only fallback, which ignored both real wire sizing (for a
        # non-concentric bundle) and any attached branch entirely.
        # Mirrors objects_3d.bundle.Bundle.__init__'s own same fix.
        self._diameter = _bundle_diameter.effective_diameter(db_obj)

        material = _materials.Rubber(self._part.color.ui)

        self._p1 = db_obj.start_position_pegboard
        self._p2 = db_obj.stop_position_pegboard

        # Live Point objects for every interior waypoint (idx order),
        # kept in sync with the DB via refresh_waypoints() -- same
        # pattern as objects_3d.bundle.Bundle's own _waypoint_points,
        # called by whichever handler adds/removes/reorders this
        # bundle's own peg-board waypoints.
        self._waypoint_points: list[_point.Point] = []

        # See suspend_updates/resume_updates/_recalculate_geometry.
        self._suspend_depth = 0
        self._update_pending = False

        position = self._p1
        angle = _angle.Angle()
        scale = _point.Point(self._diameter, self._diameter, 0.0)

        with parent.mainframe.editor_pegboard.context:
            vbo = _cylinder.create_vbo()

            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

        self._p2.bind(self._update_position)
        self._p1.bind(self._invalidate_is_tight)
        self._p2.bind(self._invalidate_is_tight)

        # self.db_obj is only valid from here on (set by BaseVar.__init__
        # above, via super().__init__()) -- this is the first point
        # waypoints_pegboard can be queried, so the initial waypoint bind
        # and the real (possibly multi-segment) geometry recompute both
        # happen here, not earlier -- mirrors objects_3d.bundle.Bundle's
        # own construction order exactly.
        self._bind_waypoints()
        self._recalculate_geometry()

    def _single_radius(self) -> float:
        """
        Radius of the tube, half the bundle's current diameter.

        :returns: Radius in mm.
        :rtype: float
        """

        return self._scale.x * 0.5

    @property
    @_check_types.do
    def is_tight(self) -> bool:
        """
        Whether the straight start to stop line already spans the full 3D length.

        A tight bundle has no slack to pull into. The result is cached until the
        start or stop point moves or is repointed.

        :returns: True when the board distance is within 0.001 mm of ``length_mm``
                  or more.
        :rtype: bool
        """

        if self._is_tight is None:
            straight = math.hypot(
                float(self._p2.x) - float(self._p1.x),
                float(self._p2.z) - float(self._p1.z))
            self._is_tight = bool(
                straight >= self.db_obj.length_mm - self._TIGHT_TOLERANCE_MM)

        return self._is_tight

    @_check_types.do
    def _invalidate_is_tight(self, _: _point.Point | None) -> None:
        """
        Forget the cached :attr:`is_tight` result.

        :param _: The Point that changed, not used.
        :type _: :class:`~harness_designer.geometry.point.Point` | None
        """

        self._is_tight = None

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the bundle is drawn smooth shaded.

        Falls back to the peg board editor's ``smooth_bundles`` setting when the row
        has no value of its own.

        :returns: True for smooth shading.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_bundles

        return smooth

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        """
        Store the smooth shading choice on this object and its row.

        :param value: True or False, or None to follow the editor setting.
        :type value: bool | None
        """

        self._smooth = value

        try:
            self.db_obj.smooth = value
        except AttributeError:
            pass

    @property
    @_check_types.do
    def diameter(self) -> float:
        """
        Rendered diameter of the bundle.

        :returns: Diameter in mm.
        :rtype: float
        """

        return self._diameter

    @diameter.setter
    @_check_types.do
    def diameter(self, value: float) -> None:
        """
        Set the rendered diameter.

        ``_scale.x`` and ``_scale.y`` hold the diameter itself, not a radius. The
        path geometry is not recalculated here.

        :param value: Diameter in mm.
        :type value: float
        """

        # self._scale.x/.y hold the rendered diameter directly, not a
        # radius -- matches __init__'s own scale = Point(self._diameter,
        # self._diameter, 0.0). This setter used to halve it into a
        # radius instead, rendering the bundle at half its real diameter
        # whenever this property was the one to set it -- same bug,
        # same fix, as objects_3d.bundle.Bundle.diameter's own setter
        # (2026-10-01, found wiring up handlers.bundle_diameter).
        self._diameter = value
        self._scale.x = value
        self._scale.y = value

    @_debug.logfunc
    @_check_types.do
    def _bind_waypoints(self) -> None:
        """
        Bind the position callback to every current interior waypoint.

        The previously bound set is unbound first. While a drag overlay exists for the
        bundle (``rope_pull.offline_store``) its points are used; otherwise the
        points come from the database rows, which are kept on the object because a
        point's write back to its row is a weak callback.
        """

        for point in self._waypoint_points:
            point.unbind(self._update_position)

        overlay_points = _offline_store.overlay_points(self.db_obj.db_id)
        if overlay_points is None:
            # kept: a point's write-back to its row is a weak callback (see objects_3d/wire.py _bind_waypoints)
            self._waypoint_rows = list(self.db_obj.waypoints_pegboard)
            self._waypoint_points = [row.point for row in self._waypoint_rows]
        else:
            self._waypoint_points = overlay_points

        for point in self._waypoint_points:
            point.bind(self._update_position)

    @_debug.logfunc
    @_check_types.do
    def suspend_updates(self) -> None:
        """
        Hold back geometry rebuilds while several of the bundle's points move.

        May be nested; the rebuild is made when the outermost block ends.

        See :meth:`resume_updates`.
        """

        self._suspend_depth += 1

    @_debug.logfunc
    @_check_types.do
    def resume_updates(self, recalculate: bool = True) -> None:
        """
        End a :meth:`suspend_updates` block.

        :param recalculate: Rebuild the geometry if a rebuild was asked for while
                            suspended. False drops the pending rebuild.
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
        Catch up after the bundle's peg board waypoint rows changed.

        Called by handlers after waypoints are added, removed or reordered: the
        points are bound again, the geometry is recalculated and the canvas redrawn.
        """

        self._bind_waypoints()
        self._recalculate_geometry()
        self.pegboard.Refresh()

    @_check_types.do
    def refresh_diameter(self) -> None:
        """
        Recompute the effective diameter and redraw.

        Called by handlers after anything that can change it: the bundle's wires, or
        the transition branches it is attached to (see
        :mod:`harness_designer.handlers.bundle_diameter`). Growing an attached
        branch's diameter is a side effect of the computation.
        """

        self.diameter = _bundle_diameter.effective_diameter(self.db_obj)
        self._recalculate_geometry()
        self.pegboard.Refresh()

    @_check_types.do
    def set_start_position(self, point: _point.Point) -> None:
        """
        Repoint the start of the bundle to another Point.

        The callbacks move to the new Point and the geometry is recalculated.

        :param point: New start point.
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
        Repoint the stop of the bundle, see :meth:`set_start_position`.

        :param point: New stop point.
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
    def _update_scale(self, scale: _point.Point) -> None:
        """
        Do nothing when the scale changes.

        The diameter is set through :attr:`diameter`, and the length in ``scale.z``
        is derived by :meth:`_recalculate_geometry`.

        :param scale: The scale Point that changed, not used.
        :type scale: :class:`~harness_designer.geometry.point.Point`
        """

        # Diameter changes go through the diameter property above;
        # length (scale.z) is a derived aggregate recomputed by
        # _recalculate_geometry, never written directly -- mirrors
        # objects_3d.bundle.Bundle's own no-op override.
        pass

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
        """
        Recalculate the geometry when the angle changes.

        The object's angle is not used for drawing (each segment has its own), so an
        angle change only means the start to stop chord moved.

        :param angle: The Angle that changed, not used.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        # This object's own self._angle is just an aggregate chord
        # direction (see _recalculate_geometry) -- render()/OBB/AABB all
        # derive their real per-segment transforms from position, not
        # this value, so an angle "change" only ever means the
        # start/stop chord moved -- recompute geometry the same as a
        # position change would. Mirrors objects_3d.bundle.Bundle's own
        # override.
        self._update_position(None)

    @_debug.logfunc
    @_check_types.do
    def _segments(self) -> list[tuple[np.ndarray, np.ndarray]]:
        """
        List the segments of the path.

        :returns: One ``(p1, p2)`` pair per segment, from the start through each
                  waypoint to the stop.
        :rtype: list[tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]]
        """

        points = [self._p1.as_numpy]
        for point in self._waypoint_points:
            points.append(point.as_numpy)
        points.append(self._p2.as_numpy)

        return list(zip(points, points[1:]))

    @staticmethod
    @_check_types.do
    def _rotation_from_direction(direction: np.ndarray) -> _angle.Angle:
        """
        Build the rotation that points the unit cylinder's +Z axis along a direction.

        The same math as in the 3D bundle view, kept as a local copy.

        :param direction: Unit direction vector.
        :type direction: :class:`numpy.ndarray`

        :returns: The rotation.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        z_axis = np.array([0.0, 0.0, 1.0], dtype=np.float32)

        dot = np.dot(z_axis, direction)
        if abs(dot - 1.0) < 1e-6:
            return _angle.Angle.from_quat([1.0, 0.0, 0.0, 0.0])
        if abs(dot + 1.0) < 1e-6:
            return _angle.Angle.from_quat([0.0, 1.0, 0.0, 0.0])

        axis = np.cross(z_axis, direction)  # NOQA
        axis = axis / np.linalg.norm(axis)

        angle = math.acos(np.clip(dot, -1.0, 1.0))

        return _angle.Angle.from_axis_angle(axis, angle)

    @_check_types.do
    def _segment_transforms(self, ray: tuple[np.ndarray, np.ndarray] | None = None) -> Iterator[tuple[_point.Point, _angle.Angle, _point.Point, float]]:
        """
        Yield the placement of each segment of the path.

        Segments shorter than 1e-6 are skipped.

        :param ray: ``(origin, direction)`` of a pick ray. Segments the ray cannot hit are
                    then left out, before their placement is built. None yields all.
        :type ray: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`] | None

        :returns: A generator of ``(position, angle, scale, length)`` tuples.
        :rtype: Iterator[tuple[:class:`~harness_designer.geometry.point.Point`, :class:`~harness_designer.geometry.angle.Angle`, :class:`~harness_designer.geometry.point.Point`, float]]
        """

        diameter = self._scale.x

        reach = 0.0
        if ray is not None:
            (x1, y1, _z1), (x2, y2, _z2) = self._vbo.local_aabb
            # the farthest the drawn cross section gets from the segment, with a margin for rounding
            reach = 1.01 * math.hypot(float(max(abs(x1), abs(x2)) * diameter), float(max(abs(y1), abs(y2)) * diameter))

        for seg_p1, seg_p2 in self._segments():
            seg_vec = seg_p2 - seg_p1
            seg_len = float(np.linalg.norm(seg_vec))
            if seg_len < 1e-6:
                continue

            if ray is not None and not self._ray_passes_near(ray[0], ray[1], seg_p1, seg_p2, reach):
                continue

            direction = seg_vec / seg_len
            seg_angle = self._rotation_from_direction(direction)
            seg_position = _point.Point(*seg_p1)
            seg_scale = _point.Point(diameter, diameter, seg_len)

            yield seg_position, seg_angle, seg_scale, seg_len

    @_debug.logfunc
    @_check_types.do
    def _recalculate_geometry(self) -> None:
        """
        Recompute the path length and the bounding boxes.

        The planned tube geometry is dropped and the total length is stored in
        ``scale.z``. While :meth:`suspend_updates` is in effect this only marks a
        rebuild as pending.

        The boxes are recomputed here explicitly because :meth:`_update_scale` does
        nothing, so writing the length does not refresh them.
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
            total_length = 0.001

        self._scale.z = total_length

        # This class overrides _update_scale as a no-op, so the assignment above no longer
        # refreshes the pick boxes: without these two calls they stay at the shape the bundle
        # had when it was created (2026-10-30: a bent/moved bundle could only be clicked
        # inside its original straight box). Mirrors objects_3d.bundle.Bundle.
        self._compute_obb()
        self._compute_aabb()

    @_debug.logfunc
    @_check_types.do
    def _update_position(self, _: _point.Point | None) -> None:
        """
        Recalculate the geometry at once when an end point or waypoint moves.

        The suspend gate is in :meth:`_recalculate_geometry`.

        :param _: The Point that moved, not used.
        :type _: :class:`~harness_designer.geometry.point.Point` | None
        """

        self._recalculate_geometry()

    @_debug.logfunc
    @_check_types.do
    def _compute_obb(self) -> None:
        """
        Store a box that surrounds every segment as the oriented bounding box.

        It is axis aligned, since a single rigid box has no meaningful orientation
        for a bundle with more than one bend. The corners are written in the pool's
        corner order. Does nothing without a VBO.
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
        Store the axis aligned box that surrounds every segment.

        Does nothing without a VBO.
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
        Collect the world space box corners of every segment.

        :returns: Eight corners per segment in one array. When every segment has zero
                  length, eight copies of the start position.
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
            # waypoints between them, all coincide) -- a point-sized box
            # at the bundle's own position is still a valid, if trivial,
            # bound.
            point = self._p1.as_numpy
            return np.tile(point, (8, 1)).astype(np.float32)

        return np.concatenate(all_corners, axis=0)

    @_check_types.do
    def hit_test_step3(self, ray_origin: np.ndarray, ray_dir: np.ndarray) -> bool:
        """
        Test the ray against the triangles of every segment.

        The base class test assumes one rigid transform, which only fits a bundle
        running exactly along +Z from its start, so without this override other
        bundles could not be picked. When the tube is missed, the waypoint handles of
        a selected bundle are tested.

        :param ray_origin: Origin of the pick ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: Direction of the pick ray.
        :type ray_dir: :class:`numpy.ndarray`

        :returns: True if the ray hits the bundle or one of its handles.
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
        Hand the bundle to the frame's tube batch.

        It is drawn together with every wire and cable of the frame in one call after
        the canvas has drawn its objects, with the path corners rounded to a bend of
        one diameter as in the 3D editor. It runs once per bundle per frame, so it is
        not wrapped in ``check_types.do``.

        :param shaders: Shader program, not used by this method.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        self._render_tubes()

    @_check_types.do
    def touching_edges(self, point_pegboard_id: bytes) -> list:
        """
        Get the chain edges of this bundle that touch a peg board point.

        :param point_pegboard_id: Id of the peg board point.
        :type point_pegboard_id: bytes

        :returns: ``(neighbor_x, neighbor_z, max_length_mm)`` tuples, see
                  :func:`~harness_designer.objects.objects_pegboard.chain_edges.touching_edges`.
        :rtype: list[tuple[float, float, float]]
        """

        return _chain_edges.touching_edges(self.db_obj, point_pegboard_id)

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Arm and drive the drag of the bundle or one of its waypoints.

        A left press on the selected bundle drags the waypoint handle under the
        mouse, else a segment drag planned by
        :mod:`harness_designer.drag_handlers.editor_pegboard.bundle`. That handler is
        separate from the wire's, because the shared wire drag base expects a wire
        catalog part and a bundle's part is not one.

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

        if self._waypoint_drag:
            return self._handle_waypoint_drag(last_pos, current_pos, interaction_type)

        if self._active_handler is not None:
            if interaction_type is _interaction.MouseInteraction.MOVE:
                self._active_handler(current_pos - last_pos, current_pos)
                return True

            if interaction_type is _interaction.MouseInteraction.LEFT_UP:
                # Released even if delete() raises -- see base_pegboard.py's same release.
                try:
                    self._active_handler.delete()
                finally:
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

        from ...drag_handlers.editor_pegboard import bundle as _drag_bundle  # NOQA -- avoid a cycle at import time

        canvas = self.pegboard.editor
        world_pos = canvas.camera.screen_to_world(current_pos)
        plan = _drag_bundle.plan_segment_drag(self.parent.mainframe.project, self.db_obj, world_pos)
        if plan is None:
            return False

        self._active_handler = _drag_bundle.Bundle(canvas, self.parent, current_pos)
        return True

    @property
    @_check_types.do
    def start_position(self) -> _point.Point:
        """
        Start point of the bundle.

        :returns: The live Point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._p1

    @property
    @_check_types.do
    def stop_position(self) -> _point.Point:
        """
        Stop point of the bundle.

        :returns: The live Point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._p2

    @_check_types.do
    def get_context_menu(self) -> "BundleMenu":
        """
        Build the right click menu for this bundle.

        :returns: New menu for this bundle.
        :rtype: :class:`BundleMenu`
        """

        return BundleMenu(self.pegboard.editor, self)


class BundleMenu(QtWidgets.QMenu):
    """
    Right click menu of a bundle on the peg board.

    Offers Add Layout, Delete Layout, Show Table, Show Concentric Section, the two
    Re-pack Concentric actions, Select, Delete and Properties.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_pegboard.EditorPegboardPanel", selected: Bundle):
        """
        Build the menu actions.

        Actions that do not apply are disabled: Delete Layout without waypoints, Show
        Table and Show Concentric Section while already shown, and the Re-pack actions
        without a concentric.

        :param canvas: Peg board canvas the menu is shown on.
        :type canvas: :class:`~harness_designer.ui.editor_pegboard.editor_pegboard.EditorPegboardPanel`

        :param selected: Bundle view the menu acts on.
        :type selected: :class:`Bundle`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        action = self.addAction('Add Layout')
        action.triggered.connect(self.on_add_waypoint)

        action = self.addAction('Delete Layout')
        action.setEnabled(bool(selected._waypoint_points))  # NOQA
        action.setToolTip('Remove the waypoint nearest the right click')
        action.triggered.connect(self.on_delete_layout)

        self.addSeparator()
        action = self.addAction('Show Table')
        action.setEnabled(not self.selected.has_visible_table())
        action.triggered.connect(self.on_show_table)

        action = self.addAction('Show Concentric Section')
        action.setEnabled(not self.selected.concentric_section_visible(self._find_concentric()))
        action.triggered.connect(self.on_show_concentric_section)

        action = self.addAction('Re-pack Concentric...')
        action.setEnabled(self._find_concentric() is not None)
        action.setToolTip('Lay the concentric out again with the twist rules (asks only what you must decide)')
        action.triggered.connect(self.on_repack_concentric)

        action = self.addAction('Re-pack Concentric with AI...')
        action.setEnabled(self._find_concentric() is not None)
        action.setToolTip('The AI recommends one of the layouts the rules allow; you decide')
        action.triggered.connect(self.on_repack_concentric_ai)

        self.addSeparator()
        action = self.addAction('Select')
        action.triggered.connect(self.on_select)

        self.addSeparator()
        action = self.addAction('Delete')
        action.triggered.connect(self.on_delete)

        self.addSeparator()
        action = self.addAction('Properties')
        action.triggered.connect(self.on_properties)

    @_check_types.do
    def on_add_waypoint(self) -> None:
        """
        Start placing a waypoint at the point that was right clicked.

        The placement (see
        :mod:`harness_designer.add_handlers.editor_pegboard.bundle_layout`) starts on
        the next event loop tick.
        """

        from . import bundle_layout as _bundle_layout_pegboard

        mainframe = self.selected.parent.mainframe
        bundle = self.selected.parent
        click_pos = self.selected._context_menu_click_pos  # NOQA

        initial_pos = None
        if click_pos is not None:
            world_pos = self.canvas.camera.screen_to_world(click_pos)
            initial_pos = _point.Point(world_pos.x, 0.0, world_pos.z)

        @_check_types.do
        def _do() -> None:
            """
            Start the waypoint placement.
            """

            _bundle_layout_pegboard.BundleLayout.start_add(mainframe, bundle, initial_pos)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_delete_layout(self) -> None:
        """
        Remove the waypoint nearest the right click that opened this menu.
        """

        self.selected.delete_closest_waypoint(self.selected._context_menu_click_pos)  # NOQA

    @_check_types.do
    def on_show_table(self) -> None:
        """
        Show this bundle's wire table, creating it the first time.
        """

        self.selected.show_table()

    @_check_types.do
    def _find_concentric(self) -> _Union["_pjt_concentric.PJTConcentric", None]:
        """
        Find the concentric this bundle uses, without making one.

        :returns: The bundle's own concentric, or that of a transition branch it is
                  plugged into, or None.
        :rtype: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric` | None
        """

        from ...handlers import concentric_handler as _concentric_handler  # NOQA -- avoid a cycle at import time

        return _concentric_handler.find_concentric_for_bundle(self.selected.db_obj)

    @_check_types.do
    def on_show_concentric_section(self) -> None:
        """
        Show this bundle's concentric section widget.

        The concentric and the widget's row are made the first time (at the free spot
        nearest the bundle's midpoint); a closed widget is shown again.
        """

        from ...handlers import concentric_handler as _concentric_handler  # NOQA -- avoid a cycle at import time

        concentric = _concentric_handler.concentric_for_bundle(
            self.selected.db_obj.table.db, self.selected.db_obj)

        start = self.selected.start_position
        stop = self.selected.stop_position
        midpoint = _point.Point((start.x + stop.x) / 2.0, 0.0, (start.z + stop.z) / 2.0)

        self.selected.show_concentric_section(concentric, midpoint)

    @_check_types.do
    def on_repack_concentric(self) -> None:
        """
        Lay this bundle's concentric out again with the layer rules.

        Does nothing when the bundle has no concentric.
        """

        from ...ui.dialogs import concentric_layout_dialog as _layout_dialog  # NOQA -- avoid a cycle at import time

        concentric = self._find_concentric()

        if concentric is not None:
            _layout_dialog.repack_concentric(self.selected.parent.mainframe, concentric)

    @_check_types.do
    def on_repack_concentric_ai(self) -> None:
        """
        Lay the concentric out again with an AI recommendation.

        Does nothing when the bundle has no concentric.
        """

        from ...ui.dialogs import concentric_layout_dialog as _layout_dialog  # NOQA -- avoid a cycle at import time

        concentric = self._find_concentric()

        if concentric is not None:
            _layout_dialog.repack_concentric_with_ai(self.selected.parent.mainframe, concentric)

    @_check_types.do
    def on_select(self) -> None:
        """
        Make this bundle the active selection.
        """

        from ...objects.objects_3d import menu_ops as _menu_ops
        _menu_ops.select_object_for_object(self.selected.parent.mainframe, self.selected.parent)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this bundle from the project.
        """

        from ...objects.objects_3d import menu_ops as _menu_ops
        _menu_ops.delete_object(self.selected)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Show this bundle's properties in the object editor.
        """

        from ...objects.objects_3d import menu_ops as _menu_ops
        _menu_ops.show_properties_for_object(self.selected.parent.mainframe, self.selected.parent)
