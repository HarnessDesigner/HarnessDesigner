# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a TPA lock, which is never drawn.
"""

from typing import TYPE_CHECKING

from . import base_pegboard as _base_pegboard
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl import shaders as _shaders
    from ...database.project_db import pjt_tpa_lock as _pjt_tpa_lock
    from .. import tpa_lock as _tpa_lock


class TPALock(_base_pegboard.BasePegboard):
    """
    Peg board view of a TPA (terminal position assurance) lock.

    It has no rendering presence on the board.
    """

    _parent: "_tpa_lock.TPALock" = None
    db_obj: "_pjt_tpa_lock.PJTTPALock"

    @_check_types.do
    def __init__(self, parent: "_tpa_lock.TPALock",
                 db_obj: "_pjt_tpa_lock.PJTTPALock"):
        """
        Build the placeholder view with no VBO, position or material.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.tpa_lock.TPALock`

        :param db_obj: Project database row of the TPA lock.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_tpa_lock.PJTTPALock`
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
