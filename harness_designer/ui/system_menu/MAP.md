## FILES

#### __init__.py

Re-exports the module as `_system_menu` only; no public symbols of its own.

#### database.py

`DatabaseMenu(QMenu)` -- Database menu (catalog/global-DB actions, e.g. opening the transition/housing editors).
"Add Schematic Symbol..." calls `handlers/electrical_symbol_handler.add_symbol`.

#### edit.py

`EditMenu(QMenu)` -- Edit menu (undo/redo and selection-level actions).

#### file.py

`FileMenu(QMenu)` -- File menu (new/open/save project, export, etc.). Also "Print Peg Board..." (2026-10-31), which opens `MainFrame.show_pegboard_print()`. "Project Plugins..." (2026-11-22): `ui.dialogs.project_plugins_dialog.edit_project_plugins`.

#### help.py

`HelpMenu(QMenu)` -- Help menu (About dialog, etc.).

#### settings.py

`SettingsMenu(QMenu)` -- Settings menu: "Preferences" (`ui/dialogs/preferences`, UI/graphics/mouse/keyboard settings, 2026-11-14) and "Debug Settings". "Plugins..." (2026-11-20) opens `dialogs/plugins_dialog.PluginsDialog` and hands the ticked ids to `mainframe.plugin_host.apply_selection`. "Concentric Decisions..." (2026-11-21) opens `ui/dialogs/concentric_decisions_dialog.py`. "AI Plugin..." (2026-11-21) picks which active AI plugin the application uses (`concentric_layout_dialog.choose_ai_plugin(change=True)`).

#### system_menu.py

`SystemMenu(QMenuBar)` -- assembles the main window's menu bar from the per-menu classes in this directory; one file per top-level menu.

#### view.py

`ViewMenu(QMenu)` -- View menu (dock/toolbar visibility toggles, among them the Concentric Editor, and the Ray Tracing dialog).

#### window.py

`WindowMenu(QMenu)` -- Window menu (dock/window arrangement).
