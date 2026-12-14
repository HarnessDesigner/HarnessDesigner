# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a wire layout (a waypoint of a wire).
"""

from typing import TYPE_CHECKING

from . import ObjectBase as _ObjectBase
from .objects_3d import wire_layout as _wire3d_layout
from .objects_schematic import wire_layout as _wire_layout_schematic
from .objects_pegboard import wire_layout as _wire_layout_pegboard
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_wire_layout as _pjt_wire_layout


class WireLayout(_ObjectBase):
    """
    A wire's waypoint and its editor views.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    * db_obj: The layout's project database row (or a pseudo layout used only
              to draw a marker).
    """

    objschematic: _wire_layout_schematic.WireLayout = None
    obj3d: _wire3d_layout.WireLayout = None
    objpegboard: _wire_layout_pegboard.WireLayout = None
    db_obj: "_pjt_wire_layout.PJTWireLayout" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_wire_layout.PJTWireLayout", project_load: bool = False):
        """
        Build the views of a wire layout and put it on the canvases.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The layout's project database row, or a pseudo layout.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayout`

        :param project_load: Whether the object is being built while its project
                             loads. Not used by this class.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _wire3d_layout.WireLayout(self, db_obj)
        self.objpegboard = _wire_layout_pegboard.WireLayout(self, db_obj)
        self.objschematic = _wire_layout_schematic.WireLayout(self, db_obj)

        self.mainframe.add_object(self)

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the layout's views, its registry entry and its database row.

        Wires attached at the layout are not reconnected.
        """

        # TODO: If a layout has 2 wires attached the wire should be reconnected.
        super().delete()
        self.mainframe.project.delete_wire_layout(self.db_obj.db_id)
        self.db_obj.delete()
