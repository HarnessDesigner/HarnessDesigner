# © 2025-2026 Kevin G. Schlosser

"""
Linear conversion of a value from one range to another.
"""

from ..geometry.decimal import Decimal as _d
from .. import check_types as _check_types


@_check_types.do
def remap(
    value: int | float | _d,
    old_min: int | float | _d, old_max: int | float | _d,
    new_min: int | float | _d, new_max: int | float | _d,
    type_: type[int | float | _d] = _d
) -> int | float | _d:

    """
    Convert a value from one range to the same relative place in another.

    For example, 25 in the range 0 to 100 is a quarter of the way along, so
    remapping it to the range 0 to 200 gives 50.  The math is done with
    :class:`~harness_designer.geometry.decimal.Decimal` to avoid floating point
    drift.

    :param value: Value to convert.
    :type value: int | float |
                 :class:`~harness_designer.geometry.decimal.Decimal`

    :param old_min: Minimum of the range *value* is in.
    :type old_min: int | float |
                   :class:`~harness_designer.geometry.decimal.Decimal`

    :param old_max: Maximum of the range *value* is in.
    :type old_max: int | float |
                   :class:`~harness_designer.geometry.decimal.Decimal`

    :param new_min: Minimum of the target range.
    :type new_min: int | float |
                   :class:`~harness_designer.geometry.decimal.Decimal`

    :param new_max: Maximum of the target range.
    :type new_max: int | float |
                   :class:`~harness_designer.geometry.decimal.Decimal`

    :param type_: Type to return the result as: ``int``, ``float`` or
                  :class:`~harness_designer.geometry.decimal.Decimal`.
    :type type_: type[int | float |
                 :class:`~harness_designer.geometry.decimal.Decimal`]

    :returns: The value mapped into the target range, converted with *type_*.
    :rtype: int | float | :class:`~harness_designer.geometry.decimal.Decimal`
    """

    value = _d(value)
    old_min = _d(old_min)
    old_max = _d(old_max)
    new_min = _d(new_min)
    new_max = _d(new_max)

    old_range = old_max - old_min
    new_range = new_max - new_min
    new_value = (((value - old_min) * new_range) / old_range) + new_min

    return type_(new_value)
