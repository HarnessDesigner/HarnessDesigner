# © 2025-2026 Kevin G. Schlosser

"""The Add Part dialog.

The fields of the part type sit above the manufacturer's web page. A part number
(or a product page address) is looked up with a parts provider plugin
(``plugins.scraper``): the part, then its documents and the parts related to it.
What is found is filled in, and the user completes the rest by hand or from the
page. Related parts can be added one after another. Without a provider the
fields are still there to fill in.

Every field's frame shows where its value stands (``field_values.State``).
Nothing is written to the database until "Add Part" is pressed.
"""

from typing import TYPE_CHECKING, Any
from collections.abc import Callable

from PySide6 import QtWidgets
from PySide6 import QtCore

from .. import dialog_base as _dialog_base
from ...widgets import wrap_label as _wrap_label
from . import part_types as _part_types
from . import field_values as _values
from . import field_widget as _field_widget
from . import store as _store
from . import browser as _browser
from . import associated as _associated
from . import worker as _worker
from . import credentials_dialog as _credentials_dialog
from ....plugins import scraper as _scraper
from .... import logger as _logger
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .... import ui as _ui


_COLUMNS = 2


class PartDownloadDialog(_dialog_base.BaseDialog):
    """
    The Add Part dialog.

    The fields of the chosen part type sit above the manufacturer's web page.  A
    part can be looked up with a parts provider plugin, completed by hand or
    from the page, and added to the database.  Related parts can be queued and
    added one after another.

    * mainframe: The main window.
    * added: ``(table, part number)`` of every part added while the dialog was
             open.

    Signals:

    * noticed: What a provider's session says while the user waits.  It is
               emitted from a worker thread.
    """

    #: what a provider's session says while the user waits (emitted from a worker thread)
    noticed = QtCore.Signal(str)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, mainframe: "_ui.MainFrame", table: str, part_number: str):
        """
        Build the dialog and, given a part number, start looking it up.

        Without a loaded provider the part number is only put into the field and
        the user is told to fill the fields in by hand.

        :param parent: Widget the dialog sits on.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param mainframe: The main window, source of the database connector and
                          the screen size.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param table: Catalog table of the part type selected at first.
        :type table: str

        :param part_number: Part number to start with, may be empty.
        :type part_number: str
        """

        screen = mainframe.screen().availableGeometry()
        size = (min(1400, screen.width() - 40), min(960, screen.height() - 40))

        super().__init__(parent, title='Add Part', size=size,
                         button_ids=QtWidgets.QDialogButtonBox.StandardButton.Close)

        self.mainframe = mainframe

        #: (table, part number) of every part added while the dialog was open
        self.added: list[tuple[str, str]] = []

        self._store = _store.Store(mainframe.db_connector)
        self._fields: dict[str, _field_widget.FieldWidget] = {}
        self._part_type = _part_types.PART_TYPES[table]
        self._providers = _scraper.active_providers()
        # the provider the part on screen was looked up with
        self._provider: _scraper.ScraperBase | None = None
        self._data: _scraper.PartData | None = None
        self._documents: list[_scraper.Document] = []
        self._associated: list[_scraper.AssociatedPart] = []
        self._queue: list[str] = []
        # counts the lookups: an answer to an older one is ignored
        self._lookup = 0
        # said in front of the next lookup's result
        self._note = ''
        # the user has typed into the fields and not added the part
        self._dirty = False

        self._build_ui()
        self._build_fields()
        self.noticed.connect(self.status.setText, QtCore.Qt.ConnectionType.QueuedConnection)

        if part_number:
            self.source_edit.setText(part_number)

            if self._providers:
                QtCore.QTimer.singleShot(0, self._on_look_up)

        if not self._providers:
            self.status.setText('No parts provider is loaded (Settings > Plugins). Fill the fields in by hand, or '
                                'paste the part\'s web address to read it from the page.')

            if part_number:
                self._fields['part_number'].set_text(part_number, _values.SOURCE_ENTERED)

    # ------------------------------------------------------------------ layout
    @_check_types.do
    def _button(self, text: str, slot: Callable) -> QtWidgets.QPushButton:
        """
        Create a push button on the panel that Enter does not trigger.

        :param text: Button caption.
        :type text: str

        :param slot: Connected to the button's ``clicked`` signal.
        :type slot: collections.abc.Callable

        :returns: The button.
        :rtype: :class:`~PySide6.QtWidgets.QPushButton`
        """

        button = QtWidgets.QPushButton(text, self.panel)
        button.setAutoDefault(False)
        button.clicked.connect(slot)
        return button

    @_check_types.do
    def _build_ui(self) -> None:
        """
        Lay out the source row, legend, status line, notebook and browser.
        """

        close_button = self.button_box.button(QtWidgets.QDialogButtonBox.StandardButton.Close)
        close_button.setAutoDefault(False)

        outer = QtWidgets.QVBoxLayout(self.panel)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel('Part number or page address:', self.panel))

        self.source_edit = QtWidgets.QLineEdit(self.panel)
        self.source_edit.returnPressed.connect(self._on_look_up)
        top.addWidget(self.source_edit, 1)
        top.addWidget(self._button('Look Up', self._on_look_up))

        top.addSpacing(15)
        provider_label = QtWidgets.QLabel('Provider:', self.panel)
        top.addWidget(provider_label)

        # the provider a bare part number is looked up with; an address picks its own
        self.provider_combo = QtWidgets.QComboBox(self.panel)

        for provider in self._providers:
            self.provider_combo.addItem(provider.name)

        self.provider_combo.activated.connect(self._update_sign_in)
        top.addWidget(self.provider_combo)

        if not self._providers:
            provider_label.setVisible(False)
            self.provider_combo.setVisible(False)

        self.sign_in_button = self._button('Sign In…', self._on_sign_in)
        top.addWidget(self.sign_in_button)
        self._update_sign_in()

        top.addSpacing(15)
        top.addWidget(QtWidgets.QLabel('Part type:', self.panel))

        self.type_combo = QtWidgets.QComboBox(self.panel)

        for table, part_type in _part_types.PART_TYPES.items():
            self.type_combo.addItem(part_type.label, table)

        self.type_combo.setCurrentIndex(self.type_combo.findData(self._part_type.table))
        self.type_combo.activated.connect(self._on_type_chosen)
        top.addWidget(self.type_combo)
        outer.addLayout(top)

        legend = QtWidgets.QHBoxLayout()

        for state in _values.State:
            label = QtWidgets.QLabel(_field_widget.STATE_TEXT[state], self.panel)
            label.setObjectName('partLegend')
            label.setStyleSheet(
                f'QLabel#partLegend {{ border: 2px solid {_field_widget.STATE_COLORS[state]}; '
                f'border-radius: 4px; padding: 1px 6px; }}')
            legend.addWidget(label)

        legend.addStretch(1)
        self.next_button = self._button('Next Waiting Part', self._on_next)
        self.next_button.setVisible(False)
        legend.addWidget(self.next_button)
        self.add_button = self._button('Add Part to Database', self._on_add)
        legend.addWidget(self.add_button)
        outer.addLayout(legend)

        self.status = _wrap_label.WrapLabel('', self.panel)
        outer.addWidget(self.status)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical, self.panel)

        self.notebook = QtWidgets.QTabWidget(splitter)
        self.associated_panel = _associated.AssociatedPanel(self)
        self.associated_panel.queueRequested.connect(self._on_queue)
        self.associated_panel.openRequested.connect(self._on_open_page)

        self.browser = _browser.PartBrowser(splitter, self._fill_field_menu)
        self.browser.message.connect(self.status.setText)

        splitter.addWidget(self.notebook)
        splitter.addWidget(self.browser)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([360, 480])
        splitter.setChildrenCollapsible(False)
        outer.addWidget(splitter, 1)

    @_check_types.do
    def _build_fields(self) -> None:
        """
        Make the tabs and fields of the current part type, all at their
        defaults.

        The "Associated Parts" tab is kept from one part type to the next.
        """

        self.notebook.blockSignals(True)

        # the associated parts list is kept from one part type to the next
        index = self.notebook.indexOf(self.associated_panel)

        if index >= 0:
            self.notebook.removeTab(index)

        while self.notebook.count():
            page = self.notebook.widget(0)
            self.notebook.removeTab(0)
            page.deleteLater()

        self._fields = {}
        grids: dict[str, QtWidgets.QGridLayout] = {}
        # the next free place of each tab's grid: [row, column]
        places: dict[str, list[int]] = {}

        for spec in self._part_type.fields:
            grid = grids.get(spec.tab)

            if grid is None:
                scroll = QtWidgets.QScrollArea(self.notebook)
                scroll.setWidgetResizable(True)
                page = QtWidgets.QWidget(scroll)
                holder = QtWidgets.QVBoxLayout(page)
                grid = QtWidgets.QGridLayout()
                holder.addLayout(grid)
                holder.addStretch(1)

                for column in range(_COLUMNS):
                    grid.setColumnStretch(column * 2 + 1, 1)

                scroll.setWidget(page)
                self.notebook.addTab(scroll, spec.tab)
                grids[spec.tab] = grid
                places[spec.tab] = [0, 0]

            if spec.kind == _part_types.CHOICE:
                choices = self._store.choices(spec)
            else:
                choices = []

            widget = _field_widget.FieldWidget(grid.parentWidget(), spec, choices)
            widget.edited.connect(self._on_field_edited)

            label = QtWidgets.QLabel(spec.label, widget.parentWidget())
            place = places[spec.tab]

            # links and lists are long, they take a whole row
            if spec.kind in (_part_types.URL, _part_types.TEXT_LIST) or spec.name == 'description':
                if place[1]:
                    place[0] += 1
                    place[1] = 0

                grid.addWidget(label, place[0], 0)
                grid.addWidget(widget, place[0], 1, 1, _COLUMNS * 2 - 1)
                place[0] += 1
            else:
                grid.addWidget(label, place[0], place[1] * 2)
                grid.addWidget(widget, place[0], place[1] * 2 + 1)
                place[1] += 1

                if place[1] == _COLUMNS:
                    place[0] += 1
                    place[1] = 0

            self._fields[spec.name] = widget

        self.notebook.addTab(self.associated_panel, 'Associated Parts')
        self.notebook.blockSignals(False)
        self._update_titles()

    @_check_types.do
    def _update_titles(self) -> None:
        """
        Put the number of fields needing attention into each tab title.

        A field tab counts its empty and unchecked fields, the associated parts
        tab counts the parts that are not in the database.
        """

        counts: dict[str, list[int]] = {}

        for widget in self._fields.values():
            count = counts.setdefault(widget.spec.tab, [0, 0])
            state = widget.state()

            if state is _values.State.MISSING:
                count[0] += 1
            elif state is _values.State.REVIEW:
                count[1] += 1

        for index in range(self.notebook.count()):
            if self.notebook.widget(index) is self.associated_panel:
                new = self.associated_panel.new_count()

                if new:
                    self.notebook.setTabText(index, f'Associated Parts ({new} new)')
                else:
                    self.notebook.setTabText(index, 'Associated Parts')

                continue

            tab = self.notebook.tabText(index).split(' (')[0]
            missing, review = counts.get(tab, (0, 0))
            notes = []

            if missing:
                notes.append(f'{missing} empty')

            if review:
                notes.append(f'{review} to check')

            if notes:
                self.notebook.setTabText(index, f'{tab} ({", ".join(notes)})')
            else:
                self.notebook.setTabText(index, tab)

    @_check_types.do
    def _on_field_edited(self, *_: tuple[Any]) -> None:
        """
        Remember that the user has unsaved input and update the tab titles.

        :param _: Signal arguments, not used.
        :type _: tuple[typing.Any]
        """

        self._dirty = True
        self._update_titles()

    # ------------------------------------------------------------------ looking up
    @_check_types.do
    def _confirm(self, question: str) -> bool:
        """
        Ask a yes or no question.

        :param question: Question to show.
        :type question: str

        :returns: ``True`` if the user answered yes.
        :rtype: bool
        """

        answer = QtWidgets.QMessageBox.question(self, 'Add Part', question)
        return answer == QtWidgets.QMessageBox.StandardButton.Yes

    @_check_types.do
    def _on_look_up(self, *_: tuple[Any]) -> None:
        """
        Look up what is in the part number or page address box.

        An address is opened in the browser and looked up with the provider that
        handles it, when it is a product page.  A bare part number is looked up
        with the chosen provider.  Without a suitable provider the fields are
        cleared for entry by hand.  The user is asked first if there is unsaved
        input.

        :param _: Signal arguments, not used.
        :type _: tuple[typing.Any]
        """

        text = self.source_edit.text().strip()

        if not text:
            return

        if self._dirty and not self._confirm('Discard what you entered and look up another part?'):
            return

        if '://' in text or text.lower().startswith('www.'):
            if '://' not in text:
                text = 'https://' + text

            self.browser.load(text)
            provider = next((p for p in self._providers if p.handles_url(text)), None)

            if provider is None:
                self._start_blank('')
                self.status.setText('There is no parts provider for this site. Fill the fields in by hand; select text '
                                    'on the page and right-click it to put it in a field.')
                return

            part_number = provider.part_number_from_url(text)

            if part_number is None:
                self.status.setText(f'This is a {provider.name} page, but not a product page. Open the product page '
                                    'and look it up again, or type the part number.')
                return

            self.provider_combo.setCurrentIndex(self._providers.index(provider))
            self._update_sign_in()
            self._start_lookup(part_number, provider, False)
            return

        provider = self._chosen_provider()

        if provider is None:
            self._start_blank(text)
            self.status.setText('No parts provider is loaded (Settings > Plugins). Fill the fields in by hand.')
            return

        self._start_lookup(text, provider, True)

    @_check_types.do
    def _chosen_provider(self) -> _scraper.ScraperBase | None:
        """
        Return the provider selected in the combo box.

        :returns: The provider, or ``None`` when there is none.
        :rtype: :class:`~harness_designer.plugins.scraper.base.ScraperBase` | None
        """

        index = self.provider_combo.currentIndex()

        if index < 0 or index >= len(self._providers):
            return None

        return self._providers[index]

    # ------------------------------------------------------------------ signing in
    @_check_types.do
    def _update_sign_in(self, *_: tuple[Any]) -> None:
        """
        Show "Sign In…" only for a provider that has an authenticator.

        :param _: Signal arguments, not used.
        :type _: tuple[typing.Any]
        """

        provider = self._chosen_provider()
        self.sign_in_button.setVisible(provider is not None and provider.authenticator is not None)

    @_check_types.do
    def _on_sign_in(self, *_: tuple[Any]) -> None:
        """
        Ask for the provider's credentials and sign in on a worker thread.

        Leaving every field empty removes the saved credentials.

        :param _: Signal arguments, not used.
        :type _: tuple[typing.Any]
        """

        provider = self._chosen_provider()

        try:
            saved = provider.credentials()
        except _scraper.ScraperError as err:
            self.status.setText(str(err))
            saved = {}

        dlg = _credentials_dialog.CredentialsDialog(self, provider, saved)

        try:
            if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
                return

            values = dlg.GetValue()
        finally:
            dlg.deleteLater()

        try:
            if not values:
                provider.forget_credentials()
                self.status.setText(f'The saved {provider.name} credentials were removed.')
                return

            provider.set_credentials(values)
        except _scraper.ScraperError as err:
            self.status.setText(str(err))
            return

        self.status.setText(f'Signing in to {provider.name}…')
        task = _worker.Task((provider.name,), provider.sign_in)
        task.done.connect(self._on_signed_in, QtCore.Qt.ConnectionType.QueuedConnection)
        task.failed.connect(self._on_sign_in_failed, QtCore.Qt.ConnectionType.QueuedConnection)
        task.begin()

    @_check_types.do
    def _on_signed_in(self, token: tuple, _: bool) -> None:
        """
        Report a successful sign in.

        :param token: ``(provider name,)``.
        :type token: tuple

        :param _: Result of the sign in call, not used.
        :type _: bool
        """

        self.status.setText(f'Signed in to {token[0]}.')

    @_check_types.do
    def _on_sign_in_failed(self, token: tuple, message: str) -> None:
        """
        Report why signing in failed.

        :param token: ``(provider name,)``.
        :type token: tuple

        :param message: Reason to show.
        :type message: str
        """

        self.status.setText(f'{token[0]}: {message}')

    @_check_types.do
    def _start_blank(self, part_number: str) -> None:
        """
        Empty the fields for a new part.

        The lookup counter goes up, so that answers to an earlier lookup are
        ignored.

        :param part_number: Part number to put into the field, may be empty.
        :type part_number: str
        """

        self._lookup += 1
        self._data = None
        self._provider = None
        self._documents = []
        self._associated = []
        self._build_fields()
        self._dirty = False
        self.add_button.setEnabled(True)

        if part_number:
            self._fields['part_number'].set_text(part_number, _values.SOURCE_ENTERED)
            self._update_titles()

    @_check_types.do
    def _start_lookup(self, part_number: str, provider: _scraper.ScraperBase, show_page: bool) -> None:
        """
        Clear the dialog and look a part number up on a worker thread.

        :param part_number: Part number to look up.
        :type part_number: str

        :param provider: Provider to ask.
        :type provider: :class:`~harness_designer.plugins.scraper.base.ScraperBase`

        :param show_page: ``True`` to also open the part's page in the browser.
        :type show_page: bool
        """

        self._start_blank(part_number)
        self._provider = provider
        self.source_edit.setText(part_number)
        self.status.setText(f'Asking {provider.name} about {part_number}…')
        provider.session.on_notice = self.noticed.emit

        url = provider.page_url(part_number)

        if show_page and url:
            self.browser.load(url)

        self._run((self._lookup, part_number), self._on_looked_up, self._on_lookup_failed, provider.lookup,
                  part_number)

    @_check_types.do
    def _run(self, token: tuple, done: Callable, failed: Callable, func: Callable, *args: tuple[Any]) -> None:
        """
        Call a function on a worker thread and get the answer back here.

        :param token: Passed back with the answer so it can be matched to the
                      request.
        :type token: tuple

        :param done: Called as ``done(token, result)``.
        :type done: collections.abc.Callable

        :param failed: Called as ``failed(token, message)``.
        :type failed: collections.abc.Callable

        :param func: Function to run on the thread.
        :type func: collections.abc.Callable

        :param args: Arguments for ``func``.
        :type args: tuple[typing.Any]
        """

        task = _worker.Task(token, func, *args)
        task.done.connect(done, QtCore.Qt.ConnectionType.QueuedConnection)
        task.failed.connect(failed, QtCore.Qt.ConnectionType.QueuedConnection)
        task.begin()

    @_check_types.do
    def _find_documents(self, part_number: str) -> None:
        """
        List the part's documents, if the provider has document sources.

        :param part_number: Part whose documents are wanted.
        :type part_number: str
        """

        if self._provider.document_sources:
            self._run((self._lookup, part_number), self._on_documents, self._on_documents_failed,
                      self._provider.documents, part_number)

    @_check_types.do
    def _on_lookup_failed(self, token: tuple, message: str) -> None:
        """
        Report a failed lookup, unless a newer one has been started.

        :param token: ``(lookup number, part number)``.
        :type token: tuple

        :param message: Reason to show.
        :type message: str
        """

        if token[0] != self._lookup:
            return

        self.status.setText(f'{message} The fields can still be filled in by hand.')

    @_check_types.do
    def _on_looked_up(self, token: tuple, data: _scraper.PartData | None) -> None:
        """
        Fill the fields from a lookup answer.

        Switches to the part type of the answer, tells the user what has to be
        checked and whether the part is already in the database, then asks for
        the documents and the associated parts.  A part that was not found is
        still searched for documents.

        :param token: ``(lookup number, part number)``.
        :type token: tuple

        :param data: The found part, or ``None`` if the provider has no such
                     part.
        :type data: :class:`~harness_designer.plugins.scraper.data.PartData` | None
        """

        lookup, part_number = token

        if lookup != self._lookup:
            return

        if data is None:
            self.associated_panel.set_status(part_number, _associated.STATUS_NOT_FOUND)
            self.status.setText(f'{self._provider.name} has no part {part_number}. Check the number, or fill the '
                                'fields in by hand.')
            # a part the search does not have may still have documents
            self._find_documents(part_number)
            return

        self._data = data

        if data.table is not None:
            self._part_type = _part_types.PART_TYPES[data.table]
            self.type_combo.setCurrentIndex(self.type_combo.findData(data.table))
            self._build_fields()

        notes = self._apply_reading()

        if data.table is None:
            notes.insert(0, f'The part type could not be told: check that it is a {self._part_type.label}.')
        elif data.table_guessed:
            notes.insert(0, f'The part type ({self._part_type.label}) was guessed from the description: check it.')

        table = self._store.existing([data.part_number]).get(data.part_number)

        if table is not None:
            notes.insert(0, f'{data.part_number} is already in the database as a '
                            f'{_part_types.PART_TYPES[table].label}.')

        self.status.setText(' '.join([self._note, f'Found {data.part_number}.'] + notes).strip())
        self._note = ''

        self._find_documents(data.part_number)
        self._run((self._lookup, data.part_number), self._on_associated, self._on_associated_failed,
                  self._provider.associated, data)

    @_check_types.do
    def _on_documents_failed(self, token: tuple, message: str) -> None:
        """
        Add to the status line that the documents could not be listed.

        :param token: ``(lookup number, part number)``.
        :type token: tuple

        :param message: Reason to show.
        :type message: str
        """

        if token[0] != self._lookup:
            return

        self.status.setText(f'{self.status.text()} The documents could not be listed: {message}')

    @_check_types.do
    def _on_documents(self, token: tuple, documents: list) -> None:
        """
        Keep the documents of the current lookup and fill fields from them.

        :param token: ``(lookup number, part number)``.
        :type token: tuple

        :param documents: The provider's documents for the part.
        :type documents: list[:class:`~harness_designer.plugins.scraper.data.Document`]
        """

        if token[0] != self._lookup:
            return

        self._documents = documents
        filled = self._apply_documents(token[1])

        if filled:
            self.status.setText(f'{self.status.text()} From the documents: {", ".join(filled)}.')

        self._update_titles()

    @_check_types.do
    def _apply_documents(self, part_number: str) -> list[str]:
        """
        Fill the fields still at their default from the documents.

        :param part_number: Part number the documents belong to.
        :type part_number: str

        :returns: Labels of the fields that were filled.
        :rtype: list[str]
        """

        reading = self._provider.read_documents(self._documents, part_number, self._part_type.table)
        filled = []

        for name, value in reading.values.items():
            widget = self._fields.get(name)

            if widget is None or widget.source != _values.SOURCE_DEFAULT:
                continue

            if name in reading.review:
                source = _values.SOURCE_REVIEW
            else:
                source = _values.SOURCE_ENTERED

            if widget.set_text(_values.format_value(widget.spec, value), source):
                filled.append(widget.spec.label)

        return filled

    @_check_types.do
    def _apply_reading(self) -> list[str]:
        """
        Fill the fields from the looked up data.

        Values the provider marks for review are shown as needing a check.

        :returns: What the user should be told, including values that were left
                  out because they are not among a field's choices.
        :rtype: list[str]
        """

        reading = self._provider.read(self._data, self._part_type.table)
        notes = list(reading.notes)

        for name, value in reading.values.items():
            widget = self._fields.get(name)

            if widget is None:
                continue

            if name in reading.review:
                source = _values.SOURCE_REVIEW
            else:
                source = _values.SOURCE_ENTERED

            text = _values.format_value(widget.spec, value)

            if widget.spec.kind == _part_types.TEMPERATURE:
                text = str(int(value))

            if not widget.set_text(text, source):
                notes.append(f'{widget.spec.label} "{text}" is not in the database list, so it was left out.')

        self._apply_compatible()
        self._update_titles()
        return notes

    @_check_types.do
    def _on_associated_failed(self, token: tuple, message: str) -> None:
        """
        Add to the status line that the associated parts could not be listed.

        :param token: ``(lookup number, part number)``.
        :type token: tuple

        :param message: Reason to show.
        :type message: str
        """

        if token[0] != self._lookup:
            return

        self.status.setText(f'{self.status.text()} The associated parts could not be listed: {message}')

    @_check_types.do
    def _on_associated(self, token: tuple, parts: list) -> None:
        """
        List the associated parts and fill the compatible parts fields.

        A related part without a table has one guessed from its description.

        :param token: ``(lookup number, part number)``.
        :type token: tuple

        :param parts: Related parts from the provider.
        :type parts: list[:class:`~harness_designer.plugins.scraper.data.AssociatedPart`]
        """

        lookup, part_number = token

        if lookup != self._lookup:
            return

        self._associated = parts
        existing = self._store.existing([part.part_number for part in parts])

        # a related part with no category may still be placed by its description
        for part in parts:
            if part.table is None and part.description:
                part.table = _scraper.guess_table(part.description)

        self.associated_panel.merge(parts, part_number, existing)

        for number in self._queue:
            self.associated_panel.set_status(number, _associated.STATUS_QUEUED)

        self._apply_compatible()
        self._update_titles()

    @_check_types.do
    def _apply_compatible(self) -> None:
        """
        Put the associated parts into the untouched compatible parts fields.

        A housing's compatible housings are the ones it mates with.  For every
        other combination mating parts are left out.
        """

        wanted = _part_types.COMPATIBLE.get(self._part_type.table, {})
        found: dict[str, list[str]] = {}

        for part in self._associated:
            name = wanted.get(part.table or '')

            if name is None:
                continue

            mating = 'mating' in part.relation.lower()

            # a housing's compatible housings are the ones it mates with; every other kind is not a mating part
            if mating is not (self._part_type.table == 'housings' and part.table == 'housings'):
                continue

            found.setdefault(name, []).append(part.part_number)

        for name, numbers in found.items():
            widget = self._fields[name]

            if widget.source == _values.SOURCE_DEFAULT:
                widget.set_text(', '.join(sorted(numbers)), _values.SOURCE_ENTERED)

    @_check_types.do
    def _on_type_chosen(self, *_: tuple[Any]) -> None:
        """
        Rebuild the fields for the part type picked in the combo box.

        The looked up data and documents are applied again. Values that are not
        at their default are carried over to fields the new type has: the user's
        own values replace what was looked up, the others only fill fields still
        at their default.

        :param _: Signal arguments, not used.
        :type _: tuple[typing.Any]
        """

        table = self.type_combo.currentData()

        if table == self._part_type.table:
            return

        # what the user typed carries over to the fields the new type also has
        typed = {name: (widget.text(), widget.source, widget.by_hand) for name, widget in self._fields.items()
                 if widget.source != _values.SOURCE_DEFAULT}

        self._part_type = _part_types.PART_TYPES[table]
        self._build_fields()

        if self._data is not None:
            self._apply_reading()

        if self._documents:
            self._apply_documents(self.source_edit.text().strip())

        for name, (text, source, by_hand) in typed.items():
            widget = self._fields.get(name)

            if widget is not None and (by_hand or widget.source == _values.SOURCE_DEFAULT):
                widget.carry_over(text, source, by_hand)

        self._update_titles()

    # ------------------------------------------------------------------ from the page
    @_check_types.do
    def _fill_field_menu(self, menu: QtWidgets.QMenu, selection: str, link: str) -> None:
        """
        Add every field that the selected text or link can go into to a menu.

        :param menu: Menu being built.
        :type menu: :class:`~PySide6.QtWidgets.QMenu`

        :param selection: Selected or copied text.
        :type selection: str

        :param link: Address of the clicked link, may be empty.
        :type link: str
        """

        choices = {name: widget.choices for name, widget in self._fields.items()}
        options = _values.options_for(selection, link, self._part_type.fields, choices)

        if not options:
            action = menu.addAction('Select text or a link to put it in a field')
            action.setEnabled(False)
            return

        groups = [group for group in _values.GROUPS if any(option.group == group for option in options)]

        for group in groups:
            members = [option for option in options if option.group == group]

            if group == _values.GROUP_TEXT and len(groups) > 1:
                target = menu.addMenu(group)
            else:
                menu.addSection(group)
                target = menu

            for option in members:
                action = target.addAction(option.label)
                action.triggered.connect(lambda _checked=False, o=option: self._use_option(o))

    @_check_types.do
    def _use_option(self, option: _values.Option) -> None:
        """
        Put the text of a chosen menu option into its field or fields.

        An appending option adds to a list the user or a lookup already filled;
        a text list does not get the same entry twice.  The tab of the field is
        brought to the front.

        :param option: Option picked from the menu.
        :type option: :class:`~harness_designer.ui.dialogs.part_download.field_values.Option`
        """

        for assignment in option.assignments:
            widget = self._fields.get(assignment.field)

            if widget is None:
                continue

            text = assignment.text

            if assignment.append and widget.text().strip() and widget.source != _values.SOURCE_DEFAULT:
                items = [item.strip() for item in widget.text().split(',') if item.strip()]

                # compatible part numbers are listed once; numbers (sizes, counts) may repeat
                if widget.spec.kind == _part_types.TEXT_LIST and text in items:
                    continue

                text = ', '.join(items + [text])

            widget.set_text(text, _values.SOURCE_ENTERED)
            self.notebook.setCurrentWidget(self._tab_of(widget.spec.tab))

        self._dirty = True
        self._update_titles()

    @_check_types.do
    def _tab_of(self, tab: str) -> QtWidgets.QWidget:
        """
        Return the notebook page with a given tab name.

        :param tab: Tab name without the counts in parentheses.
        :type tab: str

        :returns: The page, or the current page if there is no such tab.
        :rtype: :class:`~PySide6.QtWidgets.QWidget`
        """

        for index in range(self.notebook.count()):
            if self.notebook.tabText(index).split(' (')[0] == tab:
                return self.notebook.widget(index)

        return self.notebook.currentWidget()

    # ------------------------------------------------------------------ adding
    @_check_types.do
    def _on_add(self, *_: tuple[Any]) -> None:
        """
        Check the fields and write the part to the database.

        Invalid and missing required values block adding, as do cables and part
        numbers that are already in the database.  Unchecked and empty fields
        have to be confirmed.  Untouched fields are left to the database's own
        defaults.  When parts are waiting, the next one is opened afterwards.

        :param _: Signal arguments, not used.
        :type _: tuple[typing.Any]
        """

        values: dict[str, Any] = {}
        problems = []
        missing = []
        review = []

        for name, widget in self._fields.items():
            try:
                value = widget.value()
            except ValueError as err:
                problems.append(str(err))
                continue

            state = widget.state()

            if value is None:
                if widget.spec.required:
                    problems.append(f'{widget.spec.label} is required.')
                elif state is _values.State.MISSING:
                    missing.append(widget.spec.label)

                continue

            if state is _values.State.REVIEW:
                review.append(widget.spec.label)

            # an untouched field is left to the database's own default
            if widget.source == _values.SOURCE_DEFAULT:
                continue

            # the add functions take a temperature as text
            if widget.spec.kind == _part_types.TEMPERATURE:
                values[name] = str(value)
            else:
                values[name] = value

        if problems:
            QtWidgets.QMessageBox.warning(self, 'Add Part', '\n'.join(problems))
            return

        if self._part_type.table == 'wires' and (values.get('num_conductors', 1) > 1 or values.get('shielded')):
            QtWidgets.QMessageBox.warning(
                self, 'Add Part', 'A cable (shielded, or more than one conductor) cannot be added here yet: each of '
                                  'its conductors needs its own entry.')
            return

        part_number = values['part_number']
        table = self._store.existing([part_number]).get(part_number)

        if table is not None:
            QtWidgets.QMessageBox.warning(
                self, 'Add Part', f'{part_number} is already in the database as a '
                                  f'{_part_types.PART_TYPES[table].label}.')
            return

        questions = []

        if review:
            questions.append(f'Not checked yet (taken from the description): {", ".join(review)}.')

        if missing:
            questions.append(f'Still empty: {", ".join(missing)}.')

        if questions and not self._confirm('\n\n'.join(questions + ['Add the part anyway?'])):
            return

        try:
            self._store.add(self._part_type, values)
        except Exception as err:  # NOQA -- a failed insert must not take the application down
            _logger.traceback(err, f'adding part "{part_number}" failed')
            QtWidgets.QMessageBox.critical(self, 'Add Part', f'{part_number} was not added.\n\n{err}')
            return

        self.added.append((self._part_type.table, part_number))
        self.associated_panel.set_status(part_number, _associated.STATUS_ADDED)
        self._dirty = False
        self.add_button.setEnabled(False)
        self._update_titles()

        if self._queue:
            self._note = f'{part_number} was added.'
            self._open_next()
        else:
            self.status.setText(f'{part_number} was added to the database.')

    # ------------------------------------------------------------------ associated parts
    @_check_types.do
    def _on_queue(self, numbers: list) -> None:
        """
        Queue associated parts to be added.

        The first of them is opened right away if the part on screen has already
        been added.

        :param numbers: Part numbers to queue.
        :type numbers: list[str]
        """

        for number in numbers:
            if number not in self._queue:
                self._queue.append(number)
                self.associated_panel.set_status(number, _associated.STATUS_QUEUED)

        self._update_titles()

        # the part on screen is finished: go on to the first of them
        if not self.add_button.isEnabled() and self._queue:
            self._open_next()
        else:
            self.next_button.setVisible(bool(self._queue))
            self.status.setText(f'{len(self._queue)} part(s) waiting. The next one opens when this part is added, or '
                                'press "Next Waiting Part" to leave this one.')

    @_check_types.do
    def _open_next(self) -> None:
        """
        Look up the next waiting part.

        Does nothing when there is no provider.
        """

        provider = self._provider or self._chosen_provider()

        if provider is None:
            return

        number = self._queue.pop(0)
        self.next_button.setVisible(bool(self._queue))
        self._start_lookup(number, provider, True)

    @_check_types.do
    def _on_next(self, *_: tuple[Any]) -> None:
        """
        Leave the current part and open the next waiting one.

        The user is asked first if there is unsaved input.

        :param _: Signal arguments, not used.
        :type _: tuple[typing.Any]
        """

        if not self._queue:
            return

        if self._dirty and not self._confirm('Discard what you entered and go to the next part?'):
            return

        self._open_next()

    @_check_types.do
    def _on_open_page(self, part_number: str) -> None:
        """
        Show a part's page in the browser.

        :param part_number: Part whose page is wanted.
        :type part_number: str
        """

        provider = self._provider or self._chosen_provider()

        if provider is None:
            return

        url = provider.page_url(part_number)

        if url:
            self.browser.load(url)

    # ------------------------------------------------------------------ closing
    @_check_types.do
    def reject(self) -> None:
        """
        Close the dialog, asking first if work would be lost.

        Running requests are interrupted and the browser's temporary files
        deleted.
        """

        if self._dirty and not self._confirm('Close without adding the part you are working on?'):
            return

        if self._queue and not self._confirm(f'{len(self._queue)} part(s) are still waiting to be added. Close?'):
            return

        self._lookup += 1

        # end a request that is waiting out a refusal
        for provider in self._providers:
            provider.session.on_notice = None
            provider.session.interrupt()

        self.browser.close_browser()
        super().reject()
