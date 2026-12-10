# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's direction.
"""

from typing import TYPE_CHECKING, Union as _Union

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType, NIL_ID
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import direction as _direction  # NOQA
    from PySide6 import QtWidgets


class DirectionMixin(BaseMixin):
    """
    Add the ``direction_id`` column and the direction it refers to.
    """

    _stored_direction: _Union[DefaultStoredValueType, "_direction.Direction"] = DefaultStoredValue

    @property
    @_check_types.do
    def direction(self) -> _Union["_direction.Direction", None]:
        """
        The direction of the part.

        :returns: The ``directions`` row, or ``None`` when the column holds the nil id,
                  meaning no direction is set.
        :rtype: :class:`~harness_designer.database.global_db.direction.Direction` | None
        """

        if self._stored_direction is DefaultStoredValue:
            from .. import direction as _direction  # NOQA

            direction_id = self._table.select('direction_id', id=self._db_id)[0][0]

            if direction_id == NIL_ID:
                self._stored_direction = None
            else:
                self._stored_direction = _direction.Direction(
                    self._table.db.directions_table, direction_id)

        return self._stored_direction

    _stored_direction_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def direction_id(self) -> bytes:
        """
        Row id of the part's direction.

        :returns: The stored id, the nil id when none is set.
        :rtype: bytes
        """

        if self._stored_direction_id is DefaultStoredValue:
            self._stored_direction_id = self._table.select('direction_id', id=self._db_id)[0][0]

        return self._stored_direction_id

    @direction_id.setter
    @_check_types.do
    def direction_id(self, value: bytes) -> None:
        """
        Set the direction id, write it to the database and notify the callbacks.

        :param value: Row id in ``directions``.
        :type value: bytes
        """

        self._stored_direction_id = value
        self._stored_direction = DefaultStoredValue

        self._table.update(self._db_id, direction_id=value)
        self._populate('direction_id')


class DirectionControl(_prop_ctrls.ComboBoxProperty):
    """
    Combo box property that picks a part's direction.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Direction" combo box and connect its change signal.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.choices: list[str] = []
        self.db_obj: DirectionMixin | None = None

        super().__init__(parent, 'Direction')
        self.propertyChanged.connect(self._on_direction)

    @_check_types.do
    def set_obj(self, db_obj: DirectionMixin | None) -> None:
        """
        Show the direction of a row.

        The choices are read from the ``directions`` table. With no row the control is
        emptied and disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`DirectionMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.choices = []
            self.SetItems([])
            self.SetValue('')
            self.setEnabled(False)
        else:
            db_obj.table.execute('SELECT name FROM directions;')
            rows = db_obj.table.fetchall()

            self.choices = sorted([row[0] for row in rows])
            self.SetItems(self.choices)
            direction = db_obj.direction

            if direction is None:
                self.SetValue('')
            else:
                self.SetValue(direction.name)

            self.setEnabled(True)

    @_check_types.do
    def _on_direction(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Assign the chosen direction to the row.

        A name that no direction has yet is added to the table and to the choices.

        :param evt: Property change event carrying the name.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        name = evt.GetValue()

        self.db_obj.table.execute('SELECT id FROM directions WHERE name=?;', (name,))
        rows = self.db_obj.table.fetchall()
        if rows:
            db_id = rows[0][0]
        else:
            db_obj = self.db_obj.table.db.directions_table.insert(name)
            db_id = db_obj.db_id

            self.choices.append(name)
            self.choices.sort()

            self.SetItems(self.choices)
            self.SetValue(name)

        self.db_obj.direction_id = db_id
