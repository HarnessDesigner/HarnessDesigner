## FILES

#### __init__.py

Package init; no real logic of its own.

#### connector.py

`SQLConnector(ConnectorBase)` plus `_enable_wal()`. **Old log files are deleted before a download (2026-12-31):** when the database file is missing, `connect()` removes any `-wal` / `-shm` / `-journal` left beside it. Before this, a `-wal` left by a deleted database was replayed onto the newly downloaded one and wiped its tables (seen after a failed start followed by deleting only the `.db`). The logs of a database that still exists are never touched: that is how SQLite recovers after a crash. `close()` does nothing when there is no connection, so it can follow a failed `connect()` or be called twice. **SQLite runs in WAL mode (decided 2026-09-20).** `_enable_wal()` is called right after `sqlite3.connect()` (`journal_mode=WAL`, `synchronous=NORMAL`, the latter only applied if WAL actually took). Why: measured on the user's machine, a default-mode commit costs ~3 ms whether it carries 1 row or 8, and `update()`/`batch_update()`/`insert()` all commit — a live drag was paying ~6-10 commits per mouse move (~20-30 ms of disk waiting per move); with WAL, a commit is ~0.02 ms. Costs accepted as part of that decision: `-wal`/`-shm` sidecar files exist while the app runs (folded back on a clean `close()`, recovered automatically after a crash); copying the `.db` file while the app is running can miss the newest commits — always copy `-wal`/`-shm` alongside it and open the copy `mode=ro`, never the live files, when inspecting a running project's data. After a power failure (not an app crash) the last few commits can be lost, never corruption. Not possible on network shares/read-only files — `_enable_wal` then logs a warning and leaves SQLite's defaults in place. WAL is stored in the database file itself, so it stays on for any other connection that opens the same file (`resource_downloader/db_broker.py` opens it from another process). The real lever on a hot write path (mouse-move handlers, drags) is the NUMBER OF COMMITS, not row count — batch writes into one `batch_update` rather than one write per row (see `project_db/MAP.md`).

**One cursor per thread (2026-11-11):** `_cursor` is a property: each thread gets its own cursor on the one connection (`check_same_thread=False`). The shared cursor broke a statement of one thread in the middle of another's (`sqlite3.ProgrammingError: Recursive use of cursors not allowed`, or one thread's `fetchall` returning the other's rows). Seen when a housing was dragged while the circuit editor's worker thread (`_BuildWorker`) was reading the project: the lookup of the housing's child points failed after the housing had moved, so the terminals stayed behind (a housing 245 mm from its terminals). Checked with four threads of execute + fetchall (`twist/cursor_thread_test.py`). The in-memory table caches are still not locked.

**One statement at a time, no statement cache (2026-12-09):** `execute`, `executemany` and `commit` take `self._lock`, and
the connection is opened with `cached_statements=0`. A cursor per thread was not enough: two threads running the same SQL
text got the same cached prepared statement, and one read no row for a row that was there (project load failing with
`IndexError` in 3 runs of 6).

**Writes go to the writer thread (2026-12-09):** with WAL on, `execute` / `executemany` of an INSERT, UPDATE, DELETE or
REPLACE put the statement in the write buffer (`write_queue.py`) and return `None`; `commit` hands the transaction over without
waiting. Everything else (reads, DDL) first calls `drain()`, so it sees every earlier write, and `lastrowid` waits too. Without
WAL, or with no writer running (before `task_threads.start()`, after exit, build scripts), statements run on the calling thread
as before. Code that reads the file on a connection of its own has to call `drain()` first (`ui/dialogs/part_search.py`).

`connect()` sets `self.downloaded` (2026-12-31): `True` only when the database file was missing and the release was downloaded and unpacked. Its return value is not that: it is `True` for any successful connect.

#### settings_dialog.py

Placeholder module for future SQLite connector settings dialogs — not yet implemented (MySQL's equivalent, `mysql_connector/settings_dialog.py`, is a real dialog; this one has no real content beyond its own docstring).

#### sql_table.py

SQLite-flavored `SQLTable`/`SQLField`/`SQLFieldReference` and field-type subclasses (`PrimaryKeyField`, `UUIDField`, `TextField`, `FloatField`, `BytesField`, `IntField`, ...) — the SQLite-side mirror of `mysql_connector/sql_table.py`'s schema-definition helpers.

#### write_queue.py

(2026-12-09) The write buffer (the user's design: any thread passes data in; the writer takes what is there and empties it).
`WriteQueue.add` gathers a thread's statements, `commit` moves them into `_buffer` and asks the writer thread
(`task_threads.write`) to empty it; `_lock` guards the buffer. Writes run in order on the writer's own connection
(`synchronous=NORMAL`), one transaction per commit, a failing statement reported and the rest still written. `drain` is a plain
event wait (never an event loop: it is called from inside reads). `flush` also takes uncommitted statements; `App.OnExit` calls
`flush_all()` before stopping the threads. Only the frame names of the caller are kept for error reports:
`traceback.extract_stack` cost 70 us on every write. **Compiled builds (2026-12-17):** Cython functions make no Python
frames, so `sys._getframe(3)` raised `ValueError: call stack is not deep enough` and the database did not open in the
installed app. `_callers` returns `[]` then; a write error there is reported with its SQL but without the compiled
callers.
