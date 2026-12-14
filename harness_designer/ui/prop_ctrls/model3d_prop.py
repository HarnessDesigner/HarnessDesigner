# © 2025-2026 Kevin G. Schlosser

"""
Property control for a part's 3D model file.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore

from ._path_ctrl_base import PathCtrl
from ... import utils as _utils
from . import events as _events
from ... import check_types as _check_types


class Model3DProperty(QtWidgets.QWidget):
    """
    Captioned path field for choosing a 3D model file.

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
        self._file_types = {}
        self._label = label

        self._st = QtWidgets.QLabel(label + ':', self)
        self._ctrl = PathCtrl(self, '', wildcard=_utils.MODEL_FILE_WILDCARDS)

        sizer = QtWidgets.QHBoxLayout()
        sizer.setContentsMargins(5, 2, 5, 2)
        sizer.addWidget(self._st)
        sizer.addWidget(self._ctrl, stretch=1)
        self.setLayout(sizer)

        self._ctrl.pathChanged.connect(self._on_path_changed)

    @_check_types.do
    def SetFileTypes(self, file_types: dict[str, str]) -> None:
        """
        Store the model file types.

        The control does not read them itself.

        :param file_types: MIME type to file extension mapping.
        :type file_types: dict[str, str]
        """

        self._file_types = file_types

    @_check_types.do
    def _on_path_changed(self, path: str) -> None:
        """
        Store a new path and report it.

        :param path: Model file path or URL.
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

        :param value: Model file path or URL.
        :type value: str
        """

        self._value = value
        self._ctrl.SetValue(value)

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
