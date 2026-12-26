# © 2025-2026 Kevin G. Schlosser

"""
Base classes shared by every ``pjt_*`` row and table of a project database.

* :class:`PJTEntryBase`: one row of a project table. There is a single live
                         wrapper per row id.
* :class:`PJTTableBase`: one project table, read through a per-table cache and
                         written immediately or, during a drag or rotate
                         gesture, deferred.
* :class:`PJTTables`: every project table of the open project, plus the
                      gesture mechanism and the pooled point / angle storage.

The concrete table classes are imported part way down the module, after the
base classes they derive from have been defined.
"""

from typing import Any, Iterable as _Iterable, TYPE_CHECKING, Union as _Union
from collections.abc import Callable

import weakref
import threading
import functools
import pkgutil
import importlib
import sqlite3

from ... import logger as _logger
from ..common_db import callback as _callback
from ... import check_types as _check_types
from .. import id_generator as _id_generator
from . import table_data as _table_data
from . import column_defaults as _column_defaults
from . import write_thread as _write_thread
from . import housing_slots as _housing_slots
from . import housing_slots_pegboard as _housing_slots_pegboard
from . import housing_slots_schematic as _housing_slots_schematic
from ...crash_dump import Attr, capturable, dump_property


_dependency_order_cache: list[str] | None = None
_schema_tables_cache: dict | None = None


@_check_types.do
def _schema_tables() -> dict:
    """
    Return the schema definition of every project table, by SQL table name.

    Every ``create_database`` module that defines a ``pjt_table`` is imported once and the
    result is kept.

    :returns: The ``SQLTable`` objects of the project tables, keyed by table name.
    :rtype: dict[str, :class:`~harness_designer.database.db_connectors.sqlite_connector.sql_table.SQLTable`]
    """

    global _schema_tables_cache
    if _schema_tables_cache is not None:
        return _schema_tables_cache

    from .. import create_database as _create_database

    schema_tables = {}
    for module_info in pkgutil.iter_modules(_create_database.__path__):
        module = importlib.import_module(
            f'{_create_database.__name__}.{module_info.name}')
        pjt_table = getattr(module, 'pjt_table', None)
        if pjt_table is not None:
            schema_tables[pjt_table.name] = pjt_table

    _schema_tables_cache = schema_tables
    return schema_tables


@_check_types.do
def _schema_dependency_order() -> list[str]:
    """
    Return every SQL table name of the schema, parents before children.

    Every ``create_database`` module's own SQL table name is topologically sorted
    so a table always comes after every OTHER table one of its own columns holds a
    foreign key into (parent before child). This is the real insert-safe order,
    derived straight from each table's own ``SQLField.references`` metadata.

    :meth:`PJTTables._ordered_project_tables`'s own hand-picked list is NOT a valid
    order for this (see :meth:`PJTTableBase.batch_insert`): ``pjt_bundles``
    references ``pjt_points3d`` but is visited before it there. That list still
    exists for :meth:`PJTTables.load`'s own use (plain reads, so ordering doesn't
    matter for correctness); this is the one the gesture flush actually needs for
    real cross-table inserts.

    Computed once and cached. The schema is fixed for the process's whole lifetime,
    and building it imports every module under ``database.create_database`` (global
    and project tables alike; whichever aren't project tables just never show up in
    a flush's own dirty set, so including them here is harmless).

    :returns: The SQL table names in parent-before-child order.
    :rtype: list[str]

    :raises RuntimeError: The foreign keys of the schema form a cycle.
    """

    global _dependency_order_cache
    if _dependency_order_cache is not None:
        return _dependency_order_cache

    schema_tables = _schema_tables()

    graph: dict[str, set[str]] = {}
    for name, table in schema_tables.items():
        deps = set()
        for field in table.fields:
            reference = getattr(field, 'references', None)
            if reference is not None and reference.table.name != name:
                deps.add(reference.table.name)
        graph[name] = deps

    ordered: list[str] = []
    visited: set[str] = set()
    visiting: set[str] = set()

    @_check_types.do
    def _visit(name: str) -> None:
        """
        Append a table to the order after every table it depends on.

        :param name: SQL table name to visit. A name that is not in the schema, or
                     that has been visited already, is ignored.
        :type name: str

        :raises RuntimeError: The table is part of a foreign key cycle.
        """

        if name in visited or name not in graph:
            return
        if name in visiting:
            raise RuntimeError(f'circular foreign-key reference involving {name!r}')
        visiting.add(name)
        for dep in graph[name]:
            _visit(dep)
        visiting.discard(name)
        visited.add(name)
        ordered.append(name)

    for name in graph:
        _visit(name)

    _dependency_order_cache = ordered
    return ordered


if TYPE_CHECKING:
    from PySide6 import QtWidgets
    from ... import ui as _ui
    from ... import splash_screen as _splash_screen
    from ...objects import object_base as _object_base


@_check_types.do
def _project_id_bounds(project_id: int) -> tuple[bytes, bytes]:
    """
    Return the inclusive ``(low, high)`` id bounds of a project's rows.

    There is no real ``project_id`` column. A ``GENERATED ALWAYS AS (...)
    VIRTUAL`` column was tried, but SQLite's schema-diffing (see
    ``TableBase._table_needs_update``) can't tell a virtual column apart from a
    genuinely missing one: it kept trying to re-add the column on every startup and
    failing against the one already there. project_id is only ever embedded in the
    leading ``PROJECT_ID_BYTES`` of ``id`` (see database/id_generator.py), so
    filtering by project means an inclusive byte-range scan on ``id`` itself
    instead: every id with the same project_id prefix, followed by anything, falls
    between the prefix padded with all-zero and the prefix padded with all-0xff.

    :param project_id: The project's plain integer id (``projects.id``).
    :type project_id: int

    :returns: ``(low, high)``, both 16 bytes and both valid ``id`` values to bind
              directly in a ``WHERE id >= ? AND id <= ?`` clause.
    :rtype: tuple[bytes, bytes]
    """

    prefix = project_id.to_bytes(_id_generator.PROJECT_ID_BYTES, byteorder='big')
    padding = b'\x00' * (16 - _id_generator.PROJECT_ID_BYTES)
    return prefix + padding, prefix + (b'\xff' * len(padding))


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
    Metaclass of :class:`DefaultStoredValue`, used to annotate cached attributes.

    Declare a cached value as
    ``_stored_value: DefaultStoredValueType | float = DefaultStoredValue``.
    """

    pass


class DefaultStoredValue(metaclass=DefaultStoredValueType):
    """
    Sentinel for a cached value that has not been read yet.

    It is used where ``None`` is a legitimate stored value. Test for it with
    ``if self._stored_value is DefaultStoredValue:``.
    """

    pass


class _PJTEntrySingleton(type):
    """
    Metaclass that keeps one live instance of each entry class per row id.

    Each class built with it gets its own ``_instances`` dict of weak references,
    keyed on the row id, and its own lock. Calling the class returns the live
    instance for an id when there is one and builds it otherwise.
    """

    _instances = {}

    @_check_types.do
    def __init__(cls, name: str, bases: tuple[type, ...], dct: dict[str, Any]):
        """
        Give a newly created entry class its own instance registry and lock.

        :param name: Name of the class being created.
        :type name: str

        :param bases: Base classes of the class being created.
        :type bases: tuple[type, ...]

        :param dct: Namespace of the class being created.
        :type dct: dict[str, Any]
        """

        super().__init__(name, bases, dct)
        cls._instances = {}
        # See _EntrySingleton (global_db/bases.py) for why this needs a
        # lock: _instances is read/written from __call__ (any thread that
        # looks up or constructs an entry) and mutated from
        # __remove_instance_ref, which runs as a weakref callback on
        # whatever thread happens to drop the last reference -- unrelated
        # to whichever thread is concurrently in __call__. Unsynchronized
        # concurrent mutation was corrupting this dict's internal
        # structure (see the crash investigation).
        cls._instances_lock = threading.RLock()

    @staticmethod
    @_check_types.do
    def __remove_instance_ref(cls, ref: weakref.ref) -> None:
        """
        Drop a dead weak reference from an entry class's instance registry.

        A plain staticmethod, not a classmethod. This is defined ON the metaclass, and
        a classmethod accessed via ``cls.method`` where ``cls`` is itself an instance
        of this metaclass (i.e. any real entry class like PJTHousing) binds to
        ``type(cls)`` (this metaclass) rather than ``cls``, per the classmethod
        descriptor protocol. That silently broke this method for every entry class: the
        weakref callback always ran with ``cls`` rebound to ``_PJTEntrySingleton``
        itself, which never got its own ``_instances_lock``/``_instances`` (those are
        only set on real entry classes, once each, by :meth:`__init__`). A staticmethod
        never auto-binds, so ``functools.partial`` in :meth:`__call__` is what supplies
        the correct ``cls`` instead.

        :param cls: The real entry class whose ``_instances`` this reference belongs
                    to, bound with ``functools.partial`` at registration time.
        :type cls: type

        :param ref: The weak reference whose target has died.
        :type ref: weakref.ref
        """

        with cls._instances_lock:
            for key, value in cls._instances.items():
                if value == ref:
                    break
            else:
                return

            del cls._instances[key]

    @_check_types.do
    def __contains__(cls, db_id: int | bytes) -> bool:
        """
        Return whether a live instance exists for a row id.

        This is what ``row_id in PJTHousing`` runs.

        :param db_id: Row id to look for.
        :type db_id: int | bytes

        :returns: ``True`` when the instance exists and has not been collected.
        :rtype: bool
        """

        # one look at the dict: the row can be dropped by another thread between a membership test and a second look
        ref = cls._instances.get(db_id)
        return ref is not None and ref() is not None

    @_check_types.do
    def __call__(cls, table: _Union["PJTTableBase", None], db_id: int | bytes) -> "PJTEntryBase":
        """
        Return the live entry for a row id, building it when there is none.

        The row id alone is a sufficient cache key: it is globally unique on its own
        (bytes ids embed project_id/timestamp/user_id; a Project's own int id is unique
        within ProjectsTable), so there is no need for a separate project_id component.

        :param table: Table the row belongs to. Only used when a new instance is built.
        :type table: PJTTableBase | None

        :param db_id: Row id.
        :type db_id: int | bytes

        :returns: The one instance of the class for that row id.
        :rtype: :class:`PJTEntryBase`
        """

        # db_id alone is a sufficient cache key: it's globally unique on
        # its own (bytes ids embed project_id/timestamp/user_id; a
        # Project's own int id is unique within ProjectsTable), so there's
        # no need for a separate project_id component the way a
        # pre-migration per-table AUTO_INCREMENT id would have required.
        with cls._instances_lock:
            if db_id in cls._instances:
                ref = cls._instances[db_id]
                instance = ref()
            else:
                instance = None

            if instance is None:
                instance = super().__call__(table, db_id)
                cls._instances[db_id] = weakref.ref(
                    instance, functools.partial(cls.__remove_instance_ref, cls))

            return instance


@capturable(severity=2)
class PJTEntryBase(_callback.CallbackMixin, metaclass=_PJTEntrySingleton):
    """
    Base class of one row of a project table.

    An instance holds its table and its row id; column values are read and written
    through the table by properties on the subclasses. It also keeps weak
    references to the scene objects registered with :meth:`add_object`.

    There is only ever one live instance per row id and class, see
    :class:`_PJTEntrySingleton`.
    """

    @_check_types.do
    def __init__(self, table: _Union["PJTTableBase", None], db_id: int | bytes):
        """
        Bind the wrapper to its table and row id.

        :param table: Table the row belongs to.
        :type table: PJTTableBase | None

        :param db_id: Row id.
        :type db_id: int | bytes
        """

        self._table = table
        self._db_id = db_id

        self._obj = None
        self._objects = []
        self._treeitem = None
        _callback.CallbackMixin.__init__(self)

    @property
    @dump_property(severity=2)
    @_check_types.do
    def project_id(self) -> int:
        """
        The id of the project that owns this row.

        For every project table this is derived from the row id itself: the leading
        ``PROJECT_ID_BYTES`` bytes of the packed id (see database/id_generator.py).

        ``Project`` rows are the one exception: the id there is ``ProjectsTable``'s own
        plain int, and a project's id *is* its own project_id, so there is no separate
        value to unpack and no other project it could belong to; the id is returned as
        it is.

        :returns: The project id.
        :rtype: int
        """

        if isinstance(self._db_id, bytes):
            return _id_generator.unpack_project_id(self._db_id)

        return self._db_id

    @_check_types.do
    def update_objects(self) -> None:
        """
        Tell every registered scene object to reload itself from the database.
        """

        for ref in self._objects:
            obj = ref()
            if obj is None:
                continue

            obj.reload_from_db()

    @_check_types.do
    def __remove_ref(self, ref: weakref.ref) -> None:
        """
        Forget a registered scene object that has been collected.

        :param ref: The dead weak reference.
        :type ref: weakref.ref
        """

        try:
            self._objects.remove(ref)
        except ValueError:
            pass

    @_check_types.do
    def add_object(self, obj: "_object_base.ObjectBase") -> None:
        """
        Register a scene object to be reloaded by :meth:`update_objects`.

        Only a weak reference is kept.

        :param obj: Scene object built on this row.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        self._objects.append(weakref.ref(obj, self.__remove_ref))

    @_check_types.do
    def get_object(self) -> _Union["_object_base.ObjectBase", None]:
        """
        Return the live scene object of this row. Subclasses override this.

        :returns: The scene object, or ``None``.
        :rtype: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :raises NotImplementedError: Always, in the base class.
        """

        raise NotImplementedError

    @_check_types.do
    def set_object(self, obj: _Union["_object_base.ObjectBase", None]) -> None:
        """
        Bind the live scene object of this row. Subclasses override this.

        :param obj: The scene object, or ``None`` to unbind.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :raises NotImplementedError: Always, in the base class.
        """

        raise NotImplementedError

    _bind_object_callbacks = {}

    @_check_types.do
    def bind_object(self, callback: Callable[..., None]) -> None:
        """
        Ask to be called when a scene object is bound to this row.

        Only a weak reference to ``callback`` is kept, so the caller has to keep the
        callable alive for it to run.

        :param callback: Called with the scene object by
                         :meth:`_process_bind_callbacks`.
        :type callback: Callable[..., None]
        """

        if self not in self._bind_object_callbacks:
            self._bind_object_callbacks[self] = []

        self._bind_object_callbacks[self].append(weakref.ref(callback))

    @_check_types.do
    def _process_bind_callbacks(self, obj: _Union["_object_base.ObjectBase", None]) -> None:
        """
        Run, once, the callbacks registered with :meth:`bind_object`.

        The callbacks of this row are removed first; one whose callable has been
        collected is skipped.

        :param obj: The scene object that was just bound.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        if self in self._bind_object_callbacks:
            refs = self._bind_object_callbacks.pop(self)
            for ref in refs:
                cb = ref()
                if cb is None:
                    continue

                cb(obj)

    _selected: bool = False

    @property
    @dump_property(severity=2)
    @_check_types.do
    def selected(self) -> bool:
        """
        Whether the row is flagged as selected. Not stored in the database.

        :returns: The selection flag.
        :rtype: bool
        """

        return self._selected

    @selected.setter
    @_check_types.do
    def selected(self, flag: bool) -> None:
        """
        Set the selection flag.

        :param flag: ``True`` when the row is selected.
        :type flag: bool
        """

        self._selected = flag

    @property
    @dump_property(severity=2)
    @_check_types.do
    def db_id(self) -> int | bytes:
        """
        The row id.

        :returns: ``bytes`` for project tables, ``int`` for a project row.
        :rtype: int | bytes
        """

        return self._db_id

    @property
    @dump_property(severity=1)
    @_check_types.do
    def table(self) -> "PJTTableBase":
        """
        The table this row belongs to.

        :returns: The table.
        :rtype: :class:`PJTTableBase`
        """

        return self._table

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the row and drop the wrapper from the instance registry.
        """

        self._table.delete(self.db_id)

        key = self.db_id

        with self.__class__._instances_lock:  # NOQA
            if key in self.__class__._instances:  # NOQA
                del self.__class__._instances[key]  # NOQA


@capturable(severity=1)
class PJTTableBase:
    """
    Base class of one project database table.

    The constructor creates or upgrades the SQL table. For the tables with
    client-generated ids, :meth:`load_cache` then loads the project's rows into a
    :class:`~harness_designer.database.project_db.table_data.TableData` cache that
    answers every read. Writes go to the database and the cache together, except
    during a gesture (see :meth:`PJTTables.begin_gesture`), when they are held in
    the cache until the gesture ends.

    Class attributes a subclass sets:

    * __table_name__: SQL name of the table.
    * __uses_uuid_id__: ``True`` for ``bytes`` row ids scoped to a project,
                        ``False`` for the projects table's AUTO_INCREMENT id.
    """

    __dump_schema__ = (Attr('_cache', severity=1),)

    __table_name__: str | None = None

    # True for every migrated pjt_* table (client-generated UUID row ids).
    # False only for ProjectsTable, which keeps a plain AUTO_INCREMENT id --
    # see the migration plan for why.
    __uses_uuid_id__: bool = True

    @_check_types.do
    def __init__(self, db: "PJTTables", project_id: int | None, table_names: list[str], splash: _Union["_splash_screen.Splash", type]):
        """
        Create or upgrade the SQL table as needed. No rows are loaded here.

        :param db: The project tables this table belongs to.
        :type db: :class:`PJTTables`

        :param project_id: Id of the open project, or ``None``.
        :type project_id: int | None

        :param table_names: Names of the tables already in the database.
        :type table_names: list[str]

        :param splash: Object whose ``SetText`` shows progress messages.
        :type splash: :class:`~harness_designer.splash_screen.Splash` | type
        """

        self.db = db
        self._con = db.connector
        self.__field_names__ = None
        self.__column_defaults__ = None
        self._cache: _table_data.TableData | None = None

        if self.__table_name__ not in table_names:
            splash.SetText(f'Creating {self.__table_name__.replace("_", " ")} database table...')

            self._add_table_to_db()

        if self._table_needs_update():
            splash.SetText(f'Adding {self.__table_name__.replace("_", " ")} table fields...')

            self._update_table_in_db()

        splash.SetText(f'Loading {self.__table_name__.replace("_", " ")} database table...')

        self.project_id = project_id

    @_check_types.do
    def discard_writes(self) -> None:
        """
        Throw away what is waiting in this table's write cache.
        """

        if self._cache is not None:
            self._cache.take_writes()

    @_check_types.do
    def _require_cache(self) -> _table_data.TableData:
        """
        Return the loaded cache.

        :returns: The table's cache.
        :rtype: :class:`~harness_designer.database.project_db.table_data.TableData`

        :raises RuntimeError: The cache has not been loaded.
        """

        if self._cache is None:
            raise RuntimeError(f'{self.__table_name__} cache is not loaded')

        return self._cache

    @_check_types.do
    def load_cache(self) -> None:
        """
        Load this project's rows into the table cache with one query.

        Only tables whose ids are project-scoped (``__uses_uuid_id__``) are cached. The
        others keep reading the database.
        """

        if not self.__uses_uuid_id__:
            return

        low, high = _project_id_bounds(self.project_id)
        cache = _table_data.TableData(self.__table_name__, self.field_names)
        cache.load(self._con, low, high)
        cache.set_wake(self.db.writer.wake)
        self._cache = cache

    @property
    @_check_types.do
    def control(self) -> _Union["QtWidgets.QWidget", None]:
        """
        The property editor control for this table's rows.

        Tables whose rows have a property editor override this. Every other table
        (lookup tables, and tables with no editor of their own) returns ``None``, so
        callers can check for it instead of probing with getattr.

        :returns: ``None`` in the base class.
        :rtype: QtWidgets.QWidget | None
        """

        return None

    @property
    @_check_types.do
    def field_names(self) -> list[str]:
        """
        The column names of the table, ``id`` first and the rest sorted.

        Read from the database on first use and kept.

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
    def _column_defaults(self) -> dict:
        """
        The value every column takes when an inserted row does not give one.

        Built once from the schema definition of the table: each column's default literal is read into a Python value (see
        :mod:`~harness_designer.database.project_db.column_defaults`). A column with no default that accepts ``NULL`` gets
        ``None``. A column with no default that does not accept ``NULL`` keeps
        :data:`~harness_designer.database.project_db.column_defaults.NO_DEFAULT`, which an insert has to replace. A column of
        the database file that the schema no longer defines (kept from an earlier revision) gets ``None`` and is named once in
        the log.

        :returns: The default of every column of the table, by column name.
        :rtype: dict[str, Any]

        :raises RuntimeError: The schema has no definition for this table.
        """

        if self.__column_defaults__ is None:
            schema = _schema_tables().get(self.__table_name__)

            if schema is None:
                raise RuntimeError(f'{self.__table_name__} has no schema definition')

            fields = {field.name: field for field in schema.fields}
            defaults = {}
            not_in_schema = []

            for name in self.field_names:
                field = fields.get(name)

                if field is None:
                    defaults[name] = None
                    not_in_schema.append(name)
                    continue

                value = _column_defaults.python_default(field.default, field.type)

                if value is _column_defaults.NO_DEFAULT and not field.no_null:
                    value = None

                defaults[name] = value

            if not_in_schema:
                _logger.warning(f'{self.__table_name__} has columns the schema does not define: {not_in_schema}; '
                                f'new rows get NULL there')

            self.__column_defaults__ = defaults

        return self.__column_defaults__

    @_check_types.do
    def _complete_row(self, given: dict) -> dict:
        """
        Fill in every column that a new row does not give.

        The default of a column is set here, in Python, so the row that goes into the cache and then into the INSERT already
        carries a value for every column. The database is never asked to fill in a blank.

        :param given: The column values the caller gave, by column name.
        :type given: dict[str, Any]

        :returns: A new dict with a value for every column of the table.
        :rtype: dict[str, Any]

        :raises ValueError: *given* names a column the table does not have, or leaves out a column that has no default and does
                            not accept ``NULL``.
        """

        defaults = self._column_defaults()

        unknown = sorted(set(given) - set(defaults))

        if unknown:
            raise ValueError(f'{self.__table_name__} has no column {unknown}')

        row = dict(defaults)
        row.update(given)

        missing = [name for name in self.field_names if row[name] is _column_defaults.NO_DEFAULT]

        if missing:
            raise ValueError(f'{self.__table_name__} insert needs a value for {missing}: the column has no default')

        return row

    @_check_types.do
    def get_records(self, project_id: int) -> list[tuple]:
        """
        Read every row of a project straight from the database.

        :param project_id: Project whose rows are read.
        :type project_id: int

        :returns: A tuple of the column names followed by one tuple per row, in the
                  same column order.
        :rtype: list[tuple]
        """

        low, high = _project_id_bounds(project_id)
        self.execute(f'SELECT {", ".join(self.field_names)} FROM {self.__table_name__} WHERE id>=? AND id<=?;',
                     (low, high))

        rows = self.fetchall()
        if rows:
            rows = list(rows)
        else:
            rows = []

        rows.insert(0, tuple(self.field_names))

        return rows

    @_check_types.do
    def set_project(self, project_id: int | None = None) -> None:
        """
        Set the project id this table works for.

        :param project_id: Project id, or ``None`` for no project.
        :type project_id: int | None
        """

        self.project_id = project_id

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the SQL table lacks fields. Subclasses override this.

        :returns: ``True`` when :meth:`_update_table_in_db` has to run.
        :rtype: bool

        :raises NotImplementedError: Always, in the base class.
        """

        raise NotImplementedError

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the SQL table. Subclasses override this.

        :raises NotImplementedError: Always, in the base class.
        """

        raise NotImplementedError

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the missing fields to the SQL table. Subclasses override this.

        :raises NotImplementedError: Always, in the base class.
        """

        raise NotImplementedError

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> tuple | None:
        """
        Return the raw column values of one row.

        Subclasses override this to return their entry objects instead.

        :param item: Row id.
        :type item: int | bytes | str

        :returns: The row as a tuple, or ``None`` when there is no such row.
        :rtype: tuple | None
        """

        if self.__uses_uuid_id__:
            return self._require_cache().row(item)

        self._con.execute(f'SELECT * FROM {self.__table_name__} WHERE id = ?;',
                          (item,))

        for line in self._con.fetchall():
            return line

    @_check_types.do
    def __iter__(self) -> _Iterable[int | bytes]:
        """
        Iterate over the row ids of the project.

        Subclasses override this to yield their entry objects instead.

        :returns: A generator that yields one row id per row.
        :rtype: Iterable[int | bytes]
        """

        if self.__uses_uuid_id__:
            yield from self._require_cache().row_ids()
            return

        if self.project_id is None:
            self._con.execute(f'SELECT id FROM {self.__table_name__};')
        else:
            low, high = _project_id_bounds(self.project_id)
            self._con.execute(f'SELECT id FROM {self.__table_name__} WHERE id >= ? AND id <= ?;',
                              (low, high))

        for line in self._con.fetchall():
            yield line[0]

    @property
    @_check_types.do
    def table_name(self) -> str:
        """
        The SQL name of the table.

        :returns: The table name.
        :rtype: str
        """

        return self.__table_name__

    @_check_types.do
    def __contains__(self, db_id: int | bytes) -> bool:
        """
        Return whether a row id exists in the table.

        :param db_id: Row id.
        :type db_id: int | bytes

        :returns: ``True`` when there is such a row.
        :rtype: bool
        """

        if self.__uses_uuid_id__:
            return self._require_cache().contains(db_id)

        self._con.execute(f'SELECT id FROM {self.__table_name__} WHERE id = ?;',
                          (db_id,))

        if self._con.fetchall():
            return True

        return False

    @_check_types.do
    def insert(self, **kwargs) -> int | bytes:
        """
        Insert one row.

        For a table with client-generated ids the id is made here and the row goes into the cache; the write thread writes it
        (at once, or when the gesture that is open ends). Nothing waits for the database. A column that is not given takes its
        default from the schema, set here in Python (see :meth:`_complete_row`), so the row always carries every column.

        :param kwargs: Column values of the new row, by column name, without ``id``. A column left out takes its default.
        :type kwargs: Any

        :returns: The new row's id: ``bytes`` for every project table, or a plain
                  ``int`` for ``ProjectsTable`` (still AUTO_INCREMENT).
        :rtype: int | bytes

        :raises ValueError: A column the table does not have is given, or a column with no default that does not accept ``NULL``
                            is left out.
        """

        if self.__uses_uuid_id__:
            cache = self._require_cache()
            new_id = _id_generator.generate_project_row_id(self._con, self.project_id)

            cache.insert(**self._complete_row(dict(kwargs, id=new_id.bytes)))
            return new_id.bytes

        # ProjectsTable only -- no cache, never gesture-deferred, still
        # AUTO_INCREMENT (there is no real project_id column for it to
        # scope a Python-generated id against -- see _project_id_bounds()).
        fields = []
        values = []
        args = []

        for key, value in kwargs.items():
            fields.append(key)
            args.append(value)
            values.append('?')

        fields_sql = ', '.join(fields)
        values_sql = ', '.join(values)
        self._con.execute(f'INSERT INTO {self.__table_name__} ({fields_sql}) VALUES ({values_sql});', args)
        self._con.commit()

        return self._con.lastrowid

    @_check_types.do
    def select(self, *args: str, OR: bool = False, **kwargs: Any) -> list[tuple]:
        """
        Read columns of the project's rows that match the conditions.

        Answered from the cache for project tables, otherwise by a SQL query. A
        condition value of ``None`` matches a NULL column.

        :param args: Names of the columns to return, in order.
        :type args: str

        :param OR: Match any condition instead of all of them.
        :type OR: bool

        :param kwargs: Conditions, as ``column=value``.
        :type kwargs: Any

        :returns: One tuple of the requested columns per matching row.
        :rtype: list[tuple]
        """

        if self.__uses_uuid_id__:
            return self._require_cache().select(*args, OR=OR, **kwargs)

        args_sql = ', '.join(args)

        kwarg_clauses = []
        kwarg_params = []

        for key, value in kwargs.items():
            if value is None:
                kwarg_clauses.append(f'{key} IS NULL')
            else:
                kwarg_clauses.append(f'{key} = ?')
                kwarg_params.append(value)

        if OR:
            kwarg_clause = ' OR '.join(kwarg_clauses)
            if kwarg_clauses:
                kwarg_clause = f'({kwarg_clause})'
        else:
            kwarg_clause = ' AND '.join(kwarg_clauses)

        # project_id must always be AND-ed against the kwarg clause, even
        # when OR=True -- otherwise "id BETWEEN low AND high OR <kwargs>"
        # matches every row in the project regardless of the kwargs.
        where_parts = []
        where_params = []
        if self.__uses_uuid_id__:
            low, high = _project_id_bounds(self.project_id)
            where_parts.append('(id >= ? AND id <= ?)')
            where_params.extend((low, high))

        if kwarg_clause:
            where_parts.append(kwarg_clause)
            where_params.extend(kwarg_params)

        where_clause = ' AND '.join(where_parts)
        where = f' WHERE {where_clause}' if where_clause else ''

        self._con.execute(f'SELECT {args_sql} FROM {self.__table_name__}{where};', where_params)
        res = self._con.fetchall()
        return res

    @_check_types.do
    def read_many(self, fields: list[str], db_ids: list[bytes]) -> list[tuple | None]:
        """
        Read the same columns of many rows from the cache in one call.

        :param fields: Names of the columns to return, in order.
        :type fields: list[str]

        :param db_ids: The rows to read.
        :type db_ids: list[bytes]

        :returns: One tuple of the columns per id, in the order of *db_ids*; ``None`` for an id that has no row.
        :rtype: list[tuple | None]

        :raises RuntimeError: The table has no cache.
        """

        return self._require_cache().read_many(fields, db_ids)

    @_check_types.do
    def select_in(self, *args: str, column: str, values: list) -> list[tuple]:
        """
        Read the rows whose *column* holds any of *values* from the cache in one call.

        :param args: Names of the columns to return, in order.
        :type args: str

        :param column: The column to match.
        :type column: str

        :param values: The values to match.
        :type values: list

        :returns: One tuple of the requested columns per matching row.
        :rtype: list[tuple]

        :raises RuntimeError: The table has no cache.
        """

        return self._require_cache().select_in(*args, column=column, values=values)

    @_check_types.do
    def delete(self, db_id: int | bytes) -> None:
        """
        Delete one row.

        For a cached table the row leaves the cache at once, so reads already see it gone, and the write thread runs the
        ``DELETE`` (at once, or when the gesture that is open ends).

        :param db_id: Row id.
        :type db_id: int | bytes
        """

        if self.__uses_uuid_id__:
            self._require_cache().delete(db_id)
            return

        self._con.execute(f'DELETE FROM {self.__table_name__} WHERE id = ?;',
                          (db_id,))

        self._con.commit()

    @_check_types.do
    def update(self, db_id: int | bytes, **kwargs) -> None:
        """
        Change columns of one row.

        For a cached table the cache changes at once and the write thread writes the change (at once, or when the gesture that
        is open ends).

        :param db_id: Row id.
        :type db_id: int | bytes

        :param kwargs: New values, as ``column=value``.
        :type kwargs: Any
        """

        if self.__uses_uuid_id__:
            self._require_cache().change(db_id, **kwargs)
            return

        fields = []
        values = []

        for key, value in kwargs.items():
            fields.append(f'{key} = ?')
            values.append(value)

        fields_sql = ', '.join(fields)
        values.append(db_id)
        self._con.execute(f'UPDATE {self.__table_name__} SET {fields_sql} WHERE id = ?;', values)
        self._con.commit()

    @_check_types.do
    def batch_update(self, field_names: list, rows: list) -> None:
        """
        Update multiple rows in one call, like :meth:`update` for each of them.

        :param field_names: Column names to update, e.g. ``['x', 'y', 'z']``.
        :type field_names: list

        :param rows: Sequence of ``(val1, val2, ..., row_id)`` tuples. The last element
                     of every tuple must be the row ``id``.
        :type rows: list
        """

        if not rows:
            return

        if self.__uses_uuid_id__:
            self._require_cache().change_many(field_names, rows)
            return

        set_clause = ', '.join(f'{f} = ?' for f in field_names)
        sql = f'UPDATE {self.__table_name__} SET {set_clause} WHERE id = ?'
        self._con.executemany(sql, rows)
        self._con.commit()

    @_check_types.do
    def batch_insert(self, rows: list[dict], commit: bool = True) -> None:
        """
        Insert many complete rows into this table in ONE ``executemany``.

        Unlike :meth:`insert`, there is no read-back: every row here already carries an
        explicit value for every column (id included), so there is no database-computed
        default left to discover. This is what lets a caller building hundreds of rows
        at once (e.g. a housing's cavity set, see ``PJTHousingsTable.insert`` and
        ``PJTHousing.update_cavities``) do it as one statement instead of looping a
        per-row ``insert()``.

        Trade-off that comes with skipping the read-back: a caller that wants every
        row's columns to exactly match the schema's OWN defaults
        (``create_database/cavities.py`` etc.) has to keep its own copy of those
        defaults up to date by hand, unlike ``insert()``'s read-back, which tolerates
        the live table carrying columns beyond what any one INSERT names (e.g. a column
        kept around from an earlier schema revision) because it asks the database what
        actually landed instead of assuming. A schema change that adds, removes, or
        re-defaults a column must update every :meth:`batch_insert` caller for that
        table in the same change, or the next call raises (see below) rather than
        silently drifting.

        For a cached table the rows go into the cache in one call and the write thread writes them (at once, or when the
        gesture that is open ends). The write thread writes each table on its own and does not order tables by foreign key (the
        database does not enforce them), so a caller no longer has to insert the tables in dependency order or share one
        commit.

        :param rows: Every row to insert, each a dict of column values (id included). For a cached table a column left out
                     takes its default (see :meth:`_complete_row`); a table with no cache needs every column.
        :type rows: list[dict]

        :param commit: Only used by a table with no cache, where it commits after the insert. A cached table ignores it: the
                       write thread decides when to commit.
        :type commit: bool

        :raises ValueError: A cached table: a row names a column the table does not have, or leaves out a column with no
                            default that does not accept ``NULL``. A table with no cache: a row's keys don't match its columns
                            exactly.
        """

        if not rows:
            return

        if self.__uses_uuid_id__:
            self._require_cache().insert_many([self._complete_row(row) for row in rows])
            return

        fields = self.field_names
        field_set = frozenset(fields)

        for row in rows:
            if set(row) != field_set:
                raise ValueError(
                    f'{self.__table_name__} batch_insert needs exactly {sorted(field_set)} per row, '
                    f'got {sorted(row)}')

        columns = ', '.join(fields)
        placeholders = ', '.join(['?'] * len(fields))
        sql = f'INSERT INTO {self.__table_name__} ({columns}) VALUES ({placeholders});'

        param_rows = [[row[field] for field in fields] for row in rows]
        self._con.executemany(sql, param_rows)

        if commit:
            self._con.commit()

    @property
    @_check_types.do
    def has_points3d(self) -> bool:
        """
        Whether any column name ends in ``point3d_id``.

        :returns: ``True`` when the table refers to 3D points.
        :rtype: bool
        """

        return any([name for name in self.field_names if name.endswith('point3d_id')])

    @property
    @_check_types.do
    def has_points2d(self) -> bool:
        """
        Whether any column name ends in ``point2d_id``.

        :returns: ``True`` when the table refers to schematic points.
        :rtype: bool
        """

        return any([name for name in self.field_names if name.endswith('point2d_id')])

    @_check_types.do
    def find_unreferenced_point3d_ids(self, candidate_ids: list[int]) -> list[int]:
        """
        Return the candidate 3D point ids that no row of this table refers to.

        :param candidate_ids: Point ids to check.
        :type candidate_ids: list[int]

        :returns: The ids not referenced by any ``*point3d_id`` column.
        :rtype: list[int]
        """

        return self._find_unreferenced_point_ids(candidate_ids, 'point3d_id')

    @_check_types.do
    def find_unreferenced_point2d_ids(self, candidate_ids: list[int]) -> list[int]:
        """
        Return the candidate schematic point ids no row of this table refers to.

        :param candidate_ids: Point ids to check.
        :type candidate_ids: list[int]

        :returns: The ids not referenced by any ``*point2d_id`` column.
        :rtype: list[int]
        """

        return self._find_unreferenced_point_ids(candidate_ids, 'point2d_id')

    @_check_types.do
    def _find_unreferenced_point_ids(self, candidate_ids: list[int], suffix: str) -> list[int]:
        """
        Return the candidate point ids NOT referenced by this table's point columns.

        Every column whose name ends with ``suffix`` counts. A CTE defines the
        candidates, which are LEFT JOINed against a UNION of every matching column; the
        rows where the join found nothing are the ids not present in this table.

        The result is passed to the next table in the chain. Each table call can only
        reduce or maintain the set, never grow it, so the set monotonically shrinks
        toward the confirmed orphan set.

        A project id range filter is applied to every SELECT in the UNION so that only
        rows belonging to the currently open project are considered. This prevents a
        cleanup pass on one seat from treating another project's mid-operation points
        as orphaned when multiple users share the same database with different projects
        open.

        Query structure::

            WITH candidates(id) AS (VALUES (?), (?), ...)
            SELECT candidates.id
            FROM candidates
            LEFT JOIN (
                SELECT col1 AS point_id FROM table
                    WHERE id >= ? AND id <= ? AND col1 IN (?, ?, ...)
                UNION
                SELECT col2 FROM table
                    WHERE id >= ? AND id <= ? AND col2 IN (?, ?, ...)
            ) AS referenced ON candidates.id = referenced.point_id
            WHERE referenced.point_id IS NULL;

        :param candidate_ids: Ids still unconfirmed as referenced, passed in from the
                              previous table call (or the full batch on the first).
        :type candidate_ids: list[int]

        :param suffix: Column name suffix to match, e.g. ``'point3d_id'``.
        :type suffix: str

        :returns: The candidates not found in this table for the current project. If
                  the table has no column matching ``suffix``, the input list is
                  returned unchanged so the chain continues.
        :rtype: list[int]
        """

        if not candidate_ids:
            return []

        point_cols = [col for col in self.field_names if col.endswith(suffix)]

        if not point_cols:
            # This table has no relevant columns — pass the set through unchanged
            return candidate_ids

        params = [p for p in candidate_ids]
        placeholders = ','.join('?' * len(params))

        # CTE rows: one parameterized placeholder per candidate id (ids are
        # now UUID bytes, not bare integers -- can't be inlined as literals)
        cte_rows = ','.join('(?)' for _ in params)

        # Each SELECT in the UNION filters to the currently open project by
        # scanning the id range its rows fall in (see _project_id_bounds)
        union_parts = [
            f'SELECT {col} AS point_id '
            f'FROM {self.__table_name__} '
            f'WHERE id >= ? AND id <= ? AND {col} IN ({placeholders})'
            for col in point_cols
        ]
        union_sql = ' UNION '.join(union_parts)

        query = (f'WITH candidates(id) AS (VALUES {cte_rows}) '
                 f'SELECT candidates.id '
                 f'FROM candidates '
                 f'LEFT JOIN ({union_sql}) AS referenced '
                 f'ON candidates.id = referenced.point_id '
                 f'WHERE referenced.point_id IS NULL;')

        # CTE VALUES params first (matches their position in the query text),
        # then one project_id (low, high) bound pair + one copy of the
        # candidate params per column in the UNION.
        low, high = _project_id_bounds(self.project_id)
        all_params = params[:]
        for _ in point_cols:
            all_params.append(low)
            all_params.append(high)
            all_params.extend(params)

        self._con.execute(query, all_params)

        ret = {row[0] for row in self._con.fetchall() if row[0] is not None}
        return list(ret)

    @_check_types.do
    def execute(self, cmd: str, params: tuple | list | None = None) -> sqlite3.Cursor | None:
        """
        Run one SQL statement on the project database connector.

        :param cmd: SQL statement.
        :type cmd: str

        :param params: Values for the statement's placeholders.
        :type params: tuple | list | None

        :returns: Whatever the connector's ``execute`` returns.
        :rtype: sqlite3.Cursor | None
        """

        if params is None:
            return self._con.execute(cmd)
        else:
            return self._con.execute(cmd, params)

    @_check_types.do
    def fetchall(self) -> list[tuple]:
        """
        Fetch all remaining rows of the last query.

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

    @_check_types.do
    def commit(self) -> None:
        """
        Commit what has been written.
        """

        self._con.commit()

    @property
    @_check_types.do
    def lastrowid(self) -> int | None:
        """
        The connector's last inserted row id.

        :returns: The row id, or ``None``.
        :rtype: int | None
        """

        return self._con.lastrowid


from .pjt_bundle import PJTBundlesTable  # NOQA
from .pjt_bundle_layout import PJTBundleLayoutsTable  # NOQA
from .pjt_circuit import PJTCircuitsTable  # NOQA
from .pjt_point2d import PJTPoints2DTable  # NOQA
from .pjt_point3d import PJTPoints3DTable  # NOQA
from .pjt_housing import PJTHousingsTable  # NOQA
from .pjt_splice import PJTSplicesTable  # NOQA
from .pjt_transition import PJTTransitionsTable  # NOQA
from .pjt_wire import PJTWiresTable  # NOQA
from .pjt_wire_layout import PJTWireLayoutsTable  # NOQA
from .pjt_wire_path import PJTWirePathsTable  # NOQA
from .pjt_cable import PJTCablesTable  # NOQA
from .pjt_cable_path import PJTCablePathsTable  # NOQA
from .pjt_cable_conductor import PJTCableConductorsTable  # NOQA
from .pjt_bundle_path import PJTBundlePathsTable  # NOQA
from .pjt_cavity import PJTCavitiesTable  # NOQA
from .pjt_terminal import PJTTerminalsTable  # NOQA
from .pjt_wire_marker import PJTWireMarkersTable  # NOQA
from .pjt_seal import PJTSealsTable  # NOQA
from .pjt_cover import PJTCoversTable  # NOQA
from .pjt_boot import PJTBootsTable  # NOQA
from .pjt_cpa_lock import PJTCPALocksTable  # NOQA
from .pjt_tpa_lock import PJTTPALocksTable  # NOQA
from .pjt_wire_service_loop import PJTWireServiceLoopsTable  # NOQA
from .pjt_note import PJTNotesTable  # NOQA
from .pjt_concentric import PJTConcentricsTable  # NOQA
from .pjt_concentric_layer import PJTConcentricLayersTable  # NOQA
from .pjt_concentric_wire import PJTConcentricWiresTable  # NOQA
from .pjt_electrical_symbol import PJTElectricalSymbolsTable  # NOQA
from .pjt_electrical_symbol_pin import PJTElectricalSymbolPinsTable  # NOQA
from .pjt_electrical_shape import PJTElectricalShapesTable  # NOQA
from .pjt_electrical_trace import PJTElectricalTracesTable  # NOQA
from .pjt_electrical_trace_path import PJTElectricalTracePathsTable  # NOQA
from .pjt_transition_branch import PJTTransitionBranchesTable  # NOQA
from .pjt_point_pegboard import PJTPointsPegboardTable  # NOQA
from .pjt_pegboard_table import PJTPegboardTablesTable  # NOQA
from .pjt_pegboard_section import PJTPegboardSectionsTable  # NOQA
from .pjt_project_plugin import PJTProjectPluginsTable  # NOQA

from .project import ProjectsTable  # NOQA


class _GestureContext:
    """
    Context manager behind ``with tables.gesture():``.

    Opens a gesture on entry and closes it on exit (flushing on the outermost exit)
    even if the block raises. See :meth:`PJTTables.gesture`,
    :meth:`PJTTables.begin_gesture`, :meth:`PJTTables.end_gesture` and
    WRITE_DESIGN.md section 4.12.
    """

    @_check_types.do
    def __init__(self, tables: "PJTTables"):
        """
        Hold the :class:`PJTTables` this gesture belongs to.

        :param tables: The tables instance to open and close the gesture on.
        :type tables: :class:`PJTTables`
        """

        self._tables = tables

    @_check_types.do
    def __enter__(self) -> "_GestureContext":
        """
        Open the gesture.

        :returns: This context manager.
        :rtype: :class:`_GestureContext`
        """

        self._tables.begin_gesture()
        return self

    @_check_types.do
    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """
        Close the gesture whether or not the block raised.

        :param exc_type: Exception type, if the block raised. Unused.
        :type exc_type: 

        :param exc_val: Exception value, if the block raised. Unused.
        :type exc_val: 

        :param exc_tb: Traceback, if the block raised. Unused.
        :type exc_tb: 
        """

        self._tables.end_gesture()


class PJTTables:
    """
    Every project table of the open project.

    One instance lives as long as the application; :meth:`load` builds the table
    objects for a project. Each table is reached through its ``pjt_*_table``
    property, and the project list through :attr:`projects_table`.

    Public attributes:

    * mainframe: The main application window.
    * global_db: The global (parts catalog) database.
    * connector: The database connector.
    * slot_pools3d: Pooled 3D point and angle storage of the housings.
    * slot_pools_pegboard: The same for the peg board.
    * slot_pools_schematic: Pooled schematic points of the housings.
    """

    @_check_types.do
    def __init__(self, splash: "_splash_screen.Splash", mainframe: "_ui.MainFrame"):
        """
        Open the projects table and set up empty storage for the project tables.

        :param splash: Splash screen that shows progress messages.
        :type splash: :class:`~harness_designer.splash_screen.Splash`

        :param mainframe: The main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self.mainframe = mainframe
        self.global_db = mainframe.global_db
        self.connector = mainframe.db_connector

        tables = self.connector.get_tables()
        self._projects_table = ProjectsTable(self, None, tables, splash)

        self._pjt_bundles_table = None
        self._pjt_bundle_layouts_table = None
        self._pjt_circuits_table = None
        self._pjt_points2d_table = None
        self._pjt_points3d_table = None
        self._pjt_housings_table = None
        self._pjt_splices_table = None
        self._pjt_transitions_table = None
        self._pjt_wires_table = None
        self._pjt_wire_layouts_table = None
        self._pjt_wire_paths_table = None
        self._pjt_bundle_paths_table = None
        self._pjt_cavities_table = None
        self._pjt_terminals_table = None
        self._pjt_seals_table = None
        self._pjt_covers_table = None
        self._pjt_boots_table = None
        self._pjt_cpa_locks_table = None
        self._pjt_tpa_locks_table = None
        self._pjt_wire_markers_table = None
        self._pjt_wire_service_loops_table = None
        self._pjt_notes_table = None
        self._pjt_concentrics_table = None
        self._pjt_concentric_layers_table = None
        self._pjt_concentric_wires_table = None
        self._pjt_electrical_symbols_table = None
        self._pjt_electrical_symbol_pins_table = None
        self._pjt_electrical_shapes_table = None
        self._pjt_electrical_traces_table = None
        self._pjt_electrical_trace_paths_table = None
        self._pjt_transition_branches_table = None
        self._pjt_points_pegboard_table = None
        self._pjt_pegboard_tables_table = None
        self._pjt_pegboard_sections_table = None
        self._pjt_cables_table = None
        self._pjt_cable_paths_table = None
        self._pjt_cable_conductors_table = None
        self._pjt_project_plugins_table = None

        self._points2d = []
        self._points3d = []

        self._current_count = 0

        # Gesture depth for move/rotate (WRITE_DESIGN.md section 4.12).
        # 0 = no gesture open, every write is immediate (today's behavior).
        # > 0 = a drag/rotate is in progress; PJTTableBase.update/batch_update
        # defer into each table's TableData cache instead of touching the
        # database, and the outermost end_gesture() flushes everything that
        # accumulated in one transaction.
        self._gesture_depth = 0

        # How many gestures have been opened (see begin_gesture): the plan a
        # housing works out for a gesture is valid for that gesture only
        # (pjt_housing.py docstring, "POOLED 3D STORAGE", section 9).
        self._gesture_serial = 0

        # The pooled 3D point / angle storage of every housing of the open project:
        # how it works is documented in the module docstring of pjt_housing.py
        # ("POOLED 3D STORAGE").
        self.slot_pools3d = _housing_slots.SlotPools3D(self)

        # The same for the peg board and the schematic (pjt_housing.py docstring, section 15).
        self.slot_pools_pegboard = _housing_slots_pegboard.SlotPoolsPegboard(self)
        self.slot_pools_schematic = _housing_slots_schematic.SlotPoolsSchematic(self)

        # This instance's own fixed table SET never changes after this
        # __init__ returns, so the real insert-safe ordering of them
        # (see _insert_safe_project_tables) is computed once, lazily, on
        # the first gesture flush, and reused for this PJTTables' whole
        # lifetime -- never rebuilt per flush.
        self._insert_order_cache: list["PJTTableBase"] | None = None

        # The thread that writes the tables' write caches (write_thread.py). Every table's cache tells it when something is
        # waiting; it writes while no gesture is open, and the outermost end_gesture() tells it to write what a gesture held.
        self._writer = _write_thread.WriteThread(self.connector, self._write_stalled)
        self._writer.on_failure = self._on_write_failure
        self._writer.start()

    @property
    def writer(self) -> "_write_thread.WriteThread":
        """
        The thread that writes the project tables' write caches.

        :returns: The write thread.
        :rtype: :class:`~harness_designer.database.project_db.write_thread.WriteThread`
        """

        return self._writer

    @_check_types.do
    def _on_write_failure(self, number: int, error: BaseException) -> None:
        """
        Pass a failed batch on to the main window, which asks the user what to do.

        Runs on the write thread, so it only hands the report over and never waits for the main thread: the dialog is modal and
        the write thread must stay free.

        :param number: The number of the batch that failed.
        :type number: int

        :param error: The error that was raised.
        :type error: BaseException
        """

        from ... import app as _app

        _app.CallAfter(self.mainframe.write_failed, number, error)

    @_check_types.do
    def discard_pending(self) -> None:
        """
        Throw away every change that has not been written: the batches that failed, what the write thread holds and what is waiting
        in the tables' write caches.

        The read caches are not touched, so the program still shows the changes until the project is loaded again.
        """

        self._writer.discard()

        for table in self.tables:
            if table is not None:
                table.discard_writes()

    @_check_types.do
    def _write_stalled(self) -> bool:
        """
        Return whether a gesture is open, which keeps the write thread from taking anything.

        Called with ``BUFFER_LOCK`` held.

        :returns: ``True`` while a gesture is open.
        :rtype: bool
        """

        return self._gesture_depth > 0

    @property
    @_check_types.do
    def tables(self) -> list[PJTTableBase]:
        """
        Every table held, in reverse order of attribute name.

        These are the public attributes whose names end in ``_table``.

        :returns: The tables. Entries are ``None`` before a project is loaded.
        :rtype: list[PJTTableBase]
        """

        return [getattr(self, name) for name in sorted(list(dir(self)), reverse=True)
                if name.endswith('_table') and not name.startswith('_')]

    @_check_types.do
    def load(self, project_id: int) -> None:
        """
        Load a project: build every table, fill its cache and allocate the slots.

        The main window is unloaded and the slot pools are reset first.

        :param project_id: Id of the project to load.
        :type project_id: int
        """

        self.mainframe.unload()

        # What the project that is closing still has waiting is written before its tables are replaced. A gesture still open
        # belongs to that project: it is closed here, and what it held is written too.
        with _table_data.BUFFER_LOCK:
            if self._gesture_depth:
                _logger.warning(f'{self._gesture_depth} gesture(s) were still open when a project was loaded; closing them')
                self._gesture_depth = 0

        self._writer.resume()
        self._writer.flush()

        self.slot_pools3d.reset()
        self.slot_pools_pegboard.reset()
        self.slot_pools_schematic.reset()
        tables = self.connector.get_tables()

        _logger.database('TABLES:', tables)

        class Splash:
            """
            Stand-in for the splash screen that logs the table progress messages.
            """

            @staticmethod
            @_check_types.do
            def SetText(msg: str) -> None:
                """
                Write a progress message to the main window's log.

                :param msg: Message to log.
                :type msg: str
                """

                self.mainframe.logger.info(msg)

        self._current_count = 0

        self._pjt_bundles_table = PJTBundlesTable(self, project_id, tables, Splash)
        self._pjt_bundle_layouts_table = PJTBundleLayoutsTable(self, project_id, tables, Splash)
        self._pjt_circuits_table = PJTCircuitsTable(self, project_id, tables, Splash)
        self._pjt_points2d_table = PJTPoints2DTable(self, project_id, tables, Splash)
        self._pjt_points3d_table = PJTPoints3DTable(self, project_id, tables, Splash)
        self._pjt_housings_table = PJTHousingsTable(self, project_id, tables, Splash)
        self._pjt_splices_table = PJTSplicesTable(self, project_id, tables, Splash)
        self._pjt_transitions_table = PJTTransitionsTable(self, project_id, tables, Splash)
        self._pjt_wires_table = PJTWiresTable(self, project_id, tables, Splash)
        self._pjt_wire_layouts_table = PJTWireLayoutsTable(self, project_id, tables, Splash)
        self._pjt_wire_paths_table = PJTWirePathsTable(self, project_id, tables, Splash)
        self._pjt_bundle_paths_table = PJTBundlePathsTable(self, project_id, tables, Splash)
        self._pjt_cavities_table = PJTCavitiesTable(self, project_id, tables, Splash)
        self._pjt_terminals_table = PJTTerminalsTable(self, project_id, tables, Splash)
        self._pjt_seals_table = PJTSealsTable(self, project_id, tables, Splash)
        self._pjt_covers_table = PJTCoversTable(self, project_id, tables, Splash)
        self._pjt_boots_table = PJTBootsTable(self, project_id, tables, Splash)
        self._pjt_cpa_locks_table = PJTCPALocksTable(self, project_id, tables, Splash)
        self._pjt_tpa_locks_table = PJTTPALocksTable(self, project_id, tables, Splash)
        self._pjt_wire_markers_table = PJTWireMarkersTable(self, project_id, tables, Splash)
        self._pjt_wire_service_loops_table = PJTWireServiceLoopsTable(self, project_id, tables, Splash)
        self._pjt_notes_table = PJTNotesTable(self, project_id, tables, Splash)
        self._pjt_concentrics_table = PJTConcentricsTable(self, project_id, tables, Splash)
        self._pjt_concentric_layers_table = PJTConcentricLayersTable(self, project_id, tables, Splash)
        self._pjt_concentric_wires_table = PJTConcentricWiresTable(self, project_id, tables, Splash)
        self._pjt_transition_branches_table = PJTTransitionBranchesTable(self, project_id, tables, Splash)
        self._pjt_points_pegboard_table = PJTPointsPegboardTable(self, project_id, tables, Splash)
        self._pjt_pegboard_tables_table = PJTPegboardTablesTable(self, project_id, tables, Splash)
        self._pjt_pegboard_sections_table = PJTPegboardSectionsTable(self, project_id, tables, Splash)
        self._pjt_cables_table = PJTCablesTable(self, project_id, tables, Splash)
        self._pjt_cable_paths_table = PJTCablePathsTable(self, project_id, tables, Splash)
        self._pjt_cable_conductors_table = PJTCableConductorsTable(self, project_id, tables, Splash)
        self._pjt_project_plugins_table = PJTProjectPluginsTable(self, project_id, tables, Splash)
        self._pjt_electrical_symbols_table = PJTElectricalSymbolsTable(self, project_id, tables, Splash)
        self._pjt_electrical_symbol_pins_table = PJTElectricalSymbolPinsTable(self, project_id, tables, Splash)
        self._pjt_electrical_shapes_table = PJTElectricalShapesTable(self, project_id, tables, Splash)
        self._pjt_electrical_traces_table = PJTElectricalTracesTable(self, project_id, tables, Splash)
        self._pjt_electrical_trace_paths_table = PJTElectricalTracePathsTable(self, project_id, tables, Splash)

        for table in self._ordered_project_tables():
            table.load_cache()

        # Every housing gets its slots now, before anything builds a Point or an Angle
        # (pjt_housing.py docstring, "POOLED 3D STORAGE", section 5).
        self.slot_pools3d.allocate_all()
        self.slot_pools_pegboard.allocate_all()
        self.slot_pools_schematic.allocate_all()

    @_check_types.do
    def _ordered_project_tables(self) -> list[PJTTableBase]:
        """
        Return every project (``bytes`` id) table, in the order they are loaded.

        The intent is parents before the children that reference them, since a child's
        foreign key (e.g. a housing's ``position3d_id``) must point at a row that
        already exists. The list is hand picked and has a known gap (``pjt_bundles``
        references ``pjt_points3d`` but comes before it), so inserts that depend on the
        order use :meth:`_insert_safe_project_tables` instead.

        :returns: Every project table; entries are ``None`` before a project is loaded.
        :rtype: list[PJTTableBase]
        """

        return [
            self._pjt_bundles_table, self._pjt_bundle_layouts_table, self._pjt_circuits_table,
            self._pjt_points2d_table, self._pjt_points3d_table, self._pjt_housings_table,
            self._pjt_splices_table, self._pjt_transitions_table, self._pjt_wires_table,
            self._pjt_wire_layouts_table, self._pjt_wire_paths_table, self._pjt_bundle_paths_table,
            self._pjt_cavities_table, self._pjt_terminals_table, self._pjt_seals_table,
            self._pjt_covers_table, self._pjt_boots_table, self._pjt_cpa_locks_table,
            self._pjt_tpa_locks_table, self._pjt_wire_markers_table, self._pjt_wire_service_loops_table,
            self._pjt_notes_table, self._pjt_concentrics_table, self._pjt_concentric_layers_table,
            self._pjt_concentric_wires_table, self._pjt_transition_branches_table,
            self._pjt_points_pegboard_table, self._pjt_pegboard_tables_table,
            self._pjt_pegboard_sections_table, self._pjt_cables_table, self._pjt_cable_conductors_table,
            self._pjt_cable_paths_table, self._pjt_project_plugins_table, self._pjt_electrical_symbols_table,
            self._pjt_electrical_symbol_pins_table, self._pjt_electrical_traces_table,
            self._pjt_electrical_trace_paths_table, self._pjt_electrical_shapes_table,
        ]

    @_check_types.do
    def _insert_safe_project_tables(self) -> list[PJTTableBase]:
        """
        Return the project tables in true foreign-key dependency order.

        A table's rows can always be inserted before anything that references them: the
        order comes from :func:`_schema_dependency_order`, not from
        :meth:`_ordered_project_tables`'s hand-picked list.

        Computed once and cached on ``self``. This instance's own table set is fixed
        once a project is loaded, so there is nothing here that could change between
        flushes.

        :returns: Every project table, in parent-before-child order.
        :rtype: list[PJTTableBase]
        """

        if self._insert_order_cache is not None:
            return self._insert_order_cache

        by_name = {
            table.__table_name__: table for table in self._ordered_project_tables()
            if table is not None}
        order = _schema_dependency_order()

        ordered = [by_name[name] for name in order if name in by_name]

        # Anything this PJTTables holds that the schema scan somehow
        # missed still gets flushed, just appended rather than dropped.
        ordered_set = set(ordered)
        ordered.extend(table for table in by_name.values() if table not in ordered_set)

        self._insert_order_cache = ordered
        return ordered

    @property
    @_check_types.do
    def gesture_depth(self) -> int:
        """
        How many gestures are currently nested (0 = none open).

        :returns: The current gesture depth.
        :rtype: int
        """

        return self._gesture_depth

    @property
    @_check_types.do
    def gesture_serial(self) -> int:
        """
        How many gestures have been opened so far (a new one gets a new number).

        :returns: The serial of the most recently opened gesture.
        :rtype: int
        """

        return self._gesture_serial

    @_check_types.do
    def begin_gesture(self) -> None:
        """
        Open one gesture (a drag or rotate in progress).

        Writes made while any gesture is open are deferred into each table's cache
        instead of reaching the database (see :meth:`PJTTableBase.update`,
        :meth:`PJTTableBase.batch_update` and WRITE_DESIGN.md section 4.12). Nested
        calls just increment the depth; only the outermost :meth:`end_gesture` flushes.
        """

        with _table_data.BUFFER_LOCK:
            self._gesture_depth += 1

            if self._gesture_depth == 1:
                self._gesture_serial += 1

    @_check_types.do
    def end_gesture(self) -> None:
        """
        Close one gesture.

        The outermost call tells the write thread to write what the gesture held, and does not wait for it (a caller that has
        to wait calls ``writer.flush()``). With no write thread running, the calling thread writes it.

        :raises RuntimeError: Called with no gesture open.
        """

        with _table_data.BUFFER_LOCK:
            if self._gesture_depth == 0:
                raise RuntimeError('end_gesture() called with no gesture open')

            self._gesture_depth -= 1
            last = self._gesture_depth == 0

        if not last:
            return

        if self._writer.running:
            self._writer.resume()
        else:
            self._writer.write_now()

    @_check_types.do
    def gesture(self) -> "_GestureContext":
        """
        Return a ``with`` block that holds a gesture open.

        The gesture opens on entry and closes on exit, flushing on the outermost exit
        even if the block raises.

        :returns: The context manager.
        :rtype: :class:`_GestureContext`
        """

        return _GestureContext(self)

    @property
    @_check_types.do
    def pjt_bundles_table(self) -> PJTBundlesTable:
        """
        The placed bundles table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundlesTable`
        """

        return self._pjt_bundles_table

    @property
    @_check_types.do
    def pjt_bundle_layouts_table(self) -> PJTBundleLayoutsTable:
        """
        The bundle layouts table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_bundle_layout.PJTBundleLayoutsTable`
        """

        return self._pjt_bundle_layouts_table

    @property
    @_check_types.do
    def pjt_circuits_table(self) -> PJTCircuitsTable:
        """
        The circuits table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_circuit.PJTCircuitsTable`
        """

        return self._pjt_circuits_table

    @property
    @_check_types.do
    def pjt_points2d_table(self) -> PJTPoints2DTable:
        """
        The schematic points table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_point2d.PJTPoints2DTable`
        """

        return self._pjt_points2d_table

    @property
    @_check_types.do
    def pjt_points3d_table(self) -> PJTPoints3DTable:
        """
        The 3D points table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_point3d.PJTPoints3DTable`
        """

        return self._pjt_points3d_table

    @property
    @_check_types.do
    def pjt_housings_table(self) -> PJTHousingsTable:
        """
        The placed housings table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_housing.PJTHousingsTable`
        """

        return self._pjt_housings_table

    @property
    @_check_types.do
    def pjt_splices_table(self) -> PJTSplicesTable:
        """
        The placed splices table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_splice.PJTSplicesTable`
        """

        return self._pjt_splices_table

    @property
    @_check_types.do
    def pjt_transitions_table(self) -> PJTTransitionsTable:
        """
        The placed transitions table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_transition.PJTTransitionsTable`
        """

        return self._pjt_transitions_table

    @property
    @_check_types.do
    def pjt_wires_table(self) -> PJTWiresTable:
        """
        The placed wires table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_wire.PJTWiresTable`
        """

        return self._pjt_wires_table

    @property
    @_check_types.do
    def pjt_wire_layouts_table(self) -> PJTWireLayoutsTable:
        """
        The wire layouts table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayoutsTable`
        """

        return self._pjt_wire_layouts_table

    @property
    @_check_types.do
    def pjt_wire_paths_table(self) -> PJTWirePathsTable:
        """
        The wire routes table, one row per point per wire per view.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_wire_path.PJTWirePathsTable`
        """

        return self._pjt_wire_paths_table

    @property
    @_check_types.do
    def pjt_bundle_paths_table(self) -> PJTBundlePathsTable:
        """
        The bundle routes table, one row per interior waypoint per bundle per view.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_bundle_path.PJTBundlePathsTable`
        """

        return self._pjt_bundle_paths_table

    @property
    @_check_types.do
    def projects_table(self) -> ProjectsTable:
        """
        The table of projects. It exists before any project is loaded.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.project.ProjectsTable`
        """

        return self._projects_table

    @property
    @_check_types.do
    def pjt_cavities_table(self) -> PJTCavitiesTable:
        """
        The placed cavities table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavitiesTable`
        """

        return self._pjt_cavities_table

    @property
    @_check_types.do
    def pjt_terminals_table(self) -> PJTTerminalsTable:
        """
        The placed terminals table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminalsTable`
        """

        return self._pjt_terminals_table

    @property
    @_check_types.do
    def pjt_seals_table(self) -> PJTSealsTable:
        """
        The placed seals table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_seal.PJTSealsTable`
        """

        return self._pjt_seals_table

    @property
    @_check_types.do
    def pjt_covers_table(self) -> PJTCoversTable:
        """
        The placed covers table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_cover.PJTCoversTable`
        """

        return self._pjt_covers_table

    @property
    @_check_types.do
    def pjt_boots_table(self) -> PJTBootsTable:
        """
        The placed boots table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_boot.PJTBootsTable`
        """

        return self._pjt_boots_table

    @property
    @_check_types.do
    def pjt_cpa_locks_table(self) -> PJTCPALocksTable:
        """
        The placed CPA locks table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_cpa_lock.PJTCPALocksTable`
        """

        return self._pjt_cpa_locks_table

    @property
    @_check_types.do
    def pjt_tpa_locks_table(self) -> PJTTPALocksTable:
        """
        The placed TPA locks table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_tpa_lock.PJTTPALocksTable`
        """

        return self._pjt_tpa_locks_table

    @property
    @_check_types.do
    def pjt_wire_markers_table(self) -> PJTWireMarkersTable:
        """
        The placed wire markers table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_wire_marker.PJTWireMarkersTable`
        """

        return self._pjt_wire_markers_table

    @property
    @_check_types.do
    def pjt_wire_service_loops_table(self) -> PJTWireServiceLoopsTable:
        """
        The placed wire service loops table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_wire_service_loop.PJTWireServiceLoopsTable`
        """

        return self._pjt_wire_service_loops_table

    @property
    @_check_types.do
    def pjt_notes_table(self) -> PJTNotesTable:
        """
        The project notes table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_note.PJTNotesTable`
        """

        return self._pjt_notes_table

    @property
    @_check_types.do
    def pjt_electrical_symbols_table(self) -> PJTElectricalSymbolsTable:
        """
        The table of schematic symbols placed in the project.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_electrical_symbol.PJTElectricalSymbolsTable`
        """

        return self._pjt_electrical_symbols_table

    @property
    @_check_types.do
    def pjt_electrical_symbol_pins_table(self) -> PJTElectricalSymbolPinsTable:
        """
        The table of the pins of the placed schematic symbols.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_electrical_symbol_pin.PJTElectricalSymbolPinsTable`
        """

        return self._pjt_electrical_symbol_pins_table

    @property
    @_check_types.do
    def pjt_electrical_shapes_table(self) -> PJTElectricalShapesTable:
        """
        The table of the schematic boxes and lines.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_electrical_shape.PJTElectricalShapesTable`
        """

        return self._pjt_electrical_shapes_table

    @property
    @_check_types.do
    def pjt_electrical_traces_table(self) -> PJTElectricalTracesTable:
        """
        The table of the schematic traces.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_electrical_trace.PJTElectricalTracesTable`
        """

        return self._pjt_electrical_traces_table

    @property
    @_check_types.do
    def pjt_electrical_trace_paths_table(self) -> PJTElectricalTracePathsTable:
        """
        The table of the waypoints of the schematic traces.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_electrical_trace_path.PJTElectricalTracePathsTable`
        """

        return self._pjt_electrical_trace_paths_table

    @property
    @_check_types.do
    def pjt_concentrics_table(self) -> PJTConcentricsTable:
        """
        The concentric groups table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentricsTable`
        """

        return self._pjt_concentrics_table

    @property
    @_check_types.do
    def pjt_concentric_layers_table(self) -> PJTConcentricLayersTable:
        """
        The concentric layers table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_concentric_layer.PJTConcentricLayersTable`
        """

        return self._pjt_concentric_layers_table

    @property
    @_check_types.do
    def pjt_concentric_wires_table(self) -> PJTConcentricWiresTable:
        """
        The concentric layer wires table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_concentric_wire.PJTConcentricWiresTable`
        """

        return self._pjt_concentric_wires_table

    @property
    @_check_types.do
    def pjt_transition_branches_table(self) -> PJTTransitionBranchesTable:
        """
        The transition branches table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranchesTable`
        """

        return self._pjt_transition_branches_table

    @property
    @_check_types.do
    def pjt_points_pegboard_table(self) -> PJTPointsPegboardTable:
        """
        The peg-board points table.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_point_pegboard.PJTPointsPegboardTable`
        """

        return self._pjt_points_pegboard_table

    @property
    @_check_types.do
    def pjt_pegboard_tables_table(self) -> PJTPegboardTablesTable:
        """
        The table of the peg board's floating data tables.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_pegboard_table.PJTPegboardTablesTable`
        """

        return self._pjt_pegboard_tables_table

    @property
    @_check_types.do
    def pjt_pegboard_sections_table(self) -> PJTPegboardSectionsTable:
        """
        The table of the peg board's concentric cross-section widgets.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_pegboard_section.PJTPegboardSectionsTable`
        """

        return self._pjt_pegboard_sections_table

    @property
    @_check_types.do
    def pjt_cables_table(self) -> PJTCablesTable:
        """
        The placed cables table (shielded wires and multi-conductor wires).

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_cable.PJTCablesTable`
        """

        return self._pjt_cables_table

    @property
    @_check_types.do
    def pjt_cable_paths_table(self) -> PJTCablePathsTable:
        """
        The cable routes table, one row per interior waypoint per cable per view.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_cable_path.PJTCablePathsTable`
        """

        return self._pjt_cable_paths_table

    @property
    @_check_types.do
    def pjt_cable_conductors_table(self) -> PJTCableConductorsTable:
        """
        The table of the conductors (and shields) of the placed cables.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_cable_conductor.PJTCableConductorsTable`
        """

        return self._pjt_cable_conductors_table

    @property
    @_check_types.do
    def pjt_project_plugins_table(self) -> PJTProjectPluginsTable:
        """
        The table of the plugins the project lists.

        :returns: The table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_project_plugin.PJTProjectPluginsTable`
        """

        return self._pjt_project_plugins_table
