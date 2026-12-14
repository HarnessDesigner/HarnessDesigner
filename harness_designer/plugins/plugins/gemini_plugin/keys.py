# © 2025-2026 Kevin G. Schlosser

"""The user's own Google AI API key, kept in the system credential store.

Never in a project file, never in the Config database, never read from an environment variable: only
the operating system's credential store (Windows Credential Manager, ...) through ``keyring``.
"""

from typing import Any

from . import errors as _errors
from .... import check_types as _check_types


SERVICE = 'HarnessDesigner'
USERNAME = 'google_ai_api_key'


class GeminiKeyStore:
    """
    Read, write and clear the stored Google AI API key.
    """

    @_check_types.do
    def __init__(self, backend: Any = None):
        """
        Choose the credential store backend.

        :param backend: Anything with keyring's ``get_password``,
                        ``set_password`` and ``delete_password``; ``None`` means
                        the real ``keyring`` module. A check of this plugin
                        passes an in-memory fake so it never touches the real
                        credential store.
        :type backend: Any
        """

        self._backend = backend

    @_check_types.do
    def has_key(self) -> bool:
        """
        Whether a key is stored.

        :returns: ``True`` if :meth:`get_key` finds one.
        :rtype: bool

        :raises harness_designer.plugins.plugins.gemini_plugin.errors.KeyStoreError:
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

        :raises harness_designer.plugins.plugins.gemini_plugin.errors.KeyStoreError:
            If the credential store cannot be read.
        """

        backend = self._keyring()

        try:
            key = backend.get_password(SERVICE, USERNAME)
        except self._keyring_errors().KeyringError as err:
            raise _errors.KeyStoreError(f'The credential store could not be read: {err}') from err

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
        :raises harness_designer.plugins.plugins.gemini_plugin.errors.KeyStoreError:
            If the credential store cannot be written.
        """

        key = key.strip()

        if not key:
            raise ValueError('an empty key cannot be stored; use clear_key() to remove it')

        backend = self._keyring()

        try:
            backend.set_password(SERVICE, USERNAME, key)
        except self._keyring_errors().KeyringError as err:
            raise _errors.KeyStoreError(f'The credential store could not be written: {err}') from err

    @_check_types.do
    def clear_key(self) -> None:
        """
        Remove the stored key; fine if there is none.

        :raises harness_designer.plugins.plugins.gemini_plugin.errors.KeyStoreError:
            If the credential store cannot be written.
        """

        backend = self._keyring()
        errors = self._keyring_errors()

        try:
            backend.delete_password(SERVICE, USERNAME)
        except errors.PasswordDeleteError:
            pass
        except errors.KeyringError as err:
            raise _errors.KeyStoreError(f'The credential store could not be written: {err}') from err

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
