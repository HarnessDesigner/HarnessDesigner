# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a wire service loop, which is a single undrawn point.
"""

from typing import TYPE_CHECKING

import numpy as np

from . import base_pegboard as _base_pegboard
from ...gl import materials as _materials
from ...shapes import cylinder_helix as _cylinder_helix
from ...geometry import point as _point
from ...geometry import angle as _angle
from ... import check_types as _check_types
from ... import config as _config
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ...gl import shaders as _shaders
    from ...database.project_db import pjt_wire_service_loop as _pjt_wire_service_loop
    from .. import wire_service_loop as _wire_service_loop


Config = _config.Config.editor_pegboard


# First-pass, fixed placement margin (mm) -- how far off a housing's own
# peg-board anchor a service loop is seeded when it has never been placed
# before (still sitting at the fresh-row (0.0, 0.0) default). Not derived
# from the housing's real footprint (would need its peg-board OBB, not
# available yet) -- a simple, adjustable placeholder until real collision/
# layout handling for peg-board service loops exists, matching the "we'll
# get to wire rendering later" scope this was built under.
_HOUSING_OFFSET_MM = 25.0

# points are float32: two this close together are the same place
_SAME_PLACE_MM = 1e-4


# TODO: update this along with the 3D wire service loop to the new style of wire rendering.
#       It still loads the old loop mesh (shapes/cylinder_helix.py), though it never draws it.
@capturable()
class WireServiceLoop(_base_pegboard.BasePegboard):
    """
    Peg board view of a wire service loop.

    A loop is one point on the board and is not drawn: the length it adds to its
    wire is counted in the wire's length
    (``handlers.rope_pull_handler._pinned_info``), and its start and stop points are
    kept on one spot, where the two wires on either side of it meet (2026-11-11).
    The helix mesh of the 3D loop (``shapes.cylinder_helix``) is still made only
    because ``BasePegboard`` leaves the position unbound without one.

    ``point3d_id`` holds the start point's peg board id, which the canvas uses to
    match it to the bundle graph.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_p2', severity=2),
        Attr('_last_centroid', severity=1),
    )

    _parent: "_wire_service_loop.WireServiceLoop" = None
    db_obj: "_pjt_wire_service_loop.PJTWireServiceLoop"

    @_check_types.do
    def __init__(self, parent: "_wire_service_loop.WireServiceLoop",
                 db_obj: "_pjt_wire_service_loop.PJTWireServiceLoop"):
        """
        Build the loop, put its stop point on its start point and seed it.

        A loop still at the new row default position (0, 0) is moved next to the
        housing its terminal is seated in. No seed rotation is applied to
        ``angle_pegboard``; the helix has no obvious natural orientation on the board.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop`

        :param db_obj: Project database row of the service loop.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire_service_loop.PJTWireServiceLoop`
        """

        # Y axis is honored -- start_position_pegboard already stores a
        # real x/y/z (pjt_points_pegboard has all 3 columns, see
        # PJTPointPegboard.point), no separate handling needed here.
        #
        # angle_pegboard starts at identity (fresh-row default), same as
        # housing/terminal's own -- unlike transition's fixed local mesh
        # convention (always confined to Z=0, so a single corrective
        # rotation is always correct), this mesh's "natural" coil
        # orientation isn't a simple fixed offset the way a straight
        # part's is (see shapes/cylinder_helix.py's own path-following
        # construction), so no seed rotation is applied here -- the user
        # rotates it to taste once, same as housing/terminal, rather
        # than this guessing at a default that might read backwards.
        #
        # The only time the wire service loops will be rendered is if
        # there is no boot or if the boot is not visible.
        self._part = db_obj.part

        # A loop is not drawn on the board (2026-11-11, user): the length it adds to a wire is counted in the wire's length
        # (handlers.rope_pull_handler._pinned_info), but the loop itself is one point there, its start and stop on one spot, which is
        # where the two wires on its sides meet. The mesh is only here because BasePegboard leaves the position unbound without one:
        # it is never drawn (render below) and the stop point is not derived from it (_sync_stop_position).
        diameter = self._part.od_mm
        scale = _point.Point(diameter, diameter, diameter)
        material = _materials.Plastic(self._part.color.ui)

        position = db_obj.start_position_pegboard
        position2 = db_obj.stop_position_pegboard

        self._last_centroid: np.ndarray | None = None

        with parent.mainframe.editor_pegboard.context:
            vbo = _cylinder_helix.create_vbo()

            super().__init__(
                parent, db_obj,
                vbo=vbo,
                angle=db_obj.angle_pegboard,
                position=position,
                scale=scale,
                material=material,
            )

        self._p1 = position
        self._p2 = position2

        self._last_centroid = self._world_centroid()
        self._sync_stop_position()

        # Identity key for gl.canvas_pegboard's bundle-graph matching --
        # a service loop has no single position_pegboard the way housing/
        # terminal/transition/splice do (StartStopPositionPegboardMixin,
        # not PositionPegboardMixin), so key off the start point, same
        # "pick one" simplification splice.py uses for the same reason.
        self.point3d_id = db_obj.start_position_pegboard_id

        # Seed a sensible initial peg-board position -- placed close to
        # the housing its terminal is seated in, so the loop's own wires
        # stay visually near where they actually connect (only the first
        # time ever; position_pegboard starts at the (0.0, 0.0) fresh-row
        # default, same sentinel convention every other anchor type here
        # uses -- see housing.py's own comment on this).
        if self._position.x == 0.0 and self._position.z == 0.0:
            self._seed_position_near_housing()

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the loop is drawn with smooth shading.

        :returns: The row's setting, or the configured default for wires when it has
                  none.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_wires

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

    @_check_types.do
    def _world_centroid(self) -> np.ndarray:
        """
        Get where the loop is, which is its position since it has no drawn mesh.

        :returns: A copy of the position as ``(x, y, z)``.
        :rtype: :class:`numpy.ndarray`
        """

        return self._position.as_numpy.copy()

    @_check_types.do
    def _sync_stop_position(self) -> None:
        """
        Move the stop point onto the start point.
        """

        # adding nothing to a point still runs every callback on it and saves the row again
        if not np.allclose(self._position.as_numpy, self._p2.as_numpy, rtol=0.0, atol=_SAME_PLACE_MM):
            self._p2 += self._position - self._p2

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw nothing: a loop is not drawn on the board.

        :param shaders: The canvas's compiled shader programs. Not used.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Keep the stop point and centroid baseline in step with the start point.

        :param position: The position that changed.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        super()._update_position(position)
        self._sync_stop_position()
        self._last_centroid = self._world_centroid()

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
        """
        Apply a rotation about the loop's centroid rather than its start point.

        The start position is shifted by however far the centroid would otherwise have
        moved, before the base class updates the boxes. Only this object's own position
        listener is unbound for that write, so others sharing the point, such as an
        attached wire end, still see the move.

        :param angle: The angle that changed.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

        if self._last_centroid is not None:
            # Where the centroid would land if the position stayed put,
            # under the angle that was just applied.
            unshifted_centroid = self._world_centroid()
            delta = self._last_centroid - unshifted_centroid

            if not np.allclose(delta, 0.0, atol=1e-9):
                self._position.unbind(self._update_position)

                try:
                    self._position += _point.Point(*[float(v) for v in delta])
                finally:
                    self._position.bind(self._update_position)

        super()._update_angle(angle)

        self._sync_stop_position()
        self._last_centroid = self._world_centroid()

    @_check_types.do
    def _seed_position_near_housing(self) -> None:
        """
        Place the loop a fixed margin from its terminal's housing.

        The margin is ``_HOUSING_OFFSET_MM`` along X from the housing's peg board
        position. It is a simple placeholder, not derived from the housing's real
        footprint, which is not available yet. Nothing happens when the terminal cannot
        be found or is not seated in a housing.
        """

        terminal = self.db_obj.terminal
        if terminal is None:
            return

        cavity = terminal.cavity
        if cavity is None:
            return

        housing = cavity.housing
        if housing is None:
            return

        housing_pos = housing.position_pegboard
        self._position.x = float(housing_pos.x) + _HOUSING_OFFSET_MM
        self._position.z = float(housing_pos.z)
