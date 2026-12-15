# © 2025-2026 Kevin G. Schlosser

"""
Change notification by weakly referenced callbacks, with batching.

:class:`CallbackMixin` is mixed into ``Point``, ``Angle`` and ``Color``. It
is the mechanism state is propagated with throughout the application: holding
a reference to one of those objects and binding a method to it is the
subscription.
"""

from collections.abc import Callable

import threading
import types
import weakref

from .. import check_types as _check_types


# One lock for every instance's list of callbacks: loader threads bind to points that are shared between objects. It is never
# held while a callback runs.
_LOCK = threading.RLock()


class CallbackMixin:
    """
    Mixin that lets an object notify bound methods when it changes.

    Callbacks are bound with :meth:`bind`, removed with :meth:`unbind` and fired
    by :meth:`_process_callbacks`. Using the object as a context manager
    suppresses the firing so that several components can be changed as one
    update.

    The child class has to set these in its own ``__init__``:

    * __callbacks__: Weak method references of the bound callbacks.
    * __unbound_callbacks__: Callbacks unbound while they were not in the list,
                             which happens while callbacks are being run.
    * __ref_count__: Depth of nested batched updates.
    """

    # these need to be explicitly set in the child classes __init__ function
    __callbacks__: list[weakref.WeakMethod] = []
    __unbound_callbacks__: list[Callable] = []
    __ref_count__: int = 0

    @_check_types.do
    def __enter__(self) -> "CallbackMixin":
        """
        Begin a batched update.

        Increments the internal ref-count guard so that individual setter calls and
        in-place operators do NOT fire callbacks while the context is active. This
        lets you update all components as a single logical move without triggering
        recalculations.

        The caller must trigger :meth:`_process_callbacks` explicitly after the
        block if the change should propagate, OR use a final setter outside the
        block which will fire it normally.

        Note: the context manager does NOT automatically fire callbacks on exit.
        This is intentional, some callers (e.g. the transition 3D object's
        ``__init__``) need to update points without triggering redraws until the
        entire object is ready.

        :returns: This object.
        :rtype: :class:`CallbackMixin`
        """

        self.__ref_count__ += 1
        return self

    @_check_types.do
    def __exit__(self, exc_type: type[BaseException] | None,
                 exc_val: BaseException | None,
                 exc_tb: types.TracebackType | None) -> None:

        """
        End a batched update by decrementing the ref-count guard.

        No callbacks are fired and exceptions are not suppressed, see
        :meth:`__enter__`.

        :param exc_type: Type of the exception raised in the block, if any.
        :type exc_type:  type[BaseException] | None

        :param exc_val: The exception raised in the block, if any.
        :type exc_val:  BaseException | None

        :param exc_tb: Traceback of that exception, if any.
        :type exc_tb:  :class:`types.TracebackType` | None
        """

        self.__ref_count__ -= 1

    @_check_types.do
    def _remove_cb(self, ref: weakref.WeakMethod) -> None:
        """
        Drop a dead weak reference from the callback list.

        This is the finalizer of the weak references made by :meth:`bind`.

        :param ref: Weak method reference scheduled for removal.
        :type ref:  :class:`weakref.WeakMethod`
        """

        with _LOCK:
            try:
                self.__callbacks__.remove(ref)
            except:  # NOQA
                pass

    @_check_types.do
    def bind(self, callback: Callable) -> None:
        """
        Register a method to be called when this object changes.

        The callback receives this object as its only argument. It is stored as a
        :class:`weakref.WeakMethod` so that binding a bound method does not prevent
        the owning object from being garbage collected; once it is collected the
        dead reference is silently removed.

        Duplicate registrations are tolerated. No check is made here, what matters
        is that a callback is called only once, and that is checked while the
        callbacks are being run, where any duplicate is removed.

        IMPORTANT: objects must bind their callbacks at the same time they acquire a
        reference to the point (i.e. in the ORM mixin property accessor after
        calling ``add_object``). If a callback is never bound, the object will not
        respond to position changes even though it holds a reference to the shared
        point.

        :param callback: Bound method to call on a change.
        :type callback:  Callable
        """

        # we don't explicitly check to see if a callback is already registered
        # what we care about is if a callback is called only one time and that
        # check is done when the callbacks are being done and if there happend
        # to be a duplicate the duplicate is then removed at that point in time.
        ref = weakref.WeakMethod(callback, self._remove_cb)

        with _LOCK:
            self.__callbacks__.append(ref)

    @_check_types.do
    def unbind(self, callback: Callable) -> None:
        """
        Remove a previously registered callback.

        ALL registrations of the callback are removed, including any duplicates.
        This is intentional: if a callback was accidentally bound more than once, a
        single unbind call removes all copies. A callback that is not in the list
        (possible while callbacks are running) is remembered so that it is not added
        back afterwards. Dead references are pruned as well.

        IMPORTANT: when an object is deleted or its connection to this object is
        severed (e.g. a wire end point is reassigned to a different point id),
        unbind should be called to avoid the callback firing for a point the object
        no longer owns. Failure to unbind is not fatal, the weak reference will
        eventually be collected, but it can cause spurious updates while the owning
        object still exists.

        :param callback: Bound method to remove.
        :type callback:  Callable
        """

        with _LOCK:
            ref = weakref.WeakMethod(callback)
            if ref in self.__callbacks__:
                while ref in self.__callbacks__:
                    self.__callbacks__.remove(ref)
            else:
                self.__unbound_callbacks__.append(callback)

            for ref in self.__callbacks__[:]:
                cb = ref()
                if cb is None:
                    while ref in self.__callbacks__:
                        self.__callbacks__.remove(ref)

    @_check_types.do
    def _process_callbacks(self) -> None:
        """
        Fire all registered callbacks, unless batching is active.

        If ``__ref_count__`` is non-zero (the caller is inside a ``with point:``
        block) this returns immediately without firing anything. This is the
        mechanism that allows multiple coordinate components to be updated
        atomically.

        Dead weak references are pruned, and each unique callback fires at most once
        per update cycle even if it was registered more than once. The list is
        emptied while the callbacks run and rebuilt afterwards, and the module lock
        is not held while a callback runs.

        There are situations where a reference can be deleted as the result of a
        callback being called. This had to be managed in a very special way in order
        to keep from getting errors. The biggest issue is that two weak reference
        objects cannot be compared reliably: while the referent exists the
        comparison uses it instead of the weak reference object itself.
        """

        if self.__ref_count__:
            return

        used_callbacks = []

        with _LOCK:
            del self.__unbound_callbacks__[:]

            callbacks = self.__callbacks__[:]
            del self.__callbacks__[:]

        try:
            for ref in callbacks:
                if ref in used_callbacks:
                    continue

                cb = ref()
                if cb is None:
                    continue

                used_callbacks.append(ref)
                cb(self)
        finally:
            # the list has to be rebuilt even when a callback raises, and the
            # callbacks that were not reached are still registered
            for ref in callbacks:
                if ref not in used_callbacks:
                    used_callbacks.append(ref)

            with _LOCK:
                for ref in self.__callbacks__[:]:
                    cb = ref()
                    if cb is None:
                        self.__callbacks__.remove(ref)
                    elif cb in self.__unbound_callbacks__:
                        self.__unbound_callbacks__.remove(cb)

                self.__callbacks__.extend([ref for ref in used_callbacks
                                           if ref() is not None
                                           and ref not in self.__callbacks__
                                           and ref() not in self.__unbound_callbacks__])

                del self.__unbound_callbacks__[:]
