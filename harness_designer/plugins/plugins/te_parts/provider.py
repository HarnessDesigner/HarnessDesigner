# © 2025-2026 Kevin G. Schlosser

"""``TEParts``: TE Connectivity as a parts provider.

Everything is registered here: the part search, the document search and one
reader per part type. The session follows what the catalog builder's TE
collector (``harness_designer_database``, ``scrapers/te/collect.py``) needs: a
client that names itself, sends ``Accept-Language`` (TE refuses a request
without it), keeps the cookies TE sets, and on a refusal waits a minute, takes
one fresh session and otherwise stops.
"""

import re
from urllib import parse as _urlparse

import harness_designer
from harness_designer import check_types as _check_types
from harness_designer.plugins import scraper as _scraper

from . import PLUGIN_ID
from . import search as _search
from . import documents as _documents
from . import housing as _housing
from . import terminal as _terminal
from . import seal as _seal
from . import cover as _cover
from . import boot as _boot
from . import tpa_lock as _tpa_lock
from . import cpa_lock as _cpa_lock
from . import splice as _splice
from . import bundle_cover as _bundle_cover
from . import accessory as _accessory
from . import wire as _wire


_PRODUCT_PATH = re.compile(r'/product-([^/]+?)\.html$', re.IGNORECASE)


class TEParts(harness_designer.plugins.Plugin, harness_designer.plugins.ScraperPlugin):
    """
    TE Connectivity as a parts provider.

    * provider_id: The plugin's GUID.
    * name: Name shown for the provider.
    * hosts: Web hosts the provider handles.
    * headers: Request headers; the client names itself.
    * request_delay: Pause between requests, seconds.
    * refusal_wait: Wait after a refused request, seconds.
    """

    provider_id = PLUGIN_ID
    name = 'TE Connectivity'
    hosts = ('te.com',)
    headers = {'User-Agent': 'Mozilla/5.0 (HarnessDesigner part collector)'}
    # TE needs about 10 ms between requests
    request_delay = 0.05
    refusal_wait = 60.0

    @_check_types.do
    def __init__(self):
        """
        Register the part search, the document search and one reader per part
        type.
        """

        super().__init__()

        self.register(
            _search.TESearch(),
            _documents.TEDocuments(),
            _housing.HousingReader(),
            _terminal.TerminalReader(),
            _seal.SealReader(),
            _cover.CoverReader(),
            _boot.BootReader(),
            _tpa_lock.TPALockReader(),
            _cpa_lock.CPALockReader(),
            _splice.SpliceReader(),
            _bundle_cover.BundleCoverReader(),
            _accessory.AccessoryReader(),
            _wire.WireReader())

    @_check_types.do
    def part_number_from_url(self, url: str) -> str | None:
        """
        Return the part number in the address of a TE product page.

        :param url: A web address.
        :type url: str

        :returns: The part number, or ``None`` when it is not a product page
                  address.
        :rtype: str | None
        """

        match = _PRODUCT_PATH.search(_urlparse.urlsplit(url).path)

        if match is None:
            return None

        return _urlparse.unquote(match.group(1))

    @_check_types.do
    def page_url(self, part_number: str) -> str:
        """
        Return the address of a part's TE product page.

        :param part_number: The part number.
        :type part_number: str

        :returns: The address.
        :rtype: str
        """

        return f'https://www.te.com/en/product-{_urlparse.quote(part_number)}.html'

    @_check_types.do
    def read(self, data: _scraper.PartData, table: str) -> _scraper.Reading:
        """
        Read a found part, noting when TE gives no specifications for it.

        :param data: The part as the search returned it.
        :type data: :class:`~harness_designer.plugins.scraper.data.PartData`

        :param table: Catalog table to read it as.
        :type table: str

        :returns: The reading, with an added note when the record has no
                  features.
        :rtype: :class:`~harness_designer.plugins.scraper.data.Reading`
        """

        reading = super().read(data, table)

        if not data.record.get('primaryFeatures') and not data.record.get('featureGroups'):
            reading.notes.append('TE gives no specifications for this part, only its identity and documents.')

        return reading
