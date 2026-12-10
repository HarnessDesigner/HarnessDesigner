## FILES

#### __init__.py

Package docstring only.

#### ai.py

The AI side (2026-11-21), on the provider-agnostic `plugins/ai` contract only (no Claude / Gemini / Qt): `recommend(plugin, elements, question, store, ask_user, on_done)` opens a Session for a `core_tradeoff` question and returns it. The AI is told the rules (`SYSTEM_RULES`) plus the saved precedents for a similar situation, the candidate layouts as text (sizes and counts only: NO part numbers or row ids), and has four tools: `get_layout`, `filter_layouts` (limits; exact on the non-dominated set), `recall_decisions` and `ask_user` (at most `MAX_QUESTIONS` = 2, blocks the worker thread; the caller supplies it). It answers `{layout, explanation}` (`OUTPUT_SCHEMA`) = a RECOMMENDATION (`Proposal`, with the questions it asked); the AI never decides alone and never computes geometry. The decision store is read ONCE when the Session is built, so the worker thread never touches the database. `on_done` runs on the worker thread exactly once (proposal or error: an out-of-range or unparsable answer is an error). Checked with a fake backend on the real `AIBase` (`D:\harness_designer_tmp\scripts\ai_check.py`); never run against Claude or Gemini.

#### positions.py

`place(layout, diameters) -> {wire id: (x, y)}` (2026-11-21): closed-form places for a solved layout (core cluster, rings that touch the layer inside and are turned half a step per layer, wires in gaps touching the layer's envelope; fillers get none). Stage B's relaxation is NOT built. Checked: no two wires overlap and every wire is inside the outer diameter for every layout of the check cases.

#### rules.py

The rules of concentric twisting as data and small formulas, each citing its source ([STD] MIL-STD-339 Section 600, [DERIVED] the design document, [USER] the user's own rules of 2026-11-21): `CORE_MAX` = 7, the lay ratio range (8-12x, 10x default), Table XXII valley sizes (`valley_factor`), the lay correction `epsilon` (derived curve scaled to the standard's 4.7 % at 10x), `core_envelope` / `core_valleys` of a core cluster, `pair_angle` / `ring_angle` / `ring_fits` (mixed rings, biggest to smallest), `single_size_capacity` (Figure 5), `structural_cap` (Table XXI counts for equal wires) and `lay_direction` (outermost left hand, alternating inward). **Pitfalls:** `FIT_MARGIN` = 0.1 of a wire is applied only to rings of 10 wires or more (smaller rings are exact geometry: six touching wires round one leave nothing to spare); it is the calibration that makes the standard's worked example come out as printed (13 and 34 wires, where the bare formula gives 13.1 and 35.06). Equal wires round an equal-wire core use `structural_cap` exactly, not the formula (the formula is a wire short at 3d). `valley_factor` is the SMALLER of Table XXII and the geometry (the table is up to .02 d too generous at some ring sizes, so a wire placed in a valley really fits).

#### pack.py

The layer-building solver, Stage A (design 8 and 14.8): `solve(elements) -> Result`. Tries every core cluster of 1 to 7 of the largest wires (a cable is ONE wire; a hexagon of 7 equal wires is built as 1 + a ring of 6, once) and, for each layer the wires cannot fill, every way of finishing it: a lay ratio (8-12x) at which the count fits, all the wires into the gaps of the layers inside (all or none), stepping down to smaller wires inside the ring, or fillers (last resort; fillers never go into gaps). Sizes never grow outward. It then drops every layout that another beats on all of (core wires, fillers, rings, outer diameter) and returns the rest; where more than one is left the user decides (`core_tradeoff`, option i = `layouts[i]`). Among same-size layers the wires that break out first go outermost; `branch_grouping` is raised only when size forces an early-breakout wire inside a later one. Computes NO positions (Stage B, the geometry pass, is not built) and writes nothing to a database. Checked with `D:\harness_designer_tmp\scripts\pack_check.py`: the standard's example (3 x .180, 13 x .115, 37 x .058) comes out as printed (core .387 with 3 valley wires, rings of 13 and 34, diameters .617 / .733, lay lengths 3.9 / 6.2 / 7.3, directions L / R / L), equal wires reproduce Table XXI. **Not done:** `direction_exception`, splitting a wire over several (deferred until housings can be marked as plugged into each other), gap capacity for MORE than one wire per gap (one wire per gap, conservative), wiring into the project tables / UI.

#### decisions.py

The decision memory (design 14.4), independent of the database: `DecisionStore(rows, user_id)` records, lists, edits, deletes and forgets decisions, `similar(situation)` finds the closest (same kind only; plain distance on the signature; at most `MAX_PRECEDENTS` = 5, none farther than `MAX_DISTANCE`), `default_for` offers a near-identical one (`NEAR_DISTANCE`) as the default answer (never applied silently), `precedent_text` writes the precedents the AI is shown. `rows` is the `ConcentricDecisionsTable` or `MemoryRows`. Every read and write is for ONE user; another user's rows are never touched. `current_user_id(connector)` reads the user from a freshly generated global row id (works on both backends). Signatures hold wire sizes, counts, kinds and numbers, never part numbers or row ids. Checked with `D:\harness_designer_tmp\scripts\decisions_check.py` (memory rows and a private sqlite file). A decision whose source is `accepted_ai` / `corrected_ai` records an AI recommendation the user accepted / changed; the AI's own questions to the user are saved with kind `ai_question` (signature of the cable).

## FOLDERS

None.
