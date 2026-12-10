## FILES

#### __init__.py

Exports `ProcessManager`. The package holds the worker threads that download images, datasheets, CAD files and 3D models in the background, so the UI never blocks.

#### db_broker.py

The database connection broker used by the worker threads (one connection per thread, so a commit on one never commits another's half-done work): `BaseConnector` defines the shared `execute`/`fetchall`/`commit`/`close` surface, with `MySQLConnector` and `SQLiteConnector` subclasses. `MySQLConnector` opens its connection with `database/db_connectors/mysql_connector/pymysql_setup.py` (the same settings the app uses), in autocommit mode so a worker never keeps reading an old snapshot, and rewrites `?` placeholders to PyMySQL's `%s`. The SQLite connector opens the same on-disk file the main process already has open in WAL mode (MEMORY.md "SQLite runs in WAL mode") — a second connection from a worker thread is fine on a local disk, but not on a network share.

#### image_process.py

`ImageHandler` (a `pool.Handler`): downloads and registers the missing images, datasheets and CAD files (`RESOURCE_TYPE_*`). Each pool thread opens a database connection of its own in `open()`; the only write it makes is `uuid` and `file_type_id` on the row. Progress (steps 1-5) and errors go to the main thread with `app.CallAfter`, where the row's `set_progress`, the resource state's `update_progress`/`set_error`/`delete` and `download_complete` run. Errors in `_NO_RETRY` set `allow_retry` False. An exception that escapes `run` is reported by the pool through `fail()` (-10000).

#### manager.py

`ProcessManager` (not a thread; `MainFrame.process_manager`): `start(credentials)` builds the two pools, called by the SQLite and MySQL connectors once they are connected, with the details a worker connection needs (the shape `db_broker.connect_to_database` reads). `get_image`/`get_datasheet`/`get_cad` queue to the image pool, `get_model` to the model pool; `stop()`/`is_stopped` drive the shutdown the main window waits on. `MODEL_QUEUE_LIMIT` (3) and `IMAGE_QUEUE_LIMIT` (10) are the numbers the pools use. The model progress bar is kept here: with several conversions running it shows whichever reported last and goes away with the last one; `model_step`/`model_error` are called on pool threads and send everything that touches widgets or rows through `app.CallAfter`, under one lock so the calls reach the main thread in the order the steps happened. The 4-core minimum check stays in `__init__`. Dialogs raised from an exception caught on a background thread here must be marshaled onto the main Qt thread via `app.CallAfter` -- this file is MEMORY.md's own reference pattern for that ("Never let exceptions propagate").

#### model_process.py

3D model processing worker: imports source CAD files (STEP/IGES/VRML via OCP, others via pyassimp), simplifies the mesh (pyfqmr), computes smooth + face normals, and saves the result as an uncompressed `.hdm` file (a text header, then the plain `.npy` data; see `utils/hdm.py`) at `<model_dir>/<uuid[:2]>/<uuid>.hdm` — only metadata (uuid, vertex_count, aabb, obb) goes to the DB. Defines `ModelException`/`ModelLoadError`, `ModelHandler` (the pool handler) and `_Conversion` (one conversion on a thread of its own, which the pool thread waits for up to `Config.resources.model_watchdog_timeout`; see DESIGN NOTES). See CODEBASE_MAP.md's "3D rendering pipeline" section for how the saved file is later streamed into the GPU via `utils.load_hdm(mmap_mode='r')`. VRML is read with OCP's `VrmlAPI_CafReader`: both `SetFileLengthUnit` and `SetSystemLengthUnit` have to be set (left unset it negates every coordinate), and it rejects a whole file that uses `ROUTE` statements or a texture `url` list with more than one string.

#### pool.py

`WorkerPool` / `Handler` / `Job`: threads, each with a queue of its own, that work through jobs. See DESIGN NOTES "Download pools" for the rules. `max_threads()` is the logical processors minus one (`os.process_cpu_count()` on 3.13+, honouring the CPU affinity), never less than one. Everything shared is guarded by the pool's one lock, and each thread waits on a `Condition` made on that lock; a thread that ends takes itself out of the pool's list inside the same locked step that decided it was idle, so `add` cannot queue to a thread that is leaving.

**Drift note:** CODEBASE_MAP.md's `process/` listing and MEMORY.md's check_types.py rollout entry both still name a `db_process.py` ("database worker process"). It does not exist on disk — confirmed deleted in commit `de93046` ("changes database row id's to be a UUID"), the same change that moved project-db row ids to UUIDs. Whatever it did is now presumably covered by `db_broker.py` directly; nothing currently imports a `db_process` module. A `multiprocessing.Lock`-typed parameter in that now-deleted file actually crashed the `check_types.py` checker (annotated as the factory function `multiprocessing.Lock` instead of the real class `multiprocessing.synchronize.Lock`), and the whole `process/` package — `manager.py`, `db_broker.py`, `image_process.py`, `model_process.py`, `clean_creds/` — is deliberately left undecorated with `@_check_types.do` on the user's explicit instruction ("I know all of that works properly"), not because of a lingering checker bug; don't add the decorator here without checking with the user first. Also worth knowing: `process/` imports none of the project-db or id-generation code (`harness_designer/database/MAP.md` DESIGN NOTES "Project row-id collision safety") — this package does genuinely heavy DB/model/image I/O, but it never mints project row ids.

## FOLDERS

#### clean_creds/

Windows-only credential-store cleanup. Nothing calls it any more: its only caller was `CredManager`, which went away when the child processes did (the credentials are now passed in memory). See `clean_creds/MAP.md`.

## DESIGN NOTES

Lasting rules and design notes moved here from the repo-root `MEMORY.md` on 2026-11-01 and trimmed the
same day: bug-fix narratives were dropped (git history has them), keeping only what still constrains
the code. Point-in-time -- verify claims against the current code before relying on them.

#### Download pools (user, 2026-12-06): threads, not processes
The image/datasheet/CAD downloads and the model downloads-with-conversion run on thread pools (`pool.py`), replacing the two child processes. Rules the user set:
- One thread per pool starts with the app and never ends; it sleeps while its queue is empty.
- Each thread has a queue of its own. A job goes to the first thread with fewer than `queue_limit` jobs (the one it is working on counts); when all are at the limit a new thread starts for it; at `max_threads()` (logical processors - 1, per pool) the thread with the fewest jobs gets it, the first of them on a tie. So the limit is only where new threads start: models 3, images (and datasheets, CAD) 10.
- A thread that empties its queue waits `IDLE_EXPIRY` (120 s) for more work and then ends, unless it is the first one.
- Same object queued again: dropped, unless its priority is better than the queued one (that replaces it); dropped while it is being worked on. Priority: lower first, then the order queued; models all have priority 0.
Choices made while writing it: the credentials reach the pools as a dict from the connectors, so nothing is stored in the OS credential store any more; a model conversion runs on a helper thread that the pool thread waits for, because a thread cannot be killed -- on the watchdog time the conversion is abandoned (a `Cancelled` stops it at its next step, before it saves anything), the job is retried once with the coarse tessellation, and a second timeout is the error. A conversion stuck inside OCCT keeps its processor busy until the call returns. A native crash inside OCP, pyassimp or pyfqmr now takes the app down. `resources.collect_resource` runs on several threads at once; its own file (`resources.py`) could not be read when this was written (the privacy plugin refused it), so its thread safety is not checked.

#### TE model downloads: ~29k catalog models point at IGES, not STEP (found 2026-10-23)
`models3d.path` for TE parts is `...DocFormat=3d_igs.zip` on 29,215 of 45,651 TE models and `3d_stp.zip` on 16,436, spread evenly over housings/terminals/seals/covers. User: the data was scraped about a year earlier and the STEP may not have been published yet, so many IGES entries probably have a STEP now (checked by hand for seal 2399667-3, both files exist). Nothing in this repo or the sibling's `.py` files builds those TE URLs; they sit in the catalog data. Open idea, not done: re-check TE for a STEP and rewrite `3d_igs.zip` to `3d_stp.zip` in the sibling build.
- The IGES loader bug this exposed (fixed 2026-10-23): `XSControl_Reader.Shape()` returns only root 1. An IGES part has one root per surface/curve (2399667-3: 71 roots, the first an edge, 69 faces), so it tessellated to nothing and `compute_normals` died with an unrelated `IndexError`. `model_process._read_cad_shape` now uses `OneShape()` and also checks the `ReadFile` status and rejects an empty mesh (error -10007).
