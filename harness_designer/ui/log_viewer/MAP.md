## FILES

#### __init__.py

Re-exports the module as `_logviewer` only; no public symbols of its own.

#### logviewer.py

`LogViewer(_dock_base.DockBase)` -- the dock wrapper, `__init__(self, mainframe: '_mainframe.MainFrame')`. `LogViewerPanel(_viewer.ViewerPanel)` subclasses `viewer.py`'s generic panel to specialize it for the app's own rotating log files (via `..dock_base` and `...logger.log_handler.RotationEvent`).

#### viewer.py

Every pandas call here (the model's `DataFrame`/`concat`, the active buffer, the filters, the date and hour loaders and the fallback frames) runs under `log_handler.PANDAS_LOCK`, because the log writer thread builds frames at the same time (see `logger/MAP.md`). A loader thread reading a big file holds it for the read, which can make a new log row wait on the main thread for that time.


`ViewerPanel` -- the generic log-tailing panel: reads a log file off the GUI thread (`threading`, `os`), using `pandas` to parse/filter rows, and reacts to `...logger.log_handler.RotationEvent` so it keeps following the current file across a log-rotation boundary rather than silently going stale. `logviewer.py`'s `LogViewerPanel` is this panel specialized for the app's own log output; the generic base is kept separate so a differently-sourced log (if one is ever added) could reuse it without inheriting app-specific wiring.

**Shutdown crash fixed (2026-12-09):** the log of the 2026-12-08 run ended in an endless chain of `RuntimeError: ... VirtualLogListCtrl already deleted` (two crash dumps). `DockBase.Destroy` only calls `deleteLater()` on the panel, so `ViewerPanel._is_destroyed`, which `new_data` checks, was never set for the log viewer; log lines still queued by `CallAfter` then ran against deleted widgets, and each failure was itself logged, queued to the viewer and failed again. `LogViewer.Destroy` now calls `ViewerPanel.Destroy`. The bug is older than the controlling worker, but the worker's `CallLater` gives the event loop more turns before `quit()` in `MainFrame.closeEvent`, so the late lines get a chance to run. `LogHandler` has no unbind, so a destroyed panel stays bound and just ignores what it is sent.

**Thread column (2026-12-09):** the table now has four columns, `Timestamp`, `Level`, `Thread`, `Message`, taken from `log_handler.LOG_COLUMNS` (`_LogModel._COLS`; `columnCount` is `len(_HEADERS)`). Message is no longer column 2: the module constant `_MESSAGE_COL` (derived from `LOG_COLUMNS`) is used for the multiline delegate and for the stretch column, and every empty frame is built with `columns=LOG_COLUMNS`. Add a column in `LOG_COLUMNS` and `_HEADERS` together.

**Main-thread hop (2026-12-09):** `ViewerPanel.new_data` is decorated with `@app.call_on_main_now`. The log writer thread calls it directly and the decorator passes each call to the main thread. It catches its own errors and writes them once per run of failures to `sys.__stderr__`: logging them would feed the same method again.
