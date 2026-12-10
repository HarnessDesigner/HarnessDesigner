# © 2025-2026 Kevin G. Schlosser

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
    """Peg-board representation of a bundle -- a chain of straight
    cylinder segments from its start point, through every interior
    waypoint (:attr:`db_obj.waypoints_pegboard`, idx order), to its stop
    point. Mirrors ``objects.objects_3d.bundle.Bundle`` almost exactly
    (same multi-segment render trick, same union-of-segments OBB/AABB),
    adapted for the peg-board's own DB columns
    (``start_position_pegboard``/``stop_position_pegboard``/
    ``waypoints_pegboard``) and built with its own independent vbo/
    scale/material rather than borrowing ``obj3d``'s (see
    ``base_pegboard.BasePegboard.__init__``'s own docstring on why).

    Renders its full current start-to-stop span -- there is no "leader"
    concept yet (a bundle's cover stopping short of the wire's real
    ends, with the wire's own exposed tails rendered instead of hidden)
    in either editor today; see TODO.md's "Wire/bundle leader feature"
    entry for the full spec once that gets built. This deliberately
    matches present-day 3D behavior as-is, not a guess at leader
    behavior -- once the leader feature changes the underlying
    start/stop point relationship, this class picks that up for free
    (it always renders exactly the segments between whatever
    start_position_pegboard/stop_position_pegboard/waypoints_pegboard
    currently are), no rework needed here.

    Like ``Wire``, has no independent anchor presence of its own on the
    board (no single ``point3d_id``) -- it's a chain, not a point.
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
        """Initialise the :class:`Bundle` instance.

        :param parent: Parent object.
        :type parent: :class:`_bundle.Bundle`
        :param db_obj: Database-backed object.
        :type db_obj: :class:`_pjt_bundle.PJTBundle`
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
        self._update_suspended = False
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
        """Half the bundle's diameter, which can change (``diameter``, ``refresh_diameter``)."""
        return self._scale.x * 0.5

    @property
    @_check_types.do
    def is_tight(self) -> bool:
        """Whether this bundle's peg-board start-to-stop straight line
        already spans its full 3D length, leaving no slack to pull into.

        Cached -- recomputed only after :meth:`_invalidate_is_tight` runs,
        which happens whenever the start or stop point moves or is repointed.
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
        self._is_tight = None

    @property
    @_check_types.do
    def smooth(self) -> bool:
        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_bundles

        return smooth

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        self._smooth = value

        try:
            self.db_obj.smooth = value
        except AttributeError:
            pass

    @property
    @_check_types.do
    def diameter(self) -> float:
        return self._diameter

    @diameter.setter
    @_check_types.do
    def diameter(self, value: float) -> None:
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
        """(Re-)bind this bundle's own _update_position callback to every
        current interior waypoint's live Point, unbinding it from
        whatever set was bound before -- mirrors
        objects_3d.bundle.Bundle._bind_waypoints exactly.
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
        """Defer this bundle's own :meth:`_recalculate_geometry` rebuild
        across a batch of several of its own points moving one at a
        time -- mirrors ``objects_pegboard.wire.Wire``'s identical
        method exactly; see its own docstring.
        """
        self._update_suspended = True

    @_debug.logfunc
    @_check_types.do
    def resume_updates(self, recalculate: bool = True) -> None:
        """Undo :meth:`suspend_updates` -- mirrors
        ``objects_pegboard.wire.Wire``'s identical method exactly; see
        its own docstring.
        """
        self._update_suspended = False

        was_pending = self._update_pending
        self._update_pending = False
        if recalculate and was_pending:
            self._recalculate_geometry()

    @_debug.logfunc
    @_check_types.do
    def refresh_waypoints(self) -> None:
        """Public entry point for handlers: call after this bundle's own
        peg-board waypoint rows change (added, removed, or reordered) so
        live callbacks and cached geometry all catch up.

        Always re-derives the waypoint set and recalculates
        unconditionally -- mirrors ``objects_pegboard.wire.Wire.
        refresh_waypoints`` exactly; see its own docstring.
        """
        self._bind_waypoints()
        self._recalculate_geometry()
        self.pegboard.Refresh()

    @_check_types.do
    def refresh_diameter(self) -> None:
        """Public entry point for handlers: call after anything that
        could change this bundle's own effective diameter (its wire
        content, or which branch(es) it's attached to -- see
        ``handlers.bundle_diameter``'s own module docstring) so the
        rendered geometry catches up. Growing an attached branch's own
        ``diameter`` to match, when the wires need more room than its
        own minimum allows, is a side effect of the recompute itself.
        """
        self.diameter = _bundle_diameter.effective_diameter(self.db_obj)
        self._recalculate_geometry()
        self.pegboard.Refresh()

    @_check_types.do
    def set_start_position(self, point: _point.Point) -> None:
        """Repoint this bundle's own start end to *point* entirely --
        see objects_3d.bundle.Bundle.set_start_position (same reasoning).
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
        """See :meth:`set_start_position`."""
        self._p2.unbind(self._update_position)
        self._p2.unbind(self._invalidate_is_tight)
        self._p2 = point
        self._p2.bind(self._update_position)
        self._p2.bind(self._invalidate_is_tight)
        self._invalidate_is_tight(None)
        self._recalculate_geometry()

    @_check_types.do
    def _update_scale(self, scale: _point.Point) -> None:
        # Diameter changes go through the diameter property above;
        # length (scale.z) is a derived aggregate recomputed by
        # _recalculate_geometry, never written directly -- mirrors
        # objects_3d.bundle.Bundle's own no-op override.
        pass

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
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
        """Every (p1, p2) sub-segment from start, through each interior
        waypoint in idx order, to stop -- as numpy arrays. A bundle with
        no interior waypoints is just the one (start, stop) pair.
        """
        points = [self._p1.as_numpy]
        for point in self._waypoint_points:
            points.append(point.as_numpy)
        points.append(self._p2.as_numpy)

        return list(zip(points, points[1:]))

    @staticmethod
    @_check_types.do
    def _rotation_from_direction(direction: np.ndarray) -> _angle.Angle:
        """Rotate the unit cylinder's local +Z axis to point along
        *direction* -- mirrors
        objects_3d.bundle.Bundle._rotation_from_direction exactly (same
        math, same reasoning); duplicated locally rather than shared
        since that method lives on objects_3d.mixins.WireTypeMixin,
        which otherwise pulls in 3D-only mouse-ray/hit-test machinery
        (editor3d.camera, unproject_from_ndc) this class has no use for.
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
    def _segment_transforms(self) -> Iterator[tuple[_point.Point, _angle.Angle, _point.Point, float]]:
        """Yield (position, angle, scale, length) for every sub-segment
        of this bundle's current path -- mirrors
        objects_3d.bundle.Bundle._segment_transforms exactly.
        """
        diameter = self._scale.x

        for seg_p1, seg_p2 in self._segments():
            seg_vec = seg_p2 - seg_p1
            seg_len = float(np.linalg.norm(seg_vec))
            if seg_len < 1e-6:
                continue

            direction = seg_vec / seg_len
            seg_angle = self._rotation_from_direction(direction)
            seg_position = _point.Point(*seg_p1)
            seg_scale = _point.Point(diameter, diameter, seg_len)

            yield seg_position, seg_angle, seg_scale, seg_len

    @_debug.logfunc
    @_check_types.do
    def _recalculate_geometry(self) -> None:
        """Compute total length and OBB/AABB from the bundle's current
        start/interior-waypoints/stop path -- mirrors
        objects_3d.bundle.Bundle._recalculate_geometry, minus the
        aggregate-chord-angle bookkeeping (nothing here reads
        self._angle for anything other than triggering _update_angle's
        own recompute, unlike 3D where other code reads .angle on a
        bundle).

        No-ops (just marking :attr:`_update_pending`) while
        :meth:`suspend_updates` has this bundle's own recalculation
        suspended -- mirrors ``objects_pegboard.wire.Wire``'s identical
        gate exactly; see its own docstring for why it lives here and
        not in :meth:`_update_position`.
        """
        self._twist_plan = None

        if self._update_suspended:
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
        """Recompute geometry immediately, not deferred to the next
        render pass -- bound to the start/stop endpoints and every
        interior waypoint (see :meth:`_bind_waypoints`).

        See :meth:`_recalculate_geometry`'s own docstring for the
        suspend/resume gate -- it lives there, not here.
        """
        self._recalculate_geometry()

    @_debug.logfunc
    @_check_types.do
    def _compute_obb(self) -> None:
        """Union AABB across every sub-segment, expressed as an 8-corner
        box -- mirrors objects_3d.bundle.Bundle._compute_obb exactly
        (same reasoning: a single rigid OBB has no meaningful
        orientation for a bundle with more than one bend).
        """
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
        """See :meth:`_compute_obb` -- same union-of-segments envelope."""
        if self._vbo is None:
            return

        corners = self._segment_world_corners()
        if corners is None:
            return

        aabb = _utils.adjust_aabb(corners)

        self._aabb[:] = aabb

    @_check_types.do
    def _segment_world_corners(self) -> np.ndarray:
        """World-space AABB corners (8 per segment) for every
        sub-segment, stacked into one array -- mirrors
        objects_3d.bundle.Bundle._segment_world_corners exactly.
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
        """Precise per-segment mesh hit test (see BaseVar.hit_test_step3):
        tests every sub-segment's own transformed triangles individually
        instead of assuming one rigid transform for the whole bundle --
        mirrors objects_3d.bundle.Bundle.hit_test_step3 exactly. Without
        this override, picking falls back to BaseVar's default single-
        transform test (self._position/self._angle/self._scale), which
        for a multi-segment bundle is only ever correct for one running
        exactly along +Z from its start point -- every other bundle was
        silently unselectable in the peg-board view.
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
        """Draw the bundle: hand it to the frame's batch (``objects/mixins/tube.py``), drawn with every wire and cable of the frame
        in one call when the canvas has drawn its objects. The path's corners are rounded to a bend of one diameter, as in the 3D
        editor.

        Called once per bundle per frame, so not wrapped in ``check_types.do``.
        """
        self._render_tubes()

    @_check_types.do
    def touching_edges(self, point_pegboard_id: bytes) -> list:
        """Return this bundle's chain edges touching *point_pegboard_id*
        -- see ``chain_edges.touching_edges``.
        """
        return _chain_edges.touching_edges(self.db_obj, point_pegboard_id)

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """Segment drag -- same shape ``objects_pegboard.wire.Wire``'s own
        segment-drag case covers, via
        ``drag_handlers.editor_pegboard.bundle.Bundle``'s own
        self-contained implementation (not shared with ``wire``'s drag
        handler -- see that module's own docstring for why: it's now
        built on ``handlers.wire_drag_base.WireDragBase``, which assumes
        a real wire catalog part for its snap-probe compat checks, a
        shape ``PJTBundle.part`` doesn't have).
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
        """Bundle start position (Point instance)."""
        return self._p1

    @property
    @_check_types.do
    def stop_position(self) -> _point.Point:
        """Bundle stop position (Point instance)."""
        return self._p2

    @_check_types.do
    def get_context_menu(self) -> "BundleMenu":
        """Return this bundle's own right-click context menu (see
        ``ui/mainframe.py``'s ``_on_obj_right_click_pegboard``).
        """
        return BundleMenu(self.pegboard.editor, self)


class BundleMenu(QtWidgets.QMenu):
    """Right-click menu for a pegboard Bundle."""

    @_check_types.do
    def __init__(self, canvas: "_editor_pegboard.EditorPegboardPanel", selected: Bundle):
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
        """Start the interactive waypoint-placement flow (see
        add_handlers.editor_pegboard.bundle_layout), seeded at the point
        that was right-clicked to open this menu.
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
            _bundle_layout_pegboard.BundleLayout.start_add(mainframe, bundle, initial_pos)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_delete_layout(self) -> None:
        """Remove the waypoint nearest the right click that opened this menu."""
        self.selected.delete_closest_waypoint(self.selected._context_menu_click_pos)  # NOQA

    @_check_types.do
    def on_show_table(self) -> None:
        """Show this bundle's own peg-board wire table -- creating it
        the first time, or just re-showing it (see
        ``BasePegboard.show_table``).
        """
        self.selected.show_table()

    @_check_types.do
    def _find_concentric(self) -> _Union["_pjt_concentric.PJTConcentric", None]:
        """The concentric this bundle uses (its own, or the one of the transition
        branch it is plugged into), without making one."""
        from ...handlers import concentric_handler as _concentric_handler  # NOQA -- avoid a cycle at import time

        return _concentric_handler.find_concentric_for_bundle(self.selected.db_obj)

    @_check_types.do
    def on_show_concentric_section(self) -> None:
        """Show this bundle's concentric section widget -- making the concentric
        and the widget's row the first time (at the nearest free spot to the
        bundle's midpoint), re-showing a closed one otherwise (see
        ``BasePegboard.show_concentric_section``)."""
        from ...handlers import concentric_handler as _concentric_handler  # NOQA -- avoid a cycle at import time

        concentric = _concentric_handler.concentric_for_bundle(
            self.selected.db_obj.table.db, self.selected.db_obj)

        start = self.selected.start_position
        stop = self.selected.stop_position
        midpoint = _point.Point((start.x + stop.x) / 2.0, 0.0, (start.z + stop.z) / 2.0)

        self.selected.show_concentric_section(concentric, midpoint)

    @_check_types.do
    def on_repack_concentric(self) -> None:
        """Lay this bundle's concentric out again with the layer rules (``ui.dialogs.concentric_layout_dialog``)."""
        from ...ui.dialogs import concentric_layout_dialog as _layout_dialog  # NOQA -- avoid a cycle at import time

        concentric = self._find_concentric()

        if concentric is not None:
            _layout_dialog.repack_concentric(self.selected.parent.mainframe, concentric)

    @_check_types.do
    def on_repack_concentric_ai(self) -> None:
        """Lay this bundle's concentric out again, with an AI recommendation (``ui.dialogs.concentric_layout_dialog``)."""
        from ...ui.dialogs import concentric_layout_dialog as _layout_dialog  # NOQA -- avoid a cycle at import time

        concentric = self._find_concentric()

        if concentric is not None:
            _layout_dialog.repack_concentric_with_ai(self.selected.parent.mainframe, concentric)

    @_check_types.do
    def on_select(self) -> None:
        """Make this bundle the active selection."""
        from ...objects.objects_3d import menu_ops as _menu_ops
        _menu_ops.select_object_for_object(self.selected.parent.mainframe, self.selected.parent)

    @_check_types.do
    def on_delete(self) -> None:
        """Delete this bundle from the project."""
        from ...objects.objects_3d import menu_ops as _menu_ops
        _menu_ops.delete_object(self.selected)

    @_check_types.do
    def on_properties(self) -> None:
        """Show this bundle's properties in the object editor."""
        from ...objects.objects_3d import menu_ops as _menu_ops
        _menu_ops.show_properties_for_object(self.selected.parent.mainframe, self.selected.parent)
