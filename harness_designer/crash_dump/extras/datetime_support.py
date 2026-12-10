# © 2025-2026 Kevin G. Schlosser

"""
Rendering for ``datetime.datetime``/``datetime.date`` -- imported only
once one is actually captured.
"""

from __future__ import annotations

from ... import check_types as _check_types


@_check_types.do
def render(value):
    """
    Render a date or datetime in ISO format.

    :param value: The value.
    :type value:  :class:`datetime.date` | :class:`datetime.datetime`

    :returns: ``('value', text)``.
    :rtype: tuple[str, str]
    """

    return 'value', value.isoformat()
