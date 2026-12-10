# © 2025-2026 Kevin G. Schlosser

"""
Per-class capture-list primitives: the vocabulary used to declare, on a
class body, exactly which attributes and properties a crash dump may read.
"""

from __future__ import annotations

from .. import check_types as _check_types


class Attr:
    """
    One capturable attribute and the dump severity it requires.
    """

    __slots__ = ('name', 'severity')

    @_check_types.do
    def __init__(self, name: str, severity: int):
        """
        Store the attribute name and severity.

        :param name: Attribute or property name.
        :type name:  str

        :param severity: The attribute is read by dumps whose trigger severity is
                         not above this.
        :type severity:  int
        """

        self.name = name
        self.severity = severity

    @_check_types.do
    def __repr__(self) -> str:
        """
        Debug representation.

        :returns: Name and severity.
        :rtype: str
        """

        return f'Attr({self.name!r}, severity={self.severity})'


def dump_property(severity: int):
    """
    Mark a ``@property`` as capturable at a severity.

    It must be stacked below ``@property`` (closer to ``def``): the tag is
    stored on the plain getter function, since a ``property`` object itself has
    no ``__dict__`` to hold arbitrary attributes::

        @property
        @dump_property(severity=2)
        def wire_position_pegboard_id(self):
            ...

    :param severity: Severity of the property.
    :type severity:  int

    :returns: Decorator that tags the getter and returns it.
    :rtype: Callable
    """

    def decorator(func):
        """
        Tag a getter with the severity.

        :param func: The property getter function.
        :type func:  Callable

        :returns: The same function.
        :rtype: Callable
        """

        func._dump_severity = severity
        return func

    return decorator
