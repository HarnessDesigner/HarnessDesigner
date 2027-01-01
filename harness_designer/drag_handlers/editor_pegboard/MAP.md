## FILES

#### __init__.py

`DragHandlerPegboard(DragHandlerBase)` — the OLDER length-budget clamp mechanics (`_clamp_to_edge`/`_apply_local_clamp`): never stretches an attached wire/bundle segment past its real remaining length, and never pulls whatever's at the other end along with it (a purely local, independent clamp). Budgets come from the dragged object's own `BaseVar.touching_budgets`. Superseded for most object types by the rope pull (see `generic.py`), but `bundle.py` still uses it directly. The camera here is a locked top-down orthographic projection, so a screen position maps unambiguously to world X/Z with no depth ambiguity — unlike the 3D editor, peg-board dragging never shows a directional-arrows gizmo and is never axis-locked. Two separate clamp mechanisms deliberately coexist in this package: this OLDER per-edge length-budget clamp and the NEWER rope pull (`handlers.rope_pull_handler`, used by `generic.py`) — don't assume one has fully replaced the other; check which base class a given handler actually inherits from.

#### bundle.py

`Bundle(DragHandlerPegboard)` — segment drag for the rendered strand between two chain nodes (waypoints/ends are covered by `generic.py`). Both bounding nodes move rigidly by the same delta. With rope pull on they go exactly with the mouse and `resolve_rigid_move` tows the rest (a transition on either end comes along), like `generic.py`; with it off the most restrictive scale factor across both points' length budgets is found first (`_max_scale_within_budget`), so the segment still moves as one rigid unit. Kept as a self-contained copy, deliberately NOT reusing `wire.py`'s `Wire` — `PJTBundle.part` is a `BundleCover`, not a wire part, so `SnapProbeSet`'s AWG/crimp-range checks don't apply, and a bundle never has a genuinely free/unattached true end.

With rope pull on, `__call__` moves the two bounding points as one rigid unit through `resolve_rigid_move`, with `WireSlackHandler._reconciling_any` set while the points are set so wires through the bundle aren't re-reconciled per point. The old budget clamp remains for rope pull off.

**Rope pull off (2026-12-28):** the segment also stops where a wire or cable would stick out of a bundle further than in 3D (`rope_pull_handler.stretch_limits`, read once when the drag begins), and the exit points at the two dragged ends move with them. With rope pull off, whether a segment drag can move an end off a transition's branch was not rechecked.

**2026-12-28:** with rope pull on the segment goes as far as `resolve_rigid_move` says (the pull stops once the slack is out, `PullStop`, so not always with the mouse), and release does not solve again (`finalize_drag` writes what was drawn).

#### cable.py

`Cable(Wire)` (NEW 2026-11-07) - the peg-board drag of a placed cable; same as `editor_3d/cable.py` (no snap, the conductors follow through `Cable.follow_drag('pegboard', ...)`), Y held at 0 as for a wire. Dragging changes the board's length of the cable, not its 3D length (no length budget is enforced on the board yet, as for wires). Not run in the app.

**Dragging a cable on the board keeps the conductors' lengths (2026-11-12, user's bug report):** a drag of a cable's body used to move its points and carry the free lead ends with it, so a lead whose far end is on a terminal (a housing) was just stretched, as long as the drag went on. While the rope pull is on (`rope_pull_handler.is_enabled`), `Cable.__init__` collects the dragged points and, for a split end, the whole end (`rope_pull_handler._cable_node`: the end point, the split points, the free lead ends, and now the sleeve's three board points) as one unit; `_rope_call` accumulates the mouse's own movement (the anchor follows the mouse, not the held-back unit), runs `resolve_rigid_move` for the whole drag from where it began, so the unit goes with the mouse and a taut lead tows what is attached to it (the housing and everything beyond); `delete` runs the real (`in_progress=False`) reconcile and `sync_board_split_ends` lays the split points back on the plane. With the rope pull off the old drag + `follow_drag` is kept. The pigtail's end on a sleeve is now the sleeve's own branch point on the board, so the solver treats the pigtail as a wire of the end. Stand-in test `twist/cable_body_drag_test.py` (a terminal-held lead stays 30 mm while the cable end moves 40 mm; `cable_rope_test`, `cable_cascade_test`, `lead_drag_test`, `taut_group_test`, `loop_*_test` passed then); NOT run in the app.

**Length (2026-11-09):** a drag moves one point at a time and the cable's slack handler re-fits the route after each (`handlers/rope_pull_handler.py`, "Cables are chains"): the far end is towed when the dragged end goes past the cable's length, bends are taken up or given back as the ends move; the frames run in the drag's gesture (an overlay, no rows) and `finalize_drag` writes the route on release. The conductors still follow through `Cable.follow_drag`.

**Routing into bundles (2026-12-27):** as `editor_3d/cable.py`: `WireRouteMixin`, `drop_hit`, the same locked points.

**2026-12-28:** the pull stops once the slack is out (`PullStop`, `placement_position` uses where the rope really got), and `delete` no longer runs a final reconcile: `finalize_drag` writes what was drawn, then `sync_board_split_ends`.

#### generic.py

`Generic(DragHandlerPegboard)` — locked-X/Z drag for transitions, housings, wire layouts, bundle layouts, and free terminals; it bypasses `DragHandlerPegboard`'s own clamp. It caches every real peg-board point the drag can move at its position when the drag BEGAN (for a Transition, every branch's own point too) and always works from that fixed start plus the one full delta, never from the last frame (re-deriving from the last frame is what once left a transition stuck). With rope pull on the object goes exactly with the mouse and `handlers.rope_pull_handler.resolve_rigid_move` tows the rest of the harness after it; with it off, `resolve_local_move` moves only the object and returns how far it may go.

**2026-12-28:** with rope pull on the object goes as far as `resolve_rigid_move` says: the pull stops once the slack is out (`PullStop`), so "exactly with the mouse" holds only until then.

#### rope_pull_thread.py

(2026-12-28, user's request) `RopePullThread` / `THREAD`: the thread the mouse moves of a board drag that pulls run on, so a slow step no longer holds up the main thread (input and painting). It sleeps on a `threading.Event`. `move()` returns at once and keeps only the newest waiting move (the waiting one's `last_pos` is carried over, so `Cable`'s screen deltas add up); the user wants the thinning to come from this, not from the event handler. A drag opts in with `DragHandlerPegboard.runs_on_rope_thread` (`Generic`, `Bundle` while the pull is on; `Cable` when the pull was on as it began; `Wire`/`WireRoute` never). The hand-off is `gl.canvas_pegboard.mouse_handler.MouseHandler._hand_off_move`. The release (`delete` -> `finalize_drag`) still runs on the main thread.

Rules for code a step reaches: no widgets (the drag pointer is placed by the main thread at each move), no new mesh (the thread has no GL context: `CONTEXTS.use_no_context()`), and it must never wait for the main thread (`main_call.make_changes_here()`; `MainFrame.add_object` skips the browser for wire/bundle layouts), because the main thread waits for it (`wait_idle`): the worker before any event that is not a move (`_wait_for_moves`), and `BasePegboard.handle_interaction` before a release or cancel. Checked with real mouse events on an offscreen copy of the example project (`D:\harness_designer_tmp\tow\thread_drag.py`): same end positions as before for the same moves, main thread never held more than 6 ms (about 480 ms before), a step about as long as before (0.32 s for the whole harness). Not run in the app.

**2026-12-29 (no overshoot):** a step that leaves `target.drag_is_behind` set (a push taken in short steps, `Generic.behind`) is queued again with the same mouse position until it has arrived or stopped, unless a newer move is waiting. A release waits for that: about 3 s measured after a fast 100 mm push that stops at 77 mm, the picture following step by step.

#### wire.py

`Wire(DragHandlerPegboard, WireDragMixin)` — segment-local drag; thin view-specific shell around `handlers.wire_drag_base.WireDragMixin`, shared with the 3D editor's own drag handler. **Known gap (2026-09-13, narrowed), not a bug to "just fix" without checking:** finalizing a live in-drag snap onto a TERMINAL or SPLICE on mouse-up does not yet work here (only a snap onto another wire's dangling end does) — `Terminal.add_wire`/`Splice.add_wire` and `commit_snap`'s splice branch remain 3D/2D-only. The live teleport-onto-a-probe during the drag itself already works for every snap kind. `handlers/wire_drag_base.py`'s own module docstring documents this as the authoritative source.

⚠ A click anywhere on a wire's body here only ever has as many distinct grab-points as the wire has its OWN peg-board interior waypoints (`waypoints_pegboard`) — a wire with 3D-side bends but none in peg-board has exactly one "segment" (true start to true stop), so every click drags a true end (or nothing, if both ends are anchored), never a true middle. See `handlers/MAP.md`'s `wire_drag_base.py` entry for the full explanation and the fix (`Add Layout` in this view).

#### wire_route.py

`WireRoute(Wire, WireRouteMixin)` — peg-board mirror of `editor_3d.wire_route.WireRoute`; same `BUNDLE_PLACEMENT.md` section 12 mechanism, subclassing this view's own `Wire` instead of the 3D one. Inherits the grab-point limitation from `wire.py` above directly: section 12's own eligibility rule additionally requires the grabbed pair to be two of THIS view's own real interior waypoints, never the true start/stop — so a wire needs at least 2 peg-board-side "Add Layout" waypoints before any peg-board drag-into-a-bundle is possible at all, regardless of how many 3D waypoints it already has.

#### wire_snap.py

`SnapProbeSet(handlers.snap_probe_set.SnapProbeSet)` — the peg-board-view concrete subclass (builds probes at `*_position_pegboard`).
