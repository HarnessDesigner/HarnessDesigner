# © 2025-2026 Kevin G. Schlosser

"""``ScraperBase``: the contract of a parts provider plugin. See SCRAPER_PLUGIN_DESIGN.md."""

from typing import Any

from ... import check_types as _check_types
from . import auth as _auth
from . import components as _components
from . import data as _data
from . import description as _description
from . import session as _session


# field name -> (the document kinds that fill it, best first; the formats that do, best first, empty for any)
_DOCUMENT_FIELDS = (
    ('image', (_data.DOCUMENT_IMAGE,), ()),
    ('datasheet', (_data.DOCUMENT_DATASHEET, _data.DOCUMENT_SPECIFICATION), ('pdf',)),
    ('cad', (_data.DOCUMENT_DRAWING,), ('pdf',)),
    ('model3d', (_data.DOCUMENT_MODEL,), ('3d_stp.zip', 'stp', 'step', '3d_igs.zip', 'igs', 'iges', 'stl', 'obj')),
)


class ScraperBase:
    """A source of part data: one manufacturer's (or distributor's) website.

    A plugin class derives from ``Plugin`` and ``ScraperPlugin`` (this class as
    a mixin), sets the class attributes, and registers its components::

        class MyParts(harness_designer.plugins.Plugin,
                      harness_designer.plugins.ScraperPlugin):

            provider_id = PLUGIN_ID          # the GUID given to RegisterPlugin
            name = 'My Parts'
            hosts = ('example.com',)

            def __init__(self):
                super().__init__()
                self.register(MySearch(), HousingReader(), MyDocuments())

    A provider need not register everything: without a search it can still find
    documents, and without a reader for a table the fields stay empty.
    """

    #: the plugin's GUID; names where its cookies and credentials are kept
    provider_id = ''
    #: shown to the user
    name = ''
    #: the site's domains; their subdomains count too
    hosts: tuple[str, ...] = ()
    #: sent with every request, over the session's defaults
    headers: dict[str, str] = {}
    #: the least seconds between two requests
    request_delay = 0.05
    #: seconds to wait after a refused request before the one retry
    refusal_wait = 60.0

    @_check_types.do
    def __init__(self):
        super().__init__()

        if not self.provider_id or not self.name:
            raise ValueError(f'{type(self).__name__} has to set provider_id and name')

        self.search: _components.PartSearch | None = None
        self.authenticator: _auth.Authenticator | None = None
        self.readers: dict[str, _components.PartReader] = {}
        self.document_sources: list[_components.DocumentSource] = []
        self._session: _session.ProviderSession | None = None
        self.credential_store = _auth.CredentialStore(self.provider_id)
        # the saved credentials, read once; ``None`` means not read yet
        self._credentials: dict[str, str] | None = None

    @_check_types.do
    def register(self, *components: tuple[_components.Component]) -> None:
        """Add the components this provider has. Raises ``TypeError`` / ``ValueError`` for a wrong one."""
        for component in components:
            if isinstance(component, _auth.Authenticator):
                if self.authenticator is not None:
                    raise ValueError('a provider has one Authenticator')

                self.authenticator = component

            elif isinstance(component, _components.PartSearch):
                if self.search is not None:
                    raise ValueError('a provider has one PartSearch')

                self.search = component

            elif isinstance(component, _components.PartReader):
                if component.table not in _data.PART_TABLES:
                    raise ValueError(f'{type(component).__name__}.table {component.table!r} is not a part table')

                if component.table in self.readers:
                    raise ValueError(f'there is already a reader for {component.table}')

                self.readers[component.table] = component

            elif isinstance(component, _components.DocumentSource):
                self.document_sources.append(component)

            else:
                raise TypeError(f'{component!r} is not a parts provider component')

            component.provider = self

    # ------------------------------------------------------------------ session and sign in
    @property
    def session(self) -> _session.ProviderSession:
        if self._session is None:
            self._session = self.create_session()

        return self._session

    @_check_types.do
    def create_session(self) -> _session.ProviderSession:
        """Override to change how the session is made (then call ``super`` and adjust it)."""
        session = _session.ProviderSession(
            self.provider_id, headers=self.headers, hosts=self.hosts, delay=self.request_delay,
            refusal_wait=self.refusal_wait)

        session.prepare = self.prepare_session

        if self.authenticator is not None:
            session.authorize = self.sign_in
            session.credential_headers = self._credential_headers

        return session

    @_check_types.do
    def prepare_session(self, session: _session.ProviderSession) -> None:
        """Run on every fresh session; override to fetch a page that sets the site's cookies."""

    @_check_types.do
    def credentials(self) -> dict[str, str]:
        if self._credentials is None:
            self._credentials = self.credential_store.load()

        return self._credentials

    @_check_types.do
    def set_credentials(self, values: dict[str, str]) -> None:
        self.credential_store.save(values)
        self._credentials = dict(values)

    @_check_types.do
    def forget_credentials(self) -> None:
        self.credential_store.delete()
        self._credentials = {}

        if self.authenticator is not None:
            self.authenticator.logout()

    @_check_types.do
    def sign_in(self) -> bool:
        """Sign in with the saved credentials. ``False`` when there is nothing to sign in with."""
        if self.authenticator is None:
            return False

        credentials = self.credentials()

        if not credentials:
            return False

        self.authenticator.login(credentials)
        self.session.save_cookies()
        return True

    @_check_types.do
    def _credential_headers(self) -> dict[str, str]:
        credentials = self.credentials()

        if not credentials:
            return {}

        return self.authenticator.headers(credentials)

    # ------------------------------------------------------------------ pages
    @_check_types.do
    def handles_url(self, url: str) -> bool:
        return _session.host_matches(url, self.hosts)

    @_check_types.do
    def part_number_from_url(self, url: str) -> str | None:
        """The part number of a product page address, ``None`` when it is not one."""
        return None

    @_check_types.do
    def page_url(self, part_number: str) -> str:
        """The address of the part's page, ``''`` when it cannot be made from the number."""
        return ''

    # ------------------------------------------------------------------ parts
    @_check_types.do
    def lookup(self, part_number: str) -> _data.PartData | None:
        if self.search is None:
            return None

        return self.search.find(part_number)

    @_check_types.do
    def associated(self, data: _data.PartData) -> list[_data.AssociatedPart]:
        if self.search is None:
            return []

        return self.search.related(data)

    @_check_types.do
    def read(self, data: _data.PartData, table: str) -> _data.Reading:
        """The field values of ``data`` as a part of ``table``, with guesses from its description marked."""
        reading = _data.Reading()
        reader = self.readers.get(table)

        if reader is not None:
            reading.values = {key: value for key, value in reader.read(data.record).items()
                              if value not in (None, '', [])}

        reading.values.setdefault('part_number', data.part_number)

        if data.description:
            reading.values.setdefault('description', data.description)

        for key, value in _description.guess_values(data.description, table).items():
            if key not in reading.values:
                reading.values[key] = value
                reading.review.add(key)

        return reading

    @_check_types.do
    def documents(self, part_number: str) -> list[_data.Document]:
        found: dict[str, _data.Document] = {}

        for source in self.document_sources:
            for document in source.documents(part_number):
                found.setdefault(document.url, document)

        return list(found.values())

    @_check_types.do
    def read_documents(self, documents: list[_data.Document], part_number: str, table: str) -> _data.Reading:
        """
        The document fields filled from ``documents``, and guesses from the
        drawing's title. A document numbered differently from the part (a family
        drawing) is marked for review.
        """
        reading = _data.Reading()

        for name, kinds, formats in _DOCUMENT_FIELDS:
            best = None
            best_rank: tuple[Any, ...] = ()

            for document in documents:
                if document.kind not in kinds:
                    continue

                extension = document.format.lower()

                if formats and extension not in formats:
                    continue

                if formats:
                    format_rank = formats.index(extension)
                else:
                    format_rank = 0

                rank = (kinds.index(document.kind), document.number != part_number,
                        document.language not in ('', 'English'), format_rank)

                if best is None or rank < best_rank:
                    best = document
                    best_rank = rank

            if best is None:
                continue

            reading.values[name] = best.url

            if best.number and best.number != part_number:
                reading.review.add(name)

        for document in documents:
            if document.kind != _data.DOCUMENT_DRAWING:
                continue

            for key, value in _description.guess_values(document.title, table).items():
                if key not in reading.values:
                    reading.values[key] = value
                    reading.review.add(key)

        return reading
