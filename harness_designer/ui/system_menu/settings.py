# © 2025-2026 Kevin G. Schlosser

"""
The "Settings" menu of the menu bar.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets

from ..dialogs import concentric_decisions_dialog as _concentric_decisions_dialog
from ..dialogs import concentric_layout_dialog as _concentric_layout_dialog
from ..dialogs import debug_settings as _debug_settings
from ..dialogs import plugins_dialog as _plugins_dialog
from ..dialogs import preferences as _preferences
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui


class SettingsMenu(QtWidgets.QMenu):
    """
    Menu opening the preferences, plugin and debug dialogs.

    Public attributes:

    * mainframe: The main application window.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame"):
        """
        Build the menu entries.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        super().__init__('Settings', mainframe)
        self.mainframe = mainframe

        self.addAction('Preferences').triggered.connect(self.on_preferences)
        self.addAction('Plugins...').triggered.connect(self.on_plugins)
        self.addAction('AI Plugin...').triggered.connect(self.on_ai_plugin)
        self.addAction('Concentric Decisions...').triggered.connect(self.on_concentric_decisions)
        self.addAction('Debug Settings').triggered.connect(self.on_debug_settings)

    @_check_types.do
    def on_preferences(self) -> None:
        """
        Open the Preferences dialog (UI, graphics, mouse and keyboard).

        The settings are stored and the window updated when it is accepted.
        """

        dlg = _preferences.PreferencesDialog(self.mainframe)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            dlg.SetValues()
            self.mainframe.update()

    @_check_types.do
    def on_plugins(self) -> None:
        """
        Open the Plugins dialog and turn on the plugins that were ticked.
        """

        dlg = _plugins_dialog.PluginsDialog(self.mainframe)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self.mainframe.plugin_host.apply_selection(dlg.selected_ids())

    @_check_types.do
    def on_ai_plugin(self) -> None:
        """
        Pick which active AI plugin the application uses (remembered).
        """

        _concentric_layout_dialog.choose_ai_plugin(self.mainframe, change=True)

    @_check_types.do
    def on_concentric_decisions(self) -> None:
        """
        List what the concentric packer has learned from the user's answers.
        """

        _concentric_decisions_dialog.ConcentricDecisionsDialog(self.mainframe).exec()

    @_check_types.do
    def on_debug_settings(self) -> None:
        """
        Open the Debug Settings dialog.

        The settings are stored and the window updated when it is accepted.
        """

        dlg = _debug_settings.DebugSettingsDialog(self.mainframe)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            dlg.SetValues()
            self.mainframe.update()   # QWidget.update() ≈ wx.Refresh(False)
