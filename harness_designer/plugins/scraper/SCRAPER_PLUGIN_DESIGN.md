# Parts provider plugins

A parts provider is a plugin that supplies part data from a website to the Add Part dialog
(`ui/dialogs/part_download`). This package (`harness_designer.plugins.scraper`) is the contract and the shared
machinery; the shared plugin mechanism is `../PLUGIN_DESIGN.md`.

## The user's spec (2026-11-27)

* The parts download area is extensible with plugins: one plugin per manufacturer. TE ships with the application.
* One common API, shared by all of them, with functions for login credentials, cookies, sessions and the rest of
  authentication, and the entry points for finding parts of each type and locating documentation.
* A series of base classes a plugin subclasses, which register the components of the parts downloader it provides.
* One module per part type, named the same in every provider, each a plain reader of the site's data.

## Classes

| Class | A plugin... | For |
|---|---|---|
| `ScraperBase` (mixin `plugins.ScraperPlugin`) | subclasses it once per site | name, domains, headers, URLs; registers components |
| `PartSearch` | subclasses at most once | `find(part_number)`, `related(data)` |
| `PartReader` | subclasses once per part type | `table`, `read(record) -> field values` |
| `DocumentSource` | subclasses any number of times | `documents(part_number)` |
| `Authenticator` (`PasswordAuthenticator`, `ApiKeyAuthenticator`) | subclasses at most once | sign in |
| `ProviderSession` | normally only uses | requests, cookies, pacing, refusals |
| `CredentialStore` | uses through `ScraperBase` | the system credential store |

Everything is optional: a provider without a search can still find documents, and a table without a reader keeps empty
fields (values guessed from the description are still offered, marked for checking).

## A plugin

```python
# <appdata>/plugins/my_parts/__init__.py
import harness_designer

PLUGIN_ID = '<make one with uuid.uuid4()>'

harness_designer.plugins.RegisterPlugin(
    plugin_id=PLUGIN_ID, name='My Parts', version='1.0.0', author='me', description='',
    plugin_type=harness_designer.plugins.PLUGIN_TYPE_SCRAPER, license='', url='', support_url='')

scraper = harness_designer.plugins.scraper


class Search(scraper.PartSearch):

    def find(self, part_number):
        answer = self.session.get_json('https://example.com/api/part', {'number': part_number})

        if not answer:
            return None

        return scraper.PartData(part_number, table='terminals', description=answer['title'], record=answer)


class Terminals(scraper.PartReader):
    table = 'terminals'

    def read(self, record):
        return {'mfg': 'Example', 'blade_size': record.get('blade_mm')}


class MyParts(harness_designer.plugins.Plugin, harness_designer.plugins.ScraperPlugin):
    provider_id = PLUGIN_ID
    name = 'My Parts'
    hosts = ('example.com',)

    def __init__(self):
        super().__init__()
        self.register(Search(), Terminals())
```

The bundled `plugins/plugins/te_parts/` is the full example.

## Field values

The keys a reader returns are the parameter names of the table's `add_<part>` function
(`database/create_database`); the dialog's field list is `ui/dialogs/part_download/part_types.py`. Temperatures are
whole numbers in °C. Leave out what the site does not say: the dialog shows it as not entered.

## Documents

`Document.kind` decides which field a document fills (`ScraperBase.read_documents`): image, datasheet (a
specification when there is no datasheet), drawing -> CAD, model -> 3D model. A document numbered differently from the
part (a family drawing) is marked for checking, and a drawing's title is read for guesses.

## Sessions

`ProviderSession` keeps and saves cookies (`<appdata>/plugin_data/<plugin id>/cookies.json`), paces requests, and on
a 403 / 429 waits (`refusal_wait`), takes one fresh session and tries once more; a second refusal raises
`BlockedError` and further requests are held back locally for the same wait. **A refusal is never worked around**: no
disguising the client, and no cookies borrowed from a browser to get past a site's bot protection. A provider names
itself honestly in its `User-Agent`.

Hooks: `ScraperBase.prepare_session(session)` runs on every fresh session (fetch a page that sets cookies);
`create_session` can be overridden.

## Signing in

Register an `Authenticator`; its `fields` are what the dialog's "Sign In…" asks for. Values are kept in the system
credential store under the plugin's id, never in a file. `headers()` are sent only to the provider's `hosts`.
`login()` runs on a worker thread and is run again after a 401 or a fresh session.

## Threads

`find`, `related`, `documents` and `login` run on worker threads and must not touch the UI or the database.

## Open

* Signing in through a web page (a site with two factor or a CAPTCHA on its login) is not supported.
* One provider per bare part number: the user picks it in the dialog; there is no search across all providers.
* Saved cookies are a plain file in the application's data folder, as a browser keeps them.
* Nothing is downloaded by a provider; links are stored and the application fetches files when a part is used.
* Not run in the application.
