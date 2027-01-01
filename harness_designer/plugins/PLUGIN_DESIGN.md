# Plugin framework design

`harness_designer/plugins/` is the mechanism every kind of plugin (AI, and later
database/scraper/3D/schematic/pegboard plugins) is built on. This file explains what the classes
here do. Decisions about a specific *kind* of plugin belong in that kind's own subfolder (e.g.
`plugins/ai/AI_PLUGIN_DESIGN.md`, `plugins/scraper/SCRAPER_PLUGIN_DESIGN.md`), not here — this file is only the shared mechanism.

Status (2026-11-20): the two-pass load and the UI helper classes are built, and the loader is wired
into the application (see "Wiring" below): Settings > Plugins, start-up activation of the chosen
plugins on a worker thread, menus / toolbar / right-click entries / Preferences page. Checked with
sandboxed scratch scripts, offscreen, against a stand-in main window; NOT run in the real application.

## What a plugin looks like (the user's spec, 2026-11-19 / 2026-11-20)

Everything a plugin says about itself is Python source; there is no manifest file. One folder per
plugin, its `__init__.py` is the entry point
(`plugins/plugins/example_plugin/__init__.py` is the outline):

```python
import harness_designer


class GenAIRequirement(harness_designer.plugins.Requirement):
    import_name = 'google.genai'
    package = 'google-genai>=1.0'


harness_designer.plugins.RegisterPlugin(      # always first (after the Requirement classes)
    name='Plugin Name', version='1.0.0', author='Plugin Author', description='',
    plugin_type=harness_designer.plugins.PLUGIN_TYPE_AI,
    license='...', url='...', support_url='...', icon='path/to/icon.png',
    requirements=[GenAIRequirement]
)


class ExamplePlugin(harness_designer.plugins.Plugin, harness_designer.plugins.AIPlugin):

    def __init__(self):
        ...
```

## The file is read twice

1. **Discovery** — gives the list of plugins a user picks from, and must not need any third-party
   library, so nothing is installed. The loader imports the plugin's `__init__.py`; the first thing
   that matters in it is `RegisterPlugin(...)`. On this first read the call builds the
   `RegisterPlugin` instance, hands it to the plugin's `PluginContainer` and **raises
   `PluginRegistered`**, which stops the module right there. Nothing below it runs. The loader
   catches the exception, drops the half-read module from `sys.modules` and lists the plugin.
   Everything ABOVE the call does run, so keep that to `import harness_designer` and `Requirement`
   classes. A plugin that never calls `RegisterPlugin` runs to its end during discovery and is then
   reported as an error (Python cannot prevent that; a user plugin's code runs with the app's rights).
2. **Activation** — the user chose the plugin. The loader imports the file again. This time the
   container already holds the registration data, so `RegisterPlugin(...)` raises nothing: it
   installs the missing requirements (below) and returns the stored instance, and the rest of the
   file loads. Every `Plugin` subclass defined below it is added to the container; when the module
   has finished, each is constructed (`cls()`, no arguments, in definition order) into
   `container.instances`, and `registration.plugin` is set to the first instance.
   `RegisterPlugin.config_dialog / ui_menus / context_menus / toolbar` are the slots the UI helper
   classes (below) fill in during this read.

`RegisterPlugin` is a class with a metaclass (`_RegisterPluginMeta.__call__`) that decides which of
the two reads it is in from the loader's *load context*, not from the plugin's name, so two plugins
cannot confuse each other. It only works while the loader is reading a plugin (anything else gets a
`RuntimeError`), and a second call in one read is a `RuntimeError`. On activation the name must be the
one discovery saw.

## Categories: `Plugin` + optional mixins

- A plugin class **must derive from `Plugin`**. `AIPlugin`, `DatabasePlugin`, `ScraperPlugin` and
  `UIPlugin` are **mixins**: optional, and they stack
  (`class X(Plugin, ScraperPlugin, DatabasePlugin)`; order does not matter). Each carries a
  `plugin_type` bit; `Plugin.__init_subclass__` ORs the bits of every mixin in the class's MRO into
  the class's own `plugin_type`. A mixin on its own is not a plugin class (it is never reported to
  the loader). `AIPlugin` is `AIBase` as a mixin.
- The categories go into `RegisterPlugin(plugin_type=...)` as the OR of the `PLUGIN_TYPE_*` bits, so
  the selection dialog can sort and filter by type BEFORE anything is activated
  (`get_containers(plugin_type)`, `container.plugin_type`). `0` (`PLUGIN_TYPE_MISC`) is a plugin
  with no category. Unknown bits are rejected at discovery.
- At activation the OR of the classes' categories (`container.classes_plugin_type`) must equal the
  declared `plugin_type`; a mismatch fails the activation with both values in the message, so the
  list can be trusted.
- The container's classes are the ones defined in the plugin's own module (or submodules) after
  `RegisterPlugin`; a class whose name starts with `_` is skipped, so a plugin may have private
  helpers. A `Plugin` class defined before `RegisterPlugin` is an error.

## Folders, the container, the registry

- The loader walks two places: the application's own `harness_designer/plugins/plugins/` (trusted,
  imported by its dotted name) and `<appdata>/plugins/` (user-added, loaded by file path under the
  module name `harness_designer_plugin_<folder>`, with the folder as its submodule search path so
  `from . import helper` works). Only sub-directories holding an `__init__.py` count; `_` and `.`
  names are skipped.
- `PluginLoader.discover()` returns a `PluginContainer` per folder, failures included (`error` set,
  not listed). Plugins that registered are listed: `get_containers(plugin_type=0, active=None)`,
  `get_container(plugin_id)`, `get_plugins()` (the `RegisterPlugin` instances). Discovery is
  idempotent. The folder name is the `plugin_id`; a name or folder name already used by a listed
  plugin is an error for the later one (the application's own are read first).
- `PluginLoader.activate(container)` does the second read. Never raises for a broken plugin: on
  failure `container.error` says why, `classes` / `instances` / `registration.plugin` are cleared,
  the plugin's modules are dropped and it stays listed (inactive, can be activated again).
  Activating a container the loader did not list is a `ValueError` (a programming error).

## Requirements and library installation

Requirements are `Requirement` subclasses with the class attributes `import_name` (what the plugin
imports; full dotted name, used to see whether it is installed) and `package` (what pip is given: a
name, a version spec, or a path to a `.whl`; a relative path counts as a path only if it exists in
the plugin's folder, so a plugin can ship its own wheel). They are installed by the
activation-time `RegisterPlugin` call, before the plugin's own library imports, so a plugin writes
`RegisterPlugin(...)` first and `import google.genai` after it.

All missing libraries of one plugin are installed together, in two steps (2026-12-27):

1. **pip downloads** the wheels: an in-process `pip._internal.cli.main` call, `pip download`, into
   `<appdata>/plugin_wheels/download`. Versions already in `plugin_libs` are passed as constraints
   first, because other plugins use them; only if that does not resolve are others accepted.
2. **The application unpacks** them into `<appdata>/plugin_libs` itself (`libraries._unpack`):
   folders are merged, files are created in place, another version of the same project is removed
   first (by its `RECORD`), a distribution that is already complete is left alone, and `RECORD` is
   written last. `.data/scripts`, `headers` and `data` are not installed.

`pip install` is **never** run in the application's process. `pip install --target` was used before
and broke in three ways: it adds a `sys.addaudithook` import hook that cannot be removed (every later
import warns, and raises from pip 26.3); it skips a folder that exists already, so a second package in
a shared namespace folder (`google/`) is silently left out; and it moves packages out of a
`tempfile.mkdtemp` folder, whose owner / administrators-only permissions (CPython 3.13+ on Windows)
go along, so what was installed while the application ran elevated cannot be read in a normal run.

**Restart.** An imported library cannot be replaced. If an install would replace one, the wheels are
moved to `plugin_wheels/waiting-<time>`, the activation fails with a message asking for a restart,
and `add_to_path()` unpacks them at the next start before the folder goes on `sys.path`.

**No child process** (a bare `python.exe` in the frozen app has no standard library, so no
`python -m pip`; one lock serialises installs; pip cannot be cancelled once started). Checked by
spying on `subprocess.Popen` / `os.system` around real downloads of wheels from a local folder.
What makes that true:

- **Wheels only.** pip is run with `--only-binary=:all:`, so neither the library nor any of its
  dependencies is built from source. Building is where pip starts child processes (the PEP 517
  build backend runs as `python .../_in_process.py ...`, and an isolated build environment is made
  with another `pip install`), and it cannot be avoided for a source install; so a `package` that is
  an existing folder / source archive, or a VCS URL (`git+...`), is refused before pip runs, with a
  message saying so. A plugin that depends on a package published only as a source distribution
  cannot use it as a `Requirement`; it has to ship a wheel of it (or vendor the code).
- **pip's own side trips are switched off** while it runs (`_no_child_processes`): its user-agent
  probe (`rustc --version` when rustc is on PATH) is replaced by a constant string, which also stops
  pip sending the Python / OS / CI details to the index; and `PIP_KEYRING_PROVIDER=disabled` stops the
  `keyring` command-line fallback. Both are put back afterwards.
- Because no child process is started, the `sys.executable` swap to the bundled `python.exe` that
  `builder/scripts/bootstrap.py` does is not needed here and is not done.
- One remaining child process is not from pip: on Windows, CPython 3.11's `platform.system()` runs
  `ver` once per process (pip's vendored `truststore` calls it at import). The app's own imports
  (pandas) already did it at start-up, and the result is cached for the process, so an install adds
  none. (If a later Python makes that different, a plugin install is where it would show.)

`--prefer-binary` is no longer passed (`--only-binary` replaces it). That folder is APPENDED to
`sys.path`, never prepended, so a package the application bundles always wins over a plugin's copy.
Afterwards every `import_name` must import, otherwise the error names it ("wrong `import_name`?").
Run `activate` on a WORKER thread (pip takes seconds to minutes); `progress` is called on that
thread.

**Consent.** The selection dialog is the consent: discovery gives it the plugin's name, author,
license, URLs and `registration.requirements` (package names), and the loader only activates what
the user picked. There is no second `confirm` callback any more (the first design had one; it would
now be a double prompt). If an extra prompt for user-added plugins is wanted, it belongs in the
dialog.

**What "safe" means here.** Python has no sandbox: a plugin's code runs with the app's full rights.
What the loader guarantees is containment of failures: `discover` / `activate` never raise for a
broken plugin (the failure is logged and returned as `PluginContainer.error`), a failed plugin's
modules (`<name>` and `<name>.*`) are removed from `sys.modules`, and only a plugin whose
registration was read is listed.

Files (all `harness_designer/plugins/`, none import Qt): `register.py` (`PLUGIN_TYPE_*`,
`RegisterPlugin` + its metaclass, `get_plugins`), `plugin.py` (`Plugin`, the category mixins),
`libraries.py` (`Requirement`, install), `container.py` (`PluginContainer`, `PluginRegistered`, the
load context, the registry), `loader.py` (`PluginLoader`), `ui_elements.py` (the UI helper classes).
Import order: `register` -> `container` and `libraries`; `ui_elements` -> `container`; `container` must
not import `register`.

## UI elements and settings pages (helper classes, user's choice 2026-11-20)

`ui_elements.py` holds helper classes that only DESCRIBE UI (no Qt is imported, no widget is
made). A plugin creates them at module level, below its `RegisterPlugin(...)` call and next to its
classes; while the loader activates the plugin each one adds itself to the plugin's
`RegisterPlugin` instance. (Discovery never reaches them: that read stops at `RegisterPlugin`. Created
outside a load, e.g. in a plugin's constructor, a description is just an object, attached to nothing.)

| Helper | Fills | Notes |
|---|---|---|
| `PluginMenu(menu, items)` | `registration.ui_menus` (list) | `menu` is a `MENU_*` name (`file edit view database settings window help`, the classes in `ui/system_menu/`) or any other text = a new top-level menu with that title |
| `PluginContextMenu(target, items, views=None)` | `registration.context_menus` (list) | `target` is a key of `CONTEXT_TARGETS` (object kind -> the `VIEW_*` editors where its right-click menu exists, read off the `*Menu` classes 2026-11-20); `views` ORs `VIEW_3D / VIEW_SCHEMATIC / VIEW_PEGBOARD`, default = all of the object's; asking for an editor it has no menu in is an error |
| `PluginToolbar(title, items)` | `registration.toolbar` | one per plugin; actions and separators only |
| `PluginSettingsPage(title, factory)` | `registration.config_dialog` | one per plugin; its page in Settings > Preferences under "Plugins" |

Items are `PluginAction(text, callback, *, icon, tooltip, shortcut, checkable, checked, enabled)`,
`PluginSeparator()` and (menus only) `PluginSubMenu(title, items)`. `callback()` runs on the GUI
thread (a checkable action passes its new state); `icon` is an application icon name or a file in the
plugin's folder (made absolute). The factory of a settings page is `factory(parent)` -> an object of the
kind of `ui/dialogs/preferences/page_base.PreferencesPage` (a widget with `apply() -> list[str]` that
writes its settings and returns the labels of those needing a restart); it is called lazily on the GUI
thread when the page is first opened, and normally is the page class itself. The plugin's own module
imports Qt, never `ui_elements`. A first-run "set up" dialog (an API key) is a button on that page or a
`PluginAction` that opens it. Validation is strict and fails the activation with the reason (unknown
target, unavailable view, second toolbar/page, non-callable callback, empty item list, wrong item type);
a failed activation clears every slot (`RegisterPlugin.clear_activation()`).

The application side is `ui/plugin_host.py` (see "Wiring" below). Docks and dialogs other than the
settings page are not described: an action's callback can open any of them.
Also open: where a plugin keeps its own settings (a scoped part of `Config` / the config database).

## Wiring (2026-11-20)

- **Start-up.** `MainFrame.__init__` makes `ui/plugin_host.PluginHost` right after the menu bar
  (splash text "Loading plugins...") and calls `start()`: `PluginManager.discover()` on the GUI thread
  (reads each plugin up to `RegisterPlugin`, installs nothing), then `PluginManager.activate()` for the
  plugins in `Config.plugins.enabled` on ONE daemon worker thread. Each finished plugin comes back
  through `app.CallAfter` to `PluginHost._on_activated`, which builds its UI on the GUI thread (status
  bar message on success; a failure gets a status message and a warning dialog). Install progress
  goes to the status bar. The application does not wait for installs.
- **Folder check.** The loader only treats a folder as a plugin if its `__init__.py` has a top-level
  `RegisterPlugin(...)` statement, found with `ast` (nothing is run). `claude_ai/` and any other
  ordinary package in a plugins folder are left alone, not imported and not an error. This also closes
  the hole that a file without `RegisterPlugin` would run to its end during discovery. Folders
  starting with `_` are skipped; `example_plugin/` was renamed `_example_plugin/` for that reason.
- **Settings > Plugins** (`ui/dialogs/plugins_dialog.PluginsDialog`): every listed plugin with a check
  box, sorted by type then name (header click re-sorts), version, author, license, status, and a
  details pane that shows what turning it on installs and a trust warning. This is the consent (see
  above). Plugins whose registration could not be read are listed in red and cannot be ticked. OK
  saves the choice (`Config.plugins.enabled`) and activates the newly ticked ones now; an active
  plugin cannot be unloaded, so turning it off says it takes effect after a restart.
- **Menus, toolbar.** `PluginMenu` entries go into the built-in menu of that name (after one
  separator) or a new top-level menu in front of Window; `PluginToolbar` is a `QToolBar` (object name
  `plugin_toolbar_<id>`, same icon size and button style as the app's toolbars, a toggle in the View
  menu).
- **Right-click menus.** The three `_on_obj_right_click_*` handlers in `mainframe.py` call
  `plugin_host.extend_context_menu(menu, obj, view)` after `get_context_menu()`; the object's kind
  comes from `ObjectBase.is_*`. Not offered: the transition's Branch menu (no `is_*`), and empty-space
  menus (not an object).
- **Preferences.** `PreferencesDialog` adds a Plugins heading with one topic per ACTIVE plugin that has
  a `PluginSettingsPage`; its factory is called `factory(parent, mainframe)` and its `apply()` runs
  with the other pages' on OK / Apply. A plugin turned on during the session shows up in a Preferences
  dialog opened afterwards.
- Every plugin callback is wrapped (`PluginHost._call`) so what it raises is logged and swallowed.

## Plugin identity and the plugins a project lists (2026-11-22)

- **Identity is a GUID.** `RegisterPlugin(plugin_id='<guid>')` is required: the author makes it once (`uuid.uuid4()`) and never changes it. The folder name used to be the id; it
  now only names the module. What the application stores is keyed by the GUID: the list of plugins turned on (`Config.plugins.enabled`), a plugin's settings
  (`plugins.storage`) and the plugins a project lists. A renamed or moved folder keeps its state. A GUID is an identity, not trust: anyone can copy one, so it must never be what
  decides a plugin is safe.
- **Duplicates.** Two plugins that declare the same GUID: the first discovered stays (the application's own are read first) and the other is listed as failed with the reason.
- **Migration.** `PluginManager.discover()` re-keys what an older version saved under a folder name to the plugin's GUID (once, when exactly one listed plugin has that folder name).
- **A project lists its plugins** in `pjt_project_plugins` (its own table, one row per plugin: GUID, name, version, `required`; not columns of `projects`, because it is a list).
  A NEW project lists every plugin installed when it is created; File > Project Plugins... edits the list (remove, add an installed one, bring a version up to the installed one,
  mark one required). A project made before this lists nothing.
- **Plugins are helpers, not requirements** (the user's decision): a project always opens. The mechanics for a requirement are in place and unused until something marks a plugin:
  `required` on the row, `plugins/project_plugins.py` (`evaluate` / `unmet`: each listed plugin is Active / On / Off / Error / Not installed) and one warning when a project is opened
  with a required plugin that is not usable. Refusing to open, or turning the plugin on for the user, is a decision for later.

## What is not built yet

- A catalog of plugins that exist but are NOT installed (so the app could list them as "available"): not built; where the list would come from (shipped with the app, or fetched) is
  undecided. Installed / missing is known from the GUIDs on disk and in the project today. Downloading a plugin is a separate step that would also need a signature or hash check.
- Nothing yet picks which plugin is "the" one for a given purpose (e.g. which AI plugin the scraper or
  the concentric layering uses); the loaded plugin classes are on `container.classes` / `instances`.
- `claude_ai/` is a library, not a plugin (the scraper assistant imports it directly, which a plugin entry cannot allow: its
  `RegisterPlugin` only works while the loader reads the file). The first real plugin is the sibling `claude_plugin/`
  (an `AIBase` adapter over `claude_ai`, plus a Preferences page). The scraper assistant does not use it yet.
- A plugin's own dependencies are installed next to the application's (`<appdata>/plugin_libs`); a package both have (`requests`,
  `certifi`, ...) exists twice and the application's copy always wins (`plugin_libs` is appended to `sys.path`), so a plugin library that
  needs a NEWER version of a package the application bundles runs on the application's older one. Seen with `google-genai` (it pulls a
  newer `requests` than the application's pin); nothing failed in the checks, but it is a thing to know.
- Disabling an active plugin needs a restart; a failed activation is retried only by ticking again
  (Settings > Plugins) or at the next start.
- Docks and dialogs other than the settings page cannot be described by a plugin; an action's callback
  can open any widget it makes itself.
- Scoped storage for a plugin's own settings is `plugins/storage.py` (`Config.plugins.settings`, one dict per plugin id, plain JSON
  values, never secrets). The existing `PreferencesPage` / `fields` building blocks are still tied to `Config` paths that only the
  application defines, so a plugin's settings page writes through `load_settings` / `save_settings` itself — in progress separately from this
  file; record its design here once built.
- Not tested in the frozen build (that the bundled pip imports and runs there; the build does
  `--collect-all=pip`). Measured from source on 3.14t with pip 26.2.2. The user-agent patch relies on
  a pip internal: `pip._internal.network.session.user_agent` is patched only if it exists, an older
  pip simply keeps its own probe.
