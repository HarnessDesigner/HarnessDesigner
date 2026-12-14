# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a wire marker, a colored band that slides along its wire.
"""

from typing import TYPE_CHECKING

import numpy as np

from . import base_pegboard as _base_pegboard
from ...geometry import point as _point
from ...geometry import line as _line
from ...geometry import angle as _angle
from ...shapes import cylinder as _cylinder
from ...gl import materials as _materials
from ... import logger as _logger
from ... import check_types as _check_types
from ... import config as _config
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from .. import wire_marker as _wire_marker
    from ...database.project_db import pjt_wire_marker as _pjt_wire_marker
    from ...database.project_db import pjt_wire as _pjt_wire


Config = _config.Config.editor_pegboard


@capturable()
class WireMarker(_base_pegboard.BasePegboard):
    """
    Peg board view of a wire marker, a short cylinder on its wire's board path.

    It sits at a fixed percentage of the usable range of the wire segment it is on,
    clear of both ends. It mirrors the 3D wire marker's positioning math and end
    buffer, using the peg board columns; its orientation is always derived from the
    wire's direction, never stored. The peg board wire has no stripe overlay, so
    the plain no stripe sizing is always used.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_percent', severity=2),
        Attr('_p1', severity=2),
        Attr('_p2', severity=2),
        Attr('_marker_length', severity=1),
    )

    db_obj: "_pjt_wire_marker.PJTWireMarker"

    @_check_types.do
    def __init__(self, parent: "_wire_marker.WireMarker",
                 db_obj: "_pjt_wire_marker.PJTWireMarker"):
        """
        Build the band on the wire segment nearest the marker's position.

        Both ends of that segment are bound, not the wire's own ends, which on a bent
        wire would put the marker on the wrong straight line. The marker's position is
        its center, so it is kept half its length plus 3 mm from either end, and the
        stored position is moved to match. A segment too short for that leaves the
        position alone.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.wire_marker.WireMarker`

        :param db_obj: Project database row of the marker.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire_marker.PJTWireMarker`
        """

        with parent.mainframe.editor_pegboard.context:
            self._part = db_obj.part
            position = db_obj.position_pegboard
            wire = db_obj.wire

            # Bound by whichever of the wire's sub-segments (start<->first
            # waypoint, waypoint<->waypoint, ..., last waypoint<->stop) the
            # marker actually sits on -- a bent wire's own start/stop
            # endpoints alone would put the marker on the wrong straight
            # chord (see _segment_for_point).
            wire_p1, wire_p2 = self._segment_for_point(wire, position)

            # self._position is the marker's CENTER, and the marker itself
            # spans self._marker_length along the wire, so its center can
            # never come closer to either endpoint than half that length --
            # otherwise it hangs off the end of a short enough wire. _buffer
            # adds a further 3mm of clearance on top of that half-length.
            # Mirrors objects_3d.wire_marker.WireMarker.__init__ exactly.
            self._marker_length = 5.0
            self._buffer = self._marker_length / 2.0 + 3.0

            line = _line.Line(wire_p2, wire_p1)
            self._percent = 0.5

            if not self._wire_too_short(line.length()):
                self._percent = self._percent_for_point(line, position)

                buffered = self._point_for_percent(line, self._percent)
                delta = buffered - position
                with position:
                    position += delta

            angle = _angle.Angle.from_points(wire_p2, wire_p1)

            material = _materials.Plastic(self._part.color.ui)

            length = self._marker_length
            diameter = wire.part.od_mm
            scale = _point.Point(diameter + 0.05, diameter + 0.05, length)

            vbo = _cylinder.create_vbo()

            self._p1 = wire_p1
            self._p2 = wire_p2

            wire_p1.bind(self._update_position)
            wire_p2.bind(self._update_position)

            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

        self.point3d_id = db_obj.position_pegboard_id

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the marker is drawn with smooth shading.

        :returns: The row's setting, or the configured default for wire markers when it
                  has none.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_wire_markers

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

    @staticmethod
    @_check_types.do
    def _segment_for_point(
        wire: "_pjt_wire.PJTWire", position: _point.Point
    ) -> tuple[_point.Point, _point.Point]:
        """
        Find the wire segment closest to a position.

        The path is the start, each peg board waypoint in order, then the stop, as in
        the 3D marker's method of the same name.

        :param wire: Project database row of the wire.
        :type wire: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :param position: Position to match.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :returns: The two end points of the nearest segment.
        :rtype: tuple[~harness_designer.geometry.point.Point, ~harness_designer.geometry.point.Point]
        """

        points = [wire.start_position_pegboard]
        for waypoint in wire.waypoints_pegboard:
            points.append(waypoint.point)
        points.append(wire.stop_position_pegboard)

        best_pair = (points[0], points[1])
        best_dist = None

        for p1, p2 in zip(points, points[1:]):
            seg = p2.as_numpy - p1.as_numpy
            seg_len_sq = float(np.dot(seg, seg))
            if seg_len_sq < 1e-12:
                continue

            t = max(0.0, min(1.0, float(np.dot(
                position.as_numpy - p1.as_numpy, seg)) / seg_len_sq))
            closest = p1.as_numpy + t * seg
            dist = float(np.sum((position.as_numpy - closest) ** 2))

            if best_dist is None or dist < best_dist:
                best_dist = dist
                best_pair = (p1, p2)

        return best_pair

    @_check_types.do
    def _wire_too_short(self, length: float) -> bool:
        """
        Test whether a length cannot hold the marker and its end buffers.

        An error is logged when it cannot, and callers must then do nothing further.

        :param length: Length of the wire segment in mm.
        :type length: float

        :returns: True when the segment is too short.
        :rtype: bool
        """

        minimum = self._marker_length + 6.0

        if length < minimum:
            _logger.error(
                'Wire marker (peg-board): wire too short to fit marker '
                f'(wire length {length:.2f}mm < minimum {minimum:.2f}mm) '
                '-- leaving wire marker position/angle unchanged.')
            return True

        return False

    @_check_types.do
    def _percent_for_point(self, line: _line.Line, point: _point.Point) -> float:
        """
        Get how far along the buffered range a point is.

        0.0 is ``_buffer`` mm past the line's ``p1`` and 1.0 is ``_buffer`` mm before
        its ``p2``. The result is clamped. The caller must have checked
        :meth:`_wire_too_short`.

        :param line: The wire segment.
        :type line: :class:`~harness_designer.geometry.line.Line`

        :param point: A point on or near the line.
        :type point: :class:`~harness_designer.geometry.point.Point`

        :returns: Fraction from 0.0 to 1.0.
        :rtype: float
        """

        length = line.length()
        usable_length = length - (self._buffer * 2.0)

        raw_distance = _line.Line(line.p1, point).length()
        raw_distance = max(self._buffer, min(length - self._buffer, raw_distance))

        percent = (raw_distance - self._buffer) / usable_length
        return max(0.0, min(1.0, percent))

    @_check_types.do
    def _point_for_percent(self, line: _line.Line, percent: float) -> _point.Point:
        """
        Get the point at a fraction of the buffered range of a line.

        The inverse of :meth:`_percent_for_point`. The caller must have checked
        :meth:`_wire_too_short`.

        :param line: The wire segment.
        :type line: :class:`~harness_designer.geometry.line.Line`

        :param percent: Fraction from 0.0 to 1.0.
        :type percent: float

        :returns: The point on the line.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        length = line.length()
        usable_length = length - (self._buffer * 2.0)
        distance = percent * usable_length + self._buffer

        return line.point_from_start(distance)

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Keep the marker on its wire after it or a segment end moved.

        The point's ``db_id`` tells the two apart. A dragged marker is projected back
        onto the line, inside the buffers, and its new percentage remembered. When an
        end moved, the marker's position and angle are derived again from its stored
        percentage. A segment that is too short leaves the marker as it was.

        :param position: The point that moved.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        line = _line.Line(self._p2, self._p1)

        if self._wire_too_short(line.length()):
            return

        if position.db_id == self._position.db_id:
            projected = line.project_to_line(position)

            self._percent = self._percent_for_point(line, projected)
            new_position = self._point_for_percent(line, self._percent)

            delta = new_position - position
            with position:
                position += delta

            self._o_position = position.copy()

        else:
            new_position = self._point_for_percent(line, self._percent)

            delta = new_position - self._position
            with self._position:
                self._position += delta

            self._o_position = self._position.copy()

            angle = _angle.Angle.from_points(self._p2, self._p1)
            self._angle._q = angle._q  # NOQA

        self._compute_obb()
        self._compute_aabb()

        self.pegboard.Refresh()

    @_check_types.do
    def rebind_wire(self, wire_db_obj: "_pjt_wire.PJTWire") -> None:
        """
        Attach this marker to a different wire row.

        A wire split deletes the original row and creates two new ones, which would
        leave this marker bound to the old end points.

        :param wire_db_obj: The wire row the marker now sits on.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`
        """

        self._p1.unbind(self._update_position)
        self._p2.unbind(self._update_position)

        self._p1, self._p2 = self._segment_for_point(wire_db_obj, self._position)

        self._p1.bind(self._update_position)
        self._p2.bind(self._update_position)

        line = _line.Line(self._p2, self._p1)

        if self._wire_too_short(line.length()):
            return

        self._percent = self._percent_for_point(line, self._position)
        new_position = self._point_for_percent(line, self._percent)

        delta = new_position - self._position
        with self._position:
            self._position += delta

        self._o_position = self._position.copy()

        angle = _angle.Angle.from_points(self._p2, self._p1)
        self._angle._q = angle._q  # NOQA

        self._compute_obb()
        self._compute_aabb()

        self.pegboard.Refresh()
