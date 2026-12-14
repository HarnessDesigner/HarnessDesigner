# © 2025-2026 Kevin G. Schlosser

"""What a parts provider plugin hands to the application, and the errors it raises."""

from typing import Any

import dataclasses


#: the catalog tables a provider can supply parts for
PART_TABLES = ('housings', 'terminals', 'seals', 'covers', 'boots', 'tpa_locks', 'cpa_locks', 'splices',
               'bundle_covers', 'accessories', 'wires')

# the kinds of document
DOCUMENT_IMAGE = 'image'
DOCUMENT_DATASHEET = 'datasheet'
DOCUMENT_SPECIFICATION = 'specification'
DOCUMENT_DRAWING = 'drawing'
DOCUMENT_MODEL = 'model'
DOCUMENT_OTHER = 'other'


class ScraperError(Exception):
    """
    A request or lookup failed; the message is shown to the user.
    """


class BlockedError(ScraperError):
    """
    The site refused the request, also after a fresh session.

    Nothing works around it.
    """


class AuthenticationError(ScraperError):
    """
    Signing in failed, or a sign in is wanted with no credentials for it.
    """


@dataclasses.dataclass
class PartData:
    """
    One part as the provider answered it, not yet turned into field values.

    * part_number: The part number.
    * url: Address of the part's page.
    * table: The catalog table the part belongs in
             (:data:`PART_TABLES`), ``None`` when it could not be told.
    * table_guessed: ``table`` was worked out from the description and needs
                     checking.
    * description: The part's description.
    * record: The provider's own record, handed to the table's
              :class:`~harness_designer.plugins.scraper.components.PartReader`.
    """

    part_number: str
    url: str = ''
    #: the catalog table the part belongs in (:data:`PART_TABLES`), ``None`` when it could not be told
    table: str | None = None
    #: ``table`` was worked out from the description and needs checking
    table_guessed: bool = False
    description: str = ''
    #: the provider's own record, handed to the table's :class:`~.components.PartReader`
    record: dict = dataclasses.field(default_factory=dict)


@dataclasses.dataclass
class Reading:
    """
    Field values for one table.

    Only values that were found are in ``values``.

    * values: Values by the parameter names of the table's ``add_<part>``
              function.
    * review: The keys of ``values`` that are a guess and need checking.
    * notes: Remarks to show with the reading.
    """

    values: dict[str, Any] = dataclasses.field(default_factory=dict)
    #: the keys of ``values`` that are a guess and need checking
    review: set[str] = dataclasses.field(default_factory=set)
    notes: list[str] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class AssociatedPart:
    """
    A part the provider lists as related to another one.

    * part_number: The related part's number.
    * relation: How the provider says it is related.
    * table: Its catalog table, or ``None`` when it could not be told.
    * description: Its description.
    """

    part_number: str
    relation: str = ''
    table: str | None = None
    description: str = ''


@dataclasses.dataclass
class Document:
    """
    A document the provider has for a part.

    * url: Address of the document.
    * kind: One of the ``DOCUMENT_*`` kinds.
    * number: The provider's document number.
    * title: The document's title.
    * format: The file format as the provider names it, e.g. ``pdf`` or
              ``3d_stp.zip``.
    * language: The document's language.
    * revision: The document's revision.
    """

    url: str
    #: one of the ``DOCUMENT_*`` kinds
    kind: str = DOCUMENT_OTHER
    #: the provider's document number
    number: str = ''
    title: str = ''
    #: the file format as the provider names it, e.g. ``pdf`` or ``3d_stp.zip``
    format: str = ''
    language: str = ''
    revision: str = ''
