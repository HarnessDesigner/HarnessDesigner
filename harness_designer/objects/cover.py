# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a placed housing cover.
"""

from typing import TYPE_CHECKING

from . import ObjectBase as _ObjectBase
from .objects_schematic import cover as _cover_schematic
from .objects_3d import cover as _cover_3d
from .objects_pegboard import cover as _cover_pegboard
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_cover as _pjt_cover


class Cover(_ObjectBase):
    """
    A placed cover and its three editor views.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    * db_obj: The cover's project database row.
    """

    objschematic: _cover_schematic.Cover = None
    obj3d: _cover_3d.Cover = None
    objpegboard: _cover_pegboard.Cover = None
    db_obj: "_pjt_cover.PJTCover" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_cover.PJTCover", project_load: bool = False):
        """
        Build the views of a cover and put it on the canvases.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The cover's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_cover.PJTCover`

        :param project_load: Whether the object is being built while its project
                             loads. Not used by this class.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _cover_3d.Cover(self, db_obj)
        self.objpegboard = _cover_pegboard.Cover(self, db_obj)
        self.objschematic = _cover_schematic.Cover(self, db_obj)

        self.mainframe.add_object(self)

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the cover's views, its registry entry and its database row.
        """

        super().delete()
        self.mainframe.project.delete_cover(self.db_obj.db_id)
        self.db_obj.delete()
