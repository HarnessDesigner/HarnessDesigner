# Undo and redo: design notes

**Status:** parked (user, 2026-12-19). The database read cache / write thread design comes first
(`DATABASE_READ_CACHE_WRITE_THREAD.md`); undo and redo are added after it is settled. Nothing here is built.
The notes below were written while the cache design was being worked out and were moved here from section 10.11 of that file.

**What this file depends on from the cache design:**

* Every write to the data cache happens on the main thread (10.11 there), so the undo stack is filled on the main thread only and
  needs no lock.
* The write thread gets detached batches through a queue and never reads the data cache (10.11 there), so undo does not touch it
  directly: an undo is applied as a normal change and reaches the write thread the way any change does.
* Recording sits in `TableData` (`change`, `change_many`, `insert`, `delete`, `mirror_*`), so no write path escapes it.
* The earlier sections that mention undo in that file (the undo cache in 10.10, the closed-step move in 10.4, section 8 for undo and
  Esc cancel) are still there and must be reread against this file when undo is built.

**Open questions (user to decide):**

* Apply an undo through the normal insert / change / delete paths with recording switched to the redo stack (my proposal), or through
  a separate undo path.
* Marker meaning: what was done (my proposal, undo applies the opposite) or the inverse.
* Cascading deletes, how many entries are kept, whether entries are ever written to disk.
* The constructors that write cached rows or use GL when objects are built off the main thread (list per type).
* The link passes after a rebuild (`_reconcile_*`, `_link_junction_board_points`) for a few objects only.

---

**The undo entry (user, 2026-12-19; answers the open question in 10.10: one list per update, a slot per table).** The main thread
pulls the original data from the data cache before it changes a row and keeps it in the undo cache. One entry is **one update** (a
gesture or a single change) and is a **list with one slot for every table, in one fixed order**; a table with no changed row holds an
empty dict. A slot maps `row_id -> (marker, data)`; the marker says whether the row was **updated, inserted or deleted**.

Proposed rules (mine, not yet agreed):

* **The marker records what was done, and undo applies its opposite.** Updated: put the saved original values back. Inserted: delete
  the row. Deleted: insert the saved row again, with its old id. Before it applies the entry, undo pulls the current state of the same
  rows into a new entry with the same layout; that is the redo entry, so redo needs no extra code.
* **Only what changed is saved.** An update keeps the original values of the columns that changed (a drag: `x`, `y`, `z`), a delete
  keeps the whole row, an insert keeps nothing.
* **The first original wins** inside one entry (a drag changes a row on every frame). Markers merge: insert then update stays an
  insert; insert then delete drops the row from the entry; update then delete is a delete holding the original values.
* **The fixed order is the order of the foreign keys.** Applying an entry goes through the slots forward to put rows back (parents
  first) and backward to remove rows (children first), the same order `_flush_gesture` uses for inserts and deletes today.
* **The saved data is plain values copied under the main thread**, so nothing else touches it; the undo stack is main-thread only.
* **Undo is a write step like any other:** it goes through the cache, so the write cache and the write thread receive it as a normal
  change. It also has to go through the live scene objects (the `Point` objects, pool arrays and the entries' `_stored_*` copies), not
  only the cache, or the screen will not move.

**To check before it is built:** whether a delete in the database cascades to child rows (then the entry has to hold the children
too, or the cache has to delete them explicitly so they are recorded); how many entries are kept (a count or a size limit); whether
the entries are ever written to disk. (The 10.4 note about the write thread moving closed steps has to be reread against this: with
a main-thread-only undo stack there is nothing to move.)

**Undoing a delete has to bring the scene object back too (user, 2026-12-19).** Putting the row back is not enough: the object that was
drawn from it has to be built again so it can be rendered. What the code shows (read, not changed): a row entry keeps only **weak**
references to the scene objects built on it (`PJTEntryBase.add_object`, `get_object` / `set_object`), so the row does not own the
object and nothing in the row can rebuild it.

**Confirmed (user, 2026-12-19): the undo stack keeps only the data from the database, never the objects; once the data is back in the
database and the read cache the scene objects are easy to create again.** The steps below are the order I propose; the object builder
and lost-state points are checks, not blockers.

* **The rows stay the single source of truth; the objects are rebuilt from them,** the way a project load builds them. Keeping the
  deleted objects alive on the undo stack is not proposed: they would hold VRAM (pooled model arenas, wire pool), model reference
  counts, and references to rows that no longer exist.
* **Undoing a delete is one step on the main thread, in this order:** (1) put the rows back into the data cache, all slots, parents
  first, with their old ids; (2) re-create the row entries for those ids; (3) build the scene objects for the restored rows in every
  view that shows them, parents before children, and register them with the canvases (`add_object`, `set_object`, model counts);
  (4) repaint. Done inside one apply, so no frame shows rows without objects, or the reverse.
* **Undoing an insert is the same path as a user delete** (rows and objects removed together), so there is one removal path and one
  creation path, not two.
* **Needed first:** the one function that builds the objects of a row for project load, callable for a set of row ids. If load builds
  them in several places, they have to be gathered behind one call before undo of a delete can be built.
* **Lost on a rebuild:** anything an object holds that is not in a row (selection, hover, computed geometry, a wire's routed path if
  it is not stored). To be listed per object type; acceptable only if each can be recomputed.

**How the rebuild would be done (user, 2026-12-19; read against `objects/project.py`, `Project._build_objects`, not run).** Project load
reads every row of a table, wraps each row in the matching `objects/<type>.py` class and registers the result with `project.add_<type>`.
For undo of a delete the iteration is not needed: the restored row ids are known, `ptables.pjt_<type>_table[row_id]` gives the row
entry, which is passed to the scene object class, and the result goes to `project.add_<type>`. What load does that the rebuild also has
to respect (all in `_build_objects`; none changed):

* **Order.** Cavities before their housings (a housing matches its surfaces to its cavities while it is built), terminals after their
  housings, wire service loops before bundles (a loop moves out of the way of what it finds), bundle layouts after their bundles.
  A restored set has to be built in this order, not in row-id order.
* **Whole-project passes after the build:** `_link_junction_board_points`, `_reconcile_wire_sibling_graph`,
  `_register_connected_wires_in_schematic`, `_reconcile_bundle_sibling_graph`. Each rebuilds links between objects from the persisted
  point ids; after a rebuild of a few objects they have to run for those objects (or for the project) too.
* **Load runs inside `WireSlackHandler.loading()`**, so nothing is reconciled while objects are built; a rebuild needs the same.
* **`add_<type>` only registers and counts** (`Project.add_housing` puts the object in the registry and raises `obj_count`); the object
  has to reach the canvases (`mainframe.add_object`) some other way, most likely its constructor; to be confirmed before undo is built.
* **Load builds on loader threads;** a rebuild for undo must create and register the objects on the main thread, in the same apply as
  the rows (10.11 rule), or the render could draw a half-built set.
* **The delete half** (per `objects/MAP.md`): `project.delete_<type>(db_id)` removes the registry entry only (the row is not touched),
  `mainframe.remove_object(parent)` removes it from the render; the undo entry's slots drive the row part.

**Creating the scene objects on another thread (user, 2026-12-19).** Because the rows are already in the data cache before that thread
starts, the objects can be built off the main thread, which is what load does. For this to keep the main-thread rule (10.11) the
split is:

* **Off the main thread:** only what builds an object from rows that already exist and are not drawn yet (the constructors, in the
  load order above). The new objects are not in the scene or the registry, so the render cannot reach them.
* **On the main thread, in one apply at the end:** `project.add_<type>` for each, registering with the canvases, the link passes, the
  repaint. Nothing that builds off-thread may write a cached row of an **existing** object or touch GL (model arenas are main-thread:
  `arena_buffer.py` maintenance); a constructor that writes a row (a wire service loop moving out of the way of what it finds, a
  housing matching its surfaces) has to post that write to the main thread (`apply_on_main`) or run in the final apply. To be listed
  per constructor before it is built; not checked.
* **Editing stays locked while the build runs** (`mainframe.loading_project()`, as load does), so no other change, undo or redo
  lands in between. Undo of a delete is therefore asynchronous: the entry counts as applied when the final apply has run.

**Deleting scene objects as part of an undo (user, 2026-12-19).** Undoing an insert (and redoing a delete) removes objects and their
rows. What the code does today (`Housing.delete`, read, not run): it deletes the live objects of the attached parts first (cavities with
their terminal and seal, the housing's seal, CPA lock, both TPA locks, cover, boot), found through the housing row's own lookups (the
objects do not hold them), then `super().delete()` (render), `project.delete_housing` (the registry only, the row is not touched), and
`db_obj.delete()` (the housing's row). Each child's own `delete()` removes its row. Consequences for undo:

* **Objects first, rows after, children before parents.** The child lookups read the cache, so a parent's row must be there while the
  children are deleted. The undo entry's slots (reverse foreign-key order) give the order of the rows; the object teardown runs first,
  on the main thread, in one apply with the row deletes.
* **Do not delete a row twice.** The object's `delete()` deletes its own row, and the entry's slot also lists it. Either the entry
  drives only the rows that no object owns (points, positions, links), or the object teardown runs through the normal delete path and
  the slot is only used as the list of what to check.
* **One way to apply an undo (proposal):** undo calls the same public insert / change / delete paths as the user's own actions, with the
  undo recording switched to the redo stack for the duration. The redo entry then builds itself and the object teardown / rebuild is the
  code that already exists. Recording therefore has to sit in `TableData` (`change`, `change_many`, `insert`, `delete`, `mirror_*`), so
  that nothing escapes it; a raw SQL write on a project table (`batch_insert` mirrors after SQL today) would not be recorded.
* **Owned rows:** the point and position rows an object owns are in the entry because they were inserted in the same update; undoing
  the insert removes them with it. Rows an object leaves behind when it is deleted today (the unreferenced point rows noted for loops
  and splices) are a separate question.

## Delete key and copy/paste (user, 2026-12-25), not built

To be added application wide, in every view: the Delete key deletes what is selected, and objects can be
copied and pasted. In the schematic that includes symbols, lines and boxes. Undo is planned at the database
level, so both should go through the same insert and delete paths that undo records.

