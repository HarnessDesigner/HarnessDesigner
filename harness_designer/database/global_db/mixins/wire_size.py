# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for the range of wire sizes a part accepts.
"""

from typing import TYPE_CHECKING

from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from .... import utils as _utils
from ....ui import prop_ctrls as _prop_ctrls
from .... import check_types as _check_types


if TYPE_CHECKING:
    from ....ui.prop_ctrls import events as _prop_events
    from PySide6 import QtWidgets


class WireSizeMixin(BaseMixin):
    """
    Add the minimum and maximum wire size columns of a part.

    Each end of the range is stored three ways: diameter (mm), cross section (mm²)
    and AWG gauge. Setting any one of the three also converts it and writes the
    other two. The columns can be ``NULL``.
    """

    _stored_wire_size_dia_min: float | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def wire_size_dia_min(self) -> float | None:
        """
        The diameter of the smallest wire the part accepts.

        :returns: The value in mm, or ``None`` when it is not set.
        :rtype: float | None
        """

        if self._stored_wire_size_dia_min is DefaultStoredValue:
            self._stored_wire_size_dia_min = self._table.select('wire_size_dia_min', id=self._db_id)[0][0]

        return self._stored_wire_size_dia_min

    @wire_size_dia_min.setter
    @_check_types.do
    def wire_size_dia_min(self, value: float) -> None:
        """
        Set the diameter of the smallest wire and write it to the database.

        The cross section and gauge are worked out from it and written too.

        :param value: The diameter in mm.
        :type value: float
        """

        self._stored_wire_size_dia_min = value
        self._stored_wire_size_cross_min = _utils.d_mm_to_mm2(value)
        self._stored_wire_size_awg_min = _utils.d_mm_to_awg(value)

        self._table.update(self._db_id, wire_size_dia_min=value)
        self._table.update(self._db_id, wire_size_cross_min=_utils.d_mm_to_mm2(value))
        self._table.update(self._db_id, wire_size_awg_min=_utils.d_mm_to_awg(value))
        self._populate('wire_size_dia_min')

    _stored_wire_size_dia_max: float | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def wire_size_dia_max(self) -> float | None:
        """
        The diameter of the largest wire the part accepts.

        :returns: The value in mm, or ``None`` when it is not set.
        :rtype: float | None
        """

        if self._stored_wire_size_dia_max is DefaultStoredValue:
            self._stored_wire_size_dia_max = self._table.select('wire_size_dia_max', id=self._db_id)[0][0]

        return self._stored_wire_size_dia_max

    @wire_size_dia_max.setter
    @_check_types.do
    def wire_size_dia_max(self, value: float) -> None:
        """
        Set the diameter of the largest wire and write it to the database.

        The cross section and gauge are worked out from it and written too.

        :param value: The diameter in mm.
        :type value: float
        """

        self._stored_wire_size_dia_max = value
        self._stored_wire_size_cross_max = _utils.d_mm_to_mm2(value)
        self._stored_wire_size_awg_max = _utils.d_mm_to_awg(value)

        self._table.update(self._db_id, wire_size_dia_max=value)
        self._table.update(self._db_id, wire_size_cross_max=_utils.d_mm_to_mm2(value))
        self._table.update(self._db_id, wire_size_awg_max=_utils.d_mm_to_awg(value))
        self._populate('wire_size_dia_max')

    _stored_wire_size_cross_min: float | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def wire_size_cross_min(self) -> float | None:
        """
        The cross section of the smallest wire the part accepts.

        :returns: The value in mm², or ``None`` when it is not set.
        :rtype: float | None
        """

        if self._stored_wire_size_cross_min is DefaultStoredValue:
            self._stored_wire_size_cross_min = self._table.select('wire_size_cross_min', id=self._db_id)[0][0]

        return self._stored_wire_size_cross_min

    @wire_size_cross_min.setter
    @_check_types.do
    def wire_size_cross_min(self, value: float) -> None:
        """
        Set the cross section of the smallest wire and write it to the database.

        The diameter and gauge are worked out from it and written too.

        :param value: The cross section in mm².
        :type value: float
        """

        self._stored_wire_size_cross_min = value
        self._stored_wire_size_dia_min = _utils.mm2_to_d_mm(value)
        self._stored_wire_size_awg_min = _utils.mm2_to_awg(value)

        self._table.update(self._db_id, wire_size_cross_min=value)
        self._table.update(self._db_id, wire_size_dia_min=_utils.mm2_to_d_mm(value))
        self._table.update(self._db_id, wire_size_awg_min=_utils.mm2_to_awg(value))
        self._populate('wire_size_cross_min')

    _stored_wire_size_cross_max: float | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def wire_size_cross_max(self) -> float | None:
        """
        The cross section of the largest wire the part accepts.

        :returns: The value in mm², or ``None`` when it is not set.
        :rtype: float | None
        """

        if self._stored_wire_size_cross_max is DefaultStoredValue:
            self._stored_wire_size_cross_max = self._table.select('wire_size_cross_max', id=self._db_id)[0][0]

        return self._stored_wire_size_cross_max

    @wire_size_cross_max.setter
    @_check_types.do
    def wire_size_cross_max(self, value: float) -> None:
        """
        Set the cross section of the largest wire and write it to the database.

        The diameter and gauge are worked out from it and written too.

        :param value: The cross section in mm².
        :type value: float
        """

        self._stored_wire_size_cross_max = value
        self._stored_wire_size_dia_max = _utils.mm2_to_d_mm(value)
        self._stored_wire_size_awg_max = _utils.mm2_to_awg(value)

        self._table.update(self._db_id, wire_size_cross_max=value)
        self._table.update(self._db_id, wire_size_dia_max=_utils.mm2_to_d_mm(value))
        self._table.update(self._db_id, wire_size_awg_max=_utils.mm2_to_awg(value))
        self._populate('wire_size_cross_max')

    _stored_wire_size_awg_min: int | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def wire_size_awg_min(self) -> int | None:
        """
        The gauge of the smallest wire the part accepts.

        :returns: The value in AWG, or ``None`` when it is not set.
        :rtype: int | None
        """

        if self._stored_wire_size_awg_min is DefaultStoredValue:
            self._stored_wire_size_awg_min = self._table.select('wire_size_awg_min', id=self._db_id)[0][0]

        return self._stored_wire_size_awg_min

    @wire_size_awg_min.setter
    @_check_types.do
    def wire_size_awg_min(self, value: int) -> None:
        """
        Set the gauge of the smallest wire and write it to the database.

        The diameter and cross section are worked out from it and written too.

        :param value: The gauge in AWG.
        :type value: int
        """

        self._stored_wire_size_awg_min = value
        self._stored_wire_size_dia_min = _utils.awg_to_d_mm(value)
        self._stored_wire_size_cross_min = _utils.awg_to_mm2(value)

        self._table.update(self._db_id, wire_size_awg_min=value)
        self._table.update(self._db_id, wire_size_dia_min=_utils.awg_to_d_mm(value))
        self._table.update(self._db_id, wire_size_cross_min=_utils.awg_to_mm2(value))
        self._populate('wire_size_awg_min')

    _stored_wire_size_awg_max: int | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def wire_size_awg_max(self) -> int | None:
        """
        The gauge of the largest wire the part accepts.

        :returns: The value in AWG, or ``None`` when it is not set.
        :rtype: int | None
        """

        if self._stored_wire_size_awg_max is DefaultStoredValue:
            self._stored_wire_size_awg_max = self._table.select('wire_size_awg_max', id=self._db_id)[0][0]

        return self._stored_wire_size_awg_max

    @wire_size_awg_max.setter
    @_check_types.do
    def wire_size_awg_max(self, value: int) -> None:
        """
        Set the gauge of the largest wire and write it to the database.

        The diameter and cross section are worked out from it and written too.

        :param value: The gauge in AWG.
        :type value: int
        """

        self._stored_wire_size_awg_max = value
        self._stored_wire_size_dia_max = _utils.awg_to_d_mm(value)
        self._stored_wire_size_cross_max = _utils.awg_to_mm2(value)

        self._table.update(self._db_id, wire_size_awg_max=value)
        self._table.update(self._db_id, wire_size_dia_max=_utils.awg_to_d_mm(value))
        self._table.update(self._db_id, wire_size_cross_max=_utils.awg_to_mm2(value))
        self._populate('wire_size_awg_max')


class WireSizeControl(_prop_ctrls.Category):
    """
    Property category that edits a part's wire size range.

    It has minimum and maximum fields for cross section, AWG and diameter that are
    kept in step with each other.
    """

    @_check_types.do
    def set_obj(self, db_obj: WireSizeMixin | None) -> None:
        """
        Show the wire size range of a row.

        With no row the fields show the smallest size and are disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`WireSizeMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.min_dia_ctrl.SetValue(0.254)
            self.max_dia_ctrl.SetValue(0.254)

            self.min_awg_ctrl.SetValue(30)
            self.max_awg_ctrl.SetValue(30)

            self.min_mm2_ctrl.SetValue(0.0507)
            self.max_mm2_ctrl.SetValue(0.0507)

            self.min_dia_ctrl.setEnabled(False)
            self.max_dia_ctrl.setEnabled(False)

            self.min_awg_ctrl.setEnabled(False)
            self.max_awg_ctrl.setEnabled(False)

            self.min_mm2_ctrl.setEnabled(False)
            self.max_mm2_ctrl.setEnabled(False)
        else:
            self.min_dia_ctrl.SetValue(db_obj.wire_size_dia_min)
            self.max_dia_ctrl.SetValue(db_obj.wire_size_dia_max)

            self.min_awg_ctrl.SetValue(db_obj.wire_size_awg_min)
            self.max_awg_ctrl.SetValue(db_obj.wire_size_awg_max)

            self.min_mm2_ctrl.SetValue(db_obj.wire_size_cross_min)
            self.max_mm2_ctrl.SetValue(db_obj.wire_size_cross_max)

            self.min_dia_ctrl.setEnabled(True)
            self.max_dia_ctrl.setEnabled(True)

            self.min_awg_ctrl.setEnabled(True)
            self.max_awg_ctrl.setEnabled(True)

            self.min_mm2_ctrl.setEnabled(True)
            self.max_mm2_ctrl.setEnabled(True)

    @_check_types.do
    def _on_min_mm2(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited minimum cross section and update the AWG and diameter fields.

        :param evt: Property change event carrying the cross section.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        mm2 = evt.GetValue()

        self.db_obj.wire_size_cross_min = mm2
        self.min_awg_ctrl.SetValue(self.db_obj.wire_size_awg_min)
        self.min_dia_ctrl.SetValue(self.db_obj.wire_size_dia_min)

    @_check_types.do
    def _on_max_mm2(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited maximum cross section and update the AWG and diameter fields.

        :param evt: Property change event carrying the cross section.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        mm2 = evt.GetValue()

        self.db_obj.wire_size_cross_max = mm2
        self.max_awg_ctrl.SetValue(self.db_obj.wire_size_awg_max)
        self.max_dia_ctrl.SetValue(self.db_obj.wire_size_dia_max)

    @_check_types.do
    def _on_min_awg(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited minimum gauge and update the cross section and diameter fields.

        :param evt: Property change event carrying the gauge.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        awg = evt.GetValue()

        self.db_obj.wire_size_awg_min = awg
        self.min_mm2_ctrl.SetValue(self.db_obj.wire_size_cross_min)
        self.min_dia_ctrl.SetValue(self.db_obj.wire_size_dia_min)

    @_check_types.do
    def _on_max_awg(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited maximum gauge and update the cross section and diameter fields.

        :param evt: Property change event carrying the gauge.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        awg = evt.GetValue()
        
        self.db_obj.wire_size_awg_max = awg

        self.max_mm2_ctrl.SetValue(self.db_obj.wire_size_cross_max)
        self.max_dia_ctrl.SetValue(self.db_obj.wire_size_dia_max)       

    @_check_types.do
    def _on_min_dia(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited minimum diameter and update the AWG and cross section fields.

        :param evt: Property change event carrying the diameter.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        dia = evt.GetValue()

        self.db_obj.wire_size_dia_min = dia
        self.min_awg_ctrl.SetValue(self.db_obj.wire_size_awg_min)
        self.min_mm2_ctrl.SetValue(self.db_obj.wire_size_cross_min)

    @_check_types.do
    def _on_max_dia(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the edited maximum diameter and update the AWG and cross section fields.

        :param evt: Property change event carrying the diameter.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        dia = evt.GetValue()

        self.db_obj.wire_size_dia_max = dia
        self.max_awg_ctrl.SetValue(self.db_obj.wire_size_awg_max)
        self.max_mm2_ctrl.SetValue(self.db_obj.wire_size_cross_max)
    
    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the six wire size fields and connect their change signals.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.db_obj: WireSizeMixin | None = None

        super().__init__(parent, 'Wire Sizes')

        self.min_mm2_ctrl = _prop_ctrls.FloatProperty(
            self, 'Minimum Cross', min_value=0.0507, max_value=135.1755, increment=0.0001, units='mm²')

        self.max_mm2_ctrl = _prop_ctrls.FloatProperty(
            self, 'Maximum Cross', min_value=0.0507, max_value=135.1755, increment=0.0001, units='mm²')

        self.min_awg_ctrl = _prop_ctrls.IntProperty(
            self, 'Minimum AWG', min_value=-4, max_value=30, units='awg')

        self.max_awg_ctrl = _prop_ctrls.IntProperty(
            self, 'Maximum AWG', min_value=-4, max_value=30, units='awg')

        self.min_dia_ctrl = _prop_ctrls.FloatProperty(
            self, 'Minimum Diameter', min_value=0.254, max_value=13.1191, increment=0.0001, units='mm')

        self.max_dia_ctrl = _prop_ctrls.FloatProperty(
            self, 'Maximum Diameter', min_value=0.254, max_value=13.1191, increment=0.0001, units='mm')

        self.addWidget(self.min_mm2_ctrl)
        self.addWidget(self.max_mm2_ctrl)

        self.min_mm2_ctrl.propertyChanged.connect(self._on_min_mm2)
        self.max_mm2_ctrl.propertyChanged.connect(self._on_max_mm2)

        self.addWidget(self.min_awg_ctrl)
        self.addWidget(self.max_awg_ctrl)

        self.min_awg_ctrl.propertyChanged.connect(self._on_min_awg)
        self.max_awg_ctrl.propertyChanged.connect(self._on_max_awg)

        self.addWidget(self.min_dia_ctrl)
        self.addWidget(self.max_dia_ctrl)

        self.min_dia_ctrl.propertyChanged.connect(self._on_min_dia)
        self.max_dia_ctrl.propertyChanged.connect(self._on_max_dia)
