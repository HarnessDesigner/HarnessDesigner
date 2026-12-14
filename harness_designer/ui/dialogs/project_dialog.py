# © 2025-2026 Kevin G. Schlosser

"""
Dialog for picking a project to open.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets

from ..widgets import combobox_ctrl as _combobox_ctrl
from . import dialog_base as _dialog_base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui


class OpenProjectDialog(_dialog_base.BaseDialog):
    """
    Dialog that lets the user pick an existing project, or type a name.

    Public attributes:

    * last_project: Name of the project opened last.
    * project_names: The names offered.
    * project_ctrl: The combo box holding the choice.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame", last_project: str | None, project_names: list[str]):
        """
        Build the project combo box and preselect the last project.

        The OK button is labelled "Open".

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`

        :param last_project: Name of the project opened last, preselected if it is one
                             of *project_names*.
        :type last_project: str | None

        :param project_names: Names of the existing projects.
        :type project_names: list[str]
        """

        _dialog_base.BaseDialog.__init__(
            self, parent, 'Open Project', size=(600, 200))

        self.last_project = last_project
        self.project_names = project_names

        self.project_ctrl = _combobox_ctrl.ComboBoxCtrl(
            self.panel, 'Project:', project_names, True)

        if last_project is not None and last_project in project_names:
            self.project_ctrl.SetValue(last_project)

        # Relabel the OK button to "Open"
        ok_btn = self.button_box.button(
            QtWidgets.QDialogButtonBox.StandardButton.Ok)

        if ok_btn is not None:
            ok_btn.setText('Open')

        h_sizer = QtWidgets.QHBoxLayout()
        h_sizer.addSpacing(100)
        h_sizer.addWidget(self.project_ctrl, 1)
        h_sizer.addSpacing(100)

        sizer = QtWidgets.QVBoxLayout(self.panel)
        sizer.addLayout(h_sizer)

    @_check_types.do
    def GetValue(self) -> str:
        """
        Get the chosen project name.

        :returns: The text of the combo box.
        :rtype: str
        """

        return self.project_ctrl.GetValue()
