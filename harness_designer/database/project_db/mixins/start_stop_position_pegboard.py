# © 2025-2026 Kevin G. Schlosser

"""
The peg board start and stop positions of a project row and their control.

Defines :class:`StartStopPositionPegboardMixin` and :class:`StartStopPositionPegboardControl`.
"""

from typing import TYPE_CHECKING

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....geometry import point as _point
from .. import pjt_point_pegboard as _pjt_point_pegboard
from .... import check_types as _check_types


if TYPE_CHECKING:
    from PySide6 import QtWidgets


class StartStopPositionPegboardMixin(BaseMixin):
    """
    The two peg board end positions of a row that runs from a start to a stop.

    Each end is a row in ``pjt_points_pegboard``.

    It mirrors
    :class:`~harness_designer.database.project_db.mixins.start_stop_position3d.StartStopPosition3DMixin`.
    A wire's or bundle's peg board start and stop are both always populated
    (created on first ``NULL`` access, the same as every other start and stop
    position), never mutually exclusive with anything else the way the wire
    layout and bundle layout position columns are.
    """

    _stored_start_position_pegboard: _pjt_point_pegboard.PJTPointPegboard | DefaultStoredValueType | None = DefaultStoredValue

    @property
    @_check_types.do
    def start_position_pegboard(self) -> _point.Point:
        """
        The peg board start position of this row, as a live shared point.

        The point row is looked up once and cached; a row without one gets a new
        point at ``(0, 0, 0)`` (see :attr:`start_position_pegboard_id`). The row's scene object, when
        there is one, is registered with the point row.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_start_position_pegboard is DefaultStoredValue:
            point_id = self.start_position_pegboard_id

            if point_id is None:
                self._stored_start_position_pegboard = None
            else:
                self._stored_start_position_pegboard = self._table.db.pjt_points_pegboard_table[point_id]

        if self._stored_start_position_pegboard is not None:
            if self._obj is not None:
                self._stored_start_position_pegboard.add_object(self._obj())

            point = self._stored_start_position_pegboard.point
        else:
            point = None

        return point

    @property
    @_check_types.do
    def start_position_pegboard_id(self) -> bytes:
        """
        Row id of the point holding the peg board start position.

        Reading it has a side effect: when ``start_point_pegboard_id`` is ``NULL`` a point is
        inserted at ``(0, 0, 0)``, stored in the column and returned.

        :returns: The point row id.
        :rtype: bytes
        """

        _rows = self._table.select('start_point_pegboard_id', id=self._db_id)
        point_id = _rows[0][0] if _rows else None

        if point_id is None:
            point = self._table.db.pjt_points_pegboard_table.insert(x=0.0, y=0.0, z=0.0)
            point_id = point.db_id
            self._table.update(self._db_id, start_point_pegboard_id=point_id)
            self._populate('start_position_pegboard_id')

        return point_id

    @start_position_pegboard_id.setter
    @_check_types.do
    def start_position_pegboard_id(self, value: bytes) -> None:
        """
        Point the peg board start position at another point row and drop the cached point.

        :param value: Point row id.
        :type value: bytes
        """

        self._stored_start_position_pegboard = DefaultStoredValue

        self._table.update(self._db_id, start_point_pegboard_id=value)
        self._populate('start_position_pegboard_id')

    _stored_stop_position_pegboard: _pjt_point_pegboard.PJTPointPegboard | DefaultStoredValueType | None = DefaultStoredValue

    @property
    @_check_types.do
    def stop_position_pegboard(self) -> _point.Point:
        """
        The peg board stop position of this row, as a live shared point.

        The point row is looked up once and cached; a row without one gets a new
        point at ``(0, 0, 0)`` (see :attr:`stop_position_pegboard_id`). The row's scene object, when
        there is one, is registered with the point row.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_stop_position_pegboard is DefaultStoredValue:
            point_id = self.stop_position_pegboard_id

            if point_id is None:
                self._stored_stop_position_pegboard = None
            else:
                self._stored_stop_position_pegboard = self._table.db.pjt_points_pegboard_table[point_id]

        if self._stored_stop_position_pegboard is not None:
            if self._obj is not None:
                self._stored_stop_position_pegboard.add_object(self._obj())

            point = self._stored_stop_position_pegboard.point
        else:
            point = None

        return point

    @property
    @_check_types.do
    def stop_position_pegboard_id(self) -> bytes:
        """
        Row id of the point holding the peg board stop position.

        Reading it has a side effect: when ``stop_point_pegboard_id`` is ``NULL`` a point is
        inserted at ``(0, 0, 0)``, stored in the column and returned.

        :returns: The point row id.
        :rtype: bytes
        """

        _rows = self._table.select('stop_point_pegboard_id', id=self._db_id)
        point_id = _rows[0][0] if _rows else None

        if point_id is None:
            point = self._table.db.pjt_points_pegboard_table.insert(x=0.0, y=0.0, z=0.0)
            point_id = point.db_id
            self._table.update(self._db_id, stop_point_pegboard_id=point_id)
            self._populate('stop_position_pegboard_id')

        return point_id

    @stop_position_pegboard_id.setter
    @_check_types.do
    def stop_position_pegboard_id(self, value: bytes) -> None:
        """
        Point the peg board stop position at another point row and drop the cached point.

        :param value: Point row id.
        :type value: bytes
        """

        self._stored_stop_position_pegboard = DefaultStoredValue

        self._table.update(self._db_id, stop_point_pegboard_id=value)
        self._populate('stop_position_pegboard_id')


class StartStopPositionPegboardControl(_prop_ctrls.Property):
    """
    A "Pegboard Positions" group with a start and a stop position editor.

    Both edit X, Y and Z. Public attributes:

    * start_ctrl: Editor of the start position.
    * stop_ctrl: Editor of the stop position.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Pegboard Positions" editor.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: StartStopPositionPegboardMixin | None = None

        super().__init__(parent, 'Pegboard Positions', orientation='vertical')

        self.start_ctrl = _prop_ctrls.PositionProperty(self, 'Start', axes='xyz')
        self.stop_ctrl = _prop_ctrls.PositionProperty(self, 'Stop', axes='xyz')

        self.addWidget(self.start_ctrl)
        self.addWidget(self.stop_ctrl)

    @_check_types.do
    def set_obj(self, db_obj: StartStopPositionPegboardMixin | None) -> None:
        """
        Show the peg board start and stop positions of an object.

        :param db_obj: The object to edit, or ``None`` to clear the control.
        :type db_obj: :class:`StartStopPositionPegboardMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.start_ctrl.SetValue(None)
            self.stop_ctrl.SetValue(None)
        else:

            self.start_ctrl.SetValue(db_obj.start_position_pegboard)
            self.stop_ctrl.SetValue(db_obj.stop_position_pegboard)
