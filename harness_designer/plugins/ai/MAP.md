## FILES

#### AI_PLUGIN_DESIGN.md

The full design document for this package — vocabulary (Session/Job/steering), threading model, and the
"asking the user" pattern (which turned out to need no new tracked state once checked against
`../plugins/claude_ai/qt/gui_call.call_in_gui()` — see `../plugins/claude_ai/qt/MAP.md`; this path moved from
`../../claude/qt/` when that package was relocated under `plugins/plugins/claude_ai/`, see `../plugins/MAP.md`).
Read it, and `../PLUGIN_DESIGN.md`
for the generic registration mechanism it sits on top of (but is deliberately NOT inherited from directly —
see `base.py` below), before touching anything here.

#### __init__.py

Re-exports `AIBase`, `Job`, `Session`, `Tool`, `Result`, `CancelToken`, `Cancelled`, `REASON_CLOSE`, `REASON_STEER` from
`base.py`/`job.py`/`messages.py`/`session.py`/`cancel.py`.

#### base.py

`AIBase` — the base a concrete backend subclasses; `plugins.plugin.AIPlugin` is this class as a MIXIN: a backend derives from `Plugin` and `AIPlugin` (optionally more category mixins) below its `RegisterPlugin(...)` call. Owns the
`Session`'s thread and `Job` dispatch (`_session_loop`); `create_session(name=, system=, tools=, output_schema=)` makes the Session; `_run(session, job, cancel)` is the abstract hook a
concrete backend implements: make the real API call(s), run any tool loop, call `job.on_progress`/
`job.on_usage` as it goes, and call `job.on_complete(result)` itself when done. **`_run` must NEVER call
`job.on_error`** — let the error propagate; `_session_loop` is the one place that calls it, so it's only ever
called once. When a Session is steered while `_run` is in flight, `cancel.raise_if_cancelled()` raises
`Cancelled(REASON_STEER)`; `_run` is then called again for the SAME `Job` with a fresh token, and should
call `session.take_steer_message()` near its own start so a retry picks up the folded-in message.

#### cancel.py

`CancelToken`/`Cancelled`, generalized from `../plugins/claude_ai/cancel.py`'s version (formerly
`../../claude/cancel.py` before that package's relocation) one layer up, with a *reason*
(`REASON_CLOSE` — the Session itself is shutting down, stop and do not re-send; `REASON_STEER` — "Send now",
discard the in-flight call and immediately re-send with the folded-in message, the Job keeps running). Plain
Python threads can't be killed from outside, so this cooperative check-then-raise pattern
(`raise_if_cancelled()`) is the only mechanism — a plugin with a real side effect must checkpoint rather than
assume a call runs to completion. A steering cancel must never be reported to a `Job` as an error — only
`_session_loop` calls `on_error`, and only for a genuine failure or a close teardown, never for steering.

#### job.py

`Job` — one instruction a call site hands to an AI `Session`; subclassed by the call site itself, never by a
plugin. `on_progress`/`on_usage` may fire any number of times; exactly one of `on_complete`/`on_error` fires
once, terminal. None of these run on the GUI thread — `call_after(fn, *args)` (forwards to `app.CallAfter`)
is the only sanctioned way a subclass touches a widget. The request is `instruction` (a `str`, the one thing that changes per Job; 2026-11-21, provisional until the first call site migrates);
what stays the same for a whole Session (system prompt, tools, output schema) is given to the Session. Besides
`on_progress`/`on_usage` a Job has `on_text(text)` (streamed answer) and `on_tool(name, arguments, result, is_error)`, both
no-ops by default, so a call site can show what the Qt-facing `ClaudeJob` shows today.

#### messages.py

`Tool` (name, description, JSON-Schema `input_schema`, `handler`, `strict`; validated like `claude_ai`'s) and `Result` (text, data, model, input/output tokens, estimated cost or `None`), the provider-agnostic data a Session is given and a Job's `on_complete` receives (2026-11-21). A plugin converts them to its provider's shapes (`claude_plugin/adapter.py` builds `claude_ai.Tool`s). No SDK, no Qt.

#### session.py

`Session` — one open-ended activity (named from its first message — mechanism not yet built); created with `system`, `tools` and
`output_schema` (fixed for every Job; a provider's append-only conversation is built from them once); holds
history; runs `Job`s one at a time on its own plain `threading.Thread` (never `QThread`). Created by an
`AIBase.create_session()`, never directly; closed only when the user closes the owning dialog, never merely
because a `Job` completed. `steer(message)` is "Send now": cancels whatever call is in flight with
`REASON_STEER` and folds the new message into the SAME `Job` — a genuinely new `Job` only ever comes from an
explicit, distinct user action, never inferred from message content.

**Status** (applies to this whole package, 2026-11-21): `Job`/`Session`/`AIBase`/`CancelToken` are built and logic-checked, and the
first concrete backend exists: `../plugins/claude_plugin/` (Claude, checked with a fake client). No call site uses the contract yet:
the scraper assistant still talks to `claude_ai` directly. There is no Gemini backend. No Qt, no provider SDK is
imported anywhere in this package.

## DESIGN NOTES

Lasting rules and design notes moved here from the repo-root `MEMORY.md` on 2026-11-01 and trimmed the
same day: bug-fix narratives were dropped (git history has them), keeping only what still constrains
the code. Point-in-time -- verify claims against the current code before relying on them.

#### AI plugin contract: `harness_designer/plugins/ai/`; design in `plugins/ai/AI_PLUGIN_DESIGN.md` (started 2026-10-18)
User wants more than one AI backend available (Claude today, Google AI/Gemini next -- free tier, so no cost
outside a Claude subscription, user supplies their own key same as Claude), selectable so the app's two AI call
sites (scraper assistant, concentric twisting) don't need to know which is active. Worked out over a long
conversation: vocabulary (**Session** = one open-ended activity holding history, maps onto `claude.Conversation`/
Google AI's `ChatSession`; **Job** = one instruction, ends `complete`/`error`; **steering** = anything that
continues the current Job rather than starting a new one -- answering a tool's question, or "Send now"
interrupting a running Job -- a genuinely new Job only ever comes from an explicit, distinct user action, never
inferred from message content); threading (one plain Python thread per Session, owned by `AIBase`, no `QThread`,
`app.CallAfter` is always the `Job` subclass's own call); cancellation (`CancelToken` generalized from
`claude/cancel.py`, with a reason so a steering cancel never reports as a Job error). "Asking the user" turned
out to need no new tracked state once checked against what `claude/qt/gui_call.call_in_gui()` already does
(blocks the worker thread, not the GUI thread) -- that's the pattern formalized, not reinvented. Read
`plugins/ai/AI_PLUGIN_DESIGN.md` (and `plugins/PLUGIN_DESIGN.md` for the generic registration mechanism it sits
on, deliberately not inherited from directly -- `_PluginMeta` needs a registration right before every `Plugin`
subclass, which `AIBase` as an abstract intermediate base can't supply) in full before touching anything under
`plugins/`, and add new decisions THERE, not here. User is building a settings-panel base class for plugins in
parallel (not done here). Status: `Job`/`Session`/`AIBase`/`CancelToken` built and logic-checked with a
throwaway script (deleted after, not committed -- "Do not write unit tests" applies here too); no concrete
backend (Claude, Google AI) wired to it yet, and `claude/` itself is untouched by this work.
