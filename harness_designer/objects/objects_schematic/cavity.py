# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a housing cavity.

A cavity shows its name label beside its housing. One with no terminal seated
also shows a wire stub, a "(" bracket and a red X.
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np

from . import base_schematic as _base_schematic
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...geometry import line as _line
from ...geometry import cavity_layout as _cavity_layout
from ... import config as _config
from ... import color as _color
from ...gl import materials as _materials
from ...shapes import text as _text
from ...shapes import cylinder as _cylinder
from ... import utils as _utils
from ... import ocp_ops as _ocp_ops
from ... import check_types as _check_types
from ...crash_dump import Attr, capturable, dump_property


if TYPE_CHECKING:
    from ...gl import shaders as _shaders
    from ...database.project_db import pjt_cavity as _pjt_cavity
    from .. import cavity as _cavity
    from . import housing as _housing_schematic


Config = _config.Config.editor_schematic


@_check_types.do
def _is_180(degrees: float) -> bool:
    """
    Whether an angle is the upside down case for a cavity label.

    At 180 degrees, turning the name glyph with its housing would render it upside
    down, so there the glyph is drawn upright instead (see :meth:`Cavity.render`).

    :param degrees: The owning housing's live ``angle.y`` in degrees.
    :type degrees: float

    :returns: True when the rounded angle is 180.
    :rtype: bool
    """

    return round(abs(degrees)) % 360 == 180


# What a label is drawn with at exactly 180 degrees -- see Cavity.render.
_NO_ROTATION = _angle.Angle()

# A cavity with no terminal in it is drawn with its wire stub and "(" as a seated terminal's are, and a red X at the end of the stub: nothing
# can be connected there (user, 2026-11-12). The X is a bit smaller than the bracket.
_NO_CONNECTION_MATERIAL = _materials.Generic(_color.Color(220, 30, 30))
_NO_CONNECTION_SIZE = 0.8

# The glyphs ("(", ")", "X") are shared by every empty cavity of the same size: a Text builds its meshes when it is made, which needs the
# GL context, and a housing can have a hundred cavities.
_GLYPHS: dict[tuple[str, float], _text.Text] = {}


@_check_types.do
def _glyph(editor, character: str, size: float) -> _text.Text:
    """
    Get the shared, center anchored flat glyph for a character and size.

    The glyphs are shared by every empty cavity of the same size, because a text
    builds its meshes when it is made (which needs the GL context) and a housing
    can have a hundred cavities.

    :param editor: The schematic editor panel, whose GL context is used to build a
                   new glyph.
    :type editor: :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematicPanel`

    :param character: The character to draw.
    :type character: str

    :param size: Font size of the glyph.
    :type size: float

    :returns: The cached glyph, built on first use.
    :rtype: :class:`~harness_designer.shapes.text.Text`
    """

    key = (character, round(size, 4))
    glyph = _GLYPHS.get(key)

    if glyph is None:
        with editor.context:
            glyph = _text.Text(character, size, _ocp_ops.FontStyle.REGULAR, local_tilt=_text.TOP_DOWN_TILT, center_anchor=True)

        _GLYPHS[key] = glyph

    return glyph


@capturable()
class Cavity(_base_schematic.BaseSchematic):
    """
    Schematic view of a cavity: its name label and empty cavity marker.

    The label is a :class:`~harness_designer.shapes.text.Text` that is this
    object's own ``_vbo`` (``Text`` has the same interface as a VBO handler), so
    the inherited pipeline draws it; :meth:`render` only swaps in the housing's
    angle around it. It sits just outside the owning housing's rectangle, above its
    terminal's bracket. ``_compute_obb`` and ``_compute_aabb`` are overridden: the
    click target is the label's own box turned by the angle it is drawn with and
    moved to its position, and nothing can be worked out until the owning housing
    is known (see :attr:`housing` and :meth:`render`).

    ``position2d`` and ``angle2d`` are written once, batched, when the housing is
    inserted (``PJTHousingsTable.insert``). The label's local geometry comes from
    ``PJTHousing.cavity_geometry``, and the housing's live position and angle are
    used for the empty marker, so a housing rotation as well as a move carries the
    cavity with it.

    Two database binds belong to this object: its ``'name'`` (see
    :meth:`_on_name_changed`) and the synthetic ``'terminal_id'`` tag (see
    :meth:`_on_terminal_changed`). The schematic housing no longer binds to either,
    nor lays out its children (removed 2026-09-10); repositioning a seated terminal
    after such a change is not done anywhere yet.
    """

    _parent: "_cavity.Cavity" = None
    db_obj: "_pjt_cavity.PJTCavity"

    # Narrower than BaseVar's own generic `_vbo.VBOHandlerBase | None`
    # -- this object's only visible content is the Text label it owns
    # (see _build_vbo), never a real mesh VBO.
    _vbo: _text.Text = None

    # Cached housing-local geometry (name label anchor + hit-test box)
    # -- see :meth:`_rebuild_geometry`.
    _geometry: _cavity_layout.CavityGeometry = None

    __dump_schema__ = (
        Attr('_geometry', severity=2),
    )

    @_check_types.do
    def __init__(self, parent: "_cavity.Cavity",
                 db_obj: "_pjt_cavity.PJTCavity"):
        """
        Build the view from the cavity's precomputed schematic geometry.

        The stored ``position2d`` and ``angle2d`` are those of the label text. The
        ``name`` and ``terminal_id`` tags are bound.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.cavity.Cavity`

        :param db_obj: Project database row of the cavity.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`
        """

        self.db_obj = db_obj

        # this position is not the center of the cavity but is instead the
        # center of the cavity text.
        position = db_obj.position2d

        # this is the angle of the cavity text
        angle = db_obj.angle2d

        # this is the scale of the cavity text
        scale = _point.Point(1.0, 1.0, 1.0)

        material = _materials.Generic(_color.Color(*Config.colors.label))

        with parent.mainframe.editor2d.editor.context:
            self._geometry = db_obj.housing.cavity_geometry.get(db_obj.db_id)

            vbo = self._geometry.text

            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

        # Whether nothing is seated here: such a cavity is drawn with its stub, bracket and a red X (see _render_empty_marker). Kept up
        # to date by _on_terminal_changed, so a frame does not ask the database.
        self._empty = db_obj.terminal is None
        self._marker_key = None
        self._marker = None

        self._name_cb = self.db_obj.bind(self._on_name_changed, 'name')

        # Fires whenever a terminal is attached, detached, or moved
        # to/from this cavity -- see database/project_db/pjt_terminal.py's
        # PJTTerminal.cavity_id setter, which is what actually calls
        # _populate('terminal_id') on this cavity's own db_obj (there's
        # no real terminal_id column on pjt_cavities to bind to
        # directly, so the terminal's own setter fires it by hand).
        self._terminal_cb = self.db_obj.bind(self._on_terminal_changed, 'terminal_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def housing(self) -> _Union["_housing_schematic.Housing", None]:
        """
        The schematic view of the housing that owns this cavity.

        It is resolved on demand rather than cached: it does not exist yet while this
        object is being constructed, but does by the time the bound callbacks fire.

        :returns: The housing view, or None when it is not available yet.
        :rtype: :class:`~harness_designer.objects.objects_schematic.housing.Housing` |
                None
        """

        housing = self.db_obj.housing

        housing_obj = housing.get_object()
        if housing_obj is None:
            return None

        return housing_obj.objschematic

    @_check_types.do
    def _on_name_changed(self, _entry: _Union["_pjt_cavity.PJTCavity", None] = None) -> None:
        """
        React to the cavity being renamed by calling :meth:`_rebuild`.

        :param _entry: The changed row. Not used.
        :type _entry: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity` |
                      None
        """

        self._rebuild()

    @_check_types.do
    def _on_terminal_changed(self, _entry: _Union["_pjt_cavity.PJTCavity", None] = None) -> None:
        """
        Show or hide the empty cavity marker and redraw.

        Runs when a terminal is seated here or taken out. The marker is drawn only
        while there is none, since a seated terminal draws its own. Repositioning a
        seated terminal after this is not handled anywhere.

        :param _entry: The changed row. Not used.
        :type _entry: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity` |
                      None
        """

        self._empty = self.db_obj.terminal is None
        self.editor2d.Refresh()

    @_check_types.do
    def _local_to_world(self, local_x: float, local_z: float) -> _point.Point:
        """
        Convert a housing local point to world coordinates.

        The point is rotated and translated by the owning housing's live angle and
        position, as ``Terminal._local_to_world`` does.

        :param local_x: Housing local X.
        :type local_x: float

        :param local_z: Housing local Z.
        :type local_z: float

        :returns: The world position.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        housing = self.housing

        points = np.array([[local_x, 0.0, local_z]], dtype=np.float32)
        wx, wy, wz = _base_schematic._rotate_about_y(points, housing.angle.y)[0]  # NOQA

        return _point.Point(
            housing.position.x + float(wx),
            housing.position.y + float(wy),
            housing.position.z + float(wz))

    @_check_types.do
    def _rebuild_geometry(self) -> None:
        """
        Fetch the cavity's precomputed geometry and refresh its world boxes.

        The geometry is taken from ``PJTHousing.cavity_geometry``. That is a cheap
        lookup that works whatever state this object's construction is in, because the
        database housing has no dependency on the schematic :attr:`housing` view, which
        is only needed for the live position and angle.
        """

        self._geometry = self.db_obj.housing.cavity_geometry.get(self.db_obj.db_id)

        self._compute_obb()
        self._compute_aabb()

    @property
    @_check_types.do
    def obb(self) -> np.ndarray:
        """
        Oriented box of the label.

        The generic box is returned until the housing is known, after which it is
        worked out from the label on first use.

        :returns: The ``(8, 3)`` box corners, or None.
        :rtype: :class:`numpy.ndarray`
        """

        if self.housing is None:
            return super().obb

        if self._obb is None:
            self._compute_obb()
            self._compute_aabb()

        return self._obb

    @property
    @_check_types.do
    def aabb(self) -> np.ndarray:
        """
        Axis aligned box of the label, worked out the same way as :attr:`obb`.

        :returns: ``(2, 3)`` array of the minimum and maximum corners.
        :rtype: :class:`numpy.ndarray`
        """

        if self.housing is None:
            return super().aabb

        if self._obb is None:
            self._compute_obb()
            self._compute_aabb()

        return self._aabb

    @_check_types.do
    def _label_angle(self, housing: "_housing_schematic.Housing") -> _angle.Angle:
        """
        The angle the cavity name is drawn at.

        It is the housing's angle, except at exactly 180 degrees where the glyph is
        drawn upright.

        :param housing: The owning housing view.
        :type housing: :class:`~harness_designer.objects.objects_schematic.housing.Housing`

        :returns: The angle to draw and box the label with.
        :rtype: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

        if _is_180(housing.angle.y):
            return _NO_ROTATION

        return housing.angle

    @_check_types.do
    def _compute_obb(self) -> None:
        """
        Put the label's own oriented box where the label is drawn.

        Nothing happens until the housing is known.
        """

        if self._is_deleted:
            # the pool slot may belong to another object by now
            return

        housing = self.housing
        if housing is None or self._vbo is None or self._position is None:
            return

        obb = self._vbo.local_obb.copy()
        obb @= self._label_angle(housing)
        obb += self._position.as_numpy

        # the first time there is no array yet: it comes from the pool
        if self._obb is None:
            self._obb = self._obb_manager.read(self._obb_index)

        self._obb[:] = obb

    @_check_types.do
    def _compute_aabb(self) -> None:
        """
        Put the label's axis aligned box where the label is drawn.

        The local box is turned and moved, then normalized so every minimum is in the
        first row and every maximum in the second. Nothing happens until the housing is
        known.
        """

        if self._is_deleted:
            # the pool slot may belong to another object by now
            return

        housing = self.housing
        if housing is None or self._vbo is None or self._position is None:
            return

        local = self._vbo.local_aabb
        corners = _utils.compute_obb(
            _point.Point(*local[0].tolist()), _point.Point(*local[1].tolist()))

        corners @= self._label_angle(housing)
        corners += self._position.as_numpy

        self._aabb[:] = _utils.adjust_aabb(corners)

    @_check_types.do
    def can_drag(self) -> bool:
        """
        A cavity stays where its housing puts it.

        :returns: ``False``.
        :rtype: bool
        """

        return False

    @_check_types.do
    def can_rotate(self) -> bool:
        """
        A cavity turns only with its housing.

        :returns: ``False``.
        :rtype: bool
        """

        return False

    @_check_types.do
    def hit_test_step2(self, ray_origin: np.ndarray, ray_direction: np.ndarray) -> bool:
        """
        Hit test the label's oriented box; nothing else is tested.

        :param ray_origin: ``(3,)`` world space start of the ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_direction: ``(3,)`` world space direction of the ray.
        :type ray_direction: :class:`numpy.ndarray`

        :returns: True when the ray hits the box.
        :rtype: bool
        """

        return _base_schematic.box_hit_test(self._obb, ray_origin, ray_direction)

    @_check_types.do
    def hit_test_step3(self, ray_origin: np.ndarray, ray_dir: np.ndarray) -> bool:
        """
        Hit test the label's oriented box instead of its glyph triangles.

        A cavity is picked by the box of its name; nothing finer is wanted.

        :param ray_origin: ``(3,)`` world space start of the ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: ``(3,)`` world space direction of the ray.
        :type ray_dir: :class:`numpy.ndarray`

        :returns: True when the ray hits the box.
        :rtype: bool
        """

        return _base_schematic.box_hit_test(self._obb, ray_origin, ray_dir)

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Follow a position change and rebuild the geometry and world boxes.

        The geometry is fetched again, not just the boxes recomputed, for two reasons:

        1. :attr:`housing` is usually not available at construction, so this is often
           the retroactive rebuild that fills things in once it is (the schematic
           ``Terminal`` does the same).
        2. A housing rotation moves this cavity's ``position2d`` by a rotation about
           the housing, not a plain translation, and the hit box sits at a fixed
           housing local offset from its anchor which has to be rotated again. The
           inherited cheap box translation is only right for a pure move.

        :param position: The position that changed.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        super()._update_position(position)
        self._rebuild_geometry()

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
        """
        Follow an angle change and rebuild the geometry and world boxes.

        It never fires in practice (nothing changes a cavity's ``angle2d``) but is
        overridden defensively, as ``Terminal`` does.

        :param angle: The angle that changed.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

        super()._update_angle(angle)
        self._rebuild_geometry()

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the cavity for the first time and work out its box.

        The housing is not known when the cavity is built, so the box could not be
        computed then, and nothing moves a cavity after a project loads. The picker
        reads the bounds pool directly, so the box has to be in it before a click can
        find the cavity. Once it is, ``render`` is replaced on this instance by
        :meth:`_render_label` so the check is not made again; until then it is retried
        each frame.

        :param shaders: The canvas's compiled shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        self._compute_obb()
        self._compute_aabb()

        if self._obb is not None:
            self.render = self._render_label

        self._render_label(shaders)

    @_check_types.do
    def _render_label(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the name label and, for an empty cavity, its marker.

        ``self._angle`` (this cavity's own, always identity, angle) is swapped for the
        owning housing's current angle while drawing, so the label turns with the
        housing at 0, 90 and 270 degrees. At 180 it is drawn upright (see
        :func:`_is_180`).

        The label's ``h_align`` is not flipped at 180 as the housing flips its multi
        line corner label. Alignment only affects multi line text, and a cavity name is
        almost always one line, so a name containing a newline would read unmirrored at
        180. Fixing that would need this cavity's own text rebuilt with a different
        alignment, apart from the housing wide geometry cache.

        :param shaders: The canvas's compiled shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        if not self.is_visible or self._position is None:
            return

        housing = self.housing
        if housing is None:
            return

        real_angle = self._angle

        if _is_180(housing.angle.y):
            self._angle = _angle.Angle()
        else:
            self._angle = housing.angle

        super().render(shaders)

        if self._empty:
            self._render_empty_marker(shaders, housing)

        self._angle = real_angle

    @_check_types.do
    def _marker_world(self, housing: "_housing_schematic.Housing", local: tuple[float, float]) -> _point.Point:
        """
        Convert a housing local marker point to world coordinates.

        The housing's current position and angle are used. At exactly 180 degrees
        ``CavityGeometry.point_at_180`` is used instead, since a plain rotation is
        wrong there, as for a seated terminal.

        :param housing: The owning housing view.
        :type housing: :class:`~harness_designer.objects.objects_schematic.housing.Housing`

        :param local: ``(x, z)`` housing local point (bracket, stub start or stop).
        :type local: tuple[float, float]

        :returns: The world position.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if _is_180(housing.angle.y):
            wx, wz = self._geometry.point_at_180(local)
            wy = 0.0
        else:
            points = np.array([[local[0], 0.0, local[1]]], dtype=np.float32)
            wx, wy, wz = _base_schematic._rotate_about_y(points, housing.angle.y)[0]  # NOQA

        return _point.Point(housing.position.x + float(wx), housing.position.y + float(wy), housing.position.z + float(wz))

    @_check_types.do
    def _marker_pieces(self, housing: "_housing_schematic.Housing"):
        """
        Get the world placement of the empty cavity marker's pieces.

        The result is cached and only worked out again when the housing's position or
        angle has changed.

        :param housing: The owning housing view.
        :type housing: :class:`~harness_designer.objects.objects_schematic.housing.Housing`

        :returns: ``(bracket, stub_start, stub_stop, stub_angle, stub_scale)``, or
                  None when the cavity has no geometry.
        :rtype: tuple | None
        """

        key = (float(housing.position.x), float(housing.position.z), float(housing.angle.y))

        if key == self._marker_key and self._marker is not None:
            return self._marker

        geometry = self._geometry

        if geometry is None:
            return None

        bracket = self._marker_world(housing, geometry.bracket_position)
        start = self._marker_world(housing, geometry.cylinder_start)
        stop = self._marker_world(housing, geometry.cylinder_stop)

        line = _line.Line(start, stop)
        diameter = Config.object_sizes.wire.diameter
        scale = _point.Point(diameter, diameter, line.length())

        self._marker = (bracket, start, stop, line.get_angle(start), scale)
        self._marker_key = key

        return self._marker

    @_check_types.do
    def _render_empty_marker(self, shaders: "_shaders.ShaderProgram", housing: "_housing_schematic.Housing") -> None:
        """
        Draw what a cavity with no terminal shows.

        That is the "(" bracket and wire stub a seated terminal has, plus a red X at
        the end of the stub meaning nothing can be connected to this cavity. The vbo,
        angle, scale, position and material are swapped for each piece, as the schematic
        ``Terminal`` does, and restored afterwards.

        It is called by :meth:`_render_label` while ``self._angle`` is the angle the
        labels are drawn at (the housing's, or none at 180).

        :param shaders: The canvas's compiled shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`

        :param housing: The owning housing view.
        :type housing: :class:`~harness_designer.objects.objects_schematic.housing.Housing`
        """

        pieces = self._marker_pieces(housing)

        if pieces is None:
            return

        bracket, start, stop, stub_angle, stub_scale = pieces
        geometry = self._geometry
        editor = self.editor2d.editor
        label_angle = self._angle

        real_vbo, real_scale, real_position, real_material = self._vbo, self._scale, self._position, self._material
        unit = _point.Point(1.0, 1.0, 1.0)

        try:
            # the "(" (at 180 the mirrored layout needs a ")": a flat glyph is not turned half way round)
            self._vbo = _glyph(editor, ')' if label_angle is _NO_ROTATION else '(', geometry.bracket_font_size)
            self._scale = unit
            self._position = bracket
            super().render(shaders)

            # the stub
            self._vbo = _cylinder.create_vbo()
            self._angle = stub_angle
            self._scale = stub_scale
            self._position = start
            super().render(shaders)

            # the red X where a wire would end
            self._vbo = _glyph(editor, 'X', geometry.bracket_font_size * _NO_CONNECTION_SIZE)
            self._angle = label_angle
            self._scale = unit
            self._position = stop
            self._material = _NO_CONNECTION_MATERIAL
            super().render(shaders)
        finally:
            self._vbo, self._scale, self._position, self._material = real_vbo, real_scale, real_position, real_material
            self._angle = label_angle

    @_check_types.do
    def _rebuild(self, _entry: _Union["_pjt_cavity.PJTCavity", None] = None) -> None:
        """
        Show the cavity's new name and redraw.

        Only the label is remade; the housing keeps the layout it was given.

        :param _entry: The changed row. Not used.
        :type _entry: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity` |
                      None
        """

        self._geometry = self.db_obj.housing.relabel_cavity(self.db_obj.db_id)
        self._vbo = self._geometry.text

        self.editor2d.Refresh()

    @_check_types.do
    def _delete(self) -> None:
        """
        Unbind the database callbacks, then tear the view down.
        """

        self._name_cb.unbind()
        self._terminal_cb.unbind()
        super()._delete()
