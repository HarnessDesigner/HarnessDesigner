# © 2025-2026 Kevin G. Schlosser

"""
Two-click interactive wire placement for the 3D editor.

Ported from ``handlers.wire_handler.AddWireHandler`` -- the underlying
mechanics (phase 0/1 hover-preview + click-to-commit state machine, snap
probes, waypoint commit/cancel/finalize, extension mode) are unchanged;
what's different is only *how* a session gets constructed and driven:

- Setup -- resolving the part, and for a terminal/splice/extend/add-to-
  wire start, building the real attachment -- is
  ``objects.objects_3d.wire.Wire.start_add``'s job now, not this
  class's own ``__init__``. By the time this handler exists there is
  always a real target view object to attach to: the new preview wire
  itself (terminal/splice/free-space starts), or the existing wire
  being extended/continued (extension mode / add-to-wire, which never
  created a preview in the old code either -- see ``self.target``'s
  own per-mode meaning below).
- One genuine behavior change, forced by the above: a free-space start
  used to create nothing until the first click (phase 0 was pure hover
  highlighting, no visible preview). Now the preview wire exists from
  the moment placement begins, at a placeholder point, HIDDEN until the
  first click has set the start (``hover`` shows it once phase 1 has
  moved the stop to the cursor) -- the stop point sits at the origin
  through phase 0, so a visible wire would be drawn from the origin to
  the cursor. Phase 0 still tracks the start point following the cursor
  (``_growing_point``
  is the wire's own start position during phase 0 instead of only ever
  being the stop position) -- ``_hover_phase0``/``_handle_first_click`` are
  restructured to mirror ``_hover_phase1``/``_handle_second_click``'s
  own shape for this reason, not because the underlying attach rules
  changed.
- Driving -- what used to be separate ``hover()``/``release_capture()``/
  ``finalize_at_last_point()``/``cancel()`` entry points called by
  ``mainframe``'s own ``_obj_handler`` plumbing -- is now the single
  ``__call__`` every add/drag/rotation handler shares (see
  ``add_handlers.base.AddHandlerBase``).
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np
from PySide6 import QtWidgets

from ...gl.canvas_base import interaction as _interaction
from ...gl import object_picker as _object_picker
from ...geometry import point as _point
from ...objects import wire_layout as _wire_layout
from ...objects import terminal as _terminal
from ...objects import splice as _splice
from ...objects import wire as _wire
from ...handlers import wire_snap as _wire_snap
from ...handlers import wire_circuit as _wire_circuit
from ...handlers import wire_slack_handler as _wire_slack_handler
from ...drag_handlers.editor_3d import wire_snap as _wire_snap_3d
from ...wire_routing import reroute as _wire_reroute
from ...gl import materials as _materials
from ... import color as _color
from ... import config as _config
from .. import base as _base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...gl.canvas_3d import canvas as _canvas
    from ...gl.canvas_3d import canvas_window as _canvas_window
    from ... import objects as _objects
    from ... import ui as _ui
    from ...objects.objects_3d import base_3d as _base_3d
    from ...database.global_db import wire as _glb_wire
    from ...database.project_db import pjt_wire_path as _pjt_wire_path


Config = _config.Config.colors
_SNAP_THRESHOLD = 5.0


class Wire(_base.AddHandlerBase):
    """
    Interactive two-click wire placement session in the 3D editor.

    An instance is built by
    :meth:`~harness_designer.objects.objects_3d.wire.Wire.start_add` (see the
    module docstring) and then driven one mouse event at a time through
    :meth:`__call__`. Phase 0 places the start point (free-space start only);
    phase 1 grows the stop point, committing one waypoint per click until the
    wire is attached to something or is ended with a right click. In extension
    mode the session instead drags the dangling end of an existing wire.

    Public attributes:

    * mainframe: The application main frame.
    * camera: Camera of the 3D canvas the session runs on.
    * ptables: Project database tables of the open project.
    * part_id: Database id of the global wire part being placed.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: "_objects.ObjectBase",
                 part_id: bytes, phase: int, growing_point: _point.Point | None = None,
                 preexisting_wire: bool = False, start_circuit_id: bytes | None = None,
                 extension_mode: bool = False, source_wire: _wire.Wire | None = None,
                 source_point: _point.Point | None = None):
        """
        Set up the placement session state, highlight materials and overlay.

        :param canvas: 3D canvas wrapper the session runs on.
        :type canvas:  :class:`~harness_designer.gl.canvas_3d.canvas_window.CanvasWindow`

        :param target: The wire being placed. This is the new preview wire for a
                       terminal, splice or free-space start, and the existing wire
                       in extension and add-to-wire mode.
        :type target:  :class:`~harness_designer.objects.object_base.ObjectBase`

        :param part_id: Database id of the global wire part.
        :type part_id:  bytes

        :param phase: 0 while the start point is still to be placed, 1 once only the
                      far end is being grown.
        :type phase:  int

        :param growing_point: Live point that follows the cursor. When None the
                              stop position of *target* is used.
        :type growing_point:  :class:`~harness_designer.geometry.point.Point` | None

        :param preexisting_wire: True when *target* is already a placed wire that is
                                 part of the project, so it is neither added to the
                                 project at the end nor deleted on cancel.
        :type preexisting_wire:  bool

        :param start_circuit_id: Circuit id taken from whatever the start of the
                                 wire is attached to, or None.
        :type start_circuit_id:  bytes | None

        :param extension_mode: True to drag the dangling end of an existing wire
                               instead of growing a new one.
        :type extension_mode:  bool

        :param source_wire: Extension mode only: the wire whose end is dragged.
        :type source_wire:  :class:`~harness_designer.objects.wire.Wire` | None

        :param source_point: Extension mode only: the live end point of
                             *source_wire* that is dragged.
        :type source_point:  :class:`~harness_designer.geometry.point.Point` | None
        """

        super().__init__(canvas, target)

        # no wire is fitted to the board until this session ends
        _wire_slack_handler.WireSlackHandler.add_started(self)

        self.mainframe: "_ui.MainFrame" = canvas.mainframe
        self.camera = canvas.camera
        self.ptables = canvas.mainframe.project.ptables

        self.part_id = part_id
        self._phase = phase
        if growing_point is not None:
            self._growing_point = growing_point
        else:
            self._growing_point = target.obj3d.stop_position  # NOQA

        self._preexisting_wire = preexisting_wire
        self._start_circuit_id = start_circuit_id
        self._finalized = False

        self._hover_obj = None

        # Extension mode: live-move an existing wire's own dangling end
        # rather than growing a fresh preview -- self.target IS
        # self._source_wire in this mode (see start_add), never a
        # freshly-created preview.
        self._extension_mode = extension_mode
        self._source_wire = source_wire
        self._source_point = source_point
        self._extension_dir: np.ndarray | None = None
        self._extension_origin: np.ndarray | None = None
        self._extension_original_pos: np.ndarray | None = None

        self._committed_layouts: list = []
        self._has_committed_waypoint = False
        self._session_waypoint_count = 0

        self._snap_probes: _wire_snap_3d.SnapProbeSet | None = None
        self._snap_probes_part_id: bytes | None = None

        # Every real Terminal/Splice currently carrying the ambient
        # "this is a valid snap target" highlight (see
        # _apply_ambient_highlights/_clear_ambient_highlights) -- every
        # wire-compatible target for the whole session, not just whichever
        # one is closest to the cursor right now (that one additionally
        # gets self._terminal_highlight/self._splice_highlight on top,
        # same as before -- see _set_hover_obj/_clear_hover).
        self._ambient_terminals: list[_terminal.Terminal] = []
        self._ambient_splices: list[_splice.Splice] = []

        self._extension_snap_kind: str | None = None
        self._extension_snap_target = None

        # canvas is the WRAPPER (mainframe.editorX.editor) -- SnapOverlay has to
        # be parented to its own inner, oversized GL canvas (canvas._canvas)
        # instead, the same widget mouse positions are actually measured
        # against, or show_message's own move() lands off by however far the
        # inner canvas is recentered inside this (usually smaller) wrapper --
        # see CanvasWindowBase.objects_in_window's own docstring.
        self._overlay = _wire_snap.SnapOverlay(canvas._canvas)  # NOQA

        self._terminal_highlight = _materials.Plastic(
            _color.Color(*Config.add_object.terminal_highlight))

        self._wire_layout_highlight = _materials.Plastic(
            _color.Color(*Config.add_object.wire_highlight))

        self._splice_highlight = _materials.Plastic(
            _color.Color(*Config.add_object.splice_highlight))

        # Ambient tier -- every wire-compatible terminal/splice, not just
        # whichever one is closest to the cursor -- see
        # _apply_ambient_highlights.
        self._capable_highlight = _materials.Plastic(
            _color.Color(*Config.add_object.snap_capable_highlight))

    @property
    @_check_types.do
    def is_finished(self) -> bool:
        """
        Whether the session has been committed or cancelled.

        :returns: True once the session no longer accepts events.
        :rtype: bool
        """

        finished = self._finalized

        if finished:
            # the object drops a finished handler without calling delete(); the fit held off during the session is made here
            _wire_slack_handler.WireSlackHandler.add_ended(self)

        return finished

    @property
    @_check_types.do
    def _paths_table(self) -> "_pjt_wire_path.PJTWirePathsTable":
        """
        The database table the route of the target is kept in.

        This is the wire paths table here. The cable session
        (:class:`~harness_designer.add_handlers.editor_3d.cable.Cable`) overrides it
        to answer with its own.

        :returns: Table holding the waypoints of the wire being placed.
        :rtype: :class:`~harness_designer.database.project_db.pjt_wire_path.PJTWirePathsTable`
        """

        return self.ptables.pjt_wire_paths_table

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

        if self._extension_mode:
            return self._source_point

        return self._growing_point

    @_check_types.do
    def __call__(self, last_pos: _point.Point, current_pos: _point.Point,
                 had_motion: bool, interaction_type: _interaction.MouseInteraction,
                 clicked_object: _Union["_objects.ObjectBase", None]) -> bool:
        """
        Handle one mouse event of the placement session.

        A move updates the preview, a left click without drag places the start
        (phase 0) or commits the end (phase 1), a right click without drag ends the
        wire at the last committed waypoint and a cancel event aborts the session.

        :param last_pos: Previous mouse position; not used.
        :type last_pos:  :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Current mouse position on the canvas.
        :type current_pos:  :class:`~harness_designer.geometry.point.Point`

        :param had_motion: True if the mouse was dragged since the button went down;
                           such a release is left to the camera controls.
        :type had_motion:  bool

        :param interaction_type: The kind of mouse event.
        :type interaction_type:  :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse as picked by the canvas; not
                               used, the session does its own picking.
        :type clicked_object:  :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: True if the session consumed the event.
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
                    self._handle_second_click(current_pos)

                return True

            if interaction_type is _interaction.MouseInteraction.RIGHT_UP:
                self.finalize_at_last_point()

                return True

        return False

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_3d.Base3D":
        """
        Return the 3D view object of a wrapper object.

        :param obj: Wrapper object.
        :type obj:  :class:`~harness_designer.objects.object_base.ObjectBase`

        :returns: The 3D view object of *obj*.
        :rtype: :class:`~harness_designer.objects.objects_3d.base_3d.Base3D`
        """

        return obj.obj3d

    @_check_types.do
    def _get_wire_part(self) -> _Union["_glb_wire.Wire", None]:
        """
        Look up the global wire part the session is placing.

        :returns: The part row, or None when there is no part id or no such part.
        :rtype: :class:`~harness_designer.database.global_db.wire.Wire` | None
        """

        if self.part_id is None:
            return None

        try:
            return self.mainframe.global_db.wires_table[self.part_id]
        except (IndexError, KeyError):
            return None

    @_check_types.do
    def _ensure_snap_probes(self) -> None:
        """
        Build the snap probes for the current wire part if needed.

        Does nothing when the probes that exist were already built for this part.
        Otherwise the old probes are closed, a new
        :class:`~harness_designer.drag_handlers.editor_3d.wire_snap.SnapProbeSet` is
        built (excluding the wire being worked on) and the ambient highlights are
        applied to its targets.
        """

        wire_part = self._get_wire_part()
        if wire_part is None:
            return

        if (
            self._snap_probes is not None and
            self._snap_probes_part_id == wire_part.db_id
        ):
            return

        if self._snap_probes is not None:
            self._snap_probes.close()
            self._clear_ambient_highlights()

        if self._extension_mode:
            exclude_wire = self._source_wire
        else:
            exclude_wire = self.target

        self._snap_probes = _wire_snap_3d.SnapProbeSet(
            self.mainframe, wire_part, exclude_wire=exclude_wire)

        self._snap_probes_part_id = wire_part.db_id

        self._apply_ambient_highlights()

    @_check_types.do
    def _apply_ambient_highlights(self) -> None:
        """
        Highlight every terminal and splice the wire can snap to.

        This is the ambient tier shown for the whole session. It is distinct from
        the terminal and splice highlights, which additionally mark the single
        target closest to the cursor right now (see :meth:`_set_hover_obj` and
        :meth:`_clear_hover`). It is cleared by
        :meth:`_clear_ambient_highlights`, which is called from :meth:`_cleanup` and
        whenever the probe set is rebuilt for a new part.
        """

        self._ambient_terminals = list(self._snap_probes.snap_terminals)
        self._ambient_splices = list(self._snap_probes.snap_splices)

        for terminal in self._ambient_terminals:
            terminal.obj3d.set_snap_highlight(self._capable_highlight)

        for splice in self._ambient_splices:
            splice.identify(self._capable_highlight)

    @_check_types.do
    def _clear_ambient_highlights(self) -> None:
        """
        Remove the ambient highlight from every snap target of the session.
        """

        for terminal in self._ambient_terminals:
            terminal.obj3d.set_snap_highlight(None)

        for splice in self._ambient_splices:
            splice.identify(None)

        self._ambient_terminals = []
        self._ambient_splices = []

    @_check_types.do
    def _apply_highlight(
        self, obj: "_objects.ObjectBase", material: _materials.GLMaterial
    ) -> None:
        """
        Highlight an object as the one snap target currently engaged.

        A terminal goes through ``set_snap_highlight``, the only thing that reaches
        the wire side surface of a cavity-seated terminal instead of its own,
        possibly invisible, mesh. Everything else (splice, wire layout) is a real
        visible mesh in this view, so a plain ``identify()`` is enough.

        :param obj: The snap target.
        :type obj:  :class:`~harness_designer.objects.object_base.ObjectBase`

        :param material: Highlight material to show.
        :type material:  :class:`~harness_designer.gl.materials.GLMaterial`
        """

        if isinstance(obj, _terminal.Terminal):
            obj.obj3d.set_snap_highlight(material)
        else:
            obj.identify(material)

    @_check_types.do
    def _revert_highlight(self, obj: "_objects.ObjectBase") -> None:
        """
        Take the engaged highlight off an object.

        A terminal or splice that is one of this session's snap targets goes back to
        the ambient "still a valid target" highlight. Anything else, including a
        wire layout (which never carries an ambient highlight), is switched fully
        off.

        :param obj: The object that is no longer the engaged target.
        :type obj:  :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        if isinstance(obj, _terminal.Terminal):
            if obj in self._ambient_terminals:
                obj.obj3d.set_snap_highlight(self._capable_highlight)
            else:
                obj.obj3d.set_snap_highlight(None)
        elif isinstance(obj, _splice.Splice):
            if obj in self._ambient_splices:
                obj.identify(self._capable_highlight)
            else:
                obj.identify(None)
        else:
            obj.identify(None)

    @_check_types.do
    def _set_hover_obj(
        self, obj: _Union["_objects.ObjectBase", None], material: _materials.GLMaterial
    ) -> None:
        """
        Make an object the engaged snap target.

        When the object differs from the current one, the old one is reverted and
        the new one highlighted.

        :param obj: The new target, or None for no target.
        :type obj:  :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :param material: Highlight material for the new target.
        :type material:  :class:`~harness_designer.gl.materials.GLMaterial`
        """

        if obj is not self._hover_obj:
            if self._hover_obj is not None:
                self._revert_highlight(self._hover_obj)

            if obj is not None:
                self._apply_highlight(obj, material)

            self._hover_obj = obj

    @_check_types.do
    def _clear_hover(self) -> None:
        """
        Revert the engaged highlight, if any, and forget the hovered object.
        """

        if self._hover_obj is not None:
            self._revert_highlight(self._hover_obj)
            self._hover_obj = None

    # ------------------------------------------------------------------
    # Growing-end plumbing -- self._growing_point is the actual live
    # Point currently following the cursor: self.target.obj3d.
    # start_position during phase 0 (free-space start only) or
    # _start_add_to_wire's own continue-from-start case; stop_position
    # everywhere else, including all of phase 1. The four column-setters
    # below are the one blessed place that still picks between the
    # 'start'/'stop' DB columns -- callers determine which column via an
    # identity check against self.target.obj3d.start_position, captured
    # ONCE as a local before any of these run (a setter may replace
    # self.target.obj3d's own start_position/stop_position, which would
    # invalidate a check made only after that swap).
    # ------------------------------------------------------------------

    @_check_types.do
    def _set_growing_position3d_id(self, is_start: bool,
                                   point_id: bytes) -> None:
        """
        Point one end of the target's 3D geometry at a database point row.

        :param is_start: True to set the start column, False for the stop column.
        :type is_start:  bool

        :param point_id: Id of the 3D point row.
        :type point_id:  bytes
        """

        if is_start:
            self.target.db_obj.start_position3d_id = point_id
        else:
            self.target.db_obj.stop_position3d_id = point_id

    @_check_types.do
    def _set_growing_position2d_id(self, is_start: bool,
                                   point_id: bytes) -> None:
        """
        Point one end of the target's schematic geometry at a database point row.

        :param is_start: True to set the start column, False for the stop column.
        :type is_start:  bool

        :param point_id: Id of the 2D point row.
        :type point_id:  bytes
        """

        if is_start:
            self.target.db_obj.start_position2d_id = point_id
        else:
            self.target.db_obj.stop_position2d_id = point_id

    @_check_types.do
    def _set_growing_obj3d_position(self, is_start: bool,
                                    point: _point.Point) -> None:
        """
        Give one end of the 3D view object a new live point.

        The point also becomes the growing point that follows the cursor.

        :param is_start: True to set the start end, False for the stop end.
        :type is_start:  bool

        :param point: Live point for that end.
        :type point:  :class:`~harness_designer.geometry.point.Point`
        """

        if is_start:
            self.target.obj3d.set_start_position(point)
        else:
            self.target.obj3d.set_stop_position(point)

        self._growing_point = point

    @_check_types.do
    def _set_growing_objschematic_position(self, is_start: bool,
                                           point: _point.Point) -> None:
        """
        Give one end of the schematic view object a new live point.

        :param is_start: True to set the start end, False for the stop end.
        :type is_start:  bool

        :param point: Live point for that end.
        :type point:  :class:`~harness_designer.geometry.point.Point`
        """

        if is_start:
            self.target.objschematic.set_start_position(point)
        else:
            self.target.objschematic.set_stop_position(point)

    @_check_types.do
    def _update_preview_stop(self, world_pos: _point.Point) -> None:
        """
        Move the growing point to a world position and repaint.

        The existing point is moved in place, so everything bound to it follows.
        Despite the name this is the start point during phase 0.

        :param world_pos: Where to put the growing point. Anything that is not a
                          :class:`~harness_designer.geometry.point.Point` is unpacked
                          into one.
        :type world_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        if not isinstance(world_pos, _point.Point):
            world_pos = _point.Point(*world_pos)

        growing = self._growing_point
        growing += world_pos - growing

        self.mainframe.editor3d.Refresh(False)

    @_check_types.do
    def _project_extension(self, world_np: np.ndarray) -> np.ndarray:
        """
        Constrain a position to the ray an extended wire end may move along.

        The ray starts at the original end point and continues in the direction of
        the wire; positions behind the origin are clamped to it.

        :param world_np: World position as an x, y, z array.
        :type world_np:  :class:`numpy.ndarray`

        :returns: The closest allowed position on the ray.
        :rtype: :class:`numpy.ndarray`
        """

        t = float(np.dot(world_np - self._extension_origin, self._extension_dir))

        return self._extension_origin + max(0.0, t) * self._extension_dir

    @_check_types.do
    def _update_source_endpoint(self, world_np: np.ndarray) -> None:
        """
        Extension mode: move the dragged wire end towards a world position.

        The position is first projected onto the extension ray.

        :param world_np: World position under the mouse as an x, y, z array.
        :type world_np:  :class:`numpy.ndarray`
        """

        proj = self._project_extension(world_np)
        proj_pt = _point.Point(*proj)

        ep = self._source_point
        ep += proj_pt - ep

        self.mainframe.editor3d.Refresh(False)

    # ------------------------------------------------------------------
    # Hover
    # ------------------------------------------------------------------

    @_check_types.do
    def hover(self, mouse_pos: _point.Point) -> None:
        """
        Update the preview and highlights for the mouse position.

        Makes sure the snap probes exist, runs the hover logic for the current mode
        or phase and, once past phase 0, un-hides a preview wire that was hidden
        while its stop point was still at the origin.

        :param mouse_pos: Current mouse position on the canvas.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        self._ensure_snap_probes()

        with self.mainframe.editor3d.context:
            if self._extension_mode:
                self._hover_extension(mouse_pos)
            elif self._phase == 0:
                self._hover_phase0(mouse_pos)
            else:
                self._hover_phase1(mouse_pos)

            # A free-space wire / cable is hidden through phase 0 (see
            # objects_3d.wire.Wire._start_free_space): the stop point is still
            # at the origin until now, so it is shown only once the end being
            # placed has been moved to the cursor.
            if self._phase != 0 and not self.target.obj3d.is_visible:
                self.target.obj3d.is_visible = True

    @_check_types.do
    def _hover_extension(self, mouse_pos: _point.Point) -> None:
        """
        Hover logic for extension mode.

        Over a snap probe the dragged end is moved onto the target and any
        compatibility message is shown; otherwise the end follows the mouse along
        the extension ray. The snap kind and target are remembered for the click.

        :param mouse_pos: Current mouse position on the canvas.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        world_pos_pt = self.camera.get_position_on_focal_plane(mouse_pos)

        picked = _object_picker.find_object(
            mouse_pos, self.camera, self.camera.canvas)

        kind, target = _wire_snap.get_snap_info(picked)

        wire_part = self._get_wire_part()

        if kind is not None:
            if kind == 'terminal':
                _ok, block_msg, warning_msg = (
                    _wire_snap.check_terminal_compat(target, wire_part))
            elif kind == 'splice':
                _ok, block_msg, warning_msg = (
                    _wire_snap.check_splice_compat(target, wire_part))
            else:
                block_msg, warning_msg = None, None

            if block_msg:
                self._overlay.show_message(
                    mouse_pos, block_msg, blocking=True)
            elif warning_msg:
                self._overlay.show_message(
                    mouse_pos, warning_msg, blocking=False)
            else:
                self._overlay.hide_message()

            target_point = _wire_snap.snap_point(kind, target)

            ep = self._source_point
            ep += target_point - ep

            self._extension_snap_kind = kind
            self._extension_snap_target = target

            self.mainframe.editor3d.Refresh(False)

            return

        self._extension_snap_kind = None
        self._extension_snap_target = None
        self._overlay.hide_message()

        self._update_source_endpoint(world_pos_pt.as_numpy)

    @_check_types.do
    def _hover_phase0(self, mouse_pos: _point.Point) -> None:
        """
        Hover logic for phase 0, placing the start point.

        Only a free-space start has a phase 0. It mirrors :meth:`_hover_phase1`:
        a valid attach target under the cursor is highlighted (with a compatibility
        warning if there is one) and the start point jumps onto it, otherwise the
        start point follows the cursor on the focal plane.

        A terminal whose size range the wire does not fit is still used, only the
        message is shown. An incompatible splice shows a blocking message and is not
        highlighted.

        :param mouse_pos: Current mouse position on the canvas.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        wire_part = self._get_wire_part()
        world_pos_pt = self.camera.get_position_on_focal_plane(mouse_pos)

        picked = _object_picker.find_object(
            mouse_pos, self.camera, self.camera.canvas)

        picked = _wire_snap.resolve_picked(picked)

        if picked is self.target:
            picked = None

        if isinstance(picked, _terminal.Terminal):
            warning_msg = None
            if wire_part is not None:
                ok, block_msg, warning_msg = (
                    _wire_snap.check_terminal_compat(picked, wire_part))

                # a terminal the wire is too small / large for is still hovered and can be used (user, 2026-11-12: a terminal takes
                # several wires, so one that is too small has to be placeable): the message is shown, nothing is refused
                if not ok:
                    warning_msg = block_msg

            if warning_msg:
                self._overlay.show_message(
                    mouse_pos, warning_msg, blocking=False)
            else:
                self._overlay.hide_message()

            self._set_hover_obj(picked, self._terminal_highlight)
            self._update_preview_stop(picked.db_obj.attach_position3d)

        elif isinstance(picked, _splice.Splice):
            warning_msg = None
            if wire_part is not None:
                ok, block_msg, warning_msg = (
                    _wire_snap.check_splice_compat(picked, wire_part))

                if not ok:
                    self._overlay.show_message(
                        mouse_pos, block_msg, blocking=True)

                    self._clear_hover()
                    self._update_preview_stop(picked.obj3d.wire_position)

                    return

            if warning_msg:
                self._overlay.show_message(
                    mouse_pos, warning_msg, blocking=False)
            else:
                self._overlay.hide_message()

            self._set_hover_obj(picked, self._splice_highlight)
            self._update_preview_stop(picked.obj3d.wire_position)

        elif isinstance(picked, _wire_layout.WireLayout):
            self._overlay.hide_message()
            self._set_hover_obj(picked, self._wire_layout_highlight)
            self._update_preview_stop(picked.obj3d.position)

        else:
            self._overlay.hide_message()
            self._clear_hover()
            self._update_preview_stop(world_pos_pt)

    @_check_types.do
    def _hover_phase1(self, mouse_pos: _point.Point) -> None:
        """
        Hover logic for phase 1, placing the far end of the wire.

        The growing point snaps to a terminal, splice or wire layout under the
        cursor and otherwise follows the cursor on the focal plane. A wire layout is
        only highlighted when it is the end of a wire of the same part.

        :param mouse_pos: Current mouse position on the canvas.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        project = self.mainframe.project
        wire_part = self._get_wire_part()

        world_pos_pt = self.camera.get_position_on_focal_plane(mouse_pos)

        picked = _object_picker.find_object(
            mouse_pos, self.camera, self.camera.canvas)

        picked = _wire_snap.resolve_picked(picked)

        if picked is self.target:
            picked = None

        if isinstance(picked, _terminal.Terminal):
            warning_msg = None
            if wire_part is not None:
                ok, block_msg, warning_msg = (
                    _wire_snap.check_terminal_compat(picked, wire_part))

                # see _hover_phase0: the terminal is still hovered, the message is shown
                if not ok:
                    warning_msg = block_msg

            if warning_msg:
                self._overlay.show_message(
                    mouse_pos, warning_msg, blocking=False)
            else:
                self._overlay.hide_message()

            self._set_hover_obj(picked, self._terminal_highlight)
            self._update_preview_stop(picked.obj3d.position)

        elif isinstance(picked, _wire_layout.WireLayout):
            self._overlay.hide_message()

            # NOQA -- avoid a cycle at import time
            from ...drag_handlers.editor_3d import wire as _wire_3d

            end_wire, _end = (
                _wire_3d.Wire.wire_layout_end_wire(picked, project, self.part_id))

            if end_wire is not None:
                self._set_hover_obj(picked, self._wire_layout_highlight)
            else:
                self._clear_hover()

            self._update_preview_stop(picked.obj3d.position)

        elif isinstance(picked, _splice.Splice):
            warning_msg = None
            if wire_part is not None:
                ok, block_msg, warning_msg = (
                    _wire_snap.check_splice_compat(picked, wire_part))
                if not ok:
                    self._overlay.show_message(
                        mouse_pos, block_msg, blocking=True)

                    self._clear_hover()
                    self._update_preview_stop(picked.obj3d.wire_position)

                    return

            if warning_msg:
                self._overlay.show_message(
                    mouse_pos, warning_msg, blocking=False)
            else:
                self._overlay.hide_message()

            self._set_hover_obj(picked, self._splice_highlight)
            self._update_preview_stop(picked.obj3d.wire_position)

        else:
            self._overlay.hide_message()
            self._clear_hover()
            self._update_preview_stop(world_pos_pt)

    # ------------------------------------------------------------------
    # Clicks
    # ------------------------------------------------------------------

    @_check_types.do
    def _handle_first_click(self, mouse_pos: _point.Point) -> None:  # NOQA
        """
        Lock in the start point and move on to phase 1.

        The start is attached to whatever hover last engaged (terminal, splice or
        wire layout), or left where it is in free space. An incompatible terminal or
        splice asks the user to confirm first; answering no leaves the session in
        phase 0. Only a free-space start gets here, see the module docstring.

        :param mouse_pos: Mouse position of the click; not used.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        wire_part = self._get_wire_part()

        if isinstance(self._hover_obj, _terminal.Terminal):
            terminal = self._hover_obj

            if wire_part is not None:
                ok, block_msg, _warning_msg = (
                    _wire_snap.check_terminal_compat(terminal, wire_part))
            else:
                ok, block_msg, _warning_msg = (True, None, None)

            if not ok:
                block_msg += '\n\nDo you want to use this wire?'
                button = QtWidgets.QMessageBox.question(
                    self.mainframe, 'Incompatible Wire', block_msg)

                if button == QtWidgets.QMessageBox.StandardButton.No:
                    return

            self._start_circuit_id = terminal.db_obj.circuit_id

            stale_start_id = self.target.obj3d.start_position.db_id[:-2]
            terminal.add_wire(self.target, 'start')
            self.ptables.pjt_points3d_table[stale_start_id].delete()

        elif isinstance(self._hover_obj, _splice.Splice):
            splice = self._hover_obj

            if wire_part is not None:
                ok, block_msg, _warning_msg = (
                    _wire_snap.check_splice_compat(splice, wire_part))
            else:
                ok, block_msg, _warning_msg = (True, None, None)

            if not ok:
                block_msg += '\n\nDo you want to use this wire?'
                button = QtWidgets.QMessageBox.question(
                    self.mainframe, 'Incompatible Wire', block_msg)

                if button == QtWidgets.QMessageBox.StandardButton.No:
                    return

            self._start_circuit_id = None

            stale_start_id = self.target.obj3d.start_position.db_id[:-2]
            self.target.obj3d.start_position.attach(splice.obj3d.wire_position)
            self.target.db_obj.start_position3d_id = splice.db_obj.branch_position3d_id
            self.ptables.pjt_points3d_table[stale_start_id].delete()

            splice.add_wire(self.target)
            self.target.set_sibling(splice, self.target.obj3d.start_position)

        elif isinstance(self._hover_obj, _wire_layout.WireLayout):
            layout = self._hover_obj

            attached = layout.db_obj.attached_wires
            if attached:
                self._adopt_part(attached[0].part_id)

            stale_start_id = self.target.obj3d.start_position.db_id[:-2]
            self.target.obj3d.start_position.attach(layout.obj3d.position)
            self.target.db_obj.start_position3d_id = layout.db_obj.position3d_id
            self.ptables.pjt_points3d_table[stale_start_id].delete()
            self._start_circuit_id = None

        else:
            # Free space -- the start point already sits wherever hover
            # left it.
            self._start_circuit_id = None

        self._clear_hover()
        self._overlay.hide_message()

        self._growing_point = self.target.obj3d.stop_position
        self._phase = 1

    @_check_types.do
    def _adopt_part(self, part_id: bytes) -> None:
        """
        Continue the session with the part of the wire it is started on.

        The preview row and its views take the part too. A cable's part is not given
        to a preview wire, nor a wire's part to a preview cable.

        :param part_id: Catalog wire of the wire being joined.
        :type part_id:  bytes
        """

        if part_id == self.part_id:
            return

        wires_table = self.mainframe.global_db.wires_table
        part = wires_table[part_id]

        if part.is_cable != wires_table[self.part_id].is_cable:
            return

        self.part_id = part_id

        self.target.db_obj.part_id = part_id
        self.target.db_obj.name = f'{part.manufacturer.name} {part.part_number}'

        self.target.obj3d.reload_part()
        self.target.objpegboard.reload_part()
        self.target.objschematic.reload_part()

    @_check_types.do
    def _handle_second_click(self, mouse_pos: _point.Point) -> None:
        """
        Act on a click made while the far end of the wire is being grown.

        What happens depends on what is under the cursor:

        * Terminal: the wire is attached to it and the session ends.
        * Splice: the wire is attached to its branch point, a wire layout is added
                  there if none exists, and the session ends.
        * Wire layout at the end of a wire of the same part: the two wires are
          merged and the session ends.
        * Other wire layout: the session ends with the end where it is.
        * Wire, near one of its ends: it is merged with the preview, or a message is
          shown when the parts differ.
        * Wire, elsewhere, or nothing: the point is committed as a waypoint and the
          session goes on.

        In extension mode the click commits any engaged snap and ends the session.
        An incompatible terminal or splice asks the user to confirm first.

        :param mouse_pos: Mouse position of the click.
        :type mouse_pos:  :class:`~harness_designer.geometry.point.Point`
        """

        project = self.mainframe.project
        wire_part = self._get_wire_part()

        if self._extension_mode:
            if self._extension_snap_kind is not None:
                # commit_snap's own `end` parameter stays a string (see
                # its own definition in handlers.wire_snap) -- reconstruct
                # it here, once, right at this boundary.
                source_endpoint = (
                    'start' if self._source_point is self._source_wire.obj3d.start_position
                    else 'stop')
                _wire_snap.commit_snap(
                    self.mainframe, self._source_wire, source_endpoint,
                    self._extension_snap_kind, self._extension_snap_target)

            self._cleanup()
            self._destroy_overlay()
            self._finalized = True
            return

        picked = _object_picker.find_object(
            mouse_pos, self.camera, self.camera.canvas)

        picked = _wire_snap.resolve_picked(picked)

        if picked is self.target:
            picked = None

        circuit_id = self._start_circuit_id

        if isinstance(picked, _terminal.Terminal):
            if wire_part is not None:
                ok, block_msg, _warning_msg = (
                    _wire_snap.check_terminal_compat(picked, wire_part))

                if not ok:
                    block_msg += '\n\nDo you want to use this wire?'
                    button = QtWidgets.QMessageBox.question(
                        self.mainframe, 'Incompatible Wire', block_msg)

                    if button == QtWidgets.QMessageBox.StandardButton.No:
                        return

            if circuit_id is None:
                circuit_id = picked.db_obj.circuit_id

            # Terminal.add_wire's own `end` parameter stays a string --
            # reconstruct it here, once, right at this boundary.
            is_start = self._growing_point is self.target.obj3d.start_position
            stale_stop_id = self._growing_point.db_id[:-2]
            picked.add_wire(self.target, 'start' if is_start else 'stop')
            self.ptables.pjt_points3d_table[stale_stop_id].delete()

        elif isinstance(picked, _wire_layout.WireLayout):
            # NOQA -- avoid a cycle at import time
            from ...drag_handlers.editor_3d import wire as _wire_3d

            end_wire, other_end = (
                _wire_3d.Wire.wire_layout_end_wire(picked, project, self.part_id))

            if end_wire is not None:
                # merge_wire_into's own `own_end` parameter stays a
                # string -- reconstruct it here, once, right at this
                # boundary.
                own_end = (
                    'start' if self._growing_point is self.target.obj3d.start_position
                    else 'stop')
                # The merge deletes this session's own preview wire. Mark the
                # session finalized first, or that delete takes delete()'s
                # cancel path, which deletes self.target a second time.
                self._finalized = True

                merged = _wire_3d.Wire.merge_wire_into(
                    project, self.target, end_wire,
                    other_end, own_end=own_end)

                self.target = merged
                self.target.identify(None)
                self._cleanup()
                self._destroy_overlay()

                return
            # else: mid-wire or mismatched part -- preview stop already at world pos; keep as-is

        elif isinstance(picked, _splice.Splice):
            if wire_part is not None:
                ok, block_msg, _warning_msg = (
                    _wire_snap.check_splice_compat(picked, wire_part))

                if not ok:
                    block_msg += '\n\nDo you want to use this wire?'
                    button = QtWidgets.QMessageBox.question(
                        self.mainframe, 'Incompatible Wire', block_msg)

                    if button == QtWidgets.QMessageBox.StandardButton.No:
                        return

            is_start = self._growing_point is self.target.obj3d.start_position
            stale_stop_id = self._growing_point.db_id[:-2]
            self._set_growing_obj3d_position(is_start, picked.obj3d.wire_position)
            self._set_growing_position3d_id(is_start, picked.db_obj.branch_position3d_id)
            self.ptables.pjt_points3d_table[stale_stop_id].delete()

            self._set_growing_position2d_id(is_start, picked.db_obj.position2d_id)
            self._set_growing_objschematic_position(is_start, picked.db_obj.position2d)

            picked.add_wire(self.target)
            self.target.set_sibling(
                picked,
                self.target.obj3d.start_position if is_start else self.target.obj3d.stop_position)
            _wire_reroute.on_wire_attached(project, self.target)

            branch_id = picked.db_obj.branch_position3d_id

            existing_layout = self.ptables.pjt_wire_layouts_table.select(
                'id', position3d_id=branch_id)

            if not existing_layout:
                layout_db = self.ptables.pjt_wire_layouts_table.insert(branch_id)
                layout_obj = _wire_layout.WireLayout(self.mainframe, layout_db)
                project.add_wire_layout(layout_obj)

        elif isinstance(picked, _wire.Wire):
            # NOQA -- avoid a cycle at import time
            from ...drag_handlers.editor_3d import wire as _wire_3d

            world_np = self.camera.get_position_on_focal_plane(mouse_pos).as_numpy
            start_np = picked.obj3d.start_position.as_numpy
            stop_np = picked.obj3d.stop_position.as_numpy
            near_start = float(np.linalg.norm(world_np - start_np)) < _SNAP_THRESHOLD
            near_stop = float(np.linalg.norm(world_np - stop_np)) < _SNAP_THRESHOLD

            if not near_start and not near_stop:
                self._commit_waypoint()
                return

            if picked.db_obj.part_id != self.target.db_obj.part_id:
                self._overlay.show_message(
                    mouse_pos, 'Different wire part — cannot join')

                return

            other_end = 'start' if near_start else 'stop'

            # merge_wire_into's own `own_end` parameter stays a string --
            # reconstruct it here, once, right at this boundary.
            own_end = (
                'start' if self._growing_point is self.target.obj3d.start_position else 'stop')

            # Same reason as the layout branch above: finalize before the
            # merge deletes this session's own preview wire.
            self._finalized = True

            merged = _wire_3d.Wire.merge_wire_into(
                project, self.target, picked,
                other_end, own_end=own_end)

            self.target = merged

            self.target.identify(None)
            self._cleanup()
            self._destroy_overlay()

            return

        else:
            self._commit_waypoint()

            return

        if circuit_id != self._start_circuit_id:
            self.target.db_obj.circuit_id = circuit_id

        self.target.identify(None)

        if not self._preexisting_wire:
            project.add_wire(self.target)

        _wire_circuit.reconcile_wire_circuit(project, self.target)

        self._cleanup()
        self._destroy_overlay()
        self._finalized = True

    # ------------------------------------------------------------------
    # Waypoint commit
    # ------------------------------------------------------------------

    @property
    @_check_types.do
    def _waypoints_get_layouts(self) -> bool:
        """
        Whether a committed waypoint gets a wire layout.

        A wire layout is the marker a bundle or another wire attaches to.

        :returns: Always True for a plain wire; the cable session overrides it.
        :rtype: bool
        """

        return True

    @_check_types.do
    def _commit_growing_point_as_waypoint(self) -> None:
        """
        Turn the growing point into a waypoint and grow from a new point.

        The current point is stored in the path table (first when the start end is
        growing, last otherwise), optionally gets a wire layout, and a new point at
        the same position takes over as the growing end.
        """

        project = self.mainframe.project

        self._has_committed_waypoint = True

        is_start = self._growing_point is self.target.obj3d.start_position
        growing_point_id = self._growing_point.db_id[:-2]
        growing_pos = self._growing_point

        wire_id = self.target.db_obj.db_id
        paths_table = self._paths_table

        if is_start:
            paths_table.add(wire_id, '3d', 0, growing_point_id)
        else:
            paths_table.append(wire_id, '3d', growing_point_id)

        if self._waypoints_get_layouts:
            layout_db = self.ptables.pjt_wire_layouts_table.insert(growing_point_id)
            layout_obj = _wire_layout.WireLayout(self.mainframe, layout_db)
            project.add_wire_layout(layout_obj)
            self._committed_layouts.append(layout_obj)

        self._session_waypoint_count += 1

        new_point_db = self.ptables.pjt_points3d_table.insert(
            float(growing_pos.x), float(growing_pos.y), float(growing_pos.z))

        self._set_growing_position3d_id(is_start, new_point_db.db_id)
        self._set_growing_obj3d_position(is_start, new_point_db.point)
        self.target.obj3d.refresh_waypoints()

    @_check_types.do
    def _commit_waypoint(self) -> None:
        """
        Commit a waypoint for a click that did not attach to anything.

        A separate method so that a subclass can refuse or alter the waypoint.
        """

        self._commit_growing_point_as_waypoint()

    # ------------------------------------------------------------------
    # Finishing early / cancellation
    # ------------------------------------------------------------------

    @_check_types.do
    def finalize_at_last_point(self) -> None:
        """
        End the placement at the last committed waypoint.

        Does nothing before the start point is placed. In extension mode the end
        simply stays where it is. A session without any committed waypoint is
        cancelled instead. Otherwise the last waypoint becomes the end of the wire,
        the wire is added to the project if it is new and its circuit is
        reconciled.
        """

        if self._finalized or self._phase == 0:
            return

        if self._extension_mode:
            self._cleanup()
            self._destroy_overlay()
            self._finalized = True
            return

        if not self._has_committed_waypoint:
            self._finalized = True
            self.cancel()
            return

        self._promote_last_committed()

        if not self._preexisting_wire:
            self.mainframe.project.add_wire(self.target)

        _wire_circuit.reconcile_wire_circuit(self.mainframe.project, self.target)

        self._cleanup()
        self._destroy_overlay()
        self._finalized = True

    @_check_types.do
    def _promote_last_committed(self) -> None:
        """
        Make the last waypoint the end of the wire again.

        The waypoint is removed from the path table and its point takes over from
        the growing point, whose row is deleted. The last wire layout of the
        session is deleted too when fewer than two wires are attached to it.
        """

        is_start = self._growing_point is self.target.obj3d.start_position
        stale_id = self._growing_point.db_id[:-2]

        if is_start:
            last_waypoint = self.target.db_obj.waypoints3d[0]
        else:
            last_waypoint = self.target.db_obj.waypoints3d[-1]

        last_point = last_waypoint.point

        self._paths_table.remove(
            self.target.db_obj.db_id, '3d', last_waypoint.db_id)

        self._set_growing_position3d_id(is_start, last_waypoint.db_id)
        self._set_growing_obj3d_position(is_start, last_point)

        self.ptables.pjt_points3d_table[stale_id].delete()

        self._session_waypoint_count -= 1

        if self._committed_layouts:
            last_layout = self._committed_layouts[-1]
            if len(last_layout.db_obj.attached_wires) < 2:
                last_layout.delete()
                self._committed_layouts.pop()

        self.target.obj3d.refresh_waypoints()

    @_check_types.do
    def cancel(self) -> None:
        """
        Undo what the session has done and release its resources.

        * Extension mode: the dragged end goes back to its original position.
        * Add-to-wire mode: the waypoints added by this session are removed one by
          one, restoring the existing wire.
        * New wire: the session's wire layouts and the preview wire are deleted.
        """

        if self._extension_mode and self._extension_original_pos is not None:
            orig_pt = _point.Point(*self._extension_original_pos)

            ep = self._source_point
            ep += orig_pt - ep

            self._cleanup()
            self._destroy_overlay()
            return

        if self._preexisting_wire:
            while self._session_waypoint_count > 0:
                self._promote_last_committed()

            self._cleanup()
            self._destroy_overlay()
            return

        for layout_obj in reversed(self._committed_layouts):
            layout_obj.delete()
        self._committed_layouts = []

        if self.target is not None:
            self.target.delete()

        self._cleanup()
        self._destroy_overlay()

    @_check_types.do
    def _cleanup(self) -> None:
        """
        Clear the highlights and message and close the snap probes.
        """

        self._clear_hover()
        if self._overlay is not None:
            self._overlay.hide_message()

        self._clear_ambient_highlights()

        if self._snap_probes is not None:
            self._snap_probes.close()
            self._snap_probes = None
            self._snap_probes_part_id = None

    @_check_types.do
    def _destroy_overlay(self) -> None:
        """
        Schedule the compatibility message label for deletion.
        """

        if self._overlay is not None:
            self._overlay.deleteLater()
            self._overlay = None

    @_check_types.do
    def delete(self) -> None:
        """
        Tear down the session, cancelling it first if it is still running.

        The wire's board route is fitted last, once the session is over (see
        :meth:`~harness_designer.handlers.wire_slack_handler.WireSlackHandler.add_ended`).
        """

        try:
            if not self._finalized:
                self._finalized = True
                self.cancel()
        finally:
            _wire_slack_handler.WireSlackHandler.add_ended(self)
