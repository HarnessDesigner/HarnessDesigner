## FILES

#### __init__.py

The plugin's entry point, read by `PluginLoader` (twice: discovery stops at `RegisterPlugin(...)`, activation loads the rest). Declares the `anthropic==1.15.0` requirement (the version the application itself pins; already installed in the app, so activation normally installs nothing), `RegisterPlugin(name='Claude', plugin_type=PLUGIN_TYPE_AI, ...)` and, below it, imports `adapter` and `settings_page` and creates the `PluginSettingsPage('Claude', ...)`. `license`, `url` and `support_url` are placeholders (the project's license is being changed, see `MEMORY.md`).

#### adapter.py

`ClaudePlugin(Plugin, AIPlugin)` (2026-11-21): Claude as an `AIBase` backend, a thin adapter over `../claude_ai`. A Session maps onto one `claude_ai.Conversation`, made from the Session's `system` / `tools` / `output_schema` on first use (append-only, as `claude_ai` requires) and forgotten once the Session is closed; a Job is one `Conversation.send(job.instruction, on_text=job.on_text, on_tool=job.on_tool, cancel=...)`. The contract's `CancelToken` is bridged to `claude_ai`'s with `add_callback`; `claude_ai.Cancelled` comes back as the contract's `Cancelled(reason)`. "Send now": `take_steer_message()` is stored per Job and the retry sends the instruction again with the message folded in (a cancelled `send()` leaves Claude's history as it was). Other `ClaudeError`s propagate, so `AIBase._session_loop` calls `job.on_error` once. `on_usage(tokens, None)` and `on_complete(ai.Result)` are called at the end (`claude_ai` has no per-round usage callback). The client is `claude_ai.ClaudeClient()`, so the one key and one set of settings are shared with the scraper assistant. Checked with a fake client (streaming, tools, steering, errors, close); NEVER run against the real API or the real key store.

#### settings_page.py

`ClaudeSettingsPage`: the plugin's page under Preferences > Plugins: a short text and a button that opens the existing `claude_ai/qt/key_dialog.ApiKeyDialog` (key, model, effort, Test). The dialog saves what it edits itself, so `apply()` reports nothing.

## FOLDERS

None.
