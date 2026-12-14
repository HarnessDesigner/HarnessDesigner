# © 2025-2026 Kevin G. Schlosser

"""Settings > Concentric Decisions: what the packer has learned from the user's answers (design 14.4).

Every question the user answered while a concentric was laid out is listed here, newest last, with the answer and the
reason. Nothing is hidden: the text the AI is shown is made from these rows. A decision that is wrong can be edited or
deleted, and "Forget everything" deletes them all. Only the decisions of the current user are shown.
"""

from typing import TYPE_CHECKING

import html
from PySide6 import QtCore
from PySide6 import QtWidgets

from . import dialog_base as _dialog_base
from ...concentric import decisions as _decisions
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui


_COLUMNS = ['When', 'Kind', 'Question', 'Answer', 'Source']
_SOURCE_TEXT = {
    _decisions.SOURCE_USER: 'You',
    _decisions.SOURCE_ACCEPTED_AI: 'You accepted the AI',
    _decisions.SOURCE_CORRECTED_AI: 'You corrected the AI',
}


class ConcentricDecisionsDialog(_dialog_base.BaseDialog):
    """
    The user's saved concentric decisions, with edit, delete and forget-everything.

    Public attributes:

    * tree: One row per decision.
    * details: Full text of the selected decision.
    * edit_button: Edits the selected decision's answer and reason.
    * delete_button: Deletes the selected decision.
    * forget_button: Deletes every saved decision.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame"):
        """
        Build the dialog and list the current user's decisions.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`
        """

        super().__init__(parent, 'Concentric Decisions', size=(980, 600),
                         button_ids=QtWidgets.QDialogButtonBox.StandardButton.Close)

        glb = parent.global_db
        self._store = _decisions.DecisionStore(glb.concentric_decisions_table, _decisions.current_user_id(glb.connector))

        self.tree = QtWidgets.QTreeWidget(self.panel)
        self.tree.setColumnCount(len(_COLUMNS))
        self.tree.setHeaderLabels(_COLUMNS)
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)

        self.details = QtWidgets.QTextBrowser(self.panel)

        self.edit_button = QtWidgets.QPushButton('Edit...', self.panel)
        self.delete_button = QtWidgets.QPushButton('Delete', self.panel)
        self.forget_button = QtWidgets.QPushButton('Forget everything', self.panel)

        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(self.edit_button)
        buttons.addWidget(self.delete_button)
        buttons.addStretch(1)
        buttons.addWidget(self.forget_button)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical, self.panel)
        splitter.addWidget(self.tree)
        splitter.addWidget(self.details)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

        layout = QtWidgets.QVBoxLayout(self.panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter, 1)
        layout.addLayout(buttons)

        self.tree.currentItemChanged.connect(self._on_item_changed)
        self.edit_button.clicked.connect(self._on_edit)
        self.delete_button.clicked.connect(self._on_delete)
        self.forget_button.clicked.connect(self._on_forget)

        self._reload()

    @_check_types.do
    def _reload(self) -> None:
        """
        Read the decisions again and fill the list.

        The last row is selected. With no decisions, an explanation is shown instead.
        """

        self.tree.clear()
        self._decisions = {}

        for decision in self._store.all():
            item = QtWidgets.QTreeWidgetItem(self.tree, [
                decision.created_at.replace('T', ' '), decision.kind, decision.question, decision.answer,
                _SOURCE_TEXT.get(decision.source, decision.source)])
            item.setData(0, QtCore.Qt.ItemDataRole.UserRole, decision.id)
            self._decisions[decision.id] = decision

        for column in range(len(_COLUMNS)):
            self.tree.resizeColumnToContents(column)

        if self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(self.tree.topLevelItemCount() - 1))
        else:
            self.details.setHtml('<p>Nothing has been learned yet. When the layer solver has to ask you something, '
                                 'your answer is saved here.</p>')
            self._enable(False)

    @_check_types.do
    def _enable(self, enabled: bool) -> None:
        """
        Enable or disable the buttons.

        "Forget everything" does not follow *enabled*; it is enabled whenever the list
        has rows.

        :param enabled: Whether Edit and Delete are enabled.
        :type enabled: bool
        """

        self.edit_button.setEnabled(enabled)
        self.delete_button.setEnabled(enabled)
        self.forget_button.setEnabled(self.tree.topLevelItemCount() > 0)

    @_check_types.do
    def _current(self) -> _decisions.Decision | None:
        """
        Get the decision of the selected row.

        :returns: The decision, or ``None`` when no row is selected.
        :rtype: :class:`~harness_designer.concentric.decisions.Decision` | None
        """

        item = self.tree.currentItem()

        if item is None:
            return None

        return self._decisions.get(item.data(0, QtCore.Qt.ItemDataRole.UserRole))

    @_check_types.do
    def _on_item_changed(self, *_) -> None:
        """
        Show the details of the newly selected decision.

        :param _: The current and previous items sent by the signal, not used.
        :type _: QtWidgets.QTreeWidgetItem
        """

        decision = self._current()
        self._enable(decision is not None)

        if decision is None:
            return

        def esc(text: str) -> str:
            """
            Escape text for the details view, keeping its line breaks.

            :param text: Plain text.
            :type text: str

            :returns: The HTML.
            :rtype: str
            """

            return html.escape(text).replace('\n', '<br>')

        options = ' | '.join(esc(o) for o in decision.options) or '(none)'
        self.details.setHtml(
            f'<p><b>Situation</b><br>{esc(decision.situation) or "(none)"}</p>'
            f'<p><b>Question</b><br>{esc(decision.question)}</p>'
            f'<p><b>Options offered</b><br>{options}</p>'
            f'<p><b>Answer</b><br>{esc(decision.answer)}</p>'
            f'<p><b>Reason</b><br>{esc(decision.reason) or "(none given)"}</p>'
            f'<p><b>Signature</b> (what similar situations are matched on)<br>{esc(str(decision.signature))}</p>')

    @_check_types.do
    def _on_edit(self) -> None:
        """
        Ask for a new answer and reason for the selected decision and save them.

        Cancelling either question changes nothing.
        """

        decision = self._current()

        if decision is None:
            return

        answer, ok = QtWidgets.QInputDialog.getText(self, 'Edit decision', 'Answer:', text=decision.answer)

        if not ok:
            return

        reason, ok = QtWidgets.QInputDialog.getText(self, 'Edit decision', 'Reason:', text=decision.reason)

        if not ok:
            return

        self._store.edit(decision.id, answer=answer.strip(), reason=reason.strip())
        self._reload()

    @_check_types.do
    def _on_delete(self) -> None:
        """
        Delete the selected decision.
        """

        decision = self._current()

        if decision is not None:
            self._store.delete(decision.id)
            self._reload()

    @_check_types.do
    def _on_forget(self) -> None:
        """
        Delete all of the saved decisions, after asking the user to confirm.
        """

        count = self.tree.topLevelItemCount()
        reply = QtWidgets.QMessageBox.question(
            self, 'Forget everything',
            f'Delete all {count} saved decision{"s" if count != 1 else ""}? This cannot be undone.')

        if reply == QtWidgets.QMessageBox.StandardButton.Yes:
            self._store.forget_everything()
            self._reload()
