# Axis overlay rebuild (parked design notes)

Written 2026-12-20. **Nothing in here is built.** The overlay is left as it is. Keep this for when the overlay causes
trouble again.

## Why this exists

The axis overlay (`harness_designer/gl/canvas_3d/axis_overlay.py`) is the one canvas that still draws on the main thread
with Qt's own context and old fixed-function OpenGL (`glMatrixMode`, `gluLookAt`, client side arrays, `GL_LIGHTING`).
The editors draw on their own render threads in their own shared contexts through the shader pipeline.

### The crash that started it (2026-12-20)

* `crash_20261220_180359.log`: an access violation on the main thread inside `GLOverlay.paintGL`
  (`axis_overlay.py` line 730, the `tuple(float(str(v)) for v in up.tolist())` generator), code that cannot fault by itself.
* The user's diagnosis: two threads changed the overlay's angle at the same time. The path: `Canvas._on_draw` (now run by the
  3D canvas's **render thread**) emits `axis_angle_changed` (`canvas_3d/canvas.py` line 365) -> `Canvas._set_axis_angle` ->
  `Overlay.set_angle` -> `GLOverlay.set_angle`, which rebinds `camera_eye` and calls `self.update()`; the main thread meanwhile
  runs the overlay's own `_on_mouse_motion` -> `set_angle` / `build_model` and `paintGL` that reads `camera_pos`, `camera_eye`
  and `_triangles`. The signal is meant to be queued to the main thread, but nothing proved it was in this PySide6 build.
* The user's further point: the overlay paints through Qt's own context handling on the main thread while the render threads
  work in contexts that share with the canvases, so the overlay's painting can change which context is current.
* **The stop-gap that is in place**: `GLOverlay.set_angle` is decorated `@_app.call_on_main_now` (module imports
  `from ... import app as _app`), so the overlay's state is only ever changed on the main thread. After it was added the next
  run (18:22 session, about 3 minutes of heavy mouse use) ended without a crash (`crash_20261220_182248.log` empty, clean
  exit). One run is not proof.

## What to build if it comes back

A new overlay GL widget that works like the editors: its own render thread and shared context, shader pipeline, no Qt-context
painting on the main thread. The old `GLOverlay` stays in the file, unused, until the new one is seen to work.

### Reuse (all exist)

| Need | Use |
|---|---|
| Sphere | `shapes/sphere.create_vbo()`: cached `PooledVBOHandler`, radius 0.5, scale by diameter |
| Axis cylinder | `shapes/cylinder.create_vbo()`: cached, radius 0.5, length 1, base at the origin, runs along +Z, scale `(d, d, length)` |
| Draw call | `vbo.render(program, position, angle, scale, smooth)` (sets uniforms `position`, `rotation` quaternion, `scale`, then draws; one VAO per GL context, built on first draw in each context, so the render thread's context is fine) |
| Material | `materials.Plastic(color).set(program)` with the program bound (`with shaders.faces:`) |
| Shaders | `shaders.ShaderProgram()` made in `initializeGL` with the widget's context current; use `.faces` |
| Matrices | `canvas_3d/camera.build_lookat_matrix(eye, forward, up)` (pure numpy) and `canvas_3d/canvas._build_perspective_matrix(fov, aspect, near, far)` |
| Thread | `canvas_base/render_thread.RenderThread` (see contract below) |
| Gate | `gl/scene_gate.SceneGate` |
| Surface | `surface_format.texture_format()` and `QSurfaceFormat.defaultFormat().samples()` as `CanvasBase._start_render_thread` does |

Per-frame uniforms of the faces program that the editors set (`CanvasBase._set_shader_programs`, `SceneLight.render`):
`view_position`, `projection`, `view`, `floor_y`, `has_reflection` (set 0 here), `show_depth`, and the light:
`light_position`, `light_ambient`, `light_diffuse`, `light_specular`.

### The render thread's contract with its canvas (`render_thread.py`)

The widget must provide: `scene_gate` (a `SceneGate`), `frame_lock` (`threading.Lock`), `_editor_name` (thread name), `size`
(tuple, the requested pixel size), `draw_frame()` (called on the render thread inside `scene_gate.frame()` and `frame_lock`, with
the multisampled FBO bound and the viewport set), `defaultFramebufferObject()` and `QOpenGLWidget.context()` for
`present()`. The widget's side, copied from `CanvasBase`:

* `__init__`: `setTextureFormat(surface_format.texture_format())`, `setUpdateBehavior(...)`, the lock, the gate, `_redraw_wanted`,
  `_render_thread`, `aboutToQuit.connect(self._stop_render_thread)`.
* `update()`: main thread only (hop with `app.CallAfter` otherwise), set `_redraw_wanted`, call `thread.request(self.size)`; ask
  Qt for nothing. Before the thread exists, fall back to `super().update()`.
* `paintGL()`: start the thread on the first paint (`glFinish()` first, then `RenderThread(self, QOpenGLWidget.context(self),
  texture_format, samples)`, `frame_ready.connect(self._show_frame, QueuedConnection)`, `start()`); request if
  `_redraw_wanted` or the size changed; `thread.present(self.defaultFramebufferObject())`.
* `_show_frame()`: the only place that calls `super().update()` once the thread exists, and only when `thread.has_new()`.
* `initializeGL()` is called again if Qt gives the widget a new context: stop the thread first.
* `app.py` sets `AA_ShareOpenGLContexts`, so buffers, textures and programs are shared across the widgets' contexts (VAOs,
  framebuffers and queries are not).

### Camera data (single writer, no gate needed)

Keep the direction as one immutable tuple `(x, y, z)` that the main thread assigns (`set_angle` stays main-thread only, keep the
`call_on_main_now` guard). `draw_frame()` copies the tuple once at the start of the frame and derives eye, forward, right, up
from the copy. Nothing the render thread reads is ever mutated in place.

### Model in normalized units (replaces `build_model(size)`)

The old model scaled everything with the widget size: `distance = size / 14`, `s = size / 40` (axis length), `r = s / 22` (axis
and sphere radius), cylinders from `cylinder.create(r, s, resolution=10, split=1)`, sphere `sphere.create(r, resolution=10)`.
Rotations: X axis `Angle.from_euler(0, 90, 0)`, Y axis `Angle.from_euler(270, 0, 0)`, Z axis none (the cylinder runs along +Z).
Colors (`Plastic`): X `(1.0, 0.2, 0.2)`, Y `(0.2, 1.0, 0.2)`, Z `(0.2, 0.2, 1.0)`, sphere `(0.1, 0.1, 0.1)`.

In units of `s`: axis length 1, radius `1/22` (diameter `2/22`), camera distance `40/14 = 2.857`. The old camera target was
`(0, 1, 0)` in ABSOLUTE units, so the framing changed with the widget size; at the default 150 px (`s = 3.75`) it is
`(0, 0.2667, 0)` in these units: use that so the gizmo looks the same at every size. Projection: 45 degrees, aspect 1, near 0.1,
far 50 (old); with distances in these units near/far need rescaling (for example near 0.05, far 20).

Draw with the pooled primitives: sphere scale `(2/22,) * 3`; each cylinder scale `(2/22, 2/22, 1.0)`; all at position 0.

Light (old fixed-function values): ambient `0.5`, diffuse `0.3`, specular `0.5`, placed at the camera (the old `GL_LIGHT0` was a
directional light along the view). Old material defaults were ambient 0.3, diffuse 0.5, specular 0.8, shininess 80.

Up vector (keep): `temp_up = (0, 1, 0)`; if `abs(dot(forward, temp_up)) > 0.999` use `(0, 0, 1)`; `right = normalize(cross(temp_up,
forward))`, `up = normalize(cross(forward, right))`, with the same fallbacks for near-zero lengths.

### What stays as it is

`Overlay(QtWidgets.QWidget)`: the border, `SetSize`, `moveEvent`/`resizeEvent` saving the config, `set_angle`, and the mouse
handling that moves and resizes the gizmo (corners resize, the rest moves) which lives on `GLOverlay` today
(`_on_left_down`, `_on_mouse_motion`, ...). Move that handling onto the new widget unchanged: it is main-thread widget code. After
a resize it calls `build_model(...)` and `set_angle(...)`; in the new widget a resize only changes the requested size.

### Decisions the user was asked (answered only with "hold this for later")

1. A small widget of its own (`QOpenGLWidget` + `RenderThread` + `SceneGate`), not a subclass of `CanvasBase` (which brings the
   camera, mouse handler, bounds manager, culling, scene objects and floor). Recommended.
2. The overlay's gate NOT part of the all-scenes gate (`AllScenes.change()` takes every registered gate): it reads no scene data.
   `SceneGate()` registers itself, so either give it an option to stay out of the registry or accept that a scene change waits
   for one tiny frame.
3. First build uses `ShaderProgram()` (compiles all six programs) rather than only the faces one.

### Risks and checks

* Nothing here can be run by the assistant: the user runs the app. Keep `GLOverlay` until the new widget is confirmed.
* Two render threads' contexts plus the overlay's: confirm `RenderThread` can be made on a widget that is a child of the canvas
  container (it only needs the widget's context current when it is constructed, on the main thread).
* The overlay widget may be hidden (`Config.editor_3d.axis_overlay.is_visible`): a hidden canvas's thread stays stalled until
  shown, by design; make sure `setVisible(False)` does not leave it holding anything.
* Test: rotate the camera quickly (wheel and drag) for several minutes with the overlay visible, drag and resize the gizmo
  while the camera moves, hide and show it, put it on each of the three editor sizes. Watch the log for `render thread` errors
  and `crash_*.log`.
