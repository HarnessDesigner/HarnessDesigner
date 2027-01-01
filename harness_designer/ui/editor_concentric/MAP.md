## FILES

#### __init__.py

Re-exports `EditorConcentric`.

#### editor_concentric.py

`EditorConcentric` (the dock, object name `editor_concentric`, title 'Concentric Editor', tabbed with the 3D editor) and `EditorConcentricPanel`: a 'Harness' tab and one `SectionSheet` per bundle (tab marked when the section has errors), "Re-pack the harness with AI..." and "Refresh". `load_project(ptables | None)`. When it is shown the panel reads the open sheet again, and rebuilds if bundles were added or deleted; it does not follow edits made in other editors while it stays visible (press Refresh), except the cable menu's Add to / Remove from Bundle, which calls `reload_shown`.

#### sheet.py

`SectionSheet(mainframe, ptables, bundle_id, parent)`: the header and its problems, a `LayerBox` per layer (wire count, sizes, start and end diameter, lay direction and length, filler buttons, faults, its table), the unplaced and stray wires, the section drawing, and "Re-pack with AI..." / "Re-pack by the rules...". Every change goes through `move_keys` or a small handler, is written with `concentric_edit_handler.save` and reloads the sheet. A key is a wire's or a cable's id, or `('filler', layer)`. "Add a cable..." and the row menu's "Remove this cable from the bundle" (2026-12-27) manage cables. **Pitfall:** `rebuild` replaces every sheet, so do not hold a sheet across it.

Adding or removing a cable here goes through `ui/cable_bundle_menu.put_in_bundle` / `take_out_of_bundle` (2026-12-27), so an added cable is hidden in 3D as from its own menu.

#### layer_table.py

`LayerTable` (one layer's rows; drag and drop between tables; right-click a header for "Edit columns...") and `DropZone`. **Pitfall:** a drop sets `IgnoreAction` so the source table does not remove its own rows; the sheet refills the tables.

#### section_graphic.py

`SectionGraphic`: the cross-section to scale, with the cover as a dashed circle. Click selects, a click on a ring focuses that layer, dragging a wire to another ring (or outside, `NEW_LAYER`) moves it, right-click opens the same menu as the tables.

#### harness_view.py

`HarnessView`: the harness as laid out on the peg board; bundle colour says laid out / not / has problems; a click opens the bundle's sheet.

#### columns.py

The data the tables can show: the peg-board wire table's columns (`pegboard_table/column_defs.py`) plus From, To, length in section, wire length, current and temperature. Chosen columns are kept in `Config.concentric_editor.columns`. **Pitfall:** a colour id of nil is Black; "no colour" is `id_generator.NO_COLOR_UUID`.

## FOLDERS

None.
