# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a project model, which is never drawn.
"""

from typing import TYPE_CHECKING

from . import base_pegboard as _base_pegboard
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl import shaders as _shaders
    from ...database.project_db import project as _project
    from .. import project_model as _project_model


class ProjectModel(_base_pegboard.BasePegboard):
    """
    Peg board view of a project model with no rendering presence.
    """

    _parent: "_project_model.ProjectModel" = None
    db_obj: "_project.Project" = None

    @_check_types.do
    def __init__(self, parent: "_project_model.ProjectModel", db_obj: "_project.Project"):
        """
        Build the placeholder view with no VBO, position or material.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.project_model.ProjectModel`

        :param db_obj: Database row of the project.
        :type db_obj: :class:`~harness_designer.database.project_db.project.Project`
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
