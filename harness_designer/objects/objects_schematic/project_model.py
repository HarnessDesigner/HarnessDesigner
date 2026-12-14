# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of the project model, an inert placeholder.
"""

from typing import TYPE_CHECKING

from . import base_schematic as _base_schematic
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl import shaders as _shaders
    from ...database.project_db import project as _project
    from .. import project_model as _project_model


class ProjectModel(_base_schematic.BaseSchematic):
    """
    Inert schematic view of the model attached to the project.

    The model is a 3D reference object, so nothing is drawn here.
    """

    _parent: "_project_model.ProjectModel" = None
    db_obj: "_project.Project" = None

    @_check_types.do
    def __init__(self, parent: "_project_model.ProjectModel", db_obj: "_project.Project"):
        """
        Create the placeholder with no mesh, transform or material.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.project_model.ProjectModel`

        :param db_obj: Project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.project.Project`
        """

        super().__init__(parent, db_obj, None, None,
                         None, None, None)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw nothing: the project model has no schematic presence.

        :param shaders: The canvas's compiled shader programs. Not used.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        pass
