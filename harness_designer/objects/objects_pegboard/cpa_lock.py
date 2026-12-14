# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a CPA lock, which is never drawn.
"""

from typing import TYPE_CHECKING

from . import base_pegboard as _base_pegboard
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl import shaders as _shaders
    from ...database.project_db import pjt_cpa_lock as _pjt_cpa_lock
    from .. import cpa_lock as _cpa_lock


class CPALock(_base_pegboard.BasePegboard):
    """
    Peg board view of a CPA (connector position assurance) lock.

    It has no rendering presence on the board.
    """

    _parent: "_cpa_lock.CPALock"
    db_obj: "_pjt_cpa_lock.PJTCPALock"

    @_check_types.do
    def __init__(self, parent: "_cpa_lock.CPALock",
                 db_obj: "_pjt_cpa_lock.PJTCPALock"):
        """
        Build the placeholder view with no VBO, position or material.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.cpa_lock.CPALock`

        :param db_obj: Project database row of the CPA lock.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_cpa_lock.PJTCPALock`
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
