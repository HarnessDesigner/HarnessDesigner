# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper with no database row behind it.
"""

from typing import TYPE_CHECKING

from . import ObjectBase as _ObjectBase
from .objects_3d import generic as _generic3d
from .objects_schematic import generic as _generic_schematic
from .objects_pegboard import generic as _generic_pegboard
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui


class Generic(_ObjectBase):
    """
    A scene object that has views but no database row.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view.
    """

    objschematic: _generic_schematic.Generic
    obj3d: _generic3d.Generic
    objpegboard: _generic_pegboard.Generic

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame"):
        """
        Build the three views of a generic object.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        super().__init__(mainframe, None)

        self.objschematic = _generic_schematic.Generic(self)
        self.obj3d = _generic3d.Generic(self)
        self.objpegboard = _generic_pegboard.Generic(self)
