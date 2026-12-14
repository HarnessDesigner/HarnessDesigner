# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a transition and its context menu.
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np
import math

from PySide6 import QtGui, QtWidgets

from . import base_pegboard as _base_pegboard
from ...shapes import cylinder as _cylinder
from ...shapes import sphere as _sphere
from ...gl import vbo as _vbo
from ...gl import materials as _materials
from ...geometry import point as _point
from ...geometry import angle as _angle
from ... import utils as _utils
from ... import ocp_ops as _ocp_ops
from ... import logger as _logger
from ... import check_types as _check_types
from ... import config as _config
from ...crash_dump import Attr, capturable, dump_property


if TYPE_CHECKING:
    from ...ui.editor_pegboard import editor_pegboard as _editor_pegboard
    from ...database.global_db import transition as _g_transition
    from ...database.global_db import transition_branch as _g_transition_branch
    from ...database.project_db import pjt_transition as _pjt_transition
    from ...database.project_db import pjt_transition_branch as _pjt_transition_branch
    from ...database.project_db import pjt_concentric as _pjt_concentric
    from .. import transition as _transition
    from ...gl.shaders import program as _shader_program


Config = _config.Config.editor_pegboard

_ZERO_ANGLE = _angle.Angle.from_euler(0.0, 0.0, 0.0)

# Part numbers whose bulb pieces have already been tried and failed to
# unite or mesh this session -- see _PegBody.
# _build_body_model. Kept in its own set (not imported from
# objects_3d.transition) per this file's own established convention of
# duplicating this apparatus rather than sharing it -- even though the
# ACTUAL pooled VBO the two views build (see _build_body_model's own
# vbo_id) is now the exact same one, deliberately, so a failure
# recorded by either view really does mean the same thing for both.
_FAILED_BODY_IDS: set[str] = set()


@_check_types.do
def _branch_direction(angle: "_angle.Angle") -> np.ndarray:
    """
    Get the unit direction a branch points in, from its catalog angle.

    Identical to ``objects_3d.transition._branch_direction``, and duplicated on
    purpose: the owner's steer (2026-09-27) is that this whole apparatus lives in
    each view's own file rather than being shared.

    :param angle: The branch's catalog angle.
    :type angle: :class:`~harness_designer.geometry.angle.Angle`

    :returns: The +X axis turned by the angle, normalized.
    :rtype: :class:`numpy.ndarray`
    """

    direction = np.array([1.0, 0.0, 0.0], dtype=np.float32) @ angle
    direction = np.asarray(direction, dtype=np.float32)
    norm = float(np.linalg.norm(direction))
    if norm > 1e-9:
        direction /= norm

    return direction


class _PegBranch:
    """
    Peg board counterpart of ``objects_3d.transition.Branch``.

    Holds one branch's cached geometry and its database row. It is not a pickable
    object of its own; :class:`Transition` owns all interaction with branches.

    Its local geometry is in the same catalog orientation as the 3D view's, with
    no peg board specific transform. The rotation that lays it correctly on the
    board comes from the database default of the transition's
    ``angle_pegboard`` / ``quat_pegboard`` (-90 degrees about X, see
    ``database/create_database/transitions.py``), and the board's rotation control
    only ever writes Y. The body mesh is pooled by id across both views, so the
    geometry here has to match ``Branch`` exactly.

    Public attributes:

    * idx: Catalog index of the branch.
    * catalog_branch: Catalog branch record.
    * db_obj: Project row of the branch, or None.
    * length, bulb_length, max_dia: Catalog dimensions.
    * diameter: Current diameter.
    * local_tip: Tip position in catalog space.
    * branch_start, branch_angle, branch_scale: World pose of the branch cylinder.
    * bulb_start, bulb_angle, bulb_end, bulb_scale: World pose of the bulb.
    * bulb_start_sphere, bulb_sphere_scale: Cap sphere at the start of a bulb that
                                            has its own offset.
    * tip_point: World position of the tip.
    """

    @_check_types.do
    def __init__(self, catalog_branch: "_g_transition_branch.TransitionBranch",
                 db_obj: _Union["_pjt_transition_branch.PJTTransitionBranch", None] = None):
        """
        Cache the branch's catalog geometry and seed its diameter.

        The diameter is the row's when it has one, else the catalog minimum.

        :param catalog_branch: Catalog branch record.
        :type catalog_branch: :class:`~harness_designer.database.global_db.transition_branch.TransitionBranch`

        :param db_obj: Project row of the branch, None for a preview.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch` | None
        """

        self.idx = catalog_branch.idx
        self.catalog_branch = catalog_branch
        self.db_obj = db_obj

        self.length = catalog_branch.length
        self.bulb_length = catalog_branch.bulb_length
        self.max_dia = catalog_branch.max_dia

        self._local_offset = catalog_branch.offset.copy()
        self._local_direction = _branch_direction(catalog_branch.angle)

        bulb_offset = catalog_branch.bulb_offset
        # `is not None` is the right (and only) check -- see
        # objects_3d.transition.Branch.__init__'s own comment on why a
        # stored `[0, 0, 0]` is NOT the same thing as NULL.
        self._has_own_bulb_offset = bool(self.bulb_length and bulb_offset is not None)

        if self._has_own_bulb_offset:
            self._local_bulb_offset = bulb_offset.copy()
        else:
            self._local_bulb_offset = None

        self.local_tip = _point.Point(*(
            self._local_offset.as_numpy + self._local_direction * self.length).tolist())

        self._use_body_model = False

        self.diameter: float | None = None
        self.branch_scale: _point.Point | None = None
        self.bulb_scale: _point.Point | None = None
        self.bulb_sphere_scale: _point.Point | None = None

        self._position: "_point.Point" = _point.Point(0.0, 0.0, 0.0)
        self._angle: "_angle.Angle" = _angle.Angle.from_euler(0.0, 0.0, 0.0)
        self.branch_start: _point.Point | None = None
        self.branch_angle: _angle.Angle | None = None
        self.tip_point: _point.Point | None = None
        self.bulb_start: _point.Point | None = None
        self.bulb_angle: _angle.Angle | None = None
        self.bulb_end: _point.Point | None = None
        self.bulb_start_sphere: _point.Point | None = None

        if db_obj is not None and db_obj.diameter is not None:
            seed_diameter = db_obj.diameter
        else:
            seed_diameter = catalog_branch.min_dia

        self.update_diameter(seed_diameter)

    @property
    @_check_types.do
    def min_diameter(self) -> float:
        """
        Smallest diameter the catalog branch fits.

        :returns: Minimum diameter.
        :rtype: float
        """

        return self.catalog_branch.min_dia

    @property
    @_check_types.do
    def max_diameter(self) -> float:
        """
        Largest diameter the catalog branch fits.

        :returns: Maximum diameter.
        :rtype: float
        """

        return self.catalog_branch.max_dia

    @_check_types.do
    def set_diameter(self, diameter: float) -> None:
        """
        Store a new diameter on the row and update the geometry.

        The row's ``diameter`` column is shared with the 3D view's
        ``Branch.set_diameter``.

        :param diameter: New diameter.
        :type diameter: float
        """

        if self.db_obj is not None:
            self.db_obj.diameter = diameter

        self.update_diameter(diameter)

    @_check_types.do
    def update_diameter(self, diameter: float) -> None:
        """
        Use a diameter and rebuild the world geometry, without saving it.

        :param diameter: New diameter.
        :type diameter: float
        """

        self.diameter = diameter

        if self.bulb_length:
            self.bulb_scale = _point.Point(self.max_dia, self.max_dia, self.bulb_length)
            self.bulb_sphere_scale = _point.Point(self.max_dia, self.max_dia, self.max_dia)
        else:
            self.bulb_scale = None
            self.bulb_sphere_scale = None

        self._refresh_world()

    @_check_types.do
    def use_body_model(self, value: bool) -> None:
        """
        Say whether the transition's body mesh draws this branch's bulb.

        While it does, the bulb is not drawn here and the branch cylinder starts where
        the bulb ends.

        :param value: True when the body mesh includes the bulb.
        :type value: bool
        """

        if value == self._use_body_model:
            return

        self._use_body_model = value
        self._refresh_world()

    @_check_types.do
    def update_position(self, position: "_point.Point") -> None:
        """
        Move the branch with its transition.

        :param position: World position of the transition.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        self._position = position
        self._refresh_world()

    @_check_types.do
    def update_angle(self, angle: "_angle.Angle") -> None:
        """
        Turn the branch with its transition.

        :param angle: World angle of the transition.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        self._angle = angle
        self._refresh_world()

    @_check_types.do
    def _refresh_world(self) -> None:
        """
        Recompute the world geometry from the local data, position and angle.

        It always starts again from the local data instead of composing two
        ``Angle`` objects (see ``objects_3d.transition.Branch._refresh_world``).
        """

        position = self._position
        angle = self._angle

        world_start = self._local_offset.copy()
        world_start @= angle
        world_start += position

        world_direction = self._local_direction @ angle
        world_direction = np.asarray(world_direction, dtype=np.float32)
        norm = float(np.linalg.norm(world_direction))
        if norm > 1e-9:
            world_direction /= norm

        self.branch_start = world_start
        self.branch_angle = _angle.Angle.from_direction(world_direction)
        self.branch_scale = _point.Point(self.diameter, self.diameter, self.length)

        self.tip_point = _point.Point(*(
            world_start.as_numpy + world_direction * self.length).tolist())

        if not self.bulb_length:
            self.bulb_start = None
            self.bulb_angle = None
            self.bulb_end = None
            self.bulb_start_sphere = None
            return

        self.bulb_angle = self.branch_angle

        # Identical to objects_3d.transition.Branch._refresh_world's own
        # cap_shift -- no peg-board-specific transform here (2026-09-29).
        r = math.radians(self.catalog_branch.angle.z)
        cap_shift = _point.Point(
            round(self.bulb_length * math.cos(r), 6),
            round(self.bulb_length * math.sin(r), 6), 0.0)

        if self._has_own_bulb_offset:
            world_bulb_start = self._local_bulb_offset.copy()
            world_bulb_start @= angle
            world_bulb_start += position

            world_other = cap_shift + self._local_bulb_offset
            world_other @= angle
            world_other += position

            self.bulb_start = world_bulb_start
            self.bulb_end = world_other
            self.bulb_start_sphere = world_bulb_start.copy()
        else:
            world_cap = cap_shift + self._local_offset
            world_cap @= angle
            world_cap += position

            self.bulb_start = world_start.copy()
            self.bulb_end = world_cap
            self.bulb_start_sphere = None

        if self._use_body_model:
            trimmed_length = self.length - float(
                np.dot(self.bulb_end.as_numpy - world_start.as_numpy, world_direction))
            trimmed_length = max(trimmed_length, 0.0)

            self.branch_start = self.bulb_end.copy()
            self.branch_scale = _point.Point(self.diameter, self.diameter, trimmed_length)

    @_check_types.do
    def render(self, program: "_shader_program.FacesProgram", smooth: bool | None) -> None:
        """
        Draw the branch cylinder, and its bulb when the body mesh does not.

        :param program: Active faces shader program.
        :type program: :class:`~harness_designer.gl.shaders.program.FacesProgram`

        :param smooth: True for smooth shading.
        :type smooth: bool | None
        """

        cyl = _cylinder.create_vbo()
        cyl.render(program, self.branch_start, self.branch_angle, self.branch_scale, smooth)

        if self._use_body_model:
            return

        if self.bulb_scale is not None:
            cyl.render(program, self.bulb_start, self.bulb_angle, self.bulb_scale, smooth)

            sph = _sphere.create_vbo()
            sph.render(program, self.bulb_end, _ZERO_ANGLE, self.bulb_sphere_scale, smooth)

            if self.bulb_start_sphere is not None:
                sph.render(program, self.bulb_start_sphere, _ZERO_ANGLE, self.bulb_sphere_scale, smooth)

    @_check_types.do
    def write_tip_to_db(self, force: bool = False) -> None:
        """
        Save the tip position to the branch row's peg board point.

        That is ``position_pegboard``, not ``position3d``, which is the 3D view's own
        point on the same row. Without ``force`` it is only written while the stored
        point is still at the origin.

        :param force: Overwrite a point that was already set.
        :type force: bool
        """

        if self.db_obj is None or self.tip_point is None:
            return

        pos = self.db_obj.position_pegboard
        if pos.as_float == (0.0, 0.0, 0.0) or force:
            with pos:
                pos.x = self.tip_point.x
                pos.y = self.tip_point.y
                pos.z = self.tip_point.z

    @_check_types.do
    def hit_test_sphere(self, point: "_point.Point") -> bool:
        """
        Test whether a point is inside the sphere at the branch tip.

        :param point: World position to test.
        :type point: :class:`~harness_designer.geometry.point.Point`

        :returns: True if within half a diameter of the tip.
        :rtype: bool
        """

        if self.tip_point is None:
            return False

        radius = self.diameter / 2.0
        dist_sq = float(np.sum((point.as_numpy - self.tip_point.as_numpy) ** 2))
        return dist_sq <= radius * radius

    @_check_types.do
    def bulb_spec(self) -> _ocp_ops.TransitionBulb | None:
        """
        Describe this branch's bulb for ``ocp_ops.build_transition_bulbs_mesh``.

        The values are in catalog space. This differs from
        ``objects_3d.transition.Branch.bulb_spec`` in one way: here the starting end
        always gets a cap sphere, there only a branch with a ``bulb_offset`` does.
        Both views pool the body mesh under the same VBO id (see
        :meth:`_PegBody._build_body_model`), so for a branch with no ``bulb_offset``
        whichever view builds a part number first decides whether that sphere is in it.

        :returns: The bulb description, or None when the branch has no bulb.
        :rtype: :class:`~harness_designer.ocp_ops.TransitionBulb` | None
        """

        branch = self.catalog_branch

        bulb_len = branch.bulb_length

        if not bulb_len:
            return None

        angle = branch.angle
        bulb_offset = branch.bulb_offset

        if bulb_offset is None:
            base = branch.offset
        else:
            base = bulb_offset

        r = math.radians(angle.z)
        far_center = _point.Point(round(bulb_len * math.cos(r), 6),
                                  round(bulb_len * math.sin(r), 6),
                                  0.0) + base

        return _ocp_ops.TransitionBulb(
            diameter=branch.max_dia, length=bulb_len, angle=angle.as_euler_float,
            origin=base.as_float, near_center=base.as_float, far_center=far_center.as_float)


class _PegBody:
    """
    A transition's whole body, used as the peg board view's ``_vbo``.

    The object is separate from the 3D view's ``_Body``: each branch draws from
    cached world values, not from the position and angle passed to the renderer,
    so one instance could only be placed correctly for one view. See
    ``TRANSITION_DESIGN.md``. The body mesh itself is shared with the 3D view
    through the VBO pool (see :meth:`_build_body_model`). There is no separate hub
    sphere (removed 2026-09-28, as in the 3D view; design doc sections 8.9 and
    8.11).

    Public attributes:

    * branches: One :class:`_PegBranch` per catalog branch.
    * local_aabb: Axis aligned bounds in catalog space.
    * local_obb: Corners of the bounding box in catalog space.
    * is_dirty: Always False.
    """

    is_dirty = False

    @_check_types.do
    def __init__(self, part: "_g_transition.Transition", branch_db_objs: list):
        """
        Build the branches, the body mesh and the local bounds.

        :param part: Catalog part of the transition.
        :type part: :class:`~harness_designer.database.global_db.transition.Transition`

        :param branch_db_objs: Branch rows indexed by catalog ``idx``, None where no
                               row exists.
        :type branch_db_objs: list
        """

        self.branches: list[_PegBranch] = []
        self._mesh: tuple[np.ndarray, int] | None = None
        self.local_aabb = np.zeros((2, 3), dtype=np.float32)
        self.local_obb = np.zeros((8, 3), dtype=np.float32)

        # The whole-transition "body" mesh -- see
        # objects_3d.transition._Body's own docstring -- pooled under
        # the EXACT SAME id the 3D view uses (part_number + ':transition'
        # -- see _build_body_model), since it's the exact same mesh in
        # the exact same (native/catalog) orientation; whichever view
        # builds it first, the other just resolves the same pool entry.
        self._body_vbo: _vbo.PooledVBOHandler | None = None

        self.rebuild(part, branch_db_objs)

    @_check_types.do
    def rebuild(self, part: "_g_transition.Transition", branch_db_objs: list) -> None:
        """
        Recreate the branches from the catalog part and the placed rows.

        These are this view's own branch objects, reading the same rows as the 3D
        view's.

        :param part: Catalog part of the transition.
        :type part: :class:`~harness_designer.database.global_db.transition.Transition`

        :param branch_db_objs: Branch rows indexed by catalog ``idx``; None where no
                               row exists, as for a preview.
        :type branch_db_objs: list
        """

        self.branches = []
        self._mesh = None

        for catalog_branch in part.branches:
            db_obj = branch_db_objs[catalog_branch.idx]
            self.branches.append(_PegBranch(catalog_branch, db_obj))

        self._build_body_model(part)

        self._compute_local_bounds()

    @_check_types.do
    def write_tips_to_db(self, force: bool = False) -> None:
        """
        Save every branch tip to its ``position_pegboard`` point.

        :param force: Overwrite points that were already set.
        :type force: bool
        """

        for branch in self.branches:
            branch.write_tip_to_db(force=force)

    @_check_types.do
    def _build_body_model(self, part: "_g_transition.Transition") -> None:
        """
        Get or build the pooled mesh that unites the branches' bulbs.

        The VBO id is exactly the 3D view's (``part_number + ':transition'``, with no
        peg board suffix) because VBOs are pooled for the whole application: the first
        view to load a part number builds the mesh, in catalog orientation, and the
        other finds it in the pool. The rotation that suits the board comes only from
        the angle the body is drawn with, never from the mesh.

        There is no check of solid validity or count (see
        ``objects_3d.transition._Body._build_body_model``). A part number that fails
        is remembered for the session and its branches draw their own bulbs.

        :param part: Catalog part of the transition.
        :type part: :class:`~harness_designer.database.global_db.transition.Transition`
        """

        self._body_vbo = None

        bulb_branches = [b for b in self.branches if b.bulb_length]
        if not bulb_branches:
            for branch in self.branches:
                branch.use_body_model(False)
            return

        vbo_id = part.part_number + ':transition'

        if vbo_id in _vbo.PooledVBOHandler:
            self._body_vbo = _vbo.PooledVBOHandler(vbo_id)
            for branch in self.branches:
                branch.use_body_model(bool(branch.bulb_length))
            return

        if vbo_id in _FAILED_BODY_IDS:
            for branch in self.branches:
                branch.use_body_model(False)
            return

        try:
            vertices, faces = _ocp_ops.build_transition_bulbs_mesh(
                [branch.bulb_spec() for branch in bulb_branches])
            packed, count = _utils.compute_normals(vertices, faces)

            mesh_vertices = packed[:count * 3].reshape(-1, 3)
            aabb1, aabb2 = _utils.compute_aabb(mesh_vertices)
            aabb = np.array([aabb1.as_float, aabb2.as_float], dtype=np.float32)
            obb = _utils.compute_obb(aabb1, aabb2)

            self._body_vbo = _vbo.PooledVBOHandler(vbo_id, packed, count, aabb=aabb, obb=obb)
        except Exception as exc:
            _logger.traceback(exc, msg=f'pegboard transition body model build failed for {vbo_id}')
            _FAILED_BODY_IDS.add(vbo_id)
            for branch in self.branches:
                branch.use_body_model(False)
            return

        for branch in self.branches:
            branch.use_body_model(bool(branch.bulb_length))

    @_check_types.do
    def refresh_mesh(self) -> None:
        """
        Drop the cached local mesh and recompute the local bounds.

        Call it after a branch's diameter changes.
        """

        self._mesh = None
        self._compute_local_bounds()

    @_check_types.do
    def apply_transform(self, position: "_point.Point", angle: "_angle.Angle") -> None:
        """
        Move and turn every branch.

        :param position: World position of the transition.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :param angle: World angle of the transition.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        for branch in self.branches:
            branch.update_position(position)
            branch.update_angle(angle)

    @_check_types.do
    def render_angle(self, angle: "_angle.Angle") -> "_angle.Angle":
        """
        Get the angle to draw with, which is the given angle unchanged.

        :param angle: Angle of the owning object.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`

        :returns: The same angle.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        return angle

    @_check_types.do
    def acquire(self) -> None:
        """
        Do nothing; the VBO handler interface requires the method.
        """

    @_check_types.do
    def release(self) -> None:
        """
        Do nothing; the VBO handler interface requires the method.
        """

    @property
    @_check_types.do
    def ctx(self) -> "QtGui.QOpenGLContext":
        """
        The current OpenGL context.

        :returns: The context.
        :rtype: :class:`~PySide6.QtGui.QOpenGLContext`

        :raises RuntimeError: If no context is current.
        """

        ctx = QtGui.QOpenGLContext.currentContext()
        if ctx is None:
            raise RuntimeError('context has not been acquired')

        return ctx

    @_check_types.do
    def local_mesh(self) -> tuple[np.ndarray, np.ndarray]:
        """
        Build a triangle mesh of the whole transition in catalog space.

        It is made of cylinders and spheres for the branches and bulbs.

        :returns: ``(vertices, faces)``, both empty when there are no branches.
        :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
        """

        all_vertices = []
        all_faces = []
        offset = 0

        @_check_types.do
        def _add(verts: np.ndarray, faces: np.ndarray) -> None:
            """
            Append one piece to the mesh, offsetting its face indices.

            :param verts: Vertices of the piece.
            :type verts: :class:`numpy.ndarray`

            :param faces: Triangle indices into ``verts``.
            :type faces: :class:`numpy.ndarray`
            """

            nonlocal offset
            all_vertices.append(verts.astype(np.float32))
            all_faces.append(faces + offset)
            offset += len(verts)

        for branch in self.branches:
            verts, faces = _cylinder.create(branch.diameter / 2.0, branch.length)
            local_angle = _angle.Angle.from_direction(branch._local_direction)  # NOQA
            verts = verts @ local_angle + branch._local_offset.as_numpy  # NOQA
            _add(verts, faces)

            if branch.bulb_scale is not None:
                if branch._has_own_bulb_offset:  # NOQA
                    bulb_local_pos = branch._local_bulb_offset  # NOQA
                    bulb_local_dir = branch._local_direction  # NOQA
                    other_local = _point.Point(
                        bulb_local_pos.x - branch.bulb_length, bulb_local_pos.y, bulb_local_pos.z)
                else:
                    bulb_local_pos = branch._local_offset  # NOQA
                    bulb_local_dir = branch._local_direction  # NOQA
                    other_local = _point.Point(*(
                        bulb_local_pos.as_numpy + bulb_local_dir * branch.bulb_length).tolist())

                verts, faces = _cylinder.create(branch.max_dia / 2.0, branch.bulb_length)
                local_angle = _angle.Angle.from_direction(bulb_local_dir)
                verts = verts @ local_angle + bulb_local_pos.as_numpy
                _add(verts, faces)

                verts, faces = _sphere.create(branch.max_dia / 2.0)
                _add(verts + bulb_local_pos.as_numpy, faces)

                verts, faces = _sphere.create(branch.max_dia / 2.0)
                _add(verts + other_local.as_numpy, faces)

        if not all_vertices:
            return np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.int32)

        vertices = np.concatenate(all_vertices, axis=0).astype(np.float32)
        faces = np.concatenate(all_faces, axis=0).astype(np.int32)
        return vertices, faces

    @_check_types.do
    def _build_mesh(self) -> tuple[np.ndarray, int]:
        """
        Get the cached local mesh with normals, building it when needed.

        :returns: ``(packed, count)`` as made by ``utils.compute_normals``.
        :rtype: tuple[:class:`numpy.ndarray`, int]
        """

        if self._mesh is None:
            vertices, faces = self.local_mesh()
            packed, count = _utils.compute_normals(vertices, faces)
            self._mesh = (packed, count)

        return self._mesh

    @property
    @_check_types.do
    def vertices(self) -> np.ndarray:
        """
        Vertex data of the local mesh.

        :returns: The first ``vertex_count * 3`` values of the packed mesh data.
        :rtype: :class:`numpy.ndarray`
        """

        packed, count = self._build_mesh()
        return packed[:count * 3]

    @property
    @_check_types.do
    def vertex_count(self) -> int:
        """
        Number of vertices in the local mesh.

        :returns: Vertex count.
        :rtype: int
        """

        return self._build_mesh()[1]

    @property
    @_check_types.do
    def faces(self) -> None:
        """
        Always None; the local mesh is not indexed.

        :returns: None.
        :rtype: None
        """

        return None

    @_check_types.do
    def _compute_local_bounds(self) -> None:
        """
        Recompute the local bounding boxes from the local mesh.
        """

        if self.vertex_count == 0:
            self.local_aabb = np.zeros((2, 3), dtype=np.float32)
            self.local_obb = np.zeros((8, 3), dtype=np.float32)
            return

        p1, p2 = _utils.compute_aabb(self.vertices.reshape(-1, 3))
        self.local_aabb = np.array([p1.as_float, p2.as_float], dtype=np.float32)
        self.local_obb = _utils.compute_obb(p1, p2)

    @_check_types.do
    def render(self, shaders: "_shader_program.FacesProgram", position: "_point.Point",
               angle: "_angle.Angle", scale: "_point.Point", smooth: bool | None = True,
               material: _materials.GLMaterial | None = None,
               branch_materials: dict | None = None) -> None:
        """
        Draw the body mesh and every branch.

        :param shaders: Faces shader program.
        :type shaders: :class:`~harness_designer.gl.shaders.program.FacesProgram`

        :param position: World position used for the body mesh.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :param angle: World angle used for the body mesh.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`

        :param scale: Scale used for the body mesh.
        :type scale: :class:`~harness_designer.geometry.point.Point`

        :param smooth: True for smooth shading.
        :type smooth: bool | None

        :param material: Normal material, restored after a branch that was drawn with
                         an override.
        :type material: :class:`~harness_designer.gl.materials.GLMaterial` | None

        :param branch_materials: Override materials keyed by branch index.
        :type branch_materials: dict | None
        """

        overrides = branch_materials or {}
        current_override = None

        with shaders:
            if self._body_vbo is not None:
                self._body_vbo.render(shaders, position, angle, scale, smooth)

            for branch in self.branches:
                wanted = overrides.get(branch.idx)

                if wanted is not current_override:
                    (wanted if wanted is not None else material).set(shaders)
                    current_override = wanted

                branch.render(shaders, smooth)

            if current_override is not None:
                material.set(shaders)


@capturable()
class Transition(_base_pegboard.BasePegboard):
    """
    Peg board view of a transition.

    It has its own :class:`_PegBody` object, never the 3D view's, while the bulb
    mesh inside it is the same pooled VBO.

    No branch or body is transformed specially to lie flat: the schema default of
    ``pjt_transitions.angle_pegboard`` / ``quat_pegboard`` is -90 degrees about X,
    unlike the identity default of the other peg board tables (see
    ``database/create_database/transitions.py``), and the board's rotation control
    only writes Y, so that default is never overwritten.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
    )

    db_obj: "_pjt_transition.PJTTransition"

    @_check_types.do
    def __init__(self, parent: "_transition.Transition",
                 db_obj: "_pjt_transition.PJTTransition"):
        """
        Build the body from the branch rows and place it on the board.

        Scale is identity, since no single size is stored for a transition, and the
        material is built from the part's color; neither is borrowed from ``obj3d``.
        A transition whose board point is still at X = Z = 0 takes the X and Z of its
        3D point.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.transition.Transition`

        :param db_obj: Project database row of the transition.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_transition.PJTTransition`
        """

        self._part = db_obj.part
        branch_count = self._part.branch_count

        # Built directly from db_obj.branch1..branch6 -- the SAME
        # PJTTransitionBranch rows the 3D view's own Transition.__init__
        # reads, but this view constructs its OWN independent _PegBranch
        # objects from them rather than reusing the 3D view's Branch
        # instances (see _PegBody's own docstring for why the two bodies
        # can never be shared).
        branch_db_objs: list = [None, None, None, None, None, None]
        if branch_count >= 1:
            branch_db_objs[0] = db_obj.branch1
        if branch_count >= 2:
            branch_db_objs[1] = db_obj.branch2
        if branch_count >= 3:
            branch_db_objs[2] = db_obj.branch3
        if branch_count >= 4:
            branch_db_objs[3] = db_obj.branch4
        if branch_count >= 5:
            branch_db_objs[4] = db_obj.branch5
        if branch_count >= 6:
            branch_db_objs[5] = db_obj.branch6

        # scale/material are built fresh here, never borrowed from
        # obj3d -- see objects_pegboard.housing.Housing.__init__'s own
        # comment on why. A transition has no Scale3DMixin (no single
        # physical size stored for it), so scale falls back to identity;
        # material is rebuilt from the catalog part's own color, mirroring
        # objects_3d.transition.Transition.__init__'s own construction.
        scale = _point.Point(1.0, 1.0, 1.0)
        angle = db_obj.angle_pegboard
        position = db_obj.position_pegboard

        # Highlight overrides -- see objects_3d.transition.Transition.
        # __init__'s own comment; must exist before super().__init__(),
        # which eventually reaches _render_geometry() below.
        self._branch_materials: dict[int, _materials.GLMaterial] = {}

        with parent.mainframe.editor_pegboard.context:
            self._body = _PegBody(self._part, branch_db_objs)
            self._body.apply_transform(position, angle)
            self._body.write_tips_to_db()

        super().__init__(
            parent, db_obj,
            vbo=self._body,
            angle=angle,
            position=position,
            scale=scale,
            material=_materials.Rubber(self._part.color.ui),
        )

        # Identity key for gl.canvas_pegboard's bundle-graph matching --
        # keyed by this transition's own peg-board point, not its 3D one
        # (see housing.py's own comment on why).
        self.point3d_id = db_obj.position_pegboard_id

        if self._position.x == 0.0 and self._position.z == 0.0:
            pos3d = db_obj.position3d
            self._position.x = float(pos3d.x)
            self._position.z = float(pos3d.z)
            self._body.apply_transform(self._position, self._angle)
            self._body.write_tips_to_db(force=True)

    @property
    @dump_property(severity=2)
    @_check_types.do
    def branches(self) -> list:
        """
        This view's own branch objects.

        :returns: One :class:`_PegBranch` per catalog branch.
        :rtype: list
        """

        return self._body.branches

    @_check_types.do
    def _render_geometry(self, program: "_shader_program.FacesProgram") -> None:
        """
        Draw the body with this object's material and any branch highlights.

        :param program: Active faces shader program.
        :type program: :class:`~harness_designer.gl.shaders.program.FacesProgram`
        """

        if self._vbo is None:
            return

        angle = self._vbo.render_angle(self._angle)

        self._vbo.render(
            program, self._position, angle, self._scale, self.smooth,
            material=self.material, branch_materials=self._branch_materials)

    @_check_types.do
    def branch_fits(self, branch: "_PegBranch", diameter: float) -> bool:
        """
        Test whether a diameter is within a branch's catalog range.

        :param branch: Branch to test.
        :type branch: :class:`_PegBranch`

        :param diameter: Diameter to fit.
        :type diameter: float

        :returns: True if it fits, limits included.
        :rtype: bool
        """

        return branch.min_diameter <= diameter <= branch.max_diameter

    @_check_types.do
    def hit_test_branch(self, point: "_point.Point") -> _Union["_PegBranch", None]:
        """
        Find the branch whose tip sphere contains a point.

        :param point: World position to test.
        :type point: :class:`~harness_designer.geometry.point.Point`

        :returns: The branch with the closest tip, or None.
        :rtype: :class:`_PegBranch` | None
        """

        best = None
        best_dist_sq = None

        for branch in self._body.branches:
            if not branch.hit_test_sphere(point):
                continue

            dist_sq = float(np.sum((point.as_numpy - branch.tip_point.as_numpy) ** 2))
            if best_dist_sq is None or dist_sq < best_dist_sq:
                best, best_dist_sq = branch, dist_sq

        return best

    @_check_types.do
    def hit_test_branch_ray(self, origin: np.ndarray, direc: np.ndarray) -> _Union["_PegBranch", None]:
        """
        Find the first branch tip sphere a ray hits.

        :param origin: Ray origin.
        :type origin: :class:`numpy.ndarray`

        :param direc: Unit direction of the ray.
        :type direc: :class:`numpy.ndarray`

        :returns: The branch hit nearest along the ray, or None.
        :rtype: :class:`_PegBranch` | None
        """

        best = None
        best_t = None

        for branch in self._body.branches:
            if branch.tip_point is None:
                continue

            center = branch.tip_point.as_numpy
            radius = branch.diameter / 2.0

            oc = origin - center
            b = float(np.dot(oc, direc))
            c = float(np.dot(oc, oc)) - radius * radius
            discriminant = b * b - c
            if discriminant < 0.0:
                continue

            root = discriminant ** 0.5
            t = -b - root
            if t < 0.0:
                t = -b + root
                if t < 0.0:
                    continue

            if best_t is None or t < best_t:
                best, best_t = branch, t

        return best

    @_check_types.do
    def highlight_branch(self, branch: "_PegBranch", material: "_materials.GLMaterial") -> None:
        """
        Draw a branch with another material until the highlight is cleared.

        :param branch: Branch to highlight.
        :type branch: :class:`_PegBranch`

        :param material: Material to draw it with.
        :type material: :class:`~harness_designer.gl.materials.GLMaterial`
        """

        self._branch_materials[branch.idx] = material

    @_check_types.do
    def clear_branch_highlight(self, branch: "_PegBranch") -> None:
        """
        Remove the highlight of one branch.

        :param branch: Branch to restore.
        :type branch: :class:`_PegBranch`
        """

        self._branch_materials.pop(branch.idx, None)

    @_check_types.do
    def clear_branch_highlights(self) -> None:
        """
        Remove every branch highlight.
        """

        self._branch_materials.clear()

    @_check_types.do
    def refresh_branch_diameter(self, branch_db_obj: "_pjt_transition_branch.PJTTransitionBranch") -> None:
        """
        Resize this view's branch for a row to the diameter stored in it.

        The bounding boxes are recomputed and the board redrawn.

        :param branch_db_obj: The branch row whose diameter changed.
        :type branch_db_obj: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`
        """

        for branch in self._body.branches:
            if branch.db_obj is branch_db_obj:
                branch.update_diameter(branch_db_obj.diameter)

        self._body.refresh_mesh()
        self._compute_obb()
        self._compute_aabb()
        self.pegboard.Refresh()

    @_check_types.do
    def highlight_branches_for_diameter(
        self, diameter: float, fit_material: "_materials.GLMaterial",
        no_fit_material: "_materials.GLMaterial",
        exclude: _Union["_PegBranch", None] = None
    ) -> None:
        """
        Highlight every branch by whether a diameter fits it.

        :param diameter: Diameter to fit.
        :type diameter: float

        :param fit_material: Material for branches that fit.
        :type fit_material: :class:`~harness_designer.gl.materials.GLMaterial`

        :param no_fit_material: Material for branches that do not.
        :type no_fit_material: :class:`~harness_designer.gl.materials.GLMaterial`

        :param exclude: Branch to leave as it is, or None.
        :type exclude: :class:`_PegBranch` | None
        """

        for branch in self._body.branches:
            if branch is exclude:
                continue

            material = fit_material if self.branch_fits(branch, diameter) else no_fit_material
            self.highlight_branch(branch, material)

    @_check_types.do
    def _update_angle(self, angle: "_angle.Angle") -> None:
        """
        Turn the branches, save their tips, then update as the base class does.

        :param angle: The angle that changed.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        self._body.apply_transform(self._position, angle)
        self._body.write_tips_to_db(force=True)
        super()._update_angle(angle)

    @_check_types.do
    def _update_position(self, position: "_point.Point") -> None:
        """
        Move the branches, save their tips, then update as the base class does.

        :param position: The position Point that moved.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        self._body.apply_transform(position, self._angle)
        self._body.write_tips_to_db(force=True)
        super()._update_position(position)

    @_check_types.do
    def build(self) -> None:
        """
        Rebuild the body from the rows ``branch1`` to ``branch6``.

        The branch tips are saved again. This view builds from the rows itself and
        takes nothing from the 3D view's branches.
        """

        db_obj = self.db_obj
        branch_count = self._part.branch_count

        branch_db_objs: list = [None, None, None, None, None, None]
        if branch_count >= 1:
            branch_db_objs[0] = db_obj.branch1
        if branch_count >= 2:
            branch_db_objs[1] = db_obj.branch2
        if branch_count >= 3:
            branch_db_objs[2] = db_obj.branch3
        if branch_count >= 4:
            branch_db_objs[3] = db_obj.branch4
        if branch_count >= 5:
            branch_db_objs[4] = db_obj.branch5
        if branch_count >= 6:
            branch_db_objs[5] = db_obj.branch6

        with self.mainframe.editor_pegboard.context:
            self._body.rebuild(self._part, branch_db_objs)
            self._body.apply_transform(self._position, self._angle)
            self._body.write_tips_to_db(force=True)

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the transition is drawn smooth shaded.

        Falls back to the peg board editor's ``smooth_transitions`` setting when the
        row has no value of its own.

        :returns: True for smooth shading.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_transitions

        return smooth

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        """
        Store the smooth shading choice on this object and its row.

        :param value: True or False, or None to follow the editor setting.
        :type value: bool | None
        """

        self._smooth = value

        try:
            self.db_obj.smooth = value
        except AttributeError:
            pass

    @_check_types.do
    def get_context_menu(self) -> "TransitionMenu":
        """
        Build the right click menu for this transition.

        :returns: New menu for this transition.
        :rtype: :class:`TransitionMenu`
        """

        return TransitionMenu(self.pegboard.editor, self)


class TransitionMenu(QtWidgets.QMenu):
    """
    Right click menu of a transition on the peg board.

    Offers Show Table, Show Concentric Section, Re-pack Concentric (with and
    without AI), Select, Delete and Properties. A concentric belongs to a branch,
    so with several branches those entries are submenus naming each branch by its
    ``branch_id``, as the wire table's Branch column does.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_pegboard.EditorPegboardPanel", selected: "Transition"):
        """
        Build the menu actions.

        :param canvas: Peg board canvas the menu is shown on.
        :type canvas: :class:`~harness_designer.ui.editor_pegboard.editor_pegboard.EditorPegboardPanel`

        :param selected: Transition view the menu acts on.
        :type selected: :class:`Transition`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        action = self.addAction('Show Table')
        action.setEnabled(not self.selected.has_visible_table())
        action.triggered.connect(self.on_show_table)

        # A concentric belongs to one BRANCH (not to the transition), so a
        # transition with one branch gets a plain action and a transition with
        # several a submenu that names them -- by branch_id, as the wire table's
        # Branch column does.
        branches = sorted(self.selected.db_obj.branches, key=lambda branch: branch.branch_id)

        if len(branches) == 1:
            action = self.addAction('Show Concentric Section')
            action.setEnabled(not self._section_visible(branches[0]))
            action.triggered.connect(
                lambda checked=False, branch=branches[0]: self.on_show_concentric_section(branch))
        elif branches:
            submenu = self.addMenu('Show Concentric Section')
            for branch in branches:
                action = submenu.addAction(f'Branch {branch.branch_id}')
                action.setEnabled(not self._section_visible(branch))
                action.triggered.connect(
                    lambda checked=False, branch=branch: self.on_show_concentric_section(branch))

        # re-packing needs a concentric that already exists (one with wires in it)
        if len(branches) == 1:
            action = self.addAction('Re-pack Concentric...')
            action.setEnabled(self._concentric_of(branches[0]) is not None)
            action.triggered.connect(
                lambda checked=False, branch=branches[0]: self.on_repack_concentric(branch))
            action = self.addAction('Re-pack Concentric with AI...')
            action.setEnabled(self._concentric_of(branches[0]) is not None)
            action.triggered.connect(
                lambda checked=False, branch=branches[0]: self.on_repack_concentric_ai(branch))
        elif branches:
            submenu = self.addMenu('Re-pack Concentric')
            for branch in branches:
                action = submenu.addAction(f'Branch {branch.branch_id}...')
                action.setEnabled(self._concentric_of(branch) is not None)
                action.triggered.connect(
                    lambda checked=False, branch=branch: self.on_repack_concentric(branch))
                action = submenu.addAction(f'Branch {branch.branch_id} with AI...')
                action.setEnabled(self._concentric_of(branch) is not None)
                action.triggered.connect(
                    lambda checked=False, branch=branch: self.on_repack_concentric_ai(branch))

        self.addSeparator()
        action = self.addAction('Select')
        action.triggered.connect(self.on_select)

        self.addSeparator()
        action = self.addAction('Delete')
        action.triggered.connect(self.on_delete)

        self.addSeparator()
        action = self.addAction('Properties')
        action.triggered.connect(self.on_properties)

    @_check_types.do
    def on_show_table(self) -> None:
        """
        Show this transition's wire table, creating it the first time.
        """

        self.selected.show_table()

    @_check_types.do
    def _section_visible(self, branch: "_pjt_transition_branch.PJTTransitionBranch") -> bool:
        """
        Test whether a branch's concentric section is already showing.

        The branch's own concentric or its bundle's counts. No concentric is made.

        :param branch: Branch row.
        :type branch: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`

        :returns: True if the section is visible.
        :rtype: bool
        """

        from ...handlers import concentric_handler as _concentric_handler  # NOQA -- avoid a cycle at import time

        return self.selected.concentric_section_visible(
            _concentric_handler.find_concentric_for_branch(branch))

    @_check_types.do
    def on_show_concentric_section(self, branch: "_pjt_transition_branch.PJTTransitionBranch") -> None:
        """
        Show a branch's concentric section widget.

        The concentric and the widget's row are made the first time, at the free spot
        nearest this transition; a closed widget is shown again.

        :param branch: Branch row.
        :type branch: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`
        """

        from ...handlers import concentric_handler as _concentric_handler  # NOQA -- avoid a cycle at import time

        concentric = _concentric_handler.concentric_for_branch(
            self.selected.db_obj.table.db, branch)

        self.selected.show_concentric_section(concentric, self.selected.position)

    @_check_types.do
    def _concentric_of(self, branch: "_pjt_transition_branch.PJTTransitionBranch") -> _Union["_pjt_concentric.PJTConcentric", None]:
        """
        Get the concentric a branch uses, its own or its bundle's.

        No concentric is made.

        :param branch: Branch row.
        :type branch: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`

        :returns: The concentric, or None.
        :rtype: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric` | None
        """

        from ...handlers import concentric_handler as _concentric_handler  # NOQA -- avoid a cycle at import time

        return _concentric_handler.find_concentric_for_branch(branch)

    @_check_types.do
    def on_repack_concentric(self, branch: "_pjt_transition_branch.PJTTransitionBranch") -> None:
        """
        Lay a branch's concentric out again with the layer rules.

        :param branch: Branch row.
        :type branch: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`
        """

        from ...ui.dialogs import concentric_layout_dialog as _layout_dialog  # NOQA -- avoid a cycle at import time

        concentric = self._concentric_of(branch)

        if concentric is not None:
            _layout_dialog.repack_concentric(self.selected.parent.mainframe, concentric)

    @_check_types.do
    def on_repack_concentric_ai(self, branch: "_pjt_transition_branch.PJTTransitionBranch") -> None:
        """
        Lay a branch's concentric out again with an AI recommendation.

        :param branch: Branch row.
        :type branch: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`
        """

        from ...ui.dialogs import concentric_layout_dialog as _layout_dialog  # NOQA -- avoid a cycle at import time

        concentric = self._concentric_of(branch)

        if concentric is not None:
            _layout_dialog.repack_concentric_with_ai(self.selected.parent.mainframe, concentric)

    @_check_types.do
    def on_select(self) -> None:
        """
        Make this transition the active selection.
        """

        from ...objects.objects_3d import menu_ops as _menu_ops
        _menu_ops.select_object_for_object(self.selected.parent.mainframe, self.selected.parent)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this transition from the project.
        """

        from ...objects.objects_3d import menu_ops as _menu_ops
        _menu_ops.delete_object(self.selected)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Show this transition's properties in the object editor.
        """

        from ...objects.objects_3d import menu_ops as _menu_ops
        _menu_ops.show_properties_for_object(self.selected.parent.mainframe, self.selected.parent)
