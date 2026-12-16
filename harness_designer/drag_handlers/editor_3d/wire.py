# © 2025-2026 Kevin G. Schlosser

"""
Segment local drag for a wire in the 3D editor.

A thin view specific shell around
:class:`~harness_designer.handlers.wire_drag_base.WireDragMixin`. The whole
planning, drag and live snap preview algorithm lives there once, shared with the
peg board editor's drag handler; see that module for the behaviour rule and for
why the mixin is combined through explicit, never ``super()``, calls in
:meth:`Wire.__init__` and :meth:`Wire.delete` instead of cooperative MRO
chaining.

Beyond that there are only the small accessors that say which object, editor and
column belong to this view, which the mixin requires every concrete class to
override, and the one thing that is really 3D only: locking the raw projected
delta to the dominant axis (:meth:`Wire._move_delta`, which uses
:class:`~harness_designer.drag_handlers.editor_3d.DragHandler3D`'s
``_axis_locked_delta3d``). The peg board's locked top down camera is never
ambiguous the way the free orbit 3D camera is.

Ported from :class:`~harness_designer.gl.canvas_3d.dragging.wire.WireDragObject`
(proven, working code from before this package existed); only import paths and
the base class changed.

The module level ``WireDragPlan`` name is an alias of the shared class.
:mod:`~harness_designer.handlers.wire_snap` and
:mod:`~harness_designer.handlers.wire_handler` call
``Wire.wire_end_anchors``: whether an end is anchored is a project wide topology
fact, not a per view rendering detail, and this class's 3D accessors give that
answer.
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np

from ...geometry import point as _point
from ...handlers import wire_drag_base as _wire_drag_base
from .. import editor_3d as _editor_3d
from ...gl import materials as _materials
from ... import color as _color
from ... import config as _config
from ... import check_types as _check_types
from . import wire_snap as _wire_snap


if TYPE_CHECKING:
    from ...gl.canvas_3d import canvas as _canvas
    from ...gl.canvas_3d import canvas_window as _canvas_window
    from ...objects import project as _project
    from ...objects import wire as _wire_object
    from ...database.project_db import pjt_cavity as _pjt_cavity
    from ...database.project_db import pjt_terminal as _pjt_terminal
    from ...objects import terminal as _terminal
    from ...objects import splice as _splice
    from ...database.project_db import pjt_wire as _pjt_wire
    from ... import ui as _ui
    from ...objects.objects_3d import base_3d as _base_3d
    from ...database.project_db import pjt_point3d as _pjt_point3d


Config = _config.Config.colors.add_object


class Wire(_editor_3d.DragHandler3D, _wire_drag_base.WireDragMixin):
    """
    Segment local drag of a wire in the 3D editor.

    Moves only the one or two path points (a true end or an interior waypoint)
    bounding the segment nearest the click, worked out once at construction by
    ``WireDragMixin.plan_wire_drag``; see
    :mod:`~harness_designer.handlers.wire_drag_base` for the rule. It also builds an
    invisible snap probe set when the moving point can snap, and highlights the
    terminals and splices it can snap to.
    """

    _SnapProbeSet = _wire_snap.SnapProbeSet

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_wire_object.Wire") -> "_base_3d.Base3D":
        """
        The 3D view object of a wire.

        :param obj: The wire or cable.
        :type obj: :class:`~harness_designer.objects.wire.Wire` | :class:`~harness_designer.objects.cable.Cable`

        :returns: ``obj.obj3d``.
        :rtype: :class:`~harness_designer.objects.objects_3d.base_3d.Base3D`
        """

        return obj.obj3d

    @staticmethod
    @_check_types.do
    def _get_editor(mainframe: "_ui.MainFrame") -> "_canvas.Canvas":
        """
        The inner GL canvas of the 3D editor.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :returns: The canvas the snap overlay is parented to.
        :rtype: :class:`~harness_designer.gl.canvas_3d.canvas.Canvas`
        """

        return mainframe.editor3d.editor._canvas  # NOQA

    @staticmethod
    @_check_types.do
    def _points_table(project: "_project.Project") -> "_pjt_point3d.PJTPoints3DTable":
        """
        The 3D points table.

        :param project: The project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :returns: ``pjt_points3d_table``.
        :rtype: :class:`~harness_designer.database.project_db.pjt_point3d.PJTPoints3DTable`
        """

        return project.ptables.pjt_points3d_table

    @staticmethod
    @_check_types.do
    def _waypoints(wire_db_obj: "_pjt_wire.PJTWire") -> list["_pjt_point3d.PJTPoint3D"]:
        """
        The wire's ordered interior waypoints in the 3D view.

        :param wire_db_obj: The wire row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: ``wire_db_obj.waypoints3d``.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_point3d.PJTPoint3D`]
        """

        return wire_db_obj.waypoints3d

    @staticmethod
    @_check_types.do
    def _wire_position_id_raw(obj: _Union["_wire_object.Wire", "_pjt_cavity.PJTCavity", "_pjt_terminal.PJTTerminal"]) -> bytes | None:
        """
        A cavity's or terminal's 3D wire routing point id.

        :param obj: The cavity or terminal row.
        :type obj: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity` | :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal`

        :returns: ``wire_position3d_id_raw``.
        :rtype: bytes | None
        """

        return obj.wire_position3d_id_raw

    @staticmethod
    @_check_types.do
    def _attach_position_id_raw(obj: _Union["_wire_object.Wire", "_pjt_cavity.PJTCavity", "_pjt_terminal.PJTTerminal"]) -> bytes | None:
        """
        A terminal's 3D crimp point id.

        :param obj: The terminal row.
        :type obj: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal`

        :returns: ``attach_position3d_id_raw``.
        :rtype: bytes | None
        """

        return obj.attach_position3d_id_raw

    @staticmethod
    @_check_types.do
    def _get_start_position_id(wire_db_obj: "_pjt_wire.PJTWire") -> bytes | None:
        """
        The wire's 3D start point id.

        :param wire_db_obj: The wire row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: ``start_position3d_id``.
        :rtype: bytes | None
        """

        return wire_db_obj.start_position3d_id

    @staticmethod
    @_check_types.do
    def _set_start_position_id(wire_db_obj: "_pjt_wire.PJTWire", value: bytes | None) -> None:
        """
        Set the wire's 3D start point id.

        :param wire_db_obj: The wire row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :param value: Point row id.
        :type value: bytes | None
        """

        wire_db_obj.start_position3d_id = value

    @staticmethod
    @_check_types.do
    def _get_stop_position_id(wire_db_obj: "_pjt_wire.PJTWire") -> bytes | None:
        """
        The wire's 3D stop point id.

        :param wire_db_obj: The wire row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: ``stop_position3d_id``.
        :rtype: bytes | None
        """

        return wire_db_obj.stop_position3d_id

    @staticmethod
    @_check_types.do
    def _set_stop_position_id(wire_db_obj: "_pjt_wire.PJTWire", value: bytes | None) -> None:
        """
        Set the wire's 3D stop point id.

        :param wire_db_obj: The wire row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :param value: Point row id.
        :type value: bytes | None
        """

        wire_db_obj.stop_position3d_id = value

    @staticmethod
    @_check_types.do
    def _layout_position_id(layout_db_obj: "_pjt_wire_layout.PJTWireLayout") -> bytes | None:
        """
        The 3D point id of a wire layout.

        :param layout_db_obj: The wire layout row.
        :type layout_db_obj: :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayout`

        :returns: ``position3d_id``.
        :rtype: bytes | None
        """

        return layout_db_obj.position3d_id

    @staticmethod
    @_check_types.do
    def _is_in_view(obj: "_wire_object.Wire") -> bool:
        """
        Whether a wire is shown in the 3D editor.

        :param obj: The wire.
        :type obj: :class:`~harness_designer.objects.wire.Wire`

        :returns: ``obj.is_in_3dview``.
        :rtype: bool
        """

        return obj.is_in_3dview

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: _wire_drag_base._WireOrCable,  # NOQA
                 plan: _wire_drag_base.WireDragPlan):
        """
        Arm the drag from its plan and highlight what the wire can snap to.

        Each base is initialised by name rather than through ``super()``, so the result
        does not depend on base order or on the two classes never gaining a method of
        the same name.

        :param canvas: The 3D canvas.
        :type canvas: :class:`~harness_designer.gl.canvas_3d.canvas_window.CanvasWindow`

        :param target: The wire or cable being dragged.
        :type target: :class:`~harness_designer.objects.wire.Wire` | :class:`~harness_designer.objects.cable.Cable`

        :param plan: What the click drags.
        :type plan: :class:`~harness_designer.handlers.wire_drag_base.WireDragPlan`
        """

        # Explicit, never super() -- see handlers.wire_drag_base's own
        # module docstring on why: a bare super() call here would only
        # stay correct for as long as DragHandler3D and WireDragMixin
        # never happen to gain a same-named method, and nothing
        # enforces that. Calling each one by its own name is correct
        # regardless of base-class order or any future change to
        # either class -- confirmed empirically, several ways,
        # 2026-09-13.
        _editor_3d.DragHandler3D.__init__(self, canvas, target)
        self._arm_drag(canvas, target, plan)

        # Ambient "this is a valid snap target" tier, shown for the whole
        # drag -- see _apply_ambient_highlights. Mirrors
        # add_handlers.editor_3d.wire.Wire's own two-tier highlight for
        # the two-click placement flow; this is the drag-to-an-existing-
        # free-end equivalent, same rationale (asked for explicitly by the
        # user, not just the two-click flow).
        self._ambient_terminals: list["_terminal.Terminal"] = []
        self._ambient_splices: list["_splice.Splice"] = []
        self._engaged_kind: str | None = None
        self._engaged_target = None

        self._terminal_highlight = _materials.Plastic(
            _color.Color(*Config.terminal_highlight))
        self._splice_highlight = _materials.Plastic(
            _color.Color(*Config.splice_highlight))
        self._capable_highlight = _materials.Plastic(
            _color.Color(*Config.snap_capable_highlight))

        self._apply_ambient_highlights()

    @_check_types.do
    def _apply_ambient_highlights(self) -> None:
        """
        Mark every terminal and splice the snap probes cover as a possible target.

        The marks stay for the whole drag. The two click wire placement uses the same
        two tier highlight; this is the drag to an existing free end equivalent, asked
        for by the user. Nothing is done without snap probes.
        """

        if self._snap_probes is None:
            return

        self._ambient_terminals = list(self._snap_probes.snap_terminals)
        self._ambient_splices = list(self._snap_probes.snap_splices)

        for terminal in self._ambient_terminals:
            terminal.obj3d.set_snap_highlight(self._capable_highlight)

        for splice in self._ambient_splices:
            splice.identify(self._capable_highlight)

    @_check_types.do
    def _clear_ambient_highlights(self) -> None:
        """
        Remove every snap highlight this drag put on terminals and splices.
        """

        self._set_engaged_target(None, None)

        for terminal in self._ambient_terminals:
            terminal.obj3d.set_snap_highlight(None)

        for splice in self._ambient_splices:
            splice.identify(None)

        self._ambient_terminals = []
        self._ambient_splices = []

    @_check_types.do
    def _set_engaged_target(
        self, kind: str | None,
        target: _Union["_terminal.Terminal", "_splice.Splice", tuple["_wire_object.Wire", str], None]
    ) -> None:
        """
        Move the "snap engaged here" highlight to another target.

        The target that had it goes back to the "possible target" highlight. Only
        terminals and splices are tinted; a ``'wire'`` target (merging onto another
        dangling end of the same part) has no mesh of its own to tint.

        :param kind: ``'terminal'``, ``'splice'``, ``'wire'`` or ``None``.
        :type kind: str | None

        :param target: What the drag has snapped to, as found by
                       ``WireDragMixin.__call__``.
        :type target: :class:`~harness_designer.objects.terminal.Terminal` | :class:`~harness_designer.objects.splice.Splice` | tuple[:class:`~harness_designer.objects.wire.Wire`, str] | None
        """

        if target is self._engaged_target:
            return

        if self._engaged_kind == 'terminal':
            self._engaged_target.obj3d.set_snap_highlight(self._capable_highlight)
        elif self._engaged_kind == 'splice':
            self._engaged_target.identify(self._capable_highlight)

        self._engaged_kind = kind
        self._engaged_target = target

        if kind == 'terminal':
            target.obj3d.set_snap_highlight(self._terminal_highlight)
        elif kind == 'splice':
            target.identify(self._splice_highlight)

    @_check_types.do
    def delete(self) -> None:
        """
        Remove the highlights, snap probes, overlay and move arrows.
        """

        self._clear_ambient_highlights()
        self._disarm_drag()
        _editor_3d.DragHandler3D.delete(self)

    @property
    @_check_types.do
    def placement_position(self) -> _point.Point | None:
        """
        The end being dragged (on its snap target while snapped), or the
        spot the wire was grabbed by when two of its points move together.

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point` or None
        """

        if len(self.moving) == 1:
            return self.moving[0]

        return self.anchor

    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:
        """
        Drag the planned points and update the engaged snap highlight.

        The mixin's ``__call__`` is called by name: in this class's MRO
        :meth:`DragHandlerBase.__call__`, which only raises ``NotImplementedError``,
        comes before :class:`~harness_designer.handlers.wire_drag_base.WireDragMixin`,
        so plain inheritance would pick that one.

        :param delta: Mouse movement since the last event, in screen pixels.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Current cursor position, in screen space.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        # Explicit, never a bare inherited lookup -- DragHandler3D's own
        # ancestor DragHandlerBase also defines __call__ (as an
        # unconditional NotImplementedError, meant to be overridden per
        # concrete handler), and it sits before WireDragMixin in this
        # class's MRO since DragHandler3D is listed first in the class
        # statement. Relying on plain inheritance to find __call__ would
        # resolve to DragHandlerBase's NotImplementedError instead of
        # WireDragMixin's real logic -- confirmed live, 2026-09-13. Same
        # rule as __init__/delete above.
        _wire_drag_base.WireDragMixin.__call__(self, delta, mouse_pos)

        self._set_engaged_target(self.snapped_kind, self.snapped_target)

    @_check_types.do
    def _move_delta(self, anchor: _point.Point, last_pos: _point.Point, delta: _point.Point, aabb: np.ndarray) -> _point.Point | None:
        """
        The movement applied this frame, locked to one axis.

        A raw screen delta is ambiguous under the free orbit 3D camera, so the movement
        is locked to the axis that dominates once the drag settles, as in every 3D
        drag.

        :param anchor: The point the drag is anchored on.
        :type anchor: :class:`~harness_designer.geometry.point.Point`

        :param last_pos: Position the movement is measured from.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param delta: Mouse movement in screen pixels.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param aabb: Bounding box that sizes the move arrows.
        :type aabb: :class:`numpy.ndarray`

        :returns: The world movement, or ``None`` while the axis lock is settling.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        return self._axis_locked_delta3d(anchor, last_pos, delta, aabb)


# ----------------------------------------------------------------------
# Backward-compatible module-level names -- see the module docstring.
# ----------------------------------------------------------------------

WireDragPlan = _wire_drag_base.WireDragPlan
