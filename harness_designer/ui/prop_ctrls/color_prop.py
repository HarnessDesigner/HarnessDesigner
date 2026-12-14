# © 2025-2026 Kevin G. Schlosser

"""
Property control for a named colour.
"""

from PySide6 import QtGui
from PySide6 import QtWidgets
from PySide6 import QtCore

from ..widgets import autocomplete_combobox as _autocomplete_combobox
from . import events as _events
from ... import color as _color
from ... import check_types as _check_types


class ColorProperty(QtWidgets.QWidget):
    """
    Colour name combo box with a swatch button opening a colour picker.

    The value is a ``[name, color]`` pair, where *color* is a
    :class:`~harness_designer.color.Color`. ``propertyChanged`` is emitted with
    a
    :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
    when the name text changes or a colour is picked.
    """

    propertyChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str):
        """
        Build the caption, name combo box and swatch button.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Caption shown beside the control.
        :type label: str
        """

        super().__init__(parent)

        self._value = ['None', QtGui.QColor(0, 0, 0)]
        self._choices = []
        self._label = label

        self._st = QtWidgets.QLabel(label + ':', self)
        self._ctrl = _autocomplete_combobox.AutoCompleteComboBox(self)
        self._ctrl.lineEdit().setText('None')

        self._button = QtWidgets.QPushButton(self)
        self._button.setFixedSize(24, 24)
        self._button.setStyleSheet('background-color: black;')

        sizer = QtWidgets.QHBoxLayout()
        sizer.setContentsMargins(5, 2, 5, 2)
        sizer.addWidget(self._st)
        sizer.addWidget(self._ctrl, stretch=1)
        sizer.addWidget(self._button)
        self.setLayout(sizer)

        self._ctrl.currentTextChanged.connect(self._on_change)

        self._ctrl.lineEdit().returnPressed.connect(
            lambda: self._on_change(self._ctrl.currentText()))

        self._button.clicked.connect(self._on_colour)

    @_check_types.do
    def _on_colour(self) -> None:
        """
        Pick a colour with the colour dialog and report it.

        If the picked RGBA value matches a known choice its name is selected,
        otherwise the name already in the combo box is kept.
        """

        current = self._value[1] if isinstance(self._value[1], QtGui.QColor) else QtGui.QColor(0, 0, 0)
        color = QtWidgets.QColorDialog.getColor(current, self, 'Select Colour')
        if not color.isValid():
            return

        r, g, b, a = color.red(), color.green(), color.blue(), color.alpha()
        rgba = r << 24 | g << 16 | b << 8 | a

        self._button.setStyleSheet(f'background-color: {color.name()};')

        new_color = _color.Color(r, g, b, a)

        colors = [item[1] for item in self._choices]
        if rgba in colors:
            index = colors.index(rgba)
            name = self._choices[index][0]
            self._ctrl.blockSignals(True)

            self._ctrl.setCurrentText(name)

            self._ctrl.blockSignals(False)
            self._value = [name, new_color]
        else:
            name = self._ctrl.currentText()
            self._value = [name, new_color]

        evt = _events.PropertyEvent()
        evt.SetValue(self._value)
        evt.SetPropertyType(list)
        evt.SetProperty(self)
        self.propertyChanged.emit(evt)

    @_check_types.do
    def _on_change(self, value: str) -> None:
        """
        Update the swatch for a typed or selected name and report it.

        A name that is not among the choices is reported with black.

        :param value: Colour name.
        :type value: str
        """

        values = [item[0] for item in self._choices]
        if value in values:
            index = values.index(value)
            rgba = self._choices[index][1]
            r = (rgba >> 24) & 0xFF
            g = (rgba >> 16) & 0xFF
            b = (rgba >> 8) & 0xFF
            a = rgba & 0xFF
            color = QtGui.QColor(r, g, b, a)
            self._button.setStyleSheet(f'background-color: {color.name()};')
            new_color = _color.Color(r, g, b, a)
            self._value = [value, new_color]
        else:
            self._button.setStyleSheet('background-color: black;')

            new_color = _color.Color(0, 0, 0, 255)
            self._value = [value, new_color]

        evt = _events.PropertyEvent()
        evt.SetValue(self._value)
        evt.SetPropertyType(list)
        evt.SetProperty(self)
        self.propertyChanged.emit(evt)

    @_check_types.do
    def SetValue(self, value: list[str, _color.Color | QtGui.QColor] | tuple[str, _color.Color | QtGui.QColor]) -> None:
        """
        Show a colour without emitting ``propertyChanged``.

        :param value: ``(name, color)`` pair. A ``QColor`` is converted to an opaque
                      :class:`~harness_designer.color.Color`. Any other *color* makes the
                      colour be looked up by name, falling back to the choice ``'Black'``.
        :type value: list | tuple

        :raises ValueError: The colour has to be looked up by name and neither the
                            name nor ``'Black'`` is among the choices.
        """

        values = [item[0] for item in self._choices]
        self._ctrl.blockSignals(True)

        name, color = value

        if isinstance(color, _color.Color):
            qcolor = color.to_qcolor()
        elif isinstance(color, QtGui.QColor):
            qcolor = color
            color = _color.Color(color.red(), color.green(), color.blue(), 255)
        else:
            if name not in values:
                name = 'Black'

            index = values.index(name)
            rgba = self._choices[index][1]
            r = (rgba >> 24) & 0xFF
            g = (rgba >> 16) & 0xFF
            b = (rgba >> 8) & 0xFF
            a = rgba & 0xFF
            qcolor = QtGui.QColor(r, g, b, a)
            color = _color.Color(r, g, b, a)

        if name in values:
            self._ctrl.setCurrentText(name)
        else:
            self._ctrl.lineEdit().setText(name)

        self._button.setStyleSheet(f'background-color: {qcolor.name()};')

        self._ctrl.blockSignals(False)
        self._value = [name, color]

    @_check_types.do
    def GetValue(self) -> list[str, _color.Color]:
        """
        Return the current ``[name, color]`` pair.

        :returns: The colour name and colour.
        :rtype: list
        """

        return self._value

    @_check_types.do
    def Clear(self) -> None:  # NOQA
        """
        Remove all colour choices.
        """

        self._choices = []
        self._ctrl.clear()

    @_check_types.do
    def GetItems(self) -> list[tuple[str, int]]:
        """
        Return the colour choices.

        :returns: ``(name, rgba)`` pairs, *rgba* packed as ``0xRRGGBBAA``.
        :rtype: list[tuple[str, int]]
        """

        return self._choices

    @_check_types.do
    def SetItems(self, items: list[tuple[str, int]]) -> None:
        """
        Replace the colour choices.

        :param items: ``(name, rgba)`` pairs, *rgba* packed as ``0xRRGGBBAA``.
        :type items: list[tuple[str, int]]
        """

        self._choices = items
        self._ctrl.blockSignals(True)

        self._ctrl.clear()
        self._ctrl.addItems([item[0] for item in items])

        self._ctrl.blockSignals(False)

    @_check_types.do
    def SetLabel(self, value: str) -> None:
        """
        Change the caption shown beside the control.

        The text is shown exactly as given; no colon is added.

        :param value: New caption.
        :type value: str
        """

        self._label = value
        self._st.setText(value)

    @_check_types.do
    def GetLabel(self) -> str:
        """
        Return the caption of the control.

        :returns: The caption.
        :rtype: str
        """

        return self._label
