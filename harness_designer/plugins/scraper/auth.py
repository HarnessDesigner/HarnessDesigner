# © 2025-2026 Kevin G. Schlosser

"""Signing in to a provider.

A provider that needs it registers one :class:`Authenticator`. The user's
credentials are kept in the operating system's credential store
(:class:`CredentialStore`), never in a file or in the application's settings.
"""

from typing import Any

import dataclasses
import json

from ... import check_types as _check_types
from . import components as _components
from . import data as _data


SERVICE = 'HarnessDesigner'


@dataclasses.dataclass(frozen=True)
class CredentialField:
    """One value the user types to sign in."""

    name: str
    label: str
    #: shown masked
    secret: bool = False


class CredentialStore:
    """A provider's credentials in the system credential store."""

    @_check_types.do
    def __init__(self, provider_id: str, backend: Any = None):
        """:param backend: Something with ``keyring``'s functions; ``keyring`` itself when ``None``."""
        self._name = f'parts_provider:{provider_id}'
        self._backend = backend

    @_check_types.do
    def _keyring(self) -> Any:
        if self._backend is None:
            import keyring

            self._backend = keyring

        return self._backend

    @_check_types.do
    def load(self) -> dict[str, str]:
        """The saved values, empty when there are none."""
        try:
            text = self._keyring().get_password(SERVICE, self._name)

            if not text:
                return {}

            return json.loads(text)
        except Exception as err:  # NOQA -- the store is outside the application's control
            raise _data.AuthenticationError(f'The saved credentials could not be read: {err}') from err

    @_check_types.do
    def save(self, values: dict[str, str]) -> None:
        try:
            self._keyring().set_password(SERVICE, self._name, json.dumps(values))
        except Exception as err:  # NOQA
            raise _data.AuthenticationError(f'The credentials could not be saved: {err}') from err

    @_check_types.do
    def delete(self) -> None:
        if not self.load():
            return

        try:
            self._keyring().delete_password(SERVICE, self._name)
        except Exception as err:  # NOQA
            raise _data.AuthenticationError(f'The saved credentials could not be removed: {err}') from err


class Authenticator(_components.Component):
    """Subclass for a site that needs a sign in."""

    #: what the user is asked for
    fields: tuple[CredentialField, ...] = ()

    @_check_types.do
    def login(self, credentials: dict[str, str]) -> None:
        """
        Sign in with ``self.session`` (cookies the site sets are kept by it).
        Raise :class:`~.data.AuthenticationError` when the site says no.
        """
        raise NotImplementedError

    @_check_types.do
    def headers(self, credentials: dict[str, str]) -> dict[str, str]:
        """Headers sent with every request to the provider's hosts."""
        return {}

    @_check_types.do
    def logout(self) -> None:
        self.session.reset()


class PasswordAuthenticator(Authenticator):
    """A user name and password. Subclass it and write :meth:`Authenticator.login`."""

    fields = (CredentialField('username', 'User Name'), CredentialField('password', 'Password', True))


class ApiKeyAuthenticator(Authenticator):
    """A key sent in a header with every request; there is nothing to log in to."""

    fields = (CredentialField('api_key', 'API Key', True),)

    #: the header the key goes in, and what is written in front of it
    header = 'Authorization'
    prefix = 'Bearer '

    @_check_types.do
    def login(self, credentials: dict[str, str]) -> None:
        if not credentials.get('api_key'):
            raise _data.AuthenticationError('There is no API key.')

    @_check_types.do
    def headers(self, credentials: dict[str, str]) -> dict[str, str]:
        key = credentials.get('api_key')

        if not key:
            return {}

        return {self.header: self.prefix + key}
