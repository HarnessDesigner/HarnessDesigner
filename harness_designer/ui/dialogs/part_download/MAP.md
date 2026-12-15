## FILES

#### __init__.py

Package marker only. Nothing is imported here: `dialog.py` brings in QtWebEngine, so callers import it inside the function that opens the dialog.

#### dialog.py

`PartDownloadDialog(BaseDialog)(parent, mainframe, table, part_number)` -- the Add Part dialog: a part number / page address box and part type box, a state legend, a notebook of field tabs (plus an Associated Parts tab) above `browser.PartBrowser`. Close is the only button of the button box; "Add Part to Database" writes the part and leaves the dialog open. `added` lists `(table, part_number)` of everything added. Opened by `part_search.SearchDialog._on_add_part`. Parts come from the loaded parts provider plugins (`plugins.scraper.active_providers()`): a lookup, then its documents (`_apply_documents` fills only fields still at their default) and its related parts, each on a worker thread; a session's notices reach the status line through the `noticed` signal. A queue of associated part numbers is worked through one at a time (`_open_next`); `_lookup` counts lookups so a late answer is ignored. The type annotation of `mainframe` is the main window, `parent` is whatever the dialog sits on (the search dialog).

#### part_types.py

`FieldSpec`, `PartType`, `PART_TYPES` (11 tables) and `COMPATIBLE` (which compatible-parts field a related part goes in). **A field's name and default must match the table's `add_<part>` function** in `database/create_database`; add a column in both places. Imports `transition_branches` before the others (circular import otherwise).

#### field_values.py

Qt-free: `State` and `state_of`, field text <-> value (`format_value`, `parse_value`), and `options_for(selection, link, specs, choices)` -> the menu entries for selected page text (numbers with unit conversion, ranges into min/max pairs, choices, lists, links).

#### field_widget.py

`FieldWidget(QFrame)` -- one editor (line edit or combo box) framed in its state color, with a check button while the value needs review. Not built on `ui/prop_ctrls`: those send a value only on Enter and their number boxes cannot be empty, so they cannot show "not entered".

`by_hand` is True for a value the user typed, picked or accepted. When the part type is changed, `carry_over` lets such a value replace what was looked up for the new type.

#### store.py

Qt-free `Store(con)`: lookup choices, which part numbers already exist, and `add()`. The connector logs a failed statement and continues, so `add()` reads the row back and raises when it is missing.

#### browser.py

`PartBrowser` -- address bar and web view with its own off-the-record profile, PDF viewing (PDF downloads go to a temporary folder that `close_browser()` deletes; other downloads are refused), a context menu that offers the field options for the selected text or link, "Use Copied Text" (the PDF viewer has no such menu), and a script that makes a double click select the whole table cell. Deliberately separate from `ui/web_viewer` (the scraper's capture browser).

#### associated.py

`AssociatedPanel` -- the list of related parts with check boxes; `queueRequested` / `openRequested`.

#### credentials_dialog.py

`CredentialsDialog` -- asks for the fields of a provider's `Authenticator` (the "Sign In…" button, shown only for a provider that has one).

#### worker.py

`Task(QThread)` -- runs a provider call off the GUI thread; `done(token, result)` / `failed(token, message)`. Connect them with `QueuedConnection`. Running tasks are kept in a module set so they outlive a closed dialog.

## FOLDERS

None. The manufacturers' lookups are plugins: `harness_designer/plugins/scraper/` is their API and `harness_designer/plugins/plugins/te_parts/` is TE's.

## DESIGN NOTES

#### Field states (user, 2026-11-27)
Green: entered, or read from the manufacturer's data. Orange: a default exists and the field is untouched. Red: not entered and there is no default. Purple: taken from the description (cavity count, color, gender, sealed), so it has to be checked; editing it or its check button turns it green. Only required fields (part number, manufacturer, a seal's type) block adding; empty and unchecked fields are listed in a confirmation.

#### Selected text goes to fields of its own kind (user, 2026-11-27)
A number offers number fields, text offers text fields, a link offers the fields that hold links. Double-click selects a word or table cell; right-click lists the fields.

#### Associated parts (user, 2026-11-27)
After a lookup the related parts are listed with whether the catalog has them, so the user can add them too. Parts found through an added part join the same list. Nothing is added without the user checking it.

#### Model files
The 3D model is downloaded when a part is first placed in a project and the dimensions are updated from it then, so this dialog only stores the link.

#### Open
Cables (shielded or more than one conductor) cannot be added: they need `wire_conductors` rows and the application has no function that adds them. Transitions are not supported. Only TE Connectivity has a provider plugin. Whether user-added parts survive a catalog database update has not been checked.
