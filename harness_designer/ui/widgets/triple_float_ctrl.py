# © 2025-2026 Kevin G. Schlosser

"""
Three linked number controls for the X, Y and Z of a point or an angle.
"""

from PySide6 import QtWidgets

from . import float_ctrl as _float_ctrl
from ... import color as _color
from ...geometry import angle as _angle
from ...geometry import point as _point
from ... import check_types as _check_types


class TripleFloatCtrl(QtWidgets.QWidget):
    """
    X, Y and Z float controls bound to a point or an angle.

    A change to the bound object is shown in the controls, and (when events are
    registered) a change in a control is written to the object. The range is -250
    to 250 for a point and -180 to 180 otherwise.

    Public attributes:

    * x, y, z: The three :class:`~.float_ctrl.FloatCtrl` controls.
    * position_or_angle: The bound object, or ``None``.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, position_or_angle: _point.Point | _angle.Angle | None,
                 color: _color.Color | None = None, register_events: bool = True, label: str | None = None):
        """
        Build the three controls and bind them to an object.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param position_or_angle: Object to edit; ``None`` leaves the controls
                                  disabled.
        :type position_or_angle: :class:`~harness_designer.geometry.point.Point` | :class:`~harness_designer.geometry.angle.Angle` | None

        :param color: Colour of a thin strip above the controls; ``None`` leaves a
                      gap instead.
        :type color: :class:`~harness_designer.color.Color` | None

        :param register_events: ``True`` to write control changes back to the object.
        :type register_events: bool

        :param label: Title of a group box around the controls; ``None`` for no box.
        :type label: str | None
        """

        super().__init__(parent)

        if isinstance(position_or_angle, _point.Point):
            min_val = -250
            max_val = 250
        else:
            min_val = -180
            max_val = 180

        self.setMaximumHeight(250)

        group: QtWidgets.QWidget
        if label is None:
            group = self
        else:
            group = QtWidgets.QGroupBox(label, self)
            layout = QtWidgets.QVBoxLayout()
            layout.addWidget(group)
            self.setLayout(layout)

        sizer = QtWidgets.QVBoxLayout()

        if color is None:
            sizer.addSpacing(5)
        else:
            color_ctrl = QtWidgets.QWidget(group)
            color_ctrl.setFixedHeight(5)
            color_ctrl.setStyleSheet(
                f"background-color: {color.to_qcolor().name()};")

            sizer.addWidget(color_ctrl)

        self.x = _float_ctrl.FloatCtrl(
            group, 'X:', min_val=min_val,
            max_val=max_val, inc=0.01, slider=True)

        self.y = _float_ctrl.FloatCtrl(
            group, 'Y:', min_val=min_val,
            max_val=max_val, inc=0.01, slider=True)

        self.z = _float_ctrl.FloatCtrl(
            group, 'Z:', min_val=min_val,
            max_val=max_val, inc=0.01, slider=True)

        sizer.addSpacing(2)
        sizer.addWidget(self.x)
        sizer.addSpacing(2)
        sizer.addWidget(self.y)
        sizer.addSpacing(2)
        sizer.addWidget(self.z)
        sizer.addSpacing(2)
        group.setLayout(sizer)

        self.position_or_angle = position_or_angle

        if position_or_angle is None:
            self.x.Enable(False)
            self.y.Enable(False)
            self.z.Enable(False)
        else:
            position_or_angle.bind(self.on_position_or_angle)

            self.x.SetValue(position_or_angle.x)
            self.y.SetValue(position_or_angle.y)
            self.z.SetValue(position_or_angle.z)

        if register_events:
            self.x.value_changed.connect(self.on_x)
            self.y.value_changed.connect(self.on_y)
            self.z.value_changed.connect(self.on_z)

    @_check_types.do
    def set_obj(self, position_or_angle: _point.Point | _angle.Angle | None) -> None:
        """
        Bind the controls to another object, or to none.

        The old object is unbound, the ranges are set for the new object's kind and its
        values are shown.

        :param position_or_angle: The new object; ``None`` disables the controls.
        :type position_or_angle: :class:`~harness_designer.geometry.point.Point` | :class:`~harness_designer.geometry.angle.Angle` | None
        """

        if self.position_or_angle is not None:
            self.position_or_angle.unbind(self.on_position_or_angle)

        self.position_or_angle = position_or_angle

        if isinstance(position_or_angle, _point.Point):
            min_val = -250
            max_val = 250
        else:
            min_val = -180
            max_val = 180

        self.x.setRange(min_val, max_val)
        self.y.setRange(min_val, max_val)
        self.z.setRange(min_val, max_val)

        if position_or_angle is None:
            self.x.Enable(False)
            self.y.Enable(False)
            self.z.Enable(False)
        else:
            position_or_angle.bind(self.on_position_or_angle)

            self.x.Enable(True)
            self.y.Enable(True)
            self.z.Enable(True)

            self.x.blockSignals(True)
            self.x.SetValue(position_or_angle.x)
            self.x.blockSignals(False)

            self.y.blockSignals(True)
            self.y.SetValue(position_or_angle.y)
            self.y.blockSignals(False)

            self.z.blockSignals(True)
            self.z.SetValue(position_or_angle.z)
            self.z.blockSignals(False)

    @_check_types.do
    def on_position_or_angle(self, p: _point.Point | _angle.Angle) -> None:
        """
        Show the new values after the bound object changed.

        :param p: The changed object.
        :type p: :class:`~harness_designer.geometry.point.Point` | :class:`~harness_designer.geometry.angle.Angle`
        """

        self.x.SetValue(p.x)
        self.y.SetValue(p.y)
        self.z.SetValue(p.z)

        self.x.update()
        self.y.update()
        self.z.update()

    @_check_types.do
    def on_x(self, value: float) -> None:
        """
        Write the X control's value to the object.

        The object is unbound meanwhile, so the control is not fed back to itself.

        :param value: The new value.
        :type value: float
        """

        self.position_or_angle.unbind(self.on_position_or_angle)
        self.position_or_angle.x = value
        self.position_or_angle.bind(self.on_position_or_angle)

    @_check_types.do
    def on_y(self, value: float) -> None:
        """
        Write the Y control's value to the object.

        The object is unbound meanwhile, so the control is not fed back to itself.

        :param value: The new value.
        :type value: float
        """

        self.position_or_angle.unbind(self.on_position_or_angle)
        self.position_or_angle.y = value
        self.position_or_angle.bind(self.on_position_or_angle)

    @_check_types.do
    def on_z(self, value: float) -> None:
        """
        Write the Z control's value to the object.

        The object is unbound meanwhile, so the control is not fed back to itself.

        :param value: The new value.
        :type value: float
        """

        self.position_or_angle.unbind(self.on_position_or_angle)
        self.position_or_angle.z = value
        self.position_or_angle.bind(self.on_position_or_angle)

    @_check_types.do
    def setEnabled(self, flag: bool) -> None:
        """
        Enable or disable the three controls.

        :param flag: ``True`` to enable, ``False`` to disable.
        :type flag: bool
        """

        self.x.Enable(flag)
        self.y.Enable(flag)
        self.z.Enable(flag)

    @_check_types.do
    def setToolTip(self, tip: str) -> None:
        """
        Set the same tooltip on the three controls.

        :param tip: Tooltip text.
        :type tip: str
        """

        self.x.SetToolTip(tip)
        self.y.SetToolTip(tip)
        self.z.SetToolTip(tip)
