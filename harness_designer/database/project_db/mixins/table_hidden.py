# © 2025-2026 Kevin G. Schlosser

"""
The hidden flag of a row's peg board data table overlay.

Defines :class:`TableHiddenMixin`.
"""

from .base import BaseMixin
from .... import check_types as _check_types


class TableHiddenMixin(BaseMixin):
    """
    Shown or hidden flag of a row's peg board data table overlay.

    The overlay is the row's floating spreadsheet like data table
    (``gl.canvas_pegboard.tables_overlay.PegboardTableWidget``); the flag is the
    ``table_hidden`` column.
    """

    @property
    @_check_types.do
    def is_table_hidden(self) -> bool:
        """
        Whether the data table overlay is hidden.

        :returns: The stored flag, ``None`` when the row cannot be found.
        :rtype: bool
        """

        _rows = self._table.select('table_hidden', id=self._db_id)
        return bool(_rows[0][0]) if _rows else None

    @is_table_hidden.setter
    @_check_types.do
    def is_table_hidden(self, value: bool) -> None:
        """
        Set whether the data table overlay is hidden.

        :param value: The new flag.
        :type value: bool
        """

        self._table.update(self._db_id, table_hidden=int(value))
        self._populate('is_table_hidden')
