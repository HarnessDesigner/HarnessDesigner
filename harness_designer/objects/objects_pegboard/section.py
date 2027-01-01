# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a concentric section widget.

:class:`Section` owns a hidden
:class:`~harness_designer.ui.concentric_section.section_host.ConcentricSectionHost`
(the cross section and wire information widget inside an off screen
``QMdiArea`` / ``QMdiSubWindow``), captures it to a GL texture and draws that
texture on its own world space quad through ``shaders.texture``. It is
modelled on :class:`~harness_designer.objects.objects_pegboard.table.Table`
(the floating wire table) and shares its technique, unit quad VBO, position
and scale handling; read that module's docstring for the long story. What
differs here:

* There is no single owning anchor. The widget belongs to a concentric
  (``pjt_pegboard_sections.concentric_id``) that a bundle and the transition
  branches it plugs into share, so it draws one connecting line
  (see :class:`_Connector`) to each: the bundle, and each of those
  transitions.
* The synthetic mouse and wheel dispatch lives in the host, which needs no GL
  and can be tested without it. This object only turns a canvas pixel into a
  point in the host's frame.
* The quad's position is its left edge in X and its vertical middle in Z
  (``shapes.rectangle.create_vbo_based``), as for the table.

As with the table, mouse input reaches the hidden widget only while this object
is selected; an unselected section behaves like any other peg board object
under the mouse.
"""

from typing import TYPE_CHECKING, Union as _Union, Any

import weakref
import numpy as np
from OpenGL import GL
from PySide6 import QtCore, QtGui

from . import base_pegboard as _base_pegboard
from . import table as _table
from . import wire_drop as _wire_drop
from ... import task_threads as _task_threads
from ...handlers import concentric_handler as _concentric_handler
from ...ui.concentric_section import packing as _packing
from ...shapes import rectangle as _rectangle
from ...shapes import cylinder as _cylinder
from ...geometry import angle as _angle
from ...geometry import point as _point
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ...ui.concentric_section import section_host as _section_host
from ...ui.pegboard_table import mdi_host as _mdi_host
from ...ui.pegboard_table import wire_table as _wire_table
from ... import color as _color
from ... import check_types as _check_types
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ... import event_records as _event_records
    from .. import ObjectBase as _ObjectBase
    from .. import pegboard_section as _pegboard_section
    from ...database.project_db import pjt_pegboard_section as _pjt_pegboard_section
    from ...database.project_db import pjt_bundle as _pjt_bundle
    from ...database.project_db import pjt_transition as _pjt_transition
    from ...gl import shaders as _shaders
    from ...ui.concentric_section import section_model as _section_model
    from ...ui.concentric_section import section_widget as _section_widget


# The wire tables' own tuned look and feel -- the selection ring, the rounded
# corners, the resize grab margin and the resize cursors -- so the two kinds of
# floating panel select, resize and stack the same way.
_BORDER_DEPTH_OFFSET = _table._BORDER_DEPTH_OFFSET  # NOQA
_BOTTOM_CORNER_RADIUS_PX = _table._BOTTOM_CORNER_RADIUS_PX  # NOQA
_BORDER_THICKNESS_MM = _table._BORDER_THICKNESS_MM  # NOQA
_RESIZE_HIT_MARGIN_MM = _table._RESIZE_HIT_MARGIN_MM  # NOQA
_BORDER_CORNER_RADIUS_MM = _table._BORDER_CORNER_RADIUS_MM  # NOQA
_BORDER_RGBA = _table._BORDER_RGBA  # NOQA
_LINE_DEPTH_Y = _table._LINE_DEPTH_Y  # NOQA
_LINE_DIAMETER = _table._LINE_DIAMETER  # NOQA
_RESIZE_CURSOR_FOR_ZONE = _table._RESIZE_CURSOR_FOR_ZONE  # NOQA
_SECTION_HANDLER = _table._TABLE_HANDLER  # NOQA

# The ring drawn round a section while a wire is dragged over it (the selection ring is green).
_DROP_RGBA = bytes([255, 170, 0, 255])

# Never resize a section smaller than this, in world mm, on either axis -- the
# cross-section and the information pane together need about this much room.
_MIN_SECTION_SIZE_MM = 40.0


@_check_types.do
def _solid_texture(rgba: bytes) -> int:
    """
    Create a 1x1 GL texture of one color, which a ring is drawn with.

    The ring is drawn through ``shaders.texture``, whose rounded rectangle clip is
    what rounds it (see ``Table._render_selection_border``). The GL context must
    be current.

    :param rgba: Four bytes, the red, green, blue and alpha of the color.
    :type rgba: bytes

    :returns: The texture name.
    :rtype: int
    """

    texture_id = GL.glGenTextures(1)
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture_id)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_NEAREST)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_NEAREST)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
    GL.glTexImage2D(
        GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, 1, 1, 0,
        GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, rgba)
    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
    return texture_id


class _Connector:
    """
    One line from an owner of the section's concentric to the section.

    The owner is its bundle, or the transition of its branch.
    :class:`Section` binds, recomputes and draws these.

    * anchor: The owner's database row.
    * position: Live point the line starts at, or None.
    * is_visible: Whether the owner is drawn.
    * callbacks: Row bindings to release on delete.
    * line_position: Position of the cylinder the line is drawn with.
    * line_angle: Angle of that cylinder.
    * line_scale: Scale of that cylinder, None until first computed.
    """

    def __init__(self, anchor: _Union["_pjt_bundle.PJTBundle", "_pjt_transition.PJTTransition"]):
        """
        Record the anchor and its current point and visibility.

        :param anchor: Bundle or transition that owns the section's concentric.
        :type anchor: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle` | :class:`~harness_designer.database.project_db.pjt_transition.PJTTransition`
        """

        self.anchor = anchor
        self.position: _Union[_point.Point, None] = anchor.position_pegboard
        self.is_visible: bool = anchor.is_visible_pegboard
        self.callbacks: list = []
        self.line_position: _Union[_point.Point, None] = None
        self.line_angle: _Union[_angle.Angle, None] = None
        self.line_scale: _Union[_point.Point, None] = None


class _PlanJob:
    """
    The packing of one section's wires: worked out on a task thread, stored on the
    main thread.

    It holds the section weakly, so a task thread can never be what drops the last
    reference to it (and with it the section's Qt host).
    """

    @_check_types.do
    def __init__(self, section: "Section", number: int, radii: tuple[float, ...]):
        """
        Record what has to be packed and for whom.

        :param section: The section that asked.
        :type section: :class:`Section`

        :param number: The section's number for this request.
        :type number: int

        :param radii: Each wire's packing radius.
        :type radii: tuple[float, ...]
        """

        self._section = weakref.ref(section)
        self._number = number
        self._radii = radii
        self._centers: tuple[tuple[float, float], ...] = ()

    @_check_types.do
    def __call__(self) -> None:
        """
        Pack the circles. Runs on a task thread and uses nothing but the radii.
        """

        self._centers, _envelope = _packing.pack_circles(self._radii)
        _task_threads.post_to_main(self._deliver)

    @_check_types.do
    def _deliver(self) -> None:
        """
        Hand the result to the section, if it is still there. Runs on the main thread.
        """

        section = self._section()

        if section is not None:
            section._apply_plan(self._number, self._radii, self._centers)  # NOQA


@capturable()
class Section(_table.PanelPickBoxMixin, _base_pegboard.BasePegboard):
    """
    Peg board view of a concentric section widget.

    Only the peg board draws it (the 3D and schematic views hold inert
    placeholders). It can be dragged by its title bar, resized through its
    selection ring, and accepts a wire dragged out of a wire table.

    Public attributes:

    * render_id: Draw order stamp shared with the wire tables, used to settle
                 picking between stacked panels; 0 until first drawn.
    """

    __dump_schema__ = (
        Attr('render_id', severity=1),
        Attr('_texture_id', severity=1),
    )

    db_obj: "_pjt_pegboard_section.PJTPegboardSection"

    # A section always wins picking against ordinary scene geometry, as it
    # always wins rendering (render()'s GL_ALWAYS), and ties with a wire table
    # are settled by render_id like two tables are.
    _pick_priority = 2

    # class-level default: set_selected can run before __init__ finishes
    _hover_cursor_active = False
    _wire_drop_hover = False
    _connectors = ()

    # set while the cable selection is changed FROM a wire table, so the widget's own cable_selected signal does not
    # send it straight back out
    _syncing_cable = False

    # Pixel multiple the texture is captured at: 1, except while printing
    _print_factor = 1

    # the number of the latest reload; a packing asked for under another number is out of date
    _plan_number = 0

    @_check_types.do
    def __init__(self, parent: "_pegboard_section.PegboardSection",
                 db_obj: "_pjt_pegboard_section.PJTPegboardSection"):
        """
        Build the quad, the hidden host and textures, and show the concentric.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.pegboard_section.PegboardSection`

        :param db_obj: Project database row of the section.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_pegboard_section.PJTPegboardSection`
        """

        width, height = db_obj.size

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

            # 0 until render() draws this section for the first time; see
            # Table._render_id_counter (shared with it, below)
            self.render_id = 0

            self._host = _section_host.ConcentricSectionHost(
                self._section_title(), width, height)
            self._texture_id = GL.glGenTextures(1)
            self._texture_px_size = (1, 1)

            # the green selection ring and the orange drop ring: 1x1 opaque
            # textures, drawn through shaders.texture for its rounded-rect
            # clip (see Table.__init__)
            self._border_texture_id = _solid_texture(_BORDER_RGBA)
            self._drop_texture_id = _solid_texture(_DROP_RGBA)
            self._border_angle = _angle.Angle()

            # the connecting lines to the bundle / transition this section belongs to: one shared cylinder mesh and
            # material, and a cached position / angle / scale per line (see Table.__init__)
            self._connector_vbo = _cylinder.create_vbo()
            self._connector_material = _materials.Plastic(_color.Color(0, 0, 0))
            # glows the same green as the selection ring while the section is selected, so the owners of a section
            # stacked on others can be followed from its lines
            self._connector_selected_material = _materials.Glowing(_color.Color(0, 255, 0))

        self._host.cursor_changed.connect(self._on_cursor_changed)
        self._host.close_requested.connect(self._on_close_requested)
        self._host.section.cable_selected.connect(self._on_cable_selected)

        self._connectors = [_Connector(anchor) for anchor in self._connector_anchors()]

        for connector in self._connectors:
            self._bind_connector(connector)

        self._recompute_connectors()

        # Resize-via-the-green-border state -- see Table's own comment: the
        # zone an in-progress resize started on and the OPPOSITE (unmoving)
        # edges, frozen at press time so a drag measures from one anchor.
        self._resize_zone: tuple[str | None, str | None] | None = None
        # set once a press on the section has moved it, for the status bar
        self._window_dragged = False
        self._resize_fixed_x: float | None = None
        self._resize_fixed_z: float | None = None
        self._resize_cursor_active = False
        self._hover_cursor_active = False

        _wire_drop.register(self)

        # shows what the concentric already holds
        self.reload()

    @_check_types.do
    def _section_title(self) -> str:
        """
        Build the title bar text from what the concentric belongs to.

        :returns: Title naming the bundle and / or the transition.
        :rtype: str
        """

        concentric = self.db_obj.concentric
        bundle = concentric.bundle
        branch = concentric.transition_branch

        if bundle is not None and branch is not None:
            return f'Concentric: {bundle.name} / {branch.transition.name}'

        if bundle is not None:
            return f'Concentric: {bundle.name}'

        if branch is not None:
            return f'Concentric: {branch.transition.name}'

        return 'Concentric twist'

    # ------------------------------------------------------------------
    # What the owner (the layout / database adapter) drives
    # ------------------------------------------------------------------

    @property
    @_check_types.do
    def widget(self) -> "_section_widget.ConcentricSectionWidget":
        """
        The hosted section widget.

        Connect to its ``cable_moved``, ``cable_move_finished`` and ``cable_selected``
        signals to save a cable's new place.

        :returns: The widget inside the hidden host.
        :rtype: :class:`~harness_designer.ui.concentric_section.section_widget.ConcentricSectionWidget`
        """

        return self._host.section

    @_check_types.do
    def set_section(self, spec: "_section_model.SectionSpec") -> None:
        """
        Show a cross section and refresh the texture.

        :param spec: Cross section to show.
        :type spec: :class:`~harness_designer.ui.concentric_section.section_model.SectionSpec`
        """

        self._host.section.set_section(spec)
        self._regrab_texture()

    @_check_types.do
    def set_wire_details(self, details: dict) -> None:
        """
        Set what the information pane shows for each wire and refresh the texture.

        :param details: Wire details keyed by cable key.
        :type details: dict
        """

        self._host.section.set_wire_details(details)
        self._regrab_texture()

    @_check_types.do
    def refresh(self) -> None:
        """
        Capture the texture again after the widget was changed from outside.
        """

        self._regrab_texture()

    @_check_types.do
    def reload(self) -> None:
        """
        Show what the section's concentric holds now.

        If two wires are still on the same spot the layout is worked out again. That
        takes seconds for a big cable, so it runs on a task thread (one for each
        section that needs it) and the section is shown again when it is done.
        """

        self._plan_number += 1
        self._show_concentric()

        concentric = self.db_obj.concentric

        if not _concentric_handler.needs_plan(concentric):
            return

        _rows, radii = _concentric_handler.plan_inputs(concentric)
        _task_threads.submit(_PlanJob(self, self._plan_number, radii), estimate=_task_threads.LONG_SECONDS)

    @_check_types.do
    def _show_concentric(self) -> None:
        """
        Put the concentric's cables and wire details, as stored, in the widget.

        They come from ``handlers.concentric_handler.build_section``.
        """

        spec, details = _concentric_handler.build_section(self.db_obj.concentric)
        self._host.section.set_section(spec)
        self._host.section.set_wire_details(details)
        self._regrab_texture()

    @_check_types.do
    def _apply_plan(self, number: int, radii: tuple[float, ...], centers: tuple[tuple[float, float], ...]) -> None:
        """
        Store and show a packing that has finished. Main thread.

        Nothing is done when it is out of date: the section has been reloaded or
        deleted since, another project has been loaded, or the concentric has been
        laid out some other way. If its wires changed without a reload, it is worked
        out again.

        :param number: The request's number.
        :type number: int

        :param radii: The radii that were packed.
        :type radii: tuple[float, ...]

        :param centers: The place of each, in the same order.
        :type centers: tuple[tuple[float, float], ...]
        """

        if number != self._plan_number:
            return

        table = self.db_obj.table

        # loading a project makes new table objects
        if table is not table.db.pjt_pegboard_sections_table:
            return

        concentric = self.db_obj.concentric

        if not _concentric_handler.needs_plan(concentric):
            return

        rows, current = _concentric_handler.plan_inputs(concentric)

        if current != radii:
            self.reload()
            return

        _concentric_handler.apply_plan(rows, centers)
        self._show_concentric()
        self.pegboard.Refresh()

    # ------------------------------------------------------------------
    # A wire dragged out of a wire table lands here (objects_pegboard.wire_drop)
    # ------------------------------------------------------------------

    @_check_types.do
    def wire_drop_contains(self, screen_pos: _point.Point) -> bool:
        """
        Test whether the pointer is over this section, for a wire being dragged.

        :param screen_pos: Pointer position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: True if the section is visible and under the pointer.
        :rtype: bool
        """

        return self.is_visible and self._point_in_rect(screen_pos)

    @_check_types.do
    def set_wire_drop_hover(self, flag: bool) -> None:
        """
        Show or hide the ring that says a wire can be dropped here.

        :param flag: True to show the ring.
        :type flag: bool
        """

        self._wire_drop_hover = flag
        self.pegboard.Refresh()

    @_check_types.do
    def accept_wire_drop(self, wire_id: bytes) -> bool:
        """
        Add a dropped wire to the section's concentric and show it.

        :param wire_id: Id of the wire row.
        :type wire_id: bytes

        :returns: False if the wire was already in the concentric.
        :rtype: bool
        """

        db = self.db_obj.table.db
        added = _concentric_handler.add_wire(db, self.db_obj.concentric, db.pjt_wires_table[wire_id])

        if added:
            self.reload()

        return added

    @_check_types.do
    def select_wire(self, wire_id: _Union[bytes, None]) -> None:
        """
        Select a wire's cable in the widget, as when picked in a wire table.

        A cable's key is its wire's row id.

        :param wire_id: Id of the wire row. None, or a wire this section does not
                        hold, clears the selection.
        :type wire_id: bytes | None
        """

        key = None

        if wire_id is not None:
            for placed in self._host.section.view().section().cables:
                if placed.cable.key == wire_id:
                    key = wire_id
                    break

        self._syncing_cable = True
        try:
            self._host.section.select(key)
        finally:
            self._syncing_cable = False

        self._regrab_texture()

    @_check_types.do
    def _on_cable_selected(self, key) -> None:
        """
        Mirror a selection made in the widget to the rest of the application.

        The wire is selected in every wire table and highlighted, with its bundle,
        branches, end parts and whole circuit, in all three editors. Ignored while the
        selection is being set from a wire table (:meth:`select_wire`).

        :param key: Id of the selected wire row, or None when the selection was
                    cleared.
        :type key: 
        """

        if self._syncing_cable:
            return

        db = self.db_obj.table.db

        if key is None:
            self.pegboard.wire_highlight.clear_all()
        elif key in db.pjt_cables_table:
            self.pegboard.wire_highlight.show_cable(self, db, key)
        else:
            self.pegboard.wire_highlight.show(self, db, key)

        _wire_table.WireTable.mirror_selection(db, key)

    # ------------------------------------------------------------------
    # Connecting lines: from the bundle / transition this section belongs to
    # ------------------------------------------------------------------

    @_check_types.do
    def _connector_anchors(self) -> list:
        """
        List what the section's concentric belongs to.

        :returns: The bundle row, if it has one, and the transition rows it belongs
                  to (``concentric_handler.connected_transitions``).
        :rtype: list
        """

        concentric = self.db_obj.concentric
        anchors = []

        bundle = concentric.bundle
        if bundle is not None:
            anchors.append(bundle)

        anchors.extend(_concentric_handler.connected_transitions(concentric))

        return anchors

    @_check_types.do
    def _bind_connector(self, connector: _Connector) -> None:
        """
        Follow an anchor's point, waypoints and visibility.

        The waypoints matter because they change which point the anchor's
        ``position_pegboard`` is (see ``Table.__init__``).

        :param connector: Connector to bind.
        :type connector: :class:`_Connector`
        """

        if connector.position is not None:
            connector.position.bind(self._on_anchor_moved)

        connector.callbacks.append(
            connector.anchor.bind(self._on_anchor_changed, 'is_visible_pegboard'))
        connector.callbacks.append(
            connector.anchor.bind(self._on_anchor_changed, 'waypoints_pegboard'))

    @_check_types.do
    def _release_connectors(self) -> None:
        """
        Unbind every connector and drop them.
        """

        for connector in self._connectors:
            if connector.position is not None:
                connector.position.unbind(self._on_anchor_moved)

            for callback in connector.callbacks:
                callback.unbind()

            connector.callbacks = []

        self._connectors = []

    @_check_types.do
    def _recompute_connectors(self) -> None:
        """
        Recompute each line's cylinder from its anchor and this section.

        Only the X and Z of the two ends are used, both placed at ``_LINE_DEPTH_Y``;
        the real points are not touched. Needed when either end moves or the section
        is resized.
        """

        if not self._connectors:
            return

        # position.x is the LEFT edge of the quad; position.z is already its middle
        centre_x = self._position.x + (self._scale.x / 2.0)

        for connector in self._connectors:
            if connector.position is None:
                continue

            p1 = _point.Point(connector.position.x, _LINE_DEPTH_Y, connector.position.z)
            p2 = _point.Point(centre_x, _LINE_DEPTH_Y, self._position.z)

            length = float(np.linalg.norm(p2.as_numpy - p1.as_numpy))

            connector.line_position = p1
            connector.line_angle = _angle.Angle.from_points(p1, p2)
            connector.line_scale = _point.Point(_LINE_DIAMETER, _LINE_DIAMETER, length)

    @_check_types.do
    def _on_anchor_moved(self, _position: _point.Point) -> None:
        """
        Recompute the lines and redraw after an anchor point moved.

        :param _position: The point that moved, not used.
        :type _position: :class:`~harness_designer.geometry.point.Point`
        """

        self._recompute_connectors()
        self.pegboard.Refresh()

    @_check_types.do
    def _on_anchor_changed(self, *_args: tuple[Any], **_kwargs: dict[str, Any]) -> None:
        """
        Re-read each anchor after its waypoints or visibility changed.

        A line whose ``position_pegboard`` now resolves to another point is rebound to
        it.

        :param _args: Positional callback arguments, not used.
        :type _args: tuple

        :param _kwargs: Keyword callback arguments, not used.
        :type _kwargs: dict
        """

        for connector in self._connectors:
            position = connector.anchor.position_pegboard

            if position is not connector.position:
                if connector.position is not None:
                    connector.position.unbind(self._on_anchor_moved)

                connector.position = position

                if position is not None:
                    position.bind(self._on_anchor_moved)

            connector.is_visible = connector.anchor.is_visible_pegboard

        self._recompute_connectors()
        self.pegboard.Refresh()

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Keep the connecting lines current whenever the section moves.

        :param position: The section's position Point.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        super()._update_position(position)
        self._recompute_connectors()

    @_check_types.do
    def _render_connectors(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw each line whose anchor is shown.

        This object's VBO, position, angle, scale and material are pointed at the line,
        the inherited render is called, and they are put back. ``is_selected`` is
        cleared for those calls so a line keeps the material chosen here: black, or
        glowing green while the section is selected.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        if not self._connectors:
            return

        real_vbo, real_position, real_angle, real_scale, real_material = (
            self._vbo, self._position, self._angle, self._scale, self._material)
        real_is_selected = self._is_selected
        self._is_selected = False
        line_material = self._connector_selected_material if real_is_selected else self._connector_material

        for connector in self._connectors:
            if not connector.is_visible or connector.line_scale is None:
                continue

            self._vbo = self._connector_vbo
            self._position = connector.line_position
            self._angle = connector.line_angle
            self._scale = connector.line_scale
            self._material = line_material

            super().render(shaders)

        self._is_selected = real_is_selected
        self._vbo, self._position, self._angle, self._scale, self._material = (
            real_vbo, real_position, real_angle, real_scale, real_material)

    # ------------------------------------------------------------------
    # Texture capture / upload
    # ------------------------------------------------------------------

    @_check_types.do
    def _regrab_texture(self) -> None:
        """
        Capture the hidden widget and upload it as this object's texture.

        A title bar drag of the hosted sub window is first folded into the world
        position, and the widget's own pixel size is then copied into the scale and
        saved, since a native resize changes the widget and not the scale. See
        ``Table._regrab_texture``.
        """

        delta = self._host.sub_window_moved()
        if delta.x() or delta.y():
            self._window_dragged = True

            # the delta is in the HOST's logical pixels; world units are mm
            host_dpr = self._host.devicePixelRatio()
            with self._position:
                self._position.x += (float(delta.x()) / host_dpr) / _section_host.PIXELS_PER_MM
                self._position.z += (float(delta.y()) / host_dpr) / _section_host.PIXELS_PER_MM

            # `with point:` does not fire the bound callbacks on exit; this is
            # the shared, DB-backed point, so firing them is what persists it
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

        # The hosted widget's own pixel size is the source of truth for the
        # world footprint (a native sub-window resize changes IT, not
        # self._scale): keep them in step and persist, as a drag persists the
        # position through the bound Point.
        host_dpr = self._host.devicePixelRatio()
        world_w = (width / host_dpr / self._print_factor) / _section_host.PIXELS_PER_MM
        world_h = (height / host_dpr / self._print_factor) / _section_host.PIXELS_PER_MM
        if (self._scale.x, self._scale.z) != (world_w, world_h):
            with self._scale:
                self._scale.x = world_w
                self._scale.z = world_h

            # leaving the block fires none: without this the pick boxes keep the old size
            self._scale._process_callbacks()  # NOQA

            self.db_obj.size = (world_w, world_h)

            # the lines end at the centre, which moved with the width
            self._recompute_connectors()

    @_check_types.do
    def set_print_quality(self, factor: int) -> None:
        """
        Capture the section at a multiple of its pixels, for printing.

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
        Draw the captured widget on the section's quad, on top of the scene.

        The selection ring (or the drop ring) is drawn first and the connecting lines
        last. The quad goes through :meth:`_render_geometry` with ``shaders.texture``,
        so the only thing particular to it is binding the texture.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        if not self.is_visible:
            return

        if self._vbo is None:
            return

        self._aabb_manager.mark_visible(self._aabb_index)
        self._obb_manager.mark_visible(self._obb_index)

        # One counter for every floating panel (the wire tables' own), so a
        # section and a table stacked on each other are ranked consistently.
        _table.Table._render_id_counter += 1  # NOQA
        self.render_id = _table.Table._render_id_counter  # NOQA

        # the orange drop ring wins over the green selection ring while a wire is over it
        if self._wire_drop_hover:
            self._render_selection_border(shaders, self._drop_texture_id)
        elif self.is_selected:
            self._render_selection_border(shaders, self._border_texture_id)

        GL.glActiveTexture(GL.GL_TEXTURE0)
        GL.glBindTexture(GL.GL_TEXTURE_2D, self._texture_id)

        # Always on top of ordinary scene geometry whatever was drawn before it
        # this frame (see Table.render for why GL_LESS alone is not enough).
        GL.glDepthFunc(GL.GL_ALWAYS)
        with shaders.texture:
            shaders.texture.quad_size_px = self._texture_px_size
            radius = _BOTTOM_CORNER_RADIUS_PX * self._print_factor
            shaders.texture.corner_radius_px = (0.0, 0.0, radius, radius)
            shaders.texture.ring_thickness_px = 0.0
            shaders.texture.bottom_corner_trim_px = 0.0
            self._render_geometry(shaders.texture)
        GL.glDepthFunc(GL.GL_LESS)

        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)

        self._render_connectors(shaders)

    @_check_types.do
    def _render_selection_border(self, shaders: "_shaders.ShaderProgram", texture_id: int) -> None:
        """
        Draw an opaque rounded ring just outside the section's quad.

        It is sized in world millimetres, so it scales with the zoom.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`

        :param texture_id: 1x1 color texture of the ring (green for selected, orange
                           for a wire dragged over).
        :type texture_id: int
        """

        thickness = _BORDER_THICKNESS_MM

        position = _point.Point(
            self._position.x - thickness,
            self._position.y + _BORDER_DEPTH_OFFSET,
            self._position.z)
        scale = _point.Point(
            self._scale.x + (2.0 * thickness), 1.0,
            self._scale.z + (2.0 * thickness))

        angle = _rectangle.create_vbo_based().render_angle(self._border_angle)

        GL.glActiveTexture(GL.GL_TEXTURE0)
        GL.glBindTexture(GL.GL_TEXTURE_2D, texture_id)

        GL.glDepthFunc(GL.GL_ALWAYS)
        with shaders.texture:
            shaders.texture.quad_size_px = (scale.x, scale.z)
            shaders.texture.corner_radius_px = _BORDER_CORNER_RADIUS_MM
            shaders.texture.ring_thickness_px = thickness
            shaders.texture.bottom_corner_trim_px = 0.0
            _rectangle.create_vbo_based().render(shaders.texture, position, angle, scale, None)
        GL.glDepthFunc(GL.GL_LESS)

        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)

    # ------------------------------------------------------------------
    # Canvas pixel <-> world <-> the hidden widget
    # ------------------------------------------------------------------

    @_check_types.do
    def _section_screen_rect(self) -> tuple[float, float, float, float]:
        """
        Get the section's rectangle on screen from its live position and scale.

        The quad is anchored on its left edge in X and centred in Z.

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
    def _point_in_rect(self, screen_pos: _point.Point) -> bool:
        """
        Test whether a screen position is inside the section's rectangle.

        :param screen_pos: Position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: True if inside, edges included.
        :rtype: bool
        """

        left, top, right, bottom = self._section_screen_rect()
        return left <= screen_pos.x <= right and top <= screen_pos.y <= bottom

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
    def _screen_to_panel_local(self, screen_pos: _point.Point) -> QtCore.QPointF:
        """
        Convert logical canvas pixels to a point in the host's own frame.

        The world offset from the quad's top left corner is scaled by
        ``PIXELS_PER_MM`` and shifted by ``SUB_WINDOW_ANCHOR``, since the sub window
        rests part way into the oversized hidden area and not at its origin.

        :param screen_pos: Position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: Position in the host's frame.
        :rtype: :class:`~PySide6.QtCore.QPointF`
        """

        world_pos = self._screen_to_world(screen_pos)

        top_left_x = self._position.x
        top_left_z = self._position.z - (self._scale.z / 2.0)

        content_x = (world_pos.x - top_left_x) * _section_host.PIXELS_PER_MM
        content_y = (world_pos.z - top_left_z) * _section_host.PIXELS_PER_MM

        anchor = _section_host.SUB_WINDOW_ANCHOR
        return QtCore.QPointF(content_x + anchor.x(), content_y + anchor.y())

    # ------------------------------------------------------------------
    # Resize through the green border
    # ------------------------------------------------------------------

    @_check_types.do
    def _resize_zone_at(self, screen_pos: _point.Point) -> tuple[str | None, str | None] | None:
        """
        Find which part of the resize grab margin a position is in.

        The margin of ``_RESIZE_HIT_MARGIN_MM`` surrounds the footprint and is tested
        in world space.

        :param screen_pos: Position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: ``(x_edge, z_edge)``, each ``'min'``, ``'max'`` or None, both set at
                  a corner. None inside the footprint or beyond the margin.
        :rtype: tuple[str | None, str | None] | None
        """

        world_pos = self._screen_to_world(screen_pos)

        margin = _RESIZE_HIT_MARGIN_MM
        min_x = self._position.x
        max_x = self._position.x + self._scale.x
        min_z = self._position.z - (self._scale.z / 2.0)
        max_z = self._position.z + (self._scale.z / 2.0)

        if not (min_x - margin <= world_pos.x <= max_x + margin and
                min_z - margin <= world_pos.z <= max_z + margin):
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

        :param zone: Zone from :meth:`_resize_zone_at`, or None to release the cursor
                     override of this object.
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
        ``_MIN_SECTION_SIZE_MM``. The position is updated, the real sub window is
        resized to match and the texture is captured again, which also settles the
        scale on the size the widget actually took (it has a minimum of its own).

        :param screen_pos: Pointer position in logical canvas pixels.
        :type screen_pos: :class:`~harness_designer.geometry.point.Point`
        """

        world_pos = self._screen_to_world(screen_pos)
        x_edge, z_edge = self._resize_zone

        if x_edge == 'min':
            new_width = max(_MIN_SECTION_SIZE_MM, self._resize_fixed_x - world_pos.x)
            new_x = self._resize_fixed_x - new_width
        elif x_edge == 'max':
            new_width = max(_MIN_SECTION_SIZE_MM, world_pos.x - self._resize_fixed_x)
            new_x = self._resize_fixed_x
        else:
            new_width = self._scale.x
            new_x = self._position.x

        if z_edge == 'min':
            new_height = max(_MIN_SECTION_SIZE_MM, self._resize_fixed_z - world_pos.z)
            new_center_z = self._resize_fixed_z - (new_height / 2.0)
        elif z_edge == 'max':
            new_height = max(_MIN_SECTION_SIZE_MM, world_pos.z - self._resize_fixed_z)
            new_center_z = self._resize_fixed_z + (new_height / 2.0)
        else:
            new_height = self._scale.z
            new_center_z = self._position.z

        with self._position:
            self._position.x = new_x
            self._position.z = new_center_z
        self._position._process_callbacks()  # NOQA

        width_px = max(1, int(new_width * _section_host.PIXELS_PER_MM))
        height_px = max(1, int(new_height * _section_host.PIXELS_PER_MM))
        self._host.resize_sub_window(width_px, height_px)

        self._regrab_texture()

    @_check_types.do
    def _end_resize(self) -> None:
        """
        Forget the state of a resize drag.
        """

        self._resize_zone = None
        self._resize_fixed_x = None
        self._resize_fixed_z = None

    # ------------------------------------------------------------------
    # Cursors
    # ------------------------------------------------------------------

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
    def _mirror_cursor(self) -> None:
        """
        Make the canvas cursor match the widget under the pointer.

        The hosted widgets only announce a change of cursor, never that the pointer
        left one that kept its cursor, so the cursor is read after each hover.
        """

        cursor = self._host.hover_cursor()

        if cursor.shape() == QtCore.Qt.CursorShape.ArrowCursor:
            self._reset_hover_cursor()
            return

        self.pegboard.camera.canvas.setCursor(cursor)
        self._hover_cursor_active = True

    @_check_types.do
    def _reset_hover_cursor(self) -> None:
        """
        Release a cursor that a hosted widget put on the canvas.

        Does nothing unless this object set it.
        """

        if not self._hover_cursor_active:
            return

        self._hover_cursor_active = False
        if not self._resize_cursor_active:
            self.pegboard.camera.canvas.unsetCursor()

    @_check_types.do
    def _on_close_requested(self) -> None:
        """
        Hide the section when its close button is pressed.

        The row and its position and size stay.
        """

        self.is_visible = False

    # ------------------------------------------------------------------
    # Selection and mouse interaction -- only while selected
    # ------------------------------------------------------------------

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Select or deselect the section and take or give up mouse input.

        While selected it is the editor's active handler for the whole time, because a
        hover without a button is only sent to the active handler. ``_is_opaque`` is
        forced back to 1, since the translucent selection tint would push the quad into
        the pass that writes no depth.

        :param flag: True to select.
        :type flag: bool
        """

        super().set_selected(flag)

        self._is_opaque[0] = 1

        if flag:
            self._active_handler = _SECTION_HANDLER
            self.pegboard.editor.active_handler_obj = self
        else:
            self._active_handler = None
            if self.pegboard.editor.active_handler_obj is self:
                self.pegboard.editor.active_handler_obj = None

            self._host.cancel_press()
            self._reset_hover_cursor()
            self._clear_hover()
            self._set_resize_cursor(None)
            self._end_resize()

    @_check_types.do
    def _dispatch_hover(self, panel_local: QtCore.QPointF) -> None:
        """
        Send a hover to the hidden widget and show the result.

        :param panel_local: Position in the host's frame.
        :type panel_local: :class:`~PySide6.QtCore.QPointF`
        """

        self._host.dispatch_hover(panel_local)
        self._mirror_cursor()
        self._regrab_texture()

    @_check_types.do
    def _clear_hover(self) -> None:
        """
        Drop any hover state in the hidden widget and refresh the texture.
        """

        self._host.clear_hover()
        self._regrab_texture()

    @property
    @_check_types.do
    def placement_position(self) -> _Union["_point.Point", None]:
        """
        The section's position while it is being moved or resized.

        :returns: The point, or ``None`` when there is none to show.
        :rtype: :class:`~harness_designer.geometry.point.Point` or None
        """

        if self._resize_zone is not None or (self._window_dragged and self._host.has_press()):
            return self._position

        return None

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None],
    ) -> bool:
        """
        Forward mouse input to the hidden widget while the section is selected.

        A press or move in the grab margin resizes the section instead. Events outside
        the section that belong to no drag are not consumed.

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
                self._start_resize(zone)
                return True

            if not self._point_in_rect(current_pos):
                return False

            self._host.dispatch_press(self._screen_to_panel_local(current_pos))
            self._regrab_texture()
            return True

        if interaction_type == Interaction.LEFT_DCLICK:
            if not self._point_in_rect(current_pos):
                return False

            self._host.dispatch_double_click(self._screen_to_panel_local(current_pos))
            self._regrab_texture()
            return True

        if interaction_type == Interaction.MOVE:
            if self._resize_zone is not None:
                self._apply_resize(current_pos)
                return True

            if self._host.has_press():
                self._host.dispatch_drag_move(self._screen_to_panel_local(current_pos))
                self._regrab_texture()
                return True

            # Not dragging: the green ring is a resize handle -- show the
            # matching cursor and consume the event (blocking a camera pan)
            zone = self._resize_zone_at(current_pos)
            if zone is not None:
                self._set_resize_cursor(zone)
                self._clear_hover()
                return True

            self._set_resize_cursor(None)

            # Within the section: forward as hover, so native hover feedback
            # (the sash cursor, the close button's glow) works. Outside it,
            # drop any stale hover and let the event fall through unconsumed.
            if self._point_in_rect(current_pos):
                self._dispatch_hover(self._screen_to_panel_local(current_pos))
                return True

            self._reset_hover_cursor()
            self._clear_hover()
            return False

        if interaction_type == Interaction.LEFT_UP:
            if self._resize_zone is not None:
                self._end_resize()
                return True

            if not self._host.has_press():
                return False

            self._host.dispatch_release(self._screen_to_panel_local(current_pos))
            self._regrab_texture()
            return True

        if interaction_type == Interaction.CANCEL:
            if self._resize_zone is not None:
                # abort at whatever size it reached -- every MOVE already committed
                self._end_resize()
                return True

            if not self._host.has_press():
                return False

            # abort the press / drag only; the selection is untouched (a CANCEL
            # means the grab was broken mid-drag, not that the user deselected)
            self._host.cancel_press()
            return True

        return False

    @_check_types.do
    def handle_wheel(self, mouse_pos: _point.Point, qt_wheel_event: "_event_records.WheelEvent",
                     clicked_object: _Union["_ObjectBase", None]) -> bool:
        """
        Scroll the information pane with the wheel while the section is selected.

        The wheel is not consumed over the rest of the widget, so the camera still
        zooms there.

        :param mouse_pos: Mouse position in logical canvas pixels.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param qt_wheel_event: Record of the wheel event.
        :type qt_wheel_event: :class:`~harness_designer.event_records.WheelEvent`

        :param clicked_object: Object under the mouse, or None.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: True if the pane took the wheel.
        :rtype: bool
        """

        if not self.is_selected:
            return False

        if not self._point_in_rect(mouse_pos):
            return False

        panel_local = self._screen_to_panel_local(mouse_pos)
        if not self._host.dispatch_wheel(panel_local, qt_wheel_event):
            return False

        # scrolling moves content under a pointer that has not itself moved
        self._host.dispatch_hover(panel_local)
        self._regrab_texture()
        return True

    # ------------------------------------------------------------------
    # Teardown
    # ------------------------------------------------------------------

    @_check_types.do
    def _delete(self) -> None:
        """
        Release cursors, bindings, textures and the hidden host, then delete.
        """

        # a packing still running must not be applied to a deleted section
        self._plan_number += 1

        self._reset_hover_cursor()
        self._set_resize_cursor(None)

        _wire_drop.unregister(self)

        # a cable of this section still selected must not leave the highlight behind
        self.pegboard.wire_highlight.clear(self)
        self._release_connectors()

        # free what this object allocated: its GL textures and the hidden host
        with self.pegboard.context:
            GL.glDeleteTextures([self._texture_id, self._border_texture_id, self._drop_texture_id])

        self._host.deleteLater()

        super()._delete()
