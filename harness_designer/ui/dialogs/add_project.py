# © 2025-2026 Kevin G. Schlosser

"""
Dialog for creating a new project.
"""

from typing import TYPE_CHECKING

import os

from PySide6 import QtWidgets
from PySide6 import QtGui
from PySide6 import QtCore

from ..widgets import text_ctrl as _text_ctrl
from ... import config as _config
from . import dialog_base as _dialog_base
from ..widgets import color_ctrl as _color_ctrl
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui
    from ...database.project_db import project as _project


Config = _config.Config

FILE_WILDCARD = "3D Model Files (*.obj *.fbx *.gltf *.glb *.stl *.ply *.dae *.3ds);;All Files (*.*)"


class AddProjectDialog(_dialog_base.BaseDialog):
    """
    Dialog that asks for the details of a new project.

    The fields are the name, creator, description and an optional 3D model file
    with its color. The name is drawn in red while a project of that name already
    exists, and the model path while it is not a file.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame", name: str, table: "_project.ProjectsTable"):
        """
        Build the controls of the dialog.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`

        :param name: Name to fill the project name field with.
        :type name: str

        :param table: Projects table, used to see whether a name is taken.
        :type table: :class:`~harness_designer.database.project_db.project.ProjectsTable`
        """

        self.table = table

        _dialog_base.BaseDialog.__init__(self, parent, 'Add Project', size=(600, 475))

        self.name_ctrl = _text_ctrl.TextCtrl(
            self.panel, 'Project Name:',
            apply_button=False, hslider=False)

        self.creator_ctrl = _text_ctrl.TextCtrl(
            self.panel, 'Creator:',
            apply_button=False, hslider=False)

        self.desc_ctrl = _text_ctrl.TextCtrl(
            self.panel, 'Description:',
            multiline=True, apply_button=False)

        self.user_model_ctrl = _text_ctrl.TextCtrl(
            self.panel, 'User Model:',
            apply_button=False)

        self.color_ctrl = _color_ctrl.ColorCtrl(
            self.panel, 'Model Color:', table.db.global_db.colors_table)
        self.color_ctrl.SetValue('Gray')
        self.color_ctrl.Enable(False)

        self.user_model_button = QtWidgets.QPushButton('Open File', self.panel)

        self.name_ctrl.text_changed.connect(self._on_name_text)
        self.user_model_ctrl.text_changed.connect(self._on_user_model_text)
        self.user_model_button.clicked.connect(self._on_open_file)
        self.name_ctrl.SetValue(name)

        # Directory/file path autocomplete on the user model field
        self._fs_model = QtWidgets.QFileSystemModel(self)
        self._fs_model.setRootPath('')
        self._path_completer = QtWidgets.QCompleter(self._fs_model, self)

        self._path_completer.setCompletionMode(
            QtWidgets.QCompleter.CompletionMode.InlineCompletion)

        self._path_completer.setCaseSensitivity(QtCore.Qt.CaseSensitivity.CaseInsensitive)
        self.user_model_ctrl.setCompleter(self._path_completer)

        hsizer = QtWidgets.QHBoxLayout()
        hsizer.addWidget(self.user_model_ctrl, 1)
        hsizer.addSpacing(10)
        hsizer.addWidget(self.user_model_button)

        vsizer = QtWidgets.QVBoxLayout(self.panel)
        vsizer.addWidget(self.name_ctrl)
        vsizer.addWidget(self.creator_ctrl)
        vsizer.addWidget(self.desc_ctrl)
        vsizer.addLayout(hsizer)
        vsizer.addWidget(self.color_ctrl)

    @_check_types.do
    def GetValue(self) -> tuple[str, str, str, str, bytes]:
        """
        Get the values that have been entered.

        :returns: A tuple of name, creator, description, model file path and the
                  database id of the model color.
        :rtype: tuple[str, str, str, str, bytes]
        """

        color = self.color_ctrl.GetColor()

        return (self.name_ctrl.GetValue(),
                self.creator_ctrl.GetValue(),
                self.desc_ctrl.GetValue(),
                self.user_model_ctrl.GetValue(),
                color.db_id
                )

    @_check_types.do
    def _on_name_text(self, _text: str = '') -> None:
        """
        Schedule a check of whether the project name is taken.

        The check runs on the next pass of the event loop.

        :param _text: New text of the control, not used.
        :type _text: str
        """

        @_check_types.do
        def _do() -> None:
            """
            Draw the name in red if a project has it, else in black.
            """

            name = self.name_ctrl.GetValue()
            try:
                _ = self.table[name]
                color = QtGui.QColor(255, 0, 0)
            except KeyError:
                color = QtGui.QColor(0, 0, 0)

            palette = self.name_ctrl.inputPalette()
            palette.setColor(palette.Text, color)
            self.name_ctrl.setInputPalette(palette)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def _on_user_model_text(self, _text: str = '') -> None:
        """
        Schedule a check of the model file path.

        The check runs on the next pass of the event loop.

        :param _text: New text of the control, not used.
        :type _text: str
        """

        @_check_types.do
        def _do() -> None:
            """
            Enable the color control only when the path is a file.

            A path that is not a file is drawn in red.
            """

            path = self.user_model_ctrl.GetValue()
            if os.path.isfile(path):
                color = QtGui.QColor(0, 0, 0)
                self.color_ctrl.Enable(True)
            else:
                color = QtGui.QColor(255, 0, 0)
                self.color_ctrl.Enable(False)

            palette = self.user_model_ctrl.inputPalette()
            palette.setColor(palette.Text, color)
            self.user_model_ctrl.setInputPalette(palette)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def _on_open_file(self) -> None:
        """
        Let the user pick the 3D model file.

        The file dialog starts in the folder of the current path, or else in the
        remembered model folder. A chosen file fills the path field and its folder is
        remembered.
        """

        path = self.user_model_ctrl.GetValue()
        if path:
            default_dir = os.path.dirname(path)
        else:
            default_dir = Config.project.model_dir

        chosen, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Choose a model", default_dir, FILE_WILDCARD)

        if chosen:
            Config.project.model_dir = os.path.dirname(chosen)
            self.user_model_ctrl.SetValue(chosen)
            self.color_ctrl.Enable(True)
        else:
            path = self.user_model_ctrl.GetValue()
            if path and os.path.isfile(path):
                self.color_ctrl.Enable(True)
            else:
                self.color_ctrl.Enable(False)
