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

# Settings changed and not saved yet: (table, key) -> (value, decode). Any thread adds to it; the database writer thread takes
# what is there and leaves it empty. _pending_lock guards it, so only one thread at a time is in it.
_pending: dict[tuple[str, str], tuple[str, bool]] = {}
_pending_lock = threading.Lock()
# held while saving, so that what was taken first is saved first
_saving = threading.Lock()
# set while nothing is waiting to be saved
_saved = threading.Event()
_saved.set()
# queues a call on the database writer thread (set_writer); None where settings are saved by the caller
_writer: Callable | None = None
# the settings database file; None for the in-memory one
_database_path: str | None = None


@_check_types.do
def set_writer(writer: Callable | None) -> None:
    """Have settings saved by *writer* (``task_threads.write``) from now on, or by whoever changes them (``None``)."""
    global _writer

    _writer = writer


@_check_types.do
def _save_row(con: sqlite3.Connection, name: str, key: str, value: str, decode: bool) -> None:
    """Update one setting, adding it where it is not there yet. The caller commits."""
    cur = con.cursor()
    cur.execute(f'UPDATE [{name}] SET value = ?, decode = ? WHERE key = ?;', (value, int(decode), key))

    if cur.rowcount == 0:
        cur.execute(f'INSERT INTO [{name}] (key, value, decode) VALUES(?, ?, ?);', (key, value, int(decode)))

    cur.close()


@_check_types.do
def _save_pending() -> None:
    """Take the settings that are waiting, leaving none, and save them in one transaction on a connection of its own."""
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
def _queue_setting(con: sqlite3.Connection, name: str, key: str, value: str, decode: bool) -> None:
    """Save a changed setting: on the writer thread where there is one, else now, on *con*."""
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

    :param args: Values to print.
    :type args: tuple
    """

    if DEBUG_CONFIG:
        args = ' '.join(str(item) for item in args)
        print(args)


class _ConfigTable:
    """
    This class represents a table in the sqlite database.

    This class mimicks some of the features of a dictionary so the saved
    entries are able to be accessed by using the attribute name as a key.
    """

    @_check_types.do
    def __init__(self, con: sqlite3.Connection, name: str):
        """
        Initialise a table wrapper.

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

        :param item: Setting key.
        :type item: str

        :returns: ``True`` when the key exists.
        :rtype: bool
        """

        _saved.wait()

        with _lock:
            with self._con:
                cur = self._con.cursor()
                cur.execute(f'SELECT id FROM [{self.name}] WHERE key = "{item}";')
                DEBUG('__contains__.SELECT:', self.name, item)
                if cur.fetchall():
                    cur.close()
                    return True

                cur.close()

            return False

    @_check_types.do
    def __getitem__(self, item: str) -> object:
        """
        Fetch and deserialize a stored value.

        :param item: Setting key.
        :type item: str

        :returns: Stored value.
        :rtype: UNKNOWN
        """

        _saved.wait()

        with _lock:
            with self._con:
                cur = self._con.cursor()

                cur.execute(f'SELECT value, decode FROM [{self.name}] WHERE key = "{item}";')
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
    def __setitem__(self, key: str, value: object) -> None:
        """
        Insert or update a stored value.

        :param key: Setting key.
        :type key: str

        :param value: Value to persist.
        :type value: UNKNOWN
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

        :param key: Setting key.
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
    This class handles the actual connection to the sqlite database.

    Handles what table in the database is to be accessed. The tables are
    not cached because most of the information that is stored only gets loaded
    when the application starts and data gets saved to the database if a value
    gets modified and also when the application exits.
    """

    @_check_types.do
    def __init__(self):
        """
        Initialise the backing database wrapper.
        """

        self._con: sqlite3.Connection | None = None
        # the settings tables known to exist, so that naming one costs no query
        self._tables: set[str] = set()

    @_check_types.do
    def open(self) -> bool:
        """
        Open the configuration database file.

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
            self._con = sqlite3.connect(':memory:', check_same_thread=False, cached_statements=0)
            return True

        path = os.path.join(_utils.get_appdata(), 'config.db')

        save_all = not os.path.exists(path)

        global _database_path
        _database_path = path
        # no statement cache: threads share this connection (see the SQLite connector)
        self._con = sqlite3.connect(path, check_same_thread=False, cached_statements=0)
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
                cur.execute('SELECT [name] FROM sqlite_master WHERE type="table";')
                tables = [row[0] for row in cur.fetchall()]
                cur.close()

            ret = item in tables
            DEBUG('__contains__.table.SELECT:', item, ret)

            return ret

    @_check_types.do
    def __setitem__(self, key: str, value: object) -> None:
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

        :returns: Table wrapper for the requested table.
        :rtype: _ConfigTable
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
        Close the configuration database connection.
        """

        _saved.wait()

        with _lock:
            self._con.close()


class ConfigDB(type):
    """
    Metaclass that persists class attributes to configuration tables.
    """

    __db__ = _ConfigDB()
    __classes__ = []
    __callbacks__ = {}

    @_check_types.do
    def __init__(cls, name: str, bases: tuple[type, ...], dct: dict):
        """
        Register a configuration class with the metaclass registry.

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
        Bind a callback to a persisted setting name.

        :param callback: Bound method notified when the setting changes.
        :type callback: collections.abc.Callable

        :param setting_name: Setting name to observe.
        :type setting_name: str
        """

        if setting_name not in ConfigDB.__callbacks__[cls]:
            ConfigDB.__callbacks__[cls][setting_name] = []

        for ref in ConfigDB.__callbacks__[cls][setting_name][:]:
            cb = ref()
            if cb is None:
                ConfigDB.__callbacks__[cls][setting_name].remove(cb)
            elif callback == cb:
                break
        else:
            ref = weakref.WeakMethod(weakref, cls._remove_ref)
            ConfigDB.__callbacks__[cls][setting_name].append(ref)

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
        Load persisted values back onto the configuration class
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
                    if type(value) is not ConfigDB and not inspect.isclass(value):
                        cls.__table__[key] = value

    @_check_types.do
    def _save(cls) -> None:
        """
        Persist current class attributes to the database.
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
            DEBUG('_save:', cls.__name__, cls.__table_name__, key, repr(value), '\n\n')

    @_check_types.do
    def _process_change(cls, setting_name: str) -> None:
        """
        Notify callbacks that a setting changed.

        :param setting_name: Changed setting name.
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
        Return the SQLite table name for this configuration class.

        :returns: Derived table name.
        :rtype: str
        """

        name = cls.__qualname__
        name = name.replace('Config.', '')
        return name

    @property
    @_check_types.do
    def __table__(cls) -> "_ConfigTable":
        """
        Return the table wrapper for this configuration class.

        :returns: Backing table wrapper.
        :rtype: _ConfigTable
        """

        return ConfigDB.__db__[cls.__table_name__]

    @property
    @_check_types.do
    def __persisted__(cls) -> bool:
        """
        Return whether this configuration class is stored in the database.

        The ``__qualname__`` is split on the periods and every section of it is checked. If any
        section starts with an underscore (the placeholder base classes that only exist for type
        inference, and anything nested inside one) the whole class is skipped everywhere: no
        table and no rows are made for it.

        :returns: ``False`` when any section of the qualified name starts with an underscore.
        :rtype: bool
        """

        for section in cls.__qualname__.split('.'):
            if section.startswith('_'):
                return False

        return True

    @_check_types.do
    def __getitem__(cls, item: str) -> object:
        """
        Return a configuration attribute by key.

        :param item: Setting name.
        :type item: str

        :returns: Stored attribute value.
        :rtype: UNKNOWN
        """

        DEBUG('__getitem__:', cls.__table_name__, cls.__name__, item)
        value = getattr(cls, item)

        return value

    @_check_types.do
    def __getattribute__(cls, item: str) -> object:
        """
        Fetch an attribute, falling back to persisted table values.

        :param item: Attribute name.
        :type item: str

        :returns: Attribute value.
        :rtype: UNKNOWN

        :raises AttributeError: If the attribute is not defined anywhere.
        """

        if item.startswith('_'):
            return type.__getattribute__(cls, item)

        try:
            value = type.__getattribute__(cls, item)
            DEBUG('type.__getattribute__:', cls.__table_name__, cls.__name__, item, repr(value), '\n')
            return value
        except AttributeError:
            pass

        if cls.__persisted__ and item in cls.__table__:
            value = cls.__table__[item]
            DEBUG('__getattribute__:', cls.__table_name__, cls.__name__, item, repr(value), '\n')

            return value

        raise AttributeError(item)

    @_check_types.do
    def __setitem__(cls, key: str, value: object) -> None:
        """
        Assign a configuration attribute by key.

        :param key: Setting name.
        :type key: str

        :param value: Value to store.
        :type value: UNKNOWN
        """

        DEBUG('__setitem__:', cls.__table_name__, cls.__name__, key, repr(value))

        setattr(cls, key, value)

    @_check_types.do
    def __setattr__(cls, key: str, value: object) -> None:
        """
        Assign and persist a configuration attribute.

        :param key: Attribute name.
        :type key: str

        :param value: Value to store.
        :type value: UNKNOWN
        """

        if key.startswith('_'):
            type.__setattr__(cls, key, value)

        else:
            DEBUG('__setattr__:', cls.__table_name__, cls.__name__, key, repr(value), '\n')
            type.__setattr__(cls, key, value)

            if cls.__persisted__:
                cls.__table__[key] = value

            cls._process_change(key)

    @_check_types.do
    def __delitem__(cls, key: str) -> None:
        """
        Delete a configuration attribute by key.

        :param key: Setting name.
        :type key: str
        """

        delattr(cls, key)

    @_check_types.do
    def __delattr__(cls, item: str) -> None:
        """
        Delete a configuration attribute and its persisted value.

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
        Open the config database and load all registered classes.
        """

        save_all = ConfigDB.__db__.open()

        for cls in ConfigDB.__classes__:
            cls._load(save_all)

    @staticmethod
    @_check_types.do
    def close() -> None:
        """
        Save all registered configuration classes and close the database.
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

    These are placeholders. They are only here so type inference knows what each setting is
    (and which sections and sub-sections every editor has); every editor class below overrides
    them with its own values, and its sections and sub-sections build on the ones in here.
    Nothing in this class is persisted.
    """

    background_color: list[float] = [0.0, 0.0, 0.0, 0.0]
    selected_color: list[float] = [0.0, 0.0, 0.0, 0.0]

    class lighting(metaclass=ConfigDB):
        """
        Placeholder for the lighting settings every editor has.
        """

        position: list[float] = [0.0, 0.0, 0.0]
        ambient: list[float] = [0.0, 0.0, 0.0, 0.0]
        diffuse: list[float] = [0.0, 0.0, 0.0, 0.0]
        specular: list[float] = [0.0, 0.0, 0.0, 0.0]

    class renderer(metaclass=ConfigDB):
        """
        Placeholder for the renderer settings every editor has.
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
        Placeholder for the drag_handler settings every editor has.
        """

        mode: str = ''

    class rotation_handler(metaclass=ConfigDB):
        """
        Placeholder for the rotation_handler settings every editor has.
        """

        diameter_scale: float = 0.0
        tube_diameter_scale: float = 0.00
        y_color: list[float] = [0.0, 0.0, 0.0, 0.0]
        outer_ring_color: list[float] = [0.0, 0.0, 0.0, 0.0]

    class virtual_canvas(metaclass=ConfigDB):
        width: int = 0
        height: int = 0

    class floor(metaclass=ConfigDB):
        enable: bool = False
        ground_height: float = 0.0
        enable_floor_lock: bool = False

        class reflections:
            enable: bool = False
            strength: float = 0.0

    class keyboard_settings(metaclass=ConfigDB):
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
        class rotate:
            mouse: int | None = MOUSE_NONE
            up_key: int | None = None
            down_key: int | None = None
            left_key: int | None = None
            right_key: int | None = None
            sensitivity: float = 0.0

        class pan_tilt:
            mouse: int | None = MOUSE_NONE
            up_key: int | None = None
            down_key: int | None = None
            left_key: int | None = None
            right_key: int | None = None
            sensitivity: float = 0.0

        class truck_pedestal:
            mouse: int | None = MOUSE_NONE
            up_key: int | None = None
            down_key: int | None = None
            left_key: int | None = None
            right_key: int | None = None
            sensitivity: float = 0.0
            speed: float = 0.0

        class walk:
            mouse: int | None = MOUSE_NONE
            forward_key: int | None = None
            backward_key: int | None = None
            left_key: int | None = None
            right_key: int | None = None
            sensitivity: float = 0.0
            speed: float = 0.0

        class dolly:
            mouse: int | None = MOUSE_NONE
            in_key: int | None = None
            out_key: int | None = None
            sensitivity: float = 0.0

        class zoom:
            mouse: int | None = MOUSE_NONE
            in_key: int | None = None
            out_key: int | None = None
            sensitivity: float = 0.0

        class reset:
            key: int | None = None
            mouse: int | None = MOUSE_NONE


class Config(metaclass=ConfigDB):
    """
    Root container for persisted application settings.
    """

    class ray_trace(metaclass=ConfigDB):
        """
        Ray-tracing renderer defaults and quality presets.
        """

        enable_reflections = True
        enable_depth_of_field = True

        # Render the 3D editor's own background colour and floor instead of the background settings
        # below (which then apply to nothing but reflections' fallback).
        match_viewport = True

        # Passes per pixel. Each looks through a different point inside the pixel and the passes are
        # averaged, which anti-aliases edges and evens out the floor; 1 is a single pass at the pixel centre.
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
            """

            color1 = [0.18, 0.20, 0.22]
            color2 = [0.18, 0.20, 0.22]

            enable_gradient = True

        class environment_map(metaclass=ConfigDB):
            """
            Environment-map settings for ray tracing.
            """

            enable = True
            generate = True
            path = ''

        class shadows(metaclass=ConfigDB):
            """
            Shadow settings for ray tracing.
            """

            enable = True
            softness = 1.0

        class ambient_occlusion(metaclass=ConfigDB):
            """
            Ambient occlusion settings for ray tracing.
            """

            enable = False
            samples = 8.0
            radius = 0.5

        class lighting(metaclass=ConfigDB):
            """
            Light source defaults for ray tracing.
            """

            ambient_intensity = 0.2

            # A white light at the camera, in addition to ``lights``. The default light below sits at
            # the origin, which is usually inside or under the model and leaves everything dark.
            camera_light = True
            lights = [
                {
                    'position': [0.0, 0.0, 0.0],
                    'intensity': 1.0,
                    'color': [1.0, 1.0, 1.0],
                }
            ]

    class editor_schematic(_ConfigEditorBase):
        # Selection highlight material color -- mirrors
        # Config.editor_3d.selected_color's role exactly.
        background_color = [0.60, 0.60, 0.60, 1.0]
        selected_color = [0.2, 0.6, 0.2, 0.25]

        class lighting(_ConfigEditorBase.lighting):
            position = [100.0, 100.0, 100.0]
            ambient = [0.6, 0.6, 0.6, 1.0]
            diffuse = [0.8, 0.8, 0.8, 1.0]
            specular = [1.0, 1.0, 1.0, 1.0]

        class renderer(_ConfigEditorBase.renderer):
            smooth_housings = False
            smooth_wires = True
            smooth_terminals = False
            smooth_notes = False
            smooth_transitions = True
            smooth_splices = True
            smooth_wire_markers = True

        class layout(metaclass=ConfigDB):
            """
            Orthogonal auto-router geometry (mm) --
            wire_routing.routing/reroute, objects_schematic.auto_arrange.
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
            mode = ''

        class rotation_handler(_ConfigEditorBase.rotation_handler):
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
            width = 1920
            height = 1080

        class floor(_ConfigEditorBase.floor):
            enable = True
            ground_height = 0.0
            enable_floor_lock = True

            snap = False

            target_dot_pixel_spacing = 40.0
            dot_color = [0.25, 0.25, 0.25, 1.0]

            manual_snap_spacing = None

            class reflections(_ConfigEditorBase.floor.reflections):
                enable = False
                strength = 50.0

        class keyboard_settings(_ConfigEditorBase.keyboard_settings):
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
            class rotate(_ConfigEditorBase.input.rotate):
                mouse = None
                up_key = None
                down_key = None
                left_key = None
                right_key = None
                sensitivity = 0.0

            class pan_tilt(_ConfigEditorBase.input.pan_tilt):
                mouse = None
                up_key = None
                down_key = None
                left_key = None
                right_key = None
                sensitivity = 0.0

            class truck_pedestal(_ConfigEditorBase.input.truck_pedestal, metaclass=ConfigDB):
                mouse = MOUSE_LEFT | MOUSE_REVERSE_X_AXIS
                up_key = ord('8')
                down_key = ord('2')
                left_key = ord('4')
                right_key = ord('6')
                sensitivity = 0.2
                speed = 1.0

            class walk(_ConfigEditorBase.input.walk):
                mouse = None
                forward_key = None
                backward_key = None
                left_key = None
                right_key = None
                sensitivity = 0.0
                speed = 0.0

            class dolly(_ConfigEditorBase.input.dolly):
                mouse = None
                in_key = None
                out_key = None
                sensitivity = 0.0

            class zoom(_ConfigEditorBase.input.zoom, metaclass=ConfigDB):
                mouse = MOUSE_WHEEL  # | MOUSE_REVERSE_WHEEL_AXIS
                in_key = 16777235
                out_key = 16777237
                sensitivity = 8.0

            class reset(_ConfigEditorBase.input.reset, metaclass=ConfigDB):
                key = 16777232
                mouse = MOUSE_NONE

        class colors(metaclass=ConfigDB):
            """
            Part colours for the 2D schematic editor.
            """

            housing = [0.55, 0.75, 0.95, 1.0]
            housing_outline = [0.15, 0.25, 0.45, 1.0]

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

            class terminal(metaclass=ConfigDB):
                # Maximum -- a housing's own cavity_height (see
                # objects_schematic/housing.py's Housing.__init__) is
                # always derived from this value, but an individual
                # terminal may render smaller than this to fit its own
                # name inside that computed slot height.
                name_font_size = 2.0

            class free_terminal(metaclass=ConfigDB):
                """
                Fixed size of the ring glyph a free-standing (not in a
                cavity) terminal is drawn as in the 2D schematic editor --
                one shared flat ring mesh (shapes/torus.py's
                create_flat_ring_vbo), the same for every such terminal.
                """

                # Outer diameter, mm.
                diameter = 3.0

            class splice(metaclass=ConfigDB):
                """
                Fixed splice sizing for the 2D schematic editor -- a
                splice renders as the same shared sphere mesh
                objects_3d/splice.py's Splice uses (schematic2d's shader
                already does the full 3D lighting/transform before
                projecting to 2D, so there's no need for a flat-only mesh
                here).
                """

                diameter = 2.0

            class wire(metaclass=ConfigDB):
                """
                Fixed diameter (mm) for both the 2D wire itself and its
                own WireLayout drag handle -- objects_schematic/wire.py's
                Wire and objects_schematic/wire_layout.py's WireLayout both
                read this SAME value (never two separate sizes), regardless
                of the wire part's real od_mm.
                """

                diameter = 1.0

            class cavity(metaclass=ConfigDB):
                """
                Cavity sizing for the 2D schematic editor. Cavities are
                never individually drawn as boxes -- only their own name
                label. The cavity slot height itself is no longer a fixed
                config value -- see ``objects_schematic/housing.py``'s
                ``Housing.__init__``, which derives it from
                ``Config.object_sizes.terminal.name_font_size`` (the
                driving/tallest label in a slot) instead.
                """

                name_font_size = 1.5

                # mm around text when it drives box sizing (corner label
                # inset from the housing's own edges, and how far
                # Housing.get_cavity_aabb's far edge stops short of the
                # housing's own far edge to leave room for that label).
                padding = 0.75

            class housing(metaclass=ConfigDB):
                """
                Fixed housing rectangle sizing for the 2D schematic editor
                -- width is constant regardless of cavity count or terminal-
                name length; height is ``num_pins * Config.editor2d.cavity.height``.
                """

                # mm
                width = 50.0

                # housing's own name/part number/manufacturer block
                font_size = 1.5

    class editor_pegboard(_ConfigEditorBase):

        # Selection highlight material color -- mirrors
        # Config.editor_3d.selected_color's role exactly.
        background_color = [0.60, 0.60, 0.60, 1.0]
        selected_color = [0.2, 0.6, 0.2, 0.25]

        # Glow color for everything the wire selected in a wire table
        # touches (objects_pegboard/wire_highlight.py).
        wire_highlight_color = [0.2, 0.5, 1.0, 1.0]

        class lighting(_ConfigEditorBase.lighting):
            position = [100.0, 100.0, 100.0]
            ambient = [0.6, 0.6, 0.6, 1.0]
            diffuse = [0.8, 0.8, 0.8, 1.0]
            specular = [1.0, 1.0, 1.0, 1.0]

        class renderer(_ConfigEditorBase.renderer):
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
            mode = ''

        class rope_pull(metaclass=ConfigDB):
            # Master switch for the peg-board rope-pull solver. Off, a drag
            # is limited only by each touching chain's own 3D length
            # (the older per-edge budget clamp) -- nothing else is pulled
            # and no waypoints are added, removed or re-solved.
            enabled = True

            # Write one log line for every decision the solver makes (which chain,
            # which end, pulled / pushed / bends, which node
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
            width = 1920
            height = 1080

        class floor(_ConfigEditorBase.floor):
            enable = True
            ground_height = 0.0
            enable_floor_lock = True

            snap = False

            target_dot_pixel_spacing = 40.0
            dot_color = [0.25, 0.25, 0.25, 1.0]

            manual_snap_spacing = None

            class reflections(_ConfigEditorBase.floor.reflections):
                enable = False
                strength = 50.0

        class keyboard_settings(_ConfigEditorBase.keyboard_settings):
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

            class rotate(_ConfigEditorBase.input.rotate):
                mouse = None
                up_key = None
                down_key = None
                left_key = None
                right_key = None
                sensitivity = 0.0

            class pan_tilt(_ConfigEditorBase.input.pan_tilt):
                mouse = None
                up_key = None
                down_key = None
                left_key = None
                right_key = None
                sensitivity = 0.0

            class truck_pedestal(_ConfigEditorBase.input.truck_pedestal, metaclass=ConfigDB):
                mouse = MOUSE_LEFT | MOUSE_REVERSE_X_AXIS
                up_key = ord('8')
                down_key = ord('2')
                left_key = ord('4')
                right_key = ord('6')
                sensitivity = 0.2
                speed = 1.0

            class walk(_ConfigEditorBase.input.walk):
                mouse = None
                forward_key = None
                backward_key = None
                left_key = None
                right_key = None
                sensitivity = 0.0
                speed = 0.0

            class dolly(_ConfigEditorBase.input.dolly):
                mouse = None
                in_key = None
                out_key = None
                sensitivity = 0.0

            class zoom(_ConfigEditorBase.input.zoom, metaclass=ConfigDB):
                mouse = MOUSE_WHEEL  # | MOUSE_REVERSE_WHEEL_AXIS
                in_key = 16777235
                out_key = 16777237
                sensitivity = 8.0

            class reset(_ConfigEditorBase.input.reset, metaclass=ConfigDB):
                key = 16777232
                mouse = MOUSE_NONE

        class table(metaclass=ConfigDB):
            """
            Excel-like wire-table overlay settings.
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
        background_color = [0.20, 0.20, 0.20, 1.0]
        selected_color = [0.2, 0.6, 0.2, 0.25]

        class lighting(_ConfigEditorBase.lighting):
            position = [100.0, 100.0, 100.0]
            ambient = [0.4, 0.4, 0.4, 1.0]
            diffuse = [0.8, 0.8, 0.8, 1.0]
            specular = [1.0, 1.0, 1.0, 1.0]

        class renderer(_ConfigEditorBase.renderer):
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
            enable = True
            color = [1.0, 0.4, 0.4, 1.0]
            radius = 0.5

        class drag_handler(_ConfigEditorBase.drag_handler):
            mode = ''

        class rotation_handler(_ConfigEditorBase.rotation_handler):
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
            width = 1920
            height = 1080

        class floor(_ConfigEditorBase.floor):
            enable = True
            ground_height = 0.0
            size = 2000
            enable_floor_lock = True

            class grid(metaclass=ConfigDB):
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

            class reflections(_ConfigEditorBase.floor.reflections, metaclass=ConfigDB):
                enable = True
                strength = 50.0

        class keyboard_settings(_ConfigEditorBase.keyboard_settings):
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

            class rotate(_ConfigEditorBase.input.rotate, metaclass=ConfigDB):
                mouse = MOUSE_MIDDLE
                up_key = ord('w')
                down_key = ord('s')
                left_key = ord('a')
                right_key = ord('d')
                sensitivity = 0.4

            class pan_tilt(_ConfigEditorBase.input.pan_tilt, metaclass=ConfigDB):
                mouse = MOUSE_LEFT
                up_key = ord('o')
                down_key = ord('l')
                left_key = ord('k')
                right_key = ord(';')
                sensitivity = 0.2

            class truck_pedestal(_ConfigEditorBase.input.truck_pedestal, metaclass=ConfigDB):
                mouse = MOUSE_RIGHT
                up_key = ord('8')
                down_key = ord('2')
                left_key = ord('4')
                right_key = ord('6')
                sensitivity = 0.2
                speed = 1.0

            class walk(_ConfigEditorBase.input.walk, metaclass=ConfigDB):
                mouse = MOUSE_WHEEL | MOUSE_REVERSE_X_AXIS | MOUSE_REVERSE_Y_AXIS
                forward_key = 16777235
                backward_key = 16777237
                left_key = 16777234
                right_key = 16777236
                sensitivity = 1.0
                speed = 5.0

            class dolly(_ConfigEditorBase.input.dolly, metaclass=ConfigDB):
                mouse = MOUSE_WHEEL
                in_key = None
                out_key = None
                sensitivity = 5.0

            class zoom(_ConfigEditorBase.input.zoom, metaclass=ConfigDB):
                mouse = MOUSE_NONE  # | MOUSE_REVERSE_WHEEL_AXIS
                in_key = 43
                out_key = 45
                sensitivity = 5.0

            class reset(_ConfigEditorBase.input.reset, metaclass=ConfigDB):
                key = 16777232
                mouse = MOUSE_NONE

        class headlight(metaclass=ConfigDB):
            """
            Headlight settings for the 3D editor camera.
            """

            enable = True
            cutoff = 8.0
            dissipate = 50.0
            color = [0.6, 0.6, 0.4, 0.8]

        class axis_overlay(metaclass=ConfigDB):
            """
            Axis overlay visibility and placement settings.
            """

            is_visible = True
            size = None
            position = None

    class bundle(metaclass=ConfigDB):
        """
        Bundle diameter calculation -- shared by both the 3D and
        peg-board views (a bundle's own physical diameter is a single
        project fact, not a per-view rendering choice).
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
            Shared floor for the two skeleton-routing standoff distances
            that BUNDLE_DESIGN.md 2.7 says use "the same floor logic":
            a wire guard's distance from the bundle end it is attached
            to, and a housing's breakout point's distance from the back
            of the housing. Both are the larger of guard_distance_min_mm
            and a bundle's own diameter times guard_distance_diameter_
            multiple -- see handlers.wire_routing_handler.guard_distance.
            Placeholder values, not yet tuned against a real project
            (same caveat as editor_pegboard.rope_pull's own placeholders).
            """

            guard_distance_min_mm = 10.0
            guard_distance_diameter_multiple = 2.0

    class logging(metaclass=ConfigDB):
        """
        Logging destinations and verbosity settings.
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
        How the OpenGL surfaces are created (``gl/surface_format.py``);
        edited in Preferences > Graphics.

        Every one of these is read once, when the application starts and
        builds the default ``QSurfaceFormat`` (``App._init``) or when a
        canvas is created (``texture_format``): a change needs a restart.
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
        Qt-level interface behaviour, edited in Preferences > Appearance and
        Preferences > Pointer and Touch; applied by ``qt_settings.py``.

        What is read once, before the Qt application object exists, is
        marked (startup): a change needs a restart. Everything else is
        applied again as soon as Preferences is closed with OK or Apply.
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
            Function-call debug logging settings.
            """

            log_args = False
            log_duration = False

        class database(metaclass=ConfigDB):
            """
            SQL query profiling toggle.

            When enabled, ``SQLConnector`` accumulates per-statement call
            counts and timing (keyed by normalized SQL text, literals
            stripped) instead of doing nothing extra per query. Read it back
            with ``connector.dump_query_profile()``.
            """
            profile_queries = False

        class memory(metaclass=ConfigDB):
            """
            Live memory-diagnostics toggle.

            When enabled, starts ``tracemalloc`` at process launch plus a
            localhost-only debug listener (see
            :mod:`harness_designer.memory_diagnostics`) that answers
            on-demand queries from an external client: current Python
            allocation sites (``tracemalloc``), a live object census by type
            (``pympler``), object-count growth since the last query
            (``objgraph``), every live thread's current call stack
            (``stacks``), OS-reported process memory vs what tracemalloc can
            actually see (``rss``), a heap snapshot saved to
            ``snapshot_dir`` for later offline diffing (``heap_snapshot``),
            and known application cache sizes (VBO arenas, etc). Left off,
            this is a single boolean check at startup and costs nothing
            else.
            """
            enabled = False
            tracemalloc_frames = 25
            listener_port = 47441
            snapshot_dir = os.path.join(_utils.get_appdata(), 'memory_snapshots')

        class performance(metaclass=ConfigDB):
            """
            Render-performance HUD shown in the upper right corner of every
            GL canvas (see ``gl/canvas_base/stats_overlay.py``).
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
            """

            # Create the OpenGL contexts as debug contexts and send the
            # driver's own messages (errors, deprecated calls, performance
            # warnings) to the log (``gl/canvas_base/canvas_base.py``
            # ``_attach_debug_logger``). Read once when the application
            # starts, building the default QSurfaceFormat in
            # ``gl/surface_format.py``: a change needs a restart.
            debug_context = False

        class rendering3d(metaclass=ConfigDB):
            """3D debug rendering overlays and colours."""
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

            # RGBA, the outline a selected wire / bundle / cable casts on the floor (gl/floor_outline.py), and a
            # selected object's footprint rectangle
            floor_projection_color = [1.0, 0.4, 0.4, 0.8]

            # Width (mm) of the line of that outline: fixed, whatever the diameter of the wire / bundle / cable
            floor_projection_width = 0.5

            # Diameter (mm) of the AABB/OBB edge cylinders and corner spheres
            box_edge_diameter = 0.1

    class colors(metaclass=ConfigDB):
        """Colour customisation settings."""
        custom_colors = ''

        class add_object(metaclass=ConfigDB):
            """Highlight colours used while adding objects."""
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
        model_watchdog_timeout = 120

    class database(metaclass=ConfigDB):
        """Database backend selection and connection defaults."""
        connector = CONNECTOR_SQLITE

        class maintenance(metaclass=ConfigDB):
            """Database maintenance batch settings."""
            point_batch_size = 50

        class sqlite(metaclass=ConfigDB):
            """SQLite backend settings."""
            database_path = os.path.join(_utils.get_appdata(), 'harness_designer.db')

        class mysql(metaclass=ConfigDB):
            """MySQL backend connection settings."""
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

            # optional pymysql.constants.CLIENT flags, on top of the ones PyMySQL always sets
            extra_client_flags = 0
            sql_mode = []

            database_name = 'harness_designer'
            recent_projects = []
            recent_users = []

            class settings_dialog(metaclass=ConfigDB):
                """Window geometry for the MySQL settings dialog."""
                size = (950, 950)
                pos = (0, 0)

    class mainframe(metaclass=ConfigDB):
        """Main window geometry and docking layout settings."""
        theme = 'Dark'
        position = None
        size = None

        tab_location = 2

        # QtWidgets.QTabWidget.TabShape.Rounded
        # QtWidgets.QTabWidget.TabShape.Triangular
        tab_shape = 0
        ui_perspective = (
            b'\x00\x00\x00\xFF\x00\x00\x00\x00\xFD\x00\x00\x00\x01\x00\x00\x00'
            b'\x01\x00\x00\x06\x47\x00\x00\x02\xF2\xFC\x02\x00\x00\x00\x02\xFC'
            b'\x00\x00\x00\x58\x00\x00\x02\x2E\x00\x00\x01\x21\x00\x08\x00\x15'
            b'\xFC\x01\x00\x00\x00\x02\xFC\x00\x00\x00\x4A\x00\x00\x04\x7F\x00'
            b'\x00\x00\x47\x01\x00\x00\x17\xFA\x00\x00\x00\x00\x02\x00\x00\x00'
            b'\x03\xFB\x00\x00\x00\x12\x00\x65\x00\x64\x00\x69\x00\x74\x00\x6F'
            b'\x00\x72\x00\x5F\x00\x33\x00\x64\x01\x00\x00\x00\x00\xFF\xFF\xFF'
            b'\xFF\x00\x00\x00\x16\x00\xFF\xFF\xFF\xFB\x00\x00\x00\x12\x00\x65'
            b'\x00\x64\x00\x69\x00\x74\x00\x6F\x00\x72\x00\x5F\x00\x32\x00\x64'
            b'\x01\x00\x00\x00\x00\xFF\xFF\xFF\xFF\x00\x00\x00\x16\x00\xFF\xFF'
            b'\xFF\xFB\x00\x00\x00\x1E\x00\x65\x00\x64\x00\x69\x00\x74\x00\x6F'
            b'\x00\x72\x00\x5F\x00\x70\x00\x65\x00\x67\x00\x62\x00\x6F\x00\x61'
            b'\x00\x72\x00\x64\x01\x00\x00\x00\x00\xFF\xFF\xFF\xFF\x00\x00\x00'
            b'\x16\x00\xFF\xFF\xFF\xFC\x00\x00\x04\xD2\x00\x00\x01\xBF\x00\x00'
            b'\x00\xEA\x00\x08\x00\x17\xFA\x00\x00\x00\x00\x02\x00\x00\x00\x05'
            b'\xFB\x00\x00\x00\x14\x00\x65\x00\x64\x00\x69\x00\x74\x00\x6F\x00'
            b'\x72\x00\x5F\x00\x6F\x00\x62\x00\x6A\x01\x00\x00\x00\x00\xFF\xFF'
            b'\xFF\xFF\x00\x00\x00\x28\x00\xFF\xFF\xFF\xFB\x00\x00\x00\x1C\x00'
            b'\x6F\x00\x62\x00\x6A\x00\x65\x00\x63\x00\x74\x00\x5F\x00\x62\x00'
            b'\x72\x00\x6F\x00\x77\x00\x73\x00\x65\x00\x72\x01\x00\x00\x00\x00'
            b'\xFF\xFF\xFF\xFF\x00\x00\x00\x74\x00\xFF\xFF\xFF\xFB\x00\x00\x00'
            b'\x1C\x00\x65\x00\x64\x00\x69\x00\x74\x00\x6F\x00\x72\x00\x5F\x00'
            b'\x63\x00\x69\x00\x72\x00\x63\x00\x75\x00\x69\x00\x74\x01\x00\x00'
            b'\x00\x00\xFF\xFF\xFF\xFF\x00\x00\x01\x21\x00\x08\x00\x15\xFB\x00'
            b'\x00\x00\x1E\x00\x65\x00\x64\x00\x69\x00\x74\x00\x6F\x00\x72\x00'
            b'\x5F\x00\x61\x00\x73\x00\x73\x00\x65\x00\x6D\x00\x62\x00\x6C\x00'
            b'\x79\x01\x00\x00\x00\x00\xFF\xFF\xFF\xFF\x00\x00\x00\x16\x00\xFF'
            b'\xFF\xFF\xFB\x00\x00\x00\x14\x00\x6C\x00\x6F\x00\x67\x00\x5F\x00'
            b'\x76\x00\x69\x00\x65\x00\x77\x00\x65\x00\x72\x01\x00\x00\x00\x00'
            b'\xFF\xFF\xFF\xFF\x00\x00\x00\x62\x00\xFF\xFF\xFF\xFB\x00\x00\x00'
            b'\x12\x00\x65\x00\x64\x00\x69\x00\x74\x00\x6F\x00\x72\x00\x5F\x00'
            b'\x64\x00\x62\x01\x00\x00\x02\x8F\x00\x00\x00\xBB\x00\x00\x00\x86'
            b'\x00\xFF\xFF\xFF\x00\x00\x00\x00\x00\x00\x02\xF2\x00\x00\x00\x04'
            b'\x00\x00\x00\x04\x00\x00\x00\x08\x00\x00\x00\x08\xFC\x00\x00\x00'
            b'\x03\x00\x00\x00\x00\x00\x00\x00\x02\x00\x00\x00\x24\x00\x73\x00'
            b'\x65\x00\x74\x00\x74\x00\x69\x00\x6E\x00\x67\x00\x73\x00\x33\x00'
            b'\x64\x00\x5F\x00\x74\x00\x6F\x00\x6F\x00\x6C\x00\x62\x00\x61\x00'
            b'\x72\x03\x00\x00\x00\x00\xFF\xFF\xFF\xFF\x00\x00\x00\x00\x00\x00'
            b'\x00\x00\x00\x00\x00\x20\x00\x70\x00\x65\x00\x67\x00\x62\x00\x6F'
            b'\x00\x61\x00\x72\x00\x64\x00\x5F\x00\x74\x00\x6F\x00\x6F\x00\x6C'
            b'\x00\x62\x00\x61\x00\x72\x03\x00\x00\x01\x81\x00\x00\x01\x71\x00'
            b'\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x01\x00\x00\x00\x01\x00'
            b'\x00\x00\x1E\x00\x67\x00\x65\x00\x6E\x00\x65\x00\x72\x00\x61\x00'
            b'\x6C\x00\x5F\x00\x74\x00\x6F\x00\x6F\x00\x6C\x00\x62\x00\x61\x00'
            b'\x72\x03\x00\x00\x00\x00\xFF\xFF\xFF\xFF\x00\x00\x00\x00\x00\x00'
            b'\x00\x00\x00\x00\x00\x02\x00\x00\x00\x03\x00\x00\x00\x1C\x00\x65'
            b'\x00\x64\x00\x69\x00\x74\x00\x6F\x00\x72\x00\x5F\x00\x74\x00\x6F'
            b'\x00\x6F\x00\x6C\x00\x62\x00\x61\x00\x72\x01\x00\x00\x00\x00\xFF'
            b'\xFF\xFF\xFF\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x18\x00'
            b'\x6E\x00\x6F\x00\x74\x00\x65\x00\x5F\x00\x74\x00\x6F\x00\x6F\x00'
            b'\x6C\x00\x62\x00\x61\x00\x72\x01\x00\x00\x01\xFC\xFF\xFF\xFF\xFF'
            b'\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x1C\x00\x6F\x00\x62'
            b'\x00\x6A\x00\x65\x00\x63\x00\x74\x00\x5F\x00\x74\x00\x6F\x00\x6F'
            b'\x00\x6C\x00\x62\x00\x61\x00\x72\x01\x00\x00\x02\x87\xFF\xFF\xFF'
            b'\xFF\x00\x00\x00\x00\x00\x00\x00\x00')

    class project(metaclass=ConfigDB):
        """Project-level defaults such as recent locations."""
        last_project = None
        model_dir = _utils.get_documents()

    class part_search(metaclass=ConfigDB):
        """Search-history for ui/dialogs/part_search.py's
        SearchDialog. `history` is a dict of table name -> list of past
        search-box strings (most-recent-last, capped at 50, no
        duplicates -- see part_search.py's record_search())."""
        history = {}

    class plugins(metaclass=ConfigDB):
        """Which plugins the user turned on in Settings > Plugins, by plugin id
        (the plugin's folder name). Read and written by
        plugins/manager.py's PluginManager; a plugin that is turned on is
        loaded (and its libraries installed) at start-up. `settings` is
        plugin id -> that plugin's own settings dict (plugins/storage.py);
        never a secret: API keys stay in the system credential store."""
        enabled = []
        settings = {}
        # the on-by-default plugins that have been turned on once already
        defaults_applied = []

    class model_processing(metaclass=ConfigDB):
        """Settings for the STEP/IGES/mesh import pipeline
        (process/model_process.py)."""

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

Config.open()
