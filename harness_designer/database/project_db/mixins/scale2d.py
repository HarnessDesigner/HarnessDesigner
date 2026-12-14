# © 2025-2026 Kevin G. Schlosser

"""
The schematic scale of a project row and its editor control.

Defines :class:`Scale2DMixin` and :class:`Scale2DControl`.
"""

from typing import TYPE_CHECKING

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....geometry import point as _point
from .. import pjt_point2d as _pjt_point2d
from .... import check_types as _check_types


if TYPE_CHECKING:
    from PySide6 import QtWidgets


class Scale2DMixin(BaseMixin):
    """
    The schematic scale of a project row, kept in a point row.

    No row class uses it at present.
    """

    _stored_scale2d: _pjt_point2d.PJTPoint2D | DefaultStoredValueType | None = DefaultStoredValue

    @property
    @_check_types.do
    def scale2d(self) -> _point.Point:
        """
        The schematic scale of this row, as a live shared point.

        The point row is looked up once and cached; a row without one gets a new
        point at ``(1, 1, 1)`` (see :attr:`scale2d_id`). The row's scene object, when
        there is one, is registered with the point row.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_scale2d is DefaultStoredValue:
            point_id = self.scale2d_id

            if point_id is None:
                self._stored_scale2d = None
            else:
                self._stored_scale2d = self._table.db.pjt_points2d_table[point_id]

        if self._stored_scale2d is not None:
            if self._obj is not None:
                self._stored_scale2d.add_object(self._obj())

            point = self._stored_scale2d.point
        else:
            point = None

        return point

    @property
    @_check_types.do
    def scale2d_id(self) -> bytes:
        """
        Row id of the point holding the schematic scale.

        Reading it has a side effect: when ``scale2d_id`` is ``NULL`` a point is
        inserted at ``(1, 1, 1)``, stored in the column and returned.

        :returns: The point row id.
        :rtype: bytes
        """

        _rows = self._table.select('scale2d_id', id=self._db_id)
        point_id = _rows[0][0] if _rows else None

        if point_id is None:
            point = self._table.db.pjt_points2d_table.insert(x=1.0, y=1.0, z=1.0)
            point_id = point.db_id
            self._table.update(self._db_id, scale2d_id=point_id)
            self._populate('scale2d_id')

        return point_id

    @scale2d_id.setter
    @_check_types.do
    def scale2d_id(self, value: bytes) -> None:
        """
        Point the schematic scale at another point row and drop the cached point.

        :param value: Point row id.
        :type value: bytes
        """

        self._stored_scale2d = DefaultStoredValue

        self._table.update(self._db_id, scale2d_id=value)
        self._populate('scale2d_id')


class Scale2DControl(_prop_ctrls.ScaleProperty):
    """
    Property editor for :attr:`Scale2DMixin.scale2d`, labelled "Schematic Scale".
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Schematic Scale" editor.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Scale2DMixin | None = None

        super().__init__(parent, 'Schematic Scale')

    @_check_types.do
    def set_obj(self, db_obj: Scale2DMixin | None) -> None:
        """
        Show the schematic scale of an object.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`Scale2DMixin` | None
        """

        self.db_obj = db_obj
        if db_obj is None:
            self.SetValue(None)
        else:
            self.SetValue(db_obj.scale2d)
