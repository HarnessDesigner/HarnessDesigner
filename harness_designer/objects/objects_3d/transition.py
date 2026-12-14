# © 2025-2026 Kevin G. Schlosser

"""
The 3D view of a transition, its branches and their context menus.

A transition's body is the sum of its branches' own tube, bulb cylinder and
bulb cap spheres; there is no separate body shape. Where it succeeds, the bulb
pieces of a catalog part are united into one shared mesh (see
TRANSITION_DESIGN.md). The objects are:

* :class:`Branch`: One branch's geometry and identity.
* :class:`_Body`: All branches of one transition, standing in as its vbo.
* :class:`Transition`: The view itself, which owns all per branch interaction.
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np
import math
from PySide6 import QtCore, QtWidgets, QtGui

from ...ui.widgets import context_menus as _context_menus
from ...geometry import point as _point
from ...geometry import angle as _angle
from . import base_3d as _base_3d
from . import menu_ops as _menu_ops
from ...shapes import cylinder as _cylinder
from ...shapes import sphere as _sphere
from ... import utils as _utils
from ... import ocp_ops as _ocp_ops
from ...gl import vbo as _vbo
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ... import config as _config
from ... import color as _color
from ... import logger as _logger
from ... import check_types as _check_types
from ...database.project_db import pjt_transition as _pjt_transition
from ...crash_dump import Attr, capturable, dump_property


if TYPE_CHECKING:
    from ...ui.editor_3d import editor_3d as _editor_3d
    from .. import ObjectBase as _ObjectBase
    from ...database.global_db import transition as _g_transition
    from ...database.global_db import transition_branch as _g_transition_branch
    from ...database.project_db import pjt_transition as _pjt_transition
    from .. import transition as _transition
    from ...database.project_db import pjt_transition_branch as _pjt_transition_branch
    from ... import ui as _ui
    from ...gl.shaders import program as _shader_program


Config = _config.Config.editor_3d


# TODO:
#       setting the angles
#       setting position
#       routing wire through transition
#       snap wire to branch


# The OCC boolean-CSG model builder that used to live here
# (`_build_model`) was replaced by the `Branch`/`_Body` classes below --
# a transition's body is simply the sum of its branches' own tube, bulb
# cylinder and bulb cap sphere(s), there is no separate "transition
# body" geometry at all. Each branch's WORLD position/angle is computed
# once by `_Body.apply_transform()` whenever this object's own
# position/angle actually changes (construction, `build()`,
# `_update_position`/`_update_angle`), not recomputed on every single
# `render()` call -- see `Branch.apply_transform`'s own docstring for
# why this is both simpler and safe (never composes two `Angle` objects,
# which would be wrong -- see that method). Kept directly in this file
# (not a separate shared module) per the user's own simplification
# request (2026-09-27); `objects_pegboard/transition.py` has its own
# equivalent, not this same class, since the peg-board view needs its
# own always-flat orientation handling.
#
# `Branch` (2026-09-28, renamed from `_BranchBody`) is BOTH this
# geometry cache AND a branch's real identity (catalog/placed-DB data,
# diameter fit-checking, hit-testing) -- not a `Base3D` subclass, and
# never registered with the canvas as its own pickable object, per the
# user's own steer: `Transition` below owns all real per-branch
# interaction directly (`hit_test_branch`/`highlight_branch`/
# `branch_fits`) rather than each branch being independently picked.
# An EARLIER design had a separate small pickable tip-marker sphere,
# confusingly ALSO called `Branch`, a real `Base3D` object registered
# with the canvas -- retired entirely, see this module's own git
# history for what it used to do.
#
# A boolean union is back (2026-09-28), but scoped much more narrowly than
# `_build_model` ever was: `_Body._build_body_model` unions ONLY the
# bulb pieces (never the trunk cylinders) into one shared mesh
# (`ocp_ops.build_transition_bulbs_mesh`), cached by catalog part number
# (never rebuilt per placed instance), specifically to fix the
# overlapping-primitives-look-bad-when-selected problem the all-primitive
# design above has around every hub -- see TRANSITION_DESIGN.md's own
# decision log. Falls back to this file's original all-primitive
# rendering (unchanged) whenever the union fails.
#
# The separate `_Hub` sphere (one per shared branch-root point, papering
# over the gap a bare flat-capped cylinder left there when nothing else
# rounded it off) was removed entirely 2026-09-28, per the user: no
# longer needed now that branches' own bulb pieces are unioned together
# instead of just overlapping as untrimmed primitives. If a part's own
# bulbs leave a visible gap at the hub now, that's a
# `_build_body_model`-level concern (e.g. widening the bulb cylinders,
# or adding a sphere into the union itself), not a reason to bring
# `_Hub` back.


_ZERO_ANGLE = _angle.Angle.from_euler(0.0, 0.0, 0.0)

# Part numbers whose bulb pieces have already failed to unite or mesh
# this session (see _Body._build_body_model) -- skipped on every later
# attempt (by any other placed instance of the same catalog part) rather
# than re-running the same expensive, doomed OCC pass again. Never
# cleared; a part's bulb geometry is catalog-fixed and can't start
# succeeding without an app restart after the catalog data itself changes.
_FAILED_BODY_IDS: set[str] = set()


@_check_types.do
def _branch_direction(angle: "_angle.Angle") -> np.ndarray:
    """
    Work out a branch's trunk direction in local space.

    This is local +X rotated by the branch's own three axis euler angle, the three
    axis form of the earlier convention (the trunk direction was
    ``(cos(angle), sin(angle), 0)`` for a single Z axis angle). See
    TRANSITION_DESIGN.md sections 3 and 4.

    :param angle: The branch's catalog angle.
    :type angle: :class:`~harness_designer.geometry.angle.Angle`

    :returns: Unit direction vector.
    :rtype: :class:`numpy.ndarray`
    """

    direction = np.array([1.0, 0.0, 0.0], dtype=np.float32) @ angle
    direction = np.asarray(direction, dtype=np.float32)
    norm = float(np.linalg.norm(direction))
    if norm > 1e-9:
        direction /= norm

    return direction


class Branch:
    """
    One branch's body geometry and its identity.

    The geometry is a trunk cylinder plus, when the branch has a bulb, a bulb
    cylinder and one or two cap spheres. The object also does everything needed to
    interact with this branch: diameter fit checking, sphere hit testing and
    persisting its tip position. It is the only "branch" object in this module.

    It is not a ``Base3D`` subclass and is never registered with the canvas as
    something to pick or draw on its own: a single branch needs so little
    interaction (lighting up while a wire or bundle end is dragged near it, if it
    fits) that :class:`Transition` owns all of it (see
    :meth:`Transition.hit_test_branch`, :meth:`Transition.highlight_branch` and
    :meth:`Transition.branch_fits`). Every branch of a transition contributes
    exactly this geometry, ported from the retired OCC ``_build_model``.

    The render attributes are a cache that :meth:`render` only reads:
    ``branch_start``, ``branch_angle``, ``branch_scale``, ``tip_point``,
    ``bulb_start``, ``bulb_angle``, ``bulb_end``, ``bulb_start_sphere``,
    ``bulb_scale`` and ``bulb_sphere_scale``.
    """

    @_check_types.do
    def __init__(self, catalog_branch: "_g_transition_branch.TransitionBranch",
                 db_obj: _Union["_pjt_transition_branch.PJTTransitionBranch", None] = None):
        """
        Store the branch's identity and catalog shape and build its render cache.

        The shape comes from the catalog row alone (offset, direction and bulb never
        change without a new ``Branch``), so all of it is computed at once.

        The owning transition's position and angle are not known yet, so they are
        taken as the origin with no rotation; the cache then holds the branch's local
        placement until :meth:`update_position` and :meth:`update_angle` (called by
        ``_Body`` with the transition's stored values, and again whenever they change)
        move it into world space.

        :param catalog_branch: The branch's catalog row.
        :type catalog_branch: :class:`~harness_designer.database.global_db.transition_branch.TransitionBranch`

        :param db_obj: The branch's placed row, ``None`` only for the transition
                       editor's preview, which shows a catalog part directly. Its
                       diameter is the starting diameter (the catalog ``min_dia`` when
                       it has none), and :meth:`set_diameter` and
                       :meth:`write_tip_to_db` write back through it.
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
        # `is not None` is the right (and only) check -- NULL is the
        # catalog's own sentinel for "no bulb offset of its own"
        # (TRANSITION_DESIGN.md section 3: "stays nullable -- NULL means
        # this branch has no bulb offset, a real, meaningful state").
        # A stored `[0.0, 0.0, 0.0]` is NOT the same thing as NULL -- it
        # is real data saying this branch DOES have its own bulb offset,
        # which happens to sit at zero (e.g. `302A024-25/225-0` branch
        # idx 2). Collapsing that into "no bulb offset" was wrong.
        self._has_own_bulb_offset = bool(self.bulb_length and bulb_offset is not None)

        if self._has_own_bulb_offset:
            self._local_bulb_offset = bulb_offset.copy()
        else:
            self._local_bulb_offset = None

        # This branch's own LOCAL tip point (offset + length * direction)
        # -- a fixed fact about this branch's shape, same as the
        # attributes above. write_tip_to_db() persists the WORLD version
        # of this (tip_point below, only meaningful once a real transform
        # has been applied) into db_obj.position3d.
        self.local_tip = _point.Point(*(
            self._local_offset.as_numpy + self._local_direction * self.length).tolist())

        # Whether the owning _Body's shared, part-number-cached "body" VBO
        # already covers this branch's own bulb pieces -- set by
        # use_body_model(), read by _refresh_world() (trims this branch's
        # own trunk cylinder back to the bulb's own end point instead of
        # drawing the full untrimmed length) and by render() (skips this
        # branch's own bulb cylinder/sphere(s) entirely, since the body
        # VBO already draws them once for every placed instance of this
        # catalog part). False -- draw everything the old way -- until a
        # successful _Body._build_body_model() says otherwise.
        self._use_body_model = False

        # Diameter-dependent scales have no local/world distinction at all
        # (a tube's own thickness doesn't care where the transition sits).
        self.diameter: float | None = None
        self.branch_scale: _point.Point | None = None
        self.bulb_scale: _point.Point | None = None
        self.bulb_sphere_scale: _point.Point | None = None

        # Render-ready position/orientation cache -- see docstring above:
        # computed immediately below (via update_diameter()'s own call to
        # _refresh_world()) against an identity TRANSITION transform, then
        # kept current by update_position()/update_angle()/use_body_model().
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

        # update_diameter() computes branch_scale/bulb_scale/bulb_sphere_
        # scale AND calls _refresh_world() itself (see that method) --
        # called here with whatever diameter is already stored (or the
        # catalog's own min_dia the first time, the same starting default
        # a fresh placement always starts at) -- a SEED, not a change, so
        # it must not go through set_diameter()'s own DB write below.
        self.update_diameter(seed_diameter)

    @property
    @_check_types.do
    def min_diameter(self) -> float:
        """
        The catalog minimum diameter of the branch.

        :returns: Diameter in mm.
        :rtype: float
        """

        return self.catalog_branch.min_dia

    @property
    @_check_types.do
    def max_diameter(self) -> float:
        """
        The catalog maximum diameter of the branch.

        :returns: Diameter in mm.
        :rtype: float
        """

        return self.catalog_branch.max_dia

    @_check_types.do
    def set_diameter(self, diameter: float) -> None:
        """
        Change the branch's tube diameter and store it.

        The value is written to ``db_obj.diameter`` (not for a preview branch) and the
        render attributes are recomputed. :meth:`update_diameter` differs in that it
        never writes: construction uses it to seed the cache from what is already
        stored.

        :param diameter: Tube diameter in mm.
        :type diameter: float
        """

        if self.db_obj is not None:
            self.db_obj.diameter = diameter

        self.update_diameter(diameter)

    @_check_types.do
    def update_diameter(self, diameter: float) -> None:
        """
        Recompute the scales that depend on the diameter.

        Called once at construction and again whenever the tube diameter changes (for
        example once the number of wires through the branch is known). The placement
        is recomputed too, since ``branch_scale`` depends on the diameter.

        :param diameter: Tube diameter in mm.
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
        Say whether the shared body mesh already covers this branch's bulb.

        Called by ``_Body._build_body_model``. The cache is recomputed when the value
        changes. It is never set for a branch with no bulb.

        :param value: ``True`` when the body mesh draws this branch's bulb.
        :type value: bool
        """

        if value == self._use_body_model:
            return

        self._use_body_model = value
        self._refresh_world()

    @_check_types.do
    def update_position(self, position: "_point.Point") -> None:
        """
        Place the branch for a new transition position.

        :param position: The owning transition's ``position3d``, not anything of the
                         branch's own shape.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        self._position = position
        self._refresh_world()

    @_check_types.do
    def update_angle(self, angle: "_angle.Angle") -> None:
        """
        Place the branch for a new transition angle.

        See :meth:`update_position`.

        :param angle: The owning transition's ``angle3d``.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        self._angle = angle
        self._refresh_world()

    @_check_types.do
    def _refresh_world(self) -> None:
        """
        Recompute every position and orientation used for drawing.

        Always rebuilt from the branch's local data and the transition's current
        position and angle, never composed step by step: a piece's orientation is
        found by rotating its local DIRECTION VECTOR by the current angle and building
        a new ``Angle`` with ``Angle.from_direction``, never by adding two ``Angle``
        objects (``Angle.__add__`` only adds the euler values per axis, which is not a
        rotation composition; see ``geometry/angle/angle.py``). This is the same
        pattern as the debug OBB edge overlay in ``objects_3d/base_3d.py`` and was
        checked against the real ``Angle`` class.

        When the body mesh covers the bulb, the trunk is trimmed to start where the
        bulb ends. ``tip_point`` is always the untrimmed world tip.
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

        # Real world tip, independent of any trimming below -- hit_test_
        # outer() reads this directly rather than re-deriving a tip point
        # from branch_start/self.length, which would be wrong once
        # branch_start itself has been trimmed back to the bulb's own end.
        self.tip_point = _point.Point(*(
            world_start.as_numpy + world_direction * self.length).tolist())

        if not self.bulb_length:
            self.bulb_start = None
            self.bulb_angle = None
            self.bulb_end = None
            self.bulb_start_sphere = None
            return

        # Same rotated direction as the trunk -- _build_model's own
        # bulb-offset-is-set case rotates its bulb cylinder by the
        # branch's own angle too (`Plane(z_dir=(1,0,0)).rotated(
        # (0, 0, angle))`, a real rotation -- see the fix note this
        # session's own history has on this exact point), not a fixed
        # world axis.
        self.bulb_angle = self.branch_angle

        # Both branches below must match bulb_spec()'s own sphere
        # placement EXACTLY (round(bulb_length * cos/sin(this branch's
        # own angle.z), 6), added to bulb_offset/offset) -- this is what
        # determines bulb_end, which is what the trunk cylinder gets
        # trimmed back to start at (see _use_body_model below). The old
        # `(x - bulb_length, y, z)` local-X-shift only ever matched
        # bulb_spec's own placement for a branch whose angle.z is
        # exactly +-180 (the trunk) -- for any other angle (e.g. -90) it
        # computed a completely different point, leaving the trimmed
        # branch cylinder starting somewhere that doesn't match where the
        # actual rendered bulb ends.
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
            # The shared body VBO already draws this branch's own bulb
            # pieces (once, for every placed instance of this catalog
            # part) -- render() below must not draw them again, and the
            # trunk cylinder itself is trimmed back to start where the
            # bulb already ends, rather than overlapping it for the
            # bulb's own length. bulb_end is exactly on the branch's own
            # axis line in both cases above, so the remaining length is
            # just this branch's own full length minus how far along
            # that axis bulb_end already reaches.
            trimmed_length = self.length - float(
                np.dot(self.bulb_end.as_numpy - world_start.as_numpy, world_direction))
            trimmed_length = max(trimmed_length, 0.0)

            self.branch_start = self.bulb_end.copy()
            self.branch_scale = _point.Point(self.diameter, self.diameter, trimmed_length)

    @_check_types.do
    def render(self, program: "_shader_program.FacesProgram", smooth: bool | None) -> None:
        """
        Draw the branch from the cached values.

        No transform or scale maths happens here. The bulb pieces are skipped when the
        body mesh already draws them.

        :param program: The faces shader program.
        :type program: :class:`~harness_designer.gl.shaders.program.FacesProgram`

        :param smooth: Whether to use smooth shading.
        :type smooth: bool | None
        """

        cyl = _cylinder.create_vbo()
        cyl.render(program, self.branch_start, self.branch_angle, self.branch_scale, smooth)

        if self._use_body_model:
            # Already drawn once by the owning _Body's shared body VBO --
            # see use_body_model()'s own docstring.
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
        Store the branch's world tip point in ``db_obj.position3d``.

        Does nothing for a preview branch. Without ``force`` it writes only while the
        stored point is still at the origin (a branch never placed or moved), so a
        branch already snapped to a bundle end (sharing its position row with the
        bundle's end point) isn't silently put back by an unrelated rebuild such as a
        diameter edit. ``Transition`` passes ``force`` for every real move or rotation,
        since the branch then has to move with the transition as one rigid body,
        snapped or not.

        :param force: Write even when the stored point is not at the origin.
        :type force: bool
        """

        if self.db_obj is None or self.tip_point is None:
            return

        pos = self.db_obj.position3d
        if pos.as_float == (0.0, 0.0, 0.0) or force:
            with pos:
                pos.x = self.tip_point.x
                pos.y = self.tip_point.y
                pos.z = self.tip_point.z

    @_check_types.do
    def hit_test_sphere(self, point: "_point.Point") -> bool:
        """
        Test whether a point is inside the branch's hit sphere.

        The sphere is centred on ``tip_point`` with the current radius of the tube, and
        is the whole of the branch's hit area (user, 2026-09-28): it matches how a wire
        or bundle end approaching a branch's mouth should count as close enough to
        snap. :meth:`Transition.hit_test_branch` picks among the branches.

        :param point: World space point.
        :type point: :class:`~harness_designer.geometry.point.Point`

        :returns: ``True`` when the point is inside the sphere.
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
        Describe the branch's bulb in local (catalog) space.

        The bulb is a cylinder and its one or two cap spheres. This is used only by
        ``_Body`` to build the shared body mesh of the whole transition (see
        ``_Body._build_body_model`` and TRANSITION_DESIGN.md), never for drawing one
        placed branch.

        :returns: The bulb, or ``None`` when the branch has none.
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
            near_center = None
        else:
            base = bulb_offset
            near_center = base.as_float

        r = math.radians(angle.z)
        far_center = _point.Point(round(bulb_len * math.cos(r), 6),
                                  round(bulb_len * math.sin(r), 6),
                                  0.0) + base

        return _ocp_ops.TransitionBulb(
            diameter=branch.max_dia, length=bulb_len, angle=angle.as_euler_float,
            origin=base.as_float, near_center=near_center, far_center=far_center.as_float)


class _Body:
    """
    All the branches of one transition, standing in as its vertex buffer.

    It holds each :class:`Branch` and, when the union succeeds, one mesh of every
    bulb piece, shared by catalog part number. It implements enough of the vbo
    handler interface to be the transition's ``_vbo`` (the same compound handler
    pattern ``shapes/text.py``'s ``Text`` uses for a string of several words), so
    the existing AABB / OBB computation and ray to mesh hit test need no override.

    There is no separate hub sphere (removed 2026-09-28, user decision): it only
    papered over the gap a flat capped cylinder left at the shared vertex. If a gap
    shows there, filling it belongs in the union in :meth:`_build_body_model`.

    ``is_dirty`` is always false: whoever calls :meth:`rebuild` already knows the
    geometry changed and recomputes the boxes itself.
    """

    #: Never separately dirty -- whoever calls rebuild() (Transition.build())
    #: already knows geometry just changed and re-triggers
    #: _compute_aabb()/_compute_obb() itself right after. Mirrors
    #: shapes.text.Text.is_dirty's own choice, for the same reason.
    is_dirty = False

    @_check_types.do
    def __init__(self, part: "_g_transition.Transition", branch_db_objs: list):
        """
        Build the branches and the body mesh.

        :param part: The catalog transition.
        :type part: :class:`~harness_designer.database.global_db.transition.Transition`

        :param branch_db_objs: Placed branch rows indexed by catalog ``idx``,
                               ``None`` where there is none.
        :type branch_db_objs: list
        """

        self.branches: list[Branch] = []
        self._mesh: tuple[np.ndarray, int] | None = None
        self.local_aabb = np.zeros((2, 3), dtype=np.float32)
        self.local_obb = np.zeros((8, 3), dtype=np.float32)

        # The whole-transition "body" mesh -- the union of every
        # branch's own bulb pieces -- pooled by this catalog part's OWN
        # part number, shared by every placed instance of it. None
        # whenever no branch has a bulb, a build for this exact part
        # number is already known (_FAILED_BODY_IDS) to fail, or this
        # attempt's own union just failed. See
        # _build_body_model.
        self._body_vbo: _vbo.PooledVBOHandler | None = None

        self.rebuild(part, branch_db_objs)

    @_check_types.do
    def rebuild(self, part: "_g_transition.Transition", branch_db_objs: list) -> None:
        """
        Build every branch's local geometry again from the catalog definitions.

        Tip points are not stored here: that needs the world tip, so
        :meth:`write_tips_to_db` is called separately once :meth:`apply_transform` has
        run.

        :param part: The catalog transition.
        :type part: :class:`~harness_designer.database.global_db.transition.Transition`

        :param branch_db_objs: Placed ``PJTTransitionBranch`` rows indexed by catalog
                               ``idx``, ``None`` entries for a preview with no placed
                               rows.
        :type branch_db_objs: list
        """

        self.branches = []
        self._mesh = None

        for catalog_branch in part.branches:
            db_obj = branch_db_objs[catalog_branch.idx]
            self.branches.append(Branch(catalog_branch, db_obj))

        self._build_body_model(part)

        # LOCAL bounds only -- independent of the current world transform,
        # so this belongs here (once per actual geometry change), not in
        # apply_transform() (called on every move/rotate, where the local
        # geometry itself hasn't changed at all).
        self._compute_local_bounds()

    @_check_types.do
    def write_tips_to_db(self, force: bool = False) -> None:
        """
        Store every branch's world tip point in its row.

        Called once :meth:`apply_transform` has run with the transition's real position
        and angle; see :meth:`Branch.write_tip_to_db`.

        :param force: Write even when a stored point is not at the origin.
        :type force: bool
        """

        for branch in self.branches:
            branch.write_tip_to_db(force=force)

    @_check_types.do
    def _build_body_model(self, part: "_g_transition.Transition") -> None:
        """
        Build, or look up, the part's shared body mesh of bulb pieces.

        Each branch is told whether the result covers its bulb (see
        :meth:`Branch.use_body_model`).

        The mesh is pooled under the part number plus ``':transition'``, not per placed
        instance: bulb geometry only comes from the catalog's ``max_dia``,
        ``bulb_length``, ``offset`` and ``bulb_offset``, never a placed branch's
        diameter, so it is identical for every instance (see TRANSITION_DESIGN.md).

        Each branch draws its own bulb primitives instead when no branch has a bulb,
        when this part number already failed once this session
        (``_FAILED_BODY_IDS``, never retried) or when uniting or meshing raises. Bulbs
        that don't reach each other are not a failure: they come out as separate pieces
        of the one mesh.

        The united solid is deliberately not checked for validity or for being a single
        solid (user decision, 2026-09-28): both checks rejected real parts that render
        fine, since they matter for further CAD operations, not for what an opaque,
        depth tested render shows.

        :param part: The catalog transition.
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
            # Logged, not swallowed silently -- this is the ONLY place a
            # bug in bulb_spec()/the union/the meshing would ever surface;
            # without this a failure just renders the old all-primitive
            # way and is impossible to notice from the live app alone.
            _logger.traceback(exc, msg=f'transition body model build failed for {vbo_id}')
            _FAILED_BODY_IDS.add(vbo_id)
            for branch in self.branches:
                branch.use_body_model(False)
            return

        for branch in self.branches:
            branch.use_body_model(bool(branch.bulb_length))

    @_check_types.do
    def refresh_mesh(self) -> None:
        """
        Drop the cached local mesh and work out the local bounds again.

        Called after a branch's diameter changes.
        """

        self._mesh = None
        self._compute_local_bounds()

    @_check_types.do
    def apply_transform(self, position: "_point.Point", angle: "_angle.Angle") -> None:
        """
        Place every branch for the transition's position and angle.

        Called when those change (construction, :meth:`Transition.build`, a move or a
        rotation), never from drawing.

        :param position: The transition's position.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :param angle: The transition's angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        for branch in self.branches:
            branch.update_position(position)
            branch.update_angle(angle)

    # -- gl.vbo.VBOHandlerBase-compatible interface (see class docstring) --

    @_check_types.do
    def render_angle(self, angle: "_angle.Angle") -> "_angle.Angle":
        """
        Give the angle to draw with, which is the angle itself.

        :param angle: The object's angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`

        :returns: The same angle.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        return angle

    @_check_types.do
    def acquire(self) -> None:
        """
        Do nothing; the pooled primitive buffers acquire themselves as needed.
        """

    @_check_types.do
    def release(self) -> None:
        """
        Do nothing.

        Releasing here would tear down the cylinder and sphere buffers that every other
        user of them shares.
        """

    @property
    @_check_types.do
    def ctx(self):
        """
        The current OpenGL context.

        :returns: Qt's current context.
        :rtype: :class:`PySide6.QtGui.QOpenGLContext`

        :raises RuntimeError: No context is current.
        """

        ctx = QtGui.QOpenGLContext.currentContext()
        if ctx is None:
            raise RuntimeError('context has not been acquired')

        return ctx

    @_check_types.do
    def local_mesh(self) -> tuple[np.ndarray, np.ndarray]:
        """
        Build one local space mesh of every branch's geometry at real size.

        Used only for :attr:`vertices` and the local AABB and OBB (bounds and hit
        testing), never for the per frame drawing, which :meth:`render` does piece by
        piece from the pooled buffers.

        :returns: ``(vertices, faces)``, empty arrays when there are no branches.
        :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
        """

        all_vertices = []
        all_faces = []
        offset = 0

        @_check_types.do
        def _add(verts: np.ndarray, faces: np.ndarray) -> None:
            """
            Append one piece to the mesh, offsetting its face indices.

            :param verts: The piece's vertices.
            :type verts: :class:`numpy.ndarray`

            :param faces: The piece's triangle indices.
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
        The packed local mesh, built on first use and then cached.

        :returns: ``(packed, count)``: the vertex and normal data and the vertex count.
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
        The vertex positions of the local mesh.

        :returns: The positions part of the packed data.
        :rtype: :class:`numpy.ndarray`
        """

        packed, count = self._build_mesh()
        return packed[:count * 3]

    @property
    @_check_types.do
    def vertex_count(self) -> int:
        """
        The number of vertices of the local mesh.

        :returns: Vertex count.
        :rtype: int
        """

        return self._build_mesh()[1]

    @property
    @_check_types.do
    def faces(self) -> None:
        """
        There is no index list; the mesh is a plain triangle soup.

        :returns: ``None``.
        :rtype: None
        """

        return None

    @_check_types.do
    def _compute_local_bounds(self) -> None:
        """
        Set ``local_aabb`` and ``local_obb`` from the local mesh.

        Both are zero when the mesh is empty.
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
        Draw the body mesh and then every branch.

        Branches are drawn at the world placement :meth:`apply_transform` computed.
        ``position``, ``angle`` and ``scale`` are used only for the shared body mesh,
        which is in local space and has no per instance cache. A transition has no per
        axis scale of its own, so ``scale`` is ``Point(1, 1, 1)`` in practice.

        The caller (``BaseVar.render``) has already bound ``material``, so it is only
        set again when switching to or from an override. The body mesh can cover
        several branches' bulbs, so it is always drawn in ``material``.

        :param shaders: The faces shader program.
        :type shaders: :class:`~harness_designer.gl.shaders.program.FacesProgram`

        :param position: The transition's position.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :param angle: The transition's angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`

        :param scale: The transition's scale.
        :type scale: :class:`~harness_designer.geometry.point.Point`

        :param smooth: Whether to use smooth shading.
        :type smooth: bool | None

        :param material: The default material.
        :type material: :class:`~harness_designer.gl.materials.GLMaterial` | None

        :param branch_materials: Material overrides keyed by branch ``idx``, used to
                                 light branches up by diameter fit while a wire or
                                 bundle end is dragged near.
        :type branch_materials: dict | None
        """

        overrides = branch_materials or {}
        current_override = None

        with shaders:
            if self._body_vbo is not None:
                # Drawn first, before any per-branch override material
                # gets set below -- this single mesh can cover more than
                # one branch's own bulb at once, so it can't be
                # attributed to any ONE branch; it always draws in the
                # caller's own already-bound default material.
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
class Transition(_base_3d.Base3D):
    """
    The 3D view of a transition.

    Its ``_vbo`` is a :class:`_Body`. All per branch interaction (fit checking, hit
    testing, highlighting) is done here, since the branches are not scene objects
    of their own.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('branch_count', severity=2),
        Attr('_branch_materials', severity=1),
    )

    parent: "_transition.Transition" = None
    db_obj: "_pjt_transition.PJTTransition" = None

    @_check_types.do
    def __init__(self, parent: "_transition.Transition",
                 db_obj: "_pjt_transition.PJTTransition"):
        """
        Build the branches from the part and place them.

        :param parent: The transition wrapper object this view belongs to.
        :type parent: :class:`~harness_designer.objects.transition.Transition`

        :param db_obj: The transition's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_transition.PJTTransition`
        """

        self._part = db_obj.part
        position = db_obj.position3d
        angle = db_obj.angle3d
        color = self._part.color.ui

        material = _materials.Rubber(color)
        branch_count = self.branch_count = self._part.branch_count

        # A plain list of this transition's own real placed
        # PJTTransitionBranch rows, indexed by catalog idx -- Branch
        # itself now owns everything an OLD, separate tip-marker object
        # used to (diameter, world tip position), so there's no longer
        # any local-vs-world position dance needed here at all; each
        # Branch computes its own WORLD tip directly via _Body.
        # apply_transform() below.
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

        # Highlight overrides for hit_test_branch/highlight_branch below
        # -- must exist before super().__init__() is called, since that
        # eventually reaches _render_geometry(), which reads this.
        self._branch_materials: dict[int, _materials.GLMaterial] = {}

        with parent.mainframe.editor3d.context:
            self._body = _Body(self._part, branch_db_objs)
            self._body.apply_transform(position, angle)
            self._body.write_tips_to_db()

        scale = _point.Point(1.0, 1.0, 1.0)

        # _Body stands in directly as this object's own VBO -- see its
        # class docstring (the same "compound handler" pattern
        # shapes.text.Text already establishes for a multi-word string):
        # BaseVar's own render()/_compute_aabb()/_compute_obb()/
        # hit_test_step1/2/3 all talk to self._vbo generically and need no
        # Transition-specific override to draw/bound/pick this correctly
        # (only _render_geometry below is overridden, to thread
        # self._branch_materials through to _Body.render()).
        super().__init__(parent, db_obj, self._body, angle,
                         db_obj.position3d, scale, material)

    @property
    @dump_property(severity=2)
    @_check_types.do
    def branches(self) -> list:
        """
        The transition's branches, ordered by catalog ``idx``.

        Public, unlike ``_body``, since this is the one part of :class:`_Body` outside
        code is meant to use.

        :returns: The :class:`Branch` objects.
        :rtype: list[:class:`Branch`]
        """

        return self._body.branches

    @_check_types.do
    def _render_geometry(self, program: "_shader_program.FacesProgram") -> None:
        """
        Draw the body, passing on the per branch highlight overrides.

        Otherwise the same as ``BaseVar._render_geometry``.

        :param program: The faces shader program.
        :type program: :class:`~harness_designer.gl.shaders.program.FacesProgram`
        """

        if self._vbo is None:
            return

        angle = self._vbo.render_angle(self._angle)

        self._vbo.render(
            program, self._position, angle, self._scale, self.smooth,
            material=self.material, branch_materials=self._branch_materials)

    @_check_types.do
    def branch_fits(self, branch: "Branch", diameter: float) -> bool:
        """
        Test whether a diameter is within a branch's catalog range.

        This is the one compatibility rule shared by every "does this branch light up"
        interaction (dragging a wire, dropping a transition on a bundle end, dragging
        a bundle end).

        :param branch: Branch to test.
        :type branch: :class:`Branch`

        :param diameter: A wire's outside diameter or a bundle's diameter, mm.
        :type diameter: float

        :returns: ``True`` when it fits.
        :rtype: bool
        """

        return branch.min_diameter <= diameter <= branch.max_diameter

    @_check_types.do
    def hit_test_branch(self, point: "_point.Point") -> _Union["Branch", None]:
        """
        Find the nearest branch whose hit sphere contains a point.

        ``point`` is a world point the caller already has, such as the current position
        of a dragged wire or bundle end. For a bare mouse position, where the depth is
        unknown, use :meth:`hit_test_branch_ray`, since a point at a fixed depth would
        not reliably line up with what is under the cursor.

        :param point: World space point.
        :type point: :class:`~harness_designer.geometry.point.Point`

        :returns: The branch, or ``None``.
        :rtype: :class:`Branch` | None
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
    def hit_test_branch_ray(self, origin: np.ndarray, direc: np.ndarray) -> _Union["Branch", None]:
        """
        Find the nearest branch whose hit sphere a ray passes through.

        A real ray against sphere test, not the coarse bounds pool pass of
        ``gl.object_picker.find_object``, for mouse hover. Callers get the ray from
        ``gl.object_picker.build_ray``, the same helper the canvas picker uses.

        :param origin: Ray origin in world space.
        :type origin: :class:`numpy.ndarray`

        :param direc: Unit direction of the ray.
        :type direc: :class:`numpy.ndarray`

        :returns: The branch hit first along the ray, or ``None``.
        :rtype: :class:`Branch` | None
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
    def highlight_branch(self, branch: "Branch", material: "_materials.GLMaterial") -> None:
        """
        Draw a branch in another material until the highlight is cleared.

        It takes effect on the next render; the caller has to trigger the repaint.

        :param branch: Branch to highlight.
        :type branch: :class:`Branch`

        :param material: Material to draw it with.
        :type material: :class:`~harness_designer.gl.materials.GLMaterial`
        """

        self._branch_materials[branch.idx] = material

    @_check_types.do
    def clear_branch_highlight(self, branch: "Branch") -> None:
        """
        Remove one branch's highlight, leaving the others.

        :param branch: Branch to clear.
        :type branch: :class:`Branch`
        """

        self._branch_materials.pop(branch.idx, None)

    @_check_types.do
    def clear_branch_highlights(self) -> None:
        """
        Remove the highlight of every branch.
        """

        self._branch_materials.clear()

    @_check_types.do
    def refresh_branch_diameter(self, branch_db_obj: "_pjt_transition_branch.PJTTransitionBranch") -> None:
        """
        Resize a branch to the diameter stored in its row.

        The view's AABB and OBB are recomputed with it.

        :param branch_db_obj: The branch row whose diameter changed.
        :type branch_db_obj: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`
        """

        for branch in self._body.branches:
            if branch.db_obj is branch_db_obj:
                branch.update_diameter(branch_db_obj.diameter)

        self._body.refresh_mesh()
        self._compute_obb()
        self._compute_aabb()
        self.editor3d.Refresh()

    @_check_types.do
    def highlight_branches_for_diameter(
        self, diameter: float, fit_material: "_materials.GLMaterial",
        no_fit_material: "_materials.GLMaterial",
        exclude: _Union["Branch", None] = None
    ) -> None:
        """
        Highlight every branch by whether a diameter fits it.

        This is the "light up every compatible branch" interaction while a wire or
        bundle end is dragged nearby (see :meth:`branch_fits`).

        :param diameter: A wire's outside diameter or a bundle's diameter, mm.
        :type diameter: float

        :param fit_material: Material for branches the diameter fits.
        :type fit_material: :class:`~harness_designer.gl.materials.GLMaterial`

        :param no_fit_material: Material for branches it does not fit.
        :type no_fit_material: :class:`~harness_designer.gl.materials.GLMaterial`

        :param exclude: A branch to leave as it is, neither highlighted nor cleared,
                        for a wire or bundle end already attached to it.
        :type exclude: :class:`Branch` | None
        """

        for branch in self._body.branches:
            if branch is exclude:
                continue

            material = fit_material if self.branch_fits(branch, diameter) else no_fit_material
            self.highlight_branch(branch, material)

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the transition is drawn with smooth shading.

        :returns: The row's own setting, or the editor's ``smooth_transitions`` default when
                  the row has none.
        :rtype: bool
        """

        # getattr, not direct attribute access -- a PreviewTransition
        # subclass (ui/dialogs/transition_editor/preview.py) sets db_obj
        # to a catalog Transition, which has no `smooth` column/property
        # at all (only a placed PJTTransition does).
        smooth = self.db_obj.smooth if isinstance(self.db_obj, _pjt_transition.PJTTransition) else None
        if smooth is None:
            smooth = Config.renderer.smooth_transitions

        return smooth

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        """
        Store the smoothing setting on the view and on the database row.

        :param value: ``True`` or ``False``, or ``None`` to follow the editor's
                      default.
        :type value: bool | None
        """

        self._smooth = value

        try:
            self.db_obj.smooth = value
        except AttributeError:
            pass

    @_check_types.do
    def build(self) -> None:
        """
        Build the branches again and recompute the view's boxes.

        Used after a branch's definition or diameter changes. Every branch is placed
        again and its tip stored, forced, since a rebuild means the branches need
        their real placement applied again.
        """

        branch_db_objs = [b.db_obj for b in self._body.branches]

        self._body.rebuild(self._part, branch_db_objs)
        self._body.apply_transform(self._position, self._angle)
        self._body.write_tips_to_db(force=True)

        # _Body.apply_transform() already refreshed local_aabb/local_obb
        # (see its own _compute_local_bounds) -- these two just re-derive
        # this object's WORLD aabb/obb from that fresh local data, exactly
        # as BaseVar.__init__ itself does once, up front (self._vbo.
        # is_dirty is always False for a _Body -- see its own docstring
        # for why that's this method's job instead).
        with self.editor3d.context:
            self._compute_aabb()
            self._compute_obb()

        self.editor3d.Refresh()

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
        """
        Place the branches for a new angle, then do the base update.

        :param angle: The angle that changed.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        self._body.apply_transform(self._position, angle)
        self._body.write_tips_to_db(force=True)

        super()._update_angle(angle)

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Place the branches for a new position, then do the base update.

        :param position: The position point that changed.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        self._body.apply_transform(position, self._angle)
        self._body.write_tips_to_db(force=True)

        super()._update_position(position)

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame", part_id: bytes | None = None
    ) -> _Union["_transition.Transition", None]:
        """
        Create a transition and arm the session that snaps it onto a bundle.

        The part is the one given, else the database editor's selection, else picked in
        a part search dialog. The transition and its branch rows are made with every
        branch at the origin and hidden; hovering moves and rebuilds it once a bundle
        is snapped. Placement is always interactive and takes no housing or bundle.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param part_id: Database id of the catalog transition, ``None`` to choose one.
        :type part_id: bytes | None

        :returns: The new wrapper object, or ``None`` when the part search was
                  cancelled.
        :rtype: :class:`~harness_designer.objects.transition.Transition` | None
        """

        from ...ui.dialogs import part_search as _part_search
        from ...ui.editor_db import transition as _trans_editor_page
        from ...add_handlers.editor_3d import transition as _add_transition
        from .. import transition as _transition_facade

        canvas = mainframe.editor3d.editor

        if part_id is None:
            part_id = mainframe.editor_db.editor.transitions.GetSelection()

        if part_id is None:
            dlg = _part_search.SearchDialog(
                mainframe, _trans_editor_page.TransitionsPage, mainframe.global_db.transitions_table,
                'Add Transition')

            if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                part_id = dlg.GetValue()
            else:
                part_id = None

            dlg.deleteLater()

            if part_id is None:
                return None

        ptables = mainframe.project.ptables
        part = ptables.global_db.transitions_table[part_id]

        highlight_material = _materials.Plastic(
            _color.Color(*_config.Config.colors.add_object.bundle_highlight))

        # Preview: all branch points at the origin -- _build_model fires in
        # Transition.__init__ and positions them locally; hover repositions
        # and rebuilds the whole thing once a bundle is snapped.
        center_db = ptables.pjt_points3d_table.insert(0.0, 0.0, 0.0)
        # NOT a bare Angle() -- that leaves its euler cache uninitialized
        # (Angle.x/.y/.z/.as_euler_float all return nan "or nan when
        # UNKNOWN", by design, until an Angle is built via from_euler()/
        # has a real euler cache set some other way). pjt_transitions_
        # table.insert() immediately stringifies this angle for storage
        # (`angle3d=str(list(angle.as_euler_float))`), so a bare Angle()
        # here writes the literal text "[nan, nan, nan]" to the database
        # -- which a subsequent read (angle3d's getter uses plain eval(),
        # not ast.literal_eval/json.loads) then crashes on with
        # `NameError: name 'nan' is not defined`, since bare eval() has no
        # `nan` bound in its namespace. from_euler(0, 0, 0) has a real,
        # valid cache from the start.
        init_angle = _angle.Angle.from_euler(0.0, 0.0, 0.0)
        name = f'{part.manufacturer.name} {part.part_number}'

        transition_db = ptables.pjt_transitions_table.insert(
            part_id, name, center_db.db_id, init_angle)

        for branch_id in range(1, part.branch_count + 1):
            g_br = part.branches[branch_id - 1]
            pt_db = ptables.pjt_points3d_table.insert(0.0, 0.0, 0.0)
            ptables.pjt_transition_branches_table.insert(
                g_br.db_id, transition_db.db_id, pt_db.db_id, branch_id, float(g_br.min_dia))

            # No pjt_concentrics row created here -- a transition branch no
            # longer needs one at all (see PJTTransitionBranch.concentric/
            # .wires, made independent of the concentric-twisting tables
            # entirely). Concentric twisting is being redesigned -- not
            # every harness is concentric-twisted -- so transitions should
            # carry no attachment to it, per the user (2026-09-27).

        facade = _transition_facade.Transition(mainframe, transition_db)
        facade.obj3d.is_visible = False

        handler = _add_transition.Transition(canvas, facade, part_id, part, highlight_material)
        facade.obj3d._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.obj3d

        return facade

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Route a mouse event to the placement session or to the base handling.

        While a session armed by :meth:`start_add` is active the event goes to it, and
        the session is dropped once it has finished. Otherwise the generic drag and
        rotation handling of
        :class:`~harness_designer.objects.objects_3d.base_3d.Base3D` applies.

        :param last_pos: Mouse position at the previous event.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Mouse position of this event.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse moved since the button went down.
        :type had_motion: bool

        :param interaction_type: Which mouse event this is.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Wrapper object under the mouse, or ``None``.
        :type clicked_object: :class:`~harness_designer.objects.ObjectBase` | None

        :returns: ``True`` when the event was consumed.
        :rtype: bool
        """

        from ...add_handlers.editor_3d import transition as _add_transition  # NOQA -- avoid a cycle at import time

        if isinstance(self._active_handler, _add_transition.Transition):
            # A local reference, not another read of self._active_handler
            # below -- a CANCEL can delete this object's own facade,
            # whose generic delete() sees self._active_handler is this
            # same handler and clears it right there, before this call
            # even returns (see objects_3d.wire.Wire.handle_interaction).
            handler = self._active_handler
            handled = handler(
                last_pos, current_pos, had_motion, interaction_type, clicked_object)

            if handler.is_finished and self._active_handler is handler:
                self._active_handler = None

            return handled

        return super().handle_interaction(
            last_pos, current_pos, had_motion, interaction_type, clicked_object)

    @_check_types.do
    def get_context_menu(self) -> _Union["TransitionMenu", "BranchMenu"]:
        """
        Build the right click menu for the transition or one of its branches.

        A :class:`BranchMenu` is returned when the right click landed on a branch's hit
        sphere (:meth:`hit_test_branch_ray`, the same test the placement session uses
        for hover). A branch is not a pickable object of its own, so this is the only
        way to reach a branch menu.

        :returns: A new menu.
        :rtype: :class:`TransitionMenu` | :class:`BranchMenu`
        """

        from ...gl import object_picker as _object_picker

        canvas = self.mainframe.editor3d.editor

        click_pos = self._context_menu_click_pos
        branch = None
        if click_pos is not None:
            origin, direc = _object_picker.build_ray(click_pos, canvas.camera)
            if origin is not None:
                branch = self.hit_test_branch_ray(origin, direc)

        if branch is not None:
            return BranchMenu(canvas, self, branch)

        return TransitionMenu(canvas, self)


class TransitionMenu(QtWidgets.QMenu):
    """
    The right click menu of a whole transition.

    Rotate and mirror (of the rigid body as a whole), Delete and Properties. Per
    branch actions are reached by right clicking a branch (see
    :class:`BranchMenu`).
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_3d.Editor3DPanel", selected: "Transition"):
        """
        Build the menu entries.

        :param canvas: The 3D editor's canvas panel.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param selected: The transition view the menu was opened on.
        :type selected: :class:`Transition`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        rotate_menu = _context_menus.Rotate3DMenu(canvas, selected.parent)
        self.addMenu(rotate_menu)

        mirror_menu = _context_menus.Mirror3DMenu(canvas, selected.parent)
        self.addMenu(mirror_menu)

        self.addSeparator()
        action = self.addAction('Delete')
        action.triggered.connect(self.on_delete)

        self.addSeparator()
        action = self.addAction('Properties')
        action.triggered.connect(self.on_properties)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this transition from the project.
        """

        _menu_ops.delete_object(self.selected)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Open the properties dialog for this transition.
        """

        _menu_ops.show_properties(self.selected)


class BranchMenu(QtWidgets.QMenu):
    """
    The right click menu of a single branch: just Add Bundle.

    The entry is disabled once the branch has a bundle attached (see
    ``PJTTransitionBranch.bundle``). Everything else stays on the transition as a
    whole (see :class:`TransitionMenu`), since a branch has no identity to rotate,
    mirror or delete on its own.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_3d.Editor3DPanel", transition: "Transition", branch: "Branch"):
        """
        Build the Add Bundle entry.

        :param canvas: The 3D editor's canvas panel.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param transition: The transition view that owns the branch.
        :type transition: :class:`Transition`

        :param branch: The branch that was right clicked.
        :type branch: :class:`Branch`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.transition = transition
        self.branch = branch

        action = self.addAction('Add Bundle')
        action.setEnabled(branch.db_obj is not None and branch.db_obj.bundle is None)
        action.triggered.connect(self.on_add_bundle)

    @_check_types.do
    def on_add_bundle(self) -> None:
        """
        Start a new bundle whose start point attaches to this branch.

        See
        :meth:`~harness_designer.objects.objects_3d.bundle.Bundle.start_add_from_branch`.
        """

        from . import bundle as _bundle_3d

        mainframe = self.transition.mainframe
        transition = self.transition.parent
        branch = self.branch

        @_check_types.do
        def _do() -> None:
            """
            Run the bundle's placement start from this branch.
            """

            _bundle_3d.Bundle.start_add_from_branch(mainframe, transition, branch)

        QtCore.QTimer.singleShot(0, _do)
