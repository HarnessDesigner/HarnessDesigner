# © 2025-2026 Kevin G. Schlosser

"""The Gemini page of Settings > Preferences > Plugins: the API key, the model, the pause between requests."""

from typing import TYPE_CHECKING

import threading

from google import genai
from PySide6 import QtWidgets

from . import errors as _errors
from . import keys as _keys
from . import settings as _settings
from .... import app as _app
from .... import check_types as _check_types
from .... import logger as _logger


if TYPE_CHECKING:
    from .... import ui as _ui


_KEYS_URL = 'https://aistudio.google.com/apikey'


class GeminiSettingsPage(QtWidgets.QWidget):
    """
    The Gemini page of the Preferences dialog.

    It edits the key (saved to the system credential store, never to Config),
    the model, the output limit and the pause between requests. Nothing is
    written before OK or Apply (:meth:`apply`), except that "Remove saved key"
    acts at once. "List models" asks Google which models the key can use, on its
    own thread; the list is not hard-coded because Google's changes.

    * mainframe: The main window.
    * key_edit: Masked entry for a new key.
    * show_key: Check box that unmasks the key.
    * key_status: Label saying whether a key is saved.
    * clear_button: Removes the saved key.
    * model_box: Editable model choice.
    * list_button: "List models".
    * models_status: Outcome of listing the models.
    * max_tokens: Longest answer, in tokens.
    * interval: Pause between requests, seconds.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None, mainframe: "_ui.MainFrame"):
        """
        Build the page from the saved settings and key state.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param mainframe: The main window.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        super().__init__(parent)
        self.mainframe = mainframe
        self._store = _keys.GeminiKeyStore()
        settings = _settings.load()

        intro = QtWidgets.QLabel(
            'Gemini uses <b>your own</b> Google AI account. Get a key at '
            f'<a href="{_KEYS_URL}">aistudio.google.com/apikey</a>. The key is kept in this computer\'s credential '
            'store, never in a project file. What is sent to Gemini leaves this computer. Check Google\'s terms '
            'for how the free tier uses what you send.', self)
        intro.setWordWrap(True)
        intro.setOpenExternalLinks(True)

        self.key_edit = QtWidgets.QLineEdit(self)
        self.key_edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.key_edit.setPlaceholderText('AIza...')
        self.show_key = QtWidgets.QCheckBox('Show', self)
        self.show_key.toggled.connect(self._toggle_visibility)
        self.key_status = QtWidgets.QLabel(self)
        self.clear_button = QtWidgets.QPushButton('Remove saved key', self)
        self.clear_button.clicked.connect(self._clear_key)

        key_row = QtWidgets.QHBoxLayout()
        key_row.addWidget(self.key_edit, 1)
        key_row.addWidget(self.show_key)

        self.model_box = QtWidgets.QComboBox(self)
        self.model_box.setEditable(True)
        self.model_box.setCurrentText(settings.model)
        self.list_button = QtWidgets.QPushButton('List models', self)
        self.list_button.setToolTip('Asks Google which models this key can use.')
        self.list_button.clicked.connect(self._list_models)
        self.models_status = QtWidgets.QLabel(self)
        self.models_status.setWordWrap(True)

        model_row = QtWidgets.QHBoxLayout()
        model_row.addWidget(self.model_box, 1)
        model_row.addWidget(self.list_button)

        self.max_tokens = QtWidgets.QSpinBox(self)
        self.max_tokens.setRange(1, 1_000_000)
        self.max_tokens.setValue(settings.max_output_tokens)

        self.interval = QtWidgets.QDoubleSpinBox(self)
        self.interval.setRange(0.0, 600.0)
        self.interval.setDecimals(1)
        self.interval.setSingleStep(0.5)
        self.interval.setSuffix(' s')
        self.interval.setValue(settings.min_interval_seconds)
        self.interval.setToolTip('At least this long between two requests. The free tier has requests-per-minute limits.')

        form = QtWidgets.QFormLayout()
        form.addRow('API key:', key_row)
        form.addRow('', self.key_status)
        form.addRow('', self.clear_button)
        form.addRow('Model:', model_row)
        form.addRow('', self.models_status)
        form.addRow('Longest answer (tokens):', self.max_tokens)
        form.addRow('Pause between requests:', self.interval)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addLayout(form)
        layout.addStretch(1)

        self._refresh_key_status()

    @_check_types.do
    def apply(self) -> list[str]:
        """
        Save the key, if one was typed, and the settings.

        A failure is logged and shown in a warning box rather than raised.

        :returns: An empty list: both apply to the next request, so no restart.
        :rtype: list[str]
        """

        typed = self.key_edit.text().strip()

        try:
            if typed:
                self._store.set_key(typed)
                self.key_edit.clear()
                self._refresh_key_status()

            _settings.save(_settings.GeminiSettings(
                model=self.model_box.currentText().strip(),
                max_output_tokens=self.max_tokens.value(),
                min_interval_seconds=self.interval.value()
            ))
        except (_errors.GeminiError, ValueError) as err:
            _logger.traceback(err, 'Saving the Gemini settings failed')
            QtWidgets.QMessageBox.warning(self.mainframe, 'Gemini settings', f'The settings were not saved:\n\n{err}')

        return []

    @_check_types.do
    def _refresh_key_status(self) -> None:
        """
        Show whether a key is saved and enable "Remove saved key" to match.
        """

        try:
            has_key = self._store.has_key()
        except _errors.GeminiError as err:
            self.key_status.setText(err.user_message)
            return

        if has_key:
            self.key_status.setText('A key is saved. Type a new one to replace it.')
        else:
            self.key_status.setText('No key saved yet.')

        self.clear_button.setEnabled(has_key)

    @_check_types.do
    def _toggle_visibility(self, visible: bool) -> None:
        """
        Show or mask the typed key.

        :param visible: ``True`` to show it.
        :type visible: bool
        """

        if visible:
            self.key_edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Normal)
        else:
            self.key_edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)

    @_check_types.do
    def _clear_key(self) -> None:
        """
        Remove the saved key, warning if the credential store fails.
        """

        try:
            self._store.clear_key()
        except _errors.GeminiError as err:
            QtWidgets.QMessageBox.warning(self.mainframe, 'Gemini settings', err.user_message)

        self._refresh_key_status()

    @_check_types.do
    def _list_models(self) -> None:
        """
        Start asking Google for the models the typed or saved key can use.

        The answer arrives in :meth:`_models_loaded`.
        """

        key = self.key_edit.text().strip()

        if not key:
            try:
                key = self._store.get_key()
            except _errors.GeminiError as err:
                self.models_status.setText(err.user_message)
                return

        if key is None:
            self.models_status.setText('Type a key first.')
            return

        self.list_button.setEnabled(False)
        self.models_status.setText('Asking Google...')
        threading.Thread(target=self._fetch_models, args=(key,), name='gemini-list-models', daemon=True).start()

    @_check_types.do
    def _fetch_models(self, key: str) -> None:
        """
        On a worker thread, fetch the models that support ``generateContent``.

        The result, or the problem, is handed to :meth:`_models_loaded` on the
        GUI thread.

        :param key: API key to ask with.
        :type key: str
        """

        try:
            client = genai.Client(api_key=key)
            names = [
                model.name.removeprefix('models/')
                for model in client.models.list()
                if 'generateContent' in (model.supported_actions or [])
            ]
        except Exception as err:
            _logger.traceback(err, 'Listing the Gemini models failed')
            _app.CallAfter(self._models_loaded, [], f'Google did not answer: {err}')
            return

        _app.CallAfter(self._models_loaded, names, '')

    @_check_types.do
    def _models_loaded(self, names: list[str], problem: str) -> None:
        """
        Fill the model box with the fetched models, or show what went wrong.

        The model typed in the box is kept. Nothing happens if the page was
        closed while Google was answering.

        :param names: Model ids; empty when there was a problem.
        :type names: list[str]

        :param problem: Description of the failure, or an empty string.
        :type problem: str
        """

        try:
            self.list_button.setEnabled(True)

            if problem:
                self.models_status.setText(problem)
                return

            current = self.model_box.currentText()
            self.model_box.clear()
            self.model_box.addItems(sorted(names))
            self.model_box.setCurrentText(current)
            self.models_status.setText(f'{len(names)} models can be used with this key.')
        except RuntimeError:
            # The page was closed while Google was answering: its widgets are gone, nothing to update.
            return
