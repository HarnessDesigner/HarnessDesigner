# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's list of compatible seals.
"""

from typing import TYPE_CHECKING

from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....ui import prop_ctrls as _prop_ctrls
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import seal as _seal
    from PySide6 import QtWidgets


class CompatSealsMixin(BaseMixin):
    """
    Add the ``compat_seals`` column: the part numbers of compatible seals.

    The column holds the part numbers separated by ``", "``; a value wrapped in
    square brackets is also accepted.
    """

    _stored_compat_seals: list["_seal.Seal"] | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def compat_seals(self) -> list["_seal.Seal"]:
        """
        The compatible seals that exist in the catalog.

        All part numbers are looked up with one query; a number with no seal is left
        out. The result is cached.

        :returns: The seal rows, in the order of the part numbers.
        :rtype: list[:class:`~harness_designer.database.global_db.seal.Seal`]
        """

        if self._stored_compat_seals is DefaultStoredValue:
            part_numbers = [pn for pn in self.compat_seals_array if pn]

            if not part_numbers:
                self._stored_compat_seals = []
            else:
                from .. import seal as _seal_module

                seals_table = self._table.db.seals_table
                placeholders = ', '.join('?' * len(part_numbers))
                seals_table.execute(
                    f'SELECT id, part_number FROM seals WHERE part_number IN ({placeholders});',
                    part_numbers
                )
                found = {part_number: db_id for db_id, part_number in seals_table.fetchall()}

                self._stored_compat_seals = [
                    _seal_module.Seal(seals_table, found[pn])
                    for pn in part_numbers if pn in found
                ]

        return self._stored_compat_seals

    _stored_compat_seals_array: list[str] | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def compat_seals_array(self) -> list[str]:
        """
        The part numbers of the compatible seals, as stored.

        :returns: The part numbers; ``['']`` when the column is empty.
        :rtype: list[str]
        """

        if self._stored_compat_seals_array is DefaultStoredValue:
            value = self._table.select('compat_seals', id=self._db_id)[0][0]

            if value.startswith('['):
                value = value[1:-1]

            self._stored_compat_seals_array = value.split(', ')

        return self._stored_compat_seals_array

    @compat_seals_array.setter
    @_check_types.do
    def compat_seals_array(self, value: list[str]) -> None:
        """
        Set the compatible part numbers, write them and notify the callbacks.

        :param value: Part numbers of the compatible seals.
        :type value: list[str]
        """

        self._stored_compat_seals_array = value
        self._stored_compat_seals = DefaultStoredValue
        real_value = ", ".join(value)

        self._table.update(self._db_id, compat_seals=real_value)
        self._populate('compat_seals_array')


class CompatSealsControl(_prop_ctrls.ArrayStringProperty):
    """
    Array property editor for the compatible seal part numbers.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Compatible Seals" property and connect its change signal.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.db_obj: CompatSealsMixin | None = None
        super().__init__(parent, 'Compatible Seals')

        self.propertyChanged.connect(self._on_compat_housings)

    @_check_types.do
    def set_obj(self, db_obj: CompatSealsMixin | None) -> None:
        """
        Show the compatible seal part numbers of a row.

        With no row the list is empty and the control is disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`CompatSealsMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.SetValue([])
            self.setEnabled(False)
        else:
            self.SetValue(db_obj.compat_seals_array)
            self.setEnabled(True)

    @_check_types.do
    def _on_compat_housings(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Store the edited list of compatible seal part numbers on the row.

        :param evt: Property change event carrying the new list.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        compat_seals = evt.GetValue()
        self.db_obj.compat_seals_array = compat_seals
