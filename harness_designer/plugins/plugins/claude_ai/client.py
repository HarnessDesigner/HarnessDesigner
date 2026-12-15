# © 2025-2026 Kevin G. Schlosser

"""The one object the rest of the application uses to talk to Claude.

It owns the SDK client (built from the user's stored key), turns SDK errors
into this package's own, streams every request so that nothing times out and
anything can be cancelled, and keeps a running total of what has been used.
"""

from typing import Any

import threading
import traceback

from . import cancel as _cancel
from . import context as _context
from . import conversation as _conversation
from . import errors as _errors
from . import keys as _keys
from . import messages as _messages
from . import settings as _settings
from .... import check_types as _check_types

CHECK_PROMPT = 'Reply with the single word OK.'


@_check_types.do
def warm_up() -> threading.Thread:
    """
    Import the Anthropic SDK on a background thread.

    The first import takes about three seconds, which would otherwise be the
    delay before the very first answer starts. Call this when something that
    uses Claude is opened (an assistant panel, the settings dialog); it is
    harmless to call again.

    :returns: The thread, already started.
    :rtype: :class:`~threading.Thread`
    """

    @_check_types.do
    def load() -> None:
        """
        Import ``anthropic`` for its side effect of caching the module.
        """

        import anthropic  # NOQA -- imported for its side effect: the module is cached afterwards

    thread = threading.Thread(target=load, name='ClaudeWarmUp', daemon=True)
    thread.start()
    return thread


class ClaudeClient:
    """
    The one object the rest of the application uses to talk to Claude.

    It builds the SDK client from the user's stored key, streams every request
    and keeps a running total of what has been used.
    """

    @_check_types.do
    def __init__(self, key_store: _keys.ApiKeyStore | None = None, settings: _settings.ClaudeSettings | None = None,
                 *, base_url: str | None = None):
        """
        Create a client; the SDK client is built at the first request.

        :param key_store: Where the API key is. Default: the system credential
                          store.
        :type key_store: :class:`~harness_designer.plugins.plugins.claude_ai.keys.ApiKeyStore` | None

        :param settings: Fixed settings for this client. Default: follow the
                         application-wide settings
                         (:func:`~harness_designer.plugins.plugins.claude_ai.settings.current`)
                         as they are at each call, so changing them in the
                         settings dialog applies to the next request.
        :type settings: :class:`~harness_designer.plugins.plugins.claude_ai.settings.ClaudeSettings` | None

        :param base_url: Send requests somewhere else than Anthropic (used by
                         the tests, which talk to a fake server).
        :type base_url: str | None
        """

        self._key_store = key_store or _keys.ApiKeyStore()
        self._settings = settings
        self._base_url = base_url

        self._sdk_lock = threading.Lock()
        self._sdk_client: Any = None
        self._sdk_signature: tuple | None = None

        self._usage_lock = threading.Lock()
        self._usage = _messages.Usage()

    # -- state --------------------------------------------------------------

    @property
    @_check_types.do
    def settings(self) -> _settings.ClaudeSettings:
        """
        The settings that apply to the next request.

        :returns: The client's fixed settings, or else the application-wide
                  ones.
        :rtype: :class:`~harness_designer.plugins.plugins.claude_ai.settings.ClaudeSettings`
        """

        if self._settings is not None:
            return self._settings

        return _settings.current()

    @property
    @_check_types.do
    def key_store(self) -> _keys.ApiKeyStore:
        """
        Where this client's API key is read from.

        :returns: The key store.
        :rtype: :class:`~harness_designer.plugins.plugins.claude_ai.keys.ApiKeyStore`
        """

        return self._key_store

    @property
    @_check_types.do
    def usage(self) -> _messages.Usage:
        """
        Everything this client has used since it was created.

        :returns: The running total.
        :rtype: :class:`~harness_designer.plugins.plugins.claude_ai.messages.Usage`
        """

        with self._usage_lock:
            return self._usage

    @_check_types.do
    def record_usage(self, usage: _messages.Usage) -> None:
        """
        Add to the running total; conversations call this.

        :param usage: Usage of one request.
        :type usage: :class:`~harness_designer.plugins.plugins.claude_ai.messages.Usage`
        """

        with self._usage_lock:
            self._usage = self._usage + usage

    @_check_types.do
    def derive(self, *, key: str | None = None, settings: _settings.ClaudeSettings | None = None) -> 'ClaudeClient':
        """
        Make a client like this one with a different key or fixed settings.

        Used to test what the user has typed before saving it. The key given
        here is held in memory only and not stored anywhere.

        :param key: API key to use instead of the stored one.
        :type key: str | None

        :param settings: Fixed settings to use instead of this client's.
        :type settings: :class:`~harness_designer.plugins.plugins.claude_ai.settings.ClaudeSettings` | None

        :returns: The new client; its usage total starts from nothing.
        :rtype: :class:`ClaudeClient`
        """

        key_store = self._key_store
        if key is not None:
            key_store = _keys.ApiKeyStore(backend=_keys.MemoryKeyring(key))

        return ClaudeClient(key_store, settings or self._settings, base_url=self._base_url)

    # -- making requests ----------------------------------------------------

    @_check_types.do
    def conversation(self, *, system: str | None = None, tools: list[_messages.Tool] | None = None,
                     context: list[_context.ContextProvider] | None = None, topic: str = '',
                     output_schema: dict[str, Any] | None = None, model: str | None = None,
                     effort: str | None = None, max_tokens: int | None = None,
                     max_tool_rounds: int = _conversation.DEFAULT_MAX_TOOL_ROUNDS) -> _conversation.Conversation:
        """
        Start a conversation.

        Its model, tools and system prompt are fixed from here on (see
        :class:`~harness_designer.plugins.plugins.claude_ai.conversation.Conversation`).
        *model*, *effort* and *max_tokens* override the application settings for
        this conversation only.

        :param system: System prompt.
        :type system: str | None

        :param tools: Tools Claude may use.
        :type tools: list[:class:`~harness_designer.plugins.plugins.claude_ai.messages.Tool`] | None

        :param context: Providers of background for the system prompt.
        :type context: list[:class:`~harness_designer.plugins.plugins.claude_ai.context.ContextProvider`] | None

        :param topic: What the conversation is about, passed to the providers.
        :type topic: str

        :param output_schema: JSON Schema the answer must follow.
        :type output_schema: dict[str, Any] | None

        :param model: Model to use.
        :type model: str | None

        :param effort: Effort level.
        :type effort: str | None

        :param max_tokens: Longest answer, in tokens.
        :type max_tokens: int | None

        :param max_tool_rounds: Most rounds of tool calls in one send.
        :type max_tool_rounds: int

        :returns: The new conversation.
        :rtype: :class:`~harness_designer.plugins.plugins.claude_ai.conversation.Conversation`
        """

        settings = self.settings.changed()
        overrides: dict[str, Any] = {}
        if model is not None:
            overrides['model'] = model
        if effort is not None:
            overrides['effort'] = effort
        if max_tokens is not None:
            overrides['max_tokens'] = max_tokens

        if overrides:
            settings = settings.changed(**overrides)

        return _conversation.Conversation(
            self, settings, system=system, tools=tools, context=context, topic=topic,
            output_schema=output_schema, max_tool_rounds=max_tool_rounds)

    @_check_types.do
    def ask(self, prompt: str, *, system: str | None = None, tools: list[_messages.Tool] | None = None,
            context: list[_context.ContextProvider] | None = None, topic: str = '',
            output_schema: dict[str, Any] | None = None, model: str | None = None, effort: str | None = None,
            max_tokens: int | None = None, on_text: _conversation.TextCallback | None = None,
            on_tool: _conversation.ToolCallback | None = None,
            cancel: _cancel.CancelToken | None = None) -> _messages.Response:
        """
        Ask one question and get one answer, running tools if any are given.

        For anything that goes on longer than that, use :meth:`conversation`,
        which also describes the arguments it shares with this method.

        :param prompt: The question.
        :type prompt: str

        :param system: System prompt.
        :type system: str | None

        :param tools: Tools Claude may use.
        :type tools: list[:class:`~harness_designer.plugins.plugins.claude_ai.messages.Tool`] | None

        :param context: Providers of background for the system prompt.
        :type context: list[:class:`~harness_designer.plugins.plugins.claude_ai.context.ContextProvider`] | None

        :param topic: What the question is about, passed to the providers.
        :type topic: str

        :param output_schema: JSON Schema the answer must follow.
        :type output_schema: dict[str, Any] | None

        :param model: Model to use.
        :type model: str | None

        :param effort: Effort level.
        :type effort: str | None

        :param max_tokens: Longest answer, in tokens.
        :type max_tokens: int | None

        :param on_text: Called with each piece of the answer as it arrives.
        :type on_text: Callable[[str], None] | None

        :param on_tool: Called after each tool ran.
        :type on_tool: Callable[[str, dict[str, Any], str, bool], None] | None

        :param cancel: Token that stops the call from another thread.
        :type cancel: :class:`~harness_designer.plugins.plugins.claude_ai.cancel.CancelToken` | None

        :returns: The finished answer.
        :rtype: :class:`~harness_designer.plugins.plugins.claude_ai.messages.Response`

        :raises harness_designer.plugins.plugins.claude_ai.errors.ClaudeError:
            Anything that went wrong.
        """

        chat = self.conversation(
            system=system, tools=tools, context=context, topic=topic, output_schema=output_schema, model=model,
            effort=effort, max_tokens=max_tokens)
        return chat.send(prompt, on_text=on_text, on_tool=on_tool, cancel=cancel)

    @_check_types.do
    def check_connection(self, cancel: _cancel.CancelToken | None = None) -> _messages.Response:
        """
        Make a tiny real request to confirm the key and settings work.

        It costs a fraction of a cent.

        :param cancel: Token that stops the call from another thread.
        :type cancel: :class:`~harness_designer.plugins.plugins.claude_ai.cancel.CancelToken` | None

        :returns: The reply.
        :rtype: :class:`~harness_designer.plugins.plugins.claude_ai.messages.Response`

        :raises harness_designer.plugins.plugins.claude_ai.errors.ClaudeError:
            Anything that went wrong.
        """

        return self.ask(CHECK_PROMPT, effort='low', max_tokens=1024, cancel=cancel)

    # -- the network --------------------------------------------------------

    @_check_types.do
    def stream_message(self, params: dict[str, Any], beta: bool, on_text: _conversation.TextCallback | None,
                       cancel: _cancel.CancelToken) -> tuple[Any, str | None]:
        """
        Make one streaming request.

        Every request is streamed so that nothing times out and anything can be
        cancelled: cancelling closes the stream, which unblocks a read that is
        waiting on a slow answer.

        :param params: Keyword arguments for the SDK's ``messages.stream``.
        :type params: dict[str, Any]

        :param beta: Use the beta endpoint (needed for the refusal fallback).
        :type beta: bool

        :param on_text: Called with each piece of the answer as it arrives.
        :type on_text: Callable[[str], None] | None

        :param cancel: Token that stops the request.
        :type cancel: :class:`~harness_designer.plugins.plugins.claude_ai.cancel.CancelToken`

        :returns: The finished SDK message and the API's id for the request (a
                  streamed message does not carry it).
        :rtype: tuple[Any, str | None]

        :raises harness_designer.plugins.plugins.claude_ai.errors.ClaudeError:
            Any failure, already translated.
        """

        sdk = self._sdk()
        if beta:
            endpoint = sdk.beta.messages
        else:
            endpoint = sdk.messages

        try:
            with endpoint.stream(**params) as stream:
                # Closing the stream from another thread is what unblocks a
                # read that is waiting on a slow answer.
                cancel.add_callback(stream.close)
                try:
                    for event in stream:
                        if cancel.is_cancelled:
                            raise _errors.Cancelled()

                        if event.type == 'text' and on_text is not None:
                            on_text(event.text)

                    message = stream.get_final_message()
                    request_id = stream.response.headers.get('request-id')
                finally:
                    cancel.remove_callback(stream.close)
        except _errors.ClaudeError:
            raise
        except Exception as error:  # NOQA -- translated into this package's own errors
            if cancel.is_cancelled:
                raise _errors.Cancelled() from error

            raise self._translate(error) from error

        return message, request_id

    @_check_types.do
    def _sdk(self) -> Any:
        """
        Return the SDK client, building a new one when the key or options
        change.

        The options that count are the key, the retry count, the timeout and the
        base URL. A replaced SDK client is not closed here, because another thread
        may be streaming an answer through it; the SDK closes it once the last
        request using it has dropped it.

        :returns: An ``anthropic.Anthropic`` instance.
        :rtype: Any

        :raises harness_designer.plugins.plugins.claude_ai.errors.NoApiKeyError:
            If no API key is stored.
        """

        key = self._key_store.get_key()
        if key is None:
            raise _errors.NoApiKeyError('no API key is stored')

        settings = self.settings
        signature = (key, settings.max_retries, settings.timeout_seconds, self._base_url)

        with self._sdk_lock:
            if self._sdk_signature != signature:
                import anthropic

                options: dict[str, Any] = {
                    'api_key': key, 'max_retries': settings.max_retries, 'timeout': settings.timeout_seconds}
                if self._base_url is not None:
                    options['base_url'] = self._base_url

                self._sdk_client = anthropic.Anthropic(**options)
                self._sdk_signature = signature

            return self._sdk_client

    @_check_types.do
    def _translate(self, error: Exception) -> _errors.ClaudeError:
        """
        Turn an SDK exception into one of this package's, most specific first.

        :param error: The exception that was raised.
        :type error: Exception

        :returns: The matching error, carrying the status and request id when
                  known.
        :rtype: :class:`~harness_designer.plugins.plugins.claude_ai.errors.ClaudeError`
        """

        import anthropic

        details = ''.join(traceback.format_exception(error))

        if isinstance(error, anthropic.APIStatusError):
            status = error.status_code
            request_id = error.request_id
            message = error.message

            if status in (401, 403):
                return _errors.AuthenticationFailed(message, status_code=status, request_id=request_id, details=details)

            if status == 429:
                return _errors.RateLimited(
                    message, retry_after=self._retry_after(error), status_code=status, request_id=request_id)

            if status == 400 and 'anthropic-beta' in message:
                return _errors.BetaNotAvailable(message, status_code=status, request_id=request_id, details=details)

            if status in (400, 404, 413, 422):
                return _errors.BadRequest(message, status_code=status, request_id=request_id, details=details)

            if status >= 500:
                return _errors.ServiceUnavailable(message, status_code=status, request_id=request_id, details=details)

            return _errors.ClaudeError(message, status_code=status, request_id=request_id, details=details)

        if isinstance(error, anthropic.APITimeoutError):
            return _errors.ServiceUnavailable('the request timed out', details=details)

        if isinstance(error, anthropic.APIConnectionError):
            return _errors.ServiceUnavailable(str(error) or 'connection failed', details=details)

        return _errors.ClaudeError(f'{type(error).__name__}: {error}', details=details)

    @_check_types.do
    def _retry_after(self, error: Any) -> float | None:
        """
        Read the ``retry-after`` header of a failed request.

        :param error: An SDK status error.
        :type error: Any

        :returns: Seconds to wait, or ``None`` when the header is absent or is
                  not a number.
        :rtype: float | None
        """

        value = error.response.headers.get('retry-after')
        if value is None:
            return None

        try:
            return float(value)
        except ValueError:
            return None
