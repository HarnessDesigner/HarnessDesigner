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
    """
    A source of part data: a manufacturer's (or distributor's) website.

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

    Class attributes to set:

    * provider_id: The plugin's GUID; names where its cookies and credentials
                   are kept.
    * name: Shown to the user.
    * hosts: The site's domains; their subdomains count too.
    * headers: Sent with every request, over the session's defaults.
    * request_delay: The least seconds between two requests.
    * refusal_wait: Seconds to wait after a refused request before the one
                    retry.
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
        """
        Set up an empty provider.

        :raises ValueError: If ``provider_id`` or ``name`` is not set.
        """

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
        """
        Add the components this provider has.

        Each component is told which provider it belongs to.

        :param components: A search, authenticator, readers and document
                           sources.
        :type components: :class:`~harness_designer.plugins.scraper.components.Component`

        :raises TypeError: If something is not a parts provider component.
        :raises ValueError: If there is a second search or authenticator, a
                            second reader for a table, or a reader for an
                            unknown table.
        """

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
        """
        The provider's web session, made on first use.

        :returns: The session.
        :rtype: :class:`~harness_designer.plugins.scraper.session.ProviderSession`
        """

        if self._session is None:
            self._session = self.create_session()

        return self._session

    @_check_types.do
    def create_session(self) -> _session.ProviderSession:
        """
        Make the web session.

        Override this to change how the session is made (then call ``super`` and
        adjust it).

        :returns: A new session wired to this provider's preparation and sign
                  in.
        :rtype: :class:`~harness_designer.plugins.scraper.session.ProviderSession`
        """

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
        """
        Run on every fresh session.

        Override it to fetch a page that sets the site's cookies. Does nothing
        by default.

        :param session: The session that was just made.
        :type session: :class:`~harness_designer.plugins.scraper.session.ProviderSession`
        """

    @_check_types.do
    def credentials(self) -> dict[str, str]:
        """
        Return the saved credentials, reading the store once.

        :returns: Values by field name, empty when there are none.
        :rtype: dict[str, str]

        :raises harness_designer.plugins.scraper.data.AuthenticationError:
            If the store cannot be read.
        """

        if self._credentials is None:
            self._credentials = self.credential_store.load()

        return self._credentials

    @_check_types.do
    def set_credentials(self, values: dict[str, str]) -> None:
        """
        Save the credentials.

        :param values: Values by field name.
        :type values: dict[str, str]

        :raises harness_designer.plugins.scraper.data.AuthenticationError:
            If they cannot be saved.
        """

        self.credential_store.save(values)
        self._credentials = dict(values)

    @_check_types.do
    def forget_credentials(self) -> None:
        """
        Remove the saved credentials and sign out.

        :raises harness_designer.plugins.scraper.data.AuthenticationError:
            If they cannot be removed.
        """

        self.credential_store.delete()
        self._credentials = {}

        if self.authenticator is not None:
            self.authenticator.logout()

    @_check_types.do
    def sign_in(self) -> bool:
        """
        Sign in with the saved credentials and save the cookies.

        :returns: ``False`` when there is nothing to sign in with.
        :rtype: bool

        :raises harness_designer.plugins.scraper.data.AuthenticationError:
            If the sign in fails.
        """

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
        """
        Return the authenticator's headers for the saved credentials.

        :returns: The headers, empty when there are no credentials.
        :rtype: dict[str, str]
        """

        credentials = self.credentials()

        if not credentials:
            return {}

        return self.authenticator.headers(credentials)

    # ------------------------------------------------------------------ pages
    @_check_types.do
    def handles_url(self, url: str) -> bool:
        """
        Whether an address is on one of the provider's hosts.

        :param url: A web address.
        :type url: str

        :returns: ``True`` if it is.
        :rtype: bool
        """

        return _session.host_matches(url, self.hosts)

    @_check_types.do
    def part_number_from_url(self, url: str) -> str | None:
        """
        Return the part number of a product page address.

        Override this; the base class recognises no address.

        :param url: A web address.
        :type url: str

        :returns: The part number, or ``None`` when it is not a product page.
        :rtype: str | None
        """

        return None

    @_check_types.do
    def page_url(self, part_number: str) -> str:
        """
        Return the address of a part's page.

        Override this; the base class cannot make one.

        :param part_number: The part number.
        :type part_number: str

        :returns: The address, or ``''`` when it cannot be made from the number.
        :rtype: str
        """

        return ''

    # ------------------------------------------------------------------ parts
    @_check_types.do
    def lookup(self, part_number: str) -> _data.PartData | None:
        """
        Find the part with exactly this number.

        :param part_number: The part number.
        :type part_number: str

        :returns: The part, or ``None`` when it is not found or there is no
                  search.
        :rtype: :class:`~harness_designer.plugins.scraper.data.PartData` | None
        """

        if self.search is None:
            return None

        return self.search.find(part_number)

    @_check_types.do
    def associated(self, data: _data.PartData) -> list[_data.AssociatedPart]:
        """
        Return the parts the site lists as related to a part.

        :param data: The part.
        :type data: :class:`~harness_designer.plugins.scraper.data.PartData`

        :returns: The related parts, empty when there is no search.
        :rtype: list[:class:`~harness_designer.plugins.scraper.data.AssociatedPart`]
        """

        if self.search is None:
            return []

        return self.search.related(data)

    @_check_types.do
    def read(self, data: _data.PartData, table: str) -> _data.Reading:
        """
        Return the field values of a found part as a part of a table.

        Values from the table's reader come first; values guessed from the
        description fill what is left and are marked for review.

        :param data: The part as the search returned it.
        :type data: :class:`~harness_designer.plugins.scraper.data.PartData`

        :param table: Catalog table to read it as.
        :type table: str

        :returns: The reading.
        :rtype: :class:`~harness_designer.plugins.scraper.data.Reading`
        """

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
        """
        Return the documents every document source has for a part.

        A document found twice (same address) is listed once.

        :param part_number: The part number.
        :type part_number: str

        :returns: The documents.
        :rtype: list[:class:`~harness_designer.plugins.scraper.data.Document`]
        """

        found: dict[str, _data.Document] = {}

        for source in self.document_sources:
            for document in source.documents(part_number):
                found.setdefault(document.url, document)

        return list(found.values())

    @_check_types.do
    def read_documents(self, documents: list[_data.Document], part_number: str, table: str) -> _data.Reading:
        """
        Fill the document fields from a list of documents.

        For each field the best document is chosen by kind, then by having the
        part's own number, then by language, then by format. A document numbered
        differently from the part (a family drawing) is marked for review.
        Guesses from the titles of drawings fill remaining fields and are marked
        for review too.

        :param documents: The documents found for the part.
        :type documents: list[:class:`~harness_designer.plugins.scraper.data.Document`]

        :param part_number: The part number.
        :type part_number: str

        :param table: Catalog table the part belongs in.
        :type table: str

        :returns: The reading.
        :rtype: :class:`~harness_designer.plugins.scraper.data.Reading`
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
