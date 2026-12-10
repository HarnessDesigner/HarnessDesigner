## FILES

#### __init__.py

Package init for the object property editor dock; no content beyond the standard package marker.

#### editorobj.py

Defines `EditorObj(DockBase)` — the dock wrapper, and `EditorObjPanel(QtWidgets.QWidget)` — the panel. Shows/edits the properties of whatever object is currently selected in any of the 3D/schematic/peg-board views, via a generic property grid. `EditorObj.set_selected(obj)` forwards to the panel, which swaps in the property controls for the newly selected object (or clears them for `None`); `_on_visibility_changed` reacts to the dock being shown/hidden. **2026-11-08:** `set_selected` treats an object whose row has no table (a pseudo row, e.g. a cable's split marker) as one with no editor, instead of failing on `table.control`.

#### prop_grid.py

Defines `PropertyGrid(QtWidgets.QTabWidget)` — a minimal tab-per-category container with `Clear()`/`Append(item)`. The actual per-type field widgets it hosts (float/int/string/color/position/angle/scale/model3d/image/path/enum/choice/combobox controls) live in the sibling `ui/prop_ctrls/` package, not here — this directory only hosts the dock shell and the tab container, the real per-value-type editing widgets are not duplicated here.

**Main-thread guard (2026-12-08):** `EditorObj.set_selected` carries `@app.call_on_main_now`, so the controlling worker (or any thread) can call it; the property controls are swapped on the main thread.
