# © 2025-2026 Kevin G. Schlosser

"""
A wrapper for Qt objects that is only used on the main thread and raises anywhere else.

**NOT USED ANYWHERE. This module is kept on file for the day the application
hits a thread boundary that the conventions below do not cover. Nothing imports
it. It has only been tried from source (never compiled with Cython) and has to be
tested every way we can think of before the first real use.**

The rule
--------
Only the main thread may use a Qt object. Qt does no thread checking, so a breach does
not raise: it shows up later as an access violation, and only on the platform and
timing where it happens. The proxy does not move a call to the right thread: the
caller is responsible for being on the main thread. It only **checks**, and raises
:class:`NotMainThreadError` (a :class:`QtProxyException`, which is a plain
``Exception``, so it is not caught by the ``RuntimeError`` handlers that deal with a
deleted C++ object) on any other thread.
A proxy whose Qt object is gone (``deleteLater()`` was called through it, or Qt deleted it:
``bool(proxy)`` is ``False``) does not raise from its methods: each does ``if not self:``,
logs, stashes a caught :class:`ObjectDeletedError` in ``__error__`` for the caller to
collect with ``__pop_exception__()``, and returns ``None`` (``0`` for ``len``, ``False``
for ``in``, nothing to iterate). Fetching an attribute (``__getattr__``) and passing a
dead proxy as an argument still raise :class:`ObjectDeletedError`.
A stashed exception carries no ``__traceback__`` (it would hold the frame that holds the proxy: a
cycle); the stack of the failing call is kept as TEXT in a note instead (``err.add_note``), so
``raise SomeError from proxy.__error__`` on the calling thread prints the cause with the
main-thread stack and its own stack.
What is checked: every attribute read, write and delete, ``len``, ``[]``, ``in``,
iteration, calling a Qt function (also one fetched earlier), and making a proxy. What is not
(because it never touches the Qt object): ``repr``, ``dir``, ``bool``, ``isinstance``,
and freeing a proxy.

One class
---------
:class:`QtProxy` is the only proxy class and it holds the Qt object. Its metaclass
(:class:`QtProxyMeta`) controls the instances: ``QtProxy(qt_object)`` takes the Qt
object, looks ``id(qt_object)`` up in the cache and returns the proxy that already
holds that object, else makes one. So there is **one proxy for each Qt object** and
``is`` is the identity test. A hit counts only if ``proxy.__raw__ is qt_object``: two
objects that are alive at the same time never share an ``id``, and a live proxy holds
its object, so the address of a live entry cannot belong to another object.

The proxy's own names are dunders (its slots ``__raw__``, ``__type__``, ``__error__``) and
``deleteLater``; the conversion of arguments and results (a proxy to its Qt object and
back, through lists, tuples and dicts) is done by the module's ``_iter_*_in`` and
``_iter_*_out`` functions. Writing one of the proxy's own slots never reaches the Qt
object (``__setattr__`` checks ``__slots__`` first). The one other class is ``_ProxyRef``, a ``weakref.ref`` that carries the
``id`` of the Qt object: when the last reference to a proxy goes, its callback uses
that id to delete the entry from the cache. The proxy is the only thing it ends:
**the Qt object is not destroyed** when a proxy is, because Qt may still use it. The
proxy only stops holding its reference to it. An object that is to go is deleted with
``deleteLater()`` by the code that wants it gone.

What the proxy does
-------------------
* ``__getattr__(name)`` gets the attribute from the Qt object and looks at what it
  is. A **function** comes back as a small wrapper function (a closure): when it
  is called it checks the thread and that the object is not deleted, a proxy among the
  arguments is replaced by its Qt object, the Qt function is called, and the result is
  wrapped by its type. A **property or plain
  attribute** is wrapped by its type the same way. A Qt object (or the signal of
  one) becomes a proxy; a list, tuple or dict is copied with its Qt objects
  wrapped; anything else (numbers, strings, ``None``, enums, value types such as
  ``QPoint`` and ``QColor``) is returned as it is.
* ``__setattr__(name, value)`` replaces a proxy in ``value`` (or in a list, tuple or
  dict) by its Qt object and sets that on the Qt object.
* A signal is a proxy of the signal instance, so ``proxy.clicked.connect(slot)`` goes
  through the same two steps.

Deleting a Qt object
--------------------
``proxy.deleteLater()`` is the proxy's own method (not looked up on the Qt object, so a
Qt class with a different ``deleteLater`` would be shadowed; none has: it is
``QObject``'s). It calls the Qt object's ``deleteLater`` and then sets the proxy's
``__raw__`` to ``None``, so the proxy no longer holds the object and ``bool(proxy)`` is
``False``; every later use of it is handled as above. Qt documents ``deleteLater`` as thread safe, so it
has no thread check and may be called on any thread; the object is destroyed by the
event loop of its own thread. If the Qt object has no ``deleteLater`` (the signal of an
object) it returns and the proxy is untouched; if the call itself fails (the C++ object
is already gone) it is handled like any failed call (below) and the proxy keeps the
object. A proxy that is simply dropped never deletes anything, so a proxy made for one
operation in a local scope can fall off without touching the Qt object, while the code
that is done with an object calls ``deleteLater()`` first. Wrapping the same Qt object
again after ``deleteLater`` (it is alive until the event loop runs) makes a new proxy: a
deleted proxy no longer holds the object it could be compared with.

A failing call does not raise
-----------------------------
Only the call to the Qt function is inside a ``try`` (not finding the function, not
wrapping the result). If it raises (wrong arguments, a Qt object that is gone and the
like) the exception is logged with its traceback (``logger.traceback``), is kept in the
proxy's ``__error__``, and the call returns ``None``: an error in one call must not
stop the application. The caller, which is often a function run later with
``CallAfter`` and so cannot be handed a return value or an exception, looks at the
proxy afterwards::

    CallAfter(proxy.setText, 'a', 'b')          # wrong arguments: logged, nothing raised
    ...
    err = proxy.__pop_exception__()             # returns the exception and clears it
    if err is not None:
        raise SomeError('could not set the text') from err   # chained to it
        # ...or look at ``err`` and react some other way

One proxy per Qt object means ``__error__`` is shared by everyone who holds the
proxy and the last failure wins (the log has them all). A successful call does not
clear it. The stored exception has no traceback (it is dropped after logging: a traceback
holds the frames, which hold the proxy, which holds the exception, a reference cycle
that only a collection frees); the log has it. Only calls of Qt functions are caught: an unknown name still raises
``AttributeError`` (``hasattr`` depends on it), and the thread check, attribute
writes, ``len``, ``[]``, ``in`` and iteration still raise what they raise.

Using it
--------
::

    proxy = qt_proxy.QtProxy(label)         # main thread only
    proxy.setText('hello')                  # main thread only
    size = proxy.size()                     # a QSize: plain data, comes back as is
    parent = proxy.parent()                 # a proxy of the parent
    proxy.parent() is proxy.parent()        # True: one proxy per Qt object

``isinstance(proxy, QtWidgets.QLabel)`` is true (``__class__`` reports the Qt type,
which is stored when the proxy is made), and ``repr`` never touches the Qt object.

The cache
---------
A plain ``dict`` (``QtProxyMeta._registry``) under a re-entrant lock maps
``id(qt_object)`` to a ``_ProxyRef``. The callback runs on whichever thread frees the
proxy, and only once the proxy is really dead: it removes just that entry, and only
if the entry still is that very reference (the address of a freed Qt object can be
reused by a new object whose proxy has already replaced the entry). The lock is
re-entrant because that thread can already be inside it (a free can be started by a
collection that an allocation triggers), and is a leaf lock: nothing is called or
waited for while it is held.

Garbage collection (found while testing, read this before using it)
-------------------------------------------------------------------
A proxy holds the only reference to a Qt object that Python code may have, so when
the proxy is freed the reference to the Qt object goes with it, on the thread that
frees the proxy. Without a collection on a worker, the free-threaded runtime hands
the last reference of an object back to the thread that created it, which is the main
thread (measured, not documented). But Python's collector runs on **whichever thread
triggers it**, and when that is a worker the Qt objects suffer:

* with ``gc.collect()`` or an automatic collection on a worker, up to a quarter
  of the Python-subclass Qt objects dropped by workers were never freed, and
  ``__del__`` of the Python subclasses ran on the worker (up to 72 of 300); with
  200 last-reference proxies freed by workers that also collected, only 53 to 95
  were destroyed (all on the main thread, the rest stranded);
* with automatic collection switched off (``gc.disable()``) and ``gc.collect()``
  called only on the main thread, every Qt object was freed on the main thread,
  every time, with or without proxies, in every variant tried.

So the proxy is only as safe as the collector: **no worker thread may collect**. The
application does not do that today; that is a decision for the user, see
``DATABASE_READ_CACHE_WRITE_THREAD.md`` appendix A, which also records a variant
(the weak reference also holds the Qt object and the main thread drops it) that made
200 of 200 destroyed on the main thread even with workers collecting.

What a proxy is not
-------------------
* **Not a way to use a Qt object from another thread.** Nothing is handed to the
  main thread; a call from another thread raises.
* **Not an owner.** Freeing a proxy never deletes the Qt object. Deleting is explicit:
  ``proxy.deleteLater()`` (see below).
* **Value types are not wrapped** (``_CORE_VALUE_NAMES``, ``_GUI_VALUE_NAMES``):
  ``QPoint``, ``QSize``, ``QRect``, ``QColor``, ``QByteArray``, ``QImage``,
  ``QBrush`` and the like are implicitly shared copies that Qt itself passes
  between threads. ``QPixmap``, ``QIcon``, ``QCursor``, widgets and every
  ``QObject`` are wrapped.
* **Anything callable that a Qt object holds is treated as a function**, so a Python
  callback stored as an attribute is called through the wrapper.
* **Callbacks and slots passed in as arguments are not wrapped**: a slot is
  connected as it is and runs where Qt runs it; a Qt object it receives is a real one.
* **Truthiness means alive** (``__bool__``): ``False`` when the proxy let go of its Qt
  object or Qt deleted it. It never touches the Qt object, so it has no thread check.
* **Not copyable or picklable** (``__reduce_ex__`` refuses). A list, tuple or dict
  that goes in or comes back is always a copy.
* It is plain Python on purpose: no Cython type declarations and nothing that looks
  at attributes by their C-level kind. That has not been checked compiled.

Open items before any real use
------------------------------
Free-threaded timing under load (a call through the proxy costs about 1.5 microseconds
more than a direct one, because ``__getattr__`` runs on every access); ``QtCore.Signal``
overloads (``signal[int]``); Qt classes that return a new Python wrapper on each call
(each wrapper has its own id, so its own proxy); and macOS and Linux, where nothing
here has run.
"""

import threading
import traceback
import weakref

import shiboken6
from PySide6 import QtCore, QtGui

from . import logger as _logger
from .thread_ident import MAIN_THREAD_ID


# What the proxy holds: a Qt object, or the signal of one (a ``SignalInstance`` is not a Shiboken object).
_HELD_TYPES = (shiboken6.Shiboken.Object, QtCore.SignalInstance)

# What is not a function even though it is callable: a class (an enum, a nested class) or a Qt object or signal.
_NOT_FUNCTIONS = (type,) + _HELD_TYPES

# Python values that are never a Qt object and have nothing inside: skipped by one set look-up.
_PLAIN_TYPES = frozenset((int, float, str, bool, bytes, complex, type(None)))

# Qt classes that are plain copies (implicitly shared, safe to pass between
# threads), so they are returned as they are and not wrapped. Names missing from
# the installed PySide6 are ignored.
_CORE_VALUE_NAMES = (
    'QPoint', 'QPointF', 'QSize', 'QSizeF', 'QRect', 'QRectF', 'QLine', 'QLineF',
    'QMargins', 'QMarginsF', 'QByteArray', 'QDate', 'QTime', 'QDateTime', 'QUrl',
    'QLocale', 'QUuid', 'QRegularExpression', 'QTimeZone',
)
_GUI_VALUE_NAMES = (
    'QColor', 'QVector2D', 'QVector3D', 'QVector4D', 'QQuaternion', 'QMatrix2x2',
    'QMatrix3x3', 'QMatrix4x4', 'QTransform', 'QFont', 'QKeySequence', 'QPolygon',
    'QPolygonF', 'QImage', 'QBrush', 'QPen', 'QPalette', 'QRegion', 'QPainterPath',
)


# The classes that are returned unwrapped, looked up in the installed PySide6 modules.
# PySide6 loads the names of its modules on first use, so ``vars(module)`` does not list
# them: each one is asked for by name.
_found_value_types = set()

for _module, _names in ((QtCore, _CORE_VALUE_NAMES), (QtGui, _GUI_VALUE_NAMES)):
    for _name in _names:
        try:
            _found_value_types.add(getattr(_module, _name))
        except AttributeError:
            # not in this PySide6
            pass

_VALUE_TYPES = frozenset(_found_value_types)

del _found_value_types, _module, _names, _name

_NOT_MAIN = 'a Qt object can only be used on the main thread'
_DELETED = 'the Qt object of this proxy is gone: deleteLater() was called through it, or Qt deleted it'


class QtProxyException(Exception):
    """
    The base of every error this module raises: ``except QtProxyException`` catches
    them all. It is a plain ``Exception`` on purpose: code that catches ``RuntimeError``
    to deal with a Qt object whose C++ side is gone must not swallow one of these.
    """


class NotMainThreadError(QtProxyException):
    """
    A Qt proxy was used (or made) on a thread that is not the main thread. This is the
    error that is raised.
    """


class ObjectDeletedError(QtProxyException):
    """
    A proxy was used after ``deleteLater()`` was called through it: the proxy no longer
    holds the Qt object. This is the error that is raised.
    """


class _ProxyRef(weakref.ref):
    """
    A weak reference to a proxy that also carries the ``id`` of the Qt object the
    proxy holds, which is the key of its entry in the cache.

    The callback of a weak reference is given only the dead reference, which holds
    nothing about what it pointed at: with the key the callback deletes its entry
    without looking through the whole container. The callback is the static method
    :meth:`_died`, so the reference does not hold itself.
    """

    __slots__ = ('key',)

    def __new__(cls, proxy, key_callback):
        """
        Make the reference.

        :param proxy: The proxy.
        :type proxy: :class:`QtProxy`

        :param key_callback: ``id`` of the Qt object and the delete callback
        :type key_callback: tuple
        """

        self = super().__new__(cls, proxy, key_callback[1])
        self.key = key_callback[0]

        return self


class QtProxyMeta(type):
    """
    Controls the instances of :class:`QtProxy`: calling the class with a Qt object
    returns the proxy that already holds it, or makes it. The same mechanism as the
    instance singletons. It also holds the cache.
    """

    # ``id(qt_object)`` -> ``_ProxyRef``. Every access is made under ``_lock``.
    _registry = {}
    _lock = threading.RLock()

    @classmethod
    def _delete_ref(cls, ref: _ProxyRef):
        # only if the entry is still this very reference: the address of a freed Qt object can
        # be reused by a new Qt object whose proxy has already replaced the entry
        with cls._lock:
            if cls._registry.get(ref.key) is ref:
                del cls._registry[ref.key]

    def __call__(cls, raw: shiboken6.Shiboken.Object):
        """
        Return the proxy of a Qt object. **Main thread only.**

        :param raw: The Qt object (or the signal of one).
        :type raw: shiboken6.Shiboken.Object

        :returns: The one proxy that holds ``raw``.
        :rtype: :class:`QtProxy`

        :raises NotMainThreadError: If called on another thread.
        """

        if threading.get_ident() != MAIN_THREAD_ID:
            raise NotMainThreadError(_NOT_MAIN)

        key = id(raw)

        with cls._lock:
            ref = cls._registry.get(key)

        if ref is not None:
            proxy = ref()

            # ``is`` between two live objects is exact: the proxy holds its object, so
            # no other live object can have this address
            if proxy is not None and proxy.__raw__ is raw:
                return proxy

        instance = super().__call__(raw)
        instance.__type__ = type(raw)
        ref = _ProxyRef(instance, (key, cls._delete_ref))

        with cls._lock:
            cls._registry[key] = ref

        return instance


def _iter_list_in(lst):
    res = []

    for item in lst:
        if isinstance(item, list):
            res.append(_iter_list_in(item))
        elif isinstance(item, tuple):
            res.append(_iter_tuple_in(item))
        elif isinstance(item, dict):
            res.append(_iter_dict_in(item))
        elif isinstance(item, QtProxy):
            if item.__raw__ is None:
                raise ObjectDeletedError(_DELETED)

            res.append(item.__raw__)
        else:
            res.append(item)

    return res


def _iter_tuple_in(tpl):
    res = ()
    for j, item in enumerate(tpl):
        if isinstance(item, list):
            res += (_iter_list_in(item),)
        elif isinstance(item, tuple):
            res += (_iter_tuple_in(item),)
        elif isinstance(item, dict):
            res += (_iter_dict_in(item),)
        elif isinstance(item, QtProxy):
            if item.__raw__ is None:
                raise ObjectDeletedError(_DELETED)

            res += (item.__raw__,)
        else:
            res += (item,)

    return res


def _iter_dict_in(dct):
    res = {}

    for key, item in dct.items():
        if isinstance(item, list):
            res[key] = _iter_list_in(item)
        elif isinstance(item, tuple):
            res[key] = _iter_tuple_in(item)
        elif isinstance(item, dict):
            res[key] = _iter_dict_in(item)
        elif isinstance(item, QtProxy):
            if item.__raw__ is None:
                raise ObjectDeletedError(_DELETED)

            res[key] = item.__raw__
        else:
            res[key] = item

    return res


def _iter_list_out(lst):
    res = []

    for item in lst:
        if isinstance(item, list):
            res.append(_iter_list_out(item))
        elif isinstance(item, tuple):
            res.append(_iter_tuple_out(item))
        elif isinstance(item, dict):
            res.append(_iter_dict_out(item))
        elif type(item) not in _VALUE_TYPES and isinstance(item, _HELD_TYPES):
            res.append(QtProxy(item))
        else:
            res.append(item)

    return res


def _iter_tuple_out(tpl):
    res = ()
    for j, item in enumerate(tpl):
        if isinstance(item, list):
            res += (_iter_list_out(item),)
        elif isinstance(item, tuple):
            res += (_iter_tuple_out(item),)
        elif isinstance(item, dict):
            res += (_iter_dict_out(item),)
        elif type(item) not in _VALUE_TYPES and isinstance(item, _HELD_TYPES):
            res += (QtProxy(item),)
        else:
            res += (item,)

    return res


def _iter_dict_out(dct):
    res = {}

    for key, item in dct.items():
        if isinstance(item, list):
            res[key] = _iter_list_out(item)
        elif isinstance(item, tuple):
            res[key] = _iter_tuple_out(item)
        elif isinstance(item, dict):
            res[key] = _iter_dict_out(item)
        elif type(item) not in _VALUE_TYPES and isinstance(item, _HELD_TYPES):
            res[key] = QtProxy(item)
        else:
            res[key] = item

    return res


class QtProxy(metaclass=QtProxyMeta):
    """
    The one proxy class. ``QtProxy(qt_object)`` returns the one proxy of a Qt object;
    see the module docstring.

    The names it adds are dunders and ``deleteLater``. Every use of the Qt object checks that it is on the main thread and
    raises :class:`NotMainThreadError` if it is not.
    """

    # the Qt object (None once deleteLater was called through the proxy), its Qt class (set by
    # the metaclass), and the last exception a call of a Qt function raised (or None)
    __slots__ = ('__raw__', '__type__', '__weakref__', '__error__')

    def __init__(self, raw):
        self.__raw__ = raw
        self.__error__ = None

    @property
    def __class__(self):
        """
        The Qt class of the object inside, so ``isinstance`` sees it. Any thread.
        """

        return self.__type__

    def __getattr__(self, name: str):
        """
        Get an attribute of the Qt object and wrap it by what it is: a function comes
        back as a wrapper function, anything else is wrapped by its type (a Qt object
        becomes a proxy).

        :param name: The attribute name.
        :type name: str

        :raises NotMainThreadError: If called on another thread.
        :raises ObjectDeletedError: If ``deleteLater()`` was called through this proxy.
        """

        # dunders are never the Qt object's: an unset slot, ``copy`` and ``hasattr`` probes land here
        if name[:2] == '__' and name[-2:] == '__':
            raise AttributeError(name)

        if threading.get_ident() != MAIN_THREAD_ID:
            raise NotMainThreadError(_NOT_MAIN)

        if not self:
            raise ObjectDeletedError(_DELETED)

        raw = self.__raw__
        value = getattr(raw, name)

        if callable(value) and not isinstance(value, _NOT_FUNCTIONS):
            def _func_wrapper(*args, **kwargs):
                # a function fetched earlier is called later, maybe on another thread, maybe
                # after deleteLater: it is checked here, not only when it was fetched
                if threading.get_ident() != MAIN_THREAD_ID:
                    raise NotMainThreadError(_NOT_MAIN)

                if not self:
                    try:
                        raise ObjectDeletedError(_DELETED)
                    except ObjectDeletedError as err:
                        self.__error__ = err
                        _logger.traceback(err, f'{self.__type__.__name__}.{name}() on a deleted Qt object')
                        # the frames go into the exception as text, not as ``__traceback__``: a traceback
                        # holds this running frame, which holds the proxy, which holds the exception (a cycle)
                        err.add_note('raised on the main thread; the stack of the call:\n' + ''.join(traceback.format_exception(err)) + ''.join(traceback.format_stack()))
                        err.__traceback__ = None

                    return None

                args = _iter_list_in(list(args))
                kwargs = _iter_dict_in(kwargs)

                # only the call itself is inside the ``try``
                try:
                    ret = value(*args, **kwargs)
                except Exception as err:
                    self.__error__ = err
                    _logger.traceback(err, f'{type(raw).__name__}.{name}() failed: {err!r}')

                    # The traceback holds this frame (and the frames of whoever called), which holds
                    # the proxy, and the proxy holds the exception: a reference cycle that only a
                    # collection frees. The traceback was logged above; it is dropped from the
                    # stored exception to break the cycle. (``traceback.clear_frames`` cannot do
                    # it: this frame is still running.)
                    # the frames go into the exception as text, not as ``__traceback__``: a traceback
                    # holds this running frame, which holds the proxy, which holds the exception (a cycle)
                    err.add_note('raised on the main thread; the stack of the call:\n' + ''.join(traceback.format_exception(err)) + ''.join(traceback.format_stack()))
                    err.__traceback__ = None
                    return None

                if isinstance(ret, list):
                    return _iter_list_out(ret)
                if isinstance(ret, tuple):
                    return _iter_tuple_out(ret)
                if isinstance(ret, dict):
                    return _iter_dict_out(ret)
                if type(ret) not in _VALUE_TYPES and isinstance(ret, _HELD_TYPES):
                    return QtProxy(ret)

                return ret

            return _func_wrapper

        if isinstance(value, list):
            return _iter_list_out(value)
        if isinstance(value, tuple):
            return _iter_tuple_out(value)
        if isinstance(value, dict):
            return _iter_dict_out(value)
        if type(value) not in _VALUE_TYPES and isinstance(value, _HELD_TYPES):
            return QtProxy(value)

        return value

    def __setattr__(self, name: str, value) -> None:
        """
        Set an attribute of the Qt object.

        :param name: The attribute name.
        :type name: str

        :param value: The value; a proxy in it (or in a list, tuple or dict) is
                      given to Qt as the real object.

        :raises NotMainThreadError: If called on another thread.
        """

        # the proxy's own slots first: no thread check (deleteLater is allowed on any thread)
        # and it must not read ``__raw__``, which does not exist yet while ``__init__`` runs
        if name in self.__slots__:
            object.__setattr__(self, name, value)
            return

        if threading.get_ident() != MAIN_THREAD_ID:
            raise NotMainThreadError(_NOT_MAIN)

        if not self:
            try:
                raise ObjectDeletedError(_DELETED)
            except ObjectDeletedError as err:
                self.__error__ = err
                _logger.traceback(err, f'{self.__type__.__name__}.__setattr__({name!r}) on a deleted Qt object')
                # the frames go into the exception as text, not as ``__traceback__``: a traceback
                # holds this running frame, which holds the proxy, which holds the exception (a cycle)
                err.add_note('raised on the main thread; the stack of the call:\n' + ''.join(traceback.format_exception(err)) + ''.join(traceback.format_stack()))
                err.__traceback__ = None

            return None

        raw = self.__raw__

        if isinstance(value, list):
            value = _iter_list_in(value)
        if isinstance(value, tuple):
            value = _iter_tuple_in(value)
        if isinstance(value, dict):
            value = _iter_dict_in(value)
        if isinstance(value, QtProxy):
            if value.__raw__ is None:
                raise ObjectDeletedError(_DELETED)

            value = value.__raw__

        setattr(raw, name, value)

    def __delattr__(self, name: str) -> None:
        """
        Delete an attribute of the Qt object.

        :param name: The attribute name.
        :type name: str

        :raises NotMainThreadError: If called on another thread.
        """

        if threading.get_ident() != MAIN_THREAD_ID:
            raise NotMainThreadError(_NOT_MAIN)

        if not self:
            try:
                raise ObjectDeletedError(_DELETED)
            except ObjectDeletedError as err:
                self.__error__ = err
                _logger.traceback(err, f'{self.__type__.__name__}.__delattr__({name!r}) on a deleted Qt object')
                # the frames go into the exception as text, not as ``__traceback__``: a traceback
                # holds this running frame, which holds the proxy, which holds the exception (a cycle)
                err.add_note('raised on the main thread; the stack of the call:\n' + ''.join(traceback.format_exception(err)) + ''.join(traceback.format_stack()))
                err.__traceback__ = None

            return None

        raw = self.__raw__

        delattr(raw, name)

    def __dir__(self):
        """
        The names of the Qt class, without touching the Qt object. Any thread.
        """

        return dir(self.__type__)

    def __repr__(self) -> str:
        """
        A description that does not touch the Qt object. Any thread.
        """

        return f'<QtProxy of {self.__type__.__name__} 0x{id(self):x}>'

    def __bool__(self) -> bool:
        """
        ``True`` while the proxy holds a Qt object that is still alive; ``False`` once
        ``deleteLater()`` was called through it (``__raw__`` is ``None``) or Qt deleted the
        object (``shiboken6.isValid`` is ``False``). It does not touch the Qt object, only the
        wrapper's flag, so it has no thread check; on another thread the answer can change at
        once. On the main thread a check followed at once by a use is safe: deletions run in
        the event loop.
        """

        raw = self.__raw__

        return raw is not None and shiboken6.isValid(raw)

    def __len__(self) -> int:
        """
        ``len`` of the Qt object.

        :raises NotMainThreadError: If called on another thread.
        """

        if threading.get_ident() != MAIN_THREAD_ID:
            raise NotMainThreadError(_NOT_MAIN)

        if not self:
            try:
                raise ObjectDeletedError(_DELETED)
            except ObjectDeletedError as err:
                self.__error__ = err
                _logger.traceback(err, f'{self.__type__.__name__}.__len__() on a deleted Qt object')
                # the frames go into the exception as text, not as ``__traceback__``: a traceback
                # holds this running frame, which holds the proxy, which holds the exception (a cycle)
                err.add_note('raised on the main thread; the stack of the call:\n' + ''.join(traceback.format_exception(err)) + ''.join(traceback.format_stack()))
                err.__traceback__ = None

            return 0

        raw = self.__raw__

        return getattr(raw, '__len__')()

    def __getitem__(self, key):
        """
        ``object[key]``.

        :param key: The key; a proxy in it is given to Qt as the real object.

        :raises NotMainThreadError: If called on another thread.
        """

        if threading.get_ident() != MAIN_THREAD_ID:
            raise NotMainThreadError(_NOT_MAIN)

        if not self:
            try:
                raise ObjectDeletedError(_DELETED)
            except ObjectDeletedError as err:
                self.__error__ = err
                _logger.traceback(err, f'{self.__type__.__name__}.__getitem__() on a deleted Qt object')
                # the frames go into the exception as text, not as ``__traceback__``: a traceback
                # holds this running frame, which holds the proxy, which holds the exception (a cycle)
                err.add_note('raised on the main thread; the stack of the call:\n' + ''.join(traceback.format_exception(err)) + ''.join(traceback.format_stack()))
                err.__traceback__ = None

            return None

        raw = self.__raw__

        value = getattr(raw, '__getitem__')(key)
        if isinstance(value, list):
            return _iter_list_out(value)
        if isinstance(value, tuple):
            return _iter_tuple_out(value)
        if isinstance(value, dict):
            return _iter_dict_out(value)
        if type(value) not in _VALUE_TYPES and isinstance(value, _HELD_TYPES):
            return QtProxy(value)

        return value

    def __contains__(self, item) -> bool:
        """
        ``item in object``.

        :param item: The item; a proxy is given to Qt as the real object.

        :raises NotMainThreadError: If called on another thread.
        """

        if threading.get_ident() != MAIN_THREAD_ID:
            raise NotMainThreadError(_NOT_MAIN)

        if not self:
            try:
                raise ObjectDeletedError(_DELETED)
            except ObjectDeletedError as err:
                self.__error__ = err
                _logger.traceback(err, f'{self.__type__.__name__}.__contains__() on a deleted Qt object')
                # the frames go into the exception as text, not as ``__traceback__``: a traceback
                # holds this running frame, which holds the proxy, which holds the exception (a cycle)
                err.add_note('raised on the main thread; the stack of the call:\n' + ''.join(traceback.format_exception(err)) + ''.join(traceback.format_stack()))
                err.__traceback__ = None

            return False

        raw = self.__raw__

        if isinstance(item, list):
            item = _iter_list_in(item)
        if isinstance(item, tuple):
            item = _iter_tuple_in(item)
        if isinstance(item, dict):
            item = _iter_dict_in(item)
        if isinstance(item, QtProxy):
            if item.__raw__ is None:
                raise ObjectDeletedError(_DELETED)

            item = item.__raw__

        # no ``__contains__`` attribute on Qt sequence-like objects either, so not ``getattr``
        return item in raw

    def __iter__(self):
        """
        Iterate over a list taken from the Qt object; Qt objects in it come back as
        proxies.

        :raises NotMainThreadError: If called on another thread.
        """

        if threading.get_ident() != MAIN_THREAD_ID:
            raise NotMainThreadError(_NOT_MAIN)

        if not self:
            try:
                raise ObjectDeletedError(_DELETED)
            except ObjectDeletedError as err:
                self.__error__ = err
                _logger.traceback(err, f'{self.__type__.__name__}.__iter__() on a deleted Qt object')
                # the frames go into the exception as text, not as ``__traceback__``: a traceback
                # holds this running frame, which holds the proxy, which holds the exception (a cycle)
                err.add_note('raised on the main thread; the stack of the call:\n' + ''.join(traceback.format_exception(err)) + ''.join(traceback.format_stack()))
                err.__traceback__ = None

            return iter(())

        raw = self.__raw__

        # ``getattr(raw, '__iter__')`` fails on Qt sequence-like objects: they have ``__len__`` and
        # ``__getitem__`` but no ``__iter__`` attribute, and iterate through those
        return iter(_iter_list_out(list(raw)))

    def deleteLater(self) -> None:
        """
        Have the Qt object deleted by its own event loop, and let go of it. **Any
        thread**: Qt documents ``deleteLater`` as thread safe, so there is no thread
        check, and it is where a Qt object that is to go is deleted. Freeing the proxy
        never deletes anything.

        A Qt object without ``deleteLater`` (the signal of an object, for one) is left
        alone: this returns and the proxy stays usable. Otherwise the Qt function is called
        and, if that worked, the proxy lets go of the object (``__raw__`` is ``None``) and
        ``bool(proxy)`` is ``False`` and every later use is handled as a dead proxy. If the call
        itself raised (the C++ object is already gone), it is handled like any failed call
        (logged, kept in ``__error__``) and the proxy keeps the object.

        On a proxy that is already dead this logs, stashes an :class:`ObjectDeletedError` in
        ``__error__`` and returns.
        """

        if not self:
            try:
                raise ObjectDeletedError(_DELETED)
            except ObjectDeletedError as err:
                self.__error__ = err
                _logger.traceback(err, f'{self.__type__.__name__}.deleteLater() on a deleted Qt object')
                # the frames go into the exception as text, not as ``__traceback__``: a traceback
                # holds this running frame, which holds the proxy, which holds the exception (a cycle)
                err.add_note('raised on the main thread; the stack of the call:\n' + ''.join(traceback.format_exception(err)) + ''.join(traceback.format_stack()))
                err.__traceback__ = None

            return None

        raw = self.__raw__

        try:
            delete_later = raw.deleteLater
        except AttributeError:
            # nothing to delete (the signal of an object): leave the proxy as it is
            return

        # only the call itself is inside the ``try``
        try:
            delete_later()
        except Exception as err:
            self.__error__ = err
            _logger.traceback(err, f'{type(raw).__name__}.deleteLater() failed: {err!r}')

            # same reason as in ``__getattr__``: no traceback, no cycle through this frame
            # the frames go into the exception as text, not as ``__traceback__``: a traceback
            # holds this running frame, which holds the proxy, which holds the exception (a cycle)
            err.add_note('raised on the main thread; the stack of the call:\n' + ''.join(traceback.format_exception(err)) + ''.join(traceback.format_stack()))
            err.__traceback__ = None
            return

        self.__raw__ = None

    def __pop_exception__(self):
        """
        Take the exception that the last failed call of a Qt function on this proxy
        left in ``__error__``, and clear it. Any thread (it never touches the Qt
        object).

        :returns: The exception, or ``None`` if no call has failed since.
        """

        err = self.__error__
        self.__error__ = None

        return err

    def __reduce_ex__(self, protocol):
        """
        Not allowed: ``copy``, ``deepcopy`` and ``pickle`` all come here.
        """

        raise TypeError('a Qt proxy cannot be copied or pickled')
