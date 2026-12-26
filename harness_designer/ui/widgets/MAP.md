## FILES

#### __init__.py

No imports found -- a plain empty package marker, no re-exports.

#### auto_complete.py

`_AutoCompleter`/`AutoComplete` -- a completion engine and a `QLineEdit` built on it. Only `AutoComplete` (the MySQL login dialog's user name) and `ui/dialogs/part_search.py`'s `SearchTextEdit` use it. `autocomplete_combobox.py`, `autocomplete_textctrl.py` and `bitmap_autocomplete_combobox.py` do NOT: each builds its own `QCompleter` (the same few lines, four times). An older version of this note said they were all built on it.

#### autocomplete_combobox.py

`AutoCompleteComboBox` -- an editable `QComboBox` with its own inline `QCompleter` and a mirrored choice list (`SetItems`/`Append`/`Insert`/`Delete`/`Clear` keep the list and the completer in step; Qt's own `clear()`/`addItems()` do NOT feed the completer). Used by `ui/prop_ctrls/combobox_prop.py`, `color_prop.py`, `ComboBoxCtrl` and `ui/toolbar/snap_angle_button.py`. It has no Enter signal of its own: it passes on Qt's, and `currentTextChanged` fires on EVERY keystroke. A wrapper must commit on `textActivated` (a list pick) and `lineEdit().returnPressed` (Enter), as `ComboBoxProperty` does since 2026-10-24 and `snap_angle_button.py` does with `activated` + `editingFinished`.

#### autocomplete_textctrl.py

`AutoCompleteTextCtrl` -- a single-line `QLineEdit` with its own inline `QCompleter`; Qt's `returnPressed` is its Enter (nothing is added to the text). `AutoCompleteTextEdit` (added 2026-10-24) is the multi-line version, a `QPlainTextEdit` with a popup completer that matches the line being typed. It owns the multi-line Enter rule (user): the first two Enters type newlines, the THIRD Enter in a row (`COMMIT_ENTERS`) emits `returnPressed` and is NOT added to the text, and the newlines at the end are cut down to ONE (the only thing ever removed; spaces and inner newlines stay). While the popup is open Enter/Tab/Escape belong to it. Both controls have the same choice API, `SetValue` and `GetValue`.

#### bitmap_autocomplete_combobox.py

`BitmapAutoCompleteComboBox` -- an autocomplete combo whose entries also carry an icon. Its docstring says `currentTextChanged` fires on selection or Enter only; it fires on every keystroke. Only the unused `BitmapComboBoxProperty` builds it.

#### cad_datasheet_ctrl.py

`CADDatasheetCtrl`/`CADDatasheetPreviewCtrl` plus private helpers `_ImageView` (a `QGraphicsView` image pan/zoom) and `_PDFPanFilter` -- renders a part's CAD/datasheet preview image or PDF page; backs `ui/prop_ctrls/datasheet_cad_prop.py`.

#### check_choice_ctrl.py

`CheckChoiceCtrl` -- a generic label plus drop-down whose items are ticked on and off; the list stays open while ticking and the closed control shows the ticked labels ("None" when nothing is), cut off with an ellipsis and a full-text tooltip when too narrow. Items are `CheckChoiceItem` objects (`add_item`/`add_items` return them): `get_label()` (no setter), `get_checked()`/`set_checked()`, and a per-item `changed(item)` signal. Each item also carries generic user data, anything the caller wants kept with it (a database row, a constant): `add_item(..., user_data=)`, `get_user_data`/`set_user_data`, `None` by default. The control never looks at it: combining or matching values is the job of whatever made the control. The control's `itemChanged(item)` fires for any item. Both fire on every state change, from a click or from `set_checked`, not on add/remove. Labels are unique (`ValueError`). Used by the circuit table's severity filter.

#### checkbox_ctrl.py

`CheckboxCtrl` -- a thin `QWidget` pairing a native Qt checkbox with this app's signal/validation conventions.

#### choice_ctrl.py

`ChoiceCtrl` -- a thin `QWidget` wrapper for a fixed-choice dropdown, backing `ui/prop_ctrls/choice_prop.py`.

#### code_editor_ctrl.py

`CodeEditorCtrl`, a `QPlainTextEdit`-based Python editor (line numbers via `_LineNumberArea`, Pygments syntax highlighting via `_PygmentsHighlighter`, auto-indent) -- the script-editor widget used by the scraper tool, including `ui/scraper_inspector/snippet_pane.py`'s generated-script pane.

#### color_ctrl.py

`ColorCtrl` -- the color-swatch-plus-picker widget used by `ui/prop_ctrls/color_prop.py`.

#### combobox_ctrl.py

`ComboBoxCtrl` -- a label plus `AutoCompleteComboBox`, used by `ui/dialogs/project_dialog.py` and `color_ctrl.py` (NOT by `combobox_prop.py`, which builds its own `AutoCompleteComboBox`; an older note said it backs it). Known, not fixed: its docstring says `currentTextChanged` fires for selections and Enter commits only, but it fires on every keystroke (and Enter adds more), so `ColorCtrl` emits `colorChanged` per keystroke with the previous colour; `process_enter` is stored and never read.

#### context_menus.py

`Rotate2DMenu`, `Mirror2DMenu`, `Rotate3DMenu`, `Mirror3DMenu` -- right-click rotate/mirror submenus for selected objects in the schematic and 3D views.

#### editable_tab_ctrl.py

`EditableTabBar`/`EditableTabCtrl` -- a `QTabWidget` whose tab labels can be renamed in place.

#### empty_space_menus.py

`_EmptySpaceMenu(QMenu)` base plus `EmptySpaceMenu3D`, `EmptySpaceMenuPegboard`, `EmptySpaceMenuSchematic` -- the right-click menu shown when nothing is under the cursor in each view (3D: wire/terminal/housing/project model; pegboard: wire/terminal/housing; schematic: terminal/housing). The click position becomes the new object's placement point via each `start_add`'s `mouse_pos` argument replaying a synthetic MOVE+LEFT_UP through `add_handlers.base.click_at` -- a housing finishes placement immediately, a wire drops its first point and stays armed for the next click. Driven by a new `EVT_GL_EMPTY_RIGHT_CLICK` event fired from `mouse_handler_base.on_right_up` only when nothing at all is under the cursor; mainframe shows the matching per-view menu at the click point. Built 2026-09-25 as part of the free-standing-terminal feature and, as of that date, had **not yet been run in the live GUI** -- treat it as unverified until confirmed working end to end. The companion `handlers/` half of this feature (wiring the menu actions to the add-handlers) is owned separately from this widget. Every new `EVT_GL_*` event name must also exist as a `Signal` on `gl/canvas_base.py` -- an existing, codebase-wide convention that this file's triggering event follows too.

#### float_ctrl.py

`FloatCtrl` -- a thin `QWidget` wrapper pairing a native Qt float spin box with this app's signal/validation conventions; backs `ui/prop_ctrls/float_prop.py`.

#### int_ctrl.py

`IntCtrl` -- a thin `QWidget` wrapper pairing a native Qt int spin box with this app's signal/validation conventions; backs `ui/prop_ctrls/int_prop.py`.

#### list_ctrl.py

`ListCtrl` -- a general-purpose list widget wrapper. `set_items` refills it silently and drops an add or edit in progress, for a list that is shared between several objects.

#### search_db.py

`SearchPanel` and its private pieces (`_SearchPanel`, `_SearchPanelField`, `_ResultCtrl`, `_ItemsPanel`, `_ItemRow`) -- a reusable filtered-results-list widget used where a lighter-weight DB search than the full `ui/dialogs/part_search.py` dialog is needed.

#### stipple_ctrl.py

`StippleEditor`/`StippleCtrl` -- edits a bit-pattern line-stipple value, used for dashed/dotted line rendering styles.

#### symbol_search.py

`SymbolSearch` (NEW 2026-12-25): a search field over a list of schematic symbol images and names, used in the schematic toolbar's drop down. A real search, not a completer (user's choice): case ignored, every typed word must be somewhere in the name. Enter picks the highlighted entry, the closest match. `image_size(height)` is the 5:3 size symbol images are shown at. Emits `chosen(bytes)`.

#### text_ctrl.py

`TextCtrl` -- a thin `QWidget` wrapper pairing a native Qt line edit with this app's signal/validation conventions; backs `ui/prop_ctrls/string_prop.py`.

#### tri_state_checkbox_ctrl.py

`_TriStateCheckBox`/`TriStateCheckboxCtrl` -- a checkbox supporting an indeterminate third state, backing `ui/prop_ctrls/tri_state_checkbox_prop.py`.

#### triple_float_ctrl.py

`TripleFloatCtrl` -- a 3-axis float group used by `ui/prop_ctrls/point_prop.py` (and therefore by `position_prop`/`scale_prop`/`angle_prop` too).

#### wrap_label.py

`WrapLabel(QLabel)` -- caps a label's `sizeHint`/`minimumSizeHint` widths, shows plain text only, and puts any text the caller can't control (a page address, a server/API message, a file path, script output) into the tooltip instead of letting it set layout size. Exists because of a real production bug (2026-10-17): a 1,155-character, no-spaces Google search URL went into the scraper inspector's word-wrapped message label. Qt cannot break an unbroken word, so the label demanded ~5,200px and the app's main window grew to 5,805px wide, outgrowing the screen and locking the browser/inspector splitter -- made permanent because `MainFrame._save_size` writes whatever size the window currently has into `Config` on every resize. `setMinimumWidth(1)` on a plain `QLabel` does **not** fix this: Qt layouts take `max(sizeHint, minimumSizeHint)` of each widget, so both hints must be capped, which is exactly what `WrapLabel` does. Use `WrapLabel`, not `QLabel`, for any label/button/combo that can show a page address, a server/API message, a file path, or script output; messages that embed an address should also cut it with `browser_widget.shorten_url`. Already switched: the scraper inspector's message line and Response header, the snippet pane title, the source status line, and the assistant/console/editor labels.

## FOLDERS

#### resources/

Pure image assets (no Python) used by widgets in this directory -- e.g. the up/down reorder button icons used by list-style controls. See `resources/MAP.md`.

## DESIGN NOTES

Lasting rules and design notes moved here from the repo-root `MEMORY.md` on 2026-11-01 and trimmed the
same day: bug-fix narratives were dropped (git history has them), keeping only what still constrains
the code. Point-in-time -- verify claims against the current code before relying on them.



#### Selection interaction convention
For list-style widgets: `itemSelected(row)` fires on any selection or selection change; `itemUnselected()` fires only on the transition from something-selected to nothing-selected (including programmatic clears like filter/sort resets). Deselection must always be possible: click the selected row to toggle off, click empty area, or press Escape.

**Why:** Qt delivers the first click of a double-click as a normal press, so naive click-to-deselect breaks double-click activation. The user wants: double-click on a selected row keeps it selected and activates it.

**How to apply:** Defer the toggle-deselect on a single-shot timer, cancel it in `mouseDoubleClickEvent`. The wait adapts to the user's measured double-click speed — rolling 5-sample window, trim min/max, blend in stored average, persist via a `ConfigDB` config class (see `EditorDBConfig.double_click_average` and `EditorList` in `harness_designer/ui/editor_db/base.py` as the reference implementation). Reuse that pattern rather than reinventing it in other widgets.

#### Empty-space right-click menus + free-standing terminals (built 2026-09-25, NOT yet run in the GUI)
- New event `EVT_GL_EMPTY_RIGHT_CLICK` (declared in `gl/events.py`, `gl/__init__.py`, and as a Signal on `canvas_base.py`; every `EVT_GL_*` name must also be a Signal there), fired from `mouse_handler_base.on_right_up` only when nothing is under the cursor. Mainframe shows `ui/widgets/empty_space_menus.py`'s per-view menu and hands it the click Point.
- "Place at the click": each `start_add` gained `mouse_pos` and, after arming its session, calls `add_handlers.base.click_at`, which replays MOVE + LEFT_UP at that Point through the view object's `handle_interaction` (a housing finishes at once; a wire drops its first point and stays armed). Reuse this rather than adding per-handler initial-position plumbing.
- Free-standing (cavity-less) terminals: `objects_3d/terminal.py` `Terminal._create_free` (shared by `add_at_wire_end` and `add_free`); a 3D-placed one gets pegboard (x, 0, z) and vice versa, like housings. `PJTTerminal.sync_free_wire_points(view)` re-derives its crimp/back-face points (+ `parent_point_id` children) from position/angle, called from `_update_position`/`_update_angle` overrides; a no-op for seated terminals (cached `self.cavity` guard).
- Schematic free terminal: the existing `objects_schematic/terminal.py` `Terminal` handles it (user's explicit wish; every view's terminal `__init__` must cope with `cavity is None`). `free: bool` (the facade passes `free or (project_load and db_obj.cavity is None)`) is the discriminator, because a cavity-less terminal built without `free` is just a hidden placement preview. Free = one shared flat ring VBO (`shapes/torus.py` `create_flat_ring_vbo`, scaled by `Config.editor_schematic.object_sizes.free_terminal.diameter`, colour `colors.free_terminal`), `wire_position2d` on the ring centre (reconnect matching only), each attached wire on its own 2D point at one of four ring-edge slots (`attach_wire_point`; a 5th shares), no `_detach_wire_2d` cut. No type-based glyphs (the terminals table has no type column) and no name label yet.
- Project model: `Project.model_id`/`color_id` only, no position/scale/angle columns, so "Add/Edit Project Model" (`ui/dialogs/project_model_dialog.py`, `objects/project.py` `set_project_model`) sets file + colour but the model stays at the origin (`objects_3d/project_model.py` hardcodes the transform). Placing it at the click needs new columns in BOTH `harness_designer/database/create_database/` and the sibling repo's `builder\create_database\`; asked, not done.

`symbol_search.symbol_icon(path, widget)` recolours the black symbol PNGs light gray when the widget's background is dark; the picker dialog and the toolbar button use it.
