## FILES

#### __init__.py

Package init. A bare `import harness_designer` triggers `config.py`'s `Config.open()` and the logger's startup (see below). It also sets `OpenGL.ERROR_CHECKING` from `Config.debug.opengl.error_checking`: PyOpenGL reads that flag once, when its first module is imported, so no `OpenGL` submodule may be imported above that line.

#### __version__.py

The version, written by hand twice: `MAJOR` / `MINOR` / `MICRO` / `TYPE` and `string`. No logic.

#### app.py

**GL surface format comes from Config (2026-11-14):** `App._init` no longer builds the default `QSurfaceFormat` inline; `gl/surface_format.py` `build_default_format()` does, from `Config.graphics` (`vsync`, `msaa_samples`, `buffering`, `texture_format`, `srgb`) and `Config.debug.opengl.debug_context`, edited in Settings > Preferences > Graphics / Debug Settings. All are read once, before any GL context exists, so a change needs a restart. VSync is OFF by default: with the Qt default (swap interval 1) and a repaint per mouse move (plus the axis gizmo's own flush) the 3D view sat at ~35 fps; interval 0 took it to ~47 and, with the status bar coordinate throttle (`ui/MAP.md`), to ~130. Trade-off: it can tear, and nothing caps the rate.

Qt application bootstrap. `App(QtCore.QObject)` owns the `QApplication`, splash screen, background loading thread, and shutdown sequence. Sets `AA_ShareOpenGLContexts` and `QSG_RHI_BACKEND=opengl` at **import time**, before the `QApplication` is constructed — both are load-bearing and easy to break by moving/removing. `AA_ShareOpenGLContexts` is what lets uploaded model VBOs be shared across every GL canvas (editor3d, model_preview) — see `gl/MAP.md`'s 3D rendering pipeline notes. `QSG_RHI_BACKEND=opengl` exists because the 3D canvases are `QOpenGLWidget`s (Qt composes the main window with OpenGL) while `QWebEngineView` (`ui/web_viewer/`) is a `QQuickWidget` whose default Windows API is Direct3D 11 — without this setting the first browser dock re-creates the main window's native window (a Hide then a second Show — and `MainFrame.showEvent` re-runs `_open_project`, so the open-project dialog reappears) and the page renders black. Also defines `CallAfter(func, *args)` (marshal a call onto the main thread via a Qt **direct** signal connection — runs synchronously if already on the main thread, no deferral) and `CallLater(func, *args)` (`QTimer.singleShot(0, ...)` — always defers until the event loop regains control after the current handler returns; use this when deferring work that must happen after the current call stack unwinds, e.g. after a selection signal has propagated and the GL canvas has painted) and `CallAfterStart` (startup-time variant used before the signal plumbing is fully wired). **GPU report at start:** `App._init` calls `_log_gpu_info()` right after `logger.startup()`, which makes a throwaway offscreen GL context current (`GPU.detect()` reads the vendor from `glGetString` and needs one), runs `GPU().detect()` and writes `str(gpu)` to the log as one `info_block`. An unrecognised vendor or missing context logs a warning and writes no report (otherwise `detect()` would log `_fallback()`'s made-up 4 GiB / 2 GiB as if measured); any exception is logged and startup continues.

**Hang watchdog (2026-11-10):** `App._start_hang_watchdog` opens `log/hang_<time>.txt`, turns `faulthandler` on for it, and a 1 s timer on the main thread re-arms `faulthandler.dump_traceback_later(_HANG_SECONDS=20)`; a main thread blocked longer gets the stack of every thread written to the file (again every 20 s while it stays blocked). An application that hangs writes no crash data otherwise. `OnExit` removes the file when empty. **Switched OFF (user, 2026-11-12):** `_HANG_WATCHDOG = False` in `app.py` gates both the start and the `OnExit` cleanup, because the file was left behind (empty) whenever the application did not exit cleanly (stopped from the IDE, a crash) and a slow start (the 20 s were reached while the modules were still importing) is no hang. Set it to `True` to look for a real hang.

**Exit (2026-12-09):** `MainLoop` calls `OnExit` when the Qt event loop ends (nothing did since the wx port, so the final settings save never ran): it removes an unused hang file, saves and closes the settings (`config.Config.close()`) and closes the log. Everything that needs the windows or the project is in `MainFrame.closeEvent`.


**A failed start closes the database (2026-12-31):** that path never reaches `MainFrame.closeEvent`, so when `open_database` raises, `_thread_loop` calls `_close_after_failed_start()` before the error dialog: it stops the download manager, waits for its threads (they hold connections of their own and are daemon threads, so they were never closed) and closes the connector. Without this the `-wal` stayed behind.

**Exit order (2026-12-20):** `OnExit` calls `database.project_db.write_thread.stop_all()` first (each project write thread writes what it holds and ends), then `config.set_writer(None)` and `write_queue.flush_all()`, so the last batch the thread hands to the database writer is finished before the task threads stop. `App.__init__` registers `CallAfter` with `main_call.set_poster` and `StopWorker` calls `main_call.close()`.
#### check_types.py

Runtime annotation check behind `@_check_types.do`, applied to essentially every function and method in the package (8,571 uses). Repurposed 2026-10-22: `do` used to validate arguments with `isinstance`, but that checker was dead code behind an unconditional `return func` and was removed (git history, last at commit `dfe1066`). It was first rewritten as a recorder of every type seen, then (user decision, same day) as what it is now: **it verifies the annotations itself, at run time, and stores only what does not fit.** The settings are plain constants near the top of the file (`_ENABLED`, `_FULL_CALLS` = the first N calls of each function are checked, `_STRIDE` = after that every Nth call, 1 = every call, `_FLUSH_SECONDS`, `_SITE_LIMIT`, `_SAMPLES`, `_SHAPE_DEPTH`); the user edited them by hand, so leave them as they are. The environment variable `HARNESS_TYPE_AUDIT_DB` names another database file (default `type_audit.sqlite3` in the repo root, git-ignored). With `_ENABLED` on, `do` wraps the function and, per checked call, compares every annotated parameter and the return value (each item, for a generator) with its hint. A hint is turned into a small tree on the function's first checked call, when its module is complete: classes (subclasses and ABC-registered classes accepted, `float` takes `int`), `X | None` / `Union`, generics (`list[int]`, `dict[str, X]`, `tuple[int, ...]`, `Iterable[X]`) judged on the contents sampled by `_shape` (up to 8 items, 3 levels deep, so a lone odd item in the middle of a long list can be missed), `Callable` (anything with `__call__`), `type[X]`, and quoted names that cannot be imported at run time (`TYPE_CHECKING` imports), which are matched by class name against the type's bases. A quoted name whose module is imported only under `TYPE_CHECKING` (e.g. `"_config.ConfigEditor3DType"`) is matched against the bases of what arrived and then against every class a loaded module has under that name, so an alias with a different name from its class (`ConfigEditor3DType = ConfigDB` at run time) still works. A bare `_Name` that cannot be imported is an import alias (`from .. import ObjectBase as _ObjectBase` under `TYPE_CHECKING`): it is matched as `Name` and otherwise left alone -- matching it literally flagged every call (fixed 2026-10-23, after the first real run). An `__init__` builds the object and returns nothing, and by project convention has no return annotation (see MEMORY.md): its return is neither checked nor reported, so its rows show the parameters only (a subclass that does not override `__init__` is recorded against the base class's `__init__`, where it is defined). What cannot be understood (`TypeVar`, `Protocol`, `Literal`, `Self`, numpy scalars for a number hint) is never reported. Verdicts are cached per (function, slot, type), so a call that fits costs a few dict lookups (measured: ~0.36 us per call with 1000-then-every-8th, ~1.1 us with every call checked, ~0.05 us undecorated). **Storage, two tables.** `functions`: name, signature and return type as annotated, source file, line. `calls`: calling function, its file and line, the signature of the call as it was made (the type of everything passed), the type returned (empty when the call raised; a generator's wrong item shows as `yield X`). Before writing, the database is asked: is there a function with this name and source file (take its id, add it only if absent), and a call with that function id, calling function, calling file, signature and return type (add it only if absent). The line number is stored but is not part of the match. A function is matched by name + source file, so a property's accessors would collide: when the name is looked up, the class is found through the module and, if the attribute is a `property` whose getter / setter / deleter leads back to the function (through `__wrapped__`), the stored name gets `(getter) `, `(setter) ` or `(deleter) ` in front (`(setter) Terminal.size`). Each accessor is its own function with its own wrapper and state, so which one is running is always known; the label is worked out once per function. A decorator in between that does not keep `__wrapped__` hides the link and the plain name is used. At most `_SITE_LIMIT` rows are kept per (function, parameter, type that arrived). Wrong calls sit in plain lists until the flush thread writes them into an in-memory SQLite database every `_FLUSH_SECONDS`; that database is written to the file in one transaction, only when something was added, and once more at exit (`atexit` for the app; a `multiprocessing.util.Finalize` for the worker processes in `resource_downloader/`, which leave through `os._exit` and skip `atexit`). The same look-up-then-add runs against the file, so the app, its workers and every session add to one file without repeats; delete the file to start over. A killed process, or an `os._exit` worker, loses at most one interval; a failed write is reported once and retried on the next tick; a file from an older layout is refused with a message saying to delete it. Forked children (not Windows) are not checked. It only ever runs from source, so it is not written or tested for the Cython-compiled case. Read the file with `diagnostics/type_audit_report.py`. Standalone by design (standard library only, no package imports) so it can be imported from anywhere without an import cycle. Deliberately free of type annotations except the signature of `do`, which is the ParamSpec form `Callable[_P, _R] -> Callable[_P, _R]` (user decision 2026-10-22): that is the one signature mypy, basedpyright and pyrefly all read as 'same signature in, same signature out', so every decorated function keeps its real signature at every call site (a bare `-> Callable` shows `(...) -> Unknown`; unannotated only works in some checkers, by accident). `do` ends in a `cast` so its typed signature is not held to the unannotated helpers. Do not add hints anywhere else in this file. A recorder failure is printed once to the real stderr and never raised into the app. Deliberately not decorated: this module itself, the `.pyx` files, the `logger/` package (a recorder problem reported through the logger, itself decorated, could deadlock `LogHandler.flush()`) and the `resource_downloader/` package. Async functions are returned undecorated (there are none today). Coverage (2026-10-22): 8,571 of the 8,737 functions in the package carry the decorator (everything except this file). The 166 that do not are deliberate: `logger/` and `resource_downloader/` (148), `debug.py`'s profiler internals (7), the `__init__.py`/`__main__.py` files (6; the Cython build skips them), and 5 functions that are themselves used as decorators (`capturable`, `dump_property` and the inner `decorator` of each, `register` in `shapes/text.py`). **Never decorate a function that is used as a decorator, or one nested inside such a function**: the typed `do` would hide what it returns from type checkers, which lose the call-site return inference that lets `@dump_property(...)` pass the decorated function straight through. Every closure made from one `def` shares a single recorder state (keyed by its code object), so a nested function decorated inside a hot function does not register a new state on every call. The same sharing means a decorator that wraps many functions in one `def wrapper` (`ui/editor_circuit/editor_widget.py` `_guarded`) must sit ABOVE `@_check_types.do`, never under it. The 751 decorators added on 2026-10-22 were put in by a one-off byte-level codemod (innermost position, import added in the local group); it was purely additive and verified reversible. Not seen by construction: functions never called while recording, and code paths nobody exercised -- a clean report means no recorded value broke a hint, not that none ever will.

#### color.py

`Color` — the app's color value type. `ColorMeta` (metaclass) intercepts construction; `Color` itself is `CallbackMixin`-backed (see `app_mixins/MAP.md`) so bound listeners are notified on any channel change, the same reactive pattern `Point`/`Angle` use — one of the three primitives making up the codebase's callback/reactive backbone. Exposes `Get*`/`Set*`/`SetRGBA` plus HSV conversions (`colorsys`).

#### config.py

**Change callbacks:** `<section>.bind(method, setting_name)` calls `method(section, setting_name)` after that setting is assigned (Preferences writes go through this); `unbind` removes it. Only a weak reference is kept. Changing a stored list in place notifies nothing.

`Config.scripting` (`use_system_packages`, `extra_python_locations`) is described in `scraping/MAP.md` (`external_python.py`).

**New sections (2026-11-14):** `Config.graphics` (`vsync`, `msaa_samples`, `buffering`, `texture_format`, `srgb`, `update_behavior`, `high_dpi_policy`, `scale_factor`; read once at startup, so a change needs a restart), `Config.interface` (font, style, colour scheme, toolbar size/style, dock options, pointer behaviour, pen/touch, Windows platform options; see `qt_settings.py`) and `Config.debug.opengl` (`debug_context`, `error_checking`) / `Config.debug.qt` (`logging_rules`); `Config.debug.performance` has `show_stats` and `profile_events`. Settings > Preferences (`ui/dialogs/preferences/`) edits most of the rest of `Config`; it reads and writes sections through `Config`'s item access (`Config['editor_3d']['floor']`), which is why a section can be named by a dotted path string.

`Config` — the app's settings object. `_ConfigTable`/`_ConfigDB` wrap a SQLite table/connection; the `ConfigDB` metaclass backs every nested `Config.*` class (e.g. `Config.editor3d`, `Config.logging`) so that attribute writes persist straight to `%APPDATA%\HarnessDesigner\config.db` on every non-underscore assignment — `Config.logging.save_path = x` is a permanent, immediate change to the user's real app settings, indistinguishable from a change made through the running app. **Only values changed via a UI element actually get written** — an untouched setting always falls back to the class default in code, so editing a default in `config.py` propagates to users who never touched that setting. This also fires on a bare `import harness_designer`: `config.py` calls `Config.open()` unconditionally at module import time (and `logger/` constructs its `Log()` singleton at import time too, scanning/creating real log files) — **never read or assign `Config.*` in a throwaway script**; sandbox `USERPROFILE`/`HOME` to a scratch directory first if you need to exercise anything that imports this package at all. `Config.__table_name__` derives from `cls.__qualname__` (the full dotted nesting path, not `cls.__name__`) specifically to avoid short-name collisions across nested config classes — part of the codebase-wide `__name__`-dunder "hands off, including from subclasses" naming convention (see MEMORY.md's "Naming convention: dunders" entry). **One exception to the import-time behaviour above: PyCharm's skeleton generator.** To build stubs it imports every compiled module in the project interpreter, each in a throwaway worker process named `Skeleton Generator Worker`, so an installed copy of this package gets imported without the app ever starting. `_ConfigDB.open()` compares `multiprocessing.current_process().name` with `utils.SKELETON_WORKER_NAME` and, there, connects to an in-memory SQLite database instead (`save_all=True`): the real `config.db` is never created, read or written, and assignments made at import time still land somewhere. Nothing needs guarding on the save side -- `Config.close()` is only ever called from `App.OnExit`, which a skeleton worker never reaches. **Placeholder base for the editors (2026-10-23).** `Config.editor_3d`, `editor_pegboard` and `editor_schematic` now subclass `_ConfigEditorBase` (module level, just above `Config`) instead of carrying `metaclass=ConfigDB` themselves; they inherit the metaclass, and their `__qualname__`, table names and stored values are unchanged (checked row by row against the old file: no row differs, and the only table changes are the `dolly`/`zoom` ones described below). The base is a type-inference snapshot of everything the three editors share: their two common settings (`background_color`, `selected_color`) and, recursively, every section they all have: `lighting`, `renderer`, `drag_handler`, `rotation_handler`, `virtual_canvas`, `floor`, `keyboard_settings` and `input` as `ConfigDB` placeholders, with `floor.reflections` and `input.rotate`/`pan_tilt`/`truck_pedestal`/`walk`/`dolly`/`zoom`/`reset` inside them as plain placeholder classes. Every setting is annotated with its type (`X | None` where an editor leaves it `None`). `sensitivity` and `speed` are always plain `float` (the 2D editors' unused ones are `0.0`, not `None`) so the shared canvas code can do arithmetic on them. Each editor's version of a shared section subclasses the base's (`class lighting(_ConfigEditorBase.lighting)`), still defines its own values, and the base values are placeholders. **Persisting a plain placeholder:** The base's `floor.reflections` and `input.*` classes are plain placeholders, so an editor that stores one adds `metaclass=ConfigDB` to its own subclass (`class zoom(_ConfigEditorBase.input.zoom, metaclass=ConfigDB)`) and one that does not leaves it plain. Stored today: `editor_3d` has all of them; `editor_pegboard` and `editor_schematic` only `input.truck_pedestal`, `input.zoom` and `input.reset` (their `input.dolly` is all `None` and is not stored; their live wheel-zoom settings in `input.zoom` are). Compared with the layout before this, that adds the tables `editor_3d.input.dolly`, `editor_pegboard.input.zoom` and `editor_schematic.input.zoom` and stops using `editor_pegboard.input.dolly` / `editor_schematic.input.dolly` (an existing database keeps those two as unused tables); the values are identical. **`__persisted__`:** a property on the `ConfigDB` metaclass, `False` when ANY period-separated section of the `__qualname__` starts with an underscore; `_load`, `_save`, `__setattr__`, `__delattr__` and the missing-attribute lookup in `__getattribute__` all consult it, so such a class never makes a table or a row (the lookup used to create the table on demand). At the bottom of the file, `ConfigType`, `ConfigEditorBaseType`, `ConfigEditor3DType`, `ConfigEditorSchematicType`, `ConfigEditorPegboardType` and `ConfigAxisOverlayType` are the config class for type checkers and IDEs (`TYPE_CHECKING`) and `ConfigDB` at run time, so annotate a parameter that receives a config CLASS with `_config.ConfigEditor3DType` etc., and the base canvas (`CanvasBase`, `CanvasWindowBase`) with `ConfigEditorBaseType`. `Config.plugins.enabled` (2026-11-20) is the list of plugin ids the user turned on in Settings > Plugins (`plugins/manager.py`).

**No statement cache (2026-12-09):** both `sqlite3.connect` calls of the settings database pass `cached_statements=0`: threads
share the connection, and a cached prepared statement would be shared by two of them (see
`database/db_connectors/sqlite_connector/MAP.md`).

**Settings are saved on the writer thread (2026-12-09):** `set_writer(task_threads.write)` (`App.__init__`; `None` again in
`OnExit`). A changed setting goes into `_pending` (guarded by `_pending_lock`); the writer takes what is there, empties it and
saves it in one transaction on a connection of its own. Reads of the settings file wait for `_saved`. A save was about 3 ms on
the calling thread and is under 0.01 ms now.

#### controlling_worker.py

`ControllingWorker(threading.Thread)` — the one thread that runs the application's events in order, away from the main thread (THREADING_DESIGN.md section 2; put into play 2026-12-08). Made and started by `App.__init__` (`app._worker`); use it through the module-level functions in `app.py`: `CallOnWorker` (run on the worker), `CallAfter` (a Qt event: runs on the main thread as soon as it can; on the main thread it is a plain call that returns the result; **from the worker it waits for the main thread and returns the result**; from any other thread it only queues and returns `None`), `CallLater` (zero timer on the main thread, which puts the call at the back of the worker queue, which runs it on the main thread), `CallWhenIdle` (once the queue has been empty for `IDLE_SECONDS` = 1 s; one step at a time through `CallLater`; returning `True` repeats), `call_on_main_now` (decorator: the method runs on the main thread whichever thread calls it; on the main thread it is a plain call, found by comparing the calling thread with `app._main_thread`, the thread that imported `app`; from any other thread it goes through `CallAfter`; used on the object browser's and object editor's methods and on the log viewer's `new_data`), `call_on_main_later` (decorator: always `CallLater`, even from the main thread; nothing waits and the result is `None`) and `StopWorker`.

- After every job the worker sends an empty waited call to the main thread, so the main thread gets its turn (0.086 ms measured on 3.14t). A job that has itself waited for the main thread has already given it that turn, so no empty call follows it (2026-12-08: a camera drag made four trips per mouse move and felt jerky; every trip is a wait).
- A waited call that raises is logged and answered with `None`; a job that raises is logged. Neither stops the worker.
- `stop()` releases every call the worker is waiting for, so it can run on the main thread inside a call the worker is waiting on (`MainFrame.closeEvent._finished` does this) or while the main thread is blocked. After `StopWorker` `CallLater` calls go nowhere, so it is the last step before `quit()`.
- Not yet done (THREADING_DESIGN.md sections 4 and 6): idle must also mean "no pool task outstanding" once the pool exists, and `StopWorker` belongs before the pool and database writer are stopped; `closeEvent` still stops the process manager first. Nothing uses `CallWhenIdle` yet. Users so far: the canvases' mouse events (`gl/canvas_base/mouse_handler_base.py`), the canvas redraw guards, the object browser and object editor guards, and `CallLater`'s five existing call sites.
- (2026-12-19) "Am I the worker / the main thread?" compares `threading.get_ident()` with `ControllingWorker._run_id` (set at the top of `run()`) and `thread_ident.MAIN_THREAD_ID`, not the `Thread` objects.
- Checked with the stand-in scripts in `D:\harness_designer_tmp\scripts` (`controlling_worker_check.py`, `on_main_check.py`, `mouse_queue_check.py`, `canvas_refresh_check.py`) on 3.14t only (the app is moving to 3.14t).

#### critical_error_dialog.py

`CriticalErrorDialog(QtWidgets.QDialog)` — the last-resort "the app hit an unhandled error" dialog: formats a traceback (`traceback.format_exception`) into a read-only `QTextEdit`, always-on-top, no native close button. Predates/parallels `ui/dialogs/dialog_base.py`'s `BaseDialog` but is intentionally standalone since it must work even if the rest of the UI machinery is what's broken. Exists because uncaught exceptions must never propagate out of low-level layers in this PyInstaller-frozen app — they're always caught, logged, and swallowed; this dialog is the deliberate surface for the rare case where something still needs to tell the user the app is dying.

#### debug.py

`DebugPrinter` — a callable debug-print object (`__call__(*args, end_stack=False)`) that can be pointed at the real logger (`set_logger`) so debug output goes through the same channel as everything else instead of bare `print()`; `_Record` looks like a captured call-site record (args plus, optionally, a stack trace) for later inspection. `logfunc` carries the ParamSpec signature `Callable[_P, _R] -> Callable[_P, _R]` (2026-10-22) but is only a one-line trampoline: it returns `cast(Callable[_P, _R], _logfunc(func))`, and the real body lives in `_logfunc`, which (with its `_wrapper`) is deliberately unannotated. `logfunc` is stacked on `@_check_types.do` on ~104 functions, and a bare `-> Callable` would hide every decorated function's real signature from type checkers (see the `check_types.py` entry); keeping the body behind the trampoline stops the typed signature from adding checker errors inside it. Do not move the body back into `logfunc`. In `_wrapper`'s static-method branch `positional_args` is a **tuple**, not a list: `_format_label` is hinted `args: tuple[Any]`, which the compiled build checks for an exact type, so the list that used to be built there raised `TypeError: Argument 'args' has incorrect type (expected tuple, got list)` whenever a capture was running (`begin_capture()`) -- found 2026-10-22 by compiling the real source with MSVC; the plain-Python run never showed it. Only three `@_debug.logfunc` functions are also `@staticmethod` (`_rotate_about`, `_rebind`, `_ensure_stripe_capacity`).

#### main_call.py

(2026-12-20, user's decision) `apply_on_main(func, *args, **kwargs)` and the decorator `on_main`: run a function on the main thread, wait for it, return its result and raise its error again in the caller. Used so every change to the data cache runs on the main thread (`DATABASE_READ_CACHE_WRITE_THREAD.md` 10.11): the render is on the main thread, so a change never lands in the middle of a frame and the render needs no lock. On the main thread it is a plain call plus one `MAIN_THREAD_ID` comparison (+0.3 us on `TableData.change`, measured). From any other thread the caller waits for the main thread, whichever thread it is: `app.CallAfter` is only waited for by the controlling worker (any other thread gets `None`, and an error raised on the main thread is only logged), so this module waits on its own `Event` and relays the error. The hand-over is registered by `App.__init__` with `set_poster(CallAfter)`; the module imports nothing from the package, so the data classes can use it without a cycle. Without an application (a stand-in script, a CI import, the start of the program) a call runs in the calling thread. `close()` (called first in `app.StopWorker`) makes a thread that is still waiting run its function itself, once (a claim flag keeps the main thread from running it again), because the main thread may never come back for it. A wait of ten seconds is logged as an error with the thread, the function and the stack the main thread is at. **A thread that waits for the main thread must not hold a lock the main thread needs** (`PJTTableBase._record_in_gesture` exists for that reason). Used by `TableData` (its nine change methods) and `PJTTableBase`. Checked with `D:\harness_designer_tmp\scripts\main_call_check.py` (19 checks); not run in the app.

**2026-12-28:** `make_changes_here()` lets a thread run the `on_main` functions itself. Used only by the peg board rope pull thread (`drag_handlers/editor_pegboard/rope_pull_thread.py`): a step makes 650-2,000 row changes, sending each to the main thread made a step 1.1 s instead of 0.32 s, and the main thread waits for that thread at release. Its changes still take the scene gate and the table locks.

#### memory_diagnostics.py

Diagnostic formatters for memory/GPU introspection: `_format_tracemalloc`/`_format_objects`/`_format_growth` (Python-level memory tracking via `tracemalloc`/object counts), `_format_gpu`/`_format_backend`/`_make_gpu_detector` (reports from whichever `gpu/` vendor backend is active — see `gpu/MAP.md`). Likely wired into a debug menu or log dump rather than imported for normal app logic.

#### event_records.py

Immutable `NamedTuple` copies of Qt events (2026-12-08): `MouseEvent` (type, button, buttons, x, y) and `WheelEvent` (position, pixel and angle deltas, buttons, modifiers, phase, inverted, source, timestamp, plus `to_qt(local_pos, global_pos)` that builds a new Qt wheel event to send on), made by `mouse_event_from_qt` / `wheel_event_from_qt` on the main thread. A raw memory copy of the Qt event does not work: in Qt 6 the position and buttons sit in a separate heap object the event only points to (measured with `event_copy_check.py`), so the values are read through the event's methods (about 7 microseconds) and Qt deletes the event when its handler returns. Add a field when a handler needs one that is not there. Nothing in the canvas input code changes a Qt event, so the copies are read-only. Dialog events stay as Qt events on the main thread (user, 2026-12-08).

#### mouse_log.py

The one place the mouse interaction timing log lives (2026-12-20). `MOUSE_LOG`, an instance of `MouseLog`, is used as a set of decorators; `Config.debug.mouse_log.enabled` (Debug Settings, "Log Mouse Interaction Timing", restart needed) is read ONCE when the module is imported. While it is off every decorator returns the function it was given and `wrap_app(app)` returns the app module itself, so nothing is wrapped and a call costs nothing. While it is on, calls are timed with `perf_counter` into samples named `main.<what>` or `worker.<what>` (by the thread that ran them), and one `MOUSE TIMING` summary (min / median / p95 / max in ms of each) is logged when input resumes after a 0.5 s pause. Decorators: `timed(name)`, `widget_event(*types)` (a widget's `event`), `emit_event`, `stamp_arrival` (on the `event_records` factories; the records are named tuples, so the time is kept here by the record's id and dropped when `_apply` takes it or after 2000 are waiting), `input_arrival` (`queue_event`: also triggers the summary), `input_event` (`_apply`: queue wait, start interval, whole event by name, and `SLOW EVENT` for a button event over 30 ms), `wheel_arrive` (counts the dropped wheel events), `wrap_app` (times every `CallAfter`: `worker.call.<name>.total`, `main.call.<name>.queue_wait` / `.run`). It imports only `config` and `thread_ident` (and `logger` lazily), because `event_records` imports it. There is no cProfile in it (a suspect in two crashes). Stand-in check `D:\harness_designer_tmp\scripts\mouse_log_check.py` (36 checks, on and off). Not run in the app. The places that use it: `gl/canvas_base/mouse_handler_base.py`, `canvas_window_base.py`, `render_thread.py`, `event_records.py`, `handlers/wire_slack_handler.py`. `add_handlers/editor_schematic/generic.py` has its own unrelated `_TIMING` / `_PROFILE` flags and does not use it.

#### monkey_patch.py

`get_offsets(hwnd)` — small Windows-specific helper (window frame offset lookup), decorated with `@_check_types.do` like everything else.

#### ocp_ops.py

Every shape the app builds with the CAD kernel, made by calling OCP (OCCT 8.0) directly. The public functions take plain numbers
and return numpy `(vertices, faces)`: `build_text_mesh`, `build_arrow_mesh`, `build_box_frame_mesh`,
`build_service_loop_mesh` (also returns the far end point), `build_service_loop_stripe_mesh`, `build_sws_seal_mesh`,
`build_transition_bulbs_mesh` (a list of `TransitionBulb`); `font_file_path` names the font file OCCT renders with. `FontStyle` and
`TextAlign` live here too: their integer values are stored in the database. Importing this module starts the OCP worker thread.

- Every public function runs on that thread (`ocp_threadworker`), so **a public function must never call another public function**
  (it would wait on the thread it is running on, forever). Shared work goes in a private `_` helper, which is only ever called from
  inside a public one. OCCT objects never leave the module.
- The class and method names are those of OCCT 8.0 (`OCP.NCollection`, `OCP.collections`, `TopoDS.Face` without `_s`), so the module
  does not import against cadquery-ocp 7.8.
- The solids reproduce what the app built with build123d before: euler rotations are intrinsic XYZ in degrees, unions of separately
  built solids use a fuzzy value of 1e-6 and merge coplanar faces afterwards, and the service loop keeps the 1 degree turns
  (`_LOOP_PLACEMENT_DEG`) its hand-fitted offsets were tuned with.
- **A long helix cannot be swept in one go on OCCT 8.0**: the pipe shell fails (`BRepBuilderAPI_PipeNotDone`) beyond about
  half a turn, and raising the segment limit until it succeeds takes many seconds to minutes for long sweeps.
- `_get_font` caches by name, style AND size (the size is built into the OCCT font object).
- `_tessellate_shape` keeps Python's garbage collector off while it reads the triangulation: a confirmed out-of-bounds write in
  OCCT's mesher can corrupt a live Python object, and the collector walking it then crashes (see the comment there).

#### ocp_threadworker.py

`OCPThreadTask` — a context-manager-shaped (`__enter__`/`__exit__`) callable wrapper (`__call__`, `result()`) for running an OCP operation (e.g. `ocp_ops.build_text_mesh`) off the GUI thread, since OCP calls are almost certainly blocking/CPU-heavy like the rest of the mesh-import pipeline (see `resource_downloader/model_convert.py`).

#### process_memory.py

`get_process_memory()` — cross-platform current-process memory usage (`_windows_memory` via a hand-rolled `ctypes.Structure` for `PROCESS_MEMORY_COUNTERS_EX`, `_linux_memory` via `/proc`), feeding `memory_diagnostics.py`'s reports. No macOS implementation found at this layer.

#### qt_proxy.py

**NOT USED ANYWHERE (2026-12-19, user's decision: keep it on file, imported by nothing).** `QtProxy`: a wrapper for Qt objects that is **main-thread only: it does not move calls to the main thread, it checks, and any use from another thread raises `NotMainThreadError`** (user's rule). Exceptions (user's rule: a base class that subclasses `Exception` and is named `...Exception`, the specific ones subclass it, are named `...Error` and are the ones raised, all in the one module): `QtProxyException(Exception)`, `NotMainThreadError` and `ObjectDeletedError` (both `QtProxyException`); not `RuntimeError`, so a handler for a deleted C++ object does not swallow them. THE ONE CLASS holds the Qt object (slots `__raw__`, `__type__`, `__error__`, `__weakref__`); its metaclass `QtProxyMeta` controls the instances (`QtProxy(qt_object)`: main thread only, looks `id(qt_object)` up in a plain dict under a re-entrant leaf lock, returns the proxy already holding it (a hit counts only if `proxy.__raw__ is qt_object`), else `type.__call__` runs `__init__` (sets `__raw__` and `__error__`) and the metaclass sets `__type__`; ONE PROXY PER QT OBJECT). `_ProxyRef` is a `weakref.ref` subclass whose only addition is the `id` of the Qt object; its callback is the metaclass's `_delete_ref`, which deletes the entry only if it is still that very reference (a reused address can already have a new entry). **`__setattr__` checks `name in self.__slots__` FIRST and writes the slot with `object.__setattr__`** (user's idea): plain `self.__raw__ = x` otherwise forwards to the Qt object, and `__init__` and `deleteLater` need the slots, with no thread check. `__getattr__` (dunder names raise `AttributeError`; thread check; deleted check) returns, for a function, a closure `_func_wrapper` (checks the thread and the deleted state again at CALL time, so a function fetched earlier cannot be run from a worker or after `deleteLater`; converts arguments with `_iter_tuple_in`/`_iter_dict_in`; only `value(*args, **kwargs)` is inside the `try`; wraps the result), and for anything else wraps by type. **Conversion is done by six module-level functions `_iter_list_in/_tuple_in/_dict_in` and `_iter_list_out/_tuple_out/_dict_out`** (user's design; they copy instead of changing the caller's containers, iterate dicts with `.items()`, and the `_out` ones leave value types such as `QSize`/`QPoint`/`QColor` (`_VALUE_TYPES`) as they are); a deleted proxy given as an argument raises `ObjectDeletedError`. `wrap`, `unwrap`, `_Method` and `__failed__` of the earlier version are gone. **Stack of a stashed error (user, 2026-12-19):** every stashed exception gets `err.add_note(format_exception + format_stack)` before `__traceback__` is set to `None` (a real traceback would keep the cycle), so `raise X from proxy.__error__` on the calling thread prints the cause, the main-thread stack as a note, and the raiser's own stack (without the note only the message was printed: checked). Written out at the 10 stash sites. **Dead proxy (user, 2026-12-19):** `__bool__` is `raw is not None and shiboken6.isValid(raw)` (no thread check, it only reads the wrapper's flag; about 80 ns more than a constant `True`), so it is `False` after `deleteLater` through the proxy AND after Qt deleted the object (parent deleted, `deleteLater` on the raw object, `shiboken6.delete`): then the wrapper still exists, `shiboken6.isValid` is `False`, a Qt call raises `RuntimeError` inside PySide, Python attributes of the wrapper are stale. The wrapper's own methods (`_func_wrapper`, `__setattr__`, `__delattr__`, `__len__`, `__getitem__`, `__contains__`, `__iter__`, `deleteLater`) start with `if not self:`, raise a caught `ObjectDeletedError` inside a `try` (so there is a real exception object), log it, stash it in `__error__` with the traceback dropped, and return a neutral value (`None`; `0` for `len`; `False` for `in`; `iter(())` for iteration); the caller collects it with `__pop_exception__()` and can `raise X from err`. **Still raising:** `__getattr__` (a fetch cannot return a neutral value: `p.text()` would become `None()`, an open question for the user) and a dead proxy given as an ARGUMENT (the `_iter_*_in` functions raise). The block is written out in eight methods (no helper function, by the user's rule for now). **A failing call does not raise (user):** the exception is logged (`logger.traceback`), stored in `__error__` and the call returns `None`; `proxy.__pop_exception__()` returns and clears it so a `CallAfter` caller can `raise X from err`; the last failure wins (one proxy per object); an unknown name still raises `AttributeError`. **Pitfall found while testing:** the stored exception's traceback holds the frame of the call, which holds the proxy (closure cell or local), and the proxy holds the exception: a reference cycle that only a collection frees; `traceback.clear_frames` cannot break it from inside the running frame, so `err.__traceback__ = None` is set after logging (the stored exception has no frames; the log has them). **`deleteLater()` (user)** is the proxy's own method, no thread check (Qt documents it thread safe): looks up the Qt object's `deleteLater` (an `AttributeError`, e.g. on a signal proxy, returns and leaves the proxy as it is), calls it (a failure is logged/stored like any failed call and the proxy keeps the object), then sets `__raw__` to `None`; `bool(proxy)` is `False` and every later use is handled as a DEAD PROXY (see next sentence); `repr`, `dir`, `isinstance` still work; wrapping the same object again makes a new proxy. **A proxy dying never destroys the Qt object**; measured: 200 objects, 4 workers calling `deleteLater` and freeing the proxies, with and without the workers also collecting: 200 of 200 destroyed on the main thread. Plain Python on purpose: no Cython declarations, NOT decorated with `check_types.do` (hot path); imports the application logger. Only tried from source, never compiled. **Found while testing: no worker thread may run the garbage collector** (see `DATABASE_READ_CACHE_WRITE_THREAD.md` appendix A). Stand-ins: `D:\\harness_designer_tmp\\scripts\\qt_proxy_check_v2.py` (108 checks, logger stubbed; `qt_proxy_check.py` is the earlier `wrap`/`unwrap` version), `qt_proxy_speed_compare.py`. Cost: about 1.7 to 2.4 microseconds extra per call, 3.2 for `parent()`, 5.4 for `children()`, 0.77 for a Python attribute read.

#### qt_settings.py

NEW 2026-11-14. Applies the Qt-level settings. `apply_before_application()` runs in `App.__init__` before `QApplication` is created: the high DPI rounding policy (`Config.graphics.high_dpi_policy`), `QT_SCALE_FACTOR` (`graphics.scale_factor`), the pen/touch attributes (`AA_CompressTabletEvents`, `AA_SynthesizeMouseForUnhandledTouchEvents`) and, on Windows, `QT_QPA_PLATFORM=windows:darkmode=..:fontengine=..` -- the plugin options are separated by COLONS (a comma gives `Unknown option`, measured), a value that is not valid is silently ignored, and a variable that is already set in the environment always wins (`setdefault`). `apply_application(app)` runs right after the application object exists and again on every Preferences/Debug Settings OK: font, widget style, colour scheme (`styleHints().setColorScheme`), wheel lines, drag distance and time, double click interval and the Qt logging rules (`Config.debug.qt.logging_rules`). The system values are remembered the first time one is about to change, so 0 / '' ("System default") restores them. `apply_mainframe(mainframe)` sets the dock options (`dock_options()`, built from `Config.interface`; the defaults are what `MainFrame` set before: animated, tabbed, nested and grouped dragging, no vertical tabs) and the icon size and button style of the main window's own toolbars (direct children only, not the toolbars inside panels); `MainFrame.__init__` calls it once the toolbars exist. Buttons put on a toolbar as widgets keep their own icon size. Not offered because they do nothing here: a depth buffer size (a `QOpenGLWidget`'s framebuffer is always 24 bit depth + 8 bit stencil whatever the surface format asks for, measured), a thread pool size (nothing in the app uses `QThreadPool`).

#### splash_screen.py

`Splash` — the startup splash screen (`_SplashSignals` carries cross-thread updates onto the GUI thread). `wait()`/`Show()`/`Destroy()`/`SetText()`/`flush()` plus a progress-bar API (`start_progress`/`set_progress`/`end_progress_bar`) driven from the background loading thread `app.py` starts.

#### task_threads.py

(2026-12-09) Looping `QThread`s with their own queues, for work off the main thread (the user's design). `submit(func, *args,
estimate=0.0, gl=False, lane='')` returns a `Task`: it is queued on a thread with nothing long (`estimate >= LONG_SECONDS` =
0.5) running or waiting, else a new thread (up to `MAX_THREADS` = processors - 6); an idle thread exits after
`IDLE_EXIT_SECONDS` = 120. Tasks naming the same `lane` run in order on one thread (for loading what depends on order).
`write(func, *args)` goes to the database writer, a thread of its own that exists from `start()` (`App.__init__`) to `stop()`
(`App.OnExit`; every queued write is finished first). A task reaches widgets with `run_on_main` (waits); the main thread waits
with `Task.wait()`, which runs a `QEventLoop` without user input -- **never block the main thread on a task any other way**.
`gl=True` gives the thread a context shared through `QOpenGLContext.globalShareContext()`, made on the main thread; on every
task thread `with canvas.context:` does nothing. New threads ask for their context one at a time
(`TaskPool.context_lock`): all at once, the main thread made nine in one go and stalled for half a second. Used by `shapes.cache_primitives` (`MainFrame._open_project`) and project loading
(`objects/project.py`). `Task.wait(user_input=True)` lets the user's input through while waiting: only for a wait that has
locked what must not be edited (project loading). `write` carries the database writes (`database/db_connectors/sqlite_connector/write_queue.py`,
`config.py`); `writer_running()` says whether it can. Any thread may call it.

`post_to_main(func)` (2026-12-19) queues `func()` to the main thread through the dispatcher and returns at once: it only emits a queued signal, takes no pool lock and never blocks, so it is safe from `__del__` and from a thread that holds a lock (nothing uses it now: `qt_proxy.py` did before it became main-thread only; it is a candidate for removal). `run_on_main` is the waiting twin. The main-thread checks use `thread_ident.MAIN_THREAD_ID`.

#### step_batch.py

(2026-12-09) Work that several point moves of one change ask for, done once. `with one_pass():` around the change (the mouse
handler's drag step), `if later(func): return` in the callback. Used by the 3D and peg board wire rebuilds and the 3D
callback of `handlers/wire_slack_handler.py` (`last=True`: it runs after the rebuilds). A housing move had every wire
rebuild three times a step. ⚠ Nothing inside a drag step may rely on a wire's `length`/`obb`/`aabb` having followed a point
moved earlier in the same step.

**2026-12-28:** each thread has its own batch (`_PASS`).

#### system_info.py

`get()` / `describe()` -- physical core and logical thread counts and physical memory (total / available / used) for the startup log's Machine block (`Log.startup`), with no `psutil`: same hand-rolled approach as `process_memory.py`. Windows via `ctypes` (`GlobalMemoryStatusEx`, `GetLogicalProcessorInformationEx` counting the core records), Linux via `/proc/meminfo` and `/sys/devices/system/cpu/cpuN/topology`, macOS via the `sysctl` / `vm_stat` command line tools (available = free + inactive pages, as `psutil` reports it). Anything unreadable is `None` and logged as `unknown`, nothing is raised. Only the Windows branch has been run; the Linux and macOS branches were written from the documented formats and not run.

#### thread_ident.py

(2026-12-19, user's decision, application wide) `MAIN_THREAD_ID` = `threading.main_thread().ident`. "Am I on the main thread?" is `threading.get_ident() == MAIN_THREAD_ID`, not `threading.current_thread() is threading.main_thread()`: 78 ns against 148 ns measured on 3.14t. Import the name (`from .thread_ident import MAIN_THREAD_ID`), not the module. Imports nothing from the package. Used by `app.call_on_main_now`, `controlling_worker.py`, `gl/canvas_base/canvas_base.py` (`Refresh`/`update`/`repaint`), `splash_screen.py`, `step_batch.py`, `task_threads.py`, `gl/arena_buffer.py` and the claude_ai plugin's `qt/gui_call.py`. The worker's own check compares with `ControllingWorker._run_id`, set when `run()` starts. Left as they were on purpose: `memory_diagnostics.py` (asks about the detector object's own thread), `task_threads.TaskPool._choose` (the asking thread among the pool threads, not the main thread), thread names in the logger/`render_thread.py`, and the example scripts in `scraping/examples.py` (they need `Thread` objects). New code uses the ident.

## FOLDERS

#### add_handlers/

Placement-session ("Add X") handlers — one per object type per view. See `add_handlers/MAP.md`.

#### app_mixins/

Application-level mixins, most importantly the `CallbackMixin` reactive backbone. See `app_mixins/MAP.md`.

#### bounds/

Pooled bounding-box / wire-path storage, one set per view. See `bounds/MAP.md`.

#### concentric/

The concentric-twist packer, Qt-free: the rules as data and formulas (`rules.py`), the layer-building solver (`pack.py`) and the decision memory (`decisions.py`). See `concentric/MAP.md`.

#### crash_dump/

Crash-dump capture/writing. See `crash_dump/MAP.md`.

#### database/

The whole DB layer: catalog (`global_db`), per-project (`project_db`), seed/creation (`create_database`), and connectors. See `database/MAP.md`.

#### drag_handlers/

Per-object-type drag handlers for all three views. See `drag_handlers/MAP.md`.

#### exporter/

Project export. See `exporter/MAP.md`.

#### geometry/

Point/line/angle/quaternion primitives, including the `Point`/`Angle` halves of the callback backbone. See `geometry/MAP.md`.

#### gl/

OpenGL rendering: canvases, shaders, materials, culling, VBO/arena management. See `gl/MAP.md`.

#### gpu/

Per-vendor GPU memory monitoring. See `gpu/MAP.md`.

#### handlers/

Selection/interaction handlers, one per part type, plus the orthogonal wire-routing engine. See `handlers/MAP.md`.

#### image/

Image loading plus bundled icon/cursor/image assets. See `image/MAP.md`.

#### licenses/

Bundled third-party license text. See `licenses/MAP.md`.

#### logger/

Logging (handler + stdout/stderr redirection). See `logger/MAP.md`.

#### models/

See `models/MAP.md`.

#### objects/

Scene-object wrapper classes and their per-view (3D/schematic/pegboard) renderable counterparts. See `objects/MAP.md`.

#### pegboard_print/

True-scale, tiled printing of the peg board view with alignment marks on every sheet: page/tile layout maths, mark drawing, the per-tile GL renderer and the `QPrinter` job. See `pegboard_print/MAP.md`.

#### plugins/

The plugin registration framework, including the provider-agnostic AI plugin contract. See `plugins/MAP.md`.

#### resource_downloader/

Everything that collects the catalog's files (images, datasheets, CAD files, 3D models): the HTTP and file helpers that used to be `resources.py`, their errors, the worker thread pools, the manager and the model conversion. See `resource_downloader/MAP.md`.

#### ray_tracing/

Offline renderer (BVH-based). See `ray_tracing/MAP.md`.

#### rope_pull/

The peg-board rope-pull solver (keeps a wire's/bundle's peg-board polyline length matching its real 3D length while dragged). See `rope_pull/MAP.md`.

#### rotation_handlers/

The rebuilt protractor-style rotation gizmo, per view. See `rotation_handlers/MAP.md`.

#### scraping/

Point-and-click scraper authoring (non-UI logic). See `scraping/MAP.md`.

#### shapes/

Procedural geometry generators (box, sphere, cylinder, ...). See `shapes/MAP.md`.

#### themes/

Theme manager (Dark/Light). See `themes/MAP.md`.

#### ui/

Every Qt window/dock/dialog/widget in the app. See `ui/MAP.md`.

#### utils/

Stateless utility helpers (paths, conversions, mesh/geometry math). See `utils/MAP.md`.

#### wire_routing/

Orthogonal (H/V-only) auto-routing for the 2D schematic editor's wires. See `wire_routing/MAP.md`.

## DESIGN NOTES

Lasting rules and design notes moved here from the repo-root `MEMORY.md` on 2026-11-01 and trimmed the
same day: bug-fix narratives were dropped (git history has them), keeping only what still constrains
the code. Point-in-time -- verify claims against the current code before relying on them.



#### Import-time code must not touch shared state: PyCharm's skeleton generator imports every compiled module (2026-10-21)
PyCharm's skeleton generator (`generator3/core.py`, read in PyCharm CE 2024.1.3, which the user is staying on) runs `__import__` on every `.pyd`/`.so` under the interpreter's paths in throwaway worker processes named `Skeleton Generator Worker`. An old pip-installed, Cython-compiled copy of this package in `C:\Python3.11.14\Lib\site-packages` got imported, and because the logger redirects stderr at import, PyCharm's own tracebacks (a harmless `FileExistsError` race) landed in the app's log. PyCharm has no setting to turn this off and the user chose not to edit its helpers.
- **Guards (user's design):** the name is one constant, `SKELETON_WORKER_NAME` in `utils/paths.py` (re-exported as `utils.SKELETON_WORKER_NAME`), compared inline against `multiprocessing.current_process().name` in the module that owns the side effect (a constant, not a helper function or new module; a new `skeleton_generator.py` was rejected). `logger/log_handler.py` `Log.__init__` uses `NullLogHandler` and skips the stream redirect; `config.py` `_ConfigDB.open()` connects to an in-memory SQLite DB instead of `config.db` (import-time writes still need somewhere to land); `utils/paths.py` `get_appdata()` skips its `os.mkdir`.
- **Audit result, don't redo:** all other import-time code stays inside the process (declarative `SQLTable`/`UUIDField` construction, regex/`ord` tables, the daemon `OCPThreadWorker`, `CullingThreadPool`, `ImageLoader`, Qt `setAttribute` and `QSG_RHI_BACKEND` in `app.py`, `PYTHON_KEYRING_BACKEND` in `resource_downloader/manager.py`, a ctypes signature in `gpu/_dxgi_win.py`).
- **Apply:** new import-time code that creates files/folders, opens a database, installs a stream or exception hook, or touches the credential store needs the same inline guard. Scratch experiments that import these modules must sandbox `USERPROFILE`/`HOME`, pre-create `appdata/roaming`, and run on `C:\Python3.11.14\python.exe` (the `python` on PATH is `C:\Python310`, whose numpy/pandas don't match).

#### check_types.py runtime annotation check: rules (2026-07-30, rewritten 2026-10-22)
`check_types.do` is a runtime check of annotations that records only the calls that do not fit into `type_audit.sqlite3`; `python diagnostics/type_audit_report.py` lists them (see this directory's `check_types.py` entry and `diagnostics/MAP.md`). The old `isinstance` checker was dead code behind an unconditional `return func` and was deleted (commit `dfe1066`). It exists because Cython-compiled builds only reveal a bad type hint when that exact path runs after a full recompile (the user did that ~15 times in a row); a plain-Python check collapses the loop to run, read, fix. It is applied to 8,571 of 8,737 functions (innermost decorator, directly above `def`, below `@staticmethod`/`@classmethod`/`@property`), imported as `from <N dots> import check_types as _check_types` (dots = subdirectory depth + 1).
- **Typing rule:** `do` and `debug.logfunc` carry the ParamSpec signature `def f(func: Callable[_P, _R]) -> Callable[_P, _R]` and end in `cast(Callable[_P, _R], _instrument(func))`. A bare `-> Callable` made mypy/pyright/pyrefly treat every decorated function as untyped (no call-site argument checked, returns `Any`). **Everything else in `check_types.py` stays unannotated; do not add hints there**, and building the replacement function dynamically (`exec`, `types.FunctionType`, `functools.wraps`) is invisible to checkers. `debug.logfunc` is built the same way (typed trampoline over an unannotated `_logfunc`). **Never put the decorator on a function that is itself used as a decorator, or on one nested inside such a function.** The recorder only sees paths that actually ran; it complements the static tools.
- **Deliberately not decorated:** `check_types.py` itself, the `.pyx` files (`gl/culling`, `ray_tracing/bvh.pyx`), the whole `logger/` package (a check_types error is reported through logging; decorating it deadlocked `LogHandler.flush()`'s worker-thread barrier or blew the recursion limit) and the whole `resource_downloader/` package (the user: "I know all of that works properly"; a `multiprocessing.Lock`-typed parameter there did crash the old checker).
- **Annotation conventions the checker follows:** `list[X]` and bare `tuple[X]` (single type arg) mean any length, every item `X` (this codebase's convention, from a PyCharm-generated stub); multi-arg `list[...]`/`tuple[...]` document a fixed shape (e.g. `list[float, float, float]`). A union member that cannot be resolved (typically a `TYPE_CHECKING`-only forward ref, the standard way to dodge a circular import) is taken at face value, so that half is never validated; parsing the module's `TYPE_CHECKING` block to import the real module at call time was proposed and not pursued, so do not build it unless asked. Two classes sharing a custom metaclass are interchangeable when both are class objects (for `Config`'s `ConfigDB` sections). Annotation shapes still unhandled by the old checker: `typing.Literal[...]`, a bare `TypeVar`.
- **Real annotation bugs it caught (expect more):** `multiprocessing.Lock` (a factory function) instead of `multiprocessing.synchronize.Lock`; an sqlite `execute`/`executemany` wrapper returning `Generator[...]` copied from `iterdump()`; and `Quaternion.w/x/y/z` setters annotated `value: [float, _d]` (a list object, not a union). About half the rollout crashes were genuine hint bugs, so check the annotation before assuming a checker gap, and ask before extending the checker.
- **Diagnostics inside the decorator:** write via `sys.__stdout__.write(...)`, never bare `print()` (stdout may be redirected through app machinery that is itself decorated, and the wrapper would recurse).

#### CallAfter vs CallLater
`CallAfter` (`harness_designer/app.py`) emits a Qt signal; called from the main thread, sender/receiver share thread affinity so Qt uses a direct connection and the function fires synchronously — no deferral.

`CallLater` (`harness_designer/app.py`) uses `QTimer.singleShot(0, ...)`, which always defers until the event loop regains control after the current handler returns.

**Why:** Confirmed fix for the object-editor loading sequence in the 3D GL editor — the GL canvas needs to repaint to show selection state, and the busy cursor needs to be set, before heavy DB queries run. `CallLater` wrapping the object-editor load achieves this.

**How to apply:** Use `CallLater` when deferring work that must happen after the current call stack unwinds (e.g. after a selection signal has propagated and the GL canvas has painted). Use `CallAfter` only for cross-thread dispatch from background threads.
