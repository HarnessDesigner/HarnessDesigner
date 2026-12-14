# © 2025-2026 Kevin G. Schlosser

"""
Shared group box for editing the x, y and z of a point object.
"""

from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtWidgets
from . import float_prop as _float_prop
from . import events as _events
from ... import check_types as _check_types

if TYPE_CHECKING:
    from ...geometry import point as _point_geo


class PointProperty(QtWidgets.QGroupBox):
    """
    Group box of X, Y and Z controls bound to a point object.

    The controls and the bound point are kept in step in both directions.
    Subclasses change the range and step of every axis by overriding the class
    attributes rather than ``__init__``.

    Public attributes:

    * MIN_VALUE, MAX_VALUE: Range of each axis control.
    * INCREMENT: Step of each axis control.
    * x_ctrl, y_ctrl, z_ctrl: The axis
                              :class:`~harness_designer.ui.prop_ctrls.float_prop.FloatProperty`
                              controls, ``None`` for an axis not requested.
    """

    # Range and step applied to every axis control. Subclasses override
    # these instead of touching __init__ (see ScaleProperty).
    MIN_VALUE: float = -9999.0
    MAX_VALUE: float = 9999.0
    INCREMENT: float = 0.01

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str, units: str, axes: str = 'xyz'):
        """
        Build the group box and one control per requested axis.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Title of the group box.
        :type label: str

        :param units: Unit text shown by each axis control.
        :type units: str

        :param axes: Which axes to show, any of ``x``, ``y`` and ``z`` (case is ignored).
        :type axes: str
        """

        super().__init__(label, parent)

        self._point = None
        self._label = label

        sizer = QtWidgets.QVBoxLayout()

        axes = axes.lower()

        if 'x' in axes:
            self.x_ctrl = _float_prop.FloatProperty(
                self, 'X', min_value=self.MIN_VALUE, max_value=self.MAX_VALUE,
                increment=self.INCREMENT, units=units)

            sizer.addWidget(self.x_ctrl)
            self.x_ctrl.propertyChanged.connect(self._on_x)
        else:
            self.x_ctrl = None

        if 'y' in axes:
            self.y_ctrl = _float_prop.FloatProperty(
                self, 'Y', min_value=self.MIN_VALUE, max_value=self.MAX_VALUE,
                increment=self.INCREMENT, units=units)

            sizer.addWidget(self.y_ctrl)
            self.y_ctrl.propertyChanged.connect(self._on_y)
        else:
            self.y_ctrl = None

        if 'z' in axes:
            self.z_ctrl = _float_prop.FloatProperty(
                self, 'Z', min_value=self.MIN_VALUE, max_value=self.MAX_VALUE,
                increment=self.INCREMENT, units=units)

            sizer.addWidget(self.z_ctrl)
            self.z_ctrl.propertyChanged.connect(self._on_z)
        else:
            self.z_ctrl = None

        self.setLayout(sizer)

    @_check_types.do
    def SetValue(self, point: _Union["_point_geo.Point", None]) -> None:
        """
        Bind the controls to a point, or disable them for ``None``.

        The previously bound point is unbound first.

        :param point: Point to edit, or ``None``.
        :type point: :class:`~harness_designer.geometry.point.Point` | None
        """

        if self._point is not None:
            self._point.unbind(self._on_point)

        self._point = point
        enabled = point is not None

        if self.x_ctrl is not None:
            self.x_ctrl.SetValue(point.x if point else 0.0)
            self.x_ctrl.setEnabled(enabled)

        if self.y_ctrl is not None:
            self.y_ctrl.SetValue(point.y if point else 0.0)
            self.y_ctrl.setEnabled(enabled)

        if self.z_ctrl is not None:
            self.z_ctrl.SetValue(point.z if point else 0.0)
            self.z_ctrl.setEnabled(enabled)

        if point is not None:
            point.bind(self._on_point)

    @_check_types.do
    def _on_point(self, point: "_point_geo.Point") -> None:
        """
        Refresh the controls after the bound point changed elsewhere.

        :param point: The bound point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        x, y, z = point.as_float

        if self.x_ctrl is not None:
            self.x_ctrl.SetValue(x)

        if self.y_ctrl is not None:
            self.y_ctrl.SetValue(y)

        if self.z_ctrl is not None:
            self.z_ctrl.SetValue(z)

    @_check_types.do
    def _on_x(self, evt: _events.PropertyEvent) -> None:
        """
        Write the X control's value into the bound point.

        This control's own callback is unbound during the write so the change is
        not echoed back to it.

        :param evt: Change event of the X control.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self._point.unbind(self._on_point)
        self._point.x = evt.GetValue()
        self._point.bind(self._on_point)

    @_check_types.do
    def _on_y(self, evt: _events.PropertyEvent) -> None:
        """
        Write the Y control's value into the bound point.

        This control's own callback is unbound during the write so the change is
        not echoed back to it.

        :param evt: Change event of the Y control.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self._point.unbind(self._on_point)
        self._point.y = evt.GetValue()
        self._point.bind(self._on_point)

    @_check_types.do
    def _on_z(self, evt: _events.PropertyEvent) -> None:
        """
        Write the Z control's value into the bound point.

        This control's own callback is unbound during the write so the change is
        not echoed back to it.

        :param evt: Change event of the Z control.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self._point.unbind(self._on_point)
        self._point.z = evt.GetValue()
        self._point.bind(self._on_point)

    @_check_types.do
    def SetLabel(self, value: str) -> None:
        """
        Change the title of the group box.

        :param value: New caption.
        :type value: str
        """

        self._label = value
        self.setTitle(value)

    @_check_types.do
    def GetLabel(self) -> str:
        """
        Return the caption of the control.

        :returns: The caption.
        :rtype: str
        """

        return self._label

