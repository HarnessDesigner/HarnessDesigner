# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of the concentric section widget, an inert placeholder.
"""

from typing import TYPE_CHECKING

from . import base_schematic as _base_schematic
from ... import check_types as _check_types


if TYPE_CHECKING:
    from .. import pegboard_section as _pegboard_section
    from ...database.project_db import pjt_pegboard_section as _pjt_pegboard_section


class Section(_base_schematic.BaseSchematic):
    """
    Inert schematic view of the concentric section widget.

    The widget is peg board only, so this view has no mesh and is not visible.
    """

    _parent: "_pegboard_section.PegboardSection" = None
    db_obj: "_pjt_pegboard_section.PJTPegboardSection" = None

    @_check_types.do
    def __init__(self, parent: "_pegboard_section.PegboardSection",
                 db_obj: "_pjt_pegboard_section.PJTPegboardSection"):
        """
        Create the invisible placeholder.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.pegboard_section.PegboardSection`

        :param db_obj: Project database row of the widget.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_pegboard_section.PJTPegboardSection`
        """

        self.db_obj = db_obj
        super().__init__(parent, db_obj, None, None, None, None, None)
        self._is_visible = False
