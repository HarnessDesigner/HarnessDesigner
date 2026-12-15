# © 2025-2026 Kevin G. Schlosser

"""
A labelled colour control: a list of named colours plus a colour picker.
"""

from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtWidgets
from PySide6 import QtGui
from PySide6 import QtCore

from .combobox_ctrl import ComboBoxCtrl
from ... import color as _color
from ... import check_types as _check_types

if TYPE_CHECKING:
    from ...database.global_db import color as _global_color


class ColorCtrl(QtWidgets.QWidget):
    """
    Label, combo box and colour picker button composite widget.

    The combo box lists the colours of the colours table by name; the button shows
    the current colour and opens a colour dialog.

    Public attributes:

    * colorChanged: Signal carrying a
                    :class:`~harness_designer.color.Color`, emitted when the text of
                    the combo box changes or a colour is picked.
    * ctrl: The :class:`~.combobox_ctrl.ComboBoxCtrl`.
    * button: The colour picker button.
    """

    colorChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None, label: str = '',
                 table: _Union["_global_color.ColorsTable", None] = None):
        """
        Read the colours from the database and build the controls.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param label: Text of the label.
        :type label: str

        :param table: The colours table to read from. The default ``None`` cannot be
                      used: the table is queried at once.
        :type table: :class:`~harness_designer.database.global_db.color.ColorsTable` | None
        """

        super().__init__(parent)

        self._table = table

        table.execute('SELECT id, name, rgb FROM colors;')
        rows = table.fetchall()
        self._choices = sorted(rows, key=lambda x: x[1])

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.ctrl = ComboBoxCtrl(
            self, label, [item[1] for item in self._choices])

        # the last colour name that exists; the combo text is free while it is typed
        self._name = self.ctrl.GetValue()

        self.button = QtWidgets.QPushButton(self)
        self.button.setFixedWidth(32)
        self._current_qcolor = QtGui.QColor(255, 255, 255, 255)
        self._update_button_colour(self._current_qcolor)

        layout.addWidget(self.ctrl, 2)
        layout.addWidget(self.button, 0)

        self.ctrl.currentTextChanged.connect(self._on_combobox)
        self.button.clicked.connect(self._on_colour_button)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    @_check_types.do
    def _update_button_colour(self, qc: QtGui.QColor) -> None:
        """
        Make a colour the current one and paint the button with it.

        :param qc: The colour.
        :type qc: :class:`~PySide6.QtGui.QColor`
        """

        self._current_qcolor = qc
        r, g, b = qc.red(), qc.green(), qc.blue()
        self.button.setStyleSheet(f'QPushButton {{ '
                                  f'background-color: rgb({r},{g},{b});'
                                  f' border: 1px solid #666; }}')

    @staticmethod
    @_check_types.do
    def _rgba_from_qcolor(_: str, qc: QtGui.QColor) -> int:
        """
        Pack a colour into an opaque 32 bit RGBA integer.

        :param _: Ignored.
        :type _: str

        :param qc: The colour; its alpha is replaced by ``0xFF``.
        :type qc: :class:`~PySide6.QtGui.QColor`

        :returns: The value ``0xRRGGBBFF``.
        :rtype: int
        """

        r, g, b = qc.red(), qc.green(), qc.blue()

        return r << 24 | g << 16 | b << 8 | 0xFF

    @_check_types.do
    def _on_colour_button(self) -> None:
        """
        Let the user pick a colour from a dialog.

        When the picked colour equals a named colour, that name is put into the combo
        box. ``colorChanged`` is emitted unless the dialog is cancelled.
        """

        qc = QtWidgets.QColorDialog.getColor(
            self._current_qcolor, self, 'Select Colour')

        if not qc.isValid():
            return

        self._update_button_colour(qc)

        # Try to match a named colour and update the combobox
        rgba = self._rgba_from_qcolor('', qc)
        colors = [item[2] for item in self._choices]
        if rgba in colors:
            index = colors.index(rgba)
            name = self._choices[index][1]
            self._name = name
            self.ctrl.blockSignals(True)
            self.ctrl.SetValue(name)
            self.ctrl.blockSignals(False)

        self.colorChanged.emit(self.GetColor())

    @_check_types.do
    def _on_combobox(self, value: str) -> None:
        """
        Follow a change of the combo box text.

        For a known name the button takes its colour and ``colorChanged`` is emitted.
        Anything else, such as a partly typed name, is ignored.

        :param value: The text in the combo box.
        :type value: str
        """

        values = [item[1] for item in self._choices]
        if value in values:
            index = values.index(value)
            rgba = self._choices[index][2]
            r = (rgba >> 24) & 0xFF
            g = (rgba >> 16) & 0xFF
            b = (rgba >> 8) & 0xFF
            a = rgba & 0xFF
            qc = QtGui.QColor(r, g, b, a)
            self._name = value
            self._update_button_colour(qc)
            self.colorChanged.emit(self.GetColor())

    # ------------------------------------------------------------------
    # wx-compatible public API
    # ------------------------------------------------------------------
    @_check_types.do
    def Enable(self, flag: bool = True) -> None:
        """
        Enable or disable the combo box and the button.

        :param flag: ``True`` to enable, ``False`` to disable.
        :type flag: bool
        """

        self.ctrl.setEnabled(flag)
        self.button.setEnabled(flag)

    @_check_types.do
    def SetToolTip(self, text: str) -> None:
        """
        Set the tooltip on the combo box and the button.

        ``SetToolTipString`` is an alias.

        :param text: Tooltip text.
        :type text: str
        """

        self.ctrl.setToolTip(text)
        self.button.setToolTip(text)

    SetToolTipString = SetToolTip

    @_check_types.do
    def GetColor(self) -> _color.Color:
        """
        The current colour as a :class:`~harness_designer.color.Color`.

        The RGB values are those of the button. The database id comes from the name in
        the combo box, and the alpha is 0 for the names "None" and "Transparent",
        otherwise 255.

        :returns: The colour.
        :rtype: :class:`~harness_designer.color.Color`
        """

        qc = self._current_qcolor
        name = self._name

        self._table.execute(f'SELECT id FROM colors WHERE name="{name}";')
        rows = self._table.fetchall()
        db_id = rows[0][0]

        if name in ('None', 'Transparent'):
            a = 0
        else:
            a = 255

        return _color.Color(qc.red(), qc.green(), qc.blue(), a, db_id=db_id)

    @_check_types.do
    def GetValue(self) -> str:
        """
        The text in the combo box.

        :returns: The colour name.
        :rtype: str
        """

        return self.ctrl.GetValue()

    @_check_types.do
    def SetValue(self, value: str) -> None:
        """
        Set the combo box text and, for a known name, the button colour.

        :param value: The colour name.
        :type value: str
        """

        values = [item[1] for item in self._choices]
        if value in values:
            index = values.index(value)
            rgba = self._choices[index][2]
            r = (rgba >> 24) & 0xFF
            g = (rgba >> 16) & 0xFF
            b = (rgba >> 8) & 0xFF
            a = rgba & 0xFF
            self._name = value
            self._update_button_colour(QtGui.QColor(r, g, b, a))

        self.ctrl.SetValue(value)
