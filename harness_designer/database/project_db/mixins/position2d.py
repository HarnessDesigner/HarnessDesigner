# © 2025-2026 Kevin G. Schlosser

"""
The schematic position of a project row and its editor control.

Defines :class:`Position2DMixin` and :class:`Position2DControl`.
"""

from typing import TYPE_CHECKING

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....geometry import point as _point
from .. import pjt_point2d as _pjt_point2d
from .... import check_types as _check_types


if TYPE_CHECKING:
    from PySide6 import QtWidgets


class Position2DMixin(BaseMixin):
    """
    The schematic position of a project row, kept in a point row.
    """

    _stored_position2d: _pjt_point2d.PJTPoint2D | DefaultStoredValueType | None = DefaultStoredValue

    @property
    @_check_types.do
    def position2d(self) -> _point.Point:
        """
        The schematic position of this row, as a live shared point.

        The point row is looked up once and cached; a row without one gets a new
        point at ``(0, 0, 0)`` (see :attr:`position2d_id`). The row's scene object, when
        there is one, is registered with the point row.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_position2d is DefaultStoredValue:
            point_id = self.position2d_id

            if point_id is None:
                self._stored_position2d = None
            else:
                self._stored_position2d = self._table.db.pjt_points2d_table[point_id]

        if self._stored_position2d is not None:
            if self._obj is not None:
                self._stored_position2d.add_object(self._obj())

            point = self._stored_position2d.point
        else:
            point = None

        return point

    @property
    @_check_types.do
    def position2d_id(self) -> bytes:
        """
        Row id of the point holding the schematic position.

        Reading it has a side effect: when ``point2d_id`` is ``NULL`` a point is
        inserted at ``(0, 0, 0)``, stored in the column and returned.

        :returns: The point row id.
        :rtype: bytes
        """

        _rows = self._table.select('point2d_id', id=self._db_id)
        point_id = _rows[0][0] if _rows else None

        if point_id is None:
            point = self._table.db.pjt_points2d_table.insert(x=0.0, y=0.0, z=0.0)
            point_id = point.db_id
            self._table.update(self._db_id, point2d_id=point_id)
            self._populate('position2d_id')

        return point_id

    @position2d_id.setter
    @_check_types.do
    def position2d_id(self, value: bytes) -> None:
        """
        Point the schematic position at another point row and drop the cached point.

        :param value: Point row id.
        :type value: bytes
        """

        self._stored_position2d = DefaultStoredValue

        self._table.update(self._db_id, point2d_id=value)
        self._populate('position2d_id')


class Position2DControl(_prop_ctrls.PositionProperty):
    """
    Property editor for :attr:`Position2DMixin.position2d`, labelled "Schematic Position". Edits X and Z.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Schematic Position" editor.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Position2DMixin | None = None

        super().__init__(parent, 'Schematic Position', axes='xz')

    @_check_types.do
    def set_obj(self, db_obj: Position2DMixin | None) -> None:
        """
        Show the schematic position of an object.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`Position2DMixin` | None
        """

        self.db_obj = db_obj
        if db_obj is None:
            self.SetValue(None)
        else:
            self.SetValue(db_obj.position2d)
