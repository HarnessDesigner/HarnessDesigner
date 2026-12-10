# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for the ``description`` column.
"""

from typing import TYPE_CHECKING

from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....ui import prop_ctrls as _prop_ctrls
from .... import check_types as _check_types


if TYPE_CHECKING:
    from PySide6 import QtWidgets


class DescriptionMixin(BaseMixin):
    """
    Add the free text ``description`` column of a part.
    """

    _stored_description: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def description(self) -> str:
        """
        The description of the part.

        :returns: The description text.
        :rtype: str
        """

        if self._stored_description is DefaultStoredValue:
            self._stored_description = self._table.select('description', id=self._db_id)[0][0]

        return self._stored_description

    @description.setter
    @_check_types.do
    def description(self, value: str) -> None:
        """
        Set the description, write it to the database and notify the callbacks.

        :param value: New description.
        :type value: str
        """

        self._stored_description = value
        self._table.update(self._db_id, description=value)
        self._populate('description')


class DescriptionControl(_prop_ctrls.LongStringProperty):
    """
    Long string property editor for a part's description.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Description" property and connect its change signal.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.db_obj: DescriptionMixin | None = None

        super().__init__(parent, 'Description')

        self.propertyChanged.connect(self._on_desc)

    @_check_types.do
    def set_obj(self, db_obj: DescriptionMixin | None) -> None:
        """
        Show the description of a row.

        With no row the control is emptied and disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`DescriptionMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.SetValue('')
            self.setEnabled(False)
        else:
            self.SetValue(db_obj.description)
            self.setEnabled(True)

    @_check_types.do
    def _on_desc(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Store the edited description on the row.

        :param evt: Property change event carrying the text.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        desc = evt.GetValue()
        self.db_obj.description = desc
