# © 2025-2026 Kevin G. Schlosser

"""Segment-local drag for a Wire in the peg-board editor.

Thin, view-specific shell around
:class:`~harness_designer.handlers.wire_drag_base.WireDragMixin` -- the
whole planning/drag/live-snap-preview algorithm lives there exactly
once, shared with the 3D editor's own drag handler (see that module's
docstring for the full behavioral rule and rationale, including why
the mixin is combined here via explicit, never-``super()`` dispatch in
:meth:`Wire.__init__`/:meth:`Wire.delete` rather than cooperative MRO
chaining). Everything here beyond that is just the small set of "which
object/editor/column belongs to this view" accessors
:class:`~.WireDragMixin` requires every concrete subclass to override
-- never ``getattr``/duck-typing, so IDE navigation and static type-
checking still work.

**Known gap (2026-09-13, narrowed):** finalizing a live in-drag snap
into a real connection on mouse-up works here now for a snap onto
another wire's own dangling end (``handlers.wire_snap.commit_snap``'s
wire-end case reaches ``WireDragMixin.merge_wire_into``, which merges
peg-board geometry too) -- but a snap onto a TERMINAL or SPLICE still
is not: ``Terminal.add_wire``/``Splice.add_wire`` and ``commit_snap``'s
own splice branch remain 3D/2D-only -- see
:mod:`~harness_designer.handlers.wire_drag_base`'s own module docstring.
The live teleport-onto-a-probe this class drives during the drag itself
already works for every snap kind (:class:`~.wire_snap.SnapProbeSet`
builds probes at ``*_position_pegboard``); only committing a
terminal/splice snap on release does not yet.
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np

from ...handlers import wire_drag_base as _wire_drag_base
from .. import editor_pegboard as _editor_pegboard
from ...handlers import rope_pull_handler as _rope_pull_handler
from ... import check_types as _check_types
from . import wire_snap as _wire_snap


if TYPE_CHECKING:
    from ...objects import project as _project
    from ...objects import wire as _wire_object
    from ...database.project_db import pjt_cavity as _pjt_cavity
    from ...database.project_db import pjt_terminal as _pjt_terminal
    from ...geometry import point as _point
    from ...database.project_db import pjt_wire as _pjt_wire
    from ...database.project_db import pjt_wire_layout as _pjt_wire_layout
    from ...gl.canvas_pegboard import canvas as _canvas
    from ...gl.canvas_pegboard import canvas_window as _canvas_window
    from ... import ui as _ui
    from ...objects.objects_pegboard import base_pegboard as _base_pegboard
    from ...database.project_db import pjt_point_pegboard as _pjt_point_pegboard


class Wire(_editor_pegboard.DragHandlerPegboard, _wire_drag_base.WireDragMixin):
    """
    Segment-local drag for a Wire in the peg-board editor.

    All planning, drag and snap mechanics come from
    :class:`~harness_designer.handlers.wire_drag_base.WireDragMixin`; this class only
    supplies the peg-board accessors the mixin requires, its own explicit
    ``__init__``/``delete``/``__call__`` and the Y lock. See the module docstring.
    """

    _SnapProbeSet = _wire_snap.SnapProbeSet

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_wire_object.Wire") -> "_base_pegboard.BasePegboard":
        """
        Return the peg-board view object of a wire.

        :param obj: The wire.
        :type obj: :class:`~harness_designer.objects.wire.Wire`

        :returns: The wire's peg-board view object.
        :rtype: :class:`~harness_designer.objects.objects_pegboard.base_pegboard.BasePegboard`
        """

        return obj.objpegboard

    @staticmethod
    @_check_types.do
    def _get_editor(mainframe: "_ui.MainFrame") -> "_canvas.Canvas":
        """
        Return the peg board's inner GL canvas.

        :param mainframe: The application's main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :returns: The peg board's canvas.
        :rtype: :class:`~harness_designer.gl.canvas_pegboard.canvas.Canvas`
        """

        return mainframe.editor_pegboard.editor._canvas  # NOQA

    @staticmethod
    @_check_types.do
    def _points_table(project: "_project.Project") -> "_pjt_point_pegboard.PJTPointsPegboardTable":
        """
        Return the table that stores this view's points.

        :param project: The project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :returns: The project's peg-board points table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_point_pegboard.PJTPointsPegboardTable`
        """

        return project.ptables.pjt_points_pegboard_table

    @staticmethod
    @_check_types.do
    def _waypoints(wire_db_obj: "_pjt_wire.PJTWire") -> list["_pjt_point_pegboard.PJTPointPegboard"]:
        """
        Return a wire's interior waypoints on the peg board.

        :param wire_db_obj: The wire's database row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: The peg-board waypoint points, in route order.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_point_pegboard.PJTPointPegboard`]
        """

        return wire_db_obj.waypoints_pegboard

    @staticmethod
    @_check_types.do
    def _wire_position_id_raw(obj: _Union["_wire_object.Wire", "_pjt_cavity.PJTCavity", "_pjt_terminal.PJTTerminal"]) -> bytes | None:
        """
        Return the stored peg-board wire-routing point id of an object.

        :param obj: A wire, cavity or terminal.
        :type obj: :class:`~harness_designer.objects.wire.Wire` | :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity` | :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal`

        :returns: The ``wire_position_pegboard_id_raw`` value.
        :rtype: bytes | None
        """

        return obj.wire_position_pegboard_id_raw

    @staticmethod
    @_check_types.do
    def _attach_position_id_raw(obj: _Union["_wire_object.Wire", "_pjt_cavity.PJTCavity", "_pjt_terminal.PJTTerminal"]) -> bytes | None:
        """
        Return the stored peg-board attach point id of an object.

        :param obj: A wire, cavity or terminal.
        :type obj: :class:`~harness_designer.objects.wire.Wire` | :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity` | :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal`

        :returns: The ``attach_position_pegboard_id_raw`` value.
        :rtype: bytes | None
        """

        return obj.attach_position_pegboard_id_raw

    @staticmethod
    @_check_types.do
    def _get_start_position_id(wire_db_obj: "_pjt_wire.PJTWire") -> bytes | None:
        """
        Return the point id of a wire's start on the peg board.

        :param wire_db_obj: The wire's database row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: The start point id.
        :rtype: bytes | None
        """

        return wire_db_obj.start_position_pegboard_id

    @staticmethod
    @_check_types.do
    def _set_start_position_id(wire_db_obj: "_pjt_wire.PJTWire", value: bytes | None) -> None:
        """
        Set the point id of a wire's start on the peg board.

        :param wire_db_obj: The wire's database row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :param value: The new start point id.
        :type value: bytes | None
        """

        wire_db_obj.start_position_pegboard_id = value

    @staticmethod
    @_check_types.do
    def _get_stop_position_id(wire_db_obj: "_pjt_wire.PJTWire") -> bytes | None:
        """
        Return the point id of a wire's stop on the peg board.

        :param wire_db_obj: The wire's database row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: The stop point id.
        :rtype: bytes | None
        """

        return wire_db_obj.stop_position_pegboard_id

    @staticmethod
    @_check_types.do
    def _set_stop_position_id(wire_db_obj: "_pjt_wire.PJTWire", value: bytes | None) -> None:
        """
        Set the point id of a wire's stop on the peg board.

        :param wire_db_obj: The wire's database row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :param value: The new stop point id.
        :type value: bytes | None
        """

        wire_db_obj.stop_position_pegboard_id = value

    @staticmethod
    @_check_types.do
    def _layout_position_id(layout_db_obj: "_pjt_wire_layout.PJTWireLayout") -> bytes | None:
        """
        Return the peg-board point id of a wire layout.

        :param layout_db_obj: The wire layout's database row.
        :type layout_db_obj: :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayout`

        :returns: The layout's peg-board point id.
        :rtype: bytes | None
        """

        return layout_db_obj.position_pegboard_id

    @staticmethod
    @_check_types.do
    def _is_in_view(obj: "_wire_object.Wire") -> bool:
        """
        Tell whether a wire is shown on the peg board.

        :param obj: The wire.
        :type obj: :class:`~harness_designer.objects.wire.Wire`

        :returns: The wire's ``is_in_pegboardview`` flag.
        :rtype: bool
        """

        return obj.is_in_pegboardview

    @_check_types.do
    def __init__(self, canvas: "_canvas_window.CanvasWindow", target: _wire_drag_base._WireOrCable,  # NOQA
                 plan: _wire_drag_base.WireDragPlan):
        """
        Arm a peg-board wire drag.

        Both bases are initialised by name, never through ``super()`` (see
        :mod:`~harness_designer.handlers.wire_drag_base`), so the result does not depend
        on the base-class order.

        :param canvas: The peg-board canvas window the drag happens on.
        :type canvas: :class:`~harness_designer.gl.canvas_pegboard.canvas_window.CanvasWindow`

        :param target: The wire or cable being dragged.
        :type target: :class:`~harness_designer.objects.wire.Wire` | :class:`~harness_designer.objects.cable.Cable`

        :param plan: What the click drags.
        :type plan: :class:`~harness_designer.handlers.wire_drag_base.WireDragPlan`
        """

        # Explicit, never super() -- see handlers.wire_drag_base's own
        # module docstring on why: a bare super() call here would only
        # stay correct for as long as DragHandlerPegboard and
        # WireDragMixin never happen to gain a same-named method, and
        # nothing enforces that. Calling each one by its own name is
        # correct regardless of base-class order or any future change
        # to either class -- confirmed empirically, several ways,
        # 2026-09-13.
        #
        # DragHandlerPegboard.__init__ caches target.objpegboard.
        # touching_budgets() -- meaningful for a single-point anchor
        # drag, a harmless no-op here (a Wire has no single point3d_id
        # of its own, see objects_pegboard.wire.Wire's own docstring,
        # so that always returns []), not worth skipping.
        _editor_pegboard.DragHandlerPegboard.__init__(self, canvas, target)
        self._arm_drag(canvas, target, plan)

    @_check_types.do
    def delete(self) -> None:
        """
        End the drag.

        Releases the mixin's drag state and then the base handler. When any part of the
        wire's peg-board route runs through a bundle, the release frame reconciles the
        length change for real (not as an overlay), so the bundle's bends get their
        layouts.
        """

        self._disarm_drag()
        _editor_pegboard.DragHandlerPegboard.delete(self)

        # The release frame: a wire routed through a bundle gets its real (not overlay)
        # reconcile now, so the bundle's bends get their layouts.
        mainframe = self.canvas.mainframe
        wire_db_obj = self.target.db_obj
        rows = mainframe.project.ptables.pjt_wire_paths_table.for_wire(wire_db_obj.db_id, 'pegboard')
        if any(row.bundle_id is not None for row in rows):
            _rope_pull_handler.realize_length_change(mainframe, wire_db_obj, in_progress=False)

    @property
    @_check_types.do
    def placement_position(self) -> _Union["_point.Point", None]:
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
    def __call__(self, delta: "_point.Point", mouse_pos: "_point.Point") -> None:
        """
        Apply one mouse move through the shared wire drag.

        The mixin is called by name on purpose: ``DragHandlerBase.__call__`` (which only
        raises ``NotImplementedError``) comes before ``WireDragMixin`` in the MRO, so
        plain inheritance would find the wrong one.

        :param delta: The screen-space mouse movement for this event.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: The current screen-space cursor position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        # Explicit, never a bare inherited lookup -- DragHandlerPegboard's
        # own ancestor DragHandlerBase also defines __call__ (as an
        # unconditional NotImplementedError, meant to be overridden per
        # concrete handler), and it sits before WireDragMixin in this
        # class's MRO since DragHandlerPegboard is listed first in the
        # class statement. Relying on plain inheritance to find __call__
        # would resolve to DragHandlerBase's NotImplementedError instead
        # of WireDragMixin's real logic -- confirmed live (the 3D
        # editor's identical Wire class hit exactly this), 2026-09-13.
        # Same rule as __init__/delete above.
        _wire_drag_base.WireDragMixin.__call__(self, delta, mouse_pos)

    @_check_types.do
    def _move_delta(self, anchor: "_point.Point", last_pos: "_point.Point",
                     delta: "_point.Point", aabb: np.ndarray) -> "_point.Point":
        """
        Return this frame's world movement with Y locked to exactly 0.

        Do NOT rely on the peg board's locked top-down orthographic camera to keep Y at
        0 through the ``ProjectPoint``/``UnprojectPoint`` round trip of
        ``_raw_move_delta``. Those share the screen-space depth channel that the 3D
        perspective camera uses, and X/Z (screen plane) and Y (the camera's viewing
        axis) are only decoupled there for a mathematically perfect top-down camera, so
        float32 imprecision bleeds into world Y. The mixin accumulates the delta into
        its anchor and re-derives depth from that anchor on the next frame, so an
        unclamped drift compounds over a drag (the cause of a "wire drops below the
        floor" report). Locking Y to zero was a design requirement for this view from
        the start: no choice-of-axis lock is needed, but Y still needs a hard floor.

        :param anchor: The point the drag is anchored to.
        :type anchor: :class:`~harness_designer.geometry.point.Point`

        :param last_pos: The anchor's position after the previous event.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param delta: The screen-space mouse movement for this event.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param aabb: Bounding box of the dragged object. Not used here.
        :type aabb: np.ndarray

        :returns: The world-space movement, with Y set to 0.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        raw_delta = self._raw_move_delta(anchor, last_pos, delta)
        raw_delta.y = 0.0
        return raw_delta
