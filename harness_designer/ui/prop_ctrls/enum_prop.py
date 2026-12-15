# © 2025-2026 Kevin G. Schlosser

"""
Property control choosing one of several integer values by radio button.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore

from . import events as _events
from ... import check_types as _check_types


class EnumProperty(QtWidgets.QWidget):
    """
    Titled group of radio buttons mapped to integer values.

    The values come from :meth:`SetItems` and their captions from
    :meth:`SetLabels`, matched by position. The buttons only exist after
    :meth:`SetLabels`. ``propertyChanged`` is emitted with a
    :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
    when the user picks a different value.
    """

    propertyChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str):
        """
        Create the control with no buttons yet.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Title of the radio button group.
        :type label: str
        """

        super().__init__(parent)
        self._label = label

        self._choices = []
        self._value = 0
        self._labels = []
        self._button_group = None
        self._radio_box = None
        self._sizer = None
        self._label = label

        self._outer_sizer = QtWidgets.QVBoxLayout()
        self._outer_sizer.setContentsMargins(0, 0, 0, 0)
        self.setLayout(self._outer_sizer)

    @_check_types.do
    def _on_change(self, button_id: int) -> None:
        """
        Report the value of the clicked radio button.

        :param button_id: Index of the button in the value list.
        :type button_id: int
        """

        value = self._choices[button_id]
        if value == self._value:
            return

        self._value = value

        evt = _events.PropertyEvent()
        evt.SetValue(self._value)
        evt.SetPropertyType(int)
        evt.SetProperty(self)
        self.propertyChanged.emit(evt)

    @_check_types.do
    def SetValue(self, value: int) -> None:
        """
        Check the button for a value without emitting ``propertyChanged``.

        A value that is not among the items is ignored.

        :param value: One of the values given to :meth:`SetItems`.
        :type value: int
        """

        if value not in self._choices:
            return

        index = self._choices.index(value)
        self._value = value

        if self._button_group is not None:
            btn = self._button_group.button(index)
            if btn is not None:
                btn.blockSignals(True)

                btn.setChecked(True)

                btn.blockSignals(False)

    @_check_types.do
    def GetValue(self) -> int:
        """
        Return the selected value.

        :returns: The value.
        :rtype: int
        """

        return self._value

    @_check_types.do
    def Enable(self, flag: bool = True) -> None:
        """
        Enable or disable the radio button group.

        :param flag: ``True`` to enable.
        :type flag: bool
        """

        if self._radio_box is not None:
            self._radio_box.setEnabled(flag)

    @_check_types.do
    def SetLabels(self, labels: list[str]) -> None:
        """
        Rebuild the radio buttons from a list of captions.

        The buttons are laid out in rows of three in a new group box that replaces
        the old one, and the current selection is applied again.

        :param labels: Button captions, in the order of the values.
        :type labels: list[str]
        """

        self._labels = labels

        if self._radio_box is not None:
            self._outer_sizer.removeWidget(self._radio_box)
            self._radio_box.deleteLater()

        self._radio_box = QtWidgets.QGroupBox(self._label, self)
        self._sizer = QtWidgets.QVBoxLayout()
        self._sizer.setContentsMargins(4, 4, 4, 4)
        self._radio_box.setLayout(self._sizer)
        self._outer_sizer.addWidget(self._radio_box)

        bg = QtWidgets.QButtonGroup(self._radio_box)
        bg.setExclusive(True)

        for start in range(0, len(labels), 3):
            sizer = QtWidgets.QHBoxLayout()

            # the last row holds whatever is left over
            for index, lbl in enumerate(labels[start:start + 3], start):
                rb = QtWidgets.QRadioButton(lbl, self._radio_box)
                bg.addButton(rb, index)
                sizer.addWidget(rb)

            self._sizer.addLayout(sizer)

        bg.idClicked.connect(self._on_change)

        self._button_group = bg

        # Re-apply current selection
        if self._value in self._choices:
            index = self._choices.index(self._value)

            btn = bg.button(index)
            if btn is not None:
                btn.setChecked(True)

    @_check_types.do
    def GetLabels(self) -> list[str]:
        """
        Return the button captions.

        :returns: The captions.
        :rtype: list[str]
        """

        return self._labels

    @_check_types.do
    def GetItems(self) -> list[int]:
        """
        Return the selectable values.

        :returns: The values.
        :rtype: list[int]
        """

        return self._choices

    @_check_types.do
    def SetItems(self, items: list[int]) -> None:
        """
        Set the values the buttons stand for.

        :param items: Values, in the order of the captions.
        :type items: list[int]
        """

        self._choices = items

    @_check_types.do
    def SetLabel(self, value: str) -> None:
        """
        Change the title of the radio button group.

        :param value: New caption.
        :type value: str
        """

        self._label = value
        if self._radio_box is not None:
            self._radio_box.setTitle(value)

    @_check_types.do
    def GetLabel(self) -> str:
        """
        Return the caption of the control.

        :returns: The caption.
        :rtype: str
        """

        return self._label
