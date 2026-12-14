# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a placed CPA lock.
"""

from typing import TYPE_CHECKING

from . import ObjectBase as _ObjectBase
from .objects_schematic import cpa_lock as _cpa_lock_schematic
from .objects_3d import cpa_lock as _cpa_lock_3d
from .objects_pegboard import cpa_lock as _cpa_lock_pegboard
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_cpa_lock as _pjt_cpa_lock


class CPALock(_ObjectBase):
    """
    A placed CPA (connector position assurance) lock and its editor views.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    * db_obj: The lock's project database row.
    """

    objschematic: _cpa_lock_schematic.CPALock = None
    obj3d: _cpa_lock_3d.CPALock = None
    objpegboard: _cpa_lock_pegboard.CPALock = None
    db_obj: "_pjt_cpa_lock.PJTCPALock" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_cpa_lock.PJTCPALock", project_load: bool = False):
        """
        Build the views of a CPA lock and put it on the canvases.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The lock's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_cpa_lock.PJTCPALock`

        :param project_load: Whether the object is being built while its project
                             loads. Not used by this class.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _cpa_lock_3d.CPALock(self, db_obj)
        self.objpegboard = _cpa_lock_pegboard.CPALock(self, db_obj)
        self.objschematic = _cpa_lock_schematic.CPALock(self, db_obj)

        self.mainframe.add_object(self)

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the lock's views, its registry entry and its database row.
        """

        super().delete()
        self.mainframe.project.delete_cpa_lock(self.db_obj.db_id)
        self.db_obj.delete()
