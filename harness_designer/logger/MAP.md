## FILES

#### __init__.py

Everywhere else in the app does `from . import logger` (or `from ... import logger`) and then calls
`logger.info(...)`, `logger.error(...)`, etc. as if this module were the logger itself. That's implemented
here by constructing the one-and-only `Log` instance (from `log_handler.py`) and binding its methods
directly as module-level names (`startup`, `flush`, `print`/`print_block`, `info`/`info_block`,
`debug`/`debug_block`, `notice`/`notice_block`, `warning`/`warning_block`, `error`/`error_block`,
`traceback`, `database`/`database_block`, and `log_handler` itself) — a plain, traceable alternative to
proxying every attribute access through a dynamic lookup. Note `print = _log.print` deliberately shadows the
builtin at module scope.

#### log_handler.py

**One lock for all pandas (2026-12-20):** `PANDAS_LOCK` (an `RLock` at module level) is held around every pandas call in the log: the writer thread's `DataFrame` and `to_csv` for each entry (not the callback or the file write), `_create_logfile`, `read_log`, `read_archived_log`, and the log viewer's concat, filters and loaders (`ui/log_viewer/viewer.py` imports it). Reason: the app runs with `-X gil=0` and pandas is not safe from two threads at once; the process died with an access violation in `find_common_type` on the main thread (`viewer.py` `append_data` -> `pd.concat`) while the writer thread was building the next entry's frame (`crash_20261220_175726.log`). Hold it for a pandas call only, never while waiting for another thread. It does not nest with the warnings lock in a cycle: whoever prints a warning only queues an entry. Reading a cell (`.iat` in the model's `data()`) is not under it. A stress script (`D:\harness_designer_tmp\scripts\pandas_threads_stress.py`) did not reproduce the crash without the lock, so it does not prove the fix; it ran clean with it.


`LogHandler(threading.Thread)` — writes structured log entries to rotating CSV log files, entirely on its
own worker thread (named `Log Writer`). `Log._write_lines`/`_write_block` build each entry with `build_message()`
on the *calling* thread, which records `threading.current_thread().name` in the entry's `thread` field; `write()` then
`put()`s the entry on a `queue.SimpleQueue`. It never touches pandas or the CSV file and takes no lock, so callers never
stall on log I/O. `run()` (this thread's body) sleeps in `get()` while the queue is empty and is the only code that
writes. The same queue carries `flush()` barriers (a `threading.Event` each) and the `_STOP` marker `stop()` sends.
**Columns:** `LOG_COLUMNS = ['timestamp', 'level', 'thread', 'message']` is the one definition of the CSV header, of the
entry dict order and of the log viewer's table; there is no backwards compatibility with three-column files (the app is
unreleased), so delete any log files written before the `thread` column existed: the handler resumes the newest
`pending` file and would append four-field rows under its three-column header. Log/archive files are named after the date
range they cover (the active file is suffixed `" - pending"` until it rotates out, then renamed with its end
timestamp; colons aren't legal in Windows file names, so the time portion uses periods). Files rotate past
`Config.max_logfile_size`, bundle into a ZIP `.archive` once `Config.num_logfiles` is reached, and the oldest
archive is evicted once `Config.num_archives` is hit. `flush()` blocks until everything queued before the
call is both written and flushed to disk — `error()`/`traceback()`/`database()` rely on this guarantee.
`read_log()`/`read_archived_log()` **must parse `'timestamp'` via `pandas.read_csv(parse_dates=...)` itself,
never via a post-hoc `df['timestamp'] = ...` reassignment** — in the frozen app this module is
Cython-compiled, so `df` has no Python frame to be a local of, and pandas 3.x's chained-assignment detection
misattributes a spurious `ChainedAssignmentError` to an unrelated pure-Python frame below it. `Log` (also in
this file) is the application logger that routes `print`/`info`/`debug`/etc. calls into `LogHandler` entries
and owns the `redirect.py` stdout/stderr wrappers; `startup()` writes the one-time startup banner as three log entries: the "started"/version banner, a GL block (read from `..gl.info`) and a Machine block (platform, Python, and `system_info.describe()`'s core/thread counts and physical memory); the GL and Machine blocks start with a newline, as does the GPU block `App._log_gpu_info()` writes right after. **Skeleton-generator mode:** PyCharm builds stubs by importing every compiled module in the project interpreter, each in a throwaway worker process named `Skeleton Generator Worker` (so an installed copy of this package is imported without the app ever starting). `Log.__init__` compares `multiprocessing.current_process().name` with `utils.SKELETON_WORKER_NAME` and, there, uses `NullLogHandler` (every method a no-op) instead of `LogHandler`, and skips the `redirect.StdOut`/`StdErr` wrappers. A no-op stand-in is needed rather than just not starting the thread: `LogHandler.__init__` itself creates the log folder, finalizes leftover `pending` files and opens a new one, and an unstarted handler's `flush()` blocks forever (so the first `error()` call would hang).

**Callback and shutdown (2026-12-09):** the writer thread calls the bound callback directly. The callback owns the hop to the GUI: the log viewer's `new_data` is decorated with `app.call_on_main_now`, which queues the call to the main thread without making the writer wait (the decorator cannot be used in this file: `app` imports the logger before the decorator exists). A callback that touches the GUI must also catch its own errors and not log them (see `ui/log_viewer/MAP.md`). `write()` drops entries once the handler is stopped, `flush()` returns at once when the worker is stopped or not running (it used to wait for ever on a barrier nothing would release), and `run()` releases any barrier still queued when it exits. Stand-in checks: `D:\harness_designer_tmp\scripts\log_handler_check.py` and `log_to_viewer_thread_check.py`.

**Drain at exit (2026-12-09):** `LogHandler.__init__` registers `stop()` with `atexit`, because the writer is a daemon thread: it covers the exits that do not reach `App.OnExit` (which `MainLoop` calls, and which closes the log).

#### redirect.py

`_StreamRedirector(io.TextIOWrapper)` — shared buffering/mirroring plumbing for `StdOut`/`StdErr`, which
mirror `sys.stdout`/`sys.stderr` into the logger one completed line at a time (buffers partial text until
`'\n'`, mirrors writes to the real console when one exists, and implements the passthrough methods needed
so code elsewhere still sees a normal file-like object). Which real stream gets wrapped and which `Log`
method a completed line goes to is written directly in each subclass as a plain, fixed call
(`self._logger.info_block(text)` / `self._logger.stderr_block(text)`) rather than resolved through
`getattr` — easy to trace by reading, and something Cython can see and type at compile time.

**Off switch:** when `HARNESS_DESIGNER_NO_LOGGING` is set to anything (`log_handler.NO_LOGGING_VARIABLE`), `Log()`
uses `NullLogHandler` and leaves `sys.stdout`/`sys.stderr` alone, as in the PyCharm skeleton worker. `python -m builder`
sets it before importing the app. `NullLogHandler` answers the log viewer with no files.

**`StdErr` must never wait for the writer thread** (found 2026-12-16). Python holds its warnings lock while it
prints a warning, and the writer takes that lock (pandas, in `to_csv`). `StdErr` used to call `error_block`, which
flushes, so on 3.14 the first warning anywhere deadlocked the process: CI's "Build installer" step printed one GIL
warning and then hung for hours, and the app itself would freeze the same way. `Log.stderr_block` queues the entry
without flushing. Do not call `flush()`, `error()` or `traceback()` from anything a warning can reach.
