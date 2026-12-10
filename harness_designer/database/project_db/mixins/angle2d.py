# © 2025-2026 Kevin G. Schlosser

"""
The schematic view angle of a project row and its editor control.

Defines :class:`Angle2DMixin` (the ``quat2d`` / ``angle2d`` columns) and
:class:`Angle2DControl`.
"""

from typing import TYPE_CHECKING

import math
import uuid

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....geometry import angle as _angle
from .... import check_types as _check_types


if TYPE_CHECKING:
    from PySide6 import QtWidgets


class Angle2DMixin(BaseMixin):
    """
    The schematic view rotation of a project row.

    The angle is stored twice, as a quaternion (``quat2d``) and as Euler angles
    (``angle2d``) in text columns of the row's own table, and is exposed as one
    live, bindable :class:`~harness_designer.geometry.angle.Angle`.
    """

    _angle2d_db_id: bytes | None = None
    _stored_angle2d: _angle.Angle | DefaultStoredValueType = DefaultStoredValue

    @_check_types.do
    def _update_angle2d(self, angle: _angle.Angle) -> None:
        """
        Write a changed angle back to the row.

        Bound to the angle object, so it runs on every change. Nothing is written
        when any component is NaN.

        :param angle: The changed angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        quat = str(list(angle.as_quat_float))
        euler = str(list(angle.as_euler_float))

        if 'nan' in euler or 'nan' in quat:
            return

        self._table.update(self._db_id, quat2d=quat)
        self._table.update(self._db_id, angle2d=euler)
        self._populate('angle2d')

    @property
    @_check_types.do
    def angle2d(self) -> _angle.Angle:
        """
        The schematic view angle of this row.

        Built on first use and then cached, with :meth:`_update_angle2d` bound to it so
        that changes are saved.

        :returns: The live angle.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """
        
        if self._stored_angle2d is DefaultStoredValue:
            _rows = self._table.select('quat2d', id=self._db_id)
            quat = eval(_rows[0][0]) if _rows else None
            _rows = self._table.select('angle2d', id=self._db_id)
            euler = eval(_rows[0][0]) if _rows else None

            if self._angle2d_db_id is None:
                self._angle2d_db_id = uuid.uuid4().bytes

            angle = _angle.Angle.from_quat(quat, euler, db_id=self._angle2d_db_id)
            angle.bind(self._update_angle2d)
            
            self._stored_angle2d = angle

        return self._stored_angle2d


class Angle2DControl(_prop_ctrls.AngleProperty):
    """
    Angle property editor for :attr:`Angle2DMixin.angle2d`, labelled "Schematic Angle".
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Schematic Angle" editor, not yet showing any object.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Angle2DMixin | None = None

        super().__init__(parent, 'Schematic Angle', axes='y')

    @_check_types.do
    def set_obj(self, db_obj: Angle2DMixin | None) -> None:
        """
        Show the schematic view angle of an object.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`Angle2DMixin` | None
        """

        self.db_obj = db_obj
        if db_obj is None:
            self.SetValue(None)
        else:
            self.SetValue(db_obj.angle2d)

