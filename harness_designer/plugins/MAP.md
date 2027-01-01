## FILES

#### PLUGIN_DESIGN.md

The full design document for this package (the user's plugin spec of 2026-11-19/20: one folder per plugin, a plugin file read twice — discovery stops at `RegisterPlugin(...)` by raising, activation installs the libraries and loads the rest — `Plugin` + optional category mixins, `plugin_type` in the registration, the container, library install without a child process) — read before adding a plugin type or changing the loader.

#### __init__.py

The plugin API a plugin reaches through `import harness_designer` -> `harness_designer.plugins.<name>`: `RegisterPlugin`, `Requirement`, `Plugin` + the mixins `AIPlugin` / `DatabasePlugin` / `ScraperPlugin` / `UIPlugin`, `PluginContainer`, `PluginLoader`, `PluginManager`, `get_container(s)`, `get_plugins`, `plugin_type_names`, `load_settings` / `save_settings`, the `PLUGIN_TYPE_*` bits, the UI helper classes (`PluginAction`, `PluginSeparator`, `PluginSubMenu`, `PluginMenu`, `PluginContextMenu`, `PluginToolbar`, `PluginSettingsPage`) and the `MENU_*` / `VIEW_*` / `CONTEXT_TARGETS` constants. Importing it pulls in `ai` and through it `app` (`ai/job.py`); checked both orders (`plugins` first, `ui` first) against a cycle.

#### container.py

`PluginContainer` (registration data + `classes` / `instances` / `module` / `error` / `active`; `plugin_type` = what the plugin DECLARED in `RegisterPlugin`, so known before activation; `classes_plugin_type` = OR of its classes'; `classes_of(category)`), `PluginRegistered` (the exception that stops the first read of a plugin file), the LOAD CONTEXT (`loading(container, discovering=, progress=)` holds a lock and sets one module-level slot while a plugin module is read; `current_context()`; `class_defined`, called by `Plugin.__init_subclass__`, does nothing outside it), and the registry of DISCOVERED plugins (`add_to_registry` / `get_container` / `get_containers(plugin_type, active=)`). `class_defined` ignores `_`-named classes and classes whose `__module__` is not the plugin's (or its submodules'), and raises for a class defined before `RegisterPlugin`. Must not import `register` (it imports this module). `PluginLoadError`. **(2026-11-22)** `PluginContainer(folder=..., ...)`: `folder` is the folder name (it only names the module); `plugin_id` is a PROPERTY = the registration's GUID, or the folder name while the plugin has not registered (a failed one). The registry is keyed by GUID.

#### libraries.py

`Requirement` (subclass with `import_name` + `package` class attributes; validated at class creation), `LibraryInstallError`, and the install: `libs_dir()` = `<appdata>/plugin_libs`, APPENDED to `sys.path` (`add_to_path()`) so a bundled package always wins; `is_installed` / `missing` via `importlib.util.find_spec` on the full dotted name; `ensure(requirements, base_dir, progress)` = in-process `pip download` of wheels into `<appdata>/plugin_wheels/download` (installed versions as constraints first), then `_unpack` by this module. **Never run `pip install` in the application's process** (2026-12-27): it leaves an unremovable import audit hook (later imports warn, and raise from pip 26.3), `--target` silently skips a folder that exists (a second package under `google/` is lost), and it moves files out of a `mkdtemp` folder with its admin/owner-only permissions (what an elevated run installed, a normal run could not read). `_unpack` merges folders, removes another version by its `RECORD`, skips a distribution whose `RECORD` files all exist (so a damaged one is redone) and writes `RECORD` last. **Restart:** if an install would replace an imported module, the wheels wait in `plugin_wheels/waiting-<time>`, `ensure` raises with a "restart" message and `add_to_path()` unpacks them at the next start before appending the path. No child process: `--only-binary=:all:`, a source folder / archive / VCS URL refused up front (`_check_specs`), pip's user-agent probe and keyring CLI fallback switched off while it runs (`_no_child_processes`). Under a lock; then every `import_name` must import. A relative `package` path counts as a path only if it exists in the plugin's folder. pip's output goes to stderr (the log), not into the error text. Worker thread only. NOT checked in the frozen app. No `sys.executable` swap here (unlike `builder/scripts/bootstrap.py`): nothing needs the interpreter.

#### loader.py

`PluginLoader`: `_folders` keeps only folders whose `__init__.py` has a top-level `RegisterPlugin(...)` statement, found by parsing it with `ast` (nothing is run): any other package in a plugins folder (`claude_ai/`, a helper package) is left alone, not imported and not an error (`_declares_plugin`; a file that does not parse still counts, so the import reports the syntax error). A folder whose name starts with `_` is skipped too. `discover()` / `discover_folder(folder, trusted=)` read each plugin file up to `RegisterPlugin(...)` (which raises `PluginRegistered`) and list those that registered (nothing installed, the half-read module dropped from `sys.modules`); `activate(container)` reads the file again (libraries installed, rest of the file loads), checks the classes' categories equal the declared `plugin_type`, constructs every class (`cls()`) into `container.instances` and sets `registration.plugin` to the first. Walks the bundled `plugins/plugins/` (trusted, imported by dotted name `harness_designer.plugins.plugins.<folder>`) then `<appdata>/plugins/` (user plugins: `<folder>/__init__.py` loaded by path as `harness_designer_plugin_<folder>` with the folder as its search path). Only sub-directories holding an `__init__.py` count; `_` and `.` names are skipped. Never raises for a broken plugin (`container.error`, traceback logged, modules dropped; a failed activation stays listed and can be retried); `activate` of a container it did not list is a `ValueError`. No `confirm` callback: the selection dialog is the consent. `ui/plugin_host.py` (through `PluginManager`) is what calls the loader in the application. **(2026-11-22)** A plugin already discovered is recognised by its folder PATH (not its id). Two plugins with the same GUID: the first discovered wins (the application's own are read first) and the other is listed as failed (`its plugin id ... is already used by the plugin in ...`). A renamed folder keeps its id.

#### manager.py

`PluginManager(post, progress)` (2026-11-20), Qt-free: `discover()` (lists the plugins, keeps the ones whose registration could not be read in `failed`), `containers(active=)`, `enabled()` / `set_enabled(ids)` (`Config.plugins.enabled`), `enabled_containers()` and `activate(containers, on_done)`, which runs `PluginLoader.activate` for each not-yet-active, not-already-busy plugin one after another on ONE daemon worker thread, hands each result back with `post(on_done, container)` (`post` = `app.CallAfter`; the loader's install progress goes the same way) and never lets an exception end the thread. Owned by `ui/plugin_host.py`. **(2026-11-22)** `discover()` ends with `_migrate_folder_ids()`: what an older version saved under a FOLDER name (`Config.plugins.enabled`, the keys of `Config.plugins.settings`) is re-keyed to the plugin's GUID, once a folder name belongs to exactly one listed plugin; the pseudo id `application` and ids of plugins that are not installed are left as they are.

#### plugin.py

`Plugin` base (a plugin class MUST derive from it) and the category MIXINS `AIPlugin(AIBase)`, `DatabasePlugin`, `ScraperPlugin`, `UIPlugin` (optional, stackable; 3D / schematic / pegboard mixins not written yet, their `PLUGIN_TYPE_*` bits exist). Each mixin declares its bit; `Plugin.__init_subclass__` ORs the `plugin_type` of every class in the MRO and reports the class to `container.class_defined` (a mixin alone is never reported: it does not derive from `Plugin`). No metaclass.

#### project_plugins.py

(2026-11-22) What a project says about its plugins, Qt-free and database-free: `Listed(plugin_id, name, version, required)`, `State` (`ACTIVE`, `ON` = turned on and still loading, `OFF`, `ERROR`, `MISSING`), `PluginStatus` (`version_differs`, `unmet`), `installed(containers)`, `evaluate(listed, containers, enabled)` and `unmet(statuses)` = the entries marked `required` that are MISSING / OFF / ERROR here. A plugin is a helper unless marked; nothing refuses to open a project. `handlers/project_plugins_handler.py` reads and writes the project's rows. Checked on a private SQLite file (`D:\harness_designer_tmp\scripts\project_plugins_check.py`); the project open / create path was NOT run in the app.

#### storage.py

`load_settings(plugin_id)` / `save_settings(plugin_id, values)` (2026-11-21): a plugin's own settings (plain JSON values) in `Config.plugins.settings`, one dict keyed by plugin id; a NEW dict is assigned on save (changing the stored one in place would not reach the database). Never a secret: API keys stay in the system credential store. Used by `plugins/plugins/gemini_plugin/settings.py`. (2026-11-22) The key is the plugin's GUID.

#### ui_elements.py

The Qt-free helper classes a plugin uses to add UI: `PluginMenu` (menu bar menu: a `MENU_*` name or a new top-level title), `PluginContextMenu` (an object's right-click menu: a `CONTEXT_TARGETS` key, `VIEW_*` bits), `PluginToolbar` (one per plugin), `PluginSettingsPage` (one per plugin: title + lazy factory for a `PreferencesPage`-like widget), with `PluginAction` / `PluginSeparator` / `PluginSubMenu` as their items. A plugin creates them at module level below `RegisterPlugin(...)`; each attaches itself to the plugin's `RegisterPlugin` slots during an ACTIVATION read only (not during discovery, not outside a load) and validates strictly (a bad one fails the activation, which clears every slot). `CONTEXT_TARGETS` was read off the `*Menu` classes in `objects/objects_*` on 2026-11-20 (the transition's Branch menu is left out: it has no `ObjectBase.is_*`) and has to be kept in step when an object gains or loses a context menu; `ui/plugin_host.py` `_target_of` maps an object to its key through `ObjectBase.is_*`. `ui/plugin_host.py` reads the slots and builds the real menus, toolbar, right-click entries and Preferences page. A settings page factory is called `factory(parent, mainframe)`.

#### register.py

`PLUGIN_TYPE_*` bits (MISC 0, DATABASE, SCRAPER, 3D, SCHEMATIC, PEGBOARD, AI, UI 0x40; `PLUGIN_TYPE_ALL` = every real bit) and `RegisterPlugin` with its metaclass `_RegisterPluginMeta`: the first thing a plugin file calls. In a discovery read it builds the instance, stores it on the plugin's container and raises `PluginRegistered`; in an activation read it installs the missing requirements and returns the stored instance (a second call, or a different name, is a `RuntimeError`; outside a load it is a `RuntimeError`). Fields: name, version, author, description, plugin_type (the ORed categories, validated), license, url, support_url, icon, requirements, and the slots filled in at activation: `config_dialog`, `ui_menus`, `context_menus`, `toolbar` (filled by the `ui_elements` helpers) and `plugin` (per instance); `clear_activation()` resets them (a failed or retried activation). `get_plugins()` = the `RegisterPlugin` of every listed plugin; `PLUGIN_TYPE_NAMES` / `plugin_type_names(bits)` = the labels the Plugins dialog shows (`['General']` for MISC). **Plugin id (2026-11-22):** `RegisterPlugin(plugin_id=...)` is REQUIRED: a GUID the author makes once and never changes (`normalise_plugin_id` = canonical lower-case text; not a GUID or the all-zero one is an error, so the plugin is listed as failed with that reason). It is the plugin's identity everywhere (`registration.plugin_id`, `container.plugin_id`); the activation read checks it is the same one.

## FOLDERS

#### scraper/

The contract and shared machinery of parts provider plugins (2026-11-27): the base classes, the web session, sign-in and credentials -- see `scraper/MAP.md`. `ScraperPlugin` is `ScraperBase` as a mixin. `manager.py` turns the bundled TE provider on by default, once (`Config.plugins.defaults_applied`).

#### ai/

The provider-agnostic AI plugin contract built on top of this framework — see `ai/MAP.md`. `AIPlugin` here is `AIBase` as a mixin; `loader.py`
is wired into the application through `manager.py` and `ui/plugin_host.py` (2026-11-20), so a plugin that is turned on in Settings > Plugins is loaded at start-up.

#### plugins/

Concrete plugin implementations, as distinct from this package's registration framework and `ai/`'s
contract — see `plugins/MAP.md`. Currently holds `claude_ai/`, the former top-level `harness_designer/claude/`
package relocated here. The move (confirmed via `git status` — a clean rename, no content changes) appears to
be a pure relocation so far: `claude_ai/` does not yet subclass `Plugin` or `plugins.ai.base.AIBase`, so despite
its new address it isn't actually wired into this registration framework or the `ai/` contract yet. Don't
assume the relocation alone means it conforms to either.
