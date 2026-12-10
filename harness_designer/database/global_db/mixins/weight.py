# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for the ``weight`` column.
"""

from typing import TYPE_CHECKING

from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from ....ui import prop_ctrls as _prop_ctrls
from .... import check_types as _check_types


if TYPE_CHECKING:
    from PySide6 import QtWidgets


class WeightMixin(BaseMixin):
    """
    Add the ``weight`` column of a part, in grams.
    """

    _stored_weight: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def weight(self) -> float:
        """
        The weight of the part.

        :returns: Weight in grams.
        :rtype: float
        """

        if self._stored_weight is DefaultStoredValue:
            self._stored_weight = self._table.select('weight', id=self._db_id)[0][0]

        return self._stored_weight

    @weight.setter
    @_check_types.do
    def weight(self, value: float) -> None:
        """
        Set the weight, write it to the database and notify the callbacks.

        :param value: Weight in grams.
        :type value: float
        """

        self._stored_weight = value
        self._table.update(self._db_id, weight=value)
        self._populate('weight')


class WeightControl(_prop_ctrls.FloatProperty):
    """
    Float property editor for a part's weight.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Weight" property and connect its change signal.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.db_obj: WeightMixin | None = None

        super().__init__(parent, 'Weight', min_value=0.01, max_value=999.99, increment=0.01, units='g')

        self.propertyChanged.connect(self._on_weight)

    @_check_types.do
    def set_obj(self, db_obj: WeightMixin | None) -> None:
        """
        Show the weight of a row.

        With no row the control shows zero and is disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`WeightMixin` | None
        """

        self.db_obj = db_obj
        if db_obj is None:
            self.SetValue(0.0)
            self.setEnabled(False)
        else:
            self.SetValue(db_obj.weight)
            self.setEnabled(True)

    @_check_types.do
    def _on_weight(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Store the edited weight on the row.

        :param evt: Property change event carrying the weight.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        weight = evt.GetValue()
        self.db_obj.weight = weight
