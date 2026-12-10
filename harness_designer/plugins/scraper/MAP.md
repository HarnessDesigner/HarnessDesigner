## FILES

#### SCRAPER_PLUGIN_DESIGN.md

The design of parts provider plugins: the spec, the classes, an example plugin, session and sign-in rules, open points. Read it before changing this package or writing a provider.

#### __init__.py

The API a plugin uses as `harness_designer.plugins.scraper.<name>`.

#### base.py

`ScraperBase` -- the contract: `register()`, the session and sign-in functions, URL handling, and `lookup` / `read` / `documents` / `read_documents` / `associated`. `plugins.ScraperPlugin` is this class as the mixin.

#### components.py

`Component`, `PartSearch`, `PartReader`, `DocumentSource`.

#### session.py

`ProviderSession` and `host_matches`. A 403 / 429 gets one wait and one fresh session, never more; `interrupt()` ends a wait.

#### auth.py

`CredentialStore` (system credential store), `Authenticator`, `PasswordAuthenticator`, `ApiKeyAuthenticator`, `CredentialField`.

#### data.py

`PartData`, `Reading`, `AssociatedPart`, `Document`, `PART_TABLES`, the document kinds and the errors.

#### description.py

Table and field values guessed from a part's description or a drawing title; always marked for checking.

#### registry.py

`active_providers()` and `provider_for_url()` over the loaded plugins.

## FOLDERS

None.
