# © 2025-2026 Kevin G. Schlosser

"""
Property control for a per axis scale factor.
"""

from PySide6 import QtWidgets

from . import point_prop as _point_prop
from ... import check_types as _check_types


class ScaleProperty(_point_prop.PointProperty):
    """
    Point control for scale factors from 0.01 to 9.9 in steps of 0.01.
    """

    MIN_VALUE: float = 0.01
    MAX_VALUE: float = 9.9
    INCREMENT: float = 0.01

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str, axes: str = 'xyz'):
        """
        Build the axis controls, without a unit.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Title of the group box.
        :type label: str

        :param axes: Which axes to show, any of ``x``, ``y`` and ``z``.
        :type axes: str
        """

        super().__init__(parent, label, '', axes)
