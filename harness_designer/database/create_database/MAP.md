## FILES

#### __init__.py

Package init for `create_database`; no real logic of its own. This package is the DDL/seed layer: one file per table, plural names (mirroring `global_db`'s singular / `project_db`'s `pjt_`-prefixed names for the same entity — see `database/MAP.md`'s "same-name modules" note). Each module defines its table's schema as a module-level `SQLTable` object (e.g. `pjt_table = _con.SQLTable(...)` in a `pjt_*`-backed module) built from `db_connectors`' `SQLField`/`SQLTable` helpers, plus `is_ok()`/`add_to_db()`/`update_fields()`-style functions that the owning table class's `_table_needs_update`/`_add_table_to_db`/`_update_table_in_db` call, and (for `global_db`-backed tables) `add_<entity>`/`add_<entity>s`/`add_records` seeding functions. Every `add_records` now just raises `NotImplementedError` (2026-10-26; nothing seeds from these any more, see `MEMORY.md`) except `settings.add_records` and the four `ip_*.add_records`, which `global_db/setting.py` and `global_db/ip/` still call from `_add_table_to_db`. Function signatures and docstrings in this folder follow one layout (the reference is `accessories.py`; the rules are in `MEMORY.md`).

#### accessories.py

DDL/seed for the `accessories` global-catalog table (connector accessories not covered by a dedicated table of their own). Extended for the Molex scraper import with `add_json_records`, called from `build_database.py` in the sibling `harness_designer_database` repo.

#### adhesives.py

DDL/seed for the `adhesives` global-catalog table.

#### app_users.py

DDL/seed for the `app_users` table; unused (mirrors `global_db/app_users.py`, also unused).

#### boots.py

DDL/seed for the `boots` global-catalog table.

#### bundle_cover_layouts.py

DDL/seed for `pjt_bundle_cover_layouts`, the per-project placement rows for a bundle cover.

#### bundle_cables.py

Schema for `pjt_bundle_cables` (2026-12-27): one row per cable per bundle (`bundle_id`, `cable_id`, `layer_id` nullable, `point2d_id`, `idx`). It imports `cables` first so the schema walk has `pjt_cables` before this table. An existing database gets the table on start. Not mirrored in the sibling `harness_designer_database` repo.

#### bundle_covers.py

DDL/seed for the `bundle_covers` global-catalog table (heat-shrink tubing and similar bundle-wrap parts).

#### bundle_paths.py

Schema for `pjt_bundle_paths` — one row per interior waypoint per bundle (`bundle_id`, `idx`, exactly one of `point3d_id`/`point_pegboard_id`, no schematic equivalent since bundles are never shown in schematic). NEW 2026-09-26, untested. NOT yet mirrored in the sibling `harness_designer_database` repo's `builder/create_database/`, which has already drifted (missing this file entirely, along with `wire_layouts.py`/`points_pegboard.py`).

#### cable_conductors.py

Schema for `pjt_cable_conductors` (NEW 2026-11-05): one row per conductor of a placed cable, plus one for its shielding (`is_shield`; the catalog has no shield row). Every column of `pjt_wires` under the same name (so `PJTCableConductor` can subclass `PJTWire`), plus `cable_id`, `idx`, `is_shield`, `conductor_id` (the catalog `wire_conductors` row it IS; NULL for a shield), the per-end split points (`start_`/`stop_split_point3d_id`, `..._split_point_pegboard_id`) and the per-end fan-out place (`start_order`, `stop_order`). **It holds no copy of the conductor's own values (2026-11-06):** colour, stripe, materials, size, strands, `od_mm` and `resistance_1km` are the catalog row's (edits are made to the part, globally), so those columns of the first version are gone (a project made then keeps them, unused). Design: `TWISTED_WIRE_DESIGN.md` section 8a. Not mirrored in the database repo (a project table).

#### cables.py

Schema for `pjt_cables` (NEW 2026-11-05): a placed cable, i.e. a wire part that is shielded or has more than one conductor. Mirrors `pjt_wires` for position, route and visibility (3D and peg board only, no schematic, like a bundle), with no `circuit_id` (a circuit contains the conductors) and `start_split_mm` / `stop_split_mm` (0.0 = that end is not split). Imports `transition_branches` before `wires` on purpose: the schema walk (`pjt_bases._schema_dependency_order`) imports this package alphabetically and reaches this module before anything has loaded `transitions` / `transition_branches`, which only import cleanly in that order. `roll_deg` added 2026-11-06 (a ribbon's roll about its length; `update_fields` adds it to an existing project). `bg_color` added 2026-11-11 (nullable INTEGER, `0xRRGGBB`): the background colour of the cable's rows in the peg-board wire tables, chosen once and stored (`PJTCablesTable.next_bg_color`, used by `insert` and by `PJTCable.bg_color` for a cable that has none); `update_fields` adds it to an existing project.

**Solder sleeves (2026-11-11, `SHIELD_SLEEVE_DESIGN.md`):** `start_shield_splice_id` / `stop_shield_splice_id` (UUID, default NULL, FK to `pjt_splices`, `ON DELETE SET DEFAULT`): the solder sleeve (a splice) that finishes the shield at that end of a shielded cable; `update_fields` adds them to an existing project (scratch SQLite check). Imports `splices` for the reference.

**Clipped shield (user, 2026-11-11):** `shield_clipped` (INTEGER NOT NULL DEFAULT 0): which ends of a shielded cable have the shield clipped off, 0 = neither, 1 = the start end, 2 = the stop end, 3 = both. `update_fields` adds it to an existing project (every cable gets 0). Stand-in test `twist/clip_column_test.py`.

**Shield ring (2026-11-12):** `pjt_splices.ring_size` (REAL, 0 = not placed), `ring_dir` (INTEGER 0 +X, 1 +Z, 2 -X, 3 -Z) and `ring_hard` (INTEGER) hold the dashed ellipse of a solder sleeve in the schematic (see `wire_routing/shield_ring.py`); the connected narrow end is the splice's own `point2d_id`. `update_fields` adds them to an existing project.

#### concentric_decisions.py

DDL for the `concentric_decisions` GLOBAL table (2026-11-21): one row per question the user answered about a concentric-twist layout (kind, JSON signature, situation, question, options, answer, reason, source, rules version, created, and `user_id`). NOT keyed to a project, created by the application itself on first run (like `resource_state`), NOT part of the downloaded catalog build (it is the user's data: do not mirror it into the sibling `harness_designer_database` repo). On MySQL every read filters on the user. See `CONCENTRIC_TWIST_DESIGN.md` section 14.

#### project_plugins.py

`pjt_project_plugins` (2026-11-22): one row per plugin a project lists: `plugin_id` (GUID text), `name`, `version`, `required`. No project column: the row id carries the project, like every `pjt_*` table.

#### wires.py (cable_conductor_id)

`pjt_wires` has a nullable `cable_conductor_id` (2026-11-05): set on a wire that is a LEAD of a cable conductor; no reference (`cable_conductors.py` imports this module).

#### cable_paths.py

Schema for `pjt_cable_paths` (NEW 2026-11-05): a placed cable's route, one row per interior waypoint per view, the same columns as `pjt_wire_paths` (the column is still named `wire_id`, so the inherited code works; it holds a cable's id). A table of its own so that nothing that follows a wire's route and then looks the id up in `pjt_wires` meets a cable's id (a waypoint's marker, a bundle's wires, the peg-board rope pull). `PJTCablePathsTable` subclasses `PJTWirePathsTable`.

#### cads.py

DDL/seed for the `cads` file/resource table (CAD file attachments for catalog parts).

#### cavities.py

DDL/seed for the `cavities` global-catalog table. Its position column defaults to `'"[0.0, 0.0, 0.0]"'` (a world-origin default, never NULL) — the intended pattern for a column that can never legitimately be `None`; contrast `models3d.py`'s `point3d` column, which defaults to `'NULL'`. `compat_terminals` holds the part numbers of the terminals set for a cavity, separated by ", "; the sibling `harness_designer_database` builder declares the same column.

#### cavity_locks.py

DDL/seed for the `cavity_locks` global-catalog table.

#### circuits.py

DDL/seed for `pjt_circuits`, per-project circuit records. `return_type` (int, default 0) holds `circuit_solver.ReturnType`: 0 = chassis return (not modelled), 1 = mirrored.

#### colors.py

DDL/seed for the `colors` global lookup table.

#### concentric_layers.py

DDL/seed for `pjt_concentric_layers`, per-project concentric-cable layer rows. `lay_ratio`, `lay_length`, `lay_direction` columns (2026-11-21), written by the layer solver's re-pack (0 / empty until one ran).

#### concentric_wires.py

DDL/seed for `pjt_concentric_wires`, per-project concentric-cable wire-membership rows.

#### concentrics.py

DDL/seed for `pjt_concentrics`, per-project concentric-cable group rows. A row is attached to a bundle, to a transition branch, or -- when a bundle and a transition branch are connected -- to BOTH (they share the one row and the one `pjt_pegboard_sections` widget), so `bundle_id` and `transition_branch_id` are both nullable (`bundle_id` was NOT NULL until 2026-10-25, which made `handlers.transition_handler._create_branch_concentric`'s `insert(None, branch_id)` impossible); that at least one of them is set is not enforced in SQL or in `PJTConcentricsTable.insert`. PITFALL: `SQLTable.update_fields` only ADDS missing columns, so a project database created before the 2026-10-25 change keeps `bundle_id NOT NULL` until it is re-created. Concentric design: `CONCENTRIC_TWIST_DESIGN.md` (repo root).

#### covers.py

DDL/seed for the `covers` global-catalog table.

#### cpa_lock_types.py

DDL/seed for the `cpa_lock_types` global lookup table.

#### cpa_locks.py

DDL/seed for the `cpa_locks` global-catalog table.

#### datasheets.py

DDL/seed for the `datasheets` file/resource table.

#### deratings.py

DDL for the `deratings` global-catalog table (NEW 2026-10-24): a manufacturer's derating table for one terminal, wire or splice, one row per row of that table. Exactly one of `terminal_id`/`wire_id`/`splice_id` is set (enforced in `DeratingsTable.insert`, not in SQL), `idx` is the row's place in its part's table, and the rest are the table's own columns, each NULL when unused: `ambient_temp_c`, `conductor_count` (a bundling row), `max_amps`, `derating_factor` (a row needs one of the last two). `add_indexes(table)` indexes the three part columns on SQLite (a foreign key is not indexed there; MySQL's is); it is safe to run on every start and quiet on a database that cannot be written to. The COLUMNS ARE A PROPOSAL the user has not confirmed. Mirrored 2026-10-24 in the sibling `harness_designer_database` repo (`builder/create_database/deratings.py`, in `TABLE_MODULES` of `builder/build_database.py`, with its own `add_indexes(con)`); keep the two aligned. Nothing populates the table (there is no source data), so a built database has it empty, and a database built before this has no such table until the app creates it at start. Importing this module imports the schema of terminals, wires and splices, and `transitions`/`transition_branches` here only import cleanly when `transition_branches` goes first (an existing cycle), so import it late, after the part tables exist, the way `global_db/derating.py` does.

#### directions.py

DDL/seed for the `directions` global lookup table — one of the `NOT NULL` lookup-FK targets that gets referenced by an all-zero NIL id when the source seed data had none (see `housings.py` for the full convention).

#### families.py

DDL/seed for the `families` global lookup table — same NIL-id caveat as `directions.py`; a part's family/series choices are keyed off its manufacturer, so the corresponding editor controls are disabled when unset rather than showing an empty picker.

#### file_types.py

DDL/seed for the `file_types` lookup table, used by the generic file/resource tables (`datasheets.py`, `images.py`, `cads.py`, `models3d.py`).

#### genders.py

DDL/seed for the `genders` global lookup table — same NIL-id caveat as `directions.py`.

#### housings.py

DDL/seed for the `housings` global-catalog table, the largest/most-referenced catalog table. Its `NOT NULL` lookup FK columns (`direction_id`, `gender_id`, `family_id`, `series_id`, `cavity_lock_id`, `mfg_id`, `color_id`, ...) default to the all-zero NIL UUID (`id_generator.NIL_UUID`) when the source seed data had no value, and the referenced lookup table has no row for it. Verified against the live `harness_designer.db`: e.g. 3,400 of 46,665 housings have a NIL `direction_id`, 65 a NIL `gender_id`, 8,466 a NIL `family_id`, 16,069 a NIL `series_id`, 40,712 a NIL `cavity_lock_id`. The matching reference-mixin property returns `None` for a NIL id instead of crashing (`global_db/mixins/base.py`'s `NIL_ID`; it used to raise `IndexError` in `NameMixin.name`), and the matching `*Control.set_obj` shows blanks for `None`. Converted so far: direction, gender, cavity_lock, family, series, manufacturer, min_temp/max_temp. NOT yet converted: material, protection, color, and the `cpa_lock_type`/`ip_rating`/`stripe_color`-style references that live outside `global_db/mixins/`.

#### images.py

DDL/seed for the `images` file/resource table.

#### ip_fluids.py

DDL/seed for the `ip_fluids` table — one of the four IP (ingress protection) rating tables; an IP rating is composed of separate fluid/solid/supplementary sub-ratings rather than one flat lookup (see `global_db/ip/MAP.md`).

#### ip_ratings.py

DDL/seed for the `ip_ratings` table, the composite row referencing `ip_fluids`/`ip_solids`/`ip_supps`.

#### ip_solids.py

DDL/seed for the `ip_solids` table — the solid-ingress sub-rating (see `ip_fluids.py`).

#### ip_supps.py

DDL/seed for the `ip_supps` table — the supplementary sub-rating (see `ip_fluids.py`).

#### manufacturers.py

DDL/seed for the `manufacturers` global lookup table — converted to the NIL-id → `None` convention (see `housings.py`).

#### materials.py

DDL/seed for the `materials` global lookup table — NOT yet converted to the NIL-id → `None` convention (see `housings.py`).

#### models3d.py

DDL/seed for the `models3d` file/resource table (3D model storage). Its `point3d` column defaults to `'NULL'` — unlike `cavities.py`'s position column, this is the one accepted exception: `angle3d`/`quat3d` NULL on this table is meaningful (it triggers the part-orientation dialog on first download), so these should not be defaulted away the way an ordinary position column would be.

#### notes.py

DDL/seed for `pjt_notes`, per-project free-floating note rows.

#### pegboard_sections.py

DDL for `pjt_pegboard_sections` (NEW 2026-10-25): the placement of a concentric-twist cross-section widget (`ui/concentric_section/`) on the Peg Board, drawn into a buffer and shown as a GL texture the same way the floating wire tables are. Columns: `concentric_id` (UNIQUE, NOT NULL -- exactly ONE widget per concentric, so a connected bundle and transition branch, which share one concentric, share one widget), `point_pegboard_id` (the widget's CENTER; unlike `pegboard_tables.py` this row OWNS its own `pjt_points_pegboard` row rather than sharing an anchor's), `size` (`str((width, height))` in world mm, same convention as `pegboard_tables.size`) and `is_visible_pegboard`. What the widget is attached to is not stored here -- it is whatever the concentric's `bundle_id` / `transition_branch_id` point at. No facade object or GL code reads this table yet.

#### pegboard_tables.py

DDL/seed for `pjt_pegboard_tables`, the Excel-like data-table-overlay rows for the Peg Board Editor (one row per anchor — housing, bundle, or transition — that has a floating wire table). The row's own `position_pegboard` point is deliberately the SAME `pjt_points_pegboard` row as the owning anchor's own `table_point_peg_id` (see `project_db/mixins/table_position_peg.py`), not a fresh point of its own, so the table and its anchor can be found from each other by equality lookup without a forward FK on either side.

#### platings.py

DDL/seed for the `platings` global lookup table.

#### points2d.py

Schema for `pjt_points2d`. As of 2026-09-24 has a real `z` column; `x`/`y`/`z` map 1:1 to `Point`'s own axes (the schematic plane is X/Z, so a schematic point's `y` is always `0.0`). Before that date the table's "y" column actually held what callers treated as the Z axis, and reading `.y` off a 2D `Point` silently zeroed it — fixed by adding the real `z` column plus a one-time in-place migration in `PJTPoints2DTable._update_table_in_db` (adds `z` with default 0.0, then backfills `z = y, y = 0.0`, only when `z` was missing) so old rows read back the same position. The mirror schema in the sibling `harness_designer_database` repo got the same column.

#### points3d.py

Schema for `pjt_points3d`, the real 3D waypoint/anchor-position table — same singleton/attach/clone/self-heal lifecycle as `points_pegboard.py`'s `pjt_points_pegboard`, distinguished by a 2-byte `b'3d'` `Point.db_id` clone-detection suffix.

#### points_pegboard.py

Schema for `pjt_points_pegboard` — same x/y/z + `parent_point_id` shape as `points3d.py`/`points2d.py`, distinguished by an 8-byte `b'pegboard'` `Point.db_id` clone-detection suffix (vs. `points3d.py`'s 2-byte `b'3d'`). Its `wire_id`/`bundle_id`/`idx` waypoint-tag columns were REMOVED 2026-09-26 (a point is now pure geometry; waypoint order/ownership moved to `pjt_wire_paths`/`pjt_bundle_paths`) — existing project databases still carry those old, now-unused columns from before the migration.

#### projects.py

DDL/seed for the `projects` table (project-row/app-wide metadata, one row per project).

#### protections.py

DDL/seed for the `protections` global lookup table — NOT yet converted to the NIL-id → `None` convention (see `housings.py`).

#### resource_state.py

DDL/seed for the `resource_state` global table; the app creates it itself on first run if missing, and it starts empty.

#### seal_types.py

DDL/seed for the `seal_types` global lookup table.

#### seals.py

DDL/seed for the `seals` global-catalog table.

#### series.py

DDL/seed for the `series` global lookup table — same NIL-id caveat as `families.py` (converted, control disabled when unset).

#### settings.py

DDL/seed for the `settings` project-row/app-wide table.

#### shapes.py

DDL/seed for the `shapes` global lookup table.

#### electrical_trace_paths.py
`pjt_electrical_trace_paths` (`pjt_table`), `add_pjt_electrical_trace_path()`.

#### electrical_traces.py
`pjt_electrical_traces` (`pjt_table`), `add_pjt_electrical_trace()`.

#### electrical_symbol_pins.py
`electrical_symbol_pins` (`table`) and `pjt_electrical_symbol_pins` (`pjt_table`): `add_records()` adds the
pins of supplied symbols that have none, via `add_electrical_symbol_pins()` / `add_electrical_symbol_pin()`;
`add_pjt_electrical_symbol_pin()`.

#### electrical_symbols.py
`electrical_symbols` (`table`) and the project table `pjt_electrical_symbols` (`pjt_table`): `add_records()`,
`add_electrical_symbols()`, `add_electrical_symbol()` (returns the existing row for a known `guid`),
`get_electrical_symbol_id()`, `add_pjt_electrical_symbol()`. `data_path` is `image/electrical`. Existing rows
are never changed. The global tables are made by the app and are not part of the catalog build.

#### splice_types.py

DDL/seed for the `splice_types` global lookup table.

#### splices.py

DDL/seed for the `splices` global-catalog table. Its project table `pjt_splices` has a nullable `operating_temp` (degrees Celsius, NULL = not set), added 2026-10-24 on the project side only: the global parts database is built by the sibling repo, so nothing global changed.

#### temperatures.py

DDL/seed for the `temperatures` global lookup table — converted to the NIL-id → `None` convention (`min_temp`/`max_temp`, see `housings.py`).

#### terminals.py

DDL/seed for the `terminals` global-catalog table. Its project table `pjt_terminals` has a nullable `operating_temp` (degrees Celsius, NULL = not set), added 2026-10-24 on the project side only: the global parts database is built by the sibling repo, so nothing global changed. It also has `load_type` (int, default 0 = resistive).

#### tpa_locks.py

DDL/seed for the `tpa_locks` global-catalog table.

#### transition_branches.py

DDL/seed for the `transition_branches` global-catalog table. Has a confirmed `branches` off-by-one data bug (`global_db/transition.py`; see `TRANSITION_DESIGN.md`) and 5 catalog rows with a stray `bulb_offset` on the wrong branch.

#### transition_series.py

DDL/seed for the `transition_series` global lookup table.

#### transitions.py

DDL/seed for the `transitions` global-catalog table. Has 9 confirmed blank catalog rows (see `TRANSITION_DESIGN.md`).

#### used_parts.py

DDL/seed for the `used_parts` history table — tracks which accessory parts (cover/terminal/tpa_lock/cpa_lock, all nullable FKs, `ON DELETE CASCADE`) have previously been used with a given housing (`housing_id`, not-null FK, `ON DELETE CASCADE`). A history table, not a placeable part type.

#### wire_layouts.py

Schema for `pjt_wire_layouts`, the per-view wire-waypoint placement rows backing `objects/wire_layout.py`'s `WireLayout`.

#### wire_conductors.py

DDL for the `wire_conductors` global-catalog table (NEW 2026-11-03): one row per INDIVIDUAL conductor inside a multi-conductor wire. `wires` keeps describing the outside of the cable (jacket colour, overall size, shielding, `tpi`); this table describes each conductor inside it. Nothing is unique except `id`. Columns: `wire_id` (the cable), `idx` (position in the cable, from 0), `color_id`, `stripe_color_id` (both default to the "no color" id, `id_generator.NO_COLOR_UUID`), `core_material_id` (a plating), `material_id` (insulation), `wire_size_dia` / `wire_size_cross` / `wire_size_awg`, `strands`, `od_mm` (over the conductor's own insulation) and `resistance_1km`. `add_indexes(table)` indexes `wire_id` on SQLite. A cable HAS an outer jacket when its `wires.color_id` is not the "no color" id. Mirrored in the sibling `harness_designer_database` repo (`builder/create_database/wire_conductors.py`, seeded from the per-model files in `Universal/wire_conductors/`, written by `scripts/wire_builder.py` next to the wires in `Universal/wires/`); keep the two aligned. Importing this module imports the wires schema, so import it late, the way `global_db/wire_conductor.py` does. Design: `TWISTED_WIRE_DESIGN.md` (repo root).

#### wire_markers.py

DDL/seed for the `wire_markers` global-catalog table.

#### wire_paths.py

Schema for `pjt_wire_paths` — one row per interior waypoint per wire per view (`wire_id`, `idx`, exactly one of `point3d_id`/`point_pegboard_id`/`point2d_id`, plus optional `bundle_id`/`concentric_id`/`transition_id`/`transition_branch_id` tags; a wire's start/stop stay columns on `pjt_wires` itself). NEW 2026-09-26, untested. NOT yet mirrored in the sibling `harness_designer_database` repo's `builder/create_database/`, same drift warning as `bundle_paths.py`.

#### wire_service_loops.py

DDL/seed for the `wire_service_loops` global-catalog table. Its project table `pjt_wire_service_loops` has a nullable `operating_temp` (degrees Celsius, NULL = not set), added 2026-10-24 on the project side only: the global parts database is built by the sibling repo, so nothing global changed.

#### wire_types.py

Schema, default rows ("Wire" is the nil-UUID default row, plus "Coaxial"/"Ribbon") and `get_wire_type_id()` for the `wire_types` lookup table; `wires.py` has the matching `wire_type_id` column and `add_wire(wire_type=...)`. Mirrored in the sibling `harness_designer_database` repo (`builder/create_database/wire_types.py`, seeded from `Universal/wire_types.json`) — unlike `wire_paths.py`/`bundle_paths.py` above, this one IS kept in sync there.

#### wires.py

DDL/seed for the `wires` global-catalog table; has the `wire_type_id` column matching `wire_types.py` and `add_wire(wire_type=...)`. Its project table `pjt_wires` has a nullable `operating_temp` (degrees Celsius, NULL = not set), added 2026-10-24 on the project side only: the global parts database is built by the sibling repo, so nothing global changed. Only the SCHEMA matters here: its `color_id` and `stripe_color_id` column defaults are the "no color" id (`id_generator.NO_COLOR_UUID`), not the nil id (Black), to match the catalog the sibling repo builds; a "no color" `color_id` means the cable has no outer jacket (2026-11-03). `add_wire` here is dead seeding code and was left alone: the catalog is generated only in the `harness_designer_database` repo. The individual conductors of a multi-conductor wire are in `wire_conductors.py`.

## DESIGN NOTES

#### The `add_<part>` and lookup functions mirror the database builder (user, 2026-11-27)
The `harness_designer_database` repository (`builder/create_database/`) is the most up to date: the functions here that insert parts and resolve lookup names are written to behave like its ones. Compare with it before relying on or changing one. The builder loads most tables through its `add_records`, not through `add_<part>`, so read both (it has no `add_housing` at all). Kept different on purpose, because the application runs against a live database: row ids come from `generate_global_row_id` (the builder's static ids come from its own ledger), the lookup helpers commit and keep no cache, and `get_image_id` / `get_cad_id` / `get_datasheet_id` / `get_model3d_id` still take a local file (the builder skips local paths; here the file is moved into the application's resource folder, which `global_db`'s table `insert` methods use). The `pjt_*` project tables are the application's own and are newer here.

Lasting rules and design notes moved here from the repo-root `MEMORY.md` on 2026-11-01 and trimmed the
same day: bug-fix narratives were dropped (git history has them), keeping only what still constrains
the code. Point-in-time -- verify claims against the current code before relying on them.

#### `database/create_database/` function layout (user, 2026-10-26; applied to that folder only)
`accessories.py` is the reference. Every function in the folder follows these rules (a one-off script did the conversion; rerun-safe, it re-flows from the parsed parameters):
- Signature wrapping: pack parameters onto lines aligned just after the `(`, up to 83 columns (the user said "as close to 80 as possible, a few over is fine"; 83 matched the reference, 86 did not). A trailing `# NOQA` does not count toward the width.
- If a parameter (or the last parameter plus `) -> ret:`) cannot fit when aligned after the `(`, switch to one parameter per line at a 4-space indent, no trailing comma, and `) -> ret:` on its own line (same shape as `add_handlers/editor_3d/seal.py`). Two functions use it: `manufacturers.inspect_mfg_fam_series`, `transition_branches.add_transition_branch`.
- A signature that spans several lines is followed by one blank line, before the docstring (or before the body when there is no docstring). A one-line signature has none.
- Docstring: `"""` alone on its first and last line, one blank line after it. `:param x:` and its `:type x:` are a pair; one blank line between pairs and before `:returns:`/`:rtype:`. `:type`/`:rtype:` are the signature's annotation text with the quotes removed (`_connector_base.ConnectorBase`, `str | None`). Hand-written `:type` text is kept; `Return value. UNKNOWN details.` descriptions are still there (43 of them) because only the types were asked for.
- `from ... import splash as _splash` is now `from ... import splash_screen as _splash_screen`, and `"_splash.Splash"` is `"_splash_screen.Splash"`.
- `add_records` that is dead: body is `raise NotImplementedError` and every line of its signature ends in `# NOQA` (PyCharm's unused-parameter inspection).
- Table definitions (`_con.SQLTable(...)` and its `*Field(...)` calls): continuation lines line up with the character after the innermost open bracket (the `references=` line and the `SQLFieldReference` arguments below it each needed one more space).
- NOT part of the rules, though the reference changed them by hand: re-wrapping long `con.execute(...)` calls in bodies, and removing two stray blank lines inside the `accessories` table. Function bodies were not reflowed.

`electrical_shapes.py` (NEW 2026-12-25, boxes and plain lines in the schematic; tried only off screen): the `pjt_electrical_shapes` table. One table for both, told apart by `kind` (0 line, 1 box); `outline` 0 none, 1 dotted, 2 dashed, 3 solid.
