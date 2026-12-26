# © 2025-2026 Kevin G. Schlosser

"""
Scene object of a box or line drawn in the schematic. It is shown there only.
"""

from typing import TYPE_CHECKING

from . import ObjectBase as _ObjectBase
from .objects_3d import electrical as _electrical_3d
from .objects_pegboard import electrical as _electrical_pegboard
from .objects_schematic import electrical_shape as _electrical_shape_schematic
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_electrical_shape as _pjt_electrical_shape


class ElectricalShape(_ObjectBase):
    """
    A schematic box or line and its schematic view.
    """

    objschematic: _electrical_shape_schematic.ElectricalShape = None
    db_obj: "_pjt_electrical_shape.PJTElectricalShape" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_electrical_shape.PJTElectricalShape", project_load: bool = False):
        """
        Build the view and put it on the schematic.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_electrical_shape.PJTElectricalShape`

        :param project_load: Whether the object is being built while its project loads.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.objschematic = _electrical_shape_schematic.ElectricalShape(self, db_obj)
        self.obj3d = _electrical_3d.Electrical(self, db_obj)
        self.objpegboard = _electrical_pegboard.Electrical(self, db_obj)

        self.mainframe.add_object(self)

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the view, the registry entry, the database row and its points.
        """

        points_table = self.mainframe.project.ptables.pjt_points2d_table
        point_ids = (self.db_obj.start_position2d_id, self.db_obj.stop_position2d_id)

        self.objschematic.forget()
        super().delete()
        self.mainframe.project.delete_electrical_shape(self.db_obj.db_id)
        self.db_obj.delete()

        for point_id in point_ids:
            points_table[point_id].delete()

        self.mainframe.editor2d.editor.Refresh(False)
