# © 2025-2026 Kevin G. Schlosser

"""
Callback registration helpers for database-backed model objects.
"""

from collections.abc import Callable

import types
import weakref

from ... import check_types as _check_types


class CallbackMixin:
    """
    Let objects be told when a database object changes.

    Callbacks are bound under a tag; notifying that tag calls them with this
    object. Only weak references to the callbacks are kept.
    """

    @_check_types.do
    def __init__(self):
        """
        Start with no callbacks.
        """

        self._callbacks = []

    @_check_types.do
    def bind(self, callback: Callable[..., None], tag: str) -> "Callback":
        """
        Register a callback for a tag.

        :param callback: Bound method to call; it receives this object. Only a weak
                         reference is kept.
        :type callback:  Callable[..., None]

        :param tag: Tag that has to be notified for the callback to run.
        :type tag:  str

        :returns: The handle to pass to :meth:`unbind`.
        :rtype: :class:`Callback`

        :raises TypeError: *callback* is not a bound method.
        """

        cb_class = Callback(self, callback, tag)
        self._callbacks.append(cb_class)

        return cb_class

    @_check_types.do
    def unbind(self, cb_class: "Callback") -> None:
        """
        Remove a callback registered with :meth:`bind`.

        Removing one that is not registered does nothing.

        :param cb_class: The handle :meth:`bind` returned.
        :type cb_class:  :class:`Callback`
        """

        try:
            self._callbacks.remove(cb_class)
        except ValueError:
            pass

    @_check_types.do
    def _populate(self, tag: str) -> None:
        """
        Notify the callbacks bound to a tag.

        :param tag: The tag, usually the name of the value that changed.
        :type tag:  str
        """

        # a callback may unbind itself or others while this runs, so walk a copy
        for cb in self._callbacks[:]:
            if cb in self._callbacks:
                cb(tag, self)


class Callback:
    """
    One weakly referenced callback binding.

    Using the handle as a context manager silences the callback inside the
    ``with`` block, which lets the owner of the callback change the object
    without being told about its own change. The blocks may be nested.

    Public attributes:

    * tag: The tag the callback is bound to.
    """

    @_check_types.do
    def __init__(self, parent: CallbackMixin, callback: Callable[..., None], tag: str):
        """
        Wrap a bound method.

        :param parent: The object the callback is registered on.
        :type parent:  :class:`CallbackMixin`

        :param callback: Bound method, held through :class:`weakref.WeakMethod`.
        :type callback:  Callable[..., None]

        :param tag: Tag that has to match for the callback to run.
        :type tag:  str

        :raises TypeError: *callback* is not a bound method.
        """

        self._parent = parent
        self.tag = tag
        self._ref = weakref.WeakMethod(callback, self._remove_ref)
        self._ref_count = 0

    @_check_types.do
    def unbind(self) -> None:
        """
        Remove this callback from its parent.
        """

        self._parent.unbind(self)

    @_check_types.do
    def _remove_ref(self, _: weakref.WeakMethod) -> None:
        """
        Remove this binding once the callback's object is garbage collected.

        :param _: The dead weak reference (unused).
        :type _:  :class:`weakref.WeakMethod`
        """

        self._parent.unbind(self)

    @_check_types.do
    def __enter__(self) -> None:
        """
        Silence the callback until the matching exit.
        """

        self._ref_count += 1

    @_check_types.do
    def __exit__(self, exc_type: type[BaseException] | None,
                 exc_val: BaseException | None,
                 exc_tb: types.TracebackType | None) -> None:

        """
        Let the callback run again once every nested block has ended.

        :param exc_type: Type of an exception raised in the block, if any.
        :type exc_type:  type[BaseException] | None

        :param exc_val: The exception, if any.
        :type exc_val:  BaseException | None

        :param exc_tb: Its traceback, if any.
        :type exc_tb:  :class:`types.TracebackType` | None
        """

        self._ref_count -= 1

    @_check_types.do
    def __call__(self, tag: str, entry: CallbackMixin) -> None:
        """
        Run the callback if the tag matches and it is not silenced.

        A callback whose object is gone is removed instead.

        :param tag: The tag being notified.
        :type tag:  str

        :param entry: The changed object, passed to the callback.
        :type entry:  :class:`CallbackMixin`
        """

        if self._ref_count:
            return

        if tag == self.tag:
            cb = self._ref()
            if cb is None:
                self._parent.unbind(self)
            else:
                cb(entry)
