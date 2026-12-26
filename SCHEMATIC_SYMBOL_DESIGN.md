# Schematic symbols drawn inside a housing box

Status: loading is built (files in `image/electrical`, `electrical_symbols` table, `Config.symbols.user_path`, triangle
cache `electrical_symbols.hdm` rebuilt on an application version change). Drawing, traces and adding a symbol are
built too (below).

## Decided (user, 2026-12-24)

Use
- A user can draw a small electrical schematic inside a housing box in the schematic editor and
  join connected symbols with lines.
- Symbols are NOT preloaded into VBOs. A symbol is loaded when first needed, and its VBO data is
  reused by every later use of that symbol.

Supplied symbols
- The SVG files ship with the application.
- On application start they are built locally (on each seat) into a single `.hdm` file holding all
  their data, with the offset of each symbol recorded. They are never stored in the shared data
  location: they are the most used, so they are kept local.
- A supplied symbol's SVG and PNG have the same file name, and that name is its identifier: it goes
  in the database's GUID column (user-added symbols put their GUID there).
- The shipped JSON holds no geometry, only each symbol's name and pins. The triangles are built
  from the SVGs the first time the application starts.
- The shipped JSON holds a list of dicts, one per supplied symbol. The list order is the order in
  the `.hdm`, and new symbols are only appended, so offsets stay the same across versions. The
  folder is not enumerated.
- On the first start each name in the list is looked up in the GUID column. A name already there
  keeps its database data untouched; a missing one gets a row created from the JSON. Either way the
  `.hdm` is built locally.
- Proposed: keep the offsets in the local file, not the database. A change to an existing symbol's
  artwork changes its size and moves every later offset.

User-added symbols (this replaces the earlier idea of scanning a folder for new files)
- The user selects an SVG file, then is asked for the PNG file used as its button icon.
- Both are copied into the application's data area. The user's own files are never modified.
- The source file's name is the name shown in the selection widget.
- A new GUID names all three files: the SVG, the PNG and an `.hdm` made for that one symbol.
- A dialog shows the symbol, drawn from the same geometry the renderer uses, and the user clicks to
  place and name the connection points.

Database and multi-seat
- A database table holds each symbol's information. Pin definitions for supplied AND user symbols
  are stored in the database, not in the SVG.
- In a multi-seat install the database is central and the data location for these files is a
  network share.

## Tables

- `electrical_symbols`: row id, guid, name, is_user.
- `electrical_symbol_pins`: row id, symbol_id (row id, not the guid), name, x, y, z from the symbol's centre (y = 0.0, z runs like the SVG's y); copied and turned into pjt_points2d when placed.
- `pjt_electrical_symbols`: the placed symbols; refers to a symbol by row id.

## Adding a symbol (built 2026-12-25, tried only off screen)

Database menu "Add Schematic Symbol...", or "New Symbol..." in the symbol picker. Code:
`handlers/electrical_symbol_handler.py`, `ui/dialogs/electrical_symbol_pins.py`.

Chosen by Claude, not yet confirmed by the user:

- A user's SVG is scaled, keeping its proportions, to fit 100x60, so it is the size of a supplied symbol.
- A PNG is required; cancelling its file dialog cancels the whole step.
- Clicks snap to line ends (Alt places freely); a point can be dragged, renamed or removed.
- Names of points must differ. A symbol with no point, after asking, is allowed.
- A symbol's name need not be unique.
- Editing or deleting a symbol once added is not built.

## Traces (user, 2026-12-25)

Behaviour:
- Horizontal and vertical segments only. A filled black circle where a trace splits; traces that only
  cross are not connected.
- A trace has a start, a stop and waypoints that make its bends. It cannot be rendered outside its
  housing's bounding box.
- Dragging a segment between two waypoints moves only that segment. Dragging the first or last segment
  does nothing; the user clicks the end of the trace to move it, which disconnects what it joined there.
- Right click: menu with delete and add waypoint.
- A waypoint is removed automatically when it is not where the trace splits, or when the trace becomes
  straight there.
- While adding: left click adds a waypoint, right click finishes. A trace may start and end anywhere.
  Starting at the end of a trace extends it; clicking in the middle of one adds a waypoint with a
  circle, and a new trace splits off there.

Storage: `pjt_electrical_traces` and `pjt_electrical_trace_paths`; a connection is a shared
`pjt_points2d` row.

Built (2026-12-25), not yet seen in the app: placing, dragging, turning and deleting symbols; drawing and
editing traces. The rules are in `handlers/electrical_trace_handler.py`. Traces are cut to the housing box
and points are held inside it; a dragged or placed symbol is held inside it too. Line width 1.0, dot
diameter 4.0, pointer snap 3.0 schematic units.

Chosen by Claude, not yet confirmed by the user:

- A trace joins a terminal at its name position (`point2d`), not its wire point.
- When a symbol moves or turns, waypoints are moved or added so lines stay horizontal and vertical.
- When a segment with a split is dragged, the branch stays on the split and gets a bend if it needs one.
- A segment in line with its neighbour gets a second waypoint when dragged, making a step.
- A finished or dropped end on another trace's free end makes the two one trace.
- An added waypoint stays until the next edit finds it unnecessary.

Symbols and trace points move and turn with their housing (built 2026-12-25, tried only with a
stand-in housing and canvas, not with seated terminals): `carry_move` / `carry_turn` in
`handlers/electrical_trace_handler.py`, called by the schematic housing view. Lines, boxes and coupled
notes must be added there when they exist.

## Requested next (user, 2026-12-25), not built

**Held off: resizable housing boxes.** The user drags 3 of a housing box's edges to make it bigger. Needs
a `size2d` column on `pjt_housings`.

**Everything a housing holds moves with it** (to be added): symbols, traces, boxes, lines and coupled notes
follow when the housing is moved or turned. Housings already turn in 90-degree steps only.

**Schematic toolbar**, active only while the schematic editor is active: symbol, trace, line and box.
- Symbol: a button with a dropdown. Entries are the file name with `title()`, keeping a list of acronyms in
  capitals (LED, NPN, PNP, SPDT, ...), and a scaled image no smaller than 32. The button takes the chosen
  symbol's image, at the same size. The dropdown is probably its own widget: a search field at the top
  (a real search, not autocomplete, ignoring case) over an image list. The existing combo boxes in
  `ui/widgets/` (autocomplete, bitmap autocomplete) may be a base.
- Line: plain drawing, separate from a trace; connects nothing.
- Box: outline none, dotted, dashed or solid. Fill is the housing's colour, partly transparent, so a box
  darkens what it is over and a box inside a box darkens more. The colour and alpha are to be tried out.
  Stored in a new project table; resizable.

Lines and boxes stay inside a housing, as symbols and traces do.

**Resizing symbols and boxes:** a click shows 5 squares, one at each corner and one in the centre. Dragging
the centre one moves the item; dragging a corner drags that corner. A symbol keeps its proportions, and its
pins and traces follow.

**Notes:** a note placed on a housing in the schematic is coupled to it, and moves and rotates with it.
Dragged off the housing, it is uncoupled.

**Snap to grid** for the schematic view. The grid is drawn there; no snapping to it was found (only the peg
board has a snap control).

Symbol size stays 100x60 until it has been tried.

Elsewhere: Delete key and copy/paste are noted in `UNDO_REDO_DESIGN.md`; printing and PDF export in
`PRINTING.md`.

Not decided: visible labels on symbols; copying one housing's whole drawing to other housings of the same
part.

## Source files

`C:\Users\drsch\Desktop\electronic symbols\`: `svg_save/` (100x60 units, y down, `<path>` only,
absolute `M L C Z`), `png_save/` (600x360), `symbols.json` (triangles, lines, pins). Not yet copied
into the repo. The pins in `symbols.json` were entered by hand (Claude), not detected.

## Proposed, not agreed

- `electrical_symbols.name` unique (it is not at present).
- Paths follow the model files: `<symbol_path>/<guid[:2]>/<guid>.svg | .png | .hdm`.
- Write the three files first and insert the row last, so another seat never sees a row without its
  files. A cancelled dialog leaves nothing behind.
- Pin dialog: clicks snap to line ends (Alt places freely); points can be renamed, moved, deleted.
- If the user has no PNG, make the icon from the SVG.
- Read and write `.hdm` only through `utils/hdm.py`.

## Open

- What may be done to a symbol that drawings already use (edit its pins, delete it).

## Schematic toolbar (built 2026-12-25, tried only off screen)

Symbol button with a searchable drop down, a trace button, a box button and a line button; active only in the schematic editor. Pick a symbol (or press a button), then click inside a housing: the symbol goes where clicked, a trace starts there. One use per press; Escape or pressing again cancels. `ui/toolbar/schematic_toolbar.py`.

## Boxes and lines (built 2026-12-25, tried only off screen)

Plain drawing, inside a housing only, connecting nothing. Two clicks draw one; drag a line of it to move it; right click for outline style and delete; they move and turn with their housing. NOT built: resizing. Choices to confirm: one table `pjt_electrical_shapes` for both; fill `colors.box_fill`; selected by the edge, not the inside; lines at any angle and always solid.

## Resizing (built 2026-12-25, tried only off screen)

A selected symbol or box shows five squares: drag a corner to resize (the opposite corner stays), the middle to move. Symbols keep proportions (0.25x to 4x, stored in `pjt_electrical_symbols.scale`) and their pins and traces follow. Boxes are at least 12 each way when resized. Lines have no handles. Housings are not resizable (held off).

## Resizing housings (built 2026-12-25, tried only off screen)

Select a housing and drag the right, top or bottom edge (a corner drags two). The terminal edge is fixed. Nothing inside moves. An edge stops at the housing's first size and at any symbol, box, line, trace or note (one whose middle is on the housing). This replaces the earlier "held off" note.

## Tools, lines and sizes (user, 2026-12-26; tried only off screen)

- A schematic tool stays selected, and the main toolbar's select button releases, until select or another tool is picked.
- Lines: horizontal or vertical only; click, preview, click, and the next line starts there. Right click or Escape drops
  the preview. Width in screen pixels from the line button.
- Traces: the same, but each click is a waypoint of one trace. Clicking a pin, terminal or trace ends it there (a choice
  to confirm).
- A Line Style button gives solid, dashed, dotted, and for boxes none. The box button gives 0/25/50/75/100% fill.
- Symbols are placed at a quarter of their drawn size. Handles are small black squares centred on the corners.

Changed (user, 2026-12-26): line width is its own toolbar spin box, for box outlines as well as lines. The line button
picks arrow heads (none, start, end, both). Lines may be diagonal; within 3 degrees of level or upright they snap.
This replaces "horizontal or vertical only" and the width on the line button above. Traces stay level or upright.
