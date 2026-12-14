# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a placed boot.
"""

from typing import TYPE_CHECKING

from . import ObjectBase as _ObjectBase
from .objects_schematic import boot as _boot_schematic
from .objects_3d import boot as _boot_3d
from .objects_pegboard import boot as _boot_pegboard
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_boot as _pjt_boot


class Boot(_ObjectBase):
    """
    A placed boot and its three editor views.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    * db_obj: The boot's project database row.
    """

    objschematic: _boot_schematic.Boot = None
    obj3d: _boot_3d.Boot = None
    objpegboard: _boot_pegboard.Boot = None
    db_obj: "_pjt_boot.PJTBoot" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_boot.PJTBoot", project_load: bool = False):
        """
        Build the views of a boot and put it on the canvases.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The boot's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_boot.PJTBoot`

        :param project_load: Whether the object is being built while its project
                             loads. Not used by this class.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _boot_3d.Boot(self, db_obj)
        self.objpegboard = _boot_pegboard.Boot(self, db_obj)
        self.objschematic = _boot_schematic.Boot(self, db_obj)

        self.mainframe.add_object(self)

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the boot's views, its registry entry and its database row.
        """

        super().delete()
        self.mainframe.project.delete_boot(self.db_obj.db_id)
        self.db_obj.delete()
