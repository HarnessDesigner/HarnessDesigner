# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a CPA lock, an inert placeholder.
"""

from typing import TYPE_CHECKING

from . import base_schematic as _base_schematic
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl import shaders as _shaders
    from ...database.project_db import pjt_cpa_lock as _pjt_cpa_lock
    from .. import cpa_lock as _cpa_lock


class CPALock(_base_schematic.BaseSchematic):
    """
    Inert schematic view of a CPA lock.

    CPA locks are mechanical accessories, which a wiring schematic does not
    show. The view exists so that the part
    has one in every editor.
    """

    _parent: "_cpa_lock.CPALock"
    db_obj: "_pjt_cpa_lock.PJTCPALock"

    @_check_types.do
    def __init__(self, parent: "_cpa_lock.CPALock",
                 db_obj: "_pjt_cpa_lock.PJTCPALock"):
        """
        Create the placeholder with no mesh, transform or material.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.cpa_lock.CPALock`

        :param db_obj: Project database row of the part.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_cpa_lock.PJTCPALock`
        """

        super().__init__(parent, db_obj, None, None,
                         None, None, None)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw nothing: a CPA lock has no schematic presence.

        :param shaders: The canvas's compiled shader programs. Not used.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        pass
