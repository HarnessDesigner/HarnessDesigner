# © 2025-2026 Kevin G. Schlosser

"""
Pure-numpy geometry analysis for connector housing inspection.

Groups mesh triangles into planar surfaces, finds the hole outlines in them,
classifies outlines as circles or rectangles and builds preview meshes for
terminal cavities.  No Qt or OpenGL dependencies.
"""

import math
import numpy as np
from collections import defaultdict
from typing import Any
from .... import check_types as _check_types
from ....utils import mesh_surface as _mesh_surface


# ── 1.  Surface grouping ──────────────────────────────────────────────────────

@_check_types.do
def compute_surfaces(
    vertices: np.ndarray,   # (3N, 3) float32 — triangle-soup positions
    face_normals: np.ndarray,   # (3N, 3) float32 — face normal repeated per vertex
    normal_tol: float = 0.02,
    dist_tol: float = 0.5,
) -> list[_mesh_surface.Surface]:

    """
    Group triangle indices into coplanar surface groups.

    Triangles are bucketed by their rounded face normal and plane distance.  The
    normals are made direction independent first, so ``n`` and ``-n`` land in
    the same group.

    :param vertices: ``(3N, 3)`` ``float32`` triangle soup positions.
    :type vertices: :class:`numpy.ndarray`

    :param face_normals: ``(3N, 3)`` ``float32`` face normal repeated for every
                         vertex.
    :type face_normals: :class:`numpy.ndarray`

    :param normal_tol: Bucket size for the normal components.
    :type normal_tol: float

    :param dist_tol: Bucket size for the plane distance, in mesh units.
    :type dist_tol: float

    :returns: One surface per bucket.
    :rtype: list[:class:`~harness_designer.utils.mesh_surface.Surface`]
    """

    n_tris = len(vertices) // 3
    normals = face_normals[::3].astype(np.float64)      # one per triangle

    mag = np.linalg.norm(normals, axis=1, keepdims=True)
    mag = np.where(mag < 1e-10, 1.0, mag)
    normals /= mag

    # Canonicalize so n and -n hash identically
    for i in range(n_tris):
        for c in normals[i]:
            if abs(c) > 1e-6:
                if c < 0:
                    normals[i] *= -1
                break

    centroids = vertices.reshape(-1, 3, 3).astype(np.float64).mean(axis=1)
    dists = np.einsum('ij,ij->i', centroids, normals)

    qn = np.round(normals / normal_tol).astype(np.int64)
    qd = np.round(dists / dist_tol).astype(np.int64)

    groups: dict[tuple, list[int]] = defaultdict(list)
    for i in range(n_tris):
        groups[(tuple(qn[i]), int(qd[i]))].append(i)

    return [
        _mesh_surface.Surface(lst, normals[lst[0]].astype(np.float32), float(dists[lst[0]]))
        for lst in groups.values()
    ]


@_check_types.do
def split_into_components(surface: _mesh_surface.Surface, vertices: np.ndarray) -> list[_mesh_surface.Surface]:
    """
    Split a surface group into topologically connected triangle islands.

    Two triangles are neighbours if they share an edge (two matching vertex
    positions).

    :param surface: Coplanar surface group to split.
    :type surface: :class:`~harness_designer.utils.mesh_surface.Surface`

    :param vertices: Triangle soup positions the surface indexes into.
    :type vertices: :class:`numpy.ndarray`

    :returns: One surface per island, or ``[surface]`` itself if it is already a
              single island.
    :rtype: list[:class:`~harness_designer.utils.mesh_surface.Surface`]
    """

    verts = vertices.reshape(-1, 3)
    tri_list = list(surface.tri_indices)

    # Build edge → [triangle, ...] map
    edge_tris: dict[tuple, list[int]] = defaultdict(list)
    for ti in tri_list:
        pvs = [_pos_key(verts[3*ti + j]) for j in range(3)]
        for j in range(3):
            edge = (min(pvs[j], pvs[(j + 1) % 3]),
                    max(pvs[j], pvs[(j + 1) % 3]))

            edge_tris[edge].append(ti)

    # Triangle adjacency (shared edge)
    adj: dict[int, list[int]] = defaultdict(list)
    for tris in edge_tris.values():
        for i in range(len(tris)):
            for k in range(i + 1, len(tris)):
                adj[tris[i]].append(tris[k])
                adj[tris[k]].append(tris[i])

    # BFS flood-fill
    visited = set()
    components: list[list[int]] = []
    for start in tri_list:
        if start in visited:
            continue

        comp = []
        queue = [start]
        visited.add(start)
        while queue:
            ti = queue.pop()
            comp.append(ti)
            for nb in adj[ti]:
                if nb not in visited:
                    visited.add(nb)
                    queue.append(nb)

        components.append(comp)

    if len(components) == 1:
        return [surface]

    return [_mesh_surface.Surface(comp, surface.normal.copy(), surface.plane_dist)
            for comp in components]


# ── 2.  Boundary loop extraction ──────────────────────────────────────────────

@_check_types.do
def _pos_key(v: np.ndarray) -> tuple:
    """
    Turn a vertex position into a hashable key.

    The coordinates are rounded to four decimals so that vertices shared between
    triangles compare equal.

    :param v: Vertex position.
    :type v: :class:`numpy.ndarray`

    :returns: The rounded coordinates.
    :rtype: tuple
    """

    return tuple(np.round(v.astype(np.float64), 4))


@_check_types.do
def extract_boundary_loops(
    tri_indices: list[int],
    vertices: np.ndarray,   # (3N, 3) float32
) -> list[np.ndarray]:
    """
    Return the closed boundary loops of a set of triangles.

    A boundary edge is an edge that only one of the triangles uses, so the
    result holds the hole outlines as well as the outer perimeter.

    A loop counts only if it makes a complete perimeter connection, meaning its
    last vertex joins back to its first.  How many vertices that takes does not
    matter (a rectangular hole has just 4 corners); a chain that never closes is
    an open edge, not a hole.

    :param tri_indices: Indexes of the triangles to examine.
    :type tri_indices: list[int]

    :param vertices: ``(3N, 3)`` ``float32`` triangle soup positions.
    :type vertices: :class:`numpy.ndarray`

    :returns: One ``(M, 3)`` ``float32`` array of ordered points per loop.
    :rtype: list[:class:`numpy.ndarray`]
    """

    verts = vertices.reshape(-1, 3)

    edge_use: dict[tuple, int] = defaultdict(int)
    edge_fwd: dict[tuple, tuple[tuple, tuple]] = {}

    for ti in tri_indices:
        for j in range(3):
            a, b = 3 * ti + j, 3 * ti + (j + 1) % 3
            pa, pb = _pos_key(verts[a]), _pos_key(verts[b])
            key = (min(pa, pb), max(pa, pb))
            edge_use[key] += 1
            edge_fwd[key] = (pa, pb)

    # boundary = edges belonging to exactly one triangle
    adj: dict[tuple, list[tuple]] = defaultdict(list)
    for key, cnt in edge_use.items():
        if cnt == 1:
            pa, pb = edge_fwd[key]
            adj[pa].append(pb)

    visited = set()
    loops: list[np.ndarray] = []

    for start in list(adj):
        if start in visited:
            continue

        loop = [start]
        visited.add(start)
        cur = start
        while True:
            nxts = [n for n in adj.get(cur, []) if n not in visited]
            if not nxts:
                break

            nxt = nxts[0]
            visited.add(nxt)
            loop.append(nxt)
            cur = nxt

        # Closed = the last vertex has an edge back to the first. (Two
        # vertices joined only to each other can't enclose anything.)
        if len(loop) >= 3 and start in adj.get(cur, []):
            loops.append(np.array(loop, dtype=np.float32))

    return loops


# ── 3.  Hole classification ───────────────────────────────────────────────────

@_check_types.do
def plane_frame(n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """
    Build two unit axes that span the plane with a given normal.

    :param n: Plane normal.  It does not need to be unit length.  A ``float64``
              array passed in is normalized in place.
    :type n: :class:`numpy.ndarray`

    :returns: ``(u, v)``, two perpendicular unit vectors lying in the plane.
    :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
    """

    n = np.asarray(n, np.float64)
    n /= np.linalg.norm(n) + 1e-12

    if abs(n[0]) < 0.9:
        ref = np.array([1., 0., 0.])
    else:
        ref = np.array([0., 1., 0.])

    u = np.cross(n, ref)
    u /= np.linalg.norm(u) + 1e-12

    return u, np.cross(n, u)


@_check_types.do
def classify_loop(
    pts: np.ndarray,   # (M, 3)
    normal: np.ndarray,
) -> tuple[str, dict[str, Any]]:
    """
    Classify a planar outline as a circle or a rectangle by comparing areas.

    #. Project the unique vertices onto the plane. #. Compute the actual shape
    area with the shoelace formula on the points sorted by angle. #. Compute the
    oriented bounding rectangle from a PCA of the points. #. Compute the area of
    the circle that is centred on the point cloud centroid and encloses all
    points. #. Whichever of the two areas (rectangle or circle) is closer to the
    actual shape area wins.

    :param pts: ``(M, 3)`` array of outline points.
    :type pts: :class:`numpy.ndarray`

    :param normal: Normal of the plane the points lie in.
    :type normal: :class:`numpy.ndarray`

    :returns: ``(kind, params)`` where ``kind`` is ``'circle'`` or ``'rect'``.
              ``params`` holds ``normal``, ``u``, ``v``, ``center``, ``radius``,
              ``half_w`` and ``half_h``.  All of them are filled in for either
              kind so that the caller can override the kind without recomputing.
    :rtype: tuple[str, dict[str, typing.Any]]
    """

    c = pts.mean(axis=0).astype(np.float64)
    n = np.asarray(normal, np.float64)
    n /= np.linalg.norm(n) + 1e-12
    u, v = plane_frame(n)

    rel = pts.astype(np.float64) - c
    pts2d = np.column_stack([rel @ u, rel @ v])
    unique2d = np.unique(np.round(pts2d, 4), axis=0)

    # ── OBB via PCA ──────────────────────────────────────────────────────────
    cov = np.cov(unique2d.T) if len(unique2d) > 2 else np.eye(2)
    if cov.ndim < 2:
        ax1 = np.array([1.0, 0.0])
        ax2 = np.array([0.0, 1.0])
    else:
        _, ev = np.linalg.eigh(cov)
        ax1 = ev[:, 1]
        ax2 = ev[:, 0]

    p1, p2 = unique2d @ ax1, unique2d @ ax2
    half_w = (p1.max() - p1.min()) / 2
    half_h = (p2.max() - p2.min()) / 2
    off2d = np.array([(p1.max() + p1.min()) / 2, (p2.max() + p2.min()) / 2])

    # 3-D OBB centre and axes (used in both return branches)
    obb_c3d = (c + off2d[0] *
               (ax1[0] * u + ax1[1] * v) + off2d[1] *
               (ax2[0] * u + ax2[1] * v))

    u3 = (ax1[0] * u + ax1[1] * v).astype(np.float32)
    v3 = (ax2[0] * u + ax2[1] * v).astype(np.float32)

    # ── Actual shape area: shoelace on angle-sorted unique points ─────────────
    centroid2d = unique2d.mean(axis=0)
    angles = np.arctan2(unique2d[:, 1] - centroid2d[1],
                        unique2d[:, 0] - centroid2d[0])

    ring = unique2d[np.argsort(angles)]
    x = ring[:, 0]
    y = ring[:, 1]

    shape_area = abs(float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))) * 0.5

    # ── Bounding-rectangle area ───────────────────────────────────────────────
    rect_area = 4.0 * half_w * half_h

    # ── Circumscribed-circle area (centred on point-cloud centroid) ───────────
    r_circum = float(np.linalg.norm(unique2d - centroid2d, axis=1).max())
    circle_area = math.pi * r_circum ** 2

    # ── Decision: whichever enclosing area is closer to the actual shape wins ───
    # Both rect_area and circle_area can be larger OR smaller than shape_area
    # (e.g. a chamfered rect has shape_area < rect_area), so we use abs() on both
    # sides and pick the smaller difference.
    auto_kind = ('circle'
                 if abs(circle_area - shape_area) < abs(rect_area - shape_area)
                 else 'rect')

    # Always return ALL params so the caller can override kind without recomputing.
    return auto_kind, dict(normal=n.astype(np.float32), u=u3, v=v3,
                           center=obb_c3d.astype(np.float32), radius=r_circum,
                           half_w=float(half_w), half_h=float(half_h))


# ── 4.  Hole alignment ────────────────────────────────────────────────────────

@_check_types.do
def align_holes(
    pin_holes: list[dict],
    wire_holes: list[dict],
    normal: np.ndarray,
    pos_tol: float = 2.0,
) -> list[tuple[dict, dict]]:
    """
    Greedily match pin side holes to the nearest wire side holes.

    The hole centres are compared after projecting them onto the shared plane.
    Each wire hole is used at most once.

    :param pin_holes: Holes on the pin side, dicts with ``params['center']``.
    :type pin_holes: list[dict]

    :param wire_holes: Holes on the wire side, in the same form.
    :type wire_holes: list[dict]

    :param normal: Normal of the plane to project onto.
    :type normal: :class:`numpy.ndarray`

    :param pos_tol: Centre distance a match has to be below, in mesh units.
    :type pos_tol: float

    :returns: ``(pin_hole, wire_hole)`` pairs.  Unmatched holes are left out.
    :rtype: list[tuple[dict, dict]]
    """

    u, v = plane_frame(np.asarray(normal, np.float64))

    @_check_types.do
    def proj(c: list[float] | np.ndarray) -> np.ndarray:
        """
        Project a 3D point onto the plane axes.

        :param c: Point to project.
        :type c: list[float] | :class:`numpy.ndarray`

        :returns: The 2D position of the point.
        :rtype: :class:`numpy.ndarray`
        """

        pt = np.asarray(c, np.float64)
        return np.array([float(pt @ u), float(pt @ v)])

    used, matched = set(), []
    for ph in pin_holes:
        pc = proj(ph['params']['center'])

        bd = pos_tol
        bi = -1

        for wi, wh in enumerate(wire_holes):
            if wi in used:
                continue

            d = float(np.linalg.norm(pc - proj(wh['params']['center'])))
            if d < bd:
                bd = d
                bi = wi

        if bi >= 0:
            matched.append((ph, wire_holes[bi]))
            used.add(bi)

    return matched


# ── 5.  Geometry generation ───────────────────────────────────────────────────

@_check_types.do
def _project_to_plane(c: np.ndarray, n: np.ndarray, d: float) -> np.ndarray:
    """
    Project a point onto the plane given by a normal and a distance.

    :param c: Point to project.
    :type c: :class:`numpy.ndarray`

    :param n: Unit normal of the plane.
    :type n: :class:`numpy.ndarray`

    :param d: Signed distance of the plane from the origin along ``n``.
    :type d: float

    :returns: The projected point.
    :rtype: :class:`numpy.ndarray`
    """

    return c - (float(c @ n) - d) * n


@_check_types.do
def _cylinder_mesh(c: np.ndarray, r: float, u: np.ndarray,
                   v: np.ndarray, n: np.ndarray, d0: float,
                   d1: float, seg: int = 32) -> tuple[np.ndarray, np.ndarray]:
    """
    Build the side wall of a cylinder between two planes.

    The ends are left open.

    :param c: A point on the cylinder axis.
    :type c: :class:`numpy.ndarray`

    :param r: Radius.
    :type r: float

    :param u: First unit axis across the cylinder.
    :type u: :class:`numpy.ndarray`

    :param v: Second unit axis across the cylinder.
    :type v: :class:`numpy.ndarray`

    :param n: Unit axis of the cylinder.
    :type n: :class:`numpy.ndarray`

    :param d0: Plane distance of the first end.
    :type d0: float

    :param d1: Plane distance of the second end.
    :type d1: float

    :param seg: Number of segments around the circle.
    :type seg: int

    :returns: ``(vertices, normals)``, ``float32`` triangle soup arrays.
    :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
    """

    ang = np.linspace(0, 2 * math.pi, seg, endpoint=False)

    # (S,3) outward unit
    ring = np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * v
    c0 = _project_to_plane(c, n, d0)
    c1 = _project_to_plane(c, n, d1)

    # (S,3)
    r0 = c0 + r * ring
    r1 = c1 + r * ring

    verts, norms = [], []
    for i in range(seg):
        j = (i + 1) % seg

        for tri, ns in (
            ([r0[i], r1[i], r1[j]], [ring[i], ring[i], ring[j]]),
            ([r0[i], r1[j], r0[j]], [ring[i], ring[j], ring[j]]),
        ):
            verts.extend(tri)
            norms.extend(ns)

    return np.array(verts, np.float32), np.array(norms, np.float32)


@_check_types.do
def _box_mesh(c: np.ndarray, hw: float, hh: float, u: np.ndarray, v: np.ndarray,
              n: np.ndarray, d0: float, d1: float) -> tuple[np.ndarray, np.ndarray]:
    """
    Build the four side walls of a box between two planes.

    The ends are left open.

    :param c: A point on the centre line of the box.
    :type c: :class:`numpy.ndarray`

    :param hw: Half of the width, along ``u``.
    :type hw: float

    :param hh: Half of the height, along ``v``.
    :type hh: float

    :param u: Width axis, a unit vector.
    :type u: :class:`numpy.ndarray`

    :param v: Height axis, a unit vector.
    :type v: :class:`numpy.ndarray`

    :param n: Unit axis the box is extruded along.
    :type n: :class:`numpy.ndarray`

    :param d0: Plane distance of the first end.
    :type d0: float

    :param d1: Plane distance of the second end.
    :type d1: float

    :returns: ``(vertices, normals)``, ``float32`` triangle soup arrays.
    :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
    """

    offs = np.array([-hw * u - hh * v,
                     hw * u - hh * v,
                     hw * u + hh * v,
                     -hw * u + hh * v])

    c0 = _project_to_plane(c, n, d0)
    c1 = _project_to_plane(c, n, d1)

    s = c0 + offs
    e = c1 + offs      # (4,3) each

    sn = [-v, u, v, -u]

    verts, norms = [], []
    for i in range(4):
        j = (i + 1) % 4
        for tri in ([s[i], e[i], e[j]], [s[i], e[j], s[j]]):
            verts.extend(tri)
            norms.extend([sn[i], sn[i], sn[i]])

    return np.array(verts, np.float32), np.array(norms, np.float32)


@_check_types.do
def generate_hole_geometry(
    kind: str,
    params: dict,
    d_pin: float,
    d_wire: float,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Build a cylinder or box spanning from the pin plane to the wire plane.

    :param kind: ``'circle'`` builds a cylinder, anything else a box.
    :type kind: str

    :param params: Shape parameters as returned by :func:`classify_loop`.
    :type params: dict

    :param d_pin: Plane distance of the pin end.
    :type d_pin: float

    :param d_wire: Plane distance of the wire end.
    :type d_wire: float

    :returns: ``(vertices, normals)``, ``float32`` triangle soup arrays.
    :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
    """

    n = params['normal'].astype(np.float64)
    n /= np.linalg.norm(n) + 1e-12

    c = params['center'].astype(np.float64)
    u = params['u'].astype(np.float64)
    v = params['v'].astype(np.float64)

    if kind == 'circle':
        return _cylinder_mesh(c, params['radius'], u, v, n, d_pin, d_wire)

    return _box_mesh(
        c, params['half_w'], params['half_h'], u, v, n, d_pin, d_wire)


# ── 6.  Inner-hole filtering ─────────────────────────────────────────────────

@_check_types.do
def _loop_area_2d(loop: np.ndarray, u: np.ndarray, v: np.ndarray) -> float:
    """
    Return the area enclosed by a loop, using the shoelace formula.

    :param loop: ``(M, 3)`` array of ordered loop points.
    :type loop: :class:`numpy.ndarray`

    :param u: First unit axis of the loop's plane.
    :type u: :class:`numpy.ndarray`

    :param v: Second unit axis of the loop's plane.
    :type v: :class:`numpy.ndarray`

    :returns: Absolute area, in mesh units squared.
    :rtype: float
    """

    pts = loop.astype(np.float64)
    x = pts @ u
    y = pts @ v

    return abs(0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)))


@_check_types.do
def inner_loops_only(
    loops: list[np.ndarray],
    normal: np.ndarray
) -> list[np.ndarray]:
    """
    Discard the outer perimeter(s) of a flat face and keep the hole loops.

    The outer perimeter is taken to be the loop with the largest 2D area.  Only
    loops with less than half of that area are kept, which also drops a second
    large outer boundary segment while keeping the distinctly smaller cavities.

    :param loops: All boundary loops of the face.
    :type loops: list[:class:`numpy.ndarray`]

    :param normal: Normal of the face.
    :type normal: :class:`numpy.ndarray`

    :returns: The loops that are holes.
    :rtype: list[:class:`numpy.ndarray`]
    """

    if not loops:
        return []

    u, v = plane_frame(np.asarray(normal, np.float64))
    areas = [_loop_area_2d(i, u, v) for i in loops]
    max_area = max(areas)

    # Keep loops that are clearly smaller than the outer boundary
    return [i for i, a in zip(loops, areas) if a < max_area * 0.5]


@_check_types.do
def surface_holes(
    surface: _mesh_surface.Surface,
    vertices: np.ndarray,   # (3N, 3)
) -> list[dict]:
    """
    Return the holes cut through a single connected surface.

    ``surface`` is one connected island of coplanar triangles (what
    ``MeshSurfacePicker`` builds), so exactly one of its boundary loops is the
    outer perimeter, the one enclosing the largest area, and every other loop is
    a hole in it.  Unlike :func:`inner_loops_only` this needs no size ratio
    guess, since there is never a second outer perimeter here.

    :param surface: Connected surface to search.
    :type surface: :class:`~harness_designer.utils.mesh_surface.Surface`

    :param vertices: ``(3N, 3)`` triangle soup positions.
    :type vertices: :class:`numpy.ndarray`

    :returns: One ``{'kind': 'circle' | 'rect', 'params': {...}}`` dict per
              hole, the same shape as a manually drawn cavity, so they feed the
              same analysis path.
    :rtype: list[dict]
    """

    loops = extract_boundary_loops(surface.tri_indices, vertices)
    if len(loops) < 2:
        return []

    u, v = plane_frame(np.asarray(surface.normal, np.float64))
    areas = [_loop_area_2d(loop, u, v) for loop in loops]
    outer = areas.index(max(areas))

    holes: list[dict] = []
    for i, loop in enumerate(loops):
        if i == outer:
            continue

        kind, params = classify_loop(loop, surface.normal)
        holes.append(dict(kind=kind, params=params))

    return holes


# ── 7.  Size-consensus filtering ─────────────────────────────────────────────

@_check_types.do
def filter_by_size_consensus(
    holes: list[dict],
    size_tol: float = 0.5,
) -> list[dict]:
    """
    Keep only the holes whose size matches at least one other hole.

    This enforces the requirement that valid cavities appear in groups of two or
    more.  Circles match on their radius.  Rectangles match on their shorter and
    longer half sides, so that a portrait and a landscape rectangle of the same
    size still match.

    :param holes: Dicts with the keys ``'type'`` (``'circle'`` or ``'rect'``)
                  and ``'params'``.
    :type holes: list[dict]

    :param size_tol: Size difference a match has to be below, in mesh units.
    :type size_tol: float

    :returns: The holes that have a partner of the same size.
    :rtype: list[dict]
    """

    if len(holes) < 2:
        return []

    @_check_types.do
    def _matches(a: dict, b: dict) -> bool:
        """
        Test whether two holes have the same type and size.

        :param a: First hole.
        :type a: dict

        :param b: Second hole.
        :type b: dict

        :returns: ``True`` if the sizes agree within ``size_tol``.
        :rtype: bool
        """

        if a['type'] != b['type']:
            return False

        if a['type'] == 'circle':
            return abs(a['params']['radius'] - b['params']['radius']) < size_tol

        # rect — compare (shorter, longer) half-side pairs
        wa = a['params']['half_w']
        ha = a['params']['half_h']

        wb = b['params']['half_w']
        hb = b['params']['half_h']

        sa = min(wa, ha)
        la = max(wa, ha)

        sb = min(wb, hb)
        lb = max(wb, hb)

        return abs(sa - sb) < size_tol and abs(la - lb) < size_tol

    return [h for i, h in enumerate(holes)
            if any(_matches(h, holes[j])
                   for j in range(len(holes)) if j != i)]


@_check_types.do
def _coplanar(s: _mesh_surface.Surface, ref: _mesh_surface.Surface, normal_tol: float, dist_tol: float) -> bool:
    """
    Test whether a surface lies on the same plane as a reference surface.

    :param s: Surface to test.
    :type s: :class:`~harness_designer.utils.mesh_surface.Surface`

    :param ref: Reference surface.
    :type ref: :class:`~harness_designer.utils.mesh_surface.Surface`

    :param normal_tol: Allowed shortfall of the normals' dot product from one.
    :type normal_tol: float

    :param dist_tol: Allowed difference of the plane distances.
    :type dist_tol: float

    :returns: ``True`` if both normal and distance are within tolerance.
    :rtype: bool
    """

    return (float(np.dot(s.normal, ref.normal)) > 1.0 - normal_tol and
            abs(s.plane_dist - ref.plane_dist) < dist_tol)


# ── 8.  Coplanar-surface lookup ──────────────────────────────────────────────

@_check_types.do
def find_coplanar_surfaces(
    reference: _mesh_surface.Surface,
    all_surfaces: list[_mesh_surface.Surface],
    normal_tol: float = 0.02,
    dist_tol: float = 0.5,
) -> list[_mesh_surface.Surface]:
    """
    Return every surface that lies on the same plane as a reference surface.

    The reference surface itself is included.

    :param reference: Surface that defines the plane.
    :type reference: :class:`~harness_designer.utils.mesh_surface.Surface`

    :param all_surfaces: Surfaces to search.
    :type all_surfaces: list[:class:`~harness_designer.utils.mesh_surface.Surface`]

    :param normal_tol: Allowed shortfall of the normals' dot product from one.
    :type normal_tol: float

    :param dist_tol: Allowed difference of the plane distances.
    :type dist_tol: float

    :returns: The coplanar surfaces.
    :rtype: list[:class:`~harness_designer.utils.mesh_surface.Surface`]
    """

    return [s for s in all_surfaces
            if _coplanar(s, reference, normal_tol, dist_tol)]


# ── 9.  Direct terminal-plane approach ───────────────────────────────────────

@_check_types.do
def get_surface_shape(
    surface: _mesh_surface.Surface,
    vertices: np.ndarray,   # (3N, 3) float32
) -> tuple[str, dict]:
    """
    Classify the 2D footprint of a surface as a circle or a rectangle.

    All vertex positions of the surface are passed through
    :func:`classify_loop`, the same logic that is used for boundary loops.

    :param surface: Surface to classify.
    :type surface: :class:`~harness_designer.utils.mesh_surface.Surface`

    :param vertices: ``(3N, 3)`` ``float32`` triangle soup positions.
    :type vertices: :class:`numpy.ndarray`

    :returns: ``(kind, params)`` as returned by :func:`classify_loop`.
    :rtype: tuple[str, dict]
    """

    verts = vertices.reshape(-1, 3)
    idxs = [3 * ti + j for ti in surface.tri_indices for j in range(3)]
    pts = verts[idxs].astype(np.float32)

    return classify_loop(pts, surface.normal)


@_check_types.do
def surface_centroid(surface: _mesh_surface.Surface, vertices: np.ndarray) -> np.ndarray:
    """
    Return the average vertex position of a surface.

    :param surface: Surface to measure.
    :type surface: :class:`~harness_designer.utils.mesh_surface.Surface`

    :param vertices: ``(3N, 3)`` triangle soup positions.
    :type vertices: :class:`numpy.ndarray`

    :returns: ``float64`` position of the centroid.
    :rtype: :class:`numpy.ndarray`
    """

    verts = vertices.reshape(-1, 3)
    idxs = [3 * ti + j for ti in surface.tri_indices for j in range(3)]

    return verts[idxs].astype(np.float64).mean(axis=0)


@_check_types.do
def surface_area(surface: _mesh_surface.Surface, vertices: np.ndarray) -> float:
    """
    Return the total triangle area of a surface.

    :param surface: Surface to measure.
    :type surface: :class:`~harness_designer.utils.mesh_surface.Surface`

    :param vertices: ``(3N, 3)`` triangle soup positions.
    :type vertices: :class:`numpy.ndarray`

    :returns: Area in mesh units squared.
    :rtype: float
    """

    verts = vertices.reshape(-1, 3)
    tri_idx = np.asarray(surface.tri_indices, dtype=np.int64)
    a = verts[3 * tri_idx].astype(np.float64)
    b = verts[3 * tri_idx + 1].astype(np.float64)
    c = verts[3 * tri_idx + 2].astype(np.float64)

    return float(0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1).sum())


@_check_types.do
def surface_contains_points(
    surface: _mesh_surface.Surface, points: np.ndarray, vertices: np.ndarray,
) -> bool:
    """
    Test whether every point falls inside the triangles of a surface.

    The points must already lie on (or be projected onto) the surface's own
    plane.  Each one has to be inside at least one actual triangle, not just the
    infinite plane.  Used to test whether a cavity's shape genuinely fits within
    a candidate mating surface, rather than merely being nearby.

    :param surface: Surface to test against.
    :type surface: :class:`~harness_designer.utils.mesh_surface.Surface`

    :param points: ``(N, 3)`` array of points.
    :type points: :class:`numpy.ndarray`

    :param vertices: ``(3N, 3)`` triangle soup positions.
    :type vertices: :class:`numpy.ndarray`

    :returns: ``True`` if all of the points are covered.
    :rtype: bool
    """

    from ....utils.mesh_surface_picker import _points_in_triangles

    verts = vertices.reshape(-1, 3)
    tri_idx = np.asarray(surface.tri_indices, dtype=np.int64)
    a = verts[3 * tri_idx].astype(np.float64)
    b = verts[3 * tri_idx + 1].astype(np.float64)
    c = verts[3 * tri_idx + 2].astype(np.float64)

    for p in points:
        p_b = np.broadcast_to(p, a.shape)
        if not _points_in_triangles(p_b, a, b, c).any():
            return False

    return True


@_check_types.do
def generate_terminal_geometry(
    terminal: _mesh_surface.Surface,
    wire: _mesh_surface.Surface,
    vertices: np.ndarray,
    kind_override: str | None = None,
    length_factor: float = 1.0,
) -> tuple[str, dict, np.ndarray, np.ndarray]:
    """
    Build the mesh of one terminal cavity from a terminal and a wire surface.

    The box or cylinder spans from the terminal recess plane toward the wire
    side plane.  The extrusion axis is the terminal surface's own normal.  The
    wire side distance is the wire centroid projected onto that axis, so this
    works regardless of whether the two normals are parallel or antiparallel.

    :param terminal: Terminal recess surface.
    :type terminal: :class:`~harness_designer.utils.mesh_surface.Surface`

    :param wire: Wire side surface.
    :type wire: :class:`~harness_designer.utils.mesh_surface.Surface`

    :param vertices: ``(3N, 3)`` triangle soup positions.
    :type vertices: :class:`numpy.ndarray`

    :param kind_override: ``'circle'`` or ``'rect'`` forces the shape, anything
                          else keeps the detected one.
    :type kind_override: str | None

    :param length_factor: Fraction of the full depth to extrude, clipped to 0.01
                          - 1.0.  The terminal floor is the fixed anchor and the
                          wire end moves toward it.
    :type length_factor: float

    :returns: ``(kind, params, vertices, normals)``.
    :rtype: tuple[str, dict, :class:`numpy.ndarray`, :class:`numpy.ndarray`]
    """

    auto_kind, params = get_surface_shape(terminal, vertices)
    kind = kind_override if kind_override in ('circle', 'rect') else auto_kind

    n = terminal.normal.astype(np.float64)
    n /= np.linalg.norm(n) + 1e-12

    d_start = terminal.plane_dist
    d_full = float(surface_centroid(wire, vertices) @ n)

    d_end = (d_start + (d_full - d_start) *
             float(np.clip(length_factor, 0.01, 1.0)))

    v, nm = generate_hole_geometry(kind, params, d_start, d_end)

    return kind, params, v, nm


# ── 9.  Full pipeline ─────────────────────────────────────────────────────────

@_check_types.do
def run_analysis(
    vertices: np.ndarray,
    face_normals: np.ndarray,  # NOQA
    pin_surface: _mesh_surface.Surface,
    wire_surface: _mesh_surface.Surface,
    all_surfaces: list[_mesh_surface.Surface],
    normal_tol: float = 0.02,
    dist_tol: float = 0.5,
    pos_tol: float = 2.0,
    size_tol: float = 0.5,
) -> list[tuple[str, dict, np.ndarray, np.ndarray]]:
    """
    Detect the cavities between a pin side and a wire side plane.

    #. Collect all triangles coplanar with ``pin_surface`` and with
       ``wire_surface``.
    #. Extract the boundary loops of each plane.
    #. Strip the outer perimeter and keep only the inner cavity loops.
    #. Classify each loop as circle or rectangle.
    #. Drop any hole whose size does not match at least one other.
    #. Match aligned hole pairs by their projected 2D centres.
    #. Generate mesh geometry for every matched pair.

    :param vertices: ``(3N, 3)`` triangle soup positions.
    :type vertices: :class:`numpy.ndarray`

    :param face_normals: Per vertex face normals.  Not used.
    :type face_normals: :class:`numpy.ndarray`

    :param pin_surface: A surface on the pin side plane.
    :type pin_surface: :class:`~harness_designer.utils.mesh_surface.Surface`

    :param wire_surface: A surface on the wire side plane.
    :type wire_surface: :class:`~harness_designer.utils.mesh_surface.Surface`

    :param all_surfaces: Every surface of the mesh.
    :type all_surfaces: list[:class:`~harness_designer.utils.mesh_surface.Surface`]

    :param normal_tol: Normal tolerance of the coplanar test.
    :type normal_tol: float

    :param dist_tol: Plane distance tolerance of the coplanar test.
    :type dist_tol: float

    :param pos_tol: Centre distance tolerance for matching hole pairs.
    :type pos_tol: float

    :param size_tol: Size tolerance of the group of two requirement.
    :type size_tol: float

    :returns: One ``(kind, params, vertices, normals)`` tuple per cavity.
    :rtype: list[tuple[str, dict, :class:`numpy.ndarray`, :class:`numpy.ndarray`]]
    """

    pin_tris = [ti for s in all_surfaces
                if _coplanar(s, pin_surface, normal_tol, dist_tol)
                for ti in s.tri_indices]

    wire_tris = [ti for s in all_surfaces
                 if _coplanar(s, wire_surface, normal_tol, dist_tol)
                 for ti in s.tri_indices]

    pin_loops = inner_loops_only(
        extract_boundary_loops(pin_tris,  vertices), pin_surface.normal)

    wire_loops = inner_loops_only(
        extract_boundary_loops(wire_tris, vertices), wire_surface.normal)

    pin_holes = [{'type': t, 'params': p}
                 for t, p in (classify_loop(i, pin_surface.normal)
                              for i in pin_loops)]

    wire_holes = [{'type': t, 'params': p}
                  for t, p in (classify_loop(i, wire_surface.normal)
                               for i in wire_loops)]

    # Require each surviving hole to have at least one size-matching partner
    pin_holes = filter_by_size_consensus(pin_holes, size_tol)
    wire_holes = filter_by_size_consensus(wire_holes, size_tol)

    matched = align_holes(pin_holes, wire_holes, pin_surface.normal, pos_tol)

    results = []
    for ph, _wh in matched:
        v, n = generate_hole_geometry(
            ph['type'], ph['params'],
            pin_surface.plane_dist, wire_surface.plane_dist)

        results.append((ph['type'], ph['params'], v, n))

    return results
