# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a wire marker, a colored band that slides along its wire.
"""

from typing import TYPE_CHECKING, Union as _Union

import math

import numpy as np


from PySide6 import QtCore, QtWidgets

from . import base_schematic as _base_schematic
from ...geometry import point as _point
from ...geometry import line as _line
from ...geometry import angle as _angle
from ... import config as _config
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ...shapes import cylinder as _cylinder
from ... import logger as _logger
from ... import check_types as _check_types
from ...crash_dump import Attr, capturable


Config = _config.Config.editor_schematic


if TYPE_CHECKING:
    from ...ui.editor_schematic import editor_schematic as _editor_schematic
    from .. import ObjectBase as _ObjectBase
    from .. import wire_marker as _wire_marker
    from ...database.project_db import pjt_wire_marker as _pjt_wire_marker
    from ...database.project_db import pjt_wire as _pjt_wire


@capturable()
class WireMarker(_base_schematic.BaseSchematic):
    """
    Schematic view of a wire marker.

    It is a short colored cylinder (the shared ``shapes/cylinder.py`` mesh) around
    the wire, held at a percentage of the wire segment's length and held there as
    the marker or the segment's ends move. It follows the 3D wire marker (percent of
    a buffered range, a guard for wires that are too short, :meth:`rebind_wire` for
    a split wire), except that the rotation is computed directly with
    ``atan2(dx, dz)`` about world Y, as the schematic wire does, rather than with
    ``Angle.from_points``, whose axis convention is not verified for the 2D view.

    ``_pick_priority`` is 1 because the band sits on and inside its wire's box.
    """

    _parent: "_wire_marker.WireMarker" = None
    db_obj: "_pjt_wire_marker.PJTWireMarker" = None

    # Sits on/inside its wire's own OBB by design -- see
    # objects.objectsvar.base_var.BaseVar._pick_priority.
    _pick_priority = 1

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_percent', severity=2),
        Attr('_p2', severity=2),
    )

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

        with parent.mainframe.editor2d.editor.context:

            self._part = db_obj.part
            position = db_obj.position2d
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
            self._marker_length = 5.0
            self._buffer = self._marker_length / 2.0 + 3.0

            line = _line.Line(wire_p2, wire_p1)
            self._percent = 0.5

            if not self._wire_too_short(line.length()):
                self._percent = self._percent_for_point(line, position)

                # _percent_for_point already clamps to the buffered range --
                # snap the DB-backed position to match so a marker placed
                # (via click, midpoint fallback, etc.) too close to an end
                # starts buffered instead of only snapping in on the next
                # wire move.
                buffered = self._point_for_percent(line, self._percent)
                delta = buffered - position
                with position:
                    position += delta

            material = _materials.Generic(self._part.color.ui)

            # Same fixed value objects_schematic/wire.py's Wire itself
            # renders at (not the wire's real od_mm) -- bumped up by a
            # small, fixed amount (not stripe-dependent) purely so the
            # marker band's own surface renders just outside the wire's,
            # avoiding z-fighting between the two coincident cylinders.
            diameter = Config.object_sizes.wire.diameter + 0.02
            length = self._marker_length

            scale = _point.Point(diameter, diameter, length)

            vbo = _cylinder.create_vbo()

            dx = wire_p2.x - wire_p1.x
            dz = wire_p2.z - wire_p1.z
            angle = _angle.Angle.from_euler(0.0, math.degrees(math.atan2(dx, dz)), 0.0)

            self._p1 = wire_p1
            self._p2 = wire_p2

            wire_p1.bind(self._update_position)
            wire_p2.bind(self._update_position)

            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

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

        The path is the start, each 2D waypoint in order, then the stop, as in the 3D
        marker's method of the same name.

        :param wire: Project database row of the wire.
        :type wire: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :param position: Position to match.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :returns: The two end points of the nearest segment.
        :rtype: tuple[~harness_designer.geometry.point.Point, ~harness_designer.geometry.point.Point]
        """

        points = [wire.start_position2d]
        for waypoint in wire.waypoints2d:
            points.append(waypoint.point)
        points.append(wire.stop_position2d)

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

        An error is logged when it cannot. Callers must then do nothing further:
        :meth:`_percent_for_point` and :meth:`_point_for_percent` do not check for it.

        :param length: Length of the wire segment in mm.
        :type length: float

        :returns: True when the segment is too short.
        :rtype: bool
        """

        minimum = self._marker_length + 6.0

        if length < minimum:
            _logger.error(
                'Wire marker (2D): wire too short to fit marker '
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

        Both the segment ends and the marker's own point are bound here; the point's
        ``db_id`` tells them apart. A dragged marker is projected back onto the line,
        inside the buffers, and its new percentage remembered. When an end moved, the
        live points already hold the new positions, so the marker's position and angle
        are derived again from its stored percentage. A segment that is too short
        leaves the marker as it was.

        :param position: The point that moved.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        line = _line.Line(self._p2, self._p1)

        if self._wire_too_short(line.length()):
            return

        if position.db_id == self._position.db_id:
            # The marker itself moved -- snap it back onto the line
            # (respecting the end buffer) and remember its new position
            # as a percentage of the wire's current buffered range.
            projected = line.project_to_line(position)

            self._percent = self._percent_for_point(line, projected)
            new_position = self._point_for_percent(line, self._percent)

            delta = new_position - position
            with position:
                position += delta

        else:
            # A wire endpoint moved. self._p1/self._p2 are live-bound to
            # those same Points, so by the time this fires they already
            # reflect the NEW endpoint positions -- there is no "old"
            # state left to rotate away from. Re-derive the marker's
            # position from its fixed percentage along the current line.
            new_position = self._point_for_percent(line, self._percent)

            delta = new_position - self._position
            with self._position:
                self._position += delta

            dx = self._p2.x - self._p1.x
            dz = self._p2.z - self._p1.z
            self._angle.y = math.degrees(math.atan2(dx, dz))

        self._compute_obb()
        self._compute_aabb()

        self.editor2d.Refresh()

    @_check_types.do
    def rebind_wire(self, wire_db_obj: "_pjt_wire.PJTWire") -> None:
        """
        Attach this marker to a different wire row.

        Splitting a wire at a new layout point (``handlers.wire_topology``) deletes the
        original row and creates new ones, which would leave this marker bound to the
        old end points. The caller picks the new wire and saves ``db_obj.wire_id``.
        This mirrors the 3D method, but nothing calls the schematic one yet.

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

        # The marker itself didn't physically move -- just re-derive
        # percent/position/angle from where it already is against the
        # new (shorter) line.
        self._percent = self._percent_for_point(line, self._position)
        new_position = self._point_for_percent(line, self._percent)

        delta = new_position - self._position
        with self._position:
            self._position += delta

        dx = self._p2.x - self._p1.x
        dz = self._p2.z - self._p1.z
        self._angle.y = math.degrees(math.atan2(dx, dz))

        self._compute_obb()
        self._compute_aabb()

        self.editor2d.Refresh()

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Arm and feed the wire marker's own drag handler.

        It replaces the generic drag so the marker's handler is used. The handler
        applies a plain delta; :meth:`_update_position` is what keeps the marker on the
        wire.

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
            self.parent.mainframe.get_selected() is not self.parent or
            not self.can_drag()
        ):
            return False

        from ...drag_handlers.editor_schematic import wire_marker as _drag_wire_marker

        self._active_handler = _drag_wire_marker.WireMarker(self.editor2d.editor, self.parent)
        return True


class WireMarkerMenu(QtWidgets.QMenu):
    """
    Right click menu of a wire marker in the schematic.

    Only "Set Label" is implemented, and nothing creates the menu at present: the
    schematic ``WireMarker`` does not override ``get_context_menu``.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_schematic.EditorSchematicPanel", selected: "WireMarker"):
        """
        Build the menu actions.

        :param canvas: The schematic editor panel.
        :type canvas: :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematicPanel`

        :param selected: The marker's schematic view.
        :type selected: :class:`WireMarker`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        action = self.addAction('Set Label')
        action.triggered.connect(self.on_set_label)

        action = self.addAction('Flip Label')
        action.triggered.connect(self.on_flip_label)

        self.addSeparator()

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
    def on_set_label(self) -> None:
        """
        Ask for a new marker label in a dialog, deferred to the event loop.
        """

        @_check_types.do
        def _do() -> None:
            """
            Show the input dialog and save the label if it changed.

            An empty label is accepted.
            """

            mainframe = self.selected.mainframe
            current = self.selected.db_obj.label or ''

            label, ok = QtWidgets.QInputDialog.getText(
                mainframe, 'Set Label', 'Label:', text=current)

            if not ok or label == current:
                return

            self.selected.db_obj.label = label
            self.selected.editor2d.Refresh()

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_flip_label(self) -> None:
        """
        The "Flip Label" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_select(self) -> None:
        """
        The "Select" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_clone(self) -> None:
        """
        The "Clone" entry. Not implemented; does nothing.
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
