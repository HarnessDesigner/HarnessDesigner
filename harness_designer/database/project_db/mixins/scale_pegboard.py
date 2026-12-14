# © 2025-2026 Kevin G. Schlosser

"""
The peg board scale of a project row and its editor control.

Defines :class:`ScalePegboardMixin` and :class:`ScalePegboardControl`.
"""

from typing import TYPE_CHECKING

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....geometry import point as _point
from .. import pjt_point_pegboard as _pjt_point_pegboard
from .... import check_types as _check_types


if TYPE_CHECKING:
    from PySide6 import QtWidgets


class ScalePegboardMixin(BaseMixin):
    """
    The peg board scale of a project row, kept in a point row.

    It mirrors ``Scale3DMixin``: a live, bindable point backed by a shared
    ``pjt_points_pegboard`` row through the ``scale_pegboard_id`` column, created
    at ``(1.0, 1.0, 1.0)`` the first time it is needed.
    """

    _stored_scale_pegboard: _pjt_point_pegboard.PJTPointPegboard | DefaultStoredValueType | None = DefaultStoredValue

    @property
    @_check_types.do
    def scale_pegboard(self) -> _point.Point:
        """
        The peg board scale of this row, as a live shared point.

        The point row is looked up once and cached; a row without one gets a new
        point at ``(1, 1, 1)`` (see :attr:`scale_pegboard_id`). The row's scene object, when
        there is one, is registered with the point row.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_scale_pegboard is DefaultStoredValue:
            point_id = self.scale_pegboard_id
            if point_id is None:
                self._stored_scale_pegboard = None
            else:
                self._stored_scale_pegboard = self._table.db.pjt_points_pegboard_table[point_id]

        if self._stored_scale_pegboard is not None:
            if self._obj is not None:
                self._stored_scale_pegboard.add_object(self._obj())

            point = self._stored_scale_pegboard.point
        else:
            point = None

        return point

    @property
    @_check_types.do
    def scale_pegboard_id(self) -> bytes:
        """
        Row id of the point holding the peg board scale.

        Reading it has a side effect: when ``scale_pegboard_id`` is ``NULL`` a point is
        inserted at ``(1, 1, 1)``, stored in the column and returned.

        :returns: The point row id.
        :rtype: bytes
        """

        _rows = self._table.select('scale_pegboard_id', id=self._db_id)
        point_id = _rows[0][0] if _rows else None

        if point_id is None:
            point = self._table.db.pjt_points_pegboard_table.insert(x=1.0, y=1.0, z=1.0)
            point_id = point.db_id
            self._table.update(self._db_id, scale_pegboard_id=point_id)
            self._populate('scale_pegboard_id')

        return point_id

    @scale_pegboard_id.setter
    @_check_types.do
    def scale_pegboard_id(self, value: bytes) -> None:
        """
        Point the peg board scale at another point row and drop the cached point.

        :param value: Point row id.
        :type value: bytes
        """

        self._stored_scale_pegboard = DefaultStoredValue

        self._table.update(self._db_id, scale_pegboard_id=value)
        self._populate('scale_pegboard_id')


class ScalePegboardControl(_prop_ctrls.ScaleProperty):
    """
    Property editor for :attr:`ScalePegboardMixin.scale_pegboard`, labelled "Pegboard Scale".
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Pegboard Scale" editor.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: ScalePegboardMixin | None = None

        super().__init__(parent, 'Pegboard Scale')

    @_check_types.do
    def set_obj(self, db_obj: ScalePegboardMixin | None) -> None:
        """
        Show the peg board scale of an object.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`ScalePegboardMixin` | None
        """

        self.db_obj = db_obj
        if db_obj is None:
            self.SetValue(None)
        else:
            self.SetValue(db_obj.scale_pegboard)
