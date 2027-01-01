## FILES

#### __init__.py

Empty of local imports — marks the package only. `canvas_3d`/`canvas_schematic`/`canvas_pegboard`
each import the modules below directly (e.g. `from ..canvas_base import camera_base as ...`);
there is no `canvas_window`-style re-export here since this package has no "CanvasWindow" concept
of its own, only the `*Base` classes each editor's own window class extends.

#### hover_popup.py

`HoverPopup` — the label beside a resting pointer: plain text, lets the mouse pass through, kept inside its parent (the canvas window). Made on first use by `MouseHandlerBase._show_popup`.

#### camera_base.py

**Moves behind the scene gate (2026-12-20):** `zoom_at_point`, `Reset`, `Rotate`, `PanTilt`, `Zoom`, `Walk`, `Dolly`, `TruckPedestal` and `CenterOn` carry `@_scene_gate.changes_canvas` (the camera's own canvas's gate only) (also their overrides in `canvas_3d`, `canvas_pegboard` and `canvas_schematic`), so a render thread never draws a frame between the two writes of one move. Callers that make several moves in a row (the wheel's `_wheel_apply`, a drag step) hold `SCENE.change()` around them too; it nests.

`CameraBase` — the shared camera engine for all three editors. Splits behavior into genuinely
per-view-type pieces left abstract (`zoom_at_point` here; `_calculate_camera`/`Rotate`/`PanTilt`/
`Walk` are also abstract, implemented separately by each editor's locked-orthographic-vs-free-orbit
`Camera`) versus behavior that's truly view-agnostic and kept concrete (`Zoom`, `TruckPedestal`,
`CenterOn`, `Dolly`, `ProjectPoint`/`UnprojectPoint`). Owns `_send_event`/`_refresh_active_hover` —
called at the end of every movement method so any future "the camera just moved, no matter what
caused it" behavior has one hook instead of a matching call scattered across every input path;
built to fix a real gap where an active wire-placement preview or snapped drag kept reflecting a
stale camera framing after a mouse-wheel zoom or a held-key camera move that never touched
`on_mouse_motion`. A "move the whole rig" pair (`_position`+`_focal_position`, both bound to
`_update_camera`) uses an explicit `_updating_rig` flag to suppress the redundant recompute on the
first of the two writes — deliberately NOT done by wrapping the first write in
`with self._position:`, since `CallbackMixin`'s own batching guard would then silently drop every
*other* callback bound to `_position` too, not just this class's internal one (a real regression
once something else, `shapes.text`'s camera-tracking update, started depending on that write
firing). A stray comment in this file still says "new_canvas2d is dedicated to the flat
schematic/pegboard views" — leftover wording from before the `new_canvas2d`→`canvas_schematic`
rename; harmless, but a sign the rename was mechanical rather than a full re-read of every comment.


**One refresh per wheel tick (2026-12-20):** `hold_hover_refresh()` / `release_hover_refresh()` (nesting) put off `_refresh_active_hover` until the last release, which makes it once. `MouseHandlerBase._on_wheel_tick` wraps its camera movement in them: the wheel's zoom and its turn toward the mouse are two movements, and each ran the armed placement's whole step (a wire's slack reconcile and geometry, about 17 ms; measured in the log with the temporary wheel timing), so a tick cost 2 to 3 steps. The camera event listeners still get one event per movement, sent before the preview has moved. Not run in the app.

**Flat view pan follows the zoom (2026-12-31, user):** in a top down view `TruckPedestal` multiplies the step by `distance / _FLAT_PAN_DISTANCE` (200), so with the default `input.truck_pedestal` sensitivity 0.2 and speed 1.0 what is dragged stays exactly under the pointer at any height (those views draw `distance / 1000` mm per pixel), and a pan key step is a fixed number of screen pixels. Raising the sensitivity or speed now means "faster than the pointer". The 3D view is unchanged. Checked offscreen in both flat views from 50 to 20000.
#### canvas_base.py

**Hover pointer (2026-12-26):** `set_hover_cursor(shape)` sets the widget pointer for what is under the mouse (only the schematic uses it); `set_drag_pointer` blanks it for a drag and restores it after.

**Only the render thread asks Qt for a paint (2026-12-20):** for a canvas that has a render thread, `update()` and `repaint()` call `_request_frame()` (mark dirty, wake the thread, with the canvas's size) and ask Qt for nothing; `repaint()` is no longer synchronous there. The paint that swaps a picture in is asked for by `_show_frame` (the thread's `frame_ready`) (`show_picture` is gone: the drag and turn handlers only ask the render thread for a picture, `request_picture`, and never ask the canvas to paint); it only acts when `has_new()`. A canvas without a render thread yet (before its first paint) or without one at all (a dialog's) still goes through Qt's `update` / `repaint`. `paintGL` still starts the thread on the first paint and requests when `_redraw_wanted` or the size differs; its `present()` is what releases the stalled thread. Not run in the app.

**GL surface settings (2026-11-14):** `__init__` calls `setTextureFormat(surface_format.texture_format())` first thing (`Config.graphics.texture_format`/`srgb`); `initializeGL` enables `GL_FRAMEBUFFER_SRGB` when `Config.graphics.srgb` is on and, with `Config.debug.opengl.debug_context` on, `_attach_debug_logger()` starts a `QOpenGLDebugLogger` whose driver messages go to the app log (high severity -> error, medium -> warning, low -> notice, notification -> debug); if the context is not a debug context it logs one warning and carries on. All three need a restart (the format is built once, see `gl/MAP.md` `surface_format.py`).

(2026-11-08) `_draw_scene` starts a frame of `gl/wire_batch.py` (`BATCH.begin()`), flushes it after the main object loop (`_flush_wire_batch`: every wire that is not the selected object, in one draw) and again at the end (a selected wire), then `BATCH.end()`; every wire, cable and bundle of the view hands itself in (`objects/mixins/tube.py`).

`CanvasBase(QOpenGLWidget)` — the shared canvas lifecycle/render pipeline all three editors
subclass (ported from a prior wx `GLCanvas`; the class docstring still carries the full wx→Qt
mapping table). Declares the per-subclass construction contract as class-level `None` placeholders
each concrete `Canvas` is expected to fill (`_mouse_handler`, `camera`, `_editor_name`, `_floor`,
`bounds_manager`) and builds every genuinely shared piece directly in `__init__`
(`shaders.ShaderProgram`, the shared `culling.cull(...)` singleton, `camera_base`, `floor_base`,
`key_handler`, `scene_light`, `mouse_handler_base`). Drag/rotation dispatch is NOT wired up here
via a `_drag_handler: DragHandlerBase`/`_rotation_handler: RotationHandlerBase` attribute pair the
way an earlier (2026-08-17) design note describes — current source instead tracks one
`active_handler_obj` and routes mouse events to it through `MouseHandlerBase.
_dispatch_to_active_handler`; the real per-object-type interaction behavior now lives directly on
the view objects (`obj.obj3d`/`.objschematic`/`.objpegboard`, see
`objectsvar.base_var.BaseVar.handle_interaction`) and in the top-level `drag_handlers/` package,
not as a `CanvasBase`-declared handler-class hierarchy — MEMORY.md's note describing those two
specific attributes at this file's old line 342-343 no longer matches current source and should be
treated as superseded by this entry, not re-verified line-for-line. `_draw_scene` and `_render_selected_overlay` skip a selected object that has no view in that canvas, and `_report_view_less_selection` reports it once per canvas and object class, instead of dereferencing `None` (an exception escaping `paintGL` aborts the whole process in this PySide6 build; a selected circuit used to do exactly that, fixed 2026-10-25 by giving circuits placeholder views, with this guard as the safety net). Every selectable object needs a view in every canvas: `MouseHandlerBase.on_left_up` deselects through `canvas.get_selected()`, so a canvas that ignored a view-less selection would never deselect it (and a circuit's highlight would stay on).

**Redraws always run on the main thread (2026-12-08):** `CanvasBase.Refresh`, `update` and `repaint` check the calling thread and, from any thread but the main one, hand themselves to it: `update` and `repaint` with `app.CallAfter` (from the controlling worker that call waits, so a `repaint` still returns after the paint), `Refresh` with `app.CallLater` (tried 2026-12-08 for the jerky camera drag: the redraw runs after the jobs already queued on the worker and the caller does not wait). `Refresh` (user-edited 2026-12-09) checks `_ref_count` on the calling thread, then calls `super().update()` directly on the main thread or `CallLater(super().update)` from any other, skipping the `update` override's own hop; there is no coalescing, Qt merges repeated `update()` calls. `update` is overridden for this, so the direct `self.update()` calls in the canvases and `CanvasWindowBase.Refresh` are covered too. Not covered: `GLOverlay` in `canvas_3d/axis_overlay.py` (its own widget), `gl/model_preview/canvas.py`, and `render`/`grabFramebuffer`. `with canvas:` is only the `_ref_count` batch that makes `Refresh` do nothing; it does not take a GL context.

**`Refresh` takes the context first (2026-12-09):** on the main thread (directly, or queued with `app.CallLater`) it runs `_update_with_context`: `with self.context: super().update()`. A thread that holds the canvas context holds that lock, so `update` is not called until it lets go. The lock covers the `update()` call only. `update()` just queues the paint, and Qt takes the context for the paint (also on expose, resize and show) without the lock: a thread that takes the context between the two still aborts the process (reproduced on a stand-in). A second thread also cannot make a canvas context current at all unless the main thread has first moved it to that thread (`QOpenGLContext.moveToThread`), and nothing does that yet, so `with canvas.context:` is still main-thread only. A thread holding the context must never wait on the main thread: `Refresh` blocks there until the lock is free.

**Where Qt takes the canvas context (Qt 6.12.1, traced 2026-12-09):** inside `paintEvent` and `resizeEvent` (a Python override sits in front of both), and while the window is composited, only if the canvas rendered since the last composition (`grabFramebuffer` counts), which cannot be overridden: `aboutToCompose` is emitted after. `makeCurrent` is not virtual, so overriding it does not affect Qt. A thread with its OWN `QOpenGLContext` sharing with the canvas context (surface and context made on the main thread) never competes for the canvas context; buffers it filled were readable by the canvas in a stand-in test. VAOs are not shared between contexts.
**Keeping Qt off the context altogether (tested 2026-12-09, stand-in):** a `paintEvent` that does not call `super()` means Qt never renders the widget, so composition never takes the context; we draw with `makeCurrent` and call `update()` to show it. With the widget at 0 samples this held with the context lent to a thread. With 4 samples (`Config.graphics.msaa_samples` default) Qt takes the context after every canvas paint event to resolve them, even an empty one, and the stand-in aborted. `resizeEvent` still takes the context. The app does not do any of this yet.
**Waiting instead of replacing:** `paintEvent`/`resizeEvent` as `with self.context: super()...` survived a thread holding the context with 4 samples (stand-in), because the main thread does not go on until the context is back. The lock alone does not cover a handover: between the main thread moving the context away and the thread taking the lock a paint would get through, and a thread that takes the lock first and then asks for the context deadlocks with a waiting paint. A handover needs a "context is away" flag, set by the main thread, that these methods wait on too.

#### canvas_window_base.py

`CanvasWindowBase` — the shared outer-window wrapper each editor's `CanvasWindow` extends via
`super().__init__()`. Owns the fixed "virtual size" behavior that makes a plain `resizeEvent` only
`move()` the already-rendered, fixed-size inner canvas to recenter it, never touching the
camera/viewport/projection — a deliberate fix (see this file's DESIGN NOTES "Canvas render surface is a fixed
virtual size") for ugly letterboxing from FOV-recompute and a visible resize "shake" that were both
tried and rejected before landing on this fixed-oversized-canvas-plus-clipping design. Also owns
`request_fit_all`, which waits for a visible tab with a real (non-placeholder) size before
computing the fit, since `required_zoom_scale` returns a meaningless 1.0 while hidden.

#### render_thread.py

**Stall until swapped in (2026-12-20):** after a frame is published the thread waits on `_swapped` until `present()` (called by the canvas's `paintGL`) has copied that picture to the screen; `present()` copies the picture, then resets the swap marker (`_shown = _ready`) and only then sets it (in a `finally`, so a failed copy cannot leave the thread stalled for good); only a NEW picture does that, so a paint Qt makes by itself (window moved, uncovered) copies the shown picture again and releases nothing. `wait_for` is answered before the stall (it was for the drag lock step, which no longer waits; nothing calls it now, and the swap is the paint `frame_ready` asks for). `request()` is the one marker: it marks the canvas dirty and wakes the thread, and several of them during a stall give ONE more frame after the swap. No request, no frame. `stop()` sets `_swapped`, so a stalled thread (or one on a canvas that is not shown, which is not painted and so is never swapped in) ends. `_draw` returns whether it published a picture. While the thread is stalled it reads nothing: that is the moment for changes to what it reads. Stand-in check `D:\harness_designer_tmp\scripts\render_handshake_check.py` (11 checks, Qt and GL stubbed). Not run in the app.

(2026-12-09) `RenderThread(QThread)`, one per canvas of the MAIN window: it draws, the main thread only shows. Its own
`QOpenGLContext` (shared with the canvas context, made on the main thread inside `paintGL` and moved to the thread -- one made on
another thread while the canvas context is current claims to share and sees empty buffers), its own `QOffscreenSurface`, a
multisampled framebuffer and three single-sampled pictures. `paintGL`: `request(size)` if `update()`/`repaint()` ran since the
last paint or the size changed, then `present()` blits the newest picture. The thread sleeps on an `Event`, draws
(`CanvasBase.draw_frame` -> `_on_draw`) holding `canvas.frame_lock`, `glFinish`es and emits `frame_ready` (queued to
`CanvasBase._show_frame`, which paints without asking for another). Stopped on `aboutToQuit` and when `initializeGL` runs again.
There is no switch back to drawing on the main thread (user, 2026-12-09: the design stays, what is wrong with it gets fixed).
**Dialog canvases are not threaded** (`isinstance(mainframe, QDialog)`). Nor does a failed start fall back to the main thread
(removed at the user's request, 2026-12-09): the error is logged once and the canvas stays blank until `initializeGL` runs again. A threaded canvas's widget has 0 samples (the thread does the MSAA).

Rules for anything reached from `_on_draw`: no widgets (the axis overlay is told through `Canvas.axis_angle_changed`);
`with canvas.context:` does nothing on a render thread (`CONTEXTS.use_own_context`); a vertex array must be made per context;
module-level GL state must be per thread (`BATCH` and `FLOOR_OUTLINE` are `threading.local`). The object lists change on the main
thread while a frame is drawn: `_scene_lock` is held only to change or copy them, and `_on_draw` works on the copy. The culling
pool is one per process (`_CULL_LOCK`). Anything on the main thread that draws a canvas itself takes `canvas.frame_lock`
(`pegboard_print/renderer.render_tile`).

⚠ Needs `-X gil=0` (measured: 3 canvases of 150 ms each in 163 ms with the GIL off, 3 s with it on).
⚠ Known, not handled: the visibility flags picking reads (`bounds.ArrayPool`) are reset and refilled during a draw, so a click
while a frame is being drawn can miss; a buffer released on the main thread keeps its entry in `_vaos` for the render context,
so a private VBO's `release()` no longer deletes its buffer; `repaint()` returns before the new picture is drawn, and
`take_snapshot()` gets the last finished one.

(2026-12-09) `request()` returns a number, `wait_for(number, timeout)` sleeps until that picture is finished (never call it on
the main thread) and `has_new()` says whether a finished picture has not been shown.

#### drag_pointer.py

`Pointer` -- (2026-12-09) the mouse pointer drawn INTO the picture while an object is dragged or turned, so it cannot get ahead of the
object (the system pointer is hidden meanwhile). A drag draws a cross hair across the whole canvas; a turn a small protractor with the
angle beside it. Made on the main thread by `MouseHandlerBase._find_drag_pointer` (after each move step), kept by
`CanvasBase.set_drag_pointer`, drawn after `_on_draw` with `shaders.texture` in pixel coordinates. A drag is an armed
`DragHandlerBase`; a turn is a `RotationRings` whose `drag_reading()` is not `None` (inner band). Widget-internal drags (peg board
table/section) are neither and keep their own cursors. Cleared on any button press or release; it also stops drawing as soon as its
handler is no longer armed (deselect, escape). ⚠ Draws its own vertex array and textures for each picture and restores depth,
cull and blend state; the blend keeps the framebuffer's alpha as it is.

#### floor_base.py

`FloorBase` — an almost-empty abstract shell (`_initialize_grid`/`set`/`render` all
`raise NotImplementedError`), deliberately the one piece NOT unified across editors even though
the three main render shaders (faces/edges/vertices) are otherwise identical once driven off the
same camera-base split: floor/grid rendering genuinely differs per editor (3D: checkerboard tiles
+ lines; schematic/pegboard: a procedural dot grid — and even those two turned out byte-identical
to each other, see `canvas_pegboard/floor.py`'s own note). `__init__` takes no program argument;
`render()` takes the per-canvas `ShaderProgram` singleton itself and each concrete subclass picks
out its own fixed program (`.floor` vs `.grid`).

#### interaction.py

`MouseInteraction(enum.Enum)` — a small, dispatch-specific enum (`MOVE`/`LEFT_DOWN`/`LEFT_UP`/
`LEFT_DCLICK`/`RIGHT_DOWN`/`RIGHT_UP`/`MIDDLE_DOWN`/`MIDDLE_UP`/`CANCEL`) passed to
`BaseVar.handle_interaction`. Deliberately distinct from `gl.events`' `EVT_GL_*` string constants,
which also cover camera-movement and plain object-selection events that have nothing to do with an
armed add/drag/rotation handler.

#### key_handler.py

`KeyHandler` — the editor-agnostic held-key repeat engine. Spawns one daemon `threading.Thread`
running `_key_loop` per canvas; `KEY_MULTIPLES` normalizes numpad/shifted/punctuation key variants
to one canonical keycode. `clear_keys()` is called when a canvas loses keyboard focus.
`handle_event()` short-circuits one hardcoded diagnostic shortcut (Ctrl+Shift+D →
`canvas._dump_visible_objects()`) before any held-key tracking runs. Every movement type
(`rotate`/`pan_tilt`/`truck_pedestal`/`walk`/`zoom`/`reset`) is read straight off `self.config` and
simply skipped when `None` — the "config-null-gating" pattern that is *why* this file came out
100% byte-identical between the old `canvas3d`/`new_canvas2d` split before any explicit
unification plan even existed, and the template the user intends to extend to mouse handling next
(`Config` is being restructured so every editor's `input` sub-config shares identical attribute
names, with unsupported features set to a plain non-`ConfigDB` class full of `None`s rather than
omitted).

#### mouse_handler_base.py

**Mouse events are handled on the controlling worker (2026-12-08):** `canvas_base.CanvasEventFilter` calls `MouseHandlerBase.queue_event` instead of `handle_event`. It copies the Qt event into an immutable `event_records.MouseEvent` / `WheelEvent` (the Qt event is gone when the filter returns) and queues it with `app.CallOnWorker`; the worker runs `_apply` -> `handle_event`, so every `on_*` handler and `_pick_object` (pure CPU ray and bounds tests, no GL) run OFF the main thread, in the order the events arrived. A run of mouse moves is collapsed to its newest (`_MoveCell`: a move replaces the queued one until the worker has taken it; any other event ends the run). What only the main thread may touch goes through `app.CallAfter`, which from the worker waits and returns the result: `grabMouse`/`releaseMouse`, every `set_selected`, `_emit_event` (the signal the editors and add handlers listen to), the objects' `handle_interaction` / `handle_wheel`, the camera moves from a drag (`_move_camera_and_repaint`: every held button's move and the repaint in ONE trip, since a trip is a wait and this runs on every pixel of a drag) and `_wheel_notch` (orient the camera, accumulate the wheel and start its easing `QTimer`s, which are main-thread objects). Redraws are covered by `CanvasBase.Refresh/update/repaint`. **A canvas in a dialog (housing editor, part orientation, transition editor: `canvas.mainframe` is a `QDialog`) is not queued: `queue_event` handles it at once on the main thread** (user: dialogs stay on the main thread). The frame rate HUD's mouse timing (`_stats_mouse_*`) is measured in `_apply` and so now includes the waits on the main thread. All three canvases' handlers inherit this: their `MouseHandler` subclasses override `_get_view_object`.

**Hover popup:** every mouse callback starts with `cancel_popup_timer()` (so does the canvas event filter on `Leave`), and only `on_mouse_motion` calls `_create_popup_timer(mouse_pos)`, after the armed handler has had the move and only with no button held. It does nothing in the base: a view with a popup overrides it, sets `_popup_timer` on the main thread (`app.CallAfter`; the callbacks run on the controlling worker) and calls `_show_popup(text, mouse_pos)` when it fires. Stopping the timer and closing the popup are done by the base. A new callback must start with the cancel.

**Object drag event:** a move consumed by an armed handler with a button held emits no mouse move event; `_send_object_drag` emits `EVT_GL_OBJECT_DRAG` for the dragged object instead, in all three views. A consumed move with no button held (a placement session's hover) still emits `EVT_GL_MOUSE_MOVE`, in all three views; only the main window's status bar handlers listen to it, the sessions themselves get the move through `handle_interaction`. **Not yet audited / known risks:** `_pick_object` and `camera.UnprojectPoint` read scene and camera data while the main thread may change it; drag handlers (`handle_interaction`) still do their work on the main thread, so the gain is the copy, the order, the picking and the moves collapsing until their compute is split out; key events are not converted (`KeyHandler` already has its own thread). `CanvasBase.__enter__/__exit__` now take `_ref_lock` because `with canvas:` is entered from the worker as well.

`MouseHandlerBase` — the shared, editor-agnostic Qt mouse-event dispatcher; every editor's
`MouseHandler` extends it by overriding only `_get_view_object` (maps an `ObjectBase` to its
editor-specific view child: `.obj3d`/`.objschematic`/`.objpegboard`). Per its own module
docstring, every add/drag/rotation handler now lives directly on the relevant view-object instance
rather than as a separate Qt-signal listener reacting from outside; `CanvasBase.active_handler_obj`
tracks which one (if any) is currently armed, and `_dispatch_to_active_handler` routes every
button/motion event there first — called at the top of each `on_*` handler below, before any of
this class's own default click/drag/selection logic runs — with a `True` return meaning the event
was fully consumed. Also implements physically-motivated mouse-wheel easing
(`_WHEEL_TICK_MS`=16ms/`_WHEEL_EASE_RATIO`=0.35/`_WHEEL_MAX_PENDING`=2.0/`_WHEEL_IDLE_MS`=500): a
hardware wheel notch is one discrete step with nothing to interpolate between notches on its own,
so each notch's contribution is eased in over several ~60Hz ticks instead of applied instantly, with
a capped pending-distance buffer and an idle watchdog so a fast scroll burst can't leave the camera
visibly "coasting" well after the user stopped turning the wheel.

(2026-12-09) A drag or rotation step is **lock step**: the worker has the main thread apply the move (`_apply_move_step`),
**(Since 2026-12-20 the worker no longer waits for the picture: `CanvasBase.wait_for_picture` and the `show_picture` that followed are gone. `_apply_move_step` only asks the render thread for a picture, which may drop the request when a newer one makes it obsolete, and the render thread has the canvas painted when it is finished.)** It used to sleep until that step's picture was drawn, and only
then took the newest mouse move. Before this a finished picture waited behind the next step and the object trailed the
pointer by 220 ms. ⚠ Do not go back to a posted `update()` for the step's picture.

(2026-12-09) `_apply_move_step` takes its own canvas out of `one_redraw()`'s held set when a render thread will draw it, or the posted
paint showed the old picture again before the new one. It also sets the drag pointer (see drag_pointer.py).

(2026-12-09) While a project loads (`_is_loading`) nothing can be picked (`_pick_object` returns None; every click pick goes
through it), the empty-space menu is not shown and tool handlers get no events. Camera movement still works.


**Picture wait only off the main thread (2026-12-20):** the lock step in `_dispatch_to_active_handler` (a MOVE used to wait for its picture; it no longer does, see the lock step note above) waited only when the caller was not the main thread (`thread_ident.MAIN_THREAD_ID`). The wheel's easing tick and the keyboard camera moves reach it ON the main thread through `CameraBase._refresh_active_hover` while a placement or drag is armed, and `RenderThread.wait_for` says it must not be called there: each tick held the main thread for a whole frame (up to the 0.5 s limit), which made the wheel very jerky while placing an object. On main the picture is shown when the render thread finishes it (`_show_frame`). Not run in the app. The wheel's easing timer (`_wheel_timer`, 16 ms) is now a `PreciseTimer`; the default coarse timer can fire a tick late on Windows, which shows as an uneven ease (not measured in the app). **Timing log (2026-12-20):** the wheel, queue and call timing that was written inline here is now `mouse_log.py` (decorators, off by default), see that entry in `harness_designer/MAP.md`. **Wheel without the easing timer (2026-12-20):** `_wheel_timer`, `_wheel_pending`, `_on_wheel_tick`, `_wheel_notch` and the `_WHEEL_TICK_MS`/`_WHEEL_EASE_RATIO`/`_WHEEL_STOP_THRESHOLD`/`_WHEEL_MAX_PENDING` constants are gone (and with them the PreciseTimer note above). `on_mouse_wheel` (worker) takes `SCENE.change()` and runs `_wheel_apply` on main once per notch: the walk-turn toward the pointer and the wheel movement together inside `one_redraw()` / `with canvas`, one hover refresh, one repaint, the same as a camera drag (`_move_camera_and_repaint`). A notch moves the full step at once (before it was eased over several ticks), and the wheel's edge-relative walk turn now happens once per notch, not once per tick, so it is much smaller per notch than before. There is no wheel timer of any kind any more: `_wheel_idle_timer` and `_WHEEL_IDLE_MS` are gone too. Not run in the app. **Queue wait:** `mouse_log.MOUSE_LOG.stamp_arrival` on the two `event_records` factories notes when each record was made and `input_event` on `_apply` records `worker.queue.<wheel|move|button>.wait` and `.start_interval` (no `arrived` argument travels through `CallOnWorker` any more, and `_MoveCell` has no `arrived`).
**No profiling (2026-12-20):** the cProfile uses (the move step and the slow button calls) and `_PROFILE` are gone: cProfile instruments every thread through `sys.monitoring` and was suspected in two access violations on 3.14t with the GIL off. `SLOW CALL` no longer exists either.

**Mouse timing decorators (2026-12-20):** `mouse_handler_base.py` has no timing code of its own. `_app = MOUSE_LOG.wrap_app(...)` (the real `app` module while the log is off), `@MOUSE_LOG.input_arrival` on `queue_event`, `@MOUSE_LOG.input_event` on `_apply`, `@MOUSE_LOG.timed('pick_object')` on `_pick_object`, `@MOUSE_LOG.timed('wheel.dispatch_to_handler')` on `_dispatch_wheel_to_active_handler`, `@MOUSE_LOG.emit_event` on `_emit_event`, `@MOUSE_LOG.wheel_arrive` on `_WheelBacklog.arrive`; `canvas_window_base.event` has `widget_event(KeyPress, KeyRelease, ShortcutOverride)` and `RenderThread.present` / `_draw` have `timed('render.present')` / `timed('render.frame')`. The sub-timings that were taken inside a function (move apply, wheel pick / notch / repaint) are gone: the `CallAfter` timing (`worker.call.<name>.total`, `main.call.<name>.run`) covers them.

**Only the newest waiting wheel turn is kept (2026-12-31, user: the camera went on moving and speeding up long after the wheel stopped):** `_queue_wheel` replaces the turn still waiting for the worker (`_WheelCell`, as `_MoveCell` does for moves, but a move queued in between does not end it; a button event does). A replaced turn moves nothing and adds nothing to the speed-up, so at most one turn waits behind the one being applied. The old rule (drop every other one once more than 4 wait) still let the queue grow without limit: a 3D step on the Example project takes about 50-100 ms (it waits for the frame being drawn), so the 3D view makes only 10-18 steps a second. The mouse log prints how many were replaced. Replaced notches are travel the camera never makes. Measured offscreen with posted wheel events; not tried in the app.

**Wheel speed-up (2026-12-31, user):** repeated turns of the wheel move the camera further, in every view, since they all go through `on_mouse_wheel`. `_WheelSpeed` (one per handler) makes each notch bigger by the view's `Config.editor_*.input.wheel_speed_up` percent (default 25, 0 = off; Preferences > Mouse, per view) per notch that moves the camera and follows within the view's `input.wheel_reset_time` (ms, default 150, the gap between the events as they arrived, so a slow camera step is not a pause) in the same direction, up to `_WHEEL_MAX_SCALE` (20); a pause or a reversal starts over; part notches (touch pads) grow by their share. `_wheel_apply` scales the movement only, not the turn towards the pointer. In a top down view one zoom-in notch takes at most `_WHEEL_MAX_ZOOM_IN` (a quarter) of the distance, never less than a plain notch, so a fast roll does not slam into the minimum. The 3D dolly has no such guard (it has no distance to a target) and still stops at floor level. A wheel turn taken by an armed handler or an object (peg board table/section scroll) neither moves the camera nor counts. Checked offscreen through all three handlers; not tried in the app.

**2026-12-28:** `_dispatch_to_active_handler` offers a MOVE to `_hand_off_move` first (a view with a thread of its own for drag steps; the base has none) and `_handle_queued` calls `_wait_for_moves` before any event that is not a move. Note that the drag step below `CallAfter(_apply_move_step)` runs on the MAIN thread, with the worker waiting.

#### scene_light.py

`SceneLight` — always targets `shaders.faces`; pushes `light_position`/`light_ambient`/
`light_diffuse`/`light_specular` from `Config.*.lighting` every frame. Confirmed byte-for-byte
identical across what used to be the separate `canvas3d`/`new_canvas2d` packages (nothing in it is
actually editor-specific) — exactly the kind of fully-duplicated file the base-class effort was
built to absorb, and now lives here once instead of three times.

#### stats_overlay.py

`StatsOverlay(QLabel)` -- the frame rate / object count HUD in the upper right corner of a canvas, shown when `Config.debug.performance.show_stats` is on. Parented to the canvas WRAPPER (`CanvasWindowBase`), not the inner virtual-size GL widget, like `part_orientation.MeshStatsOverlay`. `CanvasBase.paintGL` stamps `time.perf_counter()` (not `time.time`, which only ticks every ~15 ms on Windows) and `CanvasBase._update_stats` feeds it twice a second: FPS is paints over a 0.5 s window (paint to paint, so it includes everything a frame costs); a gap over 1 s between paints means the scene was still, the window restarts and the rate shows `--` until it has data again; objects is `len(self._objects_in_view)`, the live objects that passed culling in the last `_draw_scene`. Turning the setting off hides the label on that canvas's next paint.

The label is a diagnostic readout, one line each: `FPS` (0.5 s window), `Avg FPS` (mean of the per-frame rate over the last `_STATS_AVG_SAMPLES` = 20 paints, a `collections.deque(maxlen=20)` FIFO in `CanvasBase`, cleared on an idle gap), `Paint` (ms inside `paintGL`, CPU side only), `Repaint` (ms a synchronous `CanvasBase.repaint()` takes -- `CanvasBase` overrides `repaint` only to time it), `Mouse` (events/s reaching the canvas and ms each in `CanvasEventFilter`), `Loop busy` (share of the window the GUI thread's event loop was working, from `LoopMonitor`, which counts the time between the dispatcher's `awake` and `aboutToBlock`; `awake` can fire several times between blocks, so only the first one starts a busy stretch -- restarting on each read ~0% and even negative), and `Objects`. The module also holds `EventProfiler`, an application-wide event filter that logs the top event types (receiver class + event type) by time every 2 s; it is switched by `Config.debug.performance.profile_events` (Debug Settings checkbox, default off) because it runs Python for every event in the app. `event_profiler(enabled)` creates it or removes its filter and drops it, so while the setting is off nothing is timestamped or collected; it is called from `CanvasBase._update_stats` (before the HUD gate, so the saved setting applies at startup even with the HUD off) and from `DebugSettingsDialog.SetValues` (applies a change at once). When the HUD is off `_update_stats` also calls `release_loop_monitor()`, which disconnects the `LoopMonitor` slots from the event dispatcher.

**How the 3D view got from ~35 to ~130 fps (2026-11-14):** `Paint` was ~1.2 ms the whole time, so the draw was never the cost. Two things were: (1) vsync -- `app.py` sets the swap interval on the default surface format from `Config.debug.performance.vsync` (default off = interval 0; see `harness_designer/MAP.md`), and (2) `MainFrame.Set3DCoordinates` rewriting the three status bar coordinate labels on every mouse move, each `QLabel.setText` posting a `LayoutRequest` to the main window and re-laying-out/repainting its tab bars, toolbars and panels every frame (see `ui/MAP.md` `mainframe.py`). Nothing in this folder needed changing for it.

## DESIGN NOTES

Lasting rules and design notes moved here from the repo-root `MEMORY.md` on 2026-11-01 and trimmed the
same day: bug-fix narratives were dropped (git history has them), keeping only what still constrains
the code. Point-in-time -- verify claims against the current code before relying on them.



#### Canvas design decisions (2026-08-12; the old `canvas2d`/`new_canvas2d`/`new_canvas_base` names are gone, now `canvas_base/`, `canvas_3d/`, `canvas_schematic/`, `canvas_pegboard/`)
- **Shared base, with abstract hooks where views differ.** The schematic and peg-board canvases render through the real 3D pipeline with a locked orthographic camera looking down world Y; the 2D shader survives only for the grid. Methods that must differ between locked-2D and free-orbit 3D are abstract in the base (`CameraBase._calculate_camera/Rotate/PanTilt/Walk`, `CanvasBase._get_view_object`, which tells `_draw_scene`/`add_object` whether to use `.obj3d` or `.objschematic`/`.objpegboard`); genuinely identical ones (`Zoom`, `TruckPedestal`, `CenterOn`, `ProjectPoint/UnprojectPoint`, `closest_point`) stay concrete. Sort new shared behaviour into one of those two buckets rather than defaulting to concrete. The faces/edges/vertices shader programs are shared by all views (they consume only generic camera uniforms); the floor/grid shader is the exception (`FloorBase` is an abstract shell). The goal is for all canvases' public APIs to be almost identical.
- **Config-null gating (user's pattern):** `Config` has the three editors as separate top-level classes, each with an `input` section with identical attribute names (`rotate`, `pan_tilt`, `truck_pedestal`, `walk`, `zoom`, `reset`, ...). A feature an editor does not support is a plain class WITHOUT the `ConfigDB` metaclass with every value `None`, and handlers check `if rot is not None:`. Use this for capability gating in key/mouse handlers instead of per-editor subclassing. Where mechanics genuinely differ (drag/rotation), each view subclasses a drag/rotation base with an overridable `__call__` that returns True if it handled the interaction and False otherwise; the mouse handler just calls it and falls back on False.
- **One shared culling pool.** Always go through `gl.culling.cull(...)`/`shutdown()` (a `sys.modules` replacement backing one `CullingThreadPool()` built at import); never instantiate a pool per canvas (canvas updates are serial on the main thread, so extra pools only add worker threads). `gl/object_picker.py`'s `find_object()` is the one shared, camera-agnostic picker (duck-typed on `camera.modelview/.projection/.viewport` with a required `get_view` callable); keep it that way. The peg-board mouse handler's own `_find_anchor_at_point` AABB hit test was the one remaining gap and may be stale.
- **Fixed virtual canvas size; a window resize never touches the camera.** Every canvas has a fixed virtual render size (`self.size`, `_virtual_w/_virtual_h`, changed only by an explicit `set_virtual_size()` such as `Canvas3D.set_virtual_size`), deliberately larger than any window (`part_orientation.py` uses 1600x900). The outer container's `resizeEvent` only `move()`s the inner GL widget to re-centre it and lets Qt clip; it never calls `notify_virtual_size_changed`, touches the viewport, or marks the camera dirty. Rejected earlier: adjusting FOV to the window (empty bars, and a visible left/right shake while dragging the window edge) and stretching the viewport to fill (aspect distortion). Side benefit: Qt recomposites the existing framebuffer, so resizing needs no GL redraw. Do not treat "the camera ignores a plain window resize" as a bug, and do not add a dirty flag there; for a real resolution change use `set_virtual_size()` (-> `notify_virtual_size_changed()` -> `glViewport` -> `update()`; not verified whether it marks the camera dirty). Anything that frames the view must fit the VISIBLE window crop, not the virtual canvas.

#### Stored project bounds + fit-to-project camera (built 2026-09-23)
The `projects` table has nullable TEXT columns `bounds_3d`, `bounds_schematic`, `bounds_pegboard` holding `[[min x,y,z],[max x,y,z]]` (exposed as `Project.bounds_*`; `None` = never saved); read at load, written at unload.
- **Lifecycle (user-specified order):** `MainFrame.unload()` tears objects down, deletes the 3D focal target, then `_save_project_bounds()` (each view's `bounds_manager.<view>.aabb.extent()`) LAST, then `bounds_manager.reset()`, then `gc.collect()`. App close runs `closeEvent` -> `if self._project is not None: self.unload()` first (check `_project`, never the `project` property, which opens the load dialog). `Project.__init__` recreates the focal target and calls `request_fit_all(stored_bounds)` on each editor BEFORE objects load; a view with no stored bounds is fitted from the loaded objects at the end of load.
- **Why reset and recreate the focal target:** unload never calls `ObjectBase.delete()`, so pool slots are never released and must be reset. `FocalTarget` owns slots in all three pools; a reset while it exists leaves dead slot indices (`IndexError` in `mark_visible`), hence `Canvas.delete_focal_target()`/`create_focal_target()` around it. `ArrayPool.reset()` drops storage in place (the pool and View objects stay the same because canvases hold references).
- **Fit (`CanvasWindowBase.request_fit_all`):** waits until the tab is visible with a real size (a hidden tab has a placeholder size and `required_zoom_scale` returns 1.0 hidden: the "zoomed way out at startup" bug), pads 15% of the extent per side, re-fits on resize until the user touches the camera (`_camera_state()` comparison). 2D: `distance = 1000 * extent/pixels`, recentre. 3D (perspective, `FOV_DEGREES` = 65 in `canvas_3d/canvas.py`): keeps viewing direction and eye-to-focal distance and moves the whole rig (`Camera.MoveRigTo`), centred on the box and backed off until all 8 corners fit, so the focal point can end up far from the project. `center_on_object` no-ops while `is_fit_active`.
- **User input during load:** a load pumps the event loop, so the user can orbit/zoom. `CanvasEventFilter` sets `CanvasBase._user_input_seen` on any mouse press/double-click or wheel turn; `Project.__init__` calls `editor.clear_user_input()` right after `create_focal_target()`, and `_try_fit_all` drops the request if the flag is set. `Project.__init__` ends with `Refresh()` on all three editors.
- **Schematic repaint gotcha:** `CanvasBase.add_object` calls `Refresh()` inside `with self:`, which treats it as batching (a no-op). 3D/pegboard repaint during load via their `_set_model()` refreshes; schematic has no model step, so `canvas_schematic.Canvas.add_object` calls `self.Refresh()` itself after registering.
