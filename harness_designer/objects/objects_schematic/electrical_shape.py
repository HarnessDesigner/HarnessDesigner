# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a box or a plain line.

A box is a see through fill with an outline that is solid, dashed, dotted or not
drawn. The fill is drawn by the housing the box is in (:func:`render_fills`),
right after its own rectangle, so that it always blends over the housing. Both
kinds are picked by their lines only, so a box does not hide what is inside it
from the mouse.
"""

from typing import TYPE_CHECKING, Any

import math
import weakref

import numpy as np
from OpenGL import GL
from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from . import base_schematic as _base_schematic
from ...handlers import electrical_delete as _delete
from . import resize_handles as _handles
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ...database.project_db import pjt_electrical_shape as _pjt_shape
from ...handlers import electrical_trace_handler as _traces
from ... import plugins as _plugins
from ...shapes import rectangle as _rectangle
from ...shapes import triangle as _triangle
from ... import color as _color
from ... import config as _config
from ... import utils as _utils
from ... import check_types as _check_types


if TYPE_CHECKING:
    from .. import ObjectBase as _ObjectBase
    from .. import electrical_shape as _electrical_shape
    from ...ui.editor_schematic import editor_schematic as _editor_schematic
    from ...gl import shaders as _shaders


Config = _config.Config.editor_schematic

WIDTH = 1.0

# Above the housing's rectangle, under the traces and symbols; lines above the fills.
_FILL_HEIGHT = 0.2
_HEIGHT = 0.5

# How far from a line the pointer may be and still pick the shape.
_PICK = 2.5

# schematic units in one step of a line's width; widths, dashes and arrow heads are all counted
# in these, so they grow and shrink with the drawing
WIDTH_UNIT = 0.1

# an arrow head's length, and its width, in width steps: this plus twice the line's width
_ARROW = 8.0

# how far back from its tip, as a part of its length, the line stops under an arrow head
_ARROW_COVER = 0.7

# a box's corner radius, as a part of its shorter side
_CORNER = 0.02

# the least width of the shaded bands of a raised or recessed box, and which way each look is lit

# how much of its set color a housing shows once lit; measured on screen
_HOUSING_LIT = 0.55
_RELIEF_SIGN = {_pjt_shape.RELIEF_FLAT: 0.0, _pjt_shape.RELIEF_RAISED: 1.0, _pjt_shape.RELIEF_RECESSED: -1.0}

# dash and gap lengths
_PATTERNS = {
    _pjt_shape.OUTLINE_DOTTED: (1.0, 2.0),
    _pjt_shape.OUTLINE_DASHED: (5.0, 3.0),
}

OUTLINE_NAMES = (
    ('None', _pjt_shape.OUTLINE_NONE),
    ('Dotted', _pjt_shape.OUTLINE_DOTTED),
    ('Dashed', _pjt_shape.OUTLINE_DASHED),
    ('Solid', _pjt_shape.OUTLINE_SOLID)
)

# the box views of each housing, for drawing their fills
_boxes: "dict[bytes, weakref.WeakSet]" = {}


@_check_types.do
def render_fills(housing_id: bytes, shaders: "_shaders.ShaderProgram") -> None:
    """
    Draw one housing's boxes, each over the ones added before it.

    :param housing_id: The project housing's row id.
    :type housing_id: bytes

    :param shaders: The canvas's shader programs.
    :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
    """

    views = _boxes.get(housing_id)

    if not views:
        return

    # Without depth writes, boxes lying on each other all blend. The borders are drawn here
    # too, after the housing: their soft edges would otherwise hide what is drawn later.
    depth_mask = GL.glGetBooleanv(GL.GL_DEPTH_WRITEMASK)
    GL.glDepthMask(GL.GL_FALSE)

    try:
        with shaders.box:
            # in the order they were added (row ids count up with time), so a later box
            # lies over an earlier one, fill and border
            for view in sorted(views, key=lambda item: item.db_obj.db_id):
                view.render_fill(shaders)
                view.render_border(shaders)
    finally:
        GL.glDepthMask(depth_mask)


@_check_types.do
def set_ink(shaders: "_shaders.ShaderProgram", housing_id: bytes,
            color: tuple[float, float, float, float]) -> None:
    """
    Ready the ink program for something lying on one housing's boxes.

    The program must be in use.

    :param shaders: The canvas's shader programs.
    :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`

    :param housing_id: The project housing's row id.
    :type housing_id: bytes

    :param color: The color it has on a light background.
    :type color: tuple[float, float, float, float]
    """

    boxes, fills = [], []

    for view in tuple(_boxes.get(housing_id) or ()):
        if view._is_visible and view._fill:  # NOQA
            boxes.append(view._rectangle_bounds())  # NOQA
            fills.append(view._fill / 100.0)  # NOQA

    shaders.ink.set_ink(color, tuple(float(value) * _HOUSING_LIT for value in Config.colors.housing[:3]),
                        tuple(float(value) for value in Config.colors.box_fill[:3]), boxes, fills)


@_check_types.do
def dashes(length: float, outline: int) -> list[tuple[float, float]]:
    """
    The drawn parts of a side of a given length.

    :param length: Length of the side.
    :type length: float

    :param outline: Outline style.
    :type outline: int

    :returns: Where each part starts and stops, measured from the side's start.
    :rtype: list[tuple[float, float]]
    """

    pattern = _PATTERNS.get(outline)

    if pattern is None:
        return [(0.0, length)]

    dash, gap = pattern
    result = []
    start = 0.0

    while start < length:
        result.append((start, min(start + dash, length)))
        start += dash + gap

    return result


class ElectricalShape(_base_schematic.BaseSchematic):
    """
    Draws one box or line, which the mouse selects, drags and deletes.
    """

    # the Delete key removes it
    deletable = True

    _parent: "_electrical_shape.ElectricalShape" = None
    db_obj: "_pjt_shape.PJTElectricalShape"

    @_check_types.do
    def __init__(self, parent: "_electrical_shape.ElectricalShape", db_obj: "_pjt_shape.PJTElectricalShape"):
        """
        Build the view.

        :param parent: The shape object.
        :type parent: :class:`~harness_designer.objects.electrical_shape.ElectricalShape`

        :param db_obj: The shape's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_electrical_shape.PJTElectricalShape`
        """

        self.db_obj = db_obj
        self._kind = db_obj.kind
        self._outline = db_obj.outline
        self._width = db_obj.width
        self._fill = db_obj.fill
        self._arrows = db_obj.arrows
        self._relief = db_obj.relief
        self._housing_id = db_obj.housing_id
        self._ends: tuple[_point.Point, _point.Point] = (db_obj.start_position2d, db_obj.stop_position2d)

        # a line is picked ahead of what it lies on, a box's edge ahead of its housing
        if self._kind == _pjt_shape.KIND_BOX:
            self._pick_priority = 1
        else:
            self._pick_priority = 2

        with parent.mainframe.editor2d.editor.context:
            super().__init__(parent, db_obj, _rectangle.create_vbo(), _angle.Angle(), self._ends[0],
                             _point.Point(1.0, 1.0, 1.0), _materials.Generic(_color.Color(0, 0, 0, 255)))

            self._head_vbo = _triangle.create_head_vbo()

        self._ends[1].bind(self._on_point_moved)
        self._is_visible = True

        if self._kind == _pjt_shape.KIND_BOX:
            _boxes.setdefault(self._housing_id, weakref.WeakSet()).add(self)

    @_check_types.do
    def forget(self) -> None:
        """
        Stop drawing the fill; called as the shape is deleted.
        """

        views = _boxes.get(self._housing_id)

        if views is not None:
            views.discard(self)

    @property
    @_check_types.do
    def ends(self) -> tuple[tuple[float, float], tuple[float, float]]:
        """
        Where the two points are.

        :returns: x, z of the start and of the stop.
        :rtype: tuple[tuple[float, float], tuple[float, float]]
        """

        start, stop = self._ends
        return (float(start.x), float(start.z)), (float(stop.x), float(stop.z))

    @_check_types.do
    def _sides(self) -> list[tuple[float, float, float, float]]:
        """
        The straight lines of the shape.

        :returns: x1, z1, x2, z2 of the line, or of the four sides of a box.
        :rtype: list[tuple[float, float, float, float]]
        """

        (x1, z1), (x2, z2) = self.ends

        if self._kind == _pjt_shape.KIND_LINE:
            return [(x1, z1, x2, z2)]

        return [(x1, z1, x2, z1), (x2, z1, x2, z2), (x2, z2, x1, z2), (x1, z2, x1, z1)]

    @_check_types.do
    def _rectangle_bounds(self) -> tuple[float, float, float, float]:
        """
        The box between the two points.

        :returns: Lowest x, lowest z, highest x, highest z.
        :rtype: tuple[float, float, float, float]
        """

        (x1, z1), (x2, z2) = self.ends
        return min(x1, x2), min(z1, z2), max(x1, x2), max(z1, z2)

    @_check_types.do
    def handle_at(self, x: float, z: float) -> int | None:
        """
        The handle under a position; only a selected box has handles.

        :param x: X coordinate.
        :type x: float

        :param z: Z coordinate.
        :type z: float

        :returns: The handle, or ``None``.
        :rtype: int | None
        """

        if self._kind != _pjt_shape.KIND_BOX or self.mainframe.get_selected() is not self.parent:
            return None

        return _handles.at(x, z, self._rectangle_bounds())

    @_check_types.do
    def _on_point_moved(self, *_: tuple[Any], **__: dict[str, Any]) -> None:
        """
        Redo the bounds when a point moves.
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
        Lowest and highest corner of the shape.

        :returns: The two corners.
        :rtype: tuple[:class:`~harness_designer.geometry.point.Point`, :class:`~harness_designer.geometry.point.Point`]
        """

        (x1, z1), (x2, z2) = self.ends
        half = WIDTH / 2.0

        return (_point.Point(min(x1, x2) - half, _FILL_HEIGHT, min(z1, z2) - half),
                _point.Point(max(x1, x2) + half, _HEIGHT, max(z1, z2) + half))

    @_check_types.do
    def _compute_aabb(self) -> None:
        """
        Store the bounds of the shape.
        """

        if self._is_deleted:
            return

        low, high = self._bounds_corners()
        self._aabb[:] = np.array([low.as_float, high.as_float], dtype=np.float32)

    @_check_types.do
    def _compute_obb(self) -> None:
        """
        Store the box of the shape.
        """

        if self._is_deleted:
            return

        obb = _utils.compute_obb(*self._bounds_corners())

        if self._obb is None:
            self._obb = self._obb_manager.read(self._obb_index)

        self._obb[:] = obb

    @_check_types.do
    def render_fill(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw a box's fill. The box shader must be in use.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        if not self._is_visible or not self._fill:
            return

        # multiplied in, so every box stacked on another darkens it again
        red, green, blue = Config.colors.box_fill[:3]
        self._draw_box(shaders, _FILL_HEIGHT, 0.0, (0.0, 0.0, 0.0, 0.0),
                       (float(red), float(green), float(blue), self._fill / 100.0), (0.0, 0.0), multiply=True)

    @_check_types.do
    def _draw_box(self, shaders: "_shaders.ShaderProgram", height: float, width: float,
                  border_color: tuple[float, float, float, float],
                  fill_color: tuple[float, float, float, float], dash: tuple[float, float],
                  relief: float = 0.0, bevel: float = 0.0, multiply: bool = False) -> None:
        """
        Hand a box to its shader, which must be in use.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`

        :param height: Which level it is drawn at.
        :type height: float

        :param width: Width of the border.
        :type width: float

        :param border_color: Red, green, blue and alpha.
        :type border_color: tuple[float, float, float, float]

        :param fill_color: Red, green, blue and alpha.
        :type fill_color: tuple[float, float, float, float]

        :param dash: Dash and gap lengths; (0, 0) is a solid line.
        :type dash: tuple[float, float]

        :param relief: 1 raised, -1 recessed, 0 flat.
        :type relief: float

        :param bevel: Width of each shaded band beside the border.
        :type bevel: float

        :param multiply: Multiply the fill into what is under the box.
        :type multiply: bool
        """

        min_x, min_z, max_x, max_z = self._rectangle_bounds()
        shaders.box.draw(((min_x + max_x) / 2.0, height, (min_z + max_z) / 2.0),
                         (max_x - min_x, max_z - min_z), 0.0, width, _CORNER,
                         border_color, fill_color, dash, relief, bevel, multiply)

    @_check_types.do
    def render_border(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw a box's border. The box shader must be in use.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        if not self._is_visible:
            return

        outline = self._outline
        selected = self.mainframe.get_selected() is self.parent

        color = (0.0, 0.0, 0.0, 1.0)

        if outline == _pjt_shape.OUTLINE_NONE:
            # an outline that is not drawn still has to show that it is selected
            if selected:
                outline = _pjt_shape.OUTLINE_SOLID
            elif self._relief == _pjt_shape.RELIEF_FLAT:
                return
            else:
                # no border, only the shading
                color = (0.0, 0.0, 0.0, 0.0)

        if selected:
            color = tuple(float(value) for value in self._selected_color.rgba_scalar)

        width = self._width * WIDTH_UNIT
        self._draw_box(shaders, _HEIGHT, width, color, (0.0, 0.0, 0.0, 0.0), _PATTERNS.get(outline, (0.0, 0.0)),
                       _RELIEF_SIGN[self._relief], width)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the line, or a selected box's handles; a box itself is drawn by its housing
        (:func:`render_fills`).

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        if not self._is_visible:
            return

        self._aabb_manager.mark_visible(self._aabb_index)
        self._obb_manager.mark_visible(self._obb_index)

        selected = self.mainframe.get_selected() is self.parent

        if self._kind == _pjt_shape.KIND_BOX:
            if selected:
                _handles.render(shaders, self._rectangle_bounds())

            return

        outline = self._outline

        if outline == _pjt_shape.OUTLINE_NONE:
            # an outline that is not drawn still has to show that it is selected
            if not selected:
                return

            outline = _pjt_shape.OUTLINE_SOLID

        width = self._width * WIDTH_UNIT
        arrows = self._arrows

        color = (0.0, 0.0, 0.0, 1.0)

        if selected:
            color = (*(float(value) for value in self._selected_color.rgba_scalar[:3]), 1.0)

        with shaders.ink:
            set_ink(shaders, self._housing_id, color)

            for x1, z1, x2, z2 in self._sides():
                length = math.hypot(x2 - x1, z2 - z1)

                if not length:
                    continue

                ux, uz = (x2 - x1) / length, (z2 - z1) / length
                # turning about Y takes +x toward -z
                angle = _angle.Angle.from_euler(0.0, math.degrees(math.atan2(-uz, ux)), 0.0)

                # where the drawn line starts and ends, pulled back under any arrow head
                first, last = 0.0, length
                head = min((_ARROW + 2.0 * self._width) * WIDTH_UNIT, length / 2.0)

                if arrows & _pjt_shape.ARROW_START:
                    first = head * _ARROW_COVER
                    self._head_vbo.render(
                        shaders.ink, _point.Point(x1, _HEIGHT, z1),
                        _angle.Angle.from_euler(0.0, math.degrees(math.atan2(uz, -ux)), 0.0),
                        _point.Point(head, 1.0, head), False)

                if arrows & _pjt_shape.ARROW_END:
                    last = length - head * _ARROW_COVER
                    self._head_vbo.render(shaders.ink, _point.Point(x2, _HEIGHT, z2), angle,
                                          _point.Point(head, 1.0, head), False)

                for start, stop in dashes(last - first, outline):
                    start += first
                    stop += first

                    # half a width past an end with no head squares off the corners of a solid box
                    if outline == _pjt_shape.OUTLINE_SOLID:
                        if not arrows & _pjt_shape.ARROW_START:
                            start -= width / 2.0
                        if not arrows & _pjt_shape.ARROW_END:
                            stop += width / 2.0

                    middle = (start + stop) / 2.0

                    self._vbo.render(shaders.ink, _point.Point(x1 + ux * middle, _HEIGHT, z1 + uz * middle),
                                     angle, _point.Point(stop - start, 1.0, width), False)

    @_check_types.do
    def hit_test_step1(self, ray_origin: np.ndarray, ray_direction: np.ndarray) -> bool:
        """
        Whether the ray passes close to one of the shape's lines.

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

        # a selected box's handles win over whatever else is there
        if self.handle_at(x, z) is not None:
            self._pick_priority = 3
            return True

        if self._kind == _pjt_shape.KIND_BOX:
            self._pick_priority = 1

        for x1, z1, x2, z2 in self._sides():
            dx, dz = x2 - x1, z2 - z1
            squared = dx * dx + dz * dz
            along = 0.0

            if squared:
                along = min(max(((x - x1) * dx + (z - z1) * dz) / squared, 0.0), 1.0)

            if math.hypot(x1 + dx * along - x, z1 + dz * along - z) <= _PICK:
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
        A box or line is not turned on its own.

        :returns: ``False``.
        :rtype: bool
        """

        return False

    @_check_types.do
    def drag_cursor(self, x: float, z: float) -> "QtCore.Qt.CursorShape | None":
        """
        On a selected box, the arrows of the handle under the pointer; on a selected
        line, the move arrows.

        :param x: X of the pointer.
        :type x: float

        :param z: Z of the pointer.
        :type z: float

        :returns: The pointer, or ``None`` for the usual one.
        :rtype: :class:`~PySide6.QtCore.Qt.CursorShape` | None
        """

        handle = self.handle_at(x, z)

        if self.mainframe.get_selected() is not self.parent or (handle is None and self._kind == _pjt_shape.KIND_BOX):
            return None

        return _handles.cursor(handle)

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point | None, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: "_ObjectBase | None"
    ) -> bool:
        """
        Drag the shape from a press on one of its lines, and open its menu.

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
            if interaction_type is _interaction.MouseInteraction.LEFT_DOWN:
                from ...drag_handlers.editor_schematic import electrical_shape as _drag_shape

                from ...drag_handlers.editor_schematic import resize as _resize

                world = self.editor2d.editor.camera.screen_to_world(current_pos)
                handle = self.handle_at(float(world.x), float(world.z))

                # a box moves and sizes by its handles only, so a click that misses moves nothing
                if handle is None and self._kind == _pjt_shape.KIND_BOX:
                    return False

                # nor does the click that selects a line
                if self.mainframe.get_selected() is not self.parent:
                    return False

                if handle is None or handle == _handles.MIDDLE:
                    self._active_handler = _drag_shape.ElectricalShape(self.editor2d.editor, self.parent, current_pos)
                else:
                    self._active_handler = _resize.BoxResize(self.editor2d.editor, self.parent, handle)

                return True

            # the canvas sends no menu request for the object already selected
            if (interaction_type is _interaction.MouseInteraction.RIGHT_UP and not had_motion and
                    self.mainframe.get_selected() is self.parent):
                QtCore.QTimer.singleShot(0, self._show_menu)
                return True

        return super().handle_interaction(last_pos, current_pos, had_motion, interaction_type, clicked_object)

    @_check_types.do
    def set_outline(self, outline: int) -> None:
        """
        Change a box's outline style.

        :param outline: One of the ``OUTLINE_*`` styles.
        :type outline: int
        """

        self.db_obj.outline = outline
        self._outline = outline
        self.editor2d.editor.Refresh(False)

    @_check_types.do
    def _show_menu(self) -> None:
        """
        Show the menu at the pointer.
        """

        menu = self.get_context_menu()
        self.mainframe.plugin_host.extend_context_menu(menu, self.parent, _plugins.VIEW_SCHEMATIC)
        menu.exec(QtGui.QCursor.pos())

    @_check_types.do
    def get_context_menu(self) -> "ElectricalShapeMenu":
        """
        Build the right click menu.

        :returns: A new menu.
        :rtype: :class:`ElectricalShapeMenu`
        """

        return ElectricalShapeMenu(self.editor2d.editor, self)


class ElectricalShapeMenu(QtWidgets.QMenu):
    """
    Right click menu: a box's outline style, and delete.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_schematic.EditorSchematicPanel", selected: ElectricalShape):
        """
        Build the actions.

        :param canvas: The schematic editor panel.
        :type canvas: :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematicPanel`

        :param selected: The shape's view.
        :type selected: :class:`ElectricalShape`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        if selected.db_obj.kind == _pjt_shape.KIND_BOX:
            styles = self.addMenu('Outline')

            for name, outline in OUTLINE_NAMES:
                action = styles.addAction(name)
                action.setCheckable(True)
                action.setChecked(selected.db_obj.outline == outline)
                action.triggered.connect(lambda _=False, o=outline: selected.set_outline(o))

            self.addSeparator()

        self.addAction('Delete').triggered.connect(self.on_delete)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete the box or line.
        """

        _delete.remove(self.selected)
