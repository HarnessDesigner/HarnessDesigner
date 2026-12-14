# © 2025-2026 Kevin G. Schlosser

"""
Scene object wrapper for a bundle layout (a waypoint of a bundle).
"""

from typing import TYPE_CHECKING

from . import ObjectBase as _ObjectBase
from .objects_schematic import bundle_layout as _bundle_layout_schematic
from .objects_3d import bundle_layout as _bundle_layout_3d
from .objects_pegboard import bundle_layout as _bundle_layout_pegboard
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.project_db import pjt_bundle_layout as _pjt_bundle_layout


class BundleLayout(_ObjectBase):
    """
    A bundle's waypoint and its editor views.

    Public attributes:

    * obj3d: The 3D editor view.
    * objpegboard: The peg board view.
    * objschematic: The schematic view object.
    * db_obj: The layout's project database row.
    """

    objschematic: _bundle_layout_schematic.BundleLayout = None
    obj3d: _bundle_layout_3d.BundleLayout = None
    objpegboard: _bundle_layout_pegboard.BundleLayout = None
    db_obj: "_pjt_bundle_layout.PJTBundleLayout" = None

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 db_obj: "_pjt_bundle_layout.PJTBundleLayout", project_load: bool = False):
        """
        Build the views of a bundle layout and put it on the canvases.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param db_obj: The layout's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_bundle_layout.PJTBundleLayout`

        :param project_load: Whether the object is being built while its project
                             loads. Not used by this class.
        :type project_load: bool
        """

        db_obj.set_object(self)
        db_obj.add_object(self)

        super().__init__(mainframe, db_obj)

        self.obj3d = _bundle_layout_3d.BundleLayout(self, db_obj)
        self.objpegboard = _bundle_layout_pegboard.BundleLayout(self, db_obj)
        self.objschematic = _bundle_layout_schematic.BundleLayout(self, db_obj)

        self.mainframe.add_object(self)

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the layout's views, its registry entry and its database row.

        The bundles on either side of the layout are not reconnected.
        """

        # TODO: handle deleting a layout
        #       if the layout has 2 bundles attached to it that means the
        #       deletion of the layout was started by the user and the bundle
        #       needs to be reconnected. If the layout only has a single
        #       bundle connection made it to then only the layout itself should
        #       be deleted and no reconnect should be made.
        super().delete()
        self.mainframe.project.delete_bundle_layout(self.db_obj.db_id)
        self.db_obj.delete()

