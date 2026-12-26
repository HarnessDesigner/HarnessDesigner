# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a trace: horizontal and vertical black lines with a filled
circle where the trace splits, kept inside its housing's box.
"""

from typing import TYPE_CHECKING, Any

import math

import numpy as np
from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from . import base_schematic as _base_schematic
from . import electrical_shape as _shape_view
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ...handlers import electrical_trace_handler as _traces
from ... import plugins as _plugins
from ...shapes import rectangle as _rectangle
from ...shapes import circle as _circle
from ... import color as _color
from ... import logger as _logger
from ... import utils as _utils
from ... import check_types as _check_types


if TYPE_CHECKING:
    from .. import ObjectBase as _ObjectBase
    from .. import electrical_trace as _electrical_trace
    from .. import housing as _housing
    from ... import ui as _ui
    from ...ui.editor_schematic import editor_schematic as _editor_schematic
    from ...database.project_db import pjt_electrical_trace as _pjt_electrical_trace
    from ...gl import shaders as _shaders


# schematic units, so they grow and shrink with the drawing
# as wide as the leads of a symbol at the size it is placed: 2 of the drawing's units times 0.1
WIDTH = 0.2
DOT_DIAMETER = 0.8

# Above the housing's rectangle, under the symbols; the dots above the lines.
_HEIGHT = 1.0
_DOT_HEIGHT = 1.05

# How far from a line the pointer may be and still pick the trace.
_PICK = 2.5


@_check_types.do
def segments(points: list[tuple[float, float]]) -> list[tuple[float, float, float, float]]:
    """
    The straight pieces of a trace.

    A pair of points that is neither level nor upright is joined by a horizontal
    piece followed by a vertical one.

    :param points: x, z of the start, the waypoints and the stop.
    :type points: list[tuple[float, float]]

    :returns: x1, z1, x2, z2 of each piece.
    :rtype: list[tuple[float, float, float, float]]
    """

    result = []

    for (x1, z1), (x2, z2) in zip(points, points[1:]):
        if x1 != x2:
            result.append((x1, z1, x2, z1))

        if z1 != z2:
            result.append((x2, z1, x2, z2))

    return result


@_check_types.do
def clip(segment: tuple[float, float, float, float],
         box: tuple[float, float, float, float]) -> tuple[float, float, float, float] | None:
    """
    Cut a piece of a trace down to the part inside a box.

    :param segment: x1, z1, x2, z2 of a horizontal or vertical piece.
    :type segment: tuple[float, float, float, float]

    :param box: Lowest x, lowest z, highest x, highest z.
    :type box: tuple[float, float, float, float]

    :returns: The part inside, or ``None``.
    :rtype: tuple[float, float, float, float] | None
    """

    x1, z1, x2, z2 = segment
    min_x, min_z, max_x, max_z = box

    if z1 == z2:
        low, high = max(min(x1, x2), min_x), min(max(x1, x2), max_x)

        if not min_z <= z1 <= max_z or low >= high:
            return None

        return low, z1, high, z1

    low, high = max(min(z1, z2), min_z), min(max(z1, z2), max_z)

    if not min_x <= x1 <= max_x or low >= high:
        return None

    return x1, low, x1, high


class ElectricalTrace(_base_schematic.BaseSchematic):
    """
    Draws one trace, which the mouse selects, drags and edits.
    """

    _parent: "_electrical_trace.ElectricalTrace" = None
    db_obj: "_pjt_electrical_trace.PJTElectricalTrace"

    # picked ahead of a symbol, whose box covers the trace ends on its pins
    _pick_priority: int = 2

    @_check_types.do
    def __init__(self, parent: "_electrical_trace.ElectricalTrace",
                 db_obj: "_pjt_electrical_trace.PJTElectricalTrace"):
        """
        Build the view.

        :param parent: The trace object.
        :type parent: :class:`~harness_designer.objects.electrical_trace.ElectricalTrace`

        :param db_obj: The trace's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_electrical_trace.PJTElectricalTrace`
        """

        self.db_obj = db_obj
        # where the last right click was, for "Add Waypoint"
        self._menu_place: tuple[float, float] = (0.0, 0.0)
        self._points: list[_point.Point] = []
        self._dots: list[_point.Point] = []

        with parent.mainframe.editor2d.editor.context:
            self._load_points()
            self._dot_vbo = _circle.create_vbo()

            super().__init__(parent, db_obj, _rectangle.create_vbo(), _angle.Angle(), db_obj.start_position2d,
                             _point.Point(1.0, 1.0, 1.0), _materials.Generic(_color.Color(0, 0, 0, 255)))

        self._is_visible = True

    @_check_types.do
    def _load_points(self) -> None:
        """
        Read which points the trace runs through and where it splits.
        """

        db = self.db_obj.table.db
        traces = db.pjt_electrical_traces_table.for_housing(self.db_obj.housing_id)

        # how many ends of pieces meet at each point
        meeting: dict[bytes, int] = {}

        for trace in traces:
            point_ids = trace.point_ids

            for i, point_id in enumerate(point_ids):
                ends = 1
                if 0 < i < len(point_ids) - 1:
                    ends = 2

                meeting[point_id] = meeting.get(point_id, 0) + ends

        point_ids = self.db_obj.point_ids
        points = [db.pjt_points2d_table[point_id].point for point_id in point_ids]

        for point in points:
            point.bind(self._on_point_moved)

        self._points = points
        self._dots = [point for point_id, point in zip(point_ids, points) if meeting[point_id] >= 3]

    @_check_types.do
    def refresh(self) -> None:
        """
        Read the trace again after its waypoints or connections changed.
        """

        with self.editor2d.editor.context:
            self._load_points()
            self._compute_obb()
            self._compute_aabb()

        self.editor2d.editor.Refresh(False)

    @_check_types.do
    def _on_point_moved(self, *_: tuple[Any], **__: dict[str, Any]) -> None:
        """
        Redo the bounds when a point of the trace moves.
        """

        self._compute_obb()
        self._compute_aabb()
        self.editor2d.editor.Refresh(False)

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        The start point moved; :meth:`_on_point_moved` does the work.

        :param position: The start point.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        self._on_point_moved()

    @_check_types.do
    def _bounds_corners(self) -> tuple[_point.Point, _point.Point]:
        """
        Lowest and highest corner of the whole trace.

        :returns: The two corners.
        :rtype: tuple[:class:`~harness_designer.geometry.point.Point`, :class:`~harness_designer.geometry.point.Point`]
        """

        xs = [float(point.x) for point in self._points]
        zs = [float(point.z) for point in self._points]
        half = DOT_DIAMETER / 2.0

        return (_point.Point(min(xs) - half, _HEIGHT, min(zs) - half),
                _point.Point(max(xs) + half, _DOT_HEIGHT, max(zs) + half))

    @_check_types.do
    def _compute_aabb(self) -> None:
        """
        Store the bounds of the whole trace.
        """

        if self._is_deleted:
            return

        low, high = self._bounds_corners()
        self._aabb[:] = np.array([low.as_float, high.as_float], dtype=np.float32)

    @_check_types.do
    def _compute_obb(self) -> None:
        """
        Store the box of the whole trace.
        """

        if self._is_deleted:
            return

        obb = _utils.compute_obb(*self._bounds_corners())

        if self._obb is None:
            self._obb = self._obb_manager.read(self._obb_index)

        self._obb[:] = obb

    @_check_types.do
    def _housing_box(self) -> tuple[float, float, float, float] | None:
        """
        The box the trace has to stay inside.

        :returns: Lowest x, lowest z, highest x, highest z, or ``None`` without a housing view.
        :rtype: tuple[float, float, float, float] | None
        """

        housing = self.db_obj.housing.get_object()

        # while a project loads, the housing can be there before its schematic view is
        if housing is None or housing.objschematic is None:
            return None

        return _traces.trace_box(self.mainframe.project.ptables, self.db_obj.housing_id)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the pieces and the split circles.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        if not self._is_visible:
            return

        box = self._housing_box()

        if box is None:
            return

        self._aabb_manager.mark_visible(self._aabb_index)
        self._obb_manager.mark_visible(self._obb_index)

        angle = _angle.Angle()
        half = WIDTH / 2.0
        points = [(float(point.x), float(point.z)) for point in self._points]

        color = (0.0, 0.0, 0.0, 1.0)

        if self._is_selected:
            color = (*(float(value) for value in self._selected_color.rgba_scalar[:3]), 1.0)

        with shaders.ink:
            _shape_view.set_ink(shaders, self.db_obj.housing_id, color)

            for segment in segments(points):
                segment = clip(segment, box)

                if segment is None:
                    continue

                x1, z1, x2, z2 = segment
                # half a width past each end squares off the bends, but not out of the box
                low_x, high_x = max(min(x1, x2) - half, box[0]), min(max(x1, x2) + half, box[2])
                low_z, high_z = max(min(z1, z2) - half, box[1]), min(max(z1, z2) + half, box[3])

                size = _point.Point(high_x - low_x, 1.0, high_z - low_z)
                middle = _point.Point((low_x + high_x) / 2.0, _HEIGHT, (low_z + high_z) / 2.0)

                self._vbo.render(shaders.ink, middle, angle, size, False)

            for dot in self._dots:
                x, z = float(dot.x), float(dot.z)

                if not (box[0] <= x <= box[2] and box[1] <= z <= box[3]):
                    continue

                radius = DOT_DIAMETER / 2.0
                x = min(max(x, box[0] + radius), box[2] - radius)
                z = min(max(z, box[1] + radius), box[3] - radius)

                self._dot_vbo.render(shaders.ink, _point.Point(x, _DOT_HEIGHT, z), angle,
                                     _point.Point(DOT_DIAMETER, 1.0, DOT_DIAMETER), False)

    @classmethod
    @_check_types.do
    def start_add(cls, mainframe: "_ui.MainFrame", housing: "_housing.Housing") -> None:
        """
        Start drawing a trace in a housing's box; the next left click begins it.

        :param mainframe: The main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param housing: The housing object.
        :type housing: :class:`~harness_designer.objects.housing.Housing`
        """

        from ...add_handlers.editor_schematic import electrical_trace as _add_trace

        canvas = mainframe.editor2d.editor
        housing.objschematic._active_handler = _add_trace.ElectricalTrace(canvas, housing)  # NOQA
        canvas.active_handler_obj = housing.objschematic

    @_check_types.do
    def hit_test_step1(self, ray_origin: np.ndarray, ray_direction: np.ndarray) -> bool:
        """
        Whether the ray passes close to one of the trace's lines.

        :param ray_origin: Start of the mouse ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_direction: Direction of the mouse ray.
        :type ray_direction: :class:`numpy.ndarray`

        :returns: ``True`` when it does.
        :rtype: bool
        """

        if not ray_direction[1]:
            return False

        distance = (_HEIGHT - ray_origin[1]) / ray_direction[1]
        x = float(ray_origin[0] + ray_direction[0] * distance)
        z = float(ray_origin[2] + ray_direction[2] * distance)
        points = [(float(point.x), float(point.z)) for point in self._points]

        for x1, z1, x2, z2 in segments(points):
            px = min(max(x, min(x1, x2)), max(x1, x2))
            pz = min(max(z, min(z1, z2)), max(z1, z2))

            if math.hypot(px - x, pz - z) <= _PICK:
                return True

        return False

    @_check_types.do
    def hit_test_step3(self, ray_origin: np.ndarray, ray_dir: np.ndarray) -> bool:
        """
        The same test as :meth:`hit_test_step1`: the lines are what is picked.

        :param ray_origin: Start of the mouse ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: Direction of the mouse ray.
        :type ray_dir: :class:`numpy.ndarray`

        :returns: ``True`` when the ray passes close to a line.
        :rtype: bool
        """

        return self.hit_test_step1(ray_origin, ray_dir)

    @_check_types.do
    def can_rotate(self) -> bool:
        """
        A trace has nothing to turn.

        :returns: ``False``.
        :rtype: bool
        """

        return False

    @_check_types.do
    def _arm_drag(self, x: float, z: float) -> None:
        """
        Arm the drag that fits where the trace was pressed.

        The very end of a trace takes that end with it. Elsewhere the piece under the
        pointer moves across itself.

        :param x: X coordinate of the press.
        :type x: float

        :param z: Z coordinate of the press.
        :type z: float
        """

        from ...drag_handlers.editor_schematic import electrical_trace as _drag_trace

        ptables = self.mainframe.project.ptables
        point_ids = self.db_obj.point_ids
        canvas = self.editor2d.editor

        for point_id, at_start in ((point_ids[0], True), (point_ids[-1], False)):
            px, pz = _traces.point_xz(ptables, point_id)

            if math.hypot(px - x, pz - z) <= _traces.SNAP:
                self._active_handler = _drag_trace.ElectricalTraceEnd(canvas, self.parent, at_start)
                return

        segment = _traces.nearest_on_trace(ptables, self.db_obj, x, z)[3]

        _logger.info(f'schematic trace: piece {segment} of {len(point_ids) - 1} pressed at {x:.1f}, {z:.1f}')
        self._active_handler = _drag_trace.ElectricalTraceSegment(canvas, self.parent, segment)

    @_check_types.do
    def drag_cursor(self, x: float, z: float) -> "QtCore.Qt.CursorShape | None":
        """
        The pointer for what :meth:`_arm_drag` would take hold of here: an end moves
        anywhere, a piece moves across itself.

        :param x: X of the pointer.
        :type x: float

        :param z: Z of the pointer.
        :type z: float

        :returns: The pointer, or ``None`` for the usual one.
        :rtype: :class:`~PySide6.QtCore.Qt.CursorShape` | None
        """

        if self.mainframe.get_selected() is not self.parent:
            return None

        ptables = self.mainframe.project.ptables
        point_ids = self.db_obj.point_ids

        for point_id in (point_ids[0], point_ids[-1]):
            px, pz = _traces.point_xz(ptables, point_id)

            if math.hypot(px - x, pz - z) <= _traces.SNAP:
                return QtCore.Qt.CursorShape.SizeAllCursor

        segment = _traces.nearest_on_trace(ptables, self.db_obj, x, z)[3]

        ax, az = _traces.point_xz(ptables, point_ids[segment])
        bx, bz = _traces.point_xz(ptables, point_ids[segment + 1])

        if abs(bx - ax) >= abs(bz - az):
            return QtCore.Qt.CursorShape.SizeVerCursor

        return QtCore.Qt.CursorShape.SizeHorCursor

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point | None, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: "_ObjectBase | None"
    ) -> bool:
        """
        Arm the trace's drags, and note where its menu was asked for.

        A press drags only a selected trace, so a click that selects moves nothing.

        :param last_pos: Mouse position of the previous event.
        :type last_pos: :class:`~harness_designer.geometry.point.Point` | None

        :param current_pos: Mouse position of this event.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse moved while the button was held.
        :type had_motion: bool

        :param interaction_type: Which button action happened.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the pointer.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: ``True`` when the event was used.
        :rtype: bool
        """

        if self._active_handler is None and clicked_object is self.parent:
            if (interaction_type is _interaction.MouseInteraction.LEFT_DOWN and
                    self.mainframe.get_selected() is self.parent):
                world = self.editor2d.editor.camera.screen_to_world(current_pos)
                self._arm_drag(float(world.x), float(world.z))
                return True

            if interaction_type is _interaction.MouseInteraction.RIGHT_UP and not had_motion:
                world = self.editor2d.editor.camera.screen_to_world(current_pos)
                self._menu_place = (float(world.x), float(world.z))

                # the canvas sends no menu request for the object already selected
                if self.mainframe.get_selected() is self.parent:
                    QtCore.QTimer.singleShot(0, self._show_menu)
                    return True

        return super().handle_interaction(
            last_pos, current_pos, had_motion, interaction_type, clicked_object)

    @_check_types.do
    def add_waypoint(self) -> None:
        """
        Put a waypoint where the menu was asked for.

        It stays while nothing else is edited: a later edit removes it unless it
        has become a bend or a split.
        """

        ptables = self.mainframe.project.ptables
        _, x, z, segment = _traces.nearest_on_trace(ptables, self.db_obj, *self._menu_place)
        self.db_obj.add_waypoint(segment, _traces.new_point(ptables, x, z))
        self.mainframe.project.refresh_electrical_traces(self.db_obj.housing_id)

    @_check_types.do
    def _show_menu(self) -> None:
        """
        Show the trace's menu at the pointer.
        """

        menu = self.get_context_menu()
        self.mainframe.plugin_host.extend_context_menu(menu, self.parent, _plugins.VIEW_SCHEMATIC)
        menu.exec(QtGui.QCursor.pos())

    @_check_types.do
    def get_context_menu(self) -> "ElectricalTraceMenu":
        """
        Build the right click menu.

        :returns: A new menu.
        :rtype: :class:`ElectricalTraceMenu`
        """

        return ElectricalTraceMenu(self.editor2d.editor, self)


class ElectricalTraceMenu(QtWidgets.QMenu):
    """
    Right click menu of a trace: add a waypoint and delete.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_schematic.EditorSchematicPanel", selected: ElectricalTrace):
        """
        Build the actions.

        :param canvas: The schematic editor panel.
        :type canvas: :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematicPanel`

        :param selected: The trace's view.
        :type selected: :class:`ElectricalTrace`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        self.addAction('Add Waypoint').triggered.connect(self.on_add_waypoint)
        self.addSeparator()
        self.addAction('Delete').triggered.connect(self.on_delete)

    @_check_types.do
    def on_add_waypoint(self) -> None:
        """
        Put a waypoint where the menu was asked for.
        """

        self.selected.add_waypoint()

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete the trace.
        """

        mainframe = self.selected.mainframe
        housing_id = self.selected.db_obj.housing_id

        self.selected.parent.delete()
        _traces.tidy(mainframe, housing_id)
