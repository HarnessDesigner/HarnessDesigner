# © 2025-2026 Kevin G. Schlosser

"""
Dialog shown when the write thread could not write a batch of changes to the database.

Everything the dialog tells the user is in one read-only multi line text box, so it has scroll bars and its text can be
selected and copied into an issue report.
"""

from typing import TYPE_CHECKING

import traceback

from PySide6 import QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui

from . import dialog_base as _dialog_base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui


# What the user chose; the value :meth:`WriteFailureDialog.exec` returns.
CHOICE_RETRY = 1
CHOICE_RELOAD = 2
CHOICE_EXIT = 3

# How many parameter rows of a statement are written out in the text.
_SAMPLE_ROWS = 3


@_check_types.do
def describe_failure(number: int, error: BaseException, failed: list) -> str:
    """
    Write out what failed, for the dialog's text box.

    :param number: The number of the batch that failed.
    :type number: int

    :param error: The error the database or the write raised.
    :type error: BaseException

    :param failed: The batches that are being kept, as ``(batch number, batch)`` pairs; a batch is a list of ``(table, statements)``
                   pairs and the statements are ``(delete, insert, updates)``, each a ``(sql, rows)`` pair, or ``None``.
    :type failed: list

    :returns: The text.
    :rtype: str
    """

    lines = [
        'A batch of changes could not be written to the database.',
        '',
        'The changes are safe in the program (the program works from its own copy), but they are not in the database file, and',
        'nothing newer is written until you choose:',
        '',
        '  Try Again          Write the batches that failed again, then what was waiting behind them.',
        '  Reload Project     Throw away the changes that were not written and load the project from what the database holds.',
        '  Discard and Exit   Throw away the changes that were not written and close the application, so it can be restarted.',
        '',
        f'Error in batch {number}:',
        ''.join(traceback.format_exception(error)).rstrip(),
        '',
        f'Batches kept: {len(failed)}',
    ]

    for batch_number, batch in failed:
        lines.append('')
        lines.append(f'Batch {batch_number}:')

        for table, statements in batch:
            delete, insert, updates = statements
            parts = []

            if delete is not None:
                parts.append(('DELETE', delete))

            if insert is not None:
                parts.append(('INSERT', insert))

            for update in updates:
                parts.append(('UPDATE', update))

            for kind, (sql, rows) in parts:
                lines.append(f'  {table.table_name}: {kind} of {len(rows)} row(s)')
                lines.append(f'    {sql}')

                for row in list(rows)[:_SAMPLE_ROWS]:
                    lines.append(f'    {row!r}')

                if len(rows) > _SAMPLE_ROWS:
                    lines.append(f'    ... {len(rows) - _SAMPLE_ROWS} more row(s)')

    return '\n'.join(lines)


class WriteFailureDialog(_dialog_base.BaseDialog):
    """
    Tell the user that a batch of changes could not be written, and let them choose what happens next.

    The choices are the values ``CHOICE_RETRY``, ``CHOICE_RELOAD`` and ``CHOICE_EXIT``; :meth:`exec` returns the one clicked. There
    is no other way out: Escape is ignored and the dialog has no native close button.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame", number: int, error: BaseException, failed: list):
        """
        Build the dialog.

        :param parent: Main window the dialog is centred on.
        :type parent: :class:`~harness_designer.ui.MainFrame`

        :param number: The number of the batch that failed.
        :type number: int

        :param error: The error that was raised.
        :type error: BaseException

        :param failed: The batches that are being kept (see :func:`describe_failure`).
        :type failed: list
        """

        super().__init__(
            parent, 'Database Write Failed', size=(860, 560),
            button_ids=QtWidgets.QDialogButtonBox.StandardButton.NoButton)

        details = QtWidgets.QPlainTextEdit()
        details.setReadOnly(True)
        details.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        details.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont))
        details.setPlainText(describe_failure(number, error, failed))

        layout = QtWidgets.QVBoxLayout(self.panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(details, 1)

        role = QtWidgets.QDialogButtonBox.ButtonRole.ActionRole

        retry = self.button_box.addButton('Try Again', role)
        retry.setToolTip('Write the batches that failed again, then what was waiting behind them.')
        retry.clicked.connect(self._on_retry)

        reload = self.button_box.addButton('Reload Project', role)
        reload.setToolTip('Throw away the changes that were not written and load the project from the database.')
        reload.clicked.connect(self._on_reload)

        leave = self.button_box.addButton('Discard and Exit', role)
        leave.setToolTip('Throw away the changes that were not written and close the application.')
        leave.clicked.connect(self._on_exit)

    @_check_types.do
    def _on_retry(self) -> None:
        """
        Close the dialog with the retry choice.
        """

        self.done(CHOICE_RETRY)

    @_check_types.do
    def _on_reload(self) -> None:
        """
        Close the dialog with the reload choice.
        """

        self.done(CHOICE_RELOAD)

    @_check_types.do
    def _on_exit(self) -> None:
        """
        Close the dialog with the discard and exit choice.
        """

        self.done(CHOICE_EXIT)

    @_check_types.do
    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        """
        Ignore Escape, so the dialog can only be dismissed with one of its buttons.

        :param event: Key event.
        :type event: QtGui.QKeyEvent
        """

        if event.key() == QtCore.Qt.Key.Key_Escape:
            event.ignore()
            return

        super().keyPressEvent(event)
