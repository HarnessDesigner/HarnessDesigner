# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a placed TPA lock.
"""

from typing import TYPE_CHECKING

from . import ObjectBase as _ObjectBase
from .objects_schematic import tpa_lock as _tpa_lock_schematic
from .objects_3d import tpa_lock as _tpa_lock_3d
from .objects_pegboard import tpa_lock as _tpa_lock_pegboard
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_tpa_lock as _pjt_tpa_lock


class TPALock(_ObjectBase):
    """
    A placed TPA (terminal position assurance) lock and its editor views.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    * db_obj: The lock's project database row.
    """

    objschematic: _tpa_lock_schematic.TPALock = None
    obj3d: _tpa_lock_3d.TPALock = None
    objpegboard: _tpa_lock_pegboard.TPALock = None
    db_obj: "_pjt_tpa_lock.PJTTPALock" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_tpa_lock.PJTTPALock", project_load: bool = False):
        """
        Build the views of a TPA lock and put it on the canvases.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The lock's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_tpa_lock.PJTTPALock`

        :param project_load: Whether the object is being built while its project
                             loads. Not used by this class.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _tpa_lock_3d.TPALock(self, db_obj)
        self.objpegboard = _tpa_lock_pegboard.TPALock(self, db_obj)
        self.objschematic = _tpa_lock_schematic.TPALock(self, db_obj)

        self.mainframe.add_object(self)

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the lock's views, its registry entry and its database row.
        """

        super().delete()
        self.mainframe.project.delete_tpa_lock(self.db_obj.db_id)
        self.db_obj.delete()
