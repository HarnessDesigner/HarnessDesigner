# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a wire's wire type.
"""

from typing import TYPE_CHECKING, Union as _Union

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import wire_type as _wire_type
    from PySide6 import QtWidgets


class WireTypeMixin(BaseMixin):
    """
    Add the ``wire_type_id`` column and the wire type it refers to.
    """

    _stored_wire_type: _Union[DefaultStoredValueType, "_wire_type.WireType"] = DefaultStoredValue

    @property
    @_check_types.do
    def wire_type(self) -> "_wire_type.WireType":
        """
        The wire type of the part, read once and cached.

        :returns: The ``wire_types`` row.
        :rtype: :class:`~harness_designer.database.global_db.wire_type.WireType`
        """

        if self._stored_wire_type is DefaultStoredValue:
            wire_type_id = self._table.select('wire_type_id', id=self._db_id)
            self._stored_wire_type = self._table.db.wire_types_table[wire_type_id[0][0]]

        return self._stored_wire_type

    _stored_wire_type_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def wire_type_id(self) -> bytes:
        """
        Row id of the part's wire type.

        :returns: The stored id.
        :rtype: bytes
        """

        if self._stored_wire_type_id is DefaultStoredValue:
            self._stored_wire_type_id = self._table.select('wire_type_id', id=self._db_id)[0][0]

        return self._stored_wire_type_id

    @wire_type_id.setter
    @_check_types.do
    def wire_type_id(self, value: bytes) -> None:
        """
        Set the wire type id, write it to the database and notify the callbacks.

        :param value: Row id in ``wire_types``.
        :type value: bytes
        """

        self._stored_wire_type_id = value
        self._stored_wire_type = DefaultStoredValue

        self._table.update(self._db_id, wire_type_id=value)
        self._populate('wire_type_id')


class WireTypeControl(_prop_ctrls.ComboBoxProperty):
    """
    Combo box property that picks a wire's type.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Wire Type" combo box and connect its change signal.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.db_obj: WireTypeMixin | None = None
        self.choices: list[str] = []

        super().__init__(parent, 'Wire Type')
        self.propertyChanged.connect(self._on_wire_type)

    @_check_types.do
    def set_obj(self, db_obj: WireTypeMixin | None) -> None:
        """
        Show the wire type of a row.

        The choices are read from the ``wire_types`` table. With no row the control is
        emptied and disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`WireTypeMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.choices = []
            self.SetItems(self.choices)
            self.SetValue('')
            self.setEnabled(False)
        else:
            db_obj.table.execute('SELECT name FROM wire_types;')
            rows = db_obj.table.fetchall()

            self.choices = sorted([row[0] for row in rows])
            self.SetItems(self.choices)
            self.SetValue(db_obj.wire_type.name)
            self.setEnabled(True)

    @_check_types.do
    def _on_wire_type(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Assign the chosen wire type to the row.

        A name that no wire type has yet is added to the table and to the choices.

        :param evt: Property change event carrying the name.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        name = evt.GetValue()

        self.db_obj.table.execute('SELECT id FROM wire_types WHERE name=?;', (name,))
        rows = self.db_obj.table.fetchall()
        if rows:
            db_id = rows[0][0]
        else:
            db_obj = self.db_obj.table.db.wire_types_table.insert(name)
            db_id = db_obj.db_id

            self.choices.append(name)
            self.choices.sort()
            self.SetItems(self.choices)
            self.SetValue(name)

        self.db_obj.wire_type_id = db_id
