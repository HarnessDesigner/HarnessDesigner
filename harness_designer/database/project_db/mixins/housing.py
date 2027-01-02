# © 2025-2026 Kevin G. Schlosser

"""
The owning housing column of a project row.

Defines :class:`HousingMixin`.
"""

from typing import TYPE_CHECKING, Union as _Union

from .base import BaseMixin
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import pjt_housing as _pjt_housing


class HousingMixin(BaseMixin):
    """
    The link from a housing accessory row to its housing (``housing_id``).
    """

    @property
    @_check_types.do
    def housing(self) -> _Union["_pjt_housing.PJTHousing", None]:
        """
        The housing this object belongs to.

        :returns: The housing row, or ``None`` when no housing is set.
        :rtype: :class:`~harness_designer.database.project_db.pjt_housing.PJTHousing` | None
        """

        db_id = self.housing_id
        if db_id is not None:
            return self._table.db.pjt_housings_table[db_id]

    @property
    @_check_types.do
    def housing_id(self) -> bytes | None:
        """
        Row id of the housing this object belongs to.

        :returns: The ``housing_id`` column, ``None`` when unset.
        :rtype: bytes | None
        """

        _rows = self._table.select('housing_id', id=self._db_id)
        return _rows[0][0] if _rows else None

    @housing_id.setter
    @_check_types.do
    def housing_id(self, value: bytes) -> None:
        """
        Move this object to another housing.

        :param value: Housing row id.
        :type value: bytes
        """

        self._table.update(self._db_id, housing_id=value)
        self._populate('housing_id')
