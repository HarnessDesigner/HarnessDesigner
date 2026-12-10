# © 2025-2026 Kevin G. Schlosser

"""
The peg board view angle of a project row and its editor control.

Defines :class:`AnglePegboardMixin` (the ``quat_pegboard`` / ``angle_pegboard`` columns) and
:class:`AnglePegboardControl`.
"""

from typing import TYPE_CHECKING

import uuid

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....geometry import angle as _angle
from .... import check_types as _check_types


if TYPE_CHECKING:
    from PySide6 import QtWidgets


class AnglePegboardMixin(BaseMixin):
    """
    The peg board view rotation of a project row.

    The angle is stored twice, as a quaternion (``quat_pegboard``) and as Euler angles
    (``angle_pegboard``) in text columns of the row's own table, and is exposed as one
    live, bindable :class:`~harness_designer.geometry.angle.Angle`.

    A housing, a cavity, a terminal or a seal gets an angle that is a view of the
    peg board angle pool (``slot_pools_pegboard``); any other class gets a normal
    angle.
    """

    _angle_pegboard_db_id: bytes | None = None
    _stored_angle_pegboard: _angle.Angle | DefaultStoredValueType = DefaultStoredValue

    @_check_types.do
    def _update_angle_pegboard(self, angle: _angle.Angle) -> None:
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

        self._table.update(self._db_id, quat_pegboard=quat)
        self._table.update(self._db_id, angle_pegboard=euler)
        self._populate('angle_pegboard')

    @property
    @_check_types.do
    def angle_pegboard(self) -> _angle.Angle:
        """
        The peg board view angle of this row.

        Built on first use and then cached, with :meth:`_update_angle_pegboard` bound to it so
        that changes are saved.

        :returns: The live angle.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        if self._stored_angle_pegboard is DefaultStoredValue:
            _rows = self._table.select('quat_pegboard', id=self._db_id)
            quat = eval(_rows[0][0]) if _rows else None
            _rows = self._table.select('angle_pegboard', id=self._db_id)
            euler = eval(_rows[0][0]) if _rows else None

            if self._angle_pegboard_db_id is None:
                self._angle_pegboard_db_id = uuid.uuid4().bytes

            # A housing, a cavity, a terminal or a seal gets an Angle over its pool rows; any other
            # class gets a normal Angle (module docstring of pjt_housing.py, section 15).
            angle = self._table.db.slot_pools_pegboard.build_angle(
                self._table.__table_name__, self._db_id, self._angle_pegboard_db_id)

            if angle is None:
                angle = _angle.Angle.from_quat(quat, euler, db_id=self._angle_pegboard_db_id)

            angle.bind(self._update_angle_pegboard)

            self._stored_angle_pegboard = angle

        return self._stored_angle_pegboard


class AnglePegboardControl(_prop_ctrls.AngleProperty):
    """
    Angle property editor for :attr:`AnglePegboardMixin.angle_pegboard`, labelled "Pegboard Angle".
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Pegboard Angle" editor, not yet showing any object.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: AnglePegboardMixin | None = None

        super().__init__(parent, 'Pegboard Angle', axes='y')

    @_check_types.do
    def set_obj(self, db_obj: AnglePegboardMixin | None) -> None:
        """
        Show the peg board view angle of an object.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`AnglePegboardMixin` | None
        """

        self.db_obj = db_obj
        if db_obj is None:
            self.SetValue(None)
        else:
            self.SetValue(db_obj.angle_pegboard)
