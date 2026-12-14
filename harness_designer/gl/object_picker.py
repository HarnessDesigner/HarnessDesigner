# © 2025-2026 Kevin G. Schlosser

"""
Mouse picking shared by the 3D, schematic and peg-board canvases.

A mouse position is turned into a world-space ray from the camera's current
matrices, and the ray is tested against the objects' boxes and then their
meshes. Nothing here depends on which camera class it is handed: only
``.modelview``, ``.projection`` and ``.viewport`` are read.
:func:`find_object` is the main entry point, :func:`build_ray` serves callers
that need the ray itself, and :func:`find_object_in_list` picks from a private
list of objects instead of from a canvas's bounds manager.
"""

from collections.abc import Callable, Iterable, Iterator
from typing import Any, Union as _Union
from typing import Union as _Union
from typing import TYPE_CHECKING, Union as _Union

import numpy as np
from math import inf

from .. import debug as _debug
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .canvas_3d import camera as _camera3d
    from .canvas_schematic import camera as _camera2d
    from .canvas_base import canvas_base as _canvas_base
    from .canvas_base import canvas_window_base as _canvas_window_base
    from .. import objects as _objects
    from ..bounds import array_pool as _array_pool
    from ...objects.objectsvar import base_var as _base_var


@_check_types.do
def _unproject_from_ndc(ndc: np.ndarray | tuple[float, float, float], inv_mvp: np.ndarray) -> np.ndarray | None:
    """
    Turn a point in normalized device coordinates back into world space.

    :param ndc: ``(x, y, z)``, each in the range -1.0 to 1.0.
    :type ndc: numpy.ndarray | tuple[float, float, float]

    :param inv_mvp: Inverse of ``projection * modelview`` (row-major).
    :type inv_mvp: numpy.ndarray

    :returns: The world-space ``(x, y, z)``, or ``None`` if the homogeneous ``w``
              of the result is close to zero.
    :rtype: numpy.ndarray | None
    """

    clip = np.array([ndc[0], ndc[1], ndc[2], 1.0], dtype=np.float32)

    world = inv_mvp.dot(clip)
    if np.isclose(world[3], 0.0):
        return None

    world /= world[3]

    return world[:3]


@_check_types.do
def build_ray(mouse_pos: "_point.Point", camera: _Union["_camera3d.Camera", "_camera2d.Camera"]) -> tuple[np.ndarray | None, np.ndarray | None]:
    """
    Unproject a mouse position into a world-space ray.

    Public, not module private, because other modules (add handlers, drag
    handlers, :mod:`harness_designer.handlers.transition_handler` and others) need
    the raw ray rather than the object :func:`find_object` would pick with it.

    :param mouse_pos: Mouse position in window/viewport pixel coordinates.
    :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

    :param camera: Camera providing ``.modelview``, ``.projection`` and
                   ``.viewport``.
    :type camera: :class:`~harness_designer.gl.canvas_3d.camera.Camera` |
                  :class:`~harness_designer.gl.canvas_schematic.camera.Camera`

    :returns: ``(origin, direc)``: the point on the near plane under the mouse and
              the normalized ray direction. ``(None, None)`` if either end of the
              ray cannot be unprojected, which callers treat as "nothing to pick".
    :rtype: tuple[numpy.ndarray | None, numpy.ndarray | None]
    """

    mx, my = mouse_pos.as_float[:-1]

    pj = camera.projection
    mv = camera.modelview
    viewport = camera.viewport

    mvp = pj.dot(mv)  # row-major
    inv_mvp = np.linalg.inv(mvp)
    vx, vy, vw, vh = viewport

    # convert mouse to GL bottom-left origin:
    wx = mx
    wy = (vh - my)

    # map to NDC
    ndc_x = (2.0 * (wx - vx) / vw) - 1.0
    ndc_y = (2.0 * (wy - vy) / vh) - 1.0

    # near: z = -1 (OpenGL NDC), far z = +1
    near_world = _unproject_from_ndc((ndc_x, ndc_y, -1.0), inv_mvp)
    far_world = _unproject_from_ndc((ndc_x, ndc_y, 1.0), inv_mvp)
    if near_world is None or far_world is None:
        return None, None

    origin = np.array(near_world, dtype=np.float32)
    direc = np.array(far_world, dtype=np.float32) - origin
    direc /= np.linalg.norm(direc)

    return origin, direc


# Set True to print, for every pick, each candidate the OBB and AABB passes
# return and what the mesh test and priority do with it -- for working out why
# a click selected something other than what was under the cursor. Off by
# default: it runs on every mouse move while an add session is hovering.
_DEBUG_PICK = False


@_check_types.do
def _debug_pick_report(origin: np.ndarray, direc: np.ndarray, canvas: "_canvas_base.CanvasBase", obb_hits: list[tuple[int, float]], aabb_hits: list[tuple[int, float]], hits: list[tuple[Any, float]], picked: _Union["_objects.ObjectBase", None]) -> None:
    """
    Print one block describing a pick, see ``_DEBUG_PICK``.

    The block holds the ray, every candidate of the OBB and AABB passes, the
    candidates that survived the mesh test and the object that was picked.

    :param origin: World-space start of the pick ray.
    :type origin: numpy.ndarray

    :param direc: Normalized direction of the pick ray.
    :type direc: numpy.ndarray

    :param canvas: Canvas that was picked against; its bounds pools are read to
                   describe each slot.
    :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`

    :param obb_hits: ``(slot index, t)`` pairs from the OBB pool's hit test.
    :type obb_hits: list[tuple[int, float]]

    :param aabb_hits: ``(slot index, t)`` pairs from the AABB pool's hit test.
    :type aabb_hits: list[tuple[int, float]]

    :param hits: View objects that passed the mesh test. Only the class name and
                 ``_pick_priority`` of each one are printed.
    :type hits: list[tuple[Any, float]]

    :param picked: The object the pick returned, ``None`` if nothing was picked.
    :type picked: :class:`~harness_designer.objects.object_base.ObjectBase` | None
    """

    @_check_types.do
    def describe(pool: "_array_pool.ArrayPool", index: int, t: float) -> str:
        """
        Format one line describing the object that owns a bounds pool slot.

        :param pool: Bounds pool that the slot belongs to.
        :type pool: :class:`~harness_designer.bounds.array_pool.ArrayPool`

        :param index: Slot index in *pool*.
        :type index: int

        :param t: Distance along the ray at which the slot's box was hit.
        :type t: float

        :returns: The slot, distance, class names, pick priority and box extents, or a
                  ``<no object>`` line if the slot's owner no longer exists.
        :rtype: str
        """

        obj = pool.resolve(index)
        if obj is None:
            return f'    slot {index:5d} t={t:9.3f}  <no object>'

        row = np.asarray(pool.read(index), dtype=np.float64)
        kind = f'{type(obj).__name__}/{type(obj.parent).__name__}'

        if row.shape[0] == 8:
            c0 = row[0]
            seen = c0 + 0.5 * ((row[1] - c0) + (row[3] - c0) + (row[4] - c0))
            lo = row.min(axis=0)
            hi = row.max(axis=0)
            box = (f'pool-centre=({seen[0]:8.2f},{seen[2]:8.2f}) '
                   f'corners x[{lo[0]:8.2f},{hi[0]:8.2f}] z[{lo[2]:8.2f},{hi[2]:8.2f}]')
        else:
            box = f'aabb x[{row[0][0]:8.2f},{row[1][0]:8.2f}] z[{row[0][2]:8.2f},{row[1][2]:8.2f}]'

        return f'    slot {index:5d} t={t:9.3f}  {kind:34s} prio={obj._pick_priority}  {box}'

    lines = [f'---- pick: ray origin=({origin[0]:.2f},{origin[1]:.2f},{origin[2]:.2f}) '
             f'dir=({direc[0]:.4f},{direc[1]:.4f},{direc[2]:.4f})']

    lines.append(f'  OBB pass ({len(obb_hits)}):')
    lines.extend(describe(canvas.bounds_manager.obb, i, t) for i, t in obb_hits)

    lines.append(f'  AABB pass ({len(aabb_hits)}) -- only used if the OBB pass is empty:')
    lines.extend(describe(canvas.bounds_manager.aabb, i, t) for i, t in aabb_hits)

    lines.append('  survived the mesh test: ' + ', '.join(
        f'{type(w).__name__}(prio {w._pick_priority})' for w in hits))  # NOQA
    lines.append(f'  picked: {type(picked).__name__ if picked is not None else None}')

    print('\n'.join(lines))


@_check_types.do
def _render_id_of(wrapped: "_base_var.BaseVar") -> int:
    """
    Get the draw-order id used to break ties between stacked floating panels.

    Only a peg-board wire table and a concentric section widget have a
    ``render_id``; both draw it from ``Table._render_id_counter``, so a section
    widget stacks against the wire tables by the same counter. Every other object
    gives 0. The decision is made with the ``is_pegboard_table`` and
    ``is_pegboard_section`` properties of ``wrapped.parent`` (the facade, where
    every ``is_*`` property lives, see
    :class:`~harness_designer.objects.object_base.ObjectBase`) rather than with
    ``getattr``, following the project's rule against ``getattr``/``hasattr`` for
    control flow.

    :param wrapped: View object of the candidate being ranked.
    :type wrapped: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`

    :returns: The panel's ``render_id``, or 0 for any other object.
    :rtype: int
    """

    # a concentric section widget stacks against the wire tables by the same counter
    if wrapped.parent.is_pegboard_table or wrapped.parent.is_pegboard_section:
        return wrapped.render_id

    return 0


@_debug.logfunc
@_check_types.do
def find_object(mouse_pos: "_point.Point", camera: _Union["_camera3d.Camera", "_camera2d.Camera"],
                canvas: "_canvas_window_base.CanvasWindowBase", current_selection: _Union["_objects.ObjectBase", None] = None) -> _Union["_objects.ObjectBase", None]:
    """
    Find the object under the mouse among everything registered with a canvas.

    The coarse candidate list comes from the bounds pool itself
    (:meth:`~harness_designer.bounds.array_pool.ArrayPool.hit_test`), a single
    vectorized ray test against every currently visible OBB. The AABB pool is used
    only if the OBB pass finds nothing. Each candidate is then narrowed with its
    own precise ``hit_test_step3`` (a per-triangle mesh test); the pool pass is
    only the cheap first filter, never the final answer. Candidates with a
    negative ``_pick_priority`` are never picked.

    The survivors are ranked by ``_pick_priority`` (highest first), then by the id
    from :func:`_render_id_of` (highest first), then by distance along the ray.

    :param mouse_pos: Mouse position in window/viewport pixel coordinates.
    :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

    :param camera: Camera providing ``.modelview``, ``.projection`` and
                   ``.viewport``.
    :type camera: :class:`~harness_designer.gl.canvas_3d.camera.Camera` |
                  :class:`~harness_designer.gl.canvas_schematic.camera.Camera`

    :param canvas: The canvas being picked against. Only
                   ``canvas.bounds_manager.aabb`` and ``canvas.bounds_manager.obb``
                   are used, so anything exposing that pair works.
    :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_window_base.CanvasWindowBase`

    :param current_selection: Currently selected object. If it is the best ranked
                              hit the next one is returned, so repeated clicks
                              cycle through overlapping objects.
    :type current_selection: :class:`~harness_designer.objects.object_base.ObjectBase` | None

    :returns: The picked object, or ``None`` if nothing was hit.
    :rtype: :class:`~harness_designer.objects.object_base.ObjectBase` | None
    """

    origin, direc = build_ray(mouse_pos, camera)
    if origin is None:
        return None

    # Real oriented box first (accurate) -- an AABB-only hit (through the
    # loose envelope but not the actual box) is only ever used as a
    # fallback when the OBB pass finds nothing at all, so a genuinely
    # inert/degenerate box (see ArrayPool's sentinel-row/degenerate-axis
    # guards) never wrongly swallows a real pick.
    pool = canvas.bounds_manager.obb
    pool_hits = pool.hit_test(origin, direc)
    obb_hits = pool_hits
    aabb_hits = []

    if _DEBUG_PICK:
        aabb_hits = canvas.bounds_manager.aabb.hit_test(origin, direc)

    if not pool_hits:
        pool = canvas.bounds_manager.aabb
        pool_hits = pool.hit_test(origin, direc)

    # hit_test yields (slot index, t_hit) pairs, nearest first -- resolve
    # each back to the live object that owns the slot (None if it was
    # already garbage collected).
    candidates = [obj for obj in (pool.resolve(index) for index, _ in pool_hits)
                  if obj is not None]

    if not candidates:
        if _DEBUG_PICK:
            _debug_pick_report(origin, direc, canvas, obb_hits, aabb_hits, [], None)

        return None

    # A negative _pick_priority means "never pickable" (gizmo overlays --
    # see BaseVar._pick_priority), checked before the costlier step3 test.
    hits = [wrapped for wrapped in candidates
            if wrapped._pick_priority >= 0 and wrapped.hit_test_step3(origin, direc)]  # NOQA

    if not hits:
        if _DEBUG_PICK:
            _debug_pick_report(origin, direc, canvas, obb_hits, aabb_hits, [], None)

        return None

    # A wire marker/wire layout handle can legitimately sit fully inside
    # its wire's tube (a layout handle has no radial offset at all), so
    # nearest-ray-distance alone can never reliably prefer it -- the
    # wire's own near surface is, correctly, physically closer along that
    # ray. BaseVar._pick_priority (default 0, bumped by WireMarker/
    # WireLayout/BundleLayout, and by the peg-board Table higher still --
    # a table always wins against ordinary scene geometry, see that
    # class's own comment) breaks that tie explicitly: higher priority
    # wins outright. ``hit_test`` already returned *candidates* nearest-
    # hit first, and Python's sort is stable, so re-sorting on priority
    # alone preserves that original distance order within each priority
    # tier -- EXCEPT for whatever ``_render_id_of`` supplies as a second
    # key first: several Tables placed at the exact same default position
    # (0, 0, 0) are, by construction, equally "nearest" along the ray
    # (identical geometry -> identical hit distance), so distance can
    # never break that tie at all -- only real draw order can, and
    # render_id is exactly that (bumped once per table, every time
    # render() actually draws it -- see objects_pegboard.table.Table.
    # render). Every other object type falls through to 0 here, so this
    # adds no behavior change for them: their ties still fall through to
    # the original nearest-hit-first order via the stable sort, same as
    # before.
    hits.sort(key=lambda wrapped: (-wrapped._pick_priority, -_render_id_of(wrapped)))

    picked = [wrapped.parent for wrapped in hits]

    if current_selection is None or len(picked) == 1:
        result = picked[0]
    elif picked[0] is current_selection:
        # If the closest hit is the currently selected object, cycle to the next.
        result = picked[1]
    else:
        result = picked[0]

    if _DEBUG_PICK:
        _debug_pick_report(origin, direc, canvas, obb_hits, aabb_hits, hits, result)

    return result


# Ray vs AABB (slab method)
@_check_types.do
def _ray_intersect_aabb(orig: np.ndarray, direc: np.ndarray, aabb_min: np.ndarray, aabb_max: np.ndarray, t0: float = 0.0, t1: float = inf) -> tuple[bool, float | None]:
    """
    Test a ray against an axis-aligned bounding box (slab method).

    :param orig: World-space start of the ray.
    :type orig: numpy.ndarray

    :param direc: Direction of the ray.
    :type direc: numpy.ndarray

    :param aabb_min: Minimum ``(x, y, z)`` corner of the box.
    :type aabb_min: numpy.ndarray

    :param aabb_max: Maximum ``(x, y, z)`` corner of the box.
    :type aabb_max: numpy.ndarray

    :param t0: Smallest distance along the ray to accept.
    :type t0: float

    :param t1: Largest distance along the ray to accept.
    :type t1: float

    :returns: ``(True, t)`` with the distance at which the ray enters the box, or
              ``(False, None)`` if it misses. ``t`` is *t0* when the ray starts
              inside the box.
    :rtype: tuple[bool, float | None]
    """

    tmin_vals = np.full(3, -inf, dtype=np.float32)
    tmax_vals = np.full(3, inf, dtype=np.float32)

    for i in range(3):
        if np.abs(direc[i]) > 1e-8:  # not parallel to this slab
            inv_d = 1.0 / direc[i]
            t_near = (aabb_min[i] - orig[i]) * inv_d
            t_far = (aabb_max[i] - orig[i]) * inv_d

            tmin_vals[i] = min(t_near, t_far)
            tmax_vals[i] = max(t_near, t_far)
        else:
            # Ray is parallel to this slab
            if orig[i] < aabb_min[i] or orig[i] > aabb_max[i]:
                # Ray origin is outside the slab, no intersection
                return False, None

    t_enter = max(t0, np.max(tmin_vals))
    t_exit = min(t1, np.min(tmax_vals))

    if t_enter <= t_exit and t_exit >= 0.0:
        return True, t_enter

    return False, None


# Ray vs OBB (slab method, using the box's own edge axes instead of world
# X/Y/Z) -- see corner ordering in utils.bounding_boxes.compute_obb:
# corner 0 = (x1,y1,z1), 1 toggles x, 3 toggles y, 4 toggles z. A rigid
# rotation + per-axis local scale preserves that edge structure, so this
# holds for any BaseVar.obb regardless of orientation.
@_check_types.do
def _ray_intersect_obb(orig: np.ndarray, direc: np.ndarray, obb: np.ndarray, t0: float = 0.0, t1: float = inf) -> tuple[bool, float | None]:
    """
    Test a ray against an oriented bounding box.

    This is the slab method using the box's own edge axes instead of world X/Y/Z.
    It is needed because the axis-aligned envelope around a rotated box (see
    :func:`_ray_intersect_aabb`) is a loose fit for diagonally oriented objects
    like wires: a long diagonal wire's AABB reaches far past its thin cylinder, so
    a ray can register a nearer AABB hit than the true surface and steal the pick
    from a smaller object (such as a wire marker) that visually sits on top of it.

    :param orig: World-space start of the ray.
    :type orig: numpy.ndarray

    :param direc: Direction of the ray.
    :type direc: numpy.ndarray

    :param obb: 8 x 3 array of box corners, in the order produced by
                ``utils.bounding_boxes.compute_obb``. Corners 1, 3 and 4 differ
                from corner 0 along the box's x, y and z edges.
    :type obb: numpy.ndarray

    :param t0: Smallest distance along the ray to accept.
    :type t0: float

    :param t1: Largest distance along the ray to accept.
    :type t1: float

    :returns: ``(True, t)`` with the distance at which the ray enters the box, or
              ``(False, None)`` if it misses or the box has a zero length edge.
    :rtype: tuple[bool, float | None]
    """

    c0, c1, c3, c4 = obb[0], obb[1], obb[3], obb[4]
    center = c0 + 0.5 * ((c1 - c0) + (c3 - c0) + (c4 - c0))

    tmin_vals = np.full(3, -inf, dtype=np.float32)
    tmax_vals = np.full(3, inf, dtype=np.float32)

    p = center - orig

    for i, edge in enumerate((c1 - c0, c3 - c0, c4 - c0)):
        length = np.linalg.norm(edge)
        if length < 1e-8:
            return False, None

        axis = edge / length
        half_extent = length * 0.5

        e = np.dot(axis, p)
        f = np.dot(axis, direc)

        if np.abs(f) > 1e-8:
            t_near = (e - half_extent) / f
            t_far = (e + half_extent) / f

            tmin_vals[i] = min(t_near, t_far)
            tmax_vals[i] = max(t_near, t_far)
        elif abs(e) > half_extent:
            # Ray is parallel to this slab and outside it -- no intersection
            return False, None

    t_enter = max(t0, np.max(tmin_vals))
    t_exit = min(t1, np.min(tmax_vals))

    if t_enter <= t_exit and t_exit >= 0.0:
        return True, t_enter

    return False, None


@_check_types.do
def _aabb_screen_bbox_and_depth(bboxes: np.ndarray, camera: _Union["_camera3d.Camera", "_camera2d.Camera"]) -> Iterator[tuple[tuple[float, float, float, float], float]]:
    """
    Project the corners of a bounding box to a screen rectangle with a depth.

    Projected y is flipped so the origin is the top left, matching mouse
    coordinates. The depth is the distance of the closest corner in front of the
    camera, or infinity if no corner is in front of it. A corner whose clip space
    ``w`` is close to zero is skipped.

    :param bboxes: Box corners, one ``(x, y, z)`` row per corner.
    :type bboxes: numpy.ndarray

    :param camera: Camera providing ``.modelview``, ``.projection`` and
                   ``.viewport``.
    :type camera: :class:`~harness_designer.gl.canvas_3d.camera.Camera` |
                  :class:`~harness_designer.gl.canvas_schematic.camera.Camera`

    :returns: A generator that yields
              ``((min_x, min_y, max_x, max_y), depth)`` tuples.
    :rtype: Iterator[tuple[tuple[float, float, float, float], float]]
    """

    screen_pts = []
    depths = []
    any_in_front = False

    mv = camera.modelview
    pj = camera.projection
    viewport = camera.viewport

    for corner in bboxes:

        v = np.array([corner[0], corner[1], corner[2], 1.0], dtype=np.float32)
        eye = mv.dot(v)
        clip = pj.dot(eye)

        w = clip[3]
        if np.isclose(w, 0.0):
            continue

        ndc = clip[:3] / w
        vx, vy, vw, vh = viewport

        winx = vx + (ndc[0] + 1.0) * vw * 0.5
        winy = vy + (ndc[1] + 1.0) * vh * 0.5
        winz = (ndc[2] + 1.0) * 0.5

        winy = viewport[3] - winy

        screen_pts.append((winx, winy, winz))

        eye_z = eye[2]
        if eye_z < 0:
            any_in_front = True
            depths.append(-eye_z)
        else:
            depths.append(inf)

        xs = [p[0] for p in screen_pts]
        ys = [p[1] for p in screen_pts]

        bbox2d = (min(xs), min(ys), max(xs), max(ys))

        # depth metric: closest in-front corner if possible
        if any_in_front:
            depth_metric = float(min(d for d in depths if d != inf))
        else:
            depth_metric = float(min(depths))

        yield bbox2d, depth_metric


@_debug.logfunc
@_check_types.do
def _pick_candidates_at_mouse(mx: float, my: float, scene_objects: Iterable["_objects.ObjectBase"],
                              camera: _Union["_camera3d.Camera", "_camera2d.Camera"],
                              get_view: Callable[["_objects.ObjectBase"], "_base_var.BaseVar"], tol_pixels: float = 3.0) -> list[tuple[float, "_objects.ObjectBase"]]:  # NOQA
    """
    Collect the objects whose projected box lies under the mouse.

    This is the screen-space coarse pass of :func:`find_object_in_list`. Objects
    whose view has no ``obb`` are skipped.

    *get_view* deliberately has no default: every caller must state which view
    object it picks against, so it can never silently collect the wrong one (for
    example a 2D-plane editor picking against ``obj3d``).

    :param mx: Mouse x position in window/viewport pixels.
    :type mx: float

    :param my: Mouse y position in window/viewport pixels, from the top.
    :type my: float

    :param scene_objects: Objects to test.
    :type scene_objects: Iterable[:class:`~harness_designer.objects.object_base.ObjectBase`]

    :param camera: Camera providing ``.modelview``, ``.projection`` and
                   ``.viewport``.
    :type camera: :class:`~harness_designer.gl.canvas_3d.camera.Camera` |
                  :class:`~harness_designer.gl.canvas_schematic.camera.Camera`

    :param get_view: Gives the view object to pick against for a scene object, for
                     example ``lambda obj: obj.obj3d`` in the 3D editor or
                     ``lambda obj: obj.objschematic`` in the schematic editor.
    :type get_view: Callable[[:class:`~harness_designer.objects.object_base.ObjectBase`],
                    :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`]

    :param tol_pixels: Distance outside a screen rectangle, in pixels, that still
                       counts as a hit.
    :type tol_pixels: float

    :returns: ``(depth, object)`` pairs sorted by depth, closest first.
    :rtype: list[tuple[float, :class:`~harness_designer.objects.object_base.ObjectBase`]]
    """

    mx_screen = mx
    my_screen = my

    candidates = []
    for obj in scene_objects:
        wrapped = get_view(obj)
        if wrapped.obb is None:
            continue

        for (minx, miny, maxx, maxy), depth in (
            _aabb_screen_bbox_and_depth(wrapped.obb, camera)
        ):

            if (
                minx - tol_pixels <= mx_screen <= maxx + tol_pixels and
                miny - tol_pixels <= my_screen <= maxy + tol_pixels
            ):

                candidates.append((depth, obj))

    candidates.sort(key=lambda k: k[0])

    return candidates


@_debug.logfunc
@_check_types.do
def find_object_in_list(mouse_pos: "_point.Point", scene_objects: Iterable["_objects.ObjectBase"],
                        camera: _Union["_camera3d.Camera", "_camera2d.Camera"],
                        get_view: Callable[["_objects.ObjectBase"], "_base_var.BaseVar"], current_selection: _Union["_objects.ObjectBase", None] = None) -> _Union["_objects.ObjectBase", None]:
    """
    Find the object under the mouse among a caller supplied list of objects.

    This is the original list based picker, kept for callers that pick against a
    private candidate list that is not registered with a canvas's bounds manager
    (the rotation rings' tick facades used it until they moved to their own array
    test, ``rotation_handlers.rotation_ring.outer_ring.OuterRing.pick_tick_index``).
    Everything registered with a canvas goes through :func:`find_object`.

    Every view object returned by *get_view* (a subclass of
    :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`) has to expose
    ``.obb``, ``.aabb``, ``._pick_priority`` and ``hit_test_step3``.

    Each screen-space candidate is tested against its oriented box, or against its
    axis-aligned box when it has no usable one, and a box hit only counts if the
    mesh test ``hit_test_step3`` also passes. Hits found through the AABB are used
    only when no oriented box hit passed. The hits are ranked by
    ``_pick_priority`` and then by distance.

    :param mouse_pos: Mouse position in window/viewport pixel coordinates.
    :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

    :param scene_objects: Objects to test, each resolvable through *get_view*.
    :type scene_objects: Iterable[:class:`~harness_designer.objects.object_base.ObjectBase`]

    :param camera: Camera providing ``.modelview``, ``.projection`` and
                   ``.viewport``.
    :type camera: :class:`~harness_designer.gl.canvas_3d.camera.Camera` |
                  :class:`~harness_designer.gl.canvas_schematic.camera.Camera`

    :param get_view: Gives the view object to pick against for a scene object, for
                     example ``lambda obj: obj.obj3d`` or
                     ``lambda obj: obj.objschematic``. It deliberately has no
                     default: every caller must state which view object it picks
                     against, so it can never silently collect the wrong one.
    :type get_view: Callable[[:class:`~harness_designer.objects.object_base.ObjectBase`],
                    :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`]

    :param current_selection: Currently selected object. If it is the best ranked
                              hit the next one is returned, so repeated clicks
                              cycle through overlapping objects.
    :type current_selection: :class:`~harness_designer.objects.object_base.ObjectBase` | None

    :returns: The picked object, or ``None`` if nothing was hit.
    :rtype: :class:`~harness_designer.objects.object_base.ObjectBase` | None
    """

    mx, my = mouse_pos.as_float[:-1]

    pj = camera.projection
    mv = camera.modelview
    viewport = camera.viewport

    candidates = _pick_candidates_at_mouse(mx, my, scene_objects, camera, get_view=get_view)

    if not candidates:
        return None

    # compute inv(P * MV)
    mvp = pj.dot(mv)  # row-major
    inv_mvp = np.linalg.inv(mvp)
    vx, vy, vw, vh = viewport

    # convert mouse to GL bottom-left origin:
    wx = mx
    wy = (vh - my)

    # map to NDC
    ndc_x = (2.0 * (wx - vx) / vw) - 1.0
    ndc_y = (2.0 * (wy - vy) / vh) - 1.0

    # near: z = -1 (OpenGL NDC), far z = +1
    near_world = _unproject_from_ndc((ndc_x, ndc_y, -1.0), inv_mvp)
    far_world = _unproject_from_ndc((ndc_x, ndc_y, 1.0), inv_mvp)
    if near_world is None or far_world is None:
        origin = direc = None
    else:
        origin = np.array(near_world, dtype=np.float32)
        direc = np.array(far_world, dtype=np.float32) - origin
        direc /= np.linalg.norm(direc)

    # Build ray once
    if origin is None:
        # fallback: just pick first candidate
        return candidates[0][1]

    # Evaluate ray hit for ALL candidates against their real oriented box
    # first (accurate) -- an AABB-only hit (ray passes through the loose
    # envelope but not the actual box) is kept as a lower-priority
    # fallback so objects near the edge of the screen-space pick
    # tolerance don't just disappear; see _ray_intersect_obb.
    #
    # Neither envelope test is precise enough to accept on its own: a
    # multi-segment object (Wire/Bundle) can't have a real oriented box at
    # all -- BaseVar3D.obb documents that it degenerates to the same loose
    # axis-aligned union-of-segments envelope as its own aabb for those
    # types -- so a ray passing anywhere through that envelope (which can
    # be huge for a routed, multi-bend wire) would otherwise register as
    # a hit far from the actual thin cylinder, stealing the pick from
    # whatever's really under the cursor (e.g. a housing/cavity behind a
    # routed wire). hit_test_step3 -- a real per-triangle mesh test,
    # already correctly implemented per-segment on Wire/Bundle and against
    # the whole mesh on every other object -- is the actual precision
    # gate; only a candidate that passes it is accepted as a genuine hit.
    hits = []
    fallback_hits = []
    for _, obj in candidates:
        wrapped = get_view(obj)
        obb = wrapped.obb
        # _ray_intersect_obb indexes obb[0]/[1]/[3]/[4] -- a real 8-corner
        # box (see utils.bounding_boxes.compute_obb) always has enough
        # rows for that. A malformed OBB (fewer than 5 rows -- seen from
        # Model3D.obb, which is read fresh from a DB column written by a
        # separate background CAD-conversion process this code has no
        # control over) used to crash click-picking outright instead of
        # just falling back to the looser AABB test below, same as the
        # documented "no real oriented box" case already does for a
        # multi-segment Wire/Bundle.
        has_obb = obb is not None and len(obb) >= 5
        hit, t_hit = _ray_intersect_obb(origin, direc, obb) if has_obb else (False, None)
        if hit:
            if wrapped.hit_test_step3(origin, direc):
                hits.append((t_hit, obj))
            continue

        wmin, wmax = wrapped.aabb
        hit, t_hit = _ray_intersect_aabb(origin, direc, wmin, wmax)
        if hit and wrapped.hit_test_step3(origin, direc):
            fallback_hits.append((t_hit, obj))

    if not hits:
        hits = fallback_hits

    if not hits:
        return None

    # A wire marker/wire layout handle can legitimately sit fully inside
    # its wire's tube (a layout handle has no radial offset at all), so
    # nearest-ray-distance alone can never reliably prefer it -- the
    # wire's own near surface is, correctly, physically closer along that
    # ray. BaseVar._pick_priority (default 0, bumped by WireMarker/
    # WireLayout/BundleLayout) breaks that tie explicitly: higher
    # priority wins outright, nearest-hit only tie-breaks within the same
    # priority tier.
    hits.sort(key=lambda k: (-get_view(k[1])._pick_priority, k[0]))

    if current_selection is None or len(hits) == 1:
        return hits[0][1]

    # If the closest hit is the currently selected object, cycle to the next.
    if hits[0][1] is current_selection:
        return hits[1][1]

    return hits[0][1]
