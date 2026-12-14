# © 2025-2026 Kevin G. Schlosser

"""
The 3D position of a project row and its editor control.

Defines :class:`Position3DMixin` and :class:`Position3DControl`.
"""

from typing import TYPE_CHECKING

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....geometry import point as _point
from .. import pjt_point3d as _pjt_point3d
from .... import check_types as _check_types


if TYPE_CHECKING:
    from PySide6 import QtWidgets


class Position3DMixin(BaseMixin):
    """
    The 3D position of a project row, kept in a point row.
    """

    _stored_position3d: _pjt_point3d.PJTPoint3D | DefaultStoredValueType | None = DefaultStoredValue

    @property
    @_check_types.do
    def position3d(self) -> _point.Point:
        """
        The 3D position of this row, as a live shared point.

        The point row is looked up once and cached; a row without one gets a new
        point at ``(0, 0, 0)`` (see :attr:`position3d_id`). The row's scene object, when
        there is one, is registered with the point row.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_position3d is DefaultStoredValue:
            point_id = self.position3d_id

            if point_id is None:
                self._stored_position3d = None
            else:
                self._stored_position3d = self._table.db.pjt_points3d_table[point_id]

        if self._stored_position3d is not None:
            if self._obj is not None:
                self._stored_position3d.add_object(self._obj())

            point = self._stored_position3d.point
        else:
            point = None

        return point

    @property
    @_check_types.do
    def position3d_id(self) -> bytes:
        """
        Row id of the point holding the 3D position.

        Reading it has a side effect: when ``point3d_id`` is ``NULL`` a point is
        inserted at ``(0, 0, 0)``, stored in the column and returned.

        :returns: The point row id.
        :rtype: bytes
        """

        _rows = self._table.select('point3d_id', id=self._db_id)
        point_id = _rows[0][0] if _rows else None

        if point_id is None:
            point = self._table.db.pjt_points3d_table.insert(x=0.0, y=0.0, z=0.0)
            point_id = point.db_id
            self._table.update(self._db_id, point3d_id=point_id)
            self._populate('position3d_id')

        return point_id

    @position3d_id.setter
    @_check_types.do
    def position3d_id(self, value: bytes) -> None:
        """
        Point the 3D position at another point row and drop the cached point.

        :param value: Point row id.
        :type value: bytes
        """

        self._stored_position3d = DefaultStoredValue

        self._table.update(self._db_id, point3d_id=value)
        self._populate('position3d_id')


class Position3DControl(_prop_ctrls.PositionProperty):
    """
    Property editor for :attr:`Position3DMixin.position3d`, labelled "3D Position". Edits X, Y and Z.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "3D Position" editor.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Position3DMixin | None = None

        super().__init__(parent, '3D Position', axes='xyz')

    @_check_types.do
    def set_obj(self, db_obj: Position3DMixin | None) -> None:
        """
        Show the 3D position of an object.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`Position3DMixin` | None
        """

        self.db_obj = db_obj
        if db_obj is None:
            self.SetValue(None)
        else:
            self.SetValue(db_obj.position3d)
