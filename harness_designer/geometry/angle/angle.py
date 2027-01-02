# © 2025-2026 Kevin G. Schlosser

"""Angle wrappers that combine Euler angles and quaternions."""

from typing import TYPE_CHECKING
from typing import Self as _Self, Any, Union as _Union
from collections.abc import Callable, Iterable

import math
import threading
import weakref
import numpy as np

from . import quaternion as _quaternion
from .. import point as _point
from .. import slot_pool as _slot_pool
from ..decimal import Decimal as _d
from ... import app_mixins as _app_mixins
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from .. import line as _line


ONE = 1.0
TWO = 2.0


class AngleMeta(type):
    """
    Metaclass that reuses :class:`Angle` instances keyed by ``db_id``.

    Angles made without a ``db_id`` are always new objects.
    """

    _instances: dict[bytes, weakref.ReferenceType] = {}
    # Guards `_instances` against concurrent mutation from multiple threads
    # (main thread, DownloadManager background thread) and from weakref
    # callbacks that CPython can fire on an arbitrary thread. See the same
    # fix in geometry/point.py and database/global_db/bases.py.
    _instances_lock = threading.RLock()

    @classmethod
    @_check_types.do
    def _remove_instance(cls, ref: weakref.ReferenceType) -> None:
        """
        Remove a collected angle's entry from the cache.

        This is the callback of the weak references held in :attr:`_instances`.

        :param ref: The dead weak reference.
        :type ref: :class:`weakref.ReferenceType`
        """

        with cls._instances_lock:
            for key, value in cls._instances.items():
                if ref == value:
                    break
            else:
                return

            del cls._instances[key]

    @_check_types.do
    def __call__(cls, q: _quaternion.Quaternion | None = None,
                 euler_angles: list[float, float, float] | None = None,
                 db_id: bytes | None = None, euler_view: np.ndarray | None = None,
                 matrix_view: np.ndarray | None = None) -> "Angle":
        """
        Return the live angle for a ``db_id``, or a new one.

        When a live angle already exists for ``db_id`` it is returned and the other
        arguments are ignored.

        :param q: Quaternion backing the angle.
        :type q: :class:`~harness_designer.geometry.angle.quaternion.Quaternion` | None

        :param euler_angles: Euler angles in degrees.
        :type euler_angles: list[float] | None

        :param db_id: Cache key.
        :type db_id: bytes | None

        :param euler_view: Pool row that becomes the Euler storage.
        :type euler_view: :class:`numpy.ndarray` | None

        :param matrix_view: Pool row that becomes the matrix storage.
        :type matrix_view: :class:`numpy.ndarray` | None

        :returns: Shared or new angle.
        :rtype: :class:`Angle`
        """

        if db_id is not None:
            with cls._instances_lock:
                if db_id in cls._instances:
                    instance = cls._instances[db_id]()
                else:
                    instance = None

                if instance is None:
                    instance = super().__call__(q, euler_angles, db_id, euler_view, matrix_view)
                    cls._instances[db_id] = weakref.ref(instance, cls._remove_instance)
        else:
            instance = super().__call__(q, euler_angles, db_id, euler_view, matrix_view)

        return instance


@capturable(severity=2)
class Angle(_app_mixins.CallbackMixin, _slot_pool.PoolMember, metaclass=AngleMeta):
    """
    A rotation held as a quaternion, with Euler angles and a matrix.

    The quaternion is the rotation itself and the ``3 x 3`` column-vector matrix is
    kept in step with it. The Euler angles (degrees, :attr:`x`, :attr:`y`,
    :attr:`z`) are a cache that only exists when the angle was given some: without it
    they read as ``nan`` and setting them does nothing. Callbacks bound to the angle
    fire when it is changed, and ``db_id`` angles are shared (see
    :class:`AngleMeta`).
    """

    @_check_types.do
    def __array_ufunc__(self, func: np.ufunc, method: str, inputs: _Union["_point.Point", "Angle", "_line.Line", "_quaternion.Quaternion", np.ndarray, tuple, list, float, int, None], instance: _Union["_point.Point", "Angle", "_line.Line", "_quaternion.Quaternion", np.ndarray, tuple, list, float, int, None],
                         out: tuple[np.ndarray, ...] | None = None,
                         **kwargs: dict[str, Any]) -> _Union[np.ndarray, _quaternion.Quaternion, "Angle"]:  # NOQA
        """
        Handle NumPy ``matmul``, ``add`` and ``subtract`` with an angle on the right.

        ``matmul`` rotates the left array by the quaternion. For ``add`` and
        ``subtract`` the left array is read as Euler angles when its shape is ``(3,)``, a
        quaternion when it is ``(4,)`` and a rotation matrix otherwise, and the result is
        returned in the same form (written into ``out`` when given).

        :param func: The ufunc being invoked.
        :type func: :class:`numpy.ufunc`

        :param method: Name of the ufunc method.
        :type method: str

        :param inputs: The ufunc's first input.
        :type inputs: :class:`~harness_designer.geometry.point.Point` | :class:`Angle` | :class:`~harness_designer.geometry.line.Line` | :class:`~harness_designer.geometry.angle.quaternion.Quaternion` | :class:`numpy.ndarray` | tuple | list | float | int | None

        :param instance: The ufunc's second input; has to be an :class:`Angle`.
        :type instance: :class:`~harness_designer.geometry.point.Point` | :class:`Angle` | :class:`~harness_designer.geometry.line.Line` | :class:`~harness_designer.geometry.angle.quaternion.Quaternion` | :class:`numpy.ndarray` | tuple | list | float | int | None

        :param out: Output arrays supplied by NumPy.
        :type out: tuple[:class:`numpy.ndarray`, ...] | None

        :param kwargs: Other ufunc keyword arguments.
        :type kwargs: dict[str, Any]

        :returns: The result.
        :rtype: :class:`numpy.ndarray` | :class:`~harness_designer.geometry.angle.quaternion.Quaternion` | :class:`Angle`

        :raises RuntimeError: The ufunc is not handled, or the right operand is not an
                              angle.
        """

        if func == np.matmul:
            if isinstance(instance, Angle):
                # __matmul__
                if out is None:
                    return inputs @ self._q
                # __imatmul__
                else:
                    out_arr = out[0]
                    out_arr @= self._q
                    return out_arr

        if func == np.add:
            # numpy array is left hand and class instance is right hand
            if isinstance(instance, Angle):
                # __add__
                if out is None:
                    # euler angle array
                    if inputs.shape == (3,):
                        # arr = np.array(self.as_float, dtype=np.float32)
                        angle = self.from_euler(*[float(str(v)) for v in inputs.tolist()])
                        angle += self
                        return angle.as_euler_numpy
                    # quat array
                    elif inputs.shape == (4,):
                        angle = self.from_quat([float(str(v)) for v in inputs.tolist()])
                        angle += self
                        return angle.as_quat_numpy
                    # we assume this is a matrix array
                    else:
                        angle = self.from_matrix(inputs)
                        angle += self
                        return angle.as_matrix_numpy
                # __iadd__
                else:
                    out_arr = out[0]

                    # euler angle array
                    if out_arr.shape == (3,):
                        # arr = np.array(self.as_float, dtype=np.float32)
                        angle = self.from_euler(*[float(str(v)) for v in out_arr.tolist()])
                        angle += self
                        out_arr[:] = angle.as_euler_numpy
                        return out_arr
                    # quat array
                    elif out_arr.shape == (4,):
                        angle = self.from_quat([float(str(v)) for v in out_arr.tolist()])
                        angle += self
                        out_arr[:] = angle.as_quat_numpy
                        return out_arr

                    # we assume this is a matrix array
                    else:
                        angle = self.from_matrix(out_arr)
                        angle += self
                        out_arr[:] = angle.as_matrix_numpy
                        return out_arr

        if func == np.subtract:
            # numpy array is left hand and class instance is right hand
            if isinstance(instance, Angle):
                # __sub__
                if out is None:
                    # euler angle array
                    if inputs.shape == (3,):
                        # arr = np.array(self.as_float, dtype=np.float32)
                        angle = self.from_euler(*[float(str(v)) for v in inputs.tolist()])
                        angle -= self
                        return angle.as_euler_numpy
                    # quat array
                    elif inputs.shape == (4,):
                        angle = self.from_quat([float(str(v)) for v in inputs.tolist()])
                        angle -= self
                        return angle.as_quat_numpy
                    # we assume this is a matrix array
                    else:
                        angle = self.from_matrix(inputs)
                        angle -= self
                        return angle.as_matrix_numpy

                # __isub__
                else:
                    out_arr = out[0]

                    # euler angle array
                    if out_arr.shape == (3,):
                        # arr = np.array(self.as_float, dtype=np.float32)
                        angle = self.from_euler(*[float(str(v)) for v in out_arr.tolist()])
                        angle -= self
                        out_arr[:] = angle.as_euler_numpy
                        return out_arr
                    # quat array
                    elif out_arr.shape == (4,):
                        angle = self.from_quat([float(str(v)) for v in out_arr.tolist()])
                        angle -= self
                        out_arr[:] = angle.as_quat_numpy
                        return out_arr

                    # we assume this is a matrix array
                    else:
                        angle = self.from_matrix(out_arr)
                        angle -= self
                        out_arr[:] = angle.as_matrix_numpy
                        return out_arr

        raise RuntimeError

    @_check_types.do
    def __init__(self, q: _quaternion.Quaternion | None = None,
                 euler_angles: list[float, float, float] | None = None,
                 db_id: bytes | None = None, euler_view: np.ndarray | None = None,
                 matrix_view: np.ndarray | None = None):
        """
        Create an angle.

        :param q: Quaternion of the rotation; identity when omitted.
        :type q: :class:`~harness_designer.geometry.angle.quaternion.Quaternion` | None

        :param euler_angles: Euler angles in degrees to cache.
        :type euler_angles: list[float] | None

        :param db_id: Shared-instance identifier.
        :type db_id: bytes | None

        :param euler_view: A float32 ``(3,)`` pool row that becomes the Euler storage
                           (``euler_angles`` is then ignored). See :meth:`from_views`.
        :type euler_view: :class:`numpy.ndarray` | None

        :param matrix_view: A float32 ``(3, 3)`` pool row that becomes the matrix
                            storage; it is not recomputed.
        :type matrix_view: :class:`numpy.ndarray` | None
        """

        self.db_id = db_id

        if q is None:
            q = _quaternion.Quaternion(1.0, 0.0, 0.0, 0.0)

        self._q = q

        if euler_view is not None:
            self.__euler_angles = euler_view
        elif euler_angles is None:
            self.__euler_angles = None
        else:
            self.__euler_angles = np.array(euler_angles, dtype=np.float32)

        self.__callbacks__ = []
        self.__unbound_callbacks__ = []
        self.__ref_count__ = 0

        if matrix_view is None:
            self._matrix = self._q.as_matrix
        else:
            self._matrix = matrix_view

    @property
    @_check_types.do
    def inverse(self) -> "Angle":
        """
        The inverse rotation: applied after this one, it undoes it.

        Delegates to
        :meth:`~harness_designer.geometry.angle.quaternion.Quaternion.__neg__`; see
        there for the full distinction between this (compositional, "undo") and
        ``Quaternion.negation`` (component sign flip, the same rotation, never "undo").

        :returns: A new angle.
        :rtype: :class:`Angle`
        """

        q = -self._q
        return Angle(q)

    @_check_types.do
    def __neg__(self) -> "Angle":
        """
        Return the inverse rotation; ``-angle`` is exactly :attr:`inverse`.

        Provided so that ``point @= -angle`` reads naturally as "un-rotate this point".
        See :attr:`inverse` and, for the compositional inverse against same-rotation
        distinction,
        :meth:`~harness_designer.geometry.angle.quaternion.Quaternion.__neg__`.

        :returns: A new angle.
        :rtype: :class:`Angle`
        """

        q = -self._q
        return Angle(q)

    @property
    @_check_types.do
    def x(self) -> float:
        """
        The cached X Euler angle in degrees.

        :returns: The angle, or ``nan`` when there is no Euler cache.
        :rtype: float
        """

        if self.__euler_angles is None:
            # self.__euler_angles = self._q.as_euler
            return math.nan

        return float(str(self.__euler_angles[0]))

    @x.setter
    @_check_types.do
    def x(self, value: float) -> None:
        """
        Set the X Euler angle, rebuild the rotation and fire the callbacks.

        Does nothing when there is no Euler cache.

        :param value: New X angle in degrees.
        :type value: float
        """

        if self.__euler_angles is None:
            # self.__euler_angles = self._q.as_euler
            return

        self.__euler_angles[0] = value
        
        q = _quaternion.Quaternion.from_euler(*self.__euler_angles)
        self.__update_quat(q)

        self._process_callbacks()

    @_check_types.do
    def __update_quat(self, q: _quaternion.Quaternion) -> None:
        """
        Copy a quaternion's components into this angle's own and refresh the matrix.

        :param q: Source quaternion.
        :type q: :class:`~harness_designer.geometry.angle.quaternion.Quaternion`
        """

        self._q.w = q.w
        self._q.x = q.x
        self._q.y = q.y
        self._q.z = q.z
        self.__update_matrix()

    @property
    @_check_types.do
    def y(self) -> float:
        """
        The cached Y Euler angle in degrees.

        :returns: The angle, or ``nan`` when there is no Euler cache.
        :rtype: float
        """

        if self.__euler_angles is None:
            # self.__euler_angles = self._q.as_euler
            return math.nan

        return float(str(self.__euler_angles[1]))

    @y.setter
    @_check_types.do
    def y(self, value: float) -> None:
        """
        Set the Y Euler angle, rebuild the rotation and fire the callbacks.

        Does nothing when there is no Euler cache.

        :param value: New Y angle in degrees.
        :type value: float
        """

        if self.__euler_angles is None:
            # self.__euler_angles = self._q.as_euler
            return

        self.__euler_angles[1] = value
        q = _quaternion.Quaternion.from_euler(*self.__euler_angles)

        self.__update_quat(q)
        self._process_callbacks()

    @property
    @_check_types.do
    def z(self) -> float:
        """
        The cached Z Euler angle in degrees.

        :returns: The angle, or ``nan`` when there is no Euler cache.
        :rtype: float
        """

        if self.__euler_angles is None:
            # self.__euler_angles = self._q.as_euler
            return math.nan

        return float(str(self.__euler_angles[2]))

    @z.setter
    @_check_types.do
    def z(self, value: float) -> None:
        """
        Set the Z Euler angle, rebuild the rotation and fire the callbacks.

        Does nothing when there is no Euler cache.

        :param value: New Z angle in degrees.
        :type value: float
        """

        if self.__euler_angles is None:
            # self.__euler_angles = self._q.as_euler
            return

        self.__euler_angles[2] = value

        q = _quaternion.Quaternion.from_euler(*[float(str(v)) for v in self.__euler_angles.tolist()])

        self.__update_quat(q)
        self._process_callbacks()

    @_check_types.do
    def _leave_pool(self) -> None:
        """
        Take private copies of the quaternion, Euler angles and matrix.

        Called by ``SlotPool.release`` for an angle that outlives its block (see the
        module docstring of ``database/project_db/pjt_housing.py`` ("POOLED 3D
        STORAGE"), section 3).
        """

        self._q._data = self._q._data.copy()  # NOQA

        if self.__euler_angles is not None:
            self.__euler_angles = self.__euler_angles.copy()

        self._matrix = self._matrix.copy()

    @_check_types.do
    def copy(self) -> "Angle":
        """
        Return an unshared copy of this angle.

        :returns: A new angle with the same quaternion and, when there is one, the same
                  Euler cache.
        :rtype: :class:`Angle`
        """

        if self.__euler_angles is not None:
            return Angle.from_quat([float(str(v)) for v in self._q.as_numpy.tolist()], euler_angles=[float(str(v)) for v in self.__euler_angles.tolist()])
        else:
            return Angle.from_quat([float(str(v)) for v in self._q.as_numpy.tolist()])

    @staticmethod
    @_check_types.do
    def __get_quat_from_other(other: _Union["Angle", np.ndarray | _quaternion.Quaternion]) -> _quaternion.Quaternion:
        """
        Turn an angle-like operand into a quaternion.

        A ``(4,)`` array is read as a quaternion and a ``(3,)`` array as Euler angles in
        degrees.

        :param other: The operand.
        :type other: :class:`Angle` | :class:`numpy.ndarray` | :class:`~harness_designer.geometry.angle.quaternion.Quaternion`

        :returns: The quaternion.
        :rtype: :class:`~harness_designer.geometry.angle.quaternion.Quaternion`

        :raises ValueError: An array of another shape.

        :raises TypeError: An unsupported type.
        """

        if isinstance(other, Angle):
            quat_arr = other.as_quat_numpy
            quat = _quaternion.Quaternion(q=quat_arr)

        elif isinstance(other, np.ndarray):
            if other.shape == (4,):
                w, x, y, z = (float(item) for item in other)
                quat = _quaternion.Quaternion(w, x, y, z)
            elif other.shape == (3,):
                x, y, z = (float(item) for item in other)
                quat = _quaternion.Quaternion.from_euler(x, y, z)
            else:
                raise ValueError('array dimension is incorrect')
        elif isinstance(other, _quaternion.Quaternion):
            quat = other
        else:
            raise TypeError(f'invalid type "{type(other)}"')

        return quat

    @_check_types.do
    def __update_matrix(self) -> None:
        """
        Refresh the stored rotation matrix from the quaternion, in place.
        """

        matrix = self._q.as_matrix

        for i in range(3):
            for j in range(3):
                self._matrix[i][j] = matrix[i][j]

    @_check_types.do
    def __iadd__(self, other: _Union["Angle", np.ndarray]) -> _Self:
        """
        Compose this angle with another in place and fire the callbacks.

        When ``other`` is an angle and both have Euler angles, those are added component
        by component and the rotation is rebuilt from the sum. Otherwise the quaternions
        are composed.

        :param other: Angle, Euler array or quaternion array.
        :type other: :class:`Angle` | :class:`numpy.ndarray`

        :returns: This angle.
        :rtype: :class:`Angle`
        """

        if isinstance(other, Angle):
            x2, y2, z2 = other.x, other.y, other.z
            if math.nan not in (x2, y2, z2) and self.__euler_angles is not None:
                x1, y1, z1 = [_d(str(item)) for item in self.__euler_angles.tolist()]
                x2, y2, z2 = [_d(item) for item in (x2, y2, z2)]

                x1 += x2
                y1 += y2
                z1 += z2

                self.__euler_angles[0] = float(x1)
                self.__euler_angles[1] = float(y1)
                self.__euler_angles[2] = float(z1)

                q = _quaternion.Quaternion.from_euler(*[float(str(v)) for v in self.__euler_angles.tolist()])

                self.__update_quat(q)
                self._process_callbacks()
                return self

        self._q += self.__get_quat_from_other(other)
        self.__update_matrix()
        self._process_callbacks()
        return self

    @_check_types.do
    def __add__(self, other: _Union["Angle", np.ndarray]) -> "Angle":
        """
        Return the composition of this angle with another.

        When ``other`` is an angle and both have Euler angles the result is built from
        their component sums; otherwise the quaternions are composed and the result has
        no Euler cache.

        :param other: Angle, Euler array or quaternion array.
        :type other: :class:`Angle` | :class:`numpy.ndarray`

        :returns: A new angle.
        :rtype: :class:`Angle`
        """

        if isinstance(other, Angle):
            x2, y2, z2 = other.x, other.y, other.z
            if math.nan not in (x2, y2, z2) and self.__euler_angles is not None:
                x1, y1, z1 = [_d(str(item)) for item in self.__euler_angles.tolist()]
                x2, y2, z2 = [_d(item) for item in (x2, y2, z2)]

                x = x1 + x2
                y = y1 + y2
                z = z1 + z2

                return self.from_euler(float(x), float(y), float(z))

        q = self._q + self.__get_quat_from_other(other)

        return self.from_quat(q)

    @_check_types.do
    def __isub__(self, other: _Union["Angle", np.ndarray]) -> _Self:
        """
        Subtract another angle from this one in place and fire the callbacks.

        When ``other`` is an angle and both have Euler angles, those are subtracted
        component by component and the rotation is rebuilt. Otherwise the quaternion
        difference is taken.

        :param other: Angle, Euler array or quaternion array.
        :type other: :class:`Angle` | :class:`numpy.ndarray`

        :returns: This angle.
        :rtype: :class:`Angle`
        """

        if isinstance(other, Angle):
            x2, y2, z2 = other.x, other.y, other.z
            if math.nan not in (x2, y2, z2) and self.__euler_angles is not None:
                x1, y1, z1 = [_d(str(item)) for item in self.__euler_angles.tolist()]
                x2, y2, z2 = [_d(item) for item in (x2, y2, z2)]

                x1 -= x2
                y1 -= y2
                z1 -= z2

                self.__euler_angles[0] = float(x1)
                self.__euler_angles[1] = float(y1)
                self.__euler_angles[2] = float(z1)

                q = _quaternion.Quaternion.from_euler(*[float(str(v)) for v in self.__euler_angles.tolist()])

                self.__update_quat(q)
                self._process_callbacks()
                return self

        self._q -= self.__get_quat_from_other(other)
        self.__update_matrix()
        self._process_callbacks()
        return self

    @_check_types.do
    def __sub__(self, other: _Union["Angle", np.ndarray]) -> "Angle":
        """
        Return this angle minus another.

        When ``other`` is an angle and both have Euler angles the result is built from
        their component differences; otherwise from the quaternion difference, with no
        Euler cache.

        :param other: Angle, Euler array or quaternion array.
        :type other: :class:`Angle` | :class:`numpy.ndarray`

        :returns: A new angle.
        :rtype: :class:`Angle`
        """

        if isinstance(other, Angle):
            x2, y2, z2 = other.x, other.y, other.z
            if math.nan not in (x2, y2, z2) and self.__euler_angles is not None:
                x1, y1, z1 = [_d(str(item)) for item in self.__euler_angles.tolist()]
                x2, y2, z2 = [_d(item) for item in (x2, y2, z2)]

                x = x1 - x2
                y = y1 - y2
                z = z1 - z2

                return self.from_euler(float(x), float(y), float(z))

        q = self._q - self.__get_quat_from_other(other)
        return self.from_quat(q)

    @_check_types.do
    def __rmatmul__(self, other: np.ndarray | _point.Point) -> np.ndarray | _point.Point:
        """
        Rotate the left operand of ``@`` in place by this angle's quaternion.

        :param other: Vectors or point.
        :type other: :class:`numpy.ndarray` | :class:`~harness_designer.geometry.point.Point`

        :returns: The operand.
        :rtype: :class:`numpy.ndarray` | :class:`~harness_designer.geometry.point.Point`
        """

        other @= self._q
        return other

        # if isinstance(other, np.ndarray):
        #     if other.ndim == 1:
        #         result = self._matrix @ other
        #         other[:] = result
        #     else:
        #         other[:] = (self._matrix @ other.T).T
        # elif isinstance(other, _point.Point):
        #     values = self._matrix @ other.as_numpy
        #
        #     x = float(values[0])
        #     y = float(values[1])
        #     z = float(values[2])
        #
        #     with other:
        #         other.x = x
        #         other.y = y
        #
        #     other.z = z
        # else:
        #     raise RuntimeError('sanity check')
        #
        # return other

    @_check_types.do
    def __matmul__(self, other: np.ndarray | _point.Point) -> np.ndarray | _point.Point:
        """
        Apply this angle's quaternion to ``other`` as ``other @ quaternion``.

        :param other: Vectors or point.
        :type other: :class:`numpy.ndarray` | :class:`~harness_designer.geometry.point.Point`

        :returns: The rotated operand.
        :rtype: :class:`numpy.ndarray` | :class:`~harness_designer.geometry.point.Point`
        """

        other = other @ self._q
        return other

        # if isinstance(other, np.ndarray):
        #     if other.ndim == 1:
        #         return self._matrix @ other
        #     else:
        #         return (self._matrix @ other.T).T
        # elif isinstance(other, _point.Point):
        #     values = self._matrix @ other.as_numpy
        #     x = float(values[0])
        #     y = float(values[1])
        #     z = float(values[2])
        #
        #     other = _point.Point(x, y, z)
        # else:
        #     raise RuntimeError('sanity check')
        #
        # return other

    @_check_types.do
    def __bool__(self) -> bool:
        """
        Tell whether this is not the identity rotation.

        :returns: ``True`` when the quaternion is not close to ``(1, 0, 0, 0)``.
        :rtype: bool
        """

        arr = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
        return not all(np.isclose(self.as_quat_numpy, arr))

    @_check_types.do
    def __eq__(self, other: "Angle") -> bool:
        """
        Compare the quaternions of two angles, within ``numpy.isclose`` tolerance.

        ``q`` and ``-q`` compare unequal although they are the same rotation.

        :param other: Angle to compare against.
        :type other: :class:`Angle`

        :returns: ``True`` when the quaternions are close.
        :rtype: bool
        """

        other_arr = other.as_quat_numpy
        return all(np.isclose(other_arr, self.as_quat_numpy))

    @_check_types.do
    def __ne__(self, other: "Angle") -> bool:
        """
        The negation of :meth:`__eq__`.

        :param other: Angle to compare against.
        :type other: :class:`Angle`

        :returns: ``True`` when the quaternions are not close.
        :rtype: bool
        """

        return not self.__eq__(other)

    @property
    @_check_types.do
    def as_euler_numpy(self) -> np.ndarray | None:
        """
        The cached Euler angle array itself, in degrees.

        :returns: The ``(3,)`` array, or ``None`` when there is no cache.
        :rtype: :class:`numpy.ndarray` | None
        """

        return self.__euler_angles

    @property
    @dump_property(severity=2)
    @_check_types.do
    def as_euler_float(self) -> tuple[float, float, float]:
        """
        The cached Euler angles as floats, in degrees.

        :returns: ``(x, y, z)``; three ``nan`` values when there is no cache.
        :rtype: tuple[float, float, float]
        """

        if self.__euler_angles is None:
            return math.nan, math.nan, math.nan
        return tuple(float(str(item)) for item in self.__euler_angles.tolist())

    @property
    @_check_types.do
    def as_quat_numpy(self) -> np.ndarray:
        """
        The quaternion's ``(w, x, y, z)`` array itself.

        :returns: The component array.
        :rtype: :class:`numpy.ndarray`
        """

        return self._q.as_numpy

    @property
    @_check_types.do
    def as_quat_float(self) -> tuple[float, float, float, float]:
        """
        The quaternion components as floats.

        :returns: ``(w, x, y, z)``.
        :rtype: tuple[float, float, float, float]
        """

        return tuple(float(str(item)) for item in self._q.as_numpy.tolist())

    @property
    @_check_types.do
    def as_euler_int(self) -> tuple[int, int, int]:
        """
        The cached Euler angles truncated to integers.

        :returns: ``(x, y, z)``.
        :rtype: tuple[int, int, int]
        """

        return tuple(int(item) for item in self.as_euler_float)

    @property
    @_check_types.do
    def as_matrix_float(
        self
    ) -> tuple[list[float, float, float], list[float, float, float], list[float, float, float]]:
        """
        The rotation matrix as nested float lists.

        :returns: The three rows.
        :rtype: tuple[list[float], list[float], list[float]]
        """

        return tuple([float(str(item)) for item in row] for row in self._matrix.tolist())

    @property
    @_check_types.do
    def as_matrix_numpy(self) -> np.ndarray:
        """
        The stored ``3 x 3`` rotation matrix itself.

        It is the column-vector matrix (``R @ v``), while the rest of the code applies
        rotations to row vectors as ``v @ R.T``.

        :returns: The matrix.
        :rtype: :class:`numpy.ndarray`
        """

        return self._matrix

    @_check_types.do
    def __iter__(self) -> Iterable[float]:
        """
        Iterate over the Euler angles computed from the quaternion.

        The cached Euler angles are not used.

        :returns: Iterator giving X, Y and Z in degrees.
        :rtype: collections.abc.Iterable[float]
        """

        x, y, z = self._q.as_euler

        return iter([x, y, z])

    @_check_types.do
    def __str__(self) -> str:
        """
        Return a readable string of the Euler angles computed from the quaternion.

        :returns: ``'X: ..., Y: ..., Z: ...'``.
        :rtype: str
        """

        x, y, z = self._q.as_euler

        return f'X: {x}, Y: {y}, Z: {z}'

    @classmethod
    @_check_types.do
    def from_direction(cls, direction: np.ndarray) -> "Angle":
        """
        Create the rotation that takes the +Z axis onto a direction.

        Uses the "shortest arc between two unit vectors" identity (``w = 1 + dot``,
        ``xyz = cross(a, b)``, then normalise, which ``Quaternion.__init__`` does). It
        replaced an ``axis = cross(...) / |cross(...)|`` plus ``acos(dot)`` construction
        that had a real, confirmed bug: its "already aligned with a pole" special case
        snapped any direction within a 0.0001 dot-product tolerance of +/-Z (roughly the
        nearest 0.8 degrees of arc) to the exact pole rotation (identity, or the fixed
        180 degree flip about X), discarding the residual angle. For a smooth sweep of
        directions passing near a pole, which is what the per-tick growth directions of
        ``rotation_handlers/rotation_ring`` are (the rings now place their labels with
        the array form of this formula,
        ``geometry.batch.quaternions_from_directions``), that gave a frozen band of ticks
        all snapped to one flat orientation and then a visible jump where the general
        formula resumed. Confirmed by comparing both formulas' rotated axis across a
        sweep through the pole (2026-09-24): the old one holds flat for about 1.5 degrees
        around the pole and then jumps, this one traces a smooth curve with no
        discontinuity. ``w`` and ``xyz`` shrink together all the way to the antiparallel
        direction, the only place where both are zero; a direction that close to -Z is
        guarded and gets the half turn about X.

        :param direction: Unit vector to point +Z at. It must already be normalised.
        :type direction: :class:`numpy.ndarray`

        :returns: The angle, with no Euler cache.
        :rtype: :class:`Angle`
        """

        z_axis = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        dot = float(np.dot(z_axis, direction))

        if dot < -1.0 + 0.0001:
            # True antiparallel (both w and cross(a, b) below are the
            # zero vector here, nothing to normalize) -- any axis
            # perpendicular to Z gives the correct 180-degree flip; +X
            # is always perpendicular to Z, so it's a fixed, always-
            # valid choice, not just an arbitrary one.
            return cls.from_axis_angle(np.array([1.0, 0.0, 0.0]), math.pi)

        axis = np.cross(z_axis, direction)

        return cls.from_quat([1.0 + dot, float(axis[0]), float(axis[1]), float(axis[2])])

    @classmethod
    @_check_types.do
    def from_euler(cls, x: float, y: float, z: float, db_id: bytes | None = None) -> "Angle":
        """
        Create an angle from Euler angles in degrees.

        :param x: Rotation about the X axis.
        :type x: float

        :param y: Rotation about the Y axis.
        :type y: float

        :param z: Rotation about the Z axis.
        :type z: float

        :param db_id: Shared-instance identifier.
        :type db_id: bytes | None

        :returns: The angle, with the given values as its Euler cache.
        :rtype: :class:`Angle`
        """

        q = _quaternion.Quaternion.from_euler(x, y, z)  # NOQA
        ret = cls(q, [x, y, z], db_id)
        return ret

    @classmethod
    @_check_types.do
    def from_views(cls, quat_view: np.ndarray, euler_view: np.ndarray, matrix_view: np.ndarray,
                   db_id: bytes | None = None) -> "Angle":
        """
        Create an angle whose data are rows of a pool.

        The quaternion, Euler angles and rotation matrix ARE the given rows (see
        :mod:`~harness_designer.geometry.slot_pool`): nothing is copied, and a write by
        the pool's owner is seen by the angle and the other way round. The rows must stay
        the same arrays for the angle's whole life. How and why pool rows are used: see
        the module docstring of ``database/project_db/pjt_housing.py`` ("POOLED 3D
        STORAGE"), sections 3 and 7.

        :param quat_view: float32 ``(4,)`` row, ``(w, x, y, z)``.
        :type quat_view: :class:`numpy.ndarray`

        :param euler_view: float32 ``(3,)`` row, degrees.
        :type euler_view: :class:`numpy.ndarray`

        :param matrix_view: float32 ``(3, 3)`` row.
        :type matrix_view: :class:`numpy.ndarray`

        :param db_id: Shared-instance identifier.
        :type db_id: bytes | None

        :returns: The angle.
        :rtype: :class:`Angle`
        """

        q = _quaternion.Quaternion(q=quat_view)  # NOQA

        return cls(q, None, db_id, euler_view, matrix_view)

    @classmethod
    @_check_types.do
    def from_quat(cls, q: list[float, float, float, float] | np.ndarray | _quaternion.Quaternion,
                  euler_angles: list[float, float, float] | None = None, db_id: bytes | None = None) -> "Angle":
        """
        Create an angle from quaternion data.

        :param q: ``(w, x, y, z)`` components, or a quaternion that is then used as it
                  is.
        :type q: list[float] | :class:`numpy.ndarray` | :class:`~harness_designer.geometry.angle.quaternion.Quaternion`

        :param euler_angles: Euler angles in degrees to cache.
        :type euler_angles: list[float] | None

        :param db_id: Shared-instance identifier.
        :type db_id: bytes | None

        :returns: The angle.
        :rtype: :class:`Angle`
        """

        if not isinstance(q, _quaternion.Quaternion):
            q = _quaternion.Quaternion(*[float(item) for item in q])  # NOQA

        return cls(q, euler_angles, db_id)

    @classmethod
    @_check_types.do
    def from_matrix(cls, matrix: np.ndarray, db_id: bytes | None = None) -> "Angle":
        """
        Create an angle from a ``3 x 3`` rotation matrix.

        The quaternion with a non-negative ``w`` is chosen.

        :param matrix: Column-vector rotation matrix.
        :type matrix: :class:`numpy.ndarray`

        :param db_id: Shared-instance identifier.
        :type db_id: bytes | None

        :returns: The angle, with no Euler cache.
        :rtype: :class:`Angle`
        """

        m00 = matrix[0, 0]
        m01 = matrix[0, 1]
        m02 = matrix[0, 2]

        m10 = matrix[1, 0]
        m11 = matrix[1, 1]
        m12 = matrix[1, 2]

        m20 = matrix[2, 0]
        m21 = matrix[2, 1]
        m22 = matrix[2, 2]

        tr = m00 + m11 + m22

        if tr > 0.0:
            S = np.sqrt(tr + ONE) * TWO  # 4*w
            w = 0.25 * S
            x = (m21 - m12) / S
            y = (m02 - m20) / S
            z = (m10 - m01) / S
        elif m00 > m11 and m00 > m22:
            S = np.sqrt(ONE + m00 - m11 - m22) * TWO  # 4*x
            w = (m21 - m12) / S
            x = 0.25 * S
            y = (m01 + m10) / S
            z = (m02 + m20) / S
        elif m11 > m22:
            S = np.sqrt(ONE + m11 - m00 - m22) * TWO  # 4*y
            w = (m02 - m20) / S
            x = (m01 + m10) / S
            y = 0.25 * S
            z = (m12 + m21) / S
        else:
            S = np.sqrt(ONE + m22 - m00 - m11) * TWO  # 4*z
            w = (m10 - m01) / S
            x = (m02 + m20) / S
            y = (m12 + m21) / S
            z = 0.25 * S

        q = _quaternion.Quaternion(w, x, y, z)

        # Canonicalize to the positive-w double-cover representative --
        # deliberately Quaternion.negation here, NOT its unary "-" (that's
        # the multiplicative inverse, "undo this rotation" -- see
        # Quaternion.__neg__'s own docstring). This step never wants to
        # undo anything; it just needs the other valid quaternion for
        # the SAME rotation just extracted, whenever w came out negative
        # -- using -q here instead silently produced the inverse
        # rotation rather than the equivalent same-rotation
        # representative, for roughly half of all possible inputs.
        if q.w < 0:
            q = q.negation

        return cls(q, db_id=db_id)

    @classmethod
    @_check_types.do
    def from_points(cls, p1: _point.Point, p2: _point.Point,
                    db_id: bytes | None = None) -> "Angle":  # NOQA
        """
        Create the rotation that lines the object's forward axis up with a line.

        :param p1: Start point of the line.
        :type p1: :class:`~harness_designer.geometry.point.Point`

        :param p2: End point of the line.
        :type p2: :class:`~harness_designer.geometry.point.Point`

        :param db_id: Shared-instance identifier.
        :type db_id: bytes | None

        :returns: The angle; identity when the points (nearly) coincide.
        :rtype: :class:`Angle`

        :raises RuntimeError: No usable right vector can be computed.
        """

        # the sign for all of the verticies in the array needs to be flipped in
        # order to handle the -Z axis being near
        p1 = -p1.as_numpy
        p2 = -p2.as_numpy

        f = p2 - p1

        fn = np.linalg.norm(f)
        if fn < 1e-6:
            return cls(db_id=db_id)

        f = f / fn  # world-space direction of the line

        local_forward = np.array([0.0, 0.0, -1.0],
                                 dtype=np.float32)

        nz = np.nonzero(local_forward)[0][0]
        sign = np.sign(local_forward[nz])
        forward_world = f * sign

        up = np.asarray((0.0, 1.0, 0.0),
                        dtype=np.float32)

        if np.allclose(np.abs(np.dot(forward_world, up)), 1.0, atol=1e-8):
            up = np.array([0.0, 0.0, 1.0],
                          dtype=np.float32)

            if np.allclose(np.abs(np.dot(forward_world, up)), 1.0, atol=1e-8):
                up = np.array([1.0, 0.0, 0.0],
                              dtype=np.float32)

        right = np.cross(up, forward_world)  # NOQA

        rn = np.linalg.norm(right)
        if rn < 1e-6:
            raise RuntimeError("degenerate right vector")

        right = right / rn

        true_up = np.cross(forward_world, right)  # NOQA

        rot = np.column_stack((right, true_up, forward_world))

        return cls.from_matrix(rot, db_id)

    @classmethod
    @_check_types.do
    def from_frame(cls, pos: _point.Point, fwd_ref: _point.Point,
                   up_ref: _point.Point,
                   db_id: bytes | None = None) -> "Angle":
        """
        Create an angle from a full orientation frame: position, forward and up.

        Unlike :meth:`from_points` this does not assume world Y as up. Passing a point on
        the object's local Y axis keeps the roll correct through arbitrary rotations.

        :param pos: Object position in world space.
        :type pos: :class:`~harness_designer.geometry.point.Point`

        :param fwd_ref: Point along the object's local +Z in world space, 10 units out.
        :type fwd_ref: :class:`~harness_designer.geometry.point.Point`

        :param up_ref: Point along the object's local +Y in world space, 10 units out.
        :type up_ref: :class:`~harness_designer.geometry.point.Point`

        :param db_id: Shared-instance identifier.
        :type db_id: bytes | None

        :returns: The angle; identity when a reference point (nearly) coincides with
                  ``pos``. When forward and up are parallel, :meth:`from_points` of
                  ``pos`` and ``fwd_ref`` is used.
        :rtype: :class:`Angle`
        """

        pos_np = pos.as_numpy

        fwd = fwd_ref.as_numpy - pos_np
        fwd_n = np.linalg.norm(fwd)
        if fwd_n < 1e-6:
            return cls(db_id=db_id)
        fwd = fwd / fwd_n

        up = up_ref.as_numpy - pos_np
        up_n = np.linalg.norm(up)
        if up_n < 1e-6:
            return cls(db_id=db_id)
        up = up / up_n

        right = np.cross(up, fwd)
        rn = np.linalg.norm(right)
        if rn < 1e-6:
            return cls.from_points(pos, fwd_ref, db_id=db_id)
        right = right / rn

        true_up = np.cross(fwd, right)

        rot = np.column_stack((right, true_up, fwd))
        return cls.from_matrix(rot, db_id)

    @classmethod
    @_check_types.do
    def from_axis_angle(cls, axis: np.ndarray, angle: float, db_id: bytes | None = None) -> "Angle":
        """
        Create an angle from a rotation axis and an angle.

        :param axis: Rotation axis.
        :type axis: :class:`numpy.ndarray`

        :param angle: Rotation in radians.
        :type angle: float

        :param db_id: Shared-instance identifier.
        :type db_id: bytes | None

        :returns: The angle, with no Euler cache.
        :rtype: :class:`Angle`
        """

        return cls(_quaternion.Quaternion.from_axis_angle(axis, angle), db_id=db_id)
