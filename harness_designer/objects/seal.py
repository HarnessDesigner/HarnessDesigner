# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a placed seal.
"""

from typing import TYPE_CHECKING

from . import ObjectBase as _ObjectBase
from .objects_schematic import seal as _seal_schematic
from .objects_3d import seal as _seal_3d
from .objects_pegboard import seal as _seal_pegboard
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_seal as _pjt_seal


class Seal(_ObjectBase):
    """
    A placed seal and its editor views.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    * db_obj: The seal's project database row.
    """

    objschematic: _seal_schematic.Seal = None
    obj3d: _seal_3d.Seal = None
    objpegboard: _seal_pegboard.Seal = None
    db_obj: "_pjt_seal.PJTSeal" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_seal.PJTSeal", project_load: bool = False):
        """
        Build the views of a seal and put it on the canvases.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The seal's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_seal.PJTSeal`

        :param project_load: Whether the object is being built while its project
                             loads. Not used by this class.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _seal_3d.Seal(self, db_obj)
        self.objpegboard = _seal_pegboard.Seal(self, db_obj)
        self.objschematic = _seal_schematic.Seal(self, db_obj)

        self.mainframe.add_object(self)

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Select the seal's owner instead of the seal.

        Seals are never directly selectable: all manipulation of a seal happens
        through whatever it is attached to. On select, the owner is the cavity
        holding its terminal, else the cavity it plugs, else the housing (for a mat
        seal). When no owner object is found, and on deselect, the seal itself is
        set as usual.

        :param flag: ``True`` to select, ``False`` to deselect.
        :type flag: bool
        """

        if flag:
            terminal = self.db_obj.terminal
            if terminal is not None:
                owner_db = terminal.cavity
            else:
                owner_db = self.db_obj.cavity
                if owner_db is None:
                    owner_db = self.db_obj.housing

            owner_obj = owner_db.get_object() if owner_db is not None else None
            if owner_obj is not None:
                owner_obj.set_selected(True)
                return

        super().set_selected(flag)

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the seal's views, its registry entry and its database row.
        """

        super().delete()
        self.mainframe.project.delete_seal(self.db_obj.db_id)
        self.db_obj.delete()
