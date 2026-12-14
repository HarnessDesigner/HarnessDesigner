# © 2025-2026 Kevin G. Schlosser

"""
The 3D editor's placeholder view of a floating wire table.

See :class:`Table`.
"""

from typing import TYPE_CHECKING

from . import base_3d as _base_3d
from ... import check_types as _check_types


if TYPE_CHECKING:
    from .. import pegboard_table as _pegboard_table
    from ...database.project_db import pjt_pegboard_table as _pjt_pegboard_table


class Table(_base_3d.Base3D):
    """
    The inert 3D placeholder for a floating wire table.

    The wire table is not view specific (the same table exists in 3D and on the
    peg board, eventually with a real camera-facing billboard presence here too,
    see BUNDLE_DESIGN.md section 2.7). Until that is built, this constructs as a
    fully inert placeholder, the same shape as the no-vbo / no-position branch of
    :class:`~harness_designer.objects.objects_3d.note.Note`: ``vbo``, ``angle``,
    ``position``, ``scale`` and ``material`` are all ``None``, and it is marked
    not visible so that ``render()`` (which already does nothing when ``vbo`` is
    ``None``, see ``BaseVar.render``) has nothing to do regardless.
    """

    parent: "_pegboard_table.PegboardTable" = None
    db_obj: "_pjt_pegboard_table.PJTPegboardTable" = None

    @_check_types.do
    def __init__(self, parent: "_pegboard_table.PegboardTable",
                 db_obj: "_pjt_pegboard_table.PJTPegboardTable"):
        """
        Build the placeholder view for a wire table.

        :param parent: The table wrapper object this view belongs to.
        :type parent: :class:`~harness_designer.objects.pegboard_table.PegboardTable`

        :param db_obj: The table's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_pegboard_table.PJTPegboardTable`
        """

        super().__init__(parent, db_obj, None, None, None, None, None)
        self._is_visible = False
