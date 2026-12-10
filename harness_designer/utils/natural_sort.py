# © 2025-2026 Kevin G. Schlosser

"""
Number-aware ordering of names, so that "2" sorts before "10".
"""

import re

from .. import check_types as _check_types

_DIGIT_RUN = re.compile(r'(\d+)')


@_check_types.do
def natural_sort_key(name: str) -> tuple:
    """
    Build a sort key that orders the numbers inside a name by value.

    A plain string sort relies on names being zero-padded to read in order, which
    real project data is not guaranteed to be.

    The name is split into digit runs and text.  Each chunk is tagged
    ``(0, int)`` for digits or ``(1, str)`` for lower-cased text.  Comparing two
    chunks compares the tag first, so an int is never compared against a str
    (which would raise :class:`TypeError`).

    Use it as the ``key`` argument of :func:`sorted` or :meth:`list.sort`.

    :param name: Name to build the key for.
    :type name: str

    :returns: Tagged chunks in the order they appear in *name*.
    :rtype: tuple
    """

    return tuple(
        (0, int(chunk)) if chunk.isdigit() else (1, chunk.lower())
        for chunk in _DIGIT_RUN.split(name) if chunk)
