# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a connector housing and its right click menu.
"""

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
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...shapes import rectangle as _rectangle
from ...shapes import text as _text
from ...ui.widgets import context_menus as _context_menus
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ..objects_3d import menu_ops as _menu_ops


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

            x = (housing_width / 2.0) - (padding * 2) - (width / 2.0)
            z = (cavity_extent / 2.0) - (padding * 2) - (height / 2.0)

            self._text_position = _point.Point(x, 0.0, z)

            self._text_position @= angle
            self._text_position += position

            self._text_scale = _point.Point(1.0, 1.0, 1.0)
            self._text_material = _materials.Generic(
                _color.Color(*Config.colors.label))

            scale = _point.Point(stack_geometry.housing_width,
                                 1.0, stack_geometry.cavity_extent)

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

        padding = stack_geometry.text_padding
        cavity_extent = stack_geometry.cavity_extent
        housing_width = stack_geometry.housing_width

        # the scale is a point the view is bound to: changing it recomputes the housing's OBB / AABB
        with self._scale:
            self._scale.x = housing_width
            self._scale.z = cavity_extent

        # the corner label, placed the way __init__ places it (housing-local, then turned with the housing, then to its position)
        x = (housing_width / 2.0) - (padding * 2) - (self._text_vbo.width / 2.0)
        z = (cavity_extent / 2.0) - (padding * 2) - (self._text_vbo.height / 2.0)

        text_position = _point.Point(x, 0.0, z)
        text_position @= self.angle
        text_position += self._position

        self._text_position.x = text_position.x
        self._text_position.y = text_position.y
        self._text_position.z = text_position.z

        self.editor.Refresh(False)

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

        super()._update_angle(angle)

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

        For the label the object's vbo, materials, angle, scale and position are
        swapped for the label's, the inherited render is called again and everything is
        restored (the swap, call, restore idiom the 3D wire uses for its segments). The
        label turns with the housing except at 180 degrees, where it is drawn upright.
        Cavity and terminal names are drawn by their own objects.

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

        real_vbo, real_material, real_selected_material, real_angle, real_scale, real_position = (
            self._vbo, self._material, self._selected_material,
            self._angle, self._scale, self._position)

        self._material = self._text_material
        self._selected_material = self._text_material

        # Follows the housing's own rotation at 0/90/270, exactly like
        # the rectangle body just drawn above -- except at 180, where a
        # full half-turn would render the glyphs upside-down, so the
        # angle is forced back to identity instead (see _is_180's own
        # docstring -- _build_corner_label already flipped this same
        # Text's own h_align to compensate, whenever this last crossed
        # into/out of 180).
        if _is_180(real_angle.y):
            self._angle = _angle.Angle()
        else:
            self._angle = real_angle
        self._scale = self._text_scale
        self._position = self._text_position
        self._vbo = self._text_vbo

        super().render(shaders)

        self._vbo, self._material, self._selected_material, self._angle, self._scale, self._position = (
            real_vbo, real_material, real_selected_material,
            real_angle, real_scale, real_position)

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
        from ...add_handlers.editor_schematic import housing as _add_housing

        if isinstance(self._active_handler, _add_housing.Housing):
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
