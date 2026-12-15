# © 2025-2026 Kevin G. Schlosser

"""
Property control for a datasheet or CAD drawing file.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore

from ._path_ctrl_base import PathCtrl
from ._image_ctrl_base import ImageCtrl
from ... import utils as _utils
from . import events as _events
from ... import check_types as _check_types


class DatasheetCADProperty(QtWidgets.QWidget):
    """
    Path field with a preview for a datasheet or CAD file (PDF capable).

    The path may be a local file or a URL. ``propertyChanged`` is emitted with
    a
    :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
    only when the new path could be loaded into the preview.
    """

    propertyChanged: QtCore.SignalInstance = QtCore.Signal(object)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str):
        """
        Build the caption, path field and preview.

        No file types are accepted until :meth:`SetFileTypes` is called.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Caption shown beside the control.
        :type label: str
        """

        super().__init__(parent)

        self._value = ''
        self._file_types = {}
        self._save_path = None
        self._label = label

        self._st = QtWidgets.QLabel(label + ':', self)
        self._ctrl = PathCtrl(self, '', wildcard=_utils.IMAGE_FILE_WILDCARDS)
        self._image = ImageCtrl(
            self, {}, '', None, support_pdf=True)

        sizer = QtWidgets.QVBoxLayout()

        top_row = QtWidgets.QHBoxLayout()
        top_row.setContentsMargins(5, 2, 5, 2)
        top_row.addWidget(self._st)
        top_row.addWidget(self._ctrl, stretch=1)
        sizer.addLayout(top_row)

        img_row = QtWidgets.QHBoxLayout()
        img_row.setContentsMargins(5, 2, 5, 2)
        img_row.addWidget(self._image, stretch=1)
        sizer.addLayout(img_row)

        self.setLayout(sizer)

        self._ctrl.pathChanged.connect(self._on_path_changed)

    @_check_types.do
    def SetFileTypes(self, file_types: dict[str, str]) -> None:
        """
        Set the file types the preview accepts.

        :param file_types: MIME type to file extension (without the dot) mapping.
        :type file_types: dict[str, str]
        """

        self._file_types = file_types
        self._image.SetFileTypes(file_types)

    @_check_types.do
    def _on_path_changed(self, path: str) -> None:
        """
        Preview a newly entered path and report it if it loads.

        :param path: File path or URL.
        :type path: str
        """

        if path == self._value:
            return
        if self._image.SetValue(path):
            self._value = path

            evt = _events.PropertyEvent()
            evt.SetValue(self._value)
            evt.SetPropertyType(str)
            evt.SetProperty(self)
            self.propertyChanged.emit(evt)

    @_check_types.do
    def GetValue(self) -> str:
        """
        Return the current source path or URL.

        :returns: The path.
        :rtype: str
        """

        return self._value

    @_check_types.do
    def SetValue(self, value: list[str | None]) -> None:
        """
        Show a stored resource without emitting ``propertyChanged``.

        :param value: Two item list ``[path, saved_path]``: the source path or URL, shown
                      in the field, and the local saved copy to preview, or ``None`` to
                      preview the source itself.
        :type value: list[str | None]
        """

        self._value = value[0]
        self._save_path = value[1]

        if value[1] is None:
            self._image.SetValue(value[0])
        else:
            self._image.SetValue(value[1])

        self._ctrl.SetValue(value[0])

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
