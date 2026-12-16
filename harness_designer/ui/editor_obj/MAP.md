## FILES

#### __init__.py

Package init for the object property editor dock; no content beyond the standard package marker.

#### editorobj.py

Defines `EditorObj(DockBase)` — the dock wrapper, and `EditorObjPanel(QtWidgets.QWidget)` — the panel. Shows/edits the properties of whatever object is currently selected in any of the 3D/schematic/peg-board views, via a generic property grid. `EditorObj.set_selected(obj)` forwards to the panel, which swaps in the property controls for the newly selected object (or clears them for `None`); `_on_visibility_changed` reacts to the dock being shown/hidden. **2026-11-08:** `set_selected` treats an object whose row has no table (a pseudo row, e.g. a cable's split marker) as one with no editor, instead of failing on `table.control`.

#### object_header.py

`ObjectHeader(QtWidgets.QFrame)` (user design, 2026-12-15): the compact form of the dialogs' header across the top of the panel (it draws a strip of `header_1200x80.png`, from `_PICTURE_X` / `_PICTURE_Y`; the image is not scaled or lightened, and there is nothing to draw past its right edge, about 720 px at X 480), showing the selected object's type and, under it, its name. The type is the object's class name split into words (`WireServiceLoop` -> "Wire Service Loop"), so a new object class needs nothing here. The name follows the database row: `set_object` binds the row's `'name'` callback and unbinds the previous one; `_on_name` runs on the main thread whichever thread renamed. A row without `NameMixin` (a layout, a note) shows the type only; the header is hidden with no object. `EditorObjPanel.set_selected` drives it. It paints the image itself (no pixmap label), so it does not stop the dock from being narrowed. A name wider than `_NAME_WIDTH` (180 px, the clear part of the picture) or the header scrolls as a ticker tape (`_restart_ticker` / `_tick`): a rest, one round, rest again. The timer only runs while the header is on screen. No `hideEvent` override: one raised "C++ object already deleted" while Qt tore the widget down, so `_tick` stops itself instead. Tested with stand-in rows and the real callback classes; not run in the app.

#### prop_grid.py

Defines `PropertyGrid(QtWidgets.QTabWidget)` — a minimal tab-per-category container with `Clear()`/`Append(item)`. The actual per-type field widgets it hosts (float/int/string/color/position/angle/scale/model3d/image/path/enum/choice/combobox controls) live in the sibling `ui/prop_ctrls/` package, not here — this directory only hosts the dock shell and the tab container, the real per-value-type editing widgets are not duplicated here.

**Main-thread guard (2026-12-08):** `EditorObj.set_selected` carries `@app.call_on_main_now`, so the controlling worker (or any thread) can call it; the property controls are swapped on the main thread.
