# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's list of compatible terminals.
"""

from typing import TYPE_CHECKING

from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....ui import prop_ctrls as _prop_ctrls
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import terminal as _terminal
    from PySide6 import QtWidgets


class CompatTerminalsMixin(BaseMixin):
    """
    Add the ``compat_terminals`` column: the part numbers of compatible terminals.

    The column holds the part numbers separated by ``", "``; a value wrapped in
    square brackets is also accepted.
    """

    _stored_compat_terminals: list["_terminal.Terminal"] | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def compat_terminals(self) -> list["_terminal.Terminal"]:
        """
        The compatible terminals that exist in the catalog.

        All part numbers are looked up with one query; a number with no terminal is left
        out. The result is cached.

        :returns: The terminal rows, in the order of the part numbers.
        :rtype: list[:class:`~harness_designer.database.global_db.terminal.Terminal`]
        """

        if self._stored_compat_terminals is DefaultStoredValue:
            part_numbers = [pn for pn in self.compat_terminals_array if pn]

            if not part_numbers:
                self._stored_compat_terminals = []
            else:
                from .. import terminal as _terminal_module

                terminals_table = self._table.db.terminals_table
                placeholders = ', '.join('?' * len(part_numbers))
                terminals_table.execute(
                    f'SELECT id, part_number FROM terminals WHERE part_number IN ({placeholders});',
                    part_numbers
                )
                found = {part_number: db_id for db_id, part_number in terminals_table.fetchall()}

                self._stored_compat_terminals = [
                    _terminal_module.Terminal(terminals_table, found[pn])
                    for pn in part_numbers if pn in found
                ]

        return self._stored_compat_terminals

    _stored_compat_terminals_array: list[str] | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def compat_terminals_array(self) -> list[str]:
        """
        The part numbers of the compatible terminals, as stored.

        :returns: The part numbers; ``['']`` when the column is empty.
        :rtype: list[str]
        """

        if self._stored_compat_terminals_array is DefaultStoredValue:
            value = self._table.select('compat_terminals', id=self._db_id)[0][0]

            if value.startswith('['):
                value = value[1:-1]

            self._stored_compat_terminals_array = value.split(', ')

        return self._stored_compat_terminals_array

    @compat_terminals_array.setter
    @_check_types.do
    def compat_terminals_array(self, value: list[str]) -> None:
        """
        Set the compatible part numbers, write them and notify the callbacks.

        :param value: Part numbers of the compatible terminals.
        :type value: list[str]
        """

        self._stored_compat_terminals_array = value
        self._stored_compat_terminals = DefaultStoredValue
        real_value = ', '.join(value)

        self._table.update(self._db_id, compat_terminals=real_value)
        self._populate('compat_terminals_array')


class CompatTerminalsControl(_prop_ctrls.ArrayStringProperty):
    """
    Array property editor for the compatible terminal part numbers.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Compatible Terminals" property and connect its change signal.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.db_obj: CompatTerminalsMixin | None = None
        super().__init__(parent, 'Compatible Terminals')

        self.propertyChanged.connect(self._on_compat_housings)

    @_check_types.do
    def set_obj(self, db_obj: CompatTerminalsMixin | None) -> None:
        """
        Show the compatible terminal part numbers of a row.

        With no row the list is empty and the control is disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`CompatTerminalsMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.SetValue([])
            self.setEnabled(False)
        else:
            self.SetValue(db_obj.compat_terminals_array)
            self.setEnabled(True)

    @_check_types.do
    def _on_compat_housings(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Store the edited list of compatible terminal part numbers on the row.

        :param evt: Property change event carrying the new list.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        compat_terminals = evt.GetValue()
        self.db_obj.compat_terminals_array = compat_terminals
