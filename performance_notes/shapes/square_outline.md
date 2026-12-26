# harness_designer/shapes/square_outline.py

## Line 34-80 (`create_vbo`) — cached square-outline VBO
Returns the cached VBO for a unit square outline frame, building it once per run (about 20 ms the first time) and holding it in memory; not saved to disk. No per-frame cost.
