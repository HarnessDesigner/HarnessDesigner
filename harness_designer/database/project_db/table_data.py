# © 2025-2026 Kevin G. Schlosser

"""Cached data for one project table: one load per project, reads from memory,
and writes recorded here until the write side takes them out and sends them to the database.

Only project tables (``pjt_*``) use this. Global tables are not cached here.
See WRITE_DESIGN.md sections 4.1-4.8 for the flow this implements.
"""

import threading
from typing import Any
from collections.abc import Callable

from ... import check_types as _check_types
from ... import main_call as _main_call
from ...gl import scene_gate as _scene_gate
from ...crash_dump import Attr, capturable


# A cell as the database returns it. None is a NULL column.
_CellValue = int | float | str | bytes | None
_Row = dict[str, _CellValue]


# A table with fewer rows than this is scanned: a scan that short costs about what keeping an index current does.
_INDEX_MIN_ROWS = 32

# An index entry that holds more than this share of the table narrows nothing, so the table is scanned instead.
_INDEX_MAX_SHARE = 0.5

# Held by a step that changes more than one table and has to stay in one piece (the gesture's begin and end, and the flush that
# takes every table's pending writes out). The tables themselves no longer take it: each table has its own locks (see TableData).
BUFFER_LOCK = threading.RLock()


class RowDeletedError(Exception):
    """
    A row was read or changed after it was deleted.

    Public attributes:

    * table_name: The table the row belonged to.
    * row_id: The id of the deleted row.
    """

    @_check_types.do
    def __init__(self, table_name: str, row_id: int | bytes):
        """
        Build the error and its message.

        :param table_name: The table the row belonged to.
        :type table_name: str

        :param row_id: The id of the deleted row.
        :type row_id: int | bytes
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

    **Two caches, two locks.** The read cache (``_rows`` and its indexes) is guarded by ``_lock``. The write cache is guarded by
    ``_write_lock``: ``_writes`` maps a row id to the columns that changed (for a row that is waiting to be inserted, to the whole
    row, with its id in ``_insert_ids``), and ``_deletes`` holds the ids waiting to be deleted. A change takes ``_lock``, changes
    the read cache and lets go of it, then takes ``_write_lock`` and records the change, so a reader is held up only for the read
    cache update and the write thread only for the recording. The two are never held together. :meth:`take_pending` takes the write
    cache out under ``_write_lock`` and builds the statements afterwards, from what it took, without any lock and without looking
    at the read cache. ``_change_lock`` makes one change at a time per table, so the two steps of one change stay together while
    more than one thread can change the table; nothing that only reads, and not the write thread, ever takes it.

    **Every change runs on the main thread.** ``change``, ``change_many``, ``insert``, ``delete`` and the ``mirror_*`` calls are
    decorated with :func:`~harness_designer.main_call.on_main`: on the main thread they are called as they are; from another
    thread the caller waits while the main thread makes the change, and gets the result or the error back (see ``main_call``).
    So the read cache is only ever changed by the main thread, and each change runs inside the scene gate
    (:func:`~harness_designer.gl.scene_gate.changes_scene`): no render thread is drawing a frame while it is made, and a frame
    drawn after it sees all of it. ``load`` is not routed: it
    fills a table for a project whose objects do not exist yet.

    Public attributes:

    * table_name: The SQL table name.
    * field_names: Every column of the table, in order.
    """

    __dump_schema__ = (
        Attr('table_name', severity=1),
        Attr('field_names', severity=1),
        Attr('_rows', severity=1),
        Attr('_writes', severity=1),
        Attr('_insert_ids', severity=1),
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

        # The write cache: row id -> the columns changed since the last take (the whole row for a row waiting to be inserted),
        # the ids of the rows in it that are inserts and not updates, and the ids waiting to be deleted. Guarded by _write_lock.
        self._write_lock = threading.Lock()
        self._writes: dict[bytes, dict[str, _CellValue]] = {}
        self._insert_ids: set[bytes] = set()
        self._deletes: set[bytes] = set()

        # One change at a time, so the read cache update and the write cache record of a change are not interleaved with
        # another thread's change to the same row.
        self._change_lock = threading.Lock()

        # Called with this table after every change that touches the write cache, to tell the write thread that something is
        # waiting (see set_wake). None until a write thread is attached.
        self._wake: Callable[["TableData"], None] | None = None

    @_check_types.do
    def set_wake(self, wake: Callable[["TableData"], None] | None) -> None:
        """
        Say who is told when something is put in the write cache.

        :param wake: Called with this table after a change has been recorded; it must not block (the write thread's
                     ``wake`` only puts the table on a queue). ``None`` stops the calls.
        :type wake: :class:`~collections.abc.Callable` | None
        """

        self._wake = wake

    def _notify(self) -> None:
        """
        Tell the write thread, if there is one, that this table has something waiting. Called after the locks are let go.
        """

        wake = self._wake

        if wake is not None:
            wake(self)

    @_check_types.do
    def load(self, connector: Any, low: bytes | int, high: bytes | int) -> None:
        """
        Fill the cache with this project's rows: one query, every column.

        Any index already built is dropped, to be built again from the loaded rows
        the next time it is needed.

        :param connector: Connector with ``execute`` and ``fetchall``.
        :type connector: Any

        :param low: Lowest row id of the project's id range (an ``int`` for the projects table).
        :type low: bytes | int

        :param high: Highest row id of the project's id range.
        :type high: bytes | int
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
    def _store(self, row_id: int | bytes, row: _Row) -> None:
        """
        Put a new row in the cache and in every index.

        This is the one way a row enters ``_rows``.

        :param row_id: The row id.
        :type row_id: int | bytes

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
    def _remove(self, row_id: int | bytes) -> None:
        """
        Take a row out of the cache and out of every index.

        This is the one way a row leaves ``_rows``.

        :param row_id: The row id. A row that is not cached is ignored.
        :type row_id: int | bytes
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
    def _revalue(self, row_id: int | bytes, row: _Row, values: dict[str, _CellValue]) -> None:
        """
        Give a cached row new values and update the indexes.

        The row is moved to its new place in every index that holds one of the
        changed columns. This is the one way a cached row changes.

        :param row_id: The row id.
        :type row_id: int | bytes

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
    def row(self, row_id: int | bytes) -> tuple[_CellValue, ...] | None:
        """
        Return one row as a tuple in column order.

        :param row_id: The row id.
        :type row_id: int | bytes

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

    @_check_types.do
    def read_many(self, fields: list[str], row_ids: list[bytes]) -> list[tuple[_CellValue, ...] | None]:
        """
        Read the same columns of many rows in one hold of the table's lock.

        The same as one ``select(*fields, id=row_id)`` per row, but the lock is taken once, and every row is
        read while no change can be in the middle of it (a change holds the same lock while it edits a row).

        :param fields: Columns to return, in the order given.
        :type fields: list[str]

        :param row_ids: The rows to read.
        :type row_ids: list[bytes]

        :returns: One tuple of *fields* per id, in the order of *row_ids*; ``None`` for an id that is not in the cache.
        :rtype: list[tuple | None]

        :raises ValueError: No fields were asked for.

        :raises KeyError: A named column does not exist.
        """

        if not fields:
            raise ValueError('read_many needs at least one field')

        unknown = set(fields) - self._field_set
        if unknown:
            raise KeyError(sorted(unknown)[0])

        found = []

        with self._lock:
            rows = self._rows

            for row_id in row_ids:
                row = rows.get(row_id)

                if row is None:
                    found.append(None)
                else:
                    found.append(tuple(row[field] for field in fields))

        return found

    @_check_types.do
    def select_in(self, *fields: tuple[str], column: str, values: list[_CellValue]) -> list[tuple[_CellValue, ...]]:
        """
        Read the rows whose *column* holds any of *values*, in one hold of the table's lock.

        The same as one ``select(*fields, column=value)`` per distinct value, in the order of *values* (a value given
        twice is looked up once), with the lock taken once.

        :param fields: Columns to return, in the order given.
        :type fields: str

        :param column: The column to match.
        :type column: str

        :param values: The values to match. ``None`` matches NULL.
        :type values: list[int | float | str | bytes | None]

        :returns: One tuple of *fields* per matching row.
        :rtype: list[tuple]

        :raises ValueError: No fields were asked for.

        :raises KeyError: A named column does not exist.
        """

        if not fields:
            raise ValueError('select_in needs at least one field')

        found = []

        with self._lock:
            for value in dict.fromkeys(values):
                found.extend(self.select(*fields, **{column: value}))

        return found

    @property
    @_check_types.do
    def is_dirty(self) -> bool:
        """
        Whether anything is waiting for the flush.

        :returns: ``True`` when the next flush has an insert, update or delete to
                  write for this table.
        :rtype: bool
        """

        return bool(self._writes or self._deletes)

    @_check_types.do
    def contains(self, row_id: int | bytes) -> bool:
        """
        Return whether a row is in the cache.

        :param row_id: The row id.
        :type row_id: int | bytes

        :returns: ``True`` when the row is cached.
        :rtype: bool
        """

        return row_id in self._rows

    @_check_types.do
    def holds(self, row_id: int | bytes, values: dict) -> bool:
        """
        Return whether a row already has every one of these values.

        :param row_id: The row id.
        :type row_id: int | bytes

        :param values: The values, as ``{column: value}``.
        :type values: dict

        :returns: ``False`` when a value differs, and for a row or a column the cache does not have.
        :rtype: bool
        """

        with self._lock:
            row = self._rows.get(row_id)
            if row is None:
                return False

            return all(column in row and row[column] == value for column, value in values.items())

    @_check_types.do
    def values_held(self, columns: list[str], values: set) -> set:
        """
        Which of some values any row holds in any of these columns.

        :param columns: The columns to look in.
        :type columns: list[str]

        :param values: The values looked for.
        :type values: set

        :returns: The ones that were found.
        :rtype: set

        :raises KeyError: A column the table does not have.
        """

        unknown = set(columns) - self._field_set
        if unknown:
            raise KeyError(f'{sorted(unknown)} not columns of {self.table_name}')

        with self._lock:
            return {row[column] for row in self._rows.values() for column in columns if row[column] in values}

    def _record_changes(self, changes: list[tuple[bytes, dict[str, _CellValue]]]) -> None:
        """
        Record changed columns in the write cache, in one hold of the write lock.

        A row that is waiting to be inserted takes the new values into its whole row, so the insert is written with the
        newest data. The dicts in *changes* become the write cache's own.

        :param changes: ``(row id, {column: new value})`` pairs.
        :type changes: list[tuple[bytes, dict[str, int | float | str | bytes | None]]]
        """

        with self._write_lock:
            writes = self._writes

            for row_id, values in changes:
                pending = writes.get(row_id)

                if pending is None:
                    writes[row_id] = values
                else:
                    pending.update(values)

    @_main_call.on_main
    @_scene_gate.changes_scene
    @_check_types.do
    def change(self, row_id: int | bytes, **values: dict[str, _CellValue]) -> None:
        """
        Change columns of a row in the read cache and record them in the write cache.

        The read cache is changed and its lock let go of before the write cache is touched.

        :param row_id: The row id.
        :type row_id: int | bytes

        :param values: Column names and their new values.
        :type values: int | float | str | bytes | None

        :raises RowDeletedError: The row is not in the cache.

        :raises KeyError: A named column is not a column of this table.
        """

        with self._change_lock:
            row = self._rows.get(row_id)
            if row is None:
                raise RowDeletedError(self.table_name, row_id)

            # Keys that are not columns of this table, found by one set difference
            # against the precomputed field names, so a bad column name fails here
            # rather than when the statements are built.
            unknown = set(values.keys()) - self._field_set
            if unknown:
                raise KeyError(f'{sorted(unknown)} not columns of {self.table_name}')

            self._revalue(row_id, row, values)

            if values:
                self._record_changes([(row_id, values)])

        self._notify()

    @_main_call.on_main
    @_scene_gate.changes_scene
    @_check_types.do
    def change_many(self, columns: list[str], rows: list[tuple]) -> None:
        """
        Change many rows with one hold of the read lock and one of the write lock.

        The same as calling :meth:`change` once for each row, except that nothing is changed unless every row is in the
        cache (a missing row raises before the first row is touched).

        :param columns: The columns every row of *rows* has new values for.
        :type columns: list[str]

        :param rows: One ``(value of each column in *columns*, ..., row id)`` tuple per row; the row id is the last
                     element.
        :type rows: list[tuple]

        :raises RowDeletedError: A row is not in the cache. Nothing was changed.

        :raises KeyError: A named column is not a column of this table. Nothing was changed.
        """

        unknown = set(columns) - self._field_set
        if unknown:
            raise KeyError(f'{sorted(unknown)} not columns of {self.table_name}')

        changes = [(row[-1], dict(zip(columns, row))) for row in rows]

        with self._change_lock:
            with self._lock:
                cached = self._rows

                for row_id, _ in changes:
                    if row_id not in cached:
                        raise RowDeletedError(self.table_name, row_id)

                for row_id, values in changes:
                    self._revalue(row_id, cached[row_id], values)

            if columns and changes:
                self._record_changes(changes)

        self._notify()

    @_main_call.on_main
    @_scene_gate.changes_scene
    @_check_types.do
    def insert(self, **values: dict[str, _CellValue]) -> None:
        """
        Add a new row to the read cache and put the whole row in the write cache, flagged as an insert.

        The record must be complete: every column, including ``id`` (already
        generated by ``id_generator``) and each column's default value. The write cache gets a copy of the row, so a change made
        before the insert is written lands in the row that is written.

        :param values: Every column of the table, ``id`` included.
        :type values: int | float | str | bytes | None

        :raises ValueError: The columns given are not exactly the table's columns.

        :raises KeyError: A row with this id is already in the cache.
        """

        if set(values) != self._field_set:
            raise ValueError(f'{self.table_name} insert needs exactly {sorted(self._field_set)}')

        row_id = values['id']

        with self._change_lock:
            if row_id in self._rows:
                raise KeyError(f'{self.table_name} already has row {row_id!r}')

            self._store(row_id, dict(values))

            with self._write_lock:
                self._writes[row_id] = dict(values)
                self._insert_ids.add(row_id)

        self._notify()

    @_main_call.on_main
    @_scene_gate.changes_scene
    @_check_types.do
    def insert_many(self, rows: list[dict]) -> None:
        """
        Add many new rows to the read cache and the write cache, in one hold of each lock.

        The same as calling :meth:`insert` once for each row, except that nothing is added unless every row is good (a bad
        row raises before the first row is stored) and the write thread is told once.

        :param rows: One dict per row, every column of the table, ``id`` included.
        :type rows: list[dict]

        :raises ValueError: A row's columns are not exactly the table's columns.

        :raises KeyError: A row has an id that is already in the cache, or that an earlier row of *rows* has.
        """

        if not rows:
            return

        with self._change_lock:
            seen = set()

            with self._lock:
                for values in rows:
                    if set(values) != self._field_set:
                        raise ValueError(f'{self.table_name} insert needs exactly {sorted(self._field_set)}')

                    row_id = values['id']
                    if row_id in self._rows or row_id in seen:
                        raise KeyError(f'{self.table_name} already has row {row_id!r}')

                    seen.add(row_id)

                for values in rows:
                    self._store(values['id'], dict(values))

            with self._write_lock:
                writes = self._writes

                for values in rows:
                    writes[values['id']] = dict(values)

                self._insert_ids.update(seen)

        self._notify()

    @_main_call.on_main
    @_scene_gate.changes_scene
    @_check_types.do
    def delete(self, row_id: int | bytes) -> None:
        """
        Remove a row from the read cache and queue its deletion.

        The row also leaves the write cache. A row that was never written (still flagged as an insert) is simply dropped:
        nothing reaches the database. Any other row has its id put in the delete cache.

        :param row_id: The row id.
        :type row_id: int | bytes

        :raises RowDeletedError: The row is not in the cache.
        """

        with self._change_lock:
            if row_id not in self._rows:
                raise RowDeletedError(self.table_name, row_id)

            self._remove(row_id)

            with self._write_lock:
                self._writes.pop(row_id, None)

                if row_id in self._insert_ids:
                    self._insert_ids.discard(row_id)
                else:
                    self._deletes.add(row_id)

        self._notify()

    def _delete_statement(self, deletes: set[bytes]) -> tuple[str, list[tuple[_CellValue, ...]]] | None:
        """
        The ``DELETE`` for ids taken out of the write cache.

        :param deletes: The ids.
        :type deletes: set[bytes]

        :returns: The SQL and its parameter rows, or ``None`` when there is nothing to delete.
        :rtype: tuple[str, list[tuple]] | None
        """

        if not deletes:
            return None

        return (f'DELETE FROM {self.table_name} WHERE id = ?;',
                [(row_id,) for row_id in deletes])

    def _insert_statement(self, writes: dict[bytes, dict[str, _CellValue]],
                          insert_ids: set[bytes]) -> tuple[str, list[tuple[_CellValue, ...]]] | None:
        """
        The ``INSERT`` for the rows taken out of the write cache, built from the whole rows kept there.

        :param writes: The write cache that was taken.
        :type writes: dict[bytes, dict[str, int | float | str | bytes | None]]

        :param insert_ids: The ids in *writes* that are inserts.
        :type insert_ids: set[bytes]

        :returns: The SQL and its parameter rows, or ``None`` when there is nothing to insert.
        :rtype: tuple[str, list[tuple]] | None
        """

        if not insert_ids:
            return None

        fields = self.field_names
        columns = ', '.join(fields)
        placeholders = ', '.join(['?'] * len(fields))
        rows = [tuple(row[field] for field in fields)
                for row_id, row in writes.items() if row_id in insert_ids]

        return (f'INSERT INTO {self.table_name} ({columns}) VALUES ({placeholders});', rows)

    def _update_statements(self, writes: dict[bytes, dict[str, _CellValue]],
                           insert_ids: set[bytes]) -> list[tuple[str, list[tuple[_CellValue, ...]]]]:
        """
        The ``UPDATE`` statements for the changes taken out of the write cache, one per distinct set of changed columns.

        Rows that changed the same columns are written together; only the columns that changed are written.

        :param writes: The write cache that was taken.
        :type writes: dict[bytes, dict[str, int | float | str | bytes | None]]

        :param insert_ids: The ids in *writes* that are inserts, which are left out here.
        :type insert_ids: set[bytes]

        :returns: One ``(sql, parameter rows)`` pair per column set.
        :rtype: list[tuple[str, list[tuple]]]
        """

        groups: dict[tuple[str, ...], list[tuple[_CellValue, ...]]] = {}

        for row_id, changed in writes.items():
            if not changed or row_id in insert_ids:
                continue

            columns = tuple(sorted(changed))
            values = tuple(changed[column] for column in columns) + (row_id,)
            groups.setdefault(columns, []).append(values)

        statements = []
        for columns, rows in groups.items():
            assignments = ', '.join(f'{column} = ?' for column in columns)
            statements.append(
                (f'UPDATE {self.table_name} SET {assignments} WHERE id = ?;', rows))

        return statements

    @_check_types.do
    def take_writes(self) -> tuple:
        """
        Take everything waiting to be written out of the write cache, and nothing else.

        The write cache is replaced by an empty one in one hold of the write lock that lasts for the swap. No statement is
        built here, so a caller that has to hold a lock of its own while it takes several tables (the write thread, which holds
        :data:`BUFFER_LOCK`) holds it for the swaps only. A change made after this goes into the new write cache, so it is
        written by the next take instead of being lost.

        :returns: The taken write cache: ``(writes, insert ids, delete ids)``. Pass it to :meth:`statements`.
        :rtype: tuple
        """

        with self._write_lock:
            taken = (self._writes, self._insert_ids, self._deletes)

            self._writes = {}
            self._insert_ids = set()
            self._deletes = set()

        return taken

    def statements(self, taken: tuple) -> tuple:
        """
        Build the statements for what :meth:`take_writes` took. No lock is held and the read cache is not looked at.

        :param taken: What :meth:`take_writes` returned.
        :type taken: tuple

        :returns: The ``DELETE``, the ``INSERT`` and the ``UPDATE`` statements, in the order they have to run.
        :rtype: tuple
        """

        writes, insert_ids, deletes = taken

        return (self._delete_statement(deletes),
                self._insert_statement(writes, insert_ids),
                self._update_statements(writes, insert_ids))

    def take_pending(self) -> tuple:
        """
        Take everything waiting to be written out of the write cache, and build the statements from it.

        :meth:`take_writes` and :meth:`statements` one after the other.

        :returns: The ``DELETE``, the ``INSERT`` and the ``UPDATE`` statements, in the order they have to run.
        :rtype: tuple
        """

        return self.statements(self.take_writes())

    @_main_call.on_main
    @_scene_gate.changes_scene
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

    @_main_call.on_main
    @_scene_gate.changes_scene
    @_check_types.do
    def mirror_update(self, row_id: int | bytes, **values: dict[str, _CellValue]) -> None:
        """
        Apply a change that was just written to the database.

        No pending write is recorded.

        :param row_id: The row id.
        :type row_id: int | bytes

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

    @_main_call.on_main
    @_scene_gate.changes_scene
    @_check_types.do
    def mirror_delete(self, row_id: int | bytes) -> None:
        """
        Remove a row that was just deleted from the database.

        No pending write is recorded.

        :param row_id: The row id.
        :type row_id: int | bytes

        :raises RowDeletedError: The row is not in the cache.
        """

        if row_id not in self._rows:
            raise RowDeletedError(self.table_name, row_id)

        self._remove(row_id)

    @_main_call.on_main
    @_scene_gate.changes_scene
    @_check_types.do
    def mirror_insert_many(self, rows: list[dict]) -> None:
        """
        Store many rows that were just written to the database, in one hold of the lock.

        The same as calling :meth:`mirror_insert` once for each row, except that nothing is stored unless
        every row is good (a bad row raises before the first row is stored).

        :param rows: One dict per row, every column of the table, ``id`` included.
        :type rows: list[dict]

        :raises ValueError: A row's columns are not exactly the table's columns.

        :raises KeyError: A row has an id that is already in the cache, or that an earlier row of *rows* has.
        """

        seen = set()

        with self._lock:
            for values in rows:
                if set(values) != self._field_set:
                    raise ValueError(f'{self.table_name} insert needs exactly {sorted(self._field_set)}')

                row_id = values['id']
                if row_id in self._rows or row_id in seen:
                    raise KeyError(f'{self.table_name} already has row {row_id!r}')

                seen.add(row_id)

            for values in rows:
                self._store(values['id'], dict(values))

    @_main_call.on_main
    @_scene_gate.changes_scene
    @_check_types.do
    def mirror_update_many(self, columns: list[str], rows: list[tuple]) -> None:
        """
        Apply changes that were just written to the database, in one hold of the lock.

        The same as calling :meth:`mirror_update` once for each row, except that nothing is changed unless
        every row is in the cache. No pending write is recorded.

        :param columns: The columns every row of *rows* has new values for.
        :type columns: list[str]

        :param rows: One ``(value of each column in *columns*, ..., row id)`` tuple per row; the row id is the last
                     element.
        :type rows: list[tuple]

        :raises RowDeletedError: A row is not in the cache. Nothing was changed.

        :raises KeyError: A named column is not a column of this table. Nothing was changed.
        """

        unknown = set(columns) - self._field_set
        if unknown:
            raise KeyError(f'{sorted(unknown)} not columns of {self.table_name}')

        with self._lock:
            cached = self._rows

            for row in rows:
                if row[-1] not in cached:
                    raise RowDeletedError(self.table_name, row[-1])

            for row in rows:
                self._revalue(row[-1], cached[row[-1]], dict(zip(columns, row)))
