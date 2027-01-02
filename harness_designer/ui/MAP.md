## FILES

#### __init__.py

Re-exports `mainframe.MainFrame` only — the package's sole public entry point for the rest of the app.

#### cable_bundle_menu.py

`add_entries(menu, cable)` (2026-12-27): the "Add to Bundle" and "Remove from Bundle" submenus of a cable's right-click menu, bundles listed nearest first. The 3D `CableMenu` calls it (lazy import), and the peg board's menu inherits that one. `put_in_bundle` / `take_out_of_bundle` (also used by the Concentric Editor's sheet) write through `concentric_edit_handler`, hide the cable in 3D or draw it again, and refresh the bundle's size and section widget. A hidden cable cannot be right-clicked: the editor's remove is the way back.

#### coordinate_thread.py

`CoordinateThread(threading.Thread)` (NEW 2026-11-14), a daemon worker that gets the status bar X/Y/Z text onto the GUI thread without rewriting the labels on every mouse move. `add(func, *args)` keeps only the NEWEST call (an older one still waiting is dropped); the thread sleeps on an `Event` while nothing is queued (it never spins), posts the call with `app.CallAfter` and stalls on a second `Event` until the GUI thread has run it (`_invoke`), then waits `min_interval` before taking the next. Pitfalls it was written around: `app.CallLater` is `QTimer.singleShot(0, ...)`, which never fires when called from a thread with no event loop, so the cross-thread hand-over MUST be `CallAfter`; the stall alone is not a rate limit (the next call is posted the moment the previous one ran, so the labels would again be rewritten about once per event loop pass) hence `min_interval`; the callback wait has a timeout (`_CALLBACK_TIMEOUT`) because `CallAfter` is a no-op before the App exists and a callback lost at shutdown must not hang the thread; `stop()` wakes it wherever it is waiting. An exception in the callback is logged and does not kill the thread. Used only by `MainFrame` (`_set_status_coordinates`, stopped first thing in `closeEvent`).

#### dock_base.py

Defines `DockWidget(QtWidgets.QDockWidget)` (adds `Raise()`/`Show(flag)` convenience methods over the raw Qt widget) and `DockBase`, the shared base every editor dock wrapper (`Editor3D`, `EditorSchematic`, `EditorPegboard`, `EditorDB`, `EditorObj`, `EditorAssembly`, `EditorCircuit`, `ScriptEditor`, ...) subclasses. `DockBase.__init__` creates the `QDockWidget`, sets its object name/title/features, shows it, and registers it with `mainframe.addDockWidget`. Also exposes `IsShown()`, `Show(show)`, `Refresh()`, `Destroy()` as a uniform interface over whatever concrete panel widget (`self._ui_obj`) the subclass set before calling `super().__init__()`.

#### idle_notifier.py

`IdleNotifier(QtCore.QObject)` runs idle work, one chunk at a time, only while the GUI thread's event queue is empty (user's design: check the queue is empty before a chunk; if events are waiting do nothing and do not advance; schedule the next chunk only while work remains). The callback returns `True` while there is more work: the notifier then calls `QAbstractEventDispatcher.wakeUp()` and the next chunk runs at the next `aboutToBlock`, after anything waiting has been handled. After it returns `False` it is not called again until events have arrived and drained. Rules: Qt 6 has no "are events pending" call, so `aboutToBlock` IS the check; do not schedule chunks with `app.CallAfter` (on the GUI thread it runs the function immediately, inside the caller). `aboutToBlock` alone also fires after a wake-up that delivered no Qt event, hence the application event filter; it removes itself on the first event and is put back when no work remains, so it costs one Python call per drain, not one per event (an always-installed Python application filter runs for every event in the app). A chunk cannot be interrupted, so its length is the longest input can be delayed. Timers are events, so the application's own periodic timers cause a call too. Used by `MainFrame` for `_on_idle`.

#### mainframe.py

`MainFrame(QtWidgets.QMainWindow)`, the app's single main window and the hub everything else plugs into. It hands itself to
`gl.vbo.PooledVBOHandler.set_owner` right after the 3D editor is built: the pooled model buffers are compacted and trimmed at
idle time under `editor3d.context`. Is actually ~3500 lines, not the ~2000 CODEBASE_MAP.md estimates — the gap is almost entirely the deliberately-repeated `_on_*_3d`/`_on_*_2d`/`_on_*_pegboard` event-handler triples (one near-identical set of click/drag/key handlers per view), not unexpected growth elsewhere; the repetition itself is the explanation, not a doc error. `__init__` builds the splash-screen-driven startup sequence, constructs every dock (`editor_3d`, `editor_schematic`, `editor_pegboard`, `editor_db`, `editor_obj`, `editor_assembly`, `editor_circuit`, `editor_concentric`, plus `object_browser`) and every toolbar (`toolbar.GeneralToolbar`, `EditorToolbar`, `NoteToolbar`, `EditorObjectToolbar`, `Setting3DToolbar`, `PegBoardToolbar`, plus `toolbar/schematic_toolbar.SchematicToolbar`) unconditionally up front — toolbars are a deliberate global convention, not per-editor-focus, so all of them exist regardless of which dock currently has focus; `system_menu/`'s menubar menus are wired up the same way (if a new editor-specific toolbar is ever added, follow this existing global-construction convention rather than gating it on focus). Signal fan-out connects each GL canvas's full `EVT_GL_*` signal set (object selected/unselected/activated, every mouse button's click/dclick/drag, key up/down, mouse move, capture-lost) for each of the 3D, schematic and peg-board canvases. `add_object`/`remove_object`/`set_selected`/`set_clone_obj` are the central fan-out point: a single call here is forwarded to every open editor dock (3D, schematic, peg board) uniformly, so callers (handlers, project load) never need to know which views are showing a given object; `load_project()` and `_open_project()` drive the same fan-out in bulk when a project opens. `show_scraper_browser()` and `show_script_editor()` create the Web Browser (`web_viewer/`) and Script Editor (`editor_script/`) docks lazily, on first use (not at startup like the other docks), and `_link_scraper_docks()` joins them together afterward; both are reached only from the General toolbar (no menu entry yet). `closeEvent()` runs a staged shutdown (`_do`/`_run` helpers) with progress reporting; `unload()` tears down the current project; `_save_position`/`_save_size`/`moveEvent`/`resizeEvent` persist window geometry.

**The idle callback is `IdleNotifier` (`idle_notifier.py`), never a zero-interval `QTimer`:** a 0 ms timer is always due, so the loop never sleeps and one core is consumed even when the handler does nothing. `_on_idle` also runs between bursts of events while the app is in use, so a chunk must stay short, and when it has no work it must not post events or request repaints. It returns `True` while work remains. It currently does nothing and returns `False` (project cleanup is switched off). Open: `ProjectCleanup.process_chunk` returns `False` at the end of a full pass and resets its cursors, so switching it on as is starts a new pass after the next event, again and again.

**Dock options and toolbar size/style come from Config (2026-11-14):** `MainFrame.__init__` no longer calls `setDockOptions` for the final options; `qt_settings.apply_mainframe(self)` does, from `Config.interface` (defaults = the old values: grouped dragging, animated, tabbed and nested docks, no vertical tabs), and also gives the six toolbars their icon size (32) and button style. The earlier `setDockOptions` call near the top of `__init__` is only the initial value.

**Example project (2026-12-31):** `open_database` calls `_add_example_project(splash)` when the connector has just downloaded the database: it creates the project tables, runs `database/example_project.py` (splash text "Adding the example project...") and refreshes the projects table. A failure is logged and the start goes on. It then downloads the example's models behind the splash (`_download_example_models`, 2027-01-01).

**Status bar progress (2027-01-01):** `start_progress` / `set_progress` / `end_progress_bar` take a `key` (`None` is the project load, a model's id for its download). Each key has its own bar with its own maximum in `_progress_stack`; the one last updated is shown, and it is removed at its maximum. **They must never call `processEvents()`:** they run from posted events, so pumping the queue there ran the next report inside the current one until the main thread's stack ran out, which ended the compiled app with no log line and no Windows error event.

**Status bar coordinates are throttled (2026-11-14):** the X/Y/Z labels are not written directly. `Set3DCoordinates`/`Set2DCoordinates` (which run on every mouse move over a canvas and on every camera orbit/zoom/walk event) call `_set_status_coordinates`, which hands the newest text to the `CoordinateThread` (`coordinate_thread.py`, started in `__init__`, stopped first thing in `closeEvent`); it has `_write_status_coordinates` run on the GUI thread at most every `_STATUS_COORD_INTERVAL` (100 ms), and that skips a label whose text is unchanged. While something is being placed or dragged both functions show the point being moved (`_placement_position`, from `canvas.active_handler_obj.placement_position`) instead of the pointer. The 3D view shows X, Y and Z. The schematic and peg board views show X and Z only (they lie in the X/Z plane and Y is internal, never shown): every mouse, object and camera event handler of those views calls `Set2DCoordinates`, the camera events through one handler per view (`_on_camera_moved_2d` / `_on_camera_moved_pegboard`). Do not go back to `setText` per event: `QLabel.setText` always posts a `LayoutRequest` to the parent, which re-lays-out the whole main window and repaints its tab bars/toolbars/panels, and doing that per mouse move capped the 3D view at ~45 fps (measured with the canvas HUD and its event profiler; ~130 fps after, with a `QTimer` doing the throttling). The thread only decides WHEN; the `setText` calls themselves still have to run on the GUI thread (widgets).

**`project_loading` (2026-11-11):** true inside `loading_project()` (a `with` Project.__init__ holds around the build of its objects); `gl/canvas_base/mouse_handler_base.py` `_dispatch_to_active_handler` hands no event to an object handler while it is true: the views can be looked around while a project loads, but nothing half built can be dragged. **Plugins (2026-11-20):** after the menu bar is set, `self.plugin_host = plugin_host.PluginHost(self)` and `start()`; the three `_on_obj_right_click_*` handlers call `self.plugin_host.extend_context_menu(context_menu, obj, _plugins.VIEW_3D / VIEW_SCHEMATIC / VIEW_PEGBOARD)` before showing the menu. See `plugin_host.py`.

**Project loading (2026-12-09):** `loading_project()` is the context the load runs in: `project_loading` is True, the system
menu, toolbars and editor docks (`_editing_widgets`) are disabled, and a close asked for meanwhile is refused and done
afterwards (`_close_after_load`). `add_object` is called from loader threads: it does `glFinish` on a thread with its own GL
context and fills the object browser: posted with `post_to_main` while a project loads (the loader needs nothing back,
2026-12-31), through `run_on_main` otherwise.

**Shutdown order (2026-12-22):** `closeEvent` unloads the project, stops the download manager, then in `_do` closes the editors and the log viewer, writes every pending database change (`write_thread.stop_all`, step "Writing pending database changes") and only then closes the database connection. The user's rule: everything pending in the write area is written before the application closes. The connection used to be closed first, which would have lost anything still waiting in the write cache.

#### plugin_host.py

`PluginHost` (NEW 2026-11-20), the only place that touches Qt on behalf of plugins (`plugins/`, see `plugins/PLUGIN_DESIGN.md`). `MainFrame.__init__` makes one right after the menu bar (`self.plugin_host`, splash text 'Loading plugins...') and calls `start()`: the plugins are listed on the GUI thread (nothing installed) and the ones in `Config.plugins.enabled` are activated by `plugins.PluginManager` on a worker thread; each result comes back through `app.CallAfter` to `_on_activated`, which builds that plugin's UI on the GUI thread: `ui_menus` entries into the built-in menu of that name (after one separator) or a new top-level menu in front of Window, the toolbar (`addToolBar`, same icon size/style through `qt_settings.apply_mainframe`, a toggle in the View menu, object name `plugin_toolbar_<id>` so the saved window state can restore it) and, for the right-click menus, `extend_context_menu(menu, obj, view)`, called by the three `_on_obj_right_click_*` handlers in `mainframe.py` after `get_context_menu()` (the object's kind is read from `ObjectBase.is_*`; a `None` menu is left alone). `settings_pages()` feeds the Preferences dialog's Plugins branch; `apply_selection(ids)` is what Settings > Plugins calls (saves the choice, activates the newly ticked ones; an active plugin cannot be unloaded, turning it off says it takes effect after a restart). Every plugin callback runs through `_call`, which logs and swallows what it raises. App icon names are looked up in `image.icons` (an unknown name is logged and the action has no icon). A failed activation gets a status-bar message and a warning dialog. NOT run in the real application (checked offscreen with a stand-in main window).

#### qt_guard.py

`guarded` (2026-12-27): a decorator for Qt slots and overrides. In this build an exception that escapes one ends the process; the wrapper logs it once and returns None. Used by the Concentric Editor and the concentric re-pack dialog.

## FOLDERS

#### concentric_section/

The concentric-twist cross-section widget (NEW 2026-10-25): a custom-drawn cross-section of a bundle on the left, a wire-information pane on the right, a draggable sash between them; drawn into an RGBA buffer for use as a GL texture on the Peg Board, like the floating wire tables. See `concentric_section/MAP.md` and `CONCENTRIC_TWIST_DESIGN.md` (repo root).

#### datasheet_viewer/

Single-file viewer dock (not covered in detail by this documentation pass).

#### dialogs/

Standalone dialogs (About, part search, project dialogs, the multi-file `housing_editor/` sub-package, etc.) — not covered in detail by this documentation pass.

#### editor_3d/

The 3D editor dock — the main perspective view of the harness, showing real 3D part meshes and driving the 3D object-placement/drag handlers. See `editor_3d/MAP.md`.

#### editor_assembly/

The assembly editor dock. See `editor_assembly/MAP.md`.

#### editor_circuit/

The circuit table editor dock (renamed from the misspelled `editor_ciruit` on 2026-10-24). See `editor_circuit/MAP.md`.

#### editor_concentric/

The Concentric Editor dock: the harness view and one sheet per bundled section, with a table per layer and an interactive cross-section (NEW 2026-12-27). See `editor_concentric/MAP.md`.

#### editor_db/

The parts-database (global_db catalog) editor dock. See `editor_db/MAP.md`.

#### editor_obj/

The object property editor dock. See `editor_obj/MAP.md`.

#### editor_pegboard/

The Peg Board Editor dock. See `editor_pegboard/MAP.md`.

#### editor_schematic/

The schematic editor dock. This is the real, current directory for what CODEBASE_MAP.md still calls `editor_2d/editor2d.py` (`Editor2D`/`Editor2DPanel`) — same content, renamed; treat any CODEBASE_MAP.md reference to `editor_2d`/`editor2d.py` as describing this directory. See `editor_schematic/MAP.md`.

#### editor_script/

The scraper tool's Script Editor dock (Claude assistant, console, code editor). See `editor_script/MAP.md`.

#### log_viewer/

Single-file viewer dock (not covered in detail by this documentation pass).

#### object_browser/

`objectbrowser.py`, the scene-tree dock (not covered in detail by this documentation pass).

#### pegboard_table/

The peg-board wire table widget (`WireTable`, `column_defs.py`, `mdi_host.py`) — a sibling of `editor_pegboard/`, not part of it (not covered in detail by this documentation pass).

#### prop_ctrls/

Property-grid field controls, one file per value type: float, int, string, color, position2d/3d, angle3d, scale3d, model3d, image, path, enum, choice, combobox, array_* (not covered in detail by this documentation pass).

#### scraper_inspector/

The scraper's XHR/source inspector docks (not covered in detail by this documentation pass).

#### system_menu/

The menubar's file/edit/view/database/settings/window/help menus, wired up unconditionally alongside the toolbars in `mainframe.py` (not covered in detail by this documentation pass).

#### toolbar/

`toolbar.py`'s toolbar classes plus `float_spin_button.py`, `snap_angle_button.py`, `pegboard_snap_button.py` (not covered in detail by this documentation pass).

#### web_viewer/

The scraper's QtWebEngine-based Web Browser dock (not covered in detail by this documentation pass).

#### widgets/

Reusable low-level controls (`*_ctrl` wrappers, autocomplete combos, `code_editor_ctrl.py`'s `CodeEditorCtrl`, `empty_space_menus.py`, `wrap_label.py`'s `WrapLabel`) — not covered in detail by this documentation pass.
