# © 2025-2026 Kevin G. Schlosser

"""TE's search API, one part at a time. TE does not document it."""

from harness_designer import check_types as _check_types
from harness_designer.plugins import scraper as _scraper

from . import record as _record
from . import classify as _classify


SEARCH_URL = 'https://api.te.com/api/v1/search/service/search/products'
RELATED_URL = 'https://api.te.com/api/v1/search/service/product/related-products'

# no ``dist_region``: a part that is not sold in a region is still wanted here
_SEARCH_PARAMS = {'ptp': 'y', 'storeid': 'TEUSA', 'c': 'usa', 'l': 'en', 'st': 'web', 'mediaType': 'jsonns'}
_RELATED_PARAMS = {'c': 'usa', 'l': 'en', 'mediaType': 'jsonns', 'has_ida': 'y', 'storeid': 'TEUSA'}

_PAGE_SIZE = 100
_MAX_RELATED_PAGES = 5


class TESearch(_scraper.PartSearch):

    @_check_types.do
    def find(self, part_number: str) -> _scraper.PartData | None:
        """The record of exactly this part. This also finds parts TE leaves out of its catalog listings."""
        answer = self.session.get_json(SEARCH_URL, dict(_SEARCH_PARAMS, q=part_number, o=0, s=20))
        products = (answer.get('results') or {}).get('products') or []
        wanted = part_number.strip().upper()

        for product in products:
            names = [product.get('marketingPartNumNormalized'), product.get('tcpn')]
            names.extend(alias.get('productAliasNbr') for alias in product.get('aliasNameAndStatus') or [])

            if any(str(name).upper() == wanted for name in names if name):
                return self.part_data(product)

        return None

    @_check_types.do
    def part_data(self, raw: dict) -> _scraper.PartData:
        """A :class:`PartData` from one record of TE's search answer."""
        record = _record.Record(raw)
        table = _classify.table_of(record)
        guessed = False

        if table is None:
            # a part TE gives no category (the hidden ones) has only its description
            table = _scraper.guess_table(record.description)
            guessed = table is not None

        return _scraper.PartData(
            part_number=record.part_number, url=self.provider.page_url(record.part_number), table=table,
            table_guessed=guessed, description=record.description, record=raw)

    @_check_types.do
    def related(self, data: _scraper.PartData) -> list[_scraper.AssociatedPart]:
        tcpn = _record.Record(data.record).tcpn
        found: dict[str, _scraper.AssociatedPart] = {}
        count = 0

        for page in range(_MAX_RELATED_PAGES):
            answer = self.session.get_json(
                RELATED_URL, dict(_RELATED_PARAMS, tcpn=tcpn, o=page * _PAGE_SIZE, s=_PAGE_SIZE))
            content = (answer.get('results') or {}).get('compatibleProducts') or {}
            products = content.get('products') or []
            count += len(products)

            for item in products:
                related = _record.Record(item)

                if not related.part_number or related.part_number == data.part_number:
                    continue

                found[related.part_number] = _scraper.AssociatedPart(
                    part_number=related.part_number, relation=str(item.get('relationType') or ''),
                    table=_classify.table_of(related), description=related.description)

            total = (content.get('pagingLinks') or {}).get('totalRecords', count)

            if not products or count >= int(total):
                break

        return list(found.values())
