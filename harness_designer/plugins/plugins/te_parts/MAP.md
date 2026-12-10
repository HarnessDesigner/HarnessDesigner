## FILES

#### __init__.py

The plugin's entry point: `RegisterPlugin` (type Scraper), then `provider`. Plugin id `f51bc2f2-fb84-4830-a9e9-d8f89ece0cbc`; never change it (`plugins/manager.py` turns it on by default).

#### provider.py

`TEParts(Plugin, ScraperPlugin)` -- registers the search, the documents and the readers; product page addresses; the session settings.

#### search.py

`TESearch`: the search API with `q=` (exact match only) and the related-products API (at most 5 pages of 100).

#### documents.py

`TEDocuments`: the document number API behind te.com's Document Number Search. Asks for the part number and for its base number (`4-1355628-2` -> `1355628`).

#### record.py

`Record`: safe access to one product record's features, units, images and documents.

#### classify.py

`table_of(record)` -> catalog table or `None`.

#### common.py

What several readers share: identity, size, temperatures, wire size ranges, TE's names -> catalog names.

#### housing.py, terminal.py, seal.py, cover.py, boot.py, tpa_lock.py, cpa_lock.py, splice.py, bundle_cover.py, accessory.py, wire.py

One `PartReader` subclass each for that table.

## FOLDERS

None.

## DESIGN NOTES

#### Hidden parts
A part TE flags `nonPublished` / `notWebPromoted` is missing from the catalog listings the bulk collector pages through, but a search by its number returns it. Such a record has no category and no features: only number, brand, description and document links, so its table is guessed from the description.

#### Documents
A document is found by its exact number. The part's own number returns its customer view models; the base number usually returns the family drawing (about 91% of listed drawings on numbered parts use it; others have their own names).

#### Session
TE refused (403) requests with a bare or browser-imitating setup in scripts; what works is what the database builder's collector does: its own honest user agent, `Accept-Language` (a request without it is refused), and keeping TE's `ak_bmsc` / `bm_sv` cookies. On a refusal: wait a minute, one fresh session, stop.

#### Kept in step with the database builder
The reading rules are ported from the `harness_designer_database` repository (`scrapers/te/`). A rule changed there should be changed here.
