# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for the ``name`` column.
"""

from typing import TYPE_CHECKING

from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....ui import prop_ctrls as _prop_ctrls
from .... import check_types as _check_types


if TYPE_CHECKING:
    from ....ui.prop_ctrls import events as _prop_events
    from PySide6 import QtWidgets


class NameMixin(BaseMixin):
    """
    Add the ``name`` column of a row.
    """

    _stored_name: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def name(self) -> str:
        """
        The name of the part.

        :returns: The name.
        :rtype: str
        """

        if self._stored_name is DefaultStoredValue:
            self._stored_name = self._table.select('name', id=self._db_id)[0][0]

        return self._stored_name

    @name.setter
    @_check_types.do
    def name(self, value: str) -> None:
        """
        Set the name, write it to the database and notify the callbacks.

        :param value: New name.
        :type value: str
        """

        self._stored_name = value
        self._table.update(self._db_id, name=value)
        self._populate('name')


class NameControl(_prop_ctrls.StringProperty):
    """
    String property editor for a row's name.
    """

    @_check_types.do
    def set_obj(self, db_obj: NameMixin | None) -> None:
        """
        Show the name of a row.

        With no row the control is emptied and disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`NameMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.SetValue('')
            self.setEnabled(False)
        else:
            self.SetValue(db_obj.name)
            self.setEnabled(True)

    @_check_types.do
    def _on_name(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited name on the row.

        :param evt: Property change event carrying the name.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.name = value

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Name" property and hook up its change handler.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.db_obj: NameMixin | None = None
        super().__init__(parent, 'Name')

        self.Bind(_prop_ctrls.EVT_PROPERTY_CHANGED, self._on_name)
