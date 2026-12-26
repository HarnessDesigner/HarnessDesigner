# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a connector housing and its right click menu.
"""

import numpy as np
from typing import TYPE_CHECKING, Any, Union as _Union

from PySide6 import QtWidgets
from PySide6 import QtCore

from . import base_schematic as _base_schematic
from ... import config as _config
from ... import color as _color
from ... import ocp_ops as _ocp_ops
from ... import check_types as _check_types
from ... import bounds as _bounds
from ...crash_dump import Attr, capturable
from . import resize_handles as _handles
from ...geometry import point as _point
from . import electrical_symbol as _electrical_symbol_view
from ...geometry import angle as _angle
from ...shapes import rectangle as _rectangle
from ...shapes import text as _text
from ...ui.widgets import context_menus as _context_menus
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ..objects_3d import menu_ops as _menu_ops
from ...handlers import electrical_trace_handler as _traces
from . import electrical_shape as _electrical_shape


if TYPE_CHECKING:
    from ...ui.editor_schematic import editor_schematic as _editor_schematic
    from ...gl import shaders as _shaders
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_housing as _pjt_housing
    from .. import housing as _housing
    from ... import ui as _ui


Config = _config.Config.editor_schematic

# The housing's mesh is a flat quad at y = 0 (shapes.rectangle), so its bounds
# would have no thickness -- and the pool's OBB ray test never hits a box with a
# zero-length edge. Its bounds get this much depth BELOW the drawn surface
# instead; the surface stays at y = 0 and whatever sits on the housing (a
# terminal's name, see objects_schematic/terminal.py) sits on top of it.
HOUSING_DEPTH = 0.1



@_check_types.do
def _is_180(degrees: float) -> bool:
    """
    Whether an angle is the upside down case for the corner label.

    At 180 degrees, turning the label's glyphs with the housing would render them
    upside down, so there the glyphs are drawn upright (see :meth:`Housing.render`)
    and the label's line justification flips to the other side (see
    :meth:`Housing._build_corner_label`) so it keeps reading the same way relative
    to its anchor.

    :param degrees: The housing's live ``angle2d.y`` in degrees.
    :type degrees: float

    :returns: True when the rounded angle is 180.
    :rtype: bool
    """

    return round(abs(degrees)) % 360 == 180


@capturable()
class Housing(_base_schematic.BaseSchematic):
    """
    Schematic view of a housing: its rectangle and corner label.

    It renders only the rectangle (the unit primitive of ``shapes.rectangle``,
    scaled) and its corner label (name, part number and manufacturer). Every cavity
    name, and the bracket and name of a seated terminal, are drawn by the schematic
    ``Cavity`` and ``Terminal`` objects, each individually selectable with its own
    boxes and positioned from ``PJTHousing.cavity_geometry`` (see
    ``geometry.cavity_layout.compute_housing_cavity_geometry``). This class neither
    computes nor pushes those positions: a cavity's ``position2d`` is written once
    by ``PJTHousingsTable.insert``, a seated terminal's by ``Terminal.__init__``
    the first time it is seated, and a later housing move or rotation is cascaded
    by ``PJTHousing._update_position2d`` / ``_update_angle2d`` straight into their
    bound points.

    A cavity's name is treated as fixed once its row exists: this class does not
    react to it changing (that would also reorder its natural sort stack slot, a
    complexity deliberately deferred, 2026-09-10).

    Sizing follows the font rather than a fixed constant: the per cavity slot
    height comes from the tallest glyph in the font times the terminal's maximum
    name font size plus padding, cached on ``PJTHousing.stack_geometry`` and read
    in :meth:`__init__` (and again by :meth:`refresh_size`).
    """

    _parent: "_housing.Housing" = None
    db_obj: "_pjt_housing.PJTHousing"
    _bounds_tag = _bounds.TAG_OBSTACLE

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_text_position', severity=2),
    )

    @_check_types.do
    def __init__(self, parent: "_housing.Housing",
                 db_obj: "_pjt_housing.PJTHousing"):
        """
        Build the rectangle and corner label from the database row.

        The label is placed in the housing's corner, turned with the housing, and the
        row's ``name`` is bound so the label follows a rename.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.housing.Housing`

        :param db_obj: Project database row of the housing.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_housing.PJTHousing`
        """

        self._part = db_obj.part

        # how far the right, top and bottom edges are pulled out; needed before the first bounds are computed
        self._grow = db_obj.size2d

        position = db_obj.position2d
        angle = db_obj.angle2d
        material = _materials.Generic(_color.Color(*Config.colors.housing))

        # This housing's own font-driven cavity slot height and cavity-
        # axis/text-axis extents (see the class docstring's own "Sizing"
        # paragraph) -- cached on db_obj (see PJTHousing.stack_geometry's
        # own docstring), set once here and treated as fixed after that,
        # same as db_obj.cavity_geometry.

        with parent.mainframe.editor2d.editor.context:
            vbo = _rectangle.create_vbo()
            self._text_vbo = self._build_corner_label(db_obj, angle.y)

            height = self._text_vbo.height
            width = self._text_vbo.width

            stack_geometry = db_obj.stack_geometry

            padding = stack_geometry.text_padding
            cavity_extent = stack_geometry.cavity_extent
            housing_width = stack_geometry.housing_width

            # the lower right corner, wherever the edges have been pulled to
            x = (housing_width / 2.0) + self._grow[0] - (padding * 2) - (width / 2.0)
            z = (cavity_extent / 2.0) + self._grow[2] - (padding * 2) - (height / 2.0)

            self._text_position = _point.Point(x, 0.0, z)

            self._text_position @= angle
            self._text_position += position

            self._text_scale = _point.Point(1.0, 1.0, 1.0)
            self._text_material = _materials.Generic(
                _color.Color(*Config.colors.label))

            scale = _point.Point(stack_geometry.housing_width + self._grow[0],
                                 1.0, stack_geometry.cavity_extent + self._grow[1] + self._grow[2])

            super().__init__(parent, db_obj, vbo, angle,
                             position, scale, material)

            self.db_obj.bind(self._update_name, 'name')

    @_check_types.do
    def _update_name(self, *_: tuple[Any]) -> None:
        """
        Rebuild and re-place the corner label after the name changed.

        :param _: Ignored callback arguments.
        :type _: tuple
        """

        with self.parent.mainframe.editor2d.editor.context:
            self._text_vbo = self._build_corner_label(self.db_obj, self.angle.y)

            # the new label has its own width and height
            self.refresh_size()

    @_check_types.do
    def refresh_size(self) -> None:
        """
        Size the rectangle and place the label again from the current cavity stack.

        The size is read once in :meth:`__init__`. A housing placed while its part had
        no cavities yet (a model still being downloaded, with the cavities set up
        afterwards) is made with the stack of zero cavities, a very thin rectangle.
        ``PJTHousing.update_cavities`` calls this once the cavities exist (2026-11-11).
        """

        stack_geometry = self.db_obj.stack_geometry

        cavity_extent = stack_geometry.cavity_extent
        housing_width = stack_geometry.housing_width

        # The scale is a point the view is bound to: changing it recomputes the housing's OBB / AABB. Leaving a "with"
        # block tells no one, so the second change is outside it and the boxes are redone once, with both values.
        with self._scale:
            self._scale.x = housing_width + self._grow[0]

        self._scale.z = cavity_extent + self._grow[1] + self._grow[2]

        self._place_label()
        self.editor.Refresh(False)

    @_check_types.do
    def _place_label(self) -> None:
        """
        Put the corner label in the lower right corner, as :meth:`__init__` does.
        """

        stack_geometry = self.db_obj.stack_geometry
        padding = stack_geometry.text_padding

        # housing-local, then turned with the housing, then to its position
        x = (stack_geometry.housing_width / 2.0) + self._grow[0] - (padding * 2) - (self._text_vbo.width / 2.0)
        z = (stack_geometry.cavity_extent / 2.0) + self._grow[2] - (padding * 2) - (self._text_vbo.height / 2.0)

        text_position = _point.Point(x, 0.0, z)
        text_position @= self.angle
        text_position += self._position

        self._text_position.x = text_position.x
        self._text_position.y = text_position.y
        self._text_position.z = text_position.z

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        The housing is a flat quad and is never smooth shaded.

        :returns: Always False.
        :rtype: bool
        """

        return False

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        """
        Ignore the value: a housing is always flat shaded.

        :param value: Not used.
        :type value: bool | None
        """

        pass

    @_check_types.do
    def _centre(self) -> _point.Point:
        """
        The middle of the rectangle.

        The housing's position stays the middle of its cavity stack, so that nothing
        in it moves when an edge is dragged; the rectangle is what moves off it.

        :returns: A new point, or the position itself when no edge has been pulled out.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        right, top, bottom = self._grow

        if not right and top == bottom:
            return self._position

        offset = _point.Point(right / 2.0, 0.0, (bottom - top) / 2.0)
        offset @= self._angle
        offset += self._position
        return offset

    @_check_types.do
    def centre_offset(self) -> tuple[float, float]:
        """
        How far the middle of the rectangle is from the housing's position.

        :returns: X and z.
        :rtype: tuple[float, float]
        """

        centre = self._centre()
        return float(centre.x) - float(self._position.x), float(centre.z) - float(self._position.z)

    @_check_types.do
    def _draw_position(self) -> _point.Point:
        """
        The rectangle is drawn, picked and bounded about its own middle.

        :returns: The middle of the rectangle.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._centre()

    @_check_types.do
    def _compute_obb(self) -> None:
        """
        Compute the oriented box and give it some depth.

        The mesh is a flat quad at y = 0, and the pool's OBB ray test never hits a box
        with a zero length edge, so the low face is put ``HOUSING_DEPTH`` below the high
        one. The surface stays at y = 0 and whatever sits on the housing stays on top.
        It is set from the other face, not subtracted, so it is right however often it
        runs.
        """

        if self._is_deleted:
            # the pool slot may belong to another object by now
            return

        super()._compute_obb()

        if self._obb is not None:
            # The four corners on the low-y face (0, 1, 4, 5 in the pool's
            # order) go HOUSING_DEPTH below the high-y face (2, 3, 6, 7). Set
            # from the other face, not subtracted, so it stays right however
            # often it runs.
            self._obb[[0, 1, 4, 5], 1] = self._obb[[2, 3, 6, 7], 1] - HOUSING_DEPTH

    @_check_types.do
    def _compute_aabb(self) -> None:
        """
        Compute the axis aligned box and give it ``HOUSING_DEPTH`` of thickness.
        """

        if self._is_deleted:
            # the pool slot may belong to another object by now
            return

        super()._compute_aabb()
        self._aabb[0, 1] = self._aabb[1, 1] - HOUSING_DEPTH

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Move the label and the housing's own boxes after a move.

        Nothing else is needed. ``PJTHousing._update_position2d`` is bound to the same
        ``position2d`` point, and bound first (:meth:`__init__` reads
        ``db_obj.position2d`` before the base class binds this method). It has already
        translated every cavity's ``position2d`` by the same delta in one batch write,
        and fired their callbacks, so every child is in place by the time this runs.

        :param position: The position that changed.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        delta = position - self._o_position
        self._text_position += delta

        super()._update_position(position)

        _traces.carry_move(self.mainframe, self.db_obj.db_id, float(delta.x), float(delta.z))

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
        """
        Turn the label and rebuild the boxes after a rotation.

        ``PJTHousing._update_angle2d`` already batch rotates every cavity's
        ``position2d`` (and a seated terminal's ``position2d`` and ``wire_position2d``)
        about this housing; neither has an angle of its own that follows it.

        The label is only rebuilt when the angle crosses into or out of 180 degrees,
        because its ``h_align`` is baked into the text's vertex layout and cannot be
        swapped while rendering as the angle and position can.

        :param angle: The angle that changed.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

        inverse = self._o_angle.inverse

        self._text_position -= self._position
        self._text_position @= inverse
        self._text_position @= angle
        self._text_position += self._position

        # h_align is baked into the Text's own vertex layout at
        # construction time -- unlike angle/position, render() can't
        # just swap it live -- so only rebuild when actually crossing
        # into/out of the 180 special case (see _is_180's own
        # docstring), not on every angle push.
        if _is_180(angle.y) != _is_180(self._o_angle.y):
            with self.parent.mainframe.editor2d.editor.context:
                self._text_vbo = self._build_corner_label(self.db_obj, angle.y)

        # where the turn takes the x axis; read before the base class forgets the old angle
        axis = _point.Point(1.0, 0.0, 0.0)
        axis @= inverse
        axis @= angle

        super()._update_angle(angle)

        _traces.carry_turn(self.mainframe, self.db_obj.db_id,
                           float(self._position.x), float(self._position.z),
                           round(float(axis.x)), round(float(axis.z)))

    @_check_types.do
    def _build_corner_label(self, db_obj: "_pjt_housing.PJTHousing", degrees: float) -> _text.Text:
        """
        Build the text mesh of the corner label.

        It shows the name, part number and manufacturer. It is right justified, except
        at 180 degrees where it is left justified (see :func:`_is_180`).

        :param db_obj: Project database row of the housing.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_housing.PJTHousing`

        :param degrees: The housing's angle about Y in degrees.
        :type degrees: float

        :returns: A new, center anchored text.
        :rtype: :class:`~harness_designer.shapes.text.Text`
        """

        text = f'{db_obj.name}\n{self._part.part_number}\n{self._part.manufacturer.name}'

        # RIGHT-justified normally (0/90/270, following the housing's
        # own rotation -- see render()) -- flipped to LEFT at 180, where
        # the glyph itself renders upright instead (see _is_180's own
        # docstring), so the block's own internal line-justification
        # flips to the opposite side to keep reading in the same
        # direction relative to its own anchor.
        if _is_180(degrees):
            h_align = _ocp_ops.TextAlign.LEFT
        else:
            h_align = _ocp_ops.TextAlign.RIGHT

        vbo = _text.Text(text, Config.object_sizes.housing.font_size,
                         _ocp_ops.FontStyle.ITALIC,
                         local_tilt=_text.TOP_DOWN_TILT,
                         h_align=h_align,
                         center_anchor=True)

        return vbo

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the rectangle, then the corner label.

        The label turns with the housing except at 180 degrees, where it is drawn
        upright. Cavity and terminal names are drawn by their own objects. Nothing of
        the view's own state is changed: picking reads it on another thread.

        :param shaders: The canvas's compiled shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        if not self.is_visible or self._position is None:
            return

        # DEBUG (temporary): the bounds the router sees for this housing --
        # (min_x, min_z, max_x, max_z), read from its AABB pool row, plus
        # the slot index and tag it's filed under.
        # print(f'housing {self.db_obj.db_id!r} slot={self._aabb_index} '
              # f'tag={self._aabb_manager._tags[self._aabb_index]} bounds={self.get_bounds()}')

        super().render(shaders)

        # over the rectangle, under the label and everything in the box
        _electrical_shape.render_fills(self.db_obj.db_id, shaders)

        _electrical_symbol_view.render_preview(self.db_obj.db_id, shaders)

        # Follows the housing's own rotation at 0/90/270, like the rectangle --
        # except at 180, where a full half-turn would render the glyphs
        # upside-down, so the angle is forced back to identity instead (see
        # _is_180's own docstring -- _build_corner_label already flipped this
        # same Text's own h_align to compensate).
        if self._is_selected:
            _handles.render_at(shaders, [(x, z) for _, x, z in self._handle_places()])

        angle = self._angle

        if _is_180(angle.y):
            angle = _angle.Angle()

        label = self._text_vbo

        with shaders.faces:
            self._text_material.set(shaders.faces)
            label.render(shaders.faces, self._text_position, label.render_angle(angle), self._text_scale, self.smooth)

    @_check_types.do
    def hit_test_step3(self, ray_origin: np.ndarray, ray_dir: np.ndarray) -> bool:
        """
        Test a ray against the rectangle.

        :param ray_origin: ``(3,)`` world space start of the ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: ``(3,)`` world space direction of the ray.
        :type ray_dir: :class:`numpy.ndarray`

        :returns: True when the ray hits the housing.
        :rtype: bool
        """

        self._pick_priority = 0

        # a selected housing's edges win over whatever touches them
        if self.mainframe.get_selected() is self.parent and ray_dir[1]:
            distance = -ray_origin[1] / ray_dir[1]
            x = float(ray_origin[0] + ray_dir[0] * distance)
            z = float(ray_origin[2] + ray_dir[2] * distance)

            if self.handle_at(x, z) is not None:
                self._pick_priority = 3
                return True

        return super().hit_test_step3(ray_origin, ray_dir)

    @_check_types.do
    def _axis(self) -> tuple[int, int]:
        """
        Where the housing's turn takes the x axis.

        :returns: X and z, each -1, 0 or 1.
        :rtype: tuple[int, int]
        """

        axis = _point.Point(1.0, 0.0, 0.0)
        axis @= self._angle
        return round(float(axis.x)), round(float(axis.z))

    @_check_types.do
    def to_local(self, x: float, z: float) -> tuple[float, float]:
        """
        A schematic position as seen by the unturned housing, from its position.

        :param x: X coordinate.
        :type x: float

        :param z: Z coordinate.
        :type z: float

        :returns: Local x and z.
        :rtype: tuple[float, float]
        """

        cos, sin = self._axis()
        dx, dz = x - float(self._position.x), z - float(self._position.z)
        return cos * dx + sin * dz, cos * dz - sin * dx

    @property
    @_check_types.do
    def grow(self) -> tuple[float, float, float]:
        """
        How far the right, top and bottom edges are pulled out.

        :returns: Right, top and bottom.
        :rtype: tuple[float, float, float]
        """

        return self._grow

    @_check_types.do
    def _base_half(self) -> tuple[float, float]:
        """
        Half the width and height the cavities give the housing: its smallest size.

        :returns: Half width and half height.
        :rtype: tuple[float, float]
        """

        stack_geometry = self.db_obj.stack_geometry
        return stack_geometry.housing_width / 2.0, stack_geometry.cavity_extent / 2.0

    @_check_types.do
    def _handle_places(self) -> list[tuple[int, float, float]]:
        """
        Where the handles are: the middle, which moves the housing, and the two corners
        away from the terminals, which size it.

        :returns: Handle number, x and z of each. The corners are numbered as
                  :func:`~harness_designer.objects.objects_schematic.resize_handles.corners`
                  numbers them on the unturned housing: 1 top right, 2 bottom right.
        :rtype: list[tuple[int, float, float]]
        """

        half_width, half_height = self._base_half()
        right, top, bottom = self._grow

        places = []
        for handle, lx, lz in ((_handles.MIDDLE, right / 2.0, (bottom - top) / 2.0),
                               (1, half_width + right, -(half_height + top)),
                               (2, half_width + right, half_height + bottom)):
            place = _point.Point(lx, 0.0, lz)
            place @= self._angle
            place += self._position
            places.append((handle, float(place.x), float(place.z)))

        return places

    @_check_types.do
    def handle_at(self, x: float, z: float) -> int | None:
        """
        The handle under a position; only a selected housing has handles.

        :param x: X coordinate.
        :type x: float

        :param z: Z coordinate.
        :type z: float

        :returns: The handle's number, or ``None``.
        :rtype: int | None
        """

        if self._position is None or self.mainframe.get_selected() is not self.parent:
            return None

        half = _handles.PICK / 2.0

        for handle, hx, hz in self._handle_places():
            if abs(x - hx) <= half and abs(z - hz) <= half:
                return handle

        return None

    @_check_types.do
    def content_limits(self) -> tuple[float, float, float]:
        """
        How far in each edge can be pushed without leaving something outside.

        Symbols, boxes, lines, traces and the notes lying on the housing count. They are
        kept as far from an edge as the first and last cavities are: half a cavity.

        :returns: The lowest right, top and bottom figures allowed now.
        :rtype: tuple[float, float, float]
        """

        ptables = self.mainframe.project.ptables
        housing_id = self.db_obj.db_id
        points = _traces.content_points(ptables, housing_id)

        half_width, half_height = self._base_half()
        right, top, bottom = self._grow

        for note in self.mainframe.project.notes:
            view = note.objschematic

            if view is None or note.db_obj.position2d_id is None:
                continue

            min_x, min_z, max_x, max_z = view.get_bounds()
            lx, lz = self.to_local((min_x + max_x) / 2.0, (min_z + max_z) / 2.0)

            # on this housing when its middle is
            if -half_width <= lx <= half_width + right and -half_height - top <= lz <= half_height + bottom:
                points.extend(((min_x, min_z), (max_x, max_z)))

        local = [self.to_local(x, z) for x, z in points]

        if not local:
            return 0.0, 0.0, 0.0

        pad = self.db_obj.stack_geometry.cavity_height * 0.5
        needed = (max(lx for lx, _ in local) - half_width + pad,
                  -min(lz for _, lz in local) - half_height + pad,
                  max(lz for _, lz in local) - half_height + pad)

        # what already sticks out does not push an edge further out
        return tuple(min(max(0.0, value), now) for value, now in zip(needed, self._grow))

    @_check_types.do
    def resize(self, grow: tuple[float, float, float]) -> None:
        """
        Pull the edges out to new figures. Nothing in the housing moves.

        :param grow: Right, top and bottom.
        :type grow: tuple[float, float, float]
        """

        if self._position is None or grow == self._grow:
            return

        self._grow = grow
        self.db_obj.size2d = grow

        stack_geometry = self.db_obj.stack_geometry

        # as in refresh_size: the bounds are redone by the change outside the "with" block
        with self._scale:
            self._scale.x = stack_geometry.housing_width + grow[0]

        self._scale.z = stack_geometry.cavity_extent + grow[1] + grow[2]
        self._place_label()
        self.editor.Refresh(False)

    @_check_types.do
    def move_to(self, world_x: float, world_y: float) -> None:
        """
        Move the housing to a new schematic position.

        Cavity and terminal positions follow through
        ``PJTHousing._update_position2d``.

        :param world_x: New world X.
        :type world_x: float

        :param world_y: New position along the schematic's vertical axis, which is
                        world Z.
        :type world_y: float
        """

        if self._position is None:
            return

        with self._position:
            self._position.x = world_x
            self._position.z = world_y

        # leaving the "with" block tells no one; this is what moves the contents and bounds and saves the position
        self._position._process_callbacks()  # NOQA

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame", mouse_pos: _point.Point | None = None
    ) -> _Union["_housing.Housing", None]:
        """
        Start placing a new housing from the schematic editor.

        The part is the one selected in the database editor, or one picked in a search
        dialog. A facade is created at once and an add handler armed on it, so it
        follows the cursor until a click places it. Its ``position3d`` is left unset;
        the insert fills in a placeholder point so it still renders, unpositioned, in
        the other view.

        :param mainframe: The application main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param mouse_pos: Canvas position to place the housing at immediately (from the
                          empty space context menu), or None to follow the cursor.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point` | None

        :returns: The new housing facade, or None when no part was chosen.
        :rtype: :class:`~harness_designer.objects.housing.Housing` | None
        """

        canvas = mainframe.editor2d.editor

        part_id = mainframe.editor_db.editor.housings.GetSelection()

        if part_id is None:
            from ...ui.dialogs import part_search as _part_search
            from ...ui import editor_db as _editor_db

            dlg = _part_search.SearchDialog(
                mainframe, _editor_db.HousingsPage,
                mainframe.global_db.housings_table,
                'Add Housing')

            if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                part_id = dlg.GetValue()
            else:
                part_id = None

            dlg.deleteLater()

            if part_id is None:
                return None

        from .. import housing as _housing_facade

        ptables = mainframe.project.ptables
        part = mainframe.project.gtables.housings_table[part_id]
        name = f'{part.manufacturer.name} {part.part_number}'
        position2d = ptables.pjt_points2d_table.insert(0.0, 0.0, 0.0)

        db_obj = ptables.pjt_housings_table.insert(
            part_id, name, None, position2d.db_id)

        facade = _housing_facade.Housing(mainframe, db_obj)

        from ...add_handlers.editor_schematic import housing as _add_housing
        from ...add_handlers import base as _add_base

        handler = _add_housing.Housing(canvas, facade)
        facade.objschematic._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.objschematic

        # *mouse_pos* (the empty-space context menu's own click) places it
        # right there instead of leaving it following the cursor.
        if mouse_pos is not None:
            _add_base.click_at(canvas, facade.objschematic, mouse_pos)

        return facade

    @_check_types.do
    def drag_cursor(self, x: float, z: float) -> "QtCore.Qt.CursorShape | None":
        """
        The move arrows on a selected housing's middle handle and the resize arrows on
        its corner handles.

        :param x: X of the pointer.
        :type x: float

        :param z: Z of the pointer.
        :type z: float

        :returns: The pointer, or ``None`` for the usual one.
        :rtype: :class:`~PySide6.QtCore.Qt.CursorShape` | None
        """

        handle = self.handle_at(x, z)

        if handle is None or not self.can_drag():
            return None

        if handle == _handles.MIDDLE:
            return QtCore.Qt.CursorShape.SizeAllCursor

        # which way the corner faces once the housing is turned
        outward = _point.Point(1.0, 0.0, -1.0 if handle == 1 else 1.0)
        outward @= self._angle

        return _handles.edge_cursor(float(outward.x), float(outward.z))

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point | None, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Forward events to an active add session, else do the generic handling.

        :param last_pos: Mouse position of the previous event, in canvas pixels.
        :type last_pos: :class:`~harness_designer.geometry.point.Point` | None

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

        # avoid a cycle at import time
        from ...add_handlers import base as _add_base

        # its own placement, or a symbol or trace being added inside it
        if isinstance(self._active_handler, _add_base.AddHandlerBase):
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

        if (
            self._active_handler is None and
            interaction_type is _interaction.MouseInteraction.LEFT_DOWN and
            clicked_object is self.parent and
            self.mainframe.get_selected() is self.parent and
            self.can_drag()
        ):
            world = self.editor2d.editor.camera.screen_to_world(current_pos)
            handle = self.handle_at(float(world.x), float(world.z))

            # only a handle does anything, so a click that misses moves nothing
            if handle is None:
                return False

            if handle != _handles.MIDDLE:
                from ...drag_handlers.editor_schematic import resize as _resize

                # the right edge with the top or the bottom one, never the terminals'
                edges = (True, handle == 1, handle == 2)
                self._active_handler = _resize.HousingResize(self.editor2d.editor, self.parent, edges, current_pos)
                return True

        return super().handle_interaction(
            last_pos, current_pos, had_motion, interaction_type, clicked_object)

    @_check_types.do
    def get_context_menu(self) -> "HousingMenu":
        """
        Build the right click menu of this housing.

        :returns: A new menu for this view.
        :rtype: :class:`HousingMenu`
        """

        return HousingMenu(self.editor2d.editor, self)


class HousingMenu(QtWidgets.QMenu):
    """
    Right click menu of a housing in the schematic.

    The entries for accessories and "Clone" are greyed out: the schematic cannot
    do those yet.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_schematic.EditorSchematicPanel", selected: "Housing"):
        """
        Build the menu actions and submenus.

        :param canvas: The schematic editor panel.
        :type canvas: :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematicPanel`

        :param selected: The housing's schematic view.
        :type selected: :class:`Housing`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        action = self.addAction('Add Seal')
        action.triggered.connect(self.on_add_seal)
        action.setEnabled(False)

        action = self.addAction('Add Terminal')
        action.triggered.connect(self.on_add_terminal)

        action = self.addAction('Add Symbol')
        action.triggered.connect(self.on_add_symbol)

        action = self.addAction('Add Trace')
        action.triggered.connect(self.on_add_trace)

        action = self.addAction('Add CPA Lock')
        action.triggered.connect(self.on_add_cpa_lock)
        action.setEnabled(False)

        action = self.addAction('Add TPA Lock')
        action.triggered.connect(self.on_add_tpa_lock)
        action.setEnabled(False)

        action = self.addAction('Add Cover')
        action.triggered.connect(self.on_add_cover)
        action.setEnabled(False)

        action = self.addAction('Add Boot')
        action.triggered.connect(self.on_add_boot)
        action.setEnabled(False)

        self.addSeparator()

        rotate_menu = _context_menus.Rotate2DMenu(canvas, selected)
        self.addMenu(rotate_menu)

        mirror_menu = _context_menus.Mirror2DMenu(canvas, selected)
        self.addMenu(mirror_menu)

        self.addSeparator()
        action = self.addAction('Select')
        action.triggered.connect(self.on_select)

        action = self.addAction('Clone')
        action.triggered.connect(self.on_clone)
        action.setEnabled(False)

        self.addSeparator()
        action = self.addAction('Delete')
        action.triggered.connect(self.on_delete)

        self.addSeparator()
        action = self.addAction('Properties')
        action.triggered.connect(self.on_properties)

    @_check_types.do
    def on_add_seal(self) -> None:
        """
        The "Add Seal" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_add_terminal(self) -> None:
        """
        Start adding terminals to this housing's cavities.

        The user then picks an empty cavity in the schematic to seat one (see
        ``add_handlers.editor_schematic.terminal``). The start is deferred to the event
        loop.
        """

        from . import terminal as _terminal_2d

        mainframe = self.selected.mainframe
        housing = self.selected.parent

        @_check_types.do
        def _do() -> None:
            """
            Start the terminal add session for this housing.
            """

            _terminal_2d.Terminal.start_add(mainframe, housing=housing)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_symbol(self) -> None:
        """
        Start placing a symbol in this housing's box, once the menu has closed.
        """

        from . import electrical_symbol as _electrical_symbol

        mainframe = self.selected.mainframe
        housing = self.selected.parent

        @_check_types.do
        def _do() -> None:
            """
            Start the symbol add session for this housing.
            """

            _electrical_symbol.ElectricalSymbol.start_add(mainframe, housing)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_trace(self) -> None:
        """
        Start drawing a trace in this housing's box, once the menu has closed.
        """

        from . import electrical_trace as _electrical_trace

        mainframe = self.selected.mainframe
        housing = self.selected.parent

        @_check_types.do
        def _do() -> None:
            """
            Start the trace add session for this housing.
            """

            _electrical_trace.ElectricalTrace.start_add(mainframe, housing)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_cpa_lock(self) -> None:
        """
        The "Add CPA Lock" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_add_tpa_lock(self) -> None:
        """
        The "Add TPA Lock" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_add_cover(self) -> None:
        """
        The "Add Cover" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_add_boot(self) -> None:
        """
        The "Add Boot" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_select(self) -> None:
        """
        Make this housing the active selection in all of the editors.
        """

        _menu_ops.select_object(self.selected)

    @_check_types.do
    def on_clone(self) -> None:
        """
        The "Clone" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this housing from the project.
        """

        _menu_ops.delete_object(self.selected)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Open the properties of this housing.
        """

        _menu_ops.show_properties(self.selected)
