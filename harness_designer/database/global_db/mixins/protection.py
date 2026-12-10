# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's protection.
"""

from typing import TYPE_CHECKING, Union as _Union

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from .... import check_types as _check_types

if TYPE_CHECKING:
    from .. import protection as _protection
    from PySide6 import QtWidgets


class ProtectionMixin(BaseMixin):
    """
    Add the ``protection_id`` column and the protection it refers to.
    """

    _stored_protection_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def protection_id(self) -> bytes:
        """
        Row id of the part's protection.

        :returns: The stored id.
        :rtype: bytes
        """

        if self._stored_protection_id is DefaultStoredValue:
            self._stored_protection_id = self._table.select('protection_id', id=self._db_id)[0][0]

        return self._stored_protection_id

    @protection_id.setter
    @_check_types.do
    def protection_id(self, value: bytes) -> None:
        """
        Set the protection id, write it to the database and notify the callbacks.

        :param value: Row id in ``protections``.
        :type value: bytes
        """

        self._stored_protection_id = value
        self._stored_protections = DefaultStoredValue
        self._table.update(self._db_id, protection_id=value)
        self._populate('protection_id')

    _stored_protections: _Union[DefaultStoredValueType, "_protection.Protection"] = DefaultStoredValue

    @property
    @_check_types.do
    def protections(self) -> "_protection.Protection":
        """
        The protection of the part, read once and cached.

        :returns: The ``protections`` row.
        :rtype: :class:`~harness_designer.database.global_db.protection.Protection`
        """

        if self._stored_protections is DefaultStoredValue:
            self._stored_protections = self.table.db.protections_table[self.protection_id]

        return self._stored_protections


class ProtectionControl(_prop_ctrls.AutocompleteStringProperty):
    """
    Autocomplete string property that picks a part's protection.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Protections" property and connect its change signal.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.db_obj: ProtectionMixin | None = None
        self.choices: list[str] = []

        super().__init__(parent, 'Protections')

        self.propertyChanged.connect(self._on_protection)

    @_check_types.do
    def set_obj(self, db_obj: ProtectionMixin | None) -> None:
        """
        Show the protection of a row.

        The choices are read from the ``protections`` table. With no row the control
        is emptied and disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`ProtectionMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.choices = []

            self.SetItems(self.choices)
            self.SetValue('')

            self.setEnabled(False)
        else:
            db_obj.table.execute('SELECT name FROM protections;')
            rows = db_obj.table.fetchall()

            self.choices = [row[0] for row in rows]

            self.SetItems(self.choices)
            self.SetValue(db_obj.protections.name)

            self.setEnabled(True)

    @_check_types.do
    def _on_protection(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Assign the chosen protection to the row.

        A name that no protection has yet is added to the table and to the choices.

        :param evt: Property change event carrying the name.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        protection = evt.GetValue()

        self.db_obj.table.execute(f'SELECT id FROM protections WHERE name="{protection}";')
        rows = self.db_obj.table.fetchall()
        if rows:
            db_id = rows[0][0]
        else:
            db_obj = self.db_obj.table.db.protections_table.insert(protection)
            db_id = db_obj.db_id

            self.choices.append(protection)
            self.SetItems(self.choices)
            self.SetValue(protection)

        self.db_obj.protection_id = db_id
