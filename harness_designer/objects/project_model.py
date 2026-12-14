# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a project's own 3D model.
"""

from typing import TYPE_CHECKING

from . import ObjectBase as _ObjectBase
from .objects_schematic import project_model as _project_model_schematic
from .objects_3d import project_model as _project_model_3d
from .objects_pegboard import project_model as _project_model_pegboard
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import project as _project
    from ..gl import vbo as _vbo


class ProjectModel(_ObjectBase):
    """
    The 3D model that belongs to the project itself, not to a catalog part.

    It can never be selected.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    * db_obj: The project's database row.
    """

    objschematic: _project_model_schematic.ProjectModel = None
    obj3d: _project_model_3d.ProjectModel = None
    objpegboard: _project_model_pegboard.ProjectModel = None
    db_obj: "_project.Project" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_project.Project", vbo: "_vbo.PooledVBOHandler"):
        """
        Build the views of the project model and put it on the canvases.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The project's database row.
        :type db_obj: :class:`~harness_designer.database.project_db.project.Project`

        :param vbo: The loaded mesh of the model, drawn by the 3D view.
        :type vbo: :class:`~harness_designer.gl.vbo.PooledVBOHandler`
        """

        super().__init__(mainframe, db_obj)

        self.obj3d = _project_model_3d.ProjectModel(self, db_obj, vbo)
        self.objpegboard = _project_model_pegboard.ProjectModel(self, db_obj)
        self.objschematic = _project_model_schematic.ProjectModel(self, db_obj)

        self.mainframe.add_object(self)

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Ignore the request: the project model is not selectable.

        :param flag: Requested selection state. Not used.
        :type flag: bool
        """

        pass

    @property
    @_check_types.do
    def is_selected(self) -> bool:
        """
        Whether the model is selected.

        :returns: Always ``False``.
        :rtype: bool
        """

        return False
