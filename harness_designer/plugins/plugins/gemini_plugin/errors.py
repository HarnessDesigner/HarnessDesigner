# © 2025-2026 Kevin G. Schlosser

"""The Gemini plugin's own errors, each with a message fit to show the user."""

from .... import check_types as _check_types


class GeminiError(Exception):
    """Base of every error this plugin raises. ``user_message`` can be shown as is; ``details`` is for the log."""

    @_check_types.do
    def __init__(self, user_message: str, details: str = ''):
        super().__init__(user_message)
        self.user_message = user_message
        self.details = details


class NoApiKeyError(GeminiError):
    """No Google AI API key is stored."""

    @_check_types.do
    def __init__(self):
        super().__init__('There is no Google AI API key yet. Add one in Settings > Preferences > Plugins > Gemini.')


class KeyStoreError(GeminiError):
    """The system credential store could not be read or written."""


class AuthenticationFailed(GeminiError):
    """Google rejected the key."""


class RateLimited(GeminiError):
    """A rate or daily limit was reached (the free tier has small ones)."""


class ServiceUnavailable(GeminiError):
    """Google's side is overloaded or down."""


class BadRequest(GeminiError):
    """Google rejected the request itself."""


class InvalidStructuredReply(GeminiError):
    """The answer was asked for as JSON and is not valid JSON."""


class ToolLoopLimit(GeminiError):
    """The model kept asking for tools without ever answering."""
