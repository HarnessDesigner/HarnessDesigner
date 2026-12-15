# © 2025-2026 Kevin G. Schlosser

"""Quaternion math used by :mod:`harness_designer.geometry.angle`."""

from typing import TYPE_CHECKING
from typing import Self as _Self, Any, Union as _Union
from collections.abc import Iterable

import math
import types
import numpy as np

from ..decimal import Decimal as _d
from .. import point as _point
from ... import check_types as _check_types


if TYPE_CHECKING:
    from .. import line as _line
    from . import angle as _angle


ONE = _d(1.0)
TWO = _d(2.0)


class Quaternion:
    """
    A normalised quaternion used for 3D rotations.

    The components are held as ``(w, x, y, z)`` in :attr:`as_numpy`. It is normalised
    when created and when a ``with`` block on it is left. ``a + b`` composes
    rotations as ``b ⊗ a`` and ``a - b`` as ``a ⊗ b⁻¹``, and ``@`` rotates points and
    vectors.
    """

    @_check_types.do
    def __array_ufunc__(self, func: np.ufunc, _: str, inputs: _Union["_point.Point", "_angle.Angle", "_line.Line", "Quaternion", np.ndarray, tuple, list, float, int, None],
                        instance: _Union["_point.Point", "_angle.Angle", "_line.Line", "Quaternion", np.ndarray, tuple, list, float, int, None], out: tuple[np.ndarray, ...] | None = None,
                        **__: dict[str, Any]) -> _Union[np.ndarray, "Quaternion"]:
        """
        Handle NumPy ``matmul``, ``add`` and ``subtract`` with a quaternion on the right.

        ``matmul`` rotates the left array (in place when ``out`` is given). ``add`` and
        ``subtract`` treat a left array of shape ``(4,)`` as a quaternion.

        :param func: The ufunc being invoked.
        :type func: :class:`numpy.ufunc`

        :param _: Name of the ufunc method. Not used.
        :type _: str

        :param inputs: The ufunc's first input.
        :type inputs: :class:`~harness_designer.geometry.point.Point` | :class:`~harness_designer.geometry.angle.angle.Angle` | :class:`~harness_designer.geometry.line.Line` | :class:`Quaternion` | :class:`numpy.ndarray` | tuple | list | float | int | None

        :param instance: The ufunc's second input; has to be a :class:`Quaternion`.
        :type instance: :class:`~harness_designer.geometry.point.Point` | :class:`~harness_designer.geometry.angle.angle.Angle` | :class:`~harness_designer.geometry.line.Line` | :class:`Quaternion` | :class:`numpy.ndarray` | tuple | list | float | int | None

        :param out: Output arrays supplied by NumPy.
        :type out: tuple[:class:`numpy.ndarray`, ...] | None

        :param __: Other ufunc keyword arguments. Not used.
        :type __: dict[str, Any]

        :returns: The result array.
        :rtype: :class:`numpy.ndarray` | :class:`Quaternion`

        :raises RuntimeError: The ufunc or the operands are not handled.
        """

        if func == np.matmul:
            if isinstance(instance, Quaternion):
                w, x, y, z = self.as_float

                # Vectorized quaternion rotation formula
                qvec = np.array([x, y, z], dtype=np.float32)
                # __matmul__
                if out is None:
                    t = np.cross(qvec, inputs)  # NOQA
                    result = inputs + 2.0 * w * t + 2.0 * np.cross(qvec, t)  # NOQA

                    return result

                # __imatmul__
                else:
                    out_arr = out[0]

                    shape = out_arr.shape
                    if len(shape) == 1:
                        out_arr = out_arr.reshape(-1, 3)

                    t = np.cross(qvec, out_arr)  # NOQA
                    out_arr += (2.0 * w * t) + (2.0 * np.cross(qvec, t))  # NOQA

                    if len(shape) == 1:
                        out_arr = out_arr.reshape(-1)

                    return out_arr

        if func == np.add:
            # numpy array is left hand and class instance is right hand
            if isinstance(instance, Quaternion):
                # __add__
                if out is None:
                    # quat array
                    if inputs.shape == (4,):
                        q = Quaternion(q=inputs)
                        q += self
                        return q.as_numpy

                # __iadd__
                else:
                    out_arr = out[0]

                    if out_arr.shape == (4,):
                        q = Quaternion(q=out_arr)
                        q += self
                        out_arr[:] = q.as_numpy

                        return out_arr

        if func == np.subtract:
            # numpy array is left hand and class instance is right hand
            if isinstance(instance, Quaternion):
                # __sub__
                if out is None:
                    # quat array
                    if inputs.shape == (4,):
                        q = Quaternion(q=inputs)
                        q -= self
                        return q.as_numpy
                # __isub__
                else:
                    out_arr = out[0]
                    if out_arr.shape == (4,):
                        q = Quaternion(q=out_arr)
                        q -= self
                        out_arr[:] = q.as_numpy
                        return out_arr

        raise RuntimeError

    @_check_types.do
    def __normalize(self) -> None:
        """
        Scale the components in place to unit length.
        """

        norm = _d(np.linalg.norm(self._data))

        w, x, y, z = self.as_decimal

        w /= norm
        x /= norm
        y /= norm
        z /= norm

        self._data[0] = w
        self._data[1] = x
        self._data[2] = y
        self._data[3] = z

    @_check_types.do
    def __enter__(self) -> _Self:
        """
        Enter a block that changes several components before re-normalising.

        :returns: This quaternion.
        :rtype: :class:`Quaternion`
        """

        return self

    @_check_types.do
    def __exit__(self, exc_type: type[BaseException] | None, exc_val: BaseException | None,
                 exc_tb: types.TracebackType | None) -> None:
        """
        Normalise the quaternion on leaving the block.

        :param exc_type: Type of an exception raised in the block, if any.
        :type exc_type: type[BaseException] | None

        :param exc_val: The exception, if any.
        :type exc_val: BaseException | None

        :param exc_tb: Its traceback, if any.
        :type exc_tb: :class:`types.TracebackType` | None
        """

        self.__normalize()

    @_check_types.do
    def __init__(self, w: float | _d | None = None, x: float | _d | None = None, y: float | _d | None = None,
                 z: float | _d | None = None, q: np.ndarray | None = None):
        """
        Create a quaternion and normalise it.

        Give either the four components or an existing array. A supplied array is not
        copied: it becomes the storage and is normalised in place.

        :param w: Scalar component, used when ``q`` is not given.
        :type w: float | :class:`~harness_designer.geometry.decimal.Decimal` | None

        :param x: X component, used when ``q`` is not given.
        :type x: float | :class:`~harness_designer.geometry.decimal.Decimal` | None

        :param y: Y component, used when ``q`` is not given.
        :type y: float | :class:`~harness_designer.geometry.decimal.Decimal` | None

        :param z: Z component, used when ``q`` is not given.
        :type z: float | :class:`~harness_designer.geometry.decimal.Decimal` | None

        :param q: ``(w, x, y, z)`` array to wrap.
        :type q: :class:`numpy.ndarray` | None
        """

        if q is None:
            self._data = np.array([w, x, y, z], dtype=np.float32)
        else:
            self._data = q

        self.__normalize()

    @property
    @_check_types.do
    def w(self) -> float:
        """
        The scalar component.

        :returns: ``w``.
        :rtype: float
        """

        return float(self._data[0])

    @w.setter
    @_check_types.do
    def w(self, value: float | _d) -> None:
        """
        Set the scalar component. Does not re-normalise.

        :param value: New ``w``.
        :type value: float | :class:`~harness_designer.geometry.decimal.Decimal`
        """

        self._data[0] = value

    @property
    @_check_types.do
    def x(self) -> float:
        """
        The X component of the vector part.

        :returns: ``x``.
        :rtype: float
        """

        return float(self._data[1])

    @x.setter
    @_check_types.do
    def x(self, value: float | _d) -> None:
        """
        Set the X component. Does not re-normalise.

        :param value: New ``x``.
        :type value: float | :class:`~harness_designer.geometry.decimal.Decimal`
        """

        self._data[1] = value

    @property
    @_check_types.do
    def y(self) -> float:
        """
        The Y component of the vector part.

        :returns: ``y``.
        :rtype: float
        """

        return float(self._data[2])

    @y.setter
    @_check_types.do
    def y(self, value: float | _d) -> None:
        """
        Set the Y component. Does not re-normalise.

        :param value: New ``y``.
        :type value: float | :class:`~harness_designer.geometry.decimal.Decimal`
        """

        self._data[2] = value

    @property
    @_check_types.do
    def z(self) -> float:
        """
        The Z component of the vector part.

        :returns: ``z``.
        :rtype: float
        """

        return float(self._data[3])

    @z.setter
    @_check_types.do
    def z(self, value: float | _d) -> None:
        """
        Set the Z component. Does not re-normalise.

        :param value: New ``z``.
        :type value: float | :class:`~harness_designer.geometry.decimal.Decimal`
        """

        self._data[3] = value

    @property
    @_check_types.do
    def as_numpy(self) -> np.ndarray:
        """
        The underlying ``(w, x, y, z)`` array itself, not a copy.

        :returns: The component array.
        :rtype: :class:`numpy.ndarray`
        """

        return self._data

    @property
    @_check_types.do
    def as_float(self) -> list[float]:
        """
        The components as floats.

        :returns: ``[w, x, y, z]``.
        :rtype: list[float]
        """

        return [float(str(item)) for item in self._data.tolist()]

    @property
    @_check_types.do
    def as_decimal(self) -> tuple[_d, _d, _d, _d]:
        """
        The components as decimals.

        :returns: ``(w, x, y, z)``.
        :rtype: tuple[:class:`~harness_designer.geometry.decimal.Decimal`, :class:`~harness_designer.geometry.decimal.Decimal`, :class:`~harness_designer.geometry.decimal.Decimal`, :class:`~harness_designer.geometry.decimal.Decimal`]
        """

        w, x, y, z = self.as_float
        return _d(w), _d(x), _d(y), _d(z)

    @_check_types.do
    def __isub__(self, other: "Quaternion") -> _Self:
        """
        Replace this quaternion, in place, by ``self - other``.

        :param other: Quaternion to remove.
        :type other: :class:`Quaternion`

        :returns: This quaternion.
        :rtype: :class:`Quaternion`

        :raises TypeError: ``other`` is not a :class:`Quaternion`.
        """

        if not isinstance(other, Quaternion):
            raise TypeError

        new_q = self.__sub__(other).as_numpy

        with self:
            self._data[0] = new_q[0]
            self._data[1] = new_q[1]
            self._data[2] = new_q[2]
            self._data[3] = new_q[3]
        return self

    @_check_types.do
    def __sub__(self, other: "Quaternion") -> "Quaternion":
        """
        Return the difference ``self ⊗ other⁻¹``.

        :param other: Quaternion to remove.
        :type other: :class:`Quaternion`

        :returns: The difference.
        :rtype: :class:`Quaternion`

        :raises TypeError: ``other`` is not a :class:`Quaternion`.
        """

        if not isinstance(other, Quaternion):
            raise TypeError

        return self.__mul(-other, self)

    @staticmethod
    @_check_types.do
    def __mul(qa: "Quaternion", qb: "Quaternion") -> "Quaternion":
        """
        Return the Hamilton product ``qb ⊗ qa``.

        :param qa: The operand applied on the right of the product.
        :type qa: :class:`Quaternion`

        :param qb: The operand on the left of the product.
        :type qb: :class:`Quaternion`

        :returns: The normalised product.
        :rtype: :class:`Quaternion`
        """

        wb, xb, yb, zb = qb.as_decimal
        wa, xa, ya, za = qa.as_decimal
        q = np.array([wb * wa - xb * xa - yb * ya - zb * za,
                      wb * xa + xb * wa + yb * za - zb * ya,
                      wb * ya - xb * za + yb * wa + zb * xa,
                      wb * za + xb * ya - yb * xa + zb * wa], dtype=float)

        return Quaternion(q=q)

    @_check_types.do
    def __iadd__(self, other: "Quaternion") -> _Self:
        """
        Compose this quaternion with another in place.

        :param other: Quaternion to add.
        :type other: :class:`Quaternion`

        :returns: This quaternion.
        :rtype: :class:`Quaternion`

        :raises TypeError: ``other`` is not a :class:`Quaternion`.
        """

        if not isinstance(other, Quaternion):
            raise TypeError

        new_q = self.__add__(other).as_numpy

        with self:
            self._data[0] = new_q[0]
            self._data[1] = new_q[1]
            self._data[2] = new_q[2]
            self._data[3] = new_q[3]

        return self

    @_check_types.do
    def __add__(self, other: "Quaternion") -> "Quaternion":
        """
        Compose this quaternion with another, as ``other ⊗ self``.

        Defined so that ``a + (b - a) == b``, where ``b - a == b ⊗ a⁻¹``: ``other`` is
        applied in world space before ``self``'s local rotation.

        :param other: Quaternion to add.
        :type other: :class:`Quaternion`

        :returns: The combined quaternion.
        :rtype: :class:`Quaternion`

        :raises TypeError: ``other`` is not a :class:`Quaternion`.
        """

        if not isinstance(other, Quaternion):
            raise TypeError

        return self.__mul(self, other)

    @_check_types.do
    def __itruediv__(self, other: "Quaternion") -> _Self:
        """
        Divide the components in place, one by one, then re-normalise.

        :param other: A number, used for all four components, or a quaternion.
        :type other: :class:`Quaternion` | int | float

        :returns: This quaternion.
        :rtype: :class:`Quaternion`

        :raises TypeError: ``other`` is of an unsupported type.
        """

        if isinstance(other, (int, float)):
            other_arr = np.array(
                [other, other, other, other], dtype=np.float32)

        elif not isinstance(other, Quaternion):
            raise TypeError
        else:
            other_arr = other.as_numpy

        w1, x1, y1, z1 = self.as_decimal
        w2, x2, y2, z2 = [_d(str(item)) for item in other_arr.tolist()]

        @_check_types.do
        def _div(v1: _d, v2: _d) -> _d | float:
            """
            Divide two components, giving ``0.0`` when the divisor is zero.

            :param v1: Dividend.
            :type v1: :class:`~harness_designer.geometry.decimal.Decimal`

            :param v2: Divisor.
            :type v2: :class:`~harness_designer.geometry.decimal.Decimal`

            :returns: The quotient.
            :rtype: :class:`~harness_designer.geometry.decimal.Decimal` | float
            """

            # tested first: a Decimal 0 / 0 raises InvalidOperation, not ZeroDivisionError
            if v2 == 0:
                return 0.0

            return v1 / v2

        with self:
            self._data[0] = _div(w1, w2)
            self._data[1] = _div(x1, x2)
            self._data[2] = _div(y1, y2)
            self._data[3] = _div(z1, z2)

        return self

    @_check_types.do
    def __truediv__(self, other: _Union["Quaternion", int, float]) -> "Quaternion":
        """
        Return a new quaternion from the component-wise quotient, normalised.

        :param other: A number, used for all four components, or a quaternion.
        :type other: :class:`Quaternion` | int | float

        :returns: The new quaternion.
        :rtype: :class:`Quaternion`

        :raises TypeError: ``other`` is of an unsupported type.
        """

        if isinstance(other, (int, float)):
            other_arr = np.array([other, other, other, other], dtype=np.float32)
        elif not isinstance(other, Quaternion):
            raise TypeError(type(other))
        else:
            other_arr = other.as_numpy

        w1, x1, y1, z1 = self.as_decimal
        w2, x2, y2, z2 = [_d(str(item)) for item in other_arr.tolist()]

        @_check_types.do
        def _div(v1: _d, v2: _d) -> _d | float:
            """
            Divide two components, giving ``0.0`` when the divisor is zero.

            :param v1: Dividend.
            :type v1: :class:`~harness_designer.geometry.decimal.Decimal`

            :param v2: Divisor.
            :type v2: :class:`~harness_designer.geometry.decimal.Decimal`

            :returns: The quotient.
            :rtype: :class:`~harness_designer.geometry.decimal.Decimal` | float
            """

            # tested first: a Decimal 0 / 0 raises InvalidOperation, not ZeroDivisionError
            if v2 == 0:
                return 0.0

            return v1 / v2

        w = _div(w1, w2)
        x = _div(x1, x2)
        y = _div(y1, y2)
        z = _div(z1, z2)

        return Quaternion(w, x, y, z)

    @_check_types.do
    def __matmul__(
        self,
        other: _point.Point | np.ndarray
    ) -> _point.Point | np.ndarray:

        """
        Return a rotated copy of a point or vector.

        :param other: Point or vectors to rotate.
        :type other: :class:`~harness_designer.geometry.point.Point` | :class:`numpy.ndarray`

        :returns: A new point or array.
        :rtype: :class:`~harness_designer.geometry.point.Point` | :class:`numpy.ndarray`
        """

        w, x, y, z = self.as_float

        # Vectorized quaternion rotation formula
        qvec = np.array([x, y, z], dtype=np.float32)

        if isinstance(other, _point.Point):
            array = other.as_numpy

            t = np.cross(qvec, array)  # NOQA
            result = array + 2.0 * w * t + 2.0 * np.cross(qvec, t)  # NOQA

            return _point.Point(*result)
        else:
            t = np.cross(qvec, other)  # NOQA
            result = other + 2.0 * w * t + 2.0 * np.cross(qvec, t)  # NOQA
            return result

    @_check_types.do
    def __rmatmul__(
        self,
        other: _point.Point | np.ndarray
    ) -> _point.Point | np.ndarray:

        """
        Rotate the left operand of ``@`` in place.

        A point has its callbacks fired once, after all three components are set.

        :param other: Point or vectors to rotate.
        :type other: :class:`~harness_designer.geometry.point.Point` | :class:`numpy.ndarray`

        :returns: The same object, now rotated.
        :rtype: :class:`~harness_designer.geometry.point.Point` | :class:`numpy.ndarray`
        """

        w, x, y, z = self.as_float

        # Vectorized quaternion rotation formula
        qvec = np.array([x, y, z], dtype=np.float32)

        if isinstance(other, _point.Point):
            array = other.as_numpy

            t = np.cross(qvec, array)  # NOQA
            result = array + 2.0 * w * t + 2.0 * np.cross(qvec, t)  # NOQA

            with other:
                other.x = float(result[0])
                other.y = float(result[1])

            other.z = float(result[2])
        else:
            t = np.cross(qvec, other)  # NOQA
            result = other + 2.0 * w * t + 2.0 * np.cross(qvec, t)  # NOQA
            other[:] = result

        return other

    @_check_types.do
    def __iter__(self) -> Iterable[float]:
        """
        Iterate over ``w``, ``x``, ``y`` and ``z``.

        :returns: Iterator over the components.
        :rtype: collections.abc.Iterable[float]
        """

        return iter(float(str(item)) for item in self._data.tolist())

    @_check_types.do
    def conj(self) -> "Quaternion":
        """
        Return the conjugate, ``(w, -x, -y, -z)``.

        :returns: The conjugated quaternion.
        :rtype: :class:`Quaternion`
        """

        w, x, y, z = [float(str(item)) for item in self._data.tolist()]
        return Quaternion(w, -x, -y, -z)

    @_check_types.do
    def __neg__(self) -> "Quaternion":
        """
        Return the multiplicative inverse, ``q⁻¹``.

        This is a COMPOSITIONAL operation: ``q⁻¹`` is the rotation that, composed with
        ``q``, gives the identity (``q ∘ q⁻¹ == identity``). If ``q`` has been applied to
        something and you want to undo just that, composing with ``-q`` is how. For a
        unit quaternion (every quaternion this class produces) the inverse equals the
        conjugate, ``(w, -x, -y, -z)``: ``w`` unchanged, only the vector part flips.

        This is genuinely different from :attr:`negation`, though both flip signs and the
        results can look alike:

        * ``-q`` (this method): keeps ``w`` and flips ``x``, ``y``, ``z``. It is a
          DIFFERENT rotation from ``q`` (its inverse), used to REMOVE a rotation by
          composition.
        * :attr:`negation`: flips all four components including ``w``. It is the SAME
          rotation as ``q`` (quaternions double-cover rotations, so ``q`` and its full
          negation give the identical rotation matrix), used only to relabel which of the
          two equivalent quaternions you hold, never to undo anything.

        Reaching for the wrong one is an easy, quiet mistake: using :attr:`negation`
        where the inverse was needed silently gives "the same rotation" instead of "no
        rotation" once composed, and using ``-q`` where a plain sign flip was needed (for
        example canonicalising the sign of a quaternion just extracted from a matrix, see
        ``Angle.from_matrix``) silently gives the INVERSE rotation. Both pass basic
        sanity checks (the result is always a valid unit quaternion) and only show up as
        a wrong final orientation.

        :returns: The inverse quaternion.
        :rtype: :class:`Quaternion`
        """

        q = self._data

        return Quaternion(*[float(item) for item in self.conj() / float(np.dot(q, q))])

    @property
    @_check_types.do
    def negation(self) -> "Quaternion":
        """
        This quaternion with all four components negated, ``(-w, -x, -y, -z)``.

        This is NOT a compositional operation and has nothing to do with undoing or
        removing a rotation: it represents the exact SAME rotation. Quaternions
        double-cover rotations: for any unit quaternion ``q``, ``q`` and its full
        negation map to the identical 3x3 rotation matrix (which is why
        :meth:`~harness_designer.geometry.angle.angle.Angle.from_matrix` can always find a
        positive-``w`` representative: there are exactly two quaternions for a rotation,
        differing only by this negation, and either is valid). Use this only when the
        rotation is already fully determined and you need the OTHER quaternion for it,
        for example to canonicalise the sign convention after extracting one from a
        matrix, never to undo, remove or compose away a rotation.

        See :meth:`__neg__` for the full contrast with the (compositional) inverse, which
        keeps ``w`` and flips ``x``, ``y``, ``z`` to get a genuinely DIFFERENT rotation.

        :returns: The negated quaternion.
        :rtype: :class:`Quaternion`
        """

        w, x, y, z = [float(str(item)) for item in self._data.tolist()]
        return Quaternion(-w, -x, -y, -z)

    @classmethod
    @_check_types.do
    def from_euler(cls, x: float | np.float32, y: float | np.float32, z: float | np.float32) -> "Quaternion":
        """
        Build a quaternion from Euler angles in degrees.

        The rotations are combined as ``qy ⊗ qx ⊗ qz``.

        :param x: Rotation about the X axis.
        :type x: float | :class:`numpy.float32`

        :param y: Rotation about the Y axis.
        :type y: float | :class:`numpy.float32`

        :param z: Rotation about the Z axis.
        :type z: float | :class:`numpy.float32`

        :returns: The rotation.
        :rtype: :class:`Quaternion`
        """

        rx, ry, rz = [_d(item) for item in np.deg2rad([float(str(x)), float(str(y)), float(str(z))])]
        qx = cls(math.cos(rx / TWO), math.sin(rx / TWO), 0.0, 0.0)
        qy = cls(math.cos(ry / TWO), 0.0, math.sin(ry / TWO), 0.0)
        qz = cls(math.cos(rz / TWO), 0.0, 0.0, math.sin(rz / TWO))

        q = cls.__mul(qz, cls.__mul(qx, qy))  # qy ⊗ qx ⊗ qz
        return cls(*q.as_float)

    @property
    @_check_types.do
    def as_euler(self) -> tuple[float, float, float]:
        """
        The rotation as Euler angles in degrees, in the order used by
        :meth:`from_euler`.

        :returns: ``(x, y, z)``.
        :rtype: tuple[float, float, float]
        """

        w, x, y, z = self.as_float

        # Rotation matrix elements from quaternion
        # r00 = ONE - TWO * (y * y + z * z)
        # r01 = TWO * (x * y - w * z)
        r02 = TWO * (x * z + w * y)

        r10 = TWO * (x * y + w * z)
        r11 = ONE - TWO * (x * x + z * z)
        r12 = TWO * (y * z - w * x)

        # r20 = TWO * (x * z - w * y)
        # r21 = TWO * (y * z + w * x)
        r22 = ONE - TWO * (x * x + y * y)

        # For q = Ry(yaw) * Rx(pitch) * Rz(roll):
        # pitch (about X)
        pitch = np.arcsin(np.clip(-float(r12), -1.0, 1.0))

        # yaw (about Y) and roll (about Z)
        # (use atan2 for stable quadrant handling)
        yaw = np.arctan2(float(r02), float(r22))
        roll = np.arctan2(float(r10), float(r11))

        return tuple(float(item) for item in np.rad2deg([pitch, yaw, roll]))

    @property
    @_check_types.do
    def as_matrix(self) -> np.ndarray:
        """
        The rotation as a ``3 x 3`` column-vector matrix.

        :returns: A new float32 matrix.
        :rtype: :class:`numpy.ndarray`
        """

        w, x, y, z = self.as_decimal

        xx, yy, zz = x * x, y * y, z * z
        xy, xz, yz = x * y, x * z, y * z
        wx, wy, wz = w * x, w * y, w * z

        m1 = [ONE - TWO * (yy + zz), TWO * (xy - wz), TWO * (xz + wy)]
        m2 = [TWO * (xy + wz), ONE - TWO * (xx + zz), TWO * (yz - wx)]
        m3 = [TWO * (xz - wy), TWO * (yz + wx), ONE - TWO * (xx + yy)]

        return np.array([[float(item) for item in m1],
                         [float(item) for item in m2],
                         [float(item) for item in m3]
                         ], dtype=np.float32)

    @classmethod
    @_check_types.do
    def from_axis_angle(cls, axis: list[float] | np.ndarray, angle: float) -> "Quaternion":
        """
        Build a quaternion from a rotation axis and an angle.

        The axis is normalised first; an axis of (near) zero length gives the identity.

        :param axis: Rotation axis, three components.
        :type axis: list[float] | :class:`numpy.ndarray`

        :param angle: Rotation angle in radians.
        :type angle: float

        :returns: The rotation.
        :rtype: :class:`Quaternion`
        """

        # Convert axis to numpy array and normalize
        axis = np.array(axis, dtype=np.float32)
        axis_length = np.linalg.norm(axis)

        # Handle zero-length axis (no rotation)
        if axis_length < 1e-8:
            return cls(1.0, 0.0, 0.0, 0.0)  # Identity quaternion

        axis = axis / axis_length  # Normalize axis

        # Calculate quaternion components
        half_angle = angle / 2.0
        sin_half = math.sin(half_angle)
        cos_half = math.cos(half_angle)

        return cls(
            cos_half,  # w (scalar) first
            axis[0] * sin_half,  # x
            axis[1] * sin_half,  # y
            axis[2] * sin_half  # z
        )
