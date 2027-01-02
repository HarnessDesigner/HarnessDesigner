# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a wire: a tube along the path between its ends.

The path runs from the start point through the 2D waypoints to the stop point and
is drawn by ``objects.mixins.tube.TubeMixin``, as in the 3D and peg board views.
This module also draws the shield wire of a solder sleeve and placing and
dragging of schematic wires.
"""

from typing import TYPE_CHECKING, Union as _Union

from collections.abc import Iterator
import math
import weakref

import numpy as np

from PySide6 import QtWidgets
from PySide6 import QtCore

from . import base_schematic as _base_schematic
from ..mixins import tube as _tube
from ...geometry import angle as _angle
from ...geometry import point as _point
from ... import config as _config
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ... import utils as _utils
from ...shapes import cylinder as _cylinder
from ...shapes import taper as _taper
from ... import check_types as _check_types
from ...crash_dump import Attr, capturable
from ...utils import mesh_surface as _mesh_surface


if TYPE_CHECKING:
    from ...ui.editor_schematic import editor_schematic as _editor_schematic
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_wire as _pjt_wire
    from .. import cable_conductor as _cable_conductor
    from .. import wire as _wire
    from ...gl import shaders as _shaders
    from .. import terminal as _terminal_facade
    from .. import splice as _splice_facade
    from ... import ui as _ui


Config = _config.Config.editor_schematic


# Segment angles are shared, not built per segment. Building one
# (``Angle.from_euler`` then the ``y`` setter) runs quaternion math in Decimal
# and costs about 0.8 ms; a wire recomputes its geometry -- which walks every
# segment several times -- for every waypoint or endpoint that moves, so a
# drag was spending nearly all of its time here (a profile of 20 drag events:
# 95% inside this). Routed wires are orthogonal, so there are only a handful
# of distinct yaws, and a lookup costs about half a microsecond.
#
# Sharing is safe: a segment angle is only ever read (rendering, and
# rotating the OBB/AABB corners), never modified -- ``_recalculate_geometry``
# writes to the wire's OWN angle, which is a different object.
_YAW_ANGLES: dict[float, _angle.Angle] = {}
_MAX_YAW_ANGLES = 512

# How far (degrees) a wire's own aggregate angle may lag behind its start->stop
# chord before it is brought up to date -- see Wire._recalculate_geometry.
_CHORD_YAW_TOLERANCE = 0.05


@_check_types.do
def _yaw_angle(degrees: float) -> _angle.Angle:
    """
    Get the shared angle that rotates by the given degrees about Y.

    Building an angle runs quaternion math in ``Decimal``, too slow to do per
    segment during a drag, so the angles are cached and shared. They are only ever
    read. The key is rounded to 0.001 degree; on a 1 m wire that is under 0.02 mm.
    The cache is cleared when it grows past ``_MAX_YAW_ANGLES``, which only
    arbitrary (hand dragged, non orthogonal) wires cause.

    :param degrees: Rotation about Y in degrees.
    :type degrees: float

    :returns: The cached angle. Do not modify it.
    :rtype: :class:`~harness_designer.geometry.angle.angle.Angle`
    """

    key = round(degrees, 3)
    angle = _YAW_ANGLES.get(key)

    if angle is None:
        if len(_YAW_ANGLES) >= _MAX_YAW_ANGLES:
            # Only arbitrary (hand-dragged, non-orthogonal) wires get here.
            _YAW_ANGLES.clear()

        angle = _angle.Angle.from_euler(0.0, 0.0, 0.0)
        angle.y = key
        _YAW_ANGLES[key] = angle

    return angle


_YAW_MATRICES: dict[float, np.ndarray] = {}
_IDENTITY = np.identity(3, dtype=np.float32)


@_check_types.do
def _yaw_matrix(degrees: float) -> np.ndarray:
    """
    Get the matrix that rotates row vector corners about Y.

    ``points @ angle`` goes through the angle's ``Decimal`` quaternion (about 0.1
    ms a call, several times per wire per frame); a matrix product takes a
    microsecond. The matrix is made by rotating the identity with the angle of
    :func:`_yaw_angle` and is cached the same way.

    :param degrees: Rotation about Y in degrees.
    :type degrees: float

    :returns: 3x3 ``float32`` matrix for ``corners @ matrix``.
    :rtype: :class:`numpy.ndarray`
    """

    key = round(degrees, 3)
    matrix = _YAW_MATRICES.get(key)

    if matrix is None:
        if len(_YAW_MATRICES) >= _MAX_YAW_ANGLES:
            _YAW_MATRICES.clear()

        matrix = np.asarray(_IDENTITY @ _yaw_angle(degrees), dtype=np.float32)
        _YAW_MATRICES[key] = matrix

    return matrix


# The ``id`` of every Point that is a bend or an end of a SHIELD wire (see ``Wire.render``). A bend of a wire carries a round handle
# (``objects_schematic/wire_layout.py``, a sphere of the wire's own size): on a shield wire, which is thin, those handles would show as
# dots (user, 2026-11-12), so ``WireLayout.render`` draws them as thin as the wire.
THIN_POINTS: set[int] = set()


# Which wire view has an interior bend at which Point, keyed by the point's ``id``. A wire's tube rounds its corners, so the handle of
# a bend would poke out past it: the handle asks :func:`is_bend` and is only drawn while it is selected or highlighted. Only weak
# references are held, and :func:`is_bend` checks the wire still has the point, so nothing has to be removed when a wire changes or
# goes away.
_BEND_WIRES: "weakref.WeakValueDictionary[int, Wire]" = weakref.WeakValueDictionary()


def is_bend(point: _point.Point) -> bool:
    """
    Tell whether a point is an interior bend of a wire's path.

    The handles on wire bends ask this every frame, so it is not type checked.

    :param point: The point.
    :type point: :class:`~harness_designer.geometry.point.Point`

    :returns: True for a waypoint of a wire.
    :rtype: bool
    """

    wire = _BEND_WIRES.get(id(point))

    if wire is None:
        return False

    return any(bend is point for bend in wire._waypoint_points)


@capturable()
class Wire(_base_schematic.BaseSchematic, _tube.TubeMixin):
    """
    Schematic view of a wire.

    It is drawn by :class:`~harness_designer.objects.mixins.tube.TubeMixin` as the 3D
    and peg board wires are: a tube along the path with rounded corners, the stripe
    color wound round it and the conductors of a twisted part twisted. The wire of a
    solder sleeve's shield is drawn tapered and thin instead. Picking and the
    bounding boxes use one cylinder (the shared ``shapes/cylinder.py`` mesh) for each
    segment of the path.

    Every wire is drawn at ``Config.editor_schematic.object_sizes.wire.diameter``,
    not the part's ``od_mm``, so gauge is not visible in the schematic. The stripe
    starts fresh at each wire's own start: schematic distances are layout
    positions, not physical lengths, so there is no phase to carry across a chain.

    Wire ends attach only to terminals, splices or wire layouts (handles), and
    handles can be added along the wire.
    """

    _parent: "_wire.Wire" = None
    db_obj: "_pjt_wire.PJTWire"

    # The chord yaw this wire's own angle was last set to (infinity so the very
    # first recompute always sets it).
    _chord_yaw: float = float('inf')

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_p2', severity=2),
        Attr('_waypoint_points', severity=2),
        Attr('_length', severity=2),
        Attr('_preview_points', severity=1),
        Attr('_shield_end', severity=1),
    )

    @_check_types.do
    def __init__(self, parent: _Union["_wire.Wire", "_cable_conductor.ConductorRun"],
                 db_obj: "_pjt_wire.PJTWire"):
        """
        Build the view and bind its ends and waypoints.

        A wire has no angle column, so an unbound identity angle is used; each
        segment's direction comes from its two points.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.wire.Wire` | :class:`~harness_designer.objects.cable_conductor.ConductorRun`

        :param db_obj: Project database row of the wire.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`
        """

        self._part = db_obj.part
        self._waypoint_points = []
        self._segment_pool = parent.mainframe.bounds_manager.editor_schematic.segments

        # Extra interior (x, z) bends shown between the last real waypoint and
        # this wire's live stop point while it is being drawn -- the preview of
        # what the auto-router would lay out if the wire were ended right now
        # (see add_handlers.editor_schematic.wire.Wire._preview_route_to and
        # :meth:`set_preview`). Purely a display list: never written to the
        # database, never registered with the segment pool (:meth:`_register_
        # segments` -- an obstacle for OTHER wires' own routing only once it is
        # real), and always empty once the wire isn't being interactively drawn.
        self._preview_points: list[tuple[float, float]] = []

        self._p1 = db_obj.start_position2d
        self._p2 = db_obj.stop_position2d

        material = _materials.Generic(self._part.color.ui)

        stripe_color = self._part.stripe_color
        self._stripe_material = None

        if stripe_color is not None:
            self._stripe_material = _materials.Generic(stripe_color.ui)

        diameter = Config.object_sizes.wire.diameter

        # True / False while this is a shield wire with its terminal at the start /
        # stop of the path, None for every other wire. Kept up to date by render(),
        # as the sleeve can be connected or removed at any time.
        self._shield_end = None
        self._highlight_look = None
        self._twist = self._make_look(float(diameter))
        self._init_tubes()
        self._length = self._calc_length()
        scale = _point.Point(diameter, diameter, self._length)

        # No angle2d column on PJTWire -- rotation is fully derived from
        # the two endpoints (see _recalculate_geometry), same reason
        # objects_schematic/splice.py's Splice/objects_schematic/wire_layout.py's
        # WireLayout use a static, unbound identity Angle.
        angle = _angle.Angle.from_euler(0.0, 0.0, 0.0)

        with parent.mainframe.editor2d.editor.context:
            vbo = _cylinder.create_vbo()

            # BaseSchematic.__init__ (below) already binds self._p1 (passed as
            # position) to _update_position -- this covers the other
            # endpoint, so either one moving recomputes geometry.
            self._p2.bind(self._update_position)

            super().__init__(parent, db_obj, vbo, angle, self._p1, scale, material)

            self._bind_waypoints()
            self._recalculate_geometry()

    @_check_types.do
    def reload_part(self) -> None:
        """
        Draw the wire again after its row was given another catalog part.

        It mirrors the 3D view's method of the same name. The drawn diameter is a
        setting, so only the colours change.
        """

        part = self.db_obj.part
        self._part = part
        self._material = _materials.Generic(part.color.ui)
        self._unselected_material = self._material

        stripe_color = part.stripe_color
        self._stripe_material = None

        if stripe_color is not None:
            self._stripe_material = _materials.Generic(stripe_color.ui)

        self._reset_look()
        self.editor2d.Refresh()

    @_check_types.do
    def _reset_look(self) -> None:
        """
        Throw away the looks and the path plan so the next draw makes them again.

        A shield wire is always drawn as a plain thin tube, whatever its part.
        """

        self._twist = None

        if self._shield_end is None:
            self._twist = self._make_look(float(self._scale.x))

        self._gpu_look = None
        self._highlight_look = None
        self._twist_plan = None

    def _single_radius(self) -> float:
        """
        The radius of the wire's tube in mm: thinner for a shield wire.

        It is called a few times per wire per frame, so it is not type checked.

        :returns: The radius.
        :rtype: float
        """

        radius = float(self._scale.x) * 0.5

        if self._shield_end is not None:
            radius *= _taper.END_RATIO

        return radius

    @_check_types.do
    def _build_single(self) -> _tube.TwistLook:
        """
        The look of a plain wire. A shield wire has no stripe.

        :returns: The look.
        :rtype: :class:`~harness_designer.objects.mixins.tube.TwistLook`
        """

        look = super()._build_single()

        if self._shield_end is not None:
            return look._replace(rate=0.0, stripes=[None])

        return look

    def _active_look(self) -> _tube.TwistLook:
        """
        The look the wire is drawn with right now.

        :meth:`identify` swaps the wire's own material, which the plain tube follows.
        The look of a twisted part has its conductors' own materials, so while such a
        wire is highlighted every conductor takes the highlight material. It runs
        several times per wire per frame, so it is not type checked.

        :returns: The look.
        :rtype: :class:`~harness_designer.objects.mixins.tube.TwistLook`
        """

        look = super()._active_look()

        if self._twist is None or self._is_selected or self._material is self._unselected_material:
            return look

        highlight = self._highlight_look

        if highlight is None or highlight.materials[0] is not self._material:
            count = len(look.circles)
            highlight = look._replace(materials=[self._material] * count, stripes=[None] * count)
            self._highlight_look = highlight

        return highlight

    @staticmethod
    @_check_types.do
    def _segment_joins(segments: list[tuple]) -> list[bool]:
        """
        For each piece of the path, whether it starts where the one before it ends.

        A schematic path has no hidden stretches, so every piece but the first does.
        The check ``TubeMixin`` makes would break long sloped segments apart here,
        because their angles are rounded (see :func:`_yaw_angle`).

        :param segments: The pieces ``_segment_transforms`` yields.
        :type segments: list[tuple]

        :returns: One flag per piece.
        :rtype: list[bool]
        """

        return [index > 0 for index in range(len(segments))]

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

    @_check_types.do
    def _segments(self) -> list[tuple]:
        """
        Get every segment of the wire's path.

        The path is the start, each interior waypoint in order, any preview bends and
        the stop. It is read from ``_waypoint_points``, the live point objects kept in
        step by :meth:`_bind_waypoints`, not from ``db_obj.waypoints2d``: that is a SQL
        query, and this runs several times per frame per wire, so querying here made a
        drag stutter.

        :returns: ``(p1, p2)`` pairs of ``(x, y, z)`` arrays.
        :rtype: list[tuple]
        """

        points = [self._p1.as_numpy]
        points.extend(point.as_numpy for point in self._waypoint_points)
        points.extend(
            np.array([x, 0.0, z], dtype=self._p1.as_numpy.dtype)
            for x, z in self._preview_points)
        points.append(self._p2.as_numpy)

        return list(zip(points, points[1:]))

    @_check_types.do
    def _calc_length(self) -> float:
        """
        Get the straight distance from start to stop on the X/Z plane.

        It only seeds the initial scale, before the base class has set the database
        row. :meth:`_recalculate_geometry` replaces it with the length of the whole
        path.

        :returns: Length in mm.
        :rtype: float
        """

        a = self._p1.as_numpy
        b = self._p2.as_numpy
        dx = b[0] - a[0]
        dz = b[2] - a[2]
        return math.sqrt(dx * dx + dz * dz)

    @_check_types.do
    def _segment_transforms(self) -> Iterator[tuple[_point.Point, _angle.Angle, _point.Point, float]]:
        """
        Get the pieces the tube is drawn along.

        That is every segment of non zero length. On a shield wire the stretch next
        to the terminal that the taper covers (:meth:`_render_taper`) is left off.

        :returns: An iterator over ``(position, angle, scale, length)``.
        :rtype: collections.abc.Iterator
        """

        diameter = float(self._scale.x)
        pieces = []

        for seg_p1, seg_p2 in self._segments():
            x = float(seg_p1[0])
            y = float(seg_p1[1])
            z = float(seg_p1[2])
            dx = float(seg_p2[0]) - x
            dz = float(seg_p2[2]) - z
            seg_len = math.sqrt(dx * dx + dz * dz)

            if seg_len < 1e-6:
                continue

            pieces.append((x, y, z, dx / seg_len, dz / seg_len, seg_len))

        if self._shield_end is not None and pieces:
            taper = _taper.length(diameter)

            if self._shield_end:
                x, y, z, ux, uz, seg_len = pieces[0]
                step = min(taper, seg_len)
                pieces[0] = (x + ux * step, y, z + uz * step, ux, uz, seg_len - step)
            else:
                x, y, z, ux, uz, seg_len = pieces[-1]
                pieces[-1] = (x, y, z, ux, uz, seg_len - min(taper, seg_len))

        for x, y, z, ux, uz, seg_len in pieces:
            if seg_len < 1e-6:
                continue

            seg_angle = _yaw_angle(math.degrees(math.atan2(ux, uz)))
            seg_position = _point.Point(x, y, z)
            seg_scale = _point.Point(diameter, diameter, seg_len)

            yield seg_position, seg_angle, seg_scale, seg_len

    @_check_types.do
    def _shield_terminal_at_start(self) -> bool | None:
        """
        Tell whether this is a shield wire, and which end its terminal is at.

        A shield wire is the pigtail of a solder sleeve that finishes a cable's shield:
        one of its ends is a splice view with ``is_shield``.

        :returns: True when the terminal end is the start of the path, False when it is
                  the stop, None for every other wire.
        :rtype: bool | None
        """

        for sibling, terminal_at_start in ((self.parent.stop_sibling, True), (self.parent.start_sibling, False)):
            view = getattr(sibling, 'objschematic', None) if sibling is not None else None

            if view is not None and getattr(view, 'is_shield', False):
                return terminal_at_start

        return None

    @_check_types.do
    def _render_taper(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the taper at the terminal end of a shield wire.

        It is a short 45 degree frustum from the full wire size down to the thickness
        of the shield ring's dashes, on the first segment from the terminal (the
        terminal's exit stub is longer than it). The thin tube starts where it ends
        (see :meth:`_segment_transforms`).

        The object's position, angle, scale and mesh are pointed at the taper around
        the inherited single mesh draw, then restored.

        :param shaders: The canvas's compiled shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        segments = self._segments()

        if not self._shield_end:
            segments = [(end, start) for start, end in reversed(segments)]

        diameter = float(self._scale.x)

        for start, end in segments:
            dx = float(end[0]) - float(start[0])
            dz = float(end[2]) - float(start[2])
            seg_len = math.sqrt(dx * dx + dz * dz)

            if seg_len < 1e-6:
                continue

            position = _point.Point(float(start[0]), float(start[1]), float(start[2]))
            angle = _yaw_angle(math.degrees(math.atan2(dx, dz)))
            scale = _point.Point(diameter, diameter, min(_taper.length(diameter), seg_len))
            vbo = _taper.create_vbo()

            real = self._position, self._angle, self._scale, self._vbo
            self._position, self._angle, self._scale, self._vbo = position, angle, scale, vbo

            try:
                super().render(shaders)
            finally:
                self._position, self._angle, self._scale, self._vbo = real

            return

    @_check_types.do
    def _recalculate_geometry(self) -> None:
        """
        Recompute the length, aggregate angle and bounding boxes from the path.

        It runs whenever an end or a waypoint moves. It throws away the tube's path
        plan, which is made again when the wire is next drawn, and keeps the aggregate
        values other code reads (``scale``, ``angle``, ``obb``, ``aabb``). A path of
        almost no length leaves those as they were.

        The angle is the direction from start to stop and is only set when it has
        turned by more than ``_CHORD_YAW_TOLERANCE`` degrees, because setting it is
        costly, this runs several times per mouse move and nothing draws with it.
        """

        self._twist_plan = None

        total_length = 0.0
        for seg_p1, seg_p2 in self._segments():
            dx = seg_p2[0] - seg_p1[0]
            dz = seg_p2[2] - seg_p1[2]
            total_length += math.sqrt(dx * dx + dz * dz)

        if total_length < 0.001:
            return

        self._length = total_length
        self._scale.z = total_length

        # Aggregate angle: overall start->stop chord direction, kept only
        # for any other code reading .angle on a wire (not used for
        # drawing -- each segment computes its own, see _segment_transforms()).
        a = self._p1.as_numpy
        b = self._p2.as_numpy
        dx = b[0] - a[0]
        dz = b[2] - a[2]
        chord_length = math.sqrt(dx * dx + dz * dz)
        if chord_length >= 0.001:
            # Only when it has actually turned by a visible amount. Setting it
            # is not free -- the Angle recomputes its quaternion in Decimal
            # (~0.5 ms) and then fires _update_angle (copy + negate, another
            # ~0.4 ms) -- and this runs for every waypoint or endpoint that
            # moves, several times per mouse move, while nothing DRAWS with this
            # angle (each segment has its own). 0.05 degrees is under 1 mm at
            # the end of a 1 m wire.
            chord_yaw = math.degrees(math.atan2(dx, dz))

            if abs(chord_yaw - self._chord_yaw) > _CHORD_YAW_TOLERANCE:
                self._chord_yaw = chord_yaw
                self._angle.y = chord_yaw

        self._compute_bounds()

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
        """
        Do nothing when the wire's own angle changes.

        It is not drawn or hit tested with (each segment has its own angle and picking
        uses the pooled bounds), and :meth:`_recalculate_geometry`, the only thing that
        sets it, recomputes the bounds itself. The inherited version recomputed them
        again and copied and negated the angle in ``Decimal``.

        :param angle: The angle that changed. Not used.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

    @_check_types.do
    def _update_scale(self, scale: _point.Point) -> None:
        """
        Do nothing when the scale changes, for the same reason as the angle.

        :param scale: The scale that changed. Not used.
        :type scale: :class:`~harness_designer.geometry.point.Point`
        """

    @_check_types.do
    def _compute_bounds(self) -> None:
        """
        Set the OBB and AABB from one set of world corners.

        Both are the same envelope around all segments.
        """

        if self._vbo is None:
            return

        corners = self._segment_world_corners()
        self._store_obb(corners)
        self._aabb[:] = _utils.adjust_aabb(corners)

    @_check_types.do
    def _segment_world_corners(self) -> np.ndarray:
        """
        Get the world space box corners of every segment.

        This is what the union envelope of the bounding boxes is built from, as in the
        3D wire. When every segment has no length the start point is returned eight
        times.

        :returns: ``(8 * segments, 3)`` array of corners.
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

        diameter = float(self._scale.x)
        all_corners = []
        for seg_p1, seg_p2 in self._segments():
            dx = seg_p2[0] - seg_p1[0]
            dz = seg_p2[2] - seg_p1[2]
            seg_len = math.sqrt(dx * dx + dz * dz)
            if seg_len < 1e-6:
                continue

            scale = np.array([diameter, diameter, seg_len], dtype=np.float32)
            corners = local_corners * scale
            corners = corners @ _yaw_matrix(math.degrees(math.atan2(dx, dz)))
            corners = corners + seg_p1
            all_corners.append(corners)

        if not all_corners:
            # See objects_3d/wire.py's Wire._segment_world_corners -- same
            # degenerate (all-zero-length) fallback.
            point = self._p1.as_numpy
            return np.tile(point, (8, 1)).astype(np.float32)

        return np.concatenate(all_corners, axis=0)

    @_check_types.do
    def _compute_obb(self) -> None:
        """
        Set the oriented box to the axis aligned envelope of all segments.

        A single tight rotated box does not fit a bent path, so the OBB degenerates to
        the same envelope as the AABB.
        """

        if self._vbo is None:
            return

        corners = self._segment_world_corners()
        if corners is None:
            return

        self._store_obb(corners)

    @_check_types.do
    def _store_obb(self, corners: np.ndarray) -> None:
        """
        Write the envelope of the corners into the OBB pool slot.

        The corners are written in the pool's own order (1 toggles x, 3 toggles y, 4
        toggles z), not the order AABB corners are built in: the pool derives the box's
        edge axes from corners 1, 3 and 4, and the other order made a skewed box that a
        click on the low z half of a wire missed.

        :param corners: ``(N, 3)`` world space points to enclose.
        :type corners: :class:`numpy.ndarray`
        """

        mins = corners.min(axis=0)
        maxs = corners.max(axis=0)

        # The pool's own corner order (utils.bounding_boxes.compute_obb):
        # 1 toggles x, 3 toggles y, 4 toggles z -- NOT the order an AABB's
        # corners are built in. The pool derives the box's three edge axes
        # from corners 1/3/4, so the other order made a skewed box centered
        # a whole z-extent off, and a click on the low-z half of a wire
        # missed the OBB pass (which, finding some other wire's phantom box,
        # then skipped the AABB fallback -- see gl.object_picker.find_object).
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
        Set the axis aligned box to the envelope of all segments.
        """

        if self._vbo is None:
            return

        corners = self._segment_world_corners()
        if corners is None:
            return

        aabb = _utils.adjust_aabb(corners)

        self._aabb[:] = aabb

    @_check_types.do
    def hit_distance(self, ray_origin: np.ndarray, ray_dir: np.ndarray) -> float:
        """
        Find how far along a ray the wire is hit, over all of its segments.

        :param ray_origin: Start of the ray in world space.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: Unit direction of the ray in world space.
        :type ray_dir: :class:`numpy.ndarray`

        :returns: Distance to the nearest hit, or ``inf`` when the ray misses.
        :rtype: float
        """

        nearest = float('inf')

        if self._vbo is None:
            return nearest

        vertices_local = self._vbo.vertices.reshape(-1, 3)
        diameter = float(self._scale.x)

        for seg_p1, seg_p2 in self._segments():
            dx = seg_p2[0] - seg_p1[0]
            dz = seg_p2[2] - seg_p1[2]
            seg_len = math.sqrt(dx * dx + dz * dz)
            if seg_len < 1e-6:
                continue

            scale = np.array([diameter, diameter, seg_len], dtype=np.float32)
            matrix = _yaw_matrix(math.degrees(math.atan2(dx, dz)))
            vertices = (vertices_local * scale) @ matrix

            nearest = min(nearest, _mesh_surface.nearest_triangle_distance(
                ray_origin - seg_p1, ray_dir, vertices))

        return nearest

    @_check_types.do
    def hit_test_step3(self, ray_origin: np.ndarray, ray_dir: np.ndarray) -> bool:
        """
        Test a ray against the mesh of every segment.

        The inherited test places the mesh once, along the straight line from start to
        stop, which matches nothing drawn once the wire bends, so a bent wire could not
        be picked at all (confirmed 2026-09-22). The 3D wire overrides it the same way.
        The rotation uses :func:`_yaw_matrix`, a plain matrix multiply.

        :param ray_origin: ``(3,)`` world space start of the ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: ``(3,)`` world space direction of the ray.
        :type ray_dir: :class:`numpy.ndarray`

        :returns: True when any segment is hit.
        :rtype: bool
        """

        if self._vbo is None:
            return False

        vertices_local = self._vbo.vertices.reshape(-1, 3)
        if len(vertices_local) % 3:
            return False

        diameter = float(self._scale.x)

        for seg_p1, seg_p2 in self._segments():
            dx = seg_p2[0] - seg_p1[0]
            dz = seg_p2[2] - seg_p1[2]
            seg_len = math.sqrt(dx * dx + dz * dz)
            if seg_len < 1e-6:
                continue

            scale = np.array([diameter, diameter, seg_len], dtype=np.float32)
            matrix = _yaw_matrix(math.degrees(math.atan2(dx, dz)))

            ray_object = ray_origin - seg_p1

            vertices = (vertices_local * scale) @ matrix
            verts = vertices.reshape(-1, 3, 3)

            if self._ray_triangles_intersect_vectorized(ray_object, ray_dir, verts):
                return True

        return False

    @_check_types.do
    def _update_position(self, _position: _point.Point) -> None:
        """
        Recompute the geometry after an end or waypoint moved.

        Every point is read from its live object each time, so the inherited position
        cache is not updated.

        :param _position: The point that changed. Not used.
        :type _position: :class:`~harness_designer.geometry.point.Point`
        """

        self._recalculate_geometry()

    @_check_types.do
    def set_start_position(self, point: _point.Point) -> None:
        """
        Repoint the wire's start to a different point object.

        The caller has already computed where it should be; nothing is moved here and
        the old point is left as an independent point. ``_position``, the base class's
        alias of the start point used by the boxes and generic drag, is updated too.

        :param point: New start point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._p1.unbind(self._update_position)
        self._p1 = point
        self._position = point
        self._p1.bind(self._update_position)
        self._register_segments()
        self._recalculate_geometry()

    @_check_types.do
    def set_stop_position(self, point: _point.Point) -> None:
        """
        Repoint the wire's stop, see :meth:`set_start_position`.

        :param point: New stop point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._p2.unbind(self._update_position)
        self._p2 = point
        self._p2.bind(self._update_position)
        self._register_segments()
        self._recalculate_geometry()

    @_check_types.do
    def _bind_waypoints(self) -> None:
        """
        Read the 2D waypoints again and bind their points.

        Old bindings are removed first. Moving any waypoint then recomputes the
        geometry, and the path is registered with the segment pool again.
        """

        for point in self._waypoint_points:
            point.unbind(self._update_position)
            THIN_POINTS.discard(id(point))

        self._waypoint_points = [wp.point for wp in self.db_obj.waypoints2d]

        for point in self._waypoint_points:
            point.bind(self._update_position)
            _BEND_WIRES[id(point)] = self

        self._register_segments()

    @_check_types.do
    def _register_segments(self) -> None:
        """
        Register the path with the schematic view's segment pool.

        The router reads its wire to wire lane obstacles from that pool
        (``bounds_manager.editor_schematic.segments``). It references each point's live
        ``as_numpy`` buffer, so this is only needed when the shape of the path changes
        (waypoints added or removed, an end repointed). Preview bends are left out.
        """

        buffers = [self._p1.as_numpy]
        buffers.extend(point.as_numpy for point in self._waypoint_points)
        buffers.append(self._p2.as_numpy)

        self._segment_pool.register(self, buffers)

    @_check_types.do
    def set_preview(self, points: list[tuple[float, float]] | None) -> None:
        """
        Show temporary bends between the last waypoint and the stop point.

        This is the preview of what the auto router would lay out if the wire were
        ended where it is (see ``add_handlers.editor_schematic.wire``). It is display
        only: never saved, and never registered with the segment pool, so it is not an
        obstacle for other wires.

        :param points: Interior ``(x, z)`` bends in order. None or empty clears the
                       preview.
        :type points: list[tuple[float, float]] | None
        """

        self._preview_points = list(points) if points else []

        self._recalculate_geometry()
        self.editor2d.Refresh(False)

    @_check_types.do
    def _delete(self) -> None:
        """
        Release the thin handle marks and segment registration, then tear down.
        """

        for point in self._waypoint_points:
            THIN_POINTS.discard(id(point))

        THIN_POINTS.discard(id(self._p1))
        THIN_POINTS.discard(id(self._p2))

        self._segment_pool.release(self)
        super()._delete()

    @_check_types.do
    def refresh_waypoints(self) -> None:
        """
        Catch up after this wire's 2D waypoint rows changed.

        Handlers call this after adding, removing or reordering waypoints. It rebinds
        the points, recomputes the geometry and redraws.
        """

        self._bind_waypoints()
        self._recalculate_geometry()
        self.editor2d.Refresh()

    @_check_types.do
    def _segment_chain(self) -> tuple[list, list[bool]]:
        """
        Get the path's point objects and which of them must not move.

        :returns: ``(points, is_fixed)``: the live points
                  ``[start, waypoints..., stop]`` and, for each, True for the wire's
                  own start and stop (attached to a terminal or splice).
        :rtype: tuple[list, list[bool]]
        """

        waypoints = self.db_obj.waypoints2d
        points = [self._p1] + [wp.point for wp in waypoints] + [self._p2]
        is_fixed = [True] + [False] * len(waypoints) + [True]
        return points, is_fixed

    @staticmethod
    @_check_types.do
    def _dist_to_segment(px: float, pz: float, ax: float, az: float,
                         bx: float, bz: float) -> float:
        """
        Get the distance from a point to a line segment on the X/Z plane.

        :param px: Point X.
        :type px: float

        :param pz: Point Z.
        :type pz: float

        :param ax: Segment start X.
        :type ax: float

        :param az: Segment start Z.
        :type az: float

        :param bx: Segment end X.
        :type bx: float

        :param bz: Segment end Z.
        :type bz: float

        :returns: Shortest distance to the segment.
        :rtype: float
        """

        dx, dz = bx - ax, bz - az
        length_sq = dx * dx + dz * dz

        if length_sq < 1e-9:
            t = 0.0
        else:
            t = ((px - ax) * dx + (pz - az) * dz) / length_sq
            t = max(0.0, min(1.0, t))

        cx, cz = ax + t * dx, az + t * dz
        return math.hypot(px - cx, pz - cz)

    @_check_types.do
    def _insert_waypoint(self, x: float, z: float, at_start: bool) -> _point.Point:
        """
        Insert and save an interior waypoint at one end of the chain.

        :param x: World X of the waypoint.
        :type x: float

        :param z: World Z of the waypoint.
        :type z: float

        :param at_start: True to insert before every existing waypoint (renumbering
                         them), False to append after them.
        :type at_start: bool

        :returns: The new waypoint's live point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        ptables = self.mainframe.project.ptables
        new_wp = ptables.pjt_points2d_table.insert(x, 0.0, z)

        if at_start:
            ptables.pjt_wire_paths_table.add(self.db_obj.db_id, '2d', 0, new_wp.db_id)
        else:
            ptables.pjt_wire_paths_table.append(self.db_obj.db_id, '2d', new_wp.db_id)

        self.refresh_waypoints()

        return new_wp.point

    @_check_types.do
    def begin_segment_drag(self, world_pos: _point.Point) -> tuple[_point.Point, _point.Point, bool] | None:
        """
        Start dragging the segment nearest a world position.

        A bounding end that is the wire's own fixed start or stop is first turned into
        a real waypoint, so the terminal or splice it is on is never moved.

        :param world_pos: Where the drag started, in world coordinates.
        :type world_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: The ``(point_a, point_b, horizontal)`` session that
                  :meth:`update_segment_drag` takes, or None when the wire has no path.
        :rtype: tuple[~harness_designer.geometry.point.Point, ~harness_designer.geometry.point.Point, bool] | None
        """

        points, is_fixed = self._segment_chain()
        if len(points) < 2:
            return None

        px, pz = world_pos.x, world_pos.z

        best_i = 0
        best_dist = None
        for i in range(len(points) - 1):
            a, b = points[i], points[i + 1]
            dist = self._dist_to_segment(px, pz, a.x, a.z, b.x, b.z)
            if best_dist is None or dist < best_dist:
                best_dist = dist
                best_i = i

        a_point, a_fixed = points[best_i], is_fixed[best_i]
        b_point, b_fixed = points[best_i + 1], is_fixed[best_i + 1]

        # Orientation is read from the two ORIGINAL (possibly-fixed)
        # points, before either is promoted below -- every existing
        # segment is already exactly horizontal or vertical (the
        # auto-router, wire_routing/routing.py, only ever produces
        # orthogonal paths), so this is stable regardless of promotion.
        horizontal = abs(a_point.z - b_point.z) < 1e-6

        if a_fixed:
            a_point = self._insert_waypoint(a_point.x, a_point.z, at_start=True)

        if b_fixed:
            b_point = self._insert_waypoint(b_point.x, b_point.z, at_start=False)

        return a_point, b_point, horizontal

    @staticmethod
    @_check_types.do
    def update_segment_drag(session: tuple[_point.Point, _point.Point, bool], world_pos: _point.Point) -> None:
        """
        Move a dragged segment across to the mouse position.

        Both points move together on the one axis perpendicular to the segment; motion
        along it is ignored. The neighbouring segments just change length.

        :param session: Value returned by :meth:`begin_segment_drag`.
        :type session: tuple[~harness_designer.geometry.point.Point, ~harness_designer.geometry.point.Point, bool]

        :param world_pos: Mouse position in world coordinates.
        :type world_pos: :class:`~harness_designer.geometry.point.Point`
        """

        a_point, b_point, horizontal = session

        if horizontal:
            with a_point:
                a_point.z = world_pos.z
            with b_point:
                b_point.z = world_pos.z
        else:
            with a_point:
                a_point.x = world_pos.x
            with b_point:
                b_point.x = world_pos.x

    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Add the wire to the frame's tube batch.

        The batch (``objects/mixins/tube.py``) draws all wires of a frame in one call
        once the canvas has drawn its objects. A visible shield wire also draws its
        taper here, and its points are recorded in ``THIN_POINTS`` so their handles
        are drawn as thin as it is. This runs once per wire per frame, so it is not
        type checked.

        :param shaders: The canvas's compiled shader programs. Only the taper uses
                        them.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        shield_end = self._shield_terminal_at_start()

        # a solder sleeve was connected or removed since the last frame
        if shield_end != self._shield_end:
            self._shield_end = shield_end
            self._reset_look()

        if shield_end is not None and self.is_visible:
            THIN_POINTS.update(id(point) for point in self._waypoint_points)
            THIN_POINTS.add(id(self._p1))
            THIN_POINTS.add(id(self._p2))
            self._render_taper(shaders)

        self._render_tubes()

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame", terminal: _Union["_terminal_facade.Terminal", None] = None,
        splice: _Union["_splice_facade.Splice", None] = None
    ) -> _Union["_wire.Wire", None]:
        """
        Start drawing a new wire from a terminal or splice.

        A schematic wire always starts on a terminal or splice; the user then clicks
        waypoints and ends it on another (see ``add_handlers.editor_schematic.wire``).
        The part is picked in a search dialog, filtered for the terminal when there is
        one, and the user is asked to confirm an incompatible wire. The wire rows are
        inserted, the start is attached and the add handler armed.

        :param mainframe: The application main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param terminal: Terminal to start on. It takes precedence over *splice*.
        :type terminal: :class:`~harness_designer.objects.terminal.Terminal` | None

        :param splice: Splice to start on.
        :type splice: :class:`~harness_designer.objects.splice.Splice` | None

        :returns: The new wire facade, or None without a start or when cancelled.
        :rtype: :class:`~harness_designer.objects.wire.Wire` | None
        """

        from ...handlers.wire_handler import terminal_wire_search_params
        from ...handlers import wire_snap as _wire_snap
        from ...ui.dialogs import part_search as _part_search
        from ...ui import editor_db as _editor_db
        from ...add_handlers.editor_schematic import wire as _add_wire
        from .. import wire as _wire_facade

        canvas = mainframe.editor2d.editor

        start = terminal if terminal is not None else splice
        if start is None:
            return None

        if terminal is not None:
            initial_params = terminal_wire_search_params(terminal)
        else:
            initial_params = None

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

        ptables = mainframe.project.ptables
        part = ptables.global_db.wires_table[part_id]

        start_circuit_id = None
        if terminal is not None:
            ok, block_msg, _warning_msg = _wire_snap.check_terminal_compat(terminal, part)
            if not ok:
                block_msg += '\n\nDo you want to use this wire?'
                button = QtWidgets.QMessageBox.question(mainframe, 'Incompatible Wire', block_msg)
                if button == QtWidgets.QMessageBox.StandardButton.No:
                    return None

            start_circuit_id = terminal.db_obj.circuit_id

        # Placeholder 3D points -- overwritten immediately below by the
        # start attach, and tracked live during hover for the stop, never
        # sharing one point row between start and stop.
        start3d = ptables.pjt_points3d_table.insert(0.0, 0.0, 0.0)

        if terminal is not None:
            initial_pos = terminal.db_obj.attach_position3d
        else:
            initial_pos = splice.obj3d.wire_position

        stop3d = ptables.pjt_points3d_table.insert(
            float(initial_pos.x), float(initial_pos.y), float(initial_pos.z))

        start_pos2d = start.db_obj.position2d
        stop2d = ptables.pjt_points2d_table.insert(
            float(start_pos2d.x), float(start_pos2d.y), float(start_pos2d.z))

        name = f'{part.manufacturer.name} {part.part_number}'

        wire_db = ptables.pjt_wires_table.insert(
            part_id, name, start_circuit_id,
            start3d.db_id, stop3d.db_id,
            None, stop2d.db_id,
            True, False, None, None, False)

        facade = _wire_facade.Wire(mainframe, wire_db)

        handler = _add_wire.Wire(canvas, facade, part, stop2d, start)

        if terminal is not None:
            # terminal.add_wire always performs the attachment -- leaves
            # the stale placeholder for the caller to clean up.
            terminal.add_wire(facade, 'start')
            ptables.pjt_points3d_table[start3d.db_id].delete()
        else:
            handler._attach_splice(splice, 'start')  # NOQA

        # The handler needs the start attached (its terminal's exit stub is
        # part of the path being drawn).
        handler.begin()

        # Drawn from the first click on: the canvas otherwise never renders a
        # wire with a dangling end (see Canvas.add_object).
        facade.db_obj.is_visible2d = True
        canvas.add_preview_object(facade)

        facade.objschematic._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.objschematic

        return facade

    @_check_types.do
    def drag_cursor(self, x: float, z: float) -> "QtCore.Qt.CursorShape | None":
        """
        A selected wire's pieces move across themselves.

        :param x: X of the pointer.
        :type x: float

        :param z: Z of the pointer.
        :type z: float

        :returns: The pointer, or ``None`` for the usual one.
        :rtype: :class:`~PySide6.QtCore.Qt.CursorShape` | None
        """

        if self.mainframe.get_selected() is not self.parent:
            return None

        from ...drag_handlers.editor_schematic import wire as _drag_wire

        horizontal = _drag_wire.segment_is_horizontal(self.parent, (x, z))

        if horizontal is None:
            return None

        if horizontal:
            return QtCore.Qt.CursorShape.SizeVerCursor

        return QtCore.Qt.CursorShape.SizeHorCursor

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Feed an add session or segment drag, or start a segment drag.

        A left press on the already selected wire plans a segment drag (see
        ``drag_handlers.editor_schematic.wire``). It replaces the generic single
        position drag entirely.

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

        from ...add_handlers.editor_schematic import wire as _add_wire  # NOQA -- avoid a cycle at import time

        if isinstance(self._active_handler, _add_wire.Wire):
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
            if interaction_type is _interaction.MouseInteraction.MOVE:
                self._active_handler(current_pos - last_pos, current_pos)
                return True

            if interaction_type is _interaction.MouseInteraction.LEFT_UP:
                self._active_handler.delete()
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

        from ...drag_handlers.editor_schematic import wire as _drag_wire

        world_pos = self.editor2d.editor.camera.screen_to_world(current_pos)
        plan = _drag_wire.plan_wire_segment_drag(
            self.parent, (float(world_pos.x), float(world_pos.z)))
        if plan is None:
            return False

        self._active_handler = _drag_wire.Wire(self.editor2d.editor, self.parent, plan)
        return True


class WireMenu(QtWidgets.QMenu):
    """
    Right click menu of a wire in the schematic.

    Its entries do nothing yet, and nothing creates it at present: the schematic
    ``Wire`` does not override ``get_context_menu``.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_schematic.EditorSchematicPanel", selected: "Wire"):
        """
        Build the menu actions.

        :param canvas: The schematic editor panel.
        :type canvas: :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematicPanel`

        :param selected: The wire's schematic view.
        :type selected: :class:`Wire`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        action = self.addAction('Add Handle')
        action.triggered.connect(self.on_add_handle)

        action = self.addAction('Add Marker')
        action.triggered.connect(self.on_add_marker)

        action = self.addAction('Add Splice')
        action.triggered.connect(self.on_add_splice)

        action = self.addAction('Add Wire')
        action.triggered.connect(self.on_add_wire)

        action = self.addAction('Add Wire Service Loop')
        action.triggered.connect(self.on_add_wire_service_loop)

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
    def on_add_handle(self) -> None:
        """
        The "Add Handle" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_add_marker(self) -> None:
        """
        The "Add Marker" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_add_splice(self) -> None:
        """
        The "Add Splice" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_add_wire(self) -> None:
        """
        The "Add Wire" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_add_wire_service_loop(self) -> None:
        """
        The "Add Wire Service Loop" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_add_to_bundle(self) -> None:
        """
        The "Add to Bundle" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_trace_circuit(self) -> None:
        """
        The "Trace Circuit" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_select(self) -> None:
        """
        The "Select" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_delete(self) -> None:
        """
        The "Delete" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_properties(self) -> None:
        """
        The "Properties" entry. Not implemented; does nothing.
        """

        pass
