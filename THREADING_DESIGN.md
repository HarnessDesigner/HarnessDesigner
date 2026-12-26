# Threading design: controlling worker, processing pool, database writer

**Status (2026-12-02): design only. None of it is in the code, and nothing goes in until the user asks.**

Goal: a stepping stone to free-threaded Python (3.14t). Move work off the main thread now, in a way that does not
change how the app behaves on today's Python and starts running in parallel once the interpreter lock (GIL) is gone.
The main thread stays the only one that touches the GUI.

## 1. Threads

| Thread | Runs |
|---|---|
| Main | Qt, painting, OpenGL, widgets. Event handlers only pass work on. |
| Controlling worker (one) | Jobs from its queue, in order. Owns ordering and idle detection. |
| Processing pool (fixed count) | Self-contained computation: plain data in, plain result out. |
| Database writer (one) | Every write, one transaction at a time, in order. |

Existing threads (culling pool, OCP worker, log handler, key repeat, dialog workers) are left as they are. The model
and image downloads have thread pools of their own (section 10), separate from the processing pool.

## 2. Controlling worker (settled with the user)

- After each job the worker sends an empty `CallAfter` and waits for it. That gives the main thread its turn
  (typical 0.06-0.07 ms when it has nothing to do).
- `CallAfter` from the worker waits until the main thread ran the call. `CallLater` creates a zero timer on the main
  thread through `CallAfter`; the timer puts the call at the back of the worker queue; the worker then runs it on the
  main thread.
- Idle = the worker queue stayed empty for **1 second**. Idle callbacks run once (repeating those that return
  `True`), on the main thread, one step at a time through `CallLater`. Their own steps do not count as activity.
  Then the worker waits with no timeout.
- With the pool added, idle must also mean "no pool task outstanding".
- A drag or two-click placement paused for more than a second looks idle: database cleanup must skip its step while
  one is active.

**Status (2026-12-08): built and wired in.** `harness_designer/controlling_worker.py`; `app.CallAfter`, `app.CallLater` and the new `CallOnWorker`, `CallWhenIdle` and `StopWorker` go through it (see its entry in `harness_designer/MAP.md`). Tested with stand-ins on 3.14t only. Not done yet: the idle test does not look at a pool, and `StopWorker` is called last in `closeEvent`, not before the pool is stopped.

**Canvas events (2026-12-08):** canvas redraws (`CanvasBase.Refresh`, `update`, `repaint`) hand themselves to the main thread from any other. The shared `MouseHandlerBase` receives immutable `event_records` copies of the canvas's mouse and wheel events and its handlers run on the worker, in order, with a run of moves collapsed to its newest; widget access, the mouse grab, timers, the camera, scene changes and signals go to the main thread through `CallAfter` (which returns the result when the worker waits). Dialogs and the canvases inside them stay on the main thread. The object browser and object editor update their widgets on the main thread whichever thread calls them (`call_on_main_now`). Next: split the compute out of `handle_interaction`, audit the reads of scene and camera data from the worker, then the key handler.

**Scope (user, 2026-12-08):** only the main window's controls and editors go through the worker. Separate dialogs, and their events (close, key, accept/ignore), stay on the main thread. Events are copied into immutable `NamedTuple` records by the handler on the main thread, and the worker reads only the record.

## 3. Which callbacks can move

This is a classification by kind, from a static scan matched on names. It is not a review of each function.

| Found | Count |
|---|---|
| `paintEvent` / `paintGL` and similar | 29 |
| Qt asks for a value (`data`, `rowCount`, `sizeHint`, `validate`, delegates) | 38 |
| `event` / `eventFilter` (return a bool) | 12 |
| Other Qt event overrides (close, resize, drag and drop, focus) | 40 |
| Mouse, wheel and key overrides (mostly widgets and dialogs) | 46 |
| Signal `connect` calls (`triggered` 280, `propertyChanged` 139, `clicked` 112 lead) | 897 |
| `bind` calls (points, angles, scales, Config, editor events) | 310 |
| Timer starts / `CallAfter` and `CallLater` calls | 99 / 34 |
| Places that take a GL context | 121 |

### Stays on the main thread

- Painting and every GL call. In `objects/`, most methods that take a GL context are constructors, so **creating
  scene objects stays on the main thread**.
- Anything Qt needs an answer from at once: `event`, `eventFilter`, model and delegate methods, size hints,
  validators, accepting or ignoring close and drag-and-drop events.
- Widget work: almost all signal targets (menus, toolbars, dialogs, property panels), `QMenu` / dialog `exec`.

### Can move now: data in, result out

| Work | Notes |
|---|---|
| Database writes | See section 6. |
| Rope pull solver (`rope_pull/`) | No Qt, GL or database use found. |
| Concentric packing (`concentric/`) | No Qt, GL or database use found. |
| Wire routing (`wire_routing/`) | No Qt or GL; it reads the database objects, so hand it a snapshot. |
| Export (`exporter/`) | No Qt, GL or database mentions found. |
| Ray tracing, part search, circuit table build | Already on their own threads. Leave unless there is a reason. |

### Not yet: the three editors' input handling

Canvas input arrives at `CanvasEventFilter.eventFilter` (`gl/canvas_base/canvas_base.py`) and goes through
`MouseHandlerBase` to the camera, drag, rotation and add handlers. The filter itself must stay on the main thread
because it returns whether the event was used. The computing behind it (picking, drag math, snapping, geometry) is a
good candidate.

**Rule (user): every paint call is made from the main thread, and all GUI interaction happens on the main thread.**
The worker never touches GL or widgets; it asks the main thread through `CallAfter`, which stops the worker until the
call has run.

That rule alone does not stop a paint from running **while the worker is in the middle of a job**, because the main
thread is not stopped. Measured on 3.11.14 (`D:\harness_designer_tmp\scripts\paint_overlap.py`, two runs; the data is
two numbers that must always match, with a 16 ms timer asking for extra paints):

| Worker job | Worker changes the data itself | Worker computes, main applies the change |
|---|---|---|
| 2 ms, pure Python | 0 of about 1500 paints saw half-changed data | 0 |
| 12 ms (longer than the 5 ms switch interval) | 424-429 of about 560 | 0 |
| 2 ms with a 1 ms wait in the middle (a file or database read) | 1310-1350 of about 1500 | 0 |

The first row is safe only by accident of today's interpreter lock: the job finishes before the main thread is let in.
Without the lock the two run at the same time (not tested).

**So changes to scene data are made on the main thread too:** the worker computes, and the waited `CallAfter` applies
the result. Point and angle callbacks then also run on the main thread, which is where their GUI work has to be, and
no lock is needed. This holds as long as main-thread handlers only pass work on and do not change the scene
themselves.

## 4. Processing pool

A fixed number of threads, started once, asleep on a queue when there is nothing to do.

**Thread count (user, 2026-12-02): set from the number of logical processors, and never more threads running than
there are processors.** Two processors are left for the main thread and the controlling worker; the database writer
mostly waits on the disk and is not counted. On the 32-processor development machine that is 30 pool threads.

```python
_RESERVED_PROCESSORS = 2    # the main thread and the controlling worker


def _pool_size() -> int:
    if sys.version_info >= (3, 13):
        processors = os.process_cpu_count()    # honours CPU affinity
    else:
        processors = os.cpu_count()

    if processors is None:
        return 1

    return max(1, processors - _RESERVED_PROCESSORS)
```

**Culling stays as it is (user, 2026-12-02).** A new version will be written when the move to free-threaded Python
happens, since it will no longer have to work around the interpreter lock. The model and image processes are separate
and use processors of their own. On a one or two processor machine the minimum of one pool thread exceeds the rule.

### How a callback uses the pool (user's model, prototyped)

The controlling worker runs each event's callback. The callback decides what to hand to the pool and how:

| Call | Blocks | What comes back | Use it when |
|---|---|---|---|
| `batch.wait()` | yes | the results, in the order the pieces were added | the callback cannot go on without them |
| `pool.start(work, *args)` / `batch.start()` | no | nothing | the work needs no answer |
| `pool.start_then(done, work, *args)` / `batch.start(done)` | no | `done(batch)` later | the event may end while the work is still running |

`Batch` is the object that knows when all of its pieces have finished. It collects `results` and `errors`, and calls
`done` exactly once. `done` runs **on the controlling worker**, queued like any other job, so no two callbacks or
`done` calls ever run at the same time. Anything that has to happen on the main thread is sent from there with
`CallAfter`.

```python
class _Routed:
    """done callback: runs on the controlling worker once every piece has finished."""

    def __init__(self, bundle_id: UUID, ticket: int):
        self._bundle_id = bundle_id
        self._ticket = ticket

    def __call__(self, batch: Batch) -> None:
        if batch.errors or self._ticket != revisions.current(self._bundle_id):
            return    # failed (already logged), or a newer request has replaced this one

        CallAfter(_apply_routes, self._bundle_id, batch.results)    # checks the bundle still exists


class _RouteBundle:
    """An event callback: runs on the controlling worker."""

    def __init__(self, bundle_id: UUID):
        self._bundle_id = bundle_id

    def __call__(self) -> None:
        batch = pool.batch()

        for wire in _snapshot(self._bundle_id):    # copies, taken here
            batch.add(route_wire, wire)

        batch.start(_Routed(self._bundle_id, revisions.take(self._bundle_id)))
```

(The names in this example are made up for illustration. The prototype keeps one revision counter, not one per
object.)

Behaviour that follows:

- `batch.wait()` holds the controlling worker, so later events queue behind it.
- With `start(done)`, later events run **before** `done`. The result may be out of date, or its object deleted:
  check both.
- Pieces finish in any order; `results` is always in the order added.
- Pieces go to the pool only at `start()` or `wait()`, so the count is known before the first one can finish.
- One value needed at once: compute it in the caller (`pool.wait(work, *args)` does exactly that). Handing a single
  piece to another thread and waiting for it only adds delay. `wait` pays off with many pieces.
- Waited pieces go ahead of background pieces. Running pieces are not interrupted.
- A pool thread that waits on more pool work runs those pieces itself, so the pool cannot deadlock on itself.
- A failed piece is logged, its result is `None`, and the error is in `batch.errors`. The other pieces still run.
- `pool.busy` stays true until a batch's `done` is already on the worker queue, so idle cannot slip in between.

### How changes stay safe with several threads

| Who | May read | May change |
|---|---|---|
| Pool thread | only what it was handed: copies or immutable data | nothing shared; it returns a result |
| Controlling worker | takes the snapshots; handles results one at a time | its own bookkeeping (revisions, idle) |
| Main thread | everything | the scene, widgets, GL; one waited `CallAfter` at a time |
| Database writer | the statements and rows it was handed | the database |

Snapshots matter with `start(done)`: a later event can have the main thread change the scene while a pool thread is
still working.

Further rules: pieces never touch widgets, GL or live table caches, and never call anything that waits for the
controlling worker. The main thread never waits on the pool. A piece that has to wait for something must give up the
run permit while it waits (`permit.set_aside()`).

### Run permit (needed only while there is a GIL)

While the interpreter lock exists only one background thread should run at a time. The controlling worker holds the
permit for each job, a pool thread for each piece, and each sends the empty `CallAfter` before giving it up. A
blocking `batch.wait()` gives it up while waiting. **The controlling worker has first claim**, and a pool thread picks
its piece only after it has the permit, so waited pieces go first.

Both are needed. Measured with 30 pool threads and 600 background pieces of 1 ms queued, 25 trials
(`D:\harness_designer_tmp\scripts\pool_urgent.py`):

| | Event waits to start, typical / worst | Blocking call for 4 pieces of 1 ms, typical / worst |
|---|---|---|
| Plain lock, pool piece taken before the lock | 68 / 470 ms | 166 / 427 ms |
| Worker has first claim, piece chosen after the permit | 0.1 / 1.2 ms (2 runs) | 4.6-4.7 / 6.0 ms |

Without the GIL the permit is switched off and nothing waits for it. Decide that from
`sys._is_gil_enabled()` (3.13 and later) after all imports: an extension module not marked safe for free threading
turns the GIL back on.

The working prototype is `D:\harness_designer_tmp\scripts\pool_design.py` (outside the repository; the version before
the first-claim change is `pool_design_plain_permit.py`). It passes 14 checks with 30 and with 2 pool threads, with
and without the permit: all three call types, 200-piece ordering, an empty batch, a failing piece, 100 nested waits,
300 fire-and-forget calls, 1500 batches whose `done` ran exactly once on the controlling worker, and only the newest
of 50 requests being applied. The 14th: stopping a pool from a thread that holds the permit. That deadlocked
(`stop()` now sets the permit aside while it waits for the threads).

### Earlier measurements: why only one background thread at a time

Measured on 3.11.14 with a simpler pool that shared one semaphore (`D:\harness_designer_tmp\scripts\pool_gil.py`;
posted mouse messages, a 50 ms timer with 5 ms of work, background jobs of about 1 ms that drop the lock briefly
3 times):

| Case | Input delay, typical | Timer late, typical | Background jobs/s |
|---|---|---|---|
| Controlling worker alone | 2.2-2.3 ms | 0.5-0.7 ms | 800-840 |
| Plus 4 pool threads running freely | **2.2-2.7 s** | 0.7-1.4 s | 1100-1200 (worker got 1) |
| Plus 4 pool threads, one shared permit | 2.3 ms (2 runs) | 0.5-0.6 ms | 790-800 |
| Plus 4 pool threads with nothing to do | 2.2-2.3 ms | 0.4-0.6 ms | 790-810 |
| Worker idle, 4 busy pool threads, one permit | 2.2 ms (1 run) | 0.5 ms | 810 |
| Plus 30 pool threads with nothing to do (`pool_gil_full.py`) | 2.3-2.4 ms | 0.4-0.6 ms | 800 |
| Plus 30 busy pool threads, one permit | 2.3-2.4 ms | 0.6 ms | 790 |
| Worker idle, 30 busy pool threads, one permit | 2.3 ms | 0.5 ms | 790-810 |

So with a permit the pool does not disturb the app on today's Python, and adds no speed there either.

**Limits.**

- While the controlling worker is continuously busy, the pool gets almost no turns. Interactive work first is the
  intent; if background work must keep moving, this needs a quota.
- On a GIL build a running piece holds the permit, so the controlling worker waits up to one piece for it. Cut work
  into pieces of a few milliseconds. Do not move today's long file or network threads into the pool.
- Stopping the pool abandons queued pieces. That is fine for computation; database writes do not go through it.

## 5. Shutdown order

Set `stopping`; wake and join the controlling worker; wake and join the pool; drain and close the database writer
(it must be last). Never join a thread from the main thread before `stopping` is set.

## 6. Database

**Done 2026-12-09:** the writer and its write buffer (`database/db_connectors/sqlite_connector/write_queue.py`, settings in
`config.py`), a lock on the project tables' pending rows with copy-and-empty (`table_data.take_pending`). The rest of this
section is the earlier design.

### What happens today

- One SQLite connection for the whole app, WAL mode, `check_same_thread=False`, one cursor per thread.
- Project tables read from an in-memory cache (`database/project_db/table_data.py`).
- **Writes are only gathered up during a gesture** (drag, rotate, a couple of circuit operations): they are recorded
  in the cache and written in one transaction by `PJTTables._flush_gesture`. Outside a gesture every `insert`,
  `update`, `delete` and `batch_update` executes and commits at once, on the calling thread.
- Global (catalog) tables write and commit at once and read through SQL with a per-row cache.

### Proposed

All project writes take the cache path, and the finished batch (SQL text plus plain tuples) goes to one writer thread
with **its own connection**. A separate connection matters: on a shared one, a commit from any thread commits whatever
another thread has half done.

```python
class _DatabaseWriter(threading.Thread):
    def run(self) -> None:
        connection = sqlite3.connect(self._path, timeout=5.0)
        connection.execute('PRAGMA synchronous=NORMAL;')

        while True:
            batch = self.batches.get()

            if batch is None:
                break

            try:
                with connection:    # one transaction: commit, or roll back
                    for sql, rows in batch.statements:
                        connection.executemany(sql, rows)
            except Exception as err:
                logger.traceback(err)
                batch.failed = True
            finally:
                batch.done.set()

        connection.close()
```

`drain()` = submit an empty batch and wait for it.

The batch boundary is the end of a worker job (or of a main-thread handler until handlers move), and the end of a
gesture as now. Give it its own depth counter: `gesture_serial` keys the housings' drag plans, so wrapping every job
in a gesture would change their behaviour.

Row ids are generated in Python on SQLite, so an insert needs no round trip.

### Needed first

1. `TableData.change` / `insert` / `delete` / `mirror_*` / `commit_flushed` do not take the table's lock. Add a
   `take_pending()` that, under the lock, builds the statements and clears the pending sets in one step. Today
   `commit_flushed` clears everything, so a change made while a write was running would be lost.
2. `PJTTableBase.batch_insert` writes at once even during a gesture. Route it through the cache.
3. SQL that reads project tables directly would see old data while a batch is queued: at least 11 sites outside the
   base classes (housing, slot pools, colour mixin, project, seal handler, cleanup), plus the orphan check in
   `transition_handler.py` and the reference query in `pjt_bases.py`. Answer them from the cache, or `drain()` first.
4. Direct writes that bypass the cache: `cleanup.py` `_delete_batch` and `handlers/transition_handler.py`
   `_delete_point_if_orphaned`. Use the table's `delete`.
5. The cache path needs every column on insert. `insert()`'s comment says every override supplies them (checked
   2026-10-13); re-check newer tables.
6. The writer does not make the app the only writer: `resource_downloader/model_handler.py` and `resource_downloader/image_handler.py` also
   contain `UPDATE` statements. Keep a busy timeout and handle "database is locked".
7. Global-table writes are read back right away: submit them to the writer and wait.
8. Drain before closing a project, switching projects or exiting.

### Decisions for the user

- What happens when a queued write fails? The cache is then ahead of the database.
- A crash loses writes still in the queue. Is that acceptable (it should be a very short list)?
- MySQL was not examined. Its row ids come from the server, so inserts there need a round trip.

## 7. Bugs found while looking (not fixed)

- `handlers/transition_handler.py` lines 93 and 110 import `_POINT3D_REFS` from `database/project_db/cleanup.py`,
  which does not define it. `_delete_point_if_orphaned` (called at line 727) would raise `ImportError`.
- `cleanup.py` `process_chunk` returns `False` after every 2D batch, finished or not.
- The cleanup does not see `layer_view_point_id` (wires, cable conductors), which refers to a 2D point.
- The cleanup deletes points with direct SQL, so the cache still holds them.

**Slow, not wrong: claiming a bounding-box slot.** `ArrayPool.__getitem__` (`bounds/array_pool.py`) searches the whole
list of references for a new object before giving it a slot, for both the box pool and the oriented-box pool, so load
time grows with the square of the object count. The same logic copied into a standalone script on 3.11.14
(`bounds_scan.py`), time for both pools of one editor view: 1000 objects 15 ms, 2000 58 ms, 5000 353 ms, 10000
1395 ms. This stays on the main thread in the plan of section 10. A dictionary from reference to slot would remove it.

## 8. Suggested order

1. Fix the bugs above.
2. Database prerequisites 1-5, with writes still on the calling thread.
3. Database writer.
4. Controlling worker and hand-over, used first for idle tasks.
5. Processing pool (three call types, run permit); move rope pull and concentric packing.
6. Editor input handling: compute in the worker, apply on the main thread (section 3).

## 9. Measured on free-threaded 3.14t (2026-12-03)

Interpreter: `C:\python3.14t\python3.14t.exe` (3.14.10, lock off). Machine: Threadripper PRO 3955WX, 16 cores,
32 logical processors. Only `pip` is installed there, so **Qt was replaced by a stand-in main loop**
(`D:\harness_designer_tmp\scripts\noqt`) and numpy was not used. The pool code is the same on both interpreters.

All 14 checks pass with 30 and 2 pool threads, with and without the permit; 60 further runs without it all passed.

### Execution time, identical work (`pool_compare.py`, ms, average of 2 runs)

480 pieces. "One thread" runs them one after another; the pool columns submit them as one waited batch. 3.11.14 used
real Qt and the run permit.

| Work | 3.11 one thread | 3.14t one thread | 3.11 pool of 30 | 3.14t pool of 8 | 3.14t pool of 16 | 3.14t pool of 30 |
|---|---|---|---|---|---|---|
| Integer loop | 468 | 487 | 534 | 133 | 70 | 80 |
| Float math | 772 | 870 | 848 | 129 | 70 | 60 |
| Making tuples and lists | 415 | 497 | 468 | 67 | 41 | 38 |
| Dictionaries and strings | 517 | 527 | 571 | 72 | 42 | 35 |
| Method calls, objects the piece made | 562 | 575 | 639 | 76 | 44 | 41 |
| Method calls, objects all threads share | 538 | 661 | 603 | 242 | 131 | 89 |
| 20000 near-empty pieces | | | 1560 | 421 | 446 | 462 |

- One thread: 3.14t is 2-23% slower than 3.11.14.
- Pool of 30 on 3.14t against 3.11 on one thread: 6-15 times faster.
- Objects shared between threads scale much worse than a piece's own. Handing pieces copies helps speed as well as
  safety.
- Piece size (counting loop, `pool_bench.py`): 0.01 ms pieces are slower than doing the work inline; 0.1 ms pieces peak
  at 6x with 8 threads and drop to 3.7x with 30; 1 ms pieces reach about 11x. Aim for 1 ms or more per piece.
- Plain threads without the pool reach about 12-13x on 16 threads and 14-15x on 32 (`ft_why.py`).

### Latency with the pool busy (`pool_diag.py`, pool of 30, typical / worst ms)

| | 3.11.14, real Qt, permit, 600 background pieces | 3.14t, stand-in, no permit, 20000 pieces |
|---|---|---|
| Main thread answers, pool idle | 0.14-0.16 / 1.2 | 0.08 / 0.21 |
| Main thread answers, pool working | 0.34-0.42 / 6.2 | 0.06 / 14.5 |
| Event waits to start | 0.08-0.09 / 0.53 | 0.07-0.08 / 0.49 |
| Blocking call for 4 pieces of 1 ms | 4.7-4.8 / 6.0 | 4.7-5.2 / 11.9 |

The main-thread rows compare Qt with the stand-in, so they say little about Qt. The blocking call was no faster on
3.14t while 30 background pieces were already running; the cause was not examined.

### Pitfall

Code launched through `runpy.run_path` scaled far worse on 3.14t than the same script run directly (float math on 16
threads: 3.2x against 12.1x). The cause was not examined. Check how code is loaded before trusting a timing.

### Why one thread is slower on 3.14t (`ft_single.py`, ms, average of 2 runs)

A standard 3.14.7 exists as `pythonw.exe` in `D:\actions-runner\_work\_tool\Python\3.14.7\x64-freethreaded`
(`python.exe` there is a link to `python3.14t.exe`). Run it with `-B` and redirected output.

| Work, one thread | 3.11.14 | 3.14.7 standard | 3.14.7 free-threaded | Cost of free threading |
|---|---|---|---|---|
| Integer loop | 459 | 429 | 487 | 14% |
| Float math | 772 | 817 | 920 | 13% |
| Making tuples and lists | 413 | 484 | 534 | 10% |
| Dictionaries and strings | 522 | 529 | 539 | 2% |
| Method calls, objects this thread made | 534 | 448 | 563 | 26% |
| Method calls, objects another thread made | 533 | 447 | 591 | 32% |

- The gap against 3.11.14 mixes two things: the version change (standard 3.14.7 is faster on the integer loop and
  method calls, slower on float math and tuples) and the free-threaded build.
- Forcing the lock on in the 3.14.10 free-threaded build (`-X gil=1`) changed nothing, so the cost is in how the build
  works, not in the lock being off.
- No garbage collection ran in any of these workloads, so the collector is not the cause here.
- Using objects another thread made costs extra only on free-threaded builds: 5% on 3.14.7, 17% on 3.14.10. The app's
  scene objects are made on the main thread, so worker and pool threads would pay this.

## 10. Loading and updating: goals and first look (2026-12-03)

**Goals (user).** The performance boost from threads is wanted in loading and updating the project and database,
including loading models. Application start-up is a one-time cost and not a concern. The two child processes for
downloading images and models are to be done away with.

From reading the code and folder maps; **where the load time actually goes has not been measured.**

**Database reads are not the target** (the user's correction, checked in the code). `TableBase.__getitem__` runs a short
existence check and `_cache_row` then reads all columns; lookup rows (manufacturer, color and so on) work the same
way, and a terminal's derating table and a wire's conductors are one more query per part. One exception found:
`PJTHousing.cache_names` runs one joined query per housing, over rows the project cache already holds.

| Load step | Today (all on the main thread) | With threads |
|---|---|---|
| Project tables | `PJTTables.load` pulls every row of every project table into the cache, one `SELECT` per table. Reads then come from memory. | Little to gain. |
| Catalog parts | Each distinct part is loaded whole, once, on first access. The project row holds it, so it stays cached and other rows share it. | Little to gain. |
| Model geometry | `Model3D.load` calls back at once when the file exists: `load_hdm`, rotated copy, bounds | Prepare once per distinct model in the pool. |
| Housing surface analysis | `MeshSurfacePicker._build_surfaces`: vertex weld plus a Python search per surface group, once per catalog part per session | The clearest pool candidate. Or compute it once when the model is converted and save it beside the model. |
| Scene objects | Built one by one in a fixed order (cavities before housings, wires before loops and splices, then sibling graphs) | One pool job per object builds it; the main thread attaches it (below). |
| VBO access | Inside each object's construction | Main thread, scheduled once all of the object's data is in place. |

The part that stays on the main thread limits the gain: if it is half of a load, the load can at best become twice as
fast.

### Building scene objects in the pool

**User (2026-12-03):** each scene object can be built in a single thread; access to the VBO is scheduled on the main
thread once all of the object's data is in place. What follows is from reading the code. None of it is in the app.

**One object today** (a housing): the wrapper runs `cache_names`, registers itself on its row, builds the 3D, peg board
and schematic views and calls `mainframe.add_object`. The 3D view takes the GL context, gets a box VBO, reads the
part, and `BaseVar.__init__` binds to the angle, position and scale, claims two bounding-box slots and computes the
boxes into them. The surface picker follows, then `model.load`, which runs `_set_model` at once when the file exists:
mesh load, rotate, upload, user count, boxes again, `Refresh`, then cavity-to-surface matching.

**Rule: until the main thread attaches it, nothing outside its job can reach the object.** The constructor of each
class is split into a build part and an attach part.

| Step | Runs in | Reason |
|---|---|---|
| Read row and part values | job | Mostly cached; each thread already has its own database cursor. |
| Load the mesh, apply the model's angle and position, model bounds | job, once per distinct model | File and numpy work on its own arrays. |
| Housing surface analysis | job, once per catalog part | Needs only the mesh. |
| Scale, material, world boxes | job | Boxes go into the object's own arrays; today they are computed straight into pool rows. |
| VBO lookup or upload, `acquire`, `ref_count` | main | Needs the GL context; `ref_count` and the arenas are main-thread only. |
| Claim bounding-box slots and copy the boxes in | main | `bounds/array_pool.py` has no lock. |
| Bind the view's own callbacks to points, angles and rows | main, last | Bound earlier, a write by someone else would call a half-built object. |
| `set_object` / `add_object` on the row, `project.add_*` | main | This is what makes the object reachable. |
| `mainframe.add_object` (object browser), progress, `Refresh` | main | GUI. |
| Dialogs: housing dimensions, housing editor, part orientation | main | The job only records that one is needed. If its answer changes the model's angle, that model is prepared again. |

**One shared thing the jobs still touch.** Row getters such as `position3d` create the shared `Point` (the registry is
locked) and bind the row's save callback to it. `app_mixins/callback_mixin.py` has no lock: `_process_callbacks`
copies the list and then clears it, and a `bind` from another thread between those two lines is lost. A small lock
around `bind` and that copy-and-clear closes it. This is needed with the GIL too.

**Order.** Jobs may run in any order. Attaching follows today's load order, so cavities are still attached before
housings and wires before loops and splices.

0. The main thread creates the primitive buffers. The controlling worker runs the repair pass (see the audit below),
   on one thread.
1. One job per distinct model and per distinct catalog part (surface analysis, part meshes); wait.
2. One job per object; wait.
3. The controlling worker hands the finished objects to the main thread in load order, as many per `CallAfter` as fit
   in about 10 ms, so the progress bar still paints. One waited call per object would also work; at the measured
   0.15 ms or so per round trip, 5000 objects would add under a second.

Wires do not upload when built; their rows go to the wire pool at first draw, so their path planning can move into the
job as well.

### Constructor audit (2026-12-03)

Every object class's constructor and `_set_model`, followed through its own and its base classes' methods (103
classes, about 4,200 lines), then the helper functions and row getters they call. Read from the code; nothing run.

**The rule for a build part.** It may read rows and parts and compute. It must not move a `Point` that already exists,
write a row, look up another object, construct another wrapper, show a dialog, touch a Qt widget or a shared pool, or
need the GL context. Anything on that list goes into the attach part.

#### In every object

| Today | Change |
|---|---|
| The wrapper calls `set_object` / `add_object` on its row before any view exists | To attach. The position getters add the wrapper to the point row only while the row has an object, so attach has to read them again after `set_object` |
| `BaseVar.__init__` claims two bounding-box slots and binds angle, position, scale and `smooth`; each view base binds its visibility tag | Slots and binds to attach, as in the table above |
| 3D, schematic and peg board views construct inside `with ...context` and ask for a primitive buffer | Create all primitive buffers once, before the jobs; the context block moves to attach |
| The wrapper ends with `mainframe.add_object` | To attach |

#### Cross-object work and writes that happen in a normal load (to attach)

| Object | What it does |
|---|---|
| Housing | `match_cavity_surfaces` writes onto the cavity objects (surface indexes, markers), found with `get_object()`, and writes the part's mesh surfaces |
| Schematic terminal | Reads the housing's schematic view to place itself, so the housing has to be attached. The schematic cavity reads it too but returns early when it is missing, which is what happens today (cavities load first) |
| Bundle layout (3D, peg board) | Reads the bundle object's diameter (has a fallback from the concentric) |
| Wire service loop | 3D moves the shared stop point, then checks for collisions against wires, markers and visible boxes and may move or roll. Peg board moves the stop point onto the start point. The wrapper then makes conductor markers (further wrappers) |
| Wire marker (all views) | Moves its own position onto the wire |
| Bundle | `bundle_diameter.effective_diameter` writes the diameter of attached transition branches when it differs, and that setter resizes a live transition |
| Transition | `write_tips_to_db` writes branch tip points that are still at zero; the peg board view forces it when its own position is zero |
| Cable | Makes split-end markers (further wrappers), re-lays its splits, and seeds the board route from 3D when needed |
| Peg board housing, bundle, transition, splice | The view constructor itself constructs a `PegboardTable` wrapper (`_ensure_table_object`) |
| 3D and peg board `_set_model` | Writes the catalog part's size when the model's differs |

A job cannot do these moves. Before the attaches nobody has bound to the point, so a job that already read it would
not hear of the move. After them, the callbacks (bounds, buffers, interface) would run on the pool thread. In attach,
in load order, they behave as they do today.

#### Writes that happen only when data is missing (repair pass)

- A position or scale point getter, in every view, inserts a point row when the column is empty. The schematic terminal
  inserts 2D points, and so does a free terminal.
- A 3D terminal whose part has no model inserts a generic model into the catalog and sets the part's `model3d_id`.
- Catalog getters write 1.0 for a zero width, height or length, make a round cavity's or terminal's width and height
  equal, and fill a missing cavity bounding box. `Model3D.data_path` upgrades an old model file.
- Reading `PJTTerminal.is_start` clears a load set on a start terminal.
- The peg board splice copies the 3D position into board points that are still at zero.

Doing these in one pass before the jobs leaves the jobs with nothing to write. One trap: a housing or cover with a
zero dimension asks the user for it today, and reading the part's `scale` first would write 1.0 and the question
would never be asked. The pass has to record the dialog instead of reading that getter.

#### Dialogs

Housing and cover dimensions (they build widgets), the housing editor when a part has no cavities (followed by
`update_cavities`, which inserts rows), part orientation after a download, error boxes.

#### GL beyond the model upload

- A single-wire-seal mesh is built and uploaded keyed by its part (look up, then create): prepare it per part.
- Text labels (notes; schematic cavity, terminal and housing) make a buffer for each new word as they are built.
  `Text(..., measure_only=True)` leaves that to the first render; the cavity layout in the database layer already uses
  it. A character that was not generated at start-up still makes its buffer at once.
- The peg board table and section views host Qt widgets, grab them into textures, and the section may plan a
  concentric. They stay on the main thread whole.

#### Shared structures

| Structure | State |
|---|---|
| `callback_mixin` bind lists | No lock (above). `WireSlackHandler` also binds shared points while a wire or cable is built; its re-fit is already switched off during a load |
| `bounds/array_pool.py`, `bounds/segment_pool.py` (schematic wires), the waypoint handle and wire drop registries | No lock: attach only |
| Lazy caches on catalog parts, such as the `scale` point | Checked then created: two jobs on one part could each make one. Reading them in the repair pass fills them |
| `PJTHousing.cavity_geometry` | Could be computed twice; same result |
| `geometry/slot_pool.py` | Has a lock. Seating one `Point` into a housing slot from two threads has not been checked |
| Wire pool keys (`next()` on one counter) | Not checked on 3.14t |

#### By object type

| Needs | Types |
|---|---|
| Only the common changes | circuit, conductor run, project model, boot, CPA lock, TPA lock, generic, and the views that draw nothing |
| Common, plus a per-part mesh, label or dialog | cover, seal, note, cavity, wire, wire layout |
| Real work moves into attach | housing, terminal (schematic view), splice (peg board table), wire marker, bundle, bundle layout, transition, wire service loop, cable |
| Whole object on the main thread | peg board table, concentric section |

Not checked: `wire_routing/shield_ring.ring_of`, the surface picker's own code, whether the transition body's
computation separates cleanly from its upload, and how much of a load is left in the jobs once the rows above are in
attach. Calls made indirectly can be missed by the extraction.

**What to expect.** With the GIL, Python object construction does not run in parallel; only the file and numpy parts
can overlap. On 3.14t it can, though jobs read shared rows and catalog parts, and reading shared objects scaled much
worse in the tests than reading a job's own (about 4x against 12x on 16 threads). The `check_types` wrapper on nearly
every method has not been looked at for threads. Python's `sqlite3` with one connection used by many threads has not
been tried on 3.14t.

**Updating.** Computation (rope pull, concentric packing, routing) can use the pool. SQLite allows one writer at a
time, so threads do not make writes faster; the writer thread takes them off the main thread (section 6).

**Replacing the child processes** (`DownloadManager`: models, images, CAD files, datasheets). **Done 2026-12-06:** two
thread pools (`resource_downloader/pool.py`, rules in `resource_downloader/MAP.md`), each thread with its own database connection and queue. The
notes below were written before it and still describe the trade-offs.

- Gains: one database writer instead of extra connections, no stale-row-cache workaround (`reload_row`), no passing
  data between processes, several models converted at once. `Model3D` reads its bounds and angle from the database on
  every access because the conversion process writes them over its own connection; they could then be cached.
- A crash inside OCP, pyassimp or pyfqmr in a child process does not take the app down. In a thread it would.
- Conversion in threads belongs with the move to 3.14t: on 3.11 it would compete with the interface.
- Every extension used must be marked safe for free threading, or the lock comes back on. Whether OCCT's file readers
  can run side by side is not verified; convert one at a time until it is.
- Downloads mostly wait on the network. Give them a few threads of their own so they do not occupy pool threads.
- Dialogs that follow a download (part orientation, housing editor) stay on the main thread.
- `resource_downloader/collect.py` (`collect_resource`, now called from several threads) has not been read: a privacy plugin refused it.

## 11. Not verified

- Nothing here has run in the app. Timing tests are standalone scripts on 3.11.14 with posted mouse messages.
- On the free-threaded build only the standalone pool scripts ran: no Qt, numpy, OCP or app code.
- The raw-SQL and callback counts are from text and syntax scans; calls built indirectly can be missed.
- The background-process files were only covered by the SQL scan, not read through.
