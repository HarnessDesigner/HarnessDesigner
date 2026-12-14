# © 2025-2026 Kevin G. Schlosser

"""
The 3D view of the project's backdrop model.

See :class:`ProjectModel`.
"""

from typing import TYPE_CHECKING

from ...geometry import point as _point
from ...geometry import angle as _angle
from . import base_3d as _base_3d
from ...gl import vbo as _vbo
from ...gl import materials as _materials
from ... import config as _config
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...database.project_db import project as _project
    from .. import project_model as _project_model
    from ...gl import shaders as _shaders


Config = _config.Config.editor_3d


class ProjectModel(_base_3d.Base3D):
    """
    The 3D view of the model attached to the project itself.

    The project row has a model and a colour but no position, scale or angle
    columns, so the model is always placed at the origin with a fixed scale of 10
    and no rotation. It is drawn with a plastic material in the project's colour.
    """

    parent: "_project_model.ProjectModel" = None
    db_obj: "_project.Project" = None

    @_check_types.do
    def __init__(self, parent: "_project_model.ProjectModel", db_obj: "_project.Project",
                 vbo: _vbo.PooledVBOHandler):
        """
        Place the project model at the origin and refresh the 3D editor.

        :param parent: The wrapper object this view belongs to.
        :type parent: :class:`~harness_designer.objects.project_model.ProjectModel`

        :param db_obj: The project row; its colour is used for the material.
        :type db_obj: :class:`~harness_designer.database.project_db.project.Project`

        :param vbo: Pooled vertex buffer holding the model's mesh.
        :type vbo: :class:`~harness_designer.gl.vbo.PooledVBOHandler`
        """

        with parent.mainframe.editor3d.context:
            color = db_obj.color.ui
            scale = _point.Point(10.0, 10.0, 10.0)
            position = _point.Point(0.0, 0.0, 0.0)
            material = _materials.Plastic(color)
            angle = _angle.Angle.from_euler(0.0, 0.0, 0.0)

            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

        self._is_visible = True
        self.mainframe.editor3d.Refresh()

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the model is drawn with smooth shading, which is always the case.

        :returns: ``True``.
        :rtype: bool
        """

        return True

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        """
        Ignore the value; the project model is always smooth shaded.

        :param value: Requested smoothing setting, which is discarded.
        :type value: bool | None
        """

        pass

    @_check_types.do
    def get_context_menu(self) -> None:
        """
        Supply no context menu for the project model.
        """

        pass

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the model with the base 3D rendering.

        :param shaders: Shader program to draw with.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        super().render(shaders)
