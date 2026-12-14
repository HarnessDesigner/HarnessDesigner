# © 2025-2026 Kevin G. Schlosser

"""
Property control for a position in millimetres.
"""

from PySide6 import QtWidgets

from . import point_prop as _point_prop
from ... import check_types as _check_types


class PositionProperty(_point_prop.PointProperty):
    """
    Point control for a position, with ``mm`` as the unit.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str, axes: str = 'xyz'):
        """
        Build the axis controls.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Title of the group box.
        :type label: str

        :param axes: Which axes to show, any of ``x``, ``y`` and ``z``.
        :type axes: str
        """

        super().__init__(parent, label, 'mm', axes)
