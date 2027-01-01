# © 2025-2026 Kevin G. Schlosser

"""Re-pack Concentric: the question the layer solver cannot answer for the user, and the action that asks it.

The solver (``harness_designer/concentric/pack.py``) returns every layout that no other beats. When there is more than
one, or when a wire that leaves early has to sit inside one that leaves later, the user decides here. The answer and the
user's reason are saved by ``handlers.concentric_handler.repack`` (the decision memory), and an earlier answer to a
similar question comes up as the preselected option.
"""

from typing import TYPE_CHECKING, Any

from PySide6 import QtWidgets

from . import dialog_base as _dialog_base
from ... import check_types as _check_types
from ... import plugins as _plugins
from ...plugins import ai as _ai


if TYPE_CHECKING:
    from ... import ui as _ui
    from ...database.project_db import pjt_concentric as _pjt_concentric


class LayoutChoiceDialog(_dialog_base.BaseDialog):
    """
    A question with a list of options and an optional reason.

    :meth:`answer` gives the chosen row and the reason. Double clicking an option
    accepts the dialog.

    Public attributes:

    * text: Shows the question.
    * options: The list of options.
    * reason: Line edit for the reason.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame", title: str, text: str, options: list[str], default: int | None):
        """
        Build the question, the option list and the reason field.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`

        :param title: Dialog title.
        :type title: str

        :param text: The question.
        :type text: str

        :param options: The choices.
        :type options: list[str]

        :param default: Row to preselect, the first one when ``None``.
        :type default: int | None
        """

        super().__init__(parent, title, size=(760, 480))

        self.text = QtWidgets.QTextBrowser(self.panel)
        self.text.setPlainText(text)
        self.text.setMaximumHeight(150)

        self.options = QtWidgets.QListWidget(self.panel)
        self.options.addItems(options)
        self.options.setCurrentRow(default if default is not None else 0)

        self.reason = QtWidgets.QLineEdit(self.panel)
        self.reason.setPlaceholderText('Why? (optional: it is remembered and shown to the AI next time)')

        layout = QtWidgets.QVBoxLayout(self.panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.text)
        layout.addWidget(self.options, 1)
        layout.addWidget(self.reason)

        self.options.itemDoubleClicked.connect(lambda _item: self.accept())

    @_check_types.do
    def answer(self) -> tuple[int, str]:
        """
        Get what the user chose.

        :returns: The chosen option's index and the reason the user gave (empty when
                  none).
        :rtype: tuple[int, str]
        """

        return self.options.currentRow(), self.reason.text().strip()


@_check_types.do
def ask(parent: "_ui.MainFrame", title: str, text: str, options: list[str], default: int | None) -> tuple[int, str] | None:
    """
    Show a question with options.

    This is the ``asker`` of ``handlers.concentric_handler.repack``.

    :param parent: The main window.
    :type parent: :class:`~harness_designer.ui.MainFrame`

    :param title: Dialog title.
    :type title: str

    :param text: The question.
    :type text: str

    :param options: The choices.
    :type options: list[str]

    :param default: Row to preselect, the first one when ``None``.
    :type default: int | None

    :returns: The chosen index and the reason, or ``None`` when the user cancels.
    :rtype: tuple[int, str] | None
    """

    dialog = LayoutChoiceDialog(parent, title, text, options, default)

    if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
        return None

    return dialog.answer()


@_check_types.do
def repack_concentric(mainframe: "_ui.MainFrame", concentric: "_pjt_concentric.PJTConcentric") -> bool:
    """
    Run the "Re-pack Concentric..." action.

    The concentric is laid out again with the layer rules. A message box says so
    when a wire has no outer diameter or there is nothing to lay out. The
    concentric section widget, when it is showing, is reloaded.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.MainFrame`

    :param concentric: The concentric to lay out.
    :type concentric: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`

    :returns: ``True`` when a layout was written.
    :rtype: bool
    """

    from ...handlers import concentric_handler as _concentric_handler  # NOQA -- avoid a cycle at import time

    def asker(title: str, text: str, options: list[str], default: int | None) -> tuple[int, str] | None:
        """
        Put a question of the packer to the user with :func:`ask`.

        :param title: Dialog title.
        :type title: str

        :param text: The question.
        :type text: str

        :param options: The choices.
        :type options: list[str]

        :param default: Row to preselect.
        :type default: int | None

        :returns: The chosen index and the reason, or ``None`` when cancelled.
        :rtype: tuple[int, str] | None
        """

        return ask(mainframe, title, text, options, default)

    try:
        done = _concentric_handler.repack(mainframe, concentric, asker)
    except ValueError as err:
        QtWidgets.QMessageBox.warning(mainframe, 'Re-pack Concentric', str(err))
        return False

    if not done:
        return False

    refresh_section(concentric)
    return True


@_check_types.do
def refresh_section(concentric: "_pjt_concentric.PJTConcentric") -> None:
    """
    Reload the concentric section widget when it is showing.

    :param concentric: The concentric whose section is reloaded.
    :type concentric: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`
    """

    row = concentric.pegboard_section
    section = row.get_object() if row is not None else None

    if section is not None:
        section.objpegboard.reload()
        section.objpegboard.pegboard.Refresh()


# ---------------------------------------------------------------------------------------------------------------------
# With the AI

# which AI plugin the user wants, kept with the plugins' own settings under this pseudo plugin id
_APP_SETTINGS = 'application'
_AI_KEY = 'ai_plugin'

# the recommendations in flight: the Session's worker thread calls back into closures that must not be collected

@_check_types.do
def active_ai_plugins(mainframe: "_ui.MainFrame") -> list[tuple[str, str, Any]]:
    """
    List every active AI plugin.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.MainFrame`

    :returns: A ``(plugin id, name, instance)`` tuple per plugin, empty when there
              is no plugin host.
    :rtype: list[tuple[str, str, Any]]
    """

    host = getattr(mainframe, 'plugin_host', None)
    found = []

    if host is None:
        return found

    for container in host.manager.containers(active=True):
        for instance in container.instances:
            if isinstance(instance, _ai.AIBase):
                found.append((container.plugin_id, container.registration.name, instance))
                break

    return found


@_check_types.do
def choose_ai_plugin(mainframe: "_ui.MainFrame", change: bool = False) -> tuple[str, str, Any] | None:
    """
    Get the AI plugin to use.

    That is the saved choice when it is active, else the only active one, else the
    one the user picks, which is then remembered.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.MainFrame`

    :param change: Always ask the user (Settings > AI Plugin...).
    :type change: bool

    :returns: The ``(plugin id, name, instance)`` of the plugin, or ``None`` when
              there is none or the user cancels.
    :rtype: tuple[str, str, Any] | None
    """

    plugins = active_ai_plugins(mainframe)

    if not plugins:
        QtWidgets.QMessageBox.information(
            mainframe, 'AI',
            'No AI plugin is active. Turn one on in Settings > Plugins (the Gemini plugin has a free tier).')
        return None

    saved = _plugins.load_settings(_APP_SETTINGS).get(_AI_KEY)

    if not change:
        for entry in plugins:
            if entry[0] == saved:
                return entry

        if len(plugins) == 1:
            return plugins[0]

    names = [entry[1] for entry in plugins]
    current = next((i for i, entry in enumerate(plugins) if entry[0] == saved), 0)
    name, ok = QtWidgets.QInputDialog.getItem(mainframe, 'AI plugin', 'Use which AI?', names, current, False)

    if not ok:
        return None

    entry = plugins[names.index(name)]
    settings = _plugins.load_settings(_APP_SETTINGS)
    settings[_AI_KEY] = entry[0]
    _plugins.save_settings(_APP_SETTINGS, settings)
    return entry


@_check_types.do
def repack_concentric_with_ai(mainframe: "_ui.MainFrame", concentric: "_pjt_concentric.PJTConcentric") -> None:
    """
    Open the AI re-pack dialog for the section a cable belongs to.

    :param mainframe: The main window.
    :type mainframe:  :class:`~harness_designer.ui.mainframe.MainFrame`

    :param concentric: The cable to re-pack.
    :type concentric:  :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`
    """

    from . import concentric_repack_dialog as _repack_dialog  # NOQA -- it imports this module

    bundle = concentric.bundle

    if bundle is None:
        QtWidgets.QMessageBox.information(mainframe, 'Re-pack with AI', 'Only a bundled section can be re-packed.')
        return

    dialog = _repack_dialog.RepackDialog(mainframe, mainframe.project.ptables, [bundle])
    dialog.open()
    dialog.start()
