# © 2025-2026 Kevin G. Schlosser

"""Re-pack Concentric: the question the layer solver cannot answer for the user, and the action that asks it.

The solver (``harness_designer/concentric/pack.py``) returns every layout that no other beats. When there is more than
one, or when a wire that leaves early has to sit inside one that leaves later, the user decides here. The answer and the
user's reason are saved by ``handlers.concentric_handler.repack`` (the decision memory), and an earlier answer to a
similar question comes up as the preselected option.
"""

from typing import TYPE_CHECKING, Any

import threading
from PySide6 import QtCore
from PySide6 import QtWidgets

from . import dialog_base as _dialog_base
from ... import app as _app
from ... import check_types as _check_types
from ... import plugins as _plugins
from ...plugins import ai as _ai


if TYPE_CHECKING:
    from ... import ui as _ui
    from ...database.project_db import pjt_concentric as _pjt_concentric


class LayoutChoiceDialog(_dialog_base.BaseDialog):
    """A question with a list of options and an optional reason. :meth:`answer` is the chosen row and the reason."""

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame", title: str, text: str, options: list[str], default: int | None):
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
        """The chosen option's index and the reason the user gave (empty when none)."""
        return self.options.currentRow(), self.reason.text().strip()


@_check_types.do
def ask(parent: "_ui.MainFrame", title: str, text: str, options: list[str], default: int | None) -> tuple[int, str] | None:
    """Show the question; ``None`` when the user cancels. This is the ``asker`` of ``handlers.concentric_handler.repack``."""
    dialog = LayoutChoiceDialog(parent, title, text, options, default)

    if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
        return None

    return dialog.answer()


@_check_types.do
def repack_concentric(mainframe: "_ui.MainFrame", concentric: "_pjt_concentric.PJTConcentric") -> bool:
    """The "Re-pack Concentric..." action: lay the concentric out again with the layer rules and show the result.

    Says so in a message box when a wire has no outer diameter or there is nothing to lay out. The concentric section
    widget, when it is showing, is reloaded.

    :returns: ``True`` when a layout was written.
    """
    from ...handlers import concentric_handler as _concentric_handler  # NOQA -- avoid a cycle at import time

    def asker(title: str, text: str, options: list[str], default: int | None) -> tuple[int, str] | None:
        return ask(mainframe, title, text, options, default)

    try:
        done = _concentric_handler.repack(mainframe, concentric, asker)
    except ValueError as err:
        QtWidgets.QMessageBox.warning(mainframe, 'Re-pack Concentric', str(err))
        return False

    if not done:
        return False

    _refresh_section(concentric)
    return True


@_check_types.do
def _refresh_section(concentric: "_pjt_concentric.PJTConcentric") -> None:
    """Reload the concentric section widget when it is showing."""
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
_pending: list[dict[str, Any]] = []


@_check_types.do
def active_ai_plugins(mainframe: "_ui.MainFrame") -> list[tuple[str, str, Any]]:
    """Every active AI plugin: ``(plugin id, name, instance)``."""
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
    """The AI plugin to use: the saved choice when it is active, the only active one, else the user picks (and it is
    remembered). ``change`` always asks (Settings > AI Plugin...). ``None`` when there is none or the user cancels."""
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
def _call_in_gui(function: Any) -> Any:
    """Run ``function`` on the GUI thread and wait for what it returns (called from a Session's worker thread)."""
    done = threading.Event()
    box: dict[str, Any] = {}

    def run() -> None:
        try:
            box['result'] = function()
        except BaseException as error:  # NOQA -- handed back to the waiting thread
            box['error'] = error
        finally:
            done.set()

    _app.CallAfter(run)
    done.wait()

    if 'error' in box:
        raise box['error']

    return box.get('result')


@_check_types.do
def _ask_the_user(mainframe: "_ui.MainFrame", question: str, options: list[str]) -> tuple[str, str] | None:
    """What the AI's ``ask_user`` tool shows: the options with a reason, or a text box when it gave none."""
    if options:
        answer = ask(mainframe, 'The AI asks', question, options, None)
        return None if answer is None else (options[answer[0]], answer[1])

    text, ok = QtWidgets.QInputDialog.getText(mainframe, 'The AI asks', question)
    return (text.strip(), '') if ok and text.strip() else None


@_check_types.do
def repack_concentric_with_ai(mainframe: "_ui.MainFrame", concentric: "_pjt_concentric.PJTConcentric") -> None:
    """The "Re-pack Concentric with AI..." action: the AI recommends one of the layouts the rules allow, the user decides.

    With only one possible layout there is nothing to recommend and it is written at once. A failure of the AI (no
    key, no network, an unusable answer) is reported and the user chooses without it. Closing the progress box with
    Cancel stops the AI and changes nothing.
    """
    from ...handlers import concentric_handler as _concentric_handler  # NOQA -- avoid a cycle at import time
    from ...concentric import ai as _concentric_ai  # NOQA

    def asker(title: str, text: str, options: list[str], default: int | None) -> tuple[int, str] | None:
        return ask(mainframe, title, text, options, default)

    try:
        plan = _concentric_handler.plan_repack(mainframe, concentric)
    except ValueError as err:
        QtWidgets.QMessageBox.warning(mainframe, 'Re-pack Concentric', str(err))
        return

    if plan is None:
        return

    question = _concentric_handler.tradeoff_question(plan)

    if question is None:
        if _concentric_handler.complete_repack(mainframe, plan, asker):
            _refresh_section(concentric)

        return

    chosen = choose_ai_plugin(mainframe)

    if chosen is None:
        return

    _plugin_id, name, plugin = chosen
    progress = QtWidgets.QProgressDialog(f'Asking {name} to recommend a layout...', 'Cancel', 0, 0, mainframe)
    progress.setWindowTitle('Re-pack Concentric')
    progress.setWindowModality(QtCore.Qt.WindowModality.WindowModal)
    progress.setMinimumDuration(0)
    state: dict[str, Any] = {'finished': False, 'session': None}
    _pending.append(state)

    def finish(proposal: Any, error: Exception | None) -> None:
        if state['finished']:
            return

        state['finished'] = True
        progress.close()
        state['session'].close()

        if state in _pending:
            _pending.remove(state)

        if error is not None:
            QtWidgets.QMessageBox.warning(
                mainframe, 'Re-pack Concentric', f'{name} could not recommend a layout ({error}). Choose one yourself.')
            proposal = None

        if _concentric_handler.complete_repack(mainframe, plan, asker, proposal):
            _refresh_section(concentric)

    def on_done(proposal: Any, error: Exception | None) -> None:
        # the Session's worker thread: hand over to the GUI thread
        _app.CallAfter(finish, proposal, error)

    def on_cancel() -> None:
        if state['finished']:
            return

        state['finished'] = True
        state['session'].close()

        if state in _pending:
            _pending.remove(state)

    progress.canceled.connect(on_cancel)

    def ask_user(question_text: str, options: list[str]) -> tuple[str, str] | None:
        return _call_in_gui(lambda: _ask_the_user(mainframe, question_text, options))

    try:
        state['session'] = _concentric_ai.recommend(plugin, plan.elements, question, plan.store, ask_user, on_done)
    except Exception as err:  # NOQA -- a plugin that cannot even start a Session
        state['finished'] = True
        _pending.remove(state)
        QtWidgets.QMessageBox.warning(mainframe, 'Re-pack Concentric', f'{name} could not be started ({err}).')
        return

    progress.show()
