# © 2025-2026 Kevin G. Schlosser

"""
The 3D view of a bundle and its context menu.

A bundle is drawn as one plain tube along its path, through the tube drawing
of :class:`~harness_designer.objects.mixins.tube.TubeMixin`.
"""

from typing import TYPE_CHECKING, Union as _Union

import math
import weakref
from collections.abc import Iterator

import numpy as np
from PySide6 import QtCore, QtWidgets

from ...geometry import point as _point
from ...geometry import line as _line
from ...geometry import angle as _angle
from . import base_3d as _base_3d
from . import menu_ops as _menu_ops
from ...gl.canvas_base import interaction as _interaction
from ...shapes import cylinder as _cylinder
from ...shapes import sphere as _sphere
from ... import config as _config
from ...gl import materials as _materials
from . import mixins as _mixins
from ..mixins import tube as _tube
from ..mixins import waypoint_handles as _handles
from ... import utils as _utils
from ...handlers import bundle_diameter as _bundle_diameter
from ... import check_types as _check_types
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ...ui.editor_3d import editor_3d as _editor_3d
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_bundle as _pjt_bundle
    from ...database.global_db import bundle_cover as _bundle_cover
    from .. import bundle as _bundle
    from .. import transition as _transition_obj
    from ...gl import shaders as _shaders
    from ... import ui as _ui
    from . import wire as _wire_3d
    from . import transition as _transition_3d


Config = _config.Config.editor_3d


@capturable()
class Bundle(_base_3d.Base3D, _mixins.WireTypeMixin, _tube.TubeMixin, _handles.WaypointOwnerMixin):
    """
    The 3D view of a bundle: a tube along start, waypoints and stop.

    The path's corners are drawn rounded, and the drawn tube is as wide as the
    bundle's effective diameter. A selected bundle casts the outline of its drawn
    path on the floor and its waypoints are its drag handles (see
    :class:`~harness_designer.objects.mixins.waypoint_handles.WaypointOwnerMixin`).

    ``_scale.x`` and ``_scale.y`` hold the diameter and ``_scale.z`` the total
    length of the path.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_diameter', severity=2),
        Attr('_p1', severity=2),
        Attr('_p2', severity=2),
        Attr('_waypoint_points', severity=1),
    )

    parent: "_bundle.Bundle" = None
    db_obj: "_pjt_bundle.PJTBundle" = None

    # A bundle is one plain tube: no conductors of its own (objects/mixins/tube.py draws it from the single-tube look) and no stripe
    _twist = None
    _stripe_material = None

    # it casts the outline of its drawn path on the floor, not a rectangle per section
    _floor_projection_enabled = False

    @_check_types.do
    def __init__(self, parent: "_bundle.Bundle",
                 db_obj: "_pjt_bundle.PJTBundle"):
        """
        Build the tube from the bundle's current path.

        The diameter is ``handlers.bundle_diameter.effective_diameter``: the larger of
        what the bundle's own wires need and the catalog minimum of any transition
        branch it is plugged into (growing that branch's diameter to match, as a side
        effect, when the wires need more room than the branch's minimum allows).

        :param parent: The bundle wrapper object this view belongs to.
        :type parent: :class:`~harness_designer.objects.bundle.Bundle`

        :param db_obj: The bundle's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`
        """

        with parent.mainframe.editor3d.context:
            self._init_tubes()
            self._part = db_obj.part

            # See handlers.bundle_diameter's own module docstring: the
            # larger of what this bundle's own wires need and the
            # catalog minimum of any transition branch it's plugged
            # into (growing that branch's own diameter to match as a
            # side effect, when the wires need more room than the
            # branch's own minimum allows) -- replaces the previous
            # concentric-or-part-min-dia-only fallback, which ignored
            # both real wire sizing (for a non-concentric bundle) and
            # any attached branch entirely.
            self._diameter = _bundle_diameter.effective_diameter(db_obj)

            color = self._part.color.ui
            material = _materials.Rubber(color)

            start_layout = db_obj.start_layout
            stop_layout = db_obj.stop_layout

            self._is_start_clickable = start_layout is None
            self._is_stop_clickable = stop_layout is None

            self._p1 = db_obj.start_position3d
            self._p2 = db_obj.stop_position3d

            # Live Point objects for every interior waypoint (idx order), kept
            # in sync with the DB via refresh_waypoints() -- called by whichever
            # handler adds/removes/reorders this bundle's own waypoints
            # (handlers.bundle_layout_handler, handlers.bundle_topology).
            self._waypoint_points: list[_point.Point] = []

            position = self._p1
            angle = _angle.Angle()
            scale = _point.Point(self._diameter, self._diameter, 0.0)
            vbo = _cylinder.create_vbo()

            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

            # Track wires grouped inside this bundle using weak references --
            # unrelated to the waypoint/sibling-graph work above; see
            # objects.bundle.Bundle.set_sibling for this bundle's own trunk-end
            # sibling (a Transition), which is a separate mechanism entirely.
            self._wires: list[weakref.ReferenceType] = []  # List of weak references to Wire objects

            self._p2.bind(self._update_position)

            # self.db_obj is only valid from here on (set by Base3D.__init__
            # above) -- this is the first point waypoints3d/for_bundle can be
            # queried, so the initial waypoint bind and the real (possibly
            # multi-segment) geometry recompute both happen here, not earlier.
            self._bind_waypoints()
            self._recalculate_geometry()

    @staticmethod
    @_check_types.do
    def _new_placeholder_bundle_db(
            mainframe: "_ui.MainFrame", part_id: bytes, part: "_bundle_cover.BundleCover",
    ) -> "_pjt_bundle.PJTBundle":
        """
        Insert a ``pjt_bundles`` row spanning two points at the origin.

        Shared by :meth:`start_add` and :meth:`start_add_from_branch` so the two entry
        points can't drift apart.

        No ``pjt_concentrics`` row is created here (2026-09-29, user decision:
        concentrics are detached from bundles for now). Concentric twisting is being
        redesigned and not every harness is concentric twisted, so a skeleton bundle
        carries no attachment to it at all, the same treatment
        ``PJTTransitionBranch`` already got (BUNDLE_PLACEMENT.md section 9 #5).
        ``PJTBundle.concentric``, everything derived from it (``.wires``,
        ``.diameter``, this view's diameter and colour seeding, the bundle layout's)
        returns ``None`` or an empty default instead of failing when no concentric row
        exists.

        :param mainframe: Main application frame, which holds the open project.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param part_id: Database id of the bundle cover part.
        :type part_id: bytes

        :param part: The bundle cover part, used to name the row.
        :type part: :class:`~harness_designer.database.global_db.bundle_cover.BundleCover`

        :returns: The new row.
        :rtype: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`
        """

        ptables = mainframe.project.ptables

        start_db = ptables.pjt_points3d_table.insert(0.0, 0.0, 0.0)
        stop_db = ptables.pjt_points3d_table.insert(0.0, 0.0, 0.0)

        name = f'{part.manufacturer.name} {part.part_number}'
        return ptables.pjt_bundles_table.insert(part_id, name, start_db.db_id, stop_db.db_id)

    @classmethod
    @_check_types.do
    def start_add(cls, mainframe: "_ui.MainFrame") -> _Union["_bundle.Bundle", None]:
        """
        Start placing a new, empty bundle from the toolbar.

        This is skeleton first placement (BUNDLE_PLACEMENT.md section 3): the toolbar
        "Add Bundle" is always free and interactive and takes no housing or wire. A
        bundle starts empty and wires are routed onto it afterwards.

        The bundle cover is taken from the database editor's selection or else from a
        part search dialog. A hidden placeholder with both ends at the origin is armed
        right away, so the first hover moves the growing (start) point to the cursor,
        or onto a free transition branch under it.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :returns: The wrapper object of the bundle being placed, or ``None`` when the
                  part search was cancelled.
        :rtype: :class:`~harness_designer.objects.bundle.Bundle` | None
        """

        from ...ui.dialogs import part_search as _part_search
        from ...ui import editor_db as _editor_db
        from ...add_handlers.editor_3d import bundle as _add_bundle
        from .. import bundle as _bundle_facade

        canvas = mainframe.editor3d.editor

        part_id = mainframe.editor_db.editor.bundle_covers.GetSelection()

        if part_id is None:
            dlg = _part_search.SearchDialog(
                mainframe, _editor_db.BundleCoversPage, mainframe.global_db.bundle_covers_table,
                'Add Bundle')

            if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                part_id = dlg.GetValue()
            else:
                part_id = None

            dlg.deleteLater()

            if part_id is None:
                return None

        ptables = mainframe.project.ptables
        part = ptables.global_db.bundle_covers_table[part_id]

        bundle_db = cls._new_placeholder_bundle_db(mainframe, part_id, part)

        facade = _bundle_facade.Bundle(mainframe, bundle_db)
        diameter = float(part.min_dia)
        facade.obj3d._diameter = diameter  # NOQA
        facade.obj3d.scale.x = diameter
        facade.obj3d.scale.y = diameter
        facade.obj3d.is_visible = False

        handler = _add_bundle.Bundle(
            canvas, facade, part, phase=0,
            diameter_lo=diameter, diameter_hi=float(part.max_dia))
        facade.obj3d._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.obj3d

        return facade

    @classmethod
    @_check_types.do
    def start_add_from_branch(
        cls, mainframe: "_ui.MainFrame", transition: "_transition_obj.Transition",
        branch: "_transition_3d.Branch"
    ) -> _Union["_bundle.Bundle", None]:
        """
        Start placing a new bundle that begins on a transition branch.

        Started only from a branch's context menu
        (``objects_3d.transition.BranchMenu.on_add_bundle``), never from the toolbar
        (see :meth:`start_add` for that).

        It builds the same placeholder and session as :meth:`start_add` (phase 0) and
        then replays a phase 0 click on the branch (``_handle_first_click``, which
        reads only the session's ``_hovered_branch``, never the mouse position passed
        to it), so the start is attached through the session's own attach path
        (diameter narrowing, the branch's diameter raised to match, the joint bundle
        layout) instead of a second copy of it.

        Only a bundle cover whose diameter range overlaps the branch's can be used:
        the database editor's selected cover is used only if it already fits, else the
        part search dialog is opened, pre-filtered to the covers that do.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param transition: Wrapper object of the transition that owns the branch.
        :type transition: :class:`~harness_designer.objects.transition.Transition`

        :param branch: The branch the bundle's start is attached to.
        :type branch: :class:`~harness_designer.objects.objects_3d.transition.Branch`

        :returns: The wrapper object of the bundle being placed, or ``None`` when the
                  part search was cancelled.
        :rtype: :class:`~harness_designer.objects.bundle.Bundle` | None
        """

        from ...ui.dialogs import part_search as _part_search
        from ...ui import editor_db as _editor_db
        from ...add_handlers.editor_3d import bundle as _add_bundle
        from .. import bundle as _bundle_facade

        canvas = mainframe.editor3d.editor
        ptables = mainframe.project.ptables
        covers_table = ptables.global_db.bundle_covers_table

        @_check_types.do
        def _fits(cover) -> bool:
            """
            Test whether a bundle cover's diameter range overlaps the branch's.

            :param cover: Catalog bundle cover to test.
            :type cover: :class:`~harness_designer.database.global_db.bundle_cover.BundleCover`

            :returns: ``True`` when the two ranges overlap.
            :rtype: bool
            """

            return (float(cover.max_dia) >= branch.min_diameter and
                    float(cover.min_dia) <= branch.max_diameter)

        part_id = mainframe.editor_db.editor.bundle_covers.GetSelection()
        part = covers_table[part_id] if part_id is not None else None

        if part is None or not _fits(part):
            params = _part_search.SearchParameters()
            params.add('max_dia', _part_search.SearchTerm(
                operator='>=', value=str(branch.min_diameter)))
            params.add('min_dia', _part_search.SearchTerm(
                operator='<=', value=str(branch.max_diameter)))

            dlg = _part_search.SearchDialog(
                mainframe, _editor_db.BundleCoversPage, covers_table, 'Add Bundle',
                initial_params=params)

            if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                part_id = dlg.GetValue()
            else:
                part_id = None

            dlg.deleteLater()

            if part_id is None:
                return None

            part = covers_table[part_id]

        bundle_db = cls._new_placeholder_bundle_db(mainframe, part_id, part)

        facade = _bundle_facade.Bundle(mainframe, bundle_db)
        diameter = float(part.min_dia)
        facade.obj3d._diameter = diameter  # NOQA
        facade.obj3d.scale.x = diameter
        facade.obj3d.scale.y = diameter
        facade.obj3d.is_visible = False

        handler = _add_bundle.Bundle(
            canvas, facade, part, phase=0,
            diameter_lo=diameter, diameter_hi=float(part.max_dia))
        facade.obj3d._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.obj3d

        handler._hovered_branch = (transition, branch)  # NOQA
        handler._handle_first_click(None)  # NOQA -- reads only _hovered_branch

        return facade

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Route a mouse event to a waypoint drag, placement session or path drag.

        An armed waypoint drag gets the event first, then an add session (see
        :meth:`start_add`), then an armed drag of the bundle. Otherwise a left press
        on the already selected bundle arms the drag of the waypoint whose handle was
        pressed, or else the rigid drag of the whole path.

        This class drags differently from the generic single position drag, so this is
        a full override that does not call the base class.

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

        from ...add_handlers.editor_3d import bundle as _add_bundle  # NOQA -- avoid a cycle at import time

        if self._waypoint_drag:
            return self._handle_waypoint_drag(last_pos, current_pos, interaction_type)

        if isinstance(self._active_handler, _add_bundle.Bundle):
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

        if self._active_handler is not None:
            if interaction_type is _interaction.MouseInteraction.MOVE:
                self._active_handler(current_pos - last_pos, current_pos)
                return True

            if interaction_type is _interaction.MouseInteraction.LEFT_UP:
                self._active_handler.delete()
                self._active_handler = None
                # No real drag happened -- let a plain click-release fall
                # through to the default select/deselect toggle instead of
                # being eaten here (see objects_3d.base_3d.handle_interaction).
                return had_motion

            return False

        if (
            interaction_type is not _interaction.MouseInteraction.LEFT_DOWN or
            clicked_object is not self.parent or
            self.parent.mainframe.get_selected() is not self.parent or
            not self.can_drag()
        ):
            return False

        # a press on one of this object's waypoint handles drags that waypoint (objects/mixins/waypoint_handles.py)
        if self._arm_waypoint_drag(current_pos):
            return True

        from ...drag_handlers.editor_3d import bundle as _drag_bundle  # NOQA -- avoid a cycle at import time (drag_handlers.editor_3d -> move_arrows -> base_3d)

        self._active_handler = _drag_bundle.Bundle(self.editor3d.editor, self.parent, current_pos)
        return True

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the bundle is drawn with smooth shading.

        :returns: The row's own setting, or the editor's ``smooth_bundles`` default when
                  the row has none.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_bundles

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

    @property
    @_check_types.do
    def diameter(self) -> float:
        """
        The diameter the bundle is drawn at.

        :returns: Diameter in mm.
        :rtype: float
        """

        return self._diameter

    @diameter.setter
    @_check_types.do
    def diameter(self, value: float) -> None:
        """
        Set the drawn diameter.

        ``_scale.x`` and ``_scale.y`` hold the diameter itself, not a radius, matching
        ``__init__`` and :meth:`set_diameter`. Halving it into a radius here once drew
        the bundle at half its real diameter whenever this property was the one that
        set it (found 2026-10-01 while wiring up ``handlers.bundle_diameter``).

        :param value: Diameter in mm.
        :type value: float
        """

        # self._scale.x/.y hold the rendered diameter directly, not a
        # radius -- matches __init__'s own scale = Point(self._diameter,
        # self._diameter, 0.0) and set_diameter's own self._scale.x =
        # value exactly. This setter used to halve it into a radius
        # instead, rendering the bundle at half its real diameter
        # whenever this property (rather than __init__ or set_diameter)
        # was the one to set it -- confirmed wrong against both of those
        # while wiring up handlers.bundle_diameter (2026-10-01).
        self._diameter = value
        self._scale.x = value
        self._scale.y = value

    @_check_types.do
    def _bind_waypoints(self) -> None:
        """
        Bind the position callback to the current interior waypoints.

        The callback is first unbound from whatever set was bound before. Called at
        construction and again (through :meth:`refresh_waypoints`) by any handler that
        adds, removes or reorders the bundle's waypoints, so the live callbacks always
        match the current set.

        The waypoint rows are held on to: a point writes its moves back to its row
        through a weak callback, so a move is saved only while something holds the row.
        """

        for point in self._waypoint_points:
            point.unbind(self._update_position)

        # The rows are kept: a point writes its moves back to its row through a weak callback, so a move is saved only while
        # something holds the row. A waypoint that has a layout is held by it; a cable's has none, so this is what saves its moves.
        self._waypoint_rows = list(self.db_obj.waypoints3d)
        self._waypoint_points = [row.point for row in self._waypoint_rows]

        for point in self._waypoint_points:
            point.bind(self._update_position)

    @_check_types.do
    def refresh_waypoints(self) -> None:
        """
        Catch up after the bundle's waypoint rows have changed.

        Handlers call this after waypoints are added, removed or reordered, so the
        live callbacks, the length and the geometry all follow.
        """

        self._bind_waypoints()
        self._recalculate_geometry()
        self.editor3d.Refresh()

    @_check_types.do
    def refresh_diameter(self) -> None:
        """
        Recompute the effective diameter and redraw with it.

        Handlers call this after anything that could change the diameter (the wires in
        the bundle or the branches it is attached to, see
        ``handlers.bundle_diameter``). Growing an attached branch's ``diameter`` to
        match, when the wires need more room than its minimum allows, is a side effect
        of the computation.
        """

        self.diameter = _bundle_diameter.effective_diameter(self.db_obj)
        self._recalculate_geometry()
        self.editor3d.Refresh()

    @_check_types.do
    def set_start_position(self, point: _point.Point) -> None:
        """
        Make a different point the bundle's start.

        This is not a merge (see ``Point.attach`` for that): the old start point is
        left alone as an independent point, and ``point`` must already be exactly where
        the bundle should start, since nothing here moves it.

        :param point: The new start point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._p1.unbind(self._update_position)
        self._p1 = point
        self._p1.bind(self._update_position)
        self._recalculate_geometry()

    @_check_types.do
    def set_stop_position(self, point: _point.Point) -> None:
        """
        Make a different point the bundle's stop.

        See :meth:`set_start_position`.

        :param point: The new stop point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._p2.unbind(self._update_position)
        self._p2 = point
        self._p2.bind(self._update_position)
        self._recalculate_geometry()

    @_check_types.do
    def _update_scale(self, scale: _point.Point) -> None:
        """
        Ignore scale changes; the scale here is derived from the path.

        :param scale: The changed scale point.
        :type scale: :class:`~harness_designer.geometry.point.Point`
        """

        pass

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
        """
        Recompute the geometry from the path when the angle changes.

        :param angle: The changed angle, which is not used.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        self._update_position(None)

    def _single_radius(self) -> float:
        """
        Half the bundle's diameter, which can change.

        See :attr:`diameter` and :meth:`set_diameter`.

        :returns: Radius of the drawn tube in mm.
        :rtype: float
        """

        return self._scale.x * 0.5

    @_check_types.do
    def _endpoint_diameter(self) -> float:
        """
        The diameter used to size the endpoint snap tolerance.

        :returns: The row's ``diameter`` value, in mm.
        :rtype: float
        """

        return self.db_obj.diameter

    @_check_types.do
    def _recalculate_geometry(self) -> None:
        """
        Recompute the length, overall angle, OBB and AABB from the path.

        The cached tube plan is dropped. Each segment's position, angle and scale for
        drawing and picking are worked out when they are needed; only the values that
        code outside this class still reads (``scale``, ``angle``, ``obb``, ``aabb``)
        are kept here. The angle is the direction from start to stop and is not used
        for drawing.
        """

        self._twist_plan = None

        segments = self._segments()

        total_length = 0.0
        for seg_p1, seg_p2 in segments:
            total_length += float(np.linalg.norm(seg_p2 - seg_p1))

        if total_length < 0.001:
            total_length = 0.001  # Prevent zero length

        self._scale.z = total_length

        # Aggregate angle: the overall start->stop chord direction. Not
        # used for drawing (each segment computes its own), kept only for
        # any other code reading .angle on a bundle.
        a = self._p1.as_numpy
        b = self._p2.as_numpy
        chord = b - a
        chord_length = float(np.linalg.norm(chord))
        if chord_length >= 0.001:
            angle = self._rotation_from_direction(chord / chord_length)
            self._angle._q = angle._q  # NOQA

        self._compute_obb()
        self._compute_aabb()

    @_check_types.do
    def _update_position(self, _: _point.Point | None) -> None:
        """
        Recompute the geometry as soon as a point of the path moves.

        Bound to both end points and every interior waypoint (see
        :meth:`_bind_waypoints`), so the scale, OBB and AABB are current before the
        next repaint rather than at the next render.

        :param _: The point that moved, which is not used.
        :type _: :class:`~harness_designer.geometry.point.Point` | None
        """

        self._recalculate_geometry()

    @_check_types.do
    def _segment_transforms(self) -> Iterator[tuple[_point.Point, _angle.Angle, _point.Point, float]]:
        """
        Work out the transform of every segment of the current path.

        Computed on each call, since the waypoints can change at any time. Segments of
        zero length are skipped. The segments are straight; the rounding of the drawn
        corners is not applied.

        :returns: Yields ``(position, angle, scale, length)`` for each segment.
        :rtype: Iterator[tuple[:class:`~harness_designer.geometry.point.Point`,
                :class:`~harness_designer.geometry.angle.Angle`,
                :class:`~harness_designer.geometry.point.Point`, float]]
        """

        diameter = self._scale.x

        for seg_p1, seg_p2 in self._segments():
            seg_vec = seg_p2 - seg_p1
            seg_len = float(np.linalg.norm(seg_vec))
            if seg_len < 1e-6:
                continue

            direction = seg_vec / seg_len
            seg_angle = self._rotation_from_direction(direction)
            seg_position = _point.Point(*seg_p1)
            seg_scale = _point.Point(diameter, diameter, seg_len)

            yield seg_position, seg_angle, seg_scale, seg_len

    @_check_types.do
    def _compute_obb(self) -> None:
        """
        Set the OBB to the axis aligned envelope of every segment.

        A single rigid oriented box has no meaningful orientation for a bundle with
        more than one bend, so this is the same envelope as :meth:`_compute_aabb`, in
        the eight corner form picking expects. It is conservative but always correct;
        :meth:`hit_test_step3` does the precise, per segment mesh test.
        """

        if self._is_deleted:
            # the pool slot may belong to another object by now
            return

        if self._vbo is None:
            return

        corners = self._segment_world_corners()
        if corners is None:
            return

        mins = corners.min(axis=0)
        maxs = corners.max(axis=0)

        # Pool corner order (utils.bounding_boxes.compute_obb): 1 toggles x,
        # 3 toggles y, 4 toggles z -- see objects_schematic.wire.Wire.
        # _store_obb for what the AABB corner order did to picking.
        obb = np.array([
            [mins[0], mins[1], mins[2]], [maxs[0], mins[1], mins[2]],
            [maxs[0], maxs[1], mins[2]], [mins[0], maxs[1], mins[2]],
            [mins[0], mins[1], maxs[2]], [maxs[0], mins[1], maxs[2]],
            [maxs[0], maxs[1], maxs[2]], [mins[0], maxs[1], maxs[2]],
        ], dtype=np.float32)

        if self._obb is None:
            self._obb = self._obb_manager.read(self._obb_index)
            self._obb[:] = obb
        else:
            self._obb[:] = obb

    @_check_types.do
    def _compute_aabb(self) -> None:
        """
        Set the AABB to the envelope of every segment.

        See :meth:`_compute_obb`.
        """

        if self._is_deleted:
            # the pool slot may belong to another object by now
            return

        if self._vbo is None:
            return

        corners = self._segment_world_corners()
        if corners is None:
            return

        aabb = _utils.adjust_aabb(corners)

        self._aabb[:] = aabb

    @_check_types.do
    def _segment_world_corners(self) -> np.ndarray:
        """
        Collect the world space box corners of every segment.

        These eight corners per segment are what the OBB and AABB envelopes are built
        from. When every segment has zero length the start point is repeated eight
        times, which is still a valid, if trivial, bound.

        :returns: Array of corner points, one row per corner.
        :rtype: :class:`numpy.ndarray`
        """

        local_min = self._vbo.local_aabb[0]
        local_max = self._vbo.local_aabb[1]
        x1, y1, z1 = local_min
        x2, y2, z2 = local_max

        local_corners = np.array([
            [x1, y1, z1], [x1, y1, z2],
            [x1, y2, z1], [x1, y2, z2],
            [x2, y1, z1], [x2, y1, z2],
            [x2, y2, z1], [x2, y2, z2]
        ], dtype=np.float32)

        all_corners = []
        for seg_position, seg_angle, seg_scale, _seg_len in self._segment_transforms():
            corners = local_corners * seg_scale.as_numpy
            corners = corners @ seg_angle
            corners = corners + seg_position.as_numpy
            all_corners.append(corners)

        if not all_corners:
            # Every sub-segment is degenerate (start and stop, and any
            # waypoints between them, all coincide) -- a point-sized box
            # at the bundle's own position is still a valid, if trivial,
            # bound (see objects.objects_3d.wire's identical fallback).
            point = self._p1.as_numpy
            return np.tile(point, (8, 1)).astype(np.float32)

        return np.concatenate(all_corners, axis=0)

    @_check_types.do
    def hit_test_step3(self, ray_origin: np.ndarray, ray_dir: np.ndarray) -> bool:
        """
        Test a picking ray against the mesh of every segment.

        Each segment's own transformed triangles are tested, instead of assuming one
        rigid transform for the whole bundle. A ray that misses the tube still hits
        when it passes through a waypoint handle of the selected bundle.

        :param ray_origin: Origin of the ray in world space.
        :type ray_origin: :class:`numpy.ndarray`

        :param ray_dir: Direction of the ray.
        :type ray_dir: :class:`numpy.ndarray`

        :returns: ``True`` when the ray hits.
        :rtype: bool
        """

        if self._vbo is None:
            return False

        vertices_local = self._vbo.vertices.reshape(-1, 3)
        if len(vertices_local) % 3:
            return False

        for seg_position, seg_angle, seg_scale, _seg_len in self._segment_transforms():
            ray_object = ray_origin - seg_position.as_numpy

            vertices = (vertices_local * seg_scale.as_numpy) @ seg_angle
            verts = vertices.reshape(-1, 3, 3)

            if self._ray_triangles_intersect_vectorized(ray_object, ray_dir, verts):
                return True

        return self._handle_hit(ray_origin, ray_dir)

    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the bundle by handing it to the frame's tube batch.

        The batch (``objects/mixins/tube.py``) draws every wire and cable of the frame
        in one call once the canvas has drawn its objects. The path's corners are
        rounded to a bend of one diameter.

        The geometry is always current by the time this runs, since
        :meth:`_update_position` recomputes it as soon as a point moves. Only the
        faces pass is drawn (no debug edge, normal or vertex passes).

        Called once per bundle per frame, so not wrapped in ``check_types.do``.

        :param shaders: The canvas's shader programs, which are not used here.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        self._render_tubes()

    @_check_types.do
    def render_selected_overlay(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the selection overlays of the bundle.

        The AABB, OBB and floor projection overlays are drawn for every segment of the
        path, then those of each waypoint marker, then the floor outline. Nothing is
        drawn when the bundle is not selected. This mirrors the 3D wire view's
        ``render_selected_overlay``.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        if not self.is_selected:
            return

        real_position, real_angle, real_scale = (
            self._position, self._angle, self._scale)

        for seg_position, seg_angle, seg_scale, _seg_len in self._segment_transforms():
            self._position, self._angle, self._scale = seg_position, seg_angle, seg_scale
            super().render_selected_overlay(shaders)

        self._position, self._angle, self._scale = (
            real_position, real_angle, real_scale)

        self._render_waypoint_layouts(shaders)
        self._render_floor_outline(shaders)

    @_check_types.do
    def _render_waypoint_layouts(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the selection overlays of each waypoint marker.

        A sphere marker sized from the bundle's diameter is swapped in for each
        waypoint in turn and the view's own values are restored afterwards, the same
        as the 3D wire view's ``_render_waypoint_layouts``.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        if not self._waypoint_points:
            return

        real_vbo, real_position, real_angle, real_scale = (
            self._vbo, self._position, self._angle, self._scale)

        self._vbo = _sphere.create_vbo()
        self._angle = _angle.Angle()
        handle_size = self._diameter * _handles.HANDLE_SCALE
        self._scale = _point.Point(handle_size, handle_size, handle_size)

        for point in self._waypoint_points:
            self._position = point
            self._render_overlay_group(shaders)

        self._vbo, self._position, self._angle, self._scale = (
            real_vbo, real_position, real_angle, real_scale)

    @staticmethod
    @_check_types.do
    def _rotation_from_direction(direction: np.ndarray) -> _angle.Angle:
        """
        Work out the rotation that turns the +Z axis onto a direction.

        The unit cylinder points along +Z, so this is what lays it along a segment.

        :param direction: Unit direction vector.
        :type direction: :class:`numpy.ndarray`

        :returns: The rotation.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        # Unit cylinder points along +Z, rotate it to point along 'direction'
        z_axis = np.array([0.0, 0.0, 1.0], dtype=np.float32)

        # Handle special case: direction already aligned with Z (tight
        # epsilon -- this only exists to dodge the near-zero-length cross
        # product below, not to treat "close to vertical" as "vertical")
        dot = np.dot(z_axis, direction)
        if abs(dot - 1.0) < 1e-6:
            return _angle.Angle.from_quat([1.0, 0.0, 0.0, 0.0])  # Identity
        if abs(dot + 1.0) < 1e-6:
            # 180 degree rotation around X axis
            return _angle.Angle.from_quat([0.0, 1.0, 0.0, 0.0])

        # Calculate rotation axis and angle
        axis = np.cross(z_axis, direction)  # NOQA
        axis = axis / np.linalg.norm(axis)

        angle = math.acos(np.clip(dot, -1.0, 1.0))

        return _angle.Angle.from_axis_angle(axis, angle)

    @_check_types.do
    def set_diameter(self, value: float) -> None:
        """
        Set the diameter, and that of any transition branch the bundle plugs into.

        The branch is kept in step so that the fitting's opening always matches the
        bundle in it.

        There is nothing further to cascade past a transition: under the waypoint
        model two bundle rows never share an end point directly (ordinary bends are
        waypoints of one row, a bundle's end can only attach to a transition, and two
        bundles that touch merge into one row, see
        ``handlers.bundle_topology.merge_bundles``), so there is no other boundary to
        walk across.

        :param value: Diameter in mm.
        :type value: float
        """

        self._diameter = value
        self._scale.x = value
        self._scale.y = value

        bundle_obj = self.parent

        for transition in (bundle_obj.start_sibling, bundle_obj.stop_sibling):
            if transition is None:
                continue

            branch_id = transition.branch_id_of(bundle_obj)
            if branch_id is None:
                continue

            branch = transition.db_obj.branch_in_slot(branch_id)
            if branch is not None:
                branch.diameter = value

    @_check_types.do
    def add_wire(self, wire: "_wire_3d.Wire") -> None:
        """
        Record a wire as being in this bundle and hide it in the 3D view.

        Only a weak reference to the wire view is kept.

        :param wire: 3D view of the wire.
        :type wire: :class:`~harness_designer.objects.objects_3d.wire.Wire`
        """

        # Store weak reference to the wire
        wire_ref = weakref.ref(wire, self._on_wire_deleted)
        self._wires.append(wire_ref)

        # Hide the wire when it's bundled
        if wire.is_visible:
            wire.is_visible = False

    @_check_types.do
    def remove_wire(self, wire: "_wire_3d.Wire") -> None:
        """
        Take a wire out of this bundle's record and show it again.

        Dead references met on the way are dropped.

        :param wire: 3D view of the wire.
        :type wire: :class:`~harness_designer.objects.objects_3d.wire.Wire`
        """

        # Remove the weak reference
        for ref in self._wires[:]:
            w = ref()
            if w is None:
                self._wires.remove(ref)
            elif w == wire:
                self._wires.remove(ref)
                # Make the wire visible again
                wire.is_visible = True
                break

    @_check_types.do
    def _on_wire_deleted(self, ref: weakref.ReferenceType) -> None:
        """
        Drop the reference of a wire that has been garbage collected.

        :param ref: The dead weak reference.
        :type ref: :class:`weakref.ReferenceType`
        """

        if ref in self._wires:
            self._wires.remove(ref)

    @property
    @_check_types.do
    def wires(self) -> Iterator["_wire_3d.Wire"]:
        """
        The wires recorded in this bundle that still exist.

        Only wires added through :meth:`add_wire` in this session are listed.

        :returns: Yields each 3D wire view.
        :rtype: Iterator[:class:`~harness_designer.objects.objects_3d.wire.Wire`]
        """

        for ref in self._wires[:]:
            wire = ref()
            if wire is None:
                self._wires.remove(ref)
            else:
                yield wire

    @property
    @_check_types.do
    def wire_count(self) -> int:
        """
        The number of recorded wires that still exist.

        :returns: Wire count.
        :rtype: int
        """

        count = 0
        for ref in self._wires[:]:
            if ref() is None:
                self._wires.remove(ref)
            else:
                count += 1

        return count

    @_check_types.do
    def _delete(self) -> None:
        """
        Show the bundle's wires again, then do the base teardown.

        Membership is read from the concentric rows: the database is the truth, while
        ``_wires`` only holds what this session added through :meth:`add_wire` and is
        empty after a project reload. This runs from ``ObjectBase.delete`` before
        ``db_obj.delete()``, so the rows are still there to read.
        """

        for concentric_wire in self.db_obj.wires:
            wire = concentric_wire.wire.get_object()
            wire.obj3d.is_visible = True

        self._wires.clear()

        super()._delete()

    @_check_types.do
    def get_context_menu(self) -> "BundleMenu":
        """
        Build the right click menu for this bundle.

        :returns: A new menu bound to this view.
        :rtype: :class:`BundleMenu`
        """

        return BundleMenu(self.mainframe.editor3d.editor, self)

    @property
    @_check_types.do
    def start_position(self) -> _point.Point:
        """
        The bundle's start point.

        :returns: The live start point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._p1

    @property
    @_check_types.do
    def stop_position(self) -> _point.Point:
        """
        The bundle's stop point.

        :returns: The live stop point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._p2


class BundleMenu(QtWidgets.QMenu):
    """
    The right click menu of a bundle in the 3D editor.

    Offers Add Layout, Delete Layout, Add Transition, Wire Contents, Select,
    Delete and Properties.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_3d.Editor3DPanel", selected: "Bundle"):
        """
        Build the menu entries.

        :param canvas: The 3D editor's canvas panel.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param selected: The bundle view the menu was opened on.
        :type selected: :class:`Bundle`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        action = self.addAction('Add Layout')
        action.triggered.connect(self.on_add_handle)

        action = self.addAction('Delete Layout')
        action.setEnabled(bool(selected._waypoint_points))  # NOQA
        action.setToolTip('Remove the waypoint nearest the right click')
        action.triggered.connect(self.on_delete_layout)

        action = self.addAction('Add Transition')
        action.triggered.connect(self.on_add_transition)

        action = self.addAction('Wire Contents')
        action.triggered.connect(self.on_wire_contents)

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
    def on_add_handle(self) -> None:
        """
        Start placing a waypoint where the bundle was right clicked.

        The placement session (see ``add_handlers.editor_3d.bundle_layout``) is seeded
        at the point on the bundle that was clicked to open this menu, or at the
        bundle's midpoint when no click position was captured. A live preview follows
        the cursor from there (snapping onto the bundle's true start and stop when
        close) until the next click places it, the same as the wire menu's Add Layout.
        """

        from . import bundle_layout as _bundle_layout_3d

        mainframe = self.selected.mainframe
        bundle = self.selected.parent

        click_pos = self.selected._context_menu_click_pos  # NOQA
        initial_pos = None
        if click_pos is not None:
            initial_pos, _angle, _insert_idx = self.selected.get_closest_point(click_pos)

        if initial_pos is None:
            line = _line.Line(self.selected.start_position,
                              self.selected.stop_position)
            initial_pos = line.point_from_start(line.length() / 2.0)

        @_check_types.do
        def _do() -> None:
            """
            Run the waypoint placement start.
            """

            _bundle_layout_3d.BundleLayout.start_add(mainframe, bundle, initial_pos)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_delete_layout(self) -> None:
        """
        Remove the waypoint nearest the right click that opened this menu.
        """

        self.selected.delete_closest_waypoint(self.selected._context_menu_click_pos)  # NOQA

    @_check_types.do
    def on_add_transition(self) -> None:
        """
        Start placing a transition.

        The part is chosen, and the placement started, after the menu has closed.
        """

        from . import transition as _transition_3d

        mainframe = self.selected.mainframe

        @_check_types.do
        def _do() -> None:
            """
            Pick a transition part and start its placement session.
            """

            part_id = _menu_ops.get_part_id(
                mainframe, mainframe.editor_db.editor.transitions,
                mainframe.global_db.transitions_table, 'Add Transition')

            if part_id is None:
                return

            _transition_3d.Transition.start_add(mainframe, part_id)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_wire_contents(self) -> None:
        """
        Open the read only wire contents dialog for this bundle.
        """

        from ...ui.dialogs import bundle_wires_dialog as _dlg

        mainframe = self.selected.mainframe
        dlg = _dlg.BundleWiresDialog(mainframe, self.selected)
        dlg.exec()
        dlg.deleteLater()

    @_check_types.do
    def on_select(self) -> None:
        """
        Make this bundle the active selection in all of the editors.
        """

        _menu_ops.select_object(self.selected)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this bundle from the project.
        """

        _menu_ops.delete_object(self.selected)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Open the properties dialog for this bundle.
        """

        _menu_ops.show_properties(self.selected)
