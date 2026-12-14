# © 2025-2026 Kevin G. Schlosser

"""
Property control for a file path.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore

from ._path_ctrl_base import PathCtrl
from . import events as _events
from ... import check_types as _check_types


class PathProperty(QtWidgets.QWidget):
    """
    Captioned path field with a browse button.

    The browse button is disabled while the text starts with ``http``.
    ``propertyChanged`` is emitted with a
    :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
    when the path changes.
    """

    propertyChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str):
        """
        Build the caption and path field.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Caption shown beside the control.
        :type label: str
        """

        super().__init__(parent)

        self._value = ''
        self._label = label

        self._st = QtWidgets.QLabel(label + ':', self)
        self._ctrl = PathCtrl(self, '', wildcard='', http_browse=False)

        sizer = QtWidgets.QHBoxLayout()
        sizer.setContentsMargins(5, 2, 5, 2)
        sizer.addWidget(self._st)
        sizer.addWidget(self._ctrl, stretch=1)
        self.setLayout(sizer)

        # on_path_char equivalent: enable/disable browse button based on 'http' prefix
        self._ctrl.path_ctrl.textEdited.connect(self._on_text_edited)
        self._ctrl.pathChanged.connect(self._on_path_changed)

    @_check_types.do
    def _on_text_edited(self, _: str) -> None:
        """
        Update the browse button after the user types.

        The check is deferred to the next event loop pass.

        :param _: New text; the field is read when the check runs instead.
        :type _: str
        """

        QtCore.QTimer.singleShot(0, lambda: self._ctrl.path_button.setEnabled(
            not self._ctrl.path_ctrl.text().startswith('http')))

    @_check_types.do
    def _on_path_changed(self, path: str) -> None:
        """
        Store a new path and report it.

        :param path: File path or URL.
        :type path: str
        """

        if path == self._value:
            return

        self._value = path

        evt = _events.PropertyEvent()
        evt.SetValue(self._value)
        evt.SetPropertyType(str)
        evt.SetProperty(self)
        self.propertyChanged.emit(evt)

    @_check_types.do
    def SetWildcards(self, value: str) -> None:
        """
        Set the name filter of the file dialog.

        :param value: Qt file dialog filter string.
        :type value: str
        """

        self._ctrl.SetWildcards(value)

    @_check_types.do
    def GetValue(self) -> str:
        """
        Return the current path.

        :returns: The path.
        :rtype: str
        """

        return self._value

    @_check_types.do
    def SetValue(self, value: str) -> None:
        """
        Show a path without emitting ``propertyChanged``.

        :param value: File path or URL.
        :type value: str
        """

        self._value = value
        self._ctrl.SetValue(value)
        self._ctrl.path_button.setEnabled(not value.startswith('http'))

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
