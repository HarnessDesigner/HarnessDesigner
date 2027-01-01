## FILES

#### __init__.py

Package init for the peg-board views — same one-file-per-part layout as `objects_3d`/`objects_schematic`. Already named `objects_pegboard` (with the underscore) in CODEBASE_MAP.md, so no rename drift here, but CODEBASE_MAP.md's coverage of this directory is thin (two files called out by name — `table.py` and `wire_highlight.py` — plus a generic "same layout" line). See `objects/MAP.md` for the circular-import trap and the rigid-child positioning convention, both of which apply here too. The "Peg Board / project-switch" memory-leak audit (`harness_designer/objects/MAP.md` DESIGN NOTES, "Per-table control widgets are class-level singletons") found the one non-self-pruning cache in an otherwise-clean teardown path during peg-board project-switch work — not specific to this directory's own code, but relevant context if debugging a peg-board-related memory leak.

#### base_pegboard.py

`BasePegboard(BaseVar)` — the base peg-board object; see `objectsvar/MAP.md` for what's inherited vs. defined here. Adds peg-board-specific concerns: `touching_budgets`, the per-object floating-table lifecycle (`_table_row`, `_ensure_table_object`, `has_visible_table`, `show_table`, `_delete_table_overlay`), and `notify_table_wires_changed()` (module-level) for keeping a housing's/transition's/bundle's floating wire table in sync. Also (2026-10-25) the concentric-section pair behind the "Show Concentric Section" menu actions: `concentric_section_visible(concentric)` (a concentric, or `None`, whose widget row exists and is shown -- disables the action) and `show_concentric_section(concentric, anchor)` (gathers the obstacle footprints of the visible objects, calls `objects/pegboard_section.PegboardSection.show`, redraws). Unlike `show_table` the caller supplies the concentric and the anchor: a concentric belongs to a bundle or a transition BRANCH, not to the object being right-clicked.

(2026-12-09) Built on loader threads: `_ensure_table_object` makes the `PegboardTable` widget through
`task_threads.run_on_main` (2026-12-31: posted with `post_to_main` while a project loads), and `_set_model` calls `vbo.acquire()` only on a thread without a GL context of its own.

**2026-12-28:** `handle_interaction` waits for the rope pull thread (`THREAD.wait_idle()`) before a release or cancel of an armed drag.

**2026-12-29:** `drag_is_behind` hands the drag handler's `behind` to the rope pull thread.

#### boot.py

Peg-board support for boots was deferred at the DB layer (`pjt_boot`, per CODEBASE_MAP.md) — confirm whether this file is live rendering or a stub before assuming boots actually appear in the peg board.

#### bundle.py

2026-10-30: `_recalculate_geometry` now calls `_compute_obb()`/`_compute_aabb()` itself -- `_update_scale` is a no-op here, so the pick boxes used to stay at the bundle's creation-time shape (a bent/moved bundle was only clickable inside its original box).

Bundles are 3D + peg-board only (no schematic) — design in `BUNDLE_DESIGN.md`/`BUNDLE_PLACEMENT.md`. `BundleMenu` has a "Show Concentric Section" action (2026-10-25): the concentric is the bundle's own, else that of a transition branch plugged into either end (`handlers/concentric_handler.find_concentric_for_bundle`), made only when the action is used; the widget is placed near the midpoint of the bundle's run. Disabled while the widget is showing, enabled (re-shows it) after the user closed it.

**Drawn like a wire (2026-11-08):** a `TubeMixin` (`objects/mixins/tube.py`): `render` is `_render_tubes`, one plain tube through the frame's batch with the corners rounded to a bend of one diameter, `_single_radius()` is half of `_scale.x`; and a `WaypointOwnerMixin` (its layouts are drag handles while it is selected). `BundleMenu` / `TransitionMenu` have a "Re-pack Concentric..." action next to "Show Concentric Section" (2026-11-21; enabled when the concentric exists): `ui.dialogs.concentric_layout_dialog.repack_concentric`. Also "Re-pack Concentric with AI..." (2026-11-21): `ui.dialogs.concentric_layout_dialog.repack_concentric_with_ai`.

#### bundle_layout.py

Companion to `bundle.py`, same 3D + peg-board-only scope.

**No layout geometry (2026-11-08, `WAYPOINT_REWORK_DESIGN.md`):** a layout's view object is data only (a position and the row the routing logic reads): it has no vbo, so it is never drawn, never picked and not a ray-traced object. Only the cable's split markers, the wire placement flow's snap probes and the preview sphere of a waypoint being placed (`preview_geometry()`, ended by `end_preview()`) keep a sphere. A waypoint is dragged and deleted through its wire / bundle / cable (`objects/mixins/waypoint_handles.py`), which finds the layout's object by point id and runs the same `Generic` drag on it.

**Branch joint (2026-12-29, user):** the layout on a covered transition branch's point is the exception: `show_branch_joint()` gives it a sphere exactly the BRANCH's diameter (no `HANDLE_SCALE`) with `_pick_priority = -1`, so it closes the notch where the cover turns away from the branch and a click there reaches the cover or transition; `resize_branch_joint()` follows the branch. It moves with the branch point. Called from `handlers/bundle_layout_handler.py`. It does not follow the hiding of its transition or cover (it has its own visibility columns).

#### cable.py

`Cable(Wire)` (NEW 2026-11-06, step 8): the peg-board view of a placed cable, a subclass of the peg-board wire view like `objects_3d/cable.py` is of the 3D one. Drawn at `part.trunk_size` (a ribbon is its width by its thickness, lying flat), in the jacket colour (a twisted or ribbon cable has the "no color" jacket, so its first conductor's colour), no stripe; a split end lies at the split plane (the end moves there when the cable is split, `Cable._move_end`; `reload_splits` caches the distance beyond it, where `_end_frame` puts the cable's true end). **A cable is placed in 3D and SEEDED onto the board, as a bundle is** (`seed_from_3d`, called by `add_handlers/editor_3d/cable.py` when the placement ends, and by the facade for a cable from before the board knew cables, `needs_seed`): the 3D route is unfolded into the board plane from the 3D start's X/Z, each 3D segment keeping its REAL length along its X/Z direction (a vertical one keeps the previous direction), one board waypoint (`pjt_cable_paths`, view `pegboard`) per interior 3D waypoint, so the cable is exactly as long on the board as in 3D and needs no slack or rope pull. The conductors' board layout is worked out FLAT here: `split_positions(start)` (the conductors side by side across the trunk at the split plane, `trunk width / count` apart, shield last; **2026-12-28: a TWISTED cable's are the 3D view's slots turned by the drawn twist at that end and flattened onto the board (`_twisted_offsets`)**, else its leads do not meet the drawn pair wherever the twist has turned it, which was a visible break at the stop end) and `fan_out_positions(start)` (their ends across the cable's true end: the same row projected from a light behind the plane, `objects_3d.cable.fan_scale`, in `start_order` / `stop_order`); both from `_end_frame`, the end segment's direction, with "across" on the same side at both ends. No slack handler (nothing attaches to a cable); `handle_interaction` does nothing, so a click only selects (dragging a placed cable is not built, in 3D either). `CableMenu` is the 3D menu without the roll. Not run in the app; the geometry, the seeding and the facade's board half were checked on stand-ins and a scratch SQLite (`pegboard_cable_test.py`). **Conductor look (2026-11-07):** the trunk shows its conductors as the 3D view does: `_make_look` (twisted: the wire's; ribbon: the 3D view's `_build_ribbon`, a row of touching conductors; jacketed: none, a plain tube), `reload_look` rebuilds it. A ribbon's `_segment_transforms` carries the flat side round the bends (`_carry_flat_side`, no roll): every bend on the board is in its plane, so the strip lies flat with its width across the path. Not run in the app. **Drag (2026-11-07):** `handle_interaction` starts `drag_handlers/editor_pegboard/cable.py` on a left-down on the selected cable.

**Length, slack and rope pull (2026-11-09):** the board route is a chain of the rope-pull solver (`handlers/rope_pull_handler.py`, "Cables are chains"), so the cable keeps its length: the far end is pulled when the near end is dragged too far and the route takes up slack as bends when the ends come closer (the older note above that the cable needs no slack or rope pull is out of date). `refresh_waypoints` tells the facade's slack handler which points to watch (`register_pegboard`); `seed_from_3d` holds the handler off while it lays the route down (`_seed_from_3d`). The bends the solver makes are bare points in `pjt_cable_paths` (a cable has no layouts). Checked on stand-ins (`twist/cable_rope_test.py`), not in the app.

**In a bundle as a wire is (2026-12-27):** routing by drag, locked points and hidden inside segments work as in the 3D view (see `objects_3d/cable.py`). A cable added from the menu is hidden in 3D only, as a wire is: the board still draws it.

(2026-12-28) Split points are settled once per step (`settle_split_ends`, `_splits_pending`), not once per moved point.

#### cavity.py

Own `_update_angle_pegboard` mirrors the 3D version minus aabb/obb rotation (no peg-board mesh geometry) and minus the seal fallback.

#### chain_edges.py

`touching_edges()` — resolves which wire/bundle chain edges touch a given peg-board point, used by the drag-handler rope-pull/chain logic.

#### circuit.py

The peg-board editor's view of a circuit: an inert placeholder (`BasePegboard` built with no vbo/angle/position/scale/material, never visible, `obb` None), built like a `Note` that was never placed in this editor. A circuit has nothing to draw; the view exists so the canvas can hold the circuit as its one selected object (see `objects/circuit.py`). The mouse can not pick it. Added 2026-10-25. Its `set_selected` is overridden (2026-10-25): deselecting also calls `Circuit.deselect_in_editor()`, so the circuit editor stops showing the circuit's row as selected (it clears the row only when that row is the selected one, otherwise it does nothing).

#### conductor_run.py

The peg-board editor's view of a cable conductor as the schematic draws it: an inert placeholder like `circuit.py`, so the run can be the selected object (see `objects_3d/conductor_run.py`). Added 2026-11-13.

#### cover.py

One file per harness part, same `BasePegboard(parent, db_obj)` shape.

#### cpa_lock.py

One file per harness part, same `BasePegboard(parent, db_obj)` shape.

#### electrical.py

Inert view of a schematic symbol or trace, so this editor can hold one as its selected object. Never drawn
or picked.

#### generic.py

One file per harness part, same `BasePegboard(parent, db_obj)` shape.

#### housing.py

Leaf peg-board positioning (`PositionPegboardMixin`/`AnglePegboardMixin` at the DB layer — see CODEBASE_MAP.md's `project_db/` section); a housing's peg-board move/rotate batch-cascades to its cavities/terminals the same way its 3D move/rotate does, minus the housing-accessory groups not viewable in peg-board (cover/seal/boot/tpa/cpa).

(2026-12-31) `load_model(model)` takes a model the part did not have when the view was made (a built one).

#### mixins.py

**A single file, not a package** (unlike `objects/mixins/` and `objects_3d/mixins/`, both real subpackages) — holds this view's `WireTypeMixin` override (`_waypoints`, `_live_waypoint_points`, `_live_waypoint_ids`, `_segments`, `_closest_point_on_segment_xz`, `_point_on_wire`), specialized for the peg-board's flat XZ plane. Don't go looking for `objects_pegboard/mixins/wire_type.py` — everything lives directly in this one module.

#### note.py

One file per harness part, same `BasePegboard(parent, db_obj)` shape.

#### project_model.py

One file per harness part, same `BasePegboard(parent, db_obj)` shape.

#### seal.py

Seal has no peg-board DB support (not viewable there, per the `cavity.py` note above) — same stub-vs-live caveat as `boot.py`.

#### section.py

**The lines to its owners glow green while the section is selected (2026-11-11)**: `_render_connectors` draws them with `_connector_selected_material` (`materials.Glowing`, the selection ring's green) instead of the black `_connector_material`, as `Table` does. `Section(BasePegboard)` (NEW 2026-10-25) -- the concentric section widget's peg-board view, modelled on `table.py`'s `Table`: owns a hidden `ui/concentric_section/section_host.py` `ConcentricSectionHost`, captures it to a GL texture and draws it on its own world-space quad through `shaders.texture` (`TextureProgram`). Same quad, anchoring (position = LEFT edge in X, vertical MIDDLE in Z), selection ring, rounded bottom corners, resize-through-the-ring, cursors and "interaction only reaches the widget while it is SELECTED" as the table -- the tuned constants are imported from `table.py` (`_BORDER_*`, `_RESIZE_*`, `_TABLE_HANDLER`) so the two stay alike, and `render()` bumps `Table._render_id_counter` so a section and a table stacked on each other are ranked by one counter (`gl/object_picker._render_id_of` accepts either). Differs from the table: no single anchor -- it belongs to a CONCENTRIC, shared by a bundle and the transition branches it plugs into -- so it draws one connecting line (the table's black cylinder, constants imported from `table.py`) per owner: the bundle, and each of those transitions (`concentric_handler.connected_transitions`) (`_Connector`, `_connector_anchors`, `_recompute_connectors`, `_render_connectors`; follows each anchor's `position_pegboard`, `waypoints_pegboard` and `is_visible_pegboard`, and a line is skipped while its anchor is hidden); the synthetic mouse / wheel dispatch lives in the host, not here (it needs no GL); the wheel is consumed only over the information pane, so the camera still zooms elsewhere; `_delete` frees both GL textures and the hidden host (the table does not). Owner API for the layout / database adapter (`handlers/concentric_handler.build_section`): `widget`, `set_section(spec)`, `set_wire_details(details)`, `refresh()`. A row is made (or a closed one re-shown) by the "Show Concentric Section" action of the bundle and transition context menus (`objects/pegboard_section.PegboardSection.show`); rows saved in the project are restored by `Project.__init__`. It is also the DROP TARGET for a wire dragged out of a wire table (`wire_drop.py`): `wire_drop_contains`, `set_wire_drop_hover` (an ORANGE ring, drawn instead of the green selection ring), `accept_wire_drop` (`handlers/concentric_handler.add_wire`, then `reload()`), and `select_wire(wire_id)` (selects that wire's cable in the widget, or nothing when the section does not hold it; called by `WireHighlight` whenever a wire is selected / deselected in any wire table of the same editor) and the other direction, `_on_cable_selected` (a cable picked or clicked off in the widget -> `WireHighlight.show` / `clear_all` plus `WireTable.mirror_selection`; `_syncing_cable` stops `select_wire` from echoing back), and `reload()` itself, which `__init__` calls so a restored section shows what its concentric already holds. **If two wires sit on the same spot it is planned on a task thread (2026-12-26)**: `reload` shows the stored places, submits a `_PlanJob` (holds the section weakly, so a task thread can never drop the last reference to its Qt host) with `estimate=LONG_SECONDS` so each section gets its own thread, and `_apply_plan` stores and shows the result on the main thread unless `_plan_number` moved on (reloaded or deleted), another project was loaded, or the concentric was laid out some other way; if the wires changed it asks again. (2026-11-01) `_print_factor` (class default 1, same as `Table`) is the pixel multiple the texture is captured at; it is raised only while File > "Print Peg Board..." prints (`set_print_quality(factor)`, driven by `pegboard_print.renderer.sharp_tables`) and put back to 1 afterwards. `_regrab_texture` passes it to `grab_rgba`, divides the captured size by it so the mm footprint (and the DB size) never changes, and `render` multiplies `_BOTTOM_CORNER_RADIUS_PX` by it because the shader's pixel units are the texture's own.

#### splice.py

**Solder sleeve (2026-11-12):** draws the sleeve like the 3D view (`shapes/sleeve.py` tube sized by the cable it is on, the translucent tube of `objects_3d.splice.sleeve_tube_material`, the solder ring in `_render_ring`, depth mask off for the tube), not a cylinder sized from the wires on it; `reload_pose()` turns the view to its two board points again (the angle is only worked out when the view is made; `Cable._sync_board_sleeve` calls it). NOT seen in the app.

Per CODEBASE_MAP.md's `project_db/` notes, splice is excluded from the peg-board view entirely at the DB layer (`pjt_splice`) — confirm whether this file is live rendering or a stub before assuming splice actually appears in the peg board.

#### table.py

**The line to its owner glows green while the table is selected (2026-11-11)**: `_render_connector` draws it with `_connector_selected_material` (`materials.Glowing`, the border's green) instead of the black `_connector_material`, chosen from the saved `is_selected` flag (the nested render still clears the flag, see that method), so a table stacked on others can be followed to what it belongs to. `Table(BasePegboard)` — the floating wire table (a GL texture of a hosted `WireTable`); same class name mirrored in `objects_3d`/`objects_schematic`'s own `table.py` (the facade wrapper is `objects/pegboard_table.py`, still named for its DB table) — not shared code, just this view's own implementation. Also has a private `_TableInteractionHandler` helper class for the table's own click/render handling. Since 2026-10-25 a press on a WIRE ROW that then moves `_WIRE_DRAG_THRESHOLD_PX` (6 px) becomes a drag of that wire: `_wire_at` reads the pressed row (the table selects it on the press; `GetSelection()`), `_begin_wire_drag` ends the table's own press at the spot it began (as the click it would have been), `_update_wire_drag` highlights the `wire_drop` target under the pointer and shows a copy / forbidden cursor, and the release hands the wire id to the target (`_finish_wire_drag`). A press on the header, a scroll bar or empty space, a plain click, and a column-picker-closing click never start one; CANCEL, deselecting and deleting end it cleanly (`_end_wire_drag`). Checked against a real `QTableView` with the hosting and canvas stubbed (scratch script), not in the app. (2026-11-01) `_print_factor` (class default 1) is the pixel multiple the texture is captured at; it is raised only while File > "Print Peg Board..." prints (`set_print_quality(factor)`, driven by `pegboard_print.renderer.sharp_tables`) and put back to 1 afterwards. `_regrab_texture` passes it to `grab_rgba`, divides the captured size by it so the mm footprint (and the DB size) never changes, and `render` multiplies `_BOTTOM_CORNER_RADIUS_PX` by it because the shader's pixel units are the texture's own.

**2026-12-28 (user: tables could not be selected), checked with a real press on the table in an offscreen window:** (1) `Table` and `Section` are flat quads and the pooled ray test never hits a box with a zero length edge, so a panel lying over anything was never a candidate; `PanelPickBoxMixin._compute_obb` (here, used by both) gives the oriented box a height. (2) `PJTPegboardTablesTable.insert` moved the table's point inside a `with` block and fired no callbacks, so nothing was saved and every table reloaded at the board's origin, stacked. (3) `_regrab_texture` set the scale in a `with` block the same way, so a resized table (or section) kept its old pick box; the callbacks are fired now.

#### table_placement.py

Free-position search for newly-shown floating tables — `find_free_position()` (plus helpers `_rect_overlaps`/`_table_rect`/`_is_free`) scans existing table rectangles (`obstacle_rects_from_objects()`) to place a new table where it doesn't overlap another.

#### terminal.py

Leaf peg-board positioning, same `PositionPegboardMixin`/`AnglePegboardMixin` pattern as `housing.py`.

#### tpa_lock.py

One file per harness part, same `BasePegboard(parent, db_obj)` shape.

#### transition.py

Peg-board routing/branch rendering; model-building itself is 3D-side, design in `TRANSITION_DESIGN.md`. `TransitionMenu` has a "Show Concentric Section" entry (2026-10-25) that is per BRANCH, because a concentric belongs to a branch, not to the transition: one branch gives a plain action, several give a submenu `Branch <branch_id>` (sorted by `branch_id`, the same label the wire table's Branch column uses), none gives no entry. A branch whose bundle already has a concentric shows that one (the pair shares ONE widget); each entry is disabled while its widget is showing. The widget is placed near the transition's own position. `BundleMenu` / `TransitionMenu` have a "Re-pack Concentric..." action next to "Show Concentric Section" (2026-11-21; enabled when the concentric exists): `ui.dialogs.concentric_layout_dialog.repack_concentric`. Also "Re-pack Concentric with AI..." (2026-11-21): `ui.dialogs.concentric_layout_dialog.repack_concentric_with_ai`.

#### wire.py

One file per harness part, same `BasePegboard(parent, db_obj)` shape; part of the wire family with `wire_layout.py`/`wire_marker.py`/`wire_service_loop.py`. **Hooks for the cable subclasses (2026-11-06):** `_trunk_size(part)` (width, thickness; the part's `od_mm` twice), `_jacket_color(part)` and `_uses_stripe`, read by `__init__`, and `_segment_transforms` scales by x and y separately (a ribbon is wider than it is thick); `reload_conductor_colors()` redraws a cable lead in its conductor's colour after a catalog edit (mirrors the 3D view's). **Picking:** `hit_test_step3` gives its ray to `_segment_transforms`, which leaves out a segment the ray passes farther from than the mesh box can reach (`BaseVar._ray_passes_near`) before building its angle and points; `bundle.py` does the same, and `cable.py` does it for every look but the ribbon, whose segments are cached already.

⚠ This wire's own interior waypoints (`waypoints_pegboard`, read via `WireTypeMixin._waypoints` in `objects_pegboard/mixins.py`) are a completely separate list from the SAME wire's 3D waypoints -- see `handlers/MAP.md`'s `wire_drag_base.py` entry for the full "why can I only drag by the ends in peg-board" explanation. A wire routed into a bundle via a 3D drag (`BUNDLE_PLACEMENT.md` section 12) can have zero peg-board waypoints of its own; dragging its body here before adding any will only ever move a true end (or nothing). `WireMenu.on_add_handle` (`Add Layout`, right-click) is how a peg-board-side interior waypoint gets created. **Drawing (2026-11-08):** wire, cable and bundle are drawn exactly as in the 3D editor, through `objects/mixins/tube.py` (`TubeMixin`, one tube mixin for all four classes; the old trick of borrowing the 3D wire's methods as class attributes is gone): `_init_tubes()` in `__init__`, `_recalculate_geometry` clears the plan, `render` is `_render_tubes()`, which hands the object to the frame's batch (`gl/wire_batch.py`, flushed by `CanvasBase._draw_scene`; the board is the same scene through an orthographic camera). Corners are ROUNDED to a bend of one diameter, as in 3D. The helix stripe mesh draw and the debug edge / normal / vertex passes are not drawn. The bare conductor end of a wire that crimps into a terminal is drawn as in 3D (`TubeMixin`). **Waypoint handles:** the wire and the bundle are `WaypointOwnerMixin`s (`objects/mixins/waypoint_handles.py`) with the board's `WaypointDragMixin` (`mixins.py`: `_mouse_ray`, `_make_waypoint_drag`): while selected they pick and drag their own waypoints (a sphere on the drawn path); the layout objects have no geometry. Not run in the app.

(2026-12-09) During a drag step `_update_position`'s rebuild is held back to the step's end (`step_batch.py`).

(2026-12-28) `suspend_updates` / `resume_updates` nest (`_suspend_depth`) and the rebuild runs once, at the end of the step; `bundle.py` does the same.

#### wire_drop.py

Finds the drop target for a wire dragged out of a peg-board wire table (NEW 2026-10-25). Both panels are GL textures drawn by canvas-level objects, not real widgets, so Qt's own drag and drop (which needs a real window for its loop) cannot carry the drag; `table.py`'s `Table` recognises the drag of a wire row itself and, while it lasts, asks `target_at(screen_pos)` which registered target is under the pointer (topmost by `render_id` wins). A target registers itself with `register` (a `WeakSet`) and needs `wire_drop_contains(screen_pos)`, `set_wire_drop_hover(flag)`, `accept_wire_drop(wire_id)` and `render_id`; today only `section.py`'s `Section`. Its own file because `table.py` and `section.py` share constants and so cannot import each other.

#### wire_highlight.py

`WireHighlight` — one per editor (`EditorPegboard.wire_highlight`). When a wire is selected in ANY wire table, lights up everything it touches in `Config.editor_pegboard.wire_highlight_color` via `identify()`: the wire itself (if visible in the peg board), its bundle(s), each transition BRANCH it's routed through (never the whole transition), and its end housings (or the terminal itself when not seated in a housing). Bundle/branch membership comes from `pjt_wire_paths` tags. It also selects the wire's cable in every concentric section widget of the editor (`_select_in_sections`, through `wire_drop.targets()`), and clears that selection with the highlight; `clear_all()` clears whoever made it. It also lights the wire's whole circuit in all three editors through `Circuit.highlight` (`_light_circuit`, applied before the blue so the blue wins; a circuit that is also selected keeps its highlight when this one is undone). **The cable is a component too (2026-11-11, user's bug report):** a wire that is a lead (or a piece of one) of a cable conductor also lights its CABLE (`_light_cable`: the cable's board object when it is visible, otherwise the bundle(s) its `pjt_cable_paths` route is tagged with, plus the transition branches that route passes through; `_light_branches` takes the route table to read). It is lit once however many wires of the cable are selected, so a conductor row (all its pieces) or a cable row (all its conductors') lights the cable one time. Checked on stand-ins (`twist/cable_highlight_test.py`), not in the app. Key methods: `show()`, `clear()`, `_light_wire_or_bundles()`, `_light_branches()`, `_light_ends()`.

**A row can stand for several wires (2026-11-11):** `show(owner, ptables, wire_id)` takes one wire id or a list: a selected conductor row lights every piece of wire of its leads, a cable row those of all its conductors (`WireTable.wire_ids_for_key`, called by `Table._on_wire_selected`); the first wire is the one selected in the concentric sections.

`show_cable(owner, ptables, cable_id)` (2026-12-27) lights a cable picked in a section widget; the bundles of a cable not drawn on the board include the ones it was added to (`pjt_bundle_cables`). Not run.

#### wire_layout.py

Part of the wire family. **Split-end markers (2026-11-07):** same as the 3D view: a layout with `db_obj.is_cable_split_point` sets `_pick_priority = -1` (drawn only).

**No layout geometry (2026-11-08, `WAYPOINT_REWORK_DESIGN.md`):** a layout's view object is data only (a position and the row the routing logic reads): it has no vbo, so it is never drawn, never picked and not a ray-traced object. Only the cable's split markers, the wire placement flow's snap probes and the preview sphere of a waypoint being placed (`preview_geometry()`, ended by `end_preview()`) keep a sphere. A waypoint is dragged and deleted through its wire / bundle / cable (`objects/mixins/waypoint_handles.py`), which finds the layout's object by point id and runs the same `Generic` drag on it.

**Deleting a cable (2026-11-09):** `_reconnect_wires` refreshes the route registration only if the wire row has a view of this kind (`view is not None`): deleting a cable deletes its conductors' layouts, and a conductor row's object has no such view (it raised `'NoneType' object has no attribute 'refresh_waypoints'`).

#### wire_marker.py

Part of the wire family.

#### wire_service_loop.py

Part of the wire family.

**A loop is one point on the board (2026-11-11, user):** `_sync_stop_position` puts the stop point on the start point (it used to derive it from the helix mesh, which fought the rope pull's writes of both points), `_world_centroid` is the position, and `render` draws nothing. The mesh is still made because `BasePegboard` leaves the position unbound without one. Nothing on the board counts a loop's length: a wire's board length is its own 3D path (checked 2026-12-31; the `_pinned_info` an older note named is gone). A loop saved with two apart points has its stop point moved onto the start point when the project loads; one already there is left alone (2026-12-31: adding nothing to a point still runs every callback on it and saved the row again).

## DESIGN NOTES

Lasting rules and design notes moved here from the repo-root `MEMORY.md` on 2026-11-01 and trimmed the
same day: bug-fix narratives were dropped (git history has them), keeping only what still constrains
the code. Point-in-time -- verify claims against the current code before relying on them.

#### Peg board: one table per transition + selected-wire highlight (built 2026-09-29, NOT yet run in the GUI)
- **One table per transition, none per branch** (user's call): `PJTTransitionBranch` lost `TablePositionPegMixin`/`TableHiddenMixin`, its per-branch `pjt_pegboard_tables` row on insert, its `delete`/`name` overrides; `PJTPegboardTable.anchor` only looks at housing/bundle/transition. `PJTTransition.wires` is now de-duplicated (a wire entering one branch and leaving another is on two branches' lists but must be one row in the single table). The `table_point_peg_id`/`table_hidden` columns on `pjt_transition_branches` are left in the schema, unused (schema lives in two repos).
- **Branch column** (transition tables only): `COLUMN_DEFS[33]` `'Branch'`, `transition_only`; lists the `branch_id`s of THIS transition's branches the wire is routed through, from `pjt_wire_paths`. Transition tables default to `DEFAULT_VISIBLE_COLUMNS_TRANSITION`; a table whose column choice was already saved keeps it (add Branch via the header right-click picker).
- **Wire highlight**: selecting a wire row in ANY wire table (housing/bundle/transition) lights everything it touches blue -- see `CODEBASE_MAP.md` `objects_pegboard/wire_highlight.py`. Rules from the user: never the whole transition, only the branches the wire goes through; wire if visible in the peg board else its bundle; housing if the terminal is seated, else the terminal.
- **Source of truth for "which bundle/branch does a wire go through" is `pjt_wire_paths`** (`bundle_id`/`transition_branch_id` tags; user's decision 2026-09-29). **The code that WRITES those tags does not exist yet -- the user is writing it soon.** Until then `PJTTransitionBranch.wires`, the transition table's rows, the Branch column and the highlight's bundle/branch part are all empty; only the wire/housing/terminal part works. Don't "fix" this by falling back to the concentric tables (no fallback paths).

#### A synthetic press must always end in a release (`table.py`)
`Table._press_target` is the hidden widget that was sent a synthetic mouse press. Never just set it to `None` to end a press: the widget keeps thinking the button is down (a scroll bar's arrow / trough auto-repeat keeps running, so the table scrolls by itself). End a press the canvas will not release (grab broken by `CANCEL`, deselect while pressed) through `_abort_press()`, which sends the release first. `ui/concentric_section/section_host.py`'s `cancel_press()` does the same (it keeps `_press_local` for that), and `Section.set_selected(False)` calls it.
