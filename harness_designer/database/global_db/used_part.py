# © 2025-2026 Kevin G. Schlosser

"""Global-DB table class for ``used_parts``.

Tracks accessory parts (TPA lock, CPA lock, cover, terminal) that have
previously been used together with a given housing. Intended to back a
"recently used with this housing" lookup in the UI; see
:mod:`harness_designer.database.create_database.used_parts` for the schema.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from ..create_database import used_parts as _used_parts
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class UsedPartsTable(TableBase):
    """Manage the ``used_parts`` history table."""

    __table_name__ = 'used_parts'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``used_parts`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        return _used_parts.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, _: "_splash_screen.Splash") -> None:
        """
        Create the ``used_parts`` table from its schema definition.

        :param _: Start-up splash screen; not used.
        :type _: :class:`~harness_designer.splash_screen.Splash`
        """

        _used_parts.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``used_parts`` table is missing.
        """

        _used_parts.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["UsedPart"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`UsedPart` per row.
        :rtype: Iterable[:class:`UsedPart`]
        """

        for db_id in TableBase.__iter__(self):
            yield UsedPart(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes) -> "UsedPart":
        """
        Return the usage row with the given id.

        :param item: Row id.
        :type item: int | bytes

        :returns: The row wrapper.
        :rtype: :class:`UsedPart`

        :raises KeyError: No row has that id.
        """

        if item in UsedPart or item in self:
            return UsedPart(self, item)

        raise KeyError(item)

    @_check_types.do
    def for_housing(self, housing_id: bytes) -> list["UsedPart"]:
        """
        Return every recorded usage row for a housing.

        :param housing_id: Row id of the housing.
        :type housing_id: bytes

        :returns: The usage rows, empty when there are none.
        :rtype: list[:class:`UsedPart`]
        """

        rows = self.select('id', housing_id=housing_id)
        return [UsedPart(self, row[0]) for row in rows]

    @_check_types.do
    def insert(self, housing_id: bytes, tpa_lock_id: bytes | None = None, cpa_lock_id: bytes | None = None,
               cover_id: bytes | None = None, terminal_id: bytes | None = None) -> "UsedPart":
        """
        Record that accessory parts were used with a housing.

        :param housing_id: Row id of the housing.
        :type housing_id: bytes

        :param tpa_lock_id: Row id of the TPA lock.
        :type tpa_lock_id: bytes | None

        :param cpa_lock_id: Row id of the CPA lock.
        :type cpa_lock_id: bytes | None

        :param cover_id: Row id of the cover.
        :type cover_id: bytes | None

        :param terminal_id: Row id of the terminal.
        :type terminal_id: bytes | None

        :returns: The new row.
        :rtype: :class:`UsedPart`
        """

        db_id = TableBase.insert(
            self, housing_id=housing_id, tpa_lock_id=tpa_lock_id,
            cpa_lock_id=cpa_lock_id, cover_id=cover_id, terminal_id=terminal_id)

        return UsedPart(self, db_id)


class UsedPart(EntryBase):
    """
    One row of the ``used_parts`` history table.

    It ties a housing to the accessory parts used with it; the columns that
    do not apply are ``None``.
    """

    _table: UsedPartsTable = None

    _stored_housing_id: DefaultStoredValueType | bytes = DefaultStoredValue

    @property
    @_check_types.do
    def housing_id(self) -> bytes:
        """
        Return the row id of the housing.

        Cached after the first read.

        :returns: The ``housing_id`` column.
        :rtype: bytes
        """

        if self._stored_housing_id is DefaultStoredValue:
            self._stored_housing_id = self._table.select('housing_id', id=self._db_id)[0][0]

        return self._stored_housing_id

    _stored_tpa_lock_id: DefaultStoredValueType | bytes | None = DefaultStoredValue

    @property
    @_check_types.do
    def tpa_lock_id(self) -> bytes | None:
        """
        Return the row id of the TPA lock.

        Cached after the first read.

        :returns: The ``tpa_lock_id`` column.
        :rtype: bytes | None
        """

        if self._stored_tpa_lock_id is DefaultStoredValue:
            self._stored_tpa_lock_id = self._table.select('tpa_lock_id', id=self._db_id)[0][0]

        return self._stored_tpa_lock_id

    _stored_cpa_lock_id: DefaultStoredValueType | bytes | None = DefaultStoredValue

    @property
    @_check_types.do
    def cpa_lock_id(self) -> bytes | None:
        """
        Return the row id of the CPA lock.

        Cached after the first read.

        :returns: The ``cpa_lock_id`` column.
        :rtype: bytes | None
        """

        if self._stored_cpa_lock_id is DefaultStoredValue:
            self._stored_cpa_lock_id = self._table.select('cpa_lock_id', id=self._db_id)[0][0]

        return self._stored_cpa_lock_id

    _stored_cover_id: DefaultStoredValueType | bytes | None = DefaultStoredValue

    @property
    @_check_types.do
    def cover_id(self) -> bytes | None:
        """
        Return the row id of the cover.

        Cached after the first read.

        :returns: The ``cover_id`` column.
        :rtype: bytes | None
        """

        if self._stored_cover_id is DefaultStoredValue:
            self._stored_cover_id = self._table.select('cover_id', id=self._db_id)[0][0]

        return self._stored_cover_id

    _stored_terminal_id: DefaultStoredValueType | bytes | None = DefaultStoredValue

    @property
    @_check_types.do
    def terminal_id(self) -> bytes | None:
        """
        Return the row id of the terminal.

        Cached after the first read.

        :returns: The ``terminal_id`` column.
        :rtype: bytes | None
        """

        if self._stored_terminal_id is DefaultStoredValue:
            self._stored_terminal_id = self._table.select('terminal_id', id=self._db_id)[0][0]

        return self._stored_terminal_id
