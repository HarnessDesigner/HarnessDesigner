# © 2025-2026 Kevin G. Schlosser

"""Everything that can go wrong talking to Claude, as exceptions the rest of
the application can catch without knowing the SDK exists.

Catch :class:`ClaudeError` and show :attr:`ClaudeError.user_message`; catch
a subclass when the caller can do something specific about it (ask for the
key, wait and retry, offer to turn a setting off).
"""

from .... import check_types as _check_types


class ClaudeError(Exception):
    """
    Base class of everything that can go wrong talking to Claude.

    ``message`` is for logs; :attr:`user_message` is for the user.

    * message: Description of the failure.
    * status_code: HTTP status, or ``None``.
    * request_id: The API's id for the request, or ``None``.
    * details: Longer diagnostic text such as a traceback.
    """

    @_check_types.do
    def __init__(self, message: str, *, status_code: int | None = None, request_id: str | None = None,
                 details: str = ''):
        """
        Store the failure's description and context.

        :param message: Description of the failure, for logs.
        :type message: str

        :param status_code: HTTP status of the reply.
        :type status_code: int | None

        :param request_id: The API's id for the request.
        :type request_id: str | None

        :param details: Longer diagnostic text.
        :type details: str
        """

        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.request_id = request_id
        self.details = details

    @property
    @_check_types.do
    def user_message(self) -> str:
        """
        A sentence or two fit to show in a dialog or status bar.

        :returns: The message itself; subclasses give their own wording.
        :rtype: str
        """

        return self.message


class NoApiKeyError(ClaudeError):
    """
    No API key is stored.
    """

    @property
    @_check_types.do
    def user_message(self) -> str:
        """
        Ask the user to add a key.

        :returns: Text to show.
        :rtype: str
        """

        return 'No Anthropic API key is stored yet. Add your key in the Claude settings.'


class KeyStoreError(ClaudeError):
    """
    The system credential store could not be read or written.
    """

    @property
    @_check_types.do
    def user_message(self) -> str:
        """
        Say that the credential store failed, and why.

        :returns: Text to show.
        :rtype: str
        """

        return f'The system credential store failed: {self.message}'


class AuthenticationFailed(ClaudeError):
    """
    The API rejected the key (401) or the account may not do this (403).
    """

    @property
    @_check_types.do
    def user_message(self) -> str:
        """
        Tell the user to check the key.

        :returns: Text to show, including the API's message.
        :rtype: str
        """

        return ('Anthropic did not accept the API key or the account is not allowed to do this. '
                f'Check the key in the Claude settings. ({self.message})')


class RateLimited(ClaudeError):
    """
    429: too many requests or tokens. The SDK has already retried.

    * retry_after: Seconds the API asked the caller to wait, or ``None``.
    """

    @_check_types.do
    def __init__(self, message: str, *, retry_after: float | None = None, status_code: int | None = None,
                 request_id: str | None = None):
        """
        Store the failure and how long to wait.

        :param message: Description of the failure, for logs.
        :type message: str

        :param retry_after: Seconds to wait before trying again.
        :type retry_after: float | None

        :param status_code: HTTP status of the reply.
        :type status_code: int | None

        :param request_id: The API's id for the request.
        :type request_id: str | None
        """

        super().__init__(message, status_code=status_code, request_id=request_id)
        self.retry_after = retry_after

    @property
    @_check_types.do
    def user_message(self) -> str:
        """
        Say the key is rate limited and when to try again.

        :returns: Text to show.
        :rtype: str
        """

        if self.retry_after is not None:
            return f'Anthropic is rate limiting this key. Try again in about {self.retry_after:.0f} seconds.'

        return 'Anthropic is rate limiting this key. Try again in a minute.'


class ServiceUnavailable(ClaudeError):
    """
    5xx, overloaded, no connection, or timed out. The SDK has already retried.
    """

    @property
    @_check_types.do
    def user_message(self) -> str:
        """
        Say Claude could not be reached.

        :returns: Text to show.
        :rtype: str
        """

        return f'Could not reach Claude right now ({self.message}). Check the connection and try again.'


class BadRequest(ClaudeError):
    """
    400, 404, 413 or 422: the request itself was refused.

    That means a bug on our side, an unknown model, or too much text.
    """

    @property
    @_check_types.do
    def user_message(self) -> str:
        """
        Say the request was refused, and why.

        :returns: Text to show.
        :rtype: str
        """

        return f'Claude refused the request: {self.message}'


class BetaNotAvailable(BadRequest):
    """
    The refusal-fallback beta is not enabled for this organisation.
    """

    @property
    @_check_types.do
    def user_message(self) -> str:
        """
        Tell the user which setting to turn off.

        :returns: Text to show.
        :rtype: str
        """

        return ('Your Anthropic organisation cannot use the refusal-fallback beta. '
                'Turn off "Retry refused requests on another model" in the Claude settings.')


class Refused(ClaudeError):
    """
    Claude declined to answer (a safety classifier fired).

    * category: The category the API gave, or ``None``.
    * explanation: The explanation the API gave, or ``None``.
    """

    @_check_types.do
    def __init__(self, message: str, *, category: str | None = None, explanation: str | None = None,
                 request_id: str | None = None):
        """
        Store what the API said about the refusal.

        :param message: Description of the failure, for logs.
        :type message: str

        :param category: Refusal category.
        :type category: str | None

        :param explanation: Refusal explanation.
        :type explanation: str | None

        :param request_id: The API's id for the request.
        :type request_id: str | None
        """

        super().__init__(message, request_id=request_id)
        self.category = category
        self.explanation = explanation

    @property
    @_check_types.do
    def user_message(self) -> str:
        """
        Say Claude declined, with its explanation when there is one.

        :returns: Text to show.
        :rtype: str
        """

        text = 'Claude declined this request.'
        if self.explanation:
            text += f' {self.explanation}'

        return text


class Truncated(ClaudeError):
    """
    The answer hit ``max_tokens`` before it was finished.
    """

    @property
    @_check_types.do
    def user_message(self) -> str:
        """
        Suggest a smaller request.

        :returns: Text to show.
        :rtype: str
        """

        return 'Claude ran out of room before finishing its answer. Try a smaller request.'


class Cancelled(ClaudeError):
    """
    The caller cancelled the request.
    """

    @_check_types.do
    def __init__(self, message: str = 'cancelled'):
        """
        Create the cancellation error.

        :param message: Description, for logs.
        :type message: str
        """

        super().__init__(message)

    @property
    @_check_types.do
    def user_message(self) -> str:
        """
        Say the request was cancelled.

        :returns: Text to show.
        :rtype: str
        """

        return 'Cancelled.'


class InvalidStructuredReply(ClaudeError):
    """
    A structured-output request came back as something that is not JSON.
    """

    @property
    @_check_types.do
    def user_message(self) -> str:
        """
        Say the structured answer could not be read.

        :returns: Text to show.
        :rtype: str
        """

        return 'Claude\'s answer could not be read as the structured data that was asked for.'


class ToolLoopLimit(ClaudeError):
    """
    Claude kept calling tools past the allowed number of rounds.
    """

    @property
    @_check_types.do
    def user_message(self) -> str:
        """
        Say the request was stopped because the tool calls never ended.

        :returns: Text to show.
        :rtype: str
        """

        return 'Claude kept calling tools without finishing, so the request was stopped.'
