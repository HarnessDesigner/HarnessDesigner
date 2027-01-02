# © 2025-2026 Kevin G. Schlosser

"""
3D editor view of a wire service loop, the coil of spare wire in a run.

Holds :class:`WireServiceLoop`, its stripe
(:class:`WireServiceLoopStripe`), its context menu
(:class:`WireServiceLoopMenu`) and :class:`WireRoll`, the frozen pose used to
roll a loop about its wire. The collision search that places a loop clear of
its neighbours is in the compiled module
:mod:`~harness_designer.objects.objects_3d.wire_service_loop_search`.

A loop's own frame is the axes of its mesh
(``shapes/cylinder_helix.create_vbo``): +X is its right (the coil's axis, the
side the doughnut hole is seen from), +Y its top (the loop's diameter) and
+Z its front (the two straight leads).
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np
from PySide6 import QtCore, QtWidgets

from ...geometry import point as _point
from ...geometry import angle as _angle
from . import base_3d as _base_3d
from . import menu_ops as _menu_ops
from . import wire_service_loop_search as _loop_search
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ... import config as _config
from ...shapes import cylinder_helix as _cylinder_helix
from ... import check_types as _check_types
from ... import color as _color
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ...ui.editor_3d import editor_3d as _editor_3d
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_wire_service_loop as _pjt_wire_service_loop
    from .. import wire_service_loop as _wire_service_loop
    from .. import wire as _wire
    from .. import wire_marker as _wire_marker
    from ...database.project_db import pjt_point3d as _pjt_point3d
    from ...drag_handlers import base as _drag_base
    from ... import ui as _ui
    from ...gl import vbo as _vbo_base
    from ...shapes import text as _text


Config = _config.Config.editor_3d


# The roll search turns the loop about the wire in steps of this many degrees at
# the spot it is on, where a narrow gap matters, and in the coarser steps while it
# slides along the wire, where a long slide multiplies the work.
_ROLL_STEP_DEG = 2.0
_SLIDE_ROLL_STEP_DEG = 6.0

# Most bends one slide (the distance one mouse event asks for) will carry the
# loop round: the distance is only a few mm, so this only ever matters for a
# wire with waypoints packed closer together than the loop is long.
_MAX_SLIDE_HOPS = 8

# points are float32: two this close together are the same place
_SAME_PLACE_MM = 1e-4


@_check_types.do
def _wire_pivot(
    before: np.ndarray, after: np.ndarray, start: np.ndarray, stop: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """
    Work out the axis and pivot the loop rolls about.

    The axle is the wire itself: the line through *before* and *after*. The line
    between the loop's own start and stop points is not that line (it sits at an
    angle to the coil's axis, so rolling about it makes the coil wobble). The two
    lines meet at the start point, which is on the wire, and that meeting point
    is the pivot. When the lines never meet (parallel, or skew from rounding) the
    pivot is the point of the wire's line nearest the start point.

    :param before: Wire point just before the loop.
    :type before: :class:`numpy.ndarray`

    :param after: Wire point just after the loop.
    :type after: :class:`numpy.ndarray`

    :param start: The loop's start point.
    :type start: :class:`numpy.ndarray`

    :param stop: The loop's stop point.
    :type stop: :class:`numpy.ndarray`

    :returns: The unit axis and the pivot point.
    :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
    """

    axis = after - before
    axis = axis / np.linalg.norm(axis)

    v = stop - start
    w0 = before - start
    b = float(np.dot(axis, v))
    c = float(np.dot(v, v))
    d = float(np.dot(axis, w0))
    e = float(np.dot(v, w0))
    denom = c - b * b

    if denom < 1e-6 * c:
        s = -d
    else:
        s = (b * e - c * d) / denom

    return axis, before + s * axis


# The loop's frame is the mesh's own axes (shapes/cylinder_helix.create_vbo): +X is its
# right (the coil's axis: the doughnut hole is seen from that side), +Y its top (the
# loop's diameter) and +Z its front (the two straight leads). They are the columns of its
# rotation matrix, and its Euler (Ry . Rx . Rz, see rotation_handlers/rotation_mesh.py)
# is read straight off them -- see _frame_euler.

# How near to straight up or down the front may point before _frame_euler stops reading
# the yaw off it (the length of the front's horizontal part is what is compared).
_GIMBAL_EPS = 3e-4


@_check_types.do
def _wrap_degrees(value: float) -> float:
    """
    Bring an angle in degrees into the range [-180, 180).

    :param value: Angle in degrees.
    :type value: float

    :returns: The same angle inside the range.
    :rtype: float
    """

    return (value + 180.0) % 360.0 - 180.0


@_check_types.do
def _frame_euler(matrix: np.ndarray, seed: tuple[float, float, float]) -> tuple[float, float, float]:
    """
    Read the Euler angles of the loop off its rotation matrix.

    The columns of the matrix are where the loop's right (+X), top (+Y) and front
    (+Z) point in the world. The front gives the pitch (how far it tips out of
    the horizontal plane) and the yaw (its heading). The roll is how far the top
    has turned about the front, read from the heights of the right and top
    vectors. The order is ``Ry . Rx . Rz``.

    The matrix alone cannot decide two things, and *seed* decides them:

    * two triples: every orientation has both ``(ex, ey, ez)`` and
                   ``(180 - ex, ey + 180, ez + 180)``. The one nearest the seed
                   is used, so a loop whose pitch is already past 90 degrees (the
                   gizmo writes values up to +/-180) keeps it.
    * vertical front: yaw and roll then turn about the same line and only their
                      sum is fixed. The roll is held at the seed's and the yaw is
                      the heading of the right vector with that roll undone.

    :param matrix: The loop's rotation matrix.
    :type matrix: :class:`numpy.ndarray`

    :param seed: Euler angles in degrees the loop has now.
    :type seed: tuple[float, float, float]

    :returns: Euler angles in degrees as (pitch, yaw, roll).
    :rtype: tuple[float, float, float]
    """

    right = matrix[:, 0]
    top = matrix[:, 1]
    front = matrix[:, 2]

    flat = float(np.hypot(front[0], front[2]))
    pitch = float(np.degrees(np.arctan2(-front[1], flat)))

    if flat <= _GIMBAL_EPS:
        roll = float(np.radians(seed[2]))
        level = right * np.cos(roll) - top * np.sin(roll)
        yaw = float(np.degrees(np.arctan2(-level[2], level[0])))

        return _wrap_degrees(pitch), _wrap_degrees(yaw), _wrap_degrees(seed[2])

    yaw = float(np.degrees(np.arctan2(front[0], front[2])))
    roll = float(np.degrees(np.arctan2(right[1], top[1])))

    first = (_wrap_degrees(pitch), _wrap_degrees(yaw), _wrap_degrees(roll))
    second = (_wrap_degrees(180.0 - pitch), _wrap_degrees(yaw + 180.0), _wrap_degrees(roll + 180.0))

    def away(triple: tuple[float, float, float]) -> float:
        """
        Measure how far an Euler triple is from the seed.

        :param triple: Euler angles in degrees.
        :type triple: tuple[float, float, float]

        :returns: Sum of the wrapped absolute differences, in degrees.
        :rtype: float
        """

        return sum(abs(_wrap_degrees(t - s)) for t, s in zip(triple, seed))

    return first if away(first) <= away(second) else second


class WireRoll:
    """
    A roll of a loop about its wire, frozen at the pose it began from.

    :meth:`pose` is always worked out from that starting pose, never from the
    loop's current one, so a drag cannot accumulate drift and a roll of 0 puts
    the loop back where it began.

    A roll is a rigid rotation of the mesh and of the start point about the axle
    through the pivot (see :func:`_wire_pivot`). The object turns about its own
    origin, so it needs the roll composed after its starting angle (``R' = Q R0``,
    Q a rotation about a world axis) together with the start point carried round
    the pivot. It is the same roll
    :meth:`WireServiceLoop._resolve_collision` makes.

    Public attributes:

    * axis: Unit direction of the wire through the loop (float64).
    * pivot: Where that wire meets the line between the loop's start and stop
             points (float64).
    * matrix: The loop's rotation matrix (``Angle.as_matrix_numpy``, the column
              vector R) when the roll began (float64).
    * start: The loop's start point when the roll began (float64).
    """

    @_check_types.do
    def __init__(self, axis: np.ndarray, pivot: np.ndarray, matrix: np.ndarray, start: np.ndarray):
        """
        Store the starting pose of a roll.

        :param axis: Unit direction of the wire through the loop.
        :type axis: :class:`numpy.ndarray`

        :param pivot: Point on the axle the roll turns about.
        :type pivot: :class:`numpy.ndarray`

        :param matrix: The loop's rotation matrix when the roll began.
        :type matrix: :class:`numpy.ndarray`

        :param start: The loop's start point when the roll began.
        :type start: :class:`numpy.ndarray`
        """

        self.axis = axis
        self.pivot = pivot
        self.matrix = matrix
        self.start = start

    @_check_types.do
    def pose(self, degrees: float) -> tuple[np.ndarray, _angle.Angle]:
        """
        Work out where the loop is after rolling from the starting pose.

        :param degrees: Roll angle, right handed about :attr:`axis`.
        :type degrees: float

        :returns: The start point and the angle of the rolled loop.
        :rtype: tuple[:class:`numpy.ndarray`, :class:`~harness_designer.geometry.angle.Angle`]
        """

        theta = np.radians(degrees)
        x, y, z = self.axis

        cross = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]], dtype=np.float64)
        rotation = np.eye(3) + np.sin(theta) * cross + (1.0 - np.cos(theta)) * (cross @ cross)

        start = self.pivot + rotation @ (self.start - self.pivot)
        angle = _angle.Angle.from_matrix((rotation @ self.matrix).astype(np.float32))

        return start, angle


class _MoveSession:
    """
    Collision candidate state cached for one interactive move or rotate.

    None of it changes during a single continuous drag, so it is computed once
    when the drag starts instead of on every intermediate update. See
    :meth:`WireServiceLoop.begin_move_session`.

    Public attributes:

    * attached: Wires touching the loop's start and stop points.
    * markers: Wire markers on those wires.
    * loop_search: C search object holding every candidate box (one per wire
                   section, one per other loop or marker), the shape each mesh
                   really is, and the loop's own mesh.
    """

    attached: list | None = None
    markers: list | None = None
    loop_search: _loop_search.LoopSearch | None = None


# TODO: update this to the new style of wire rendering (objects/mixins/tube.py). The loop
#       and its stripe (WireServiceLoopStripe below) are still separate prebuilt meshes
#       from shapes/cylinder_helix.py.
@capturable()
class WireServiceLoop(_base_3d.Base3D):
    """
    3D view object of a wire service loop.

    A helix shaped part that joins a start point to a stop point derived from the
    loop's own geometry (see :meth:`_sync_stop_position`).

    The base class only knows about one Point, the start, which is what the
    render pivot, bounding boxes and floor lock key off. The stop point is this
    class's concern: :meth:`_update_position` and :meth:`_update_angle` are
    overridden so that it is recomputed whenever the start point moves or the
    loop rotates. A caller only moves the start point; the stop point and the
    rotation about the loop's centroid are handled here.

    A move or rotation is also followed by a collision search that rolls the loop
    about its wire, and slides it along the wire if it must.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_p1', severity=2),
        Attr('_p2', severity=2),
        Attr('_stripe', severity=2),
        Attr('_last_centroid', severity=2),
    )

    parent: "_wire_service_loop.WireServiceLoop" = None
    db_obj: "_pjt_wire_service_loop.PJTWireServiceLoop" = None

    @_check_types.do
    def __init__(self, parent: "_wire_service_loop.WireServiceLoop",
                 db_obj: "_pjt_wire_service_loop.PJTWireServiceLoop"):
        """
        Build the loop, its stripe, and place it clear of its neighbours.

        The stop point is always derived afresh from the start point, angle and
        scale instead of trusting what was last saved, which also repairs stale
        data. Collision avoidance runs on this first placement too.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop`

        :param db_obj: Project database row of the loop.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire_service_loop.PJTWireServiceLoop`
        """

        with parent.mainframe.editor3d.context:
            self._part = db_obj.part
            color = self._part.color.ui
            material = _materials.Plastic(color)

            position = db_obj.start_position3d
            position2 = db_obj.stop_position3d

            vbo = _cylinder_helix.create_vbo()
            diameter = self._part.od_mm
            scale = _point.Point(diameter, diameter, diameter)
            angle = db_obj.angle3d

            self._last_centroid: np.ndarray | None = None
            # Last pose _resolve_collision actually verified as clear -- the
            # fallback to revert to if a later resolve attempt can't find any
            # clear spot at all (see _resolve_collision).
            self._last_resolved_position: np.ndarray | None = None
            self._last_resolved_quat: np.ndarray | None = None
            # Set by begin_move_session/cleared by end_move_session -- see
            # both, and _resolve_collision.
            self._move_session: _MoveSession | None = None
            # Whether a drag slides the loop along its wire instead of moving
            # it freely (the context menu's "Lock to Wire"). Not saved: off
            # again when the project is reloaded.
            self._lock_to_wire = False

            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

            self._p1 = position
            self._p2 = position2

            # Always derive the stop point fresh from the start point/angle/
            # scale rather than trusting whatever was last persisted -- keeps
            # this the single source of truth regardless of how the row got
            # here (self-heals any stale data from before this existed).
            self._last_centroid = self._world_centroid()
            self._sync_stop_position()

            # Collision avoidance runs "anytime a service loop is being moved"
            # (see _resolve_collision) -- that includes the very first
            # placement, not just later interactive moves. Opening a project moves
            # nothing: the saved pose stays, and is the one to go back to.
            if parent.mainframe.project_loading:
                self._last_resolved_position = position.as_numpy.copy()
                self._last_resolved_quat = np.array(angle.as_quat_float, dtype=np.float64)
            else:
                self._resolve_collision()
                self._sync_stop_position()
                self._last_centroid = self._world_centroid()

            stripe_color = self._part.stripe_color

            if stripe_color is not None:
                self._stripe = WireServiceLoopStripe(parent, self, stripe_color.ui, scale, angle, position)
                # WireStripe's db_obj is always None (it's not its own DB row --
                # see WireStripe.__init__), so Base3D.__init__ hits the
                # `except AttributeError: self._is_visible = False` branch and
                # the stripe is built permanently invisible. Sync it to the
                # wire's own just-computed visibility here.
                self._stripe.is_visible = self._is_visible

                self.editor3d.Refresh()

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the loop is drawn smooth shaded.

        Falls back to the 3D editor's ``smooth_wires`` setting when the row has no
        value of its own.

        :returns: True for smooth shading.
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
        Store the smooth shading choice on this object and its row.

        :param value: True or False, or None to follow the editor setting.
        :type value: bool | None
        """

        self._smooth = value

        try:
            self.db_obj.smooth = value
        except AttributeError:
            pass

    @_check_types.do
    def _world_centroid(self) -> np.ndarray:
        """
        Compute the world position of the centroid of the loop's own box.

        This is the point an ordinary rotation turns about, not either connection
        point.

        :returns: Centroid as a 3 element array.
        :rtype: :class:`numpy.ndarray`
        """

        centroid = self._vbo.local_obb.mean(axis=0)
        centroid = centroid * self._scale.as_numpy
        centroid = centroid @ self._angle
        centroid = centroid + self._position.as_numpy

        return centroid

    @_check_types.do
    def _sync_stop_position(self) -> None:
        """
        Move the stop point to where the current pose puts it.

        The mesh's own endpoint is scaled, rotated and translated by the loop's
        scale, angle and start position.
        """

        tmp = self._vbo.endpoint.copy()
        tmp *= self._scale
        tmp @= self._angle
        tmp += self._position

        # adding nothing to a point still runs every callback on it: the row is saved again and the wire on it is
        # rebuilt, so a stop point that is already there is left alone
        if not np.allclose(tmp.as_numpy, self._p2.as_numpy, rtol=0.0, atol=_SAME_PLACE_MM):
            self._p2 += tmp - self._p2

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        React to a move of the start point.

        After the base class has updated the bounding boxes and floor lock, any
        collision the move caused is resolved, the stop point is recomputed and the
        centroid baseline used by :meth:`_update_angle` is refreshed.

        :param position: The start Point.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        super()._update_position(position)
        self._resolve_collision()
        self._sync_stop_position()
        self._last_centroid = self._world_centroid()

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
        """
        React to a rotation by turning the loop about its centroid.

        The base class renders about the start point, so turning about the centroid
        means moving the start point by however far the centroid would otherwise
        shift under the new angle. That happens before the base class bookkeeping
        runs. Only this object's own position listener is unbound for the write, so
        anything else sharing the Point (such as an attached wire's end) still sees
        the move.

        Not used for one shot placement, see :meth:`set_placement`.

        :param angle: The loop's Angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        if self._last_centroid is not None:
            # Where the centroid would land if the position stayed put,
            # under the angle that was just applied.
            unshifted_centroid = self._world_centroid()
            delta = self._last_centroid - unshifted_centroid

            if not np.allclose(delta, 0.0, atol=1e-9):
                self._position.unbind(self._update_position)

                try:
                    self._position += _point.Point(*[float(v) for v in delta])
                finally:
                    self._position.bind(self._update_position)

        super()._update_angle(angle)

        self._resolve_collision()
        self._sync_stop_position()
        self._last_centroid = self._world_centroid()

    @_check_types.do
    def _write_angle(self, target_angle: _angle.Angle) -> None:
        """
        Write an exact rotation into the loop's angle.

        Angle changes in this codebase are made through Euler values, never through
        the raw quaternion alone (quaternion to Euler is ambiguous under gimbal
        lock). So the Euler fields are set inside the angle's write context, then the
        quaternion and matrix are corrected to the exact target and the callbacks are
        fired again. This mirrors ``HandlerBase.reset_angle`` and
        ``set_angle_from_housing``. The caller unbinds and rebinds
        :meth:`_update_angle` if it needs to.

        *target_angle* must carry its Euler. An Angle built by ``from_quat`` or
        ``from_matrix`` has none cached, so ``(nan, nan, nan)`` would be written
        while the quaternion and matrix stayed exact, and the rotation rings (planned
        from Euler) would lose their X and Z rings. See :meth:`_angle_from_quat`.

        :param target_angle: Rotation to take on.
        :type target_angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        euler = target_angle.as_euler_float
        with self._angle:
            self._angle.x = euler[0]
            self._angle.y = euler[1]
            self._angle.z = euler[2]
            self._angle._matrix[:] = target_angle.as_matrix_numpy  # NOQA

        self._angle._q.w = target_angle._q.w  # NOQA
        self._angle._q.x = target_angle._q.x  # NOQA
        self._angle._q.y = target_angle._q.y  # NOQA
        self._angle._q.z = target_angle._q.z  # NOQA
        self._angle._process_callbacks()  # NOQA

    @_check_types.do
    def _angle_from_quat(self, quat: np.ndarray) -> _angle.Angle:
        """
        Make an Angle from a quaternion, with matching Euler values.

        The Euler is read off the loop's frame (:func:`_frame_euler`), seeded with
        the Euler the loop has now. ``Quaternion.as_euler`` is never used.

        :param quat: Quaternion as ``[w, x, y, z]``.
        :type quat: :class:`numpy.ndarray`

        :returns: The new angle.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        matrix = _angle.Angle.from_quat(quat.tolist()).as_matrix_numpy.astype(np.float64)
        euler = _frame_euler(matrix, self._angle.as_euler_float)

        return _angle.Angle.from_quat(quat.tolist(), euler_angles=list(euler))

    @_check_types.do
    def _implied_stop(self) -> np.ndarray:
        """
        Compute where the stop point should be, without writing it.

        The same formula as :meth:`_sync_stop_position`. Used instead of the stored
        stop point because a resolve that runs in the middle of a move (new start
        point, stop not yet synced) needs a consistent pair.

        :returns: Stop position as a 3 element array.
        :rtype: :class:`numpy.ndarray`
        """

        # vbo.endpoint is a Point (np.asarray cannot take one), and Point.as_numpy is float32
        stop = self._vbo.endpoint.as_numpy.astype(np.float64) * self._scale.as_numpy

        return self._angle.as_matrix_numpy @ stop + self._position.as_numpy

    @_check_types.do
    def _wire_points(self, attached: list["_wire.Wire"]) -> tuple[np.ndarray, np.ndarray] | None:
        """
        Find the wire points on either side of the loop.

        The one before is the previous point of the attached wire that ends at the
        loop's stop point (a waypoint or that wire's start). The one after is the
        next point of the attached wire that starts at the loop's start point.

        The stop point is on the side the wire comes from and the start point on the
        side it goes to: the helix endpoint lies behind its start along the wire, and
        ``split_wire_for_loop`` (in the 3D add handler) leaves the first half ending
        at the stop point and the second starting at the start point.

        :param attached: Wires touching the loop's start and stop points.
        :type attached: list[:class:`~harness_designer.objects.wire.Wire`]

        :returns: The (before, after) positions as float64 arrays, or None unless
                  both exist.
        :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`] | None
        """

        before = None
        after = None

        for w in attached:
            points = [w.obj3d.start_position.as_numpy]
            points.extend(waypoint.point.as_numpy for waypoint in w.db_obj.waypoints3d)
            points.append(w.obj3d.stop_position.as_numpy)

            if w.obj3d.stop_position.db_id == self._p2.db_id:
                before = points[-2]

            if w.obj3d.start_position.db_id == self._p1.db_id:
                after = points[1]

        if before is None or after is None:
            return None

        # Point.as_numpy is float32; the pivot maths (a near-parallel test, dot
        # products of long vectors) wants float64
        return before.astype(np.float64), after.astype(np.float64)

    @_check_types.do
    def _attached_wires(self) -> list["_wire.Wire"]:
        """
        Find the wires that share the loop's start or stop point.

        They are matched by point database id. Being adjacent by construction, they
        are never counted as a collision.

        :returns: The attached wires.
        :rtype: list[:class:`~harness_designer.objects.wire.Wire`]
        """

        ids = {self._p1.db_id, self._p2.db_id}
        return [
            w for w in self.mainframe.project.wires
            if w.obj3d.start_position.db_id in ids or w.obj3d.stop_position.db_id in ids
        ]

    @_check_types.do
    def _markers_on_attached_wires(self) -> list["_wire_marker.WireMarker"]:
        """
        Find the wire markers that sit on the attached wires.

        They are both collision obstacles and hard slide boundaries: a collision
        slide never crosses a marker to reach clear space beyond it.

        :returns: The markers, empty when no wire is attached.
        :rtype: list[:class:`~harness_designer.objects.wire_marker.WireMarker`]
        """

        wire_ids = {w.db_obj.db_id for w in self._attached_wires()}
        if not wire_ids:
            return []
        return [m for m in self.mainframe.project.wire_markers if m.db_obj.wire_id in wire_ids]

    @_check_types.do
    def _apply_resolved(self, position_np: np.ndarray, q_arr: np.ndarray) -> None:
        """
        Set a start position and rotation without the normal callbacks.

        The search that produced the pair already accounts for both together, so
        going through :meth:`_update_position` or :meth:`_update_angle` (which would,
        for example, apply the centroid compensation again) would spoil the placement
        just verified as clear. The bounding boxes are recomputed.

        :param position_np: New start position.
        :type position_np: :class:`numpy.ndarray`

        :param q_arr: New rotation as ``[w, x, y, z]``.
        :type q_arr: :class:`numpy.ndarray`
        """

        current_pos = self._position.as_numpy
        if not np.allclose(position_np, current_pos, atol=1e-9):
            self._position.unbind(self._update_position)

            try:
                self._position += _point.Point(*[float(v) for v in (position_np - current_pos)])
            finally:
                self._position.bind(self._update_position)

        current_q = np.array(self._angle.as_quat_float, dtype=np.float64)
        if not np.allclose(q_arr, current_q, atol=1e-9):
            self._angle.unbind(self._update_angle)

            try:
                self._write_angle(self._angle_from_quat(q_arr))
            finally:
                self._angle.bind(self._update_angle)

        self._compute_obb()
        self._compute_aabb()

    @_check_types.do
    def _viewport_candidates(self) -> list:
        """
        List the visible wires and other service loops.

        This is the filter of :meth:`begin_move_session`. It is a rendering frustum
        test, not a spatial one, so an obstacle that is close in world space but just
        off screen is missed. That is accepted: the user is looking at the wire they
        clicked, and a new move session rebuilds the list. There is no further
        distance cull because the C search rejects a far box with one compare.

        :returns: Wrapper objects of the candidates.
        :rtype: list
        """

        return [
            view.parent for view in self._aabb_manager.visible_objects()
            if view.parent is not self.parent
            and (view.parent.is_wire or view.parent.is_wire_service_loop)
        ]

    @_check_types.do
    def begin_move_session(self) -> None:
        """
        Cache the collision candidates for one whole move or rotate.

        Every candidate's boxes are handed to the C search once, instead of being
        rebuilt on each intermediate update of a continuous drag. Call it when a drag,
        rotation or interactive placement starts, and pair it with
        :meth:`end_move_session`.

        A wire contributes one box per section, tagged as a cylinder: its single box
        would cover the whole path and be far larger than a bent or diagonal wire.
        Another loop or a marker contributes its one box. The boxes are only the hit
        list; the search then tests the loop's own mesh against the real shape of
        every box that overlaps.
        """

        session = _MoveSession()
        session.attached = self._attached_wires()
        attached_wire_ids = {w.db_obj.db_id for w in session.attached}
        session.markers = self._markers_on_attached_wires()

        candidates = [
            obj for obj in self._viewport_candidates()
            if not (obj.is_wire and obj.db_obj.db_id in attached_wire_ids)
        ] + session.markers

        # Every candidate's collision boxes, each tagged with the shape its
        # mesh really is. A wire is one box per section (Wire.segment_obbs):
        # its pool OBB is the envelope of the whole path, which for a bent
        # or diagonal wire is a far larger box than the wire itself, and a
        # section's mesh is a cylinder (KIND_CYLINDER). Anything else
        # (another loop, a marker) is its single pool OBB (KIND_BOX). The
        # boxes are only the hit list: the search goes on to test this
        # loop's own mesh against the real shape of every box that overlaps.
        boxes = []
        kinds = []
        for candidate in candidates:
            if candidate.is_wire:
                for box in candidate.obj3d.segment_obbs():
                    boxes.append(box)
                    kinds.append(_loop_search.KIND_CYLINDER)
            elif candidate.obj3d.obb is not None:
                boxes.append(candidate.obj3d.obb)
                kinds.append(_loop_search.KIND_BOX)

        session.loop_search = _loop_search.LoopSearch(
            boxes, kinds, self._vbo.local_obb, self._scale.as_numpy,
            self._vbo.vertices.reshape(-1, 3))

        self._move_session = session

    @_check_types.do
    def end_move_session(self) -> None:
        """
        Drop the cache made by :meth:`begin_move_session`.

        Later resolves build a throw away session until a new one is started.
        """

        self._move_session = None

    @_check_types.do
    def _resolve_collision(self) -> None:
        """
        Roll, and if needed slide, the loop until it is clear.

        Obstacles are nearby wires, other loops and the markers on the attached
        wires. The loop's position and angle are changed as needed.

        The loop is a coil in a wire, so it can only spin about the wire. The axle
        runs through the wire points on either side (:meth:`_wire_points`), not
        between the loop's own start and stop points; the pivot is where the two lines
        meet (:func:`_wire_pivot`). What is committed is the angle the object itself
        needs for that roll (the roll composed with its current angle, since it turns
        about its own origin) together with the new start point.

        #. Look for the nearest clear roll at the current spot, in small steps
           outward from the current angle, either way.
        #. If none clears, slide along the wire in both directions, scanning the full
           turn at each step. Each direction stops at the wire point on that side or
           the nearest wire marker, whichever is closer.
        #. Keep whichever direction reaches a clear spot in fewer steps.
        #. If neither ever clears, go back to the last pose that was verified clear.
           Placing the loop beyond that point is not allowed; cancelling and placing
           it on the other side of the obstacle is the way out.

        All of the search runs in C (``LoopSearch.search``). A pose is clear when,
        for every candidate, either its box misses the loop's box or the loop's mesh
        misses the candidate's real shape. This method works out the axle, pivot and
        slide limits and applies the result.

        Runs from :meth:`_update_position`, :meth:`_update_angle` and once at the end
        of :meth:`__init__`, so any move triggers it. Nothing is done while the loop
        does not yet have a wire on both sides, for example while a project is still
        loading. If no move session is active a one shot session is built here rather
        than skipping collision avoidance.
        """

        session = self._move_session
        if session is None:
            self.begin_move_session()
            session = self._move_session
            self._move_session = None  # one-shot -- nothing to keep cached

        wire_points = self._wire_points(session.attached)
        if wire_points is None:
            return

        before, after = wire_points
        p1_np = self._p1.as_numpy.astype(np.float64)
        p2_np = self._implied_stop()
        axis, pivot = _wire_pivot(before, after, p1_np, p2_np)
        q0 = np.array(self._angle.as_quat_float, dtype=np.float64)
        scale_np = self._scale.as_numpy
        t0 = float(np.dot(self._position.as_numpy - p1_np, axis))

        # Bound each slide direction by the nearest obstacle point (the wire
        # point on that side, or a marker) projected onto the axle --
        # whichever is closer. The loop is not a point: along the axle it spans
        # from its start point to its stop point (the stop sits behind the
        # start), and it is the end that leads in each direction that has to
        # stop at the boundary.
        reach = float(np.dot(p2_np - p1_np, axis))
        lo = min(0.0, reach)
        hi = max(0.0, reach)

        boundary_ts = [float(np.dot(before - p1_np, axis)), float(np.dot(after - p1_np, axis))]
        for m in session.markers:
            boundary_ts.append(float(np.dot(m.obj3d.position.as_numpy - p1_np, axis)))

        pos_limit = min([bt - hi for bt in boundary_ts if bt >= t0 + hi], default=t0)
        neg_limit = max([bt - lo for bt in boundary_ts if bt <= t0 + lo], default=t0)

        step = max(float(scale_np[0]) * 0.5, 0.5)

        found = session.loop_search.search(
            p1_np, p2_np, pivot, axis, q0, t0, pos_limit, neg_limit, step,
            _ROLL_STEP_DEG, _SLIDE_ROLL_STEP_DEG)

        if found is not None:
            self._commit_resolved(
                np.array(found[3], dtype=np.float64), np.array(found[2], dtype=np.float64))
            return

        # Nothing clears anywhere within bounds -- revert to the last pose
        # actually verified clear, instead of leaving the loop sitting
        # wherever the move that triggered this attempt landed it (which
        # may itself be colliding). "The placement should not be allowed"
        # past this point; canceling and re-placing elsewhere is the way
        # out, not an automatic slide-through or a silently-accepted
        # collision.
        if self._last_resolved_position is not None:
            self._apply_resolved(self._last_resolved_position, self._last_resolved_quat)

    @_check_types.do
    def _commit_resolved(self, position_np: np.ndarray, q_arr: np.ndarray) -> None:
        """
        Apply a pose verified as clear and remember it as the fallback.

        :param position_np: Start position.
        :type position_np: :class:`numpy.ndarray`

        :param q_arr: Rotation as ``[w, x, y, z]``.
        :type q_arr: :class:`numpy.ndarray`
        """

        self._apply_resolved(position_np, q_arr)
        self._last_resolved_position = self._position.as_numpy.copy()
        self._last_resolved_quat = np.array(self._angle.as_quat_float, dtype=np.float64)

    @_check_types.do
    def set_placement(self, position: _point.Point, quat: np.ndarray) -> None:
        """
        Snap the loop to an exact start position and rotation in one step.

        Used to finalize interactive placement with a pose that has already been
        resolved. It skips the centroid compensation of :meth:`_update_angle` and
        does not run collision avoidance again.

        :param position: New start position.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :param quat: New rotation as ``[w, x, y, z]``.
        :type quat: :class:`numpy.ndarray`
        """

        target_angle = self._angle_from_quat(quat)

        self._position.unbind(self._update_position)
        self._angle.unbind(self._update_angle)
        try:
            self._position += position - self._position
            self._write_angle(target_angle)
        finally:
            self._position.bind(self._update_position)
            self._angle.bind(self._update_angle)

        self._compute_obb()
        self._compute_aabb()
        self._sync_stop_position()
        self._last_centroid = self._world_centroid()
        self.editor3d.Refresh(False)

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame", wire: "_wire.Wire", mouse_pos: _point.Point
    ) -> _Union["_wire_service_loop.WireServiceLoop", None]:
        """
        Start placing a service loop on a wire.

        Only reached from a wire's context menu, never from a toolbar tool. The wire
        is split at once, before the loop object is built (see
        :mod:`harness_designer.add_handlers.editor_3d.wire_service_loop` for why), so
        there is no placeholder preview phase. The loop is drawn in the preview color
        and an add handler is made active on the 3D canvas.

        :param mainframe: Application main window.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param wire: Wire the loop is put into.
        :type wire: :class:`~harness_designer.objects.wire.Wire`

        :param mouse_pos: Mouse position that picks the place on the wire.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: Wrapper object of the new loop, or None when no point on the wire
                  is found under the mouse.
        :rtype: :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop` | None
        """

        from ...add_handlers.editor_3d import wire_service_loop as _add_wsl
        from .. import wire_service_loop as _wsl_facade

        canvas = mainframe.editor3d.editor
        ptables = mainframe.project.ptables

        position, wire_angle, seg_idx = wire.obj3d.get_closest_point(mouse_pos)
        if position is None or wire_angle is None:
            return None

        preview_material = _materials.Plastic(
            _color.Color(*_config.Config.colors.add_object.preview_color))

        q_arr = np.array(wire_angle.as_quat_float, dtype=np.float64)

        p_start_db = ptables.pjt_points3d_table.insert(*position.as_float)
        p_stop_db = ptables.pjt_points3d_table.insert(*position.as_float)

        part = wire.db_obj.part
        name = f'{part.manufacturer.name} {part.part_number}'

        loop_db = ptables.pjt_wire_service_loops_table.insert(
            wire.db_obj.part_id, name,
            p_start_db.db_id, p_stop_db.db_id,
            wire.db_obj.circuit_id,
            True, q_arr, cable_conductor_id=wire.db_obj.cable_conductor_id)

        if wire.db_obj.operating_temp is not None:
            loop_db.operating_temp = wire.db_obj.operating_temp

        with mainframe.editor3d.context:
            split_state = _add_wsl.split_wire_for_loop(
                mainframe, wire, p_start_db.db_id, p_stop_db.db_id, seg_idx)

            # On the board the wire was cut at the same two places (handlers.wire_topology.split_wire_at_point): the loop's board
            # points are those cuts, as its 3D points are the 3D ones, so the two pieces of wire meet it there.
            after_loop = split_state.wire1.db_obj
            before_loop = split_state.wire2.db_obj
            board_after = ptables.pjt_wires_table.select('start_point_pegboard_id', id=after_loop.db_id)[0][0]
            board_before = ptables.pjt_wires_table.select('stop_point_pegboard_id', id=before_loop.db_id)[0][0]

            if board_after is not None and board_before is not None:
                loop_db.start_position_pegboard_id = board_after
                loop_db.stop_position_pegboard_id = board_before

            facade = _wsl_facade.WireServiceLoop(mainframe, loop_db)
            facade.identify(preview_material)

            facade.set_siblings(split_state.wire1, split_state.wire2)
            # wire1 is the wire AFTER the loop (it starts at the loop's start point and
            # keeps the original wire's stop end) and wire2 the one before it (it ends
            # at the loop's stop point and keeps the original start end), so the loop
            # is on wire1's START end and wire2's STOP end. The other ends keep
            # whatever split_wire_at_point handed them (a terminal, a splice).
            split_state.wire1.set_sibling(facade, split_state.wire1.obj3d.start_position)
            split_state.wire2.set_sibling(facade, split_state.wire2.obj3d.stop_position)

            facade.obj3d.begin_move_session()

        handler = _add_wsl.WireServiceLoop(canvas, facade, split_state)
        facade.obj3d._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.obj3d

        return facade

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Pass mouse input to an active add session, else to the base class.

        A finished add handler is released. The handler is held in a local because a
        CANCEL can delete this object's facade, which clears ``_active_handler``
        before the call returns.

        :param last_pos: Previous mouse position.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Current mouse position.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse moved since the button went down.
        :type had_motion: bool

        :param interaction_type: Kind of mouse event.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse, or None.
        :type clicked_object: :class:`~harness_designer.objects.ObjectBase` | None

        :returns: True if the event was consumed.
        :rtype: bool
        """

        from ...add_handlers.editor_3d import wire_service_loop as _add_wsl  # NOQA -- avoid a cycle at import time

        if isinstance(self._active_handler, _add_wsl.WireServiceLoop):
            # A local reference, not another read of self._active_handler
            # below -- a CANCEL can delete this object's own facade,
            # whose generic delete() sees self._active_handler is this
            # same handler and clears it right there, before this call
            # even returns (see objects_3d.wire.Wire.handle_interaction).
            handler = self._active_handler
            handled = handler(
                last_pos, current_pos, had_motion, interaction_type, clicked_object)

            if handler.is_finished and self._active_handler is handler:
                self._active_handler = None

            return handled

        return super().handle_interaction(
            last_pos, current_pos, had_motion, interaction_type, clicked_object)

    @_check_types.do
    def get_context_menu(self) -> "WireServiceLoopMenu":
        """
        Build the right click menu for this loop.

        :returns: New menu for this loop.
        :rtype: :class:`WireServiceLoopMenu`
        """

        return WireServiceLoopMenu(self.mainframe.editor3d.editor, self)

    @property
    @_check_types.do
    def start_position(self) -> _point.Point:
        """
        Start point of the loop (the shared Point instance).

        :returns: Start point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._p1

    @property
    @_check_types.do
    def stop_position(self) -> _point.Point:
        """
        Stop point of the loop (the shared Point instance).

        :returns: Stop point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._p2

    @property
    @_check_types.do
    def centroid(self) -> _point.Point:
        """
        World position of the loop's centroid.

        This is what the loop turns about under an ordinary rotation (see
        :meth:`_update_angle`), and so where the rotation rings are centered.

        :returns: A new Point that is not shared.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        centroid = self._world_centroid()

        return _point.Point(float(centroid[0]), float(centroid[1]), float(centroid[2]))

    @property
    @_check_types.do
    def can_roll_on_wire(self) -> bool:
        """
        Whether the loop can be rolled about its wire.

        False while the wires on both sides are not there, as while a project is
        still loading its wires.

        :returns: True if both wires are present.
        :rtype: bool
        """

        return self._wire_points(self._attached_wires()) is not None

    @_check_types.do
    def begin_wire_roll(self) -> WireRoll | None:
        """
        Freeze the present pose as the start of a roll about the wire.

        :returns: The frozen roll, or None when :attr:`can_roll_on_wire` is False.
        :rtype: :class:`WireRoll` | None
        """

        points = self._wire_points(self._attached_wires())
        if points is None:
            return None

        before, after = points
        start = self._position.as_numpy.astype(np.float64)

        axis, pivot = _wire_pivot(before, after, start, self._implied_stop())

        return WireRoll(axis, pivot, self._angle.as_matrix_numpy.astype(np.float64), start)

    @_check_types.do
    def roll_to(self, roll: WireRoll, degrees: float) -> None:
        """
        Turn the loop round the wire from a frozen pose.

        Nothing is searched or avoided: the roll the user drags is the roll the loop
        gets. The attached wires follow the start point and the stop point is derived
        again from the mesh.

        :param roll: Pose frozen by :meth:`begin_wire_roll`.
        :type roll: :class:`WireRoll`

        :param degrees: Roll angle from that pose.
        :type degrees: float
        """

        start, angle = roll.pose(degrees)

        self._apply_resolved(start, np.array(angle.as_quat_float, dtype=np.float64))
        self._sync_stop_position()
        self._last_centroid = self._world_centroid()
        self.editor3d.Refresh(False)

    @_check_types.do
    def start_wire_roll(self) -> None:
        """
        Select the loop and show the single ring that rolls it about the wire.

        The ring (``rotation_handlers.rotation_rings.WireRollRings``) replaces any
        rotation gizmo that is up. Does nothing if the loop can no longer be rolled.
        """

        from ...rotation_handlers import rotation_rings as _rotation_rings  # NOQA -- avoid a cycle at import time

        # The menu entry is disabled without wires either side, but this runs
        # a tick after the click, and the wires can have gone by then
        if not self.can_roll_on_wire:
            return

        if self.mainframe.get_selected() is not self.parent:
            _menu_ops.select_object(self)

        if self._active_handler is not None:
            self._active_handler.delete()
            self._active_handler = None

        editor = self.editor3d.editor

        self._active_handler = _rotation_rings.WireRollRings(editor, self.parent)
        self._rotation_just_armed = False
        editor.active_handler_obj = self
        self.editor3d.Refresh(False)

    @property
    @_check_types.do
    def lock_to_wire(self) -> bool:
        """
        Whether a drag slides the loop along its wire instead of moving it freely.

        Not saved with the project.

        :returns: True when locked to the wire. False by default.
        :rtype: bool
        """

        return self._lock_to_wire

    @lock_to_wire.setter
    @_check_types.do
    def lock_to_wire(self, value: bool) -> None:
        """
        Set whether a drag slides the loop along its wire.

        :param value: True to lock the loop to its wire.
        :type value: bool
        """

        self._lock_to_wire = value

    @_check_types.do
    def _create_drag_handler(self) -> "_drag_base.DragHandlerBase":
        """
        Create the drag handler for a press on the selected loop.

        :returns: The slide along the wire handler when the loop is locked to its
                  wire and has wires to slide along, else the ordinary free drag.
        :rtype: :class:`~harness_designer.drag_handlers.base.DragHandlerBase`
        """

        if self._lock_to_wire and self.can_roll_on_wire:
            from ...drag_handlers.editor_3d import wire_service_loop as _drag_wire_service_loop  # NOQA -- avoid a cycle at import time

            return _drag_wire_service_loop.WireServiceLoop(self.editor3d.editor, self.parent)

        return super()._create_drag_handler()

    @_check_types.do
    def slide_axle(self) -> np.ndarray | None:
        """
        Direction of the wire the loop sits in.

        It points from the wire's start toward its stop, and turns whenever the loop
        is carried round a bend (:meth:`slide_along_wire`).

        :returns: Unit direction, or None while there are no wires on both sides.
        :rtype: :class:`numpy.ndarray` | None
        """

        roll = self.begin_wire_roll()
        if roll is None:
            return None

        return roll.axis

    @_check_types.do
    def _wires_either_side(self) -> tuple["_wire.Wire", "_wire.Wire"] | None:
        """
        Find the two wires that meet the loop.

        :returns: The wire that ends at the loop's stop point (the side the wire
                  comes from) and the wire that starts at its start point (the side it
                  goes to), or None unless both are there. See :meth:`_wire_points`.
        :rtype: tuple[:class:`~harness_designer.objects.wire.Wire`, :class:`~harness_designer.objects.wire.Wire`] | None
        """

        wire_a = None
        wire_b = None

        for w in self._attached_wires():
            if w.obj3d.stop_position.db_id == self._p2.db_id:
                wire_a = w

            if w.obj3d.start_position.db_id == self._p1.db_id:
                wire_b = w

        if wire_a is None or wire_b is None:
            return None

        return wire_a, wire_b

    @_check_types.do
    def slide_along_wire(self, distance: float) -> None:
        """
        Slide the loop along its wire, carrying it round bends.

        The loop is rigid, so a slide moves its start point, stop point and mesh by
        the same distance along the wire. With *gap* being half the loop's own length
        along the wire:

        * It slides until its leading end is *gap* from the next point of the wire (a
          waypoint or the wire's end). A wire's end stops it there, so the wire in
          front of the loop never shrinks to nothing.
        * At a free waypoint it hops (:meth:`_hop`): it is carried round the bend onto
          the next stretch and the waypoint passes to the wire behind it. At a
          waypoint shared with a cavity, terminal or splice (or another wire, or a
          bundle) it stops, as it does when the next stretch is too short to hold it.
        * A wire marker in its way is passed (:meth:`_pass_markers`).

        No collision search runs: the slide the user drags is the slide the loop
        gets.

        :param distance: Distance in mm, positive toward the wire's stop end and
                         negative toward its start.
        :type distance: float
        """

        remaining = distance

        for _ in range(_MAX_SLIDE_HOPS + 1):
            if abs(remaining) < 1e-9:
                break

            remaining = self._slide_once(remaining)

        self.editor3d.Refresh(False)

    @_check_types.do
    def _slide_once(self, remaining: float) -> float:
        """
        Slide along the current stretch, then hop the bend at its end if it may.

        :param remaining: Signed distance in mm still to be slid.
        :type remaining: float

        :returns: The distance still to be slid on the new stretch after a hop, or
                  0.0 when the slide is done or the loop is stopped.
        :rtype: float
        """

        wires = self._wires_either_side()
        roll = self.begin_wire_roll()
        if wires is None or roll is None:
            return 0.0

        wire_a, wire_b = wires
        before, after = self._wire_points(self._attached_wires())

        axis = roll.axis
        p1 = roll.start

        rear = float(np.dot(self._implied_stop() - p1, axis))
        gap = abs(rear) / 2.0

        forward = remaining > 0.0
        if forward:
            room = float(np.dot(after - p1, axis)) - gap
        else:
            room = rear - float(np.dot(before - p1, axis)) - gap

        move = min(abs(remaining), max(room, 0.0))
        if move > 0.0:
            if forward:
                self._translate_along(axis * move)
            else:
                self._translate_along(axis * -move)

        left = abs(remaining) - move
        if left < 1e-9:
            return 0.0

        if not self._hop(forward, wire_a, wire_b):
            return 0.0

        if forward:
            return left

        return -left

    @_check_types.do
    def _translate_along(self, offset: np.ndarray) -> None:
        """
        Move the loop by a vector along the wire.

        The mesh angle is not changed, and any marker the loop has reached is passed.

        :param offset: Movement vector.
        :type offset: :class:`numpy.ndarray`
        """

        position = self._position.as_numpy.astype(np.float64) + offset
        quat = np.array(self._angle.as_quat_float, dtype=np.float64)

        self._apply_resolved(position, quat)
        self._sync_stop_position()
        self._last_centroid = self._world_centroid()

        self._pass_markers()

    @_check_types.do
    def _corner_is_free(self, corner: "_pjt_point3d.PJTPoint3D") -> bool:
        """
        Check whether the loop may be carried past a waypoint.

        It must be one the user placed. A waypoint that is a cavity's, terminal's or
        splice's own point, or a wire guard, cannot be dragged
        (``WireLayout.can_drag``) and the loop must not pass it either. With no wire
        layout for the point there is no telling what it is, so it is not free.

        :param corner: Point row of the waypoint.
        :type corner: :class:`~harness_designer.database.project_db.pjt_point3d.PJTPoint3D`

        :returns: True if the loop may pass.
        :rtype: bool
        """

        for layout in self.mainframe.project.wire_layouts:
            if layout.db_obj.position3d_id == corner.db_id:
                return layout.obj3d.can_drag()

        return False

    @_check_types.do
    def _hop(self, forward: bool, wire_a: "_wire.Wire", wire_b: "_wire.Wire") -> bool:
        """
        Carry the loop round the next bend and hand over the waypoint.

        The waypoint goes to the wire the loop has left behind. The loop is turned
        about the waypoint by the bend, so it follows the new stretch, and is set down
        with its trailing end twice *gap* past the waypoint. Twice, so that moving
        back by the least bit does not carry it straight over again (a hop is a jump
        of about two loop lengths, which would otherwise flicker). Markers between the
        loop and the corner move to the wire behind it, and all markers on both wires
        are rebound.

        :param forward: True to hop the bend in front of the loop, False for the one
                        behind it.
        :type forward: bool

        :param wire_a: Wire that ends at the loop's stop point.
        :type wire_a: :class:`~harness_designer.objects.wire.Wire`

        :param wire_b: Wire that starts at the loop's start point.
        :type wire_b: :class:`~harness_designer.objects.wire.Wire`

        :returns: True if the loop hopped. False, with nothing changed, when there is
                  no waypoint there (the wire's end), it is shared or routed, the turn
                  is a U-turn, or the next stretch is too short to hold the loop.
        :rtype: bool
        """

        paths = self.mainframe.project.ptables.pjt_wire_paths_table

        if forward:
            waypoints = wire_b.db_obj.waypoints3d
            if not waypoints:
                return False

            corner = waypoints[0]
            row = paths.for_wire(wire_b.db_obj.db_id, '3d')[0]

            if len(waypoints) > 1:
                beyond = waypoints[1].point
            else:
                beyond = wire_b.obj3d.stop_position
        else:
            waypoints = wire_a.db_obj.waypoints3d
            if not waypoints:
                return False

            corner = waypoints[-1]
            row = paths.for_wire(wire_a.db_obj.db_id, '3d')[-1]

            if len(waypoints) > 1:
                beyond = waypoints[-2].point
            else:
                beyond = wire_a.obj3d.start_position

        if row.bundle_id is not None or row.transition_id is not None:
            return False

        if len(paths.wire_ids_for_point('3d', corner.db_id)) > 1:
            return False

        if not self._corner_is_free(corner):
            return False

        roll = self.begin_wire_roll()
        axis = roll.axis
        p1 = roll.start

        rear = float(np.dot(self._implied_stop() - p1, axis))
        length = abs(rear)
        gap = length / 2.0

        corner_np = corner.point.as_numpy.astype(np.float64)
        beyond_np = beyond.as_numpy.astype(np.float64)

        # The direction of the wire on the stretch the loop is going onto
        if forward:
            new_axis = beyond_np - corner_np
        else:
            new_axis = corner_np - beyond_np

        stretch = float(np.linalg.norm(new_axis))
        if stretch < 3.0 * gap + length:
            return False

        new_axis = new_axis / stretch

        # The turn that carries the old direction onto the new one
        cross = np.cross(axis, new_axis)
        sine = float(np.linalg.norm(cross))
        cosine = float(np.dot(axis, new_axis))

        if cosine < -0.9999:
            return False

        if sine < 1e-9:
            bend = np.eye(3)
        else:
            x, y, z = cross
            skew = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]], dtype=np.float64)
            bend = np.eye(3) + skew + (skew @ skew) * ((1.0 - cosine) / (sine * sine))

        # Turned about the corner the loop lies on the extension of the new
        # stretch; slide it along the stretch till its trailing end (forward)
        # or leading end (backward) is twice gap past (before) the corner
        t_corner = float(np.dot(corner_np - p1, axis))

        if forward:
            shift = 2.0 * gap - (rear - t_corner)
        else:
            shift = t_corner - 2.0 * gap

        new_start = corner_np + bend @ (p1 - corner_np) + shift * new_axis
        new_matrix = bend @ roll.matrix

        # Markers between the loop and the corner end up on the other side of
        # the loop, so they go with the corner to the wire behind it
        carried = []
        for m in self._markers_on_attached_wires():
            t = float(np.dot(m.obj3d.position.as_numpy.astype(np.float64) - p1, axis))

            if forward:
                if m.db_obj.wire_id == wire_b.db_obj.db_id and 0.0 < t < t_corner:
                    carried.append(m)
            elif m.db_obj.wire_id == wire_a.db_obj.db_id and t_corner < t < rear:
                carried.append(m)

        if forward:
            paths.remove(wire_b.db_obj.db_id, '3d', corner.db_id)
            paths.append(wire_a.db_obj.db_id, '3d', corner.db_id)
            taker = wire_a
        else:
            paths.remove(wire_a.db_obj.db_id, '3d', corner.db_id)
            paths.add(wire_b.db_obj.db_id, '3d', 0, corner.db_id)
            taker = wire_b

        for m in carried:
            m.db_obj.wire_id = taker.db_obj.db_id

        wire_a.obj3d.refresh_waypoints()
        wire_b.obj3d.refresh_waypoints()

        angle = _angle.Angle.from_matrix(new_matrix.astype(np.float32))

        self._apply_resolved(new_start, np.array(angle.as_quat_float, dtype=np.float64))
        self._sync_stop_position()
        self._last_centroid = self._world_centroid()

        # Every marker on either wire is bound to the points of the stretch it
        # was on, which have changed
        for m in self._markers_on_attached_wires():
            m.obj3d.rebind_wire(m.db_obj.wire)

        return True

    @_check_types.do
    def _pass_markers(self) -> None:
        """
        Let the loop go past a wire marker it has come up against.

        A marker rides its wire at a fixed fraction of the stretch between two points
        and never gets closer to either than its end buffer. So one the loop is
        closing in on is carried ahead of it until the stretch is too short. A marker
        within *gap* of that nearest position is handed to the wire on the other side
        of the loop and set down at its end buffer from the loop there.
        """

        wires = self._wires_either_side()
        roll = self.begin_wire_roll()
        if wires is None or roll is None:
            return

        wire_a, wire_b = wires
        axis = roll.axis
        p1 = roll.start

        rear = float(np.dot(self._implied_stop() - p1, axis))
        gap = abs(rear) / 2.0

        for m in self._markers_on_attached_wires():
            view = m.obj3d
            offset = view.position.as_numpy.astype(np.float64) - p1
            t = float(np.dot(offset, axis))

            # One on another stretch of the wire, a bend away, is not on the
            # loop's way
            if float(np.linalg.norm(offset - axis * t)) > view.end_buffer:
                continue

            reach = view.end_buffer + gap
            wire_id = m.db_obj.wire_id

            if wire_id == wire_b.db_obj.db_id and 0.0 < t <= reach:
                taker = wire_a
            elif wire_id == wire_a.db_obj.db_id and rear - reach <= t < rear:
                taker = wire_b
            else:
                continue

            m.db_obj.wire_id = taker.db_obj.db_id
            view.rebind_wire(taker.db_obj)


@capturable()
class WireServiceLoopStripe(_base_3d.Base3D):
    """
    Stripe of a wire service loop, drawn over the loop in a second color.

    It is not a database object. It shares the loop's position and angle and
    reports the loop's bounding boxes as its own.
    """

    __dump_schema__ = (
        Attr('_wireserviceloop', severity=2),
    )

    @_check_types.do
    def __init__(self, parent: "_wire_service_loop.WireServiceLoop", wireserviceloop: WireServiceLoop,
                 color: _color.Color, scale: _point.Point,
                 angle: _angle.Angle, position: _point.Point):
        """
        Build the stripe geometry for a loop.

        :param parent: Wrapper object of the loop that owns the stripe.
        :type parent: :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop`

        :param wireserviceloop: Loop view the stripe belongs to.
        :type wireserviceloop: :class:`WireServiceLoop`

        :param color: Stripe color.
        :type color: :class:`~harness_designer.color.Color`

        :param scale: Scale of the loop, copied for the stripe.
        :type scale: :class:`~harness_designer.geometry.point.Point`

        :param angle: The loop's angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`

        :param position: The loop's start point.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        # Already big enough after _ensure_stripe_capacity -- this just
        # fetches the resulting handle (a cheap no-op fast path, see
        # create_vbo).
        vbo = _cylinder_helix.create_stripe_vbo()
        material = _materials.Plastic(color)
        self._wireserviceloop = wireserviceloop

        stripe_scale = _point.Point(scale.x, scale.y, scale.z)
        super().__init__(parent, None, vbo, angle, position, stripe_scale, material)

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Always smooth shaded.

        The helix is a swept curved surface with no flat faces. The base class would
        otherwise draw it flat.

        :returns: Always True.
        :rtype: bool
        """

        return True

    @_check_types.do
    def _compute_obb(self) -> None:
        """
        Do nothing: the stripe has no geometry of its own, see :attr:`_obb`.
        """

        pass

    @_check_types.do
    def _compute_aabb(self) -> None:
        """
        Do nothing, see :meth:`_compute_obb`.
        """

        pass

    @property
    @_check_types.do
    def _obb(self) -> np.ndarray:
        """
        The loop's current oriented bounding box.

        Only read by hit testing and debug boxes, so the stripe keeps no copy.

        :returns: The loop's box.
        :rtype: :class:`numpy.ndarray`
        """

        return self._wireserviceloop.obb

    @_obb.setter
    @_check_types.do
    def _obb(self, value: np.ndarray | None) -> None:
        """
        Discard a written box.

        The base class constructor assigns it once before calling
        :meth:`_compute_obb`; the loop is the source of truth.

        :param value: Ignored.
        :type value: :class:`numpy.ndarray` | None
        """

        # Base3D.__init__ assigns this once before calling _compute_obb();
        # the wire is the source of truth, so the write is discarded.
        pass

    @property
    @_check_types.do
    def _aabb(self) -> np.ndarray:
        """
        The loop's current axis aligned bounding box, see :attr:`_obb`.

        :returns: The loop's box.
        :rtype: :class:`numpy.ndarray`
        """

        return self._wireserviceloop.aabb

    @_aabb.setter
    @_check_types.do
    def _aabb(self, value: np.ndarray) -> None:
        """
        Discard a written box, see :attr:`_obb`.

        :param value: Ignored.
        :type value: :class:`numpy.ndarray`
        """

        pass

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Do nothing when the position moves.

        The boxes come from the loop, and the loop's own update already repaints.

        :param position: The Point that moved.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        # self._compute_obb()
        # self._compute_aabb()

        pass

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
        """
        Do nothing when the angle changes, see :meth:`_update_position`.

        :param angle: The Angle that changed.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        # self._compute_obb()
        # self._compute_aabb()

        pass

    @_check_types.do
    def _update_scale(self, scale: _point.Point) -> None:
        """
        Do nothing when the scale changes, see :meth:`_update_position`.

        :param scale: The scale Point that changed.
        :type scale: :class:`~harness_designer.geometry.point.Point`
        """

        # self._compute_obb()
        # self._compute_aabb()

        pass

    @property
    @_check_types.do
    def is_visible(self) -> bool:
        """
        Whether the stripe is drawn.

        :returns: True if visible.
        :rtype: bool
        """

        return self._is_visible

    @is_visible.setter
    @_check_types.do
    def is_visible(self, value: bool) -> None:
        """
        Show or hide the stripe without writing to any database row.

        :param value: True to draw the stripe.
        :type value: bool
        """

        self._is_visible = value


class WireServiceLoopMenu(QtWidgets.QMenu):
    """
    Context menu of a wire service loop in the 3D editor.

    Offers Add Wire, Rotate on Wire, Lock to Wire, Trace Circuit, Select, Clone,
    Delete and Properties.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_3d.Editor3DPanel", selected: "WireServiceLoop"):
        """
        Build the menu actions.

        The two on-wire actions are disabled when the loop cannot be rolled.

        :param canvas: 3D editor canvas the menu is shown on.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param selected: Loop view the menu acts on.
        :type selected: :class:`WireServiceLoop`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        action = self.addAction('Add Wire')
        action.triggered.connect(self.on_add_wire)

        action = self.addAction('Rotate on Wire')
        action.setEnabled(selected.can_roll_on_wire)
        action.triggered.connect(self.on_rotate_on_wire)

        action = self.addAction('Lock to Wire')
        action.setCheckable(True)
        action.setChecked(selected.lock_to_wire)
        action.setEnabled(selected.can_roll_on_wire)
        action.toggled.connect(self.on_lock_to_wire)

        self.addSeparator()
        action = self.addAction('Trace Circuit')
        action.triggered.connect(self.on_trace_circuit)

        action = self.addAction('Select')
        action.triggered.connect(self.on_select)

        action = self.addAction('Clone')
        action.triggered.connect(self.on_clone)

        self.addSeparator()
        action = self.addAction('Delete')
        action.triggered.connect(self.on_delete)

        self.addSeparator()
        action = self.addAction('Properties')
        action.triggered.connect(self.on_properties)

    @_check_types.do
    def on_add_wire(self) -> None:
        """
        Start placing a wire of the loop's part on the next event loop tick.
        """

        from . import wire as _wire_3d

        mainframe = self.selected.mainframe
        part_id = self.selected.db_obj.part_id

        @_check_types.do
        def _do() -> None:
            """
            Start the wire placement.
            """

            _wire_3d.Wire.start_add(mainframe, preset_part_id=part_id)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_rotate_on_wire(self) -> None:
        """
        Show the roll ring of this loop on the next event loop tick.
        """

        selected = self.selected

        @_check_types.do
        def _do() -> None:
            """
            Start the wire roll.
            """

            selected.start_wire_roll()

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_lock_to_wire(self, checked: bool) -> None:
        """
        Lock the loop to its wire or release it.

        :param checked: True so a drag slides the loop along its wire, False so it
                        moves freely.
        :type checked: bool
        """

        self.selected.lock_to_wire = checked

    @_check_types.do
    def on_trace_circuit(self) -> None:
        """
        Highlight every object on this service loop's circuit.
        """

        _menu_ops.trace_circuit(self.selected)

    @_check_types.do
    def on_select(self) -> None:
        """
        Make this wire service loop the active selection.
        """

        _menu_ops.select_object(self.selected)

    @_check_types.do
    def on_clone(self) -> None:
        """
        Arm clone mode using this wire service loop as the template.
        """

        _menu_ops.clone_object(self.selected)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this wire service loop from the project.
        """

        _menu_ops.delete_object(self.selected)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Show this wire service loop's properties in the object editor.
        """

        _menu_ops.show_properties(self.selected)
