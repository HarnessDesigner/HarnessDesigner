# © 2025-2026 Kevin G. Schlosser

"""
The peg board position of a project row and its editor control.

Defines :class:`PositionPegboardMixin` and :class:`PositionPegboardControl`.
"""

from typing import TYPE_CHECKING

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....geometry import point as _point
from .. import pjt_point_pegboard as _pjt_point_pegboard
from .... import check_types as _check_types


if TYPE_CHECKING:
    from PySide6 import QtWidgets


class PositionPegboardMixin(BaseMixin):
    """
    The peg board position of a project row, kept in a point row.

    It mirrors ``Position3DMixin``: a live, bindable point backed by a shared
    ``pjt_points_pegboard`` row through the ``point_pegboard_id`` column, created
    at ``(0.0, 0.0, 0.0)`` the first time it is needed.
    """

    _stored_position_pegboard: _pjt_point_pegboard.PJTPointPegboard | DefaultStoredValueType | None = DefaultStoredValue

    @property
    @_check_types.do
    def position_pegboard(self) -> _point.Point:
        """
        The peg board position of this row, as a live shared point.

        The point row is looked up once and cached; a row without one gets a new
        point at ``(0, 0, 0)`` (see :attr:`position_pegboard_id`). The row's scene object, when
        there is one, is registered with the point row.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_position_pegboard is DefaultStoredValue:
            point_id = self.position_pegboard_id

            if point_id is None:
                self._stored_position_pegboard = None
            else:
                self._stored_position_pegboard = self._table.db.pjt_points_pegboard_table[point_id]

        if self._stored_position_pegboard is not None:
            if self._obj is not None:
                self._stored_position_pegboard.add_object(self._obj())

            point = self._stored_position_pegboard.point
        else:
            point = None

        return point

    @property
    @_check_types.do
    def position_pegboard_id(self) -> bytes:
        """
        Row id of the point holding the peg board position.

        Reading it has a side effect: when ``point_pegboard_id`` is ``NULL`` a point is
        inserted at ``(0, 0, 0)``, stored in the column and returned.

        :returns: The point row id.
        :rtype: bytes
        """

        _rows = self._table.select('point_pegboard_id', id=self._db_id)
        point_id = _rows[0][0] if _rows else None

        if point_id is None:
            point = self._table.db.pjt_points_pegboard_table.insert(x=0.0, y=0.0, z=0.0)
            point_id = point.db_id
            self._table.update(self._db_id, point_pegboard_id=point_id)
            self._populate('position_pegboard_id')

        return point_id

    @position_pegboard_id.setter
    @_check_types.do
    def position_pegboard_id(self, value: bytes) -> None:
        """
        Point the peg board position at another point row and drop the cached point.

        :param value: Point row id.
        :type value: bytes
        """

        self._stored_position_pegboard = DefaultStoredValue

        self._table.update(self._db_id, point_pegboard_id=value)
        self._populate('position_pegboard_id')


class PositionPegboardControl(_prop_ctrls.PositionProperty):
    """
    Property editor for :attr:`PositionPegboardMixin.position_pegboard`, labelled "Pegboard Position". Edits X, Y and Z.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Pegboard Position" editor.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: PositionPegboardMixin | None = None

        super().__init__(parent, 'Pegboard Position', axes='xyz')

    @_check_types.do
    def set_obj(self, db_obj: PositionPegboardMixin | None) -> None:
        """
        Show the peg board position of an object.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`PositionPegboardMixin` | None
        """

        self.db_obj = db_obj
        if db_obj is None:
            self.SetValue(None)
        else:
            self.SetValue(db_obj.position_pegboard)
