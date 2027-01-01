# © 2025-2026 Kevin G. Schlosser

"""
Re-pack one bundle section or the whole harness with an AI, in one window that
shows what is sent and what comes back and takes the user's answers.

One section is worked on at a time, so the AI's request limit is not hit by
several sections at once.
"""

from typing import TYPE_CHECKING, Any
import html
import json
import threading

from PySide6 import QtCore
from PySide6 import QtWidgets

from . import concentric_layout_dialog as _layout_dialog
from .. import qt_guard as _guard
from ... import app as _app
from ...concentric import ai as _concentric_ai
from ...concentric import edit as _edit
from ...handlers import concentric_handler as _concentric_handler
from ...handlers import concentric_edit_handler as _edit_handler
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui
    from ...database import project_db as _project_db


__all__ = ['RepackDialog']


class RepackDialog(QtWidgets.QDialog):
    """
    The run of a re-pack: a log, and a panel for questions and choices.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame", ptables: "_project_db.PJTTables", bundles: list):
        """
        Build the dialog; :meth:`start` begins the run.

        :param mainframe: The main window.
        :type mainframe:  :class:`~harness_designer.ui.mainframe.MainFrame`

        :param ptables: The project tables.
        :type ptables:  :class:`~harness_designer.database.project_db.PJTTables`

        :param bundles: The bundles to re-pack, in order.
        :type bundles:  list[:class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`]
        """

        super().__init__(mainframe)

        self._mainframe = mainframe
        self._ptables = ptables
        self._queue = list(bundles)
        self._total = len(bundles)
        self._plugin = None
        self._session = None
        self._plan = None
        self._generation = 0
        self._text = ''
        self._usage = ''
        self._cancelled = False
        self._loop = None
        self._answer = None
        self.written = 0

        self.setWindowTitle('Re-pack with AI')
        self.resize(780, 720)

        self._log = QtWidgets.QTextBrowser(self)

        self._question = QtWidgets.QGroupBox('Your turn', self)
        self._question_text = QtWidgets.QLabel(self._question)
        self._question_text.setWordWrap(True)
        self._question_text.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self._options = QtWidgets.QListWidget(self._question)
        self._options.setWordWrap(True)
        self._options.setMaximumHeight(140)
        self._free = QtWidgets.QLineEdit(self._question)
        self._free.setPlaceholderText('Type your answer')
        self._reason = QtWidgets.QLineEdit(self._question)
        self._reason.setPlaceholderText('Why? (optional: it is remembered and shown to the AI next time)')
        self._accept = QtWidgets.QPushButton(self._question)
        self._accept.clicked.connect(self._on_answer)
        self._skip = QtWidgets.QPushButton(self._question)
        self._skip.clicked.connect(self._on_skip)

        answer_bar = QtWidgets.QHBoxLayout()
        answer_bar.addStretch(1)
        answer_bar.addWidget(self._skip)
        answer_bar.addWidget(self._accept)

        question_layout = QtWidgets.QVBoxLayout(self._question)
        question_layout.addWidget(self._question_text)
        question_layout.addWidget(self._options)
        question_layout.addWidget(self._free)
        question_layout.addWidget(self._reason)
        question_layout.addLayout(answer_bar)
        self._question.hide()

        self._stop_button = QtWidgets.QPushButton('Stop', self)
        self._stop_button.clicked.connect(self._on_stop)
        close = QtWidgets.QPushButton('Close', self)
        close.clicked.connect(self.reject)

        for button in (self._accept, self._skip, self._stop_button, close):
            button.setAutoDefault(False)

        bar = QtWidgets.QHBoxLayout()
        bar.addStretch(1)
        bar.addWidget(self._stop_button)
        bar.addWidget(close)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self._log, 1)
        layout.addWidget(self._question)
        layout.addLayout(bar)

    @_check_types.do
    def _say(self, text: str, color: str = '', bold: bool = False) -> None:
        """
        Add a paragraph to the log.

        :param text: Plain text; newlines are kept.
        :type text:  str

        :param color: Text colour, ``''`` for the normal one.
        :type color:  str

        :param bold: True for a heading.
        :type bold:  bool
        """

        body = html.escape(text).replace('\n', '<br>').replace('  ', '&nbsp; ')

        if bold:
            body = f'<b>{body}</b>'

        if color:
            body = f'<span style="color:{color}">{body}</span>'

        self._log.append(body)

    @_check_types.do
    def start(self) -> None:
        """
        Begin the run once the dialog is on screen.
        """

        QtCore.QTimer.singleShot(0, self._next)

    @_guard.guarded
    @_check_types.do
    def _next(self) -> None:
        """
        Work on the next section.
        """

        if self._cancelled:
            return

        if not self._queue:
            self._say(f'Finished: {self.written} of {_edit.counted(self._total, "section")} written.', bold=True)
            self._stop_button.setEnabled(False)
            return

        bundle = self._queue.pop(0)
        section = _edit_handler.load(bundle)
        self._say(f'{bundle.name}: {_edit.counted(len(section.wires), "wire")}', bold=True)

        if not section.wires:
            self._say('No wires run through this section.')
            self.start()
            return

        concentric = _edit_handler.prepare_repack(self._ptables, section)

        try:
            plan = _concentric_handler.plan_repack(self._mainframe, concentric)
        except ValueError as err:
            self._say(str(err), color='#e1463c')
            self.start()
            return

        if plan is None:
            self._say('Nothing to lay out here.')
            self.start()
            return

        self._plan = plan
        question = _concentric_handler.tradeoff_question(plan)

        if question is None:
            self._say('Only one layout fits the rules, so the AI is not needed.')
            self._complete(None)
            self.start()
            return

        if self._plugin is None:
            self._plugin = _layout_dialog.choose_ai_plugin(self._mainframe)

        if self._plugin is None:
            self._say('No AI was chosen.', color='#e1463c')
            self._on_stop()
            return

        _plugin_id, name, plugin = self._plugin
        diameters = plan.diameters
        self._say(f'Sending {name} the wire sizes and these candidate layouts:\n' + '\n'.join(
            f'{number}. {_concentric_ai.describe_layout(layout, diameters)}'
            for number, layout in enumerate(question.layouts, 1)))
        self._say(f'Waiting for {name}...')

        self._generation += 1
        self._text = ''
        self._usage = ''

        try:
            self._session = _concentric_ai.recommend(plugin, plan.elements, question, plan.store, self._ask_from_worker,
                                                     self._done_from_worker, self._event_from_worker)
        except Exception as err:  # NOQA -- a plugin that cannot even start a Session
            self._say(f'{name} could not be started: {err}', color='#e1463c')
            self._complete(None)
            self.start()

    @_check_types.do
    def _event_from_worker(self, kind: str, text: str) -> None:
        """
        Hand something the AI reported to the GUI thread.

        :param kind: ``'text'`` or ``'usage'``.
        :type kind:  str

        :param text: The text.
        :type text:  str
        """

        _app.CallAfter(self._on_event, self._generation, kind, text)

    @_guard.guarded
    @_check_types.do
    def _on_event(self, generation: int, kind: str, text: str) -> None:
        """
        Collect what the AI reported.

        :param generation: Which request it belongs to.
        :type generation:  int

        :param kind: ``'text'`` or ``'usage'``.
        :type kind:  str

        :param text: The text.
        :type text:  str
        """

        if generation != self._generation:
            return

        if kind == 'usage':
            self._usage = text
        else:
            self._text += text

    @_check_types.do
    def _ask_from_worker(self, question: str, options: list[str]) -> tuple[str, str] | None:
        """
        Put the AI's question to the user; blocks the AI's thread until answered.

        :param question: The question.
        :type question:  str

        :param options: Answers offered, empty for free text.
        :type options:  list[str]

        :returns: ``(answer, reason)``, or None when the user declines.
        :rtype: tuple[str, str] | None
        """

        done = threading.Event()
        box: list = []
        _app.CallAfter(self._on_ai_question, question, options, box, done)
        done.wait()

        if not box:
            return None

        return box[0]

    @_guard.guarded
    @_check_types.do
    def _on_ai_question(self, question: str, options: list, box: list, done: threading.Event) -> None:
        """
        Show the AI's question and hand the answer back.

        :param question: The question.
        :type question:  str

        :param options: Answers offered.
        :type options:  list

        :param box: Receives ``(answer, reason)``.
        :type box:  list

        :param done: Set when the waiting thread may go on.
        :type done:  :class:`threading.Event`
        """

        try:
            if self._cancelled:
                return

            self._say(f'The AI asks: {question}', color='#4696ff')
            answer = self._ask(question, options, 0, 'Answer', 'Let the AI decide')

            if answer is None:
                self._say('You left it to the AI.')
                return

            index, reason = answer
            text = index

            if options:
                text = options[index]

            said = f'You: {text}'

            if reason:
                said += f' ({reason})'

            self._say(said)
            box.append((text, reason))
        finally:
            done.set()

    @_check_types.do
    def _done_from_worker(self, proposal: Any, error: Exception | None) -> None:
        """
        Hand the AI's result to the GUI thread.

        :param proposal: The recommendation, or None.

        :param error: What went wrong, or None.
        :type error:  Exception | None
        """

        _app.CallAfter(self._on_done, self._generation, proposal, error)

    @_guard.guarded
    @_check_types.do
    def _on_done(self, generation: int, proposal: Any, error: Exception | None) -> None:
        """
        Show the recommendation and let the user decide.

        :param generation: Which request it belongs to.
        :type generation:  int

        :param proposal: The recommendation, or None.

        :param error: What went wrong, or None.
        :type error:  Exception | None
        """

        if generation != self._generation or self._cancelled:
            return

        self._session.close()
        self._session = None
        name = self._plugin[1]
        said = self._text.strip()

        try:
            json.loads(said)
        except ValueError:
            if said:
                self._say(f'{name}: {said}')

        if error is not None:
            self._say(f'{name} could not recommend a layout: {error}\nChoose one yourself, or stop.', color='#e1463c')
        else:
            self._say(f'{name} recommends layout {proposal.index + 1}: {proposal.explanation}', color='#3c9a4e')

        if self._usage:
            self._say(self._usage)

        self._complete(proposal)
        self.start()

    @_check_types.do
    def _complete(self, proposal: Any) -> None:
        """
        Let the user confirm the layout of the current section and write it.

        :param proposal: The recommendation, or None.
        """

        plan = self._plan

        if _concentric_handler.complete_repack(self._mainframe, plan, self._choose, proposal):
            self.written += 1
            _layout_dialog.refresh_section(plan.concentric)
            self._say('Layout written.')
        elif not self._cancelled:
            self._say('This section was left without a new layout.')

    @_check_types.do
    def _choose(self, title: str, text: str, options: list[str], default: int | None) -> tuple[int, str] | None:
        """
        Ask for one of the options, in the dialog's own panel.

        :param title: Short heading of the question.
        :type title:  str

        :param text: The question.
        :type text:  str

        :param options: The options.
        :type options:  list[str]

        :param default: Index preselected, or None.
        :type default:  int | None

        :returns: ``(index, reason)``, or None when the user leaves the section.
        :rtype: tuple[int, str] | None
        """

        answer = self._ask(f'{title}\n\n{text}', options, default or 0, 'Use this', 'Leave this section')

        if answer is not None:
            said = f'You chose: {options[answer[0]]}'

            if answer[1]:
                said += f' ({answer[1]})'

            self._say(said)

        return answer

    @_check_types.do
    def _ask(self, text: str, options: list, default: int, accept: str, skip: str) -> tuple | None:
        """
        Show the question panel and wait for a button, keeping the window live.

        :param text: The question.
        :type text:  str

        :param options: Options to pick from, empty for a typed answer.
        :type options:  list

        :param default: Option preselected.
        :type default:  int

        :param accept: Text of the button that answers.
        :type accept:  str

        :param skip: Text of the other button.
        :type skip:  str

        :returns: ``(option index or typed text, reason)``, or None.
        :rtype: tuple | None
        """

        if self._cancelled:
            return None

        self._question_text.setText(text)
        self._options.clear()
        self._options.addItems(options)
        self._options.setCurrentRow(default)
        self._options.setVisible(bool(options))
        self._free.clear()
        self._free.setVisible(not options)
        self._reason.clear()
        self._accept.setText(accept)
        self._skip.setText(skip)
        self._question.show()

        self._answer = None
        self._loop = QtCore.QEventLoop(self)
        self._loop.exec()
        self._loop = None
        self._question.hide()
        return self._answer

    @_guard.guarded
    @_check_types.do
    def _on_answer(self, _checked: bool = False) -> None:
        """
        Take the picked or typed answer.
        """

        if self._loop is None:
            return

        if self._options.count():
            value = self._options.currentRow()
        else:
            value = self._free.text().strip()

            if not value:
                return

        self._answer = (value, self._reason.text().strip())
        self._loop.quit()

    @_guard.guarded
    @_check_types.do
    def _on_skip(self, _checked: bool = False) -> None:
        """
        Answer with nothing.
        """

        if self._loop is not None:
            self._loop.quit()

    @_guard.guarded
    @_check_types.do
    def _on_stop(self, _checked: bool = False) -> None:
        """
        End the run; what is already written stays.
        """

        if self._cancelled:
            return

        self._cancelled = True
        self._queue = []

        if self._session is not None:
            self._session.close()
            self._session = None

        if self._loop is not None:
            self._answer = None
            self._loop.quit()

        self._say(f'Stopped. {self.written} of {self._total} sections written.', bold=True)
        self._stop_button.setEnabled(False)

    @_guard.guarded
    @_check_types.do
    def reject(self) -> None:
        """
        Close the dialog, ending a run that is still going.
        """

        if self._queue or self._session is not None or self._loop is not None:
            self._on_stop()

        self._cancelled = True
        super().reject()
