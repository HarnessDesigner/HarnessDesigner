# © 2025-2026 Kevin G. Schlosser

"""
Base classes of the global (parts catalog) database tables and their rows.

:class:`TableBase` is the base of every catalog table class,
:class:`EntryBase` is the base of every row wrapper, and :class:`GLBTables`
creates and holds one instance of each table.
"""

from typing import Any, Iterable as _Iterable, TYPE_CHECKING, IO, Union as _Union

import weakref
import json
import threading
import functools
import sqlite3

from ... import logger as _logger
from ..common_db import callback as _callback
from ... import check_types as _check_types
from .. import id_generator as _id_generator


if TYPE_CHECKING:
    from PySide6 import QtWidgets
    from ... import ui as _ui
    from ... import splash_screen as _splash_screen
    from ... import objects as _objects


# These next 2 classes are for cached values.
# declare the value as an instance variable using the following syntax
# _stored_value: DefaultStoredValueType | float = DefaultStoredValue
#
# Then to do a test to see what the cached value is set to...
# if self._stored_value is DefaultStoredValue:
#     ...
#
class DefaultStoredValueType(type):
    """
    Type of the :class:`DefaultStoredValue` sentinel.

    Used to annotate a cached value that may not have been read yet, for example
    ``_stored_value: DefaultStoredValueType | float = DefaultStoredValue``.
    """

    pass


class DefaultStoredValue(metaclass=DefaultStoredValueType):
    """
    Sentinel meaning "this value has not been cached yet".

    It lets ``None`` be a cached value in its own right. Test for it with
    ``self._stored_value is DefaultStoredValue``.
    """

    pass


class _EntrySingleton(type):
    """
    Metaclass that keeps one live wrapper object per database row.

    Each class made by this metaclass gets its own ``db_id`` to weak reference
    map and lock. Calling the class returns the wrapper that is already alive for
    that id, and ``db_id in EntryClass`` tells whether there is one. When a wrapper
    is garbage-collected its row is also dropped from the table's row cache.
    """

    _instances = {}
    _instances_lock = threading.RLock()

    @_check_types.do
    def __init__(cls, name: str, bases: tuple[type, ...], dct: dict[str, Any]):
        """
        Give a newly created entry class its own instance map and lock.

        :param name: Name of the class being created.
        :type name: str

        :param bases: Base classes of the class being created.
        :type bases: tuple[type, ...]

        :param dct: Namespace of the class being created.
        :type dct: dict[str, Any]
        """

        super().__init__(name, bases, dct)
        cls._instances = {}
        # _instances is read/written from __call__ (main thread and every
        # DownloadManager/worker-message thread that looks up or constructs
        # an entry) and mutated from __remove_ref, which runs as a weakref
        # callback -- fired on whatever thread happens to drop the last
        # reference or whose GC pass collects it, with no relation to
        # whichever thread is concurrently in __call__. Unsynchronized
        # concurrent dict mutation from those threads was corrupting this
        # dict's internal structure (see the crash investigation). RLock
        # (not Lock) in case anything indirectly re-enters __call__ for the
        # same class while the lock is already held.
        cls._instances_lock = threading.RLock()

    @staticmethod
    @_check_types.do
    def __remove_ref(cls, table: "TableBase", db_id: int | bytes, ref: weakref.ref) -> None:
        """
        Forget a collected wrapper and drop the row it was keeping alive from the
        table's row cache.

        A plain staticmethod, not a classmethod -- this is defined ON the metaclass,
        and a classmethod accessed via ``cls.method`` where ``cls`` is itself an
        instance of this metaclass (i.e. any real entry class) binds to ``type(cls)``
        (this metaclass) rather than ``cls``, per the classmethod descriptor protocol.
        That silently broke this method for every entry class: the weakref callback
        always ran with ``cls`` rebound to ``_EntrySingleton`` itself, which never got
        its own ``_instances_lock``/``_instances`` (those are only set on real entry
        classes, once each, by :meth:`__init__`). A staticmethod never auto-binds, so
        ``functools.partial`` in :meth:`__call__` is what supplies the correct ``cls``
        (and ``table``/``db_id``) instead.

        The dying ref is only acted on if it is still the one registered for
        *db_id* -- a newer instance may already have replaced it (its own
        construction having already repopulated the row cache), in which case this
        stale callback must not touch either dict.

        :param cls: The real entry class whose ``_instances`` this reference belongs
                    to, bound by ``functools.partial`` at registration time.
        :type cls: type

        :param table: The table the dying row belongs to, used to evict the row from
                      its cache.
        :type table: :class:`TableBase`

        :param db_id: The row id the dying ref was registered under.
        :type db_id: int | bytes

        :param ref: The weak reference whose object was collected.
        :type ref: :class:`weakref.ref`
        """

        with cls._instances_lock:
            if cls._instances.get(db_id) is not ref:
                return

            del cls._instances[db_id]
            table._evict_row(db_id)  # NOQA

    @_check_types.do
    def __contains__(cls, db_id: int | bytes) -> bool:
        """
        Return whether a live wrapper exists for a row, e.g. ``db_id in Cavity``.

        A table's ``__getitem__`` uses it to skip the ``item in self`` database
        existence-check query entirely when the row's Python wrapper already exists.

        :param db_id: The row id.
        :type db_id: int | bytes

        :returns: ``True`` when this class has a wrapper for the row that has not been
                  garbage-collected.
        :rtype: bool
        """

        # one look at the dict: the row can be dropped by another thread between a membership test and a second look
        ref = cls._instances.get(db_id)
        return ref is not None and ref() is not None

    @_check_types.do
    def __call__(cls, table: "TableBase", db_id: int | bytes) -> "EntryBase":
        """
        Return the wrapper of a row, creating it if there is no live one.

        :param table: Table the row belongs to.
        :type table: :class:`TableBase`

        :param db_id: The row id.
        :type db_id: int | bytes

        :returns: The one wrapper of that row for this class.
        :rtype: :class:`EntryBase`
        """

        with cls._instances_lock:
            if db_id in cls._instances:
                ref = cls._instances[db_id]
                instance = ref()
            else:
                instance = None

            if instance is None:
                instance = super().__call__(table, db_id)
                cls._instances[db_id] = weakref.ref(
                    instance, functools.partial(cls.__remove_ref, cls, table, db_id))

            return instance


class EntryBase(_callback.CallbackMixin, metaclass=_EntrySingleton):
    """
    Base class of the wrapper around one catalog table row.

    There is at most one live wrapper per row and class (see
    :class:`_EntrySingleton`). While it lives, the row stays in its table's row
    cache. It also keeps weak references to the objects that use the row so they
    can be told to reload.
    """

    @_check_types.do
    def __init__(self, table: "TableBase", db_id: int | bytes):
        """
        Wrap a row and load it into the table's row cache.

        :param table: Table the row belongs to.
        :type table: :class:`TableBase`

        :param db_id: The row id.
        :type db_id: int | bytes
        """

        self._table = table
        self._db_id = db_id
        self._objects = []
        _callback.CallbackMixin.__init__(self)

        # The one and only construction of this row's wrapper -- see
        # _EntrySingleton.__call__ -- so this is the one point where the row
        # is loaded into the table's cache. It stays there for exactly as
        # long as this instance does; _EntrySingleton's weakref cleanup
        # evicts it when this instance is collected.
        table._cache_row(db_id)  # NOQA

    @_check_types.do
    def update_objects(self) -> None:
        """
        Call ``reload_from_db`` on every object registered with :meth:`add_object`
        that is still alive.
        """

        for ref in self._objects:
            obj = ref()
            if obj is None:
                continue

            obj.reload_from_db()

    @_check_types.do
    def __remove_ref(self, ref: weakref.ref) -> None:
        """
        Drop the weak reference to an object that was garbage-collected.

        :param ref: The dead reference.
        :type ref: :class:`weakref.ref`
        """

        try:
            self._objects.remove(ref)
        except ValueError:
            pass

    @_check_types.do
    def add_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Register an object that uses this row.

        Only a weak reference is kept.

        :param obj: Object to be told by :meth:`update_objects` to reload.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        self._objects.append(weakref.ref(obj, self.__remove_ref))

    @property
    @_check_types.do
    def db_id(self) -> int | bytes:
        """
        The row id.

        :returns: The id of the wrapped row.
        :rtype: int | bytes
        """

        return self._db_id

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the row from its table.
        """

        self._table.delete(self.db_id)


class TableBase:
    """
    Base class of a global (catalog) database table.

    A table creates or migrates itself when constructed, and offers the queries on
    its rows. It keeps a row cache holding only the rows that currently have a live
    :class:`EntryBase` wrapper.

    * db: The :class:`GLBTables` that owns this table.
    * __table_name__: Name of the table in the database, set by each subclass.
    """

    __table_name__: str | None = None

    # True for every global_db table that should use this base class's
    # generic client-generated-id insert() path. False only for
    # AppUsersTable, whose row ids are still 128-bit and bytes like every
    # other table but need bespoke generation logic instead of this
    # generic path -- see AppUsersTable.insert() for why.
    __uses_uuid_id__: bool = True

    @_check_types.do
    def __init__(self, db: "GLBTables", table_names: list[str], splash: "_splash_screen.Splash", load_database: bool):
        """
        Create the table if needed, add any missing fields and report progress.

        :param db: Owner of the table, which supplies the database connector.
        :type db: :class:`GLBTables`

        :param table_names: Names of the tables the database already has.
        :type table_names: list[str]

        :param splash: Splash screen that shows the progress messages.
        :type splash: :class:`~harness_designer.splash_screen.Splash`

        :param load_database: Whether to call :meth:`_load_database` when the table
                              already exists.
        :type load_database: bool
        """

        self.__field_names__ = None
        self.db = db
        self._con = db.connector

        # One row per entry currently wrapped by a live EntryBase singleton --
        # see EntryBase.__init__ (where a row is loaded in) and
        # _EntrySingleton.__remove_ref (where it is dropped again). Not a
        # bulk table-wide cache: global tables can be catalog-sized, so only
        # rows actually in use are ever held here.
        self._row_cache: dict[int | bytes, dict[str, Any]] = {}

        if self.__table_name__ not in table_names:
            splash.SetText(f'Creating {self.__table_name__.replace("_", " ")} database table...')
            splash.flush()
            self._add_table_to_db(splash)
        elif load_database:
            self._load_database(splash)

        if self._table_needs_update():
            splash.SetText(f'Adding {self.__table_name__.replace("_", " ")} table fields...')
            splash.flush()
            self._update_table_in_db()

        splash.SetText(f'Loading {self.__table_name__.replace("_", " ")} database table...')
        splash.flush()

    @property
    @_check_types.do
    def control(self) -> _Union["QtWidgets.QWidget", None]:
        """
        The property editor control for this table's rows.

        Tables whose rows have a property editor override this. Every other table
        (lookup tables, and tables with no editor of their own) returns ``None``, so
        callers can check for it instead of probing with getattr.

        :returns: The editor control, or ``None``.
        :rtype: PySide6.QtWidgets.QWidget | None
        """

        return None

    @_check_types.do
    def field_names(self) -> list[str]:
        """
        Return the column names of the table.

        ``id`` comes first and the rest are in alphabetical order. The list is read
        from the database once and then remembered.

        :returns: The column names.
        :rtype: list[str]
        """

        if self.__field_names__ is None:
            field_names = list(self._con.get_table_column_names(self.__table_name__))
            if 'id' in field_names:
                field_names.remove('id')

            field_names = sorted(field_names)
            field_names.insert(0, 'id')

            self.__field_names__ = field_names

        return self.__field_names__

    @_check_types.do
    def get_record(self, db_id: bytes) -> list[tuple]:
        """
        Return one row, preceded by the column names.

        :param db_id: The row id.
        :type db_id: bytes

        :returns: A list whose first item is the tuple of column names, followed by
                  the matching row if there is one.
        :rtype: list[tuple]
        """

        self.execute(f'SELECT {", ".join(self.field_names())} FROM {self.__table_name__} WHERE id=?;',
                    (db_id,))
        rows = self.fetchall()

        if rows:
            rows = list(rows)
        else:
            rows = []

        rows.insert(0, tuple(self.field_names()))
        return rows

    @_check_types.do
    def _load_database(self, splash: "_splash_screen.Splash") -> None:
        """
        Hook for filling an existing table with data. Does nothing here.

        :param splash: Splash screen that shows the progress.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        pass

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is missing fields. Subclasses implement this.

        :returns: ``True`` when :meth:`_update_table_in_db` has to be called.
        :rtype: bool

        :raises NotImplementedError: When the subclass does not override it.
        """

        raise NotImplementedError

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the table in the database. Subclasses implement this.

        :param splash: Splash screen that shows the progress.
        :type splash: :class:`~harness_designer.splash_screen.Splash`

        :raises NotImplementedError: When the subclass does not override it.
        """

        raise NotImplementedError

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the missing fields to the table. Subclasses implement this.

        :raises NotImplementedError: When the subclass does not override it.
        """

        raise NotImplementedError

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> tuple | None:
        """
        Return the raw row with the given id.

        :param item: The row id.
        :type item: int | bytes | str

        :returns: All columns of the row, or ``None`` when there is no such row.
        :rtype: tuple | None
        """

        self._con.execute(f'SELECT * FROM {self.__table_name__} WHERE id = ?;', (item,))

        for line in self._con.fetchall():
            return line

    @_check_types.do
    def __iter__(self) -> _Iterable[int]:
        """
        Iterate over the ids of all rows.

        :returns: A generator that yields each row id.
        :rtype: Iterable[int | bytes]
        """

        self._con.execute(f'SELECT id FROM {self.__table_name__};')

        for line in self._con.fetchall():
            yield line[0]

    @property
    @_check_types.do
    def table_name(self) -> str:
        """
        The name of the table in the database.

        :returns: The table name.
        :rtype: str
        """

        return self.__table_name__

    @_check_types.do
    def __contains__(self, db_id: int | bytes) -> bool:
        """
        Return whether the table has a row with the given id.

        :param db_id: The row id.
        :type db_id: int | bytes

        :returns: ``True`` when the row exists. This always queries the database.
        :rtype: bool
        """

        self._con.execute(f'SELECT id FROM {self.__table_name__} WHERE id = ?;', (db_id,))

        if self._con.fetchall():
            return True

        return False

    @_check_types.do
    def insert(self, **kwargs) -> int | bytes:
        """
        Insert a row and commit.

        When ``__uses_uuid_id__`` is set the id is generated here, and the new row is
        read back into the row cache.

        :param kwargs: Column names mapped to their values. Columns left out get the
                       database's default.
        :type kwargs: dict[str, Any]

        :returns: The new row's id -- ``bytes`` when ``__uses_uuid_id__`` is ``True``,
                  otherwise a plain engine-assigned ``int`` (``AppUsersTable`` sets
                  ``__uses_uuid_id__ = False`` but never actually calls this method --
                  see its own bespoke ``insert()`` -- so that branch is currently
                  unused, kept for any future table that's genuinely still int-keyed).
        :rtype: int | bytes
        """

        fields = []
        values = []
        args = []
        new_id = None

        if self.__uses_uuid_id__:
            new_id = _id_generator.generate_global_row_id(self._con)
            fields.append('id')
            values.append('?')
            args.append(new_id.bytes)

        for key, value in kwargs.items():
            fields.append(key)
            args.append(value)
            values.append('?')

        fields = ', '.join(fields)
        values = ', '.join(values)
        self._con.execute(f'INSERT INTO {self.__table_name__} ({fields}) VALUES ({values});', args)
        self._con.commit()

        if self.__uses_uuid_id__:
            # Read the row back rather than assembling it from kwargs, since
            # kwargs can omit columns that the database fills with a default.
            # The entry constructed right after this (every __uses_uuid_id__
            # table's insert() override wraps the new id -- see e.g.
            # ColorsTable.insert) finds the row already cached and skips
            # its own load.
            self._con.execute(
                f'SELECT {", ".join(self.field_names())} FROM {self.__table_name__} WHERE id = ?;',
                (new_id.bytes,))
            row = self._con.fetchall()[0]
            self._row_cache[new_id.bytes] = dict(zip(self.field_names(), row))
            return new_id.bytes

        return self._con.lastrowid

    @_check_types.do
    def export_as_json(self, file: str | IO[bytes]) -> int:
        """
        Write every row of the table to a file as a JSON array of objects.

        Values that JSON cannot hold are written as strings.

        :param file: A file name, or a file object opened with ``'wb'`` such as an
                     ``io.BytesIO``. A file name is accepted because the data can be
                     quite large. With an object the writing starts at its current
                     position, and the object is left open: closing it is up to the
                     caller.
        :type file: str | IO[bytes]

        :returns: Number of records written.
        :rtype: int
        """

        is_file_object = False  # Cython C int; declare before first exception point to silence clang -Wuninitialized
        self.execute(f'SELECT "(\'" || group_concat(name, "\', \'") || "\')" from '
                     f'pragma_table_info("{self.__table_name__}");')

        column_names = eval(self.fetchall()[0][0])

        self.execute(f'SELECT {", ".join(column_names)} FROM {self.__table_name__};')

        if isinstance(file, str):
            file = open(file, 'wb')
        else:
            is_file_object = True

        file.write(b'[')
        row = self.fetchone()
        count = 0
        while row:
            count += 1
            entry = dict(tuple(zip(column_names, row)))
            j_data = json.dumps(entry, default=str).strip()
            file.write(b'  ' + j_data.encode('utf-8') + b',\n')

            row = self.fetchone()

        cur_pos = file.tell()
        file.seek(cur_pos - 2)
        file.write(b'\n]')

        if not is_file_object:
            file.close()

        return count

    @_check_types.do
    def _cache_row(self, db_id: int | bytes) -> None:
        """
        Load one row into the row cache, unless it is already there.

        Called once per row, when its wrapper is constructed (see
        :meth:`EntryBase.__init__`), and by :meth:`reload_row`.

        :param db_id: The row id.
        :type db_id: int | bytes
        """

        if db_id in self._row_cache:
            return

        self._con.execute(
            f'SELECT {", ".join(self.field_names())} FROM {self.__table_name__} WHERE id = ?;',
            (db_id,))
        rows = self._con.fetchall()
        if rows:
            self._row_cache[db_id] = dict(zip(self.field_names(), rows[0]))

    @_check_types.do
    def _evict_row(self, db_id: int | bytes) -> None:
        """
        Drop one row from the row cache, if it is there.

        Called once its wrapper is garbage-collected (see
        :meth:`_EntrySingleton.__remove_ref`), when the row is deleted, and by
        :meth:`reload_row`.

        :param db_id: The row id.
        :type db_id: int | bytes
        """

        self._row_cache.pop(db_id, None)

    @_check_types.do
    def reload_row(self, db_id: int | bytes) -> None:
        """
        Re-read one row from the database into the row cache.

        For a row that something other than this table wrote to -- e.g. an image/model
        worker thread updating ``uuid`` on its own database connection -- so the
        cached copy is stale and :meth:`select` would keep serving the old values.

        :param db_id: The row id.
        :type db_id: int | bytes
        """

        self._evict_row(db_id)
        self._cache_row(db_id)

    @_check_types.do
    def select(self, *args: str, **kwargs: Any) -> list[tuple]:
        """
        Read columns from the table.

        A plain ``id`` lookup -- the shape every column mixin's lazy property getter
        uses (``self._table.select('x', id=self._db_id)``) -- is served from the row
        cache when the row is already cached. Every other shape (a different column, a
        compound ``WHERE``, or an id that was never cached, e.g. because nothing has
        constructed that row's wrapper) still queries the database directly.

        :param args: Names of the columns to return.
        :type args: str

        :param kwargs: Column names mapped to the value a row must have, combined with
                       ``AND``. ``None`` matches ``NULL``.
        :type kwargs: Any

        :returns: One tuple per matching row, in the order of *args*.
        :rtype: list[tuple]
        """

        if set(kwargs) == {'id'}:
            cached = self._row_cache.get(kwargs['id'])
            if cached is not None:
                return [tuple(cached[field] for field in args)]

        args_sql = ', '.join(args)

        if kwargs:
            clauses = []
            params = []
            for key, value in kwargs.items():
                if value is None:
                    clauses.append(f'{key} IS NULL')
                else:
                    clauses.append(f'{key} = ?')
                    params.append(value)

            where = f' WHERE {" AND ".join(clauses)}'
        else:
            where = ''
            params = []

        self._con.execute(f'SELECT {args_sql} FROM {self.__table_name__}{where};', params)
        res = self._con.fetchall()
        return res

    @_check_types.do
    def delete(self, db_id: int | bytes) -> None:
        """
        Delete a row, commit and drop it from the row cache.

        :param db_id: The row id.
        :type db_id: int | bytes
        """

        self._con.execute(f'DELETE FROM {self.__table_name__} WHERE id = ?;', (db_id,))
        self._con.commit()
        self._evict_row(db_id)

    @_check_types.do
    def update(self, db_id: int | bytes, **kwargs) -> None:
        """
        Change columns of a row, commit and update the cached copy.

        :param db_id: The row id.
        :type db_id: int | bytes

        :param kwargs: Column names mapped to their new values.
        :type kwargs: dict[str, Any]
        """

        fields = []
        values = []

        for key, value in kwargs.items():
            fields.append(f'{key} = ?')
            values.append(value)

        fields = ', '.join(fields)
        values.append(db_id)
        self._con.execute(f'UPDATE {self.__table_name__} SET {fields} WHERE id = ?;', values)
        self._con.commit()

        cached = self._row_cache.get(db_id)
        if cached is not None:
            cached.update(kwargs)

    @_check_types.do
    def execute(self, cmd: str, params: tuple | list | None = None) -> sqlite3.Cursor | None:
        """
        Run an SQL statement on the database connector.

        :param cmd: The SQL statement.
        :type cmd: str

        :param params: Values for the statement's placeholders.
        :type params: tuple | list | None

        :returns: Whatever the connector returns for the statement.
        :rtype: sqlite3.Cursor | None
        """

        if params is None:
            return self._con.execute(cmd)
        else:
            return self._con.execute(cmd, params)

    @_check_types.do
    def commit(self) -> None:
        """
        Commit on the database connector.
        """

        self._con.commit()

    @property
    @_check_types.do
    def lastrowid(self) -> int | None:
        """
        The row id of the last insert, as reported by the connector.

        :returns: The row id, if there is one.
        :rtype: int | None
        """

        return self._con.lastrowid

    @_check_types.do
    def fetchall(self) -> list[tuple]:
        """
        Fetch the remaining rows of the last query.

        :returns: The rows.
        :rtype: list[tuple]
        """

        return self._con.fetchall()

    @_check_types.do
    def fetchone(self) -> list[tuple] | None:
        """
        Fetch the next row of the last query.

        :returns: The row, or ``None`` when there are no more.
        :rtype: tuple | None
        """

        return self._con.fetchone()

    @property
    @_check_types.do
    def search_items(self) -> dict:
        """
        Description of the table's searchable columns, for :meth:`search`.

        Subclasses implement this; see :meth:`search` for the layout.

        :returns: Column index mapped to that column's description.
        :rtype: dict

        :raises NotImplementedError: When the subclass does not override it.
        """

        raise NotImplementedError

    @_check_types.do
    def get_unique(self, field_name: str, table_name: str | None = None,
                   get_field_name: str = 'name') -> list[tuple]:
        """
        Return the distinct values used in a column.

        With *table_name* the column is treated as a reference into that table, and the
        id and display value of each referenced row are returned instead.

        :param field_name: Column of this table.
        :type field_name: str

        :param table_name: Table that the column's ids refer to.
        :type table_name: str | None

        :param get_field_name: Column of the referenced table to return and sort by.
        :type get_field_name: str

        :returns: ``(value,)`` tuples, or ``(id, value)`` tuples when *table_name* is
                  given.
        :rtype: list[tuple]
        """

        if table_name is None:
            self.execute(f'SELECT DISTINCT {field_name} FROM {self.__table_name__} ORDER BY {field_name};')
            res = self._con.fetchall()
        else:
            cmd = (f'SELECT DISTINCT tbl2.id, tbl2.{get_field_name} '
                   f'FROM {self.__table_name__} tbl1 JOIN {table_name} tbl2 '
                   f'ON tbl1.{field_name}=tbl2.id ORDER BY tbl2.{get_field_name};')

            self.execute(cmd)
            res = self.fetchall()

        if not res:
            res = []

        return res

    @_check_types.do
    def search(self, search_items: dict[str, Any], *compat_parts: str,
               **kwargs: Any) -> tuple["TableBase", list[tuple] | None]:
        """
        Search the table.

        This function is a bit tricky. The *search_items* parameter is the dict
        returned by the :attr:`search_items` property of a table. The format of the
        dictionary is as follows.

        The key is an integer that is the index of the column in which to display the
        results. The value is a dict that has the following keys/values.

        * 'label': Label for the results column. example:
                   ``'label': 'Column Label'``
        * 'type': Type of data that is to be returned. There are 2 ways this can be
                  done.

          * ``'type': [data_type]``: where ``data_type`` can be ``int``, ``float`` or
            ``str``.
          * ``'type': [int, data_type]``: where ``data_type`` can be ``int``,
            ``float`` or ``str``. This one is for use when querying a referenced table
            and the id for the record is needed to collect the value in that table.

        * 'out_params': Optional entry that is only used to pull data for the results
                        and is not used for searches. example:
                        ``'out_params': field_name`` where ``field_name`` is the name
                        of the field to collect the data from.
        * 'search_params': Another optional entry. Either this entry or
                           ``'out_params'`` MUST be present. This entry is searchable
                           and it can be formatted in one of 2 ways.

          * ``'search_params': [field_name]``: if the data you are searching for is
            located in the queried table.
          * ``'search_params': [field_name, referenced_table, field_name_in_table]``:
            if the data is in a referenced table.

        The *kwargs* parameter gets passed the things that have been selected to search
        for. Each name is the first item of a 'search_params' entry and each value is a
        list of the values selected for that field. If the 'search_params' entry only
        has the single field name and no table information then the results hold the
        values of that column. If there is table information then the field holds the
        id of the record in the referenced table, and the results hold the value
        collected from that table using the field name which is the 3rd item in the
        'search_params' entry.

        :param search_items: Column descriptions, as described above.
        :type search_items: dict[str, Any]

        :param compat_parts: Part numbers to limit the results to.
        :type compat_parts: str

        :param kwargs: Column names mapped to the list of values to match. The values
                       of one column are combined with ``OR``, the columns with
                       ``AND``.
        :type kwargs: Any

        :returns: This table, and the first result row: the total number of matches,
                  the row id and then the display columns. The remaining rows are read
                  with :meth:`fetchone`.
        :rtype: tuple[:class:`TableBase`, tuple | None]
        """

        select_args = ['tbl1.id']
        tables = []

        _logger.database('search_items:', search_items)
        _logger.database('compat_parts:', compat_parts)
        _logger.database('kwargs:', kwargs)

        for key in sorted(list(search_items.keys())):
            value = search_items[key]

            if 'out_params' in value:
                select_args.append(f'tbl1.{value["out_params"]}')
            else:
                param = value["search_params"]

                if len(param) == 1:
                    select_args.append(f'tbl1.{param[0]}')
                else:
                    table = f'tbl{len(tables) + 2}'
                    tables.append(f'JOIN {param[1]} {table} ON tbl1.{param[0]}={table}.id')
                    select_args.append(f'{table}.{param[2]}')

        select_args = ', '.join(select_args)
        tables = ' '.join(tables)

        query = [
            f'SELECT {select_args} FROM {self.__table_name__} tbl1 {tables}'
        ]

        args = []

        for key, value in kwargs.items():
            items = ' OR '.join(f'tbl1.{key}="{item}"' if isinstance(item, float)
                                else f'tbl1.{key}={repr(item)}'
                                for item in value)

            args.append(f'({items})')

        cp = []
        for pn in compat_parts:
            cp.append(f'tbl1.part_number="{pn}"')

        if cp:
            cp = ' OR '.join(cp)
            cp = '(' + cp + ')'
            args.append(cp)

        args = ' AND '.join(args)
        if args:
            query.extend(['WHERE', args])

        query = ' '.join(query)

        cmd = f'WITH results AS ({query}) SELECT (SELECT COUNT(*) FROM results) AS count, * FROM results;'

        self.execute(cmd)
        count = self.fetchone()

        return self, count


from .accessory import AccessoriesTable  # NOQA
from .boot import BootsTable  # NOQA
from .wire import WiresTable  # NOQA
from .cover import CoversTable  # NOQA
from .seal import SealsTable  # NOQA
from .manufacturer import ManufacturersTable  # NOQA
from .tpa_lock import TPALocksTable  # NOQA
from .cpa_lock import CPALocksTable  # NOQA
from .plating import PlatingsTable  # NOQA
from .material import MaterialsTable  # NOQA
from .direction import DirectionsTable  # NOQA
from .terminal import TerminalsTable  # NOQA
from .series import SeriesTable  # NOQA
from .housing import HousingsTable  # NOQA
from .color import ColorsTable  # NOQA
from .seal_type import SealTypesTable  # NOQA
from .temperature import TemperaturesTable  # NOQA
from .cavity import CavitiesTable  # NOQA
from .cavity_lock import CavityLocksTable  # NOQA
from .family import FamiliesTable  # NOQA
from .gender import GendersTable  # NOQA
from .ip import IPRatingsTable  # NOQA
from .ip.fluid import IPFluidsTable  # NOQA
from .ip.solid import IPSolidsTable  # NOQA
from .ip.supp import IPSuppsTable  # NOQA
from .bundle_cover import BundleCoversTable  # NOQA
from .shape import ShapesTable  # NOQA
from .transition_branch import TransitionBranchesTable  # NOQA
from .adhesive import AdhesivesTable  # NOQA
from .protection import ProtectionsTable  # NOQA
from .wire_type import WireTypesTable  # NOQA
from .transition import TransitionsTable  # NOQA
from .splice import SplicesTable  # NOQA
from .model3d import Models3DTable  # NOQA
from .wire_marker import WireMarkersTable  # NOQA
from .splice_types import SpliceTypesTable  # NOQA
from .setting import SettingsTable # NOQA
from .file_types import FileTypesTable  # NOQA
from .cad import CADsTable  # NOQA
from .image import ImagesTable  # NOQA
from .datasheet import DatasheetsTable  # NOQA
from .cpa_lock_type import CPALockTypesTable  # NOQA
from .resource_state import ResourceStateTable  # NOQA
from .concentric_decision import ConcentricDecisionsTable  # NOQA
from .electrical_symbol import ElectricalSymbolsTable  # NOQA
from .electrical_symbol_pin import ElectricalSymbolPinsTable  # NOQA
from .used_part import UsedPartsTable  # NOQA
from .derating import DeratingsTable  # NOQA
from .wire_conductor import WireConductorsTable  # NOQA
from .app_users import AppUsersTable  # NOQA


class GLBTables:
    """
    All the tables of the global parts catalog.

    Constructing it constructs every table, which creates or migrates them as
    needed. Each table is available through a ``*_table`` property.

    * mainframe: Main application frame.
    * connector: The database connector every table uses.
    """

    @_check_types.do
    def __init__(self, splash: "_splash_screen.Splash", mainframe: "_ui.MainFrame"):
        """
        Construct every global table.

        The order matters: tables that others refer to are made first.

        :param splash: Splash screen that shows the progress; its ``load_database``
                       attribute is passed to every table.
        :type splash: :class:`~harness_designer.splash_screen.Splash`

        :param mainframe: Main application frame, which holds the database connector.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self.mainframe = mainframe

        self.connector = mainframe.db_connector

        tables = self.connector.get_tables()

        load_database = splash.load_database
        self._settings_table = SettingsTable(self, tables, splash, load_database)
        self._file_types_table = FileTypesTable(self, tables, splash, load_database)
        self._resource_state_table = ResourceStateTable(self, tables, splash, load_database)
        self._concentric_decisions_table = ConcentricDecisionsTable(self, tables, splash, load_database)
        self._images_table = ImagesTable(self, tables, splash, load_database)
        self._datasheets_table = DatasheetsTable(self, tables, splash, load_database)
        self._cads_table = CADsTable(self, tables, splash, load_database)
        self._models3d_table = Models3DTable(self, tables, splash, load_database)
        self._manufacturers_table = ManufacturersTable(self, tables, splash, load_database)
        self._cpa_lock_types_table = CPALockTypesTable(self, tables, splash, load_database)
        self._colors_table = ColorsTable(self, tables, splash, load_database)
        self._platings_table = PlatingsTable(self, tables, splash, load_database)
        self._seal_types_table = SealTypesTable(self, tables, splash, load_database)
        self._cavity_locks_table = CavityLocksTable(self, tables, splash, load_database)
        self._materials_table = MaterialsTable(self, tables, splash, load_database)
        self._temperatures_table = TemperaturesTable(self, tables, splash, load_database)
        self._shapes_table = ShapesTable(self, tables, splash, load_database)
        self._genders_table = GendersTable(self, tables, splash, load_database)
        self._directions_table = DirectionsTable(self, tables, splash, load_database)
        self._splice_types_table = SpliceTypesTable(self, tables, splash, load_database)
        self._protections_table = ProtectionsTable(self, tables, splash, load_database)
        self._wire_types_table = WireTypesTable(self, tables, splash, load_database)
        self._ip_solids_table = IPSolidsTable(self, tables, splash, load_database)
        self._ip_fluids_table = IPFluidsTable(self, tables, splash, load_database)
        self._ip_supps_table = IPSuppsTable(self, tables, splash, load_database)
        self._ip_ratings_table = IPRatingsTable(self, tables, splash, load_database)
        self._families_table = FamiliesTable(self, tables, splash, load_database)
        self._series_table = SeriesTable(self, tables, splash, load_database)
        self._adhesives_table = AdhesivesTable(self, tables, splash, load_database)
        self._cavities_table = CavitiesTable(self, tables, splash, load_database)
        self._transition_branches_table = TransitionBranchesTable(self, tables, splash, load_database)
        self._accessories_table = AccessoriesTable(self, tables, splash, load_database)
        self._boots_table = BootsTable(self, tables, splash, load_database)
        self._bundle_covers_table = BundleCoversTable(self, tables, splash, load_database)
        self._covers_table = CoversTable(self, tables, splash, load_database)
        self._cpa_locks_table = CPALocksTable(self, tables, splash, load_database)
        self._housings_table = HousingsTable(self, tables, splash, load_database)
        self._seals_table = SealsTable(self, tables, splash, load_database)
        self._splices_table = SplicesTable(self, tables, splash, load_database)
        self._terminals_table = TerminalsTable(self, tables, splash, load_database)
        self._tpa_locks_table = TPALocksTable(self, tables, splash, load_database)
        self._transitions_table = TransitionsTable(self, tables, splash, load_database)
        self._used_parts_table = UsedPartsTable(self, tables, splash, load_database)
        self._wires_table = WiresTable(self, tables, splash, load_database)
        self._deratings_table = DeratingsTable(self, tables, splash, load_database)
        self._wire_conductors_table = WireConductorsTable(self, tables, splash, load_database)
        self._wire_markers_table = WireMarkersTable(self, tables, splash, load_database)
        self._app_users_table = AppUsersTable(self, tables, splash, load_database)
        self._electrical_symbols_table = ElectricalSymbolsTable(self, tables, splash, load_database)
        self._electrical_symbol_pins_table = ElectricalSymbolPinsTable(self, tables, splash, load_database)

    @property
    @_check_types.do
    def cpa_lock_types_table(self) -> CPALockTypesTable:
        """
        The CPA lock types table.

        :returns: The CPA lock types table.
        :rtype: :class:`~harness_designer.database.global_db.cpa_lock_type.CPALockTypesTable`
        """

        return self._cpa_lock_types_table

    @property
    @_check_types.do
    def resource_state_table(self) -> ResourceStateTable:
        """
        The resource state coordination table.

        :returns: The resource state coordination table.
        :rtype: :class:`~harness_designer.database.global_db.resource_state.ResourceStateTable`
        """

        return self._resource_state_table

    @property
    @_check_types.do
    def concentric_decisions_table(self) -> ConcentricDecisionsTable:
        """
        The table of the user's answers to concentric-twist layout questions.

        It is not tied to a project.

        :returns: The concentric decisions table.
        :rtype: :class:`~harness_designer.database.global_db.concentric_decision.ConcentricDecisionsTable`
        """

        return self._concentric_decisions_table

    @property
    @_check_types.do
    def electrical_symbols_table(self) -> ElectricalSymbolsTable:
        """
        The schematic symbols table.

        :returns: The schematic symbols table.
        :rtype: :class:`~harness_designer.database.global_db.electrical_symbol.ElectricalSymbolsTable`
        """

        return self._electrical_symbols_table

    @property
    @_check_types.do
    def electrical_symbol_pins_table(self) -> ElectricalSymbolPinsTable:
        """
        The connection points of the schematic symbols.

        :returns: The symbol pins table.
        :rtype: :class:`~harness_designer.database.global_db.electrical_symbol_pin.ElectricalSymbolPinsTable`
        """

        return self._electrical_symbol_pins_table

    @property
    @_check_types.do
    def images_table(self) -> ImagesTable:
        """
        The images table.

        :returns: The images table.
        :rtype: :class:`~harness_designer.database.global_db.image.ImagesTable`
        """

        return self._images_table

    @property
    @_check_types.do
    def datasheets_table(self) -> DatasheetsTable:
        """
        The datasheets table.

        :returns: The datasheets table.
        :rtype: :class:`~harness_designer.database.global_db.datasheet.DatasheetsTable`
        """

        return self._datasheets_table

    @property
    @_check_types.do
    def cads_table(self) -> CADsTable:
        """
        The CAD files table.

        :returns: The CAD files table.
        :rtype: :class:`~harness_designer.database.global_db.cad.CADsTable`
        """

        return self._cads_table

    @property
    @_check_types.do
    def file_types_table(self) -> FileTypesTable:
        """
        The file types table.

        :returns: The file types table.
        :rtype: :class:`~harness_designer.database.global_db.file_types.FileTypesTable`
        """

        return self._file_types_table

    @property
    @_check_types.do
    def accessories_table(self) -> AccessoriesTable:
        """
        The accessories table.

        :returns: The accessories table.
        :rtype: :class:`~harness_designer.database.global_db.accessory.AccessoriesTable`
        """

        return self._accessories_table

    @property
    @_check_types.do
    def boots_table(self) -> BootsTable:
        """
        The boots table.

        :returns: The boots table.
        :rtype: :class:`~harness_designer.database.global_db.boot.BootsTable`
        """

        return self._boots_table

    @property
    @_check_types.do
    def app_users_table(self) -> AppUsersTable:
        """
        The application users table.

        :returns: The application users table.
        :rtype: :class:`~harness_designer.database.global_db.app_users.AppUsersTable`
        """

        return self._app_users_table

    @property
    @_check_types.do
    def manufacturers_table(self) -> ManufacturersTable:
        """
        The manufacturers table.

        :returns: The manufacturers table.
        :rtype: :class:`~harness_designer.database.global_db.manufacturer.ManufacturersTable`
        """

        return self._manufacturers_table

    @property
    @_check_types.do
    def tpa_locks_table(self) -> TPALocksTable:
        """
        The TPA locks table.

        :returns: The TPA locks table.
        :rtype: :class:`~harness_designer.database.global_db.tpa_lock.TPALocksTable`
        """

        return self._tpa_locks_table

    @property
    @_check_types.do
    def cpa_locks_table(self) -> CPALocksTable:
        """
        The CPA locks table.

        :returns: The CPA locks table.
        :rtype: :class:`~harness_designer.database.global_db.cpa_lock.CPALocksTable`
        """

        return self._cpa_locks_table

    @property
    @_check_types.do
    def platings_table(self) -> PlatingsTable:
        """
        The platings table.

        :returns: The platings table.
        :rtype: :class:`~harness_designer.database.global_db.plating.PlatingsTable`
        """

        return self._platings_table

    @property
    @_check_types.do
    def materials_table(self) -> MaterialsTable:
        """
        The materials table.

        :returns: The materials table.
        :rtype: :class:`~harness_designer.database.global_db.material.MaterialsTable`
        """

        return self._materials_table

    @property
    @_check_types.do
    def covers_table(self) -> CoversTable:
        """
        The covers table.

        :returns: The covers table.
        :rtype: :class:`~harness_designer.database.global_db.cover.CoversTable`
        """

        return self._covers_table

    @property
    @_check_types.do
    def housings_table(self) -> HousingsTable:
        """
        The housings table.

        :returns: The housings table.
        :rtype: :class:`~harness_designer.database.global_db.housing.HousingsTable`
        """

        return self._housings_table

    @property
    @_check_types.do
    def seal_types_table(self) -> SealTypesTable:
        """
        The seal types table.

        :returns: The seal types table.
        :rtype: :class:`~harness_designer.database.global_db.seal_type.SealTypesTable`
        """

        return self._seal_types_table

    @property
    @_check_types.do
    def seals_table(self) -> SealsTable:
        """
        The seals table.

        :returns: The seals table.
        :rtype: :class:`~harness_designer.database.global_db.seal.SealsTable`
        """

        return self._seals_table

    @property
    @_check_types.do
    def series_table(self) -> SeriesTable:
        """
        The series table.

        :returns: The series table.
        :rtype: :class:`~harness_designer.database.global_db.series.SeriesTable`
        """

        return self._series_table

    @property
    @_check_types.do
    def terminals_table(self) -> TerminalsTable:
        """
        The terminals table.

        :returns: The terminals table.
        :rtype: :class:`~harness_designer.database.global_db.terminal.TerminalsTable`
        """

        return self._terminals_table

    @property
    @_check_types.do
    def wires_table(self) -> WiresTable:
        """
        The wires table.

        :returns: The wires table.
        :rtype: :class:`~harness_designer.database.global_db.wire.WiresTable`
        """

        return self._wires_table

    @property
    @_check_types.do
    def deratings_table(self) -> DeratingsTable:
        """
        The deratings table: the manufacturers' derating tables of terminals, wires and
        splices.

        :returns: The deratings table.
        :rtype: :class:`~harness_designer.database.global_db.derating.DeratingsTable`
        """

        return self._deratings_table

    @property
    @_check_types.do
    def wire_conductors_table(self) -> WireConductorsTable:
        """
        The wire conductors table: the individual conductors inside the multi-conductor
        wires.

        :returns: The wire conductors table.
        :rtype: :class:`~harness_designer.database.global_db.wire_conductor.WireConductorsTable`
        """

        return self._wire_conductors_table

    @property
    @_check_types.do
    def cavity_locks_table(self) -> CavityLocksTable:
        """
        The cavity locks table.

        :returns: The cavity locks table.
        :rtype: :class:`~harness_designer.database.global_db.cavity_lock.CavityLocksTable`
        """

        return self._cavity_locks_table

    @property
    @_check_types.do
    def colors_table(self) -> ColorsTable:
        """
        The colors table.

        :returns: The colors table.
        :rtype: :class:`~harness_designer.database.global_db.color.ColorsTable`
        """

        return self._colors_table

    @property
    @_check_types.do
    def directions_table(self) -> DirectionsTable:
        """
        The directions table.

        :returns: The directions table.
        :rtype: :class:`~harness_designer.database.global_db.direction.DirectionsTable`
        """

        return self._directions_table

    @property
    @_check_types.do
    def families_table(self) -> FamiliesTable:
        """
        The families table.

        :returns: The families table.
        :rtype: :class:`~harness_designer.database.global_db.family.FamiliesTable`
        """

        return self._families_table

    @property
    @_check_types.do
    def genders_table(self) -> GendersTable:
        """
        The genders table.

        :returns: The genders table.
        :rtype: :class:`~harness_designer.database.global_db.gender.GendersTable`
        """

        return self._genders_table

    @property
    @_check_types.do
    def temperatures_table(self) -> TemperaturesTable:
        """
        The temperatures table.

        :returns: The temperatures table.
        :rtype: :class:`~harness_designer.database.global_db.temperature.TemperaturesTable`
        """

        return self._temperatures_table

    @property
    @_check_types.do
    def ip_solids_table(self) -> IPSolidsTable:
        """
        The IP solid ratings table.

        :returns: The IP solid ratings table.
        :rtype: :class:`~harness_designer.database.global_db.ip.solid.IPSolidsTable`
        """

        return self._ip_solids_table

    @property
    @_check_types.do
    def ip_fluids_table(self) -> IPFluidsTable:
        """
        The IP fluid ratings table.

        :returns: The IP fluid ratings table.
        :rtype: :class:`~harness_designer.database.global_db.ip.fluid.IPFluidsTable`
        """

        return self._ip_fluids_table

    @property
    @_check_types.do
    def ip_supps_table(self) -> IPSuppsTable:
        """
        The IP supplemental codes table.

        :returns: The IP supplemental codes table.
        :rtype: :class:`~harness_designer.database.global_db.ip.supp.IPSuppsTable`
        """

        return self._ip_supps_table

    @property
    @_check_types.do
    def ip_ratings_table(self) -> IPRatingsTable:
        """
        The IP ratings table.

        :returns: The IP ratings table.
        :rtype: :class:`~harness_designer.database.global_db.ip.IPRatingsTable`
        """

        return self._ip_ratings_table

    @property
    @_check_types.do
    def cavities_table(self) -> CavitiesTable:
        """
        The cavities table.

        :returns: The cavities table.
        :rtype: :class:`~harness_designer.database.global_db.cavity.CavitiesTable`
        """

        return self._cavities_table

    @property
    @_check_types.do
    def bundle_covers_table(self) -> BundleCoversTable:
        """
        The bundle covers table.

        :returns: The bundle covers table.
        :rtype: :class:`~harness_designer.database.global_db.bundle_cover.BundleCoversTable`
        """

        return self._bundle_covers_table

    @property
    @_check_types.do
    def transition_branches_table(self) -> TransitionBranchesTable:
        """
        The transition branches table.

        :returns: The transition branches table.
        :rtype: :class:`~harness_designer.database.global_db.transition_branch.TransitionBranchesTable`
        """

        return self._transition_branches_table

    @property
    @_check_types.do
    def adhesives_table(self) -> AdhesivesTable:
        """
        The adhesives table.

        :returns: The adhesives table.
        :rtype: :class:`~harness_designer.database.global_db.adhesive.AdhesivesTable`
        """

        return self._adhesives_table

    @property
    @_check_types.do
    def protections_table(self) -> ProtectionsTable:
        """
        The protections table.

        :returns: The protections table.
        :rtype: :class:`~harness_designer.database.global_db.protection.ProtectionsTable`
        """

        return self._protections_table

    @property
    @_check_types.do
    def wire_types_table(self) -> WireTypesTable:
        """
        The table of wire types ("Wire", "Coaxial", "Ribbon", ...).

        :returns: The wire types table.
        :rtype: :class:`~harness_designer.database.global_db.wire_type.WireTypesTable`
        """

        return self._wire_types_table

    @property
    @_check_types.do
    def shapes_table(self) -> ShapesTable:
        """
        The shapes table.

        :returns: The shapes table.
        :rtype: :class:`~harness_designer.database.global_db.shape.ShapesTable`
        """

        return self._shapes_table

    @property
    @_check_types.do
    def transitions_table(self) -> TransitionsTable:
        """
        The transitions table.

        :returns: The transitions table.
        :rtype: :class:`~harness_designer.database.global_db.transition.TransitionsTable`
        """

        return self._transitions_table

    @property
    @_check_types.do
    def splices_table(self) -> SplicesTable:
        """
        The splices table.

        :returns: The splices table.
        :rtype: :class:`~harness_designer.database.global_db.splice.SplicesTable`
        """

        return self._splices_table

    @property
    @_check_types.do
    def models3d_table(self) -> Models3DTable:
        """
        The 3D models table.

        :returns: The 3D models table.
        :rtype: :class:`~harness_designer.database.global_db.model3d.Models3DTable`
        """

        return self._models3d_table

    @property
    @_check_types.do
    def wire_markers_table(self) -> WireMarkersTable:
        """
        The wire markers table.

        :returns: The wire markers table.
        :rtype: :class:`~harness_designer.database.global_db.wire_marker.WireMarkersTable`
        """

        return self._wire_markers_table

    @property
    @_check_types.do
    def splice_types_table(self) -> SpliceTypesTable:
        """
        The splice types table.

        :returns: The splice types table.
        :rtype: :class:`~harness_designer.database.global_db.splice_types.SpliceTypesTable`
        """

        return self._splice_types_table

    @property
    @_check_types.do
    def settings_table(self) -> SettingsTable:
        """
        The settings table.

        :returns: The settings table.
        :rtype: :class:`~harness_designer.database.global_db.setting.SettingsTable`
        """

        return self._settings_table

    @property
    @_check_types.do
    def used_parts_table(self) -> UsedPartsTable:
        """
        The used parts table.

        Tracks accessory parts (TPA lock, CPA lock, cover, terminal) that have
        previously been used together with a given housing.

        :returns: The used parts table.
        :rtype: :class:`~harness_designer.database.global_db.used_part.UsedPartsTable`
        """

        return self._used_parts_table
