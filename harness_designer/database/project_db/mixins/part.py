# © 2025-2026 Kevin G. Schlosser

"""
The catalog part column of a project row.

Defines :class:`PartMixin`.
"""

from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from .... import check_types as _check_types


class PartMixin(BaseMixin):
    """
    The link from a placed project row to its catalog part (``part_id``).

    The row class supplies the ``part`` property that reads the part itself and
    caches it in ``_stored_part``.
    """
    
    _stored_part: DefaultStoredValueType | None = DefaultStoredValue

    @property
    @_check_types.do
    def part_id(self) -> bytes:
        """
        Row id of the catalog part in the global database.

        :returns: The ``part_id`` column, ``None`` when the row cannot be found.
        :rtype: bytes
        """

        _rows = self._table.select('part_id', id=self._db_id)
        return _rows[0][0] if _rows else None

    @part_id.setter
    @_check_types.do
    def part_id(self, value: bytes) -> None:
        """
        Change the part and drop the cached part row.

        :param value: Catalog part row id.
        :type value: bytes
        """

        self._stored_part = DefaultStoredValue

        self._table.update(self._db_id, part_id=value)
        self._populate('part_id')
