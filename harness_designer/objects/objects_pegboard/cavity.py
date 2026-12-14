# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a cavity, which is never drawn.
"""

from typing import TYPE_CHECKING

from . import base_pegboard as _base_pegboard
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl import shaders as _shaders
    from ...database.project_db import pjt_cavity as _pjt_cavity
    from .. import cavity as _cavity


class Cavity(_base_pegboard.BasePegboard):
    """
    Peg board view of a cavity.

    A cavity is a sub-feature of a housing, not an independently placed part, so
    it has nothing to draw on the board (a seated terminal resolves through its
    housing's anchor). It does carry the cavity's real peg board position and
    angle so that placement code can read them.
    """

    db_obj: "_pjt_cavity.PJTCavity"

    @_check_types.do
    def __init__(self, parent: "_cavity.Cavity", db_obj: "_pjt_cavity.PJTCavity"):
        """
        Build the view with the cavity's position and angle but no VBO.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.cavity.Cavity`

        :param db_obj: Project database row of the cavity.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`
        """

        # No vbo (never rendered directly -- a seated terminal/seal
        # reads its own independent position_pegboard/angle_pegboard,
        # same as objects_3d.terminal.Terminal/objects_3d.seal.Seal read
        # position3d/angle3d directly rather than deriving it from the
        # cavity at render time; whatever writes those columns at
        # seating/placement time is what actually needs the cavity's own
        # position/angle available to compute from). pjt_points_pegboard
        # already stores a real x/y/z (see PJTPointPegboard.point), so
        # angle_pegboard/position_pegboard are real, bound, Y-aware
        # values -- passing them through here (rather than None/None)
        # is what makes them available for that placement code to read.
        super().__init__(parent, db_obj, None, db_obj.angle_pegboard,
                         db_obj.position_pegboard, None, None)

        # position_pegboard is explicitly written once, at housing-
        # placement time, by add_handlers.editor_3d.housing.Housing's own
        # LEFT_UP finalize handler (added to the housing's own finalized
        # peg-board position, from the catalog's declared local offset)
        # -- not lazily guessed here from "is x/z still 0.0" (a real
        # local offset can genuinely BE (0.0, 0.0), which that guard
        # can't tell apart from "never seeded" -- confirmed 2026-09-07,
        # Kevin, hence deleted).

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw nothing.

        :param shaders: Shader program, not used.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        pass
