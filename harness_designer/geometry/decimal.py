# © 2025-2026 Kevin G. Schlosser

"""Decimal helpers for geometry calculations."""
from typing import Any, Union as _Union

from decimal import Decimal as _Decimal, Context as _Context
import numpy as np

from .. import check_types as _check_types


_ALLOWED_TYPES = _Union[np.intc, np.float32, _Decimal, "Decimal", int, float]


class Decimal(_Decimal):
    """
    :class:`decimal.Decimal` that rounds every input through ``float``.

    ``decimal.Decimal(0.1)`` gives
    ``Decimal('0.1000000000000000055511151231257827021181583404541015625')``.
    This subclass converts a value to ``str(float(str(value)))`` first, so 0.1
    becomes ``Decimal('0.1')``. A consequence is that no value keeps more precision
    than a float has.

    The arithmetic operators are overridden to wrap their result in this class, so a
    calculation does not fall back to plain :class:`decimal.Decimal`.
    """

    @_check_types.do
    def __new__(cls, value: _Union[_ALLOWED_TYPES, str], *args: tuple[Any], **kwargs: dict[str, Any]) -> "Decimal":
        """
        Create a value from anything that can be read as a float.

        :param value: Source value; it is converted with ``str(float(str(value)))``.
        :type value: str | int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :param args: Further positional arguments for :class:`decimal.Decimal`.
        :type args: tuple[Any]

        :param kwargs: Further keyword arguments for :class:`decimal.Decimal`.
        :type kwargs: dict[str, Any]

        :returns: The new value.
        :rtype: :class:`Decimal`

        :raises ValueError: ``value`` cannot be read as a float.
        """

        value = str(float(str(value)))

        return super().__new__(cls, value, *args, **kwargs)

    @_check_types.do
    def __ipow__(self, power: _ALLOWED_TYPES, modulo: _ALLOWED_TYPES | None = None) -> "Decimal":
        """
        Raise ``self`` to a power for ``**=``; the result is a new object.

        :param power: Exponent.
        :type power: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :param modulo: Optional modulus, passed to ``decimal.Decimal.__pow__``.
        :type modulo: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32` | None

        :returns: The power.
        :rtype: :class:`Decimal`
        """

        power = Decimal(power)
        return Decimal(_Decimal.__pow__(self, power, modulo))

    @_check_types.do
    def __pow__(self, power: _ALLOWED_TYPES, modulo: _ALLOWED_TYPES | None = None) -> "Decimal":
        """
        Raise ``self`` to a power.

        :param power: Exponent.
        :type power: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :param modulo: Optional modulus, passed to ``decimal.Decimal.__pow__``.
        :type modulo: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32` | None

        :returns: The power.
        :rtype: :class:`Decimal`
        """

        power = Decimal(power)
        return Decimal(_Decimal.__pow__(self, power, modulo))

    @_check_types.do
    def __rpow__(self, __value:
                 _ALLOWED_TYPES, __mod: _Context | None = None) -> "Decimal":
        """
        Raise another value to the power of ``self``.

        :param __value: The base.
        :type __value: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :param __mod: Optional third argument, passed on to
                      ``decimal.Decimal.__rpow__``.
        :type __mod: :class:`decimal.Context` | None

        :returns: The power.
        :rtype: :class:`Decimal`
        """

        other = Decimal(__value)
        return Decimal(_Decimal.__rpow__(self, other, __mod))

    @_check_types.do
    def __neg__(self) -> "Decimal":
        """
        Negate the value.

        :returns: The negation.
        :rtype: :class:`Decimal`
        """

        return Decimal(_Decimal.__neg__(self))

    @_check_types.do
    def __pos__(self) -> "Decimal":
        """
        Apply unary plus, which rounds to the current decimal context.

        :returns: The result.
        :rtype: :class:`Decimal`
        """

        return Decimal(_Decimal.__pos__(self))

    @_check_types.do
    def __abs__(self) -> "Decimal":
        """
        Return the absolute value.

        :returns: The absolute value.
        :rtype: :class:`Decimal`
        """

        return Decimal(_Decimal.__abs__(self))

    @_check_types.do
    def __iadd__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Add for ``+=``; the result is a new object.

        :param other: Value to add.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The sum.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__add__(self, other))

    @_check_types.do
    def __add__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Add another value to ``self``.

        :param other: Value to add.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The sum.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__add__(self, other))

    @_check_types.do
    def __radd__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Add ``self`` to another value.

        :param other: Left-hand value.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The sum.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__radd__(self, other))

    @_check_types.do
    def __isub__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Subtract for ``-=``; the result is a new object.

        :param other: Value to subtract.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The difference.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__sub__(self, other))

    @_check_types.do
    def __sub__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Subtract another value from ``self``.

        :param other: Value to subtract.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The difference.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__sub__(self, other))

    @_check_types.do
    def __rsub__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Subtract ``self`` from another value.

        :param other: Value to subtract from.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: ``other - self``.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__rsub__(self, other))

    @_check_types.do
    def __imul__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Multiply for ``*=``; the result is a new object.

        :param other: Multiplier.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The product.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__mul__(self, other))

    @_check_types.do
    def __mul__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Multiply ``self`` by another value.

        :param other: Multiplier.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The product.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__mul__(self, other))

    @_check_types.do
    def __rmul__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Multiply another value by ``self``.

        :param other: Left-hand value.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The product.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__rmul__(self, other))

    @_check_types.do
    def __itruediv__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Divide for ``/=``; the result is a new object.

        :param other: Divisor.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The quotient.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__truediv__(self, other))

    @_check_types.do
    def __truediv__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Divide ``self`` by another value.

        :param other: Divisor.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The quotient.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__truediv__(self, other))

    @_check_types.do
    def __rtruediv__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Divide another value by ``self``.

        :param other: Dividend.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: ``other / self``.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__rtruediv__(self, other))

    @_check_types.do
    def __ifloordiv__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Integer-divide for ``//=``; the result is a new object.

        As in :mod:`decimal`, the quotient is truncated toward zero, not floored.

        :param other: Divisor.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The integer quotient.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__floordiv__(self, other))

    @_check_types.do
    def __floordiv__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Integer-divide ``self`` by another value.

        As in :mod:`decimal`, the quotient is truncated toward zero, not floored.

        :param other: Divisor.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The integer quotient.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__floordiv__(self, other))

    @_check_types.do
    def __rfloordiv__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Integer-divide another value by ``self``.

        As in :mod:`decimal`, the quotient is truncated toward zero, not floored.

        :param other: Dividend.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The integer quotient.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__rfloordiv__(self, other))

    @_check_types.do
    def __imod__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Take the remainder for ``%=``; the result is a new object.

        As in :mod:`decimal`, the result takes the sign of the dividend.

        :param other: Divisor.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The remainder.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__mod__(self, other))

    @_check_types.do
    def __mod__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Return the remainder of ``self`` divided by another value.

        As in :mod:`decimal`, the result takes the sign of the dividend.

        :param other: Divisor.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The remainder.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__mod__(self, other))

    @_check_types.do
    def __rmod__(self, other: _ALLOWED_TYPES) -> "Decimal":
        """
        Return the remainder of another value divided by ``self``.

        As in :mod:`decimal`, the result takes the sign of the dividend.

        :param other: Dividend.
        :type other: int | float | :class:`~decimal.Decimal` | :class:`Decimal` | :class:`numpy.intc` | :class:`numpy.float32`

        :returns: The remainder.
        :rtype: :class:`Decimal`
        """

        other = Decimal(other)
        return Decimal(_Decimal.__rmod__(self, other))
