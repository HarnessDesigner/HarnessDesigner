# © 2025-2026 Kevin G. Schlosser

"""
3D editor view of a wire marker, the labelled sleeve that rides on a wire.

Holds :class:`WireMarker` and its context menu :class:`WireMarkerMenu`.
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np

from PySide6 import QtWidgets
from PySide6 import QtCore

from ...geometry import point as _point
from ...geometry import line as _line
from ...geometry import angle as _angle
from . import base_3d as _base_3d
from . import menu_ops as _menu_ops
from ...gl.canvas_base import interaction as _interaction
from ...shapes import cylinder as _cylinder
from ...gl import materials as _materials
from ... import config as _config
from ... import color as _color
from ... import logger as _logger
from ... import check_types as _check_types
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ...ui.editor_3d import editor_3d as _editor_3d
    from .. import ObjectBase as _ObjectBase
    from .. import wire_marker as _wire_marker
    from ...database.project_db import pjt_wire_marker as _pjt_wire_marker
    from ...database.project_db import pjt_wire as _pjt_wire


Config = _config.Config.editor_3d


@capturable()
class WireMarker(_base_3d.Base3D):
    """
    3D view object of a wire marker.

    The marker is a short cylinder, slightly larger than the wire, bound to the
    two Points of the wire stretch it sits on. It rides that stretch at a fixed
    fraction (``_percent``) of the range left after :attr:`end_buffer` at each
    end, so it follows the wire when either end of the stretch moves.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_marker_length', severity=2),
        Attr('_p1', severity=2),
        Attr('_p2', severity=2),
        Attr('_percent', severity=2),
    )

    parent: "_wire_marker.WireMarker" = None
    db_obj: "_pjt_wire_marker.PJTWireMarker" = None

    # Sits on/inside its wire's own OBB by design -- see Base3D._pick_priority.
    _pick_priority = 1

    @_check_types.do
    def __init__(self, parent: "_wire_marker.WireMarker",
                 db_obj: "_pjt_wire_marker.PJTWireMarker"):
        """
        Build the marker and bind it to the wire stretch it sits on.

        The marker is five wire diameters long. When the stretch is long enough the
        saved position is snapped into the buffered range.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.wire_marker.WireMarker`

        :param db_obj: Project database row of the marker.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire_marker.PJTWireMarker`
        """

        with parent.mainframe.editor3d.context:
            self._part = db_obj.part
            position = db_obj.position3d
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

            diameter = wire.part.od_mm

            self._marker_length = diameter * 5.0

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

            angle = _angle.Angle.from_points(wire_p2, wire_p1)

            color = db_obj.part.color.ui
            material = _materials.Plastic(color)

            color = _color.Color(0.05, 0.05, 0.05, 1.0)

            length = self._marker_length

            if wire.has_stripe:
                scale = _point.Point(diameter + 0.26, diameter + 0.26, length)
            else:
                scale = _point.Point(diameter + 0.05, diameter + 0.05, length)

            vbo = _cylinder.create_vbo()

            label_material = _materials.Plastic(color)
            self._p1 = wire_p1
            self._p2 = wire_p2

            wire_p1.bind(self._update_position)
            wire_p2.bind(self._update_position)

            super().__init__(parent, db_obj, vbo, angle, db_obj.position3d, scale, material)

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the marker is drawn smooth shaded.

        Falls back to the 3D editor's ``smooth_wire_markers`` setting when the row
        has no value of its own.

        :returns: True for smooth shading.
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
    def end_buffer(self) -> float:
        """
        How close the marker's center may come to either end of its stretch.

        :returns: Half the marker's length plus 3 mm, in mm.
        :rtype: float
        """

        return self._buffer

    @staticmethod
    @_check_types.do
    def _segment_for_point(
        wire: "_pjt_wire.PJTWire", position: _point.Point
    ) -> tuple[_point.Point, _point.Point]:
        """
        Find the stretch of a wire's path that is nearest to a position.

        The path runs from the wire's start, through each interior waypoint in order,
        to its stop. This mirrors the walk done by the 3D
        ``WireTypeMixin._segments``, and is needed here because a marker binds to the
        wire's database row, not to its 3D view object.

        :param wire: Wire row whose path is searched.
        :type wire: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :param position: Position to match.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :returns: The two Points that bound the nearest stretch. The first stretch
                  is returned when all of them have zero length.
        :rtype: tuple[:class:`~harness_designer.geometry.point.Point`, :class:`~harness_designer.geometry.point.Point`]
        """

        points = [wire.start_position3d]
        for waypoint in wire.waypoints3d:
            points.append(waypoint.point)
        points.append(wire.stop_position3d)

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
        Check whether a stretch is too short for the marker and its end buffers.

        An error is logged when it is. Callers must then do nothing more, because
        :meth:`_percent_for_point` and :meth:`_point_for_percent` assume the stretch
        is long enough and do not check.

        :param length: Length of the stretch in mm.
        :type length: float

        :returns: True if the stretch is too short.
        :rtype: bool
        """

        minimum = self._marker_length + 6.0

        if length < minimum:
            _logger.error(
                'Wire marker: wire too short to fit marker '
                f'(wire length {length:.2f}mm < minimum {minimum:.2f}mm) '
                '-- leaving wire marker position/angle unchanged.')
            return True

        return False

    @_check_types.do
    def _percent_for_point(self, line: _line.Line, point: _point.Point) -> float:
        """
        Express a point as a fraction of the buffered range of a stretch.

        0.0 is ``_buffer`` mm past ``line.p1`` and 1.0 is ``_buffer`` mm before
        ``line.p2``. The result is clamped, so a point outside that range cannot push
        :meth:`_point_for_percent` into the buffer zone. The caller must already have
        checked :meth:`_wire_too_short`.

        :param line: Stretch of wire.
        :type line: :class:`~harness_designer.geometry.line.Line`

        :param point: Point on or near the stretch.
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
        Turn a fraction of the buffered range back into a point on the stretch.

        The inverse of :meth:`_percent_for_point`. The caller must already have
        checked :meth:`_wire_too_short`.

        :param line: Stretch of wire.
        :type line: :class:`~harness_designer.geometry.line.Line`

        :param percent: Fraction from 0.0 to 1.0.
        :type percent: float

        :returns: Point on the stretch.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        length = line.length()
        usable_length = length - (self._buffer * 2.0)
        distance = percent * usable_length + self._buffer

        return line.point_from_start(distance)

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        React to the marker or an end of its stretch being moved.

        Both ends of the stretch and the marker's own position call this, and they are
        told apart by the moved point's database id.

        When the marker itself moved it is snapped back onto the stretch (keeping the
        end buffer) and its fraction is stored. Storing a fraction instead of a
        distance means the other branch never has to clamp. When an end moved, the
        position is worked out again from that fraction and the marker is turned to
        the new direction. Nothing changes if the stretch is too short.

        :param position: The Point that moved.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        line = _line.Line(self._p2, self._p1)

        if self._wire_too_short(line.length()):
            return

        if position.db_id == self._position.db_id:
            # The marker itself moved -- snap it back onto the line
            # (respecting the end buffer) and remember its new position
            # as a percentage of the wire's current buffered range.
            # Storing a percentage instead of an absolute distance means
            # the wire endpoint-moved branch below never has to clamp --
            # _point_for_percent always returns an in-range point.
            projected = line.project_to_line(position)

            self._percent = self._percent_for_point(line, projected)
            new_position = self._point_for_percent(line, self._percent)

            delta = new_position - position
            with position:
                position += delta

            self._o_position = position.copy()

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

            self._o_position = self._position.copy()

            angle = _angle.Angle.from_points(self._p2, self._p1)
            self._angle._q = angle._q  # NOQA

        self._compute_obb()
        self._compute_aabb()

        self.editor3d.Refresh()

    @_check_types.do
    def rebind_wire(self, wire_db_obj: "_pjt_wire.PJTWire") -> None:
        """
        Reattach the marker to another wire row.

        Needed when the wire under the marker is split by a new layout point (see
        ``handlers.wire_layout_handler._split_wire_at_point``): that deletes the
        original wire row and creates two new ones, so the bindings on the old end
        points would be orphaned. The marker's position does not move; its fraction
        and angle are worked out again against the new, shorter stretch.

        The caller must pick the correct new wire and store ``db_obj.wire_id``.

        :param wire_db_obj: Wire row the marker now rides on.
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

        self._o_position = self._position.copy()

        angle = _angle.Angle.from_points(self._p2, self._p1)
        self._angle._q = angle._q  # NOQA

        self._compute_obb()
        self._compute_aabb()

        self.editor3d.Refresh()

    @_check_types.do
    def get_context_menu(self) -> "WireMarkerMenu":
        """
        Build the right click menu for this marker.

        :returns: New menu for this marker.
        :rtype: :class:`WireMarkerMenu`
        """

        return WireMarkerMenu(self.mainframe.editor3d.editor, self)

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Arm and drive the drag of the marker along its wire.

        Replaces the base class drag so that the wire marker drag handler, with an
        arrow gizmo aligned to the wire, is used instead of the generic one (see
        :mod:`harness_designer.drag_handlers.editor_3d.wire_marker`). The handler
        applies a plain delta; :meth:`_update_position` is what holds the marker on
        the wire. A drag is only armed by a left press on the already selected
        marker.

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

        :returns: True if the event was consumed. A release without motion returns
                  False so that the normal select toggle still happens.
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

        from ...drag_handlers.editor_3d import wire_marker as _drag_wire_marker  # NOQA -- avoid a cycle at import time (drag_handlers.editor_3d -> move_arrows -> base_3d)

        self._active_handler = _drag_wire_marker.WireMarker(self.editor3d.editor, self.parent)
        return True


class WireMarkerMenu(QtWidgets.QMenu):
    """
    Context menu of a wire marker in the 3D editor.

    Offers Set Label, Select, Clone, Delete and Properties.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_3d.Editor3DPanel", selected: "WireMarker"):
        """
        Build the menu actions.

        :param canvas: 3D editor canvas the menu is shown on.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param selected: Marker view the menu acts on.
        :type selected: :class:`WireMarker`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        action = self.addAction('Set Label')
        action.triggered.connect(self.on_set_label)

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
        Ask for a new marker label on the next event loop tick.
        """

        @_check_types.do
        def _do() -> None:
            """
            Show the label dialog and store the label if it was changed.
            """

            mainframe = self.selected.mainframe
            current = self.selected.db_obj.label or ''

            label, ok = QtWidgets.QInputDialog.getText(
                mainframe, 'Set Label', 'Label:', text=current)

            if not ok or label == current:
                return

            self.selected.db_obj.label = label
            self.selected.editor3d.Refresh()

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_select(self) -> None:
        """
        Make this wire marker the active selection.
        """

        _menu_ops.select_object(self.selected)

    @_check_types.do
    def on_clone(self) -> None:
        """
        Arm clone mode using this wire marker as the template.
        """

        _menu_ops.clone_object(self.selected)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this wire marker from the project.
        """

        _menu_ops.delete_object(self.selected)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Show this wire marker's properties in the object editor.
        """

        _menu_ops.show_properties(self.selected)
