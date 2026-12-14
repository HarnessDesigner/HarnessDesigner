# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a placed wire marker.
"""

from typing import TYPE_CHECKING

from . import ObjectBase as _ObjectBase
from .objects_3d import wire_marker as _wire_marker_3d
from .objects_schematic import wire_marker as _wire_marker_schematic
from .objects_pegboard import wire_marker as _wire_marker_pegboard
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..database.project_db import pjt_wire_marker as _wire_marker
    from ..ui import mainframe as _mainframe


class WireMarker(_ObjectBase):
    """
    A placed wire marker and its editor views.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    * db_obj: The marker's project database row.
    """

    objschematic: _wire_marker_schematic.WireMarker = None
    obj3d: _wire_marker_3d.WireMarker = None
    objpegboard: _wire_marker_pegboard.WireMarker = None
    db_obj: "_wire_marker.PJTWireMarker" = None

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame",
                 db_obj: "_wire_marker.PJTWireMarker", project_load: bool = False):
        """
        Build the views of a wire marker and put it on the canvases.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The marker's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire_marker.PJTWireMarker`

        :param project_load: Whether the object is being built while its project
                             loads. Not used by this class.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _wire_marker_3d.WireMarker(self, db_obj)
        self.objpegboard = _wire_marker_pegboard.WireMarker(self, db_obj)
        self.objschematic = _wire_marker_schematic.WireMarker(self, db_obj)

        self.mainframe.add_object(self)

    @_check_types.do
    def select2d(self, evt) -> None:
        """
        Do nothing; an empty placeholder for selection in the schematic.

        :param evt: The event. Not used.
        """

        pass

    @_check_types.do
    def select3d(self, evt) -> None:
        """
        Do nothing; an empty placeholder for selection in the 3D editor.

        :param evt: The event. Not used.
        """

        pass

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the marker's views, its registry entry and its database row.
        """

        super().delete()
        self.mainframe.project.delete_wire_marker(self.db_obj.db_id)
        self.db_obj.delete()
