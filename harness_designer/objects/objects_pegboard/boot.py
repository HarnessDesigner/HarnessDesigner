# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a boot, currently a placeholder with nothing to draw.
"""

from typing import TYPE_CHECKING

from . import base_pegboard as _base_pegboard
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl import shaders as _shaders
    from ...database.project_db import pjt_boot as _pjt_boot
    from .. import boot as _boot


class Boot(_base_pegboard.BasePegboard):
    """
    Peg board view of a boot.

    It has no rendering presence yet: ``PJTBoot`` has no peg board position,
    angle or visibility columns, so the database has to gain them first (see the
    note in :meth:`__init__`).
    """

    _parent: "_boot.Boot" = None
    db_obj: "_pjt_boot.PJTBoot"

    @_check_types.do
    def __init__(self, parent: "_boot.Boot", db_obj: "_pjt_boot.PJTBoot"):
        """
        Build the placeholder view with no VBO, position or material.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.boot.Boot`

        :param db_obj: Project database row of the boot.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_boot.PJTBoot`
        """

        # TODO: A boot will need a real peg-board presence (it's the
        #       other thing, besides a wire service loop, that can sit at
        #       a housing's cable-exit and needs to be visible there --
        #       see wire_service_loop.py's own docstring: "the only time
        #       the wire service loops will be rendered is if there is no
        #       boot or if the boot is not visible"). PJTBoot currently
        #       has no pegboard mixins at all (no Position/Angle/Visible
        #       PegboardMixin -- checked, unlike wire/bundle/transition/
        #       housing which already have them), so this needs a
        #       database change first (add those mixins/columns, same
        #       pattern as the other anchor types) before this class can
        #       do anything real. Revisit once the database side is
        #       worked out.
        super().__init__(parent, db_obj, None, None,
                         None, None, None)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw nothing.

        :param shaders: Shader program, not used.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        pass
