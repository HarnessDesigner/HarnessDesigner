# Database: reads from the cache, writes by one thread

Design notes started 2026-12-18 from a discussion with the user. Section 1 is what the user decided. Section 2 is what the
code does today (checked by reading it on 2026-12-17/18; nothing here was run in the app unless it says so). Section 3 is
what has to be added or watched for, section 4 the bugs found in the current code, section 5 the order of work and
section 6 the open questions. Section 7 is the starting framework for undo and redo, section 8 cancelling a drag or rotation with Escape, section 9 the
downloads, section 10 the rules of the write path: the locks, how a table signals the writer, how the writer batches, stalling the
writer for a drag or rotation, and where undo fits. Update this file as decisions are
made, and keep `database/project_db/MAP.md` and `database/global_db/MAP.md` in step with it.

`database/project_db/MAP.md` and `database/global_db/MAP.md` point to a `WRITE_DESIGN.md` at the repo root. That file is
not in the repository. This one replaces it for the write path.

## 1. The design (decided by the user)

1. **The cache is the point of truth.** The application reads from the cache. The database file is brought up to date
   afterwards, whenever the write thread gets to it.
2. **Every write goes through the cache.** A write is an insert, an update or a delete. It changes the cache first, then
   records what has to be written in a set of containers (pending inserts, updates and deletes).
3. **Priorities are not needed.** Deletes and inserts were thought of as high priority, but once everything goes through the
   cache nothing has to be rushed: the write thread is asked to write straight away and writes what is waiting.
4. **One thread does all the writing.** A thread that wants something written puts its data in the containers and signals the
   write thread. The write thread takes what is in the containers, builds the SQL statements itself and writes them. If
   the write thread was already asked and has taken the data, a second signal finds nothing to do, and it goes back to
   waiting. When several threads add data before the write thread runs, it all goes out as one database write.
5. **The existing locks around the containers decide who may touch them.** While the write thread takes the data and empties
   the containers, other threads cannot add to them.
6. **The download threads (images, datasheets, CAD files, models) do not write to the database and have no database
   connection of their own.** They are threads in the same process, so they can reach the main window (`harness_designer._mainframe`
   is set before the database is opened, or the main window can be passed to the thread's constructor). They read from the
   cached data, and they write by changing the row instance, which updates the cache and tells the write thread. Once the
   cache is updated the thread makes its callbacks. The callbacks no longer drop the cached row and read it back from the
   database: they use the data as it sits in the cache to refresh the UI.
7. **No keyring or credentials for the download threads.** Nothing is passed to a child process any more.
8. **Writes can be non blocking because row IDs are made locally.** The program relies on the cache, not on what the
   database returned. The only table whose IDs come from the database is `projects` (`__uses_uuid_id__ = False`).
   `app_users` is flagged the same way but is unused.
9. **When a write fails** (a catastrophic error, since the project may be left inconsistent) the write thread reports it with a
   dialog offering three choices: close the project without writing the data and exit the application so it can be
   restarted; try writing the data again (it may have been refused for a connection limit or similar); or reload the project
   from what has been written so far, which discards the latest changes.

## 2. What the code does today

### 2.1 Project tables (`database/project_db/`)

* `table_data.py`, `TableData`: the cache of one project table. It is loaded once per project by row-id range. It holds the
  rows plus `_inserts`, `_updates` and `_deletes`, merges changes made to the same row (a delete cancels a pending insert,
  an update of a pending insert is folded into the insert), and `take_pending()` copies and empties the containers in one
  step under `BUFFER_LOCK`. This is already most of the container design above.
* `pjt_bases.py`, `PJTTableBase.insert/update/delete/batch_update`: when a **gesture** is open (`begin_gesture` /
  `end_gesture`, depth counted in `PJTTables`) they only change the cache and the containers. The outermost `end_gesture`
  calls `PJTTables._flush_gesture`, which takes the pending data of every dirty table under `BUFFER_LOCK`, runs the
  deletes, then the inserts in foreign-key order (`_insert_safe_project_tables`), then the updates, and commits once.
* **Outside a gesture** the same methods run the SQL and commit at once through the connector, then update the cache.
  `batch_insert` never defers, even in a gesture.
* Gestures are opened by the drag handlers (3D, peg board, schematic), the rotation rings, the wire and splice drags,
  circuit `propagate` / `detach_members` / `merge_from`, and the end of a project load. Adding a part opens none.

### 2.2 Catalog tables (`database/global_db/bases.py`)

* `TableBase._row_cache` is a per-row cache of the rows that have a live wrapper object, not a bulk load. Rows are dropped
  when nothing refers to them.
* `insert`, `update` and `delete` run the SQL and commit at once, then touch the cache. There are no pending containers.
  `select` on a row that is not cached reads the database.

### 2.3 The connector and the writer thread (`database/db_connectors/sqlite_connector/`)

* With WAL on and the writer running, `SQLConnector.execute` / `executemany` of an INSERT, UPDATE, DELETE or REPLACE hand the
  statement to `write_queue.WriteQueue.add`, and `commit` hands the transaction to the writer thread
  (`task_threads.write`). Reads and DDL call `drain()` first so they see earlier writes. Without WAL, or with no writer
  running, the calling thread writes.
* A statement that fails in `WriteQueue._write` is reported and the other statements of the transaction are still written
  and committed.
* MySQL has no writer thread: the calling thread writes.

### 2.4 Where a write physically reaches the database file (SQLite, project and parts data)

| Place | Thread | When |
|---|---|---|
| `write_queue.py` `_write` | database writer | normal edits |
| `sqlite_connector/connector.py` `execute` / `executemany` | the caller's | no writer running, no WAL, schema changes, first-run setup |
| `resource_downloader/db_broker.py` (download threads' own connections) | download threads | image and datasheet `uuid` / `file_type_id`, model `uuid`, `file_type_id`, `vertex_count`, `aabb`, `obb` |

The settings database (`config.py`, `database/config_db.py`) and the type checker's database (`check_types.py`) are separate
files with their own connections and are not part of this design.

### 2.5 The download threads

(Section 9 replaces all of this with one downloader class. This subsection only records what the code does today.)

* `resource_downloader/image_handler.py`: reads `uuid, path` of one row, writes `file_type_id, uuid` (line ~314), commits.
* `resource_downloader/model_handler.py`: reads the model's `target_count, aggressiveness, update_rate, iterations, simplify, path` and the
  file type's `extension`; writes `file_type_id, uuid, vertex_count, aabb, obb` (line ~855). `aabb` and `obb` are written as
  `str(...)`.
* Each pool thread opens a connection with `db_broker.connect_to_database(credentials)`. `db_broker.py` is imported only by
  these two files (as a type hint). The credentials come from the connectors through `DownloadManager.start`.
* After the write, `app.CallAfter` runs `download_complete` on the main thread, which calls `TableBase.reload_row(db_id)`.
* The keyring code of these threads is already gone. The unused `process/clean_creds/` package was removed on 2026-12-17.

### 2.6 Row IDs

Project and catalog rows get their ID in Python (`database/id_generator.py`; the clock takes a lock, so IDs are unique within
the process). On MySQL project IDs come from the server (`next_project_row_id`), so an insert there has to wait.

## 3. What has to be added, and what to watch for

1. **Write thread collects from the containers.** The write thread locks, takes (copies and empties) every table's pending
   data, releases the lock, builds the statements and writes them in one transaction. The lock must not be held while the
   SQL runs.
2. **Hold project changes while a gesture is open.** Otherwise a signal from another thread (a download finishing) would
   write half a drag. Gesture changes should stay in their own containers until the outermost `end_gesture`.
   Wrapping "add a part" in a gesture would then make it one write. How the stall works: 10.8.
3. **Keep a batch until it is committed.** `take_pending` empties the containers, so on failure the write thread must hold on
   to the batch for the retry choice. Writes are made in order, so a failed batch blocks the ones after it.
4. **Order inside a batch.** Today: deletes, then inserts (foreign-key order), then updates. SQLite does not enforce foreign
   keys here (`PRAGMA foreign_keys` is off), so order only matters for MySQL. A delete followed by an insert with the same
   unique key (for example `pjt_pegboard_sections.concentric_id`) needs the delete first. `_inserts` is a set, so rows of
   one table, such as points with a `parent_point_id`, are inserted in no particular order.
5. **Reads must not miss pending changes.** Anything that reads the database instead of the cache will not see what is
   waiting in the containers, and `drain()` only covers what is in the write queue. Either read from the cache or call a
   flush that waits until what was pending is committed. The wait must be for the batch that took the data, not for "the
   containers are empty", because the write thread may have taken the data and not yet committed it. Never wait while
   holding `BUFFER_LOCK`.
6. **The catalog needs a pending overlay.** The catalog cache is partial, so the containers cannot be whole-table copies.
   Keep only the pending changes per row. When a row is read into the cache from the database, apply its pending changes
   first.
7. **Update a row's columns in one step.** A model download changes five columns. They must go into the cache in one call
   under the lock so the UI never sees some of them without the rest. The cache must hold what a reload would return
   (the model's `aabb` and `obb` are text).
8. **The cache is read by several threads.** The catalog row cache has no lock of its own today. Updates from download
   threads need one.
9. **A failed write leaves the cache ahead of the database.** That is what the failure dialog in 1.9 is for. For a download
   the loss is small: the file is on disk and the row lacks its `uuid`. I expect the file to be fetched again on the next run,
   but that was not checked.
10. **Exit.** `App.OnExit` calls `flush_all()` before the threads stop. The new write thread has to be flushed there too, and
    must not write what the user chose to drop in the failure dialog.
11. **Rollback covers one batch.** The database is only as consistent as the batches are whole user actions. Gestures give
    that for drags, rotations and circuit changes. Adding a part is not wrapped yet.
12. **MySQL.** It needs a writer with a connection of its own, and inserts wait for the server's row ID.
13. **Where the call came from.** `traceback.format_stack` and `sys._getframe` only see Python frames, and compiled (Cython)
    functions make none, so the call stack of a write is empty or partial in the installed app (`write_queue._callers` now
    returns `[]` rather than raising, fixed 2026-12-17). Proposed: record the name of the thread that queued the write and
    log it with a failed write. Python names Qt threads `Dummy-N`, so use the Qt thread's name for task threads.

## 4. Findings in the current code to fix

* **DONE 2026-12-19 (step 1 of section 5): transition routing writes around the cache.** `_repoint_all_references` and `_delete_point_if_orphaned` now go through the tables: every column of every project table named `*point3d_id` (the rule `find_unreferenced_point3d_ids` uses) is found with a read and changed with `batch_update`; the orphan check is `PJTPoint3D.is_referenced()` and the delete is the row's `delete()`. Two things found while doing it: the old code imported `_POINT3D_REFS` from `project_db/cleanup.py`, which does not exist, so both functions raised `ImportError` before touching anything, and their only callers are `RouteThroughTransitionHandler` and `RouteThroughBundleHandler`, which nothing in the application creates. So no cache bypass ever ran; the functions are now correct for whoever revives the handlers. Not run in the app; checked with `D:\harness_designer_tmp\scripts\transition_routing_check.py` (fake tables, 9 checks). The read that finds the rows still goes to the database (step 2), and a change a gesture is still holding is not seen by it. Text of the finding as it was: **Transition routing writes around the cache.** `handlers/transition_handler.py` `_repoint_all_references` runs raw
  `UPDATE` statements and `_delete_point_if_orphaned` a raw `DELETE FROM pjt_points3d`, and neither updates the cache. Table
  methods read the cache, so they keep returning the old point IDs until the project is reloaded. Found by reading; not
  reproduced.
* **DONE 2026-12-19 (step 2 of section 5): reads that went to the database instead of the cache** on project tables. `PJTTableBase.__getitem__`, `__contains__` and `__iter__` were already answered from the cache for every table with client-made ids (only `projects` and `app_users` still use SQL; the finding was out of date). Moved onto the cache with `select`: `PJTHousing.cache_names` (the three-table join is now three cache reads, same rows, LEFT JOIN behaviour kept), `PJTHousing.find_child_point_ids` (3D), `HousingSlotsPegboard._find_child_ids` (peg board; one indexed select per distinct parent instead of chunked `IN` queries, so `_QUERY_CHUNK` is gone) and `handlers/seal_handler.py` `_find_attached_wire_part`. Checked on the real `TableData` with `D:\harness_designer_tmp\scripts\step2_cache_reads_check.py` (20 checks, incl. a row inserted, re-parented or re-pointed but not yet written, which the SQL versions could not see); not run in the app. **Still raw SQL on project tables, found by listing the `execute` / `fetchall` call sites in the project-side code (2026-12-19; the call sites only, not read in full):** `project_db/cleanup.py` (below), `PJTTableBase._find_unreferenced_point_ids` (one query over the table's point columns; the cleanup pass that calls it has no caller), `PJTTableBase.get_records` (no caller), and `ui/pegboard_table/wire_table.py`. **The wire table was done the same day (2026-12-19):** it runs one SQL query (row number, sort, filter, catalog joins) over `pjt_wires`, `pjt_cable_conductors`, `pjt_cables` and `pjt_circuits`. Rewriting that in Python would have meant re-implementing the filters and sorts, so the query stays and the four project tables in it are replaced, each time the query is used, by derived tables (`VALUES`) built from the table caches: only the columns the query names and only the rows the table lists. Old query and new gave identical rows for every sort, filter and window tried (`D:\harness_designer_tmp\scripts\wire_table_cache_query_check.py`, 13 checks, throw-away SQLite file and the real `TableData`); a pending change, an inserted row and a deleted row show as they should. Building the query takes about 1 ms for 55 rows and 11 ms for 2000. The catalog joins still read the database (step 4). Not run in the app. The same technique would serve any other list that joins project tables in SQL. The other `execute` users found are catalog tables (`global_db`, the housing editor's `cavity_panel`, the colour and editor widgets) or the `projects` table, which is outside the cache by design.
* **DONE 2026-12-19 (user: "reads and keeping the sql statements are fine, writes would need to be rewritten to use the cache"):** `project_db/cleanup.py` `_delete_batch` deleted orphaned points with raw SQL and bypassed the cache. It now opens one gesture and calls each orphan's own `delete()` (`table[id].delete()`; an id that is no longer in the cache is skipped). `process_chunk` now does nothing while a gesture is open, because its reads (`_process_batch`, `find_unreferenced_point*_ids`) go to the database and cannot see what a gesture has changed and not written: a point a drag has just re-pointed an object to would look unreferenced and be deleted. The reads stay SQL. Nothing calls `process_chunk` at present. Checked with `D:\harness_designer_tmp\scripts\cleanup_delete_check.py` (8 checks, fake tables); not run in the app. **No raw SQL write on a project table is left outside the table methods** (list of every `INSERT` / `UPDATE` / `DELETE` text in the package, catalog code aside): `PJTTableBase.insert` / `update` / `delete` / `batch_update` / `batch_insert` (the table methods themselves, below), `TableData`'s statement builders and `PJTTables._flush_gesture` (the cache's own flush), `PJTPoints2DTable._update_table_in_db` and `Project.resolve_project_id` (next item). **DONE 2026-12-21: the table methods are cache-first** (10.13). They used to run the SQL and commit outside a gesture, then `mirror_*` the cache; now they change the cache and the write thread writes. The failure dialog of step 3 is still not built.
* `project_db/MAP.md` still says the drag write manager is "planned, not built". It is built (gestures).
* `Project.resolve_project_id` and `PJTPoints2DTable._update_table_in_db` write with raw SQL. The first is the `projects` table
  (no cache); the second is a one-off migration at load.

## 5. Order of work

1. Fix the transition routing writes so they go through the table methods.
2. Move the raw project reads in section 4 onto the cache.
3. Make the write thread collect from the containers for project tables (3.1 to 3.5, 3.10, 3.13), with the failure
   dialog (1.9), following the rules of section 10 (locks, queue, batching, stall). Decide the read rule of 10.1 (item 3)
   first: it changes how every reader of the cache works.
4. Do the same for catalog rows: pending overlay (3.6), one-step multi-column update (3.7), lock (3.8).
5. Rewrite the downloads as one downloader class (section 9): rows passed in, rows updated directly, callbacks called by the
   download thread. This deletes `manager.py`, `pool.py`, `db_broker.py`, `image_handler.py` and
   `model_handler.py` of `resource_downloader/`, the per-thread connections, the `credentials` plumbing in `DownloadManager.start` and the connectors,
   and the `reload_row` calls in the `download_complete` methods. It needs steps 1 to 4 for the row update to be safe, but
   the shape of the class and its callers can be written first.
6. ~~Wrap "add a part" and similar actions in a gesture, once `batch_insert` can defer (3.11).~~ Dropped 2026-12-22: the user does not need one transaction across tables (see 10.13, consequence 5).
7. MySQL writer (3.12).
8. Undo and redo (section 7), after steps 1 to 3 (every project write through the cache) and 6 (user actions in gestures).
9. Cancel a drag or rotation with Escape (section 8). It only needs gestures, so it can be done first and on its own.

## 6. Open questions

* Should a flush that waits stay available for readers that open their own connection (the part search worker in
  `ui/dialogs/part_search.py`)? They would otherwise miss pending changes.
* When "try again" is chosen, should the writer retry the failed batch only, or the batch and everything queued behind it
  (the second is the only way to keep the order)?
* Does the failure dialog also apply to MySQL writes?

## 7. Undo and redo (starting framework)

Added 2026-12-18. This file is where the undo feature will live. What the user decided is in 7.1; 7.2 is a proposed shape
built on how the cache records changes today; 7.3 lists what has to be settled. Nothing of this is built.

### 7.1 Decisions (user)

1. **The original data of a change is pushed into a short-term undo container**, filled when the change is made, next to the
   pending-write containers. When the writer thread collects what is to be written, it also moves what is in the
   short-term undo container over into the **long-term undo container**, and the depth of that one is the user's setting.
   An undo reverts what has been written to the database: the old data goes back into the cache and the objects reload
   from it.
2. **The number of undo levels is set by the user.** The container keeps the last `n` changes and drops the oldest first
   (FIFO).
3. **There is redo as well.**
4. **Only project data can be undone.** Changes to the global (catalog) part of the database are not recorded and are not
   undone. That includes the downloads of images, datasheets, CAD files and models.

### 7.2 Proposed shape

* **Two containers, as decided.** Short-term: the old data of changes made since the writer last collected. Long-term: what
  the writer has moved over, kept to the user's depth. The writer takes the short-term data under the same `BUFFER_LOCK`
  hold in which it takes the pending writes, so the two always agree about what was written.
* **What moves over is whole steps, not whatever happened to be pending.** See 7.3 item 9: if the long-term container took a
  write batch as one step, the undo granularity would depend on timing.
* **One undo step is one user action.** The natural unit is the outermost gesture (`PJTTables.begin_gesture` /
  `end_gesture`): a drag, a rotation or a circuit merge is one step. A change made outside any gesture is a step of its
  own until the actions that still write one change at a time (adding a part) are wrapped in a gesture (section 5, step 6).
* **What is recorded.** Three kinds of change, all about project rows:

  | Change | Kept in the step | Undo does |
  |---|---|---|
  | insert | table and row id | deletes the row |
  | delete | table, row id and the whole old row | inserts the old row again (same id) |
  | update | table, row id and the old value of each changed column | writes the old values back |

* **Where it is recorded.** In `TableData.change`, `insert` and `delete`, which already hold the old values and run under
  `BUFFER_LOCK`. Once every project write goes through the cache (sections 1 and 5) this is the one funnel, and nothing can
  be missed. Within a step the first old value of a cell wins, so a drag that changes a point on every mouse move keeps one
  old value per cell, not one per move.
* **A step is an ordered list.** Deleting a housing also deletes its cavities and terminals and clears references in other
  rows; all of that runs in the one gesture and is recorded in order. Undo applies the list backwards.
* **Undo and redo use the same path.** Undo applies the inverse changes through the normal write path, inside a gesture,
  with recording switched on. What it records is the inverse step, which goes onto the redo stack. Redo does the same in
  the other direction. A new user change after an undo clears the redo stack.
* **The undo writes like any other change**: it updates the cache and the pending containers, and the writer thread writes
  it. Because the containers merge changes to the same row, an insert that is undone before the writer ran leaves nothing
  to write.
* **Sketch.**

  ```
  UndoStep       label, changes: list of (kind, table, row id, values)
  UndoHistory    undo: collections.deque(maxlen=levels)    # FIFO, oldest dropped
                 redo: list
                 begin_step(label) / end_step()            # called by the outermost gesture
                 record_insert / record_delete / record_update   # called by TableData, under BUFFER_LOCK
                 undo() / redo() / clear() / set_levels(n)
  ```

  Levels are a user setting (for example under `Config`; the name is not chosen). 0 turns recording off, which keeps nothing
  in memory. Lowering the number drops the oldest steps.

### 7.3 To settle, and cautions

1. **Live objects are the hard part.** Restoring rows in the cache is not enough for the scene. A housing's points and angles
   are views into the pooled slot arrays and move through `_slots3d.move` / `rotate`; a deleted row must have its object
   (and GL data) removed, and an undone delete must build the object again as project load does. Two ways: restore rows and
   then rebuild or re-sync the affected objects, or record each action as a command with its own inverse (move by the
   opposite delta, delete the object it added, and so on). The first matches the user's decision to keep the original data;
   the second is easier on the objects. This has to be decided before building.
2. **Project load must not create a step.** `Project._finish_load` runs inside a gesture.
3. **Every project change has to be recorded.** If a change is not recorded, undoing an older step can write an old value over
   a newer one. The writes that skip the cache today (section 4, transition routing) must be fixed first. The gesture depth
   is one counter for the whole application, so a change made by another thread while a gesture is open joins that step; a
   background change with no gesture open becomes a step of its own. Decide whether that is wanted.
4. **A restored row can point at a catalog row that is gone**, because catalog changes are not undone. Check the reference when
   a row is put back.
5. **The history is cleared** when the project closes and when the project is reloaded from the failure dialog (1.9). Whether it
   is saved with the project is open (below).
6. **Memory.** A step holds the old rows of everything it deleted and the old values of what it changed. Adding or deleting
   a housing with all its cavities and terminals is hundreds of rows. The level setting bounds the total.
7. **Menu text** needs a name for each step ("Undo Move Housing"), so `gesture()` should take a label; it takes none today.
8. **The `projects` table row** (project name, description, model, colour) has no cache and its ID comes from the database.
   Leave it out of undo unless the user wants it.
9. **Step boundaries when the writer moves the data.** A write batch is whatever was pending when the writer ran. Two user
   actions made close together can land in one batch, and the containers merge changes to the same row (the first old value
   wins), so one undo would revert both. A slow write would do the opposite and split nothing, but the boundary still
   depends on timing. So keep the steps in the short-term container (one per user action, closed by its outermost gesture)
   and let the writer move only closed steps. A step whose gesture is still open stays where it is.
10. **Undo right after an action.** The user can press undo before the writer has moved the step. Undo has to look in the
    short-term container first and then the long-term one. Reverting a step the writer has not written yet cancels it in the
    pending containers, since they merge (an insert followed by its delete leaves nothing to write).
11. **A cancelled gesture is not a step.** Cancelling a drag with Escape (section 8) discards the open step instead of
    moving it over.

### 7.4 Open questions

* Is the history kept when a project is saved and reopened, or only for the session?
* Does a change made by code and not by the user (a background task, automatic circuit propagation) belong to the step that
  is open, or to a step of its own?
* Should the number of levels be per project or one application setting?

## 8. Cancelling a drag or a rotation with Escape

> **Changed 2026-12-19 (user):** Escape no longer cancels a drag or rotation at the moment it is pressed. It sets the same cancel
> flag as pressing another mouse button, and the **left release** cancels (section 10.9). The one exception is when the left button
> is not held (the release was lost to a dialog), where there is nothing to wait for and it cancels at once. The rest of this
> section (restoring the start values, closing the handler, ignoring the release and moves afterwards) still applies.

Added 2026-12-18. Not built. It only needs gestures, so it does not wait for the writer redesign (section 5, step 9).

### 8.1 Wanted (user)

Click-and-drag operations (moves and rotations) can be cancelled with Escape. Escape leaves the gesture, puts the object
being moved or rotated back at its original position or angle, and closes the handler. Two things must not happen after
Escape while the button is still held: a mouse move must not do anything, and the release of the button must not do
anything.

### 8.2 What the code does today (read, not run)

* Escape reaches the canvas through the main window's key handler (`ui/mainframe.py`, three places, one per editor).
  With no placement handler active it calls `_cancel_active_handler_obj`, which sends `MouseInteraction.CANCEL` straight to
  the active handler object. It does this whether or not a mouse button is held. Only the placement handlers have a guard
  for a held button (`ignore_next_input()`).
* The objects' `handle_interaction` (`objects/objects_3d/base_3d.py`, and the same condition in `base_pegboard.py` and
  `base_schematic.py`) answers CANCEL by calling `_active_handler.delete()` and clearing the handler.
* **For a drag `delete()` is the normal ending, not an abort.** `drag_handlers/editor_3d/generic.py` `delete()` runs the final
  peg-board length reconcile and closes the gesture, so everything the drag changed is flushed. Escape therefore leaves the
  object where it was dragged and writes it. `Generic.last_pos` is the last position, updated every move, not the start. The
  rotation drags end the same way (`end_inner_drag` closes the gesture).
* Mouse events are queued to the controlling worker in order (consecutive moves collapse to the newest) and the handlers run
  on the main thread through `app.CallAfter`. The Escape key does not go through that queue. After a cancel the handler is
  gone but the button is still down, so the next moves reach the canvas's default logic (camera, selection) and the
  release reaches the default click logic. I expect that to select or deselect, but did not trace it.
* `MouseInteraction.CANCEL` exists, and `gl/canvas_base/drag_pointer.py` already stops drawing when the handler is disarmed
  by Escape.

### 8.3 Proposed

1. **Escape goes through the same ordered queue as the mouse events**, as a CANCEL record, so it cannot overtake a move that
   was queued before it or arrive between a move and its drawing step.
2. **A cancelled state on the canvas's mouse handler.** Set when an armed drag or rotation is cancelled with a button held.
   While it is set, moves and the matching button release are consumed: no handler, no camera move, no selection change.
   It is cleared by that release, and also by any new press or a move that shows no button held, so it cannot stick if the
   release was lost (focus change, release outside the window). The right button (rotation) is covered the same way. Release
   the mouse grab at the cancel.
3. **`cancel()` is not `delete()`.** Add `cancel()` to the drag and rotation handlers: restore the start state, then close
   without committing. Each handler records at construction what it will move (copies of the Points or angles: both ends and
   waypoints for a wire, the object's position or angle otherwise). The restore goes through the objects' normal setters, so
   the cascades, the pooled slots and the GL data follow, as they do for a normal move.
4. **Close the gesture last, as now**, whichever way cancel exits. After the restore the cached values equal what they were,
   so the flush should drop any cell whose value equals its original (the first old value kept for undo, section 7) and
   write nothing for the drag. The step is discarded, not recorded (7.3 item 11).
5. **Run the peg-board length reconcile after the restore**, so chains attached to the dragged object return to their
   original waypoint count.

### 8.4 Cautions

* About 25 handler classes are involved: `drag_handlers/editor_3d`, `editor_pegboard` and `editor_schematic`
  (`generic`, `wire`, `bundle`, `cable`, `wire_marker`, `waypoint`, `wire_route`, `wire_service_loop`), the rotation gizmos of
  the three views, `handlers/wire_drag_base.py`, and the schematic splice ring drag. Several do more than move a Point: a
  wire drag has snap probes and route changes, `Cable.follow_drag` carries its conductors, and a service loop slides along
  its wire. Each needs its own start state.
* The gesture must close on every path, including a failed restore: an open gesture holds back every later write.
* Placement (add) handlers already cancel on Escape through their own path; leave them.
* The peg-board table and section widgets have their own drag and cancel code.
* A click on the outer ring of a rotation gizmo snaps the angle and is not a drag; decide whether Escape applies to it.

### 8.5 Open questions

* Should Escape also stop a drag that has not moved yet? Today it simply closes the handler; there is nothing to restore.
* Should the restore be visible (the object jumps back) or should the pointer drawing (`drag_pointer.py`) be cleared first?

## 9. Downloads: one downloader class (rewrite)

Added 2026-12-18. Not built. The current code in `resource_downloader/` (called `process/` until 2026-12-21) was written for child processes and then adapted to threads, so
it still passes plain data between "sides" that no longer exist. Every layer that exists only for that is a place for bugs to
sit, so this is a rewrite from scratch, not a patch.

### 9.1 Wanted (user)

* One class handles all downloading. What is being downloaded decides what the thread does (an image conversion, a model
  conversion, a plain file copy).
* The caller passes the database row object. Nothing is pulled out of the row to build a message. The thread reads and
  updates the row directly (shared memory).
* No manager or worker thread that relays messages. The download thread opens the error dialog itself when something fails
  and calls the caller's callback itself when the download is done.
* Downloads never block. Example: the user clicks a button to view a datasheet; the control is built with a placeholder, the
  download is started with a non-blocking call that is given the datasheet row and a callback, the control finishes being
  built, and when the download is done the thread calls the callback and the datasheet loads into the control.

### 9.2 What the code does today (read, not run)

**2026-12-21, no change of behaviour:** `process/` and `resources.py` were merged into the package `resource_downloader/` (`constants.py`, `exceptions.py`, `network.py`, `collect.py` from `resources.py`; `pool.py`, `manager.py`, `db_broker.py`; `image_handler.py` was `image_process.py`; `model_process.py` became `model_convert.py`, the file reading and reducing, and `model_handler.py`, the pool handler and the conversion thread). The `Downloader` class of 9.3 is **not built**: the pools and `DownloadManager` below are what the application still runs. File names in the rest of this section are the new ones.

* `resource_downloader/manager.py` `DownloadManager` (created by the main window, started from both connectors' `connect()` with the
  database credentials) has `get_image`, `get_datasheet`, `get_cad`, `get_model`. Each turns the row into a `Job(row,
  resource_state_row, priority, data)` where `data` is a dict copy of `id`, `type`, `mfg`, `part_number`, `path`, `priority`,
  `step`. Image, datasheet and CAD go to one pool (`image_download`), models to another (`model_download`).
* `resource_downloader/pool.py` is a general worker pool (priority queue, idle expiry, `_give_up`) with a `Handler` interface;
  `image_handler.ImageHandler` and `model_handler.ModelHandler` implement it. Every worker thread opens its own database
  connection (`db_broker.py`). The pool is used only by these two.
* The handler re-reads from the database what the caller already had: `uuid, path` of the row (image), or
  `target_count, aggressiveness, update_rate, iterations, simplify, path` and the file type's `extension` (model). Settings
  paths and file types are read through the connector inside `resources.collect_resource(con, ...)`.
* Progress and errors travel as step numbers and message dicts: handler -> `app.CallAfter(_show_progress / _show_done /
  _show_error)` -> the row's `set_progress` / `download_complete`, and for models `DownloadManager.model_step` /
  `model_error` with a lock and a `_model_progress` dict that decides when the progress bar starts and ends.
* The model handler starts a second thread per conversion (`_Conversion`) so a watchdog can give up on it
  (`model_watchdog_timeout`), then retries once with coarser tessellation. A hung native call cannot be killed from Python;
  the thread is only told to stop (`cancelled` event, checked at the steps).
* Each row class (`Image`, `Datasheet`, `CAD`, `Model3D`) has its own `load(...)`, a class-level `_download_callbacks`
  dict keyed by `db_id`, `download_complete()` and (image) `set_progress()`. Different callback shapes: image gets
  `(row, pixmap)` and a progress callback, datasheet and CAD get `(row, document)`, model gets `(row)`. Image and model keep
  the callbacks as `WeakMethod`, datasheet and CAD as plain references.
* `download_complete` resets the row's `_stored_*` attributes and calls `TableBase.reload_row` because the thread wrote
  through another connection. This goes away with section 1 of this document.
* Every `load` finds or inserts a `ResourceState` row (claim host and time, progress, retry count, error, `allow_retry`),
  and starts a download only if `allow_retry`.
* **Finding:** image, datasheet and CAD `load` append the callback and then call `get_*` every time, so a second request
  for the same row while the first is running queues a second download. Only the model `load` checks for one in flight
  (`already_downloading`). Read in the code, not reproduced.
* Callers seen: the 3D and peg-board objects (`model.load(mfg, part_number, self._set_model)` in the constructors of housing,
  terminal, seal, splice, boot, cover, CPA lock, TPA lock and `Project`), `ui/prop_ctrls/_image_ctrl_base.py`,
  `ui/dialogs/dimensions_dialog.py` `_open_resource`, and the datasheet viewer. Only `mfg` and `part_number` are used, and
  only to word error messages (model conversion errors) and to label the progress bar.

### 9.3 Proposed

1. **One class, `Downloader`**, reached through the main window (replacing `mainframe.download_manager`; no credentials, so it
   can be built with the window instead of in `connect()`). One public call:

   `request(row, done, progress=None, failed=None, label=None)` returns at once.

   * `row` is the `Image`, `Datasheet`, `CAD` or `Model3D` row. The row class says which kind it is (a class attribute or a
     small table in the downloader), and the kind says which steps run. The caller no longer passes `mfg`, `part_number`,
     the path, the priority or the `ResourceState` row.
   * `done(row)` is the same shape for every kind and is called on the download thread (9.4). The receiver reads what it needs
     from the row (`row.data_path`); the downloader does not build a pixmap or a document for it.
   * `label` is optional text for error messages and the progress bar (the part number). It replaces `mfg` and
     `part_number` as parameters.
2. **Steps are plain functions chosen by kind**, run one after another on the download thread:

   | kind | steps | row columns the thread sets |
   |---|---|---|
   | image | fetch (download or copy) -> convert to PNG -> store | `file_type_id`, `uuid` |
   | datasheet | fetch -> store | `file_type_id`, `uuid` |
   | CAD | fetch -> store | `file_type_id`, `uuid` |
   | model | fetch -> read -> centre -> reduce -> normals -> aabb/obb -> save | `file_type_id`, `uuid`, `vertex_count`, `aabb`, `obb` |

   The pure conversion functions in `model_convert.py` (`_ocp_read_shape`, `load_model`, `center_model`, `reduce_triangles`
   and so on) and the network and image functions in `network.py` and `collect.py` are kept; they do not touch the database
   except through the `con` parameter, which is replaced by values from the cache (settings path, file type rows, the
   model's own simplify settings read from the row).
3. **The row is updated directly.** The thread writes the columns with the row's own setters in one multi-column update
   (3.7), so cache, pending container and writer wake-up happen as for any other write, and the callback sees the cache as it
   is. No `reload_row`, no `_stored_*` reset.
4. **A request for a row already downloading adds its callback to the running job.** The key is (kind, `db_id`), held by the
   downloader, not in a class-level dict on each row class. This fixes the duplicate downloads above.
5. **Threads (user, 2026-12-18).** Downloading is one unified design that can fetch any of the resources. **One thread is
   dedicated to models.** It is started with the application, runs all the time and sits idle while its queue is empty. Models
   do not need to be downloaded in parallel, so they are fetched and converted one after another in the order requested. The
   image, datasheet and CAD files are plain fetches (the network is the wait) and use a small fetch pool, a few threads,
   also idle when empty (the number is open, 9.5). No priorities: the callers pass `10` for image and datasheet and nothing
   for models. Use the standard library's thread pool or the app's own `task_threads` if it already does this, instead of a
   new pool class. A single model thread also answers the concurrency question of 9.6 item 1 for models.
6. **Errors.** The thread catches the failure, records it on the resource row (the error text, `allow_retry`), calls
   `failed(row, error)` if the caller gave one (a control keeps its placeholder), and shows the error dialog.
7. **Progress.** `progress(row, step)` is called by the thread, and the GUI part of a progress callback is sent with
   `app.CallAfter` (user, 2026-12-18): it goes to the main thread at once, and from a download thread it only queues and does
   not wait, so the thread keeps working. The end of a download, success or error, updates the GUI with `app.CallLater`
   (see 9.4). The downloader keeps one count of running model conversions
   to start and end the main window's progress bar (replacing `_model_progress` and its lock).
8. **The placeholder pattern becomes the one way.** A control builds its placeholder and calls `request(...)`. A file that is
   already on disk still takes the same path: the callback is called at once, from the caller's own thread.
9. **Delete:** `manager.py`, `pool.py`, `db_broker.py`, `image_handler.py` and `model_handler.py` of `resource_downloader/`, the
   `_download_callbacks` dicts, `download_complete` and `set_progress` on the four row classes, and the credentials plumbing.
   Keep the conversions and update the `MAP.md` files and `performance_notes/resource_downloader/` in the same change.
10. **GUI updates are small decorated methods** (user, 2026-12-18). `app.py` has two decorators: `call_on_main_now` (the call
    goes through `CallAfter`) and `call_on_main_later` (through `CallLater`, never inline, never returns a result). A progress
    callback's GUI part is a method with `call_on_main_now`; the GUI part of done, failed and the error dialog is a method with
    `call_on_main_later`. The download thread then calls them like any method, from any thread, and the hop to the main thread
    cannot be forgotten. A decorated method's result is not available to a download thread (`None`), and none of these callbacks
    needs one. Not tested: `WeakMethod` on a decorated method (it should work, the decorator leaves a plain function on the
    class).

### 9.4 Cautions

* **Qt objects belong to the main thread.** The download thread must not create or touch a widget, a dialog, a `QPixmap` or a
  `QPdfDocument`. Today the row's `download_complete` builds the `QPixmap` on the main thread (it is reached through
  `app.CallAfter`). If the thread calls `done(row)` itself, the callback runs on the thread and has to hand its widget work
  to the main thread, and an error dialog has to be shown the same way. A modal `exec()` run by the thread itself
  would block that worker and the jobs behind it; queued with `app.CallLater` it runs on the main thread and the worker goes
  on. **Decided (user, 2026-12-18):**
  `done` runs on the download thread. Whatever the callback can do without the main thread (database rows, files, numpy
  arrays, `QImage`) it does there. The GUI updates are done by the callback itself, through `app.CallLater` (it never
  waits and is safe from any thread; read in `app.py`), at the point where they are needed. `app.CallAfter` would also not
  wait from a download thread: it waits only when called on the controlling worker, and from any other thread it only queues
  the call and returns `None`. `CallLater` is the better fit because it always defers and goes behind the jobs the
  controlling worker already has queued, and it says what it does at the call site. **The GUI update is the last thing a callback does** (user, 2026-12-18). The download thread does not wait
  for it, not even when it opens an error dialog: it goes on with its own cleanup, then takes the next job from its queue, or
  waits for one to be added when the queue is empty. The error is recorded on the row before the dialog is queued, so the
  dialog is only the display of something already stored. The rule for the whole app: the main thread only does the work that has to be done on it; everything
  else runs in other threads. Updating database rows is not main-thread work.
  Consequences: the downloader does not hop to the main thread for anyone; every callback is written knowing it is called
  from a download thread; the image callback should build a `QImage` (usable off the main thread) and make the `QPixmap` in its
  main-thread part; the datasheet callback should do the file work on the download thread and create the `QPdfDocument` in its
  main-thread part (to check: whether `QPdfDocument.load` may run off the main thread, which I did not test).
  A GUI update that needs an answer back from the main thread cannot use `CallLater`; none of the callers seen needs one.
  **Which call for what (user, 2026-12-18):** progress updates use `app.CallAfter`; the update at the end of a download, whether
  it succeeded or failed (done, failed, closing the progress bar, the error dialog), uses `app.CallLater`.
  **Ordering rules (user, 2026-12-18):** the order of calls is kept only between `CallLater` calls: they run in the order
  they were made. `CallAfter` calls made from one thread also run in order (Qt's own event queue). A `CallLater` keeps no order
  against a `CallAfter`, in either direction: `CallLater` means "when it gets the time to", and when that is depends on the
  timing and on what is waiting in Qt's event queue and in the worker's queue (a stand-in test,
  `D:\harness_designer_tmp\scripts\calls_order_timing.py`, 2026-12-18: with an idle application a `CallLater` ran before a
  `CallAfter` made 0.2 ms or more later, and with events or jobs already queued the `CallAfter` ran first even 5 ms later).
  So the downloader does not depend on a progress update running before the final update. The main-thread part of a progress
  handler checks that its download is still running and does nothing if it has finished, and the thread sends no progress
  update after its final call. A failure and the final call are both `CallLater` calls, sent in that order, since those keep
  their order.
  Before the worker exists `CallLater` uses a zero length `QTimer.singleShot` from the calling thread, which is only safe on
  a thread with an event loop; not a problem for downloads that start after the window is up.
* **Row identity.** The rows are wrapper objects (`Image(table, db_id)`), and more than one wrapper can exist for the same row;
  the `_stored_*` attributes are per wrapper copies, reset by `download_complete` today. A thread that updates the row through
  one wrapper must be seen by the others, which is the catalog row cache work in section 3 (3.6 to 3.8). Settle that before
  this.
* **A model update is five columns.** Section 3.7: the cache must hold exactly what a reload would give (`aabb` and `obb` are
  stored as text), and a reader must never see `uuid` set before `vertex_count` and the boxes.
* **Order of effects.** The file is written first, then the row. If the app exits between the two, the file is an orphan and
  the row is still empty, so the next request downloads again. That is harmless but leaves a file; the exit flush (3.10) shrinks
  the window.
* **The watchdog.** A conversion that hangs inside a native call cannot be killed, only abandoned. The second thread per
  conversion exists for that. Keep it only if hangs still happen; otherwise the conversion can run on the pool thread.
* **Callbacks to deleted controls.** Image and model use `WeakMethod`; a Python wrapper whose Qt object is already deleted is
  still alive and would be called. The callback should check that its widget is still valid.
* **Many requests at once.** A project load requests every model of every housing. Image and datasheet requests from list
  views can be hundreds. Decide whether a failure dialog is shown per failure or once for a batch (9.5).

### 9.5 Open questions

* ~~Which thread calls `done`~~ Decided: the download thread, see 9.4. Still to do: write on each callback's docstring
  which part runs on the download thread and which part goes to the main thread.
* Does `ResourceState` stay? It holds a claim (host and time) and the persisted error and `allow_retry`, which matter when
  several machines share one MySQL database. It also stores every progress step with two writes each (`update_progress`: 11
  steps for a model). Recommendation: keep claim and error, drop per-step progress from the database (the callback gets the
  step in memory). Needs the user's say, because other machines read this table.
* How many threads for the image, datasheet and CAD fetches (a small number; they wait on the network)? Models never go to
  that pool (user, 2026-12-18): a model is fetched and converted on the one model thread, nothing else.
* One error dialog per failed download, or one per batch with the list of failures?
* Are `mfg` and `part_number` available from the row (a model is shared by several parts)? If not, the caller keeps passing
  the label.
* Is a datasheet or CAD file that is already on disk allowed to call `done` before `request` returns (the caller's thread)?

### 9.6 Also to settle before building (found 2026-12-18)

1. **How many conversions at once.** Settled for models: one thread (9.3 item 5). The old `resource_downloader/pool.py` `max_threads()` was
   the number of logical processors minus one per pool (31 per pool on the development machine), with the image pool and the
   model pool both able to run that many, next to the processing pool of `THREADING_DESIGN.md` section 4. What is left to
   decide is the size of the fetch pool (9.5). The conversion still has its own watchdog thread per model today (9.4).
2. **Shutdown order.** `THREADING_DESIGN.md` section 5: controlling worker, then pool, then the database writer last, and
   `MAP.md` says `CallLater` goes nowhere after the worker has stopped. A download's last step is a row update (to the writer)
   and a `CallLater`, so the downloader must stop first: refuse new requests, drop the queued jobs, let a running job finish
   or abandon it at a step, wait for the threads, and only then stop the worker and flush the writer. Today `closeEvent` stops
   the download manager first, which is the right place; keep it there.
3. **`ImageCtrl.get_image` (checked 2026-12-18).** The control is used in one place only: the **Resources** category of the
   database editor (`database/global_db/mixins/resource.py` `ResourcesControl`, through `ImageProperty` and
   `DatasheetCADProperty`), where the user attaches an image, datasheet or CAD file to a part by typing or choosing a path or
   a URL. What happens today: the control fetches the URL itself with `resources.requests_get(path, timeout=1000)` to preview
   it (a `time.sleep(0.01)` first, a 1000 second timeout, and I believe on the GUI thread since it runs from `SetValue` and
   `__init__`; I did not trace the calling thread). If the preview loads, it emits `propertyChanged`; `ResourcesControl._on_image`
   (and `_on_cad`, `_on_datasheet`) then finds or inserts the row in `images` / `cads` / `datasheets` with that path and sets
   the part's `image_id`, and calls `SetValue([path, row.data_path])` again, which for a file that is not stored yet fetches the
   URL a second time. The real download (the stored file, `uuid`) only happens later, when something asks the row to `load`.
   So today a URL is fetched at least twice by the editor, once or twice on the GUI thread, then a third time by the download.
   `ResourcesControl.set_obj` also reads `file_types` with raw SQL through `db_obj.table.execute` (a raw catalog read, section 3).
   **Consequence:** the control is the one case that is a row in every case that matters, because the row is created right after
   the preview anyway. So it does not need a "fetch a URL" call. Proposed: create or find the row first, show a placeholder and
   `request(row, done, ...)`; the `done` callback shows the preview from the stored file; the control no longer fetches or scales
   anything on the GUI thread, and the URL is fetched once. **The cost:** the row is created before the file is known to be good
   (today a bad URL never creates a row). Rule needed: when the download fails for good, the control says so and removes the row
   again if nothing else refers to it (and does not leave the part pointing at it). Decide this one with the user.
4. **The core count check.** `DownloadManager.__init__` ends the application with an error dialog on fewer than 4 processors.
   It has nothing to do with downloads. Decide whether to keep it, and move it to the start of the application when
   `DownloadManager` is deleted.
5. **Cancelling.** Nothing cancels a download today except the model watchdog. A project that is closed or an application
   that exits while jobs are queued needs a defined result: the queued jobs are dropped, a running job's callback still
   runs (or is told the target is gone), and a row of a closed project is not updated.
6. **Partial files.** A download that fails half way, or an exit between the file and the row (9.4), leaves files. Write to a
   temporary name and rename when complete, and remove the temporary file in the failure path.
7. **Conversion libraries on several threads.** The model pool already runs several conversions at once (`_Conversion` threads).
   OCP, pyassimp and numpy run side by side on the free-threaded build; I did not check whether any of them keeps global
   state. If one does, that is a reason for a low conversion limit (item 1), not for a new design.
8. **Callers to change.** The `load(mfg, part_number, callback)` call is in about 25 places (the 3D and peg-board object
   constructors, `Project`, `ImageCtrl`, `dimensions_dialog._open_resource`, the datasheet viewer). Changing the signature to
   `request(row, done, ...)` means touching all of them; the callbacks that take a pixmap or a document change too. Plan the
   order: datasheet and CAD first (they only fetch and store), then image, then model.
9. **Other documents to bring in line.** `THREADING_DESIGN.md` still says the model and image downloads "have thread pools of
   their own (section 10)" and its section 6 lists `resource_downloader/*.py` writes as a gap; the `MAP.md` of `resource_downloader/` (was `process/`),
   `performance_notes/resource_downloader/` and the `download_manager` mentions in `database/global_db/` change with it.
10. **How to check it without the application.** As with the other threading work, stand-in scripts under
    `D:\harness_designer_tmp\scripts` with fake rows and a fake network function: one request, two requests for the same
    row, a failure, a request during shutdown, and the order of the GUI calls.

### 9.7 Dialogs that open after a model arrives: one at a time

Added 2026-12-18 (user). With a queue of models, the user must not get a pile of dialogs. The orientation dialog and the edit
housing dialog open **one at a time**, so the user can set the orientation and the cavity locations of one model before the
next one asks.

**What opens them today (read, not run):**

* `Model3D._deliver` (`database/global_db/model3d.py`): if the raw `angle3d` column is `NULL` (never oriented) it first
  **writes** `angle3d = [0, 0, 0]` and `position3d = [0, 0, 0]`, then calls `_task_threads.run_on_main(self._ask_orientation)`,
  which builds `PartOrientationDialog` and runs `dlg.exec()`. Then it calls every waiting callback.
* `Housing._set_model` (`objects/objects_3d/housing.py`, the model callback): if the catalog part has no cavities it calls
  `run_on_main(self._edit_new_part, ...)`, which builds `HousingEditorDialog` and runs `dlg.exec()`; afterwards it backfills the
  housing's cavity rows, sets the model and matches the cavity surfaces. Other housings of the same part find the cavities
  already there and open no dialog.
* Related and not tied to a download: `ensure_dimensions` (`ui/dialogs/dimensions_dialog.py`), asked from `Housing.__init__`
  when a part has a 0 length, width or height, also with `run_on_main`. Section 9.8 removes it for every part that has a model.
* Why they pile up: both run `exec()`, a modal event loop of its own. The next job's final step (a `CallAfter` / `CallLater`
  to the main thread) is run **inside** that loop, so it can open the next dialog on top of the first. Nothing holds it back.
  I read the code; I did not reproduce the pile.

**Decided (user, 2026-12-18): the dialogs open from `CallLater`, and the model thread goes straight back to its next model.**
When a model is done, the model thread makes one `CallLater` call (a `call_on_main_later` method) that holds everything that
model needs the user for, in order, and returns at once to the next conversion. No queue class of our own is needed.

Why this keeps the dialogs one at a time (checked with a stand-in, `D:\harness_designer_tmp\scripts\calls_dialog_check.py`,
2026-12-19, nested event loops standing in for `exec()`): a `CallLater` call is run by the controlling worker on the main
thread and **the worker waits for it to return** before it takes the next job. A `CallLater` call that contains `dlg.exec()`
therefore does not return until the dialog is closed, so the next `CallLater` call (the next model's dialogs) cannot start
before then. Measured: the second dialog started only after the first had ended, while a `CallAfter` from another thread still
ran during the first (the main thread keeps processing events inside `exec()`).

**One call per model, in this order:**

1. Orientation dialog, if the model was never oriented. Nothing is written until the user presses OK, and closing the dialog any
   other way cancels the model being added (9.9).
2. Then each object waiting for the model gets it. The first housing of a part with no cavities opens the housing editor from
   here, with a plain `dlg.exec()`, then backfills its cavity rows, sets the model and matches the cavity surfaces. Other housings
   of the same part find the cavities and open nothing.
3. The next model's call starts only after this one has returned, which is the "finish this model before the next asks" wanted.

What this changes in today's code: `Housing._set_model` uses `_task_threads.run_on_main(self._edit_new_part, ...)`, which blocks
the calling thread until the dialog is closed. With the callback on the model thread that would hold the model thread. Inside
the single `CallLater` call the code is already on the main thread, so it calls `_edit_new_part` directly. The same goes for
`_ask_orientation` in `Model3D._deliver`.

**Cautions:**

* **Nothing inside the delivery may defer again.** The callbacks run from inside the delivery call, already on the main thread.
  If one of them is a `call_on_main_later` method, it makes a new `CallLater` that goes **behind the next model's delivery**
  (checked in the same stand-in: delivery 1, delivery 2, then the part deferred by delivery 1). The model's callbacks must run
  inline: plain methods, or `call_on_main_now`, which on the main thread is a plain call.
* **Every automatic dialog has to come through `CallLater`.** The one-at-a-time comes from the worker waiting for the call;
  a dialog opened some other way (a `CallAfter`, `run_on_main`, a direct call from the model thread) is not held back.
  `ensure_dimensions`, asked from `Housing.__init__` with `run_on_main`, was one of those; section 9.8 removes it there.
* **A dialog the user opens himself does not hold the automatic ones back.** A menu command runs straight from Qt's event loop,
  not through the worker, so the worker is free to start a delivery call while the user's dialog is open, and that call's dialog
  opens on top of it (checked in the same stand-in). Decide whether to wait while any modal dialog is open
  (`QApplication.activeModalWidget()`), see the open questions.
* **While a dialog is open the controlling worker is held.** Everything else that goes through it waits: the other `CallLater`
  calls (the end-of-download updates of images, datasheets and CAD files, the progress bar closing) and the canvases' mouse
  events. Behind a modal dialog the user cannot use the canvases anyway; the cost is that the end-of-download updates show up
  only after the dialog closes. `CallAfter` calls (progress) are not held. A modeless dialog would break the one-at-a-time,
  so the dialog stays modal (`exec()`).
* **`_deliver` writes `angle3d = [0, 0, 0]` before it asks** (because "never oriented" is read from the raw `NULL`). If the
  dialog is cancelled, or the application exits with the call still waiting, the model is never asked again. This is fixed in
  9.9: nothing is written before OK.
* **The model is not usable until its call has run.** Objects waiting for it keep their placeholder meanwhile; the first
  models queued are ready first.
* **Project close or exit with calls waiting:** the model's call checks that its target (the project or the row) is still there
  and does nothing otherwise. `ControllingWorker.stop()` releases a call the worker is waiting on.
* **The GL context:** `Housing._set_model` notes that the editor dialog has its own context and must not be built while the
  editor's is held; keep that.

**Open questions:**

* Should the model thread stop converting more than N models ahead of the user's dialogs? Nothing is lost by converting ahead,
  only disk and time.
* Should an automatic dialog wait while a dialog the user opened is on screen? If yes, the delivery call has to find that out
  (`QApplication.activeModalWidget()`) and try again later without holding the worker, which needs a timer, not a loop.
* Does any other "ask the user for data about a part" dialog open from a constructor or a callback? `ensure_dimensions` was the
  one found (9.8); `run_on_main` from a constructor blocks the caller until the dialog closes.

### 9.8 Part dimensions: no dialog when the part has a model

Added 2026-12-19 (user). The dimensions dialog (`ui/dialogs/dimensions_dialog.py`, `ensure_dimensions`) goes away for every
part that has a model. The dimensions only drive a placeholder until the real model replaces it, so they are filled in from the
model when it arrives instead of being asked for. A terminal may have no model listed; it gets a fill-in model. The user can
change the size once the part is added if it is not right, and that does not change a real model's dimensions.

**What the code does today (read, not run):**

* `ensure_dimensions` is called from `Housing.__init__` (through `run_on_main`, with the editor's GL context held, so a modal
  dialog opens inside a constructor) and from `start_add` of the 3D housing, seal, cover, CPA lock, TPA lock and terminal, from
  `Terminal._pick_free_part` and from the schematic terminal's `start_add`. It opens only if a length, width or height is 0.0
  (or a guess was suggested). OK stays disabled until all three are above 0.0. The dialog also has "Open Datasheet" and "Open
  CAD" buttons (they use the old `load(mfg, part_number, callback)` call) to help the user look the size up.
* What a 0.0 does: the placeholder box is scaled by the part's width, height and length, so a 0.0 collapses an axis and the
  object cannot be seen. The module docstring says so, and that the values only matter until a real model replaces the box.
* **The fill-in already exists once the model arrives.** `Base3D._set_model` compares the part's stored size with
  `model.size` (the model's `obb` with its angle applied) and, if they differ, **writes the model's size to the part**
  (`self.db_obj.part.size = size`). It then takes the object's scale from the row's `scale3d`, not from the placeholder, so the
  placeholder's size has no effect on the real model. Note it overwrites any differing value, not only the zero ones.
  `Model3D.size` is `(0, 0, 0)` until the model has been converted (no `obb` yet).
* **Terminals.** `handlers/terminal_handler.estimate_dimensions` already fills the blanks without asking, in this order: the
  terminal's own converted model size, then the blade size for width and height (95.5 percent of the catalog has width ==
  height == blade size), then 3/4 of the median length of the cavities in the project the terminal fits. Those go to
  `ensure_dimensions` as `estimates` and are written silently to the catalog part. Only a blade size *guessed* from the
  description (`suggested`) forces the dialog. `Terminal.__init__` already gives a part with no model a generic stand-in model,
  and `Terminal._set_model` corrects the size when a real model arrives.

**Proposed:**

1. **A part that has a model (`part.model3d is not None`) never asks.** Per axis: the part's own value if it is above 0.0, else
   the model's size if it has been converted, else a default placeholder size. When the model arrives, `_set_model` writes the
   real size to the part as it does now. The placeholder values are used only to build the box and are not written to the
   catalog part.
2. **A terminal with no model** uses its generic stand-in model with `estimate_dimensions` as now, without the dialog. The guessed
   blade size (`suggested`) is used for the placeholder as well, and is not written to the catalog as if it were trusted.
3. **Changing the size after the part is added** is how a wrong size is corrected. It changes the size recorded on the part and
   the fill-in or placeholder shape; it does not touch the geometry of a real model (a real model's scale comes from the row's
   `scale3d`). Where that edit lives has to be found (see the open questions).
4. `Housing.__init__` no longer opens a dialog inside a constructor with a GL context held, and nothing opens a dialog in the
   middle of a project load for this.
5. If the dialog is removed everywhere it is used for a part with a model, `_open_resource` and its two buttons leave with it,
   which is one caller less to move to `request(row, ...)` (9.6 item 8).

**Cautions:**

* **A placeholder scale must not reach the database.** Check that building the object with a placeholder scale does not write
  `scale3d` (or any size) to the project row or the catalog part. Not verified.
* **The model's size is measured after the orientation is applied** (`Model3D.size` uses `angle3d`), and the orientation dialog
  (9.7) may change it later. The part's size is corrected when the model is delivered, so this is only a concern if the
  orientation changes after that.
* **`_set_model` overwrites a differing catalog size**, so a size the user typed on a part is replaced by the model's size when
  the model arrives. If "fill in the blanks" means only the zero ones, `_set_model` needs a condition; if it means the model is
  the truth, nothing changes. Decide which.
* **A part with no model and not a terminal** (a housing, seal, cover or lock without a model, or a model that fails to
  download) has nothing to fill the blanks from. Options: a default size, or keep the dialog for that case only (opened from
  the user's own add action, not from a download).

**Open questions:**

* What is the default placeholder size when nothing else is known? One constant, or per part type?
* Do the other part types besides terminals have a generic stand-in model? Only terminals were found.
* Where does the user edit a part's size after adding it (the catalog editor, a properties panel, the housing editor)? Does that
  place exist for every part type?
* Should `_set_model` overwrite a differing, non-zero catalog size, or only fill the zero ones?
* Should the estimates for a terminal (blade size, cavity length) still be written to the catalog part, as `ensure_dimensions`
  does today, or only be used for the placeholder?

### 9.9 The orientation dialog writes only on OK; closing a dialog cancels the model being added

Added 2026-12-19 (user): (1) the orientation dialog must not write anything until it is closed with the OK button; (2) if either
dialog (orientation, edit housing) is closed, the model being added to the project is cancelled as well.

**What the orientation dialog does today (read, not run):**

* `Model3D._deliver` writes `angle3d = [0,0,0]` and `position3d = [0,0,0]` to the model row **before** the dialog opens.
* While the dialog is open, every turn, flip and roll button writes straight to the row: for example `_on_rotate_left` sets
  `self._model_db.angle3d.y = angle`, and `_update_forward_up` writes `self._model_db.forward_up = [fwd, up]` after every change.
* `accept()`, `reject()` and `closeEvent()` all call `_flush_and_invalidate_vbo()`, which copies the view object's angle and
  position into the row's `angle3d` / `position3d`. So **Cancel and the window's X save the orientation too.** All three then
  clean up the canvas. The dialog keeps `o_angle` and `o_position` (copies of the values it started with) in `SetValue`, which I
  did not find used to restore anything.

**Orientation dialog, proposed:**

1. `_deliver` writes nothing before asking. "Never oriented" stays the `NULL` in the row until the user presses OK.
2. The dialog works on its own copies: the view object's angle and position (it has them already), and its own `forward_up`.
   The buttons change the copies and redraw; none of them touches the row.
3. `accept()` is the only place that writes: `angle3d`, `position3d` and `forward_up` in one multi-column update (3.7), then the
   stale-VBO eviction that `_flush_and_invalidate_vbo` does. `reject()`, `closeEvent()` and Escape write nothing; they still
   release the canvas and the dialog's VBO, as they do now.
4. The dialog reports how it ended (`exec()` returns Accepted or Rejected, and X and Escape are Rejected).

**Cancelling the model being added, proposed:**

* The delivery call of a model (9.7) checks the result of each dialog in turn. If the orientation dialog is not accepted, it does
  not open the housing editor and does not give the model to the waiting objects. If the housing editor is closed without being
  accepted, the model is not given either. Instead each object that was waiting for this model is told it was **cancelled** and
  removes itself from the project, through its normal delete (the rows it created, such as the housing, its point and the
  cavities backfilled so far, go with it).
* Several objects can be waiting for one model (the same part added three times). One cancel cancels all of them, since they
  share the model.
* The catalog model itself stays as it is: downloaded, and still "never oriented", so adding the part again asks again.
* A cancelled add is not an undo step (section 7): if the add had made one, it is discarded, and the removal does not make
  another.
* The request needs a way to tell the object. `request(row, done, progress, failed, label)` gets a fifth outcome, `cancelled(row)`,
  called on the main thread inside the delivery call, so the object removes itself inline (9.7: nothing inside the delivery may
  defer again).
* Closing because the application is exiting is not a cancel: nothing is removed.

**Cautions:**

* **Objects from a loaded project.** A model can also finish converting for objects that were loaded with the project (opened on
  a machine where the model was never converted). Cancelling there would delete objects the user built earlier, which is not
  "the model being added". Proposed: only objects added in this session (waiting for a model since their `start_add`) are
  removed; a loaded object keeps its placeholder and is asked again the next time the model is delivered. Needs a flag on the
  object. Decide with the user.
* **The housing editor writes as the user works.** `CavityPanel.on_add_cavity` inserts into the catalog `cavities` table at once
  and increments `num_pins`; deleting an entry deletes the row. The editor has no accept or reject step of its own (`done()` only
  releases the picker and the canvas), so closing it cannot undo what was already written. Cancelling the add therefore removes
  the objects but leaves the cavities the user created in the catalog. Staging the editor's changes until OK is a larger change
  (the cavity panel works on live rows); see the open questions.
* **An orientation that was accepted stays.** If the orientation dialog is accepted and the housing editor is then closed, the
  orientation is already written (it belongs to the catalog model) and stays; only the objects are removed.
* **Where the removal runs.** Inside the delivery `CallLater` call, on the main thread, with the dialogs' modal loops already
  finished, so the objects' delete (rows, GL, bounds) can run directly.

**Open questions:**

* Should the housing editor also write only on OK (cavities and `num_pins` staged until then), so that cancelling really leaves
  the catalog as it was? Recommended if it is feasible, but it is the larger piece of work.
* Is a loaded object's prompt cancel "keep the placeholder and ask next time" (proposed), or something else?
* Does the edit housing dialog have an OK button? It only has `done()`, so what counts as "closed" for it (every way out, or
  only Cancel and X) has to be decided.

## 10. The rules of the write path: locks, the writer's queue, batching, stalling, the writer's loop

Added 2026-12-19. Sections 1 and 3 hold the decisions and the items to watch for; this section puts the rules that must hold
in one place so they can be checked against the code. It also records what the code has today (read, not run).

### 10.1 Locks

**What exists:** one application-wide `BUFFER_LOCK` (`threading.RLock`, `project_db/table_data.py`). `TableData.change`,
`insert`, `delete`, `take_pending` and the `mirror_*` methods hold it (the `_guarded` decorator). **The reads do not:**
`select`, `row`, `row_ids`, `contains` and `is_dirty` take no lock, while a change edits the row dict in place (`_revalue`)
and the column indexes (`_build_index`, `_store`, `_remove`). The catalog's row cache has no lock at all (3.8).

**Found by reading:** with the interpreter lock gone (3.14t) a reader on one thread can see a row half changed, or have a
scan fail because another thread changed the dict or an index it is walking. Today the readers are mostly the main thread and
the controlling worker, and the writers are the same threads, which is why it has not shown. A download thread, the write
thread and undo's reload add real concurrent writers and readers. Not reproduced.

**Rules:**

1. **One lock for the cache and its pending data**, project and catalog alike (recommended: extend `BUFFER_LOCK`, do not add a
   second). Two locks would need an order and a rule for actions that touch both; one lock held briefly costs little.
2. **Everything that changes a row also records what is pending and what undo needs, in the same hold of the lock:** the cache
   row, the pending insert / update / delete, the table's entry on the writer's queue (10.2) and the short-term undo container (section 7). Another
   thread then never sees one of them without the others, and the write thread's take (10.4) always agrees with them.
3. **A multi-column change is one call under the lock** (3.7): the model download's five columns, the orientation dialog's
   `angle3d`, `position3d` and `forward_up`.
4. **Readers must be safe against writers.** Two ways; decide one (open question): (a) readers take the lock for the short time
   a `select` or `row` runs (an `RLock`, so a reader that is already inside a change is fine); (b) copy on write: a change builds
   a new row and swaps it in with one assignment, and the indexes are updated by the same swap, so a reader sees the old row or
   the new one but never half. (a) is simple and measurable; (b) is faster for readers and harder to get right with the indexes.
   Measure (a) first on a drag with a large project before choosing (b).

   **Superseded in part by 10.11 (user, 2026-12-19):** data the render reads is written on the main thread only, so the render
   (also the main thread) needs no lock; the lock choices here are for readers on other threads.

   **Third way (user, 2026-12-19): a lock per record, taken from a pool.** Readers of one record do not wait for each other, a
   writer of it waits for the readers that are in and holds off everyone else, and different records never wait for each other.
   A lock object per record would be very many objects, so the locks are in a pool keyed by the record id: 10 to start, a record
   in use is given one (every thread that wants the same record gets the same lock; a reference count says how many are using it,
   waiters included), and at zero the lock goes back to the pool, or is dropped if it was one of the extras made when the pool
   was empty. **Built 2026-12-19 as a module on its own, not used by the cache yet:** `project_db/record_locks.py`
   (`RecordLocks.read(id)` / `.write(id)` as `with` blocks). Checked with `D:\harness_designer_tmp\scripts\record_locks_check.py`
   (24 checks, 3.14t `-X gil=0`): readers share, a writer waits for readers and readers wait for a writer, two writers do not
   overlap, other records are free, a waiting writer holds off new readers (no starving) but not a thread that is already
   reading, write inside write and read inside write work, write inside read raises `RuntimeError` instead of hanging, an
   exception releases the lock, 25 records at once use the 10 and make 15 that are freed afterwards, and the pool is whole again
   after every test. A stress run with 3 writers changing two columns of a record and 5 readers comparing them: **without locks
   15,000 of 349,000 reads saw half a change (the problem); with the locks, none.** Rules that keep it free of deadlocks are in
   the module docstring (one record at a time, never wait while holding one, record locks after the table lock and
   `BUFFER_LOCK`). **What it does not cover:** the row table and the indexes (they already have `TableData._lock`; a record
   lock protects the inside of one row, which `_revalue`'s `row.update(...)` changes in place).

   **Measured cost** (`D:\harness_designer_tmp\scripts\record_locks_speed.py`, this machine, 3.14t, a 20 column row,
   three columns read; each figure is one run): a read costs 0.45 us today, 0.60 us under one `RLock`, **3.24 us under a record
   lock** (a pool lookup under the pool's own mutex, twice, plus the record lock's internal lock, twice). A write: 0.25 us in
   place, **2.79 us** under a record lock, **0.44 us swapping in a new row**. A select over 10,000 rows: 5.8 ms today, 5.6 ms
   under one `RLock`, **33 ms with a lock per row**. Eight threads reading random rows: 4.0 million reads a second with no lock,
   0.18 million under one `RLock`, **0.08 million under record locks**: under contention the pool's one mutex is hit twice per
   read, so it is slower than the single lock it was meant to improve on. (Free-threaded Python is slow when many threads
   contend for any one lock, which is also why the one `RLock` loses 20 times against nothing.)

   **One lock around a table's read cache and write cache (user, 2026-12-19), measured on the real `TableData`** (10,000 rows,
   20 columns, 3.14t `-X gil=0`, `check_types` stubbed; `D:\harness_designer_tmp\scripts\single_lock_speed.py` and
   `single_lock_speed2.py`; one run each; "floor" = every lock of `TableData` removed, "today" = the code as it is):
   *One thread:* no measurable cost (point read 2.3 us, change 3.3 us, scan of 10,000 rows 5.5 ms, the same with the lock as
   without, within the noise). *A drag (200 changes a frame, 60 frames a second) with other threads reading:* two readers going
   flat out: frame 0.97 ms (floor), 1.85 ms (today), **11.2 ms (one lock; worst 15.8)**, reads 58,000/s, 54,000/s, 19,000/s; a
   reader scanning all 10,000 rows over and over: frame 0.9 ms, 0.9 ms, **30.8 ms (worst 40)** (the writer waits behind every
   5 ms scan, past the 16.7 ms frame budget); two readers doing about 1,000 reads a second each: 0.89, 0.93, **0.99 ms**
   (no effect); a scan of 10,000 rows every 50 ms: 0.9, 0.9, **1.6 ms (worst 8.6)**. *Eight threads flat out, 90% reads:*
   1.59 M operations a second (floor), 0.83 M (today), **0.16 M (one lock)**; with the threads spread over four tables, a
   lock per table gives 0.55 M and one lock shared by every table 0.13 M. *A reader that copies the list of rows under the lock
   and works on it outside (a scan made short): 0.97 ms a frame, the same as today.* The write thread's take of 200 pending
   changes holds the lock 0.24 ms (statements built inside it, as the code does today). **Reading:** one lock is free for a
   single thread and for readers that are not running flat out; it hurts when a thread reads in a tight loop or holds the lock for
   a long read, because the lock is not fair and a waiting writer is held for the whole of it. So: a lock per table (not one for
   every table), and no read holds it longer than a copy of what it needs (a long scan copies the row list under the lock and
   works outside it; that is safe only if a row is never edited in place, which is the copy-on-write change of the next
   paragraph).

   **Batches take the lock once (user, 2026-12-19): DONE.** `PJTTableBase.batch_update` and `batch_insert` used to call the cache
   once per row, taking the buffer lock (and the table's lock) for each. `TableData` now has `change_many`, `mirror_update_many`
   and `mirror_insert_many`, which do the whole batch in one hold of the lock and are all or nothing, and the two batch methods use
   them. Same result as the loop on random batches (rows, pending data, indexes, selects), a take of the write cache never lands
   in the middle of a batch. Measured on the real `TableData`: one thread, 200 rows 0.45 ms as a loop and 0.32 ms in one call;
   a drag frame of 200 rows with two threads reading flat out **1.31 ms as a loop, 0.42 ms in one call** (the loop's 200 lock
   acquisitions were what the readers were fighting over). The housing slots' `_write_points` (the drag path) is a caller of
   `batch_update`, so a drag gets this without a change of its own. Not run in the app.

   **Batches read once too (user, 2026-12-19): DONE.** `TableData.read_many(fields, ids)` and `select_in(*fields, column, values)`
   (and `PJTTableBase.read_many` / `select_in`) read many rows in one hold of the table's lock; a change edits a row under the
   same lock, so a bulk read never sees a half changed row. `get_many(ids)` on the two point tables returns the rows after one
   bulk read and hands each entry its x, y, z and `parent_point_id`. Used where a housing gesture builds its plan
   (`HousingSlots3D._children`, `HousingSlotsPegboard._children`, `find_child_point_ids`, `_find_child_ids`). Measured: the four
   reads of 1,000 clone points 4.0 ms as `select` calls, 0.63 ms as one `read_many` (6x); `select_in` 1.0x (the lookups are the
   cost, not the calls). **Finding:** a frame of a drag makes no reads from the cache; the plan is built once per gesture. The
   per-frame cost is the clone points: `_move_children` / `_rotate_children` set each point's x, y, z and each point's
   `_update_point` callback makes one `table.update` (one lock hold and one `change`) per clone. The housing's own points already
   go out in one `batch_update`. Collecting the clones' new values and writing them with one `batch_update` is the same change
   again for the writes; it needs `_update_point` to skip its own write while the housing writes the batch. Not done.

   **Copy on write, measured on the same row:** a change copies the row dict, applies the values to the copy and swaps it into
   `_rows` with one assignment (0.44 us for a write, **no cost at all for a reader**). Readers read `row = rows.get(id)` once and
   take every column from that dict, which is never edited after it is published, so a reader sees the old row or the new
   one, whole. Writers are already one at a time (`change` holds `BUFFER_LOCK`), so there is no lost update. The indexes are
   changed under `TableData._lock` as today. This gives the same guarantee (no half changed row) at 1/7 of the read cost and
   without a lock a reader can wait on. **Recommended over the pool unless a reader must be held off for the whole length of a
   write** (the writer here is a few microseconds, so no reader needs to be). Not built; the decision is the user's.
5. **Never hold the lock across anything that can wait:** SQL, file or network access, a `CallAfter`, a `CallLater`, `run_on_main`,
   any call that waits for the main thread or the controlling worker, a callback, a dialog, a flush-and-wait for the writer,
   or another lock. The deadlock to avoid: the controlling worker holds the lock and calls `CallAfter` (which waits for the main
   thread) while the main thread waits for the lock.
6. **Callbacks and GUI updates run after the lock is released.** A change records its signals while it holds the lock and sends
   them after it lets go (the downloader's callbacks, undo's refresh, the writer's wake-up).
7. **The write thread holds the lock only to take data** (copy and empty) and to move closed undo steps (10.4), never while it
   builds or runs SQL. The batch it holds for a retry (3.3) belongs to the write thread alone and needs no lock.
8. **The gesture depth counter is under the lock** (it is today, `begin_gesture` / `end_gesture`), and the write thread skips
   project changes while it is above 0 (3.2).
9. **A row wrapper's own copies (`_stored_*`) are not part of the cache** and are not protected by it. Rows that a download
   thread updates must be read through the cache, or the wrapper must drop its copies when the cache changes (9.4).

### 10.2 How a table tells the writer: it passes itself through a queue (user, 2026-12-19)

**Decision (user): no `is_dirty` flag.** A table that has something to write puts itself on the write thread's queue. The queue is
the whole signal: it says that something is waiting and which table to ask. The flag I proposed earlier is dropped; I had added
it only to keep the queue from filling with repeats, and the repeats can be handled on the writer's side instead (below).

**What exists:** `TableData.is_dirty` is a read-only property computed from the three containers
(`bool(self._inserts or self._updates or self._deletes)`). `PJTTables._flush_gesture` is its only user. It can stay as it is:
it is a computed check, not state that has to be kept in step. The catalog tables have nothing.

**Rules:**

1. **Every change puts the table on the queue** (a `queue.SimpleQueue`), in the same lock hold that records the change. `put` never
   blocks, so it is allowed under the lock (10.1 rule 5). A table is only a reference, so a repeat costs one pointer.
2. **The writer removes the repeats.** After its first `get()` it drains the rest of the queue into a set (a table that came ten
   times is one table), then calls `take_pending()` on each. A table whose containers are empty (an earlier entry already took its
   data) gives nothing and is skipped. A burst of changes is therefore one transaction, however many entries it left on the queue.
3. **The wake-up cannot be lost.** The writer blocks on `get()`. A change made while it is writing puts its table on the queue
   again, so the next `get()` returns it. There is no flag to get out of step with the containers, and no event to clear in the
   wrong order.
4. **Memory is not a concern.** A drag that changes rows sixty times a second for a minute leaves a few thousand references on the
   queue, which the writer turns into one entry per table the first time it drains.
5. **The queue carries four kinds of entry:** a table, a stop token, a flush token (10.4) and a resume token (10.8).
6. A `threading.Semaphore` would also work as the signal but it carries nothing, so the writer would need another container to
   know which table to ask. The queue does both jobs.

### 10.3 How the write thread batches (user, 2026-12-19)

When the write thread takes the data of a table it organises it so that the columns line up, and one statement covers more than
one row. Example: three rows each need `color` and `name` changed, so one `UPDATE t SET color = ?, name = ? WHERE id = ?` is
run with three parameter rows. A row that changed a different set of columns goes into another group.

**What exists (project tables):** `TableData.update_statements` already does this: it groups the pending updates by
`tuple(sorted(changed_columns))` and builds one statement per distinct column set with a list of parameter rows;
`insert_statement` makes one `INSERT` for the table with every column of every pending row (read from the cache, so a change to
a row that is still a pending insert is already in it); `delete_statement` makes one `DELETE ... WHERE id = ?` for the table.
`take_pending` returns these three together. Only `PJTTables._flush_gesture` calls it today; the write thread is to take over
that call.

**Rules:**

1. **Group by exact column set, sorted.** Sorting makes the same set of columns give the same SQL text whichever order the
   changes came in.
2. **Do not widen a group to "all columns".** Writing the unchanged columns too would give fewer statements but writes large
   text columns again (`aabb`, `obb`) and, with several machines on one MySQL database, overwrites another machine's change to a
   column this one never touched.
3. **Rows from several threads merge by themselves.** The containers are per table and per row, so the changes of the main
   thread and a download thread that arrive before the write thread runs land in the same groups. A row changed twice is one
   entry with the last value of each column.
4. **Order inside the one transaction:** deletes (children first), inserts (foreign key order, `_insert_safe_project_tables`),
   then updates (3.4). The `_inserts` set has no order, so rows of one table that refer to each other (a point with a
   `parent_point_id`) are inserted in no particular order; order them, or insert in the order they were added.
5. **Catalog tables get the same grouping** when they get containers (3.6), with the pending overlay applied on read.
6. **One transaction per batch**, with a single commit. `executemany` on SQLite. On MySQL I do not know whether the driver
   sends an `UPDATE` with many parameter rows as one round trip or one per row (not checked); the grouping is still right
   either way, the saving there is only in round trips.
7. A group is built from the rows taken, never from the live cache: the write thread works on its own copy after the lock is
   released (10.1 item 7).

### 10.4 The write thread's loop

1. Block on the queue (`get()`). Then take whatever else is already in it (`get_nowait()` until it is empty) and put the tables in a
   set (10.2 rule 2), so the tables of several threads go out in one transaction. Nothing else is waited for: the write is
   straight away (section 1, item 4). Entries are a table, a stop token (exit after this batch), a flush token (an `Event`, see
   below) and a resume token (10.8).
2. Under the lock: if a stall is open (10.8), the project tables in the set are kept in the writer's own held set and not
   touched; the catalog tables are taken as usual. Otherwise call `take_pending` on each table (the held ones included) and move
   the closed undo steps of those changes to the long-term container (section 7). Number the batch. Release the lock.
3. Outside the lock: build the statements (10.3) and run them in one transaction, then commit.
4. On success: record the batch number as written and wake whoever waits for it (flush-and-wait, 3.5). On failure: keep the
   batch, show the dialog of 1.9, and act on the choice (retry the batch, or reload from what is written, which also clears the
   containers and undo).
5. Loop. A change made during step 3 has put its table on the queue again, so the next pass finds it. A drain that finds only
   empty tables (repeats of data already written) writes nothing and goes back to waiting.

**Flush and wait (3.5) on the same queue.** A caller that needs everything before this moment written puts a flush token with an
`Event` on the queue and waits on the `Event` (never while holding the lock). The queue is first in, first out, so every table
put before the token is in the batch that holds the token or an earlier one; the writer sets the token's `Event` after that
batch commits. This replaces "wait for the containers to be empty", which could be fooled by a batch taken but not yet
committed. A flush does not wait for project changes held by an open gesture (it would deadlock if the thread that opened
it is the one waiting); say so in its return value.

**Closing a project** flushes first, then discards what is queued for it. A table of a closed project must not be written.

### 10.5 Where undo fits

The short-term undo container is filled under the lock together with the pending data (10.1 item 2), and the write thread moves
closed steps in the same lock hold as `take_pending` (10.4 step 2), so a step is in exactly one of the two containers at any
moment. Applying an undo or redo takes the lock for the cache changes only and sends its refresh after releasing it. Everything
in 7.3 about live objects, gestures and the failure dialog still applies.

### 10.6 How to check it (without the application)

Stand-in scripts under `D:\harness_designer_tmp\scripts` that build a few `TableData` tables and a write thread on a temporary
SQLite file: many threads changing the same and different rows while the writer runs, then compare the database with the cache;
a change landing between a take and the write; a lost wake-up test (change just after the writer cleared its event); a reader
thread scanning while writers change rows and indexes (to see the failure in 10.1); a gesture left open; a failed write and the
three choices.

### 10.7 Open questions

* Rule 4 of 10.1: readers take the lock, copy on write, or the per-record lock pool (built, measured, not used; numbers in 10.1)?
* Rule 1 of 10.1: one lock for project and catalog, as recommended?
* Should the writer wait a few milliseconds after the first `get()` before it takes the rest of the queue, so a burst of
  changes from several threads becomes one transaction? Section 1 says write straight away; a short wait would only be worth it
  if the number of transactions turns out to matter. Measure first.

### 10.8 Stalling the writer: gestures batch a drag or rotation into one write (user, 2026-12-19)

**Wanted (user):** a way to stall writes while something like a drag or rotation is in progress, so the whole gesture is written
as one dump instead of many small writes.

**What exists:** this is what gestures are (`PJTTables.begin_gesture` / `end_gesture` / `gesture()`, wrapped by `Project`). A depth
counter under `BUFFER_LOCK` counts nested gestures; changes made while it is above 0 stay in the tables' containers; the
outermost `end_gesture` writes them. About thirty places open one (read with `dep_trace --calls`): the 3D, pegboard and schematic
drag handlers, the wire, bundle, waypoint and wire-marker handlers, the rotation rings of the three editors, circuit
`propagate` / `detach_members` / `merge_from`, `Project._finish_load` and the crash dump's write suppression.

**Found by reading (conflicts with this design):** `_flush_gesture` runs the SQL and the commit **on the thread that closed the
gesture, while holding `BUFFER_LOCK`**. It breaks 10.1 rules 5 and 7: every other thread that records a change waits for the
database for as long as the write takes.

*Correction (user, 2026-12-19; I first wrote that this froze the main thread, which was wrong).* A mouse event on a canvas is
copied and handed to the controlling worker at once (`MouseHandlerBase.queue_event` calls `CallOnWorker(self._handle_queued, ...)`;
a run of moves is collapsed to the newest), so a button release, and the `end_gesture` the drag handler calls from it, runs on
the **controlling worker, not the main thread**. The main thread only copies the event. A canvas inside a dialog (housing editor, part
orientation, transition editor) handles its events on the main thread. That is by design (user): a dialog takes control and the
rest of the UI is unusable while it is open, so nothing is gained by another thread. Today the write blocks the controlling
worker (the next events wait behind it) and, through the lock, every other thread that changes a row.

**In the new design `end_gesture` is fast and safe from any thread** (main thread, controlling worker, or another): it takes the
lock for a moment, lowers the counter and, at 0, puts a resume token on the queue. The writer thread does the write. Nothing
that closes a gesture waits for SQL, whichever thread it is on.

**Rules:**

1. **One stall mechanism: the gesture counter stays.** It is already nested, already under the lock, and its callers already pair
   begin and end. The new work is only what happens at the end (rule 3). Keep the API (`begin_gesture`, `end_gesture`,
   `gesture()`); callers do not change.
2. **While the counter is above 0** the writer takes no project table's data (10.4 step 2). The changes pile up in each table's
   containers as they do today, so a row dragged a thousand times is still one pending update with the last value of each
   column (10.3 rule 3). The catalog tables are not stalled: a download finishing during a drag still writes. The stall is
   global for the project, not per row, so other threads' project changes made during the drag go out in the same dump.
3. **The outermost `end_gesture` puts a resume token on the queue** after it has lowered the counter, outside the lock. The writer
   takes the held tables and everything that arrived since in one transaction. The close does not wait for the write (a caller
   that needs it written uses a flush token).
4. **A gesture always ends.** `gesture()` is a `with` block so an exception still closes it. Handlers that call `begin_gesture` in
   `__init__` and `end_gesture` in `delete` (the drag handlers do) must close it on every exit: normal release, Escape (section
   8), capture lost, window closed, handler replaced. A gesture left open stalls every project write for the rest of the session,
   so the failure is silent. Proposed: log a warning when a gesture has been open longer than a limit (say 30 s), and when it
   closes; never close it automatically.
5. **Escape (section 8).** Cancelling a drag restores the objects through the same change calls, so the cache and pending data end
   at the original values, and the gesture then closes with the usual `end_gesture`. The write that follows is the original
   values again, which is harmless. Better: the cancel discards the gesture's undo step and the writer sees no net change (10.1
   rule 2 puts both in the same lock hold, so this is possible).
6. **One gesture, one undo step (section 7).** The closed step for a gesture is moved to the long-term container by the writer at
   the same take as its data (10.5), so a dragged part is one undo, not sixty.
7. **A flush does not wait for held tables** (10.4): the thread that opened the gesture may be the one waiting.
8. **Exit with a gesture open.** The window closing during a drag: write what is in the cache (the position at that moment) rather
   than drop it. Reset the counter to 0, put the resume token, flush, stop. **A project closed or reloaded** resets the counter and
   drops the held tables with the project.
9. **A crash during a stall loses the held changes.** That is the intended trade: only the gesture in progress is lost, and the
   database holds the state from before it began. Say so in the user-facing notes if autosave is ever promised.
10. **The failure dialog (1.9) works the same:** the batch that failed holds the whole gesture.
11. **A stall for other jobs.** Anything else that makes many changes at once (loading a project, importing, "add a part", routing
    a bundle) uses the same `gesture()`. Do not add a second mechanism. If the catalog ever needs a stall (a bulk import of
    parts), give the writer a second counter for the catalog tables and the same rules; nothing needs it yet.

**How to check it (stand-in scripts):** open a gesture, change one row a thousand times from two threads, check that nothing is
written while it is open and that closing writes one transaction with one `UPDATE` of the last values; nested gestures; a gesture
closed from a different thread than the one that opened it; an exception inside a `gesture()` block; exit with a gesture open; a
catalog change during a stall still written; a flush while stalled returns without waiting.

**Open questions:**

* The 30 s warning limit of rule 4: a number, or only log on close?
* Rule 5: discard the gesture's undo step on Escape (needs the cancel to know the step), or let it write the original values?
* Does the 3.2 wish "hold project changes while a gesture is open so a download's signal cannot write half a drag" also mean that
  the catalog tables wait? Proposed no (rule 2): they are a different database and a download's row is not part of a drag.

### 10.9 Events while a modal dialog is open (checked 2026-12-19)

**Question (user):** does Qt still forward events from the main UI while a dialog is open, or from the dialog into the main UI?
The user did not believe so.

**Checked with stand-ins** (`D:\harness_designer_tmp\scripts\modal_event_routing_check.py` and `modal_release_check.py`; PySide6
6.12.0a1, Windows, a real application-modal `QDialog` with `exec()`; input sent as posted Windows messages, so it goes through
Qt's platform input path; **not tried with a real mouse, with a modeless or window-modal dialog, or on another platform**):

* A mouse press and key presses sent to the dialog's widget reached that widget (1 and 3) and **nothing else**: the main window's
  widget got none of them, and an application-wide event filter saw only the dialog's widget.
* A mouse press and key presses sent to the **main window** while the dialog was open were **discarded** (0 delivered, not even
  seen by the application-wide filter). The user's belief is correct for input.
* Shortcuts owned by the main window (`WindowShortcut` and `ApplicationShortcut`) did **not** fire while the dialog was open,
  whichever window the key went to.
* Events that are not input still ran: a posted event and a `QTimer` callback for the main window's objects ran inside the
  dialog's loop (the earlier `CallAfter` / `CallLater` stand-ins showed the same).
* **A button pressed on the main window, a dialog opened, the button released: the release was not delivered** (the main window's
  widget got the press and never the release, before or after the dialog closed). The release after the close may be an artefact
  of posting synthetic messages (no real mouse capture), so only "dropped while the dialog is up" is firm.

**What follows for this design:**

1. **A gesture can be left open by a dialog.** A drag handler opens its gesture on the press and closes it on the release (10.8
   rule 4). If an automatic dialog opens between them (the model dialogs of section 9.7 open from a `CallLater` while the user is
   dragging, which is a real case because the models finish on their own), the release is dropped, the handler never closes, and
   the stall (10.8) holds every project write until something closes it. This is the silent failure rule 4 warns about, and now
   it has a cause.
2. **Escape goes to the dialog**, not to the drag handler (section 8), so it cannot cancel the drag while the dialog is open.
3. **When it can happen (user, 2026-12-19).** A dialog cannot open under the user's hands during a drag: the drag handlers are asked
   first about every incoming mouse event. It happens only when a **model finishes in the middle of a drag, a rotation or a
   placement**. Today the dialog opens and the interrupted handler is left in limbo. Three cases:
   * **Placement** (the mouse button is not held; a press and release of the button sets the position, user): fine as it is. The handler waits, the dialog
     runs, and the placement carries on where it left off. Its gesture stays open meanwhile, so the writes stay held until the
     click, which is correct. *This corrects what I wrote earlier: an open gesture after the dialog closes does not mean the
     handler was orphaned, so the gesture counter cannot be used to detect it.*
   * **Drag and rotation** (the button is held and the release closes the gesture): needs managing, because the release is
     dropped (above) and the gesture would stay open.
   Two ways, from the user:
   * **A. End the drag or rotation when the dialog is about to open.** The delivery tells the active drag or rotation handler to
     finish before it opens the dialog, through `CallOnWorker` (the handler lives on the worker; no waiting). The handler finishes as
     a release would (the object stays where it is, the gesture closes, the writer gets one write) and then ignores the real
     release that never arrives, or arrives later (the same rule section 8 needs for Escape).
   * **B. Let the drag or rotation continue without the button held, and take the next press as the lock-in.** The user's
     memory: moves are not checked for a held button, so nothing needs to be done; the handler keeps following the mouse, and the
     next click saves and exits it.

   **What the code does (read 2026-12-19, not run; `Base3D` only, see the last bullet):**
   * **Moves are not checked for a held button: the user's memory is right.** `MouseHandlerBase.on_mouse_motion` offers every move
     to the armed handler first (`_dispatch_to_active_handler`), and `Base3D.handle_interaction` passes a move to the active drag
     handler (`self._active_handler(current_pos - last_pos, current_pos)`) or, for the rotation gizmo, to `update_inner_drag` when
     an inner drag is running. Neither looks at the buttons. `evt.buttons` is only read afterwards for bookkeeping (`_is_motion`,
     the drag pointer). So a drag or rotation whose release was dropped keeps following the mouse after the dialog closes.
   * **The press does not save and exit; the release of that click does.** A left press while a plain drag handler is armed falls
     to `return False` in `Base3D.handle_interaction` (not used, the handler stays armed), and the press goes on through the
     default left-down path. The handler is closed on the **left release**: `_active_handler.delete()` (finishes the drag and
     closes its gesture, `drag_handlers/editor_3d/generic.py` `delete`). The effect for the user is the same, a click ends it.
   * **Side effect 1: that click also changes the selection.** The release returns `had_motion`, which is `MouseHandlerBase._is_motion`.
     It is reset at every press and set only by a move **with a button held**, so after a button-less limbo drag it is `False`. A
     `False` lets the default click path run (`on_left_up`): a click on the selected object, or on open space, deselects it, and a
     click on another object selects that one. The user sees the object just placed become deselected.
   * **Side effect 2: a rotation can leak a gesture.** For the rotation gizmo a press during an inner drag runs `begin_inner_drag`
     again. If the press is on the inner band it calls `project.begin_gesture()` a second time (depth 2) and restarts the drag; the
     release then calls `end_inner_drag` once, which closes one level, so the depth stays at 1 and every project write stays held
     (10.8 rule 4). A press outside the band does not: the release ends the inner drag and closes the gesture. Needs a guard in
     `begin_inner_drag` (ignore the press when `is_inner_dragging`).
   * **Escape today** (`CANCEL`) calls `_active_handler.delete()`, which finishes the drag where it is; it does not restore the
     start. That is what section 8 changes.
   * **Not read:** the wire, bundle, wire marker, service loop, pegboard, schematic and `Splice` ring handlers, which override
     `handle_interaction`; and whether Qt keeps delivering moves to the canvas after the dialog closes (the canvas called
     `grabMouse` on the press, and a real mouse was not tried). Each needs the same three questions asked: does a move check the
     button, what does a press do, what does the release do.

   **The design (user, 2026-12-19, fourth version; replaces the earlier ones):** a handler that is running consumes every button
   event, finishes by cleaning up after itself, and a button other than the left cancels it.

   **The return value and who cleans up (user).**
   * **A handler that finishes because of the mouse event** (the left release that commits, a cancel, a button that ends it)
     **does its own cleanup**: it closes its gesture, removes itself, **sets the canvas's active handler to `None`**
     (`canvas.active_handler_obj`; the handler already holds the canvas), and **returns `True`**. `True` blocks the rest of the
     callback, so the finishing event never turns into another operation such as a selection. The mouse handler does nothing more
     with it.
   * **`False` is a backup, not the way the state changes.** It is returned only when the canvas's active handler turns out not to
     be active any more (it finished earlier, or never really started, and the pointer was left behind). The callback then clears
     the pointer (sets `canvas.active_handler_obj` to `None`) and goes on with the rest of its code for that event, as for any
     event.
   * **What exists:** `_dispatch_to_active_handler` already has this backup. After every call it checks `target.is_handler_active`
     and clears `canvas.active_handler_obj` when the handler is gone (its comment records a real bug where a dead target swallowed
     every later click). Today it is also the *main* way the pointer is cleared (the handlers do not clear it), and the finishing
     release returns `had_motion`, which is often `False`, so the rest of the callback runs. Both change: the handlers clear the
     pointer themselves and return `True`, and the dispatcher's check stays as the safety net.
   * **Why `_is_motion` and `has_moved` no longer decide the return value.** A running handler consumes everything, whether or not
     a button is held or anything has moved; it is only "stale" when it is really gone.

   **The cancel rule (user, 2026-12-19).** The left release cancels **if and only if** another mouse button, or **Escape** on the
   keyboard, was pressed while the left button was held. The handler keeps a **cancel flag**: pressing another button or Escape
   while the left is held sets it (and does nothing else: no cancel yet); the left release reads it. Flag set: the release
   **cancels**. Flag not set: the release **commits**. The flag is cleared when a gesture starts. A plain release never cancels.

   | Event while a drag or rotation handler is running | What it does |
   |---|---|
   | **Any button down** (left, middle, right, aux 1, aux 2) | Consumes it, does nothing, returns `True`. A button other than the left, pressed while the left is held, **sets the cancel flag**. |
   | **Escape** (keyboard), the left held | **Sets the cancel flag**; nothing else happens until the left release. |
   | **Left up**, cancel flag not set | Commits, closes its gesture, clears the canvas pointer, returns `True`. |
   | **Left up**, cancel flag set | **Cancels** (reverts the gesture's changes, below), closes, clears the pointer, returns `True`. |
   | **Another button up, the left still held** | Nothing, returns `True`. The cancel waits for the left release. |
   | **Another button up, or Escape, with the left not held** (its release was lost: the dialog case) | There will be no left release to wait for, so this is the one place a cancel happens without one: the handler **undoes the gesture and exits** at once, clears the pointer, returns `True` (user, 2026-12-19). |
   | **The pointer is stale** (canvas says armed, the handler is gone) | Returns `False`; the dispatcher clears the pointer and the callback continues with its own code. |

   **A consequence that needs a decision: click-to-deselect.** Today a press on the **selected** object arms the drag handler, and if
   nothing moves, the release removes the handler and returns `False` so that the click toggles the selection (a click on the
   selected object deselects it). Under this design the release of an armed handler is consumed, so that fall-through no longer
   happens and a plain click on a selected object would do nothing. Two ways:
   * **A. Arm on the first move, not on the press.** The press is remembered (position, object); the first move **with the button
     held** creates the handler and opens its gesture, with the press position as the drag's start. A click never creates a handler,
     so the release goes through the normal click path (toggle selection) as for any other click, and there is no off state, no
     gesture opened and closed for a click, and no stale pointer from a click. It also means a dialog opening between a press and the
     first move interrupts nothing. Cost: every drag owner (`Base3D`, the wire, bundle, marker, service loop, pegboard and
     schematic classes) arms from a move instead of a press, and a handler gets its first `delta` from the press position.
   * **B. Keep arming on the press, and let the handler do the toggle itself** on a release with no motion: it calls the same
     selection code the mouse handler runs for a click (including `_blocks_deselection` and the object events a listener can
     veto), then returns `True`. Cost: that selection code (about a hundred lines in `on_left_up`) has to become a method both
     use, and it runs from the main thread inside `handle_interaction`, while it was written for the worker.
   **Recommendation: A.** It removes the off state instead of managing it.

   **The rotation gizmo has an idle state that must keep returning `False`.** `RotationRings` armed but not dragging (the rings
   shown, no inner drag) deliberately leaves events it did nothing with unused so that the camera controls, a click off the rings
   and a left drag on open space still work (`_handle_rotation_interaction`: "only events that did something to the gizmo are
   used"). The rule above applies to a **running** gesture (a drag, or `is_inner_dragging`), not to the idle gizmo. If you want the
   gizmo to consume more, say so; the camera would then be blocked while it is up.

   * **Escape is the keyboard side of the same flag.** It does not reach the mouse handler: the key handler sends a `CANCEL`
     interaction to the armed handler, which today deletes it at once (`Base3D.handle_interaction`). Under this rule `CANCEL` sets the
     flag while the left is held and waits for the release; with the left not held it undoes and exits at once. Section 8 (Escape
     cancels a drag) is changed to match.
   * **Where the left button state comes from (user, 2026-12-19).**
     * **Mouse events** carry the state themselves (`evt.buttons` of the copied record), so a handler checks the event.
     * **Escape cannot.** Qt does not pass the mouse button state with a keyboard event (nor the keyboard state with a mouse event;
       the user considers both a Qt shortcoming). When Escape is pressed and a gesture handler is running, the handler asks the
       main thread for the state through a helper (below), which reads `QGuiApplication.mouseButtons()` there.
     * **Read it on the main thread, through a helper (user, 2026-12-19; this replaces my earlier note that a thread could call
       `QGuiApplication.mouseButtons()` or pass it to `CallAfter` directly).** Qt state and events are not touched from another
       thread. It is not known whether a query reaches the operating system at the time it is made or reads data already loaded
       into the object, and a wrong guess is a memory access violation, not an exception. So a **helper function** is written,
       runs on the main thread (passed to `CallAfter`, which blocks the worker and returns what the helper returns, and runs inline
       when already on the main thread), collects what is needed there, and **returns plain data**: new Python values (ints, bools, tuples) built from what it read. It is not a copy of the
       Qt object, and the Qt object itself is never returned, so nothing has to be used from another thread at all. (Python never
       copies an argument or a return value: every object, mutable or not, is passed as a reference, so passing a Qt object
       from one thread to another passes the same object and adds a reference to it. That is why the holes below matter.) This is the rule `event_records.py` already states for events ("Immutable copies of Qt events, made on the main
       thread so another thread can read them"; its `mouse_event_from_qt` reads the event's methods on the main thread and returns
       a `NamedTuple`).
       * **Proposed:** `mouse_buttons_now() -> int` next to `mouse_event_from_qt` in `event_records.py` (main thread only, said in its
         docstring). It reads `QGuiApplication.mouseButtons()` and returns the bitwise or of the existing `BTN_*` flags (the
         conversion `_qt_buttons_flag` in `mouse_handler_base.py` already does for an event; the helper can share it, or the
         helper returns the same `MouseEvent`-style tuple if a record is preferred). The caller does
         `CallAfter(event_records.mouse_buttons_now)` and tests `BTN_LEFT`.
       * **What a Qt object may and may not do off the main thread (user, 2026-12-19).** A thread **can** hold a Qt object that
         `CallAfter` returned (store it, pass it on, compare it with `is`), but may **not use it at all**, and releasing it is a use (below): no method call, no
         attribute, no signal, no `==` on a value that reads the object. Anything that has to be read or changed goes back through
         `CallAfter`. Where a plain copy is enough (a button state, a position), return the copy and keep the Qt object out of it.
         Crossing a thread boundary drops nothing: Qt does not check thread boundaries at all (user), neither in its own counting
         nor by raising an exception, which is exactly why a wrong use shows up as a memory access violation and not as an error.
         **Deleting a Qt object is using it** (user), so by the same rule only the main thread may delete one, and Python counts
         its own references without looking at threads, so whichever thread drops the last reference runs the delete.

         **Two cases (user, 2026-12-19):**
         1. **A one-time read:** the helper runs on the main thread, pulls the data, and returns **only the data**. The whole
            interaction with the Qt object happens on the main thread.
         2. **The object has to be kept for later:** it is collected on the main thread and **stored by a function that runs on the
            main thread** (an attribute set inside the `CallAfter`'d function). Later it is used, and replaced or deleted, only by
            functions run on the main thread. A thread may carry the *holder* (the `Test` object below), not the Qt object.

         ```python
         # BAD, called from a worker thread: the second assignment drops the first QPixmap here, on this thread.
         # (A QPixmap is the example because Python owns the new pixmap that grab() creates, and a QPixmap is GUI-thread only.)
         def grab(canvas):
             return canvas.grab()

         snapshot = CallAfter(grab, canvas)      # on the controlling worker this blocks and returns the pixmap
         snapshot = CallAfter(grab, canvas)      # the first pixmap is deleted HERE, off the main thread

         # GOOD: the pixmap is stored, replaced and deleted only inside functions that run on the main thread
         class Snapshot:
             def __init__(self, canvas):
                 self._canvas = canvas           # lives as long as the application, so no thread holds its last reference
                 self._pixmap = None             # touched only on the main thread

             def take(self):
                 # main thread: the old pixmap (if any) is released here when the new one replaces it
                 self._pixmap = self._canvas.grab()

             def width(self):
                 # main thread: returns plain data, not the pixmap
                 if self._pixmap is None:
                     return 0

                 return self._pixmap.width()

             def close(self):
                 # main thread: releases the pixmap now, so that dropping the Snapshot later releases nothing
                 self._pixmap = None

         snapshot = Snapshot(canvas)
         CallAfter(snapshot.take)                # from any thread
         CallAfter(snapshot.take)
         width = CallAfter(snapshot.width)       # a plain int on the worker; None from any other thread (it does not wait)
         CallAfter(snapshot.close)               # before the last reference to `snapshot` goes
         ```

         **Notes on the first version (the idea and both examples were right; these are conditions and placeholders, not errors):**
         * `getmouse()` was a placeholder; it is not a Qt call, and a mouse is not an object to hold (the button state is a flag value, which the helper
           above returns as plain data). A pixmap shows the problem: Python owns it and it is GUI-thread only.
         * `CallAfter` returns the result **only when called on the controlling worker**. From any other thread it queues and returns
           `None`, so the bad example does what it was written to show when the thread is the controlling worker (the case that matters here); the warning in the
           `CallAfter` notes above applies.
         * `Test.do(self, mainframe)` took `mainframe` as a parameter although `self.mainframe` has it; cosmetic.
         * **The one real gap (an addition, not a mistake):** the holder's own deletion. When the last reference to the `Test` or `Snapshot` goes on a thread, its attribute (the
           stored object) is released there. The holder needs a `close()` run on the main thread before it is dropped, as above.
         * Nothing needs a lock: every read and write of `_pixmap` is on the main thread.
         * A thread must never write `snapshot._pixmap`, read it into a local, or pass it as an argument (the two holes below).

         **Two holes in the good pattern, to avoid (my addition; reasoned, not run).** Both are the same mistake as the bad
         example, a reference to the Qt object living on the thread:
         * **Copying the stored object into a local on a thread** (`mouse = test.stored_mouse`). If the main thread replaces
           `test.stored_mouse` meanwhile, the thread's local is the last reference and it is dropped, and the object deleted, on the
           thread. A thread must not read the attribute. It passes the holder: `CallAfter(test.use)`, with `use` reading
           `self.stored_mouse` on the main thread.
         * **Passing the stored object as an argument from a thread** (`CallAfter(func, test.stored_mouse)`). The argument is
           evaluated on the thread and lives in the call's argument tuple there until `CallAfter` returns, so it can be the last
           reference for the same reason. Pass the holder, or an id the main thread looks up. (Passing `mainframe`, as `run` does,
           is safe: it lives as long as the application, so no thread can hold its last reference.)

         Implicitly shared value types such as `QPoint`, `QString` or `QImage` count their copies atomically, so copying and
         releasing those is fine; a `QPixmap` or any widget is not.
       * `None` from `CallAfter` (any thread other than the main thread and the controlling worker) means "unknown": do not cancel
         on it. The key and mouse handlers run on the worker or the main thread, so this should not happen.
       * **The same rule covers the mouse events:** the handler reads `evt.buttons` from the copied record, which was made on the main
         thread, never from a Qt event.
       * **What I tested** (`D:\harness_designer_tmp\scripts\mouse_state_thread_check.py`) called `QGuiApplication.mouseButtons()`
         **directly from a plain thread** and it returned the right value (`LeftButton` while held, `NoButton` after the dialog
         swallowed the release). That shows what the value is after a dropped release; it is **not** a reason to read it from a
         thread, and the design does not. The check of the value on the main thread (`modal_button_state_check.py`) is the one that
         applies.
     * **Not checked:** that the canvas still receives the Escape key after the dialog closes (focus returns to whichever widget
       had it; the key handler only sees the key if the canvas does), and a real mouse.
   * **Why a cancel and not a commit in the dialog case.** After the dialog the user may click left (the press is consumed and the
     release commits, "locking in" the position, which is B above) or press another button, which means they do not want it.
   * **Detecting "the left is not held" (checked, `D:\harness_designer_tmp\scripts\modal_button_state_check.py`).** Left pressed on
     the main window, a dialog opened, left released while it was up (dropped), dialog closed, then the right button pressed and
     released. Result: `QGuiApplication.mouseButtons()` reported `NoButton` right after the dropped release and after the dialog
     closed (Qt updates its global state before the modal block drops the event), and the right press and release events
     reported only `RightButton` in their own `buttons()` (the copied record already carries it: `evt.buttons`). Either can be used;
     the event's own state is the cheaper and does not need a Qt call from the worker. Caveats: posted Windows messages with key
     flags I wrote, Windows only, no real mouse. **This also explains the earlier result** (a left release posted after the close
     was never delivered): Qt already believed the left button was up, so a second left release is discarded.
   * **Cancel = revert (section 7, section 8).** The gesture's changes are in the short-term undo container (7); cancelling applies
     their inverse to the cache, removes them from the pending containers so the writer sees no net change (10.8 rule 5), discards
     the gesture's undo step, then calls `end_gesture` for the handler's own level. The handler also restores the view objects it
     moved (position, angle, scene refresh) and ends the move arrows, the collision session of a service loop, and so on. Escape
     (section 8) is the same entry point. It needs a `cancel()` on the drag and rotation handlers **separate from `delete()`**:
     `Generic.delete()` runs a final pegboard length reconcile that a cancel must not run. Until undo is built the handler restores
     from the start values it keeps (section 8's approach); the mouse-button cancel and Escape then share it.
   * **Right button and the rotation gizmo.** A right press arms the gizmo only when nothing is armed (`Base3D.handle_interaction`
     arms it with `_active_handler is None`), so with a left drag running the right press is the cancel. During a left inner
     rotation drag the same rule applies. A gizmo that is armed but not dragging is a different state and keeps its present
     meaning (right click toggles it off, left on a ring picks an axis).
   * **Placement is not touched** (its own handler consumes plain moves and finishes on press and release; user).
   * **Order of work in the mouse handler.** Every `on_*_down` and `on_*_up` offers the event to an armed handler first. Today
     `on_left_down`, `on_middle_down` and `on_right_down` reset `_is_motion` and pick before the dispatch. A running handler
     consumes everything, so the reset does not decide anything for it; moving the offer first avoids a wasted pick, and the aux
     and middle buttons need the same consumption as the left and right (all five).
   * **Withdrawn:** my notes that the closing release returns `True` through `_is_motion`, that a flag is set when an extra press
     is consumed, that "active" means "has taken a move" (third version), and that an interrupted click with no motion "toggles
     the selection and should be accepted".
   * **Every handler owner needs the same change** (the `handle_interaction` of the wire, bundle, wire marker, service loop,
     pegboard, schematic and splice classes listed by `dep_trace --name handle_interaction`); only `Base3D` was read.

   **Recommendation: B with this design**, because it is mostly what the code already does and needs no new entry point on every
   canvas (A needs `end_active_drag()` on each). The cost is that the user has to notice that the object is still following the
   mouse, and that the gesture, and with it the write stall, stays open until a button is pressed and released; the warning of
   10.8 rule 4 covers a user who walks away. A is the fallback if a handler is found where a move with no button held does harm.
4. A canvas in a dialog is handled on the main thread (10.8); the dialog's own mouse presses and releases arrive together, so a
   gesture opened inside the dialog closes inside it.
5. Needs a check in the real application (a drag with a model finishing underneath it) once the downloader is rewritten.

**Open question:** A (arm a drag on the first move, so a click never has a handler) or B (arm on the press and let the handler do the click's selection toggle)? Should the idle rotation gizmo keep returning `False` for events it did nothing with? And does the canvas get the Escape key back after a dialog closes?


---

### 10.10 Three caches and the message to the writer (user, 2026-12-19)

**Decided (user):** there are two caches, and the undo cache next to them.

1. **The data cache** holds the data the application reads (`TableData._rows` today).
2. **The write cache** holds the data that has changed and is waiting to be written.
3. **The undo cache** holds a copy of the original data of what changed (the short-term undo container of 7.1).

**What happens when something changes (one lock hold, 10.1 rule 2):**

1. The data cache is changed.
2. The changed data is put in the write cache.
3. The original data is put in the undo cache.
4. A message is sent to the write thread: **the table instance itself is passed through the queue** (10.2).

**What the write thread does:** it takes the table instance off the queue and calls a function **in the table instance** that
collects the SQL statements the table builds **from the data in the write cache**; the write cache is emptied by that call. The
write thread runs the statements (10.3, 10.4). It does not read the data cache.

**What this means (found by reading the code today, 2026-12-19; nothing here is built):**

* **The write cache has to hold the data, not only ids.** Today `TableData._updates` holds the changed columns and their new
  values (a copy, as wanted), but `_inserts` and `_deletes` hold only row ids, and `insert_statement` builds the `INSERT` by
  reading the live rows out of the data cache. With the rule above, an insert puts a copy of the whole row in the write
  cache, and a later change of that row (before the write) is folded into that copy. A delete needs only the id in the write
  cache; the old row goes in the undo cache. A delete of a row that is still a pending insert cancels both, as today.
* **The statements are built by the table instance, not by `TableData`.** Today `delete_statement`, `insert_statement`,
  `update_statements` and `take_pending` are methods of `TableData`, and `PJTTables._flush_gesture` calls them on the cache of
  each table. The write thread is to call one method on the table (name not chosen; it takes the write cache under the lock,
  empties it, and returns the statements built from what it took, outside the lock).
* **The writer needs no lock on the data cache.** It only touches the write cache, under `BUFFER_LOCK`, to take it. That is
  separate from the question of 10.1 rule 4 (a reader of the data cache seeing half a changed row), which stays open: whichever
  of the three ways is chosen applies to the data cache only.
* **The undo cache is filled in the same hold,** so the write cache and the undo cache always agree about what changed; within a
  step the first original value of a cell wins (7.2). It is only needed for project tables (7.1 item 4).
* **Catalog tables** get the same shape when they get a write cache (3.6): the data cache is the row cache, the write cache is
  the pending overlay.
* **Memory:** a drag changes the same cells again and again. The write cache keeps one value per cell (the last) and the undo
  cache one (the first), so neither grows with the number of mouse moves.

**Open:** whether the undo cache is one structure per table (like the write cache) or one list for the whole project in the
order the changes were made (7.2 wants an ordered list per step, so that undo can run it backwards: a delete of a housing and
the clearing of the references to it have to be undone in the opposite order).

### 10.11 Data the render reads is written on the main thread only (user, 2026-12-19)

**Decided (user).** Any change to data in the cache that the render pipeline reads (positions, angles, and the other columns the
scene draws from) is made **from the main thread only**. The render also runs on the main thread, so a change can never land in
the middle of a frame, and **the render takes no lock at all**.

**Why a lock cannot do this job (user's example).** A render walks many objects and, for each, the rows of several tables. If it
took a lock per object per table, the lock would be let go between objects. A drag that pushes its batch in between would then
change the terminals after the housing was drawn: the housing is drawn at the old position and the terminals at the new one in
the same frame. Only a rule that nothing changes during the whole frame prevents it, and a thread that is also the thread that
draws gives that for free.

**The drag, as it works under this rule.**

1. A mouse event is copied and passed to the controlling worker at once; the active drag handler gets it there.
2. At the start of the gesture the handler copies what it needs with one bulk read (`read_many` / `get_many`, off the main thread,
   short lock hold). From then on it works on its own copy: nothing the render reads is touched.
3. Each step the worker computes the new values from its copy.
4. One waited `CallAfter` per step **applies** them on the main thread: the pool arrays and `Point` objects, their callbacks, the
   cache (`change_many`), and the repaint. The housing, its terminals and the clone points all change in that one apply, so a frame
   shows all of them before or all of them after.
5. The callbacks that fire during the apply must not write the same rows again (`PJTPoint3D._update_point` skips its own write for
   rows the gesture owns).

**What the rule leaves to the lock.** The render needs none, but a thread other than the main thread that **reads** the same tables
(the circuit dock's worker, the wire table's query, a snapshot for a refresh) can still meet a main-thread change in the middle of a
row. Those readers copy what they need in one short hold of the table's lock (`read_many`, `select_in`, a snapshot of several
tables taken in a fixed order, 10.1), and the main thread takes the same lock for the length of its push. The main thread's own reads
(the render) skip the lock, because the only writer of this data is that same thread.

**What it requires of the code (found by reading; none of it built):**

* **Every writer of render data off the main thread has to hand its change to the main thread.** These are known: the download
  threads (section 9 has them update the model row's `uuid`, `aabb`, `obb`, `vertex_count`, `file_type_id` directly; the render
  reads those), the circuit worker's `propagate` / `merge_from`, wire routing computed on the worker, undo and redo, and a project
  load. Each computes off the main thread if it wants to and applies in one `CallAfter` / main-thread call. Section 9's "download
  threads change the row instance and the cache" has to be read as "the main thread applies the row update".
* **Columns that are not render data** (names, notes, the pending-write containers, the undo cache) can still be changed from any
  thread under the table's lock. The write thread only touches the write cache, never the data cache, so it is not affected.
* **A list of the render columns per table is needed** (positions, angles, scale, visibility, colour, the model and part references
  the draw uses, ...). Until it exists the safe default is to treat every column of a table the scene reads as render data.
* **A guard to catch a mistake:** `TableData.change` / `change_many` / `insert` / `delete` would check the main-thread ident
  (`thread_ident`, 10.1 / appendix A.6) for those columns and log an error with the caller's thread name when it is not the main
  thread. Cheap (one integer compare), and a missed writer then shows up in the log instead of as a torn frame.
* **Keyboard actions:** undo and redo do nothing while a gesture is open (a drag in progress); they are main-thread actions.

**Open:** the list of render columns per table; whether the guard raises or only logs; how the circuit worker's results are applied
(one `CallAfter` per propagate, or per row batch).

**The other way (user, 2026-12-19): the render takes every table's lock once, at the start of the frame, with reentrant locks.**
It keeps a frame whole too: a writer cannot get in between the housing and its terminals, because the render already holds all the
locks, and the render's own reads inside the frame re-take locks it already owns. Measured (real `TableData`, per-table `RLock`s,
34 tables, 3.14t; `D:\harness_designer_tmp\scripts\render_holds_all.py`, `reentrant_cost.py`): taking and letting go of all 34 locks
**6.5 us a frame**; a nested take by the thread that owns the lock **140 ns** (a first take 149 ns: the cost is Python's `with`, not the
lock), and a plain read by id takes no lock at all today, so most render reads cost nothing extra. **The price is the writer's**: a
drag pushing 200 rows 60 times a second waits for the render to finish the frame it is in; with the render holding the locks for
2 / 4 / 8 / 14 ms of each 16.7 ms frame the push waited on average 0.14 / 0.48 / 1.7 / 5.4 ms and at worst 2 / 4 / 8 / 14 ms (the rest of
the frame in progress); with the render flat out the push waited a whole frame (16.7 ms) but still got in every time (176 of 180
pushes, none starved). A push made on the main thread (the apply step above) never waits, because it cannot overlap a frame.
**What it needs to be correct:** (1) the lock has to cover everything the render reads, not only the cache dicts: the pool arrays and
the `Point` objects are written by the same cascade, so a writer holds the locks of the tables it touches across the whole apply
(arrays and cache), not one `change_many` at a time; (2) every thread takes locks in one fixed order (table name), the render all of
them, a writer the tables it touches; (3) no lock is held across a `CallAfter` or any wait (a worker holding a table lock while it
waits for the main thread, which is waiting at the start of a frame for that lock, never ends); (4) the render lets go of the locks when
it has finished reading, before the buffer swap, so a writer is not held up by the wait for the display; (5) a writer that forgets the
locks gives a torn frame and nothing says so, where the main-thread rule can be checked by thread ident. Either way works. With the
locks, the download threads, the circuit worker and undo can keep writing from their own threads; with the main-thread rule they hand
their change over and never wait.

**Refinement (user, 2026-12-19): every update to the data cache is made on the main thread, not only the render columns.** Splitting
the columns into "render" and "other" would leave the other columns written from several threads, and those writers would still need a
lock. With every data-cache write on the main thread there is one writer thread, so **no lock between writers**, and **no list of
render columns** (the open item above goes away: the guard checks every change, insert and delete of the data cache). A thread that
wants to change a row (a download finishing, the circuit worker, undo, a name typed in an editor from a worker) posts the change to the
main thread (`apply_on_main`, 10.11 above).

**The locks that are left, and why (found by reading; none built):**

1. **A reader on another thread against the main thread's write.** The circuit dock's worker, the wire table's query and a snapshot
   for a refresh read rows while the main thread may be changing one. They copy what they need under the table's lock
   (`read_many`, `select_in`); the main thread takes the same lock only for the length of its write (about 0.4 ms for 200 rows,
   uncontended it costs 140 ns). **The render takes none**: it is the same thread as the writer.
2. **The write cache between the main thread (adds to it) and the write thread (takes it).** One short hold to copy and empty the
   container (`take_pending`, 0.24 ms for 200 changes with the statements built inside it; far less when the statements are built
   after the lock is let go, 10.10). The data cache is not involved, since the write thread never reads it.
3. **The undo cache** is filled by the main thread only (it is written in the same step as the cache), so it needs no lock of its own;
   the write thread's move of closed steps (10.4) is covered by item 2's lock.

**What a fully lock-free read would take:** every reader on the main thread too, or off-main readers asking the main thread for a copy
(`CallAfter`), which is a wait per read. Not worth it; item 1 is a short hold on a lock that has almost no contention.

**What it costs:** all writes run on the main thread, so a very large one (project load, an undo of many rows, a bulk import) has to be
cut into chunks or it stalls the UI; a thread that writes with `CallLater` and reads the row straight back may not see its change yet
(it waits with `CallAfter`, or keeps its own copy). Small writes (200 rows, 0.4 ms) are cheap.

**The write cache has one producer (user, 2026-12-19).** With every data-cache write on the main thread, the main thread is the only
thread that adds to a table's pending containers (`_inserts`, `_updates`, `_deletes`) and to the undo cache, and the write thread is
the only consumer. That removes lock 2 above if the hand-off is a **detach, not a take**:

* At the end of a change step (or `end_gesture`'s outermost close) the **main thread** swaps the table's pending containers for empty
  ones (it is the only writer, so the swap needs no lock) and puts the detached containers on the write queue together with the table
  instance. It copies the column values of the inserted rows into the detached data at that moment, because the statement builder
  reads them and the write thread must not read the data cache (lock 1 would come back).
* The write thread calls the table's statement builder on the **detached data it was handed**, builds the SQL, runs it, and the data is
  its own to drop or keep for a retry (failure dialog, 1.9). It never touches anything the main thread still changes.
* The queue is then the only thing the two threads share, and the queue already is thread safe. The undo cache moves the same way.
* A stall during a gesture (10.3) is the main thread simply not detaching until the gesture closes; nothing waits on a lock.
* `PJTTables._flush_gesture` (SQL on the closing thread under `BUFFER_LOCK`) goes away; the outermost `end_gesture` is a main-thread
  call that detaches and enqueues. `BUFFER_LOCK` is then not needed for writers at all.

**Left:** locks for off-main readers of the data cache (lock 1). Not measured: the cost of the copy of inserted rows at detach time
(small for a drag, since a drag inserts none). The existing `take_pending` (built to be called by the write thread under the lock)
would be split into "detach" (main thread) and "build statements" (write thread).

**Undo and redo are in their own file (user, 2026-12-19): `UNDO_REDO_DESIGN.md`.** The undo entry layout (a list with a slot per table
in a fixed order and a marker per row), rebuilding scene objects after an undo of a delete, building them on another thread and
deleting objects and rows as part of an undo moved there. It is added after this cache design is settled. What stays here: the
main-thread rule, the single-producer write cache and the detach hand-off above.

### 10.12 Write cache format and statement builder: measured (user, 2026-12-20)

**The format (user).** The write cache for updates is `dict[row_id, dict[column, value]]`, the same shape as the read cache; the main
thread adds the row as an empty dict when it is not there, then sets each changed column, so only the newest value of a column is kept
and several columns of one row sit together. The statement builder pools the rows that changed the same set of columns and writes each
pool as one batch (`executemany`). This is what `TableData._updates` and `update_statements()` already do (the pool key is
`tuple(sorted(columns))`).

**Measured** (`D:\harness_designer_tmp\scripts\write_cache_bench.py`, 3.14t, SQLite 3.50.4 WAL, a 10,000-row table with 20 columns and
2 secondary indexes standing in for a project table, 200 rows per update; single runs, medians; MySQL not measured):

* **Recording on the main thread** (200 rows x x, y, z, per frame): 0.064 ms with a lock per change, **0.031 ms with one lock per
  batch**, 0.090 ms with `setdefault().update`. Set the keys directly after a `get`. The cache stays at 200 rows however many frames
  change them; an append-only log reached 36,000 entries in 60 frames.
* **Building the statements** (write thread, no lock held): 0.09 ms unsorted, **0.17 ms sorted** for 200 rows. Without the sort,
  the random mix gave 135 pools instead of 95.
* **Running them in SQLite**, one transaction with the commit: 200 rows x x, y, z **0.375 ms** pooled; the same rows as full-row
  updates (all 20 columns) **1.43 ms (3.8x)**, and building full rows costs 2.3x more and reads the data cache; one `execute` per row
  1.07 ms (2.8x); `UPDATE ... FROM (VALUES)` 0.40 ms (no gain over `executemany`). Three pools (a realistic mix) 0.385 ms. The worst case,
  every row with its own random 1-4 columns (95 pools), **0.84 ms**; padding those rows to the union of their columns into one statement
  0.69 ms, which needs the read cache for the unchanged values and saves almost nothing. `synchronous=FULL` did not change the commit
  here (0.378 ms, fast disk).
* The statement text is cached by `sqlite3` (128 entries), so the 95-pool figure is without the first-compile cost; the 20-column table
  is a stand-in, so a real table with more columns and indexes makes full-row updates worse, not better.

**Result:** partial updates pooled by column set, no padding, no full rows. The write thread never reads the read cache. Inserts need
their values in the write cache (a copy of the row, `dict[row_id, dict]`), with a later change to a pending insert merged into that
copy and a delete of a pending insert dropping it. To measure if a MySQL server is available: its `executemany` for `UPDATE` sends one
statement per row, so the batching gain there may be smaller and a multi-row form (`INSERT ... ON DUPLICATE KEY UPDATE`) may be needed.

**Decided and built in `TableData` (user, 2026-12-20; replaces the separate insert copy suggested above).** One write cache for inserts
and updates: `dict[row_id, dict[column, value]]`; an insert hands over the whole row and its id goes in an insert flag set, so a change
made before the insert is written lands in the row that is written (the write side never reads the read cache); a separate delete set
of ids. A delete takes the row out of the read cache and out of the write cache; a row that was never written is dropped without a
delete, any other has its id queued. Two locks, one for the read cache and one for the write cache, taken one after the other and never
together; the write side takes the write cache out under its lock (a swap, so no copy) and builds the statements afterwards. A third lock,
one change at a time per table (`_change_lock`), keeps the two steps of one change together while more than one thread can still change a
table (a forced interleaving leaves the caches disagreeing without it); it goes away when all changes run on the main thread. Not built
yet: running every change on the main thread (`apply_on_main`, the guard), the write thread and its queue, cache-first table methods
outside a gesture. Checked in `D:\harness_designer_tmp\scripts\write_cache_check.py` (25 checks; four writer threads and a taker
replayed into SQLite equal the read cache); not run in the app. Details in `database/project_db/MAP.md`, `table_data.py`.

**Built: every cache change runs on the main thread (user, 2026-12-20).** `harness_designer/main_call.py`: `apply_on_main` and the
decorator `on_main`. On the main thread a plain call; from any other thread the caller waits for the main thread, gets the result back,
and gets an error raised again with its own type. `CallAfter` could not be used as it is: only the controlling worker waits for it, any
other thread gets `None`, and an error on the main thread is only logged. `TableData`'s nine change methods are routed; in `pjt_bases.py`
the "is a gesture open, then record" step of `insert`, `delete`, `update` and `batch_update` is one method that runs on the main thread
(a worker that waited for the main thread while holding `BUFFER_LOCK` deadlocks the main thread: checked). Measured: +0.3 us per change on
the main thread (2.0 to 2.3 us); a waited trip from another thread 40 us on a queue stand-in (Qt's trip will be different).
`StopWorker` calls `main_call.close()` first, so a thread still waiting at exit runs its call itself. **Risks to watch when it first runs
in the app:** (1) project load builds objects on loader threads, and any row a constructor writes there is now a waited trip to the main
thread, which may slow a load; (2) `_flush_gesture` holds `BUFFER_LOCK` over its SQL on the closing thread, and a change from another
thread makes the main thread wait for that lock until the flush ends (goes away with the write thread: detach on the main thread, SQL on
the write thread); (3) any thread that holds a lock the main thread needs while it changes a table can hang the app: a wait of ten
seconds is logged with the thread and the stack the main thread is at. Checked in `D:\harness_designer_tmp\scripts\main_call_check.py`
(19 checks); not run in the app.

## Appendix A. Qt objects across threads: the proxy kept on file, and what testing it showed

Added 2026-12-19. Related: section 10.9 (what a Qt object may and may not do off the main thread).

### A.1 What is on file

`harness_designer/qt_proxy.py` is a complete, tested-from-source proxy for Qt objects (`QtProxy`). **Nothing imports it.** The user's decision was to finish it and keep it for the day a thread boundary causes trouble, not to use it now. The module docstring and `harness_designer/MAP.md` say the same. It follows the rule of 10.9 by checking it (user, 2026-12-19: do not handle threads, test for the main thread and raise): the Qt object is only used by the main thread, and every use from another thread raises `NotMainThreadError` (a `QtProxyException`, a plain `Exception`, not a `RuntimeError`; the base ends in "Exception", the raised class in "Error", both in the module). A first version handed every call from another thread to the main thread (`task_threads.run_on_main`) and waited; it was tested (67 checks) and removed, so `task_threads.post_to_main` is now unused by the proxy.

It is ONE class (the user's design) that holds the Qt object; its metaclass makes `QtProxy(qt_object)` return the one proxy that already holds that object (a plain dict under a re-entrant lock, `id(qt_object)` -> a `weakref.ref` subclass whose only addition is that id, so its callback can delete the entry when the last reference to the proxy goes). `==`, `hash` and `is` are the proxy's own identity. There are no module level functions: the helpers (`wrap`, `unwrap`) are methods of `QtProxy` called through `self` (on the metaclass they were invisible to instances and 60 ns slower per call); no Qt class has an attribute of those names (685 scanned). Each dunder checks `threading.get_ident() != MAIN_THREAD_ID` first and raises. `__getattr__` gets the attribute and wraps it by what it is: a function becomes a small wrapper (`_Method`: holds the proxy and the name, unwraps proxies in the arguments, wraps the result by its type), a property or plain attribute is wrapped by its type, a signal is a proxy of the signal instance. `__setattr__` unwraps the value. Also `len`/`[]`/`in`/iteration, `isinstance` through `__class__`, lists/tuples/dicts always copied with their Qt objects wrapped, value types (`QPoint`, `QSize`, `QRect`, `QColor`, `QByteArray`, `QImage`, `QBrush`, ...) returned as they are.

**Freeing a proxy never destroys the Qt object** (user, 2026-12-19: wrapping the children of a widget for one operation must not delete them when the local scope ends; Qt may still use them). A version with an owning proxy that called `deleteLater` was built, passed its checks (200 of 200 destroyed on the main thread even with workers collecting) and was removed for that reason. **Deliberate deletion is `proxy.deleteLater()` (user, 2026-12-19), the proxy's own method, from any thread, with no thread check (Qt documents `deleteLater` as thread safe).** It looks up the Qt object's `deleteLater` (no such attribute, e.g. on a signal proxy: ignored, returns, proxy untouched), calls it, and then sets the proxy's `__raw__` to `None`: the proxy has let go of the object and `bool(proxy)` is `False` (`__bool__` is `raw is not None and shiboken6.isValid(raw)`: also `False` after Qt deleted the object, with no thread check) and every later use is handled as a dead proxy: the wrapper's own methods start with `if not self:`, log, stash a caught `ObjectDeletedError` in `__error__` and return a neutral value (`None`, `0` for `len`, `False` for `in`, nothing to iterate); `__getattr__` and a dead proxy passed as an argument still raise `ObjectDeletedError`. `repr`, `dir` and `isinstance` still work. A stashed exception has `__traceback__ = None` (a cycle otherwise) but carries the stack of the failing call as a note (`add_note` of `format_exception` + `format_stack`), so `raise SomeError from proxy.__error__` on the calling thread, for instance the controlling worker after a blocking `CallAfter` that returned the proxy, prints the main-thread stack and its own. A proxy made for one operation in a local scope can simply fall off; the code that is done with an object calls `deleteLater()` first. If the call itself fails (C++ object already gone) it is handled as a failed call (below) and the proxy keeps the object. Each use reads `__raw__` once into a local before checking it, so a `deleteLater` from another thread cannot leave a half-used `None`. Wrapping the same object again after `deleteLater` makes a new proxy. **Measured (114 checks, 10 of 10 runs):** `deleteLater` through the proxy on the main thread, from a worker, and from 4 workers on 200 objects (proxies freed on the workers) destroyed every object on the main thread; the same with the 4 workers also collecting: 200 of 200 on the main thread again (the same drop without `deleteLater` stranded 53 to 95 of 200, see the end-of-life paragraph in A.4).

**A failing call does not raise (user, 2026-12-19).** Only the call to the Qt function is inside a `try` (`_Method._call`), not the attribute lookup and not the wrapping of the result. If it raises (wrong arguments, a deleted C++ object) the exception is logged with `logger.traceback`, stored in the proxy's `__exception__` and the call returns `None`: an error in one call must not stop the application. The caller, often a function run later with `CallAfter` that cannot be handed an exception, reads it with `proxy.__pop_exception__()` and can `raise SomeError(...) from err` (chained, full traceback) or react to it. One proxy per Qt object means the slot is shared and the last failure wins (every one is logged); a success does not clear it; an unknown name still raises `AttributeError`. **Pitfall found:** the stored exception's traceback holds the `_call` frame, whose `f_back` is the `__call__` frame holding the proxy, and the proxy holds the exception: a reference cycle that only a collection frees (and a collection must not run on a worker). `__call__` runs `traceback.clear_frames` and sets its own variables to `None` before it returns; the proxy is then freed at once (checked; `__failed__` and the callers' own cleanup).

What it does not cover: signal overload selection (`signal[int]`), callbacks and slots passed as arguments (not wrapped; a Qt object a slot receives is a real one), truthiness (always true), copying and pickling (refused), Qt types that give a new Python wrapper on every call (each wrapper has its own id, so its own proxy), and anything compiled: it is plain Python, has never been built with Cython, and has run on Windows only.

**The user's edit of 2026-12-19 and the fixes made to it.** The user simplified the module (the `__init__` on the class, `_delete_ref` on the metaclass, a closure `_func_wrapper` in place of `_Method`, six module-level `_iter_*_in/_out` functions in place of `wrap`/`unwrap`, `__error__` in place of `__exception__`). As written it could not make a proxy (`self.__raw__ = raw` in `__init__` went through the proxy's own `__setattr__`), and with that patched, calls silently did nothing (the closure took the first argument as `slf` and called the Qt object instead of the method; the `except Exception` swallowed the `TypeError`). Fixed, without new classes or functions: `__setattr__` writes the proxy's own slots first (`if name in self.__slots__: object.__setattr__(...)`, the user's idea, before the thread check); `__type__` is set by the metaclass; the closure is `(*args, **kwargs)`, calls `value`, checks the thread and the deleted state at call time (it had no check: a worker ran a function fetched on the main thread) and has only the call in its `try`; the `_iter_*` functions copy instead of changing the caller's containers, use `.items()` (`enumerate(dict)` yields `(index, key)`, so dict values were never converted) and skip value types (`QSize` and the like were being wrapped); a deleted proxy given as an argument raises; `in` and iteration use the operators (Qt sequence-like objects such as `QItemSelection`, `QByteArray` and `QPolygon` have `__len__` and `__getitem__` attributes but no `__iter__` or `__contains__`, so `getattr(raw, '__iter__')()` and `getattr(raw, '__contains__')` raise `AttributeError`; `len` and `[]` were left as the user wrote them, they work); `_delete_ref` again deletes only its own entry; `deleteLater` returns at once when the Qt object has no `deleteLater` and keeps the object when the call fails. **Cycle found:** a stored exception's traceback holds the running frame, which holds the proxy, and the proxy holds the exception; `traceback.clear_frames` does nothing from inside that frame, so the traceback is dropped from the stored exception after it is logged (`err.__traceback__ = None`). 108 checks (`qt_proxy_check_v2.py`), 10 of 10 runs.

**What happens when Qt deletes the object under a proxy (measured, 2026-12-19, `qt_deleted_under_proxy.py`):** nothing crashes. The proxy still holds the Python wrapper, Shiboken marks it invalid (`shiboken6.isValid` is `False`), a Qt call raises `RuntimeError: ... Internal C++ object already deleted` inside PySide (the proxy catches it, logs it, stores it in `__error__` and returns `None`), Python attributes of the wrapper stay readable and writable (stale), `QtProxy(dead_raw)` returns the same dead proxy. Tried for a child whose parent was deleted by Qt, an object deleted by `deleteLater` on the raw object, and `shiboken6.delete`; only Python-created objects were tried. Hence `__bool__` now reports it.

### A.2 Measured (Python 3.14t, PySide6 6.12.0a1, offscreen)

| call on the main thread | direct | through the proxy | extra |
|---|---|---|---|
| `width()` | 157 ns | 832 ns | 676 ns |
| `objectName()` | 309 ns | 1054 ns | 745 ns |
| `resize(10, 20)` | 659 ns | 1102 ns | 443 ns |
| `children()` | 167 ns | 1175 ns | 1007 ns |

Memory (single-class design): about 256 bytes of Python objects per proxy (the proxy, its keyed weak reference and the cache entry), and no forwarders stored per method name any more. **Speed, measured as the whole expression `proxy.width()` on the main thread (2026-12-19, `qt_proxy_bench2.py`, same machine, direct call in the same lambda form):** the registry design with a forwarder stored once per name on a per-Qt-class proxy class added 380 to 620 ns per call; the single-class design adds 1.9 to 2.1 microseconds per call (`width()` 2344 ns against 461 direct, `children()` 2632 against 487), because `__getattr__` now runs on every access, fetches the attribute, classifies it and makes a `_Method`. Moving the helpers onto the class, precomputing the type tuple and inlining the fetch into `__getattr__` (each dunder hands itself over from another thread) brought it to 1.5 to 1.8 microseconds (`width()` 2030 ns against 491 direct). (That was the earlier `_Method` version; the user's edited version is timed below.) The main-thread-only version with failure handling (2026-12-19): 1.75 to 2.0 microseconds extra (`width()` 2269 ns against 516, `objectName()` 2477 against 706, `resize(10, 20)` 2481 against 634, `children()` 2537 against 513; about 248 bytes per proxy). The earlier table in this section measured an already fetched attribute and is not comparable. If the cost matters, the way back is to remember per `(Qt class, name)` that a name is a function and return the wrapper without fetching it; that is a cache again, which the single-class design left out on purpose.

**The edited version, same machine (extra time per call over a direct call):** `width()` 1.76 microseconds, `objectName()` 1.82, `resize(10, 20)` 2.39, `setText('x')` 2.14, `size()` 1.74, `children()` 5.43, `parent()` 3.25, `setBuddy(proxy)` 2.39, Python attribute read 0.77, write 0.53, `QtProxy(obj)` cache hit 0.54. Against the `_Method` version it is the same for plain calls and slower where results or values are inspected (`children()` 3.84, `parent()` 2.55, attribute read 0.46, `resize` 1.89): five `isinstance` tests per item instead of one set look-up. A cheap first branch on `_PLAIN_TYPES` in the `_iter_*` functions would recover most of it (not done).

### A.3 What the sketches got wrong (all fixed in the module)

Recursion in `__init__`/`__setattr__`/`__getattr__` (store the object with `__dict__`/a slot, never through the proxy's own `__setattr__`); `__del__` and `delete` recursing; `hasattr` from a thread raising a threading error instead of returning `False` (dunder names now raise `AttributeError` before anything else); `copy.copy` recursing (refused with `TypeError`); `__del__` that waits for the main thread (deadlock under a held lock: it now posts and never waits); results and bound methods leaking raw Qt objects (every result is wrapped on the main thread); an exception's traceback keeping the Qt object alive on the other thread (stripped); two proxies of one object not comparing equal (key taken when the proxy is made); `isinstance` failing (`__class__`).

### A.4 The finding that matters: the garbage collector must run on the main thread

While testing the "dropped on another thread" case a Qt object was sometimes never freed, and `__del__` of Python subclasses of Qt classes sometimes ran on a worker. Cause (checked with `brc_check.py`, `brc_qt_check.py`, `brc_qt_check_gc.py`, `brc_qt_check_auto.py`): in free-threaded Python, dropping the last reference to an object on a thread that does not own it is handled by the owning thread (plain Python objects and bare Qt wrappers dropped on workers were all freed on the main thread, 400 of 400), **but a garbage collection that runs on a worker thread breaks that**. Python's collector runs on whichever thread triggers it, explicitly or by allocation count. Results, 300 Python-subclass Qt objects dropped by 4 workers:

| collector | freed | finalizers (`__del__`) run off the main thread |
|---|---|---|
| none on workers | 300 of 300 | 0 |
| `gc.collect()` on each worker after the drop | about 150 of 300 never freed (main-thread collections did not recover them in 2 s) | 145 of 300 |
| automatic collection on workers (the default) | 225 to 300 of 300 | 0 to 72 |
| `gc.disable()`, collections only on the main thread | 300 of 300, every run | 0 |

So deleting is not cleaning up (the user's point): a Python-subclass Qt widget (`class Foo(QWidget)`, most of this application's widgets) dropped around a worker-thread collection can be finalized on the worker, or stay alive. The proxy removes the off-main destroy (no Qt object was ever destroyed off the main thread in any proxy run) but it cannot make a worker's collection safe; with a worker collecting it still left about 5 to 15 percent of the objects alive.

**What was verified to work:** `gc.disable()` once at start-up, and `gc.collect()` called only on the main thread, on a schedule and after a batch of releases. Calling it on the main thread after every single deleted object is not needed and costs milliseconds each time.

**What the application does today:** automatic collection is on. `ocp_ops.py` turns it off and back on around one operation (`gc.disable()` ... `gc.enable()`, on whatever thread runs it), `ui/mainframe.py` calls `gc.collect()` once, and `builder/build.py` calls it in the build script. Nothing keeps a worker from collecting.

**Open decision for the user:** switch to "collector off, main thread collects" (a `gc.disable()` at start-up and a periodic main-thread `gc.collect()`, for example from `CallWhenIdle`), with the one cost that cycles are only reclaimed at those collections; or leave the default and accept the risk above. Not changed; nothing was changed in the application's collector settings.

**Tried and rejected (`gc_exempt_check.py`, 2026-12-19): keeping individual Qt objects away from a worker's collection.** With `ctypes` the collector's own C function can be called on each wrapper (`ctypes.pythonapi.PyObject_GC_UnTrack`, after which `gc.is_tracked` is `False` for all 300), and `gc.freeze()` moves everything that exists into the permanent generation. Neither helped: with workers collecting, about half of 300 Python-subclass Qt objects were still never freed and their `__del__` still ran on a worker (143 to 224 of 300, the same as with no exemption). So the problem is not that the collector looks at the Qt objects; the observed pattern fits a collection on any thread also finishing the frees that other threads have handed to their owner, so a worker that collects ends up running them. That reading was not proved. Nothing was found that can interrupt or redirect a collection, and `gc.callbacks` only reports one (it runs on the collecting thread and cannot cancel it). Changing an object's owner thread or reference counts by hand through `ctypes` was not tried: it would touch free-threaded interpreter internals that differ between Python versions. The setting that works is global: `gc.disable()` and no collection on a worker.

**Plain Python, no Qt (`plain_gc_worker_check.py`, `owner_dead_check.py`, 2026-12-19, 3.14.7 free-threaded).** 300 plain objects with a `__del__`, created on the main thread and dropped by 4 workers: with the workers doing nothing, 300 of 300 `__del__` ran on the main thread (twice). With a `gc.collect()` on each worker, all 300 were still finalized but 75 to 285 of them on the worker threads; with automatic collection triggered by worker allocation, 0 to 75 on the workers. So the "finalizers run off the main thread" part is plain Python and does not need Qt. Nothing was lost in plain Python (300 of 300 every time): the objects that stayed alive forever were only seen with Qt wrappers, so that part may come from PySide's wrappers and is not shown to be a Python fault. Owner thread already ended: the thread that drops the last reference runs `__del__` (100 of 100, plain and Qt). The documentation does not say which thread runs `__del__` (the data model page reportedly says "any arbitrary thread"), so none of this is documented behavior; whether the CPython developers consider it intended is not known.

**Deleting the C++ object explicitly (`delete_later_check2.py`, 2026-12-19, 4 runs of 300 Python-subclass Qt objects created on the main thread, dropped by 4 workers that also collect):** the table below is what happened to the Qt objects' C++ destruction, with a worker-side collection in every row.

| What the code did | C++ objects destroyed | on main | `__del__` run off main |
|---|---|---|---|
| Drop only | 77 to 153 of 300 | all of those | 147 to 223 |
| `deleteLater()` called (from the worker), then drop | 300 of 300, 4 of 4 runs | 300 | 0 |
| Parent set on the main thread, `deleteLater()` called, then drop | 300 of 300, 4 of 4 runs | 300 | 0 |
| Parent set on the main thread, no `deleteLater()` | 0 of 300 | - | 0 |

So the collector no longer decides when or where the Qt object dies: `deleteLater()` posts the deletion to the object's thread (documented as callable from any thread) and the main thread's event loop runs it. The last row is the price: with a parent owning the object and nobody asking for the delete, nothing is ever destroyed. The mechanism needs the code that is done with the object to say so (the holder's `close()` calls `deleteLater()`); it cannot be left to "when the last Python reference goes". Setting a parent on the main thread is what makes it safe by construction: with a parent the C++ side owns the object and the wrapper's death never deletes it. Without a parent the second row worked in every run but nothing prevents a wrapper from dying before the posted event runs, and then the wrapper's death deletes the C++ object on whichever thread that is. This PySide has no `Shiboken.disown`; a parent is the ownership transfer. Not tested: widgets that are shown or have children of their own, objects that are not `QObject`s (a `QPixmap` has no `deleteLater()`), and the real application.

**One proxy per Qt object (idea of 2026-12-19, not built): weak reference equality, tested (`weakref_eq_check.py`, 3.14.7 free-threaded).** Two weak references to the same object compare equal and to different objects do not, for plain objects and for Qt wrappers (`QLabel`, a Python subclass of it, `QWidget`): `ref(l) == ref(l)` and `ref(l) in {ref(l), ref(p)}` are true, `ref(l) == ref(p)` is false, and a weak reference made later from `l.parent()` or `parent.children()[0]` equals the one made earlier, because PySide hands back the same Python wrapper every time (`l.parent() is w` was true). A reference without a callback is even the very same `ref` object. Cost: making a weak reference 107 ns, comparing two (making both) 238 ns, a `WeakValueDictionary.get(id(obj))` 209 ns, `id()` 68 ns. Pitfalls found: (1) a weak reference compares by the object's own `==`, not by identity, so wrappers of value-like Qt classes that compare by value look "the same": `ref(QPoint(1, 2)) == ref(QPoint(1, 2))` and two `QModelIndex()` are equal though they are different wrappers, so the registry must compare identity (`ref() is raw`, or key by `id(raw)`) and `QModelIndex` should be treated as a value type; (2) a dead reference equals nothing and `hash()` of one that was never hashed raises `TypeError` (hash on insertion); (3) a registry that holds the proxy strongly would keep every object alive, so it has to hold proxies weakly (the proxy holds the Qt object, so the key cannot be a weak reference to the proxy's own Qt object in a weak-key dict: the value would keep the key alive). With one proxy per object the owner rule becomes "deleted when the last holder lets go", which changes the contract of `wrap_owned`; decision pending.

**What the proxy became (2026-12-19).** First a registry and the removal of layers that did the same thing twice (one `_on_main(_apply, ...)` path for everything but a method call on the main thread; lists always copied; `__reduce_ex__` alone refuses copy/deepcopy/pickle), then the user's single-class design (above): no box, no per-Qt-class subclasses, no signal-proxy class, no forwarders cached on classes, no module level functions, no owning proxy, no `__close__`. **A real race was found on the way:** with the release in `__del__`, a worker dropping the last reference and the main thread's `wrap()` could meet: `__del__` posted the box, `wrap()` got the same proxy back from the weak reference (CPython revives an object whose finalizer ran if something takes a new reference), and the proxy was then closed under its new holder (`RuntimeError: this Qt proxy has been closed`, 1 run in 5). Nothing now runs in `__del__`: the weak reference callback only deletes the cache entry, and it runs only once the proxy is really dead. **Then the hand-over went too (2026-12-19):** the user ruled that the proxy must not handle threads, only check for the main thread and raise a custom error, so `_hand_over`, `_guarded`, the `__key__` slot and the `task_threads` import are gone, and a failed Qt call is caught, logged and left on the proxy instead of raised (A.1).

**End of life of a Qt object, and what deletes it (user, 2026-12-19).** Rule: an object that must go is deleted with `deleteLater()`, called by the code that wants it gone, through the proxy from any thread, or through the raw object (Qt documents `deleteLater` as thread safe; the proxy then lets go of the object and raises `ObjectDeletedError` on later use). Dropping a proxy never deletes anything, and nothing may rely on dropping the last reference to delete an object. Checked: `deleteLater` through the proxy on the main thread, and from workers, destroyed the object on the main thread; freeing the proxy of an object that has a Qt parent, or that Python still holds, destroyed nothing. **The hole that remains, for a proxy that is merely dropped (a deliberate `deleteLater` through the proxy closes it, measured above):** the proxy holds the only Python reference to an object nobody else owns and a worker frees the proxy, so the wrapper's last reference goes on that worker. Measured (`qt_proxy_release_variant.py`, 200 objects, 4 workers, 4 runs each, GC off except where stated): workers not collecting, 200 of 200 destroyed on the main thread every time (the runtime hands the last reference back to the creating thread); workers also collecting, only 53 to 95 of 200 destroyed (all on the main thread, the rest stranded and never destroyed). Variant: the weak reference subclass also holds the Qt object, and its callback posts the drop of that reference to the main thread (`task_threads.post_to_main`); nothing is deleted by it, only where the reference goes is fixed. With the variant, workers also collecting: 200 of 200 destroyed on the main thread in 4 of 4 runs. The same variant also closes the window between `deleteLater` being called and the event loop running, in which the last reference could go on a worker and destroy the object there. The current module does not have it (the user asked for the weak reference to add only the id); adding it needs a decision. The scratch copy is `D:\\harness_designer_tmp\\variant_pkg\\qt_proxy.py`.

### A.5 When to look at the proxy again

An access violation traced to a Qt object used or dropped off the main thread; a macOS or Linux build (nothing here has run there); a new thread that has to hold Qt objects. Cheaper first steps: the conventions of 10.9 (plain-data helper on the main thread, a main-thread holder with `close()`, no local copies or arguments of stored Qt objects) and a debug-only thread check at a few entry points. Before any real use: try it compiled, decide how code on other threads asks the main thread to do its work (the proxy only raises; the existing `CallAfter`/`run_on_main` do the handing over), time it under load, and run it on macOS and Linux.

### A.6 "Am I on the main thread?" (done, application wide)

`harness_designer/thread_ident.py` holds `MAIN_THREAD_ID`. The check everywhere is `threading.get_ident() == MAIN_THREAD_ID`: 78 ns against 148 ns for `threading.current_thread() is threading.main_thread()` (3.14t). 18 checks in 8 files were changed (list in `harness_designer/MAP.md`, `thread_ident.py`); the controlling worker compares with its own `_run_id`. New code uses the ident.

### 10.13 Built: the write thread (2026-12-20, user: "Yes, write thread")

**Files:** `harness_designer/database/project_db/write_thread.py` (new); `TableData` (`set_wake`, `take_writes`, `statements`); `pjt_bases.py` (`PJTTables.writer`, `end_gesture`, `load`, `load_cache`); `app.py` (`OnExit` calls `write_thread.stop_all()`). Checked with `D:\harness_designer_tmp\scripts\write_thread_check.py` (31 checks, three runs) on real `TableData` tables and a SQLite stand-in for the connector (foreign keys not enforced, as in the real database); not run in the app.

**What it replaces:** `PJTTables._flush_gesture`, which ran the SQL and the commit on the thread that closed the gesture while holding `BUFFER_LOCK` (10.8 "found by reading"). The outermost `end_gesture` now lowers the counter under the lock, lets go and puts a resume token on the queue; it never waits for SQL. With no thread running it calls `write_now()` on its own thread.

**What it does:**

1. `TableData` calls its wake (`WriteThread.wake`, a `SimpleQueue.put`) after every `change`, `change_many`, `insert` and `delete`, after its locks are let go.
2. The thread blocks on the queue, drains it into a set of tables and makes one pass. Under `BUFFER_LOCK` it checks the gesture counter; if a gesture is open it keeps the set in its held set and stops there. Otherwise it swaps out the write cache of the tables in the set and the held ones (`take_writes`, a pointer swap each), lets go of the lock, builds the statements from what it took (`statements`, 10.12 pooling) and runs them in one transaction through the connector: for each table its DELETE, INSERT and UPDATEs, then one commit (so on SQLite with the writer running the statements go on to `write_queue`, on MySQL this thread writes).
3. **No ordering across tables (user, 2026-12-20).** The database does not enforce foreign keys, on purpose, so a table can be written on its own: the thread takes only the tables that woke it, as 10.2 says, and does not order deletes or inserts by foreign key. (I had first made the pass take every dirty table in foreign key order so that a step over several tables could not be split; that is not needed and was taken back. `PJTTables._insert_safe_project_tables` is now unused.) The gesture check and the swaps are still made under `BUFFER_LOCK`, so a gesture is either in a take or not.
4. `flush(timeout)` puts a flush token on the queue and waits for the batch that holds it, then for the connector's writer (`connector.drain()`); it returns `False` when a gesture held changes (10.8 rule 7), the wait ran out or the thread is not running. `stop()` writes what an open gesture held and ends the thread (10.8 rule 8). `stop_all()` is for `OnExit`, before the database writer is flushed.
5. A batch that raises is logged, kept in `failed` and passed to `on_failure`; the thread goes on. Statement errors never raise (the connector reports them itself, as before).
6. `PJTTables.load()` closes a gesture left open (warning logged), tells the thread to write and waits for it, then replaces the tables.

**Not built:** the failure dialog with its three choices (1.9) and the retry of a kept batch; batch numbers are counted but nothing waits on a number except through a flush token; the 30 s warning for a gesture left open (10.8 rule 4).

**Built 2026-12-21 (user: "Make the table methods cache-first outside a gesture", section 5 step 3):** `PJTTableBase.insert`, `update`, `delete`, `batch_update` and `batch_insert` of a cached table call the cache and nothing else (`TableData.insert`, `change`, `delete`, `change_many` and the new `insert_many`); gesture or not, the write thread writes. `_record_in_gesture` is gone. Consequences: (1) a missing row raises `RowDeletedError` before anything is written; (2) a write failure is no longer seen by the caller, it reaches `on_failure` / `failed` of the write thread (the failure dialog, 1.9, is still not built, so a failed batch is only logged and kept); (3) `batch_insert` no longer needs the caller to order tables or share a commit (`commit` is ignored for a cached table); (4) **defaults are set in Python (2026-12-22, user: "I do not want to rely on the actual database filling in the blanks")**: `insert` and `batch_insert` fill every column that is not given from the schema's default (`PJTTableBase._complete_row`, `project_db/column_defaults.py`), so the old write-through-and-read-back path is gone; a column with no default that does not accept NULL must be given, else `ValueError`; (5) the **steps that change several tables are no longer one transaction** unless they are in a gesture, because the write thread takes the tables that woke it (adding a part: housing, points and cavities may be written in different batches). **Accepted by the user, 2026-12-22:** "We can lose the single transaction that covers multiple tables and I am fine with this." The single transaction came from the single-threaded days; with parallel threads and the cache (the data the application actually uses) several transactions for the same work are fine and still faster. What must hold instead is that the cache is updated properly and that everything pending is written before the application closes (see the exit rule below). Step 6 of section 5 (wrapping "add a part" in a gesture to get one transaction) is therefore not needed for this; (6) `WriteThread.wake` writes on the calling thread when the thread has ended, so a change made during exit is not lost. Checked with `cache_first_check.py` (39 checks); not run in the app.

**Audit of direct database writes (2026-12-22, user: "make sure this is not a write that is taking place directly on the database; everything should be passed through the cache and the write thread").** Adding a part and every other change to the project tables goes through `PJTTableBase.insert/update/delete/batch_update/batch_insert`, which only call the cache; no raw `INSERT`/`UPDATE`/`DELETE` against a cached project table is left (the only SQL left in `project_db` is reads, the catalog reads in `pjt_housing.py`, and the one-time `z = y` migration in `pjt_point2d.py`). Writes that still go straight to the database file: (1) the `projects` table (`ProjectsTable`, AUTO_INCREMENT id, no cache) and the new-project dialog in `objects/project.py`, which also inserts the project's `models3d` row; (2) every catalog table (`global_db/bases.py` `TableBase.insert/update/delete`, `app_users.py`, `model3d.py` `Models3DTable.insert`); (3) the download handlers (`image_handler.py`, `model_handler.py`) on their own connections. (2) and (3) are the catalog write cache (section 5 step 4) and the downloader rewrite (step 5); (1) cannot be cached as it is because the database makes the id.

**Write failure dialog (1.9), built 2026-12-22 (user: show everything in a read-only multi line text edit so it scrolls and can be copied into an issue report):** `ui/dialogs/write_failure_dialog.py`. The write thread now holds everything newer behind a failed batch (so an old batch is never written over newer values), `retry()` writes the kept batches in order and then what was held, `discard()` drops them, and `drop` makes the thread throw away what it takes. `MainFrame.write_failed` (reached by `CallAfter` from the write thread, so the thread is never blocked by the modal dialog) offers Try Again (`retry`; a repeated failure shows the dialog again), Reload Project (`discard_pending`, then the open project is constructed again from the database) and Discard and Exit (`discard_pending`, `drop = True`, close). The 30 s gesture warning and the exit-time case of a batch that still fails (it is logged and lost) are still open. Checked with `write_thread_check.py` (39) and `write_failure_dialog_check.py` (16); not seen in the app.

**Exit rule (user, 2026-12-22): everything pending in the write area is written before the application closes.** Built: `MainFrame.closeEvent`'s staged shutdown now runs `write_thread.stop_all` (each thread takes what it holds, even with a gesture open, writes it and commits) as its own step, "Writing pending database changes", after the editors are closed (they can still change rows) and before "Closing Database Connection". Before this the connection was closed in that sequence and `stop_all` ran later in `App.OnExit`, so a change still waiting in the write cache at that moment would have been written to a closed connection. `OnExit` still calls `stop_all` and `write_queue.flush_all()` as a second guard. Still open: a batch that failed is kept in `failed` and lost at exit with only a log line until the failure dialog (1.9) exists.

**Risks for the first run in the app:**

* After `end_gesture` returns the rows are in the read cache but not yet in the file. The connector's `SELECT` only waits for its own write queue, not for this thread. Project tables are read from the cache, but raw SQL on a project table right after a gesture can miss data; call `writer.flush()` first (never while holding a lock a change needs, never from a gesture-open thread).
* The thread takes `BUFFER_LOCK` for the swaps of up to 34 tables on every wake; the main thread's recording of a drag frame takes the same lock, so each can wait for the other for microseconds. While a gesture is open every recorded change still wakes the thread once, which finds the gesture and goes back to waiting.
* The thread runs on a plain Python thread, not one of `task_threads`; its crash handling is only the log line.
