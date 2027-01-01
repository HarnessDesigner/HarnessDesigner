## FILES

#### __init__.py

Package init for the schematic (2D) renderable views — same one-file-per-part layout as `objects_3d`, minus the wire-type mixin (no `mixins/wire_type.py` equivalent here) and minus `circuit.py` (circuit has no schematic view, only a peg-board one, confirmed via the real file listing). This directory is named `objects2d` in CODEBASE_MAP.md — the real on-disk name is `objects_schematic`; see `objects/MAP.md` for the full rename note. See `objects/MAP.md` for the circular-import trap and the rigid-child positioning convention, both of which apply here too (`objects_schematic` -> `ui.widgets` is part of the pre-existing import cycle that forces the app to import `ui` before `objects.housing`).

#### auto_arrange.py

Force-directed auto-layout for the schematic view — `_force_layout`, `_edge_weights`, `_min_separation`, `_snap_and_resolve`, sizing helpers (`_footprint_half_extent`, `_node_center`, `_average_od_mm`) that space housings/terminals apart based on wire bundle thickness between them. Not part of the base-class hierarchy — a standalone layout pass over `Project`.

#### base_schematic.py

`BaseSchematic(BaseVar)` — the base schematic object; see `objectsvar/MAP.md` for what's inherited vs. defined here (`drag`, `handle_interaction`, `_handle_rotation_interaction`, `render_handler`, `is_visible`, `_selected_color`). Also holds module-level helpers `box_hit_test`, `_quat_about_y`, `_rotate_about_y` for the schematic plane's 2D-rotation-about-Y conventions.

#### boot.py

One file per harness part, a `BaseSchematic` subclass taking `(parent, db_obj)` — same shape across this whole directory.

#### bundle.py

Present here per the one-file-per-part layout, but bundles are 3D + peg-board only per `BUNDLE_DESIGN.md` — confirm current scope before assuming schematic bundle rendering is real.

#### bundle_layout.py

Companion to `bundle.py`, same caveat about actual schematic scope.

#### cable.py

`Cable(BaseSchematic)` (NEW 2026-11-08): an inert placeholder, built like `circuit.py` (no VBO, angle, position, scale or material, not visible), never drawn or picked. A cable is not in the schematic (each conductor is, see `cable_conductor.py`), but it can be the selected object while the schematic editor shows (object browser, or a selection made in the 3D editor), and every canvas must hold its selected object: without a view the canvas logged "the selected Cable has no view in the editor2d canvas".

#### cable_conductor.py

`CableConductor(Wire)` (NEW 2026-11-06, step 8): the schematic view of a cable conductor. A cable is never in the schematic, and neither are its leads (`is_visible2d` false, never added to the canvas): a conductor is ONE ordinary schematic wire from the terminal or splice its start lead ends on to the one its stop lead ends on, with the ordinary single list of 2D waypoints (the row's `pjt_wire_paths` rows, view `2d`), so this is the schematic wire view as it is. Its parent is the conductor's `objects/cable_conductor.py` `ConductorRun`, not a `Wire` facade. Own menu (`ConductorMenu`: Select, Properties): a conductor cannot be split, branched or deleted from the schematic. Interior waypoint handles (`WireLayout`) are made by the router as for any wire; dragging one is untested (a handle finds its wire through `project.get_wire`, which does not know a conductor).

#### cavity.py

**Empty cavity marker (2026-11-12, user):** a cavity with no terminal is drawn with the wire stub and the "(" a seated terminal has (from the same `CavityGeometry`: `bracket_position`, `cylinder_start`, `cylinder_stop`) and a RED X at the end of the stub, meaning nothing can be connected there. `_render_label` calls `_render_empty_marker` while `_empty` (set in `__init__`, kept by `_on_terminal_changed`, which the terminal's `cavity_id` setter fires through the synthetic `terminal_id` tag); `_marker_pieces` works the world places out again only when the housing's position / angle changed, `_marker_world` uses `point_at_180` at exactly 180 degrees (a closing bracket instead of the opening one there, as `Terminal` does); the glyphs (`_glyph`) are shared by every empty cavity. A seated terminal draws its own, so the marker goes while one is seated. Stand-in test `twist/empty_cavity_test.py` (the geometry only); NOT seen in the app.

Per MEMORY.md ("schematic cavity names all rendered at the housing's own position"), a cavity's schematic name-label position historically collapsed to the housing's own position for cavities created via `PJTHousing.update_cavities()`'s older per-cavity insert path (now fixed — see MEMORY.md for the full root cause/fix). Also: don't read 2D position off `Position2DMixin.position2d`'s `.y` and expect the real "y" axis — that was a pre-2026-09-24 trap, since fixed at the schema level (`pjt_points2d` now has a real `z` column); see MEMORY.md for history if old code/comments still reference the `.y`->`.z` remap.

#### circuit.py

The 2D schematic editor's view of a circuit: an inert placeholder (`BaseSchematic` built with no vbo/angle/position/scale/material, never visible, `obb` None), built like a `Note` that was never placed in this editor. A circuit has nothing to draw; the view exists so the canvas can hold the circuit as its one selected object (see `objects/circuit.py`). The mouse can not pick it. Added 2026-10-25. Its `set_selected` is overridden (2026-10-25): deselecting also calls `Circuit.deselect_in_editor()`, so the circuit editor stops showing the circuit's row as selected (it clears the row only when that row is the selected one, otherwise it does nothing).

#### cover.py

One file per harness part, same `BaseSchematic(parent, db_obj)` shape.

#### cpa_lock.py

One file per harness part, same `BaseSchematic(parent, db_obj)` shape.

#### electrical_symbol.py
One vertex buffer per kind of symbol, made on first use (`get_vbo`) and shared. `pack_mesh` puts the flat mesh
at `_HEIGHT` above the housing and reverses its winding so it faces the camera. Picked by its box; turns from its
menu only. NOT seen in the app.

#### electrical_trace.py
Draws a trace's horizontal and vertical pieces (`segments`; a slanted pair becomes an elbow), cut to the
housing's box (`clip`), with a dot where three or more piece ends meet. Meeting counts are read in `refresh()`,
not per frame. Picked by its lines, ahead of symbols; a press drags it without selecting it first. NOT seen in the app.

#### generic.py

One file per harness part, same `BaseSchematic(parent, db_obj)` shape.

#### housing.py

Schematic housing rendering, same `BaseSchematic(parent, db_obj)` shape as the rest of this directory.

`_update_position` / `_update_angle` also carry the housing's drawn symbols and traces along (`handlers/electrical_trace_handler.carry_move` / `carry_turn`); they run after `PJTHousing` has moved the cavities and terminals.

**`refresh_size()` (2026-11-11):** the rectangle's size and the corner label are read from `db_obj.stack_geometry` once, in `__init__`; a housing placed before its part had cavities was a very thin rectangle for good. `PJTHousing._after_cavities_created` calls this after `update_cavities` filled the cavities in: the scale (a bound point, so the OBB / AABB follow) and the label position are set again. NOT run in the app.

`HousingMenu` uses `objects_3d/menu_ops.py` for Select, Delete and Properties. The accessory entries and Clone are greyed out: the schematic cannot do them.

#### note.py

One file per harness part, same `BaseSchematic(parent, db_obj)` shape.

#### project_model.py

One file per harness part, same `BaseSchematic(parent, db_obj)` shape.

#### seal.py

One file per harness part, same `BaseSchematic(parent, db_obj)` shape.

#### section.py

Inert placeholder for the concentric section widget (NEW 2026-10-25) -- it has no schematic presence; same shape as this directory's `table.py`.

#### splice.py

One file per harness part, same `BaseSchematic(parent, db_obj)` shape.

**Shield ring (2026-11-12, user's design; replaces the dot and the wire-fitted ellipse):** a solder sleeve is drawn as a DASHED ELLIPSE ACROSS the shielded wires (`SHIELD_DASH_THICKNESS` 0.3 of a wire: thin) and nothing else: NO dot. Its state is stored on the sleeve's row (`wire_routing/shield_ring.py`): the connected narrow end is the splice's own `point2d` (where the black shield wire, the pigtail, ends), `ring_dir`, `ring_size`, `ring_hard`; `reload_ring()` re-reads it and redoes the view's bounds (the ring's box, which the router reads as an obstacle, so other wires route around it). Picking: `hit_test_step2/3` hit only the two narrow ends (`_tip_at`, `HANDLE_FACTOR` splice diameters), so wires inside the box are not hidden. The user cannot move the ring as a whole; a press on the CONNECTED narrow end of a selected ring drags it (`_RingDrag` index 0 -> `shield_ring.move_ring`: hard set there, the shield wire is routed to it, the cable's wires are routed through it), a press on the FAR end sizes it (index 1 -> `resize_ring`: longer is wider, long : short = 3 : 1, also hard set). The ring goes AROUND the wires (user, 2026-11-12): `_pieces` raises the dashes of the half on the far side of the wires from the housing (`shield_ring.beyond_sign`) clear above the wires (`SHIELD_OVER_GAP`, drawn on top: the canvas is top-down with depth testing) and leaves the other half on the wires' plane, where they cover it. NOT seen in the app.

#### table.py

`Table(BaseSchematic)` — the floating wire table's schematic-view rendering; same class name as the 3D/peg-board `Table`, not shared code.

#### terminal.py

Explicitly built to cope with `cavity is None` — hosts the free-standing (cavity-less) terminal rendering as a shared flat ring VBO, not a separate view class (`harness_designer/ui/widgets/MAP.md` DESIGN NOTES "Empty-space right-click menus"); **NOT yet run in the GUI**.

`TerminalMenu` uses `objects_3d/menu_ops.py` for Trace Circuit, Select, Delete and Properties. Wire service loop, seal and Clone are greyed out.

#### tpa_lock.py

One file per harness part, same `BaseSchematic(parent, db_obj)` shape.

#### transition.py

One file per harness part, same `BaseSchematic(parent, db_obj)` shape.

#### wire.py

Wire family (`CableConductor` inherits all of it).

**Drawn like a wire in the other views:** a `TubeMixin` (`objects/mixins/tube.py`): `render` hands the path to the frame's batch,
so corners are rounded to a bend of one diameter, the stripe winds round the wire and a twisted part is twisted. The bounds and
picking still use one sharp cylinder per segment (`_segments`). What this view changes: `_segment_joins` (every piece joins the
one before; the mixin's gap test would split long sloped segments, whose yaw angles are rounded to 0.001 degree), and
`_active_look`, so that `identify` also recolours a twisted wire.

**Shield wire (2026-11-12, user):** the pigtail of a solder sleeve that finishes a cable's shield (`_shield_terminal_at_start`:
one end is a view with `is_shield`) has a 45 degree TAPER (`shapes/taper.py`, `_render_taper`) at its terminal, from the full
wire size down to the thickness of the ring's dashes, then a plain thin tube (`taper.END_RATIO` of a wire, no stripe, never
twisted) all the way to the ring. `_segment_transforms` leaves off the stretch the taper covers. Picking and bounds still use
the full size. `render` notices a sleeve being connected or removed (`_shield_end`) and calls `_reset_look`.

**Wire handles:** every bend of a wire has a `WireLayout`, a sphere of the wire's own size. It would poke out past a rounded
corner, so `wire.is_bend(point)` tells the handle it sits on a bend and it is only drawn while selected or highlighted (it
stays pickable). `wire.THIN_POINTS` holds the `id` of every bend/end Point of a shield wire, whose handles are drawn as thin
as the wire.

#### wire_layout.py

Part of the wire family.

**What `render` draws:** nothing for an unselected, unhighlighted handle on a bend (`wire.is_bend`; `_mark_pickable` keeps it
clickable), and the handle of a shield wire (`wire.THIN_POINTS`) as thin as that wire (`taper.END_RATIO`). See `wire.py`.

**Deleting a cable (2026-11-09):** `_reconnect_wires` refreshes the route registration only if the wire row has a view of this kind (`view is not None`): deleting a cable deletes its conductors' layouts, and a conductor row's object has no such view (it raised `'NoneType' object has no attribute 'refresh_waypoints'`).

#### wire_marker.py

Part of the wire family.

#### wire_service_loop.py

Part of the wire family.

## FOLDERS

#### mixins/

Empty package (`__init__.py` only) — see `mixins/MAP.md` for why.

## DESIGN NOTES

Lasting rules and design notes moved here from the repo-root `MEMORY.md` on 2026-11-01 and trimmed the
same day: bug-fix narratives were dropped (git history has them), keeping only what still constrains
the code. Point-in-time -- verify claims against the current code before relying on them.

#### 2D schematic scope
Mechanical housing accessories — boot, cover, cpa_lock, tpa_lock, seal — never get a 2D schematic representation. Confirmed 2026-07-25: "those are not going to have any visuals as they are mechanical accessories and should not be displayed in a wiring schematic."

**Why:** A wiring schematic shows electrical/logical connectivity, not physical hardware.

**How to apply:** `objects/objects2d/boot.py`, `cover.py`, `cpa_lock.py`, `tpa_lock.py`, `seal.py` stay on the inert legacy contract (`Base2D.__init__(..., None, None, None, None, None)`) permanently — not a "not yet done" gap.

Still genuinely open (not yet decided): whether `transition.py`, `bundle.py`, `bundle_layout.py`, `wire_service_loop.py` (routing/grouping, not accessories) and `note.py` (already has real position/angle wired up, needs a VBO — `objects3d/note.py` is a ready-made reference) get real 2D visuals. Ask before building those.

`electrical_symbol.ElectricalSymbol.add_at(mainframe, housing, part_id, x, z)` (2026-12-25) places a symbol at a position with no follow-the-pointer session; the schematic toolbar uses it.

`electrical_shape.py` (NEW 2026-12-25, boxes and plain lines in the schematic; tried only off screen): draws and picks a box or line, and its right click menu (outline style, delete). A box fill is NOT drawn by the box: `Housing.render` calls `render_fills(housing_id)` right after its rectangle, without depth writes, because the canvas draws objects in no fixed order and the fill has to blend over the housing and over other boxes. Fill colour: `Config.editor_schematic.colors.box_fill`, a darker see through shade, since the housing colour over itself would not darken. Picked by its lines only, so a box does not hide cavities from the mouse.

`resize_handles.py`: the five black squares on a selected symbol or box (corners resize, middle moves), centred on the corners, so they reach past the bounds. The canvas's `_pick_object` asks the selected view's `handle_at` first. `ElectricalSymbol.resize(scale, x, z)` sizes a symbol. Pitfall: leaving a `with point:` block fires no callbacks, so change one component inside and the other outside it, or the bounds go stale.

`housing.py` resizing (2026-12-25): right, top and bottom edges drag (never the terminal edge). `position2d` stays the middle of the cavity stack, so nothing inside moves; the rectangle is drawn and bounded about `_centre()`. Code that moves a housing by the middle of its bounds must take off `centre_offset()`. Pitfall: leaving `with point:` fires no callbacks; `move_to` and `auto_arrange._apply_positions` call `_process_callbacks()` afterwards (2026-12-25).

**What can be moved (2026-12-26, user):** cavities and seated terminals cannot (`can_drag` / `can_rotate` False); they move and turn only with their housing. A loose terminal can be moved and turned (rotation steps as a housing's), not resized; its ring is round and the turn is not saved.

**Terminal trace point (2026-12-26):** `pjt_terminals.trace_point2d_id` is where a schematic trace connects: `cylinder_start`, the stub's bracket end, not where the wire attaches. `terminal.py` writes it on build and on every move (`PJTTerminal.place_trace_point2d`). It can lie just outside the housing's rectangle, so traces are bounded by `electrical_trace_handler.trace_box`, not `housing_box`. The name is drawn raised by `_NAME_RAISE`. Traces are `WIDTH_PIXELS` screen pixels wide.\n\n**Handles and clicks (2026-12-26, user):** nothing moves or sizes on a click that misses. A symbol or box acts only on its handles; a housing on its middle handle (move) and the two corner handles away from the terminals (size; its edges no longer drag). A trace or line drags only once selected. A second click on the selected object, or a near miss that lands on its own housing, only deselects (`canvas_schematic/mouse_handler.py`, which also ignores a few pixels of wobble in a click). Every trace piece drags; a connected end stays put and a jog keeps it connected. A shrinking housing keeps half a cavity clear around what is drawn in it, and its label follows the lower right corner.

**Widths (2026-12-26, user):** traces, lines, box outlines, dots and arrow heads are sized in schematic units, never screen pixels, so zoom scales them with the drawing (`electrical_trace.WIDTH`, `electrical_shape.WIDTH_UNIT` per width step).

**Placing a symbol (2026-12-26, user):** while the toolbar's symbol tool is over a housing, a grey preview shows where the click will put it (`electrical_symbol.show_preview`, drawn by the housing's view). The pointer holds the middle of what is drawn (`centre_at`), which for some symbols is not the drawing's origin.

**Symbol line width (2026-12-26, user):** resizing a symbol changes its width and height only; its lines stay as thick as a trace. `get_vbo` builds a mesh per size step with the stroke scaled the other way (`symbols.mesh_at`).

**Rounded boxes (2026-12-26, user):** a box's corner radius is 2% of its shorter side (`electrical_shape.corner_radius`). Boxes are drawn by their own shader (`gl/shaders/box`), which works the corners, dashes and fill out per pixel; no mesh is built. A box's edge can look flat, raised or recessed (`relief` column, the toolbar's Box Edge button): shaded bands beside the border, lit from the top left. Boxes stack in the order they were added, and a fill is multiplied in (`box_fill` color at the fill percentage), so each one darkens what is under it again (2026-12-26, user). Picking still uses the sharp sides. Lines still use the rectangle mesh. Fills and borders are both drawn by the housing, with no depth writes and without lowering the window's alpha; either one left pale lines round boxes (2026-12-26, user).

**Seeing things on dark boxes (2026-12-26, user):** symbols, traces, their dots, lines, arrow heads and the placing preview are drawn by the ink shader (`gl/shaders/ink`), which lightens them per pixel where the box fills under them are dark (`electrical_shape.set_ink`). Box borders and terminal names are not.

**Hover pointers (2026-12-26):** each view's `drag_cursor(x, z)` mirrors what its `handle_interaction` does on a left press (base: move arrows on a selected object; overrides in `housing.py`, `electrical_symbol.py`, `electrical_shape.py`, `electrical_trace.py`, `wire.py`; corner and edge shapes from `resize_handles.py`).

**Pitfall (2026-12-26):** picking (`hit_test_step3`) runs on a different thread from drawing, with nothing between them. Never swap `_position` / `_scale` on a view to draw or test about another point: a resized housing came out detached from its saved position that way. `housing.py` overrides `BaseVar._draw_position` instead and draws its label directly.
