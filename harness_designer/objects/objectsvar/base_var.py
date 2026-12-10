# © 2025-2026 Kevin G. Schlosser

from typing import TYPE_CHECKING, Union as _Union

import numpy as np

from ... import color as _color
from ...geometry import point as _point
from ...geometry import angle as _angle
from ... import config as _config
from ...gl import materials as _materials
from ... import utils as _utils
from ...gl import vbo as _vbo_base
from ...gl.canvas_base import interaction as _interaction
from ...shapes import text as _text
from ... import check_types as _check_types
from ... import bounds as _bounds
from ...crash_dump import Attr, capturable

if TYPE_CHECKING:
    from ... import event_records as _event_records
    from ...database import project_db as _project_db
    from ...database.global_db import bases as _glb_bases
    from ..objects_3d import cavity as _cavity3d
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
                 vbo: _vbo_base.VBOHandlerBase | _text.Text | None,
                 angle: _angle.Angle | None, position: _point.Point | None,
                 scale: _point.Point | None, material: _materials.GLMaterial | None):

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
        self._smooth = self.db_obj.smooth  # NOQA

    @property
    @_check_types.do
    def smooth(self) -> bool:
        if self._smooth is None:
            return True

        return self._smooth

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        self._smooth = value

        try:
            self.db_obj.smooth = value
        except AttributeError:
            pass

    @property
    @_check_types.do
    def _selected_color(self) -> _color.Color:
        raise NotImplementedError

    @property
    @_check_types.do
    def selected_material(self) -> _materials.GLMaterial:
        """This object's own "selected" material -- exposed publicly so
        other objects can identify() themselves with it (e.g. a Wire
        showing its own WireLayouts in the selected color while the
        layouts themselves aren't the true selection; see
        objects.wire.Wire.set_selected)."""
        return self._selected_material

    @property
    @_check_types.do
    def vbo(self):
        return self._vbo

    @property
    @_check_types.do
    def editor(self) -> _Union["_editor_3d.Editor3D", "_editor_schematic.EditorSchematic", "_editor_pegboard.EditorPegboard"]:
        raise NotImplementedError

    @_check_types.do
    def _is_visible_callback(self, *_, **__) -> None:
        raise NotImplementedError

    @_check_types.do
    def _release_bounds(self) -> None:
        """Hand this object's AABB/OBB slots back to their pools -- called
        once, from each view's ``_delete``. Without it a deleted object's
        last box stays in the pool and keeps satisfying hit tests and
        wire-routing obstacle queries.

        Any later ``_compute_*`` is blocked by ``_is_deleted`` (see
        below), so nothing writes into a slot after it may have been
        reused by another object.
        """
        self._is_deleted = True

        if self._aabb_manager is None or self._obb_manager is None:
            # __init__ bailed out before the managers/slots were set up.
            return

        self._aabb_manager.release(self._aabb_index)
        self._obb_manager.release(self._obb_index)

    @_check_types.do
    def _compute_obb(self) -> None:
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
        obb = local_obb + self._position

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
        corners += self._position.as_numpy

        aabb = _utils.adjust_aabb(corners)
        self._aabb[:] = aabb

    @_check_types.do
    def hit_test_step1(self, ray_origin: np.ndarray, ray_direction: np.ndarray) -> bool:
        """
        Stage 1: Test against cached AABB

        Super fast - just uses pre-calculated bbox_min/max
        """
        inv_dir = 1.0 / (ray_direction + 1e-8)
        t = (self._aabb - ray_origin) * inv_dir
        tmin = np.minimum(t[0], t[1])
        tmax = np.maximum(t[0], t[1])

        return np.min(tmax) >= max(0, np.max(tmin))

    @_check_types.do
    def hit_test_step2(self, ray_origin: np.ndarray, ray_direction: np.ndarray) -> bool:
        """
        Stage 2: Test against cached OBB

        Fast - uses pre-calculated rotation_inverse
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
    def hit_test_step3(self, ray_origin: np.ndarray, ray_dir: np.ndarray) -> bool:
        """
        Stage 3: Vectorized ray-mesh intersection

        Uses NumPy broadcasting to test ray against ALL triangles at once
        Much faster than looping through triangles one by one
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

        ray_object = ray_origin - self._position

        vertices = (self._vbo.vertices.reshape(-1, 3) * self._scale) @ self._angle

        if len(vertices) % 3:
            return False

        verts = vertices.reshape(-1, 3, 3)

        # Vectorized ray-triangle intersection
        hit = self._ray_triangles_intersect_vectorized(ray_object, ray_dir, verts)

        return hit

    @staticmethod
    @_check_types.do
    def _ray_triangles_intersect_vectorized(
        ray_origin: np.ndarray, ray_dir: np.ndarray, vertices: np.ndarray,
        max_t: float | None = None) -> bool:  # NOQA

        """
        Vectorized Möller-Trumbore ray-triangle intersection

        Tests ray against MANY triangles at once using NumPy broadcasting

        Args:
            ray_origin: (3,) array
            ray_dir: (3,) array
            vertices: (N, 3, 3) array - N triangles, each with 3 vertices of 3 coords
            max_t: optional upper bound on the hit distance -- pass the
                edge's own length (with ray_dir as the unnormalized edge
                vector, i.e. t=1 reaches the far endpoint) to test a finite
                segment instead of an infinite ray. None (default) preserves
                the original unbounded-ray behavior used for picking.

        Returns:
            True if the ray hits any of the triangles, otherwise False.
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

        Handler classes use this to highlight objects compatible with
        whatever is currently being added/placed (see e.g.
        handlers.bundle_handler._highlight_compatible_wires), and
        objects.wire.Wire.set_selected uses it to show a wire's own
        WireLayouts in the selected color while the layouts themselves
        aren't the true selection (mainframe only ever tracks one true
        selected object at a time).

        An object is only ever identified with one material or the
        other, never both -- passing a new one simply replaces whatever
        is currently showing, independent of is_selected; passing None
        clears the override and falls back to whatever is_selected
        would normally show (see set_selected, whose own _material/
        _is_opaque assignment this mirrors).

        :param material: The material to display this object as, or
            None to clear the override.
        :type material: :class:`_materials.GLMaterial` | None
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
        Update the position.

        Internal Use.

        A pure position change never touches rotation or scale, so
        whatever rotation is already baked into ``_obb``/``_aabb`` --
        this object's own real angle, or (for a camera-tracking
        ``shapes.text.Text``) its own live billboard angle, entirely
        unknown to this class and not something it needs to know about
        -- stays exactly as valid as it already was. Translating the
        existing box by the same delta this position just moved by is
        mathematically identical to (and far cheaper than) rebuilding it
        from scratch via ``_compute_obb``/``_compute_aabb``'s own
        rotation-matrix multiply -- those two are still used for a real
        angle/scale change, where a fresh rebuild is unavoidable.

        :type position: :class:`_point.Point`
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
        Update the angle.

        Internal Use.

        :type angle: :class:`_angle.Angle`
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
        Update the scale.

        Internal Use.

        :type scale: :class:`_point.Point`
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
        Get the position.

        :rtype: :class:`_point.Point`
        """
        return self._position

    @position.setter
    @_check_types.do
    def position(self, value: _point.Point) -> None:
        """
        Set the position.

        This is added so a left hand operator (+=, -=, etc...) is able to be used.

        :type value: :class:`_point.Point`
        :raises AttributeError: Raised when the operation cannot be completed.
        """

        if value is not self._position:
            raise AttributeError('Position is only able to be modified not set')

        self._position = value

    @property
    @_check_types.do
    def angle(self) -> _angle.Angle:
        """
        Get the angle.

        :rtype: :class:`_angle.Angle`
        """

        return self._angle

    @angle.setter
    @_check_types.do
    def angle(self, value: _angle.Angle) -> None:
        """
        Set the angle.

        This is added so a left hand operator (+=, -=, etc...) is able to be used.

        :type value: :class:`_angle.Angle`
        :raises AttributeError: Raised when the operation cannot be completed.
        """

        if value is not self._angle:
            raise AttributeError('Angle is only able to be modified not set')

        self._angle = value

    @property
    @_check_types.do
    def scale(self) -> _point.Point:
        """
        Get the scale.

        :rtype: :class:`_point.Point`
        """

        return self._scale

    @scale.setter
    @_check_types.do
    def scale(self, value: _point.Point) -> None:
        """
        Set the scale.

        This is added so a left hand operator (+=, -=, etc...) is able to be used.

        :type value: :class:`_point.Point`
        :raises AttributeError: Raised when the operation cannot be completed.
        """

        if value is not self._scale:
            raise AttributeError('Scale is only able to be modified not set')

        self._scale = value

    @property
    @_check_types.do
    def obb(self) -> np.ndarray:
        """
        Return the OBB.

        :rtype: :class:`np.ndarray`
        """

        return self._obb

    @property
    @_check_types.do
    def aabb(self) -> np.ndarray:
        """
        Return the AABB.

        :rtype: :class:`np.ndarray`
        """

        return self._aabb

    @_check_types.do
    def get_bounds(self) -> tuple[float, float, float, float] | None:
        """
        Get the world-space bounding box from the OBB/AABB ``BaseVar``
        already computes for any VBO-backed object -- generic for every
        such subclass (Housing2D, Cavity2D, Terminal2D, ...); legacy
        (``vbo is None``) subclasses have no ``_aabb`` and fall through
        to ``None``.

        Returns:
            tuple: (min_x, min_z, max_x, max_z) or None
        """
        if self._aabb is None:
            return None

        (min_x, _, min_z), (max_x, _, max_z) = self._aabb
        return float(min_x), float(min_z), float(max_x), float(max_z)

    @property
    @_check_types.do
    def is_in_view(self) -> bool:
        """Whether this object was drawn in its own view's current pass.

        Read from that view's pools (the same ones that hold its bounds), not
        from camera geometry.
        """
        return self._aabb_manager.is_visible(self._aabb_index)

    @property
    @_check_types.do
    def is_selected(self) -> bool:
        """
        Get if the object is selected.

        :returns: True if selected else False
        :rtype: bool
        """

        return self._is_selected

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Set if the object is selected.

        :param flag: True if selected else False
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
        Execute the delete operation.

        Row deletion and canvas de-registration are handled once, centrally,
        by :meth:`ObjectBase.delete`. Subclasses override this as their hook
        for view-local teardown.
        """

        self.parent.delete()

    @_check_types.do
    def _delete(self) -> None:
        """
        Any object specific taredown should occur in this function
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
        Gets the current GL material being used

        :rtype: `_materials.GLMaterial`
        """

        if self._is_selected:
            return self._selected_material

        return self._material

    @property
    @_check_types.do
    def is_opaque(self) -> np.ndarray:
        """
        Get the objects opacity

        :returns: True if object is 100% opaque
        :rtype: `np.ndarray`
        """

        return self._is_opaque

    @_check_types.do
    def get_context_menu(self):  # NOQA
        """
        Get the context menu.

        :returns: Context menu or None
        """

        return None

    @property
    @_check_types.do
    def is_visible(self) -> bool:
        """
        Get object visibility

        :rtype: bool
        """

        raise NotImplementedError

    @is_visible.setter
    @_check_types.do
    def is_visible(self, value: bool) -> None:
        """
        Set object visibility.

        :type value: bool
        """

        raise NotImplementedError

    @_check_types.do
    def touching_budgets(self) -> list[tuple[float, float, float]]:
        """
        Return every ``(neighbor_x, neighbor_z, max_length_mm)`` length
        budget constraining how far this object can move, in whichever
        view enforces such a thing (currently only the peg-board view --
        see ``objects.objects_pegboard.chain_edges``).

        Default: no constraints. Overridden by whichever peg-board object
        types actually sit on a wire/bundle chain (anchors touching one
        end, wire-layout/bundle-layout waypoints touching two) -- a
        drag handler clamps its candidate position against every entry
        this returns, independently, never moving anything else (see
        ``drag_handlers.editor_pegboard``'s "it will not pull the things
        that are at the other ends" rule).

        Guaranteed to exist on every object in every view.

        :rtype: list[tuple[float, float, float]]
        """
        return []

    @_check_types.do
    def can_drag(self) -> bool:
        """
        Return whether this object can currently be dragged via the mouse
        in this view.

        Default: True whenever this object has a real position (a
        rendering-presence-only object with ``position is None`` can
        never be dragged). Override to reject dragging outright for a
        specific object type/view (return False -- e.g. a seal, which
        can never be moved by mouse in any view), or to gate on runtime
        state (e.g. a terminal currently seated in a cavity).

        Guaranteed to exist on every object in every view -- canvas-level
        drag dispatch calls this unconditionally, never checking
        ``hasattr``/type first.

        :rtype: bool
        """
        return self._position is not None

    @_check_types.do
    def drag(self, delta: _point.Point) -> None:
        """
        Apply a world-space drag *delta*.

        Default: translate this object's own position directly
        (``self._position += delta``). Override for object-specific
        movement that isn't a plain translation (e.g. a splice/wire-
        marker/wire-service-loop that must follow along a wire instead
        of moving freely -- see the object-type drag rules), or make
        this a no-op when :meth:`can_drag` returns False for this
        type/view combination (the default no-op below already covers
        that case as long as :meth:`can_drag` is also overridden to
        match -- callers are expected to check :meth:`can_drag` first,
        but this stays safe to call unconditionally regardless).

        :param delta: World-space delta to apply this frame.
        :type delta: :class:`_point.Point`
        """
        if self._position is not None:
            self._position += delta

    @_check_types.do
    def can_rotate(self) -> bool:
        """
        Return whether this object can currently be rotated via the
        rotation-ring gizmo in this view.

        Default: True whenever this object has a real angle. Override to
        reject rotation outright for a specific object type/view, or to
        gate on runtime state, mirroring :meth:`can_drag`.

        Guaranteed to exist on every object in every view.

        :rtype: bool
        """
        return self._angle is not None

    @_check_types.do
    def rotate(self, axis: str, value: float) -> None:
        """
        Apply a rotation-drag angle *value* (degrees) to Euler *axis*.

        Default: write straight through to the live
        :class:`~harness_designer.geometry.angle.Angle` (``setattr``) --
        its own bound callbacks already handle everything else (DB
        write, cascades, geometry refresh). Override as a no-op (or to
        reject/clamp) when this view/type combination doesn't support
        rotation the way the generic default assumes -- pair with a
        matching :meth:`can_rotate` override so the gizmo is never even
        offered in the first place.

        :param axis: ``'x'``, ``'y'`` or ``'z'``.
        :type axis: str
        :param value: New Euler value in degrees.
        :type value: float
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
        """Entry point ``MouseHandlerBase`` calls on whichever view object
        is either already armed (``canvas.active_handler_obj``) or was just
        freshly picked, for every mouse event on this object's own canvas.

        Default: always ``False`` -- no handler applies. Every view class
        that supports being dragged/rotated/added overrides this outright
        (not by overriding some smaller decision hook) to decide, given
        *interaction_type*/*clicked_object*, whether to construct and arm
        its own handler on :attr:`_active_handler`, then forward the event
        to it. Where the same behavior genuinely applies to several object
        types in one view (e.g. plain single-position dragging), that
        shared implementation belongs on that view's own base class
        (``Base3D``/``BaseSchematic``/``BasePegboard``) instead of being
        repeated per type -- only object types needing bespoke handling
        (e.g. Wire's path-constrained drag) override it again on top of
        that.

        Callers never need to know which kind of handler (add/drag/
        rotation) is active, or whether one is active at all here versus
        about to become active on this exact call -- add/drag/rotation
        handlers all share this same call signature, so this method just
        forwards to whatever :attr:`_active_handler` turns out to be.

        :returns: True if this call was consumed by a handler (armed just
            now or already active) -- the caller stops further default
            processing for this event. False otherwise.
        """
        return False

    @_check_types.do
    def handle_wheel(self, mouse_pos: _point.Point, qt_wheel_event: '_event_records.WheelEvent', clicked_object: _Union["_ObjectBase", None]) -> bool:
        """Entry point ``MouseHandlerBase.on_mouse_wheel`` calls on
        whichever view object is either already armed
        (``canvas.active_handler_obj``) or was just freshly picked.

        Default: always ``False`` -- same "no-op unless overridden"
        contract as :meth:`handle_interaction`, kept as its own separate
        method rather than folded into that one: a wheel event carries a
        delta (and, for a listener that wants to forward the real event
        on rather than just a direction, the full pixelDelta/angleDelta/
        phase/source/modifiers too) that :meth:`handle_interaction`'s
        fixed 5-argument signature -- already overridden by every object
        type across all three canvases -- has no room for. Passing the
        raw Qt wheel event (rather than pre-reducing it to a +1/-1 the
        way the default camera-zoom handling does) keeps that full
        fidelity available to whatever DOES override this.

        :param mouse_pos: Cursor position in canvas-local pixels.
        :type mouse_pos: _point.Point
        :param qt_wheel_event: A copy of the Qt wheel event (the Qt event itself is gone once its handler
            has returned); ``qt_wheel_event.to_qt(local_pos, global_pos)`` builds a new Qt one to send on.
        :type qt_wheel_event: :class:`harness_designer.event_records.WheelEvent`
        :param clicked_object: The freshly picked facade at *mouse_pos*,
            or ``None``.
        :type clicked_object: UNKNOWN
        :returns: True if this call was consumed -- the caller stops
            further default processing (camera zoom) for this event.
            False otherwise.
        """
        return False

    @property
    @_check_types.do
    def is_handler_active(self) -> bool:
        """Whether this view object still has a live handler after the
        last :meth:`handle_interaction` call returned True.

        Checked by ``MouseHandlerBase`` immediately after a True return, to
        decide whether to clear ``canvas.active_handler_obj`` back to
        ``None`` (handler finished/cancelled itself during that same call)
        or leave it pointing here for the next event.
        """
        return self._active_handler is not None

    @_check_types.do
    def _render_geometry(self, program: _Union["_shader_program.FacesProgram", "_shader_program.EdgesProgram", "_shader_program.VerticesProgram", "_shader_program.TextureProgram"]) -> None:
        """Render the object geometry using the active shader program.

        Called by render() for each rendering pass (faces, edges, normals, vertices).
        This object's own transform (position/rotation/scale) and the
        program to set them on are handed straight to the VBO's own
        render() -- the VBO owns setting those uniforms (and, for a compound
        handler like shapes/text.py's Text, deriving whatever per-piece
        values it actually needs from this single transform) rather than
        this method setting them itself before an argument-less draw call.
        """

        if self._vbo is None:
            return

        angle = self._vbo.render_angle(self._angle)

        self._vbo.render(
            program, self._position, angle, self._scale, self.smooth)

    @_check_types.do
    def render_selected_overlay(self, shaders: "_shaders.ShaderProgram") -> None:
        """Draw this object's selection debug overlay (AABB/OBB boxes,
        floor projection, etc. -- see the ``Base3D`` override for the
        actual 3D implementation; the base default is a no-op for object
        hierarchies, e.g. schematic/pegboard, that don't have one).

        NOT called automatically from ``render()`` -- called directly,
        once per frame, by ``canvas_base.py::_render_selected_overlay``,
        deliberately as the very last thing drawn each frame (after the
        floor). See that method's own docstring for the full reasoning;
        in short, this overlay's translucent fill needs the floor (and
        every other object) already sitting in the color buffer for
        normal alpha blending to show them through it -- which folding
        this into ``render()``'s own ``if self.is_selected: ...`` tail
        call (the way it used to work) could never do, since ``render()``
        always runs before the floor, not after it.
        """
        pass

    @_check_types.do
    def render_handler(self, shaders: "_shaders.ShaderProgram") -> None:
        pass

    @_check_types.do
    def try_pick_cavity(self, x: int, y: int) -> _Union["_cavity3d.Cavity", None]:
        return None

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Execute the render operation.

        :param shaders: This canvas's own `ShaderProgram`, holding every
            compiled program (`.faces`/`.edges`/`.vertices`/etc.) -- handed
            down from the canvas rather than looked up here.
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

