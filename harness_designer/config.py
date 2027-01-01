# © 2025-2026 Kevin G. Schlosser

"""
Persistent application configuration backed by SQLite tables.
"""

from typing import Any, TYPE_CHECKING
from collections.abc import Callable

import inspect
import binascii
import multiprocessing
import sqlite3
import weakref
import threading
import os

from . import utils as _utils
from . import check_types as _check_types


CONNECTOR_SQLITE = 0

_lock = threading.RLock()

# Settings changed and not saved yet: (table, key) -> (value, decode).
# Any thread adds to it; the database writer thread takes
# what is there and leaves it empty. _pending_lock guards it, so only
# one thread at a time is in it.
_pending: dict[tuple[str, str], tuple[str, bool]] = {}
_pending_lock = threading.Lock()

# held while saving, so that what was taken first is saved first
_saving = threading.Lock()

# set while nothing is waiting to be saved
_saved = threading.Event()
_saved.set()

# queues a call on the database writer thread (set_writer); None where settings
# are saved by the caller
_writer: Callable | None = None  # NOQA

# the settings database file; None for the in-memory one
_database_path: str | None = None


@_check_types.do
def set_writer(writer: Callable | None) -> None:  # NOQA
    """
    Choose who saves changed settings from now on.

    :param writer: Function that queues a call on the database writer thread
                   (``task_threads.write``). ``None`` has settings saved by
                   whoever changes them.
    :type writer: collections.abc.Callable | None
    """

    global _writer

    _writer = writer


@_check_types.do
def _save_row(con: sqlite3.Connection, name: str, key: str,
              value: str, decode: bool) -> None:

    """
    Update one setting, adding it where it is not there yet.

    The caller commits.

    :param con: Open connection to the settings database.
    :type con: sqlite3.Connection

    :param name: Table name.
    :type name: str

    :param key: Setting name.
    :type key: str

    :param value: Serialised value.
    :type value: str

    :param decode: Whether ``value`` is hex encoded and has to be decoded
                   when it is read.
    :type decode: bool
    """

    cur = con.cursor()
    cur.execute(f'UPDATE [{name}] SET value = ?, decode = ? '
                f'WHERE key = ?;', (value, int(decode), key))

    if cur.rowcount == 0:
        cur.execute(f'INSERT INTO [{name}] (key, value, decode) '
                    f'VALUES(?, ?, ?);', (key, value, int(decode)))

    cur.close()


@_check_types.do
def _save_pending() -> None:
    """
    Save all the settings that are waiting, leaving none.

    They are taken from ``_pending`` and written in one transaction
    on a connection of their own. The ``_saved`` event is set once
    nothing is waiting.
    """

    with _saving:
        with _pending_lock:
            items = list(_pending.items())
            _pending.clear()

        try:
            if items:
                con = sqlite3.connect(_database_path, timeout=10.0)

                try:
                    with con:
                        for (name, key), (value, decode) in items:
                            _save_row(con, name, key, value, decode)
                finally:
                    con.close()
        finally:
            with _pending_lock:
                if not _pending:
                    _saved.set()


@_check_types.do
def _queue_setting(con: sqlite3.Connection, name: str, key: str,
                   value: str, decode: bool) -> None:

    """
    Save a changed setting, on the writer thread where there is one.

    Without a writer (or with the in-memory database) the setting is written
    at once on ``con``. Otherwise it is added to ``_pending`` and the writer
    is asked to save it; if the writer is already stopping, the pending settings
    are saved here.

    :param con: Open connection used when the setting is written at once.
    :type con: sqlite3.Connection

    :param name: Table name.
    :type name: str

    :param key: Setting name.
    :type key: str

    :param value: Serialised value.
    :type value: str

    :param decode: Whether ``value`` is hex encoded.
    :type decode: bool
    """

    if _writer is None or _database_path is None:
        _saved.wait()

        with _lock:
            with con:
                _save_row(con, name, key, value, decode)

        return

    with _pending_lock:
        # the writer has been asked already if something is waiting
        ask = not _pending
        _pending[(name, key)] = (value, decode)
        _saved.clear()

    if ask:
        try:
            _writer(_save_pending)
        except RuntimeError:
            # the writer is stopping
            _save_pending()


DEBUG_CONFIG = False


@_check_types.do
def DEBUG(*args: tuple[Any]) -> None:
    """
    Print config debug output when :data:`DEBUG_CONFIG` is enabled.

    :param args: Values to print, joined with spaces.
    :type args: Any
    """

    if DEBUG_CONFIG:
        args = ' '.join(str(item) for item in args)
        print(args)


class _ConfigTable:
    """
    One settings table of the SQLite database.

    It mimics part of a dictionary, so the saved entries can be accessed
    with the attribute name as the key.

    Public attributes:

    * ``name``: The table name.
    """

    @_check_types.do
    def __init__(self, con: sqlite3.Connection, name: str):
        """
        Wrap a table of an open database.

        :param con: Open SQLite connection.
        :type con: sqlite3.Connection

        :param name: Table name.
        :type name: str
        """

        self._con = con
        self.name = name

    @_check_types.do
    def __contains__(self, item: str) -> bool:
        """
        Return whether a key exists in the table.

        :param item: Setting name.
        :type item: str

        :returns: ``True`` when the key exists.
        :rtype: bool
        """

        _saved.wait()

        with _lock:
            with self._con:
                cur = self._con.cursor()

                cur.execute(
                    f'SELECT id FROM [{self.name}] WHERE key = "{item}";')

                DEBUG('__contains__.SELECT:', self.name, item)

                if cur.fetchall():
                    cur.close()

                    return True

                cur.close()

            return False

    @_check_types.do
    def __getitem__(self, item: str) -> object:
        """
        Fetch and deserialise a stored value.

        Pending saves are waited for first. The stored text is evaluated
        back into a Python value; text that does not evaluate is returned
        as the string it is.

        :param item: Setting name.
        :type item: str

        :returns: Stored value.
        :rtype: 

        :raises IndexError: If the key is not in the table.
        """

        _saved.wait()

        with _lock:
            with self._con:
                cur = self._con.cursor()

                cur.execute(f'SELECT value, decode FROM [{self.name}] '
                            f'WHERE key = "{item}";')

                value, decode = cur.fetchall()[0]

                DEBUG('__getitem__.SELECT:', self.name, item, value)

                cur.close()

            if decode:
                value = binascii.unhexlify(value)
                value = value.decode('utf-8')

            try:
                return eval(value)

            except:  # NOQA
                return value

    @_check_types.do
    def __setitem__(self, key: str, value) -> None:
        """
        Insert or update a stored value.

        The value is saved as its ``str``. Text containing quote characters
        is hex encoded.

        :param key: Setting name.
        :type key: str

        :param value: Value to persist.
        :type value: 
        """

        value = str(value)

        if '"' in value or "'" in value:
            decode = True
            value = value.encode('utf-8')
            value = binascii.hexlify(value).decode('utf-8')
        else:
            decode = False

        DEBUG('__setitem__:', self.name, key, value, decode)

        _queue_setting(self._con, self.name, key, value, decode)

    @_check_types.do
    def __delitem__(self, key: str) -> None:
        """
        Delete a stored key from the table.

        :param key: Setting name.
        :type key: str
        """

        _saved.wait()

        with _lock:
            with self._con:
                cur = self._con.cursor()

                DEBUG('__delitem__.DELETE:', self.name, key)

                cur.execute(f'DELETE FROM [{self.name}] WHERE key = "{key}"')
                self._con.commit()
                cur.close()


class _ConfigDB:
    """
    The connection to the settings database.

    It hands out the table wrappers and creates tables on demand. Loaded values
    are not cached here, since settings are mostly read when the application
    starts and written when one changes and when the application exits.
    """

    @_check_types.do
    def __init__(self):
        """
        Set up the wrapper without opening the database.
        """

        self._con: sqlite3.Connection | None = None
        # the settings tables known to exist, so that naming one costs no query
        self._tables: set[str] = set()

    @_check_types.do
    def open(self) -> bool:
        """
        Open the configuration database file.

        In a PyCharm skeleton generator worker an empty in-memory database
        is used instead, so that the real file is neither created, read nor
        written.

        :returns: ``True`` when the database is new (or in memory) and so
                  needs every default written into it.
        :rtype: bool

        :raises RuntimeError: If the database is already open.
        """

        if self._con is not None:
            raise RuntimeError('The config database is already open')

        # PyCharm builds stubs for compiled modules by importing each one in a
        # worker process (see ``utils.SKELETON_WORKER_NAME``), and
        # ``Config.open()`` runs at import time. Use a throwaway in-memory
        # database there so the real config.db is neither created, read nor
        # written, and every assignment to a ``Config`` setting still has
        # somewhere to land. ``save_all`` is True because the database starts
        # empty.
        if multiprocessing.current_process().name == _utils.SKELETON_WORKER_NAME:

            self._con = sqlite3.connect(
                ':memory:', check_same_thread=False, cached_statements=0)

            return True

        path = os.path.join(_utils.get_appdata(), 'config.db')

        save_all = not os.path.exists(path)

        global _database_path
        _database_path = path

        # no statement cache: threads share this
        # connection (see the SQLite connector)
        self._con = sqlite3.connect(
            path, check_same_thread=False, cached_statements=0)

        return save_all

    @_check_types.do
    def __contains__(self, item: str) -> bool:
        """
        Return whether a table exists in the database.

        :param item: Table name.
        :type item: str

        :returns: ``True`` when the table exists.
        :rtype: bool
        """

        with _lock:
            with self._con:
                cur = self._con.cursor()

                cur.execute(
                    'SELECT [name] FROM sqlite_master WHERE type="table";')

                tables = [row[0] for row in cur.fetchall()]
                cur.close()

            ret = item in tables

            DEBUG('__contains__.table.SELECT:', item, ret)

            return ret

    @_check_types.do
    def __setitem__(self, key: str, value) -> None:
        """
        Create the table ``key`` if it does not exist.

        :param key: Table name.
        :type key: str

        :param value: Ignored.
        :type value: 
        """

        with _lock:
            if key not in self:
                with self._con:
                    cur = self._con.cursor()

                    DEBUG('__getitem__.table.CREATE:', key)

                    cur.execute(f'CREATE TABLE [{key}]('
                                'id INTEGER PRIMARY KEY AUTOINCREMENT, '
                                'key TEXT UNIQUE NOT NULL, '
                                'value TEXT NOT NULL, '
                                'decode INT NOT NULL'
                                ');')

                    self._con.commit()
                    cur.close()

    @_check_types.do
    def __getitem__(self, item: str) -> "_ConfigTable":
        """
        Return a table wrapper, creating the table on demand.

        :param item: Table name.
        :type item: str

        :returns: Wrapper for the requested table.
        :rtype: :class:`_ConfigTable`
        """

        if item in self._tables:
            return _ConfigTable(self._con, item)

        with _lock:
            if item not in self:
                with self._con:
                    cur = self._con.cursor()

                    DEBUG('__getitem__.table.CREATE:', item)

                    cur.execute(f'CREATE TABLE [{item}]('
                                'id INTEGER PRIMARY KEY AUTOINCREMENT, '
                                'key TEXT UNIQUE NOT NULL, '
                                'value TEXT NOT NULL, '
                                'decode INT NOT NULL'
                                ');')

                    self._con.commit()
                    cur.close()

            self._tables.add(item)

            return _ConfigTable(self._con, item)

    @_check_types.do
    def close(self) -> None:
        """
        Close the database connection, after any pending saves are done.
        """

        _saved.wait()

        with _lock:
            self._con.close()


class ConfigDB(type):
    """
    Metaclass that makes a class's attributes persistent settings.

    Each class using it owns a database table named after its ``__qualname__``
    (without ``Config.``). Assigning a public attribute stores the value at
    once, and an attribute the class does not define is looked up in its table.
    Classes whose qualified name has a section starting with an underscore are
    not persisted, see :attr:`__persisted__`.

    Class attributes:

    * ``__db__``: The shared :class:`_ConfigDB`.
    * ``__classes__``: Every class created with this metaclass.
    * ``__callbacks__``: Per class, the change callbacks of each setting.
    """

    __db__ = _ConfigDB()
    __classes__ = []
    __callbacks__ = {}

    @_check_types.do
    def __init__(cls, name: str, bases: tuple[type, ...], dct: dict):
        """
        Register a configuration class with the metaclass.

        :param name: Class name.
        :type name: str

        :param bases: Base classes.
        :type bases: tuple[type, ...]

        :param dct: Class namespace.
        :type dct: dict
        """

        super().__init__(name, bases, dct)
        ConfigDB.__classes__.append(cls)
        ConfigDB.__callbacks__[cls] = {}

    @_check_types.do
    def bind(cls, callback: Callable, setting_name: str) -> None:
        """
        Register a method to be called when a setting changes.

        Only a weak reference to the method is meant to be kept. It is called
        with the configuration class and the setting name.

        :param callback: Bound method to notify.
        :type callback: collections.abc.Callable

        :param setting_name: Setting to observe.
        :type setting_name: str
        """

        if setting_name not in ConfigDB.__callbacks__[cls]:
            ConfigDB.__callbacks__[cls][setting_name] = []

        for ref in ConfigDB.__callbacks__[cls][setting_name][:]:
            cb = ref()
            if cb is None:
                ConfigDB.__callbacks__[cls][setting_name].remove(ref)
            elif callback == cb:
                break
        else:
            ref = weakref.WeakMethod(callback, cls._remove_ref)
            ConfigDB.__callbacks__[cls][setting_name].append(ref)

    @_check_types.do
    def unbind(cls, callback: Callable, setting_name: str) -> None:
        """
        Remove a callback registered with :meth:`bind`.

        Does nothing when the callback is not registered.

        :param callback: Bound method to stop notifying.
        :type callback: collections.abc.Callable

        :param setting_name: Setting it was bound to.
        :type setting_name: str
        """

        for ref in ConfigDB.__callbacks__[cls].get(setting_name, [])[:]:
            if ref() == callback:
                ConfigDB.__callbacks__[cls][setting_name].remove(ref)

    @_check_types.do
    def _remove_ref(cls, ref: weakref.ReferenceType) -> None:
        """
        Remove a dead callback weak reference.

        :param ref: Weak reference to remove.
        :type ref: weakref.ReferenceType
        """

        for refs in ConfigDB.__callbacks__[cls].values():
            if ref in refs:
                refs.remove(ref)
                return

    @_check_types.do
    def _load(cls, save_all: bool) -> None:
        """
        Load the persisted values onto the configuration class.

        Does nothing for a class that is not persisted.

        :param save_all: Write the class defaults for settings that have no
                         stored value, creating the table first
                         (a new database).
        :type save_all: bool
        """

        if not cls.__persisted__:
            return

        for key in dir(cls):
            if key.startswith('_'):
                continue

            if save_all and cls.__table_name__ not in ConfigDB.__db__:
                ConfigDB.__db__[cls.__table_name__] = None

            if cls.__table_name__ in ConfigDB.__db__:
                if key in cls.__table__:
                    type.__setattr__(cls, key, cls.__table__[key])

                elif save_all:
                    value = getattr(cls, key)
                    if (
                        type(value) is not ConfigDB and
                        not inspect.isclass(value)
                    ):
                        cls.__table__[key] = value

    @_check_types.do
    def _save(cls) -> None:
        """
        Write every public, non-callable attribute of the class to its table.

        Does nothing for a class that is not persisted.
        """

        if not cls.__persisted__:
            return

        for key in dir(cls):
            if key.startswith('_'):
                continue

            value = getattr(cls, key)

            if callable(value):
                continue

            cls.__table__[key] = value

            DEBUG('_save:', cls.__name__,
                  cls.__table_name__, key, repr(value), '\n\n')

    @_check_types.do
    def _process_change(cls, setting_name: str) -> None:
        """
        Notify the callbacks bound to a setting, dropping dead ones.

        :param setting_name: Setting that changed.
        :type setting_name: str
        """

        if setting_name in ConfigDB.__callbacks__[cls]:
            for ref in ConfigDB.__callbacks__[cls][setting_name][:]:
                cb = ref()
                if cb is None:
                    ConfigDB.__callbacks__[cls][setting_name].remove(ref)
                else:
                    cb(cls, setting_name)

    @property
    @_check_types.do
    def __table_name__(cls) -> str:
        """
        Return the database table name of this configuration class.

        It is built from ``__qualname__``, the full nesting path, so that
        nested classes with the same short name do not collide.

        :returns: ``__qualname__`` without ``Config.``.
        :rtype: str
        """

        name = cls.__qualname__
        name = name.replace('Config.', '')

        return name

    @property
    @_check_types.do
    def __table__(cls) -> "_ConfigTable":
        """
        Return the table wrapper of this configuration class.

        :returns: Backing table, created if it does not exist.
        :rtype: :class:`_ConfigTable`
        """

        return ConfigDB.__db__[cls.__table_name__]

    @property
    @_check_types.do
    def __persisted__(cls) -> bool:
        """
        Return whether this configuration class is stored in the database.

        The ``__qualname__`` is split on the periods and every section of
        it is checked. If any section starts with an underscore (the placeholder
        base classes that only exist for type inference, and anything nested
        inside one) the whole class is skipped everywhere: no table and no rows
        are made for it.

        :returns: ``False`` when any section of the qualified name
                  starts with an underscore.
        :rtype: bool
        """

        for section in cls.__qualname__.split('.'):
            if section.startswith('_'):
                return False

        return True

    @_check_types.do
    def __getitem__(cls, item: str) -> object:
        """
        Return a setting by name, as ``Config['name']``.

        This is how a section can be reached from a list of names
        (``Config['editor_3d']['floor']``).

        :param item: Setting or section name.
        :type item: str

        :returns: The attribute value.
        :rtype: 

        :raises AttributeError: If the attribute is not defined anywhere.
        """

        DEBUG('__getitem__:', cls.__table_name__, cls.__name__, item)

        value = getattr(cls, item)

        return value

    @_check_types.do
    def __getattribute__(cls, item: str) -> object:
        """
        Fetch an attribute, falling back to the stored values.

        Names starting with an underscore are looked up normally and never
        in the database.

        :param item: Attribute name.
        :type item: str

        :returns: Attribute value.
        :rtype: 

        :raises AttributeError: If neither the class nor its table has the name.
        """

        if item.startswith('_'):
            return type.__getattribute__(cls, item)

        try:
            value = type.__getattribute__(cls, item)

            DEBUG('type.__getattribute__:', cls.__table_name__,
                  cls.__name__, item, repr(value), '\n')

            return value

        except AttributeError:
            pass

        if cls.__persisted__ and item in cls.__table__:
            value = cls.__table__[item]

            DEBUG('__getattribute__:', cls.__table_name__,
                  cls.__name__, item, repr(value), '\n')

            return value

        raise AttributeError(item)

    @_check_types.do
    def __setitem__(cls, key: str, value) -> None:
        """
        Assign a setting by name, as ``Config['name'] = value``.

        :param key: Setting name.
        :type key: str

        :param value: Value to store.
        :type value: 
        """

        DEBUG('__setitem__:', cls.__table_name__,
              cls.__name__, key, repr(value))

        setattr(cls, key, value)

    @_check_types.do
    def __setattr__(cls, key: str, value) -> None:
        """
        Assign a configuration attribute and store it.

        A name starting with an underscore is only set on the class. Any other
        is also written to the table (if the class is persisted) and the
        callbacks bound to it are notified.

        :param key: Attribute name.
        :type key: str

        :param value: Value to store.
        :type value: 
        """

        if key.startswith('_'):
            type.__setattr__(cls, key, value)

        else:
            DEBUG('__setattr__:', cls.__table_name__,
                  cls.__name__, key, repr(value), '\n')

            type.__setattr__(cls, key, value)

            if cls.__persisted__:
                cls.__table__[key] = value

            cls._process_change(key)

    @_check_types.do
    def __delitem__(cls, key: str) -> None:
        """
        Delete a setting by name.

        :param key: Setting name.
        :type key: str
        """

        delattr(cls, key)

    @_check_types.do
    def __delattr__(cls, item: str) -> None:
        """
        Delete a configuration attribute and its stored value.

        :param item: Attribute name.
        :type item: str
        """

        if cls.__persisted__ and item in cls.__table__:
            del cls.__table__[item]

        type.__delattr__(cls, item)

    @staticmethod
    @_check_types.do
    def open() -> None:
        """
        Open the settings database and load every registered class.
        """

        save_all = ConfigDB.__db__.open()  # NOQA

        for cls in ConfigDB.__classes__:
            cls._load(save_all)

    @staticmethod
    @_check_types.do
    def close() -> None:
        """
        Save every registered configuration class and close the database.
        """

        for cls in ConfigDB.__classes__:
            cls._save()

        ConfigDB.__db__.close()


MOUSE_NONE = 0x00000000
MOUSE_LEFT = 0x00000001
MOUSE_MIDDLE = 0x00000002
MOUSE_RIGHT = 0x00000004
MOUSE_AUX1 = 0x00000008
MOUSE_AUX2 = 0x00000010
MOUSE_WHEEL = 0x00000020

MOUSE_REVERSE_X_AXIS = 0x80000000
MOUSE_REVERSE_Y_AXIS = 0x40000000
MOUSE_REVERSE_WHEEL_AXIS = 0x20000000
MOUSE_SWAP_AXIS = 0x10000000


class _ConfigEditorBase(metaclass=ConfigDB):
    """
    Everything the editor settings classes have in common.

    These are placeholders. They are only here so type inference knows what each
    setting is (and which sections and sub-sections every editor has); every
    editor class below overrides them with its own values, and its sections and
    sub-sections build on the ones in here. Nothing in this class is persisted.

    Attributes:

    * ``background_color``: RGBA background colour of the view.
    * ``selected_color``: RGBA colour of the selection highlight.
    """

    background_color: list[float] = [0.0, 0.0, 0.0, 0.0]
    selected_color: list[float] = [0.0, 0.0, 0.0, 0.0]

    class lighting(metaclass=ConfigDB):
        """
        Placeholder for the lighting settings every editor has.

        Attributes:

        * ``position``: Light position.
        * ``ambient``: RGBA ambient colour.
        * ``diffuse``: RGBA diffuse colour.
        * ``specular``: RGBA specular colour.
        """

        position: list[float] = [0.0, 0.0, 0.0]
        ambient: list[float] = [0.0, 0.0, 0.0, 0.0]
        diffuse: list[float] = [0.0, 0.0, 0.0, 0.0]
        specular: list[float] = [0.0, 0.0, 0.0, 0.0]

    class renderer(metaclass=ConfigDB):
        """
        Placeholder for the renderer settings every editor has.

        Each ``smooth_*`` flag turns smooth shading on for one type of object.
        """

        smooth_housings: bool = False
        smooth_wires: bool = False
        smooth_terminals: bool = False
        smooth_notes: bool = False
        smooth_transitions: bool = False
        smooth_splices: bool = False
        smooth_wire_markers: bool = False

    class drag_handler(metaclass=ConfigDB):
        """
        Placeholder for the drag handler settings every editor has.

        Attributes:

        * ``mode``: Drag handler mode.
        """

        mode: str = ''

    class rotation_handler(metaclass=ConfigDB):
        """
        Placeholder for the rotation handler settings every editor has.

        Attributes:

        * ``diameter_scale``: Ring diameter as a multiple of the object's size.
        * ``tube_diameter_scale``: Ring tube diameter as a fraction of the ring's.
        * ``y_color``: RGBA colour of the Y axis ring.
        * ``outer_ring_color``: RGBA colour of the outer protractor ring.
        """

        diameter_scale: float = 0.0
        tube_diameter_scale: float = 0.00
        y_color: list[float] = [0.0, 0.0, 0.0, 0.0]
        outer_ring_color: list[float] = [0.0, 0.0, 0.0, 0.0]

    class virtual_canvas(metaclass=ConfigDB):
        """
        Placeholder for the virtual canvas size every editor has.

        Attributes:

        * ``width``: Width in pixels.
        * ``height``: Height in pixels.
        """

        width: int = 0
        height: int = 0

    class floor(metaclass=ConfigDB):
        """
        Placeholder for the floor settings every editor has.

        Attributes:

        * ``enable``: Whether there is a floor.
        * ``ground_height``: Height of the floor.
        * ``enable_floor_lock``: Keep things from going below the floor.
        """

        enable: bool = False
        ground_height: float = 0.0
        enable_floor_lock: bool = False

        class reflections:
            """
            Placeholder for the floor reflection settings.

            Attributes:

            * ``enable``: Whether the floor reflects.
            * ``strength``: Reflection strength.
            """

            enable: bool = False
            strength: float = 0.0

    class keyboard_settings(metaclass=ConfigDB):
        """
        Placeholder for the held key movement speed settings.

        Attributes:

        * ``max_speed_factor``: Upper limit of the speed factor.
        * ``speed_factor_increment``: Amount the factor grows by each tick.
        * ``start_speed_factor``: Factor a key press starts at.
        """

        # Scaled down 2.5x from the old 10.0/0.1/1.0 to match
        # key_handler.KeyHandler._key_loop's own tick interval going
        # from 0.05s (20Hz) to 0.02s (50Hz) -- same overall start/
        # max speed and time-to-reach-max-speed as before, just spread
        # across more, smaller per-tick steps so held-key camera
        # movement (dolly/zoom/rotate/pan-tilt/truck-pedestal/walk --
        # all share this one loop) reads as smooth motion instead of
        # visibly-discrete jumps.
        max_speed_factor: float = 0.0
        speed_factor_increment: float = 0.0
        start_speed_factor: float = 0.0

    class input(metaclass=ConfigDB):
        """
        Placeholder for the mouse and keyboard bindings every editor has.

        Each sub-section binds one camera movement. ``mouse`` holds
        the ``MOUSE_*`` bit flags of the button or wheel that drives it, the
        ``*_key`` entries are key codes, and ``None`` means unused.
        """

        # Repeated turns of the mouse wheel move the camera further: each notch that follows quickly on the last one, the same
        # way, is this many percent bigger than the one before it. 0 turns the speed up off. Stored for each editor on its own.
        wheel_speed_up: float = 25.0
        # How long the wheel has to rest, in milliseconds, before the next notch is a plain step again.
        wheel_reset_time: int = 150

        class rotate:
            """
            Placeholder for the camera rotation bindings.
            """

            mouse: int | None = MOUSE_NONE
            up_key: int | None = None
            down_key: int | None = None
            left_key: int | None = None
            right_key: int | None = None
            sensitivity: float = 0.0

        class pan_tilt:
            """
            Placeholder for the camera pan and tilt bindings.
            """

            mouse: int | None = MOUSE_NONE
            up_key: int | None = None
            down_key: int | None = None
            left_key: int | None = None
            right_key: int | None = None
            sensitivity: float = 0.0

        class truck_pedestal:
            """
            Placeholder for the camera truck and pedestal bindings.
            """

            mouse: int | None = MOUSE_NONE
            up_key: int | None = None
            down_key: int | None = None
            left_key: int | None = None
            right_key: int | None = None
            sensitivity: float = 0.0
            speed: float = 0.0

        class walk:
            """
            Placeholder for the camera walk bindings.
            """

            mouse: int | None = MOUSE_NONE
            forward_key: int | None = None
            backward_key: int | None = None
            left_key: int | None = None
            right_key: int | None = None
            sensitivity: float = 0.0
            speed: float = 0.0

        class dolly:
            """
            Placeholder for the camera dolly bindings.
            """

            mouse: int | None = MOUSE_NONE
            in_key: int | None = None
            out_key: int | None = None
            sensitivity: float = 0.0

        class zoom:
            """
            Placeholder for the camera zoom bindings.
            """

            mouse: int | None = MOUSE_NONE
            in_key: int | None = None
            out_key: int | None = None
            sensitivity: float = 0.0

        class reset:
            """
            Placeholder for the camera reset binding.
            """

            key: int | None = None
            mouse: int | None = MOUSE_NONE


class Config(metaclass=ConfigDB):
    """
    Root container for the persisted application settings.

    Settings are nested classes, so they are read and written as, for example,
    ``Config.logging.save_path``. Writing one changes the user's stored settings
    at once (see :class:`ConfigDB`).
    """

    class ray_trace(metaclass=ConfigDB):
        """
        Ray tracing renderer defaults and quality presets.

        Attributes:

        * ``enable_reflections``: Render reflections.
        * ``enable_depth_of_field``: Render depth of field.
        * ``match_viewport``: Use the 3D editor's background colour and floor
                              instead of the background settings here.
        * ``samples``: Passes per pixel, averaged to anti-alias.
        * ``resolutions``: Selectable output sizes, each with ``label``,
                           ``width`` and ``height``.
        * ``default_resolution``: Label of the resolution selected by default.
        """

        enable_reflections = True
        enable_depth_of_field = True

        # Render the 3D editor's own background colour and floor instead of
        # the background settings below
        # (which then apply to nothing but reflections' fallback).
        match_viewport = True

        # Passes per pixel. Each looks through a different point inside the
        # pixel and the passes are averaged, which anti-aliases edges and evens
        # out the floor; 1 is a single pass at the pixel centre.
        samples = 4
        resolutions = [
            {'label': '640x360 (360p LD) (16:9)', 'width': 640, 'height': 360},
            {'label': '480x360 (360p LD) (4:3)', 'width': 480, 'height': 360},
            {'label': '720x480 (480p SD) (16:9)', 'width': 720, 'height': 480},
            {'label': '640x480 (480p SD) (4:3)', 'width': 640, 'height': 480},
            {'label': '1280x544 (UW 720p HD) (21:9)', 'width': 1280, 'height': 544},
            {'label': '1280x720 (720p HD) (16:9)', 'width': 1280, 'height': 720},
            {'label': '960x720 (720p HD) (4:3)', 'width': 960, 'height': 720},
            {'label': '1920x816 (UW 1080p) (FHD 21:9)', 'width': 1920, 'height': 816},
            {'label': '1920x1080 (1080p) (FHD 16:9)', 'width': 1920, 'height': 1080},
            {'label': '1440x1080 (1080i) (FHD  4:3)', 'width': 1440, 'height': 1080},
            {'label': '2048x870 (UW 2K) (21:9)', 'width': 2048, 'height': 870},
            {'label': '2048x1152 (2K) (16:9)', 'width': 2048, 'height': 1152},
            {'label': '1536x1152 (2K) (4:3)', 'width': 1536, 'height': 1152},
            {'label': '2880x1226 (UW 3K UHD) (21:9)', 'width': 2880, 'height': 1226},
            {'label': '2880x1620 (3K UHD) (16:9)', 'width': 2880, 'height': 1620},
            {'label': '2160x1620 (3K UHD) (4:3)', 'width': 2160, 'height': 1620},
            {'label': '3072x1306 (UW 3K) (21:9)', 'width': 3072, 'height': 1306},
            {'label': '3072x1728 (3K) (16:9)', 'width': 3072, 'height': 1728},
            {'label': '2304x1728 (3K) (4:3)', 'width': 2304, 'height': 1728},
            {'label': '3840x1634 (UW 4K UHD) (21:9)', 'width': 3840, 'height': 1634},
            {'label': '3840x2160 (4K UHD) (16:9)', 'width': 3840, 'height': 2160},
            {'label': '2880x2160 (4K UHD) (4:3)', 'width': 2880, 'height': 2160},
            {'label': '4096x1742 (UW 4K) (21:9)', 'width': 4096, 'height': 1742},
            {'label': '4096x2304 (4K) (16:9)', 'width': 4096, 'height': 2304},
            {'label': '3072x2304 (4K) (4:3)', 'width': 3072, 'height': 2304},
            {'label': '5120x2178 (UW 5K) (21:9)', 'width': 5120, 'height': 2178},
            {'label': '5120x2880 (5K) (16:9)', 'width': 5120, 'height': 2880},
            {'label': '3840x2880 (5K) (4:3)', 'width': 3840, 'height': 2880},
            {'label': '6144x2614 (UW 6K) (21:9)', 'width': 6144, 'height': 2614},
            {'label': '6144x3456 (6K) (16:9)', 'width': 6144, 'height': 3456},
            {'label': '4608x3456 (6K) (4:3)', 'width': 4608, 'height': 3456},
            {'label': '7680x3268 (UW 8K UHD) (21:9)', 'width': 7680, 'height': 3268},
            {'label': '7680x4320 (8K UHD) (16:9)', 'width': 7680, 'height': 4320},
            {'label': '5760x3456 (8K UHD) (4:3)', 'width': 5760, 'height': 3456},
            {'label': '8192x3486 (UW 8K) (21:9)', 'width': 8192, 'height': 3486},
            {'label': '8192x4608 (8K) (16:9)', 'width': 8192, 'height': 4608},
            {'label': '6144x4608 (8K) (4:3)', 'width': 6144, 'height': 4608},
            {'label': '15360x6480 (UW 16K) (21:9)', 'width': 15360, 'height': 6480},
            {'label': '15360x8640 (16K) (16:9)', 'width': 15360, 'height': 8640},
            {'label': '32768x13824 (UW 32K) (21:9)', 'width': 32768, 'height': 13824},
            {'label': '30720x17280 (32K) (16:9)', 'width': 30720, 'height': 17280}
        ]

        default_resolution = '7680x3268 (UW 8K UHD) (21:9)'

        class background:
            """
            Background colour and gradient settings for ray tracing.

            Attributes:

            * ``color1``: First RGB colour.
            * ``color2``: Second RGB colour.
            * ``enable_gradient``: Blend the two colours as a gradient.
            """

            color1 = [0.18, 0.20, 0.22]
            color2 = [0.18, 0.20, 0.22]

            enable_gradient = True

        class environment_map(metaclass=ConfigDB):
            """
            Environment map settings for ray tracing.

            Attributes:

            * ``enable``: Use an environment map.
            * ``generate``: Generate the map.
            * ``path``: Path of a map file.
            """

            enable = True
            generate = True
            path = ''

        class shadows(metaclass=ConfigDB):
            """
            Shadow settings for ray tracing.

            Attributes:

            * ``enable``: Render shadows.
            * ``softness``: Shadow softness.
            """

            enable = True
            softness = 1.0

        class ambient_occlusion(metaclass=ConfigDB):
            """
            Ambient occlusion settings for ray tracing.

            Attributes:

            * ``enable``: Render ambient occlusion.
            * ``samples``: Number of samples.
            * ``radius``: Occlusion radius.
            """

            enable = False
            samples = 8.0
            radius = 0.5

        class lighting(metaclass=ConfigDB):
            """
            Light source defaults for ray tracing.

            Attributes:

            * ``ambient_intensity``: Strength of the ambient light.
            * ``camera_light``: Add a white light at the camera, in addition to
                                ``lights``.
            * ``lights``: Light dicts with ``position``,
                          ``intensity`` and ``color``.
            """

            ambient_intensity = 0.2

            # A white light at the camera, in addition to ``lights``.
            # The default light below sits at the origin, which is usually
            # inside or under the model and leaves everything dark.
            camera_light = True
            lights = [{'position': [0.0, 0.0, 0.0],
                       'intensity': 1.0,
                       'color': [1.0, 1.0, 1.0]}]

    class editor_schematic(_ConfigEditorBase):
        """
        Settings of the 2D schematic editor.

        Attributes:

        * ``background_color``: RGBA background colour of the view.
        * ``selected_color``: RGBA colour of the selection highlight.
        * ``wire_hover_info``: Show a popup with a wire's details when the
                               pointer rests on it and nothing is selected.
        """

        # Selection highlight material color -- mirrors
        # Config.editor_3d.selected_color's role exactly.
        background_color = [0.60, 0.60, 0.60, 1.0]
        selected_color = [0.2, 0.6, 0.2, 0.25]

        wire_hover_info = True

        class lighting(_ConfigEditorBase.lighting):
            """
            Lighting of the schematic view.

            See :class:`_ConfigEditorBase.lighting` for the settings.
            """

            position = [100.0, 100.0, 100.0]
            ambient = [0.6, 0.6, 0.6, 1.0]
            diffuse = [0.8, 0.8, 0.8, 1.0]
            specular = [1.0, 1.0, 1.0, 1.0]

        class renderer(_ConfigEditorBase.renderer):
            """
            Which object types are smooth shaded in the schematic view.
            """

            smooth_housings = False
            smooth_wires = True
            smooth_terminals = False
            smooth_notes = False
            smooth_transitions = True
            smooth_splices = True
            smooth_wire_markers = True

        class layout(metaclass=ConfigDB):
            """
            Orthogonal auto-router geometry, in mm.

            Used by ``wire_routing.routing`` / ``reroute`` and
            ``objects_schematic.auto_arrange``.

            Attributes:

            * ``housing_spacing``: Clearance between a routed path and a
                                   housing's footprint.
            * ``routing_grid``: Grid pitch used when jogging around obstacles.
            * ``wire_spacing``: Minimum gap between two parallel wires.
            * ``terminal_stub_length``: Minimum straight run of a wire out of
                                        a terminal before its first bend.
            """

            # Clearance kept between a routed path and a housing's own
            # footprint (also the routing grid's search margin beyond
            # the two endpoints being routed).
            housing_spacing = 10.0

            # Grid pitch A* samples at when jogging around obstacles.
            routing_grid = 5.0

            # Minimum gap kept between two wires running parallel to
            # each other -- wires may cross (a perpendicular crossing is
            # always fine), but never run the same lane closer than this.
            wire_spacing = 3.0

            # Minimum straight run a wire must make, in its terminal's
            # own wire-stub-cylinder direction, before its first bend --
            # keeps a wire clear of neighboring terminals' own wire
            # attachment points instead of turning immediately off the
            # terminal. Only applies to a terminal-attached end (a
            # splice has no fixed exit direction of its own).
            terminal_stub_length = 2.0

        class drag_handler(_ConfigEditorBase.drag_handler):
            """
            Drag handler settings of the schematic view.
            """

            mode = ''

        class rotation_handler(_ConfigEditorBase.rotation_handler):
            """
            Rotation ring settings of the schematic view.

            Attributes:

            * ``diameter_scale``: Ring diameter as a multiple of the object's
                                  AABB space diagonal.
            * ``tube_diameter_scale``: Ring tube diameter as a fraction
                                       of the ring's.
            * ``y_color``: RGBA ring colour.
            * ``outer_ring_color``: RGBA colour of the outer protractor.
            * ``ring_height``: Height above the flat plane the ring is drawn at.
            * ``snap_angle``: Rotation increment in degrees; always applied here.
            """

            # Ring diameter as a multiple of the object's AABB space diagonal
            # (the largest distance between two corners of the bounding box).
            # Needs enough headroom above the protractor gizmo's own inner
            # margin (rotation_ring.RotationRing._INNER_ID_MARGIN) to leave
            # real room for the inner protractor's tick labels, which sit
            # just inside its ID, between the object and the band itself.
            diameter_scale = 1.5

            # Ring tube diameter as a fraction of the ring diameter
            tube_diameter_scale = 0.01

            # Ring color as scalar RGBA (0.0 - 1.0)
            y_color = [0.135, 0.684, 0.135, 0.8]

            # Outer (world-fixed, click-to-snap) protractor color -- kept
            # neutral, deliberately not matching any axis's own ring color
            # (the inner protractor uses that instead), since this ring
            # isn't tied to a specific axis's identity.
            outer_ring_color = [0.75, 0.75, 0.75, 0.8]

            # How far above the flat (y = 0) schematic plane the ring's
            # own geometry is drawn, world units -- everything else in
            # this view (housing rectangle, cavity/terminal labels) sits
            # at/near y = 0, so an un-lifted ring would draw coplanar
            # with them and depth-fight/blend into the scene instead of
            # reading as an overlay on top of it. Only the ring's drawn
            # position is lifted (rotation_handlers.editor_schematic.
            # generic.Rings2D's own ring-center Point, a one-time copy of
            # this object's real position2d) -- the object being rotated
            # itself never moves.
            ring_height = 50.0

            # Schematic housings are locked to cardinal orientations --
            # a rotated housing's cavity/terminal stack and corner-label
            # layout are only ever designed for 0/90/180/270 (see the
            # Rotate2DMenu context-menu actions and Angle2DControl, which
            # already round to this same increment). Unlike
            # Config.editor_3d.rotation_handler's identically-named
            # snap_angle (an optional, user-toggleable drag aid, gated by
            # its own snap_enable), this one is not optional -- there is
            # no snap_enable here, and rotation_handlers.editor_schematic.
            # generic.Rings2D.apply_drag_angle always rounds to the
            # nearest multiple of this value, for both the free-drag
            # inner ring and the click-a-tick outer ring alike.
            snap_angle = 90.0

        class virtual_canvas(_ConfigEditorBase.virtual_canvas):
            """
            Virtual canvas size of the schematic view, in pixels.
            """

            width = 1920
            height = 1080

        class floor(_ConfigEditorBase.floor):
            """
            Floor and grid dot settings of the schematic view.

            Attributes:

            * ``enable``: Whether there is a floor.
            * ``ground_height``: Height of the floor.
            * ``enable_floor_lock``: Keep things from going below the floor.
            * ``snap``: Snap to the grid.
            * ``target_dot_pixel_spacing``: Wanted screen spacing of
                                            the grid dots.
            * ``dot_color``: RGBA colour of the grid dots.
            * ``manual_snap_spacing``: Fixed snap spacing, ``None`` for none.
            """

            enable = True
            ground_height = 0.0
            enable_floor_lock = True

            snap = False

            target_dot_pixel_spacing = 40.0
            dot_color = [0.25, 0.25, 0.25, 1.0]

            manual_snap_spacing = None

            class reflections(_ConfigEditorBase.floor.reflections):
                """
                Floor reflection settings of the schematic view.
                """

                enable = False
                strength = 50.0

        class keyboard_settings(_ConfigEditorBase.keyboard_settings):
            """
            Held key movement speed settings of the schematic view.
            """

            # Scaled down 2.5x from the old 10.0/0.1/1.0 to match
            # key_handler.KeyHandler._key_loop's own tick interval going
            # from 0.05s (20Hz) to 0.02s (50Hz) -- same overall start/
            # max speed and time-to-reach-max-speed as before, just spread
            # across more, smaller per-tick steps so held-key camera
            # movement (dolly/zoom/rotate/pan-tilt/truck-pedestal/walk --
            # all share this one loop) reads as smooth motion instead of
            # visibly-discrete jumps.
            max_speed_factor = 4.0
            speed_factor_increment = 0.04
            start_speed_factor = 0.4

        class input(_ConfigEditorBase.input):
            """
            Mouse and keyboard bindings of the schematic view.
            """

            class rotate(_ConfigEditorBase.input.rotate):
                """
                Camera rotation bindings; unused in this view.
                """

                mouse = None
                up_key = None
                down_key = None
                left_key = None
                right_key = None
                sensitivity = 0.0

            class pan_tilt(_ConfigEditorBase.input.pan_tilt):
                """
                Camera pan and tilt bindings; unused in this view.
                """

                mouse = None
                up_key = None
                down_key = None
                left_key = None
                right_key = None
                sensitivity = 0.0

            class truck_pedestal(_ConfigEditorBase.input.truck_pedestal,
                                 metaclass=ConfigDB):

                """
                Camera truck and pedestal bindings of the schematic view.
                """

                mouse = MOUSE_LEFT | MOUSE_REVERSE_X_AXIS
                up_key = ord('8')
                down_key = ord('2')
                left_key = ord('4')
                right_key = ord('6')
                sensitivity = 0.2
                speed = 1.0

            class walk(_ConfigEditorBase.input.walk):
                """
                Camera walk bindings; unused in this view.
                """

                mouse = None
                forward_key = None
                backward_key = None
                left_key = None
                right_key = None
                sensitivity = 0.0
                speed = 0.0

            class dolly(_ConfigEditorBase.input.dolly):
                """
                Camera dolly bindings; unused in this view and not stored.
                """

                mouse = None
                in_key = None
                out_key = None
                sensitivity = 0.0

            class zoom(_ConfigEditorBase.input.zoom, metaclass=ConfigDB):
                """
                Camera zoom bindings of the schematic view.
                """

                mouse = MOUSE_WHEEL  # | MOUSE_REVERSE_WHEEL_AXIS
                in_key = 16777235
                out_key = 16777237
                sensitivity = 8.0

            class reset(_ConfigEditorBase.input.reset, metaclass=ConfigDB):
                """
                Camera reset binding of the schematic view.
                """

                key = 16777232
                mouse = MOUSE_NONE

        class colors(metaclass=ConfigDB):
            """
            Part colours of the 2D schematic editor, as RGBA lists.

            Attributes:

            * ``housing``: Housing fill.
            * ``housing_outline``: Housing outline.
            * ``selected``: Selection highlight.
            * ``label``: Label text.
            * ``splice``: Splice.
            * ``wire_junction``: Junction sphere of a terminal
                                 with more than one wire.
            * ``free_terminal``: Ring glyph of a terminal that
                                 is not in a cavity.
            """

            housing = [0.55, 0.75, 0.95, 1.0]
            housing_outline = [0.15, 0.25, 0.45, 1.0]

            # fill of a drawn box: see through, so boxes darken what they
            # lie on and each other
            box_fill = [0.27, 0.37, 0.47, 0.18]

            # Selection highlight -- mirrors
            # Config.editor_pegboard.selected_color's role.
            selected = [0.2, 0.6, 0.2, 0.25]
            label = [0.1, 0.1, 0.1, 1.0]
            splice = [0.0, 0.0, 0.0, 1.0]

            # A terminal's own wire-junction sphere (objects_schematic.terminal.
            # Terminal.render) -- shown once a terminal has more than one wire,
            # at its own (pushed-out) wire_position2d. A different color from
            # splice on purpose -- it is not a real splice, just where several
            # of one terminal's own wires fan out from.
            wire_junction = [0.85, 0.55, 0.15, 1.0]

            # A free-standing (not in a cavity) terminal's ring glyph -- see
            # objects_schematic/free_terminal.py.
            free_terminal = [0.05, 0.05, 0.05, 1.0]

        class object_sizes(metaclass=ConfigDB):
            """
            Drawing sizes of the objects in the 2D schematic editor.
            """

            class terminal(metaclass=ConfigDB):
                """
                Terminal sizing.

                Attributes:

                * ``name_font_size``: Maximum name font size. A housing's cavity
                                      height is derived from it; a terminal may
                                      render smaller to fit its name in that
                                      slot.
                """

                # Maximum -- a housing's own cavity_height (see
                # objects_schematic/housing.py's Housing.__init__) is
                # always derived from this value, but an individual
                # terminal may render smaller than this to fit its own
                # name inside that computed slot height.
                name_font_size = 2.0

            class free_terminal(metaclass=ConfigDB):
                """
                Size of the ring glyph of a terminal that is not in a cavity.

                One shared flat ring mesh (``create_flat_ring_vbo`` in
                ``shapes/torus.py``) is used, the same size for every such
                terminal.

                Attributes:

                * ``diameter``: Outer diameter in mm.
                """

                # Outer diameter, mm.
                diameter = 3.0

            class splice(metaclass=ConfigDB):
                """
                Splice sizing of the 2D schematic editor.

                A splice is the same shared sphere mesh the 3D ``Splice`` uses:
                the schematic shader already does the full 3D lighting before
                projecting to 2D, so no flat-only mesh is needed.

                Attributes:

                * ``diameter``: Sphere diameter.
                """

                diameter = 2.0

            class wire(metaclass=ConfigDB):
                """
                Fixed diameter of a wire in the 2D schematic editor, in mm.

                ``objects_schematic/wire.py`` and
                ``objects_schematic/wire_layout.py``
                read this same value for the wire and its drag handle
                (never two separate sizes), whatever the wire part's
                real ``od_mm``.

                Attributes:

                * ``diameter``: Wire and wire layout handle diameter.
                """

                diameter = 1.0

            class cavity(metaclass=ConfigDB):
                """
                Cavity sizing of the 2D schematic editor.

                Cavities are never drawn as boxes, only their name label.
                The slot height is not a setting: ``Housing.__init__``
                (``objects_schematic/housing.py``) derives it from the terminal
                ``name_font_size``, the tallest label in a slot.

                Attributes:

                * ``name_font_size``: Font size of the cavity name.
                * ``padding``: Space in mm around text when it drives box sizing.
                """

                name_font_size = 1.5

                # mm around text when it drives box sizing (corner label
                # inset from the housing's own edges, and how far
                # Housing.get_cavity_aabb's far edge stops short of the
                # housing's own far edge to leave room for that label).
                padding = 0.75

            class housing(metaclass=ConfigDB):
                """
                Housing rectangle sizing of the 2D schematic editor.

                The width is the same whatever the cavity count or name lengths;
                the height follows the number of pins.

                Attributes:

                * ``width``: Rectangle width in mm.
                * ``font_size``: Font size of the name, part number and
                                 manufacturer block.
                """

                # mm
                width = 50.0

                # housing's own name/part number/manufacturer block
                font_size = 1.5

    class editor_pegboard(_ConfigEditorBase):
        """
        Settings of the peg board editor.

        Attributes:

        * ``background_color``: RGBA background colour of the view.
        * ``selected_color``: RGBA colour of the selection highlight.
        * ``wire_highlight_color``: RGBA glow of everything the wire selected
                                    in a wire table touches.
        """

        # Selection highlight material color -- mirrors
        # Config.editor_3d.selected_color's role exactly.
        background_color = [0.60, 0.60, 0.60, 1.0]
        selected_color = [0.2, 0.6, 0.2, 0.25]

        # Glow color for everything the wire selected in a wire table
        # touches (objects_pegboard/wire_highlight.py).
        wire_highlight_color = [0.2, 0.5, 1.0, 1.0]

        class lighting(_ConfigEditorBase.lighting):
            """
            Lighting of the peg board view.

            See :class:`_ConfigEditorBase.lighting` for the settings.
            """

            position = [100.0, 100.0, 100.0]
            ambient = [0.6, 0.6, 0.6, 1.0]
            diffuse = [0.8, 0.8, 0.8, 1.0]
            specular = [1.0, 1.0, 1.0, 1.0]

        class renderer(_ConfigEditorBase.renderer):
            """
            Which object types are smooth shaded in the peg board view.
            """

            smooth_boots = True
            smooth_housings = True
            smooth_wires = True
            smooth_bundles = True
            smooth_seals = True
            smooth_terminals = True
            smooth_notes = False
            smooth_transitions = True
            smooth_splices = True
            smooth_wire_markers = True

        class drag_handler(_ConfigEditorBase.drag_handler):
            """
            Drag handler settings of the peg board view.
            """

            mode = ''

        class rope_pull(metaclass=ConfigDB):
            """
            Settings of the peg board rope pull solver.

            Attributes:

            * ``enabled``: Master switch. Off, a drag is limited only by each
                           touching chain's own 3D length: nothing else is
                           pulled and no waypoints are added, removed or
                           re-solved.
            * ``trace``: Log one line for every decision the solver makes.
                         A drag runs the solver many times a frame.
            * ``zigzag_length_factor``: A span gets at most one zig-zag per this
                                        many diameters of its straight length
                                        (never fewer than one).
            * ``threshold_factor``: Height in diameters every zig-zag must reach
                                    before another is made.
            """

            # Master switch for the peg-board rope-pull solver. Off, a drag
            # is limited only by each touching chain's own 3D length
            # (the older per-edge budget clamp) -- nothing else is pulled
            # and no waypoints are added, removed or re-solved.
            enabled = True

            # Write one log line for every decision the solver makes
            # (which chain, which end, pulled / pushed / bends, which node
            # moved and by how much, why a move was refused). Off by default:
            # a drag runs the solver many times a frame.
            trace = False

            # Zig-zag count cap: a span gets at most one zig-zag per this
            # many bundle/wire diameters of its own straight start-to-stop
            # length (never fewer than one). Placeholder, not tuned.
            zigzag_length_factor = 3.0

            # Height, in bundle/wire diameters, that every existing zig-zag
            # must reach before another one is created. Once the count is
            # capped, extra slack grows the amplitude instead. Placeholder,
            # not tuned.
            threshold_factor = 1.0

        class rotation_handler(_ConfigEditorBase.rotation_handler):
            """
            Rotation ring settings of the peg board view.

            Attributes:

            * ``diameter_scale``: Ring diameter as a multiple of the object's
                                  AABB space diagonal.
            * ``tube_diameter_scale``: Ring tube diameter as a fraction
                                       of the ring's.
            * ``y_color``: RGBA ring colour.
            * ``outer_ring_color``: RGBA colour of the outer protractor.
            * ``ring_height``: Height above the flat plane the ring is drawn at.
            """

            # Ring diameter as a multiple of the object's AABB space diagonal
            # (the largest distance between two corners of the bounding box).
            # Needs enough headroom above the protractor gizmo's own inner
            # margin (rotation_ring.RotationRing._INNER_ID_MARGIN) to leave
            # real room for the inner protractor's tick labels, which sit
            # just inside its ID, between the object and the band itself.
            diameter_scale = 1.5

            # Ring tube diameter as a fraction of the ring diameter
            tube_diameter_scale = 0.01

            # Ring color as scalar RGBA (0.0 - 1.0)
            y_color = [0.135, 0.684, 0.135, 0.8]

            # Outer (world-fixed, click-to-snap) protractor color -- kept
            # neutral, deliberately not matching any axis's own ring color
            # (the inner protractor uses that instead), since this ring
            # isn't tied to a specific axis's identity.
            outer_ring_color = [0.75, 0.75, 0.75, 0.8]

            # How far above the flat (y = 0) pegboard plane the ring's
            # own geometry is drawn, world units -- see
            # Config.editor_schematic.rotation_handler.ring_height's own
            # comment (identical reasoning, this view is also permanently
            # locked top-down and flat).
            ring_height = 50.0

        class virtual_canvas(_ConfigEditorBase.virtual_canvas):
            """
            Virtual canvas size of the peg board view, in pixels.
            """

            width = 1920
            height = 1080

        class floor(_ConfigEditorBase.floor):
            """
            Floor and grid dot settings of the peg board view.

            Attributes:

            * ``enable``: Whether there is a floor.
            * ``ground_height``: Height of the floor.
            * ``enable_floor_lock``: Keep things from going below the floor.
            * ``snap``: Snap to the grid.
            * ``target_dot_pixel_spacing``: Wanted screen spacing of the
                                            grid dots.
            * ``dot_color``: RGBA colour of the grid dots.
            * ``manual_snap_spacing``: Fixed snap spacing, ``None`` for none.
            """

            enable = True
            ground_height = 0.0
            enable_floor_lock = True

            snap = False

            target_dot_pixel_spacing = 40.0
            dot_color = [0.25, 0.25, 0.25, 1.0]

            manual_snap_spacing = None

            class reflections(_ConfigEditorBase.floor.reflections):
                """
                Floor reflection settings of the peg board view.
                """

                enable = False
                strength = 50.0

        class keyboard_settings(_ConfigEditorBase.keyboard_settings):
            """
            Held key movement speed settings of the peg board view.
            """

            # Scaled down 2.5x from the old 10.0/0.1/1.0 to match
            # key_handler.KeyHandler._key_loop's own tick interval going
            # from 0.05s (20Hz) to 0.02s (50Hz) -- same overall start/
            # max speed and time-to-reach-max-speed as before, just spread
            # across more, smaller per-tick steps so held-key camera
            # movement (dolly/zoom/rotate/pan-tilt/truck-pedestal/walk --
            # all share this one loop) reads as smooth motion instead of
            # visibly-discrete jumps.
            max_speed_factor = 4.0
            speed_factor_increment = 0.04
            start_speed_factor = 0.4

        class input(_ConfigEditorBase.input):
            """
            Mouse and keyboard bindings of the peg board view.
            """

            class rotate(_ConfigEditorBase.input.rotate):
                """
                Camera rotation bindings; unused in this view.
                """

                mouse = None
                up_key = None
                down_key = None
                left_key = None
                right_key = None
                sensitivity = 0.0

            class pan_tilt(_ConfigEditorBase.input.pan_tilt):
                """
                Camera pan and tilt bindings; unused in this view.
                """

                mouse = None
                up_key = None
                down_key = None
                left_key = None
                right_key = None
                sensitivity = 0.0

            class truck_pedestal(_ConfigEditorBase.input.truck_pedestal,
                                 metaclass=ConfigDB):

                """
                Camera truck and pedestal bindings of the peg board view.
                """

                mouse = MOUSE_LEFT | MOUSE_REVERSE_X_AXIS
                up_key = ord('8')
                down_key = ord('2')
                left_key = ord('4')
                right_key = ord('6')
                sensitivity = 0.2
                speed = 1.0

            class walk(_ConfigEditorBase.input.walk):
                """
                Camera walk bindings; unused in this view.
                """

                mouse = None
                forward_key = None
                backward_key = None
                left_key = None
                right_key = None
                sensitivity = 0.0
                speed = 0.0

            class dolly(_ConfigEditorBase.input.dolly):
                """
                Camera dolly bindings; unused in this view and not stored.
                """

                mouse = None
                in_key = None
                out_key = None
                sensitivity = 0.0

            class zoom(_ConfigEditorBase.input.zoom, metaclass=ConfigDB):
                """
                Camera zoom bindings of the peg board view.
                """

                mouse = MOUSE_WHEEL  # | MOUSE_REVERSE_WHEEL_AXIS
                in_key = 16777235
                out_key = 16777237
                sensitivity = 8.0

            class reset(_ConfigEditorBase.input.reset, metaclass=ConfigDB):
                """
                Camera reset binding of the peg board view.
                """

                key = 16777232
                mouse = MOUSE_NONE

        class table(metaclass=ConfigDB):
            """
            Settings of the spreadsheet-like wire table overlay.

            Attributes:

            * ``default_width``: Default width in world units.
            * ``default_height``: Default height in world units.
            * ``base_font_size``: Font size in world units, scaled by
                                  zoom when drawn.
            * ``min_font_px``: Smallest font size in pixels.
            * ``max_font_px``: Largest font size in pixels.
            """

            # world units
            default_width = 200.0

            # world units
            default_height = 120.0

            # world units, scaled by zoom at render time
            base_font_size = 10.0

            min_font_px = 6
            max_font_px = 48

    class editor_3d(_ConfigEditorBase):
        """
        Settings of the 3D editor.

        Attributes:

        * ``background_color``: RGBA background colour of the view.
        * ``selected_color``: RGBA colour of the selection highlight.
        """

        background_color = [0.20, 0.20, 0.20, 1.0]
        selected_color = [0.2, 0.6, 0.2, 0.25]

        class lighting(_ConfigEditorBase.lighting):
            """
            Lighting of the 3D view.

            See :class:`_ConfigEditorBase.lighting` for the settings.
            """

            position = [100.0, 100.0, 100.0]
            ambient = [0.4, 0.4, 0.4, 1.0]
            diffuse = [0.8, 0.8, 0.8, 1.0]
            specular = [1.0, 1.0, 1.0, 1.0]

        class renderer(_ConfigEditorBase.renderer):
            """
            Which object types are smooth shaded in the 3D view.
            """

            smooth_covers = True
            smooth_boots = True
            smooth_housings = True
            smooth_wires = True
            smooth_bundles = True
            smooth_seals = True
            smooth_cpa_locks = True
            smooth_tpa_locks = True
            smooth_terminals = True
            smooth_notes = False
            smooth_transitions = True
            smooth_splices = True
            smooth_wire_markers = True

        class focal_target(metaclass=ConfigDB):
            """
            The marker showing the camera's focal point in the 3D view.

            Attributes:

            * ``enable``: Show the marker.
            * ``color``: RGBA colour.
            * ``radius``: Radius of the marker.
            """

            enable = True
            color = [1.0, 0.4, 0.4, 1.0]
            radius = 0.5

        class drag_handler(_ConfigEditorBase.drag_handler):
            """
            Drag handler settings of the 3D view.
            """

            mode = ''

        class rotation_handler(_ConfigEditorBase.rotation_handler):
            """
            Rotation ring settings of the 3D view.

            Attributes:

            * ``diameter_scale``: Ring diameter as a multiple of the object's
                                  AABB space diagonal.
            * ``tube_diameter_scale``: Ring tube diameter as a fraction
                                       of the ring's.
            * ``x_color``: RGBA colour of the X axis ring.
            * ``y_color``: RGBA colour of the Y axis ring.
            * ``z_color``: RGBA colour of the Z axis ring.
            * ``outer_ring_color``: RGBA colour of the outer protractor.
            * ``snap_enable``: Snap ring drag rotation to `
                               `snap_angle`` increments.
            * ``snap_angle``: Increment in degrees. At most 2 decimal places
                              and an even division of 360, otherwise snapping
                              is disabled.
            """

            # Ring diameter as a multiple of the object's AABB space diagonal
            # (the largest distance between two corners of the bounding box).
            # Needs enough headroom above the protractor gizmo's own inner
            # margin (rotation_ring.RotationRing._INNER_ID_MARGIN) to leave
            # real room for the inner protractor's tick labels, which sit
            # just inside its ID, between the object and the band itself.
            diameter_scale = 1.5

            # Ring tube diameter as a fraction of the ring diameter
            tube_diameter_scale = 0.01

            # Per-axis ring colors as scalar RGBA (0.0 - 1.0)
            x_color = [0.684, 0.135, 0.135, 0.8]
            y_color = [0.135, 0.684, 0.135, 0.8]
            z_color = [0.135, 0.135, 0.684, 0.8]

            # Outer (world-fixed, click-to-snap) protractor color -- kept
            # neutral, deliberately not matching any axis's own ring color
            # (the inner protractor uses that instead), since this ring
            # isn't tied to a specific axis's identity.
            outer_ring_color = [0.75, 0.75, 0.75, 0.8]

            # Enable snapping of ring-drag rotation to snap_angle increments
            snap_enable = False

            # Drag snap increment in degrees. Must have at most 2 decimal
            # places and divide the 360 degree range evenly (15, 22.5,
            # 0.45, ...) -- invalid values disable snapping
            snap_angle = 15.0

        class virtual_canvas(_ConfigEditorBase.virtual_canvas):
            """
            Virtual canvas size of the 3D view, in pixels.
            """

            width = 1920
            height = 1080

        class floor(_ConfigEditorBase.floor):
            """
            Floor settings of the 3D view.

            Attributes:

            * ``enable``: Whether there is a floor.
            * ``ground_height``: Height of the floor.
            * ``size``: Size of the floor.
            * ``enable_floor_lock``: Keep things from going below the floor.
            """

            enable = True
            ground_height = 0.0
            size = 2000
            enable_floor_lock = True

            class grid(metaclass=ConfigDB):
                """
                Appearance of the floor grid of the 3D view.

                Attributes:

                * ``primary_color``: RGBA colour of one set of tiles.
                * ``secondary_color``: RGBA colour of the other set of tiles.
                * ``primary_line_color``: RGBA colour of the main grid lines.
                * ``secondary_line_color``: RGBA colour of the lines
                                            inside a tile.
                * ``primary_line_width``: Width of the main lines.
                * ``secondary_line_width``: Width of the inner lines.
                * ``secondary_lines_per_tile``: Number of inner lines per tile.
                * ``secondary_line_pattern``: 32 bit dash pattern of the
                                              inner lines.
                * ``secondary_line_shift``: Shift setting of the dash pattern.
                * ``size``: Tile size.
                * ``enable``: Draw the grid.
                """

                primary_color = [0.2039, 0.2549, 0.2902, 0.8]
                secondary_color = [0.2925, 0.3430, 0.3430, 0.8]

                primary_line_color = [0.87, 0.88, 0.92, 1.0]
                secondary_line_color = [0.57, 0.59, 0.65, 1.0]
                primary_line_width = 0.8
                secondary_line_width = 0.25
                secondary_lines_per_tile = 4

                # 0000 1011 0010 0110 0110 0100 1101 0000
                secondary_line_pattern = 0x0B2664D0

                secondary_line_shift = False

                size = 80
                enable = True

            class reflections(_ConfigEditorBase.floor.reflections,
                              metaclass=ConfigDB):

                """
                Floor reflection settings of the 3D view.

                Attributes:

                * ``enable``: Whether the floor reflects.
                * ``strength``: Reflection strength.
                """

                enable = True
                strength = 50.0

        class keyboard_settings(_ConfigEditorBase.keyboard_settings):
            """
            Held key movement speed settings of the 3D view.
            """

            # Scaled down 2.5x from the old 10.0/0.1/1.0 to match
            # key_handler.KeyHandler._key_loop's own tick interval going
            # from 0.05s (20Hz) to 0.02s (50Hz) -- same overall start/
            # max speed and time-to-reach-max-speed as before, just spread
            # across more, smaller per-tick steps so held-key camera
            # movement (dolly/zoom/rotate/pan-tilt/truck-pedestal/walk --
            # all share this one loop) reads as smooth motion instead of
            # visibly-discrete jumps.
            max_speed_factor = 4.0
            speed_factor_increment = 0.04
            start_speed_factor = 0.4

        class input(_ConfigEditorBase.input):
            """
            Mouse and keyboard bindings of the 3D view.
            """

            class rotate(_ConfigEditorBase.input.rotate, metaclass=ConfigDB):
                """
                Camera rotation bindings of the 3D view.
                """

                mouse = MOUSE_MIDDLE
                up_key = ord('w')
                down_key = ord('s')
                left_key = ord('a')
                right_key = ord('d')
                sensitivity = 0.4

            class pan_tilt(_ConfigEditorBase.input.pan_tilt,
                           metaclass=ConfigDB):

                """
                Camera pan and tilt bindings of the 3D view.
                """

                mouse = MOUSE_LEFT
                up_key = ord('o')
                down_key = ord('l')
                left_key = ord('k')
                right_key = ord(';')
                sensitivity = 0.2

            class truck_pedestal(_ConfigEditorBase.input.truck_pedestal,
                                 metaclass=ConfigDB):

                """
                Camera truck and pedestal bindings of the 3D view.
                """

                mouse = MOUSE_RIGHT
                up_key = ord('8')
                down_key = ord('2')
                left_key = ord('4')
                right_key = ord('6')
                sensitivity = 0.2
                speed = 1.0

            class walk(_ConfigEditorBase.input.walk, metaclass=ConfigDB):
                """
                Camera walk bindings of the 3D view.
                """

                mouse = (MOUSE_WHEEL |
                         MOUSE_REVERSE_X_AXIS |
                         MOUSE_REVERSE_Y_AXIS)

                forward_key = 16777235
                backward_key = 16777237
                left_key = 16777234
                right_key = 16777236
                sensitivity = 1.0
                speed = 5.0

            class dolly(_ConfigEditorBase.input.dolly, metaclass=ConfigDB):
                """
                Camera dolly bindings of the 3D view.
                """

                mouse = MOUSE_WHEEL
                in_key = None
                out_key = None
                sensitivity = 5.0

            class zoom(_ConfigEditorBase.input.zoom, metaclass=ConfigDB):
                """
                Camera zoom bindings of the 3D view.
                """

                mouse = MOUSE_NONE  # | MOUSE_REVERSE_WHEEL_AXIS
                in_key = 43
                out_key = 45
                sensitivity = 5.0

            class reset(_ConfigEditorBase.input.reset, metaclass=ConfigDB):
                """
                Camera reset binding of the 3D view.
                """

                key = 16777232
                mouse = MOUSE_NONE

        class headlight(metaclass=ConfigDB):
            """
            Headlight of the 3D editor camera.

            Attributes:

            * ``enable``: Whether the headlight is on.
            * ``cutoff``: Cut-off of the light cone.
            * ``dissipate``: Dissipation of the light.
            * ``color``: RGBA colour.
            """

            enable = True
            cutoff = 8.0
            dissipate = 50.0
            color = [0.6, 0.6, 0.4, 0.8]

        class axis_overlay(metaclass=ConfigDB):
            """
            Visibility and placement of the axis overlay.

            Attributes:

            * ``is_visible``: Show the overlay.
            * ``size``: Saved size, ``None`` until one is set.
            * ``position``: Saved position, ``None`` until one is set.
            """

            is_visible = True
            size = None
            position = None

    class bundle(metaclass=ConfigDB):
        """
        Bundle diameter calculation.

        Shared by the 3D and peg board views, since a bundle's physical
        diameter is a fact of the project, not a rendering choice of one view.

        Attributes:

        * ``unorganized_pack_fudge_factor``: Factor on the zero-gap diameter
                                             (``sqrt(sum(od**2))``) of a bundle
                                             that has no concentric twist
                                             packing, to allow for the gaps
                                             between loose wires.
        """

        # A bundle with no concentric (organized-twist) packing falls
        # back to this "unorganized packing" estimate: the diameter of
        # the circle whose area equals the sum of its wires' own
        # cross-sectional areas (sqrt(sum(od**2)), the zero-gap/perfect-
        # packing minimum), times this factor to account for the real
        # gaps an unorganized bundle of loose wires actually has.
        unorganized_pack_fudge_factor = 1.25

        class routing(metaclass=ConfigDB):
            """
            Standoff distances of the skeleton routing.

            A wire guard's distance from its bundle end and a housing's
            breakout point's distance from the back of the housing use the
            same floor logic (``BUNDLE_DESIGN.md`` 2.7): the larger of
            ``guard_distance_min_mm`` and the bundle diameter times
            ``guard_distance_diameter_multiple``, see
            ``handlers.wire_routing_handler.guard_distance``.
            Both values are placeholders not yet tuned against a real project.

            Attributes:

            * ``guard_distance_min_mm``: Smallest distance in mm.
            * ``guard_distance_diameter_multiple``: Distance in bundle diameters.
            """

            guard_distance_min_mm = 10.0
            guard_distance_diameter_multiple = 2.0

    class logging(metaclass=ConfigDB):
        """
        Logging destinations and verbosity.

        Attributes:

        * ``save_path``: Directory the log files go in.
        * ``num_archives``: Number of log archives kept.
        * ``num_logfiles``: Number of log files.
        * ``max_logfile_size``: Size limit of a log file in bytes.
        * ``log_notice``: Log notices.
        * ``log_warning``: Log warnings.
        * ``log_debug``: Log debug messages.
        * ``log_traceback``: Log tracebacks.
        * ``log_error``: Log errors.
        * ``log_database``: Log database messages.
        * ``log_file_transfers``: Log file transfers.
        """

        save_path = os.path.join(_utils.get_appdata(), 'log')
        num_archives = 10
        num_logfiles = 10
        max_logfile_size = 10485760
        log_notice = True
        log_warning = True
        log_debug = False
        log_traceback = True
        log_error = True
        log_database = False
        log_file_transfers = True

    class graphics(metaclass=ConfigDB):
        """
        How the OpenGL surfaces are created.

        Used by ``gl/surface_format.py`` and edited in Preferences > Graphics.
        These are read once, when the application starts and builds the default
        ``QSurfaceFormat`` (``App._init``) or when a canvas is created
        (``texture_format``), so a change needs a restart.

        Attributes:

        * ``vsync``: Wait for the monitor's vertical blank when
                     a window is flushed.
        * ``msaa_samples``: Anti-aliasing samples per pixel, 0 is off.
        * ``buffering``: ``'default'``, ``'single'``, ``'double'``
                         or ``'triple'``.
        * ``texture_format``: ``'RGBA8'``, ``'RGB10_A2'`` or ``'RGBA16F'``.
        * ``srgb``: Render into an sRGB framebuffer (experimental).
        * ``update_behavior``: ``'no_partial'`` or ``'partial'``.
        * ``high_dpi_policy``: Rounding of a fractional display scale.
        * ``scale_factor``: Extra interface scale, 0 leaves it to the system.
        """

        # Wait for the monitor's vertical blank when a window is flushed
        # (swap interval 1) or do not (swap interval 0). Off lets the 3D
        # view run well above the refresh rate but can tear.
        vsync = False

        # Multisample anti-aliasing: samples per pixel, 0 is off. A value
        # the driver does not support is rounded down by Qt/the driver.
        msaa_samples = 4

        # Back buffers of the window surface: 'default' (the platform's
        # choice), 'single', 'double' or 'triple'.
        buffering = 'default'

        # Internal format of the texture every canvas renders into:
        # 'RGBA8' (8 bits per channel), 'RGB10_A2' (10 bit colour, 2 bit
        # alpha) or 'RGBA16F' (16 bit float per channel).
        texture_format = 'RGBA8'

        # An sRGB framebuffer: the canvases render into an SRGB8_ALPHA8
        # texture (this replaces texture_format) with GL_FRAMEBUFFER_SRGB
        # on, so blending and the MSAA resolve happen in linear space.
        # Experimental: it changes how translucent geometry looks.
        srgb = False

        # Whether a canvas keeps its last frame between paints:
        # 'no_partial' (Qt's default; the frame is discarded, which suits
        # a scene that is cleared and redrawn every frame, like this one) or
        # 'partial'.
        update_behavior = 'no_partial'

        # How a fractional display scale (125%, 150%) is rounded:
        # 'default' leaves Qt's own choice, or 'round', 'round_prefer_floor',
        # 'ceil', 'floor' or 'pass_through' (use the exact factor). The
        # canvases multiply their size by the device pixel ratio, so this
        # changes the real pixel size of the virtual canvas. Set before the
        # application object exists (``qt_settings.apply_before_application``).
        high_dpi_policy = 'default'

        # Extra scale factor for the whole interface (Qt's ``QT_SCALE_FACTOR``);
        # 0 leaves the scale to the system. An environment variable that is
        # already set wins.
        scale_factor = 0.0

    class interface(metaclass=ConfigDB):
        """
        Qt-level interface behaviour.

        Edited in Preferences > Appearance and Preferences > Pointer and Touch,
        and applied by ``qt_settings.py``. What is read once, before the Qt
        application object exists, is marked (startup) below and needs a
        restart; the rest is applied again when Preferences is closed with
        OK or Apply.

        Attributes:

        * ``font_family``: Application font, ``''`` keeps the system's.
        * ``font_size``: Font size, 0 keeps the system's.
        * ``style``: Qt widget style, ``''`` keeps the platform's.
        * ``color_scheme``: ``'system'``, ``'light'`` or ``'dark'``.
        * ``toolbar_icon_size``: Icon size of the main window toolbars in pixels.
        * ``toolbar_button_style``: ``'icon'``, ``'text'``, ``'text_beside'``
                                    or ``'text_under'``.
        * ``dock_animated``: Animate dock widgets.
        * ``dock_vertical_tabs``: Use vertical dock tabs.
        * ``dock_grouped_dragging``: Drag tabbed docks together.
        * ``wheel_scroll_lines``: Lines per wheel step, 0 keeps the system's.
        * ``drag_distance``: Drag start distance, 0 keeps the system's.
        * ``drag_time``: Drag start time, 0 keeps the system's.
        * ``double_click_interval``: 0 keeps the system's.
        * ``compress_tablet_events``: Pen setting (startup).
        * ``touch_to_mouse``: Synthesise mouse events from touch (startup).
        * ``windows_dark_mode``: ``'default'``, ``'off'`` or ``'frames'``;
                                 Windows only (startup).
        * ``windows_font_engine``: ``'default'``, ``'directwrite'``,
                                   ``'freetype'`` or ``'native'``;
                                   Windows only (startup).
        """

        # Application font. '' / 0 keep the system's.
        font_family = ''
        font_size = 0

        # Qt widget style ('' keeps the platform's) and colour scheme
        # ('system', 'light' or 'dark'). The theme's style sheet still
        # decides most of what the widgets look like.
        style = ''
        color_scheme = 'system'

        # Every toolbar of the main window. The toolbars start at 32 pixels.
        # Buttons put on a toolbar as a widget (the snap buttons) keep their
        # own icon size. Button style: 'icon', 'text', 'text_beside' or
        # 'text_under'.
        toolbar_icon_size = 32
        toolbar_button_style = 'icon'

        # Dock behaviour of the main window.
        dock_animated = True
        dock_vertical_tabs = False
        dock_grouped_dragging = True

        # Pointer behaviour. 0 keeps the system's value.
        wheel_scroll_lines = 0
        drag_distance = 0
        drag_time = 0
        double_click_interval = 0

        # Pen and touch (startup). Qt's own defaults.
        compress_tablet_events = False
        touch_to_mouse = True

        # Windows only (startup), passed to the Windows platform plugin as
        # QT_QPA_PLATFORM=windows:darkmode=..:fontengine=..: dark mode of the
        # window frames ('default', 'off' or 'frames') and the font engine
        # ('default', 'directwrite', 'freetype' or 'native'). An
        # environment variable that is already set wins.
        windows_dark_mode = 'default'
        windows_font_engine = 'default'

    class debug(metaclass=ConfigDB):
        """
        Debug feature toggles used throughout the application.
        """

        class functions(metaclass=ConfigDB):
            """
            Function call debug logging,
            see :func:`~harness_designer.debug.logfunc`.

            Attributes:

            * ``log_args``: Include the arguments of each call.
            * ``log_duration``: Time each call.
            """

            log_args = False
            log_duration = False

        class mouse_log(metaclass=ConfigDB):
            """
            Timing log of the mouse interactions,
            see :mod:`harness_designer.mouse_log`.

            Attributes:

            * ``enabled``: Time the mouse and wheel events, the calls they make
                           to the main thread and the work they cause, and log a
                           summary after each run of input. Read once when the
                           application starts: a change needs a restart. While
                           it is off nothing is wrapped and nothing is timed.
            """

            enabled = False

        class database(metaclass=ConfigDB):
            """
            SQL query profiling.

            Attributes:

            * ``profile_queries``: ``SQLConnector`` accumulates call counts
                                   and timing per statement (keyed by the SQL
                                   text with literals stripped). Read it back
                                   with ``connector.dump_query_profile()``.
            """

            profile_queries = False

        class memory(metaclass=ConfigDB):
            """
            Live memory diagnostics.

            When enabled, ``tracemalloc`` starts at process launch together
            with a localhost-only debug listener
            (:mod:`harness_designer.memory_diagnostics`) that answers queries
            from an external client: allocation sites, a live object census,
            object count growth, thread stacks, process memory, heap snapshots
            and application cache sizes. Left off, it is one boolean check
            at startup.

            Attributes:

            * ``enabled``: Turn the diagnostics on.
            * ``tracemalloc_frames``: Stack frames kept per allocation.
            * ``listener_port``: Port of the listener.
            * ``snapshot_dir``: Directory heap snapshots are saved to.
            """

            enabled = False
            tracemalloc_frames = 25
            listener_port = 47441

            snapshot_dir = os.path.join(
                _utils.get_appdata(), 'memory_snapshots')

        class performance(metaclass=ConfigDB):
            """
            Render performance display of the GL canvases.

            See ``gl/canvas_base/stats_overlay.py``.

            Attributes:

            * ``show_stats``: Show frames per second and objects drawn in the
                              upper right corner of every canvas.
            * ``profile_events``: Log which Qt event types the GUI thread spends
                                  its time on, every 2 s.
            """

            # Frames per second (paint to paint, so it includes everything
            # a frame costs) and the number of objects drawn that frame.
            show_stats = False

            # Log which Qt event types the GUI thread spends its time on,
            # every 2 s (``stats_overlay.EventProfiler``). While this is off
            # the profiler does not exist, so nothing is collected.
            profile_events = False

        class qt(metaclass=ConfigDB):
            """
            Qt's own diagnostics.

            Attributes:

            * ``logging_rules``: Qt logging filter rules, one per line or
                                 separated by ``;``. Applied at startup and
                                 when Debug Settings is closed with OK; the
                                 messages go to the application log.
            """

            # Qt logging filter rules, one per line or separated by ';'
            # (``qt.qpa.fonts=true``, ``*.debug=false``), handed to
            # ``QLoggingCategory.setFilterRules`` at startup and whenever
            # Debug Settings is closed with OK. The messages go to the
            # application log (``app.py`` installs a Qt message handler).
            logging_rules = ''

        class opengl(metaclass=ConfigDB):
            """
            OpenGL driver diagnostics.

            Attributes:

            * ``debug_context``: Create debug OpenGL contexts and log the
                                 driver's own messages. Read once at startup,
                                 so a change needs a restart.
            * ``error_checking``: Have PyOpenGL ask the driver for an error
                                  after every GL call and raise ``GLError``
                                  on one. Read once at startup, so a change
                                  needs a restart.
            """

            # Create the OpenGL contexts as debug contexts and send the
            # driver's own messages (errors, deprecated calls, performance
            # warnings) to the log (``gl/canvas_base/canvas_base.py``
            # ``_attach_debug_logger``). Read once when the application
            # starts, building the default QSurfaceFormat in
            # ``gl/surface_format.py``: a change needs a restart.
            debug_context = False

            # PyOpenGL's error check after every GL call. Turning it off draws
            # faster, but a GL mistake then raises nothing. Read once, in
            # ``harness_designer/__init__.py``: a change needs a restart.
            error_checking = True

        class rendering3d(metaclass=ConfigDB):
            """
            3D debug rendering overlays and their colours.

            Attributes:

            * ``draw_obb``: Draw oriented bounding boxes.
            * ``draw_aabb``: Draw axis aligned bounding boxes.
            * ``draw_normals``: Draw normals.
            * ``draw_edges``: Draw mesh edges.
            * ``draw_vertices``: Draw vertices.
            * ``draw_faces``: Draw faces.
            * ``show_mesh_stats``: Show vertex and triangle counts in the part
                                   orientation canvas.
            * ``show_depth``: Show each fragment's depth value as grayscale.
            * ``edge_color_dark``: Edge colour for dark materials.
            * ``edge_color_light``: Edge colour for light materials.
            * ``edge_luminance_threshold``: Brightness separating dark
                                            from light.
            * ``vertices_color``: Vertex colour.
            * ``normals_color``: Normal line colour.
            * ``aabb_color``: RGBA colour of AABBs.
            * ``obb_color``: RGBA colour of OBBs.
            * ``floor_projection_color``: RGBA of the outline a selected object
                                          casts on the floor.
            * ``floor_projection_width``: Width of that outline in mm.
            * ``box_edge_diameter``: Diameter of the box edge cylinders and
                                     corner spheres in mm.
            """

            draw_obb = False
            draw_aabb = False
            draw_normals = False
            draw_edges = False
            draw_vertices = False
            draw_faces = True

            # Shows a vertex/triangle count HUD in the top-right corner of
            # part_orientation.py's canvas -- used to correlate stuttering
            # camera movement with actual mesh complexity when tracking
            # down rendering performance issues.
            show_mesh_stats = True

            # Replaces every faces-shader fragment's normal lit color with
            # a grayscale visualization of its own gl_FragCoord.z (the
            # actual value written to/tested against the depth buffer) --
            # for diagnosing depth-ordering bugs by seeing the real,
            # GPU-computed depth directly instead of hand-deriving it from
            # the projection matrix. Always compiled in (see faces.py's
            # own FRAGMENT_SHADER), toggled at zero cost via a uniform.
            show_depth = False

            # For dark materials
            edge_color_dark = [0.7, 0.7, 0.7]

            # For light materials
            edge_color_light = [0.0, 0.0, 0.0]

            # Brightness cutoff
            edge_luminance_threshold = 0.5
            vertices_color = [1.0, 0.0, 0.0]
            normals_color = [1.0, 1.0, 1.0]

            # RGBA, translucent red
            aabb_color = [1.0, 0.2, 0.2, 0.12]

            # RGBA, translucent blue -- deliberately not
            # green (selection highlight color)
            obb_color = [0.3, 0.5, 1.0, 0.12]

            # RGBA, the outline a selected wire / bundle / cable casts on the
            # floor (gl/floor_outline.py), and a
            # selected object's footprint rectangle
            floor_projection_color = [1.0, 0.4, 0.4, 0.8]

            # Width (mm) of the line of that outline: fixed, whatever the
            # diameter of the wire / bundle / cable
            floor_projection_width = 0.5

            # Diameter (mm) of the AABB/OBB edge cylinders and corner spheres
            box_edge_diameter = 0.1

    class colors(metaclass=ConfigDB):
        """
        Colour customisation settings.

        Attributes:

        * ``custom_colors``: Stored custom colours.
        """

        custom_colors = ''

        class add_object(metaclass=ConfigDB):
            """
            Highlight colours used while adding objects, as RGBA lists.

            Attributes:

            * ``preview_color``: The object being placed.
            * ``terminal_highlight``: Terminal snap target.
            * ``housing_highlight``: Housing snap target.
            * ``transition_highlight``: Transition snap target.
            * ``bundle_highlight``: Bundle snap target.
            * ``wire_highlight``: Wire snap target.
            * ``cavity_highlight``: Cavity snap target.
            * ``splice_highlight``: Splice snap target.
            * ``snap_capable_highlight``: Dim tier on every wire compatible
                                          terminal and splice during a wire
                                          placement or drag.
            * ``seal_size_mismatch_highlight``: Terminal whose seal opening does
                                                not fit the wire seated in it.
            """

            preview_color = [0.5, 0.85, 1.0, 0.45]

            terminal_highlight = [1.0, 0.8, 0.0, 0.6]
            housing_highlight = [1.0, 0.0, 0.8, 0.6]

            transition_highlight = [0.8, 1.0, 0.0, 0.6]
            bundle_highlight = [0.8, 0.0, 1.0, 0.6]

            wire_highlight = [0.0, 1.0, 0.8, 0.6]
            cavity_highlight = [0.0, 0.8, 1.0, 0.6]

            splice_highlight = [0.0, 0.8, 1.0, 0.6]

            # Ambient tier shown on EVERY wire-compatible terminal/splice for
            # the whole duration of a wire placement/drag session -- dimmer
            # than terminal_highlight/splice_highlight (the "snap actually
            # engaged, right here" tier, still shown only on whichever one
            # target is currently closest to the cursor), so the two tiers
            # read as distinct at a glance.
            snap_capable_highlight = [1.0, 1.0, 0.6, 0.3]

            # A candidate terminal whose seal opening doesn't fit the
            # wire actually seated in it -- still snappable, just
            # flagged (see add_handlers.editor_3d.seal / handlers.
            # seal_handler.wire_seal_fit_ok).
            seal_size_mismatch_highlight = [1.0, 0.1, 0.1, 0.6]

    class resources(metaclass=ConfigDB):
        """
        Settings for resource processing.

        Attributes:

        * ``model_watchdog_timeout``: Model processing watchdog timeout.
        """

        model_watchdog_timeout = 120

    class symbols(metaclass=ConfigDB):
        """
        Settings for the schematic symbols.

        Attributes:

        * ``user_path``: Folder that holds the files of the symbols
                         the user adds. A network share when several
                         seats use one database.
        """

        user_path = os.path.join(_utils.get_appdata(), 'user_symbols')

    class database(metaclass=ConfigDB):
        """
        Database backend selection and connection defaults.

        Attributes:

        * ``connector``: Backend to use (:data:`CONNECTOR_SQLITE`).
        """

        connector = CONNECTOR_SQLITE

        class maintenance(metaclass=ConfigDB):
            """
            Database maintenance batch settings.

            Attributes:

            * ``point_batch_size``: Number of points per batch.
            """

            point_batch_size = 50

        class sqlite(metaclass=ConfigDB):
            """
            SQLite backend settings.

            Attributes:

            * ``database_path``: Path of the application database.
            """

            database_path = os.path.join(
                _utils.get_appdata(), 'harness_designer.db')

        class mysql(metaclass=ConfigDB):
            """
            MySQL backend connection settings.

            Attributes:

            * ``host``: Server host name.
            * ``port``: Server port.
            * ``ssl_*``: SSL switches and the paths of the key, certificate and
                         certificate authority files.
            * ``tls_versions``: Allowed TLS versions.
            * ``write_timeout`` / ``read_timeout`` / ``connection_timeout``: Timeouts.
            * ``extra_client_flags``: ``pymysql.constants.CLIENT`` flags added
                                      to the ones PyMySQL always sets.
            * ``sql_mode``: SQL modes.
            * ``database_name``: Schema name.
            * ``recent_projects``: Recently used projects.
            * ``recent_users``: Recently used user names.
            """

            host = 'local_host'
            port = 3306
            ssl_verify_identity = False
            ssl_verify_cert = False

            # path to ssl key file
            ssl_key = ''
            ssl_disabled = False

            # path to ssl certificate file
            ssl_cert = ''

            # path to ssl certificate authority file
            ssl_ca = ''
            tls_versions = ['TLSv1.2', 'TLSv1.3']
            write_timeout = None
            read_timeout = None
            connection_timeout = None

            # optional pymysql.constants.CLIENT flags,
            # on top of the ones PyMySQL always sets
            extra_client_flags = 0
            sql_mode = []

            database_name = 'harness_designer'
            recent_projects = []
            recent_users = []

            class settings_dialog(metaclass=ConfigDB):
                """
                Window geometry of the MySQL settings dialog.

                Attributes:

                * ``size``: Dialog size.
                * ``pos``: Dialog position.
                """

                size = (950, 950)
                pos = (0, 0)

    class mainframe(metaclass=ConfigDB):
        """
        Main window geometry and docking layout.

        Attributes:

        * ``theme``: Theme name.
        * ``position``: Saved window position.
        * ``size``: Saved window size.
        * ``tab_location``: Position of the dock tabs.
        * ``tab_shape``: ``QTabWidget.TabShape`` value (0 rounded, 1 triangular).
        * ``ui_perspective``: Saved dock and toolbar layout of the main window.
        """

        theme = 'Dark'
        position = None
        size = None

        tab_location = 2

        # QtWidgets.QTabWidget.TabShape.Rounded
        # QtWidgets.QTabWidget.TabShape.Triangular
        tab_shape = 0
        ui_perspective = (
            b'\x00\x00\x00\xFF\x00\x00\x00\x00\xFD\x00\x00\x00\x01\x00\x00\x00'
            b'\x01\x00\x00\x06\xAD\x00\x00\x03\x5D\xFC\x02\x00\x00\x00\x02\xFC'
            b'\x00\x00\x00\x58\x00\x00\x02\x7E\x00\x00\x00\xCF\x00\xFF\xFF\xFF'
            b'\xFC\x01\x00\x00\x00\x02\xFC\x00\x00\x00\x4A\x00\x00\x04\xC8\x00'
            b'\x00\x00\xFA\x01\x00\x00\x17\xFA\x00\x00\x00\x00\x02\x00\x00\x00'
            b'\x04\xFB\x00\x00\x00\x12\x00\x65\x00\x64\x00\x69\x00\x74\x00\x6F'
            b'\x00\x72\x00\x5F\x00\x33\x00\x64\x01\x00\x00\x00\x00\xFF\xFF\xFF'
            b'\xFF\x00\x00\x00\x16\x00\xFF\xFF\xFF\xFB\x00\x00\x00\x12\x00\x65'
            b'\x00\x64\x00\x69\x00\x74\x00\x6F\x00\x72\x00\x5F\x00\x32\x00\x64'
            b'\x01\x00\x00\x00\x00\xFF\xFF\xFF\xFF\x00\x00\x00\x16\x00\xFF\xFF'
            b'\xFF\xFB\x00\x00\x00\x1E\x00\x65\x00\x64\x00\x69\x00\x74\x00\x6F'
            b'\x00\x72\x00\x5F\x00\x70\x00\x65\x00\x67\x00\x62\x00\x6F\x00\x61'
            b'\x00\x72\x00\x64\x01\x00\x00\x00\x00\xFF\xFF\xFF\xFF\x00\x00\x00'
            b'\x16\x00\xFF\xFF\xFF\xFB\x00\x00\x00\x22\x00\x65\x00\x64\x00\x69'
            b'\x00\x74\x00\x6F\x00\x72\x00\x5F\x00\x63\x00\x6F\x00\x6E\x00\x63'
            b'\x00\x65\x00\x6E\x00\x74\x00\x72\x00\x69\x00\x63\x01\x00\x00\x00'
            b'\x00\xFF\xFF\xFF\xFF\x00\x00\x00\x4E\x00\xFF\xFF\xFF\xFC\x00\x00'
            b'\x05\x1B\x00\x00\x01\xDC\x00\x00\x00\xEA\x01\x00\x00\x17\xFA\x00'
            b'\x00\x00\x00\x02\x00\x00\x00\x05\xFB\x00\x00\x00\x14\x00\x65\x00'
            b'\x64\x00\x69\x00\x74\x00\x6F\x00\x72\x00\x5F\x00\x6F\x00\x62\x00'
            b'\x6A\x01\x00\x00\x00\x00\xFF\xFF\xFF\xFF\x00\x00\x00\x28\x00\xFF'
            b'\xFF\xFF\xFB\x00\x00\x00\x1C\x00\x6F\x00\x62\x00\x6A\x00\x65\x00'
            b'\x63\x00\x74\x00\x5F\x00\x62\x00\x72\x00\x6F\x00\x77\x00\x73\x00'
            b'\x65\x00\x72\x01\x00\x00\x00\x00\xFF\xFF\xFF\xFF\x00\x00\x00\xAE'
            b'\x00\xFF\xFF\xFF\xFB\x00\x00\x00\x1C\x00\x65\x00\x64\x00\x69\x00'
            b'\x74\x00\x6F\x00\x72\x00\x5F\x00\x63\x00\x69\x00\x72\x00\x63\x00'
            b'\x75\x00\x69\x00\x74\x01\x00\x00\x00\x00\xFF\xFF\xFF\xFF\x00\x00'
            b'\x00\xCF\x00\xFF\xFF\xFF\xFB\x00\x00\x00\x1E\x00\x65\x00\x64\x00'
            b'\x69\x00\x74\x00\x6F\x00\x72\x00\x5F\x00\x61\x00\x73\x00\x73\x00'
            b'\x65\x00\x6D\x00\x62\x00\x6C\x00\x79\x01\x00\x00\x00\x00\xFF\xFF'
            b'\xFF\xFF\x00\x00\x00\x16\x00\xFF\xFF\xFF\xFB\x00\x00\x00\x14\x00'
            b'\x6C\x00\x6F\x00\x67\x00\x5F\x00\x76\x00\x69\x00\x65\x00\x77\x00'
            b'\x65\x00\x72\x01\x00\x00\x00\x00\xFF\xFF\xFF\xFF\x00\x00\x00\x62'
            b'\x00\xFF\xFF\xFF\xFB\x00\x00\x00\x12\x00\x65\x00\x64\x00\x69\x00'
            b'\x74\x00\x6F\x00\x72\x00\x5F\x00\x64\x00\x62\x01\x00\x00\x02\xDF'
            b'\x00\x00\x00\xD6\x00\x00\x00\x86\x00\xFF\xFF\xFF\x00\x00\x00\x00'
            b'\x00\x00\x03\x5D\x00\x00\x00\x04\x00\x00\x00\x04\x00\x00\x00\x08'
            b'\x00\x00\x00\x08\xFC\x00\x00\x00\x03\x00\x00\x00\x00\x00\x00\x00'
            b'\x02\x00\x00\x00\x24\x00\x73\x00\x65\x00\x74\x00\x74\x00\x69\x00'
            b'\x6E\x00\x67\x00\x73\x00\x33\x00\x64\x00\x5F\x00\x74\x00\x6F\x00'
            b'\x6F\x00\x6C\x00\x62\x00\x61\x00\x72\x03\x00\x00\x00\x00\xFF\xFF'
            b'\xFF\xFF\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x20\x00\x70'
            b'\x00\x65\x00\x67\x00\x62\x00\x6F\x00\x61\x00\x72\x00\x64\x00\x5F'
            b'\x00\x74\x00\x6F\x00\x6F\x00\x6C\x00\x62\x00\x61\x00\x72\x03\x00'
            b'\x00\x01\x58\x00\x00\x01\x71\x00\x00\x00\x00\x00\x00\x00\x00\x00'
            b'\x00\x00\x01\x00\x00\x00\x02\x00\x00\x00\x1E\x00\x67\x00\x65\x00'
            b'\x6E\x00\x65\x00\x72\x00\x61\x00\x6C\x00\x5F\x00\x74\x00\x6F\x00'
            b'\x6F\x00\x6C\x00\x62\x00\x61\x00\x72\x03\x00\x00\x00\x00\xFF\xFF'
            b'\xFF\xFF\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x18\x00\x6E'
            b'\x00\x6F\x00\x74\x00\x65\x00\x5F\x00\x74\x00\x6F\x00\x6F\x00\x6C'
            b'\x00\x62\x00\x61\x00\x72\x03\x00\x00\x01\x2F\x00\x00\x02\x2E\x00'
            b'\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x02\x00\x00\x00\x03\x00'
            b'\x00\x00\x1C\x00\x65\x00\x64\x00\x69\x00\x74\x00\x6F\x00\x72\x00'
            b'\x5F\x00\x74\x00\x6F\x00\x6F\x00\x6C\x00\x62\x00\x61\x00\x72\x01'
            b'\x00\x00\x00\x00\xFF\xFF\xFF\xFF\x00\x00\x00\x00\x00\x00\x00\x00'
            b'\x00\x00\x00\x1C\x00\x6F\x00\x62\x00\x6A\x00\x65\x00\x63\x00\x74'
            b'\x00\x5F\x00\x74\x00\x6F\x00\x6F\x00\x6C\x00\x62\x00\x61\x00\x72'
            b'\x01\x00\x00\x01\xFC\xFF\xFF\xFF\xFF\x00\x00\x00\x00\x00\x00\x00'
            b'\x00\x00\x00\x00\x22\x00\x73\x00\x63\x00\x68\x00\x65\x00\x6D\x00'
            b'\x61\x00\x74\x00\x69\x00\x63\x00\x5F\x00\x74\x00\x6F\x00\x6F\x00'
            b'\x6C\x00\x62\x00\x61\x00\x72\x01\x00\x00\x04\xF0\x00\x00\x02\x51'
            b'\x00\x00\x00\x00\x00\x00\x00\x00')

    class project(metaclass=ConfigDB):
        """
        Project level defaults.

        Attributes:

        * ``last_project``: The last project.
        * ``model_dir``: Directory for models, the documents folder by default.
        """

        last_project = 'Example'
        model_dir = _utils.get_documents()

    class concentric_editor(metaclass=ConfigDB):
        """
        The Concentric Editor.

        Attributes:

        * ``columns``: Keys of the wire table columns shown, in order, picked
                       with a header's "Edit columns"; see
                       ``ui/editor_concentric/columns.py``.
        """

        columns = ['circuit_num', 'part_number', 'wire_size_awg',
                   'od_mm', 'color', 'from_end', 'to_end']

    class part_search(metaclass=ConfigDB):
        """
        Search history of the part search dialog.

        Attributes:

        * ``history``: Table name to the past search box strings
                       (most recent last, at most 50, no duplicates),
                       see ``record_search()`` in `ui/dialogs/part_search.py``.
        """

        history = {}

    class plugins(metaclass=ConfigDB):
        """
        Which plugins are turned on, and their settings.

        Read and written by the ``PluginManager`` in ``plugins/manager.py``.
        A plugin that is turned on is loaded (and its libraries installed)
        at start-up.

        Attributes:

        * ``enabled``: Ids (folder names) of the plugins turned on.
        * ``settings``: Plugin id to that plugin's settings dict
                        (``plugins/storage.py``). Never a secret: API keys
                        stay in the system credential store.
        * ``defaults_applied``: On-by-default plugins already turned on once.
        """

        enabled = []
        settings = {}
        # the on-by-default plugins that have been turned on once already
        defaults_applied = []

    class scripting(metaclass=ConfigDB):
        """
        Scripts run from the Script Editor.

        Edited in Preferences > Scripting.

        Attributes:

        * ``use_system_packages``: Let scripts import the libraries installed
                                   in the Pythons on this computer that match
                                   the application's own (see
                                   ``scraping/external_python.py``).
        * ``extra_python_locations``: Folders searched for such a Python (or
                                      a virtual environment) besides the usual
                                      places.
        """

        use_system_packages = False
        extra_python_locations = []

    class model_processing(metaclass=ConfigDB):
        """
        Settings of the STEP / IGES / mesh import pipeline.

        See ``resource_downloader/model_handler.py``.

        Attributes:

        * ``max_triangle_count``: Above this a freshly tessellated STEP model is
                                  tessellated again from the BREP with the loose
                                  settings (this is not mesh decimation).
        * ``loose_lin_deflection``: Linear deflection of the loose pass.
        * ``loose_is_relative``: Whether that deflection is relative to face size.
        * ``loose_ang_deflection``: Angular deflection of the loose pass.
        """

        # Above this raw triangle count, a freshly-tessellated STEP model
        # is re-tessellated from the original BREP using the coarser
        # settings below, instead of being kept as-is -- see the Bosch
        # 1 928 405 455 housing investigation: BRepMesh_IncrementalMesh
        # with isRelative=True and a tight linear deflection produced an
        # 8.5M-triangle mesh for that part, driven by a small number of
        # pathological curved faces rather than part size/cavity count.
        # This re-tessellates the real BREP geometry at a coarser
        # tolerance -- it is NOT mesh decimation/simplification (pyfqmr
        # edge-collapse on an already-tessellated mesh produces visibly
        # worse results than tessellating the original surfaces more
        # coarsely to begin with). Rows with `simplify=1` still use their
        # own configured pyfqmr target_count/aggressiveness/iterations
        # unchanged -- unrelated, separate feature.
        max_triangle_count = 250_000

        # Coarser BREP tessellation settings used when the default
        # (isRelative=True, lin=0.001, ang=0.1) pass exceeds
        # max_triangle_count, or when the default pass hangs the model
        # watchdog outright (see ThreadWorker's use_loose_tessellation
        # handling) -- isRelative=False removes per-face size-relative
        # tolerance scaling (the actual driver of the explosion on
        # pathological faces), and the looser absolute/angular tolerances
        # cut triangle counts meaningfully on ordinary models too.
        # Confirmed: cut a real 8.5M-triangle mesh to 458,994 (18.5x) and
        # a real 2.49M-triangle mesh to 181,164 (13.8x, landing under
        # max_triangle_count with no further action needed) in ~4-8s each
        # (vs. 95-461s for the original tight/relative pass on those same
        # files).
        loose_lin_deflection = 0.1
        loose_is_relative = False
        loose_ang_deflection = 0.5


if TYPE_CHECKING:
    ConfigType = Config
    ConfigEditorBaseType = _ConfigEditorBase
    ConfigAxisOverlayType = Config.editor_3d.axis_overlay
    ConfigEditor3DType = Config.editor_3d
    ConfigEditorSchematicType = Config.editor_schematic
    ConfigEditorPegboardType = Config.editor_pegboard

else:
    ConfigType = ConfigDB
    ConfigEditorBaseType = ConfigDB
    ConfigAxisOverlayType = ConfigDB
    ConfigEditor3DType = ConfigDB
    ConfigEditorSchematicType = ConfigDB
    ConfigEditorPegboardType = ConfigDB


Config.open()  # NOQA
