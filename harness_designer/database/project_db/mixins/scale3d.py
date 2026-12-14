# © 2025-2026 Kevin G. Schlosser

"""
The 3D scale of a project row and its editor control.

Defines :class:`Scale3DMixin` and :class:`Scale3DControl`.
"""

from typing import TYPE_CHECKING

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....geometry import point as _point
from .. import pjt_point3d as _pjt_point3d
from .... import check_types as _check_types


if TYPE_CHECKING:
    from PySide6 import QtWidgets


class Scale3DMixin(BaseMixin):
    """
    The 3D scale of a project row, kept in a point row.
    """

    _stored_scale3d: _pjt_point3d.PJTPoint3D | DefaultStoredValueType | None = DefaultStoredValue

    @property
    @_check_types.do
    def scale3d(self) -> _point.Point:
        """
        The 3D scale of this row, as a live shared point.

        The point row is looked up once and cached; a row without one gets a new
        point at ``(1, 1, 1)`` (see :attr:`scale3d_id`). The row's scene object, when
        there is one, is registered with the point row.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_scale3d is DefaultStoredValue:
            point_id = self.scale3d_id

            if point_id is None:
                self._stored_scale3d = None
            else:
                self._stored_scale3d = self._table.db.pjt_points3d_table[point_id]

        if self._stored_scale3d is not None:
            if self._obj is not None:
                self._stored_scale3d.add_object(self._obj())

            point = self._stored_scale3d.point
        else:
            point = None

        return point

    @property
    @_check_types.do
    def scale3d_id(self) -> bytes:
        """
        Row id of the point holding the 3D scale.

        Reading it has a side effect: when ``scale3d_id`` is ``NULL`` a point is
        inserted at ``(1, 1, 1)``, stored in the column and returned.

        :returns: The point row id.
        :rtype: bytes
        """

        _rows = self._table.select('scale3d_id', id=self._db_id)
        point_id = _rows[0][0] if _rows else None

        if point_id is None:
            point = self._table.db.pjt_points3d_table.insert(x=1.0, y=1.0, z=1.0)
            point_id = point.db_id
            self._table.update(self._db_id, scale3d_id=point_id)
            self._populate('scale3d_id')

        return point_id

    @scale3d_id.setter
    @_check_types.do
    def scale3d_id(self, value: bytes) -> None:
        """
        Point the 3D scale at another point row and drop the cached point.

        :param value: Point row id.
        :type value: bytes
        """

        self._stored_scale3d = DefaultStoredValue

        self._table.update(self._db_id, scale3d_id=value)
        self._populate('scale3d_id')


class Scale3DControl(_prop_ctrls.ScaleProperty):
    """
    Property editor for :attr:`Scale3DMixin.scale3d`, labelled "3D Scale". Edits X, Y and Z.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "3D Scale" editor.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Scale3DMixin | None = None

        super().__init__(parent, '3D Scale', axes='xyz')

    @_check_types.do
    def set_obj(self, db_obj: Scale3DMixin | None) -> None:
        """
        Show the 3D scale of an object.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`Scale3DMixin` | None
        """

        self.db_obj = db_obj
        if db_obj is None:
            self.SetValue(None)
        else:
            self.SetValue(db_obj.scale3d)
