# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for the ``part_number`` column.
"""

from typing import TYPE_CHECKING

from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....ui import prop_ctrls as _prop_ctrls
from .... import check_types as _check_types


if TYPE_CHECKING:
    from PySide6 import QtWidgets


class PartNumberMixin(BaseMixin):
    """
    Add the ``part_number`` column of a part.
    """

    _stored_part_number: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def part_number(self) -> str:
        """
        The part number of the part.

        :returns: The part number.
        :rtype: str
        """

        if self._stored_part_number is DefaultStoredValue:
            self._stored_part_number = self._table.select('part_number', id=self._db_id)[0][0]

        return self._stored_part_number

    @part_number.setter
    @_check_types.do
    def part_number(self, value: str) -> None:
        """
        Set the part number, write it to the database and notify the callbacks.

        :param value: New part number.
        :type value: str
        """

        self._stored_part_number = value
        self._table.update(self._db_id, part_number=value)
        self._populate('part_number')


class PartNumberControl(_prop_ctrls.StringProperty):
    """
    String property editor for a part's part number.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Part Number" property and connect its change signal.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.db_obj: PartNumberMixin | None = None

        super().__init__(parent, 'Part Number')

        self.propertyChanged.connect(self._on_part_number)

    @_check_types.do
    def set_obj(self, db_obj: PartNumberMixin | None) -> None:
        """
        Show the part number of a row.

        With no row the control is emptied and disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`PartNumberMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.SetValue('')
            self.setEnabled(False)
        else:
            self.SetValue(db_obj.part_number)
            self.setEnabled(True)

    @_check_types.do
    def _on_part_number(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Store the edited part number on the row.

        :param evt: Property change event carrying the part number.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        part_number = evt.GetValue()
        self.db_obj.part_number = part_number
