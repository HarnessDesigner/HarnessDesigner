# © 2025-2026 Kevin G. Schlosser

"""Explicit per-axis access for the rotation handlers.

Each handler works on one of the three Euler axes by name. These helpers
map the name to the matching attribute with plain branches, so no
``getattr``/``setattr`` is needed and an unknown axis fails loudly.
"""

from typing import Any

from .. import check_types as _check_types


@_check_types.do
def get_axis(angle: Any, axis: str) -> float:
    """
    Read one Euler component of an angle.

    :param angle: The angle to read.
    :type angle: :class:`~harness_designer.geometry.angle.Angle`

    :param axis: ``'x'``, ``'y'`` or ``'z'``.
    :type axis: str

    :returns: The component's value in degrees.
    :rtype: float

    :raises ValueError: *axis* is not a known axis.
    """

    if axis == 'x':
        return angle.x
    if axis == 'y':
        return angle.y
    if axis == 'z':
        return angle.z

    raise ValueError(f'unknown axis {axis!r}')


@_check_types.do
def set_axis(angle: Any, axis: str, value: float) -> None:
    """
    Write one Euler component of an angle.

    :param angle: The angle to change.
    :type angle: :class:`~harness_designer.geometry.angle.Angle`

    :param axis: ``'x'``, ``'y'`` or ``'z'``.
    :type axis: str

    :param value: The new value in degrees.
    :type value: float

    :raises ValueError: *axis* is not a known axis.
    """

    if axis == 'x':
        angle.x = value
    elif axis == 'y':
        angle.y = value
    elif axis == 'z':
        angle.z = value
    else:
        raise ValueError(f'unknown axis {axis!r}')


@_check_types.do
def axis_color(ring_config: Any, axis: str) -> list[float]:
    """
    Return the configured colour of one axis's ring.

    :param ring_config: Settings section with ``x_color``, ``y_color`` and
                        ``z_color``.
    :type ring_config: Any

    :param axis: ``'x'``, ``'y'`` or ``'z'``.
    :type axis: str

    :returns: The RGBA colour.
    :rtype: list[float]

    :raises ValueError: *axis* is not a known axis.
    """

    if axis == 'x':
        return ring_config.x_color
    if axis == 'y':
        return ring_config.y_color
    if axis == 'z':
        return ring_config.z_color

    raise ValueError(f'unknown axis {axis!r}')
