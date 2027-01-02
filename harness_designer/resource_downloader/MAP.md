## FILES

#### __init__.py

Imports and `__all__` only (no code), by the rule for every `__init__.py` in this repository. Re-exports what the rest of the application uses: the `RESOURCE_TYPE_*` constants, the error classes, `requests_get`, `handle_cookie`, `collect_resource` and `DownloadManager`, so callers write `resource_downloader.collect_resource` (`from ... import resource_downloader as _resource_downloader`). It does not import `image_handler`, `model_handler`, `model_convert` or `db_broker`: `DownloadManager.start` does, so importing the package does not load OCP, pyfqmr or pyassimp. The package is the merge (2026-12-21) of the old `process/` folder and `resources.py`; behaviour was not changed. Checked with `D:\harness_designer_tmp\scripts\resource_downloader_import_check.py` (14 checks, OCP stubbed); not run in the app.

#### collect.py

(was the bulk of `resources.py`) `collect_resource(con, image_type, in_path)`: brings a local file or a URL into the managed storage under a new UUID name and returns `(uuid, file type id)` (for a model the full path in place of the uuid). `_download_image` / `_download_model` fetch with `network.requests_get` (a zip is searched for the first file with a known extension), `_reformat_image` makes the 256x256 RGBA preview of an image. It reads the settings and `file_types` through the connector it is given (`con`), so it is called with a worker thread's own connection; it runs on several pool threads at once and its thread safety has not been checked. The `RESOURCE_TYPE_*` category numbers are in `constants.py`.

#### constants.py

The request headers (`header`, a browser-like set) and the resource categories `RESOURCE_TYPE_IMAGE` (1), `RESOURCE_TYPE_DATASHEET` (2), `RESOURCE_TYPE_CAD` (3) and `RESOURCE_TYPE_MODEL` (4). Constants only.

#### db_broker.py

The database connection broker used by the worker threads (one connection per thread, so a commit on one never commits another's half-done work): `BaseConnector` defines the shared `execute`/`fetchall`/`commit`/`close` surface, with `MySQLConnector` and `SQLiteConnector` subclasses. `MySQLConnector` opens its connection with `database/db_connectors/mysql_connector/pymysql_setup.py` (the same settings the app uses), in autocommit mode so a worker never keeps reading an old snapshot, and rewrites `?` placeholders to PyMySQL's `%s`. The SQLite connector opens the same on-disk file the main process already has open in WAL mode (MEMORY.md "SQLite runs in WAL mode") — a second connection from a worker thread is fine on a local disk, but not on a network share.

#### exceptions.py

`ResourceException` and the errors raised while collecting a resource: `RequestsError` (message, code, url), `ImageReadError`, `SaveFileError`, `RemoveFileError`, `FileTypeNotSupportedError` and `ExistingFileNotFoundError`. Each sets `__msg__` and a numeric `code` (the pool handlers store the code as the resource's error; `image_handler._NO_RETRY` lists the codes a retry cannot help).

#### image_handler.py

`ImageHandler` (a `pool.Handler`; was `image_process.py`): downloads and registers the missing images, datasheets and CAD files (`RESOURCE_TYPE_*`). Each pool thread opens a database connection of its own in `open()`; the only write it makes is `uuid` and `file_type_id` on the row. Progress (steps 1-5) and errors go to the main thread with `app.CallAfter`, where the row's `set_progress`, the resource state's `update_progress`/`set_error`/`delete` and `download_complete` run. Errors in `_NO_RETRY` set `allow_retry` False. An exception that escapes `run` is reported by the pool through `fail()` (-10000).

#### manager.py

`DownloadManager` (not a thread; `MainFrame.download_manager`; named `ProcessManager` / `process_manager` until 2026-12-21, when the child processes were long gone): `start(credentials)` builds the two pools, called by the SQLite and MySQL connectors once they are connected, with the details a worker connection needs (the shape `db_broker.connect_to_database` reads). `get_image`/`get_datasheet`/`get_cad` queue to the image pool, `get_model` to the model pool; `stop()`/`is_stopped` drive the shutdown the main window waits on. `MODEL_QUEUE_LIMIT` (3) and `IMAGE_QUEUE_LIMIT` (10) are the numbers the pools use. Each conversion has a progress bar of its own, kept by `MainFrame` under the model's id (`start_progress` at step 1, removed at the last step or on an error); `model_step`/`model_error` are called on pool threads and send everything that touches widgets or rows through `app.CallAfter`. The 4-core minimum check stays in `__init__`. `wait_for_models()` (never on the main thread) returns when nothing is queued or converting and what was reported has run on the main thread. `show_model_errors = False` logs a failed conversion instead of opening a dialog: `MainFrame._download_example_models` uses both behind the splash, which stays on top of other windows. `start` imports `image_handler` and `model_handler` (the only place that does). Dialogs raised from an exception caught on a background thread here must be marshaled onto the main Qt thread via `app.CallAfter` -- this file is MEMORY.md's own reference pattern for that ("Never let exceptions propagate").

#### model_convert.py

(the first half of the old `model_process.py`) Reading a 3D model file and turning it into a mesh, with no database and no pool thread: `ModelException` / `ModelLoadError`, `_ocp_read_shape`, `_load_with_assimp`, `_load_vrml`, `_read_cad_shape`, `_load_step`, `_load_iges`, and the four functions `model_handler` calls: `load_model` (was `_load`), `center_model` (was `_center_model`), `reduce_triangles` (was `_reduce_triangles`; pyfqmr) and `find_assembly_markers`. Imports OCP, pyfqmr and pyassimp. The VRML and IGES notes of the old entry still hold: VRML is read with OCP's `VrmlAPI_CafReader`, where both `SetFileLengthUnit` and `SetSystemLengthUnit` have to be set (left unset it negates every coordinate), and it rejects a whole file that uses `ROUTE` statements or a texture `url` list with more than one string; an IGES part has one root per surface or curve, so `_read_cad_shape` uses `OneShape()` and rejects an empty mesh (error -10007).

#### model_handler.py

(the second half of the old `model_process.py`) The pool handler for models: `ModelHandler` (`pool.Handler`), `_Conversion` (one conversion on a thread of its own, which the pool thread waits for up to `Config.resources.model_watchdog_timeout`; see DESIGN NOTES) and `_Cancelled`; `MODEL_ERROR_TITLE` and `MODEL_WATCHDOG_TITLE` are the titles of its error dialogs. It calls `model_convert` to read, centre and simplify, computes the smooth and face normals, and saves the result as an uncompressed `.hdm` file (a text header, then the plain `.npy` data; see `utils/hdm.py`) at `<model_dir>/<uuid[:2]>/<uuid>.hdm`: only metadata (uuid, vertex_count, aabb, obb) goes to the DB. See CODEBASE_MAP.md's "3D rendering pipeline" section for how the saved file is later streamed into the GPU via `utils.load_hdm(mmap_mode='r')`.

#### network.py

(from `resources.py`) `requests_get(url, is_retry=False, **kwargs)` returns `(response, content_type, url)`; for each request it builds a `CookieJar` from `COOKIES` (the cookies kept by domain) and calls `requests.get`, so it reuses no connection. `handle_cookie(response)` keeps the cookies of a response that name a domain. `COOKIES` is shared by every thread that downloads. The TE site needs its cookies handled by hand here, so test any change against it. `performance_notes/resource_downloader/network.md` lists the latent problems found by reading (an `except` that reads `err.response.status_code` when `response` is `None`).

#### pool.py

`WorkerPool` / `Handler` / `Job`: threads, each with a queue of its own, that work through jobs. See DESIGN NOTES "Download pools" for the rules. `max_threads()` is the logical processors minus one (`os.process_cpu_count()` on 3.13+, honouring the CPU affinity), never less than one. Everything shared is guarded by the pool's one lock, and each thread waits on a `Condition` made on that lock; a thread that ends takes itself out of the pool's list inside the same locked step that decided it was idle, so `add` cannot queue to a thread that is leaving.

**Drift note:** CODEBASE_MAP.md's old `process/` listing and MEMORY.md's check_types.py rollout entry both still name a `db_process.py` ("database worker process"). It does not exist on disk — confirmed deleted in commit `de93046` ("changes database row id's to be a UUID"), the same change that moved project-db row ids to UUIDs. Whatever it did is now presumably covered by `db_broker.py` directly; nothing currently imports a `db_process` module. A `multiprocessing.Lock`-typed parameter in that now-deleted file actually crashed the `check_types.py` checker (annotated as the factory function `multiprocessing.Lock` instead of the real class `multiprocessing.synchronize.Lock`), and the whole former `process/` part of this package — `pool.py`, `manager.py`, `db_broker.py`, `image_handler.py`, `model_convert.py`, `model_handler.py` — is deliberately left undecorated with `@_check_types.do` on the user's explicit instruction ("I know all of that works properly"), not because of a lingering checker bug; don't add the decorator here without checking with the user first. (`collect.py`, `exceptions.py` and `network.py`, which came from `resources.py`, are decorated as they were.) Also worth knowing: this package imports none of the project-db or id-generation code (`harness_designer/database/MAP.md` DESIGN NOTES "Project row-id collision safety") — this package does genuinely heavy DB/model/image I/O, but it never mints project row ids.

## FOLDERS

None. (This package was `process/` until 2026-12-21, when `resources.py` was merged into it.) The Windows credential-store cleanup package (`clean_creds/`) was removed on 2026-12-17: its only caller, `CredManager`, went away with the child processes, and the credentials are now passed in memory.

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
Choices made while writing it: the credentials reach the pools as a dict from the connectors, so nothing is stored in the OS credential store any more; a model conversion runs on a helper thread that the pool thread waits for, because a thread cannot be killed -- on the watchdog time the conversion is abandoned (a `Cancelled` stops it at its next step, before it saves anything), the job is retried once with the coarse tessellation, and a second timeout is the error. A conversion stuck inside OCCT keeps its processor busy until the call returns. A native crash inside OCP, pyassimp or pyfqmr now takes the app down. `collect.collect_resource` (then `resources.collect_resource`) runs on several threads at once; its file could not be read when this was written (the privacy plugin refused it), so its thread safety is not checked.

#### Silent exit while models downloaded during a project load (fixed 2027-01-01)
Cause, read from a `cdb` dump: `MainFrame.set_progress` called `processEvents()`, and it runs from posted events (the load's progress, each conversion's 11 steps). With reports queued, each one ran inside the one before (56 model reports deep in the dump) until the main thread's stack overflowed; Windows ends such a process without an error event or a dump. `set_progress` no longer processes events (see `ui/MAP.md`). The conversions were not at fault: about 130 full conversions and 504 overlapped OCCT read-and-mesh calls on six threads with the GIL off gave no crash and no wrong result. Found along the way: six conversion threads ran no faster than one, because the per-vertex Python loop in `model_convert._ocp_read_shape` serializes them. To catch such an exit again: `cdb -hd` (no debug heap) with `sxe sov`, and `-o` only if the script does not quit on any process's exit.

#### TE model downloads: ~29k catalog models point at IGES, not STEP (found 2026-10-23)
`models3d.path` for TE parts is `...DocFormat=3d_igs.zip` on 29,215 of 45,651 TE models and `3d_stp.zip` on 16,436, spread evenly over housings/terminals/seals/covers. User: the data was scraped about a year earlier and the STEP may not have been published yet, so many IGES entries probably have a STEP now (checked by hand for seal 2399667-3, both files exist). Nothing in this repo or the sibling's `.py` files builds those TE URLs; they sit in the catalog data. Open idea, not done: re-check TE for a STEP and rewrite `3d_igs.zip` to `3d_stp.zip` in the sibling build.
- The IGES loader bug this exposed (fixed 2026-10-23): `XSControl_Reader.Shape()` returns only root 1. An IGES part has one root per surface/curve (2399667-3: 71 roots, the first an edge, 69 faces), so it tessellated to nothing and `compute_normals` died with an unrelated `IndexError`. `model_convert._read_cad_shape` now uses `OneShape()` and also checks the `ReadFile` status and rejects an empty mesh (error -10007).
