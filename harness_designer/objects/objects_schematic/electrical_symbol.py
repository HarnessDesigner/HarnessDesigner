# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a placed electrical symbol.

A symbol's triangles are uploaded the first time one of that kind is drawn, and
every later symbol of the kind uses the same vertex buffer.
"""

from typing import TYPE_CHECKING

import math
import numpy as np
from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from . import base_schematic as _base_schematic
from . import resize_handles as _handles
from . import electrical_shape as _shape_view
from ...geometry import angle as _angle
from ...geometry import point as _point
from ...database.project_db import pjt_electrical_symbol as _pjt_symbol
from ...gl import materials as _materials
from ...gl import vbo as _vbo_handler
from ...gl.canvas_base import interaction as _interaction
from ...handlers import electrical_trace_handler as _traces
from ...handlers import electrical_box_handler as _box_rules
from ... import plugins as _plugins
from ...shapes import symbols as _symbols
from ... import color as _color
from ... import utils as _utils
from ... import logger as _logger
from ... import check_types as _check_types


if TYPE_CHECKING:
    from .. import ObjectBase as _ObjectBase
    from .. import electrical_symbol as _electrical_symbol
    from ...database import project_db as _project_db
    from .. import housing as _housing
    from ... import ui as _ui
    from ...ui.editor_schematic import editor_schematic as _editor_schematic
    from ...database.project_db import pjt_electrical_symbol as _pjt_electrical_symbol
    from ...gl import shaders as _shaders


# Height the symbol is drawn at, above the housing's rectangle and the traces.
_HEIGHT = 1.1

# Thickness given to the flat symbol's box, which the mouse cannot hit without one.
_DEPTH = 1.0

# the lines of a resized symbol are rebuilt in steps of this much size, so a drag makes few buffers
_SIZE_STEP = 1.04

# (symbol guid, size step) -> its vertex buffer
_vbos: dict[tuple[str, int], _vbo_handler.PooledVBOHandler] = {}


@_check_types.do
def pack_mesh(mesh: np.ndarray) -> tuple[np.ndarray, int, np.ndarray]:
    """
    Turn flat symbol triangles into vertex buffer data.

    :param mesh: ``(N, 2)`` vertices as x, z; three per triangle.
    :type mesh: :class:`numpy.ndarray`

    :returns: The packed data, the vertex count and the ``(2, 3)`` bounds.
    :rtype: tuple[:class:`numpy.ndarray`, int, :class:`numpy.ndarray`]
    """

    vertices = np.zeros((len(mesh), 3), dtype=np.float32)
    vertices[:, 0] = mesh[:, 0]
    vertices[:, 1] = _HEIGHT
    vertices[:, 2] = mesh[:, 1]

    # reversed winding, so the faces point up at the camera
    faces = np.arange(len(mesh), dtype=np.int32).reshape(-1, 3)[:, [0, 2, 1]]

    packed, count = _utils.compute_normals(vertices, faces)
    aabb = np.array([vertices.min(axis=0), vertices.max(axis=0)], dtype=np.float32)

    return packed, count, aabb


@_check_types.do
def get_vbo(guid: str, is_user: bool,
            scale: float = _pjt_symbol.DEFAULT_SCALE) -> _vbo_handler.PooledVBOHandler:
    """
    The vertex buffer of one kind of symbol at one size, created on first use.

    Lines keep the width they have at the size a symbol is placed at, so a
    resized symbol has a mesh of its own. A GL context must be current.

    :param guid: The symbol's identifier.
    :type guid: str

    :param is_user: Whether the user added the symbol.
    :type is_user: bool

    :param scale: The size the symbol is drawn at.
    :type scale: float

    :returns: The shared buffer.
    :rtype: :class:`~harness_designer.gl.vbo.PooledVBOHandler`
    """

    step = round(math.log(scale / _pjt_symbol.DEFAULT_SCALE) / math.log(_SIZE_STEP))
    vbo = _vbos.get((guid, step))

    if vbo is None:
        # the mesh is scaled when drawn, so its lines are built thinner by as much
        packed, count, aabb = pack_mesh(_symbols.mesh_at(guid, is_user, _SIZE_STEP ** -step))
        obb = _utils.compute_obb(_point.Point(*[float(v) for v in aabb[0]]),
                                 _point.Point(*[float(v) for v in aabb[1]]))

        vbo = _vbo_handler.PooledVBOHandler(
            f'electrical_symbol:{guid}:{step}', packed, count, aabb=aabb, obb=obb,
            arena_kind=_vbo_handler.VBO_TYPE_PRIMITIVE)
        _vbos[(guid, step)] = vbo

    return vbo


# the symbol following the pointer before it is placed: housing id, vertex buffer, centre
_preview: "tuple[bytes, _vbo_handler.PooledVBOHandler, _point.Point] | None" = None


@_check_types.do
def inside(box: tuple[float, float, float, float], half_x: float, half_z: float,
           x: float, z: float) -> tuple[float, float]:
    """
    Where a symbol's centre goes so that the symbol stays in a box.

    A symbol bigger than the box sits in the middle of it.

    :param box: Lowest x, lowest z, highest x, highest z.
    :type box: tuple[float, float, float, float]

    :param half_x: Half the symbol's width.
    :type half_x: float

    :param half_z: Half the symbol's height.
    :type half_z: float

    :param x: X wanted.
    :type x: float

    :param z: Z wanted.
    :type z: float

    :returns: X and z.
    :rtype: tuple[float, float]
    """

    if 2.0 * half_x > box[2] - box[0]:
        x = (box[0] + box[2]) / 2.0
    else:
        x = min(max(x, box[0] + half_x), box[2] - half_x)

    if 2.0 * half_z > box[3] - box[1]:
        z = (box[1] + box[3]) / 2.0
    else:
        z = min(max(z, box[1] + half_z), box[3] - half_z)

    return x, z


@_check_types.do
def off_borders(ptables: "_project_db.PJTTables", housing_id: bytes, half_x: float, half_z: float,
                x: float, z: float) -> tuple[float, float]:
    """
    Move a symbol's middle off any box border it would lie across.

    :param ptables: The project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.PJTTables`

    :param housing_id: The project housing's row id.
    :type housing_id: bytes

    :param half_x: Half the symbol's width.
    :type half_x: float

    :param half_z: Half the symbol's height.
    :type half_z: float

    :param x: X wanted.
    :type x: float

    :param z: Z wanted.
    :type z: float

    :returns: The nearest x and z clear of every border, or those given when there is none.
    :rtype: tuple[float, float]
    """

    boxes = [(rectangle, clearance) for _, rectangle, clearance in _box_rules.boxes_of(ptables, housing_id)]
    place = _box_rules.nearest_clear(x, z, half_x, half_z, _traces.housing_box(ptables, housing_id), boxes)

    if place is None:
        return x, z

    return place


@_check_types.do
def show_preview(mainframe: "_ui.MainFrame", housing_id: bytes, part_id: bytes, x: float, z: float) -> None:
    """
    Draw a symbol where a click at a position would put it.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param housing_id: The project housing's row id.
    :type housing_id: bytes

    :param part_id: Row id of the symbol.
    :type part_id: bytes

    :param x: X of the pointer.
    :type x: float

    :param z: Z of the pointer.
    :type z: float
    """

    global _preview

    part = mainframe.global_db.electrical_symbols_table[part_id]

    with mainframe.editor2d.editor.context:
        vbo = get_vbo(part.guid, bool(part.is_user))

    low, high = vbo.local_aabb
    scale = _pjt_symbol.DEFAULT_SCALE
    # the pointer holds the middle of what is drawn, which is not always the drawing's origin
    off_x = float(low[0] + high[0]) * scale / 2.0
    off_z = float(low[2] + high[2]) * scale / 2.0
    x, z = inside(_traces.housing_box(mainframe.project.ptables, housing_id),
                  float(high[0] - low[0]) * scale / 2.0, float(high[2] - low[2]) * scale / 2.0, x, z)
    x, z = off_borders(mainframe.project.ptables, housing_id, float(high[0] - low[0]) * scale / 2.0,
                       float(high[2] - low[2]) * scale / 2.0, x, z)

    _preview = (housing_id, vbo, _point.Point(x - off_x, 0.0, z - off_z))
    mainframe.editor2d.editor.Refresh(False)


@_check_types.do
def clear_preview(mainframe: "_ui.MainFrame") -> None:
    """
    Stop drawing the symbol that follows the pointer.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
    """

    global _preview

    if _preview is None:
        return

    _preview = None
    mainframe.editor2d.editor.Refresh(False)


@_check_types.do
def render_preview(housing_id: bytes, shaders: "_shaders.ShaderProgram") -> None:
    """
    Draw the symbol following the pointer, if it is over this housing.

    :param housing_id: The project housing's row id.
    :type housing_id: bytes

    :param shaders: The canvas's shader programs.
    :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
    """

    # read once: the pointer is followed on another thread
    preview = _preview

    if preview is None or preview[0] != housing_id:
        return

    scale = _pjt_symbol.DEFAULT_SCALE

    with shaders.ink:
        _shape_view.set_ink(shaders, housing_id, (0.43, 0.43, 0.43, 1.0))
        preview[1].render(shaders.ink, preview[2], _angle.Angle(), _point.Point(scale, 1.0, scale), False)


class ElectricalSymbol(_base_schematic.BaseSchematic):
    """
    Draws one placed symbol, which the mouse selects, drags, turns and deletes.
    """

    _parent: "_electrical_symbol.ElectricalSymbol" = None
    db_obj: "_pjt_electrical_symbol.PJTElectricalSymbol"

    # picked ahead of the housing it sits in, behind a trace
    _pick_priority: int = 1

    @_check_types.do
    def __init__(self, parent: "_electrical_symbol.ElectricalSymbol",
                 db_obj: "_pjt_electrical_symbol.PJTElectricalSymbol"):
        """
        Build the view.

        A symbol whose shape cannot be loaded is logged and left undrawn.

        :param parent: The symbol object.
        :type parent: :class:`~harness_designer.objects.electrical_symbol.ElectricalSymbol`

        :param db_obj: The symbol's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_electrical_symbol.PJTElectricalSymbol`
        """

        self.db_obj = db_obj

        with parent.mainframe.editor2d.editor.context:
            try:
                part = db_obj.part
                self._shape = (part.guid, bool(part.is_user))
                vbo = get_vbo(*self._shape, db_obj.scale)
            except Exception as err:  # NOQA
                _logger.traceback(err, f'unable to load the symbol of {db_obj.db_id}')
                super().__init__(parent, db_obj, None, None, None, None, None)
                return

            material = _materials.Generic(_color.Color(0, 0, 0, 255))

            scale = db_obj.scale

            super().__init__(parent, db_obj, vbo, db_obj.angle2d, db_obj.position2d,
                             _point.Point(scale, 1.0, scale), material)

        self._is_visible = True

    @classmethod
    @_check_types.do
    def start_add(cls, mainframe: "_ui.MainFrame", housing: "_housing.Housing") -> None:
        """
        Ask for a symbol and start placing it in a housing's box.

        :param mainframe: The main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param housing: The housing object.
        :type housing: :class:`~harness_designer.objects.housing.Housing`
        """

        from ...ui.dialogs import electrical_symbol_picker as _picker
        from ...add_handlers.editor_schematic import electrical_symbol as _add_symbol
        from .. import electrical_symbol as _facade

        dlg = _picker.ElectricalSymbolDialog(mainframe)
        part_id = None

        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            part_id = dlg.GetValue()

        dlg.deleteLater()

        if part_id is None:
            return

        ptables = mainframe.project.ptables
        min_x, min_z, max_x, max_z = housing.objschematic.get_bounds()
        point_id = _traces.new_point(ptables, (min_x + max_x) / 2.0, (min_z + max_z) / 2.0)
        db_obj = ptables.pjt_electrical_symbols_table.insert(part_id, housing.db_obj.db_id, point_id)

        symbol = _facade.ElectricalSymbol(mainframe, db_obj)
        mainframe.project.add_electrical_symbol(symbol)

        canvas = mainframe.editor2d.editor
        housing.objschematic._active_handler = _add_symbol.ElectricalSymbol(canvas, symbol)  # NOQA
        canvas.active_handler_obj = housing.objschematic

    @classmethod
    @_check_types.do
    def add_at(cls, mainframe: "_ui.MainFrame", housing: "_housing.Housing", part_id: bytes,
               x: float, z: float) -> None:
        """
        Put a symbol in a housing's box at a position.

        :param mainframe: The main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param housing: The housing object.
        :type housing: :class:`~harness_designer.objects.housing.Housing`

        :param part_id: Row id of the symbol.
        :type part_id: bytes

        :param x: X coordinate.
        :type x: float

        :param z: Z coordinate.
        :type z: float
        """

        from .. import electrical_symbol as _facade

        ptables = mainframe.project.ptables
        point_id = _traces.new_point(ptables, x, z)
        db_obj = ptables.pjt_electrical_symbols_table.insert(part_id, housing.db_obj.db_id, point_id)

        symbol = _facade.ElectricalSymbol(mainframe, db_obj)
        mainframe.project.add_electrical_symbol(symbol)
        # also keeps it inside the box
        symbol.objschematic.centre_at(x, z)

    @_check_types.do
    def _compute_obb(self) -> None:
        """
        Compute the oriented box and give it some depth.
        """

        if self._is_deleted:
            return

        super()._compute_obb()

        if self._obb is not None:
            self._obb[[0, 1, 4, 5], 1] = self._obb[[2, 3, 6, 7], 1] - _DEPTH

    @_check_types.do
    def _compute_aabb(self) -> None:
        """
        Compute the axis aligned box and give it some depth.
        """

        if self._is_deleted:
            return

        super()._compute_aabb()
        self._aabb[0, 1] = self._aabb[1, 1] - _DEPTH

    @_check_types.do
    def _update_scale(self, scale: _point.Point) -> None:
        """
        Swap in the mesh for the new size before the bounds are redone.

        :param scale: The new scale.
        :type scale: :class:`~harness_designer.geometry.point.Point`
        """

        try:
            with self.editor2d.editor.context:
                self._vbo = get_vbo(*self._shape, float(scale.x))
        except Exception as err:  # NOQA -- the old mesh still draws, only its lines scale
            _logger.traceback(err, f'unable to rebuild the symbol of {self.db_obj.db_id}')

        super()._update_scale(scale)

    @_check_types.do
    def resize(self, scale: float, x: float, z: float) -> None:
        """
        Size the symbol and put its centre at a position. Pins and traces follow.

        :param scale: 1.0 is the size it is placed at.
        :type scale: float

        :param x: X coordinate.
        :type x: float

        :param z: Z coordinate.
        :type z: float
        """

        if self._position is None:
            return

        ptables = self.mainframe.project.ptables
        housing_id = self.db_obj.housing_id

        # leaving a "with" block tells no one, so the second change is outside it: the bounds are redone once
        with self._scale:
            self._scale.x = scale

        self._scale.z = scale

        self.db_obj.scale = scale
        _traces.move_point(ptables, self.db_obj.position2d_id, x, z)
        _traces.square_off_housing(ptables, housing_id)
        self.mainframe.project.refresh_electrical_traces(housing_id)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the symbol, with its handles while it is selected.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        if not self.is_visible or self._vbo is None:
            return

        if self._vbo.is_dirty:
            self._compute_aabb()
            self._compute_obb()

        self._aabb_manager.mark_visible(self._aabb_index)
        self._obb_manager.mark_visible(self._obb_index)

        color = (0.0, 0.0, 0.0, 1.0)

        if self._is_selected:
            color = (*(float(value) for value in self._selected_color.rgba_scalar[:3]), 1.0)

        with shaders.ink:
            _shape_view.set_ink(shaders, self.db_obj.housing_id, color)
            self._render_geometry(shaders.ink)

        if self._position is not None and self.mainframe.get_selected() is self.parent:
            _handles.render(shaders, self.get_bounds())

    @_check_types.do
    def hit_test_step3(self, ray_origin: np.ndarray, ray_dir: np.ndarray) -> bool:
        """
        A symbol is picked by its box: its lines are too thin to aim at.

        :param ray_origin: Start of the mouse ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: Direction of the mouse ray.
        :type ray_dir: :class:`numpy.ndarray`

        :returns: ``True``.
        :rtype: bool
        """

        # a selected symbol's handles win over whatever else is there
        self._pick_priority = 1

        if ray_dir[1]:
            distance = (_HEIGHT - ray_origin[1]) / ray_dir[1]
            x = float(ray_origin[0] + ray_dir[0] * distance)
            z = float(ray_origin[2] + ray_dir[2] * distance)

            if self.handle_at(x, z) is not None:
                self._pick_priority = 3

        return True

    @_check_types.do
    def handle_at(self, x: float, z: float) -> int | None:
        """
        The handle under a position; only a selected symbol has handles.

        :param x: X coordinate.
        :type x: float

        :param z: Z coordinate.
        :type z: float

        :returns: The handle, or ``None``.
        :rtype: int | None
        """

        if self._position is None or self.mainframe.get_selected() is not self.parent:
            return None

        return _handles.at(x, z, self.get_bounds())

    @_check_types.do
    def can_rotate(self) -> bool:
        """
        Symbols turn from their menu, in quarter turns, not with the rotation ring.

        :returns: ``False``.
        :rtype: bool
        """

        return False

    @_check_types.do
    def place_at(self, x: float, z: float) -> None:
        """
        Put the symbol's centre at a position, keeping it inside its housing.

        The traces joined to its pins follow.

        :param x: X coordinate.
        :type x: float

        :param z: Z coordinate.
        :type z: float
        """

        # a symbol whose shape could not be loaded is not on screen
        if self._position is None:
            return

        ptables = self.mainframe.project.ptables
        housing_id = self.db_obj.housing_id
        box = _traces.housing_box(ptables, housing_id)
        min_x, min_z, max_x, max_z = self.get_bounds()
        half_x = (max_x - min_x) / 2.0
        half_z = (max_z - min_z) / 2.0

        # what has to stay inside is the drawing, whose middle can be off the symbol's position
        off_x = (min_x + max_x) / 2.0 - float(self._position.x)
        off_z = (min_z + max_z) / 2.0 - float(self._position.z)
        x, z = inside(box, half_x, half_z, x + off_x, z + off_z)
        x, z = off_borders(ptables, housing_id, half_x, half_z, x, z)
        x, z = x - off_x, z - off_z

        _traces.move_point(ptables, self.db_obj.position2d_id, x, z)
        _traces.square_off_housing(ptables, housing_id)
        self.mainframe.project.refresh_electrical_traces(housing_id)

    @_check_types.do
    def centre_at(self, x: float, z: float) -> None:
        """
        Put the middle of what is drawn at a position, keeping it inside its housing.

        :param x: X coordinate.
        :type x: float

        :param z: Z coordinate.
        :type z: float
        """

        if self._position is None:
            return

        min_x, min_z, max_x, max_z = self.get_bounds()
        self.place_at(x - ((min_x + max_x) / 2.0 - float(self._position.x)),
                      z - ((min_z + max_z) / 2.0 - float(self._position.z)))

    @_check_types.do
    def turn(self, degrees: float) -> None:
        """
        Turn the symbol and its pins.

        :param degrees: A multiple of 90.
        :type degrees: float
        """

        angle = self.db_obj.angle2d
        y = angle.y + degrees

        if y > 180.0:
            y -= 360.0
        elif y < -180.0:
            y += 360.0

        angle.y = y

        # turned, it may reach past the box
        position = self.db_obj.position2d
        self.place_at(float(position.x), float(position.z))
        _traces.tidy(self.mainframe, self.db_obj.housing_id)

    @_check_types.do
    def drag_cursor(self, x: float, z: float) -> "QtCore.Qt.CursorShape | None":
        """
        The resize arrows on a corner handle and the move arrows on the middle one.

        :param x: X of the pointer.
        :type x: float

        :param z: Z of the pointer.
        :type z: float

        :returns: The pointer, or ``None`` for the usual one.
        :rtype: :class:`~PySide6.QtCore.Qt.CursorShape` | None
        """

        handle = self.handle_at(x, z)

        if handle is None:
            return None

        return _handles.cursor(handle)

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point | None, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: "_ObjectBase | None"
    ) -> bool:
        """
        Arm the symbol's drag, and show its menu when it is already selected.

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

        selected = clicked_object is self.parent and self.mainframe.get_selected() is self.parent

        if self._active_handler is None and selected:
            if interaction_type is _interaction.MouseInteraction.LEFT_DOWN:
                from ...drag_handlers.editor_schematic import electrical_symbol as _drag_symbol
                from ...drag_handlers.editor_schematic import resize as _resize

                world = self.editor2d.editor.camera.screen_to_world(current_pos)
                handle = _handles.at(float(world.x), float(world.z), self.get_bounds())

                # only a handle does anything, so a click that misses moves nothing
                if handle is None:
                    return False

                if handle == _handles.MIDDLE:
                    self._active_handler = _drag_symbol.ElectricalSymbol(self.editor2d.editor, self.parent, current_pos)
                else:
                    self._active_handler = _resize.SymbolResize(self.editor2d.editor, self.parent, handle)

                return True

            # the canvas sends no menu request for the object already selected
            if interaction_type is _interaction.MouseInteraction.RIGHT_UP and not had_motion:
                QtCore.QTimer.singleShot(0, self._show_menu)
                return True

        return super().handle_interaction(
            last_pos, current_pos, had_motion, interaction_type, clicked_object)

    @_check_types.do
    def _show_menu(self) -> None:
        """
        Show the symbol's menu at the pointer.
        """

        menu = self.get_context_menu()
        self.mainframe.plugin_host.extend_context_menu(menu, self.parent, _plugins.VIEW_SCHEMATIC)
        menu.exec(QtGui.QCursor.pos())

    @_check_types.do
    def get_context_menu(self) -> "ElectricalSymbolMenu":
        """
        Build the right click menu.

        :returns: A new menu.
        :rtype: :class:`ElectricalSymbolMenu`
        """

        return ElectricalSymbolMenu(self.editor2d.editor, self)


class ElectricalSymbolMenu(QtWidgets.QMenu):
    """
    Right click menu of a symbol: turn and delete.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_schematic.EditorSchematicPanel", selected: ElectricalSymbol):
        """
        Build the actions.

        :param canvas: The schematic editor panel.
        :type canvas: :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematicPanel`

        :param selected: The symbol's view.
        :type selected: :class:`ElectricalSymbol`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        rotate = self.addMenu('Rotate')
        rotate.addAction('Clockwise 90\u00b0').triggered.connect(self.on_pos_90)
        rotate.addAction('Counter Clockwise 90\u00b0').triggered.connect(self.on_neg_90)
        rotate.addSeparator()
        rotate.addAction('Rotate 180\u00b0').triggered.connect(self.on_pos_180)

        self.addSeparator()
        self.addAction('Delete').triggered.connect(self.on_delete)

    @_check_types.do
    def on_pos_90(self) -> None:
        """
        Turn 90 degrees clockwise.
        """

        self.selected.turn(90.0)

    @_check_types.do
    def on_neg_90(self) -> None:
        """
        Turn 90 degrees counter clockwise.
        """

        self.selected.turn(-90.0)

    @_check_types.do
    def on_pos_180(self) -> None:
        """
        Turn half way round.
        """

        self.selected.turn(180.0)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete the symbol. Traces that were on its pins stay where they are.
        """

        mainframe = self.selected.mainframe
        housing_id = self.selected.db_obj.housing_id

        self.selected.parent.delete()
        _traces.tidy(mainframe, housing_id)
