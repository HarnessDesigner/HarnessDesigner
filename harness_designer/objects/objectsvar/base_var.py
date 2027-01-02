# © 2025-2026 Kevin G. Schlosser

"""
View independent base class of every renderable object.

:class:`BaseVar` holds the behaviour the 3D, schematic and peg board views
share: transform bindings, bounding boxes, ray hit testing, selection, drag
and rotate dispatch and the generic render passes.
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np

from ... import color as _color
from ...geometry import point as _point
from ...geometry import angle as _angle
from ... import config as _config
from ...gl import materials as _materials
from ... import utils as _utils
from ...utils import mesh_surface as _mesh_surface
from ...gl import vbo as _vbo_base
from ...gl.canvas_base import interaction as _interaction
from ...shapes import text as _text
from ...add_handlers import base as _add_handler_base
from ...drag_handlers import base as _drag_handler_base
from ... import check_types as _check_types
from ... import bounds as _bounds
from ...crash_dump import Attr, capturable

if TYPE_CHECKING:
    from ... import event_records as _event_records
    from ...database import project_db as _project_db
    from ...database.global_db import bases as _glb_bases
    from ..objects_3d import cavity as _cavity3d
    from ..objects_3d import transition as _transition_3d
    from ..objects_pegboard import transition as _transition_pegboard
    from ...ui.editor_3d import editor_3d as _editor_3d
    from ...ui.editor_schematic import editor_schematic as _editor_schematic
    from ...ui.editor_pegboard import editor_pegboard as _editor_pegboard
    from .. import ObjectBase as _ObjectBase
    from ...gl import shaders as _shaders
    from ...gl.shaders import program as _shader_program


Config = _config.Config.colors
_debug_config = _config.Config.debug.rendering3d


@capturable(severity=2)
class BaseVar:
    """
    Common ancestor of the 3D, schematic and peg board view objects.

    ``Base3D``, ``BaseSchematic`` and ``BasePegboard`` subclass it directly. It
    owns the position, angle and scale bindings, the OBB and AABB slots and the
    ray hit test pipeline, selection and materials, the drag, rotate and wheel
    entry points and the generic render passes.

    Subclasses must set ``_aabb_manager`` and ``_obb_manager`` before calling
    ``__init__``, and must implement :attr:`is_visible`, :attr:`editor` and
    ``_selected_color``. ``_pick_priority`` breaks ties when several boxes are hit
    by one ray (the higher value wins, a negative one is never pickable) and
    ``_bounds_tag`` is the category the AABB slot is filed under.

    Public attributes:

    * ``parent``: The :class:`~harness_designer.objects.object_base.ObjectBase`
                  this view belongs to.
    * ``db_obj``: The database entry the object shows, or None.
    * ``numpy_position``: ``(3,)`` array kept equal to :attr:`position`, or None
                          when the object has no position.
    """

    __dump_schema__ = (
        Attr('parent', severity=2),
        Attr('db_obj', severity=2),
        Attr('_position', severity=2),
        Attr('_angle', severity=2),
        Attr('_scale', severity=2),
        Attr('_aabb', severity=2),
        Attr('_obb', severity=2),
        Attr('_is_selected', severity=2),
        Attr('_is_visible', severity=2),
        Attr('_is_deleted', severity=2),
        Attr('_smooth', severity=1),
    )

    # Tie-breaker for gl.object_picker.find_object when multiple
    # OBB/AABB hits land on the same ray -- see Base3D._pick_priority
    # (WireMarker/WireLayout/BundleLayout bump this to 1 to win over the
    # wire they sit on/inside).
    #
    # A negative value means "never pickable": gizmo/overlay objects
    # drawn on top of the scene (the 3D canvas's focal-target indicator,
    # the rotation-rings gizmo) set -1 -- they still get a real OBB/AABB
    # and render normally, gl.object_picker.find_object just skips them
    # after the coarse hit test.
    _pick_priority: int = 0

    # Explicit class-level type for every subclass whose own _vbo is a
    # real mesh VBO handler (the common case) -- a subclass whose own
    # _vbo is instead a shapes.text.Text (a Note, see objects_3d/
    # objects_schematic/objects_pegboard's own note.py) redeclares this
    # narrower, to its own actual type, at the class level (not just in
    # __init__'s own parameter annotation, which every subclass shares
    # regardless of which one it actually ends up holding).
    _vbo: _vbo_base.VBOHandlerBase | None = None

    # IMPORTANT: These next 2 MUST be set before this super class is constructed
    _aabb_manager: _bounds.AABB | None = None
    _obb_manager: _bounds.OBB | None = None

    # Category this object's AABB slot is filed under (one of the
    # ``bounds.TAG_*`` constants) -- lets a bulk query such as wire routing
    # select a whole class of objects straight from the array.
    _bounds_tag: int = _bounds.TAG_NONE

    _is_deleted: bool = False

    @_check_types.do
    def __init__(self, parent: "_ObjectBase", db_obj: _Union["_glb_bases.EntryBase", "_project_db.PJTEntryBase", None],
                 vbo: _Union[_vbo_base.VBOHandlerBase, _text.Text, "_transition_3d._Body",
                             "_transition_pegboard._PegBody", None],
                 angle: _angle.Angle | None, position: _point.Point | None,
                 scale: _point.Point | None, material: _materials.GLMaterial | None):
        """
        Store the object's parts, bind their change callbacks and take box slots.

        The position, angle and scale objects are kept by reference and bound, so a
        later change to any of them updates the object by itself. The AABB and OBB
        slots are taken from the view's pools and the boxes computed when there is
        enough geometry to do so. The ``smooth`` setting is read from *db_obj* and
        followed, and is True when *db_obj* is None or has no such setting.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param db_obj: Database entry the object shows, or None.
        :type db_obj: :class:`~harness_designer.database.global_db.bases.EntryBase` |
                      :class:`~harness_designer.database.project_db.pjt_bases.PJTEntryBase` |
                      None

        :param vbo: Mesh (or text) handler that draws the object. None for a
                    placeholder with no geometry.
        :type vbo: :class:`~harness_designer.gl.vbo.VBOHandlerBase` |
                   :class:`~harness_designer.shapes.text.Text` |
                   :class:`~harness_designer.objects.objects_3d.transition._Body` |
                   :class:`~harness_designer.objects.objects_pegboard.transition._PegBody` | None

        :param angle: Orientation of the object, or None.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle` | None

        :param position: World position of the object, or None.
        :type position: :class:`~harness_designer.geometry.point.Point` | None

        :param scale: Per axis scale applied to the mesh, or None.
        :type scale: :class:`~harness_designer.geometry.point.Point` | None

        :param material: Material the object is drawn with while not selected, or
                         None.
        :type material: :class:`~harness_designer.gl.materials.material.GLMaterial` |
                        None
        """

        self._is_selected = False
        self._is_visible = False

        self.parent = parent
        self.db_obj = db_obj
        self._vbo = vbo
        self._angle = angle
        self._position = position
        self._scale = scale
        self._material = material
        self._unselected_material = material

        self._selected_material = _materials.Generic(self._selected_color)

        if angle is None:
            self._o_angle = None
            self._angle_inverse = None
        else:
            self._o_angle = angle.copy()
            self._angle_inverse = -angle
            angle.bind(self._update_angle)

        if position is None:
            self._o_position = None
            self.numpy_position = None
        else:
            self._o_position = position.copy()
            position.bind(self._update_position)
            self.numpy_position = self._position.as_numpy

        if scale is None:
            self._o_scale = None
        else:
            self._o_scale = scale.copy()
            scale.bind(self._update_scale)

        if material is None:
            self._is_opaque = np.array([1], dtype=np.uint8)
        else:
            self._is_opaque = np.array([int(material.is_opaque)], dtype=np.uint8)

        self._aabb_index = self._aabb_manager[self]
        self._aabb_manager.set_tag(self._aabb_index, self._bounds_tag)
        self._aabb: np.ndarray = self._aabb_manager.read(self._aabb_index)

        # None is a real, load-bearing sentinel here -- gl.object_picker
        # ._pick_candidates_at_mouse skips any object whose .obb is None
        # outright (a placeholder with no real geometry at all, e.g. a
        # Note with no position3d_id -- _compute_obb below always early-
        # returns for one of those, so this never gets replaced). It is
        # NOT pre-allocated to a real (8, 3) array the way _aabb is
        # above -- see _compute_obb's own comment for why every object
        # that DOES get a real one only ever mutates that same array in
        # place from then on, instead of rebinding this name.
        self._obb_index = self._obb_manager[self]
        self._obb: np.ndarray | None = None

        self._compute_obb()
        self._compute_aabb()

        if db_obj is not None:
            try:
                self._smooth = db_obj.smooth  # NOQA

                db_obj.bind(self.__update_smooth, 'smooth')
            except AttributeError:
                self._smooth = True
        else:
            self._smooth = True

    @_check_types.do
    def __update_smooth(self, *_, **__) -> None:
        """
        Re-read the ``smooth`` setting after it changed in the database.

        :param _: Ignored callback arguments.

        :param __: Ignored callback keyword arguments.
        """

        self._smooth = self.db_obj.smooth  # NOQA

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the object is drawn with smooth shading.

        :returns: The stored setting, or True when none is stored.
        :rtype: bool
        """

        if self._smooth is None:
            return True

        return self._smooth

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        """
        Set the smooth shading flag and save it to the database entry if it can be.

        :param value: True for smooth shading. None falls back to smooth.
        :type value: bool | None
        """

        self._smooth = value

        try:
            self.db_obj.smooth = value
        except AttributeError:
            pass

    @property
    @_check_types.do
    def _selected_color(self) -> _color.Color:
        """
        Color of the object's selected material, supplied by each view base class.

        :returns: The selection color.
        :rtype: :class:`~harness_designer.color.Color`

        :raises NotImplementedError: Always, in this class.
        """

        raise NotImplementedError

    @property
    @_check_types.do
    def selected_material(self) -> _materials.GLMaterial:
        """
        The material this object is drawn with while selected.

        It is public so that other objects can :meth:`identify` themselves with it,
        for example a wire showing its own wire layouts in the selected color while
        the layouts themselves are not the true selection.

        :returns: The selected material.
        :rtype: :class:`~harness_designer.gl.materials.material.GLMaterial`
        """

        return self._selected_material

    @property
    @_check_types.do
    def vbo(self):
        """
        The mesh (or text) handler that draws this object.

        :returns: The handler, or None for a placeholder with no geometry.
        :rtype: :class:`~harness_designer.gl.vbo.VBOHandlerBase` |
                :class:`~harness_designer.shapes.text.Text` | None
        """

        return self._vbo

    @property
    @_check_types.do
    def editor(self) -> _Union["_editor_3d.Editor3D", "_editor_schematic.EditorSchematic", "_editor_pegboard.EditorPegboard"]:
        """
        The editor this view object is shown in, supplied by each view base class.

        :returns: The 3D, schematic or peg board editor.
        :rtype: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3D` |
                :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematic` |
                :class:`~harness_designer.ui.editor_pegboard.editor_pegboard.EditorPegboard`

        :raises NotImplementedError: Always, in this class.
        """

        raise NotImplementedError

    @_check_types.do
    def _is_visible_callback(self, *_, **__) -> None:
        """
        Callback for a visibility change, to be supplied by the view base class.

        :param _: Ignored callback arguments.

        :param __: Ignored callback keyword arguments.

        :raises NotImplementedError: Always, in this class.
        """

        raise NotImplementedError

    @_check_types.do
    def _release_bounds(self) -> None:
        """
        Hand this object's AABB and OBB slots back to their pools.

        Called once, from each view's ``_delete``. Without it a deleted object's last
        box stays in the pool and keeps satisfying hit tests and wire routing obstacle
        queries.

        Any later ``_compute_*`` call is blocked by ``_is_deleted``, so nothing writes
        into a slot after it may have been reused by another object.
        """

        self._is_deleted = True

        if self._aabb_manager is None or self._obb_manager is None:
            # __init__ bailed out before the managers/slots were set up.
            return

        self._aabb_manager.release(self._aabb_index)
        self._obb_manager.release(self._obb_index)

    @_check_types.do
    def _compute_obb(self) -> None:
        """
        Rebuild the oriented bounding box from the mesh and the current transform.

        Nothing happens when the object is deleted or has no mesh, position, scale or
        angle. The first computation binds ``_obb`` to the pool slot (until then None
        means "no geometry at all"). Every later one writes into that same array, so
        anything holding a view of it stays connected.

        A pure position change does not come through here, see
        :meth:`_update_position`.
        """

        if self._is_deleted:
            return

        if self._vbo is None:
            return

        if self._position is None:
            return

        if self._scale is None:
            return

        if self._angle is None:
            return

        local_obb = self._vbo.local_obb * self._scale
        local_obb @= self._angle
        obb = local_obb + self._draw_position()

        # The very first real computation still has to create the array
        # (see __init__'s own comment -- None is a real sentinel meaning
        # "no geometry at all" until this point); every call after that
        # mutates the SAME array in place instead of rebinding this name
        # -- see the same comment for why that distinction matters now
        # (a tracking-enabled Text hands out a view into its own arena
        # as this exact array, and only stays connected to it -- through
        # an ordinary drag, a scale change, anything -- as long as
        # nothing ever rebinds the name out from under it). A pure
        # position change never reaches this method at all any more --
        # see _update_position's own comment for why a plain translate
        # of the existing (already correctly rotated, tracked or not)
        # box is both cheaper and exactly as correct.
        if self._obb is None:
            self._obb = self._obb_manager.read(self._obb_index)
            self._obb[:] = obb
        else:
            self._obb[:] = obb

    @_check_types.do
    def _compute_aabb(self) -> None:
        """
        Rebuild the axis aligned bounding box from the current transform.

        The corners of the mesh's local AABB are scaled, rotated and translated and
        the box around them is written into the object's pool slot. Nothing happens
        when the object is deleted or has no mesh, position, scale or angle.
        """

        if self._is_deleted:
            return

        if self._vbo is None:
            return

        if self._position is None:
            return

        if self._scale is None:
            return

        if self._angle is None:
            return

        local_min = self._vbo.local_aabb[0]
        local_max = self._vbo.local_aabb[1]

        x1, y1, z1 = local_min
        x2, y2, z2 = local_max

        corners = np.array([
            [x1, y1, z1], [x1, y1, z2],
            [x1, y2, z1], [x1, y2, z2],
            [x2, y1, z1], [x2, y1, z2],
            [x2, y2, z1], [x2, y2, z2]
        ], dtype=np.float32)

        corners *= self._scale.as_numpy
        corners @= self._angle
        corners += self._draw_position().as_numpy

        aabb = _utils.adjust_aabb(corners)
        self._aabb[:] = aabb

    @_check_types.do
    def hit_test_step1(self, ray_origin: np.ndarray, ray_direction: np.ndarray) -> bool:
        """
        Test a ray against the cached AABB, the cheapest hit test stage.

        :param ray_origin: ``(3,)`` world space start of the ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_direction: ``(3,)`` world space direction of the ray.
        :type ray_direction: :class:`numpy.ndarray`

        :returns: True when the ray passes through the box.
        :rtype: bool
        """

        inv_dir = 1.0 / (ray_direction + 1e-8)
        t = (self._aabb - ray_origin) * inv_dir
        tmin = np.minimum(t[0], t[1])
        tmax = np.maximum(t[0], t[1])

        return np.min(tmax) >= max(0, np.max(tmin))

    @_check_types.do
    def hit_test_step2(self, ray_origin: np.ndarray, ray_direction: np.ndarray) -> bool:
        """
        Test a ray against the object's oriented box, the second hit test stage.

        The ray is rotated into the object's frame with the cached inverse angle and
        tested against the mesh's local AABB. The object's scale is not applied to
        that box.

        :param ray_origin: ``(3,)`` world space start of the ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_direction: ``(3,)`` world space direction of the ray.
        :type ray_direction: :class:`numpy.ndarray`

        :returns: True when the ray passes through the box, False otherwise or when
                  there is no mesh.
        :rtype: bool
        """

        if self._vbo is None:
            return False

        local_origin = (ray_origin - self._position) @ self._angle_inverse
        local_direction = ray_direction @ self._angle_inverse

        inv_dir = 1.0 / (local_direction + 1e-8)

        t = (self._vbo.local_aabb - local_origin) * inv_dir

        tmin = np.minimum(t[0], t[1])
        tmax = np.maximum(t[0], t[1])

        return np.min(tmax) >= max(0, np.max(tmin))

    @_check_types.do
    def hit_distance(self, ray_origin: np.ndarray, ray_dir: np.ndarray) -> float | None:
        """
        Find how far along a ray the object's mesh is hit, for the list picker.

        This is what decides which object
        :func:`~harness_designer.gl.object_picker.find_object_in_list` picks. A view
        that overrides :meth:`hit_test_step3` has to override this to match before
        it goes into such a list.

        :param ray_origin: Start of the ray in world space.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: Unit direction of the ray in world space.
        :type ray_dir: :class:`numpy.ndarray`

        :returns: Distance to the nearest hit, ``inf`` when the ray misses, or
                  ``None`` for an object that is picked by its box (a text, an empty
                  mesh), where the box's distance counts.
        :rtype: float | None
        """

        if self._vbo is None:
            return float('inf')

        if isinstance(self._vbo, _text.Text) or self._vbo.vertex_count == 0:
            return None

        vertices = (self._vbo.vertices.reshape(-1, 3) * self._scale) @ self._angle

        return _mesh_surface.nearest_triangle_distance(
            ray_origin - self._position, ray_dir, vertices)

    @_check_types.do
    def hit_test_step3(self, ray_origin: np.ndarray, ray_dir: np.ndarray) -> bool:
        """
        Test a ray against every triangle of the mesh, the exact hit test stage.

        A text backed object (such as a note) is picked by its bounding box, not by
        glyph triangles: a user judges "did I click the label" by its box, and a
        camera tracked 3D note is drawn with a billboard angle this mesh test does not
        use. Such an object, and one with an empty mesh, therefore always passes.

        :param ray_origin: ``(3,)`` world space start of the ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: ``(3,)`` world space direction of the ray.
        :type ray_dir: :class:`numpy.ndarray`

        :returns: True when the ray hits the object.
        :rtype: bool
        """

        if self._vbo is None:
            return False

        # A Text-backed object (e.g. objects_*.note.Note) is picked by its
        # OBB/AABB envelope, not by individual glyph triangles -- a user judges
        # "did I click the label" by its bounding box, and a camera-tracked 3D
        # note is drawn with a billboard angle this mesh test doesn't use. A
        # Text now has a real (full-string) mesh, so this has to say so
        # explicitly; it used to fall out of the mesh being empty. An empty
        # mesh can never register a hit either.
        if isinstance(self._vbo, _text.Text) or self._vbo.vertex_count == 0:
            return True

        ray_object = ray_origin - self._draw_position()

        vertices = (self._vbo.vertices.reshape(-1, 3) * self._scale) @ self._angle

        if len(vertices) % 3:
            return False

        verts = vertices.reshape(-1, 3, 3)

        # Vectorized ray-triangle intersection
        hit = self._ray_triangles_intersect_vectorized(ray_object, ray_dir, verts)

        return hit

    @staticmethod
    @_check_types.do
    def _ray_passes_near(ray_origin: np.ndarray, ray_dir: np.ndarray, p1: np.ndarray, p2: np.ndarray,
                         reach: float) -> bool:
        """
        Tell whether the line of a ray comes within a distance of a segment.

        A cheap test made before a segment's mesh is placed for the ray triangle test: a
        tube of radius *reach* about the segment cannot be hit by a ray that stays farther
        off. Plain float arithmetic, since it runs for every segment of every candidate.

        :param ray_origin: ``(3,)`` start of the ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: ``(3,)`` direction of the ray.
        :type ray_dir: :class:`numpy.ndarray`

        :param p1: ``(3,)`` start of the segment.
        :type p1: :class:`numpy.ndarray`

        :param p2: ``(3,)`` end of the segment.
        :type p2: :class:`numpy.ndarray`

        :param reach: Distance from the segment that still counts as near.
        :type reach: float

        :returns: True when the line passes within *reach* of the segment.
        :rtype: bool
        """

        ox, oy, oz = ray_origin.tolist()
        dx, dy, dz = ray_dir.tolist()
        ax, ay, az = p1.tolist()
        bx, by, bz = p2.tolist()
        ax, ay, az = ax - ox, ay - oy, az - oz
        bx, by, bz = bx - ox, by - oy, bz - oz

        # take out what lies along the ray, so the distance is measured across it
        length_squared = dx * dx + dy * dy + dz * dz
        along = (ax * dx + ay * dy + az * dz) / length_squared
        ax, ay, az = ax - along * dx, ay - along * dy, az - along * dz
        along = (bx * dx + by * dy + bz * dz) / length_squared
        bx, by, bz = bx - along * dx, by - along * dy, bz - along * dz

        ex, ey, ez = bx - ax, by - ay, bz - az
        edge_squared = ex * ex + ey * ey + ez * ez
        closest = 0.0
        if edge_squared > 0.0:
            closest = min(1.0, max(0.0, -(ax * ex + ay * ey + az * ez) / edge_squared))

        cx, cy, cz = ax + ex * closest, ay + ey * closest, az + ez * closest

        return cx * cx + cy * cy + cz * cz <= reach * reach

    @staticmethod
    @_check_types.do
    def _ray_triangles_intersect_vectorized(
        ray_origin: np.ndarray, ray_dir: np.ndarray, vertices: np.ndarray,
        max_t: float | None = None) -> bool:  # NOQA

        """
        Vectorized Moller-Trumbore intersection of one ray with many triangles.

        All triangles are tested at once with NumPy broadcasting.

        :param ray_origin: ``(3,)`` start of the ray.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: ``(3,)`` direction of the ray.
        :type ray_dir: :class:`numpy.ndarray`

        :param vertices: ``(N, 3, 3)`` array, ``N`` triangles of three vertices each.
        :type vertices: :class:`numpy.ndarray`

        :param max_t: Optional upper bound on the hit distance. Pass 1 with *ray_dir*
                      as an unnormalized edge vector to test a finite segment instead
                      of an infinite ray. None keeps the unbounded ray used for
                      picking.
        :type max_t: float | None

        :returns: True when the ray hits any of the triangles.
        :rtype: bool
        """

        num_triangles = vertices.shape[0]  # NOQA

        # Extract vertices
        v0 = vertices[:, 0, :]  # (N, 3)
        v1 = vertices[:, 1, :]  # (N, 3)
        v2 = vertices[:, 2, :]  # (N, 3)

        # Edge vectors
        edge1 = v1 - v0  # (N, 3)  # NOQA
        edge2 = v2 - v0  # (N, 3)

        # Begin calculating determinant
        h = np.cross(ray_dir, edge2)  # (N, 3)  # NOQA
        det = np.sum(edge1 * h, axis=1)     # (N,) - dot product

        # Initialize output arrays
        hit_mask = np.zeros(num_triangles, dtype=bool)

        # Check determinant (ray parallel to triangle)
        valid_det = np.abs(det) > 1e-6  # (N,)

        if not np.any(valid_det):
            return np.any(hit_mask)

        inv_det = np.zeros_like(det)
        inv_det[valid_det] = 1.0 / det[valid_det]

        # Calculate distance from v0 to ray origin
        s = ray_origin - v0  # (N, 3)

        # Calculate u parameter
        u = inv_det * np.sum(s * h, axis=1)  # (N,)

        # Test u bounds
        valid_u = valid_det & (u >= 0.0) & (u <= 1.0)

        if not np.any(valid_u):
            return np.any(hit_mask)

        # Calculate v parameter
        q = np.cross(s, edge1)  # (N, 3)  # NOQA
        v = inv_det * np.sum(ray_dir * q, axis=1)  # (N,)

        # Test v bounds
        valid_v = valid_u & (v >= 0.0) & (u + v <= 1.0)

        if not np.any(valid_v):
            return np.any(hit_mask)

        # Calculate t (distance along ray)
        t = inv_det * np.sum(edge2 * q, axis=1)  # (N,)

        # Final validation: t > epsilon (ray, not line)
        hit_mask = valid_v & (t > 1e-6)
        if max_t is not None:
            hit_mask = hit_mask & (t <= max_t)

        return np.any(hit_mask)

    @_check_types.do
    def identify(self, material: _materials.GLMaterial | None) -> None:
        """
        Temporarily override this object's own display material.

        Handler classes use this to highlight the objects that are compatible with
        whatever is being added or placed (see for example
        ``handlers.bundle_handler``), and a selected wire uses it to show its own wire
        layouts in the selected color while the layouts themselves are not the true
        selection (the mainframe only tracks one selected object at a time).

        An object is only ever identified with one material: passing a new one
        replaces whatever is showing, independent of :attr:`is_selected`, and passing
        None falls back to what :attr:`is_selected` would normally show.

        :param material: Material to display this object as, or None to clear the
                         override.
        :type material: :class:`~harness_designer.gl.materials.material.GLMaterial` |
                        None
        """

        if material is not None:
            self._material = material
        elif self._is_selected:
            self._material = self._selected_material
        else:
            self._material = self._unselected_material

        if self._material is None:
            self._is_opaque[0] = 1
        else:
            self._is_opaque[0] = int(self._material.is_opaque)

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Move the cached boxes after the bound position changed.

        A pure position change never touches rotation or scale, so whatever rotation
        is already baked into ``_obb`` and ``_aabb`` (this object's own angle, or the
        live billboard angle of a camera tracking
        :class:`~harness_designer.shapes.text.Text`, which this class knows nothing
        about) stays valid. Translating the existing boxes by the distance moved is
        identical to, and far cheaper than, rebuilding them with
        :meth:`_compute_obb` and :meth:`_compute_aabb`, which are still used for a
        real angle or scale change.

        :param position: The position that changed.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        with self.editor.context:
            delta = position.as_numpy - self._o_position.as_numpy

            self._o_position = position.copy()
            self.numpy_position[:] = position.as_numpy

            if self._obb is not None:
                self._obb += delta

            self._aabb += delta

        self.editor.Refresh(False)

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
        """
        Rebuild the boxes and redraw after the bound angle changed.

        The cached angle and inverse angle used for hit testing are refreshed too.

        :param angle: The angle that changed.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

        with self.editor.context:
            self._o_angle = angle.copy()
            self._angle_inverse = -angle

            self._compute_obb()
            self._compute_aabb()

        self.editor.Refresh(False)

    @_check_types.do
    def _update_scale(self, scale: _point.Point) -> None:
        """
        Rebuild the boxes and redraw after the bound scale changed.

        :param scale: The scale that changed.
        :type scale: :class:`~harness_designer.geometry.point.Point`
        """

        with self.editor.context:
            self._o_scale = scale.copy()

            self._compute_obb()
            self._compute_aabb()

        self.editor.Refresh(False)

    @property
    @_check_types.do
    def position(self) -> _point.Point | None:
        """
        World position of the object.

        :returns: The bound position, or None.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        return self._position

    @position.setter
    @_check_types.do
    def position(self, value: _point.Point) -> None:
        """
        Accept only the object's own position back.

        The setter exists so an in place operator (``+=``, ``-=`` and so on) can be
        used on the property. The position is modified, never replaced.

        :param value: Must be the current position object.
        :type value: :class:`~harness_designer.geometry.point.Point`

        :raises AttributeError: If *value* is a different object.
        """

        if value is not self._position:
            raise AttributeError('Position is only able to be modified not set')

        self._position = value

    @property
    @_check_types.do
    def angle(self) -> _angle.Angle:
        """
        Orientation of the object.

        :returns: The bound angle, or None for an object without one.
        :rtype: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

        return self._angle

    @angle.setter
    @_check_types.do
    def angle(self, value: _angle.Angle) -> None:
        """
        Accept only the object's own angle back.

        The setter exists so an in place operator (``+=``, ``-=`` and so on) can be
        used on the property. The angle is modified, never replaced.

        :param value: Must be the current angle object.
        :type value: :class:`~harness_designer.geometry.angle.angle.Angle`

        :raises AttributeError: If *value* is a different object.
        """

        if value is not self._angle:
            raise AttributeError('Angle is only able to be modified not set')

        self._angle = value

    @property
    @_check_types.do
    def scale(self) -> _point.Point:
        """
        Per axis scale of the object.

        :returns: The bound scale, or None for an object without one.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._scale

    @scale.setter
    @_check_types.do
    def scale(self, value: _point.Point) -> None:
        """
        Accept only the object's own scale back.

        The setter exists so an in place operator (``+=``, ``-=`` and so on) can be
        used on the property. The scale is modified, never replaced.

        :param value: Must be the current scale object.
        :type value: :class:`~harness_designer.geometry.point.Point`

        :raises AttributeError: If *value* is a different object.
        """

        if value is not self._scale:
            raise AttributeError('Scale is only able to be modified not set')

        self._scale = value

    @property
    @_check_types.do
    def obb(self) -> np.ndarray:
        """
        Oriented bounding box of the object.

        :returns: The ``(8, 3)`` box corners, or None when the object has no geometry.
        :rtype: :class:`numpy.ndarray`
        """

        return self._obb

    @property
    @_check_types.do
    def aabb(self) -> np.ndarray:
        """
        Axis aligned bounding box of the object.

        :returns: ``(2, 3)`` array of the minimum and maximum corners.
        :rtype: :class:`numpy.ndarray`
        """

        return self._aabb

    @_check_types.do
    def get_bounds(self) -> tuple[float, float, float, float] | None:
        """
        Get the world space footprint of the object on the X/Z plane.

        It comes from the AABB every mesh backed object already computes, so it works
        for any such subclass.

        :returns: ``(min_x, min_z, max_x, max_z)``, or None without an AABB.
        :rtype: tuple[float, float, float, float] | None
        """

        if self._aabb is None:
            return None

        (min_x, _, min_z), (max_x, _, max_z) = self._aabb
        return float(min_x), float(min_z), float(max_x), float(max_z)

    @property
    @_check_types.do
    def is_in_view(self) -> bool:
        """
        Whether this object was drawn in its own view's current pass.

        Read from that view's pools (the same ones that hold its bounds), not from
        camera geometry.

        :returns: True when the object's AABB slot is marked visible.
        :rtype: bool
        """

        return self._aabb_manager.is_visible(self._aabb_index)

    @property
    @_check_types.do
    def is_selected(self) -> bool:
        """
        Whether the object is selected.

        :returns: True when selected.
        :rtype: bool
        """

        return self._is_selected

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Select or deselect the object and swap its material to match.

        Deselecting also deletes an armed handler and clears it from the canvas. An
        armed handler (mainly the rotation gizmo) only renders while its object is
        selected, so leaving it armed made it invisible but still live: it kept
        swallowing clicks over its ring area and reappeared the next time the object
        was selected.

        :param flag: True to select.
        :type flag: bool
        """

        if flag:
            self._material = self._selected_material
        else:
            self._material = self._unselected_material

            # An armed handler (the rotation gizmo, mainly) only renders
            # while its object is selected, so leaving it armed after a
            # deselect makes it invisible but still live -- it kept
            # swallowing clicks over its own ring area (nothing under it
            # could be selected or dragged) and reappeared the next time
            # this object was selected.
            if self._active_handler is not None:
                self._active_handler.delete()
                self._active_handler = None

                canvas = self.editor.editor
                if canvas.active_handler_obj is self:
                    canvas.active_handler_obj = None

        if self._material is None:
            self._is_opaque[0] = 1
        else:
            self._is_opaque[0] = int(self._material.is_opaque)

        self._is_selected = flag

    @_check_types.do
    def delete(self) -> None:
        """
        Delete the whole part this view belongs to.

        The call is forwarded to the parent facade, where row deletion and canvas
        deregistration are handled once and centrally. View local teardown belongs in
        :meth:`_delete`.
        """

        self.parent.delete()

    @_check_types.do
    def _delete(self) -> None:
        """
        Tear down this view: drop its handler, free its boxes and redraw.

        Subclasses extend this for any object specific teardown.
        """

        if self._active_handler is not None:
            self._active_handler.delete()
            self._active_handler = None

        self._release_bounds()
        self.editor.Refresh()

    @property
    @_check_types.do
    def material(self) -> _materials.GLMaterial:
        """
        The GL material the object is currently drawn with.

        :returns: The selected material while selected, otherwise the current one.
        :rtype: :class:`~harness_designer.gl.materials.material.GLMaterial`
        """

        if self._is_selected:
            return self._selected_material

        return self._material

    @property
    @_check_types.do
    def is_opaque(self) -> np.ndarray:
        """
        Opacity flag of the material the object is drawn with.

        :returns: A one element ``uint8`` array, 1 when fully opaque.
        :rtype: :class:`numpy.ndarray`
        """

        return self._is_opaque

    @_check_types.do
    def get_context_menu(self):  # NOQA
        """
        Get the right click menu of the object. The base has none.

        :returns: None.
        :rtype: None
        """

        return None

    @property
    @_check_types.do
    def is_visible(self) -> bool:
        """
        Whether the object is shown in its view.

        :returns: True when visible.
        :rtype: bool

        :raises NotImplementedError: Always, in this class.
        """

        raise NotImplementedError

    @is_visible.setter
    @_check_types.do
    def is_visible(self, value: bool) -> None:
        """
        Show or hide the object in its view.

        :param value: True to show the object.
        :type value: bool

        :raises NotImplementedError: Always, in this class.
        """

        raise NotImplementedError

    @_check_types.do
    def touching_budgets(self) -> list[tuple[float, float, float]]:
        """
        Get the length budgets that limit how far this object can be moved.

        Only the peg board enforces such a thing (see
        ``objects_pegboard.chain_edges``). The default is no constraints. The peg
        board object types that sit on a wire or bundle chain override it (anchors
        touching one end, wire and bundle layout waypoints touching two), and a drag
        handler clamps its candidate position against every entry independently,
        never moving anything else (nothing pulls the things at the other ends).

        It exists on every object in every view.

        :returns: One ``(neighbor_x, neighbor_z, max_length_mm)`` per budget.
        :rtype: list[tuple[float, float, float]]
        """

        return []

    @_check_types.do
    def can_drag(self) -> bool:
        """
        Whether this object can currently be dragged with the mouse in this view.

        The default is True whenever the object has a position. Override it to reject
        dragging for an object type or view (a seal can never be moved by mouse), or
        to gate on runtime state (a terminal seated in a cavity). Canvas level drag
        dispatch calls it unconditionally on every object.

        :returns: True when the object can be dragged.
        :rtype: bool
        """

        return self._position is not None

    @_check_types.do
    def drag(self, delta: _point.Point) -> None:
        """
        Apply a world space drag step.

        The default translates the object's own position. Override it for movement
        that is not a plain translation (a splice, wire marker or service loop that
        must follow along a wire). Callers are expected to check :meth:`can_drag`
        first, but calling this is always safe.

        :param delta: World space distance to move this step.
        :type delta: :class:`~harness_designer.geometry.point.Point`
        """

        if self._position is not None:
            self._position += delta

    @_check_types.do
    def can_rotate(self) -> bool:
        """
        Whether this object can be rotated with the rotation ring gizmo.

        The default is True whenever the object has an angle. Override it to reject
        rotation for an object type or view, or to gate on runtime state, the same
        way as :meth:`can_drag`. It exists on every object in every view.

        :returns: True when the object can be rotated.
        :rtype: bool
        """

        return self._angle is not None

    @_check_types.do
    def rotate(self, axis: str, value: float) -> None:
        """
        Set one Euler axis of the object's angle from a rotation drag.

        The default writes straight to the live
        :class:`~harness_designer.geometry.angle.angle.Angle`, whose bound callbacks
        handle the database write, cascades and geometry refresh. Override it (along
        with :meth:`can_rotate`, so the gizmo is never offered) where rotation does
        not work that way. Nothing happens for an object without an angle.

        :param axis: ``'x'``, ``'y'`` or ``'z'``.
        :type axis: str

        :param value: New Euler value in degrees.
        :type value: float

        :raises ValueError: If *axis* is not one of the three.
        """

        if self._angle is not None:
            if axis == 'x':
                self._angle.x = value
            elif axis == 'y':
                self._angle.y = value
            elif axis == 'z':
                self._angle.z = value
            else:
                raise ValueError(f'unknown axis {axis!r}')

    # ------------------------------------------------------------------
    # Add/drag/rotation dispatch entry point
    # ------------------------------------------------------------------

    _active_handler = None

    # Set alongside _active_handler whenever a RIGHT_DOWN arms a fresh
    # RotationRings (see e.g. Base3D.handle_interaction), and consumed by
    # the very next RIGHT_UP: that release belongs to the same click that
    # just armed the gizmo, not a later, separate click meant to toggle
    # it off, and the two are otherwise indistinguishable -- both are a
    # plain RIGHT_UP with had_motion False. Without this, the arming
    # click's own release would immediately close the gizmo it just
    # opened.
    _rotation_just_armed = False

    # Set when a LEFT_DOWN lands on an armed RotationRings but misses every
    # part of it (no torus, no protractor band, no outer tick), and read by
    # the matching LEFT_UP: a plain click (no motion) on open space or on
    # another object closes the gizmo, while a left-drag is the camera's own
    # pan/tilt and has to leave it up. The decision can't be made on the
    # press, since a press and the start of a drag look identical there.
    _rotation_click_missed = False

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Handle a mouse event for this object; the base handles none.

        ``MouseHandlerBase`` calls this on whichever view object is already armed
        (``canvas.active_handler_obj``) or was just picked, for every mouse event on
        the object's own canvas. View classes that support dragging, rotating or
        adding override it to build and arm their own handler on
        ``_active_handler`` and forward the event to it. Behaviour shared by several
        object types of one view belongs on that view's base class.

        Callers never need to know which kind of handler is active, or whether one is
        about to become active on this call, because add, drag and rotation handlers
        share this call signature.

        :param last_pos: Mouse position of the previous event, in canvas pixels.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Mouse position of this event, in canvas pixels.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: True when the mouse moved while the button was held.
        :type had_motion: bool

        :param interaction_type: Which button action happened.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the pointer, or None.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` |
                              None

        :returns: True when a handler consumed the event, so the caller stops its
                  default processing. Always False here.
        :rtype: bool
        """

        return False

    @_check_types.do
    def handle_wheel(self, mouse_pos: _point.Point, qt_wheel_event: '_event_records.WheelEvent', clicked_object: _Union["_ObjectBase", None]) -> bool:
        """
        Handle a mouse wheel event for this object; the base handles none.

        ``MouseHandlerBase.on_mouse_wheel`` calls this on the armed or freshly picked
        view object. It is separate from :meth:`handle_interaction` because a wheel
        event carries a delta (and pixel delta, angle delta, phase, source and
        modifiers for a listener that wants to forward the real event) that the fixed
        signature of that method has no room for. That is why the event is passed
        whole and not reduced to +1 / -1 as the default camera zoom does.

        :param mouse_pos: Cursor position in canvas local pixels.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param qt_wheel_event: A copy of the Qt wheel event (the Qt event itself is
                               gone once its handler has returned).
                               ``qt_wheel_event.to_qt(local_pos, global_pos)`` builds
                               a new Qt event to send on.
        :type qt_wheel_event: :class:`~harness_designer.event_records.WheelEvent`

        :param clicked_object: Freshly picked facade at *mouse_pos*, or None.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` |
                              None

        :returns: True when the event was consumed, so the caller skips the camera
                  zoom. Always False here.
        :rtype: bool
        """

        return False

    @property
    @_check_types.do
    def is_handler_active(self) -> bool:
        """
        Whether this view object still has a live handler.

        ``MouseHandlerBase`` reads it right after :meth:`handle_interaction` returned
        True, to decide whether to clear ``canvas.active_handler_obj`` (the handler
        finished or cancelled itself during that call) or to leave it pointing here
        for the next event.

        :returns: True when a handler is armed.
        :rtype: bool
        """

        return self._active_handler is not None

    @property
    @_check_types.do
    def placement_position(self) -> _point.Point | None:
        """
        The point a placement or drag armed on this view is moving.

        :returns: The point, or ``None`` when nothing is being placed or dragged
                  here.
        :rtype: :class:`~harness_designer.geometry.point.Point` or None
        """

        handlers = (_add_handler_base.AddHandlerBase, _drag_handler_base.DragHandlerBase)

        if isinstance(self._active_handler, handlers):
            return self._active_handler.placement_position

        return None

    @_check_types.do
    def _draw_position(self) -> _point.Point:
        """
        Where the mesh is drawn, picked and bounded.

        A view whose mesh is not centred on its position overrides this. It must not
        change ``_position`` to do the same: drawing and picking run on different
        threads.

        :returns: The position.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._position

    @_check_types.do
    def _render_geometry(self, program: _Union["_shader_program.FacesProgram", "_shader_program.EdgesProgram", "_shader_program.VerticesProgram", "_shader_program.TextureProgram", "_shader_program.InkProgram"]) -> None:
        """
        Draw the object's mesh with the given shader program.

        :meth:`render` calls it for each pass. The position, angle, scale and smooth
        flag are handed to the VBO handler's own ``render``, which sets the uniforms
        itself (a compound handler such as
        :class:`~harness_designer.shapes.text.Text` derives its per piece values from
        this one transform). The handler may substitute the angle through its
        ``render_angle``. Nothing is drawn without a mesh.

        :param program: The active shader program of the current pass.
        :type program: :class:`~harness_designer.gl.shaders.program.FacesProgram` |
                       :class:`~harness_designer.gl.shaders.program.EdgesProgram` |
                       :class:`~harness_designer.gl.shaders.program.VerticesProgram` |
                       :class:`~harness_designer.gl.shaders.program.TextureProgram`
        """

        if self._vbo is None:
            return

        angle = self._vbo.render_angle(self._angle)

        self._vbo.render(
            program, self._draw_position(), angle, self._scale, self.smooth)

    @_check_types.do
    def render_selected_overlay(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the selection overlay of this object; the base draws nothing.

        ``Base3D`` overrides it with the debug overlay (AABB and OBB boxes, floor
        projection and so on).

        It is not called from :meth:`render`. The canvas calls it once per frame as
        the very last thing drawn, after the floor, because the translucent fill can
        only blend over things already in the color buffer, and :meth:`render` always
        runs before the floor.

        :param shaders: The canvas's compiled shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        pass

    @_check_types.do
    def render_handler(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the armed add, drag or rotation handler; the base draws nothing.

        :param shaders: The canvas's compiled shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        pass

    @_check_types.do
    def try_pick_cavity(self, x: int, y: int) -> _Union["_cavity3d.Cavity", None]:
        """
        Find the cavity of this object under a pixel; the base has none.

        Only the 3D housing view overrides it. The mouse handler calls it on a
        selected housing to resolve a click to one of its cavities.

        :param x: Horizontal pixel position in the canvas.
        :type x: int

        :param y: Vertical pixel position in the canvas.
        :type y: int

        :returns: The cavity view that was hit, or None. Always None here.
        :rtype: :class:`~harness_designer.objects.objects_3d.cavity.Cavity` | None
        """

        return None

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the object's faces, edges, normals and vertices passes.

        The boxes are recomputed first when the VBO handler reports itself dirty, and
        the object's box slots are marked visible for this frame. Which passes run is
        set by the ``debug.rendering3d`` configuration.

        A hidden object draws nothing, except that a hidden snap probe is still marked
        visible: picking only considers slots marked visible this frame, so without
        that the probe could not be picked.

        :param shaders: This canvas's own shader programs (``faces``, ``edges``,
                        ``vertices`` and so on), handed down from the canvas.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        if not self.is_visible:
            # An invisible snap probe (PseudoPJTWireLayout.is_snap_probe)
            # never draws, but still has to be a valid ray-cast candidate
            # -- gl.object_picker.find_object's hit_test only considers
            # slots marked visible this frame, and that's normally only
            # ever set by the draw calls below, which a hidden object
            # never reaches. Mark it here instead, without drawing
            # anything, so the probe stays pickable.
            try:
                is_snap_probe = self.db_obj.is_snap_probe  # NOQA
            except AttributeError:
                is_snap_probe = False

            if is_snap_probe and self._vbo is not None:
                self._aabb_manager.mark_visible(self._aabb_index)
                self._obb_manager.mark_visible(self._obb_index)

            return

        if self._vbo is None:
            return

        if self._vbo.is_dirty:
            self._compute_aabb()
            self._compute_obb()

        self._aabb_manager.mark_visible(self._aabb_index)
        self._obb_manager.mark_visible(self._obb_index)

        if _debug_config.draw_faces:
            with shaders.faces:
                self.material.set(shaders.faces)
                self._render_geometry(shaders.faces)

        if _debug_config.draw_edges:
            material_color = self.material.diffuse[:3]  # Get RGB

            # Calculate perceived brightness using standard luminance formula
            # Human eye perceives green more than red, and red more than blue
            luminance = (0.299 * material_color[0] +
                         0.587 * material_color[1] +
                         0.114 * material_color[2])

            if luminance < _debug_config.edge_luminance_threshold:
                e_color = list(_debug_config.edge_color_dark) + [1.0]
            else:
                e_color = list(_debug_config.edge_color_light) + [1.0]

            with shaders.edges:
                material = _materials.Metallic(_color.Color(*e_color))
                material.set(shaders.edges)

                shaders.edges.render_mode = 0

                self._render_geometry(shaders.edges)

        if _debug_config.draw_normals:
            p1, p2 = self.aabb
            width = abs(p2[0] - p1[0])
            height = abs(p2[1] - p1[1])
            depth = abs(p2[2] - p1[2])
            smallest_dimension = min(width, height, depth)
            dynamic_normal_length = smallest_dimension / 10.0

            with shaders.edges:
                color = list(_debug_config.normals_color) + [1.0]
                material = _materials.Glowing(_color.Color(*color))
                material.set(shaders.edges)

                shaders.edges.render_mode = 1
                shaders.edges.normal_length = dynamic_normal_length

                self._render_geometry(shaders.edges)

        if _debug_config.draw_vertices:
            with shaders.vertices:
                shaders.vertices.color = list(_debug_config.vertices_color)  # Red vertices

                self._render_geometry(shaders.vertices)

