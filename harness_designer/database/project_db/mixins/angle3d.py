# © 2025-2026 Kevin G. Schlosser

"""
The 3D view angle of a project row and its editor control.

Defines :class:`Angle3DMixin` (the ``quat3d`` / ``angle3d`` columns) and
:class:`Angle3DControl`.
"""

from typing import TYPE_CHECKING

import uuid

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....geometry import angle as _angle
from .... import check_types as _check_types


if TYPE_CHECKING:
    from PySide6 import QtWidgets


class Angle3DMixin(BaseMixin):
    """
    The 3D view rotation of a project row.

    The angle is stored twice, as a quaternion (``quat3d``) and as Euler angles
    (``angle3d``) in text columns of the row's own table, and is exposed as one
    live, bindable :class:`~harness_designer.geometry.angle.Angle`.

    A housing, a housing accessory, a terminal or a seal gets an angle that is a
    view of the project's angle pool (``slot_pools3d``); any other class gets a
    normal angle.
    """

    _angle3d_db_id: bytes | None = None
    _stored_angle3d: _angle.Angle | DefaultStoredValueType = DefaultStoredValue

    @_check_types.do
    def _update_angle3d(self, angle: _angle.Angle) -> None:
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

        self._table.update(self._db_id, quat3d=quat)
        self._table.update(self._db_id, angle3d=euler)
        self._populate('angle3d')

    @property
    @_check_types.do
    def angle3d(self) -> _angle.Angle:
        """
        The 3D view angle of this row.

        Built on first use and then cached, with :meth:`_update_angle3d` bound to it so
        that changes are saved.

        :returns: The live angle.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        if self._stored_angle3d is DefaultStoredValue:

            _rows = self._table.select('quat3d', id=self._db_id)
            quat = eval(_rows[0][0]) if _rows else None
            _rows = self._table.select('angle3d', id=self._db_id)
            euler = eval(_rows[0][0]) if _rows else None
    
            if self._angle3d_db_id is None:
                self._angle3d_db_id = uuid.uuid4().bytes
    
            # A housing, an accessory, a terminal or a seal gets an Angle over its pool rows; any
            # other class gets a normal Angle (module docstring of pjt_housing.py,
            # "POOLED 3D STORAGE", section 7).
            angle = self._table.db.slot_pools3d.build_angle(
                self._table.__table_name__, self._db_id, self._angle3d_db_id)

            if angle is None:
                angle = _angle.Angle.from_quat(quat, euler, db_id=self._angle3d_db_id)

            angle.bind(self._update_angle3d)
            self._stored_angle3d = angle

        return self._stored_angle3d


class Angle3DControl(_prop_ctrls.AngleProperty):
    """
    Angle property editor for :attr:`Angle3DMixin.angle3d`, labelled "3D Angle".
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "3D Angle" editor, not yet showing any object.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Angle3DMixin | None = None

        super().__init__(parent, '3D Angle', axes='xyz')

    @_check_types.do
    def set_obj(self, db_obj: Angle3DMixin | None) -> None:
        """
        Show the 3D view angle of an object.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`Angle3DMixin` | None
        """

        self.db_obj = db_obj
        if db_obj is None:
            self.SetValue(None)
        else:
            self.SetValue(db_obj.angle3d)
