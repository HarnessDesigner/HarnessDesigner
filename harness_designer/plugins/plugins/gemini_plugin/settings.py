# © 2025-2026 Kevin G. Schlosser

"""The Gemini plugin's settings, saved through ``plugins.storage`` (never the API key: that is in ``keys``)."""

from dataclasses import asdict, dataclass, fields

from ... import storage as _storage
from .... import check_types as _check_types


# This plugin's identity: made once with uuid.uuid4() and never changed (it keys the settings, the list of plugins
# that are turned on and the plugin list of every project).
PLUGIN_ID = 'c5f5d95e-87fc-4bc4-a7e5-f4c8c01fc098'

# Google's own description of this model: "fastest, most cost-effective" of the 3.5 family. Whether the
# free tier includes it was NOT confirmed (the model page has no tier column); the settings page can list
# the models a key can actually use, and the user picks.
DEFAULT_MODEL = 'gemini-3.5-flash-lite'


@dataclass
class GeminiSettings:
    """
    :ivar model: Model id, as the API takes it (no ``models/`` prefix).
    :ivar max_output_tokens: Upper limit on one answer.
    :ivar min_interval_seconds: At least this long between two requests (the free tier has requests-per-minute
        limits; ``0`` = no pause). Requests are always one at a time.
    """

    model: str = DEFAULT_MODEL
    max_output_tokens: int = 8192
    min_interval_seconds: float = 0.0

    @_check_types.do
    def validate(self) -> None:
        """:raises ValueError: A value cannot be sent to the API."""

        if not self.model.strip():
            raise ValueError('model must not be empty')

        if self.max_output_tokens < 1:
            raise ValueError('max_output_tokens must be at least 1')

        if self.min_interval_seconds < 0:
            raise ValueError('min_interval_seconds cannot be negative')


@_check_types.do
def load() -> GeminiSettings:
    """The saved settings; a saved value that is not valid is ignored (the default stays)."""

    saved = _storage.load_settings(PLUGIN_ID)
    settings = GeminiSettings()

    for field in fields(GeminiSettings):
        if field.name not in saved:
            continue

        candidate = GeminiSettings(**{**asdict(settings), field.name: saved[field.name]})

        try:
            candidate.validate()
        except (TypeError, ValueError):
            continue

        settings = candidate

    return settings


@_check_types.do
def save(settings: GeminiSettings) -> None:
    settings.validate()
    _storage.save_settings(PLUGIN_ID, asdict(settings))
