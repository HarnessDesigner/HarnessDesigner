# © 2025-2026 Kevin G. Schlosser

"""
The event object property controls send when their value changes.
"""

from typing import TYPE_CHECKING, Union as _Union

from ... import check_types as _check_types

if TYPE_CHECKING:
    from ... import color as _color
    from . import prop_base as _prop_base
    from PySide6 import QtGui

    # Every value a property control emits: scalars, the array lists, and the
    # colour control's [name, Color] pair.
    PropertyValue = (str | int | float | bool | None | list[float] | list[int]
                     | list[str] | list[str | _color.Color | QtGui.QColor])


class PropertyEvent:
    """
    Description of one property value change.

    Every control passes an instance through its ``propertyChanged`` signal. It
    carries the new value, the Python type of the property, the control that
    sent it and an optional name.
    """

    @_check_types.do
    def __init__(self):
        """
        Create an empty event; all fields start as ``None``.
        """

        self._name = None
        self._property = None
        self._property_type = None
        self._value = None

    @_check_types.do
    def GetName(self) -> str:
        """
        Return the name of the property.

        :returns: The name, ``None`` if it was never set.
        :rtype: str
        """

        return self._name

    @_check_types.do
    def SetName(self, value: str) -> None:
        """
        Set the name of the property.

        :param value: Property name.
        :type value: str
        """

        self._name = value

    @_check_types.do
    def SetProperty(self, value: "_prop_base.Property") -> None:
        """
        Record the control that sent the event.

        :param value: The sending control.
        :type value: :class:`~harness_designer.ui.prop_ctrls.prop_base.Property`
        """

        self._property = value

    @_check_types.do
    def Getproperty(self) -> _Union["_prop_base.Property", None]:
        """
        Return the control that sent the event.

        :returns: The sending control.
        :rtype: :class:`~harness_designer.ui.prop_ctrls.prop_base.Property` | None
        """

        return self._property

    @_check_types.do
    def SetPropertyType(self, value: type) -> None:
        """
        Set the Python type of the property value.

        :param value: Value type, for example ``str``.
        :type value: type
        """

        self._property_type = value

    @_check_types.do
    def GetPropertyType(self) -> type:
        """
        Return the Python type of the property value.

        :returns: The value type.
        :rtype: type
        """

        return self._property_type

    @_check_types.do
    def GetValue(self) -> "PropertyValue":
        """
        Return the new property value.

        :returns: The value.
        :rtype: :data:`~harness_designer.ui.prop_ctrls.events.PropertyValue`
        """

        return self._value

    @_check_types.do
    def SetValue(self, value: "PropertyValue") -> None:
        """
        Set the new property value.

        :param value: The value.
        :type value: :data:`~harness_designer.ui.prop_ctrls.events.PropertyValue`
        """

        self._value = value


# Sentinel used by property controls to expose the signal; consumers connect via:
#   prop.property_changed.connect(handler)
# The handler receives a PropertyEvent instance.
EVT_PROPERTY_CHANGED = 'property_changed'
