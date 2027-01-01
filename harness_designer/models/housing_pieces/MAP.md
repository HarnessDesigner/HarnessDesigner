## FILES

Binary STL pieces, millimeters, +Z forward (terminal side), +Y up.  `shapes/generic_housing.py` places and joins
them.  Each piece has no faces where it meets a neighbor and sits about the center of the cavity cell it belongs to;
the cell is 5.0 x 5.5 mm.  Each name starts with `female ` or `male `.  A half turn about Z gives the opposite
corner or side.

#### female cavity.stl / male cavity.stl

One cavity cell with its terminal side slot and wire side pocket, 0.5 mm deep marks, not through holes.

#### female cavity blank.stl / male cavity blank.stl

The same cell with both faces flat, for a place with no terminal.

#### female corner bottom left.stl / male corner bottom left.stl

Bottom left corner: the bottom of the first column and the side up to the middle of the first row.  Turned, it is
the top right corner.

#### female corner bottom right.stl / male corner bottom right.stl

Bottom right corner; turned, the top left.

#### female top bottom.stl / male top bottom.stl

The outer wall under one column; turned, over it.  Used for every column but the first and last.

#### female side.stl / male side.stl

Two rows of side wall, centered on every other row from the second.

#### female side one row.stl / male side one row.stl

One row of side wall, for the height an even row count leaves over.

#### female clip.stl

The latch of Aptiv 35497012, cut from their model as one piece (it wraps from the top onto the back).  Sits on a
top face at y = 9.05.  18.1 mm wide, so it sticks out about 1 mm a side on a 3 column female.

#### male latch.stl

The loop the clip latches into, with the slice of top wall under it (15 x 1.5 x 14 mm, which the builder removes
from the wall before adding this).  Its own top wall level is y = 10.75.

The female pieces are cut from the Aptiv model with its sides, bottom and top flattened; the male was drawn to
take that female (shroud 14 mm deep, 0.2 mm clearance).
