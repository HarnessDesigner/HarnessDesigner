# © 2025-2026 Kevin G. Schlosser

"""
The 3D editor's placeholder view of a peg board concentric section widget.

See :class:`Section`.
"""

from typing import TYPE_CHECKING

from . import base_3d as _base_3d
from ... import check_types as _check_types


if TYPE_CHECKING:
    from .. import pegboard_section as _pegboard_section
    from ...database.project_db import pjt_pegboard_section as _pjt_pegboard_section


class Section(_base_3d.Base3D):
    """
    The inert 3D placeholder for a concentric section widget.

    The concentric section widget is peg board only, so this constructs as a fully
    inert placeholder, the same shape as
    :class:`~harness_designer.objects.objects_3d.table.Table` (and the
    no-vbo / no-position branch of
    :class:`~harness_designer.objects.objects_3d.note.Note`): ``vbo``, ``angle``,
    ``position``, ``scale`` and ``material`` are all ``None``, and it is marked
    not visible, so there is nothing to render.
    """

    parent: "_pegboard_section.PegboardSection" = None
    db_obj: "_pjt_pegboard_section.PJTPegboardSection" = None

    @_check_types.do
    def __init__(self, parent: "_pegboard_section.PegboardSection",
                 db_obj: "_pjt_pegboard_section.PJTPegboardSection"):
        """
        Build the placeholder view for a concentric section.

        :param parent: The section wrapper object this view belongs to.
        :type parent: :class:`~harness_designer.objects.pegboard_section.PegboardSection`

        :param db_obj: The section's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_pegboard_section.PJTPegboardSection`
        """

        super().__init__(parent, db_obj, None, None, None, None, None)
        self._is_visible = False
