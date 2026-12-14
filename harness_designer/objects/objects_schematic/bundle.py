# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a bundle, an inert placeholder.
"""

from typing import TYPE_CHECKING

from . import base_schematic as _base_schematic
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl import shaders as _shaders
    from ...database.project_db import pjt_bundle as _pjt_bundle
    from .. import bundle as _bundle


class Bundle(_base_schematic.BaseSchematic):
    """
    Inert schematic view of a bundle.

    Bundles are drawn in the 3D and peg board editors only. The view exists so that the part
    has one in every editor.
    """

    _parent: "_bundle.Bundle" = None
    db_obj: "_pjt_bundle.PJTBundle"

    @_check_types.do
    def __init__(self, parent: "_bundle.Bundle",
                 db_obj: "_pjt_bundle.PJTBundle"):
        """
        Create the placeholder with no mesh, transform or material.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.bundle.Bundle`

        :param db_obj: Project database row of the part.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`
        """

        super().__init__(parent, db_obj, None, None,
                         None, None, None)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw nothing: a bundle has no schematic presence.

        :param shaders: The canvas's compiled shader programs. Not used.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        pass
