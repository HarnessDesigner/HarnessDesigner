## FILES

#### __init__.py

Re-exports the module as `_housing_editor` only; no public symbols of its own.

#### accessory_obj.py

`HousingAccessory(ObjectBase)` + `HousingAccessory3D` -- this dialog's own accessory wrapper, paired with `housing_obj.py` the same way `cavity_obj.py` pairs with cavities.

#### accessory_panel.py

`AccessoryPanel(QTabWidget)` -- the per-accessory property tab.

#### analysis_panel.py

`AnalysisItem` (one detected/pending cavity) and `EditPanel` (the name/shape/radius/half-w/half-h/length editor for the cavity-preview tree's selected item).

#### cavity_obj.py

`Cavity(ObjectBase)` + `Cavity3D` -- this dialog's own cavity wrapper, paired with `housing_obj.py`. `compat_part_numbers` reads and writes the cavity's stored terminal list. `Cavity3D` scales its shape by its own point, never the catalog cavity's `scale` point: a round shape is scaled by the radius, and writing that into the catalog point saved half the diameter as the width. Its width/height/length setters and `apply_analysis` then bring the catalog point back in step (`_sync_catalog_scale`), because the catalog's dimension setters do not move it and other views scale by it.

#### cavity_paint_dialog.py

`CavityPaintDialog(QtWidgets.QDialog)` + its canvas widget `_PaintCanvas` -- a standalone 2-D "paint program" style editor for manually laying out circle/rectangle cavities on a flattened (local x/y millimetre) projection of a selected terminal plane, opened from `tree_panels.py`'s "Draw Cavities on Surface..." (toolbar button or right-click menu on a terminal plane_group). Pure Qt/dataclass math, no mesh/numpy dependency at all -- `housing_editor.py`'s `_on_draw_cavities_requested` does all the 3-D<->2-D conversion (projecting the plane's boundary loops into local (u, v) coordinates for the background outline, and converting the dialog's accepted shapes back into world-space `manual_cavities` params) before/after opening it. Shapes are drawn/dragged/selected on the canvas and can also be nudged by exact X/Y/size fields in a side panel; overlapping shapes (bounding-box test) are automatically grouped and committed as a single bounding-box rect cavity by `result_shapes()` -- the canvas still shows/edits each drawn shape individually, the merge only happens when the dialog is accepted. This replaced the old in-3D-viewport click-drag draw flow (which used to live directly in `housing_editor.py`'s `_SurfaceSelectFilter`) because that flow had no per-shape list, so the only way to undo one bad draw was "Remove All" on the whole terminal side.

#### cavity_panel.py

`CavityPanel(QWidget)` -- the "Cavities" page: the `cavity_tree.CavityTree` beside one shared editor (Is Round, size, terminal sizes) that shows the current cavity. The editor's parts sit side by side because the dialog gives the page only about 340 px of height. `CavityEntry` wraps a scene `Cavity` for the tree; its `set_part_numbers` is the one place every change to a cavity's terminals goes through, so it is where terminal sizes are kept in step and where a terminal new to the cavity is listed on the housing. The panel also does what the tree needs the catalog or the user for (`resolve_part_number`, confirmations, renumbering `idx`). `AddTerminalDialog` is the autocomplete prompt.

#### cavity_tree.py

`CavityTree(QTreeWidget)` -- root, cavities, and each cavity's compatible terminals: context menus, in place renaming, copy/paste and drag and drop. No database access; it works on the entries it is given and asks its host panel for the rest. A cavity's `(W, H)` is painted by the item delegate from `SIZE_ROLE`, so the item text (and the editor) stays the bare name. Finished edits are applied on the next event loop turn, since renaming a terminal can open a message box. `startDrag`/`dropEvent` are its own so that Qt never removes rows itself, and `keyPressEvent` takes Enter so it cannot press the dialog's OK button.

#### config.py

`_Config` (also exported as `Config`, the name `housing_editor.py` imports) -- this dialog's own self-contained canvas/scene configuration, mirroring the pattern `ui/dialogs/part_orientation.py` and `ui/dialogs/transition_editor/dialog.py` each use for their own standalone preview scenes. Its `editor_3d` is a `ConfigDB` class (that is what the canvas's `config` is checked against), and the outer name keeps its leading underscore on purpose: `ConfigDB.__persisted__` then never stores it. Renaming it to `Config` would make its `editor_3d` share the real editor's `editor_3d` table and overwrite the user's settings at exit.

#### connector_analysis.py

Fit/clearance analysis logic, referenced by `tree_panels.py`'s hole-selection flow (see that file's own entry).

#### housing_editor.py

`HousingEditorDialog` -- dialog orchestration, 3D surface picking/overlay (`SurfaceOverlay`, `_SurfaceSelectFilter`), the toolbar, and the `controls` tab widget below the canvas ("Cavity Detection", "Cavities", "Accessories"). "Accept Cavities" switches to "Cavities" and one-time-gates the dialog's own OK button -- on the detection tab OK is unusable until the user has accepted at least one batch of detected cavities. Don't bypass this gate when touching the tab logic. `_SurfaceSelectFilter` now only does 3-D surface pick/toggle clicks -- manually drawing a cavity shape no longer happens in the 3-D viewport at all; `_on_draw_cavities_requested` instead projects the selected terminal plane's boundary into local 2-D and opens `cavity_paint_dialog.CavityPaintDialog` (see that file's own entry), then converts the result back into `self.manual_cavities` world-space params. `_update_analyze_enabled` must stay true to "Analyze is possible whenever there's SOMETHING to analyze" -- it checks `manual_cavities`/`hole_cavities` too, not just `term_plane_groups`/`terminal_surf_idxs`, specifically so removing the terminal plane a cavity was drawn on doesn't strand already-drawn manual cavities with no way to run Analyze.

#### housing_obj.py

`Housing(ObjectBase)` facade + `Housing3D`/`HousingPegboard`/`HousingSchematic` view-object triplet -- the dialog's own placed-housing wrapper, distinct from the real app's `objects.housing.Housing`. This directory's `Housing`/`Cavity`/`HousingAccessory` facades are look-alikes of the real app's `objects.housing.Housing`/`objects.cavity.Cavity` but are **not** the same classes -- they exist purely to drive this dialog's self-contained preview scene, following the same "parallel facade, not a subclass" shape as `ui/dialogs/part_orientation.py`'s `PartModel`/`PartModel3D` (contrast with `transition_editor/preview.py`, which subclasses the real object class instead -- see that directory's MAP.md for why the two dialogs made opposite choices here).

#### housing_panel.py

`HousingPanel(QTabWidget)` -- the housing-level property tab.

#### tree_panels.py

The three always-visible bottom-panel tree controls -- `_TreeControlBase` (shared caption/toolbar/tree/info-label shell, multi-select, Delete-key + auto-reselect-next-after-remove), `PlaneTreePanel` (wire-side and terminal-side surfaces, with Group-by-Plane/Group-by-Size views), `CavityTreePanel` (flat list of pending `AnalysisItem`s awaiting Accept Cavities). The terminal tree's right-click menu also has "Select Holes Instead of Surface" for housings whose cavities are holes cut through a face -- it swaps the plane for its holes (`connector_analysis.surface_holes`), analysed/committed as manual (synthetic-marker) cavities so they stay selectable in the 3D editor. These manual cavities are not surface-detected ones -- code elsewhere that assumes every cavity in this dialog came from automatic surface analysis will miss them.

`PlaneTreePanel`'s terminal instance also shows a "Manually Drawn Cavities" section (built by `_build_manual_cavity_tree`, from the `manual_cavities` list `load()` is now passed) below its plane groups, one leaf row per entry from `cavity_paint_dialog.CavityPaintDialog` -- each individually selectable/removable (Delete key, Remove button, or right-click), not just via the whole-side "Remove All" (`clearTerminalsRequested`). `_flatten_item`/`_perform_removal` encode a manual-cavity row's index as a *negative* int (`-(payload + 1)`) so it can travel through the same `list[int]` `removeRequested` plumbing as real (always >= 0) surface indices without colliding with one; `_perform_removal` splits the mixed list back into `removeRequested` (surfaces) and the new `removeManualRequested` (manual cavity indices) emits. "Add Circle/Rectangle Cavity" on a plane_group's right-click menu (and the old toolbar buttons of the same name) are gone -- replaced by a single "Draw Cavities on Surface..." action/button (`drawCavitiesRequested(group_idx)`) that opens the paint dialog; see `housing_editor.py`'s `_on_draw_cavities_requested` and `cavity_paint_dialog.py`'s own entry for why.

## DESIGN NOTES

#### The Cavities tab is a tree (user's spec, 2026-12-15)
- A tree replaces a notebook with a tab per cavity: root, cavities, and each cavity's compat terminals as children. A cavity row reads `name (W, H)`; the size is painted only, never part of the name, and the inline editor shows the name alone.
- The tree scrolls when it holds more rows than fit.
- Cavity menu: Change Name, Add Compat Terminals (autocomplete combo of the housing's list; a part number not in that list is looked up in the database; if it is not there either, a yes/no asks whether to add it anyway), Add All Housing Compat Terminals, apply this cavity's terminals to every cavity of the same size.
- Terminal menu: change part number (edited in place like a cavity name), delete; copy/paste and drag/drop to other cavities.
- Root menu: delete all terminals in all cavities. Cavity menu: delete all terminals.
- A part number is never twice in one cavity; a duplicate is skipped, and a paste/drop is only allowed where the number is missing.
- Cavities are reordered by drag and drop (stored in `cavities.idx`).
- A cavity's list is stored in `cavities.compat_terminals`. The column is checked for at every startup and added to a table that lacks it (`TableBase.__init__` -> `CavitiesTable._update_table_in_db`), as every declared column is.
- A terminal added to a cavity by any route, that the housing does not list, is added to the housing's compat terminals. Removing it from cavities leaves it on the housing.

Choices made where the spec did not say: dragging a terminal copies it, Shift+drag moves it; "same size" means the same shape and the same `(W, H)` as displayed; a terminal's blade size is added to the cavity's sizes, and removed again when the last terminal using it leaves the cavity; turning Is Round on takes the width as the diameter; deleting every cavity's terminals from the root asks for confirmation first; Is Round, terminal sizes and width/height/length are edited beside the tree.
