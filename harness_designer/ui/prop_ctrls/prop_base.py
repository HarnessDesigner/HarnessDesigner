# © 2025-2026 Kevin G. Schlosser

"""
Base widget for composite and custom property controls.
"""

from PySide6 import QtCore, QtWidgets

from . import events as _events
from ... import check_types as _check_types


class Property(QtWidgets.QWidget):
    """
    Base property widget, optionally drawn as a titled group.

    Used directly to group related controls and subclassed by controls that
    combine several of them.

    Public attributes:

    * propertyChanged: Signal carrying a
                       :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`.
    """

    propertyChanged = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str,
                 orientation: str | None = None):
        """
        Set up the widget and its layout.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Caption; the group title when *orientation* is given.
        :type label: str

        :param orientation: ``None`` for a plain vertical layout,
                            ``'vertical'`` for a titled group stacked
                            vertically, any other string for a titled group
                            laid out horizontally.
        :type orientation: str | None
        """

        QtWidgets.QWidget.__init__(self, parent)

        self._label = label
        self._ctrl = None
        self._st = None
        self._button = None
        self._units_st = None
        self._parent = parent
        self._static_box = None
        self._orientation = orientation

        if orientation is None:
            self._sizer = QtWidgets.QVBoxLayout()
            self._sizer.setContentsMargins(0, 0, 0, 0)
            self.setLayout(self._sizer)
        else:
            self._static_box = QtWidgets.QGroupBox(label, self)

            if orientation == 'vertical':
                self._sizer = QtWidgets.QVBoxLayout()
                self._sizer.setContentsMargins(4, 4, 4, 4)
                self._static_box.setLayout(self._sizer)

                h_sizer = QtWidgets.QHBoxLayout()
                h_sizer.addWidget(self._static_box, 1)
                self.setLayout(h_sizer)

            else:
                self._sizer = QtWidgets.QHBoxLayout()
                self._sizer.setContentsMargins(5, 5, 5, 5)
                self._static_box.setLayout(self._sizer)

                v_sizer = QtWidgets.QVBoxLayout()
                v_sizer.addWidget(self._static_box, 1)
                self.setLayout(v_sizer)

    @_check_types.do
    def addWidget(self, widget: QtWidgets.QWidget) -> None:
        """
        Add a child control to this property's layout.

        In a vertical layout the widget gets a stretch factor of 1.

        :param widget: Widget to add.
        :type widget: :class:`~PySide6.QtWidgets.QWidget`
        """

        if isinstance(self._sizer, QtWidgets.QHBoxLayout):
            self._sizer.addWidget(widget)
        else:
            self._sizer.addWidget(widget, 1)

    @_check_types.do
    def SetToolTip(self, text: str) -> None:
        """
        Set the tooltip of the property.

        It is put on the caption label if there is one, and on the input control,
        or on this widget itself when there is no input control.

        :param text: Tooltip text.
        :type text: str
        """

        if self._st is not None:
            self._st.setToolTip(text)
        if self._ctrl is not None:
            self._ctrl.setToolTip(text)
        else:
            QtWidgets.QWidget.setToolTip(self, text)

    @_check_types.do
    def GetLabel(self) -> str:
        """
        Return the caption of the property.

        :returns: The caption.
        :rtype: str
        """

        return self._label

    @_check_types.do
    def SetLabel(self, value: str) -> None:
        """
        Change the caption of the property.

        The group title is updated for a grouped property; otherwise the caption
        label, if there is one, is set with a colon added.

        :param value: New caption.
        :type value: str
        """

        self._label = value
        if self._static_box is not None:
            self._static_box.setTitle(value)
        elif self._st is not None:
            self._st.setText(value + ':')

    @_check_types.do
    def _send_changed_event(self, value_type: type, value: "_events.PropertyValue") -> None:
        """
        Emit ``propertyChanged`` for a new value.

        :param value_type: Python type of the property value.
        :type value_type: type

        :param value: The new value.
        :type value: :data:`~harness_designer.ui.prop_ctrls.events.PropertyValue`
        """

        evt = _events.PropertyEvent()
        evt.SetValue(value)
        evt.SetPropertyType(value_type)
        evt.SetProperty(self)
        self.propertyChanged.emit(evt)

