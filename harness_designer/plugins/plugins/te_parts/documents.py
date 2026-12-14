# © 2025-2026 Kevin G. Schlosser

"""TE's document number search (the API behind te.com/en/document-nbr-search.html).

A document is found by its exact number. A part's own number finds its models;
the middle of the number (``4-1355628-2`` -> ``1355628``) usually finds the
drawing of its family.
"""

import re
from urllib import parse as _urlparse

from harness_designer import check_types as _check_types
from harness_designer.plugins import scraper as _scraper


METADATA_URL = 'https://api.te.com/api/v1/documents/metadata'

# an optional one digit prefix, the base number, an optional suffix
_PART_NUMBER = re.compile(r'^(?:\d-)?(\d{5,8})(?:-\d{1,2})?$')

# TE's document type -> kind
_KINDS = {
    'customer view model': _scraper.DOCUMENT_MODEL,
    'customer drawing': _scraper.DOCUMENT_DRAWING,
    'data sheet': _scraper.DOCUMENT_DATASHEET,
    'specification or standard': _scraper.DOCUMENT_SPECIFICATION,
}

# the formats of a customer view model that are a 3D model
_MODEL_FORMATS = ('3d_stp.zip', '3d_igs.zip')


@_check_types.do
def base_number(part_number: str) -> str | None:
    """
    Return the base number of a TE part number.

    :param part_number: A part number such as ``4-1355628-2``.
    :type part_number: str

    :returns: The middle number (``1355628``), or ``None`` when the part number
              has no such form or is nothing but the base number.
    :rtype: str | None
    """

    match = _PART_NUMBER.match(part_number.strip())

    if match is None or match.group(1) == part_number.strip():
        return None

    return match.group(1)


class TEDocuments(_scraper.DocumentSource):
    """
    TE's documents for a part, from the document number search.
    """

    @_check_types.do
    def documents(self, part_number: str) -> list[_scraper.Document]:
        """
        Return the documents filed under a part's number and its base number.

        :param part_number: The part number.
        :type part_number: str

        :returns: The documents, those of the part number first.
        :rtype: list[:class:`~harness_designer.plugins.scraper.data.Document`]
        """

        numbers = [part_number.strip()]
        base = base_number(part_number)

        if base is not None:
            numbers.append(base)

        found = []

        for number in numbers:
            answer = self.session.get_json(METADATA_URL, {'document-name': number})

            for item in answer.get('documents') or []:
                document = self._document(item)

                if document is not None:
                    found.append(document)

        return found

    @_check_types.do
    def _document(self, item: dict) -> _scraper.Document | None:
        """
        Turn one item of TE's answer into a document.

        A customer view model in a format that is not a usable 3D model is
        classed as "other".

        :param item: One entry of the answer's ``documents`` list.
        :type item: dict

        :returns: The document, or ``None`` when the item has no link.
        :rtype: :class:`~harness_designer.plugins.scraper.data.Document` | None
        """

        url = str(item.get('preferredDDEUrl') or '')

        if not url:
            return None

        query = dict(_urlparse.parse_qsl(_urlparse.urlsplit(url).query))
        # the link names the type the way the rest of TE's data does
        doc_type = str(query.get('DocType') or item.get('type') or '')
        extension = str(query.get('DocFormat') or item.get('format') or '')
        kind = _KINDS.get(doc_type.lower(), _scraper.DOCUMENT_OTHER)

        # a view model also comes as a 2D DXF and a 3D PDF, which are not usable models
        if kind == _scraper.DOCUMENT_MODEL and extension not in _MODEL_FORMATS:
            kind = _scraper.DOCUMENT_OTHER

        return _scraper.Document(
            url=url, kind=kind, number=str(item.get('documentName') or query.get('DocNm') or ''),
            title=str(item.get('title') or ''), format=extension,
            language=str(item.get('documentLanguage') or ''), revision=str(item.get('latestRevision') or ''))
