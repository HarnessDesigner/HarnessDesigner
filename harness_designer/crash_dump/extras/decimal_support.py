# © 2025-2026 Kevin G. Schlosser

"""
Rendering for ``decimal.Decimal`` -- imported only once a Decimal is
actually captured.
"""

from __future__ import annotations

from ... import check_types as _check_types


@_check_types.do
def render(value):
    """
    Render a Decimal as its string.

    :param value: The value.
    :type value:  :class:`decimal.Decimal`

    :returns: ``('value', text)``.
    :rtype: tuple[str, str]
    """

    return 'value', str(value)
