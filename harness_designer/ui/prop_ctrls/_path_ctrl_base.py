# © 2025-2026 Kevin G. Schlosser

"""
Text field with a browse button, shared by the path based controls.
"""

from PySide6 import QtWidgets
from PySide6 import QtCore
import os
from ... import check_types as _check_types


class PathCtrl(QtWidgets.QWidget):
    """
    Line edit plus ``...`` button for choosing a file path.

    The ``pathChanged`` signal carries the new path when the user presses Enter
    or picks a different file.

    Public attributes:

    * path_ctrl: The line edit.
    * path_button: The browse button.
    """

    pathChanged: QtCore.SignalInstance = QtCore.Signal(str)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, path: str, wildcard: str = '', http_browse: bool = True):
        """
        Build the line edit and browse button.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param path: Initial path.
        :type path: str

        :param wildcard: Name filter passed to the file dialog.
        :type wildcard: str

        :param http_browse: When ``False``, an ``http`` URL in the field is not used as the
                            starting point of the file dialog.
        :type http_browse: bool
        """

        super().__init__(parent)

        self._path = path
        self._wildcard = wildcard
        self._http_browse = http_browse

        self.path_ctrl = QtWidgets.QLineEdit(path, self)
        self.path_button = QtWidgets.QPushButton('...', self)

        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.path_ctrl, stretch=1)
        row.addWidget(self.path_button)

        outer = QtWidgets.QVBoxLayout()
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(row)
        self.setLayout(outer)

        self.path_button.clicked.connect(self.on_open_file)
        self.path_ctrl.returnPressed.connect(self._on_enter)

    @_check_types.do
    def GetValue(self) -> str:
        """
        Return the last accepted path.

        :returns: The path.
        :rtype: str
        """

        return self._path

    @_check_types.do
    def SetValue(self, value: str) -> None:
        """
        Set the path without emitting ``pathChanged``.

        :param value: New path.
        :type value: str
        """

        self._path = value
        self.path_ctrl.blockSignals(True)

        self.path_ctrl.setText(value)

        self.path_ctrl.blockSignals(False)

    @_check_types.do
    def SetWildcards(self, value: str) -> None:
        """
        Set the name filter of the file dialog.

        :param value: Qt file dialog filter string.
        :type value: str
        """

        self._wildcard = value

    @_check_types.do
    def on_open_file(self) -> None:
        """
        Let the user pick a file with the open file dialog.

        The dialog starts in the folder of the current text when that folder
        exists. A file different from the stored one is stored, shown and announced
        with ``pathChanged``.
        """

        value = self.path_ctrl.text()

        if not value or (not self._http_browse and value.startswith('http')):
            default_dir = os.path.expanduser('~')
            default_file = ''
        else:
            default_dir, default_file = os.path.split(value)
            if not os.path.exists(value):
                default_file = ''
                if not os.path.exists(default_dir):
                    default_dir = os.path.expanduser('~')

        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, '', default_dir, self._wildcard)

        if path and path != self._path:
            self._path = path
            self.path_ctrl.setText(path)
            self.pathChanged.emit(path)

    @_check_types.do
    def _on_enter(self) -> None:
        """
        Accept the typed path and emit ``pathChanged`` if it changed.
        """

        path = self.path_ctrl.text()
        if path == self._path:
            return
        self._path = path

        self.pathChanged.emit(path)
