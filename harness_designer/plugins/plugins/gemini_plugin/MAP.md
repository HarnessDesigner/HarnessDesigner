## FILES

#### __init__.py

The plugin's entry point (read twice by `PluginLoader`). Declares the `google-genai>=3.6.1` requirement (the version it was written against; the application does not bundle it, so activating the plugin really installs it, with its dependencies, into `<appdata>/plugin_libs`), `RegisterPlugin(name='Gemini', plugin_type=PLUGIN_TYPE_AI, ...)` and, below it, imports `adapter` / `settings_page` and creates the `PluginSettingsPage('Gemini', ...)`. `license` is a placeholder.

#### adapter.py

`GeminiPlugin(Plugin, AIPlugin)` (2026-11-21): Gemini as an `AIBase` backend on the `google-genai` SDK. A Session keeps its own history (`list[Content]`); a Job loops: stream a request, run the tools the model asked for (the SDK's automatic function calling is OFF so the loop can be cancelled, report progress and let a tool ask the user), send the results back, until it answers in text (cap `MAX_ROUNDS` = 25). A turn is added to the history only when it finished, so a "Send now" retry or a failure leaves it as it was (the retry sends the instruction again with the user's message folded in, as the Claude plugin does). Model parts are kept exactly as received (thought signatures matter for function calling); only adjacent plain text pieces are joined. Requests go ONE AT A TIME under a lock with an optional pause between them (`min_interval_seconds`): the free tier is capped by requests per minute. A 429 is translated and reported, never retried behind the user's back. Cancellation is checked between streamed chunks, not inside a blocked read. Structured output = `response_mime_type` + `response_json_schema`, parsed into `Result.data`. `Result.estimated_cost` is always `None`. Checked with a fake SDK stream (real SDK types) and a REAL wheel-only install of the SDK in a sandbox; NEVER run against Google and never with a real key.

#### errors.py

`GeminiError` (with `user_message` / `details`) and `NoApiKeyError`, `KeyStoreError`, `AuthenticationFailed`, `RateLimited`, `ServiceUnavailable`, `BadRequest`, `InvalidStructuredReply`, `ToolLoopLimit`.

#### keys.py

`GeminiKeyStore`: the user's Google AI key in the system credential store (service `HarnessDesigner`, name `google_ai_api_key`) through `keyring`, with an injectable backend so checks never touch the real store. Deliberately its own copy of the pattern in `../claude_ai/keys.py`: this plugin must not depend on the Claude library.

#### settings.py

`GeminiSettings` (model, max_output_tokens, min_interval_seconds) saved with `plugins.storage` (`Config.plugins.settings['gemini_plugin']`; never the key). `DEFAULT_MODEL = 'gemini-3.5-flash-lite'` was taken from Google's model page ("fastest, most cost-effective" 3.5 model); that the FREE tier includes it was NOT confirmed (the page has no tier column), which is why the settings page can ask Google which models a key may use. A saved value that is not valid is ignored.

#### settings_page.py

`GeminiSettingsPage`, the plugin's page under Preferences > Plugins: key (saved on OK / Apply to the credential store, shown masked, "Remove saved key"), model (editable combo + "List models", which asks Google on its own thread and answers through `app.CallAfter`; the list is not hard-coded), longest answer, pause between requests. `apply()` reports no restart (the next request uses the new values) and shows a warning instead of raising.

## FOLDERS

None.
