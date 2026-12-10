# © 2025-2026 Kevin G. Schlosser

"""
Shared base class for the project row mixins.

Defines :class:`BaseMixin` and re-exports ``DefaultStoredValue`` /
``DefaultStoredValueType``, the "not read yet" marker of the cached columns.
"""

from ..pjt_bases import (PJTTableBase, PJTEntryBase,
                         DefaultStoredValue as _DefaultStoredValue,
                         DefaultStoredValueType as _DefaultStoredValueType)
from .... import check_types as _check_types


DefaultStoredValue = _DefaultStoredValue
DefaultStoredValueType = _DefaultStoredValueType


class BaseMixin:
    """
    Base class of the project row mixins.

    It declares what every mixin expects the row class to provide: ``_table``,
    ``_db_id`` and ``_obj`` (the weak reference to the live scene object).
    """

    _table: PJTTableBase = None
    _db_id: int | bytes | None = None
    _obj = None

    @property
    @_check_types.do
    def table(self) -> PJTTableBase:
        """
        The table this row belongs to.

        :returns: The project table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_bases.PJTTableBase`
        """

        return self._table

    @_check_types.do
    def _populate(self, tag: str) -> None:
        """
        Notify the callbacks bound to a tag on this row.

        :param tag: The tag, usually the name of the value that changed.
        :type tag: str
        """

        PJTEntryBase._populate(self, tag)  # NOQA
