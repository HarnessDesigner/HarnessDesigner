# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's temperature range.
"""

from typing import TYPE_CHECKING, Union as _Union

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType, NIL_ID
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .. import temperature as _temperature  # NOQA
    from PySide6 import QtWidgets


class TemperatureMixin(BaseMixin):
    """
    Add the ``min_temp_id`` and ``max_temp_id`` columns of a part and the
    ``temperatures`` rows they refer to.
    """

    _stored_min_temp: _Union[DefaultStoredValueType, "_temperature.Temperature"] = DefaultStoredValue

    @property
    @_check_types.do
    def min_temp(self) -> _Union["_temperature.Temperature", None]:
        """
        The minimum temperature of the part.

        :returns: The ``temperatures`` row, or ``None`` when the column holds the nil
                  id, meaning none is set.
        :rtype: :class:`~harness_designer.database.global_db.temperature.Temperature` | None
        """

        if self._stored_min_temp is DefaultStoredValue:
            from .. import temperature as _temperature  # NOQA

            min_temp_id = self._table.select('min_temp_id', id=self._db_id)[0][0]

            if min_temp_id == NIL_ID:
                self._stored_min_temp = None
            else:
                self._stored_min_temp = _temperature.Temperature(
                    self._table.db.temperatures_table, min_temp_id)

        return self._stored_min_temp

    _stored_min_temp_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def min_temp_id(self) -> bytes:
        """
        Row id of the part's minimum temperature.

        :returns: The stored id, the nil id when none is set.
        :rtype: bytes
        """

        if self._stored_min_temp_id is DefaultStoredValue:
            self._stored_min_temp_id = self._table.select('min_temp_id', id=self._db_id)[0][0]

        return self._stored_min_temp_id

    @min_temp_id.setter
    @_check_types.do
    def min_temp_id(self, value: bytes) -> None:
        """
        Set the minimum temperature id, write it and notify the callbacks.

        :param value: Row id in ``temperatures``.
        :type value: bytes
        """

        self._stored_min_temp_id = value
        self._stored_min_temp = DefaultStoredValue

        self._table.update(self._db_id, min_temp_id=value)
        self._populate('min_temp_id')

    _stored_max_temp: _Union[DefaultStoredValueType, "_temperature.Temperature"] = DefaultStoredValue

    @property
    @_check_types.do
    def max_temp(self) -> _Union["_temperature.Temperature", None]:
        """
        The maximum temperature of the part.

        :returns: The ``temperatures`` row, or ``None`` when the column holds the nil
                  id, meaning none is set.
        :rtype: :class:`~harness_designer.database.global_db.temperature.Temperature` | None
        """

        if self._stored_max_temp is DefaultStoredValue:
            from .. import temperature as _temperature  # NOQA

            max_temp_id = self._table.select('max_temp_id', id=self._db_id)[0][0]

            if max_temp_id == NIL_ID:
                self._stored_max_temp = None
            else:
                self._stored_max_temp = _temperature.Temperature(
                    self._table.db.temperatures_table, max_temp_id)

        return self._stored_max_temp

    _stored_max_temp_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def max_temp_id(self) -> bytes:
        """
        Row id of the part's maximum temperature.

        :returns: The stored id, the nil id when none is set.
        :rtype: bytes
        """

        if self._stored_max_temp_id is DefaultStoredValue:
            self._stored_max_temp_id = self._table.select('max_temp_id', id=self._db_id)[0][0]

        return self._stored_max_temp_id

    @max_temp_id.setter
    @_check_types.do
    def max_temp_id(self, value: bytes) -> None:
        """
        Set the maximum temperature id, write it and notify the callbacks.

        :param value: Row id in ``temperatures``.
        :type value: bytes
        """

        self._stored_max_temp_id = value
        self._stored_max_temp = DefaultStoredValue

        self._table.update(self._db_id, max_temp_id=value)
        self._populate('max_temp_id')


class TemperatureControl(_prop_ctrls.Category):
    """
    Property category that picks a part's minimum and maximum temperature.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the minimum and maximum combo boxes.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        super().__init__(parent, 'Temperatures')

        self.choices: list[str] = []
        self.db_obj: TemperatureMixin | None = None

        self.min_temp_ctrl = _prop_ctrls.ComboBoxProperty(self, 'Minimum')
        self.max_temp_ctrl = _prop_ctrls.ComboBoxProperty(self, 'Maximum')

        self.addWidget(self.min_temp_ctrl)
        self.addWidget(self.max_temp_ctrl)

        self.min_temp_ctrl.propertyChanged.connect(self._on_min_temp)
        self.max_temp_ctrl.propertyChanged.connect(self._on_max_temp)

    @_check_types.do
    def set_obj(self, db_obj: TemperatureMixin | None) -> None:
        """
        Show the temperature range of a row.

        The choices are read from the ``temperatures`` table. With no row the combo
        boxes are emptied and disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`TemperatureMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.choices = []

            self.min_temp_ctrl.SetItems(self.choices)
            self.min_temp_ctrl.SetValue('')
            self.max_temp_ctrl.SetItems(self.choices)
            self.max_temp_ctrl.SetValue('')
            self.min_temp_ctrl.setEnabled(False)
            self.max_temp_ctrl.setEnabled(False)
        else:
            min_temp = db_obj.min_temp
            max_temp = db_obj.max_temp

            db_obj.table.execute(f'SELECT name FROM temperatures;')
            rows = db_obj.table.fetchall()
            self.choices = sorted([row[0] for row in rows])

            self.min_temp_ctrl.SetItems(self.choices)
            if min_temp is None:
                self.min_temp_ctrl.SetValue('')
            else:
                self.min_temp_ctrl.SetValue(min_temp.name)

            self.max_temp_ctrl.SetItems(self.choices)
            if max_temp is None:
                self.max_temp_ctrl.SetValue('')
            else:
                self.max_temp_ctrl.SetValue(max_temp.name)


            self.min_temp_ctrl.setEnabled(True)
            self.max_temp_ctrl.setEnabled(True)

    @_check_types.do
    def _on_min_temp(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Handle a choice in the minimum temperature combo box.

        The name is looked up in ``temperatures``; the code is meant to assign that row
        as the minimum temperature, adding it first when the name is new.

        :param evt: Property change event carrying the temperature name.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        name = evt.GetValue()

        self.db_obj.table.execute(f'SELECT id FROM temperatures WHERE name="{name}";')
        rows = self.db_obj.table.fetchall()

        if rows:
            db_id, desc = rows[0]
        else:
            db_obj = self.db_obj.table.db.temperatures_table.insert(name)
            db_id = db_obj.db_id

            self.choices.append(name)
            self.choices.sort()

            self.min_temp_ctrl.SetItems(self.choices)
            self.min_temp_ctrl.SetValue(name)

            value = self.max_temp_ctrl.GetValue()
            self.max_temp_ctrl.SetItems(self.choices)
            self.max_temp_ctrl.SetValue(value)

        self.db_obj.min_temp_id = db_id

    @_check_types.do
    def _on_max_temp(self, evt: _prop_ctrls.PropertyEvent) -> None:
        """
        Handle a choice in the maximum temperature combo box.

        The name is looked up in ``temperatures``; the code is meant to assign that row
        as the maximum temperature, adding it first when the name is new.

        :param evt: Property change event carrying the temperature name.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        name = evt.GetValue()

        self.db_obj.table.execute(f'SELECT id FROM temperatures WHERE name="{name}";')
        rows = self.db_obj.table.fetchall()

        if rows:
            db_id, desc = rows[0]
        else:
            db_obj = self.db_obj.table.db.temperatures_table.insert(name)
            db_id = db_obj.db_id

            self.choices.append(name)
            self.choices.sort()

            self.max_temp_ctrl.SetItems(self.choices)
            self.max_temp_ctrl.SetValue(name)

            value = self.min_temp_ctrl.GetValue()
            self.min_temp_ctrl.SetItems(self.choices)
            self.min_temp_ctrl.SetValue(value)

        self.db_obj.max_temp_id = db_id
