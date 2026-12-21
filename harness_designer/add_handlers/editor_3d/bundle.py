# © 2025-2026 Kevin G. Schlosser

"""
Skeleton-first bundle placement for the 3D editor -- BUNDLE_PLACEMENT.md
section 3, replacing the old wire-snapping flow entirely (a bundle no
longer spans an existing wire end to end; it is placed free, in empty
space or attached to transition branches, and starts empty -- wires are
routed onto it afterwards, once wire routing exists).

One state machine, mirroring ``add_handlers.editor_3d.wire.Wire`` (named
in the design doc as "the model to follow"), simplified for bundles'
narrower snap surface (only transition branches, never terminals/
splices/other bundles/wire layouts):

- **Phase 0** (placing the START point): the growing point is
  ``target.obj3d.start_position``. Hover free-follows the camera focal
  plane, or -- when a real ray-sphere hit lands on a FREE transition
  branch (``handlers.transition_handler._find_free_branch_ray``) --
  snaps onto that branch's own tip and highlights it green/orange by
  diameter fit. A left click on empty space (or a fitting branch) locks
  the start there and moves to phase 1; a click on a non-fitting branch
  is ignored (stays in phase 0).
- **Phase 1** (growing the STOP point, one section at a time): the
  growing point is ``target.obj3d.stop_position``. A left click on empty
  space commits the current point as an interior waypoint (a
  ``BundleLayout``, exactly the mechanics ``handlers.
  bundle_layout_handler._create_bundle_layout_on_bundle`` already uses
  for "Add Layout") and keeps growing; a left click on a fitting free
  branch attaches the bundle there and ENDS the placement; a right click
  either cancels outright (no waypoint committed yet -- section 3:
  "Right click after only the first click: the whole placement is
  canceled") or removes the last committed waypoint and promotes its
  point to be the bundle's free end (one or more waypoints already
  committed -- "the last layout is removed and its point becomes the
  bundle's END point").

Diameter-range narrowing (section 3's initial-diameter rule, generalized
to both ends per the section's own OPEN suggestion): a session tracks
``(_diameter_lo, _diameter_hi)`` starting at the cover part's own
``(min_dia, max_dia)``; each branch attach raises the lower bound to
that branch's own minimum and tightens the upper bound to its maximum,
so a second branch attach is only offered (highlighted green) when it
still overlaps whatever the first attach already narrowed the range to.
The final diameter is always ``_diameter_lo`` -- ``part.min_dia`` if
neither end ever attaches (section 3: "free click = the bundle's
minimum diameter"), otherwise the largest minimum of every branch
attached. Every attached branch's own diameter is raised to match (the
bundle and every branch it touches always agree), and a ``BundleLayout``
marker is dropped exactly on the shared joint point so it renders like a
real fitting there -- its own diameter/color derive automatically from
the bundle (``PJTBundleLayout.attached_bundles``).

Peg-board seeding (section 10's implementation-order item 1, "with
peg-board start/stop seeded") happens once, at the very end of a
successful placement -- see :func:`_seed_pegboard`'s own docstring for
the length-preserving unfold and its one known gap (the peg-board chain
solver, section 6b, that will eventually absorb the length mismatch a
BOTH-ends-pinned bundle can produce, is not built yet).
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np

from ...gl.canvas_base import interaction as _interaction
from ...gl import object_picker as _object_picker
from ...geometry import point as _point
from ...handlers import transition_handler as _transition_handler
from ...handlers import bundle_diameter as _bundle_diameter
from ...handlers import wire_slack_handler as _wire_slack_handler
from .. import base as _base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_3d import canvas as _canvas
    from ... import objects as _objects
    from ... import ui as _ui
    from ...objects import transition as _transition_obj
    from ...objects.objects_3d import transition as _transition_3d
    from ...objects import bundle_layout as _bundle_layout_facade
    from ...database.global_db import bundle_cover as _bundle_cover


@_check_types.do
def drop_joint_layout(
    mainframe: "_ui.MainFrame", branch: "_transition_3d.Branch"
) -> "_bundle_layout_facade.BundleLayout":
    """
    Create a ``BundleLayout`` marker exactly on a branch's shared point.

    It is used at every branch attach: phase 0's start attach, phase 1's end
    attach and the pre-attached start of
    :meth:`~harness_designer.objects.objects_3d.bundle.Bundle.start_add_from_branch`,
    all three going through this one function so that they cannot drift apart.
    Its diameter and colour come from whatever bundle sits on that point when it
    is constructed (``PJTBundleLayout.attached_bundles`` /
    ``objects_3d.bundle_layout.BundleLayout.__init__``), so none are passed here.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.MainFrame`

    :param branch: Transition branch to mark.
    :type branch: :class:`~harness_designer.objects.objects_3d.transition.Branch`

    :returns: The new layout, already added to the project.
    :rtype: :class:`~harness_designer.objects.bundle_layout.BundleLayout`
    """

    from ...objects import bundle_layout as _bundle_layout

    ptables = mainframe.project.ptables

    layout_db = ptables.pjt_bundle_layouts_table.insert(
        point3d_id=branch.db_obj.position3d_id)

    layout = _bundle_layout.BundleLayout(mainframe, layout_db)
    mainframe.project.add_bundle_layout(layout)

    return layout


class Bundle(_base.AddHandlerBase):
    """
    Skeleton-first bundle placement session, see the module docstring.
    """

    @_check_types.do
    def __init__(
        self,
        canvas: "_canvas.Canvas",
        target: "_objects.ObjectBase",
        part: "_bundle_cover.BundleCover",
        phase: int,
        diameter_lo: float,
        diameter_hi: float,
        start_branch: _Union[tuple["_transition_obj.Transition", "_transition_3d.Branch"], None] = None,
        start_branch_orig_diameter: float | None = None,
        start_layout: _Union["_bundle_layout_facade.BundleLayout", None] = None
    ):
        """
        Set up the session.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas.Canvas`

        :param target: The bundle being placed.
        :type target: :class:`~harness_designer.objects.ObjectBase`

        :param part: Bundle cover part, which gives the starting diameter range.
        :type part: :class:`~harness_designer.database.global_db.bundle_cover.BundleCover`

        :param phase: 0 to place the start point, 1 to grow the stop point.
        :type phase: int

        :param diameter_lo: Lower bound of the diameter range.
        :type diameter_lo: float

        :param diameter_hi: Upper bound of the diameter range.
        :type diameter_hi: float

        :param start_branch: ``(transition, branch)`` the start is already attached
                             to, or ``None``.
        :type start_branch: tuple[:class:`~harness_designer.objects.transition.Transition`, :class:`~harness_designer.objects.objects_3d.transition.Branch`] | None

        :param start_branch_orig_diameter: Diameter that branch had before, restored
                                           on cancel.
        :type start_branch_orig_diameter: float | None

        :param start_layout: Joint layout already dropped at the start.
        :type start_layout: :class:`~harness_designer.objects.bundle_layout.BundleLayout` | None
        """

        super().__init__(canvas, target)

        # no wire is fitted to the board until this session ends
        _wire_slack_handler.WireSlackHandler.add_started(self)

        self.mainframe = canvas.mainframe
        self.camera = canvas.camera
        self.ptables = self.mainframe.project.ptables

        self._part = part
        self._phase = phase
        self._diameter_lo = diameter_lo
        self._diameter_hi = diameter_hi

        # (transition_facade, Branch) once an end has attached -- start
        # can be pre-populated by start_add_from_branch (phase starts at
        # 1 directly, skipping phase 0 entirely); stop is only ever set
        # by this session's own _finish_attached.
        self._start_branch = start_branch
        self._start_branch_orig_diameter = start_branch_orig_diameter
        self._start_layout = start_layout
        self._stop_branch = None
        self._stop_layout = None

        # Set by _handle_first_click when the start end attaches to a
        # branch that already has wires routed directly onto it (no
        # bundle plugged in yet -- BUNDLE_PLACEMENT.md section 3's
        # 2026-10-10 note). While true, phase 1 refuses every branch
        # (wired or not) for the stop end -- connecting to a transition
        # on BOTH ends when one side already has wires is the "which wire
        # exits which branch" ambiguity the user hasn't solved yet, so
        # for now the other end must be a free placement.
        self._start_branch_has_wires = False

        self._hovered_branch = None
        self._committed_layouts = []
        self._has_committed_waypoint = False
        self._session_waypoint_count = 0
        self._finalized = False

    @property
    @_check_types.do
    def is_finished(self) -> bool:
        """
        Whether the session has been committed or cancelled.

        :returns: ``True`` once finished.
        :rtype: bool
        """

        finished = self._finalized

        if finished:
            # the object drops a finished handler without calling delete(); the fit held off during the session is made here
            _wire_slack_handler.WireSlackHandler.add_ended(self)

        return finished

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------

    @property
    @_check_types.do
    def placement_position(self) -> _point.Point | None:
        """
        The end being placed, the snap location while snapped.

        :returns: The point, bound to the preview object.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._growing_point

    @_check_types.do
    def __call__(
        self,
        last_pos: _point.Point,
        current_pos: _point.Point,
        had_motion: bool,
        interaction_type: _interaction.MouseInteraction,
        clicked_object: _Union["_objects.ObjectBase", None]
    ) -> bool:
        """
        Handle one mouse event.

        Movement hovers; a left click without a drag sets the start (phase 0) or adds
        a waypoint or attaches the end (phase 1); a right click ends the bundle; a
        cancel removes it.

        :param last_pos: Mouse position of the previous event.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Mouse position of this event.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse was dragged during this gesture.
        :type had_motion: bool

        :param interaction_type: Which mouse event happened.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse, not used.
        :type clicked_object: :class:`~harness_designer.objects.ObjectBase` | None

        :returns: ``True`` if the event was consumed.
        :rtype: bool
        """

        if self._finalized:
            return False

        if interaction_type is _interaction.MouseInteraction.CANCEL:
            self._finalized = True
            self.cancel()
            return True

        if interaction_type is _interaction.MouseInteraction.MOVE:
            self.hover(current_pos)
            return True

        if not had_motion:
            if interaction_type is _interaction.MouseInteraction.LEFT_UP:
                if self._phase == 0:
                    self._handle_first_click(current_pos)
                else:
                    self._handle_later_click(current_pos)

                return True

            if interaction_type is _interaction.MouseInteraction.RIGHT_UP:
                self.finalize_at_last_point()
                return True

        return False

    # ------------------------------------------------------------------
    # Growing-end plumbing -- 'start' during phase 0, 'stop' from phase 1
    # on (a bundle, unlike a wire, never grows from its own stop end).
    # ------------------------------------------------------------------

    @property
    @_check_types.do
    def _growing_point(self) -> _point.Point:
        """
        The end currently following the mouse.

        It is the start during phase 0 and the stop from phase 1 on (a bundle, unlike
        a wire, never grows from its own stop end).

        :returns: The 3D point of that end.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._phase == 0:
            return self.target.obj3d.start_position

        return self.target.obj3d.stop_position

    @_check_types.do
    def _set_growing_position3d_id(self, point_id: bytes) -> None:
        """
        Point the bundle's growing end at another database point.

        :param point_id: Database id of the 3D point.
        :type point_id: bytes
        """

        if self._phase == 0:
            self.target.db_obj.start_position3d_id = point_id
        else:
            self.target.db_obj.stop_position3d_id = point_id

    @_check_types.do
    def _set_growing_obj3d_position(self, point: _point.Point) -> None:
        """
        Give the 3D object's growing end another point object.

        :param point: New end point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        if self._phase == 0:
            self.target.obj3d.set_start_position(point)
        else:
            self.target.obj3d.set_stop_position(point)

    @_check_types.do
    def _move_growing_point(self, position: _point.Point) -> None:
        """
        Move the growing end's point in place.

        :param position: New position; anything else a ``Point`` can be built from is
                         converted.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        if not isinstance(position, _point.Point):
            position = _point.Point(*position)

        growing = self._growing_point
        growing += position - growing

    @_check_types.do
    def _apply_diameter(self, diameter: float) -> None:
        """
        Set the diameter of the bundle in the 3D and peg board views.

        :param diameter: New diameter.
        :type diameter: float
        """

        self.target.obj3d._diameter = diameter  # NOQA
        self.target.obj3d.scale.x = diameter
        self.target.obj3d.scale.y = diameter

        # The peg-board Bundle view is built the moment the facade is
        # constructed (start_add/start_add_from_branch), seeded from the
        # SAME part.min_dia the 3D side starts at -- but nothing else ever
        # touches it afterward, so without this it stays pinned at that
        # original value forever while obj3d above tracks every branch
        # attach's narrowing. Peg-board layouts don't have this problem
        # (they're only created in _seed_pegboard, at the very end, after
        # narrowing is already final) -- only the bundle's own peg-board
        # cylinder does.
        self.target.objpegboard._diameter = diameter  # NOQA
        self.target.objpegboard.scale.x = diameter
        self.target.objpegboard.scale.y = diameter

    # ------------------------------------------------------------------
    # Hover
    # ------------------------------------------------------------------

    @_check_types.do
    def hover(self, mouse_pos: _point.Point) -> None:
        """
        Follow the mouse with the growing end, snapping onto a free branch.

        A branch under the mouse ray is highlighted by whether its diameter fits. No
        branch is offered for the stop end when the start landed on a branch that
        already carries wires. The bundle body stays hidden through phase 0.

        :param mouse_pos: Mouse position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        with self.mainframe.editor3d.context:
            if self._start_branch is not None:
                exclude_transition = self._start_branch[0]
            else:
                exclude_transition = None

            origin, direc = _object_picker.build_ray(mouse_pos, self.camera)
            hit = None

            # The start end already landed on a branch with wires on it --
            # the stop end is restricted to a free placement, so no branch
            # (of any transition) is ever offered here. See
            # _start_branch_has_wires's own docstring in __init__.
            if (
                origin is not None and
                not (self._phase != 0 and self._start_branch_has_wires)
            ):
                hit = _transition_handler._find_free_branch_ray(  # NOQA
                    origin, direc, self.mainframe.project,
                    exclude_transition=exclude_transition)

            if hit is not None:
                t_obj, branch = hit

                if hit != self._hovered_branch:
                    self._clear_branch_hover()
                    fits = self._branch_fits(branch)

                    if fits:
                        mat = _transition_handler.BRANCH_FIT
                    else:
                        mat = _transition_handler.BRANCH_NO_FIT

                    t_obj.obj3d.highlight_branch(branch, mat)  # NOQA
                    self._hovered_branch = hit

                self._move_growing_point(branch.tip_point)
            else:
                self._clear_branch_hover()

                self._move_growing_point(
                    self.camera.get_position_on_focal_plane(mouse_pos))

            # Branch highlighting above runs every phase-0 hover regardless
            # (so a free end is still shown as a valid attach target before
            # the start point exists) -- but the bundle body itself must
            # stay hidden through all of phase 0: the start is the growing
            # point here, so showing it would render a segment from the
            # still-placeholder stop point (the origin) to wherever the
            # start happens to be hovering, a visible "preview" that has no
            # business existing before the user has actually clicked
            # anything. _handle_first_click turns this on for real once
            # phase 1 begins.
            if self._phase != 0:
                self.target.obj3d.is_visible = True

    @_check_types.do
    def _clear_branch_hover(self) -> None:
        """
        Remove the highlight of the hovered branch, if any.
        """

        if self._hovered_branch is not None:
            t_obj, branch = self._hovered_branch
            t_obj.obj3d.clear_branch_highlight(branch)
            self._hovered_branch = None

    @_check_types.do
    def _branch_fits(self, branch: "_transition_3d.Branch") -> bool:
        """
        Whether a branch's diameter range overlaps the session's range.

        :param branch: Branch to test.
        :type branch: :class:`~harness_designer.objects.objects_3d.transition.Branch`

        :returns: ``True`` if the bundle can attach to it.
        :rtype: bool
        """

        return (self._diameter_lo <= branch.max_diameter and
                self._diameter_hi >= branch.min_diameter)

    @_check_types.do
    def _branch_has_wires(self, branch: "_transition_3d.Branch") -> bool:
        """
        Whether a branch has wires routed onto it with no bundle attached.

        Such a wire's ``pjt_wire_paths`` row carries ``transition_branch_id`` with
        ``bundle_id`` left ``NULL`` (``BUNDLE_DESIGN.md`` 2.6). Only the 3D view is
        checked, since this handler never touches the peg board one.

        :param branch: Branch to look at.
        :type branch: :class:`~harness_designer.objects.objects_3d.transition.Branch`

        :returns: ``True`` if it has wires.
        :rtype: bool
        """

        rows = self.ptables.pjt_wire_paths_table.for_transition_branch(
            branch.db_obj.db_id)

        return any(row.point3d_id is not None for row in rows)

    @_check_types.do
    def _adopt_branch_wires(self, branch: "_transition_3d.Branch") -> None:
        """
        Make the wires routed onto a branch members of this bundle.

        Every 3D wire path row at the branch is tagged with the new bundle, which is
        "the wire would be added to it once the end position of the bundle is
        selected" (``BUNDLE_PLACEMENT.md`` section 3). Nothing happens when the branch
        has no wires.

        :param branch: Branch the bundle is plugged into.
        :type branch: :class:`~harness_designer.objects.objects_3d.transition.Branch`
        """

        bundle_id = self.target.db_obj.db_id
        rows = self.ptables.pjt_wire_paths_table.for_transition_branch(
            branch.db_obj.db_id)

        for row in rows:
            if row.point3d_id is not None:
                row.bundle_id = bundle_id

    # ------------------------------------------------------------------
    # Clicks
    # ------------------------------------------------------------------

    @_check_types.do
    def _handle_first_click(self, mouse_pos: _point.Point | None) -> None:  # NOQA
        """
        Lock the start point where hover left it and move on to phase 1.

        The start is free, or on a fitting branch's tip. A click while hovering a
        branch that does not fit is ignored and the session stays in phase 0.

        :param mouse_pos: Not used: everything needed was decided by the last
                          :meth:`hover` (``_hovered_branch``), which is why
                          ``objects_3d.bundle.Bundle.start_add_from_branch`` can pass
                          ``None`` to replay a click on a branch it already knows,
                          reusing the real attach path.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point` | None
        """

        if self._hovered_branch is not None:
            t_obj, branch = self._hovered_branch

            if not self._branch_fits(branch):
                return

            self._start_branch_orig_diameter = branch.diameter
            self._start_branch_has_wires = self._branch_has_wires(branch)
            self._attach_growing_end_to_branch(branch)

            t_obj.add_bundle(self.target, self.target.obj3d.start_position,
                             branch.db_obj.branch_id)

            self._start_branch = (t_obj, branch)
            self._narrow_diameter_range(branch)
            self._start_layout = drop_joint_layout(self.mainframe, branch)

        self._clear_branch_hover()
        self._phase = 1

        # The start point is locked in for real now (free, or on a branch)
        # -- this is the moment the preview is allowed to exist at all, per
        # BUNDLE_PLACEMENT.md section 3's "the preview should not be
        # created until after the first click is registered." Set this
        # directly rather than waiting for the next hover() call so there
        # is no stray frame where phase is already 1 but nothing is shown
        # yet.
        with self.mainframe.editor3d.context:
            self.target.obj3d.is_visible = True

    @_check_types.do
    def _handle_later_click(self, mouse_pos: _point.Point) -> None:  # NOQA
        """
        Handle a click in phase 1.

        A fitting free branch takes the stop end and ends the placement. A branch that
        does not fit is ignored. A click anywhere else commits the growing point as an
        interior waypoint and the session goes on.

        :param mouse_pos: Not used.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        if self._hovered_branch is not None:
            t_obj, branch = self._hovered_branch

            if self._branch_fits(branch):
                self._finish_attached(t_obj, branch)

            return

        self._commit_waypoint()

    @_check_types.do
    def _attach_growing_end_to_branch(self,
                                      branch: "_transition_3d.Branch") -> None:
        """
        Move the growing end onto a branch's point and delete its own point.

        :param branch: Branch to attach to.
        :type branch: :class:`~harness_designer.objects.objects_3d.transition.Branch`
        """

        stale_id = self._growing_point.db_id[:-2]

        self._set_growing_obj3d_position(branch.db_obj.position3d)
        self._set_growing_position3d_id(branch.db_obj.position3d_id)

        self.ptables.pjt_points3d_table[stale_id].delete()

    @_check_types.do
    def _narrow_diameter_range(self, branch: "_transition_3d.Branch") -> None:
        """
        Narrow the diameter range to a newly attached branch and apply it.

        The bundle, the attached branches and every layout already made get the new
        lower bound.

        :param branch: Branch that was attached.
        :type branch: :class:`~harness_designer.objects.objects_3d.transition.Branch`
        """

        self._diameter_lo = max(self._diameter_lo, branch.min_diameter)
        self._diameter_hi = min(self._diameter_hi, branch.max_diameter)
        self._apply_diameter(self._diameter_lo)

        branch.set_diameter(self._diameter_lo)
        if self._start_branch is not None:
            self._start_branch[1].set_diameter(self._diameter_lo)

        # Every layout dropped/committed so far was built reading the
        # bundle's diameter AT THAT MOMENT (objects_3d.bundle_layout.
        # BundleLayout.__init__ caches it once, from PJTBundleLayout.
        # attached_bundles) -- a later attach that narrows the range
        # further (e.g. the stop end snapping to a branch with a smaller
        # max_diameter than the start end already settled on) would
        # otherwise leave every earlier layout showing the bundle's OLD,
        # now-stale diameter forever. Refresh them all to the new value.
        if self._start_layout is not None:
            self._start_layout.obj3d.set_diameter(self._diameter_lo)

        for layout_obj in self._committed_layouts:
            layout_obj.obj3d.set_diameter(self._diameter_lo)

    @_check_types.do
    def _finish_attached(self, t_obj: "_transition_obj.Transition",
                         branch: "_transition_3d.Branch") -> None:
        """
        Attach the stop end to a branch and finish the placement.

        :param t_obj: Transition owning the branch.
        :type t_obj: :class:`~harness_designer.objects.transition.Transition`

        :param branch: Branch to attach to.
        :type branch: :class:`~harness_designer.objects.objects_3d.transition.Branch`
        """

        self._attach_growing_end_to_branch(branch)

        t_obj.add_bundle(self.target, self.target.obj3d.stop_position,
                         branch.db_obj.branch_id)

        self._stop_branch = (t_obj, branch)
        self._narrow_diameter_range(branch)
        self._stop_layout = drop_joint_layout(self.mainframe, branch)

        self._finish_common()

    # ------------------------------------------------------------------
    # Waypoint commit
    # ------------------------------------------------------------------

    @_check_types.do
    def _commit_waypoint(self) -> None:
        """
        Commit the growing point as a waypoint and start a new end point there.

        A ``BundleLayout`` is created on the committed point.
        """

        from ...objects import bundle_layout as _bundle_layout

        self._has_committed_waypoint = True

        growing_point_id = self._growing_point.db_id[:-2]
        growing_pos = self._growing_point

        bundle_id = self.target.db_obj.db_id

        self.ptables.pjt_bundle_paths_table.append(
            bundle_id, '3d', growing_point_id)

        layout_db = self.ptables.pjt_bundle_layouts_table.insert(
            point3d_id=growing_point_id)

        layout_obj = _bundle_layout.BundleLayout(self.mainframe, layout_db)
        self.mainframe.project.add_bundle_layout(layout_obj)
        self._committed_layouts.append(layout_obj)
        self._session_waypoint_count += 1

        new_point_db = self.ptables.pjt_points3d_table.insert(
            float(growing_pos.x), float(growing_pos.y), float(growing_pos.z))

        self._set_growing_position3d_id(new_point_db.db_id)
        self._set_growing_obj3d_position(new_point_db.point)
        self.target.obj3d.refresh_waypoints()

    # ------------------------------------------------------------------
    # Finishing early / cancellation
    # ------------------------------------------------------------------

    @_check_types.do
    def finalize_at_last_point(self) -> None:
        """
        End the bundle at the last committed waypoint.

        Nothing happens before the start is set; with no committed waypoint the whole
        placement is cancelled.
        """

        if self._finalized or self._phase == 0:
            return

        if not self._has_committed_waypoint:
            self._finalized = True
            self.cancel()
            return

        self._promote_last_committed()
        self._finish_common()

    @_check_types.do
    def _promote_last_committed(self) -> None:
        """
        Turn the last committed waypoint into the bundle's end point.

        Its layout is deleted, as is the point that was following the mouse.
        """

        stale_id = self._growing_point.db_id[:-2]

        last_waypoint = self.target.db_obj.waypoints3d[-1]
        last_point = last_waypoint.point

        self.ptables.pjt_bundle_paths_table.remove(
            self.target.db_obj.db_id, '3d', last_waypoint.db_id)

        self._set_growing_obj3d_position(last_point)
        self._set_growing_position3d_id(last_waypoint.db_id)

        self.ptables.pjt_points3d_table[stale_id].delete()

        self._session_waypoint_count -= 1

        if self._committed_layouts:
            last_layout = self._committed_layouts.pop()
            last_layout.delete()

        self.target.obj3d.refresh_waypoints()

    @_check_types.do
    def _finish_common(self) -> None:
        """
        Complete the placement.

        Wires on the attached branches join the bundle, the diameter is recalculated
        and given to every layout, the peg board side is seeded and the bundle is
        added to the project.
        """

        self._clear_branch_hover()

        for branch_info in (self._start_branch, self._stop_branch):
            if branch_info is not None:
                self._adopt_branch_wires(branch_info[1])

        # Adoption above can bring in wires this session's own diameter
        # narrowing never accounted for (it only ever looked at the
        # branches' own catalog ranges, since a freshly placed bundle is
        # normally empty) -- recompute for real now that the bundle may
        # not be, and bring every joint/interior layout already dropped
        # at the OLD diameter up to date (same reasoning as
        # _narrow_diameter_range's own refresh, for the same reason: a
        # layout's diameter is cached once, at construction).
        _bundle_diameter.refresh_diameter(self.target)
        final_diameter = self.target.db_obj.diameter

        for layout_obj in (self._start_layout, self._stop_layout):
            if layout_obj is not None:
                layout_obj.obj3d.set_diameter(final_diameter)

        for layout_obj in self._committed_layouts:
            layout_obj.obj3d.set_diameter(final_diameter)

        self.target.identify(None)
        self._seed_pegboard()
        self.mainframe.project.add_bundle(self.target)
        self._finalized = True

    @_check_types.do
    def cancel(self) -> None:
        """
        Delete everything the session created.

        The attached start branch gets its original diameter back.
        """

        self._clear_branch_hover()

        for layout_obj in reversed(self._committed_layouts):
            layout_obj.delete()

        self._committed_layouts = []

        if self._start_branch is not None:
            _t_obj, branch = self._start_branch
            branch.set_diameter(self._start_branch_orig_diameter)

            if self._start_layout is not None:
                self._start_layout.delete()

            self._start_branch = None

        if self.target is not None:
            self.target.delete()
            self.target = None

    @_check_types.do
    def delete(self) -> None:
        """
        End the session, cancelling it if it had not finished.

        The routes of the wires are fitted last, once the session is over (see
        :meth:`~harness_designer.handlers.wire_slack_handler.WireSlackHandler.add_ended`).
        """

        try:
            if not self._finalized:
                self._finalized = True
                self.cancel()
        finally:
            _wire_slack_handler.WireSlackHandler.add_ended(self)

    # ------------------------------------------------------------------
    # Peg-board seeding
    # ------------------------------------------------------------------

    @_check_types.do
    def _drop_joint_layout_pegboard(self,
                                    branch: "_transition_3d.Branch") -> None:

        """
        Create the peg board marker of a branch attach.

        The peg board counterpart of :func:`drop_joint_layout`: a branch attach needs
        its own marker in each view (a ``BundleLayout`` row belongs to one view), so
        the 3D joint layout does not cover the peg board.

        :param branch: Attached transition branch.
        :type branch: :class:`~harness_designer.objects.objects_3d.transition.Branch`
        """

        from ...objects import bundle_layout as _bundle_layout

        layout_db = self.ptables.pjt_bundle_layouts_table.insert(
            point_pegboard_id=branch.db_obj.position_pegboard_id)

        layout_facade = _bundle_layout.BundleLayout(self.mainframe, layout_db)
        self.mainframe.project.add_bundle_layout(layout_facade)

    @_check_types.do
    def _seed_pegboard(self) -> None:
        """
        Give the new bundle its peg board route by unfolding the 3D path.

        ``BUNDLE_PLACEMENT.md`` section 10 item 1. Starting at the peg board start,
        each 3D segment's real length is stepped along that segment's own X/Z
        direction (a vertical segment reuses the previous direction, or +X for the
        first). One peg board waypoint is made per interior 3D waypoint, matching them
        only at creation time. Each interior waypoint and each branch attach also gets
        its own peg board ``BundleLayout``.

        The peg board length equals the 3D one whenever at most one end is on a
        branch, since the walk's final point is then the stop. With both ends on
        branches the stop is forced onto the stop branch's peg board position
        (section 6 question 7), and the resulting length mismatch is not corrected
        here: absorbing it is the job of the peg board chain solver (section 6b),
        which is not built yet.

        The peg board start and stop points already exist by now: the peg board
        bundle view is built together with the facade and reading them creates a
        (0, 0, 0) row. So a free end moves that point in place (``+=``, which also
        saves it and never leaves a second row behind), and a branch end swaps to the
        branch's point, as the 3D attach does, deleting the unused one.
        """

        ptables = self.ptables
        db = self.target.db_obj
        obj_peg = self.target.objpegboard

        if self._start_branch is not None:
            stale_id = obj_peg.start_position.db_id[:-2]
            branch = self._start_branch[1]
            obj_peg.set_start_position(branch.db_obj.position_pegboard)
            db.start_position_pegboard_id = branch.db_obj.position_pegboard_id
            ptables.pjt_points_pegboard_table[stale_id].delete()
            self._drop_joint_layout_pegboard(branch)
        else:
            p = db.start_position3d
            start_pos = obj_peg.start_position
            start_pos += _point.Point(float(p.x), 0.0, float(p.z)) - start_pos

        points3d = [db.start_position3d,
                    *(w.point for w in db.waypoints3d),
                    db.stop_position3d]

        start_peg = obj_peg.start_position
        current_np = np.array(
            [float(start_peg.x), 0.0, float(start_peg.z)], dtype=np.float64)

        prev_dir = np.array([1.0, 0.0], dtype=np.float64)

        walked_points = []
        for a, b in zip(points3d[:-1], points3d[1:]):
            seg = b.as_numpy - a.as_numpy
            length = float(np.linalg.norm(seg))
            if length < 1e-9:
                continue

            planar = np.array([seg[0], seg[2]], dtype=np.float64)
            planar_len = float(np.linalg.norm(planar))
            if planar_len > 1e-9:
                direction = planar / planar_len
                prev_dir = direction
            else:
                direction = prev_dir

            current_np = current_np + np.array(
                [direction[0] * length, 0.0, direction[1] * length],
                dtype=np.float64)

            walked_points.append(current_np.copy())

        walked_stop_np = walked_points.pop() if walked_points else current_np

        from ...objects import bundle_layout as _bundle_layout

        for pos_np in walked_points:
            peg = ptables.pjt_points_pegboard_table.insert(
                float(pos_np[0]), 0.0, float(pos_np[2]))

            ptables.pjt_bundle_paths_table.append(
                db.db_id, 'pegboard', peg.db_id)

            layout_db = ptables.pjt_bundle_layouts_table.insert(
                point_pegboard_id=peg.db_id)

            layout_facade = _bundle_layout.BundleLayout(
                self.mainframe, layout_db)

            self.mainframe.project.add_bundle_layout(layout_facade)

        if self._stop_branch is not None:
            stale_id = obj_peg.stop_position.db_id[:-2]
            branch = self._stop_branch[1]
            obj_peg.set_stop_position(branch.db_obj.position_pegboard)
            db.stop_position_pegboard_id = branch.db_obj.position_pegboard_id
            ptables.pjt_points_pegboard_table[stale_id].delete()
            self._drop_joint_layout_pegboard(branch)
        else:
            stop_pos = obj_peg.stop_position

            target_pos = _point.Point(float(walked_stop_np[0]), 0.0,
                                      float(walked_stop_np[2]))

            stop_pos += target_pos - stop_pos

        self.target.objpegboard.refresh_waypoints()
