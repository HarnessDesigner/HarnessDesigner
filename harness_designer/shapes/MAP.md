## FILES

#### __init__.py

`cache_primitives(mainframe, splash=None)` — the startup warm-up pass that pre-generates/caches
every primitive's mesh (and, via `text.build_chars`, every glyph), with progress callbacks
(`_on_glyph_progress`) feeding a splash screen. Since 2026-12-09 it runs on a task thread
with its own GL context (`task_threads.py`), so nothing in it may touch a widget; the splash hands its own updates to
the main thread. The package as a whole holds procedural geometry
generators ported from a small C 3D library — deliberately not built with OCCT, because direct mesh
generation is far faster for primitives than going through a CAD kernel. The shapes that do need
the kernel (`arrow.py`, `square_outline.py`, `cylinder_helix.py`, the glyphs of
`text.py`) get their mesh from `harness_designer/ocp_ops.py`. Most files here follow
one shared pattern: a module-level `create(...)` returning raw `(vertices, normals)` numpy
arrays, and a `create_vbo()` wrapping that into a pooled VBO handler for GL rendering. Five files
in this directory (`square_outline.py`, `disc_ring.py`, `triangle.py`, `text.py`, `mesh_cache.py`)
are not mentioned in CODEBASE_MAP.md's flat `shapes/` file list, which is stale — see each file's
own entry below.

#### arrow.py

The arrow primitive: `create_vbo()` takes the raw mesh from `ocp_ops.build_arrow_mesh`, caches it on
disk (`mesh_cache.py`) and returns a pooled VBO.

#### box.py

Procedural primitive generator exposing `create(...)` (raw mesh data) and `create_vbo()` (pooled
VBO), following this package's shared generator pattern.

#### circle.py

Procedural primitive generator exposing `create(...)` (raw mesh data) and `create_vbo()` (pooled
VBO), following this package's shared generator pattern.

#### cone.py

Procedural primitive generator exposing `create(...)` (raw mesh data) and `create_vbo()` (pooled
VBO), following this package's shared generator pattern.

#### cylinder.py

Procedural primitive generator exposing `create(...)` (raw mesh data) and `create_vbo()` (pooled
VBO), following this package's shared generator pattern.

#### cylinder_helix.py

The wire service loop (a straight lead-in, one turn of helix, a straight lead-out) and its twist
stripe, as two VBOs: `create_vbo()` (the wire; the handler's `data` is the far end of the lead-out,
the second connection point) and `create_stripe_vbo()`. The solids are built by
`ocp_ops.build_service_loop_mesh` / `build_service_loop_stripe_mesh` from this module's constants
(`_WIRE_RADIUS`, `_DIAMETER`, `_LOOP_PITCH`, the stripe's pitch, thickness, arc and the three
segment offsets). `PJTWireServiceLoop.length_mm` (`database/project_db/pjt_wire_service_loop.py`) is
worked out from the loop's numbers (the helix's radius, pitch and height and the two straight
pieces) and has no constants of its own: it works the helix out from the wire diameter and adds the
two tails as `diameter * 2.0`. Change one and change the other.

#### disc_ring.py

An outline/ring-variant (non-solid) primitive generator exposing `create(...)`/`create_vbo()`.
Not listed in CODEBASE_MAP.md's `shapes/` file list (stale). Its `create_vbo` returns a
`NonPooledVBOHandler`, breaking the `PooledVBOHandler` pattern every other primitive in this
package uses — noted but not investigated further; if extending it or copying its structure for a
new shape, check whether that's because disc/ring instances are inherently non-poolable (e.g.
per-instance dimensions too varied to pool) before assuming it's an oversight.

#### generic_housing.py

`create(is_male, pins, rows)` builds the stand-in model of a housing with none of its own from the STL pieces in
`models/housing_pieces/`, with numpy only, and returns `(vertices, faces)` like `model_convert.load_model`.
`cavity_grid(pins, rows)` is the layout rule (`rows` 0 chooses them; never under 3 columns; a short row is centered).
A female gets the clip on top; a male has the columns mirrored and the latch in place of a slice of its top wall.
The pitch and wall numbers at the top of the file must match the pieces.  Faces share a vertex only when they face
the same way, so smooth shading keeps the edges sharp.  `Housing.build_model3d` (the
housing part, `database/global_db/housing.py`) calls it and saves the result (2026-12-31).

#### helix.py

Only `PITCH_MM`, the length of one turn of the stripe wound round a wire. The stripe itself is
drawn by the tube renderer (`objects/mixins/tube.py`); there is no stripe mesh.

#### mesh_cache.py

On-disk cache for generated primitive mesh data — `path(name)`, `load(name, version)`,
`save(name, version, packed, count, aabb, obb, extra=None)`. Versioned by an explicit `version`
int per cached mesh, so a primitive's generation code can bump its own cache format independently
of others. Each cache is one `<appdata>/<name>.hdm` file (the format is in `utils/hdm.py`; a
`<name>.npz` written before it is upgraded in place the first time it is loaded). Not listed in
CODEBASE_MAP.md's `shapes/` file list (stale) despite being substantial
enough (a full mesh disk-cache) to warrant its own bullet there.

#### rectangle.py

Procedural primitive generator exposing `create(...)` (raw mesh data) and `create_vbo()` (pooled
VBO), following this package's shared generator pattern, plus additional `create_based`/
`create_vbo_based` variants.

#### sleeve.py

NEW 2026-11-11 (`SHIELD_SLEEVE_DESIGN.md`): the solder sleeve (cable shield terminator) mesh. Same pattern as `cylinder.py` (`create` / `create_vbo`, pooled VBO `'sleeve'`, built at unit size and scaled by `(D, D, L)`, base-anchored along +Z) but a HOLLOW tube with a wall (`WALL` = 0.10 of the diameter) whose ends taper down to a thin tip (`TAPER`, `TIP`), revolved from `profile()` (outside, top ring, inside, bottom ring, each its own vertices so the edges stay sharp). The winding is made outward by the sign of the enclosed volume. The solder ring seen through the tube is NOT part of it: it is `cylinder.py`, shorter, INSIDE the wall (`RING_DEPTH`; the tube is translucent). `sizes()` gives the drawn length: the catalog length (as supplied) times `RECOVERED_LENGTH` (a sleeve on a cable is shrunk), or, with none, from the cable's diameter (`DEFAULT_LENGTH_BASE_MM` + `DEFAULT_LENGTH_PER_MM` per mm, between `DEFAULT_LENGTH_MIN_MM` and `_MAX_MM`) (user, 2026-11-11: a flat 20 mm was too long). Registered in `cache_primitives`. Mesh checked on numpy (`twist/sleeve_mesh_test.py`: bounds, wall, volume, outward normals, scaling); not drawn in the app.

`PIGTAIL_LENGTH_MM = 150.0` (user, 2026-11-11, from TE's drawings): the lead of a catalog sleeve that comes with one is 150 mm long measured from the MIDDLE of the sleeve; `Cable.add_shield_sleeve` makes it that long and `WireDragMixin._clamp_sleeve_pigtail` does not let a drag make it longer. A pigtail the user adds has no length limit.

#### taper.py

NEW 2026-11-12: a hollow frustum, the 45 degree TAPER a shield wire makes in the schematic from the full wire size down to the thickness of its ring's dashes (user). Same pattern as `cylinder.py` (`create` / `create_vbo`, pooled VBO `'taper'`, base-anchored along +Z, unit size scaled by `(D, D, length)`, built lazily by `objects_schematic/wire.py` `render`, not in `cache_primitives`). `END_RATIO` (0.3) is the far end's part of the base, also the thickness of the ring's dashes (`objects_schematic/splice.py` `SHIELD_DASH_THICKNESS`); `length(diameter)` is the length of the 45 degree taper (the radius changes by as much as the length). Checked on numpy (`twist/taper_test.py`); not drawn in the app.

#### sphere.py

Procedural primitive generator exposing `create(...)` (raw mesh data) and `create_vbo()` (pooled
VBO), following this package's shared generator pattern.

#### square_outline.py

A hollow picture-frame (a unit box with a taller box cut through it along Y):
`create_vbo()` takes the mesh from `ocp_ops.build_box_frame_mesh` on first use and holds it in memory; no disk cache (2026-12-26: it builds in under 25 ms).
Not listed in CODEBASE_MAP.md's `shapes/` file list (stale).

#### symbols.py
The schematic symbols' triangles: reads the SVGs listed by `image/electrical/symbols.json` and builds
them into `<appdata>/electrical_symbols.hdm` (`build_cache`, called from `cache_primitives`), stamped with
the application version and rebuilt when it differs. `load(guid, is_user)` returns a symbol's `(N, 2)`
vertices. `build_user_mesh` scales a user's SVG to fit 100x60 and returns its open line ends. Makes no VBOs and needs no GL context. A changed SVG or `symbols.json` with an unchanged version is
not noticed: delete the cache file. Only `<path>`, `<g>` and `<title>` are understood (`build_mesh` raises on
anything else).

#### text.py

3D text/label geometry — tessellates real font glyphs (`_tessellate_char`, which calls
`ocp_ops.build_text_mesh`; the style and alignment enums are `ocp_ops.FontStyle` / `TextAlign`,
and their integer values are what the database stores) into cached per-glyph VBOs (`_glyph_cache_path`/`_load_glyph_cache`/
`_save_glyph_cache`, `_build_char`, `build_chars` for a full warm-up pass; every glyph is in the one
`glyph_cache.hdm` file, see `utils/hdm.py`), assembled into
words/lines by the `Text` class (`_layout`, `_add_word`, `build_vbos`). Also owns
`_CameraTrackingArena`/`update_camera_tracking` — a billboard-style registry
(`_billboard_matrices`) for text that must always face the camera, with its own growable capacity
arena (`_grow`) separate from `bounds/`'s `ArrayPool`. `geometry/cavity_layout.py` depends on this
file's `Text`/`CHARACTER_HEIGHT`/`TOP_DOWN_TILT` for cavity-number engraving layout — a deliberate,
legitimate exception to the "primitives are not built with OCCT" rule (real font glyphs need the
CAD kernel), not a violation of it. `_font_metrics` reads advance widths and kerning with fontTools
from the file `ocp_ops.font_file_path` returns, the same font OCCT renders with. Not listed in
CODEBASE_MAP.md's `shapes/` file list (stale). `Text.word_draw_data()` (2026-11-14) returns every word's VBO and its offset from the anchor (scaled by the font size, the `local_pos` `render` rotates by the angle), for a caller that places and draws the words itself with `VBOHandlerBase.render_raw` (a word is drawn at `anchor + rotate(angle, offset)` with scale `(size, size, 1)`): the rotation rings use it so a whole ring's 36 labels are placed by array math instead of 36 `Text.render` calls. The protractor labels no longer use `_tracking_angle` or the camera-tracking arena at all. `Text.render` caches the word positions and the composed `local_tilt + angle`, keyed on the raw bytes of position, angle (quaternion and Euler) and scale, because it runs for every label on every frame and adding two angles costs about 0.7 ms (it goes through `Decimal`): never compose angles or build points per draw.

#### torus.py

Procedural primitive generator exposing `create(...)` (raw mesh data) and `create_vbo()` (pooled
VBO), following this package's shared generator pattern.

#### triangle.py

Procedural primitive generator exposing `create(...)`/`create_vbo()`, parameterized by side
lengths/angles (`side_a`/`side_b`/`side_c`/`angle_A`/`angle_B`/`angle_C`) rather than fixed
dimensions, unlike its siblings. Its `create_vbo` additionally takes a `uuid` parameter that none
of the other `create_vbo()` functions in this package take (likely a per-shape cache/identity key
distinguishing differently-shaped triangle instances, given triangles are fully
dimension-parameterized rather than fixed-shape) — confirm its purpose with `dep_trace.py --calls
--name create_vbo` before relying on it. Not listed in CODEBASE_MAP.md's `shapes/` file list
(stale).

#### twisted_path.pyi

Type stub of `twisted_path.pyx`: the signature and return shape of `build_path`.

#### twisted_path.pyx

Hand-written Cython (registered in `builder/cython_build.py`'s `_HAND_WRITTEN_EXTENSIONS`; the `.pyd` is gitignored, build it with the steps in MEMORY.md's "Cython extensions (.pyx)") -- the path building behind `objects_3d/wire.py`'s `_twist_segments`. `build_path(starts, rotations, quats, lengths, joined, bend_radius, rounded, rate, outer_radius, start_phase, bend_step, samples_per_turn, max_rings)` takes a wire's straight segments as float64 arrays and returns, for every piece that is drawn, its position, quaternion, rotation matrix, length, twist phase, the two mitres, the ring count and the input segment it is cut from. It is `twisted_wire.round_bends` + the frame of each chord + `plan` + `ring_count` in one call with no Python object per piece. A chord's frame is the minimal rotation from +Z to its direction (equal to `Wire._rotation_from_direction` to about 1e-7); a piece cut from an input segment keeps that segment's own rotation, so a ribbon's roll survives. The old route made a `Point` and an `Angle` (Decimal-backed) for every chord, which was 69 percent of an 8.1 ms rebuild of a 22-piece wire; `build_path` takes about 0.016 ms for the same wire. The pure-Python `round_bends` / `plan` / `ring_count` in `twisted_wire.py` are its reference, not a fallback: `build_path` was checked against them over 20,000 random bent paths (276,000 pieces, 2026-11-07) with every output equal, and `plan` / `rolled` are still what the ribbon code calls. The epsilons (`_U_TURN`, `_ROUND_MIN`, `_STRAIGHT`) are copies of `twisted_wire`'s and the tunables are passed in: change the maths in one place and change the other with it.

#### twisted_wire.py

**Any conductor count (2026-11-05):** `profile` packs 2 to any number of equal conductors (ring up to 5; from 6, conductor 0 in the centre and the rest around it on a ring up to 9, else in stranded layers). **Lay length is clamped (2026-11-05):** `rate_for(tpi, outer_diameter)` is the rate a cable is drawn with (`Wire._build_twist` calls it, not `rate_from_tpi`): the lay length is never shorter than `MIN_LAY_DIAMETERS` (8) cable diameters. The catalogue gives most pairs a flat TPI of 1.0 whatever their size, so a thick pair (the 6.3 mm 12 AWG M27500 pair is 4 diameters per turn) was drawn as a steep, swollen, pinched helix; thin pairs are 12+ diameters per turn at 1 TPI and are unchanged. NOT a mesh generator (NEW 2026-11-05): the maths and the draw call of a twisted pair / triple (`TWISTED_WIRE_DESIGN.md` sections 5 and 7). `profile(count, outer_diameter)` gives each conductor's circle in the cable's cross-section; `plan(rotations, lengths, joined, rate, outer_radius)` works out, for the segments of a bent wire, the twist phase carried across each joint (parallel transport) and the mitre that closes the outside of the bend; `ring_count` sizes a segment's tube. There is no draw call here any more: `TwistedTube` (`TUBE.draw`, `TUBE.draw_pooled`) was removed 2026-11-08 with the per-piece and per-wire draws; `gl/wire_batch.py` draws every tube of a frame with one call and `gl/shaders/faces/vertex.vert` makes every vertex from `gl_VertexID`. `SIDES` must equal `TWIST_SIDES` in that shader. Checked 2026-11-05 with throwaway scripts (offscreen GL render through the real `FacesProgram`, and a numeric copy of the shader maths over 2000 random bends of 5-150 degrees: the end ring of a segment and the start ring of the next agree to 1e-13 mm); the app itself was not run. **Ribbon / jacketed (2026-11-06, step 4):** `ribbon_pitch` / `insulated_diameter` (the catalogue gives no pitch: the smallest of `RIBBON_PITCHES` that holds the bare conductor plus `INSULATION_MM`), `ribbon_profile(count, pitch)` (a row of touching circles across X, pin 1 at -X, the web not drawn), `jacket_diameter(count, insulated)` (the diameter that holds the conductors, for a jacketed part with no `od_mm`) and `rolled(rotation, phase)`; `plan` takes a `start_phase` (the ribbon's roll; rate 0). A ribbon goes through the same shader as a twisted pair with rate 0. Checked offscreen (straight and bent, 12 conductors). **Rounded bends (2026-11-07):** `round_bends(starts, directions, lengths, joined, radius)` replaces each corner between joined segments with a tangent arc drawn as chords of `BEND_STEP` (10 degrees) at a radius of `BEND_RADIUS_DIAMETERS` (1 since 2026-11-07, was 4) diameters of the wire or of the whole cable (never of one conductor in it), cutting the neighbouring segments back (a corner takes at most half of each of its two segments, so on short segments the arc is tighter; a U-turn and a corner at a break in the chain stay corners). It returns `BendPiece`s (`source` = the input segment a straight piece is cut from, -1 for a chord) that `plan` then takes in place of the raw segments, so the mitre only ever closes a gap of at most 10 degrees (3 mm fade for a raw 90 degree corner at 3 mm OD, 0.26 mm rounded). Applies to every look but a ribbon's (`_TwistLook.rounded`): a twisted cable, and a single wire drawn through the twist mode; a ribbon is not rounded. The rounding is done by `twisted_path.build_path` now. 

`symbols.display_name(name)` (2026-12-25): the name a symbol is listed under, title cased with the acronyms of the supplied names in capitals (`_ACRONYMS`; add to it when a new supplied symbol brings one). A word typed with a capital is left alone.

`triangle.create_head_vbo()` (2026-12-26): unit arrow head, tip at the origin along +X, used by schematic lines.
