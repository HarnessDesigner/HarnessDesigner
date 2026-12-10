# © 2025-2026 Kevin G. Schlosser

"""``ClaudePlugin``: Claude as an ``AIBase`` backend, a thin adapter over ``claude_ai``.

A Session maps onto one ``claude_ai.Conversation`` (append-only: system prompt, tools and output
schema are fixed when the Session is created, history only grows); a Job is one ``send()`` on it.
The Claude client, its key store and its settings are the ones the rest of the application uses, so
there is one key and one model choice for everything.
"""

import threading

from ... import plugin as _plugin
from ...ai import cancel as _ai_cancel
from ...ai import job as _ai_job
from ...ai import messages as _ai_messages
from ...ai import session as _ai_session
from .. import claude_ai as _claude
from .... import check_types as _check_types


class ClaudePlugin(_plugin.Plugin, _plugin.AIPlugin):
    """Runs the Jobs of its Sessions on Claude."""

    def __init__(self):
        self._lock = threading.RLock()
        self._client: _claude.ClaudeClient | None = None
        self._conversations: dict[_ai_session.Session, _claude.Conversation] = {}

        # What the user said to a Job that was running ("Send now"), by Job: a cancelled send leaves
        # Claude's history as it was, so the retry sends the instruction again with these folded in.
        self._steered: dict[_ai_job.Job, list[str]] = {}

    @_check_types.do
    def _run(self, session: _ai_session.Session, job: _ai_job.Job, cancel: _ai_cancel.CancelToken) -> None:
        steer = session.take_steer_message()

        if steer is not None:
            with self._lock:
                self._steered.setdefault(job, []).append(steer)

        conversation = self._conversation_for(session)
        content = self._content_for(job)

        token = _claude.CancelToken()
        cancel.add_callback(token.cancel)
        keep_steered = False

        try:
            response = conversation.send(content, on_text=job.on_text, on_tool=job.on_tool, cancel=token)
        except _claude.Cancelled as err:
            # claude_ai's own cancellation, turned back into the contract's (with the reason the
            # Session cancelled for: "Send now" retries this Job, closing does not).
            reason = cancel.reason

            if reason is None:
                reason = _ai_cancel.REASON_CLOSE

            keep_steered = reason == _ai_cancel.REASON_STEER
            raise _ai_cancel.Cancelled(reason) from err
        finally:
            cancel.remove_callback(token.cancel)

            if not keep_steered:
                with self._lock:
                    self._steered.pop(job, None)

        usage = response.usage
        job.on_usage(usage.input_tokens + usage.output_tokens, None)
        job.on_complete(_ai_messages.Result(
            text=response.text,
            data=response.data,
            model=response.model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            estimated_cost=response.estimated_cost
        ))

    @_check_types.do
    def _content_for(self, job: _ai_job.Job) -> str:
        """The Job's instruction, with whatever the user added while it was running folded in."""

        with self._lock:
            added = list(self._steered.get(job, []))

        content = job.instruction

        for message in added:
            content += '\n\nThe user added this while you were working:\n' + message

        return content

    @_check_types.do
    def _get_client(self) -> _claude.ClaudeClient:
        with self._lock:
            if self._client is None:
                self._client = _claude.ClaudeClient()

            return self._client

    @_check_types.do
    def _conversation_for(self, session: _ai_session.Session) -> _claude.Conversation:
        """The Session's Conversation, made from the Session's system prompt, tools and output schema on first use."""

        with self._lock:
            for closed in [known for known in self._conversations if known.is_closed]:
                del self._conversations[closed]

            conversation = self._conversations.get(session)

            if conversation is None:
                tools = [
                    _claude.Tool(
                        name=tool.name,
                        description=tool.description,
                        input_schema=tool.input_schema,
                        handler=tool.handler,
                        strict=tool.strict
                    )
                    for tool in session.tools
                ]

                conversation = self._get_client().conversation(
                    system=session.system,
                    tools=tools,
                    topic=session.name,
                    output_schema=session.output_schema
                )
                self._conversations[session] = conversation

            return conversation
