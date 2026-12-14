# © 2025-2026 Kevin G. Schlosser

"""Ask for the values a parts provider signs in with."""

from typing import Any

from PySide6 import QtWidgets

from .. import dialog_base as _dialog_base
from ...widgets import wrap_label as _wrap_label
from ....plugins import scraper as _scraper
from .... import check_types as _check_types


class CredentialsDialog(_dialog_base.BaseDialog):
    """
    Dialog asking for the values a parts provider signs in with.

    The fields come from the provider's ``Authenticator``.  Saved values are
    filled in and secret fields are masked.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, provider: _scraper.ScraperBase, saved: dict[str, str]):
        """
        Build one edit row per credential field of the provider.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param provider: Provider to sign in to.
        :type provider: :class:`~harness_designer.plugins.scraper.base.ScraperBase`

        :param saved: Stored values by field name.
        :type saved: dict[str, str]
        """

        super().__init__(parent, title='Sign In', size=(460, 280))

        layout = QtWidgets.QVBoxLayout(self.panel)
        layout.addWidget(_wrap_label.WrapLabel(
            f'{provider.name}: these are kept in your system\'s credential store. Leave every field empty to remove '
            'them.', self.panel))

        form = QtWidgets.QFormLayout()
        self._edits: dict[str, QtWidgets.QLineEdit] = {}

        for field in provider.authenticator.fields:
            edit = QtWidgets.QLineEdit(self.panel)
            edit.setText(saved.get(field.name, ''))

            if field.secret:
                edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)

            self._edits[field.name] = edit
            form.addRow(field.label, edit)

        layout.addLayout(form)
        layout.addStretch(1)

    @_check_types.do
    def GetValue(self, *_: tuple[Any]) -> dict[str, str]:
        """
        Return the typed values.

        :param _: Not used.
        :type _: tuple[typing.Any]

        :returns: Values by field name, or an empty dict when every field is
                  empty.
        :rtype: dict[str, str]
        """

        values = {name: edit.text() for name, edit in self._edits.items()}

        if not any(values.values()):
            return {}

        return values
