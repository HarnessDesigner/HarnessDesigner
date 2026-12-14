# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a cover, which is never drawn.
"""

from typing import TYPE_CHECKING

from . import base_pegboard as _base_pegboard
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl import shaders as _shaders
    from ...database.project_db import pjt_cover as _pjt_cover
    from .. import cover as _cover


class Cover(_base_pegboard.BasePegboard):
    """
    Peg board view of a cover.

    A cover is a mounted part of a housing assembly and is not positioned on the
    board by itself; the housing's anchor stands for it.
    """

    db_obj: "_pjt_cover.PJTCover"

    @_check_types.do
    def __init__(self, parent: "_cover.Cover", db_obj: "_pjt_cover.PJTCover"):
        """
        Build the placeholder view with no VBO, position or material.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.cover.Cover`

        :param db_obj: Project database row of the cover.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_cover.PJTCover`
        """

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
