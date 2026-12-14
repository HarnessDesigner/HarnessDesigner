# © 2025-2026 Kevin G. Schlosser

"""The user's own Anthropic API key, kept in the system credential store.

The key is never part of the application, never in a project file, never in
the Config database, and never read from an environment variable: it lives
only in the operating system's credential store (Windows Credential
Manager, macOS Keychain, ...) through ``keyring``.
"""

from typing import Any

from . import errors as _errors
from .... import check_types as _check_types

SERVICE = 'HarnessDesigner'
USERNAME = 'anthropic_api_key'

# Anthropic API keys start with this; the settings dialog uses it to catch
# an obvious paste mistake. Nothing else rejects a key on its shape.
KEY_PREFIX = 'sk-ant-'


class MemoryKeyring:
    """
    A keyring backend holding one key in memory, never stored anywhere.

    It lets the settings dialog test a key the user has typed but not yet saved.
    """

    @_check_types.do
    def __init__(self, key: str = ''):
        """
        Hold a key in memory.

        :param key: The key; empty means there is none.
        :type key: str
        """

        self._key = key

    @_check_types.do
    def get_password(self, service: str, username: str) -> str | None:
        """
        Return the held key.

        :param service: Ignored.
        :type service: str

        :param username: Ignored.
        :type username: str

        :returns: The key, or ``None`` when there is none.
        :rtype: str | None
        """

        return self._key or None

    @_check_types.do
    def set_password(self, service: str, username: str, password: str) -> None:
        """
        Replace the held key.

        :param service: Ignored.
        :type service: str

        :param username: Ignored.
        :type username: str

        :param password: The new key.
        :type password: str
        """

        self._key = password

    @_check_types.do
    def delete_password(self, service: str, username: str) -> None:
        """
        Forget the held key.

        :param service: Ignored.
        :type service: str

        :param username: Ignored.
        :type username: str
        """

        self._key = ''


class ApiKeyStore:
    """
    Read, write and clear the stored API key.
    """

    @_check_types.do
    def __init__(self, backend: Any = None, service: str = SERVICE, username: str = USERNAME):
        """
        Choose where the key is kept.

        :param backend: Anything with keyring's ``get_password``,
                        ``set_password`` and ``delete_password`` functions.
                        ``None`` means the real ``keyring`` module; tests pass
                        an in-memory fake so they never touch the real
                        credential store.
        :type backend: Any

        :param service: Service name the key is stored under.
        :type service: str

        :param username: User name the key is stored under.
        :type username: str
        """

        self._backend = backend
        self._service = service
        self._username = username

    @_check_types.do
    def has_key(self) -> bool:
        """
        Whether a key is stored.

        :returns: ``True`` if :meth:`get_key` finds one.
        :rtype: bool

        :raises harness_designer.plugins.plugins.claude_ai.errors.KeyStoreError:
            If the credential store cannot be read.
        """

        return self.get_key() is not None

    @_check_types.do
    def get_key(self) -> str | None:
        """
        Return the stored key.

        :returns: The key without surrounding whitespace, or ``None`` if there
                  is none.
        :rtype: str | None

        :raises harness_designer.plugins.plugins.claude_ai.errors.KeyStoreError:
            If the credential store cannot be read.
        """

        backend = self._keyring()
        try:
            key = backend.get_password(self._service, self._username)
        except self._keyring_errors().KeyringError as error:
            raise _errors.KeyStoreError(str(error)) from error

        if key is None or not key.strip():
            return None

        return key.strip()

    @_check_types.do
    def set_key(self, key: str) -> None:
        """
        Store a key, without surrounding whitespace.

        :param key: The API key.
        :type key: str

        :raises ValueError: If the key is empty.
        :raises harness_designer.plugins.plugins.claude_ai.errors.KeyStoreError:
            If the credential store cannot be written.
        """

        key = key.strip()
        if not key:
            raise ValueError('an empty key cannot be stored; use clear_key() to remove it')

        backend = self._keyring()
        try:
            backend.set_password(self._service, self._username, key)
        except self._keyring_errors().KeyringError as error:
            raise _errors.KeyStoreError(str(error)) from error

    @_check_types.do
    def clear_key(self) -> None:
        """
        Remove the stored key; fine if there is none.

        :raises harness_designer.plugins.plugins.claude_ai.errors.KeyStoreError:
            If the credential store cannot be written.
        """

        backend = self._keyring()
        errors = self._keyring_errors()
        try:
            backend.delete_password(self._service, self._username)
        except errors.PasswordDeleteError:
            pass
        except errors.KeyringError as error:
            raise _errors.KeyStoreError(str(error)) from error

    @staticmethod
    @_check_types.do
    def looks_like_a_key(key: str) -> bool:
        """
        Whether a string has the shape of an Anthropic key (advisory only).

        :param key: The string to check.
        :type key: str

        :returns: ``True`` if it starts with ``sk-ant-``.
        :rtype: bool
        """

        return key.strip().startswith(KEY_PREFIX)

    @_check_types.do
    def _keyring(self) -> Any:
        """
        Return the backend to use.

        :returns: The backend given to the constructor, or the ``keyring``
                  module.
        :rtype: Any
        """

        if self._backend is not None:
            return self._backend

        import keyring

        return keyring

    @_check_types.do
    def _keyring_errors(self) -> Any:
        """
        Return the module that holds keyring's exception classes.

        :returns: ``keyring.errors``.
        :rtype: Any
        """

        import keyring.errors

        return keyring.errors
