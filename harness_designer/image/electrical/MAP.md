## FILES

#### symbols.json
`{"view_box", "y_axis", "symbols": [{"name", "pins": [{"name", "x", "y"}]}]}`. The list order is the order
in the built cache: append new symbols at the end. Coordinates are SVG view box units (100 x 60, y down).

#### *.svg, *.png
One pair per entry of `symbols.json`, named `<name>.svg` and `<name>.png`. The SVGs hold only `<title>` and
`<path>` elements, which is all `shapes/symbols.py` reads. They are not listed here one by one.

## FOLDERS

None.
