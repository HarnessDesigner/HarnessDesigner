## FILES

#### __init__.py

Package docstring only; no code. Notes this mirrors `add_handlers.editor_3d`'s own package shape (one module per object type), but only supports a subset: `housing`, `splice`, `terminal`, and `wire`. No `bundle`/`transition`/`bundle_layout`/`wire_layout`/`wire_service_loop` module exists here — those object types have no 2D schematic representation at all (see `harness_designer/objects/objects_schematic/MAP.md` DESIGN NOTES "2D schematic scope": mechanical accessories and routing/grouping types are deliberately excluded from the wiring schematic).

#### electrical_symbol.py / electrical_trace.py

Placing a symbol (follows the pointer, left click leaves it) and drawing a trace (left click starts and adds
waypoints, right click ends). Both are armed on the HOUSING's view, which hands events to any
`AddHandlerBase`. Escape removes what was not finished.

#### housing.py

`Housing` — single-click placement, mirrors `add_handlers.editor_3d.housing.Housing` — floats freely across the schematic's own flat (Y=0) plane instead of the 3D camera's focal plane.

(2026-12-31) After placing, calls `obj3d.request_model()` so a part with no model gets one built.

#### splice.py

`Splice` — wire-snapping placement. The actual wire-fork cut still goes through the wire's real 3D geometry (`handlers.wire_topology.split_wire_at_point`, same as the 3D editor's version) — the schematic click is mapped onto the wire's 3D chord by fractional arc-length along the wire's full 2D polyline. Also holds `closest_point_on_wire_2d`.

#### terminal.py

`Terminal` — cavity-pick placement. Unlike the 3D editor, a schematic terminal has no free position of its own to preview — its `position2d` is only computed once actually seated in a cavity — so nothing meaningfully follows the cursor before a cavity is picked; a click on any eligible empty cavity seats it immediately using the same male/female attach math 3D's Mode 1/2/3 already compute (reused directly).

#### wire.py

`Wire` — interactive placement, ported from `handlers.wire_handler_2d.AddWireHandler2D`. Every session starts pinned to a Terminal or Splice; the user draws the wire PCB-editor style — each left click places an orthogonal (H/V-only) waypoint, hovering a terminal/splice previews the full auto-routed path to it, and a left click on one ends the wire there with the auto-router laying out the rest. A terminal's mandatory exit stub is placed automatically as the first waypoint. Waypoint placement enforces strict orthogonality and blocks a segment that would cut through a housing/splice/note or run parallel too close to another wire — shown as a message at the cursor with the click ignored, rather than a hard error.

## housing_pick.py (not a `## FILES` entry above until this file is reorganised)

`HousingPick` (2026-12-26): the schematic toolbar's armed tool. Stays armed until the main toolbar's select button or another tool is picked; a click in a housing calls `on_pick`, which may return a session that then gets every event until `is_finished`. Not an `AddHandlerBase`: it is set as `canvas.active_handler_obj` itself. Escape (CANCEL) only reaches the session. Every main toolbar change also sends CANCEL, so the toolbar ends the tool from `modeChanged`.

`electrical_shape.py` (boxes and plain lines; tried only off screen): two clicks make a box. A line is level or upright and the next one starts where it ended. Right click or Escape drops only the unfinished one.

**Trace placing (2026-12-26):** left click adds a waypoint; clicking a pin, terminal or trace ends it there; right click or Escape drops the segment following the pointer and keeps the rest (this replaces "right click ends" above). It logs start, waypoint and end, because a report that adding a trace does not work could not be reproduced off screen.

The last waypoint of a trace being added is not fixed until the next click: `_follow` slides it along its segment so it stays in line with the pointer (2026-12-26).
