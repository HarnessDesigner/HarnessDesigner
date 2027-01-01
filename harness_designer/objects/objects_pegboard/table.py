# © 2025-2026 Kevin G. Schlosser

"""Peg-board floating wire table -- Peg Board Editor view object.

Owns a hidden :class:`~ui.pegboard_table.mdi_host.PegboardTableHost`
(a real, DB-backed, virtually-scrolled ``WireTable`` inside an off-screen
``QMdiArea``/``QMdiSubWindow``), captures it to a GL texture, and draws
that texture on this object's own world-space quad -- the same shared
unit-quad VBO/position/scale every other object already renders through
(``_render_geometry``), just with ``shaders.texture`` bound to a captured
Qt widget instead of ``shaders.faces`` lighting a real mesh.

Mouse interaction with the hidden widget only happens once this table is
the SELECTED object (the user's own explicit design call -- "mouse events
over them will not do anything unless it is selected... this locks down
mouse interactions with that table"): an unselected table behaves like
any other pegboard object under the mouse (plain click selects it, drag
would move it -- see ``BasePegboard.drag``), and only once selected does
:meth:`handle_interaction`/:meth:`handle_wheel` start forwarding events
into the hidden ``QMdiSubWindow``, using the exact synthetic-event
dispatch techniques proven in the scratch prototype this whole feature
started as (``scratches/pegboard_spreadsheet_widget/gl_qtable_test.py`` --
see that file for the "why" behind the hover-before-press requirement,
mouse-grab emulation across press/drag/release, etc.).

The anchor-to-table connecting line (see :meth:`render`) is a straight,
base-anchored cylinder -- the exact same ``shapes.cylinder.create_vbo``/
``geometry.angle.Angle.from_points`` construction
``objects_pegboard.wire.Wire`` already uses for a wire segment (position =
the anchor end, angle aligns the cylinder's local +Z to the anchor->table
direction, scale = ``(diameter, diameter, length)``), rendered at a fixed
negative Y (:data:`_LINE_DEPTH_Y`) so it never draws on top of either the
anchor (usually Y=0) or this table's own texture (``pjt_pegboard_table.
TABLE_DEPTH_Y``, elevated). Its angle/scale are cached and only recomputed
when either endpoint actually moves (see :meth:`_update_position`/
:meth:`_update_connector`), not per-frame.
"""

from typing import TYPE_CHECKING, Union as _Union, Any

import numpy as np
from OpenGL import GL
from PySide6 import QtCore, QtGui, QtWidgets

from . import base_pegboard as _base_pegboard
from . import wire_drop as _wire_drop
from ...shapes import rectangle as _rectangle
from ...shapes import cylinder as _cylinder
from ...geometry import angle as _angle
from ...geometry import point as _point
from ...utils import bounding_boxes as _bounding_boxes
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ...ui.pegboard_table import mdi_host as _mdi_host
from ... import color as _color
from ... import check_types as _check_types
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ... import event_records as _event_records
    from .. import ObjectBase as _ObjectBase
    from .. import pegboard_table as _pegboard_table
    from ...database.project_db import pjt_pegboard_table as _pjt_pegboard_table
    from ...gl import shaders as _shaders


# Fixed depth for the anchor-to-table connecting line -- always below both
# a normal anchor's own peg-board Y (0.0 by default) and this table's own
# elevated Y (``pjt_pegboard_table.TABLE_DEPTH_Y``), so the line never
# visibly draws on top of either one regardless of where they actually sit.
_LINE_DEPTH_Y = -1.0

# Diameter of the connecting-line cylinder, in world units -- the shared
# cylinder mesh's own default radius is 0.5 (see shapes.cylinder.create),
# so scale.x/scale.y directly produce this diameter.
_LINE_DIAMETER = 0.25

# Selection-border depth -- slightly ABOVE this table's own elevated Y
# (see pjt_pegboard_table.TABLE_DEPTH_Y) so the border always draws on
# top of the table's own texture quad rather than under it.
_BORDER_DEPTH_OFFSET = 0.5

# The table's own quad has its top corners come out rounded on their
# own, for free, via WA_TranslucentBackground letting the native
# title-bar chrome's own real rounding show through as transparency
# (see mdi_host.py). Its bottom corners are square, but the captured
# native chrome leaves a faint, partially-transparent curved line right
# at those two otherwise-square corners (confirmed 2026-09-16, Kevin:
# "the bottom corners are rendered as square but they have a gray
# rounded line") -- a genuine rounded clip (cornerRadiusPx, same
# mechanism as the top corners and the selection border) removes it
# cleanly. A plain square discard was tried first and rejected (Kevin,
# 2026-09-16: "that's not a rounded corner... you are taking a chunk of
# the corner out, not rounding it") -- a real curve, not a notch.
_BOTTOM_CORNER_RADIUS_PX = 4.0

# Selection border -- WORLD units (mm), not screen pixels, so it scales
# with the table itself as the user zooms (a previous, screen-pixel-
# fixed version stayed a constant 2px on screen regardless of zoom,
# per Kevin 2026-09-16 not the wanted behavior). Drawn as a genuine
# ring (ringThicknessPx) immediately outside the table's own quad --
# see _render_selection_border's own docstring. 1.0 looked "way too
# thick" (Kevin, 2026-09-16); 0.5 is half that.
_BORDER_THICKNESS_MM = 0.5

# Resize HIT-TEST margin, deliberately NOT the same as the visible
# border's own _BORDER_THICKNESS_MM -- _resize_zone_at's corner zones
# are the overlap of the x- and z-margin bands, so sizing the hit area
# to match a thin cosmetic ring made every corner a ~0.5x0.5mm target
# (Kevin, 2026-09-16: "it's only like a 2 pixel hit area... very
# touchy"). A separate, generously wider margin here keeps the VISUAL
# ring thin while giving the grab area the wider-than-its-own-outline
# sizing every resize handle needs -- ordinary window-manager resize
# borders work the same way (invisible, wider than any drawn line).
_RESIZE_HIT_MARGIN_MM = 3.0

# (top-left, top-right, bottom-right, bottom-left) -- rounded on all 4
# corners (Kevin, 2026-09-16: "make the green border have rounded
# bottom corners as well"). 1.5 looked too loose; 0.75 is half that
# (Kevin, 2026-09-16: "tighten up the corner radius... 1/2 of what it
# currently is set to").
_BORDER_CORNER_RADIUS_MM = (1.15, 1.15, 1.15, 1.15)

# Solid, fully opaque green, uploaded once as a 1x1 GL texture and
# reused every frame -- see _render_selection_border for why the
# border is drawn through shaders.texture (reusing its existing
# quadSizePx/cornerRadiusPx rounded-rect clip) rather than shaders.
# faces.
_BORDER_RGBA = bytes([0, 255, 0, 255])

# Never resize a table smaller than this, in world mm, on either axis
# (Kevin, 2026-09-16: "we need to make the thing resizable... we have
# the green border that can be used as the resize border").
_MIN_TABLE_SIZE_MM = 20.0

# How far (logical canvas pixels) the pointer has to move after pressing a wire
# row before the press becomes a drag of that wire out of the table -- see
# wire_drop and Table._begin_wire_drag. Smaller than this is still a click.
_WIRE_DRAG_THRESHOLD_PX = 6.0

# How tall (mm) a floating panel's oriented pick box is made, see PanelPickBoxMixin
_PICK_BOX_HEIGHT_MM = 1.0

# Cursor shape for each (x_edge, z_edge) resize zone -- see
# _resize_zone_at's own docstring for what these pairs mean. Diagonal
# choice (FDiag "\\" vs BDiag "/") follows canvas.py's own documented
# camera convention (gl.canvas_pegboard.canvas.Canvas._set_view: "side
# stays (1,0,0)", "up becomes (0,0,-1)") -- world -X is screen-left,
# world -Z is screen-up, so (min, min) and (max, max) sit at the
# screen's top-left/bottom-right (a "\\" diagonal) and (max, min)/
# (min, max) sit at top-right/bottom-left (a "/" diagonal).
_RESIZE_CURSOR_FOR_ZONE = {
    ('min', None): QtCore.Qt.CursorShape.SizeHorCursor,
    ('max', None): QtCore.Qt.CursorShape.SizeHorCursor,
    (None, 'min'): QtCore.Qt.CursorShape.SizeVerCursor,
    (None, 'max'): QtCore.Qt.CursorShape.SizeVerCursor,
    ('min', 'min'): QtCore.Qt.CursorShape.SizeFDiagCursor,
    ('max', 'max'): QtCore.Qt.CursorShape.SizeFDiagCursor,
    ('max', 'min'): QtCore.Qt.CursorShape.SizeBDiagCursor,
    ('min', 'max'): QtCore.Qt.CursorShape.SizeBDiagCursor,
}


class _TableInteractionHandler:
    """
    Inert handler stored in ``Table._active_handler`` while the table has input.

    Every other handler in this codebase is a real object stored on
    ``_active_handler``, and two places call methods on it: ``BaseVar._delete``
    calls ``delete()``, and ``BasePegboard.render_handler`` calls ``render()``
    every frame for the selected object. :class:`Table` does its own dispatch and
    drawing, so this class exists only to satisfy that interface. A bare ``True``
    in its place would raise ``AttributeError`` at either call, and since the
    handler is armed for the whole time the table is selected, ``render`` is
    reached on every frame (that crash was confirmed 2026-09-16).
    """

    @_check_types.do
    def delete(self) -> None:
        """
        Do nothing; there is nothing to release.
        """

        pass

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Do nothing; the table's own ``render`` draws everything.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        pass


# Stateless -- one shared instance is reused everywhere Table arms its
# own _active_handler, rather than allocating a fresh one per
# press/double-click.
_TABLE_HANDLER = _TableInteractionHandler()


class PanelPickBoxMixin:
    """
    Give the oriented pick box of a flat floating panel a height.

    A table and a concentric section widget are flat quads, and the pooled ray test never hits a box with an edge of no length.
    The picker falls back to the axis aligned boxes only when no oriented box is hit at all, so a panel lying over anything else
    was never a candidate and a click on it picked what was under it.
    """

    @_check_types.do
    def _compute_obb(self) -> None:
        """
        Build the box as any object does, then stretch it up and down.
        """

        super()._compute_obb()

        if self._is_deleted:
            return

        low, high = self._vbo.local_aabb
        half = _PICK_BOX_HEIGHT_MM / 2.0
        corners = _bounding_boxes.compute_obb(_point.Point(float(low[0]), float(low[1]) - half, float(low[2])),
                                              _point.Point(float(high[0]), float(high[1]) + half, float(high[2])))

        corners *= self._scale.as_numpy
        corners @= self._angle
        corners += self._draw_position().as_numpy

        self._obb[:] = corners


@capturable()
class Table(PanelPickBoxMixin, _base_pegboard.BasePegboard):
    """
    Peg board view of a floating wire table.

    The same table also exists in the 3D view (which is to get a real billboard
    presence, BUNDLE_DESIGN.md section 2.7); this class is the peg board view's
    implementation. A hidden
    :class:`~harness_designer.ui.pegboard_table.mdi_host.PegboardTableHost` is
    captured into a texture and drawn on a world space quad, with a line to the
    anchor the table belongs to. It can be resized through its selection ring, and
    a wire row can be dragged out of it onto a concentric section.

    Public attributes:

    * render_id: Draw order stamp shared by all floating panels, used to settle
                 picking between stacked ones; 0 until first drawn.
    """

    __dump_schema__ = (
        Attr('_anchor', severity=2),
        Attr('_anchor_position', severity=2),
        Attr('_anchor_is_visible', severity=2),
        Attr('render_id', severity=1),
        Attr('_texture_id', severity=1),
    )

    db_obj: "_pjt_pegboard_table.PJTPegboardTable"

    # A table always wins picking against ordinary scene geometry -- it
    # already always wins RENDERING against it too (render()'s own
    # GL_ALWAYS depth-bypass, see that method's docstring), so the two
    # need to agree. Strictly above every other _pick_priority bump in
    # the codebase (1, for wire/bundle markers sitting inside their own
    # parent's tube).
    _pick_priority = 2

    # class-level default: set_selected can run before __init__ finishes
    _hover_cursor_active = False
    _swallow_release = False

    # Pixel multiple the texture is captured at: 1, except while printing
    _print_factor = 1

    # A wire dragged out of this table onto a concentric section widget (see
    # wire_drop): the wire row a press landed on and where, whether that has
    # become a drag, the section the pointer is over, and whether this table
    # owns the canvas cursor for it. Class-level for the same reason as above.
    _wire_press_wire_id = None
    _wire_press_pos = None
    _wire_drag_active = False
    _wire_drop_target = None
    _wire_drag_cursor_active = False

    # Shared across every Table instance -- bumped once per table
    # per actual render() call, never guessed/predicted from creation
    # order or anything else (see the "arbitrary bucket order" comment on
    # CanvasBase._draw_scene -- render order is NOT insertion order).
    # Whichever table most recently had render() actually draw it (this
    # frame or an earlier one -- irrelevant, only RELATIVE order between
    # stacked tables matters) has read this counter's most recent value,
    # and is therefore the one currently sitting on top on screen. Never
    # reset to 0 -- see object_picker.find_object's own comment on why a
    # per-frame reset would actually break the comparison instead of
    # helping it (a momentarily frustum-culled table's stale-but-still-
    # meaningful render_id has to stay comparable against one that just
    # rendered this frame).
    #
    # Deliberately left UNANNOTATED (no `: int`) -- this is a plain
    # Python attribute, not a Cython-typed one, specifically so it stays
    # an arbitrary-precision Python int under compilation instead of
    # becoming a bounded C integer. Per this codebase's own Cython
    # typing rules (MEMORY.md), a bare builtin annotation like `: int`
    # DOES get a real native C-level type from Cython (unlike a quoted
    # class forward-reference, which costs nothing) -- so typing this
    # would hand it a real ceiling (a wraparound after 2**31/2**63
    # increments) for a value that increments for the entire lifetime of
    # the running app and has no reason to ever need one. Confirmed via
    # `sys.int_info` (bits_per_digit=30): a bare Python int is a
    # dynamically-sized array of base-2^30 digits with no fixed ceiling
    # at all short of exhausting system memory, which is what this stays
    # by not annotating it.
    _render_id_counter = 0

    @_check_types.do
    def __init__(self, parent: "_pegboard_table.PegboardTable",
                 db_obj: "_pjt_pegboard_table.PJTPegboardTable"):
        """
        Build the quad, the hidden host and textures, and bind to the anchor.

        The anchor's visibility and waypoints are followed. Its waypoints matter
        because a bundle's ``position_pegboard`` is its first interior waypoint if it
        has one, else its stop end, so adding or removing one can change which point
        row the connecting line must be bound to.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.pegboard_table.PegboardTable`

        :param db_obj: Project database row of the table.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_pegboard_table.PJTPegboardTable`
        """

        width, height = db_obj.size
        anchor = db_obj.anchor

        with parent.mainframe.editor_pegboard.context:
            vbo = _rectangle.create_vbo_based()

            super().__init__(
                parent, db_obj,
                vbo=vbo,
                angle=_angle.Angle(),
                position=db_obj.position_pegboard,
                scale=_point.Point(width, 1.0, height),
                material=_materials.Plastic(_color.Color(255, 255, 255)),
            )

            # 0 until this table's own render() actually draws it for the
            # first time -- see _render_id_counter's own comment.
            self.render_id = 0

            self._anchor = anchor
            self._anchor_position = anchor.position_pegboard if anchor is not None else None

            # Locally cached mirror of the anchor's own visibility --
            # deliberately never written back onto this table's own
            # is_visible_pegboard/is_visible (see module docstring on
            # Table and _on_anchor_visibility_changed's own
            # docstring): this table stays independently show/hide-able
            # by the user (closing the hosted sub-window), and render()
            # additionally skips drawing while the anchor itself is
            # hidden, without the two states ever being conflated.
            self._anchor_is_visible = anchor.is_visible_pegboard if anchor is not None else True
            # the handles of the two bindings on the anchor row, unbound by _delete
            self._anchor_visibility_callback = None
            self._anchor_waypoints_callback = None
            if anchor is not None:
                self._anchor_visibility_callback = anchor.bind(
                    self._on_anchor_visibility_changed, 'is_visible_pegboard')

                # A bundle's own position_pegboard (this table's connector
                # target) is the first interior waypoint if it has one,
                # else its stop end (see PJTBundle.position_pegboard) --
                # NOT a single fixed point row. Adding/removing a waypoint
                # can therefore swap which point row it resolves to
                # entirely, which a plain position bind (below) can never
                # detect on its own (it only fires when the point object
                # it's ALREADY bound to moves, not when a different point
                # becomes the relevant one). PJTBundlePathsTable.add/
                # remove/set_route fire this tag on the bundle's own row
                # every time its waypoint list actually changes shape --
                # harmless no-op bind for any other anchor type that never
                # fires it.
                self._anchor_waypoints_callback = anchor.bind(
                    self._on_anchor_waypoints_changed, 'waypoints_pegboard')

            self._host = _mdi_host.PegboardTableHost(
                parent.mainframe, self._table_title(), db_obj)
            self._texture_id = GL.glGenTextures(1)
            self._texture_px_size = (1, 1)

            # Connecting-line cylinder -- shared/cached mesh, but this
            # object's own material/angle/scale/position, built once and
            # reused unchanged on every render() call (see module
            # docstring) until an endpoint actually moves.
            self._connector_vbo = _cylinder.create_vbo()
            self._connector_material = _materials.Plastic(_color.Color(0, 0, 0))
            # the line glows the same green as the selection border while the table is selected, so the
            # owner of a table stacked on others can be followed from its line
            self._connector_selected_material = _materials.Glowing(_color.Color(0, 255, 0))
            self._connector_position: _point.Point | None = None
            self._connector_angle: _angle.Angle | None = None
            self._connector_scale: _point.Point | None = None

            if self._anchor_position is not None:
                self._anchor_position.bind(self._update_connector)

            self._recompute_connector()

            # Selection border -- see _render_selection_border. Drawn
            # as a solid-green quad through shaders.texture (reusing
            # its existing rounded-rect clip) rather than a faces
            # material, so it gets the exact same corner rounding as
            # the table's own quad for free; a 1x1 opaque-green texture
            # uploaded once here is all that takes.
            self._border_texture_id = GL.glGenTextures(1)
            GL.glBindTexture(GL.GL_TEXTURE_2D, self._border_texture_id)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_NEAREST)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_NEAREST)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
            GL.glTexImage2D(
                GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, 1, 1, 0,
                GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, _BORDER_RGBA)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            self._border_angle = _angle.Angle()

        self._host.cursor_changed.connect(self._on_cursor_changed)
        self._host.close_requested.connect(self._on_close_requested)
        self._host.table.wire_selection_synced.connect(self._regrab_texture)
        self._host.table.appearance_changed.connect(self._regrab_texture)
        self._host.table.wire_selected.connect(self._on_wire_selected)
        self._host.table.wire_deselected.connect(self._on_wire_deselected)

        # Same "hover reaches the target before press" and "grab-
        # emulation across press/drag/release" state the scratch
        # prototype's own QTableTextureCanvas tracked -- see that
        # file's module docstring for why both are needed.
        self._hover_target: QtWidgets.QWidget | None = None
        self._press_target: QtWidgets.QWidget | None = None
        self._press_local: QtCore.QPoint | None = None

        # Resize-via-green-border state -- see _resize_zone_at/
        # _apply_resize. _resize_zone is the (x_edge, z_edge) pair an
        # in-progress resize drag started on; the _resize_fixed_*
        # values are the OPPOSITE (unmoving) world-space edge(s),
        # frozen at press time so every MOVE during the drag measures
        # from the same anchor rather than compounding off the
        # previous frame's already-resized footprint. _resize_cursor_
        # active tracks whether this table currently owns the canvas's
        # cursor override, so hovering off the border zone knows to
        # release it rather than leaving a stale resize cursor behind.
        self._resize_zone: tuple[str | None, str | None] | None = None
        # set once a press on the table has moved it, for the status bar
        self._window_dragged = False
        self._resize_fixed_x: float | None = None
        self._resize_fixed_z: float | None = None
        self._resize_cursor_active = False
        self._hover_cursor_active = False

        self._regrab_texture()

    @_check_types.do
    def _table_title(self) -> str:
        """
        Build the title bar text of the hosted sub window.

        :returns: The anchor's name, or ``'Wire Table'`` when there is no anchor.
        :rtype: str
        """

        if self._anchor is not None:
            return self._anchor.name

        return 'Wire Table'

    @_check_types.do
    def _on_wire_selected(self, wire_id: bytes) -> None:
        """
        Highlight everything the picked wire row touches (see ``wire_highlight``).

        A row can stand for several wires, such as all the wire pieces of a
        conductor's leads or the wires of a cable's conductors.

        :param wire_id: Key of the selected row.
        :type wire_id: bytes
        """

        # a row can stand for several wires (every piece of wire of a conductor's leads, those of a cable's conductors)
        self.pegboard.wire_highlight.show(self, self.db_obj.table.db, self._host.table.wire_ids_for_key(wire_id))

    @_check_types.do
    def _on_wire_deselected(self) -> None:
        """
        Turn the highlight off when the table's selection is cleared.
        """

        self.pegboard.wire_highlight.clear(self)

    @_check_types.do
    def _delete(self) -> None:
        """
        Release the highlight, bindings, textures and hidden host, then delete.

        A table deleted with its anchor while a wire is selected must not leave the
        highlight behind.
        """

        # A table deleted (closed with its anchor) while its wire is
        # still selected must not leave the highlight behind.
        self.pegboard.wire_highlight.clear(self)
        self._end_wire_drag()

        if self._anchor_visibility_callback is not None:
            self._anchor_visibility_callback.unbind()
            self._anchor_visibility_callback = None

        if self._anchor_waypoints_callback is not None:
            self._anchor_waypoints_callback.unbind()
            self._anchor_waypoints_callback = None

        if self._anchor_position is not None:
            self._anchor_position.unbind(self._update_connector)

        with self.pegboard.context:
            GL.glDeleteTextures([self._texture_id, self._border_texture_id])

        self._host.deleteLater()

        super()._delete()

    @_check_types.do
    def refresh_wires(self) -> None:
        """
        Query the hosted wire table's rows again and capture the texture.

        Called by ``base_pegboard.notify_table_wires_changed`` after a wire's
        connection to the anchor changes. It uses
        ``WireTable.refresh_wire_scope``, not ``Refresh``: the anchor's wire ids are
        part of the query text, so a plain refresh would show the old list. The
        texture is captured here because nothing else would until the next mouse
        input.
        """

        self._host.table.refresh_wire_scope()
        self._regrab_texture()

    # ------------------------------------------------------------------
    # Anchor-to-table connecting line
    # ------------------------------------------------------------------

    @_check_types.do
    def _recompute_connector(self) -> None:
        """
        Recompute the connecting line's cylinder from the anchor and the table.

        Only the X and Z of the two ends are used, both placed at ``_LINE_DEPTH_Y``;
        the real points are not touched. The table end is its center, since
        ``position.x`` is the quad's left edge while ``position.z`` is already its
        middle. Needed when either end moves.
        """

        if self._anchor_position is None:
            return

        # self._position.x is the table's LEFT edge, not its center --
        # the rendered quad is base-anchored on X (see _table_screen_
        # rect's own docstring); self._position.z IS already centered.
        # Using position.x directly here landed the connecting line on
        # the table's left edge instead of its center -- confirmed
        # 2026-09-16.
        table_center_x = self._position.x + (self._scale.x / 2.0)

        p1 = _point.Point(self._anchor_position.x, _LINE_DEPTH_Y, self._anchor_position.z)
        p2 = _point.Point(table_center_x, _LINE_DEPTH_Y, self._position.z)

        length = float(np.linalg.norm(p2.as_numpy - p1.as_numpy))

        self._connector_position = p1
        self._connector_angle = _angle.Angle.from_points(p1, p2)
        self._connector_scale = _point.Point(_LINE_DIAMETER, _LINE_DIAMETER, length)

    @_check_types.do
    def _update_connector(self, _position: _point.Point) -> None:
        """
        Recompute the connecting line and redraw after the anchor moved.

        :param _position: The anchor point that moved, not used.
        :type _position: :class:`~harness_designer.geometry.point.Point`
        """

        self._recompute_connector()
        self.pegboard.Refresh()

    @_check_types.do
    def _on_anchor_waypoints_changed(self, *_args: tuple[Any], **_kwargs: dict[str, Any]) -> None:
        """
        Rebind the connecting line when the anchor's waypoint list changes.

        ``PJTBundlePathsTable`` fires the ``waypoints_pegboard`` tag. That can change
        which point row ``position_pegboard`` resolves to, not only move the one
        already bound, so it is read again; nothing happens when it is the same Point.

        :param _args: Positional callback arguments, not used.
        :type _args: tuple

        :param _kwargs: Keyword callback arguments, not used.
        :type _kwargs: dict
        """

        if self._anchor is None:
            return

        new_position = self._anchor.position_pegboard

        if new_position is self._anchor_position:
            return

        if self._anchor_position is not None:
            self._anchor_position.unbind(self._update_connector)

        self._anchor_position = new_position

        if self._anchor_position is not None:
            self._anchor_position.bind(self._update_connector)

        self._recompute_connector()
        self.pegboard.Refresh()

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Keep the connecting line current whenever the table moves.

        The table moves when the user drags it, or when :meth:`_regrab_texture` folds
        in a title bar drag of the sub window.

        :param position: The table's position Point.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        super()._update_position(position)
        self._recompute_connector()

    @_check_types.do
    def _on_anchor_visibility_changed(self, *_args: tuple[Any], **_kwargs: dict[str, Any]) -> None:
        """
        Copy the anchor's peg board visibility and redraw.

        The value is read from the anchor again and kept apart from the table's own
        visibility, which the user controls: :meth:`render` skips the table while the
        anchor is hidden.

        :param _args: Positional callback arguments, not used.
        :type _args: tuple

        :param _kwargs: Keyword callback arguments, not used.
        :type _kwargs: dict
        """

        self._anchor_is_visible = self._anchor.is_visible_pegboard
        self.pegboard.Refresh()

    # ------------------------------------------------------------------
    # Texture capture/upload
    # ------------------------------------------------------------------

    @_check_types.do
    def _regrab_texture(self) -> None:
        """
        Capture the hidden widget and upload it as this object's texture.

        A title bar drag of the sub window is first folded into the world position.
        The delta is in the host's logical pixels and has to be divided by its device
        pixel ratio and ``PIXELS_PER_MM``; applied as millimetres it made the table
        jump about (2026-09-16). ``with point:`` fires no callbacks on exit, so they
        are fired explicitly: that is what saves the position to the database.

        The upload runs inside ``pegboard.context`` because another canvas's context
        may be current, for instance when this is reached from the 3D editor through
        :meth:`refresh_wires` (an unguarded bind raised GL_INVALID_OPERATION). The
        widget's own pixel size is then copied into the scale and saved, since a
        native resize changes the widget and not the scale.
        """

        delta = self._host.sub_window_moved()
        if delta.x() or delta.y():
            self._window_dragged = True

            # delta is in the HOST's own logical pixels (see
            # PegboardTableHost.sub_window_moved) -- world units here are
            # millimeters, so it has to come back down through the same
            # devicePixelRatio/PIXELS_PER_MM scale the width/height sync
            # below uses, not be added to world-space self._position
            # directly. Confirmed 2026-09-16: applying the raw pixel
            # delta as though it were already mm inflated every drag/
            # resize step by PIXELS_PER_MM (6x), making the table "jump
            # all over the place" on a title-bar drag and making an
            # edge-resize (which also moves .pos() when dragging the
            # top/left edge) look broken the same way.
            host_dpr = self._host.devicePixelRatio()
            with self._position:
                self._position.x += (float(delta.x()) / host_dpr) / _mdi_host.PIXELS_PER_MM
                self._position.z += (float(delta.y()) / host_dpr) / _mdi_host.PIXELS_PER_MM

            # `with point:` batches the two component writes above but,
            # per Point/CallbackMixin's own docstring, does NOT fire
            # bound callbacks on __exit__ -- the caller must fire them.
            # This point is the SHARED, DB-backed point (see
            # PJTPointPegboard.point, which binds _update_point to it),
            # so this is what persists the new table position to the
            # database -- calling self._update_position directly (as
            # this used to) refreshed the OBB/AABB and the connecting
            # line but never reached _update_point, so the position was
            # never stored. _update_position is itself bound to
            # self._position (BaseVar.__init__), so it runs from here too.
            self._position._process_callbacks()  # NOQA

            self._host.reset_sub_window_position()

        rgba, width, height = self._host.grab_rgba(self._print_factor)

        with self.pegboard.context:
            GL.glBindTexture(GL.GL_TEXTURE_2D, self._texture_id)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
            GL.glTexImage2D(
                GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, width, height, 0,
                GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, rgba)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)

        self._texture_px_size = (width, height)

        # The hosted widget's own pixel size is the real source of
        # truth for this table's world-space footprint (a native
        # QMdiSubWindow resize changes ITS size directly, not
        # self._scale) -- keep them in sync, and persist to the DB the
        # same way a drag persists position via the bound Point.
        #
        # Divides by the HOST's own devicePixelRatio (expected to be
        # 1.0 -- it's WA_DontShowOnScreen, never associated with a real
        # screen), NOT the on-screen canvas's -- those are two different
        # widgets with potentially two different ratios. World units in
        # this codebase are millimeters, not logical pixels, so the
        # result is also divided by mdi_host.PIXELS_PER_MM (see that
        # constant's own comment) -- anchored to the HOST's own logical
        # pixels specifically, same as _screen_to_panel_local's inverse
        # conversion.
        host_dpr = self._host.devicePixelRatio()
        world_w = (width / host_dpr / self._print_factor) / _mdi_host.PIXELS_PER_MM
        world_h = (height / host_dpr / self._print_factor) / _mdi_host.PIXELS_PER_MM
        if (self._scale.x, self._scale.z) != (world_w, world_h):
            with self._scale:
                self._scale.x = world_w
                self._scale.z = world_h

            # leaving the block fires none: without this the pick boxes keep the old size
            self._scale._process_callbacks()  # NOQA

            self.db_obj.size = (world_w, world_h)

    @_check_types.do
    def set_print_quality(self, factor: int) -> None:
        """
        Capture the table at a multiple of its pixels, for printing.

        The finer capture stays until this is called again with 1, and every later
        capture keeps the factor, so the quad and its texture never disagree. The
        footprint does not change.

        :param factor: Pixel multiple wanted; lowered to what fits in a texture and in
                       memory (see ``mdi_host.print_factor``).
        :type factor: int
        """

        self._print_factor = _mdi_host.print_factor(self._host.sub_window.size(), factor)
        self._regrab_texture()

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the captured widget on the table's quad, then the connecting line.

        Nothing is drawn while the table or its anchor is hidden. The selection ring
        is drawn first. The quad goes through :meth:`_render_geometry` with
        ``shaders.texture`` and the depth test set to always pass: the draw order is
        not sorted by depth, so ``GL_LESS`` alone left the table under objects drawn
        before it.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        if not self.is_visible:
            return

        if not self._anchor_is_visible:
            return

        if self._vbo is None:
            return

        self._aabb_manager.mark_visible(self._aabb_index)
        self._obb_manager.mark_visible(self._obb_index)

        # Bumped only once this table has cleared every early-return
        # above and is actually about to draw -- a hidden/anchor-hidden/
        # not-yet-textured table never reaches here, so it never claims a
        # render_id it didn't earn (see _render_id_counter's own comment,
        # and object_picker.find_object's tie-break that reads this).
        Table._render_id_counter += 1
        self.render_id = Table._render_id_counter

        # Drawn BEFORE the table's own quad, not after -- see
        # _render_selection_border's own docstring for why: it's a
        # solid-green rounded quad slightly LARGER than the table on
        # every side, and the table's own opaque, GL_ALWAYS-forced draw
        # right below completely overwrites its center, leaving only a
        # ring of it visible -- no separate ring/outline math needed.
        if self.is_selected:
            self._render_selection_border(shaders)

        GL.glActiveTexture(GL.GL_TEXTURE0)
        GL.glBindTexture(GL.GL_TEXTURE_2D, self._texture_id)

        # This table must always render on top of ordinary scene
        # geometry -- TABLE_DEPTH_Y's elevated Y only wins the normal
        # GL_LESS depth test against whatever renders AFTER this call in
        # the same frame; anything drawn BEFORE it (this frame's
        # per-object draw order is whatever _draw_scene's own object
        # list happens to be, not depth-sorted) already occupies the
        # color+depth buffers, and GL_LESS alone can't retroactively
        # win against that. Confirmed 2026-09-16: the table still
        # rendered under ordinary objects even while unselected (so not
        # the earlier is_opaque/deferred-translucent-pass issue).
        # GL_ALWAYS for just this one draw guarantees it wins regardless
        # of where it fell in this frame's draw order, while still
        # writing its own (correctly elevated) depth -- restored to
        # GL_LESS immediately after, so the connecting line/selection
        # border right below (and anything drawn later this frame) are
        # still tested normally against that now-written depth.
        GL.glDepthFunc(GL.GL_ALWAYS)
        with shaders.texture:
            # Square top corners (the native chrome's own real rounding
            # already shows through there via WA_TranslucentBackground,
            # so 0 here just leaves that alone), rounded bottom corners
            # -- explicitly set (not left unset) since shaders.texture
            # is the SAME GL program _render_selection_border uses, and
            # uniform values persist across draw calls until set again.
            shaders.texture.quad_size_px = self._texture_px_size
            radius = _BOTTOM_CORNER_RADIUS_PX * self._print_factor
            shaders.texture.corner_radius_px = (0.0, 0.0, radius, radius)
            shaders.texture.ring_thickness_px = 0.0
            shaders.texture.bottom_corner_trim_px = 0.0
            self._render_geometry(shaders.texture)
        GL.glDepthFunc(GL.GL_LESS)

        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)

        self._render_connector(shaders)

    @_check_types.do
    def _render_connector(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the line from the anchor to the table.

        This object's VBO, position, angle, scale and material are pointed at the line,
        the inherited render is called, and they are put back. ``is_selected`` is
        cleared for that call because the ``material`` property otherwise returns the
        translucent selected material, which drew the line on top of the table; the
        line's black or glowing green material is picked from the saved flag instead.
        Nothing is drawn without an anchor.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        if self._anchor_position is None or self._connector_scale is None:
            return

        real_vbo, real_position, real_angle, real_scale, real_material = (
            self._vbo, self._position, self._angle, self._scale, self._material)

        real_is_selected = self._is_selected

        self._vbo = self._connector_vbo
        self._position = self._connector_position
        self._angle = self._connector_angle
        self._scale = self._connector_scale
        self._material = self._connector_selected_material if real_is_selected else self._connector_material

        # BaseVar.material is a PROPERTY that returns self._selected_
        # material whenever self._is_selected is True, ignoring
        # self._material entirely -- so while this whole table is
        # selected, the swap above had no effect and super().render()
        # picked up the table's own translucent "selected" highlight
        # material instead of the connector's real opaque black one.
        # That alpha-blended draw is what put the line on TOP of the
        # table's own opaque quad regardless of their actual Y depth,
        # and (GL blend state not otherwise reset before whatever
        # renders next) is also the likely cause of other objects
        # appearing to render on top of the table -- confirmed
        # 2026-09-16. Temporarily clearing is_selected for this one
        # nested render call routes material back to self._material
        # (the connector's own), same as it would for an unselected
        # table. (A selected table's glow green was picked above, from the
        # saved flag, not through that property.)
        self._is_selected = False

        super().render(shaders)

        self._is_selected = real_is_selected
        self._vbo, self._position, self._angle, self._scale, self._material = (
            real_vbo, real_position, real_angle, real_scale, real_material)

    @_check_types.do
    def _render_selection_border(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw an opaque green rounded ring just outside the table's quad.

        It is drawn through ``shaders.texture`` with a 1x1 green texture, to reuse
        that shader's rounded rectangle clip. It is a real ring rather than a filled
        quad left showing round the table, so it does not depend on what the table's
        quad covers. Its thickness is in world millimetres, so it scales with the
        zoom.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        thickness = _BORDER_THICKNESS_MM

        # Outer boundary sits exactly `thickness` beyond the table's
        # own true footprint; ringThicknessPx then keeps only the
        # `thickness`-wide band just inside that boundary, which lands
        # exactly on the table's own edge.
        position = _point.Point(
            self._position.x - thickness,
            self._position.y + _BORDER_DEPTH_OFFSET,
            self._position.z)
        scale = _point.Point(
            self._scale.x + (2.0 * thickness), 1.0,
            self._scale.z + (2.0 * thickness))

        angle = _rectangle.create_vbo_based().render_angle(self._border_angle)

        GL.glActiveTexture(GL.GL_TEXTURE0)
        GL.glBindTexture(GL.GL_TEXTURE_2D, self._border_texture_id)

        GL.glDepthFunc(GL.GL_ALWAYS)
        with shaders.texture:
            shaders.texture.quad_size_px = (scale.x, scale.z)
            shaders.texture.corner_radius_px = _BORDER_CORNER_RADIUS_MM
            shaders.texture.ring_thickness_px = thickness
            # Explicitly zeroed -- shaders.texture is the SAME GL
            # program the table's own draw uses, and uniform values
            # persist across draw calls (this one runs first each
            # frame, so without this it would inherit whatever the
            # table's own bottom_corner_trim_px was left at from the
            # PREVIOUS frame).
            shaders.texture.bottom_corner_trim_px = 0.0
            _rectangle.create_vbo_based().render(shaders.texture, position, angle, scale, None)
        GL.glDepthFunc(GL.GL_LESS)

        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)

    # ------------------------------------------------------------------
    # Interaction -- only while this table is the selected object (see
    # module docstring).
    # ------------------------------------------------------------------

    @_check_types.do
    def _table_screen_rect(self) -> tuple[float, float, float, float]:
        """
        Get the table's rectangle on screen from its live position and scale.

        The quad is anchored on its left edge in X but centred in Z, so X runs from
        ``position.x`` to ``position.x + scale.x`` (treating X as centred put hover
        highlights columns away). ``camera.world_to_screen`` works in device pixels,
        while mouse positions are logical pixels, so the result is divided by the
        device pixel ratio. A screen Point uses ``x`` and ``y``; a world Point uses
        ``x`` and ``z``.

        :returns: ``(left, top, right, bottom)`` in logical canvas pixels.
        :rtype: tuple[float, float, float, float]
        """

        half_h = self._scale.z / 2.0

        camera = self.pegboard.camera
        dpr = camera.canvas.devicePixelRatio()

        corner1 = camera.world_to_screen(
            _point.Point(self._position.x, 0.0, self._position.z - half_h))
        corner2 = camera.world_to_screen(
            _point.Point(self._position.x + self._scale.x, 0.0, self._position.z + half_h))

        x1, y1 = corner1.x / dpr, corner1.y / dpr
        x2, y2 = corner2.x / dpr, corner2.y / dpr

        return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))

    @_check_types.do
    def _point_in_table_rect(self, screen_pos: _point.Point) -> bool:
        """
        Test whether a screen position is inside the table's rectangle.

        :param screen_pos: Position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: True if inside, edges included.
        :rtype: bool
        """

        left, top, right, bottom = self._table_screen_rect()
        return left <= screen_pos.x <= right and top <= screen_pos.y <= bottom

    @_check_types.do
    def _point_in_header(self, screen_pos: _point.Point) -> bool:
        """
        Test whether a screen position is over the table's column header.

        :param screen_pos: Position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: True if over the header.
        :rtype: bool
        """

        if not self._point_in_table_rect(screen_pos):
            return False

        panel_local = self._screen_to_panel_local(screen_pos)
        header = self._host.table.horizontalHeader()
        local_point = header.mapFrom(self._host, panel_local.toPoint())

        return header.rect().contains(local_point)

    @_check_types.do
    def _show_column_picker(self, screen_pos: _point.Point) -> None:
        """
        Open the column checklist inside the hosted table.

        It is a plain child of the table, so it is captured into the same texture, and
        is kept within the table's bounds.

        :param screen_pos: Where to open it, in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`
        """

        panel_local = self._screen_to_panel_local(screen_pos)
        table = self._host.table
        table_pos = table.mapFrom(self._host, panel_local.toPoint())

        table.show_column_picker(table_pos)

    @_check_types.do
    def _screen_to_world(self, screen_pos: _point.Point) -> _point.Point:
        """
        Convert logical canvas pixels to a world position.

        :param screen_pos: Position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: World position.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        camera = self.pegboard.camera
        dpr = camera.canvas.devicePixelRatio()
        device_screen_pos = _point.Point(screen_pos.x * dpr, screen_pos.y * dpr)
        return camera.screen_to_world(device_screen_pos)

    @_check_types.do
    def _resize_zone_at(self, screen_pos: _point.Point) -> tuple[str | None, str | None] | None:
        """
        Find which part of the resize grab margin a position is in.

        The margin of ``_RESIZE_HIT_MARGIN_MM`` surrounds the footprint and is wider
        than the visible ring on purpose, so corners can be hit. The test is done in
        world space, which avoids the camera's flip between screen Y and world Z.

        :param screen_pos: Position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: ``(x_edge, z_edge)``, each ``'min'``, ``'max'`` or None, naming the
                  edges the position is beyond; both set at a corner. None inside the
                  footprint or beyond the margin.
        :rtype: tuple[str | None, str | None] | None
        """

        world_pos = self._screen_to_world(screen_pos)

        thickness = _RESIZE_HIT_MARGIN_MM
        min_x = self._position.x
        max_x = self._position.x + self._scale.x
        min_z = self._position.z - (self._scale.z / 2.0)
        max_z = self._position.z + (self._scale.z / 2.0)

        if not (min_x - thickness <= world_pos.x <= max_x + thickness and
                min_z - thickness <= world_pos.z <= max_z + thickness):
            return None

        if min_x <= world_pos.x <= max_x and min_z <= world_pos.z <= max_z:
            return None

        x_edge = None
        if world_pos.x < min_x:
            x_edge = 'min'
        elif world_pos.x > max_x:
            x_edge = 'max'

        z_edge = None
        if world_pos.z < min_z:
            z_edge = 'min'
        elif world_pos.z > max_z:
            z_edge = 'max'

        if x_edge is None and z_edge is None:
            return None

        return (x_edge, z_edge)

    @_check_types.do
    def _set_resize_cursor(self, zone: tuple[str | None, str | None] | None) -> None:
        """
        Show the resize cursor of a zone, or release it.

        The override is only released if this object set it, so it does not fight the
        cursors announced by the hosted widgets (:meth:`_on_cursor_changed`).

        :param zone: Zone from :meth:`_resize_zone_at`, or None to release the cursor.
        :type zone: tuple[str | None, str | None] | None
        """

        canvas = self.pegboard.camera.canvas

        if zone is None:
            if self._resize_cursor_active:
                canvas.unsetCursor()
                self._resize_cursor_active = False
            return

        shape = _RESIZE_CURSOR_FOR_ZONE.get(zone)
        if shape is None:
            return

        canvas.setCursor(QtGui.QCursor(shape))
        self._resize_cursor_active = True

    @_check_types.do
    def _start_resize(self, zone: tuple[str | None, str | None]) -> None:
        """
        Begin a resize drag, freezing the edges opposite the grabbed ones.

        Every later :meth:`_apply_resize` measures from the frozen edges, so changes
        do not compound from frame to frame.

        :param zone: Zone from :meth:`_resize_zone_at`.
        :type zone: tuple[str | None, str | None]
        """

        x_edge, z_edge = zone
        self._resize_zone = zone

        if x_edge == 'min':
            self._resize_fixed_x = self._position.x + self._scale.x
        elif x_edge == 'max':
            self._resize_fixed_x = self._position.x
        else:
            self._resize_fixed_x = None

        if z_edge == 'min':
            self._resize_fixed_z = self._position.z + (self._scale.z / 2.0)
        elif z_edge == 'max':
            self._resize_fixed_z = self._position.z - (self._scale.z / 2.0)
        else:
            self._resize_fixed_z = None

    @_check_types.do
    def _apply_resize(self, screen_pos: _point.Point) -> None:
        """
        Resize to follow the pointer during a resize drag.

        The new footprint is measured from the frozen edges and kept at least
        ``_MIN_TABLE_SIZE_MM``. The position is updated, the real sub window is
        resized to match and the texture is captured again, which also settles the
        scale on the size the widget actually took.

        :param screen_pos: Pointer position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`
        """

        world_pos = self._screen_to_world(screen_pos)
        x_edge, z_edge = self._resize_zone

        if x_edge == 'min':
            new_width = max(_MIN_TABLE_SIZE_MM, self._resize_fixed_x - world_pos.x)
            new_x = self._resize_fixed_x - new_width
        elif x_edge == 'max':
            new_width = max(_MIN_TABLE_SIZE_MM, world_pos.x - self._resize_fixed_x)
            new_x = self._resize_fixed_x
        else:
            new_width = self._scale.x
            new_x = self._position.x

        if z_edge == 'min':
            new_height = max(_MIN_TABLE_SIZE_MM, self._resize_fixed_z - world_pos.z)
            new_center_z = self._resize_fixed_z - (new_height / 2.0)
        elif z_edge == 'max':
            new_height = max(_MIN_TABLE_SIZE_MM, world_pos.z - self._resize_fixed_z)
            new_center_z = self._resize_fixed_z + (new_height / 2.0)
        else:
            new_height = self._scale.z
            new_center_z = self._position.z

        with self._position:
            self._position.x = new_x
            self._position.z = new_center_z
        self._position._process_callbacks()  # NOQA

        width_px = max(1, int(new_width * _mdi_host.PIXELS_PER_MM))
        height_px = max(1, int(new_height * _mdi_host.PIXELS_PER_MM))
        self._host.sub_window.resize(width_px, height_px)

        self._regrab_texture()

    @_check_types.do
    def _screen_to_panel_local(self, screen_pos: _point.Point) -> QtCore.QPointF:
        """
        Convert logical canvas pixels to a point in the host's own frame.

        The pixels are turned into a world position (in device pixels for
        ``camera.screen_to_world``), the offset from the quad's top left corner is
        scaled by ``PIXELS_PER_MM``, and the result is shifted by
        ``SUB_WINDOW_ANCHOR``, since the sub window rests part way into the oversized
        hidden area. Without that shift ``childAt`` found no widgets at all. Every
        caller passes the result to ``childAt`` or ``mapFrom`` on the host.

        :param screen_pos: Position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: Position in the host's frame.
        :rtype: :class:`~PySide6.QtCore.QPointF`
        """

        camera = self.pegboard.camera
        dpr = camera.canvas.devicePixelRatio()

        device_screen_pos = _point.Point(screen_pos.x * dpr, screen_pos.y * dpr)
        world_pos = camera.screen_to_world(device_screen_pos)

        top_left_x = self._position.x
        top_left_z = self._position.z - (self._scale.z / 2.0)

        content_x = (world_pos.x - top_left_x) * _mdi_host.PIXELS_PER_MM
        content_y = (world_pos.z - top_left_z) * _mdi_host.PIXELS_PER_MM

        anchor = _mdi_host.SUB_WINDOW_ANCHOR
        return QtCore.QPointF(content_x + anchor.x(), content_y + anchor.y())

    @_check_types.do
    def _on_cursor_changed(self, cursor: QtGui.QCursor) -> None:
        """
        Put a cursor announced by the hosted widget on the canvas.

        :param cursor: Cursor of the widget.
        :type cursor: :class:`~PySide6.QtGui.QCursor`
        """

        self.pegboard.camera.canvas.setCursor(cursor)
        self._hover_cursor_active = True

    @_check_types.do
    def _mirror_cursor(self, target: QtWidgets.QWidget) -> None:
        """
        Make the canvas cursor match the widget under the pointer.

        The hosted widgets only announce a change of their own cursor, never that the
        pointer left them, so the header's resize cursor stayed over the table body.
        ``QWidget.cursor`` falls back to the parent's, so reading the hover target
        after each move gives the effective cursor.

        :param target: Widget under the pointer.
        :type target: :class:`~PySide6.QtWidgets.QWidget`
        """

        canvas = self.pegboard.camera.canvas
        cursor = target.cursor()

        if cursor.shape() == QtCore.Qt.CursorShape.ArrowCursor:
            self._reset_hover_cursor()
            return

        canvas.setCursor(cursor)
        self._hover_cursor_active = True

    @_check_types.do
    def _reset_hover_cursor(self) -> None:
        """
        Release a cursor that a hosted widget put on the canvas.

        Does nothing unless this object set it, and leaves a resize cursor in place.
        """

        if not self._hover_cursor_active:
            return

        self._hover_cursor_active = False
        if not self._resize_cursor_active:
            self.pegboard.camera.canvas.unsetCursor()

    @_check_types.do
    def _on_close_requested(self) -> None:
        """
        Hide the table when its close button is pressed.
        """

        self.is_visible = False

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Select or deselect the table and take or give up mouse input.

        While selected it is the editor's active handler for the whole time, not only
        during a press: a move without a button is sent only to the active handler, so
        arming on press alone broke hovering and made the wheel zoom the camera. Use
        :attr:`_press_target`, not the handler, to tell a drag from a hover.

        ``_is_opaque`` is forced back to 1. The translucent selection color would
        otherwise send the table through the deferred pass with depth writes off,
        where other objects and the connecting line drew over it.

        :param flag: True to select.
        :type flag: bool
        """

        super().set_selected(flag)
        self._swallow_release = False

        # BaseVar.set_selected sets self._is_opaque from self.
        # _selected_material.is_opaque -- Config.editor_pegboard.
        # selected_color has alpha 0.25, so selecting ANY pegboard
        # object normally flags it translucent. CanvasBase's shared
        # render loop routes a translucent SELECTED object through a
        # special deferred pass (glDepthMask(GL_FALSE) for its entire
        # render() call, meant for a 3D object's translucent outer
        # shell) -- wrong for this table, which never actually uses
        # that translucent highlight at all (see _render_selection_
        # border's own docstring: selection is shown as an opaque green
        # frame instead). With depth writes disabled for the whole
        # render() call, neither the table's own texture quad nor the
        # connecting line left real depth behind for each other or for
        # whatever rendered next to test against -- confirmed 2026-09-16
        # as "other objects/the connecting line still render on top of
        # the table" even after _render_connector's own material fix.
        # Forcing is_opaque back to 1 keeps this table on the normal,
        # non-deferred opaque render path regardless of selection.
        self._is_opaque[0] = 1

        if flag:
            self._active_handler = _TABLE_HANDLER
            self.pegboard.editor.active_handler_obj = self
        else:
            self._active_handler = None
            if self.pegboard.editor.active_handler_obj is self:
                self.pegboard.editor.active_handler_obj = None
            self._abort_press()
            self._host.table.close_column_picker()
            self._end_wire_drag()
            self._reset_hover_cursor()
            self._clear_hover()
            self._set_resize_cursor(None)
            self._resize_zone = None
            self._resize_fixed_x = None
            self._resize_fixed_z = None

    @property
    @_check_types.do
    def placement_position(self) -> _Union["_point.Point", None]:
        """
        The table's position while it is being moved or resized.

        :returns: The point, or ``None`` when there is none to show.
        :rtype: :class:`~harness_designer.geometry.point.Point` or None
        """

        if self._resize_zone is not None or (self._window_dragged and self._press_target is not None):
            return self._position

        return None

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None],
    ) -> bool:
        """
        Forward mouse input to the hidden widget while the table is selected.

        A press or move in the grab margin resizes the table, a right click on the
        header opens the column checklist, and a press on a wire row that moves far
        enough drags the wire out. Events outside the table that belong to no drag are
        not consumed.

        :param last_pos: Previous mouse position.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Current mouse position.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse moved since the button went down.
        :type had_motion: bool

        :param interaction_type: Kind of mouse event.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse, or None.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: True if the event was consumed.
        :rtype: bool
        """

        if not self.is_selected:
            return False

        Interaction = _interaction.MouseInteraction

        if interaction_type == Interaction.LEFT_DOWN:
            self._window_dragged = False
            zone = self._resize_zone_at(current_pos)
            if zone is not None:
                self._host.table.close_column_picker()
                self._start_resize(zone)
                return True

            if not self._point_in_table_rect(current_pos):
                return False

            self._dispatch_press(current_pos)

            # A press that landed on a wire row may turn into a drag of that
            # wire (see _begin_wire_drag); anything else (the header, a scroll
            # bar, a click that only closed the column picker) cannot.
            self._wire_press_wire_id = None
            self._wire_press_pos = None
            if self._press_target is not None:
                self._wire_press_wire_id = self._wire_at(current_pos)
                self._wire_press_pos = current_pos

            return True

        if interaction_type == Interaction.LEFT_DCLICK:
            if not self._point_in_table_rect(current_pos):
                return False

            self._dispatch_double_click(current_pos)
            return True

        # Right-click on the column header -> the show/hide-columns
        # checklist. Nothing else forwards a right button into the
        # hidden widget, so its own customContextMenuRequested never
        # fires -- this asks for the popup directly instead.
        if interaction_type == Interaction.RIGHT_DOWN:
            return self._point_in_header(current_pos)

        if interaction_type == Interaction.RIGHT_UP:
            if had_motion or not self._point_in_header(current_pos):
                return False

            self._show_column_picker(current_pos)
            return True

        if interaction_type == Interaction.MOVE:
            if self._resize_zone is not None:
                self._apply_resize(current_pos)
                return True

            if self._wire_drag_active:
                self._update_wire_drag(current_pos)
                return True

            if self._press_target is not None:
                if self._wire_press_wire_id is not None and self._wire_drag_started(current_pos):
                    self._begin_wire_drag(current_pos)
                    return True

                self._dispatch_drag_move(current_pos)
                return True

            # Not dragging -- the green selection border's own ring is
            # a resize handle (see _resize_zone_at); show the matching
            # cursor there and consume the event (blocking camera pan)
            # without forwarding anything into the hidden widget.
            zone = self._resize_zone_at(current_pos)
            if zone is not None:
                self._set_resize_cursor(zone)
                self._clear_hover()
                return True

            self._set_resize_cursor(None)

            # Forward as hover as long as the cursor is still within
            # the table's own rect, so native hover feedback (resize
            # cursors, button glow) works even without a button held.
            # Outside it, clear any stale hover and let this event fall
            # through to the default handling (camera pan, etc.)
            # unconsumed.
            if self._point_in_table_rect(current_pos):
                self._dispatch_hover(self._screen_to_panel_local(current_pos))
                return True

            self._reset_hover_cursor()
            self._clear_hover()
            return False

        if interaction_type == Interaction.LEFT_UP:
            if self._wire_drag_active:
                self._finish_wire_drag(current_pos)
                return True

            self._wire_press_wire_id = None
            self._wire_press_pos = None

            if self._swallow_release:
                self._swallow_release = False
                return True

            if self._resize_zone is not None:
                self._resize_zone = None
                self._resize_fixed_x = None
                self._resize_fixed_z = None
                return True

            if self._press_target is None:
                return False

            self._dispatch_release(current_pos)
            return True

        if interaction_type == Interaction.CANCEL:
            if self._wire_drag_active:
                self._end_wire_drag()
                return True

            if self._resize_zone is not None:
                # Abort the in-progress resize at whatever size/
                # position it had reached -- matches CANCEL's own
                # press/drag handling below (undo the grab, not the
                # partial change already applied), since there's no
                # separate "pre-resize" snapshot to roll back to and
                # every MOVE up to this point already committed via
                # _apply_resize.
                self._resize_zone = None
                self._resize_fixed_x = None
                self._resize_fixed_z = None
                return True

            if self._press_target is None:
                return False

            # Abort the in-progress press/drag only -- selection (and
            # this table's own arming, see set_selected) is untouched;
            # a CANCEL means the OS/Qt broke the mouse grab mid-drag,
            # not that the user deselected the table. The widget that
            # was pressed still gets its release (see _abort_press),
            # otherwise a scroll bar keeps auto-repeating.
            self._abort_press()
            return True

        return False

    @_check_types.do
    def handle_wheel(self, mouse_pos: _point.Point, qt_wheel_event: "_event_records.WheelEvent", clicked_object: _Union["_ObjectBase", None]) -> bool:
        """
        Scroll the hidden table with the wheel while it is selected.

        Over the open column checklist, the checklist is scrolled instead.

        :param mouse_pos: Mouse position in logical canvas pixels.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param qt_wheel_event: Record of the wheel event.
        :type qt_wheel_event: :class:`~harness_designer.event_records.WheelEvent`

        :param clicked_object: Object under the mouse, or None.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: True if the table took the wheel.
        :rtype: bool
        """

        if not self.is_selected:
            return False

        if not self._point_in_table_rect(mouse_pos):
            return False

        panel_local = self._screen_to_panel_local(mouse_pos)
        target = self._host.table.viewport()

        # Over the open column checklist, scroll IT, not the table --
        # delivered to its scroll-area viewport specifically, since a
        # synthetic wheel sent to whatever child is under the cursor
        # (checkbox, scrollbar, frame margin) doesn't propagate up to
        # the scroll area.
        under_cursor = self._host.childAt(panel_local.toPoint())
        picker_viewport = self._host.table.picker_scroll_viewport()
        if picker_viewport is not None and self._host.table.picker_contains(under_cursor):
            target = picker_viewport

        local_point = target.mapFrom(self._host, panel_local.toPoint())
        global_point = target.mapToGlobal(local_point)

        wheel = qt_wheel_event.to_qt(QtCore.QPointF(local_point), QtCore.QPointF(global_point))
        QtWidgets.QApplication.sendEvent(target, wheel)

        # Scrolling moves content under a cursor that hasn't itself
        # moved -- refresh hover state at the same screen position too
        # (see the scratch prototype's own wheelEvent for why).
        self._dispatch_hover(panel_local)

        self._regrab_texture()
        return True

    # ------------------------------------------------------------------
    # Dragging a wire row out of this table onto a concentric section
    # widget (see wire_drop for why this is not a Qt drag)
    # ------------------------------------------------------------------

    @_check_types.do
    def _wire_at(self, screen_pos: _point.Point) -> bytes | None:
        """
        Get the wire whose selected row is under the pointer.

        Called just after a press was forwarded, which selects the row it lands on.

        :param screen_pos: Position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: The wire id, or None over the header, a scroll bar, empty space, the
                  frame or a row that is not selected.
        :rtype: bytes | None
        """

        table = self._host.table
        viewport = table.viewport()
        local = viewport.mapFrom(self._host, self._screen_to_panel_local(screen_pos).toPoint())

        if not viewport.rect().contains(local):
            return None

        index = table.indexAt(local)
        if not index.isValid():
            return None

        if not table.selectionModel().isRowSelected(index.row()):
            return None

        return table.selected_wire_id()

    @_check_types.do
    def _wire_drag_started(self, screen_pos: _point.Point) -> bool:
        """
        Test whether a press on a wire row has moved far enough to be a drag.

        :param screen_pos: Pointer position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: True once the distance reaches ``_WIRE_DRAG_THRESHOLD_PX``.
        :rtype: bool
        """

        origin = self._wire_press_pos
        return float(np.hypot(screen_pos.x - origin.x, screen_pos.y - origin.y)) >= _WIRE_DRAG_THRESHOLD_PX

    @_check_types.do
    def _begin_wire_drag(self, screen_pos: _point.Point) -> None:
        """
        Turn a press on a wire row into a drag of that wire.

        The table's own press is released first, where it began, as the click it would
        otherwise have been, so the table is left in a clean state.

        :param screen_pos: Pointer position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`
        """

        self._dispatch_release(self._wire_press_pos)
        self._wire_drag_active = True
        self._update_wire_drag(screen_pos)

    @_check_types.do
    def _update_wire_drag(self, screen_pos: _point.Point) -> None:
        """
        Follow a wire drag.

        The drop target under the pointer is highlighted, the one left is cleared, and
        the cursor shows whether the wire can be dropped there.

        :param screen_pos: Pointer position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`
        """

        target = _wire_drop.target_at(screen_pos)

        if target is not self._wire_drop_target:
            if self._wire_drop_target is not None:
                self._wire_drop_target.set_wire_drop_hover(False)

            self._wire_drop_target = target
            if target is not None:
                target.set_wire_drop_hover(True)

        shape = QtCore.Qt.CursorShape.ForbiddenCursor
        if target is not None:
            shape = QtCore.Qt.CursorShape.DragCopyCursor

        self.pegboard.camera.canvas.setCursor(QtGui.QCursor(shape))
        self._wire_drag_cursor_active = True

    @_check_types.do
    def _finish_wire_drag(self, screen_pos: _point.Point) -> None:
        """
        Give the wire to the drop target under the pointer, if any, and end the drag.

        :param screen_pos: Release position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`
        """

        wire_id = self._wire_press_wire_id
        target = _wire_drop.target_at(screen_pos)

        self._end_wire_drag()

        if target is not None:
            target.accept_wire_drop(wire_id)

    @_check_types.do
    def _end_wire_drag(self) -> None:
        """
        Drop the drag's state, target highlight and cursor.

        Safe to call when no wire is being dragged.
        """

        if self._wire_drop_target is not None:
            self._wire_drop_target.set_wire_drop_hover(False)
            self._wire_drop_target = None

        if self._wire_drag_cursor_active:
            self._wire_drag_cursor_active = False
            self.pegboard.camera.canvas.unsetCursor()

        self._wire_drag_active = False
        self._wire_press_wire_id = None
        self._wire_press_pos = None

    # ------------------------------------------------------------------
    # Synthetic event dispatch -- ported from the scratch prototype's
    # QTableTextureCanvas, same technique, different coordinate source.
    # ------------------------------------------------------------------

    @_check_types.do
    def _dispatch_hover(self, panel_local: QtCore.QPointF,
                        modifiers: QtCore.Qt.KeyboardModifier = QtCore.Qt.KeyboardModifier.NoModifier) -> None:
        """
        Send a mouse move without a button to the widget under a point.

        A leave and an enter event are sent when the widget under the pointer changes.
        A point over no child is over the sub window's title bar or border, so the sub
        window gets the event; sending it to the host instead made edge handling
        unreachable.

        :param panel_local: Position in the host's frame.
        :type panel_local: :class:`~PySide6.QtCore.QPointF`

        :param modifiers: Keyboard modifiers of the event.
        :type modifiers: :class:`~PySide6.QtCore.Qt.KeyboardModifier`
        """

        point = panel_local.toPoint()
        target = self._host.childAt(point)
        if target is None:
            # Every caller of _dispatch_hover/_dispatch_press/
            # _dispatch_double_click already confirmed (via
            # _point_in_table_rect) that this point is meant to be ON
            # the table, so a childAt() miss here means the point landed
            # on the sub-window's own title bar/border chrome -- not
            # covered by any nested child widget, but still part of
            # self._host.sub_window's own geometry -- not genuinely off
            # the whole panel. Falling back to self._host (the QMdiArea
            # itself) sent the event to the wrong widget entirely: a
            # click on the QMdiArea's own background does nothing, so
            # edge/corner resize (a target only a few pixels wide,
            # unlike the title bar's much more forgiving strip) could
            # never engage at all whenever rounding put the point even
            # slightly outside a nested child's rect. self._host.
            # sub_window is the correct fallback -- its own mouse
            # handling does the real move/resize edge hit-testing from
            # there.
            target = self._host.sub_window

        local_point = target.mapFrom(self._host, point)
        global_point = target.mapToGlobal(local_point)

        if target is not self._hover_target:
            if self._hover_target is not None:
                QtWidgets.QApplication.sendEvent(
                    self._hover_target, QtCore.QEvent(QtCore.QEvent.Type.Leave))

            enter = QtGui.QEnterEvent(
                QtCore.QPointF(local_point), QtCore.QPointF(global_point), QtCore.QPointF(global_point))
            QtWidgets.QApplication.sendEvent(target, enter)
            self._hover_target = target

        move = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseMove, QtCore.QPointF(local_point), QtCore.QPointF(global_point),
            QtCore.Qt.MouseButton.NoButton, QtCore.Qt.MouseButton.NoButton, modifiers)
        QtWidgets.QApplication.sendEvent(target, move)

        self._mirror_cursor(target)
        self._regrab_texture()

    @_check_types.do
    def _clear_hover(self) -> None:
        """
        Send a leave event to the hovered widget, if any, and capture the texture.
        """

        if self._hover_target is None:
            return

        QtWidgets.QApplication.sendEvent(
            self._hover_target, QtCore.QEvent(QtCore.QEvent.Type.Leave))
        self._hover_target = None
        self._regrab_texture()

    @_check_types.do
    def _close_picker_on_outside_click(self, target: QtWidgets.QWidget) -> bool:
        """
        Close the column checklist when a press lands outside it.

        The checklist is a plain child widget, not a popup, so Qt will not dismiss it.
        Only the checklist closes and the table stays selected; the matching release
        is swallowed too (:attr:`_swallow_release`), or the canvas would take it as an
        unclaimed click and deselect the table. A click off the table never gets here:
        it deselects the table, which closes the checklist in :meth:`set_selected`.

        :param target: The widget the press landed on.
        :type target: :class:`~PySide6.QtWidgets.QWidget`

        :returns: True if the click was used to close the checklist.
        :rtype: bool
        """

        table = self._host.table
        if not table.has_column_picker or table.picker_contains(target):
            return False

        table.close_column_picker()
        self._swallow_release = True
        return True

    @_check_types.do
    def _dispatch_press(self, screen_pos: _point.Point) -> None:
        """
        Send a left button press to the widget under the pointer.

        A move is sent to the widget first: ``QMdiSubWindow`` decides what a press
        does from the control last hovered, not from the press itself.

        :param screen_pos: Pointer position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`
        """

        panel_local = self._screen_to_panel_local(screen_pos)
        point = panel_local.toPoint()
        target = self._host.childAt(point)
        if target is None:
            # See _dispatch_hover's own comment on why self._host.
            # sub_window, not self._host, is the correct fallback here.
            target = self._host.sub_window

        if self._close_picker_on_outside_click(target):
            return

        local_point = target.mapFrom(self._host, point)
        global_point = target.mapToGlobal(local_point)

        self._press_target = target
        self._press_local = local_point

        # A MouseMove to the target's own position must reach it before
        # the press -- QMdiSubWindow's mouseReleaseEvent (and the drag-
        # operation mousePressEvent arms) reads hoveredSubControl,
        # established only by a preceding hover move, not by the press
        # itself (confirmed empirically against Qt's own
        # qmdisubwindow.cpp source while building the scratch
        # prototype).
        hover = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseMove, QtCore.QPointF(local_point), QtCore.QPointF(global_point),
            QtCore.Qt.MouseButton.NoButton, QtCore.Qt.MouseButton.NoButton,
            QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(target, hover)

        press = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonPress, QtCore.QPointF(local_point), QtCore.QPointF(global_point),
            QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.LeftButton,
            QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(target, press)

        self._regrab_texture()

    @_check_types.do
    def _dispatch_double_click(self, screen_pos: _point.Point) -> None:
        """
        Send a left button double click to the widget under the pointer.

        :param screen_pos: Pointer position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`
        """

        panel_local = self._screen_to_panel_local(screen_pos)
        point = panel_local.toPoint()
        target = self._host.childAt(point)
        if target is None:
            # See _dispatch_hover's own comment on why self._host.
            # sub_window, not self._host, is the correct fallback here.
            target = self._host.sub_window

        if self._close_picker_on_outside_click(target):
            return

        local_point = target.mapFrom(self._host, point)
        global_point = target.mapToGlobal(local_point)

        self._press_target = target
        self._press_local = local_point

        hover = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseMove, QtCore.QPointF(local_point), QtCore.QPointF(global_point),
            QtCore.Qt.MouseButton.NoButton, QtCore.Qt.MouseButton.NoButton,
            QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(target, hover)

        dbl_click = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonDblClick, QtCore.QPointF(local_point), QtCore.QPointF(global_point),
            QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.LeftButton,
            QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(target, dbl_click)

        self._regrab_texture()

    @_check_types.do
    def _dispatch_release(self, screen_pos: _point.Point) -> None:
        """
        Send the release to the widget that took the press.

        Does nothing when no press is active.

        :param screen_pos: Pointer position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`
        """

        target = self._press_target
        if target is None:
            return

        panel_local = self._screen_to_panel_local(screen_pos)
        local_point = target.mapFrom(self._host, panel_local.toPoint())
        global_point = target.mapToGlobal(local_point)

        release = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonRelease, QtCore.QPointF(local_point), QtCore.QPointF(global_point),
            QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.NoButton,
            QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(target, release)

        self._press_target = None
        self._press_local = None

        self._regrab_texture()

    @_check_types.do
    def _abort_press(self) -> None:
        """
        End a press that the canvas will never release.

        That happens when the mouse grab is broken or the table is deselected with the
        button down. The pressed widget is sent its release at the last position it
        was given: otherwise a scroll bar keeps auto repeating, a slider keeps
        following the pointer and a header keeps its section drag. Safe to call when
        nothing is pressed.
        """

        target = self._press_target
        if target is None:
            return

        local_point = self._press_local
        self._press_target = None
        self._press_local = None

        if local_point is None:
            return

        global_point = target.mapToGlobal(local_point)

        release = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonRelease, QtCore.QPointF(local_point), QtCore.QPointF(global_point),
            QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.NoButton,
            QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(target, release)

        self._regrab_texture()

    @_check_types.do
    def _dispatch_drag_move(self, screen_pos: _point.Point) -> None:
        """
        Send a move with the left button held to the widget that took the press.

        The position is not clamped to that widget, as a real mouse grab keeps
        reporting positions outside it.

        :param screen_pos: Pointer position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`
        """

        target = self._press_target
        if target is None:
            return

        panel_local = self._screen_to_panel_local(screen_pos)

        # Deliberately mapped through self._host (NOT clamped to
        # target's own rect) -- a real drag routinely carries the
        # cursor outside the widget that grabbed it (e.g. off the top
        # or bottom of a scrollbar track), and the grabbed widget is
        # expected to keep receiving accurate positions anyway, same as
        # a real OS-level mouse grab would deliver.
        local_point = target.mapFrom(self._host, panel_local.toPoint())
        global_point = target.mapToGlobal(local_point)
        self._press_local = local_point

        move = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseMove, QtCore.QPointF(local_point), QtCore.QPointF(global_point),
            QtCore.Qt.MouseButton.NoButton, QtCore.Qt.MouseButton.LeftButton,
            QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(target, move)

        self._regrab_texture()
