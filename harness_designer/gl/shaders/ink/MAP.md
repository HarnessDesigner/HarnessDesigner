## FILES

#### __init__.py / ink.py

`compile_program()` for the ink program, wrapped by `program.InkProgram`.

#### vertex.vert / fragment.frag

Draws the schematic's symbols, traces and lines in one flat color, made lighter per pixel where
the box fills under them leave the background dark. Takes the same meshes and position, rotation
and scale uniforms as the faces program. ASCII only.

## FOLDERS

None.
