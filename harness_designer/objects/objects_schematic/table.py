# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of the floating wire table, an inert placeholder.
"""

from typing import TYPE_CHECKING

from . import base_schematic as _base_schematic
from ... import check_types as _check_types


if TYPE_CHECKING:
    from .. import pegboard_table as _pegboard_table
    from ...database.project_db import pjt_pegboard_table as _pjt_pegboard_table


class Table(_base_schematic.BaseSchematic):
    """
    Inert schematic view of the floating wire table.

    The table is shown in the 3D and peg board editors only, so this view has no mesh and is not visible.
    """

    _parent: "_pegboard_table.PegboardTable" = None
    db_obj: "_pjt_pegboard_table.PJTPegboardTable" = None

    @_check_types.do
    def __init__(self, parent: "_pegboard_table.PegboardTable",
                 db_obj: "_pjt_pegboard_table.PJTPegboardTable"):
        """
        Create the invisible placeholder.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.pegboard_table.PegboardTable`

        :param db_obj: Project database row of the widget.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_pegboard_table.PJTPegboardTable`
        """

        self.db_obj = db_obj
        super().__init__(parent, db_obj, None, None, None, None, None)
        self._is_visible = False
