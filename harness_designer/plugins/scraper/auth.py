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
    """
    One value the user types to sign in.

    * name: Key the value is stored under.
    * label: Text shown to the user.
    * secret: Whether the value is shown masked.
    """

    name: str
    label: str
    #: shown masked
    secret: bool = False


class CredentialStore:
    """
    A provider's credentials in the system credential store.
    """

    @_check_types.do
    def __init__(self, provider_id: str, backend: Any = None):
        """
        Choose the entry the credentials are kept under.

        :param provider_id: The provider's id.
        :type provider_id: str

        :param backend: Something with ``keyring``'s functions; ``keyring``
                        itself when ``None``.
        :type backend: Any
        """

        self._name = f'parts_provider:{provider_id}'
        self._backend = backend

    @_check_types.do
    def _keyring(self) -> Any:
        """
        Return the backend, importing ``keyring`` on first use if none was
        given.

        :returns: The backend.
        :rtype: Any
        """

        if self._backend is None:
            import keyring

            self._backend = keyring

        return self._backend

    @_check_types.do
    def load(self) -> dict[str, str]:
        """
        Return the saved values.

        :returns: The values, empty when there are none.
        :rtype: dict[str, str]

        :raises harness_designer.plugins.scraper.data.AuthenticationError:
            If the store or the saved text cannot be read.
        """

        try:
            text = self._keyring().get_password(SERVICE, self._name)

            if not text:
                return {}

            return json.loads(text)
        except Exception as err:  # NOQA -- the store is outside the application's control
            raise _data.AuthenticationError(f'The saved credentials could not be read: {err}') from err

    @_check_types.do
    def save(self, values: dict[str, str]) -> None:
        """
        Save the values, replacing what was there.

        :param values: Credential values by field name.
        :type values: dict[str, str]

        :raises harness_designer.plugins.scraper.data.AuthenticationError:
            If they cannot be saved.
        """

        try:
            self._keyring().set_password(SERVICE, self._name, json.dumps(values))
        except Exception as err:  # NOQA
            raise _data.AuthenticationError(f'The credentials could not be saved: {err}') from err

    @_check_types.do
    def delete(self) -> None:
        """
        Remove the saved entry, readable or not; does nothing when there is none.

        :raises harness_designer.plugins.scraper.data.AuthenticationError:
            If it cannot be removed.
        """

        try:
            # not load(): an entry whose text is damaged must still be removable
            if not self._keyring().get_password(SERVICE, self._name):
                return

            self._keyring().delete_password(SERVICE, self._name)
        except Exception as err:  # NOQA
            raise _data.AuthenticationError(f'The saved credentials could not be removed: {err}') from err


class Authenticator(_components.Component):
    """
    Base class for a site that needs a sign in.

    * fields: The :class:`CredentialField` values the user is asked for.
    """

    #: what the user is asked for
    fields: tuple[CredentialField, ...] = ()

    @_check_types.do
    def login(self, credentials: dict[str, str]) -> None:
        """
        Sign in with ``self.session``; subclasses implement this.

        Cookies the site sets are kept by the session.

        :param credentials: Credential values by field name.
        :type credentials: dict[str, str]

        :raises NotImplementedError: Unless overridden.
        :raises harness_designer.plugins.scraper.data.AuthenticationError:
            Raised by an implementation when the site says no.
        """

        raise NotImplementedError

    @_check_types.do
    def headers(self, credentials: dict[str, str]) -> dict[str, str]:
        """
        Return the headers sent with every request to the provider's hosts.

        :param credentials: Credential values by field name.
        :type credentials: dict[str, str]

        :returns: No headers, unless overridden.
        :rtype: dict[str, str]
        """

        return {}

    @_check_types.do
    def logout(self) -> None:
        """
        Sign out by dropping the web session and its cookies.
        """

        self.session.reset()


class PasswordAuthenticator(Authenticator):
    """
    A user name and password.

    Subclass it and write :meth:`Authenticator.login`.
    """

    fields = (CredentialField('username', 'User Name'), CredentialField('password', 'Password', True))


class ApiKeyAuthenticator(Authenticator):
    """
    A key sent in a header with every request; there is nothing to log in to.

    * header: The header the key goes in.
    * prefix: What is written in front of the key.
    """

    fields = (CredentialField('api_key', 'API Key', True),)

    #: the header the key goes in, and what is written in front of it
    header = 'Authorization'
    prefix = 'Bearer '

    @_check_types.do
    def login(self, credentials: dict[str, str]) -> None:
        """
        Check that there is a key.

        :param credentials: Credential values by field name.
        :type credentials: dict[str, str]

        :raises harness_designer.plugins.scraper.data.AuthenticationError:
            If there is no ``api_key``.
        """

        if not credentials.get('api_key'):
            raise _data.AuthenticationError('There is no API key.')

    @_check_types.do
    def headers(self, credentials: dict[str, str]) -> dict[str, str]:
        """
        Return the header that carries the key.

        :param credentials: Credential values by field name.
        :type credentials: dict[str, str]

        :returns: The header, or nothing when there is no key.
        :rtype: dict[str, str]
        """

        key = credentials.get('api_key')

        if not key:
            return {}

        return {self.header: self.prefix + key}
