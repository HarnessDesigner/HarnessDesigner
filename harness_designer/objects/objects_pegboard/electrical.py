# © 2025-2026 Kevin G. Schlosser

"""
Inert view of a schematic symbol or trace, so this editor can hold one as its
selected object. It is never drawn or picked.
"""

from typing import TYPE_CHECKING

from . import base_pegboard as _base_pegboard
from ... import check_types as _check_types


if TYPE_CHECKING:
    from .. import object_base as _object_base
    from ...database.project_db import pjt_bases as _pjt_bases


class Electrical(_base_pegboard.BasePegboard):
    """
    The placeholder view.
    """

    @_check_types.do
    def __init__(self, parent: "_object_base.ObjectBase", db_obj: "_pjt_bases.PJTEntryBase"):
        """
        Build the hidden placeholder.

        :param parent: The symbol or trace object.
        :type parent: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param db_obj: Its project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_bases.PJTEntryBase`
        """

        super().__init__(parent, db_obj)

        # the row has no visibility column for this editor
        self._is_visible = False
