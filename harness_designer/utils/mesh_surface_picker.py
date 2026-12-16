# © 2025-2026 Kevin G. Schlosser

"""
Unified mesh surface picker for any 3D object.

Design
------
Keeps raw VBO vertices in model-local space and NEVER maintains a
world-space copy of the mesh.  When an object is placed at an arbitrary
position/rotation/scale in the scene the picking ray is transformed into
local space instead, using the inverse of the object's current TRS
(translate-rotate-scale) transform.

Transform order (matching Base3D._compute_aabb / _compute_obb):

    world = (local * scale) @ rotation_matrix + position

Inverse (world → local):

    local = ((world - position) @ rotation_matrix.T) / scale

Because the rotation matrix is orthogonal, R^{-1} = R^T.

Surfaces (coplanar groups) are computed once from local vertices and only
rebuilt when the VBO changes (model loaded / replaced).  Position, angle
and scale changes do NOT require a surface rebuild – they only update the
three cached numpy arrays used by the ray transform.

Usage
-----
Instantiate MeshSurfacePicker with the obj3d (must expose .position,
.angle, .scale, ._vbo) and the raw QOpenGLWidget that drives the scene.

    picker = MeshSurfacePicker(obj3d, gl_widget)
    surf_idx, world_hit = picker.pick_surface_at(mouse_x, mouse_y)

Call picker.cleanup() when the object is deleted.
"""

from typing import Iterable as _Iterable, TYPE_CHECKING

from collections import defaultdict
import numpy as np

from . import mesh_surface as _mesh_surface
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..gl.canvas_3d import Canvas3D as _Canvas3D
    from ..gl.canvas_3d import camera as _camera
    from ..objects.objects_3d import base_3d as _base_3d
    from ..geometry import angle as _angle
    from ..geometry import point as _point


@_check_types.do
def _points_in_triangles(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """
    Test one point against many triangles at once.

    A barycentric test evaluated for every triangle in a single numpy pass, with a
    small tolerance on the edges.  Degenerate triangles never contain the point.

    :param p: ``(T, 3)`` array repeating the point to test, one row per
              triangle.
    :type p: :class:`numpy.ndarray`

    :param a: ``(T, 3)`` array of first triangle corners.
    :type a: :class:`numpy.ndarray`

    :param b: ``(T, 3)`` array of second triangle corners.
    :type b: :class:`numpy.ndarray`

    :param c: ``(T, 3)`` array of third triangle corners.
    :type c: :class:`numpy.ndarray`

    :returns: ``(T,)`` boolean mask, True where the triangle holds the point.
    :rtype: :class:`numpy.ndarray`
    """

    v0 = c - a
    v1 = b - a
    v2 = p - a

    d00 = np.einsum('ij,ij->i', v0, v0)
    d01 = np.einsum('ij,ij->i', v0, v1)
    d02 = np.einsum('ij,ij->i', v0, v2)
    d11 = np.einsum('ij,ij->i', v1, v1)
    d12 = np.einsum('ij,ij->i', v1, v2)

    denom = d00 * d11 - d01 * d01
    valid = np.abs(denom) >= 1e-12

    inv = np.zeros_like(denom)
    inv[valid] = 1.0 / denom[valid]

    u = (d11 * d02 - d01 * d12) * inv
    v = (d00 * d12 - d01 * d02) * inv

    return valid & (u >= -1e-4) & (v >= -1e-4) & ((u + v) <= 1.0 + 1e-4)


# ---------------------------------------------------------------------------
# Main picker
# ---------------------------------------------------------------------------

class MeshSurfacePicker:
    """
    Mesh surface picker that works entirely in model-local space.

    The mesh is never copied into world space.  A picking ray is transformed into
    the model's own space with the inverse of the object's position, rotation and
    scale, which the picker keeps cached and refreshes from change callbacks.

    Coplanar surfaces are computed from the local vertices and only rebuilt when
    the mesh itself changes.

    Only one picker in the whole scene has a highlighted surface at a time.

    Public attributes:

    * ``vertices``: ``(N, 3)`` ``float64`` model-local vertices, replaced as a
                    whole by :meth:`update_vbo`.
    * ``normals``: ``(N, 3)`` ``float64`` face normal of each vertex.
    * ``selected_surf_idx``: Index of the highlighted surface, or None.
    * ``overlay_color``: RGBA (0-255) of the highlight.
    """

    # Only one picker may have an active highlight at a time across all
    # objects in the scene.  Selecting a surface on one object auto-clears
    # any highlight from every other picker.
    _active: "MeshSurfacePicker" = None

    @property
    @_check_types.do
    def camera(self) -> "_camera.Camera":
        """
        The camera of the scene being picked.

        :returns: The camera.
        :rtype: :class:`~harness_designer.gl.canvas_3d.camera.Camera`
        """

        return self._camera

    @property
    @_check_types.do
    def rot_mat(self) -> np.ndarray:
        """
        Row-vector rotation matrix taking local points to world space.

        :returns: ``(3, 3)`` matrix.
        :rtype: :class:`numpy.ndarray`
        """

        return self._rot_mat

    @property
    @_check_types.do
    def inv_rot(self) -> np.ndarray:
        """
        Row-vector rotation matrix taking world points to local space.

        :returns: ``(3, 3)`` matrix.
        :rtype: :class:`numpy.ndarray`
        """

        return self._inv_rot

    @property
    @_check_types.do
    def scale_arr(self) -> np.ndarray:
        """
        The object's current scale.

        :returns: ``(3,)`` array.
        :rtype: :class:`numpy.ndarray`
        """

        return self._scale_arr

    @property
    @_check_types.do
    def pos_arr(self) -> np.ndarray:
        """
        The object's current position.

        :returns: ``(3,)`` array.
        :rtype: :class:`numpy.ndarray`
        """

        return self._pos_arr

    @_check_types.do
    def __init__(self, obj3d: "_base_3d.Base3D", canvas3d: "_Canvas3D"):
        """
        Build a picker for one object's current mesh.

        Binds to the object's position, angle and scale, copies its vertices and
        normals, and computes the surfaces.

        :param obj3d: Object to pick on.  Must provide ``position``, ``angle``,
                      ``scale`` and ``_vbo``.
        :type obj3d: :class:`~harness_designer.objects.objects_3d.base_3d.Base3D`

        :param canvas3d: Canvas wrapper of the scene.  Its inner ``_canvas`` widget
                         supplies the camera.
        :type canvas3d: :class:`~harness_designer.gl.canvas_3d.Canvas3D`
        """

        self._obj3d = obj3d
        self._gl_widget = canvas3d._canvas  # NOQA
        self._camera = self._gl_widget.camera

        self.selected_surf_idx: int | None = None
        self.overlay_color = (100, 180, 255, 110)

        # Live references to the object's transform attributes.
        self._position = obj3d.position
        self._angle = obj3d.angle
        self._scale = obj3d.scale

        # Cached numpy representations (rebuilt on each transform change).
        self._rot_mat: np.ndarray = np.eye(3, dtype=np.float64)
        self._inv_rot: np.ndarray = np.eye(3, dtype=np.float64)
        self._scale_arr: np.ndarray = np.ones(3, dtype=np.float64)
        self._pos_arr: np.ndarray = np.zeros(3, dtype=np.float64)
        self._refresh_transform_cache()

        # Bind change notifications.
        self._position.bind(self._on_position)
        self._angle.bind(self._on_angle)
        self._scale.bind(self._on_scale)

        # Model-local vertices and normals – never transformed in place.
        vbo = obj3d._vbo  # NOQA

        self.vertices = vbo.vertices.reshape(-1, 3).copy().astype(np.float64)

        self.normals = vbo.face_normals.reshape(-1, 3).copy().astype(np.float64)

        self._verticesf32 = self.vertices.astype(np.float32)
        self._normalsf32 = self.normals.astype(np.float32)

        self._surfaces: list[_mesh_surface.Surface] = []
        self._build_surfaces()

    @_check_types.do
    def _refresh_transform_cache(self) -> None:
        """
        Snapshot angle, position and scale into plain numpy arrays.

        Used at start up and when the mesh is replaced, so that picking never pays
        the overhead of :class:`~harness_designer.geometry.angle.Angle` and
        :class:`~harness_designer.geometry.point.Point`.

        ``Angle.as_matrix_numpy`` is a column-vector matrix ``R`` while numpy ``@``
        here uses row vectors, so the forward transform stores ``R.T`` and the inverse
        stores ``R``.
        """

        rot = self._angle.as_matrix_numpy.astype(np.float64)
        # as_matrix_numpy is the column-vector matrix R where R@v rotates v.
        # numpy @ uses row-vector convention, so the forward transform is
        # world = (local*S) @ R.T + P, and the inverse is @ R (not R.T).
        self._rot_mat = rot.T
        self._inv_rot = rot
        self._scale_arr = self._scale.as_numpy.astype(np.float64)
        self._pos_arr = self._position.as_numpy.astype(np.float64)

    @_check_types.do
    def _on_position(self, position: "_point.Point") -> None:
        """
        Update the cached position after the object has moved.

        :param position: The new position.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        self._pos_arr = position.as_numpy.astype(np.float64)

    @_check_types.do
    def _on_angle(self, angle: "_angle.Angle") -> None:
        """
        Update the cached rotation matrices after the object has rotated.

        :param angle: The new angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        rot = angle.as_matrix_numpy.astype(np.float64)
        self._rot_mat = rot.T
        self._inv_rot = rot

    @_check_types.do
    def _on_scale(self, scale: "_point.Point") -> None:
        """
        Update the cached scale after the object has been resized.

        :param scale: The new scale.
        :type scale: :class:`~harness_designer.geometry.point.Point`
        """

        self._scale_arr = scale.as_numpy.astype(np.float64)

    @_check_types.do
    def update_vbo(self, surfaces: list | None = None) -> None:
        """
        Reload the local vertices from the object's current mesh.

        Call this after the mesh has been replaced, for example when the real model
        finishes loading over the placeholder box.  The position, angle and scale
        callbacks are bound again in case those objects were replaced.

        :param surfaces: Surfaces already computed for this mesh.  They are used as
                         they are and the grouping work is skipped, which suits many
                         placements of one catalog part, as the surfaces depend only
                         on the mesh.
        :type surfaces: list[:class:`~harness_designer.utils.mesh_surface.Surface`] | None
        """

        # Unbind old callbacks.
        for attr, cb in (
            (self._position, self._on_position),
            (self._angle, self._on_angle),
            (self._scale, self._on_scale),
        ):
            try:
                attr.unbind(cb)
            except Exception:  # NOQA
                pass

        # Refresh references (they may have been replaced on the obj3d).
        self._position = self._obj3d.position
        self._angle = self._obj3d.angle
        self._scale = self._obj3d.scale
        self._refresh_transform_cache()

        # Rebind.
        self._position.bind(self._on_position)
        self._angle.bind(self._on_angle)
        self._scale.bind(self._on_scale)

        # Pull new local vertices.
        vbo = self._obj3d._vbo  # NOQA
        self.vertices = vbo.vertices.reshape(-1, 3).copy().astype(np.float64)
        self.normals = vbo.face_normals.reshape(-1, 3).copy().astype(np.float64)

        self._verticesf32 = self.vertices.astype(np.float32)
        self._normalsf32 = self.normals.astype(np.float32)

        if surfaces is not None:
            self._set_surfaces(surfaces)
        else:
            self._build_surfaces()

    # ------------------------------------------------------------------
    # Surface geometry (static — no self needed)
    # ------------------------------------------------------------------

    @_check_types.do
    def _weld_vertices(self) -> np.ndarray:
        """
        Give every triangle corner an integer id shared by corners at the same place.

        Positions are compared after rounding to 4 decimals.  This is done once for
        the whole mesh, because hashing positions corner by corner was the expensive
        part of splitting surfaces.

        :returns: ``(3 * triangle count,)`` array of ids.
        :rtype: :class:`numpy.ndarray`
        """

        verts = self._verticesf32.reshape(-1, 3).astype(np.float64)
        rounded = np.round(verts, 4)
        _, welded = np.unique(rounded, axis=0, return_inverse=True)
        return welded.ravel()

    @_check_types.do
    def compute_surfaces(self, normal_tol: float = 0.02, dist_tol: float = 0.5) -> list:
        """
        Group the triangles of the mesh into coplanar surfaces.

        Normals are flipped to a canonical direction, so opposite facing triangles on
        one plane fall into the same group.  Groups are returned in the order their
        first triangle appears.  That order matters: a surface's index is what gets
        saved as a terminal or wire surface index, so changing it would repoint saved
        indices at the wrong surface.

        :param normal_tol: Quantization step used to compare normals.
        :type normal_tol: float

        :param dist_tol: Quantization step used to compare plane distances.
        :type dist_tol: float

        :returns: One surface per plane.  Its islands are not yet separated.
        :rtype: list[:class:`~harness_designer.utils.mesh_surface.Surface`]
        """

        verts = self._verticesf32
        norms = self._normalsf32

        n_tris = len(verts) // 3
        if n_tris == 0:
            return []

        normals = norms[::3].astype(np.float64)

        mag = np.linalg.norm(normals, axis=1, keepdims=True)
        mag = np.where(mag < 1e-10, 1.0, mag)
        normals /= mag

        mask = np.abs(normals) > 1e-6
        first_sig_vals = normals[np.arange(n_tris), np.argmax(mask, axis=1)]
        flip = np.where(mask.any(axis=1) & (first_sig_vals < 0), -1.0, 1.0)
        normals *= flip[:, np.newaxis]

        centroids = verts.reshape(-1, 3, 3).astype(np.float64).mean(axis=1)
        dists = np.einsum('ij,ij->i', centroids, normals)

        qn = np.round(normals / normal_tol).astype(np.int64)
        qd = np.round(dists / dist_tol).astype(np.int64)

        keys = np.concatenate([qn, qd[:, np.newaxis]], axis=1)

        # Vectorized replacement for the old per-triangle Python dict-build
        # loop -- this is a single call over the whole mesh (unlike
        # split_into_components, which runs once per raw group), so there's
        # no per-call-overhead-times-many-groups risk here. np.unique's
        # groups come back sorted by key, so first-occurrence order
        # (matching the old defaultdict's insertion order) is re-derived
        # from return_index. That matters: group order becomes each
        # surface's index into self._surfaces, which is what gets
        # persisted as terminal_surf_indices/wire_surf_indices from the
        # housing editor -- silently reordering groups would repoint
        # existing saved indices at the wrong surface.
        _, first_idx, inverse, counts = np.unique(
            keys, axis=0, return_index=True, return_inverse=True, return_counts=True)
        inverse = inverse.ravel()

        order_of_groups = np.argsort(first_idx)
        rank_of_group = np.empty_like(order_of_groups)
        rank_of_group[order_of_groups] = np.arange(len(order_of_groups))
        remapped_group_id = rank_of_group[inverse]
        sorted_counts = counts[order_of_groups]

        tri_order = np.argsort(remapped_group_id, kind='stable')
        tri_groups = np.split(tri_order, np.cumsum(sorted_counts)[:-1])

        return [_mesh_surface.Surface(grp.tolist(), normals[grp[0]].astype(np.float32), float(dists[grp[0]]))
                for grp in tri_groups]

    @_check_types.do
    def split_into_components(self, surface: _mesh_surface.Surface) -> list:
        """
        Split a surface into islands of triangles that share edges.

        Written in plain Python on purpose.  It runs once per coplanar group and a
        housing can have many small groups, where the setup cost of numpy or scipy
        calls is higher than the work itself.

        :param surface: Surface to split.
        :type surface: :class:`~harness_designer.utils.mesh_surface.Surface`

        :returns: One surface per island; *surface* itself if it is already one piece.
        :rtype: list[:class:`~harness_designer.utils.mesh_surface.Surface`]
        """

        welded = self._welded_vertex_ids
        tri_list = list(surface.tri_indices)
        if len(tri_list) <= 1:
            return [surface]

        edge_tris = defaultdict(list)
        for ti in tri_list:
            c0 = int(welded[3 * ti])
            c1 = int(welded[3 * ti + 1])
            c2 = int(welded[3 * ti + 2])

            for a, b in ((c0, c1), (c1, c2), (c2, c0)):
                edge = (a, b) if a < b else (b, a)
                edge_tris[edge].append(ti)

        adj = defaultdict(list)
        for tris in edge_tris.values():
            for i in range(len(tris)):
                for k in range(i + 1, len(tris)):
                    adj[tris[i]].append(tris[k])
                    adj[tris[k]].append(tris[i])

        visited = set()
        components: list = []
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

    @staticmethod
    @_check_types.do
    def _coplanar(s: _mesh_surface.Surface, ref: _mesh_surface.Surface, normal_tol: float, dist_tol: float) -> bool:
        """
        Test whether two surfaces lie on the same plane.

        :param s: Surface to test.
        :type s: :class:`~harness_designer.utils.mesh_surface.Surface`

        :param ref: Surface compared against.
        :type ref: :class:`~harness_designer.utils.mesh_surface.Surface`

        :param normal_tol: Largest allowed difference of the normal dot product from 1.
        :type normal_tol: float

        :param dist_tol: Largest allowed difference in plane distance.
        :type dist_tol: float

        :returns: True if both normals and distances are within tolerance.
        :rtype: bool
        """

        return (float(np.dot(s.normal, ref.normal)) > 1.0 - normal_tol and
                abs(s.plane_dist - ref.plane_dist) < dist_tol)

    @staticmethod
    @_check_types.do
    def find_coplanar_surfaces(
        reference: _mesh_surface.Surface,
        all_surfaces: list,
        normal_tol: float = 0.02,
        dist_tol: float = 0.5,
    ) -> list:
        """
        Return every surface lying on the same plane as a reference surface.

        :param reference: Surface defining the plane.
        :type reference: :class:`~harness_designer.utils.mesh_surface.Surface`

        :param all_surfaces: Surfaces to search.
        :type all_surfaces: list[:class:`~harness_designer.utils.mesh_surface.Surface`]

        :param normal_tol: Largest allowed difference of the normal dot product from 1.
        :type normal_tol: float

        :param dist_tol: Largest allowed difference in plane distance.
        :type dist_tol: float

        :returns: The matching surfaces, including *reference* if it is in the list.
        :rtype: list[:class:`~harness_designer.utils.mesh_surface.Surface`]
        """

        return [s for s in all_surfaces
                if MeshSurfacePicker._coplanar(s, reference, normal_tol, dist_tol)]

    @_check_types.do
    def surface_centroid(self, surface: _mesh_surface.Surface) -> np.ndarray:
        """
        Return the mean world-space position of the corners of a surface.

        :param surface: Surface to measure.
        :type surface: :class:`~harness_designer.utils.mesh_surface.Surface`

        :returns: ``(3,)`` world position.
        :rtype: :class:`numpy.ndarray`
        """

        verts = self.vertices.reshape(-1, 3)
        idxs = [3 * ti + j for ti in surface.tri_indices for j in range(3)]
        local_c = verts[idxs].mean(axis=0)

        return (local_c * self._scale_arr) @ self._rot_mat + self._pos_arr

    @_check_types.do
    def _build_surfaces(self) -> None:
        """
        Group the local vertices into coplanar surface islands.

        The housing editor uses the same analysis, so surface indices mean the same
        thing in both places.  Only needed when the mesh changes.
        """

        self._welded_vertex_ids = self._weld_vertices()

        raw = self.compute_surfaces()

        self._set_surfaces([s for grp in raw for s in self.split_into_components(grp)])

    @_check_types.do
    def _set_surfaces(self, surfaces: list) -> None:
        """
        Install a surface list and cache its plane normals and distances.

        :param surfaces: Surfaces just built, or reused from another picker of the
                         same mesh.
        :type surfaces: list[:class:`~harness_designer.utils.mesh_surface.Surface`]
        """

        self._surfaces = surfaces

        if self._surfaces:
            self._surf_normals = np.array(
                [s.normal for s in self._surfaces], dtype=np.float64)
            self._surf_dists = np.array(
                [s.plane_dist for s in self._surfaces], dtype=np.float64)
        else:
            self._surf_normals = np.zeros((0, 3), dtype=np.float64)
            self._surf_dists = np.zeros((0,), dtype=np.float64)

    @property
    @_check_types.do
    def surfaces(self) -> list[_mesh_surface.Surface]:
        """
        The computed surfaces.  Treat the list as read only.

        :returns: The surface list.
        :rtype: list[:class:`~harness_designer.utils.mesh_surface.Surface`]
        """

        return self._surfaces

    @_check_types.do
    def compute_ray_world(
        self, px: int, py: int
    ) -> tuple[np.ndarray, np.ndarray] | tuple[None, None]:
        """
        Build a world-space ray through a point on the canvas.

        :param px: Cursor x in logical pixels.
        :type px: int

        :param py: Cursor y in logical pixels.
        :type py: int

        :returns: Ray origin and unit direction, or ``(None, None)`` if the camera
                  matrices are not available yet.
        :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`] |
                tuple[None, None]
        """

        camera = self._camera

        if camera.inv_clip is None or camera.viewport is None:
            return None, None

        vx, vy, vw, vh = camera.viewport
        if vw < 1 or vh < 1:
            return None, None

        # Mouse position is in logical pixels; GL viewport is in physical
        # pixels.  Scale by DPR to put both in the same unit before computing
        # normalised device coordinates.
        dpr = camera.devicePixelRatio
        wx = float(px) * dpr
        wy = float(vh - py * dpr)

        ndc_x = (2.0 * (wx - vx) / vw) - 1.0
        ndc_y = (2.0 * (wy - vy) / vh) - 1.0

        near = camera.unproject_from_ndc(ndc_x, ndc_y, -1.0)
        far = camera.unproject_from_ndc(ndc_x, ndc_y,  1.0)

        if near is None or far is None:
            return None, None

        d = far - near
        mag = float(np.linalg.norm(d))
        if mag < 1e-10:
            return None, None

        return near, d / mag

    @_check_types.do
    def transform_ray_to_local(
        self,
        origin_world: np.ndarray,
        direction_world: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray] | tuple[None, None]:
        """
        Transform a world-space ray into model-local space.

        The direction is not translated, and is normalised again after the inverse
        scale so that distances along it are in local units.

        :param origin_world: Ray origin in world space.
        :type origin_world: :class:`numpy.ndarray`

        :param direction_world: Ray direction in world space.
        :type direction_world: :class:`numpy.ndarray`

        :returns: Local origin and unit direction, or ``(None, None)`` if the scale
                  has a zero component.
        :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`] |
                tuple[None, None]
        """

        scale = self._scale_arr
        if np.any(np.abs(scale) < 1e-10):
            return None, None

        # Inverse translate, inverse rotate, inverse scale – in that order.
        o = ((origin_world - self._pos_arr) @ self._inv_rot) / scale
        d = (direction_world @ self._inv_rot) / scale

        d_mag = float(np.linalg.norm(d))
        if d_mag < 1e-10:
            return None, None

        return o, d / d_mag

    @_check_types.do
    def hit_distance(self, ray_origin: np.ndarray, ray_dir: np.ndarray,
                     vertices: np.ndarray) -> float:
        """
        Find how far along a world ray triangles given in the mesh's space are hit.

        The ray is moved into the mesh's local space, so the triangles are used as
        they are. The local direction is not normalized, which leaves the distance
        in world units.

        :param ray_origin: Start of the ray in world space.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: Unit direction of the ray in world space.
        :type ray_dir: :class:`numpy.ndarray`

        :param vertices: ``(N * 3, 3)`` triangle corners in the mesh's local space.
        :type vertices: :class:`numpy.ndarray`

        :returns: Distance to the nearest hit, or ``inf`` when the ray misses.
        :rtype: float
        """

        scale = self._scale_arr
        if np.any(np.abs(scale) < 1e-10):
            return float('inf')

        origin = ((ray_origin - self._pos_arr) @ self._inv_rot) / scale
        direction = (ray_dir @ self._inv_rot) / scale

        return _mesh_surface.nearest_triangle_distance(origin, direction, vertices)

    @_check_types.do
    def pick_surface_at(
        self, px: int, py: int, candidate_indices: _Iterable[int] | None = None
    ) -> tuple[int, np.ndarray | None]:
        """
        Return the surface under the cursor.

        :param px: Cursor x in logical pixels.
        :type px: int

        :param py: Cursor y in logical pixels.
        :type py: int

        :param candidate_indices: Surface indices to test, or None to test
                                  every surface.  Used to limit a pick to one cavity.
        :type candidate_indices: Iterable[int] | None

        :returns: Index into :attr:`surfaces` and the world-space hit point, or
                  ``(-1, None)`` on a miss.
        :rtype: tuple[int, :class:`numpy.ndarray` | None]
        """

        origin_w, direction_w = self.compute_ray_world(px, py)
        if origin_w is None:
            return -1, None

        return self.pick_surface_at_ray(
            origin_w, direction_w, candidate_indices=candidate_indices)

    @_check_types.do
    def pick_surface_at_ray(
        self,
        origin_world: np.ndarray,
        direction_world: np.ndarray,
        candidate_indices: _Iterable[int] | None = None,
    ) -> tuple[int, np.ndarray | None]:
        """
        Return the closest surface hit by a world-space ray.

        Planes are tested nearest first, and the first whose triangles hold the hit
        point is the answer.

        :param origin_world: Ray origin in world space.
        :type origin_world: :class:`numpy.ndarray`

        :param direction_world: Ray direction in world space.
        :type direction_world: :class:`numpy.ndarray`

        :param candidate_indices: Surface indices to test, or None to test
                                  every surface.  Used to limit a pick to one cavity.
        :type candidate_indices: Iterable[int] | None

        :returns: Index into :attr:`surfaces` and the world-space hit point, or
                  ``(-1, None)`` on a miss.
        :rtype: tuple[int, :class:`numpy.ndarray` | None]
        """

        if not self._surfaces or self.vertices is None:
            return -1, None

        origin_l, direction_l = self.transform_ray_to_local(
            origin_world, direction_world)

        if origin_l is None:
            return -1, None

        verts = self.vertices  # (N*3, 3) float64, local space

        if candidate_indices is None:
            idxs = np.arange(len(self._surfaces))
        else:
            idxs = np.asarray(list(candidate_indices), dtype=np.int64)
            if idxs.size == 0:
                return -1, None

        surf_normals = self._surf_normals[idxs]
        surf_dists = self._surf_dists[idxs]

        # Ray-vs-plane test for every candidate surface at once (cheap: one
        # array op per call, not per triangle). Invalid/behind-camera
        # surfaces are marked +inf so they sort last and are never visited
        # below.
        denom = surf_normals @ direction_l  # (len(idxs),)
        t = np.full(len(idxs), np.inf, dtype=np.float64)
        valid = np.abs(denom) >= 1e-8
        t[valid] = (surf_dists[valid] - surf_normals[valid] @ origin_l) / denom[valid]
        t[t < 0.0] = np.inf

        # Visit surfaces nearest-plane-first. The first one whose actual
        # triangles (not just its infinite plane) contain the hit point is
        # necessarily the closest valid hit — every surface with a smaller t
        # was already tried and missed, and nothing further can beat it.
        best_t = float('inf')
        best_idx = -1

        for k in np.argsort(t):
            tk = float(t[k])
            if not np.isfinite(tk):
                break

            i = int(idxs[k])
            surf = self._surfaces[i]
            hit_l = origin_l + tk * direction_l

            tri_idx = np.asarray(surf.tri_indices)
            a = verts[3 * tri_idx]
            b = verts[3 * tri_idx + 1]
            c = verts[3 * tri_idx + 2]
            p = np.broadcast_to(hit_l, a.shape)

            if _points_in_triangles(p, a, b, c).any():
                best_t = tk
                best_idx = i
                break

        if best_idx < 0:
            return -1, None

        # Convert local hit back to world space.
        hit_l = origin_l + best_t * direction_l
        hit_w = (hit_l * self._scale_arr) @ self._rot_mat + self._pos_arr

        return best_idx, hit_w

    @_check_types.do
    def _set_active(self) -> None:
        """
        Make this the scene-wide active picker, clearing any other highlight.
        """

        if (
            MeshSurfacePicker._active is not None and
            MeshSurfacePicker._active is not self
        ):
            MeshSurfacePicker._active.clear_selection()

        MeshSurfacePicker._active = self

    @_check_types.do
    def select(self, surf_idx: int) -> None:
        """
        Highlight a surface.

        :param surf_idx: Index into :attr:`surfaces`.
        :type surf_idx: int
        """

        self._set_active()
        self.selected_surf_idx = surf_idx

    @_check_types.do
    def clear_selection(self) -> None:
        """
        Remove the highlight.
        """

        self.selected_surf_idx = None

        if MeshSurfacePicker._active is self:
            MeshSurfacePicker._active = None

    @_check_types.do
    def cleanup(self) -> None:
        """
        Unbind the transform callbacks.

        Call this when the object is deleted.
        """

        if MeshSurfacePicker._active is self:
            MeshSurfacePicker._active = None

        for attr, cb in (
            (self._position, self._on_position),
            (self._angle, self._on_angle),
            (self._scale, self._on_scale),
        ):
            try:
                attr.unbind(cb)
            except Exception:  # NOQA
                pass
