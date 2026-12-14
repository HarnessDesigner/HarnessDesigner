# © 2025-2026 Kevin G. Schlosser

"""
Property control for a three axis angle.
"""

from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtWidgets


from . import float_prop as _float_prop
from . import events as _events
from ... import check_types as _check_types

if TYPE_CHECKING:
    from ...geometry.angle import angle as _angle_geo


class AngleProperty(QtWidgets.QGroupBox):
    """
    Group box of X, Y and Z controls bound to an angle object.

    The controls and the bound angle are kept in step in both directions.
    Each axis runs from -180 to 180 degrees.

    Public attributes:

    * x_ctrl, y_ctrl, z_ctrl: The axis
                              :class:`~harness_designer.ui.prop_ctrls.float_prop.FloatProperty`
                              controls, ``None`` for an axis not requested.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str, axes: str = 'xyz'):
        """
        Build the group box and one control per requested axis.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Title of the group box.
        :type label: str

        :param axes: Which axes to show, any of ``x``, ``y`` and ``z`` (case is ignored).
        :type axes: str
        """

        super().__init__(label, parent)

        self._angle = None
        self._label = label

        sizer = QtWidgets.QVBoxLayout()

        axes = axes.lower()

        if 'x' in axes:
            self.x_ctrl = _float_prop.FloatProperty(
                self, 'X', min_value=-180.0, max_value=180.0, increment=0.01, units='°')

            sizer.addWidget(self.x_ctrl)
            self.x_ctrl.propertyChanged.connect(self._on_x)
        else:
            self.x_ctrl = None

        if 'y' in axes:
            self.y_ctrl = _float_prop.FloatProperty(
                self, 'Y', min_value=-180.0, max_value=180.0, increment=0.01, units='°')

            sizer.addWidget(self.y_ctrl)
            self.y_ctrl.propertyChanged.connect(self._on_y)
        else:
            self.y_ctrl = None

        if 'z' in axes:
            self.z_ctrl = _float_prop.FloatProperty(
                self, 'Z', min_value=-180.0, max_value=180.0, increment=0.01, units='°')

            sizer.addWidget(self.z_ctrl)
            self.z_ctrl.propertyChanged.connect(self._on_z)

        else:
            self.z_ctrl = None

        self.setLayout(sizer)

    @_check_types.do
    def _on_angle(self, angle: "_angle_geo.Angle") -> None:
        """
        Refresh the controls after the bound angle changed elsewhere.

        :param angle: The bound angle.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

        x, y, z = angle.as_euler_float
        if self.x_ctrl is not None:
            self.x_ctrl.SetValue(x)

        if self.y_ctrl is not None:
            self.y_ctrl.SetValue(y)

        if self.z_ctrl is not  None:
            self.z_ctrl.SetValue(z)

    @_check_types.do
    def SetValue(self, angle: _Union["_angle_geo.Angle", None]) -> None:
        """
        Bind the controls to an angle, or disable them for ``None``.

        The previously bound angle is unbound first.

        :param angle: Angle to edit, or ``None``.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle` | None
        """

        if self._angle is not None:
            self._angle.unbind(self._on_angle)

        self._angle = angle
        enabled = angle is not None
        for ctrl, val in zip(
            (self.x_ctrl, self.y_ctrl, self.z_ctrl),
            (angle.x, angle.y, angle.z) if angle else (0.0, 0.0, 0.0)
        ):
            if ctrl is not None:
                ctrl.SetValue(val)
                ctrl.setEnabled(enabled)

        if angle is not None:
            angle.bind(self._on_angle)

    @_check_types.do
    def _on_x(self, evt: _events.PropertyEvent) -> None:
        """
        Write the X control's value into the bound angle.

        This control's own callback is unbound during the write so the change is
        not echoed back to it.

        :param evt: Change event of the X control.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self._angle.unbind(self._on_angle)
        self._angle.x = evt.GetValue()
        self._angle.bind(self._on_angle)

    @_check_types.do
    def _on_y(self, evt: _events.PropertyEvent) -> None:
        """
        Write the Y control's value into the bound angle.

        This control's own callback is unbound during the write so the change is
        not echoed back to it.

        :param evt: Change event of the Y control.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self._angle.unbind(self._on_angle)
        self._angle.y = evt.GetValue()
        self._angle.bind(self._on_angle)

    @_check_types.do
    def _on_z(self, evt: _events.PropertyEvent) -> None:
        """
        Write the Z control's value into the bound angle.

        This control's own callback is unbound during the write so the change is
        not echoed back to it.

        :param evt: Change event of the Z control.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        self._angle.unbind(self._on_angle)
        self._angle.z = evt.GetValue()
        self._angle.bind(self._on_angle)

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
