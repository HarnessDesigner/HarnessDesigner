# © 2025-2026 Kevin G. Schlosser

"""The Claude page of Settings > Preferences > Plugins: a button for the existing Claude settings dialog."""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets

from .. import claude_ai as _claude
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .... import ui as _ui


class ClaudeSettingsPage(QtWidgets.QWidget):
    """
    The Claude page of the Preferences dialog.

    It has a button that opens
    :class:`~harness_designer.plugins.plugins.claude_ai.qt.key_dialog.ApiKeyDialog`
    (the key, the model, how hard Claude thinks, a Test button). The dialog
    saves what it edits itself (the key in the system credential store, the
    model and effort in ``claude_ai.settings``), so this page has nothing of its
    own to write.

    * mainframe: The main window, used as the dialog's parent.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None, mainframe: "_ui.MainFrame"):
        """
        Build the page.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param mainframe: The main window.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        super().__init__(parent)
        self.mainframe = mainframe

        text = QtWidgets.QLabel(
            'Claude uses <b>your own</b> Anthropic account. Your API key is kept in this computer\'s '
            'credential store, never in a project file, and what is sent to Claude leaves this computer '
            'and is billed to your key.', self)
        text.setWordWrap(True)

        button = QtWidgets.QPushButton('Claude settings...', self)
        button.clicked.connect(self._open_settings)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(text)
        layout.addWidget(button)
        layout.addStretch(1)

    @_check_types.do
    def apply(self) -> list[str]:
        """
        Report that applying the page changed nothing.

        :returns: An empty list, so no setting needs a restart.
        :rtype: list[str]
        """

        return []

    @_check_types.do
    def _open_settings(self) -> None:
        """
        Show the Claude settings dialog.
        """

        # Imported here: the dialog pulls in the application's dialog base, which is only needed once opened.
        from ..claude_ai.qt import key_dialog as _key_dialog

        dialog = _key_dialog.ApiKeyDialog(self.mainframe, _claude.ClaudeClient())
        dialog.exec()
