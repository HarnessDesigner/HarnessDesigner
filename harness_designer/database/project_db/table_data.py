# © 2025-2026 Kevin G. Schlosser

"""Cached data for one project table: one load per project, reads from memory,
and writes recorded here until the project flushes them in one transaction.

Only project tables (``pjt_*``) use this. Global tables are not cached here.
See WRITE_DESIGN.md sections 4.1-4.8 for the flow this implements.
"""

import functools
import threading
from collections.abc import Callable
from typing import Any

from ... import check_types as _check_types
from ...crash_dump import Attr, capturable


# A cell as the database returns it. None is a NULL column.
_CellValue = int | float | str | bytes | None
_Row = dict[str, _CellValue]


# Guard for when a deleted row leaves the raw data (WRITE_DESIGN.md 4.5a).
#   True  -- removed as soon as delete() is called. Reads raise RowDeletedError.
#   False -- kept until the flush commits. Reads still succeed; changes are ignored.
RAW_DELETE_IMMEDIATE = True


# A table with fewer rows than this is scanned: a scan that short costs about what keeping an index current does.
_INDEX_MIN_ROWS = 32

# An index entry that holds more than this share of the table narrows nothing, so the table is scanned instead.
_INDEX_MAX_SHARE = 0.5

# The write buffer is the pending inserts, updates and deletes of every project table. This guards it: one thread at a time
# records a change in it, or takes it out to be written.
BUFFER_LOCK = threading.RLock()


@_check_types.do
def _guarded(func: Callable) -> Callable:
    """
    Make a function hold :data:`BUFFER_LOCK` while it runs.

    :param func: The function to wrap.
    :type func: :class:`~collections.abc.Callable`

    :returns: The wrapping function.
    :rtype: :class:`~collections.abc.Callable`
    """

    @functools.wraps(func)
    def locked(*args, **kwargs):
        """
        Call the wrapped function with :data:`BUFFER_LOCK` held.

        :param args: Positional arguments for the wrapped function.

        :param kwargs: Keyword arguments for the wrapped function.

        :returns: Whatever the wrapped function returns.
        """

        with BUFFER_LOCK:
            return func(*args, **kwargs)

    return locked


class RowDeletedError(Exception):
    """
    A row was read or changed after it was deleted.

    Public attributes:

    * table_name: The table the row belonged to.
    * row_id: The id of the deleted row.
    """

    @_check_types.do
    def __init__(self, table_name: str, row_id: bytes):
        """
        Build the error and its message.

        :param table_name: The table the row belonged to.
        :type table_name: str

        :param row_id: The id of the deleted row.
        :type row_id: bytes
        """

        super().__init__(f'row {row_id!r} in {table_name} has been deleted')
        self.table_name = table_name
        self.row_id = row_id


@_check_types.do
def _row_matches(row: _Row, where: dict[str, _CellValue], use_or: bool) -> bool:
    """
    Check one cached row against the conditions of a select.

    The rules are those of ``PJTTableBase.select``.

    :param row: One cached row.
    :type row: dict[str, int | float | str | bytes | None]

    :param where: Column names and the values to match. ``None`` matches NULL.
                  An empty dict matches every row.
    :type where: dict[str, int | float | str | bytes | None]

    :param use_or: ``True`` to match any condition, ``False`` for all of them.
    :type use_or: bool

    :returns: Whether the row matches.
    :rtype: bool
    """

    if not where:
        return True

    checks = []
    for field, value in where.items():
        if value is None:
            checks.append(row[field] is None)
        else:
            checks.append(row[field] == value)

    if use_or:
        return any(checks)

    return all(checks)


@capturable(severity=1)
class TableData:
    """
    Raw row data and pending writes for one project table.

    A ``select`` that names columns (anything but a lone ``id``) is answered from
    an index on one of them, not by looking at every row: the first time a column
    is asked about, its values are mapped to the ids of the rows that hold them,
    and from then on every write that reaches ``_rows`` keeps that map current
    (``_store``, ``_remove`` and ``_revalue`` are the only places that touch it).
    The rows an index finds are put back in the order a scan would have returned
    them, and each is checked against the whole ``where`` again, so the result is
    exactly what the scan gave. The index is a shortcut, never the source of
    truth: ``_rows`` is.

    Public attributes:

    * table_name: The SQL table name.
    * field_names: Every column of the table, in order.
    """

    __dump_schema__ = (
        Attr('table_name', severity=1),
        Attr('field_names', severity=1),
        Attr('_rows', severity=1),
        Attr('_inserts', severity=1),
        Attr('_updates', severity=1),
        Attr('_deletes', severity=1),
    )

    @_check_types.do
    def __init__(self, table_name: str, field_names: list[str]):
        """
        Create an empty cache. Call :meth:`load` to fill it.

        :param table_name: The SQL table name.
        :type table_name: str

        :param field_names: Every column of the table. ``id`` must be one of them.
        :type field_names: list[str]

        :raises ValueError: *field_names* has no ``id`` column.
        """

        if 'id' not in field_names:
            raise ValueError(f'{table_name} has no id column')

        self.table_name = table_name
        self.field_names = list(field_names)
        self._field_set = frozenset(field_names)

        self._rows: dict[bytes, _Row] = {}

        # Where each row sits in _rows, counted up as rows arrive, so rows an index finds can be handed back in
        # the order a scan would have found them.
        self._order: dict[bytes, int] = {}
        self._next_order = 0

        # column name -> {value -> ids of the rows holding it}, each built the first time the column is asked about.
        # The lock keeps a build, and a write that has to update the indexes, from running at the same time as
        # another thread reading through them (the circuit dock reads from a worker thread).
        self._indexes: dict[str, dict[_CellValue, set[bytes]]] = {}
        self._lock = threading.RLock()
        self._inserts: set[bytes] = set()
        self._updates: dict[bytes, dict[str, _CellValue]] = {}
        self._deletes: set[bytes] = set()

    @_check_types.do
    def load(self, connector: Any, low: bytes, high: bytes) -> None:
        """
        Fill the cache with this project's rows: one query, every column.

        Any index already built is dropped, to be built again from the loaded rows
        the next time it is needed.

        :param connector: Connector with ``execute`` and ``fetchall``.
        :type connector: Any

        :param low: Lowest row id of the project's id range.
        :type low: bytes

        :param high: Highest row id of the project's id range.
        :type high: bytes
        """

        connector.execute(
            f'SELECT {", ".join(self.field_names)} FROM {self.table_name} '
            'WHERE id >= ? AND id <= ?;',
            (low, high))

        with self._lock:
            for row in connector.fetchall():
                row_id = row[0]
                self._rows[row_id] = dict(zip(self.field_names, row))

                if row_id not in self._order:
                    self._next_order += 1
                    self._order[row_id] = self._next_order

            # whatever was indexed is built again, from these rows, the next time it is asked for
            self._indexes.clear()

    @_check_types.do
    def select(self, *fields: tuple[str], OR: bool = False,
               **where: dict[str, _CellValue]) -> list[tuple[_CellValue, ...]]:
        """
        Read columns from every cached row that matches the conditions.

        Mirrors ``PJTTableBase.select``: the same arguments, the same ``OR`` switch,
        and ``None`` in *where* matches a NULL column. The cache holds only this
        project's rows, so the project's id range is implicit. An ``id`` condition
        picks that one row directly. Rows pending delete on the deferred path are
        still returned until the flush commits, as ``WRITE_DESIGN.md`` 4.5a
        describes.

        :param fields: Columns to return, in the order given.
        :type fields: str

        :param OR: Match any condition in *where* instead of all of them.
        :type OR: bool

        :param where: Column names and the values to match.
        :type where: int | float | str | bytes | None

        :returns: One tuple of *fields* per matching row.
        :rtype: list[tuple]

        :raises ValueError: No fields were asked for.

        :raises KeyError: A named column does not exist (only once a matching row
                          is read).
        """

        if not fields:
            raise ValueError('select needs at least one field')

        if 'id' in where:
            id = where.pop('id')

            # a row that does not exist matches nothing, as in PJTTableBase.select
            row = self._rows.get(id)

            if row is None:
                rows = []
            else:
                rows = [row]

        else:
            rows = self._candidates(where, OR)

        results = []
        for row in rows:
            if _row_matches(row, where, OR):
                results.append(tuple(row[field] for field in fields))

        return results

    @_check_types.do
    def _candidates(self, where: dict[str, _CellValue], use_or: bool) -> list[_Row]:
        """
        The cached rows a select has to look at, in scan order.

        Every row is returned when an index cannot narrow the search: the table is
        short, the conditions are alternatives, there are none or they are all NULL
        tests, a value cannot be hashed, or the narrowest index entry still holds
        most of the table. Otherwise only the rows the narrowest index entry names
        are returned; the caller still checks each against the whole ``where``.

        :param where: Column names and the values to match.
        :type where: dict[str, int | float | str | bytes | None]

        :param use_or: ``True`` when matching any condition rather than all of them.
        :type use_or: bool

        :returns: The rows to test.
        :rtype: list[dict]

        :raises KeyError: A named column does not exist (once the table is long
                          enough to be indexed; a shorter table raises it from the
                          scan, as it always did, once it holds a row).
        """

        rows = self._rows

        if use_or or not where or len(rows) < _INDEX_MIN_ROWS:
            return list(rows.values())

        unknown = set(where) - self._field_set
        if unknown:
            raise KeyError(sorted(unknown)[0])

        with self._lock:
            indexed = [column for column in where if column in self._indexes]

            if not indexed:
                # a NULL test alone is a poor thing to index: most rows usually share it
                column = next((name for name, value in where.items() if value is not None), None)
                if column is None:
                    return list(rows.values())

                self._build_index(column)
                indexed = [column]

            narrowest = None
            for column in indexed:
                try:
                    found = self._indexes[column].get(where[column])
                except TypeError:
                    # a value that cannot be hashed; the scan can still compare it
                    return list(rows.values())

                if found is None:
                    return []

                if narrowest is None or len(found) < len(narrowest):
                    narrowest = found

            if len(narrowest) > len(rows) * _INDEX_MAX_SHARE:
                return list(rows.values())

            order = self._order
            ids = sorted(narrowest, key=lambda row_id: order.get(row_id, 0))

        found_rows = [rows.get(row_id) for row_id in ids]
        return [row for row in found_rows if row is not None]

    @_check_types.do
    def _build_index(self, column: str) -> None:
        """
        Map every value in a column to the ids of the rows that hold it.

        Call with the lock held.

        :param column: A column of this table.
        :type column: str
        """

        index: dict[_CellValue, set[bytes]] = {}

        for row_id, row in list(self._rows.items()):
            index.setdefault(row[column], set()).add(row_id)

        self._indexes[column] = index

    @_check_types.do
    def _store(self, row_id: bytes, row: _Row) -> None:
        """
        Put a new row in the cache and in every index.

        This is the one way a row enters ``_rows``.

        :param row_id: The row id.
        :type row_id: bytes

        :param row: The row, every column.
        :type row: dict[str, int | float | str | bytes | None]
        """

        with self._lock:
            self._rows[row_id] = row

            self._next_order += 1
            self._order[row_id] = self._next_order

            for column, index in self._indexes.items():
                index.setdefault(row[column], set()).add(row_id)

    @_check_types.do
    def _remove(self, row_id: bytes) -> None:
        """
        Take a row out of the cache and out of every index.

        This is the one way a row leaves ``_rows``.

        :param row_id: The row id. A row that is not cached is ignored.
        :type row_id: bytes
        """

        with self._lock:
            row = self._rows.pop(row_id, None)
            self._order.pop(row_id, None)

            if row is None:
                return

            for column, index in self._indexes.items():
                found = index.get(row[column])

                if found is not None:
                    found.discard(row_id)

                    if not found:
                        del index[row[column]]

    @_check_types.do
    def _revalue(self, row_id: bytes, row: _Row, values: dict[str, _CellValue]) -> None:
        """
        Give a cached row new values and update the indexes.

        The row is moved to its new place in every index that holds one of the
        changed columns. This is the one way a cached row changes.

        :param row_id: The row id.
        :type row_id: bytes

        :param row: The cached row.
        :type row: dict[str, int | float | str | bytes | None]

        :param values: Column names and their new values.
        :type values: dict[str, int | float | str | bytes | None]
        """

        with self._lock:
            for column, new in values.items():
                index = self._indexes.get(column)

                if index is None:
                    continue

                old = row[column]

                if old is new or old == new:
                    continue

                found = index.get(old)

                if found is not None:
                    found.discard(row_id)

                    if not found:
                        del index[old]

                index.setdefault(new, set()).add(row_id)

            row.update(values)

    @_check_types.do
    def row(self, row_id: bytes) -> tuple[_CellValue, ...] | None:
        """
        Return one row as a tuple in column order.

        :param row_id: The row id.
        :type row_id: bytes

        :returns: The row's values in column order, or ``None`` when not cached.
        :rtype: tuple | None
        """

        cached = self._rows.get(row_id)
        if cached is None:
            return None

        return tuple(cached[field] for field in self.field_names)

    @_check_types.do
    def row_ids(self) -> list[bytes]:
        """
        Return the id of every cached row.

        :returns: The row ids.
        :rtype: list[bytes]
        """

        return list(self._rows)

    @property
    @_check_types.do
    def is_dirty(self) -> bool:
        """
        Whether anything is waiting for the flush.

        :returns: ``True`` when the next flush has an insert, update or delete to
                  write for this table.
        :rtype: bool
        """

        return bool(self._inserts or self._updates or self._deletes)

    @_check_types.do
    def contains(self, row_id: bytes) -> bool:
        """
        Return whether a row is in the cache.

        :param row_id: The row id.
        :type row_id: bytes

        :returns: ``True`` when the row is cached.
        :rtype: bool
        """

        return row_id in self._rows

    @_guarded
    @_check_types.do
    def change(self, row_id: bytes, **values: dict[str, _CellValue]) -> None:
        """
        Record new values for a row, to be written by the next flush.

        A change to a row that is pending delete is ignored. A change to a row that
        is pending insert only updates the cache, because the insert reads the cache
        when it is written.

        :param row_id: The row id.
        :type row_id: bytes

        :param values: Column names and their new values.
        :type values: int | float | str | bytes | None

        :raises RowDeletedError: The row is not in the cache.

        :raises KeyError: A named column is not a column of this table.
        """

        row = self._rows.get(row_id)
        if row is None:
            raise RowDeletedError(self.table_name, row_id)

        # Keys that are not columns of this table, found by one set difference
        # against the precomputed field names, so a bad column name fails here
        # rather than at flush time.
        unknown = set(values.keys()) - self._field_set
        if unknown:
            raise KeyError(f'{sorted(unknown)} not columns of {self.table_name}')

        if row_id in self._deletes:
            return

        self._revalue(row_id, row, values)

        if row_id not in self._inserts:
            self._updates.setdefault(row_id, dict()).update(values)

    @_guarded
    @_check_types.do
    def insert(self, **values: dict[str, _CellValue]) -> None:
        """
        Add a new row. Nothing is written until the flush.

        The record must be complete: every column, including ``id`` (already
        generated by ``id_generator``) and each column's default value.

        :param values: Every column of the table, ``id`` included.
        :type values: int | float | str | bytes | None

        :raises ValueError: The columns given are not exactly the table's columns.

        :raises KeyError: A row with this id is already in the cache.
        """

        if set(values) != self._field_set:
            raise ValueError(f'{self.table_name} insert needs exactly {sorted(self._field_set)}')

        row_id = values['id']
        if row_id in self._rows:
            raise KeyError(f'{self.table_name} already has row {row_id!r}')

        self._store(row_id, dict(values))
        self._inserts.add(row_id)

    @_guarded
    @_check_types.do
    def delete(self, row_id: bytes) -> None:
        """
        Mark a row for deletion.

        A row that was never written is cancelled: it leaves the cache and nothing
        reaches the database. Otherwise its pending changes are dropped and its id is
        queued for a batched ``DELETE``; the row leaves the cache at once when
        :data:`RAW_DELETE_IMMEDIATE` is set.

        :param row_id: The row id.
        :type row_id: bytes

        :raises RowDeletedError: The row is not in the cache.
        """

        if row_id not in self._rows:
            raise RowDeletedError(self.table_name, row_id)

        if row_id in self._deletes:
            return

        if row_id in self._inserts:
            self._inserts.discard(row_id)
            self._remove(row_id)
            return

        self._updates.pop(row_id, None)
        self._deletes.add(row_id)

        if RAW_DELETE_IMMEDIATE:
            self._remove(row_id)

    @_check_types.do
    def delete_statement(self) -> tuple[str, list[tuple[_CellValue, ...]]] | None:
        """
        The pending ``DELETE`` for this table.

        :returns: The SQL and its parameter rows, or ``None`` when nothing is queued.
        :rtype: tuple[str, list[tuple]] | None
        """

        if not self._deletes:
            return None

        return (f'DELETE FROM {self.table_name} WHERE id = ?;',
                [(row_id,) for row_id in self._deletes])

    @_check_types.do
    def insert_statement(self) -> tuple[str, list[tuple[_CellValue, ...]]] | None:
        """
        The pending ``INSERT`` for this table, built from the cached rows.

        :returns: The SQL and its parameter rows, or ``None`` when nothing is queued.
        :rtype: tuple[str, list[tuple]] | None
        """

        if not self._inserts:
            return None

        columns = ', '.join(self.field_names)
        placeholders = ', '.join(['?'] * len(self.field_names))
        rows = [tuple(self._rows[row_id][field] for field in self.field_names)
                for row_id in self._inserts]

        return (f'INSERT INTO {self.table_name} ({columns}) VALUES ({placeholders});', rows)

    @_check_types.do
    def update_statements(self) -> list[tuple[str, list[tuple[_CellValue, ...]]]]:
        """
        Pending ``UPDATE`` statements, one per distinct set of changed columns.

        :returns: One ``(sql, parameter rows)`` pair per column set.
        :rtype: list[tuple[str, list[tuple]]]
        """

        groups: dict[tuple[str, ...], list[tuple[_CellValue, ...]]] = {}

        for row_id, changed in self._updates.items():
            columns = tuple(sorted(changed))
            values = tuple(changed[column] for column in columns) + (row_id,)
            groups.setdefault(columns, []).append(values)

        statements = []
        for columns, rows in groups.items():
            assignments = ', '.join(f'{column} = ?' for column in columns)
            statements.append(
                (f'UPDATE {self.table_name} SET {assignments} WHERE id = ?;', rows))

        return statements

    @_guarded
    @_check_types.do
    def take_pending(self) -> tuple:
        """
        Take everything waiting to be written out of the buffer, in one step.

        A change made after this goes into the buffer again, so it is written by the
        next flush instead of being lost.

        :returns: The results of :meth:`delete_statement`, :meth:`insert_statement`
                  and :meth:`update_statements`, in that order.
        :rtype: tuple
        """

        pending = (self.delete_statement(), self.insert_statement(), self.update_statements())

        if not RAW_DELETE_IMMEDIATE:
            for row_id in self._deletes:
                self._remove(row_id)

        self._inserts.clear()
        self._updates.clear()
        self._deletes.clear()

        return pending

    @_guarded
    @_check_types.do
    def mirror_insert(self, **values: dict[str, _CellValue]) -> None:
        """
        Store a row that was just written to the database.

        No pending write is recorded.

        :param values: Every column of the table, ``id`` included, as read back from
                       the database.
        :type values: int | float | str | bytes | None

        :raises ValueError: The columns given are not exactly the table's columns.

        :raises KeyError: A row with this id is already in the cache.
        """

        if set(values) != self._field_set:
            raise ValueError(f'{self.table_name} insert needs exactly {sorted(self._field_set)}')

        row_id = values['id']
        if row_id in self._rows:
            raise KeyError(f'{self.table_name} already has row {row_id!r}')

        self._store(row_id, dict(values))

    @_guarded
    @_check_types.do
    def mirror_update(self, row_id: bytes, **values: dict[str, _CellValue]) -> None:
        """
        Apply a change that was just written to the database.

        No pending write is recorded.

        :param row_id: The row id.
        :type row_id: bytes

        :param values: Column names and their new values.
        :type values: int | float | str | bytes | None

        :raises RowDeletedError: The row is not in the cache.

        :raises KeyError: A named column is not a column of this table.
        """

        row = self._rows.get(row_id)
        if row is None:
            raise RowDeletedError(self.table_name, row_id)

        unknown = set(values.keys()) - self._field_set
        if unknown:
            raise KeyError(f'{sorted(unknown)} not columns of {self.table_name}')

        self._revalue(row_id, row, values)

    @_guarded
    @_check_types.do
    def mirror_delete(self, row_id: bytes) -> None:
        """
        Remove a row that was just deleted from the database.

        No pending write is recorded.

        :param row_id: The row id.
        :type row_id: bytes

        :raises RowDeletedError: The row is not in the cache.
        """

        if row_id not in self._rows:
            raise RowDeletedError(self.table_name, row_id)

        self._remove(row_id)
