# © 2025-2026 Kevin G. Schlosser

"""
Keep a failure in a widget from ending the application.

PySide6 in this build aborts the process right after an exception escapes a slot
or an override (see ``run.py``), so every function Qt calls into a widget can be
wrapped with this: the failure is logged once, with its traceback, and the function
returns nothing.
"""

from collections.abc import Callable
import functools
import traceback

from .. import logger as _logger
from .. import check_types as _check_types


__all__ = ['guarded']


_REPORTED: set[tuple[str, str]] = set()


@_check_types.do
def guarded(func: Callable) -> Callable:
    """
    Wrap a function Qt calls so that a failure in it is logged, not raised.

    :param func: The function.
    :type func:  collections.abc.Callable

    :returns: The wrapped function.
    :rtype: collections.abc.Callable
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception as exc:  # NOQA
            key = (func.__qualname__, repr(exc))

            if key not in _REPORTED:
                _REPORTED.add(key)
                _logger.error(f'{func.__qualname__} failed: {exc!r}\n{traceback.format_exc()}')

            return None

    return wrapper
