# © 2025-2026 Kevin G. Schlosser

"""
Rendering for ``uuid.UUID`` -- imported only once a UUID is actually
captured.
"""

from __future__ import annotations

from ... import check_types as _check_types


@_check_types.do
def render(value):
    """
    Render a UUID as its string.

    :param value: The value.
    :type value:  :class:`uuid.UUID`

    :returns: ``('value', text)``.
    :rtype: tuple[str, str]
    """

    return 'value', str(value)
