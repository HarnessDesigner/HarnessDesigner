## FILES

#### __init__.py / box.py

`compile_program()` for the rounded box program, wrapped by `program.BoxProgram`.

#### vertex.vert / fragment.frag

Draws a schematic box with no vertex buffer: one quad from `gl_VertexID`, with rounded corners
(a part of the shorter side), border, dashes that run round the corners, and fill all worked out
per pixel. Unlit. ASCII only.

## FOLDERS

None.
