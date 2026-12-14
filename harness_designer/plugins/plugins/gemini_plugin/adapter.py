# © 2025-2026 Kevin G. Schlosser

"""``GeminiPlugin``: Google's Gemini as an ``AIBase`` backend, on the ``google-genai`` SDK.

A Session keeps its own history (a list of ``Content``); a Job is one or more requests: the model
answers, asks for tools, the tools run here, the results go back, until it answers in text. The
tool loop is written by hand (the SDK's automatic function calling is switched off) so it can be
cancelled, can report progress and can let a tool ask the user. A Job's turn is added to the history
only when it finished, so a cancelled ("Send now") or failed attempt leaves the history as it was.
Requests go one at a time, with an optional pause between them: the free tier has small
requests-per-minute limits. A rate limit is reported, not retried behind the user's back.
"""

from typing import Any

import json
import threading
import time

from google import genai
from google.genai import errors as _genai_errors
from google.genai import types as _types

from . import errors as _errors
from . import keys as _keys
from . import settings as _settings
from ... import plugin as _plugin
from ...ai import cancel as _ai_cancel
from ...ai import job as _ai_job
from ...ai import messages as _ai_messages
from ...ai import session as _ai_session
from .... import check_types as _check_types


# The model asking for tools round after round without answering is stopped here.
MAX_ROUNDS = 25

# A tool result longer than this is cut (the model is told): a runaway result fills the context window.
MAX_TOOL_RESULT_CHARS = 60_000


class GeminiPlugin(_plugin.Plugin, _plugin.AIPlugin):
    """
    Google's Gemini as an ``AIBase`` backend: it runs its Sessions' Jobs on
    Gemini.

    Each Session has its own history. A turn is added to it only when it
    finished.
    """

    def __init__(self):
        """
        Set up the plugin; SDK clients are made on first use.
        """

        self._lock = threading.RLock()
        self._request_lock = threading.Lock()
        self._last_request = 0.0
        self._key_store = _keys.GeminiKeyStore()
        self._clients: dict[str, genai.Client] = {}
        self._histories: dict[_ai_session.Session, list[_types.Content]] = {}

        # What the user said to a Job that was running ("Send now"), by Job: the retry sends the
        # instruction again with these folded in (the cancelled attempt was never added to the history).
        self._steered: dict[_ai_job.Job, list[str]] = {}

    @_check_types.do
    def _run(self, session: _ai_session.Session, job: _ai_job.Job, cancel: _ai_cancel.CancelToken) -> None:
        """
        Carry out one Job: request, run tools, repeat until Gemini answers in
        text.

        The turn is added to the Session's history only when it finished, so a
        cancelled ("Send now") or failed attempt leaves the history as it was. A
        message steered into a running Job is remembered for the retry.
        ``job.on_usage`` and ``job.on_complete`` are called at the end.

        :param session: Session the Job belongs to.
        :type session: :class:`~harness_designer.plugins.ai.session.Session`

        :param job: The Job to carry out.
        :type job: :class:`~harness_designer.plugins.ai.job.Job`

        :param cancel: Token of this attempt.
        :type cancel: :class:`~harness_designer.plugins.ai.cancel.CancelToken`

        :raises harness_designer.plugins.ai.cancel.Cancelled:
            If the attempt was cancelled.
        :raises harness_designer.plugins.plugins.gemini_plugin.errors.GeminiError:
            If there is no key, a request fails, the model keeps asking for
            tools or a structured answer is not valid JSON.
        """

        steer = session.take_steer_message()

        if steer is not None:
            with self._lock:
                self._steered.setdefault(job, []).append(steer)

        settings = _settings.load()
        client = self._client_for_key()
        config = self._config_for(session, settings)
        handlers = {tool.name: tool.handler for tool in session.tools}
        history = self._history_for(session)
        keep_steered = False

        turn = [_types.Content(role='user', parts=[_types.Part(text=self._content_for(job))])]
        input_tokens = 0
        output_tokens = 0
        text = ''

        try:
            for _ in range(MAX_ROUNDS):
                parts, round_in, round_out = self._request(client, settings, history + turn, config, job, cancel)
                input_tokens += round_in
                output_tokens += round_out
                turn.append(_types.Content(role='model', parts=parts))

                calls = [part.function_call for part in parts if part.function_call is not None]

                if not calls:
                    text = ''.join(part.text for part in parts if part.text and not part.thought)
                    break

                turn.append(_types.Content(role='user', parts=self._run_tools(calls, handlers, job, cancel)))
            else:
                raise _errors.ToolLoopLimit(
                    f'Gemini asked for tools {MAX_ROUNDS} times without answering, so it was stopped.')
        except _ai_cancel.Cancelled as err:
            keep_steered = err.reason == _ai_cancel.REASON_STEER
            raise
        finally:
            if not keep_steered:
                with self._lock:
                    self._steered.pop(job, None)

        data = None

        if session.output_schema is not None:
            try:
                data = json.loads(text)
            except ValueError as err:
                raise _errors.InvalidStructuredReply('Gemini was asked for JSON and did not answer in valid JSON.', text) from err

        history.extend(turn)
        job.on_usage(input_tokens + output_tokens, None)
        job.on_complete(_ai_messages.Result(
            text=text,
            data=data,
            model=settings.model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_cost=None
        ))

    @_check_types.do
    def _request(
        self,
        client: genai.Client,
        settings: _settings.GeminiSettings,
        contents: list[_types.Content],
        config: _types.GenerateContentConfig,
        job: _ai_job.Job,
        cancel: _ai_cancel.CancelToken
    ) -> tuple[list[_types.Part], int, int]:
        """
        Make one streamed request.

        Requests go one at a time under a lock, spaced by the configured pause.
        Text is passed to ``job.on_text`` as it arrives, and cancellation is
        checked between chunks.

        :param client: SDK client to use.
        :type client: :class:`~google.genai.Client`

        :param settings: The plugin's settings.
        :type settings: :class:`~harness_designer.plugins.plugins.gemini_plugin.settings.GeminiSettings`

        :param contents: History plus the current turn.
        :type contents: list[:class:`~google.genai.types.Content`]

        :param config: Request configuration.
        :type config: :class:`~google.genai.types.GenerateContentConfig`

        :param job: Job that receives the streamed text.
        :type job: :class:`~harness_designer.plugins.ai.job.Job`

        :param cancel: Token that stops the request.
        :type cancel: :class:`~harness_designer.plugins.ai.cancel.CancelToken`

        :returns: The model's parts, the tokens sent and the tokens received
                  (which include thinking tokens).
        :rtype: tuple[list[:class:`~google.genai.types.Part`], int, int]

        :raises harness_designer.plugins.plugins.gemini_plugin.errors.GeminiError:
            If the API reports an error.
        """

        parts: list[_types.Part] = []
        usage = None

        with self._request_lock:
            self._pace(settings, cancel)

            try:
                for chunk in client.models.generate_content_stream(model=settings.model, contents=contents, config=config):
                    cancel.raise_if_cancelled()

                    if chunk.usage_metadata is not None:
                        usage = chunk.usage_metadata

                    if not chunk.candidates:
                        continue

                    content = chunk.candidates[0].content

                    if content is None or not content.parts:
                        continue

                    for part in content.parts:
                        self._add_part(parts, part)

                        if part.text and not part.thought:
                            job.on_text(part.text)
            except _genai_errors.APIError as err:
                raise self._translate(err) from err
            finally:
                self._last_request = time.monotonic()

        sent = 0
        received = 0

        if usage is not None:
            sent = usage.prompt_token_count or 0
            received = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)

        return parts, sent, received

    @staticmethod
    @_check_types.do
    def _add_part(parts: list[_types.Part], part: _types.Part) -> None:
        """
        Append a part, joining it to the one before when both are plain text.

        Streaming sends text in pieces.

        :param parts: Parts collected so far; changed in place.
        :type parts: list[:class:`~google.genai.types.Part`]

        :param part: The part that just arrived.
        :type part: :class:`~google.genai.types.Part`
        """

        if parts and GeminiPlugin._is_plain_text(parts[-1]) and GeminiPlugin._is_plain_text(part):
            parts[-1].text += part.text
            return

        parts.append(part)

    @staticmethod
    @_check_types.do
    def _is_plain_text(part: _types.Part) -> bool:
        """
        Whether a part is nothing but text.

        A part with a thought signature (or a thought, or a call) must stay as
        the model sent it.

        :param part: The part to check.
        :type part: :class:`~google.genai.types.Part`

        :returns: ``True`` for plain text.
        :rtype: bool
        """

        # A part with a thought signature (or a thought, or a call) must stay as the model sent it.
        return (
            part.text is not None and
            not part.thought and
            part.thought_signature is None and
            part.function_call is None
        )

    @_check_types.do
    def _pace(self, settings: _settings.GeminiSettings, cancel: _ai_cancel.CancelToken) -> None:
        """
        Wait out ``min_interval_seconds`` since the last request.

        The wait ends early if the token is cancelled.

        :param settings: The plugin's settings.
        :type settings: :class:`~harness_designer.plugins.plugins.gemini_plugin.settings.GeminiSettings`

        :param cancel: Token that stops the wait.
        :type cancel: :class:`~harness_designer.plugins.ai.cancel.CancelToken`

        :raises harness_designer.plugins.ai.cancel.Cancelled:
            If the token is cancelled.
        """

        remaining = settings.min_interval_seconds - (time.monotonic() - self._last_request)

        if remaining > 0:
            cancel.wait(remaining)

        cancel.raise_if_cancelled()

    @_check_types.do
    def _run_tools(
        self,
        calls: list[_types.FunctionCall],
        handlers: dict[str, Any],
        job: _ai_job.Job,
        cancel: _ai_cancel.CancelToken
    ) -> list[_types.Part]:
        """
        Run the tools the model asked for.

        A tool that raises, or does not exist, is reported to the model as an
        error; cancellation is passed on. ``job.on_tool`` is told about each
        one.

        :param calls: Function calls of the reply.
        :type calls: list[:class:`~google.genai.types.FunctionCall`]

        :param handlers: Tool handlers by tool name.
        :type handlers: dict[str, Any]

        :param job: Job that is told about each tool.
        :type job: :class:`~harness_designer.plugins.ai.job.Job`

        :param cancel: Token checked before each tool.
        :type cancel: :class:`~harness_designer.plugins.ai.cancel.CancelToken`

        :returns: One function response part per call.
        :rtype: list[:class:`~google.genai.types.Part`]
        """

        parts = []

        for call in calls:
            cancel.raise_if_cancelled()

            arguments = dict(call.args or {})
            handler = handlers.get(call.name)
            is_error = False

            if handler is None:
                result = f'There is no tool called {call.name!r}.'
                is_error = True
            else:
                try:
                    result = self._result_text(handler(arguments))
                except _ai_cancel.Cancelled:
                    raise
                except Exception as err:
                    result = f'{type(err).__name__}: {err}'
                    is_error = True

            job.on_tool(call.name, arguments, result, is_error)

            key = 'result'

            if is_error:
                key = 'error'

            parts.append(_types.Part(function_response=_types.FunctionResponse(
                id=call.id, name=call.name, response={key: result})))

        return parts

    @staticmethod
    @_check_types.do
    def _result_text(value) -> str:
        """
        Turn a tool handler's return value into the text sent back to the model.

        A string is used as it is, anything else is written as JSON, and a
        result longer than ``MAX_TOOL_RESULT_CHARS`` is cut, with a note saying
        so.

        :param value: What the handler returned.
        :type value: 

        :returns: The text.
        :rtype: str
        """

        if isinstance(value, str):
            text = value
        else:
            text = json.dumps(value, ensure_ascii=False, default=str)

        if len(text) > MAX_TOOL_RESULT_CHARS:
            text = text[:MAX_TOOL_RESULT_CHARS] + f'\n[result cut: {len(text) - MAX_TOOL_RESULT_CHARS} more characters]'

        return text

    @_check_types.do
    def _config_for(self, session: _ai_session.Session, settings: _settings.GeminiSettings) -> _types.GenerateContentConfig:
        """
        Build the request configuration of a Session.

        The SDK's automatic function calling is switched off.

        :param session: Supplies the system prompt, tools and output schema.
        :type session: :class:`~harness_designer.plugins.ai.session.Session`

        :param settings: The plugin's settings.
        :type settings: :class:`~harness_designer.plugins.plugins.gemini_plugin.settings.GeminiSettings`

        :returns: The configuration.
        :rtype: :class:`~google.genai.types.GenerateContentConfig`
        """

        config = _types.GenerateContentConfig(
            system_instruction=session.system,
            max_output_tokens=settings.max_output_tokens,
            automatic_function_calling=_types.AutomaticFunctionCallingConfig(disable=True)
        )

        if session.tools:
            config.tools = [_types.Tool(function_declarations=[
                _types.FunctionDeclaration(
                    name=tool.name,
                    description=tool.description,
                    parameters_json_schema=tool.input_schema
                )
                for tool in session.tools
            ])]

        if session.output_schema is not None:
            config.response_mime_type = 'application/json'
            config.response_json_schema = session.output_schema

        return config

    @_check_types.do
    def _content_for(self, job: _ai_job.Job) -> str:
        """
        Return the Job's instruction with anything added while it ran folded in.

        :param job: The Job.
        :type job: :class:`~harness_designer.plugins.ai.job.Job`

        :returns: The text to send.
        :rtype: str
        """

        with self._lock:
            added = list(self._steered.get(job, []))

        content = job.instruction

        for message in added:
            content += '\n\nThe user added this while you were working:\n' + message

        return content

    @_check_types.do
    def _client_for_key(self) -> genai.Client:
        """
        Return the SDK client for the stored key.

        There is one per key; a changed key gets a new one.

        :returns: The client.
        :rtype: :class:`~google.genai.Client`

        :raises harness_designer.plugins.plugins.gemini_plugin.errors.NoApiKeyError:
            If no key is stored.
        """

        key = self._key_store.get_key()

        if key is None:
            raise _errors.NoApiKeyError()

        with self._lock:
            client = self._clients.get(key)

            if client is None:
                self._clients.clear()
                client = genai.Client(api_key=key)
                self._clients[key] = client

            return client

    @_check_types.do
    def _history_for(self, session: _ai_session.Session) -> list[_types.Content]:
        """
        Return the Session's history, creating it on first use.

        Histories of closed Sessions are dropped here.

        :param session: The Session.
        :type session: :class:`~harness_designer.plugins.ai.session.Session`

        :returns: The history list itself.
        :rtype: list[:class:`~google.genai.types.Content`]
        """

        with self._lock:
            for closed in [known for known in self._histories if known.is_closed]:
                del self._histories[closed]

            return self._histories.setdefault(session, [])

    @staticmethod
    @_check_types.do
    def _translate(err: _genai_errors.APIError) -> _errors.GeminiError:
        """
        Turn the SDK's error into one of this plugin's, with a message to act
        on.

        :param err: The SDK's error.
        :type err: :class:`~google.genai.errors.APIError`

        :returns: The matching error.
        :rtype: :class:`~harness_designer.plugins.plugins.gemini_plugin.errors.GeminiError`
        """

        code = err.code
        details = str(err)

        if code in (401, 403):
            return _errors.AuthenticationFailed('Google did not accept the API key. Check it in the Gemini settings.', details)

        if code == 429:
            return _errors.RateLimited(
                'A Gemini rate or daily limit was reached (the free tier has small ones). Wait a while, '
                'raise the pause between requests in the Gemini settings, or pick another model.', details)

        if code is not None and code >= 500:
            return _errors.ServiceUnavailable('Gemini is overloaded or down right now. Try again in a moment.', details)

        return _errors.BadRequest(f'Gemini refused the request: {err.message}', details)
