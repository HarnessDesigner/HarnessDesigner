## FILES

#### __init__.py

Package init — marks `plugins/plugins/` as the home for concrete plugin implementations, as distinct from `plugins/`'s registration framework and `plugins/ai/`'s provider-agnostic contract.

## FOLDERS

#### _example_plugin/

The user's outline of what a plugin looks like (2026-11-19): a `Requirement` subclass, `RegisterPlugin(...)` (first), then a class deriving from `Plugin` and the `AIPlugin` mixin. Renamed from `example_plugin/` on 2026-11-20, when the loader was wired into the app: a folder starting with `_` is not scanned, so it does not show up in Settings > Plugins (as `example_plugin/` it would have been listed and, if ticked, would have installed `google-genai`). Its `license` / `support_url` / `icon` / `url` are placeholders. Shows `plugin_id=` (2026-11-22); a new plugin makes its own with `python -c "import uuid; print(uuid.uuid4())"`, never copies this one.

#### te_parts/

TE Connectivity Parts (2026-11-27), a parts provider plugin (`ScraperPlugin`), on by default; also the example of one. See `te_parts/MAP.md`. Plugin id `f51bc2f2-fb84-4830-a9e9-d8f89ece0cbc`; never change it.

#### claude_ai/

The Claude API client LIBRARY: the former top-level `harness_designer/claude/` package, relocated here. See `claude_ai/MAP.md`. It is deliberately NOT a plugin entry: the scraper assistant (`scraping/assistant_tools.py`, `scraping/json_extract.py`, `ui/editor_script/*`) imports it directly, and a plugin's `__init__.py` calls `RegisterPlugin` which only works while the loader reads it (and the loader's dotted-name import would clash with the app's own import of the same module). The plugin is the sibling `claude_plugin/`. It is NOT a plugin yet (no `RegisterPlugin`), so the loader's folder check leaves it alone: it is not imported by the plugin scan and does not appear in Settings > Plugins.

#### claude_plugin/

The Claude AI plugin (2026-11-21), the first real plugin: `RegisterPlugin` + `ClaudePlugin(Plugin, AIPlugin)`, an `AIBase` adapter over `claude_ai`, and a Preferences page. See `claude_plugin/MAP.md`. The scraper assistant does NOT go through it yet (it still talks to `claude_ai` directly). Plugin id `0b43ff18-d347-410e-adab-be0ba441ab03` (2026-11-22); never change it.

#### gemini_plugin/

The Gemini AI plugin (2026-11-21): `RegisterPlugin` + `GeminiPlugin(Plugin, AIPlugin)` on the `google-genai` SDK, a key store, settings and a Preferences page. See `gemini_plugin/MAP.md`. The free-tier option for the AI call sites; nothing uses the AI contract yet. Plugin id `c5f5d95e-87fc-4bc4-a7e5-f4c8c01fc098` (2026-11-22), held in `settings.PLUGIN_ID` (the settings are saved under it) and imported by `__init__.py` for `RegisterPlugin`; never change it. Importing `gemini_plugin.settings` alone runs the package `__init__` (a `RuntimeError` outside a load): go through `plugins.load_settings(<guid>)` in a check.
