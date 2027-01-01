# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a terminal and its right click menu.

A terminal is drawn either seated in a cavity (name, "(" bracket and wire stub)
or free standing (a ring).
"""

from typing import TYPE_CHECKING, Union as _Union

import math

import numpy as np
from PySide6 import QtWidgets
from PySide6 import QtCore

from . import base_schematic as _base_schematic
from . import housing as _housing_schematic
from . import wire as _wire_schematic
from .. import housing as _housing
from ... import config as _config
from ... import color as _color
from ... import check_types as _check_types
from ..objects_3d import terminal as _terminal_3d
from ...ui import editor_db as _editor_db
from ...ui.widgets import context_menus as _context_menus
from ...ui.dialogs import part_search as _part_search
from ...ui.dialogs.dimensions_dialog import ensure_dimensions
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...geometry import line as _line
from ...geometry import cavity_layout as _cavity_layout
from ...shapes import text as _text
from ...shapes import cylinder as _cylinder
from ...shapes import sphere as _sphere
from ...shapes import torus as _torus
from ...handlers import terminal_handler as _terminal_handler
from ... import utils as _utils
from ... import ocp_ops as _ocp_ops
from ...crash_dump import Attr, capturable
from ..objects_3d import menu_ops as _menu_ops


if TYPE_CHECKING:
    from ...ui.editor_schematic import editor_schematic as _editor_schematic
    from ...gl import shaders as _shaders
    from .. import ObjectBase as _ObjectBase
    from .. import terminal as _terminal
    from .. import wire as _wire_obj
    from ...database.project_db import pjt_terminal as _pjt_terminal
    from ...database.project_db import pjt_point2d as _pjt_point2d
    from ... import ui as _ui


Config = _config.Config.editor_schematic


@_check_types.do
def _is_180(degrees: float) -> bool:
    """
    Whether an angle is the upside down case for a terminal's name.

    At 180 degrees, turning the name's glyphs a half turn would render them upside
    down, so there the glyphs are drawn upright (see :meth:`Terminal.render`) and
    the name's line justification flips to the other side (see
    :meth:`Terminal.__init__` and :meth:`Terminal._update_angle`) so it keeps
    reading the same way relative to its anchor.

    :param degrees: A live angle about Y in degrees.
    :type degrees: float

    :returns: True when the rounded angle is 180.
    :rtype: bool
    """

    return round(abs(degrees)) % 360 == 180


# What a name is drawn with at exactly 180 degrees -- see Terminal.render. Built from Euler angles because it is
# asked for its ``y``: a bare ``Angle()`` has none and reads as nan.
_NO_ROTATION = _angle.Angle.from_euler(0.0, 0.0, 0.0)

# What a terminal's own wire-junction sphere is drawn with -- see
# Terminal.render. A different color from Config.colors.splice on purpose:
# this is not a real splice, just where several of one terminal's own wires
# fan out from (see objects.terminal.Terminal._make_room_for_second_wire).
# how far the name is raised, as a part of the height it has to fit in, and how much
# smaller than the largest size that fits it is written
_NAME_RAISE = 0.4
_NAME_SHRINK = 0.75

_WIRE_JUNCTION_MATERIAL = _materials.Generic(_color.Color(*Config.colors.wire_junction))


@capturable()
class Terminal(_base_schematic.BaseSchematic):
    """
    Schematic view of a terminal.

    A terminal seated in a cavity draws several independent meshes, so it overrides
    :meth:`render`:

    * Name: Possibly several lines, shrunk below
            ``Config.object_sizes.terminal.name_font_size`` only if needed to fit
            the cavity's text area.
    * "(" bracket: Its own size and position, a ")" at 180 degrees.
    * Wire stub: A cylinder of the wire diameter from the bracket to the point the
                 wires attach at.
    * Junction sphere: Only with more than one wire, at the attach point.

    The layout of these comes from ``PJTHousing.cavity_geometry`` in housing local
    coordinates and is turned and moved with the owning housing's live position and
    angle. The stored ``position2d`` and ``angle2d`` mostly matter as the trigger:
    a housing move or rotation pushes a new ``position2d``, which makes
    :meth:`_update_position` derive the pieces again. The results are kept on the
    object so :meth:`render` does not redo the math every frame.

    A free standing terminal, one not in a cavity, is drawn as a ring and its wires
    attach to it (see :meth:`_init_free` and :meth:`attach_wire_point`).

    ``_pick_priority`` is 1 because the name sits entirely on the housing's
    rectangle, so a click on it hits both and the terminal has to win.
    """

    _parent: "_terminal.Terminal" = None
    db_obj: "_pjt_terminal.PJTTerminal" = None

    # The name label sits entirely on top of its housing's rectangle, so a
    # click on it hits both -- the terminal has to win that (a click anywhere
    # else in the housing is the housing's). See
    # objects.objectsvar.base_var.BaseVar._pick_priority.
    _pick_priority = 1

    # Where the name label is drawn and hit-tested: this terminal's position,
    # lifted so the label sits ON the housing's top surface (y = 0) rather than
    # half-buried in it -- see _lift_name.
    _name_position: _point.Point | None = None
    _name_height: float = 0.0

    # Cached housing-local geometry (see geometry.cavity_layout.
    # CavityGeometry) -- mirrors
    # objects_schematic/cavity.py's Cavity._geometry exactly, same
    # source (PJTHousing.cavity_geometry, keyed by this terminal's own
    # seated cavity's id).
    _geometry: _cavity_layout.CavityGeometry | None = None

    # Only ever set by the seated-in-a-cavity branch of __init__; None for a
    # free-standing (ring) or not-yet-seated terminal, so callers can test
    # them (see objects.terminal.Terminal._make_room_for_second_wire).
    _bracket: _text.Text | None = None
    _bracket_close: _text.Text | None = None
    _cylinder_start: _point.Point | None = None
    _wire_position: _point.Point | None = None

    # True for a free-standing terminal (one that is not in a cavity and never
    # will be), drawn as a ring instead of from its cavity's stub -- see
    # __init__'s *free*.
    _is_free: bool = False

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_is_free', severity=2),
        Attr('_geometry', severity=2),
        Attr('_wire_position', severity=2),
        Attr('_name_position', severity=2),
    )

    @_check_types.do
    def __init__(self, parent: "_terminal.Terminal",
                 db_obj: "_pjt_terminal.PJTTerminal", free: bool = False):
        """
        Build the view as seated, free standing or an inert placeholder.

        For a seated terminal the name is shrunk to fit and the bracket and wire stub
        are worked out. When the row has no ``position2d`` yet, the name position and
        the wire attach point are computed from the cavity geometry and stored in the
        database. A terminal that is neither seated nor *free* is a placement preview
        and has nothing to draw.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.terminal.Terminal`

        :param db_obj: Project database row of the terminal.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal`

        :param free: True for a terminal that is not in a cavity and is not just a
                     placement preview about to be seated in one (the add handlers
                     build those without this, and they stay unseen). It is drawn as a
                     ring at its ``position2d`` with ``wire_position2d`` at the ring's
                     center.
        :type free: bool

        :raises RuntimeError: If the seated cavity has no cavity geometry.
        """

        self._part = db_obj.part
        self.db_obj = db_obj

        position = db_obj.position2d
        angle = db_obj.angle2d

        cavity = db_obj.cavity
        if cavity is not None:
            housing = cavity.housing

            cavity_geometry = housing.cavity_geometry.get(cavity.db_id)
            if cavity_geometry is None:
                raise RuntimeError('This should not happen')

            self._geometry = cavity_geometry

            # The terminal's own hit-test box (geometry.cavity_layout.
            # terminal_hit_box, "the text area inside the cavity rectangle")
            # doubles as the fitting constraint its own name text shrinks to
            # fit inside -- so the rendered name never overflows its own
            # hit-test region.
            avail_width = cavity_geometry.term_text_width
            avail_height = cavity_geometry.term_text_height

            # --- Name: shrink-to-fit, possibly multi-line (assumes explicit
            # newlines in the name string -- no auto-wrap). ---
            max_font_size = Config.object_sizes.terminal.name_font_size

            if self.db_obj.name:
                lines = self.db_obj.name.split('\n')
            else:
                lines = ['']

            # A Text makes its word VBOs when it is built, which needs the GL
            # context current.
            with parent.mainframe.editor2d.editor.context:
                built = [_text.Text(line, max_font_size,
                                    _ocp_ops.FontStyle.REGULAR,
                                    local_tilt=_text.TOP_DOWN_TILT)
                         for line in lines]

            max_line_width = max((t.width for t in built), default=0.0)
            total_height = len(built) * _text.CHARACTER_HEIGHT * max_font_size

            width_scale = 1.0
            if max_line_width > avail_width > 0.0:
                width_scale = avail_width / max_line_width

            height_scale = 1.0
            if total_height > avail_height > 0.0:
                height_scale = avail_height / total_height

            name_font_size = max_font_size * min(width_scale, height_scale, 1.0) * _NAME_SHRINK

            # Stashed so _update_angle can rebuild this same Text (at
            # this same shrink-to-fit size) with a different h_align,
            # without re-running the shrink-to-fit measurement above --
            # that depends on this terminal's own name/available box,
            # neither of which change just because the angle crossed
            # into/out of 180.
            self._name_font_size = name_font_size

            # center_anchor=True -- local (0, 0, 0) (and so whatever position
            # this Text is rendered at) is this block's own CENTER, not its
            # bottom-left-of-widest-line corner (matching how every other
            # position in this system already means "center" -- see
            # geometry.cavity_layout's own docstring).
            #
            # h_align -- LEFT-justified normally (0/90/270, following
            # this terminal's own angle2d -- see render()), explicit
            # rather than relying on Text's own LEFT default. Flipped to
            # RIGHT at 180, where the glyph itself renders upright
            # instead of rotating with it (see _is_180's own docstring),
            # so a multi-line name's own internal line-justification
            # flips to the opposite side to keep reading in the same
            # direction relative to its own (center) anchor -- a no-op
            # visually for the common single-line-name case (see
            # shapes/text.py's own h_align docstring).
            if _is_180(angle.y):
                name_h_align = _ocp_ops.TextAlign.RIGHT
            else:
                name_h_align = _ocp_ops.TextAlign.LEFT

            with parent.mainframe.editor2d.editor.context:
                vbo = _text.Text(self.db_obj.name, name_font_size,
                                 _ocp_ops.FontStyle.REGULAR,
                                 local_tilt=_text.TOP_DOWN_TILT,
                                 h_align=name_h_align,
                                 center_anchor=True)

            if position is None:
                # The fitting box (avail_width wide, term_text_width) is centered
                # on the cavity's own center (cavity_geometry.position) -- its
                # own LEFT edge is box_left_x. Since *text* is center-anchored
                # (above), the CENTER we hand it has to sit half its own
                # (possibly shrunk-to-fit, so not necessarily == avail_width)
                # measured width to the right of that edge, not at box_left_x
                # itself -- otherwise a text block narrower than avail_width
                # would end up straddling box_left_x (half hanging off the left
                # of the fitting area) instead of flush against it.
                box_left_x = cavity_geometry.position[0] - (avail_width / 2.0)
                name_x = box_left_x + (vbo.width / 2.0)

                position2d = cavity.table.db.pjt_points2d_table.insert(
                    name_x, 0.0, cavity_geometry.position[1])

                db_obj.position2d_id = position2d.db_id
                position = db_obj.position2d

                with position:
                    position @= housing.angle2d

                position += housing.position2d

                position2d = cavity.table.db.pjt_points2d_table.insert(
                    cavity_geometry.cylinder_stop[0], 0.0, cavity_geometry.cylinder_stop[1])

                db_obj.wire_position2d_id = position2d.db_id

                wire_position = db_obj.wire_position2d
                with wire_position:
                    wire_position @= housing.angle2d

                wire_position += housing.position2d

                # See CavityGeometry.point_at_180 -- a plain rotation isn't
                # right for it at exactly 180 degrees (the name position
                # is on the slot's center, so nothing to correct there).
                if _cavity_layout.is_180(housing.angle2d.y):
                    with wire_position:
                        wire_position.z = float(wire_position.z) + cavity_geometry.z_shift_at_180(
                            cavity_geometry.cylinder_stop[1])
            else:
                wire_position = db_obj.wire_position2d

            # The "(" bracket's own position/font size are both precomputed
            # (see geometry.cavity_layout.compute_cavity_geometry) -- still
            # need a real Text VBO to actually render it, built at that
            # exact font size so it matches the precomputed position/cylinder
            # geometry exactly. center_anchor=True -- cavity_geometry's own
            # bracket_position/bracket_z is derived as this glyph's own
            # CENTER (see compute_housing_cavity_geometry's own docstring),
            # so the Text has to be built the same way every other label in
            # this system is, or its default (non-center) anchor renders at
            # that point instead -- shifting the glyph away from where the
            # geometry actually placed it.
            with parent.mainframe.editor2d.editor.context:
                self._bracket = _text.Text('(', cavity_geometry.bracket_font_size,
                                           _ocp_ops.FontStyle.REGULAR,
                                           local_tilt=_text.TOP_DOWN_TILT,
                                           center_anchor=True)

            # Through _local_to_world (as _update_position does on every
            # later change) so the 180 layout is applied here too.
            # The ")" drawn instead of the "(" at 180 degrees. Turning the
            # "(" half a turn would put its ink on the mirrored side, but the
            # glyph's own vertical offset from its center anchor would flip
            # with it and land it off the position the layout works out
            # (see CavityGeometry.point_at_180); a real ")" built the same
            # way, at the same size, drawn unturned at the mirrored anchor,
            # is exactly the "(" mirrored.
            with parent.mainframe.editor2d.editor.context:
                self._bracket_close = _text.Text(')', cavity_geometry.bracket_font_size,
                                                 _ocp_ops.FontStyle.REGULAR,
                                                 local_tilt=_text.TOP_DOWN_TILT,
                                                 center_anchor=True)

            bracket_position = self._local_to_world(*cavity_geometry.bracket_position)
            cylinder_start = self._local_to_world(*cavity_geometry.cylinder_start)

            line = _line.Line(cylinder_start, wire_position)
            self._cylinder_angle = line.get_angle(cylinder_start)

            cylinder_length = line.length()
            self._cylinder_scale = _point.Point(Config.object_sizes.wire.diameter,
                                                Config.object_sizes.wire.diameter,
                                                cylinder_length)

            self._bracket_position = bracket_position
            self._cylinder_start = cylinder_start
            self._wire_position = wire_position

            scale = _point.Point(1.0, 1.0, 1.0)
            material = _materials.Generic(_color.Color(*Config.colors.label))

            self._name_height = vbo.height
            x, z = self._name_place(position, angle if housing is None else housing.angle2d)
            self._name_position = _point.Point(x, self._lift_name(vbo), z)
            db_obj.place_trace_point2d(float(cylinder_start.x), float(cylinder_start.z))

            with parent.mainframe.editor2d.editor.context:
                super().__init__(parent, db_obj, vbo, angle,
                                 position, scale, material)

        elif free:
            self._init_free(parent, db_obj)

        else:

            super().__init__(parent, db_obj, None, None,
                             None, None, None)

        # TODO: add in recalculating the positions based on the name
        # self._name_cb = self.db_obj.bind(self._rebuild, 'name')

    @_check_types.do
    def _init_free(self, parent: "_terminal.Terminal",
                   db_obj: "_pjt_terminal.PJTTerminal") -> None:
        """
        Build the ring a free standing terminal is drawn as.

        One flat ring mesh is built once and shared by every such terminal
        (``shapes.torus.create_flat_ring_vbo``), scaled to
        ``Config.object_sizes.free_terminal.diameter``. A ``position2d`` is inserted if
        the row has none. Wires attach at the ring's center: ``wire_position2d`` is
        kept on ``position2d`` (see :meth:`_update_position`).

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.terminal.Terminal`

        :param db_obj: Project database row of the terminal.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal`
        """

        self._is_free = True

        position = db_obj.position2d
        if position is None:
            position_db = parent.mainframe.project.ptables.pjt_points2d_table.insert(0.0, 0.0, 0.0)
            db_obj.position2d_id = position_db.db_id
            position = db_obj.position2d

        self._wire_position = db_obj.wire_position2d
        self._sync_free_wire_position(position)

        # PJTTerminal has no angle2d that would mean anything for a ring; a
        # static, unbound identity Angle gives BaseVar's OBB/AABB math a real
        # rotation to use (same reason objects_schematic/splice.py does this).
        angle = _angle.Angle.from_euler(0.0, 0.0, 0.0)

        diameter = Config.object_sizes.free_terminal.diameter
        scale = _point.Point(diameter, diameter, diameter)
        material = _materials.Generic(_color.Color(*Config.colors.free_terminal))

        with parent.mainframe.editor2d.editor.context:
            vbo = _torus.create_flat_ring_vbo()
            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

    # A free-standing terminal's ring takes up to four wires without any of
    # them overlapping: one attach point on each side of its edge, as
    # (x, z) unit directions -- E, W, N, S (-z is up the screen).
    _FREE_SLOTS = ((1.0, 0.0), (-1.0, 0.0), (0.0, -1.0), (0.0, 1.0))

    @_check_types.do
    def free_slot_points(self) -> list[tuple[float, float, float]]:
        """
        Get the four wire attach points of a free standing terminal's ring.

        A ring takes up to four wires without them overlapping, one on each side of its
        edge. The points are computed from the current position, not stored.

        :returns: World ``(x, y, z)`` of each point, in ``_FREE_SLOTS`` order (east,
                  west, north, south; -z is up the screen).
        :rtype: list[tuple[float, float, float]]
        """

        radius = Config.object_sizes.free_terminal.diameter / 2.0
        cx, cy, cz = self.db_obj.position2d.as_float

        return [(cx + dx * radius, cy, cz + dz * radius) for dx, dz in self._FREE_SLOTS]

    @_check_types.do
    def attach_wire_point(self, wire: "_wire_obj.Wire", end: str) -> "_pjt_point2d.PJTPoint2D":
        """
        Insert the 2D point a wire end attaches to this ring at.

        The side chosen is a free one facing the way the wire comes in (toward its
        nearest interior waypoint, or its other end). With all four taken, a fifth wire
        shares the best facing one.

        Each wire gets its own row, unlike the one ``wire_position2d`` a seated
        terminal's wires share, so :meth:`_update_position` moves them individually and
        detaching one leaves it a free end of its own.

        :param wire: Wire being attached.
        :type wire: :class:`~harness_designer.objects.wire.Wire`

        :param end: ``'start'`` for the wire's start, any other value for its stop.
        :type end: str

        :returns: The new point row.
        :rtype: :class:`~harness_designer.database.project_db.pjt_point2d.PJTPoint2D`
        """

        ptables = self.mainframe.project.ptables
        wire_db = wire.db_obj
        slots = self.free_slot_points()
        cx, _, cz = self.db_obj.position2d.as_float

        waypoints = wire_db.waypoints2d

        if end == 'start':
            if waypoints:
                neighbor = waypoints[0].point
            else:
                neighbor = wire_db.stop_position2d
        else:
            if waypoints:
                neighbor = waypoints[-1].point
            else:
                neighbor = wire_db.start_position2d

        nx, _, nz = neighbor.as_float
        wx, wz = nx - cx, nz - cz

        radius = Config.object_sizes.free_terminal.diameter / 2.0
        used = set()

        for other in self.parent.wires:
            if other is wire:
                continue

            if other.start_sibling is self.parent:
                other_end = other.db_obj.start_position2d
            else:
                other_end = other.db_obj.stop_position2d

            ox, _, oz = other_end.as_float
            nearest = min(range(len(slots)), key=lambda i: math.dist((ox, oz), (slots[i][0], slots[i][2])))

            if math.dist((ox, oz), (slots[nearest][0], slots[nearest][2])) < radius / 2.0:
                used.add(nearest)

        # Best-facing first; the slot order breaks a tie (or a zero-length
        # approach) the same way every time.
        order = sorted(range(len(slots)), key=lambda i: -(self._FREE_SLOTS[i][0] * wx + self._FREE_SLOTS[i][1] * wz))

        chosen = order[0]
        for index in order:
            if index not in used:
                chosen = index
                break

        return ptables.pjt_points2d_table.insert(*slots[chosen])

    @_check_types.do
    def _sync_free_wire_position(self, position: _point.Point) -> None:
        """
        Keep a free standing terminal's wire attach point on the ring's center.

        :param position: The ring's position.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        with self._wire_position:
            self._wire_position.x = float(position.x)
            self._wire_position.y = float(position.y)
            self._wire_position.z = float(position.z)

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the terminal is drawn with smooth shading.

        :returns: The row's setting, or the configured default for terminals when it
                  has none.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_terminals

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

    @property
    @_check_types.do
    def housing(self) -> _housing_schematic.Housing | None:
        """
        The schematic view of the housing holding this terminal's cavity.

        :returns: The housing view, or None for a terminal that is not seated or whose
                  housing is not available yet (as during construction).
        :rtype: :class:`~harness_designer.objects.objects_schematic.housing.Housing` |
                None
        """

        cavity = self.db_obj.cavity
        if cavity is None:
            return None

        housing_row = cavity.housing
        if housing_row is None:
            return None

        housing_obj = housing_row.get_object()
        if housing_obj is None:
            return None

        return housing_obj.objschematic

    @_check_types.do
    def _local_to_world(self, local_x: float, local_z: float) -> _point.Point:
        """
        Convert a housing local point to world coordinates.

        The point is rotated and translated by the owning housing's live angle and
        position. At exactly 180 degrees ``CavityGeometry.point_at_180`` is used, since
        a plain rotation is wrong there.

        :param local_x: Housing local X.
        :type local_x: float

        :param local_z: Housing local Z.
        :type local_z: float

        :returns: The world position.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        housing = self.housing

        if _is_180(housing.angle.y):
            # Not a plain rotation -- see CavityGeometry.point_at_180.
            wx, wz = self._geometry.point_at_180((local_x, local_z))
            wy = 0.0
        else:
            points = np.array([[local_x, 0.0, local_z]], dtype=np.float32)
            wx, wy, wz = _base_schematic._rotate_about_y(points, housing.angle.y)[0]  # NOQA

        return _point.Point(
            housing.position.x + float(wx),
            housing.position.y + float(wy),
            housing.position.z + float(wz))

    @_check_types.do
    def _name_place(self, position: _point.Point, turn: _angle.Angle) -> tuple[float, float]:
        """
        Where the name is drawn: a little above the middle of the cavity, clear of the
        trace that comes in level with the wire stub.

        :param position: The terminal's position.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :param turn: The housing's angle.
        :type turn: :class:`~harness_designer.geometry.angle.angle.Angle`

        :returns: X and z.
        :rtype: tuple[float, float]
        """

        # raised, but never past the top of the cavity (two thirds of the text box above its middle)
        room = self._geometry.term_text_height
        rise = max(0.0, min(_NAME_RAISE * room, (2.0 * room - 1.5 * self._name_height) / 3.0))
        offset = _point.Point(0.0, 0.0, -rise)

        # at 180 degrees the labels are not turned, and up stays up
        if not _is_180(turn.y):
            offset @= turn

        return float(position.x) + float(offset.x), float(position.z) + float(offset.z)

    @staticmethod
    @_check_types.do
    def _lift_name(vbo: _text.Text) -> float:
        """
        Get the height a name label must be raised to sit on the housing.

        The housing is a flat quad at y = 0 and a glyph mesh is extruded and centered
        about its anchor, so at y = 0 the label would be half buried. Lifted by half
        its depth it sits on the surface, and its hit box is above the housing's, so a
        click on the name is nearer along the ray. The depth is read from the label's
        own mesh bounds.

        :param vbo: The name label.
        :type vbo: :class:`~harness_designer.shapes.text.Text`

        :returns: The Y offset.
        :rtype: float
        """

        return -float(vbo.local_aabb[0][1])

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Follow a position change.

        A free standing terminal moves its wire attach point and every attached wire
        end by the same delta.

        A seated one derives the bracket position and wire stub again from its housing
        local geometry and the housing's current position and angle, because those are
        not bound to the point the way the name label is. It is a full derivation, not
        a ``+= delta`` translate: a housing rotation also arrives as a position push
        (a seated terminal has no rotating ``angle2d``), and translating would leave
        the bracket and stub pointing the old way. That happened (2026-09-16) and let a
        wire's mandatory straight exit stub point back into the terminal after a
        housing move, since the stub direction comes from these points (see
        ``wire_routing.reroute._terminal_exit_stub_point``). The bounding boxes are
        recomputed for the same reason.

        :param position: The position that changed.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        if self._is_free:
            # Nothing housing-derived to re-derive: the ring just follows its
            # own position, and so do the points its wires attach at.
            delta = position.as_numpy - self._o_position.as_numpy

            self._sync_free_wire_position(position)
            super()._update_position(position)

            for wire in self.parent.wires:
                if wire.start_sibling is self.parent:
                    end_point = wire.db_obj.start_position2d
                else:
                    end_point = wire.db_obj.stop_position2d

                end_point += _point.Point(*delta.tolist())

            return

        with self._bracket_position:
            fresh = self._local_to_world(*self._geometry.bracket_position)
            self._bracket_position.x = fresh.x
            self._bracket_position.y = fresh.y
            self._bracket_position.z = fresh.z

        with self._cylinder_start:
            fresh = self._local_to_world(*self._geometry.cylinder_start)
            self._cylinder_start.x = fresh.x
            self._cylinder_start.y = fresh.y
            self._cylinder_start.z = fresh.z

        line = _line.Line(self._cylinder_start, self._wire_position)
        self._cylinder_angle = line.get_angle(self._cylinder_start)

        cylinder_length = line.length()
        self._cylinder_scale = _point.Point(1.0, 1.0, cylinder_length)

        x, z = self._name_place(position, self._label_angle())

        with self._name_position:
            self._name_position.x = x
            self._name_position.z = z

        self.db_obj.place_trace_point2d(float(self._cylinder_start.x), float(self._cylinder_start.z))

        super()._update_position(position)

        # The inherited generic _update_position above only ever applies
        # a cheap in-place translate to self._obb/self._aabb (correct for
        # a pure move, wrong for a housing ROTATION-as-position-delta --
        # see objects_schematic/cavity.py's Cavity._update_position for
        # the identical reasoning) -- re-derive this terminal's own
        # hit-test box fresh from the owning housing's CURRENT position/
        # angle instead, same as Cavity does.
        self._compute_obb()
        self._compute_aabb()

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
        """
        Follow an angle change, deriving the bracket, stub and boxes again.

        A housing rotation arrives as a ``position2d`` push, so this rarely fires; it
        derives everything the same way as :meth:`_update_position` rather than undoing
        the old angle, which could compound drift. The name is only rebuilt when the
        angle crosses into or out of 180 degrees, because its ``h_align`` is baked into
        the text's vertex layout.

        :param angle: The angle that changed.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

        with self._bracket_position:
            fresh = self._local_to_world(*self._geometry.bracket_position)
            self._bracket_position.x = fresh.x
            self._bracket_position.y = fresh.y
            self._bracket_position.z = fresh.z

        with self._cylinder_start:
            fresh = self._local_to_world(*self._geometry.cylinder_start)
            self._cylinder_start.x = fresh.x
            self._cylinder_start.y = fresh.y
            self._cylinder_start.z = fresh.z

        line = _line.Line(self._cylinder_start, self._wire_position)
        self._cylinder_angle = line.get_angle(self._cylinder_start)

        cylinder_length = line.length()
        self._cylinder_scale = _point.Point(1.0, 1.0, cylinder_length)

        # h_align is baked into the name Text's own vertex layout at
        # construction time -- unlike angle/position, render() can't
        # just swap it live -- so only rebuild when actually crossing
        # into/out of the 180 special case (see _is_180's own
        # docstring), not on every angle push.
        if _is_180(angle.y) != _is_180(self._o_angle.y):
            if _is_180(angle.y):
                name_h_align = _ocp_ops.TextAlign.RIGHT
            else:
                name_h_align = _ocp_ops.TextAlign.LEFT

            with self.parent.mainframe.editor2d.editor.context:
                self._vbo = _text.Text(self.db_obj.name, self._name_font_size,
                                       _ocp_ops.FontStyle.REGULAR,
                                       local_tilt=_text.TOP_DOWN_TILT,
                                       h_align=name_h_align,
                                       center_anchor=True)

        super()._update_angle(angle)

        # See _update_position's own comment -- same reasoning.
        self._compute_obb()
        self._compute_aabb()

    @property
    @_check_types.do
    def obb(self) -> np.ndarray:
        """
        Oriented box of the name label.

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
        Axis aligned box of the name label, worked out the same way as :attr:`obb`.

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
    def _label_angle(self) -> _angle.Angle:
        """
        The angle the name and bracket are drawn at.

        It is the owning housing's live angle, not this terminal's ``angle2d``, which a
        housing rotation never changes; using it left the glyphs frozen at the angle
        they had when the terminal was seated (fixed 2026-09-23). The terminal's own
        angle is only used while the housing cannot be resolved. At exactly 180 degrees
        there is no rotation, so the glyphs stay upright.

        :returns: The angle to draw and box the label with.
        :rtype: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

        housing = self.housing
        if housing is None:
            live_angle = self._angle
        else:
            live_angle = housing.angle

        if _is_180(live_angle.y):
            return _NO_ROTATION

        return live_angle

    @_check_types.do
    def _compute_obb(self) -> None:
        """
        Put the name label's oriented box where the label is drawn.

        A free standing ring uses the generic box. Nothing happens for a seated
        terminal until the housing is known.
        """

        if self._is_deleted:
            # the pool slot may belong to another object by now
            return

        if self._is_free:
            super()._compute_obb()
            return

        housing = self.housing
        if housing is None or self._vbo is None or self._name_position is None:
            return

        obb = self._vbo.local_obb.copy()
        obb @= self._label_angle()
        obb += self._name_position.as_numpy

        # the first time there is no array yet: it comes from the pool
        if self._obb is None:
            self._obb = self._obb_manager.read(self._obb_index)

        self._obb[:] = obb

    @_check_types.do
    def _compute_aabb(self) -> None:
        """
        Put the name label's axis aligned box where the label is drawn.

        The local box is turned and moved, then normalized so every minimum is in the
        first row and every maximum in the second. A free standing ring uses the
        generic box. Nothing happens for a seated terminal until the housing is known.
        """

        if self._is_deleted:
            # the pool slot may belong to another object by now
            return

        if self._is_free:
            super()._compute_aabb()
            return

        housing = self.housing
        if housing is None or self._vbo is None or self._name_position is None:
            return

        local = self._vbo.local_aabb
        corners = _utils.compute_obb(
            _point.Point(*local[0].tolist()), _point.Point(*local[1].tolist()))

        corners @= self._label_angle()
        corners += self._name_position.as_numpy

        self._aabb[:] = _utils.adjust_aabb(corners)

    @_check_types.do
    def hit_test_step2(self, ray_origin: np.ndarray, ray_direction: np.ndarray) -> bool:
        """
        Hit test the name's box, or the generic test for a free standing ring.

        :param ray_origin: ``(3,)`` world space start of the ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_direction: ``(3,)`` world space direction of the ray.
        :type ray_direction: :class:`numpy.ndarray`

        :returns: True on a hit.
        :rtype: bool
        """

        if self._is_free:
            return super().hit_test_step2(ray_origin, ray_direction)

        return _base_schematic.box_hit_test(self._obb, ray_origin, ray_direction)

    @_check_types.do
    def hit_test_step3(self, ray_origin: np.ndarray, ray_dir: np.ndarray) -> bool:
        """
        Hit test the name's box instead of its glyph triangles.

        A free standing ring gets the generic mesh test.

        :param ray_origin: ``(3,)`` world space start of the ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: ``(3,)`` world space direction of the ray.
        :type ray_dir: :class:`numpy.ndarray`

        :returns: True on a hit.
        :rtype: bool
        """

        if self._is_free:
            return super().hit_test_step3(ray_origin, ray_dir)

        return _base_schematic.box_hit_test(self._obb, ray_origin, ray_dir)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the terminal.

        A free standing ring is drawn by the inherited pipeline. A seated terminal
        swaps the object's vbo, angle, scale and position for each piece in turn (name,
        bracket, wire stub and, with more than one wire, a junction sphere), calls the
        inherited render and restores them. A ``Text`` tracks no position or angle of
        its own, so those have to be swapped along with the vbo.

        The name and bracket are turned with the housing (see :meth:`_label_angle`).
        The stored world values are used as they are and not derived per frame: a
        housing can carry thousands of terminals.

        The junction sphere, in its own color, shows that several of this terminal's
        wires meet at the point pushed further out to make room for them. It is not a
        splice and has no click target of its own.

        :param shaders: The canvas's compiled shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        if not self.is_visible:
            return

        if self._is_free:
            # A single shared-mesh ring: the inherited pipeline draws it.
            super().render(shaders)
            return

        real_angle = self._angle
        real_position = self._position
        real_vbo = self._vbo
        real_scale = self._scale

        # The owning housing's own LIVE angle (see _label_angle's own
        # docstring for why: this terminal's own self._angle is never
        # updated by a housing rotate) -- used for BOTH the name and the
        # "(" bracket below, since both are flat glyphs meant to read
        # right-side-up with the housing the same way the housing's own
        # corner label and this cavity's own name already do.
        self._angle = self._label_angle()
        self._position = self._name_position

        super().render(shaders)

        if self._bracket is not None:
            # At 180 the mirrored layout needs a ")" -- see __init__'s
            # own comment on _bracket_close.
            # self._angle is _label_angle() here, which is the _NO_ROTATION
            # object itself at exactly 180 and never otherwise.
            if self._angle is _NO_ROTATION:
                self._vbo = self._bracket_close
            else:
                self._vbo = self._bracket

            self._position = self._bracket_position
            # self._angle is still label_angle from above -- the bracket
            # rotates with the housing exactly like the name does (and,
            # like the name, is not turned at all at 180).
            super().render(shaders)

            self._vbo = _cylinder.create_vbo()
            self._angle = self._cylinder_angle
            self._scale = self._cylinder_scale
            self._position = self._cylinder_start

            super().render(shaders)

            # A second (or later) wire attached to this terminal has already
            # pushed wire_position2d further out to make room for it (see
            # objects.terminal.Terminal._make_room_for_second_wire) -- mark
            # that fan-out point with a sphere, in its own distinct color, so
            # it reads as "several of this terminal's own wires meet here",
            # not a real splice. Purely visual -- not a separate object, not
            # its own click target; this terminal's own hit box (its name
            # label) is unaffected.
            if len(self.parent.wires) > 1:
                real_material = self._material

                self._vbo = _sphere.create_vbo()
                self._angle = _NO_ROTATION
                diameter = Config.object_sizes.splice.diameter
                self._scale = _point.Point(diameter, diameter, diameter)
                self._position = self._wire_position
                self._material = _WIRE_JUNCTION_MATERIAL

                super().render(shaders)

                self._material = real_material

        # Restored unconditionally -- not just inside the bracket branch
        # above -- so a bracket-less terminal (self._bracket is None)
        # doesn't leave self._position/self._angle pointed at the name
        # label's own values after render() returns.
        self._vbo = real_vbo
        self._angle = real_angle
        self._scale = real_scale
        self._position = real_position

    @_check_types.do
    def _delete(self) -> None:
        """
        Separate the wires sharing the attach point, then tear the view down.
        """

        # self._name_cb.unbind()
        self._detach_extra_wires_at_wire_position2d()
        super()._delete()

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame",
        housing: _housing.Housing | None = None
    ) -> _Union["_terminal.Terminal", None]:

        """
        Start placing a new terminal from the schematic editor.

        A cavity is then picked for it; unlike the 3D editor there is no preview that
        follows the cursor. The part is picked in a search dialog, pre-filtered for the
        housing when one is given, or without one is the database editor's selection.
        Its dimensions are asked for when needed, then rows and a hidden facade are
        created and an add handler is armed (see
        ``add_handlers.editor_schematic.terminal``).

        :param mainframe: The application main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param housing: Housing the terminal is being added to, or None.
        :type housing: :class:`~harness_designer.objects.housing.Housing` | None

        :returns: The new terminal facade, or None when the user cancelled.
        :rtype: :class:`~harness_designer.objects.terminal.Terminal` | None
        """

        # avoid a cycle at import time
        from ...add_handlers.editor_schematic import terminal as _add_terminal
        from .. import terminal as _terminal_obj

        canvas = mainframe.editor2d.editor

        if housing is not None:
            initial_params = _terminal_3d.Terminal._search_params_for_housing(  # NOQA
                mainframe, housing)

        else:
            initial_params = None

        if housing is None:
            part_id = mainframe.editor_db.editor.terminals.GetSelection()
        else:
            part_id = None

        if part_id is None:
            dlg = _part_search.SearchDialog(mainframe, _editor_db.TerminalsPage,
                                            mainframe.global_db.terminals_table,
                                            'Add Terminal',
                                            initial_params=initial_params)

            if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                part_id = dlg.GetValue()
            else:
                part_id = None

            dlg.deleteLater()

            if part_id is None:
                return None

        ptables = mainframe.project.ptables
        part = ptables.global_db.terminals_table[part_id]

        estimates, suggested = (
            _terminal_handler.estimate_dimensions(mainframe, part))

        ed = ensure_dimensions(
            mainframe, part, part.part_number, estimates, suggested)

        if not ed:
            return None

        name = f'{part.manufacturer.name} {part.part_number}'

        pos3d = ptables.pjt_points3d_table.insert(0.0, 0.0, 0.0)
        pos2d = ptables.pjt_points2d_table.insert(0.0, 0.0, 0.0)

        db_obj = ptables.pjt_terminals_table.insert(
            part_id, name, pos2d.db_id, pos3d.db_id, None)

        facade = _terminal_obj.Terminal(mainframe, db_obj)
        facade.obj3d.is_visible = False

        handler = _add_terminal.Terminal(canvas, facade, part, housing)
        facade.objschematic._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.objschematic

        return facade

    @_check_types.do
    def can_drag(self) -> bool:
        """
        A terminal in a cavity stays where its housing puts it; a loose one can be moved.

        :returns: ``True`` for a loose terminal that has a position.
        :rtype: bool
        """

        return self.db_obj.cavity is None and self._position is not None

    @_check_types.do
    def can_rotate(self) -> bool:
        """
        A terminal in a cavity turns only with its housing; a loose one can be turned,
        in the same steps as a housing.

        :returns: ``True`` for a loose terminal that has an angle.
        :rtype: bool
        """

        return self.db_obj.cavity is None and self._angle is not None

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:

        """
        Forward events to an active add session, else do the generic handling.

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

        # avoid a cycle at import time
        from ...add_handlers.editor_schematic import terminal as _add_terminal

        if isinstance(self._active_handler, _add_terminal.Terminal):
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
    def get_context_menu(self) -> "TerminalMenu":
        """
        Build the right click menu, the way to draw a wire from the schematic.

        :returns: A new menu for this view.
        :rtype: :class:`TerminalMenu`
        """

        return TerminalMenu(self.editor2d.editor, self)

    @_check_types.do
    def _detach_extra_wires_at_wire_position2d(self) -> None:
        """
        Give every wire but the first on the shared attach point its own point.

        Unlike 3D and the peg board, the schematic has no per wire copy of a terminal's
        attach point: every wire points its start or stop at the same
        ``wire_position2d`` (not ``position2d``, the name anchor, which no wire attaches
        to), and seals are not drawn here, so nothing else needs cleaning up. The first
        wire found keeps the point, which becomes its own once the terminal row is
        gone; the others would stay joined through a point that no longer means a
        connection, so each gets a new one at the same coordinates.
        """

        ptables = self.mainframe.project.ptables
        point_id = self.db_obj.wire_position2d_id

        if point_id is None:
            return

        x, y, z = ptables.pjt_points2d_table[point_id].point.as_float
        seen_first = False

        for column in ('start_point2d_id', 'stop_point2d_id'):
            for row in ptables.pjt_wires_table.select('id', **{column: point_id}):
                wire_db = ptables.pjt_wires_table[row[0]]

                if not seen_first:
                    seen_first = True
                    continue

                new_point = ptables.pjt_points2d_table.insert(x, y, z)
                if column == 'start_point2d_id':
                    wire_db.start_position2d_id = new_point.db_id
                else:
                    wire_db.stop_position2d_id = new_point.db_id


class TerminalMenu(QtWidgets.QMenu):
    """
    Right click menu of a terminal in the schematic.

    The entries for a wire service loop, a seal and "Clone" are greyed out: the
    schematic cannot do those yet.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_schematic.EditorSchematicPanel", selected: "Terminal"):
        """
        Build the menu actions and submenus.

        :param canvas: The schematic editor panel.
        :type canvas: :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematicPanel`

        :param selected: The terminal's schematic view.
        :type selected: :class:`Terminal`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        action = self.addAction('Add Wire')
        action.triggered.connect(self.on_add_wire)

        action = self.addAction('Add Wire Service Loop')
        action.triggered.connect(self.on_add_wire_service_loop)
        action.setEnabled(False)

        action = self.addAction('Add Seal')
        action.triggered.connect(self.on_add_seal)
        action.setEnabled(False)

        self.addSeparator()

        rotate_menu = _context_menus.Rotate2DMenu(canvas, selected)
        self.addMenu(rotate_menu)

        mirror_menu = _context_menus.Mirror2DMenu(canvas, selected)
        self.addMenu(mirror_menu)

        self.addSeparator()
        action = self.addAction('Trace Circuit')
        action.triggered.connect(self.on_trace_circuit)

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
    def on_add_wire(self) -> None:
        """
        Start drawing a wire with this terminal as its start end.

        The flow is in ``add_handlers.editor_schematic.wire``; it is started from the
        event loop.
        """

        mainframe = self.selected.mainframe
        terminal_obj = self.selected.parent

        @_check_types.do
        def _do() -> None:
            """
            Start the wire add session at this terminal.
            """

            _wire_schematic.Wire.start_add(mainframe, terminal=terminal_obj)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_wire_service_loop(self) -> None:
        """
        The "Add Wire Service Loop" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_add_seal(self) -> None:
        """
        The "Add Seal" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_trace_circuit(self) -> None:
        """
        Highlight every object on this terminal's circuit.
        """

        _menu_ops.trace_circuit(self.selected)

    @_check_types.do
    def on_select(self) -> None:
        """
        Make this terminal the active selection in all of the editors.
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
        Delete this terminal from the project.
        """

        _menu_ops.delete_object(self.selected)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Open the properties of this terminal.
        """

        _menu_ops.show_properties(self.selected)
