# © 2025-2026 Kevin G. Schlosser

"""The parts provider API: what a plugin subclasses to add a source of part data.

A plugin uses it as ``harness_designer.plugins.scraper.<name>``. Nothing here
uses Qt. See SCRAPER_PLUGIN_DESIGN.md.
"""

from . import auth as _auth
from . import base as _base
from . import components as _components
from . import data as _data
from . import description as _description
from . import registry as _registry
from . import session as _session


ScraperBase = _base.ScraperBase
active_providers = _registry.active_providers
provider_for_url = _registry.provider_for_url

Component = _components.Component
PartSearch = _components.PartSearch
PartReader = _components.PartReader
DocumentSource = _components.DocumentSource

Authenticator = _auth.Authenticator
PasswordAuthenticator = _auth.PasswordAuthenticator
ApiKeyAuthenticator = _auth.ApiKeyAuthenticator
CredentialField = _auth.CredentialField
CredentialStore = _auth.CredentialStore

ProviderSession = _session.ProviderSession

PartData = _data.PartData
Reading = _data.Reading
AssociatedPart = _data.AssociatedPart
Document = _data.Document
PART_TABLES = _data.PART_TABLES
DOCUMENT_IMAGE = _data.DOCUMENT_IMAGE
DOCUMENT_DATASHEET = _data.DOCUMENT_DATASHEET
DOCUMENT_SPECIFICATION = _data.DOCUMENT_SPECIFICATION
DOCUMENT_DRAWING = _data.DOCUMENT_DRAWING
DOCUMENT_MODEL = _data.DOCUMENT_MODEL
DOCUMENT_OTHER = _data.DOCUMENT_OTHER

ScraperError = _data.ScraperError
BlockedError = _data.BlockedError
AuthenticationError = _data.AuthenticationError

guess_table = _description.guess_table
guess_values = _description.guess_values

del _auth, _base, _components, _data, _description, _registry, _session
