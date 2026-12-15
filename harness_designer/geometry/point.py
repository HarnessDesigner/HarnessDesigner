# © 2025-2026 Kevin G. Schlosser

"""Reactive point primitives shared across the geometry subsystem."""

from typing import TYPE_CHECKING
from typing import Self as _Self, Any, Union as _Union
from collections.abc import Iterable

import threading
import types
import weakref
import numpy as np

from .decimal import Decimal as _d
from . import slot_pool as _slot_pool
from .. import app_mixins as _app_mixins
from .. import check_types as _check_types
from ..crash_dump import Attr, capturable, dump_property


class PointMeta(type):
    """
    Metaclass that makes :class:`Point` a singleton per ``db_id``.

    When a point is constructed with a ``db_id``, the metaclass checks
    ``_instances`` for a live instance with that id and returns it instead of
    creating a new one. If the weak reference there is dead (the object was
    collected since the last lookup) the stale entry is removed and a fresh instance
    is created. Points constructed without a ``db_id`` (temporary geometric points
    for intermediate calculations) bypass the registry and are always new objects.

    Why this matters:

    The singleton guarantee is the foundation of the object graph. Every wire,
    bundle, splice, transition branch, housing, terminal, layout handle and service
    loop that shares a position does so by holding a reference to the *same*
    :class:`Point`. There is exactly one Python object per database row in
    ``pjt_points3d``. When that point is mutated (the ``x``, ``y`` or ``z`` setter,
    or any in-place operator) every registered callback fires, so moving one end of
    a shared point moves every object that references it (wires stretch, bundles
    reflow, service loops reposition) with no explicit coordination code.

    Because the storage is weak, a point whose last Python reference is dropped is
    garbage-collected normally and the metaclass cleans the dead entry on the next
    lookup for that id.

    Cleanup responsibility:

    When a database operation moves a wire or bundle endpoint to a different point
    id (for example to share a bundle's endpoint), the old row in ``pjt_points3d``
    may be left unreferenced. The Python instance is collected once all references
    are gone, but the row must be deleted explicitly: the metaclass knows nothing
    about the database. Use ``transition_handler._delete_point_if_orphaned()`` after
    any operation that reassigns a ``start_position3d_id`` or
    ``stop_position3d_id``; it checks the referencing tables and deletes the row if
    nothing holds it any more.
    """

    _instances: dict[bytes, weakref.ReferenceType] = {}
    # _instances is touched from __call__, _remove_ref (a weakref callback
    # that fires on whatever thread drops the last reference, unrelated to
    # whichever thread is concurrently in __call__), and external sites in
    # Point.merge_into/detach below. See _EntrySingleton (global_db/bases.py)
    # for why unsynchronized concurrent mutation of a dict like this
    # corrupts its internal structure -- same fix applied here. RLock so a
    # call already holding it can safely re-enter.
    _instances_lock = threading.RLock()

    @classmethod
    @_check_types.do
    def _remove_ref(cls, ref: weakref.ReferenceType) -> None:
        """
        Remove a weak reference from the singleton cache.

        Does nothing when the reference is not in :attr:`_instances`.

        :param ref: Weak reference previously stored in :attr:`_instances`.
        :type ref: :class:`weakref.ReferenceType`
        """

        with cls._instances_lock:
            for key, value in cls._instances.items():
                if value == ref:
                    break
            else:
                return

            del cls._instances[key]

    @_check_types.do
    def __call__(cls, x: int | float | _d | np.float32, y: int | float | _d | np.float32,
                 z: int | float | _d | np.float32 | None = None, db_id: bytes | None = None,
                 data: np.ndarray | None = None) -> "Point":
        """
        Return the live point for a ``db_id``, or a new one.

        The coordinates are converted with ``float(str(value))`` first. When a live
        point already exists for ``db_id`` it is returned unchanged and the other
        arguments are ignored.

        :param x: X coordinate.
        :type x: int | float | :class:`~harness_designer.geometry.decimal.Decimal` | :class:`numpy.float32`

        :param y: Y coordinate.
        :type y: int | float | :class:`~harness_designer.geometry.decimal.Decimal` | :class:`numpy.float32`

        :param z: Z coordinate; ``None`` makes a 2D point.
        :type z: int | float | :class:`~harness_designer.geometry.decimal.Decimal` | :class:`numpy.float32` | None

        :param db_id: Key for singleton reuse.
        :type db_id: bytes | None

        :param data: Pool row that becomes the point's storage (see
                     :meth:`Point.__init__`).
        :type data: :class:`numpy.ndarray` | None

        :returns: Shared or new point.
        :rtype: :class:`Point`
        """

        x = float(str(x))
        y = float(str(y))
        if z is not None:
            z = float(str(z))

        if db_id is not None:
            with cls._instances_lock:
                if db_id not in cls._instances:
                    instance = super().__call__(x, y, z, db_id, data)
                    cls._instances[db_id] = weakref.ref(instance)

                elif cls._instances[db_id]() is None:
                    # Handle edge case where a reference has been removed
                    # but the reference object has not yet been removed from
                    # the dict. We have to make sure that we delete the key
                    # before adding the object again because of the internal
                    # mechanics in weakref and not wanting it to remove
                    # the newly added reference
                    del cls._instances[db_id]
                    instance = super().__call__(x, y, z, db_id, data)
                    cls._instances[db_id] = weakref.ref(instance)
                else:
                    instance = cls._instances[db_id]()
        else:
            instance = super().__call__(x, y, z, db_id, data)

        return instance


@capturable(severity=2)
class Point(_app_mixins.CallbackMixin, _slot_pool.PoolMember, metaclass=PointMeta):
    """
    A 3D (or 2D) position that connects the whole harness object graph.

    A point is a reactive coordinate object, a singleton per ``db_id``. Two things
    make up the data model:

    * Singleton identity (see :class:`PointMeta`): passing the same ``db_id`` from
      anywhere returns the *same object*. A wire and a bundle that share an endpoint
      hold one and the same instance, not two with equal coordinates.
    * Reactive callbacks: anything that has to follow a position calls
      ``point.bind(self.update_method)``. Whenever a component is changed through
      the point's API (setters, in-place operators, :meth:`set_angle`),
      ``_process_callbacks()`` fires every callback, so one change reaches all the
      connected objects.

    How sharing works:

    Shared endpoints are made entirely through the database layer. When two rows
    (say a wire segment and a bundle section) store the *same* id in their
    ``start_point3d_id`` / ``stop_point3d_id`` columns, the row mixin
    (``StartStopPosition3DMixin.start_position3d``) fetches
    ``pjt_points3d_table[point_id]``, which constructs a point with that ``db_id``;
    the metaclass returns the live instance if there is one. Every object whose row
    references the point id therefore holds the same Python object. Examples:

    * Wire segments split by a splice: the splice's start and stop points ARE the
      boundary points of the two segments, so moving the splice reflows both.
    * A bundle chain joined by layouts: adjacent sections share the layout point, so
      moving the layout handle moves both.
    * A wire routed through a transition: the invisible segment inside the
      transition shares the branch points, so moving the transition moves the wire
      ends too.
    * A wire dragged into a bundle: its endpoint id is changed to the bundle's, and
      from then on they share one instance.

    Batching updates:

    ``with point:`` increments a reference count, and while it is above zero
    ``_process_callbacks()`` returns without firing. Leaving the block only
    decrements the count, so the caller triggers the update itself if one is needed.
    Use it to set several components as one logical change::

        with point:
            point.x = new_x
            point.y = new_y

        point.z = new_z  # callbacks fire here, once

    Orphaned point rows:

    When a database operation reassigns a point id column, the original row in
    ``pjt_points3d`` may no longer be referenced anywhere. The Python instance is
    collected on its own, but the row is not deleted automatically. Orphan deletion
    is deliberately deferred rather than done inline: checking every reference
    column of every project table on each drag-and-drop would be expensive, and a
    point that is briefly unreferenced between two related operations must not be
    deleted early. The cleanup lives in ``database/project_db/cleanup.py``
    (``ProjectCleanup``, meant for idle time, application exit and a user request;
    see that module for what currently calls it).

    What IS done inline during drag-and-drop is repointing: every object that still
    references the old point id is changed to the new shared one at once, so the
    graph stays consistent during the session::

        from handlers.transition_handler import _repoint_all_references
        _repoint_all_references(ptables, old_id, new_id)

    NumPy interoperability:

    ``_data`` is a contiguous float32 array ``[x, y, z]``. The arithmetic operators
    compute with :class:`~harness_designer.geometry.decimal.Decimal` to avoid
    accumulating floating point error and store the result back in ``_data``.
    ``__array_ufunc__`` lets ``matmul``, ``add``, ``subtract`` and ``multiply``
    accept a point as the right operand (``matrix @ point``, ``array + point``); the
    result is then a plain array, not a new point.
    """

    @_check_types.do
    def __array_ufunc__(self, func: np.ufunc, _: str, inputs: _Union["Point", "_angle.Angle", "_line.Line", "_quaternion.Quaternion", np.ndarray, tuple, list, float, int, None], instance: _Union["Point", "_angle.Angle", "_line.Line", "_quaternion.Quaternion", np.ndarray, tuple, list, float, int, None],
                         out: tuple[np.ndarray, ...] | None = None, **__: dict[str, Any]) -> np.ndarray:
        """
        Handle NumPy ``matmul``, ``add``, ``subtract`` and ``multiply`` ufuncs.

        Only the case of an array on the left and a point on the right is handled. With
        ``out`` given (an in-place operator on the array) the output array is changed.

        :param func: The ufunc being dispatched.
        :type func: :class:`numpy.ufunc`

        :param _: Name of the ufunc method. Not used.
        :type _: str

        :param inputs: The ufunc's first input.
        :type inputs: :class:`Point` | :class:`~harness_designer.geometry.angle.angle.Angle` | :class:`~harness_designer.geometry.line.Line` | :class:`~harness_designer.geometry.angle.quaternion.Quaternion` | :class:`numpy.ndarray` | tuple | list | float | int | None

        :param instance: The ufunc's second input; has to be a :class:`Point`.
        :type instance: :class:`Point` | :class:`~harness_designer.geometry.angle.angle.Angle` | :class:`~harness_designer.geometry.line.Line` | :class:`~harness_designer.geometry.angle.quaternion.Quaternion` | :class:`numpy.ndarray` | tuple | list | float | int | None

        :param out: Output arrays supplied by NumPy.
        :type out: tuple[:class:`numpy.ndarray`, ...] | None

        :param __: Other ufunc keyword arguments. Not used.
        :type __: dict[str, Any]

        :returns: The array result.
        :rtype: :class:`numpy.ndarray`

        :raises RuntimeError: The ufunc is not handled, or the right operand is not a
                              point.
        """

        if func == np.matmul:
            # numpy array is left hand and class instance is right hand
            # there would be no case where we would use
            # array @ point
            # or
            # array @= point
            # but for hoots and ha ha's I added support for it.
            if isinstance(instance, Point):
                if out is None:
                    return inputs @ self._data
                else:
                    out_arr = out[0]
                    shape = out_arr.shape

                    if len(shape) == 1:
                        out_arr = out_arr.reshape(-1, 3)

                    out_arr @= self._data

                    if len(shape) == 1:
                        out_arr = out_arr.reshape(-1)

                    return out_arr

            # class instance is left hand and numpy array is right hand
            # this should not happen because of __imatmul__ and __matmul__
            # being available
            # elif isinstance(instance, np.ndarray):
            else:
                raise RuntimeError('sanity check')

        if func == np.add:
            # numpy array is left hand and class instance is right hand
            if isinstance(instance, Point):
                if out is None:
                    return inputs + self._data
                else:
                    out_arr = out[0]
                    shape = out_arr.shape

                    if len(shape) == 1:
                        out_arr = out_arr.reshape(-1, 3)

                    out_arr += self._data

                    if len(shape) == 1:
                        out_arr = out_arr.reshape(-1)

                    return out_arr

            # class instance is left hand and numpy array is right hand
            # this should not happen because of __iadd__ and __add__
            # being available
            # elif isinstance(instance, np.ndarray):
            else:
                raise RuntimeError('sanity check')

        if func == np.subtract:
            # numpy array is left hand and class instance is right hand
            if isinstance(instance, Point):
                if out is None:
                    return inputs - self._data
                else:
                    out_arr = out[0]
                    shape = out_arr.shape

                    if len(shape) == 1:
                        out_arr = out_arr.reshape(-1, 3)

                    out_arr -= self._data

                    if len(shape) == 1:
                        out_arr = out_arr.reshape(-1)

                    return out_arr

            # class instance is left hand and numpy array is right hand
            # this should not happen because of __isub__ and __sub__
            # being available
            # elif isinstance(instance, np.ndarray):
            else:
                raise RuntimeError('sanity check')

        if func == np.multiply:
            # numpy array is left hand and class instance is right hand
            if isinstance(instance, Point):
                if out is None:
                    return inputs * self._data
                else:
                    out_arr = out[0]
                    shape = out_arr.shape

                    if len(shape) == 1:
                        out_arr = out_arr.reshape(-1, 3)

                    out_arr *= self._data

                    if len(shape) == 1:
                        out_arr = out_arr.reshape(-1)

                    return out_arr

            # class instance is left hand and numpy array is right hand
            # this should not happen because of __imul__ and __mul__
            # being available
            # elif isinstance(instance, np.ndarray):
            else:
                raise RuntimeError('sanity check')

        raise RuntimeError

    @_check_types.do
    def __init__(self, x: float | _d | np.float32, y: float | _d | np.float32,
                 z: float | _d | np.float32 | None = None, db_id: bytes | None = None,
                 data: np.ndarray | None = None):
        """
        Create a point.

        :param x: X coordinate.
        :type x: float | :class:`~harness_designer.geometry.decimal.Decimal` | :class:`numpy.float32`

        :param y: Y coordinate.
        :type y: float | :class:`~harness_designer.geometry.decimal.Decimal` | :class:`numpy.float32`

        :param z: Z coordinate. ``None`` makes the point 2D (:attr:`is2d` is ``True``)
                  and ``0.0`` is stored; any value makes it 3D.
        :type z: float | :class:`~harness_designer.geometry.decimal.Decimal` | :class:`numpy.float32` | None

        :param db_id: Singleton key used by :class:`PointMeta`: the same id gives the
                      same instance. Throughout the project it is the 16-byte id of the
                      owning ``pjt_points3d`` / ``pjt_points2d`` row with a ``b'3d'`` or
                      ``b'2d'`` suffix, so ``db_id[:-2]`` is the raw row id used in
                      insert and update calls. ``None`` for temporary geometry points
                      that have no row and are never shared.
        :type db_id: bytes | None

        :param data: A float32, C-contiguous ``(3,)`` row of a pool (see
                     :mod:`~harness_designer.geometry.slot_pool`). When given it IS this
                     point's storage: nothing is copied or written, ``x``, ``y`` and
                     ``z`` are ignored, and the point and the pool's owner see each
                     other's writes. It must stay the same array for the point's whole
                     life because other code aliases it (see :attr:`as_numpy`). How and
                     why pool rows are used: the module docstring of
                     ``database/project_db/pjt_housing.py`` ("POOLED 3D STORAGE"),
                     sections 3 and 7.
        :type data: :class:`numpy.ndarray` | None
        """

        self._db_id = db_id
        self._root = None      # None  → this instance IS the root
        self._delegators = []  # only populated on the root instance

        if z is None:
            self.is2d = True
            z = 0.0
        else:
            self.is2d = False

        if data is None:
            self._data = np.ascontiguousarray(np.array([x, y, z], dtype=np.float32))
        else:
            self._data = data

        self.__callbacks__ = []
        self.__unbound_callbacks__ = []
        self.__ref_count__ = 0

    @property
    @dump_property(severity=1)
    @_check_types.do
    def db_id(self) -> bytes | None:
        """
        The canonical database id of the point.

        A point attached to a root with :meth:`attach` reports the root's id, in one
        attribute access with no chain walk, so every point of a group reports the id of
        the root that owns the live database row.

        :returns: The id, or ``None`` for a point without a row.
        :rtype: bytes | None
        """

        if self._root is not None:
            return self._root.db_id

        return self._db_id

    @db_id.setter
    @_check_types.do
    def db_id(self, value: bytes | None) -> None:
        """
        Set this point's own database id.

        :param value: The new id.
        :type value: bytes | None
        """

        self._db_id = value

    @_check_types.do
    def __enter__(self) -> _Self:
        """
        Start batching: hold back callbacks until the block is left.

        An attached point enters its root instead.

        :returns: This point.
        :rtype: :class:`Point`
        """

        if self._root is None:
            self.__ref_count__ += 1
        else:
            self._root.__enter__()
        return self

    @_check_types.do
    def __exit__(self, exc_type: type[BaseException] | None, exc_val: BaseException | None,
                 exc_tb: types.TracebackType | None) -> None:
        """
        End a batching block.

        No callbacks are fired here.

        :param exc_type: Type of an exception raised in the block, if any.
        :type exc_type: type[BaseException] | None

        :param exc_val: The exception, if any.
        :type exc_val: BaseException | None

        :param exc_tb: Its traceback, if any.
        :type exc_tb: :class:`types.TracebackType` | None
        """

        if self._root is None:
            self.__ref_count__ -= 1
        else:
            self._root.__exit__(exc_type, exc_val, exc_tb)

    @property
    @dump_property(severity=2)
    @_check_types.do
    def x(self) -> float:
        """
        The X coordinate.

        :returns: Current X component.
        :rtype: float
        """

        return float(str(self._data[0]))

    @x.setter
    @_check_types.do
    def x(self, value: float | int | _d) -> None:
        """
        Set the X component and fire the callbacks (unless batching).

        An attached point sets the root's component.

        :param value: New X value.
        :type value: float | int | :class:`~harness_designer.geometry.decimal.Decimal`
        """

        if self._root is not None:
            self._root.x = value
            return

        self._data[0] = float(value)
        self._process_callbacks()

    @property
    @dump_property(severity=2)
    @_check_types.do
    def y(self) -> float:
        """
        The Y coordinate.

        :returns: Current Y component.
        :rtype: float
        """

        return float(str(self._data[1]))

    @y.setter
    @_check_types.do
    def y(self, value: float | int | _d) -> None:
        """
        Set the Y component and fire the callbacks (unless batching).

        An attached point sets the root's component.

        :param value: New Y value.
        :type value: float | int | :class:`~harness_designer.geometry.decimal.Decimal`
        """

        if self._root is not None:
            self._root.y = value
            return

        self._data[1] = float(value)
        self._process_callbacks()

    @property
    @dump_property(severity=2)
    @_check_types.do
    def z(self) -> float:
        """
        The Z coordinate.

        :returns: Current Z component.
        :rtype: float
        """

        return float(str(self._data[2]))

    @z.setter
    @_check_types.do
    def z(self, value: float | int | _d) -> None:
        """
        Set the Z component and fire the callbacks (unless batching).

        An attached point sets the root's component.

        :param value: New Z value.
        :type value: float | int | :class:`~harness_designer.geometry.decimal.Decimal`
        """

        if self._root is not None:
            self._root.z = value
            return

        self._data[2] = float(value)
        self._process_callbacks()

    @_check_types.do
    def _leave_pool(self) -> None:
        """
        Take a private copy of the data so the point no longer aliases a pool row.

        Called by ``SlotPool.release`` for a point that outlives its block (see the
        module docstring of ``database/project_db/pjt_housing.py`` ("POOLED 3D
        STORAGE"), section 3).
        """

        self._data = self._data.copy()

    @_check_types.do
    def _join_pool(self, view: np.ndarray) -> None:
        """
        Move this point's data into a pool row and use the row from now on.

        The opposite of :meth:`_leave_pool`, for a point that already existed (a wire end
        dropped on a cavity or terminal, say) when the row it stands for was given a
        slot. The point's own array is the live value, so it is copied INTO the slot,
        never read back out of it. The coordinates do not change, so no callback fires. A
        holder of the old array (handed out by :attr:`as_numpy`) keeps a private copy
        that is no longer updated.

        :param view: A float32 ``(3,)`` row of a pool.
        :type view: :class:`numpy.ndarray`
        """

        view[:] = self._data
        self._data = view

    @_check_types.do
    def copy(self) -> "Point":
        """
        Return a new point with the same coordinates and no ``db_id``.

        The copy is not in the singleton registry and has no callbacks. Use it for a
        snapshot in temporary calculations. Never give a copy a ``db_id``: anything that
        takes part in the callback chain has to use the singleton itself.

        :returns: The new point.
        :rtype: :class:`Point`
        """

        return Point(*[float(str(item)) for item in self._data.tolist()])

    @staticmethod
    @_check_types.do
    def __other_to_decimal(other: _Union[_d, float, "Point", np.ndarray]) -> tuple[_d, _d, _d]:
        """
        Turn an operand into three decimal components.

        A single number applies to all three components.

        :param other: The operand.
        :type other: :class:`~harness_designer.geometry.decimal.Decimal` | float | :class:`Point` | :class:`numpy.ndarray`

        :returns: Decimal ``(x, y, z)``.
        :rtype: tuple[:class:`~harness_designer.geometry.decimal.Decimal`, :class:`~harness_designer.geometry.decimal.Decimal`, :class:`~harness_designer.geometry.decimal.Decimal`]

        :raises TypeError: ``other`` is of an unsupported type.
        """

        if isinstance(other, np.ndarray):
            x, y, z = [_d(str(item)) for item in other.tolist()]
        elif isinstance(other, Point):
            x, y, z = other.as_decimal
        elif isinstance(other, float):
            x = y = z = _d(other)
        elif isinstance(other, _d):
            x = y = z = other
        else:
            raise TypeError(f'incorrect type "{type(other)}"')

        return x, y, z

    @_check_types.do
    def __iadd__(self, other: _Union["Point", np.ndarray, float]) -> _Self:
        """
        Add to this point in place and fire the callbacks (unless batching).

        This is the primary way to move a shared point: every object that bound a
        callback (wires, bundles, layouts and so on) recomputes its geometry::

            # Move a wire endpoint and everything connected to it
            position += delta

        :param other: What to add; a single number is added to all components.
        :type other: :class:`Point` | :class:`numpy.ndarray` | float

        :returns: This point.
        :rtype: :class:`Point`

        :raises TypeError: ``other`` is of an unsupported type.
        """

        if self._root is not None:
            self._root += other
            return self

        x1, y1, z1 = self.as_decimal
        x2, y2, z2 = self.__other_to_decimal(other)

        self._data[0] = x1 + x2
        self._data[1] = y1 + y2
        self._data[2] = z1 + z2

        self._process_callbacks()

        return self

    @_check_types.do
    def __add__(self, other: _Union["Point", np.ndarray, float, _d]) -> "Point":
        """
        Return the sum as a new point with no ``db_id`` and no callbacks.

        Fires nothing on this point. Use ``+=`` to move a shared point.

        :param other: What to add.
        :type other: :class:`Point` | :class:`numpy.ndarray` | float | :class:`~harness_designer.geometry.decimal.Decimal`

        :returns: The new point.
        :rtype: :class:`Point`

        :raises TypeError: ``other`` is of an unsupported type.
        """

        x1, y1, z1 = self.as_decimal
        x2, y2, z2 = self.__other_to_decimal(other)

        return Point(x1 + x2, y1 + y2, z1 + z2)

    @_check_types.do
    def __isub__(self, other: _Union["Point", np.ndarray, float, _d]) -> _Self:
        """
        Subtract from this point in place and fire the callbacks.

        :param other: What to subtract.
        :type other: :class:`Point` | :class:`numpy.ndarray` | float | :class:`~harness_designer.geometry.decimal.Decimal`

        :returns: This point.
        :rtype: :class:`Point`

        :raises TypeError: ``other`` is of an unsupported type.
        """

        if self._root is not None:
            self._root -= other
            return self

        x1, y1, z1 = self.as_decimal
        x2, y2, z2 = self.__other_to_decimal(other)

        self._data[0] = x1 - x2
        self._data[1] = y1 - y2
        self._data[2] = z1 - z2

        self._process_callbacks()

        return self

    @_check_types.do
    def __sub__(self, other: _Union["Point", np.ndarray, float, _d]) -> "Point":
        """
        Return the difference as a new point with no ``db_id`` and no callbacks.

        :param other: What to subtract.
        :type other: :class:`Point` | :class:`numpy.ndarray` | float | :class:`~harness_designer.geometry.decimal.Decimal`

        :returns: The new point.
        :rtype: :class:`Point`

        :raises TypeError: ``other`` is of an unsupported type.
        """

        x1, y1, z1 = self.as_decimal
        x2, y2, z2 = self.__other_to_decimal(other)

        return Point(x1 - x2, y1 - y2, z1 - z2)

    @_check_types.do
    def __imul__(self, other: _Union[float, "Point", np.ndarray, _d]) -> _Self:
        """
        Multiply component-wise in place and fire the callbacks.

        Used mainly for scaling, such as turning a unit-space VBO endpoint into world
        space::

            stop_local *= scale  # scale is Point(diameter, diameter, diameter)

        :param other: The factors; a single number applies to all components.
        :type other: float | :class:`Point` | :class:`numpy.ndarray` | :class:`~harness_designer.geometry.decimal.Decimal`

        :returns: This point.
        :rtype: :class:`Point`

        :raises TypeError: ``other`` is of an unsupported type.
        """

        if self._root is not None:
            self._root *= other
            return self

        x1, y1, z1 = self.as_decimal
        x2, y2, z2 = self.__other_to_decimal(other)

        self._data[0] = x1 * x2
        self._data[1] = y1 * y2
        self._data[2] = z1 * z2

        self._process_callbacks()

        return self

    @_check_types.do
    def __mul__(self, other: _Union[float, "Point", np.ndarray, _d]) -> "Point":
        """
        Return the component-wise product as a new point with no ``db_id``.

        :param other: The factors.
        :type other: float | :class:`Point` | :class:`numpy.ndarray` | :class:`~harness_designer.geometry.decimal.Decimal`

        :returns: The new point.
        :rtype: :class:`Point`

        :raises TypeError: ``other`` is of an unsupported type.
        """

        x1, y1, z1 = self.as_decimal
        x2, y2, z2 = self.__other_to_decimal(other)

        return Point(x1 * x2, y1 * y2, z1 * z2)

    @_check_types.do
    def __itruediv__(self, other: _Union[float, "Point", np.ndarray, _d]) -> _Self:
        """
        Divide component-wise in place and fire the callbacks.

        :param other: The divisors.
        :type other: float | :class:`Point` | :class:`numpy.ndarray` | :class:`~harness_designer.geometry.decimal.Decimal`

        :returns: This point.
        :rtype: :class:`Point`

        :raises TypeError: ``other`` is of an unsupported type.
        """

        if self._root is not None:
            self._root /= other
            return self

        x1, y1, z1 = self.as_decimal
        x2, y2, z2 = self.__other_to_decimal(other)

        self._data[0] = x1 / x2
        self._data[1] = y1 / y2
        self._data[2] = z1 / z2

        self._process_callbacks()

        return self

    @_check_types.do
    def __truediv__(self, other: _Union[_d, float, "Point", np.ndarray]) -> "Point":
        """
        Return the component-wise quotient as a new point with no ``db_id``.

        :param other: The divisors.
        :type other: :class:`~harness_designer.geometry.decimal.Decimal` | float | :class:`Point` | :class:`numpy.ndarray`

        :returns: The new point.
        :rtype: :class:`Point`

        :raises TypeError: ``other`` is of an unsupported type.
        """

        x1, y1, z1 = self.as_decimal
        x2, y2, z2 = self.__other_to_decimal(other)

        return Point(x1 / x2, y1 / y2, z1 / z2)

    @_check_types.do
    def __matmul__(self, other: _Union[np.ndarray, "_angle.Angle"]) -> "Point":
        """
        Return a new point (no ``db_id``) rotated by ``other``.

        The rotation is applied to the coordinate array through the quaternion form, for
        speed. No callbacks fire; use ``@=`` to rotate a shared point and propagate the
        change.

        :param other: An angle, a 3-element Euler array or a 4-element quaternion array.
        :type other: :class:`numpy.ndarray` | :class:`~harness_designer.geometry.angle.angle.Angle`

        :returns: The rotated point.
        :rtype: :class:`Point`

        :raises TypeError: An array that has neither 3 nor 4 elements.
        """

        if isinstance(other, np.ndarray):
            if other.shape[0] == 3:
                angle = _angle.Angle.from_euler(*[float(str(v)) for v in other.tolist()])
            elif other.shape[0] == 4:
                angle = _angle.Angle.from_quat(*[float(str(v)) for v in other.tolist()])
            else:
                raise TypeError
        else:
            angle = other

        # a copy: as_numpy is this point's own data, rotating it would move this point
        p = self.as_numpy.copy()
        p @= angle._q  # NOQA

        rotated = Point(*[float(str(item)) for item in p.tolist()])

        return rotated

    @_check_types.do
    def __imatmul__(self, other: _Union[np.ndarray, "_angle.Angle"]) -> "Point":
        """
        Rotate this point in place about the origin and fire the callbacks.

        Used to rotate a shared point, and so everything connected to it, when the owning
        object's angle changes::

            # Rotate a branch position when the transition is rotated
            with branch_point:
                branch_point -= transition_centre
                branch_point @= angle_delta

            branch_point += transition_centre
            # the callbacks fire on this +=, outside the with block

        :param other: An angle, a 3-element Euler array or a 4-element quaternion array.
        :type other: :class:`numpy.ndarray` | :class:`~harness_designer.geometry.angle.angle.Angle`

        :returns: This point.
        :rtype: :class:`Point`

        :raises TypeError: An array that has neither 3 nor 4 elements.

        :raises RuntimeError: ``other`` is neither an array nor an angle.
        """

        if self._root is not None:
            self._root @= other
            return self

        if isinstance(other, np.ndarray):
            if other.shape[0] == 3:
                angle = _angle.Angle.from_euler(*[float(str(v)) for v in other.tolist()])
            elif other.shape[0] == 4:
                angle = _angle.Angle.from_quat(*[float(str(v)) for v in other.tolist()])
            else:
                raise TypeError
        elif isinstance(other, _angle.Angle):
            angle = other

        else:
            raise RuntimeError

        p = self.as_numpy
        p @= angle._q  # NOQA

        self._data[0] = p[0]
        self._data[1] = p[1]
        self._data[2] = p[2]

        self._process_callbacks()

        return self

    @_check_types.do
    def set_angle(self, angle: "_angle.Angle", origin: "Point") -> None:
        """
        Rotate this point about another point, in place, and fire the callbacks.

        This is the correct way to rotate a shared point about an arbitrary pivot; the
        translate, rotate, translate sequence is done internally::

            branch_point.set_angle(delta_angle, transition_centre)

        :param angle: The rotation.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle`

        :param origin: The pivot.
        :type origin: :class:`Point`
        """

        if self._root is not None:
            self._root.set_angle(angle, origin)
            return

        p = self.copy()

        p -= origin
        p @= angle
        p += origin

        x, y, z = p.as_float
        self._data[0] = x
        self._data[1] = y
        self._data[2] = z

        self._process_callbacks()

    @_check_types.do
    def _on_delegate_changed(self, delegate: "Point") -> None:
        """
        Follow a change of the root this point is attached to.

        Copies the root's data into this point's own array, which keeps raw array aliases
        (the culling pipeline's) current, then fires this point's callbacks. The root
        fires its own callbacks first and then calls each delegator, so one change fires
        every callback of every point in the group exactly once.

        :param delegate: The root point that changed.
        :type delegate: :class:`Point`
        """

        # Sync our buffer from the root's buffer (keeps culling pipeline's
        # raw numpy alias current) then fire every callback registered on
        # this Point so all connected 3D objects update their geometry.
        # Called automatically by the root's _process_callbacks whenever the
        # root's coordinates change; the root fires its OWN registered
        # callbacks first, then each delegator receives this call in turn.
        # Result: one mutation anywhere in the chain fires every callback
        # on every point in the chain exactly once.
        np.copyto(self._data, delegate._data)
        self._process_callbacks()

    @_check_types.do
    def attach(self, other: "Point") -> None:
        """
        Attach another point to this one as a delegator.

        ``self`` is the parent (root) and ``other`` the child. When ``self`` is itself
        attached to a root, ``other`` is attached to that root instead. Nothing happens
        when ``other`` is already in the group.

        After the call:

        * Every change made through ``other`` is forwarded straight to the root, with no
          chain traversal.
        * Whenever the root changes, every point of the group has its array updated in
          place (so raw buffer aliases stay current) and its callbacks fired, each
          exactly once, the root first.
        * ``other.db_id`` returns the root's id.

        When ``other`` was itself a root, its delegators are moved onto the new root so
        the structure stays flat. ``other`` is removed from the singleton registry, as
        the root now owns the entry for the id.

        Call ``detach()`` on ``other``'s database row first, so that coordinate changes
        no longer write back to its temporary row::

            pjt_preview.detach()
            shared_point.attach(pjt_preview.point)

        :param other: The point to attach.
        :type other: :class:`Point`
        """

        # Actual root: self if standalone/root, else self._root (one lookup)
        actual_root = self if self._root is None else self._root

        # Guard: other is already part of this chain.
        # Because the structure is always flat, both conditions are O(1):
        #   other is actual_root       → would create a self-reference
        #   other._root is actual_root → other is already a delegator here
        if other is actual_root or other._root is actual_root:
            return

        # If other is already a delegator somewhere, remove it cleanly first
        if other._root is not None:
            old_root = other._root
            old_root.unbind(other._on_delegate_changed)
            old_root._delegators = [r for r in old_root._delegators
                                    if r() is not other]

        # If other was itself a root with delegators, absorb them all into
        # actual_root so the structure stays flat after this call.
        for ref in other._delegators[:]:
            child = ref()
            if child is None:
                continue

            other.unbind(child._on_delegate_changed)  # NOQA
            actual_root.bind(child._on_delegate_changed)  # NOQA
            child._root = actual_root
            actual_root._delegators.append(ref)

        other._delegators.clear()

        # Remove other from the PointMeta singleton registry.  actual_root
        # now owns the canonical entry for this db_id.
        if other._db_id is not None:
            with PointMeta._instances_lock:  # NOQA
                PointMeta._instances.pop(other._db_id, None)  # NOQA

        other._root = actual_root
        np.copyto(other._data, actual_root._data)
        actual_root.bind(other._on_delegate_changed)
        actual_root._delegators.append(weakref.ref(other))

    @_check_types.do
    def detach(self) -> None:
        """
        Sever this point's delegation and make it a standalone root again.

        The point is put back in the singleton registry under its own ``db_id`` so later
        lookups return it. Does nothing when the point is not attached.
        """

        if self._root is not None:
            root = self._root
            root.unbind(self._on_delegate_changed)
            root._delegators = [r for r in root._delegators if r() is not self]
            self._root = None
            if self._db_id is not None:
                with PointMeta._instances_lock:  # NOQA
                    PointMeta._instances[self._db_id] = weakref.ref(self)  # NOQA

    @_check_types.do
    def get_angle(self, origin: "Point") -> "_angle.Angle":
        """
        Return the angle from another point to this one.

        :param origin: The point the direction starts at.
        :type origin: :class:`Point`

        :returns: The angle.
        :rtype: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

        return _angle.Angle.from_points(origin, self)

    @_check_types.do
    def __bool__(self) -> bool:
        """
        Tell whether the point is away from the origin.

        Used to tell uninitialised points (such as branch positions that
        ``_build_model`` has not computed yet) from real ones.

        :returns: ``False`` when all three components are close to zero by
                  ``numpy.isclose``.
        :rtype: bool
        """

        arr = np.array([0.0, 0.0, 0.0], dtype=np.float32)
        return not all(np.isclose(self._data, arr))

    @_check_types.do
    def __eq__(self, other: _Union["Point", "_angle.Angle", "_line.Line", "_quaternion.Quaternion", np.ndarray, tuple, list, float, int, None]) -> bool:
        """
        Compare two points component-wise, within ``numpy.isclose`` tolerance.

        :param other: Value to compare against; anything that is not a :class:`Point` is
                      unequal.
        :type other: :class:`Point` | :class:`~harness_designer.geometry.angle.angle.Angle` | :class:`~harness_designer.geometry.line.Line` | :class:`~harness_designer.geometry.angle.quaternion.Quaternion` | :class:`numpy.ndarray` | tuple | list | float | int | None

        :returns: ``True`` when all coordinates are close.
        :rtype: bool
        """

        if not isinstance(other, Point):
            return False

        return all(np.isclose(self._data, other.as_numpy))

    @_check_types.do
    def __ne__(self, other: _Union["Point", "_angle.Angle", "_line.Line", "_quaternion.Quaternion", np.ndarray, tuple, list, float, int, None]) -> bool:
        """
        The negation of :meth:`__eq__`.

        :param other: Value to compare against; anything that is not a :class:`Point` is
                      unequal.
        :type other: :class:`Point` | :class:`~harness_designer.geometry.angle.angle.Angle` | :class:`~harness_designer.geometry.line.Line` | :class:`~harness_designer.geometry.angle.quaternion.Quaternion` | :class:`numpy.ndarray` | tuple | list | float | int | None

        :returns: ``True`` when any coordinate differs.
        :rtype: bool
        """

        return not self.__eq__(other)

    @property
    @_check_types.do
    def as_decimal(self) -> tuple[_d, _d, _d]:
        """
        The coordinates as decimals, for precise arithmetic.

        :returns: ``(x, y, z)``.
        :rtype: tuple[:class:`~harness_designer.geometry.decimal.Decimal`, :class:`~harness_designer.geometry.decimal.Decimal`, :class:`~harness_designer.geometry.decimal.Decimal`]
        """

        x, y, z = self.as_float
        return _d(x), _d(y), _d(z)

    @property
    @_check_types.do
    def as_float(self) -> tuple[float, float, float]:
        """
        The coordinates as plain floats.

        :returns: ``(x, y, z)``.
        :rtype: tuple[float, float, float]
        """

        x, y, z = [float(str(v)) for v in self._data.tolist()]
        return x, y, z

    @property
    @_check_types.do
    def as_int(self) -> tuple[int, int, int]:
        """
        The coordinates truncated to integers.

        :returns: ``(x, y, z)``.
        :rtype: tuple[int, int, int]
        """

        x, y, z = self.as_float
        return int(x), int(y), int(z)

    @property
    @_check_types.do
    def as_numpy(self) -> np.ndarray:
        """
        The underlying float32 array itself, not a copy.

        This is central to how the 3D culling pipeline stays current without explicit
        synchronisation.

        How it fits into the culling pipeline:

        When a 3D object is registered with the canvas, ``Base3D.__init__`` does::

            self.numpy_position = self._position.as_numpy

        which keeps a direct reference to the point's own ``_data`` buffer. The canvas
        then builds a culling row::

            [aabb_min, aabb_max, pos, is_opaque, obj_address]

        where ``pos`` is that same buffer. When the position changes
        (``_update_position``)::

            self.numpy_position[:] = position.as_numpy

        the write goes into the existing buffer, which the row already references, so the
        Cython culling code sees the new position on its next read, with no row rebuild,
        re-registration or copying.

        The GIL boundary:

        The culling code runs ``with nogil:``, so Python objects cannot cross into it.
        The position gets through because it is a raw C pointer into a NumPy buffer. The
        scene object itself crosses differently::

            obj_ref     = weakref.ref(obj, self.__remove_obj_ref)
            obj_address = id(obj_ref)           # an integer, crosses freely
            row.append(obj_address)

        ``id()`` is the address of the weak reference object. After the nogil block the
        canvas rebuilds it::

            obj_ref = ctypes.cast(ref_address, ctypes.py_object).value
            obj     = obj_ref()

        If the object was collected while the culling thread ran, ``obj_ref()`` returns
        ``None`` and the row is skipped. This is safe: the weak reference object is kept
        alive by ``self._object_refs``, so the address stays valid, and calling a dead
        weak reference just returns ``None``.

        Why this must not return a copy:

        A copy would leave the culling row holding a snapshot that goes stale as soon as
        the point moves. Returning the buffer means every in-place write reaches the
        culling data with no extra work.

        Never mutate the returned array directly::

            point.as_numpy[0] = 10.0  # WRONG, skips _process_callbacks()

        Use the setters or in-place operators, which fire the callbacks (geometry
        recalculation, AABB rebuild and so on).

        :returns: The point's ``(3,)`` float32 array.
        :rtype: :class:`numpy.ndarray`
        """

        return self._data

    @_check_types.do
    def __iter__(self) -> Iterable[float]:
        """
        Iterate over the coordinates.

        :returns: Iterator giving ``x``, ``y`` and ``z``.
        :rtype: collections.abc.Iterable[float]
        """

        return iter(self.as_float)

    @_check_types.do
    def __str__(self) -> str:
        """
        Return a readable coordinate string.

        :returns: ``'X: ..., Y: ..., Z: ...'``.
        :rtype: str
        """

        return f'X: {self.x}, Y: {self.y}, Z: {self.z}'

    @_check_types.do
    def __le__(self, other: "Point") -> bool:
        """
        Tell whether every component is less than or equal to the other point's.

        :param other: Point to compare against.
        :type other: :class:`Point`

        :returns: ``True`` when all components are.
        :rtype: bool
        """

        x1, y1, z1 = self
        x2, y2, z2 = other
        return x1 <= x2 and y1 <= y2 and z1 <= z2

    @_check_types.do
    def __ge__(self, other: "Point") -> bool:
        """
        Tell whether every component is greater than or equal to the other point's.

        :param other: Point to compare against.
        :type other: :class:`Point`

        :returns: ``True`` when all components are.
        :rtype: bool
        """

        x1, y1, z1 = self
        x2, y2, z2 = other
        return x1 >= x2 and y1 >= y2 and z1 >= z2

    @_check_types.do
    def __neg__(self) -> "Point":
        """
        Return a new point with every coordinate negated.

        :returns: The negated point.
        :rtype: :class:`Point`
        """

        x, y, z = [float(str(v)) for v in self._data.tolist()]
        return Point(-x, -y, -z)

    @property
    @_check_types.do
    def inverse(self) -> "Point":
        """
        A new point with every coordinate negated (no ``db_id``, no callbacks).

        :returns: The same as ``-point``.
        :rtype: :class:`Point`
        """

        return -self


ZERO_POINT = Point(0.0, 0.0, 0.0)

from . import angle as _angle  # NOQA


if TYPE_CHECKING:
    from . import line as _line
    from .angle import quaternion as _quaternion
