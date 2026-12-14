# © 2025-2026 Kevin G. Schlosser

"""
Shared segment-local wire drag, used identically by the 3D and
peg-board editors.

A wire always has two endpoints, each either free, seated in a cavity,
attached to a bare terminal, attached to a wire service loop, or
attached to a splice -- plus zero or more ordered waypoints between
them. What a click-and-drag on the wire's body actually moves depends on
where along that path the click landed:

- A click near a free end drags just that end.
- A click near an end that's anchored (cavity/terminal/splice/wire
  service loop) never drags that end -- see :func:`is_anchor_point`.
- A click on a plain 2-point wire's body (no waypoints) with both ends
  free drags the whole wire (both ends move together).
- A click before the first waypoint or after the last, with that
  bounding end free, drags only that free end.
- A click between two waypoints drags both waypoints bounding that
  segment together.

All of this planning happens once, at drag-start, in
:func:`plan_wire_drag` -- see :class:`WireDragPlan`. Any click
configuration that resolves to nothing draggable (e.g. both ends of the
nearest segment are anchored) returns ``None``, and the caller should
treat the click as a camera-pan instead of starting a no-op drag.

When the plan's moving point is a true wire end (snap-eligible -- see
:attr:`WireDragPlan.snap_point`), the drag also builds an invisible
snap-probe set (see :mod:`~harness_designer.handlers.wire_snap`) at
every terminal's own back point, every splice's own branch point, and
every other open, same-part wire end, and hit-tests the REAL cursor
position against them on every move. Landing within a probe teleports
the dragged point exactly onto it instead of following the mouse;
``snapped_kind``/``snapped_target`` are read by the mouse handler's
button-up handling to commit the connection once the mouse releases. A
hard AWG/cross-section mismatch is purely informational here -- never
blocks the snap itself, only shows a warning overlay (confirmed
2026-08-06: "always allow a snap to occur and the connection to be
made... the user can resolve that issue after").

**:class:`WireDragMixin` defines no constructor -- on purpose, and this
is a hard rule, not a style preference** (confirmed 2026-09-13, matching
the same discipline already used throughout
``database.project_db.mixins``): a mixin's whole value is that it can
be combined with any base class *in either order* without changing
behavior, and the only way to guarantee that is for it to never define
``__init__``/``delete`` (or any other method the "real" base class --
``DragHandler3D``/``DragHandlerPegboard`` -- also defines and expects
to run via cooperative ``super()`` chaining). A method that exists on
both sides of a multiple-inheritance combination has its resolution
decided by base-class order -- reversing ``class Wire(WireDragMixin,
DragHandler3D)`` to ``class Wire(DragHandler3D, WireDragMixin)`` then
silently changes which one runs, or skips one of them entirely (traced
concretely, both directions, on 2026-09-13 -- reversing it either
raises a straight ``TypeError`` at construction, once "fixed" past
that, or silently drops the mixin's own setup entirely). Something as
simple as base-class order must never be able to break the code.

So every method this mixin provides is either (a) uniquely named --
``_arm_drag``/``_disarm_drag``/``__call__``/``_raw_move_delta``/
``_move_delta`` -- nothing else in the hierarchy defines these, so
which class "wins" is never in question regardless of order, or (b) a
plain classmethod that never calls ``super()`` at all
(``is_anchor_point``/``wire_end_anchors``/``plan_wire_drag``). Each
concrete ``Wire`` (``drag_handlers.editor_3d.wire.Wire``/
``drag_handlers.editor_pegboard.wire.Wire``) keeps single, ordinary
inheritance from its own ``DragHandler3D``/``DragHandlerPegboard``, and
writes its own explicit ``__init__``/``delete``/``__call__``, each
calling its real base by name -- ``DragHandler3D.__init__(self, ...)``/
``DragHandler3D.delete(self)``/``DragHandler3D.__call__`` (or the
``DragHandlerPegboard`` equivalents), never ``super()`` -- alongside this
mixin's own ``_arm_drag``/``_disarm_drag``/``__call__`` (reached the same
explicit way). ``__call__`` needs the same explicit treatment as
``__init__``/``delete``: both ``DragHandlerBase`` (this mixin's sibling's
own ancestor) and this mixin define ``__call__``, so plain inheritance
resolves it via MRO order rather than intent -- confirmed live, 2026-09-13,
when ``DragHandlerBase.__call__``'s unconditional ``NotImplementedError``
silently won over this mixin's real logic in both concrete ``Wire``
classes until each added its own explicit override.

**Known gap (2026-09-13, narrowed):** the snap-COMMIT side of this
feature (``wire_snap.commit_snap``) is still 3D-only for a snap onto a
TERMINAL or SPLICE (``Terminal.add_wire``/``Splice.add_wire`` and
``commit_snap``'s own splice branch write only ``*_position3d``/
``*_position2d`` columns) -- ``SnapProbeSet`` already supports per-view
concrete subclasses (probes built at ``*_position_pegboard`` for
peg-board), so the LIVE in-drag teleport-onto-a-probe this module drives
works for peg-board there too, but finalizing THAT specific case into a
real connection on mouse-up does not yet. A snap onto another WIRE's own
dangling end is no longer part of this gap: :meth:`WireDragMixin.
merge_wire_into` merges peg-board geometry too now (full interior-
waypoint reindexing, matching 3D), whenever both wires actually have
peg-board geometry.
"""

from typing import TYPE_CHECKING, Union as _Union
from collections.abc import Callable

import numpy as np

from ..geometry import point as _point
from ..shapes import sleeve as _sleeve_shape
from ..gl import object_picker as _object_picker
from .. import debug as _debug
from .. import check_types as _check_types
from . import wire_snap as _wire_snap
from . import wire_circuit as _wire_circuit
from . import snap_probe_set as _snap_probe_set


if TYPE_CHECKING:
    from ..objects.objectsvar import base_var as _base_var
    from ..database.project_db import pjt_wire as _pjt_wire
    from ..database.project_db import pjt_terminal as _pjt_terminal
    from ..database.project_db import pjt_cavity as _pjt_cavity
    from ..database.project_db import pjt_wire_layout as _pjt_wire_layout
    from ..database.project_db import pjt_wire_path as _pjt_wire_path
    from ..database.project_db import pjt_point3d as _pjt_point3d
    from ..database.project_db import pjt_point_pegboard as _pjt_point_pegboard
    from ..gl.canvas_base import canvas_base as _canvas_base
    from ..gl.canvas_base import canvas_window_base as _canvas_window_base
    from .. import objects as _objects
    from .. import ui as _ui
    from ..objects import project as _project
    from ..objects import wire as _wire_object
    from ..objects import cable as _cable_object
    from ..objects import wire_layout as _wire_layout_object


# What is dragged by this algorithm: a wire, or a cable (a cable is dragged as a wire is, without the snap).
_WireOrCable = _Union["_wire_object.Wire", "_cable_object.Cable"]


class WireDragPlan:
    """
    What a click on a wire's body should drag.

    Computed once at drag start by :meth:`WireDragMixin.plan_wire_drag` and
    consumed by :meth:`WireDragMixin._arm_drag`.

    :ivar moving: The one or two live ``Point`` objects to translate together.
    :ivar anchor: The path point nearest the click, used as the screen projection
                  anchor (see :meth:`WireDragMixin._raw_move_delta`).
    :ivar snap_point: The actual ``Point`` (not a ``'start'``/``'stop'`` label)
                      when *moving* is a single point that is also the wire's own
                      true end, and so may snap. ``None`` otherwise: a moving pair
                      or a single non-end point never snaps.
    """

    __slots__ = ('moving', 'anchor', 'snap_point')

    @_check_types.do
    def __init__(
            self, moving: list[_point.Point], anchor: _point.Point,
            snap_point: _point.Point | None):
        """
        Store what is to be dragged.

        :param moving: The points to translate together.
        :type moving: list[:class:`~harness_designer.geometry.point.Point`]

        :param anchor: The screen projection anchor point.
        :type anchor: :class:`~harness_designer.geometry.point.Point`

        :param snap_point: The moving end point that may snap, or ``None``.
        :type snap_point: :class:`~harness_designer.geometry.point.Point` | None
        """

        self.moving = moving
        self.anchor = anchor
        self.snap_point = snap_point


class WireDragMixin:
    """
    Shared segment-local wire drag behaviour.

    See the module docstring for the hard rule this class follows (no
    ``__init__``/``delete``, ever) and why. The concrete per-view classes
    (``drag_handlers.editor_3d.wire.Wire`` and
    ``drag_handlers.editor_pegboard.wire.Wire``) mix this in alongside their own
    ``DragHandler3D``/``DragHandlerPegboard``, in either order, and MUST override
    every view-specific accessor (never ``getattr`` or duck typing, so IDE
    navigation and static type checking keep working).

    The class attributes below are placeholders documenting what a concrete class
    establishes, through :meth:`_arm_drag`, before the other methods are usable:

    * canvas: The canvas the drag happens in.
    * target: The wire or cable being dragged.
    * moving: The points being moved.
    * anchor: The screen projection anchor point.
    * last_pos: World position of the anchor after the previous move.
    * snap_point: The moving end that may snap, or ``None``.
    * _snap_probes: The probe set built for a snap-eligible drag.
    * _overlay: The snap message overlay.
    * snapped_kind: What the end is snapped to, or ``None``.
    * snapped_target: The object the end is snapped to, or ``None``.
    * pick_offset: Offset from the anchor to the point it was picked at.

    ``_SnapProbeSet`` must be set by every concrete class to its view's own
    ``SnapProbeSet`` subclass.
    """

    # Class-level placeholders -- document what a concrete class's own
    # __init__ must establish (via _arm_drag) before this mixin's other
    # methods are usable. Same convention objects.mixins.wire.
    # WireTypeMixin already uses for the same reason.
    canvas = None
    target = None
    moving = None
    anchor = None
    last_pos = None
    snap_point = None
    _snap_probes = None
    _overlay = None
    snapped_kind = None
    snapped_target = None
    pick_offset = None

    # ------------------------------------------------------------------
    # View-specific accessors -- every concrete subclass MUST override
    # every one of these. Never getattr/duck-typing, so IDE navigation
    # and static type-checking keep working across the whole hierarchy.
    # ------------------------------------------------------------------

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_var.BaseVar":
        """
        Return an object's view-specific wrapper for this editor.

        This is ``obj.obj3d`` or ``obj.objpegboard``.

        :param obj: The scene object.
        :type obj: :class:`~harness_designer.objects.ObjectBase`

        :returns: The view object.
        :rtype: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`

        :raises NotImplementedError: Always, until a concrete class overrides it.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _get_editor(mainframe: "_ui.MainFrame") -> "_canvas_base.CanvasBase":
        """
        Return this view's INNER GL canvas widget.

        That is ``mainframe.editorX.editor._canvas``, not the wrapper
        ``mainframe.editorX.editor`` itself, which is un-offset and usually smaller
        (see ``CanvasWindowBase.objects_in_window`` on why the two differ). It is used
        as the parent of a
        :class:`~harness_designer.handlers.wire_snap.SnapOverlay`, whose
        ``show_message`` places it using mouse positions measured against that same
        inner canvas.

        :param mainframe: The application main frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :returns: The canvas widget.
        :rtype: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`

        :raises NotImplementedError: Always, until a concrete class overrides it.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _points_table(project: "_project.Project") -> _Union["_pjt_point3d.PJTPoints3DTable", "_pjt_point_pegboard.PJTPointsPegboardTable"]:
        """
        Return this view's points table.

        ``pjt_points3d_table`` or ``pjt_points_pegboard_table``. It is used to resolve
        a point's ``parent_point_id`` in :meth:`is_anchor_point` and to tell which view
        is being dragged.

        :param project: The open project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :returns: The points table.
        :rtype: :class:`~harness_designer.database.project_db.pjt_point3d.PJTPoints3DTable` |
                :class:`~harness_designer.database.project_db.pjt_point_pegboard.PJTPointsPegboardTable`

        :raises NotImplementedError: Always, until a concrete class overrides it.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _waypoints(wire_db_obj: "_pjt_wire.PJTWire") -> list:
        """
        Return a wire's ordered interior waypoints for this view.

        ``wire_db_obj.waypoints3d`` or ``waypoints_pegboard``.

        :param wire_db_obj: The wire's database row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: The waypoint point rows, from start to stop.
        :rtype: list

        :raises NotImplementedError: Always, until a concrete class overrides it.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _wire_position_id_raw(obj: _Union["_pjt_cavity.PJTCavity", "_pjt_terminal.PJTTerminal"]) -> bytes | None:
        """
        Return a cavity's or terminal's wire-side point id for this view.

        This is its ``wire_position*_id_raw`` column (see :meth:`is_anchor_point`).

        :param obj: The cavity or terminal database row.
        :type obj: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity` |
                   :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal`

        :returns: The point id, or ``None``.
        :rtype: bytes | None

        :raises NotImplementedError: Always, until a concrete class overrides it.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _attach_position_id_raw(obj: "_pjt_terminal.PJTTerminal") -> bytes | None:
        """
        Return a terminal's wire attachment point id for this view.

        This is its ``attach_position*_id_raw`` column (see :meth:`is_anchor_point`).

        :param obj: The terminal database row.
        :type obj: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal`

        :returns: The point id, or ``None``.
        :rtype: bytes | None

        :raises NotImplementedError: Always, until a concrete class overrides it.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _get_start_position_id(wire_db_obj: "_pjt_wire.PJTWire") -> bytes | None:
        """
        Return a wire's start point id for this view.

        :param wire_db_obj: The wire's database row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: The ``start_position*_id`` column of this view.
        :rtype: bytes | None

        :raises NotImplementedError: Always, until a concrete class overrides it.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _set_start_position_id(wire_db_obj: "_pjt_wire.PJTWire", value: bytes | None) -> None:
        """
        Set a wire's start point id for this view.

        :param wire_db_obj: The wire's database row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :param value: The point id.
        :type value: bytes | None

        :raises NotImplementedError: Always, until a concrete class overrides it.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _get_stop_position_id(wire_db_obj: "_pjt_wire.PJTWire") -> bytes | None:
        """
        Return a wire's stop point id for this view.

        :param wire_db_obj: The wire's database row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: The ``stop_position*_id`` column of this view.
        :rtype: bytes | None

        :raises NotImplementedError: Always, until a concrete class overrides it.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _set_stop_position_id(wire_db_obj: "_pjt_wire.PJTWire", value: bytes | None) -> None:
        """
        Set a wire's stop point id for this view.

        :param wire_db_obj: The wire's database row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :param value: The point id.
        :type value: bytes | None

        :raises NotImplementedError: Always, until a concrete class overrides it.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _layout_position_id(layout_db_obj: "_pjt_wire_layout.PJTWireLayout") -> bytes | None:
        """
        Return a wire layout's point id for this view.

        :param layout_db_obj: The wire layout's database row.
        :type layout_db_obj: :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayout`

        :returns: The ``position*_id`` column of this view.
        :rtype: bytes | None

        :raises NotImplementedError: Always, until a concrete class overrides it.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _is_in_view(obj: "_objects.ObjectBase") -> bool:
        """
        Test whether a facade object has a presence in this view.

        This is its ``is_in_3dview`` or ``is_in_pegboardview``.

        :param obj: The scene object.
        :type obj: :class:`~harness_designer.objects.ObjectBase`

        :returns: ``True`` when the object is in this view.
        :rtype: bool

        :raises NotImplementedError: Always, until a concrete class overrides it.
        """

        raise NotImplementedError

    # _SnapProbeSet: this view's own concrete snap_probe_set.SnapProbeSet
    # subclass, living in that view's own drag_handlers.editor_*.wire_snap
    # module -- every concrete Wire class MUST set this at class level.
    _SnapProbeSet: _snap_probe_set.SnapProbeSetType | None = None

    # ------------------------------------------------------------------
    # Shared planning -- classmethods so they can run before any
    # instance exists (mirrors gl.object_picker.find_object's own
    # `get_view` parameter style: an explicit callable, never getattr).
    # Never call super() -- plain classmethods, no lifecycle role, so
    # they're exempt from this mixin's own "no constructor" rule (that
    # rule is specifically about methods that would otherwise collide
    # with DragHandler3D/DragHandlerPegboard's own; nothing there
    # defines these names either).
    # ------------------------------------------------------------------

    @classmethod
    @_check_types.do
    def is_anchor_point(cls, project: "_project.Project", point_id: bytes) -> bool:
        """
        Test whether a point is one a drag must never move directly.

        That is a point rigidly tied to a cavity's or terminal's wire-routing point,
        the split point of a cable's conductor (the end of a lead that meets the trunk,
        which stays on the trunk's split plane; the cable moves it) and, in the 3D view,
        the branch point of a cable's solder sleeve (the end of the sleeve's pigtail is
        set onto the sleeve, which the cable moves; the board does not draw sleeves).

        A point attached to a terminal, splice or cavity that can carry more than one
        wire gets its own cloned row for the second and later wires (one point can only
        carry a single ``wire_id``/``idx`` tag at a time, see
        ``Terminal._own_or_cloned_point_id``), with ``parent_point_id`` set to the real
        anchor point's id. A clone's own id therefore never equals the terminal's or
        cavity's routing point id, so the id is first resolved to the parent (a no-op
        when the point isn't a clone).

        :param project: The open project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param point_id: Point row id in this view's points table.
        :type point_id: bytes

        :returns: ``True`` when the point is anchored.
        :rtype: bool
        """

        points_table = cls._points_table(project)

        point_row = points_table[point_id]
        parent_id = point_row.parent_point_id

        if parent_id is not None:
            check_id = parent_id
        else:
            check_id = point_id

        for cavity in project.cavities:
            if cls._wire_position_id_raw(cavity.db_obj) == check_id:
                return True

        for terminal in project.terminals:
            if check_id in (
                cls._wire_position_id_raw(terminal.db_obj),
                cls._attach_position_id_raw(terminal.db_obj),
            ):
                return True

        # The split point of a cable's conductor, the end of a lead that meets the trunk: it stays on the trunk's split plane
        # (the cable moves it, see objects.cable.Cable), so a drag never moves it; the board's split point is the same.
        conductors = project.ptables.pjt_cable_conductors_table

        if points_table is project.ptables.pjt_points_pegboard_table:
            columns = ('start_split_point_pegboard_id', 'stop_split_point_pegboard_id')
        else:
            columns = ('start_split_point3d_id', 'stop_split_point3d_id')

        for column in columns:
            if conductors.select('id', **{column: check_id}):
                return True

        # The branch point of a solder sleeve on a cable's shield (its pigtail's end is set onto the sleeve): the sleeve is moved by
        # the cable (Cable._sync_shield_sleeve), the wire's end on it is not moved by a drag. The board does not draw sleeves.
        if points_table is not project.ptables.pjt_points_pegboard_table:
            ptables = project.ptables

            for row in ptables.pjt_cables_table.select('start_shield_splice_id', 'stop_shield_splice_id'):
                for sleeve_id in row:
                    if sleeve_id is not None and ptables.pjt_splices_table.select('id', id=sleeve_id, branch_point3d_id=check_id):
                        return True

        return False

    @classmethod
    @_check_types.do
    def _route_locked_point_ids(cls, project: "_project.Project", wire_obj: "_wire_object.Wire") -> set[bytes]:
        """
        Ids of a wire's route points that dragging the wire must never move.

        Every bundle or transition tagged point, plus the untagged guard point right
        next to a tagged one, in this view (the same rule as
        ``rope_pull_handler._wire_protected_runs``).

        :param project: The open project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param wire_obj: The wire being dragged.
        :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

        :returns: The locked point ids.
        :rtype: set[bytes]
        """

        ptables = project.ptables
        view = 'pegboard' if cls._points_table(project) is ptables.pjt_points_pegboard_table else '3d'
        rows = ptables.pjt_wire_paths_table.for_wire(wire_obj.db_obj.db_id, view)

        tagged = [
            row.bundle_id is not None or row.transition_id is not None
            or row.transition_branch_id is not None for row in rows]

        locked: set[bytes] = set()
        last = len(rows) - 1
        for i, row in enumerate(rows):
            if tagged[i] or (i > 0 and tagged[i - 1]) or (i < last and tagged[i + 1]):
                locked.add(row.point_id)

        return locked

    @classmethod
    @_check_types.do
    def wire_end_anchors(cls, project: "_project.Project",
                         wire_obj: _WireOrCable) -> tuple[bool, bool]:

        """
        Tell which ends of a wire are anchored.

        An end is "anchored" when :meth:`is_anchor_point` says so, for example when it
        sits at a cavity's or terminal's wire-routing point: its position is derived
        from that object's placement, not something a drag should move directly. An end
        that is NOT anchored is always safe to drag freely even when another wire's end
        shares the exact same live ``Point`` (a plain junction), since moving a shared
        ``Point`` with ``+=`` already propagates to everything bound to it.

        Whether an end is anchored is a project-wide topology fact, not a per-view
        rendering detail. Callers that need a view-agnostic answer (the concrete snap
        probe sets) call this through ``drag_handlers.editor_3d.wire.Wire``
        specifically, even from peg board code, and never bare on ``WireDragMixin``:
        every accessor is abstract there, so it just raises ``NotImplementedError``
        (confirmed live, 2026-09-13).

        :param project: The open project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param wire_obj: The wire or cable.
        :type wire_obj: :class:`~harness_designer.objects.wire.Wire` |
                        :class:`~harness_designer.objects.cable.Cable`

        :returns: ``(start_anchored, stop_anchored)``.
        :rtype: tuple[bool, bool]
        """

        view_obj = cls._get_view_object(wire_obj)
        start_id = view_obj.start_position.db_id[:-2]
        stop_id = view_obj.stop_position.db_id[:-2]

        return (cls.is_anchor_point(project, start_id),
                cls.is_anchor_point(project, stop_id))

    @classmethod
    @_check_types.do
    def plan_wire_drag(cls, project: "_project.Project", wire_obj: _WireOrCable,
                       mouse_pos: _point.Point) -> WireDragPlan | None:

        """
        Work out what a click on a wire's body should drag.

        The rule is:

        * True end: a click near the wire's own start or stop (see the view object's
                    ``get_closest_endpoint``: the wire's diameter or 5 mm, whichever is
                    larger) moves that single end. If the end is anchored nothing is
                    dragged.
        * Segment: otherwise the two points bounding the segment nearest the click (see
                   ``get_closest_point``; a true end or interior waypoint on either
                   side) are the moving pair. This also covers a plain two point wire,
                   where the segment is the whole wire.
        * Filtering: anchored points (:meth:`is_anchor_point`) and points locked by a
                     bundle or transition (:meth:`_route_locked_point_ids`) are
                     dropped. Nothing beyond the two bounding points ever moves.

        If nothing is left the caller pans the camera instead of starting a no-op drag.
        Snapping only applies when exactly one point moves and that point is a true
        end.

        :param project: The open project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param wire_obj: The wire or cable that was clicked.
        :type wire_obj: :class:`~harness_designer.objects.wire.Wire` |
                        :class:`~harness_designer.objects.cable.Cable`

        :param mouse_pos: Mouse position on screen.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: The plan, or ``None`` when nothing can be dragged.
        :rtype: :class:`WireDragPlan` | None
        """

        view_obj = cls._get_view_object(wire_obj)

        moving_point, is_endpoint = view_obj.get_closest_endpoint(mouse_pos)

        if is_endpoint:
            point_id = moving_point.db_id[:-2]

            if cls.is_anchor_point(project, point_id):
                return None

            return WireDragPlan(moving=[moving_point],
                                anchor=moving_point.copy(),
                                snap_point=moving_point)

        closest_point, _angle, seg_idx = view_obj.get_closest_point(mouse_pos)
        if closest_point is None:
            return None

        waypoints = cls._waypoints(wire_obj.db_obj)
        chain = ([view_obj.start_position] +
                 [wp.point for wp in waypoints] +
                 [view_obj.stop_position])

        last_idx = len(chain) - 1
        bounding = (seg_idx, seg_idx + 1)

        # A point the wire shares with a bundle/transition, or the guard
        # stub point next to one, is never moved by dragging the WIRE (user,
        # 2026-10-29: only the bundle's own drag moves them) -- moving a
        # shared bundle point from here resized the bundle.
        locked = cls._route_locked_point_ids(project, wire_obj)

        moving = []
        for idx in bounding:
            point = chain[idx]
            point_id = point.db_id[:-2]
            if point_id in locked:
                continue

            if not cls.is_anchor_point(project, point_id):
                moving.append((idx, point))

        if not moving:
            return None

        snap_point = None
        if len(moving) == 1:
            idx, point_obj = moving[0]
            if idx == 0 or idx == last_idx:
                snap_point = point_obj

        return WireDragPlan(moving=[point for _idx, point in moving],
                            anchor=closest_point.copy(),
                            snap_point=snap_point)

    # ------------------------------------------------------------------
    # Shared wire-topology lookups -- also plain classmethods, resolved
    # through cls's own accessors, moved here from handlers.wire_handler
    # (2026-09-13): that module is for view-agnostic code only, and these
    # three were hardcoded to 3D despite peg-board's own WireMenu already
    # calling pick_free_end (silently wrong there whenever both ends were
    # free -- it fed a peg-board-space click position through 3D ray-
    # casting) and peg-board's own drag-commit needing merge_wire_into
    # (see wire_snap.commit_snap). Never call super() -- see the module
    # docstring's own hard rule; same as is_anchor_point/wire_end_anchors/
    # plan_wire_drag above.
    # ------------------------------------------------------------------

    @classmethod
    @_check_types.do
    def wire_layout_end_wire(cls, wire_layout_obj: "_wire_layout_object.WireLayout", project: "_project.Project",
                             part_id: bytes | None) -> tuple["_wire_object.Wire", str] | tuple[None, None]:

        """
        Find the wire whose end a wire layout sits on, in this view.

        :param wire_layout_obj: The wire layout.
        :type wire_layout_obj: :class:`~harness_designer.objects.wire_layout.WireLayout`

        :param project: The open project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param part_id: Wire part the found wire has to be.
        :type part_id: bytes | None

        :returns: ``(wire, 'start')`` or ``(wire, 'stop')`` when exactly one wire in
                  this view ends there and it is of that part. ``(None, None)`` when
                  the layout is mid-wire, shared by two wire ends or no matching wire
                  is attached.
        :rtype: tuple[:class:`~harness_designer.objects.wire.Wire`, str] |
                tuple[None, None]
        """

        if part_id is None:
            return None, None

        layout_pos_id = cls._layout_position_id(wire_layout_obj.db_obj)
        matching = []

        for w in project.wires:
            if not cls._is_in_view(w):
                continue

            view_obj = cls._get_view_object(w)
            start_str = view_obj.start_position.db_id
            stop_str = view_obj.stop_position.db_id
            if start_str and start_str[:-2] == layout_pos_id:
                matching.append((w, 'start'))
            elif stop_str and stop_str[:-2] == layout_pos_id:
                matching.append((w, 'stop'))

        if len(matching) == 1:
            w, ep = matching[0]
            if w.db_obj.part_id == part_id:
                return w, ep

        return None, None

    @classmethod
    @_check_types.do
    def pick_free_end(cls, mainframe: "_ui.MainFrame", wire_obj: "_wire_object.Wire",
                      click_pos: _point.Point | None = None) -> _point.Point | None:

        """
        Return the end of a wire that is free to extend or add onto.

        Used by the Extend Wire and Add to Wire actions of the 3D and peg board wire
        menus, which are disabled when both ends are anchored. The end is returned as
        the view object's own ``start_position`` or ``stop_position`` ``Point``, with
        no ``'start'``/``'stop'`` label; callers compare with ``is`` (user, 2026-10-12:
        "we don't use start and stop in an attempt to identify where the route should
        go... we should be using the actual point and nothing more").

        Exactly one free end wins outright. With both free, the one closer to
        *click_pos* wins, using the same closest point on the path technique
        :meth:`plan_wire_drag` uses. The stop end is taken when there is no click
        position.

        :param mainframe: The application main frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param wire_obj: The wire.
        :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

        :param click_pos: Where the context menu was opened, in this view's screen
                          space.
        :type click_pos: :class:`~harness_designer.geometry.point.Point` | None

        :returns: The free end point, or ``None`` when both ends are anchored.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        project = mainframe.project
        start_anchored, stop_anchored = cls.wire_end_anchors(project, wire_obj)
        view_obj = cls._get_view_object(wire_obj)

        if start_anchored and stop_anchored:
            return None

        if start_anchored:
            return view_obj.stop_position

        if stop_anchored:
            return view_obj.start_position

        if click_pos is None:
            return view_obj.stop_position

        closest_point, _angle, _seg_idx = view_obj.get_closest_point(click_pos)
        if closest_point is None:
            return view_obj.stop_position

        start_dist = float(np.linalg.norm(
            closest_point.as_numpy - view_obj.start_position.as_numpy))

        stop_dist = float(np.linalg.norm(
            closest_point.as_numpy - view_obj.stop_position.as_numpy))

        if start_dist <= stop_dist:
            return view_obj.start_position

        return view_obj.stop_position

    @staticmethod
    @_check_types.do
    def _view_extension_geometry(
            get_view_object: Callable, get_waypoints: Callable, wire_obj: "_wire_object.Wire",
            other_wire: "_wire_object.Wire", own_end: str,
            other_end: str) -> tuple[bytes, bytes, list[bytes], bytes]:

        """
        Collect one view's point ids for extending a wire with another.

        The bookkeeping is the same for every view, fed that view's own
        :meth:`_get_view_object` and :meth:`_waypoints` (see :meth:`merge_wire_into`).

        :param get_view_object: The view's :meth:`_get_view_object`.
        :type get_view_object: collections.abc.Callable

        :param get_waypoints: The view's :meth:`_waypoints`.
        :type get_waypoints: collections.abc.Callable

        :param wire_obj: The wire being absorbed.
        :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

        :param other_wire: The wire being extended.
        :type other_wire: :class:`~harness_designer.objects.wire.Wire`

        :param own_end: End of *wire_obj* at the seam, ``'start'`` or ``'stop'``.
        :type own_end: str

        :param other_end: End of *other_wire* at the seam, ``'start'`` or ``'stop'``.
        :type other_end: str

        :returns: ``(seam_id, discard_id, chain, far_id)``:

                  * seam_id: *other_wire*'s current end point at the seam, which becomes
                             an interior waypoint.
                  * discard_id: *wire_obj*'s own point at the seam, which is dropped.
                  * chain: *wire_obj*'s waypoint ids ordered from the seam outward.
                  * far_id: *wire_obj*'s far end, which becomes *other_wire*'s new end.
        :rtype: tuple[bytes, bytes, list[bytes], bytes]
        """

        own_view = get_view_object(wire_obj)
        other_view = get_view_object(other_wire)

        if other_end == 'start':
            seam_id = other_view.start_position.db_id[:-2]
        else:
            seam_id = other_view.stop_position.db_id[:-2]

        chain = [wp.db_id for wp in get_waypoints(wire_obj.db_obj)]

        if own_end == 'stop':
            # wire_obj's waypoints are stored start->stop and its seam is the
            # stop, so walking away from the seam is walking back toward its
            # start.
            chain.reverse()
            discard_id = own_view.stop_position.db_id[:-2]
            far_id = own_view.start_position.db_id[:-2]
        else:
            discard_id = own_view.start_position.db_id[:-2]
            far_id = own_view.stop_position.db_id[:-2]

        return seam_id, discard_id, chain, far_id

    @staticmethod
    @_check_types.do
    def _extend_route(paths_table: "_pjt_wire_path.PJTWirePathsTable", wire_id: bytes, view: str,
                      other_end: str, seam_id: bytes, chain: list[bytes]) -> None:

        """
        Continue a wire's route past one of its ends.

        The old end point becomes an interior waypoint and the chain follows it.
        Existing route rows, and any tags on them, are left as they are.

        :param paths_table: The wire path table.
        :type paths_table: :class:`~harness_designer.database.project_db.pjt_wire_path.PJTWirePathsTable`

        :param wire_id: The wire being extended.
        :type wire_id: bytes

        :param view: ``'3d'`` or ``'pegboard'``.
        :type view: str

        :param other_end: End being extended, ``'start'`` or ``'stop'``.
        :type other_end: str

        :param seam_id: The old end point's id.
        :type seam_id: bytes

        :param chain: Waypoint ids to add, ordered from the seam outward.
        :type chain: list[bytes]
        """

        if other_end == 'stop':
            for point_id in [seam_id] + chain:
                paths_table.append(wire_id, view, point_id)
        else:
            # Routes are stored start->stop, so a start-side extension is
            # walked outermost point first.
            for offset, point_id in enumerate(list(reversed(chain)) + [seam_id]):
                paths_table.add(wire_id, view, offset, point_id)

    @staticmethod
    @_check_types.do
    def _ensure_layout(project: "_project.Project", id_field: str, point_id: bytes) -> None:

        """
        Make sure a point is marked by a wire layout.

        A layout that is already on the point is kept, otherwise one is created.

        :param project: The open project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param id_field: ``'point3d_id'`` or ``'point_pegboard_id'``.
        :type id_field: str

        :param point_id: The point's row id.
        :type point_id: bytes
        """

        from ..objects import wire_layout as _wire_layout_mod  # NOQA

        layouts_table = project.ptables.pjt_wire_layouts_table

        if layouts_table.select('id', **{id_field: point_id}):
            return

        layout_db = layouts_table.insert(**{id_field: point_id})
        layout_obj = _wire_layout_mod.WireLayout(project.mainframe, layout_db)
        project.add_wire_layout(layout_obj)

    @classmethod
    @_check_types.do
    def merge_wire_into(cls, project: "_project.Project",
                        wire_obj: "_wire_object.Wire",
                        other_wire: "_wire_object.Wire",
                        other_end: str, own_end: str = 'stop') -> "_wire_object.Wire":

        """
        Absorb one wire into another by extending the other wire in place.

        No new wire is created: *other_wire* is extended and *wire_obj* (the preview
        wire, or the dragged wire) is deleted. *wire_obj*'s *own_end* meets
        *other_wire*'s dangling *other_end* at the seam; the part ids must already
        match (checked by the caller). The seam end of *wire_obj* is dropped,
        *other_wire*'s old end point at the seam becomes a permanent interior waypoint
        (marked by a wire layout like any other bend), *wire_obj*'s waypoints follow it
        in order, and *other_wire*'s *other_end* now ends where *wire_obj*'s far end
        was, taking over whatever that end was attached to (its sibling).

        Every view the wires have geometry in is extended, not just the one this was
        reached through, since a wire's 3D and peg board points are independent,
        parallel geometry for the same logical connection. 3D is always present. The
        peg board is extended the same way (full interior waypoint reindexing, not just
        a start/stop id carry over) whenever both wires have complete peg board
        geometry (confirmed 2026-09-13: peg board wires support user placed interior
        waypoints as 3D does). The schematic only takes the new end point and is
        re-routed once the wire is connected at both ends.

        ``circuit_id`` is inherited from *wire_obj* only if *other_wire* has none, and
        the circuit is then reconciled. *other_wire*'s part, name and every other field
        are kept. Wire markers move to *other_wire*.

        :param project: The open project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param wire_obj: The wire to absorb; it is deleted.
        :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

        :param other_wire: The wire to extend.
        :type other_wire: :class:`~harness_designer.objects.wire.Wire`

        :param other_end: End of *other_wire* at the seam, ``'start'`` or ``'stop'``.
        :type other_end: str

        :param own_end: End of *wire_obj* at the seam, ``'start'`` or ``'stop'``. The
                        default is the always growing end of the two click preview
                        flow.
        :type own_end: str

        :returns: *other_wire*.
        :rtype: :class:`~harness_designer.objects.wire.Wire`
        """

        from ..database.project_db.pjt_wire import delete_layouts_at  # NOQA
        from ..drag_handlers.editor_3d import wire as _wire_3d  # NOQA
        from ..drag_handlers.editor_pegboard import wire as _wire_pegboard  # NOQA
        from ..wire_routing import reroute as _wire_reroute  # NOQA

        ptables = project.ptables
        mainframe = project.mainframe
        paths_table = ptables.pjt_wire_paths_table
        layouts_table = ptables.pjt_wire_layouts_table

        own_id = wire_obj.db_obj.db_id
        other_id = other_wire.db_obj.db_id

        (seam_3d, discard_3d, chain_3d,
         far_3d) = cls._view_extension_geometry(_wire_3d.Wire._get_view_object,  # NOQA
                                                _wire_3d.Wire._waypoints,  # NOQA
                                                wire_obj, other_wire,
                                                own_end, other_end)

        if own_end == 'start':
            far_2d = wire_obj.db_obj.stop_position2d_id
        else:
            far_2d = wire_obj.db_obj.start_position2d_id

        # Both wires need COMPLETE peg-board geometry (both ends), not
        # just one end on one side -- a wire only partly present in
        # peg-board has nothing coherent there to extend.
        pegboard_present = (
            _wire_pegboard.Wire._get_start_position_id(wire_obj.db_obj) is not None and  # NOQA
            _wire_pegboard.Wire._get_stop_position_id(wire_obj.db_obj) is not None and  # NOQA
            _wire_pegboard.Wire._get_start_position_id(other_wire.db_obj) is not None and  # NOQA
            _wire_pegboard.Wire._get_stop_position_id(other_wire.db_obj) is not None)  # NOQA

        if pegboard_present:
            (seam_pegboard, discard_pegboard, chain_pegboard,
             far_pegboard) = cls._view_extension_geometry(_wire_pegboard.Wire._get_view_object,  # NOQA
                                                          _wire_pegboard.Wire._waypoints,  # NOQA
                                                          wire_obj, other_wire,
                                                          own_end, other_end)

        # Whatever wire_obj's far end is attached to takes over other_wire's
        # new end instead.
        if own_end == 'start':
            far_sibling = wire_obj.stop_sibling
        else:
            far_sibling = wire_obj.start_sibling

        far_point_3d = ptables.pjt_points3d_table[far_3d].point

        # wire_obj's waypoint points now belong to other_wire's route; take
        # them out of wire_obj's own so its delete() finds nothing of its own
        # to clean up (see PJTWire.delete's WireLayout sweep).
        paths_table.delete_for_wire(own_id)

        cls._extend_route(paths_table, other_id, '3d', other_end, seam_3d, chain_3d)

        if other_end == 'start':
            other_wire.db_obj.start_position3d_id = far_3d
            other_wire.obj3d.set_start_position(far_point_3d)
        else:
            other_wire.db_obj.stop_position3d_id = far_3d
            other_wire.obj3d.set_stop_position(far_point_3d)

        if pegboard_present:
            far_point_pegboard = ptables.pjt_points_pegboard_table[far_pegboard].point

            cls._extend_route(
                paths_table, other_id, 'pegboard', other_end, seam_pegboard, chain_pegboard)

            if other_end == 'start':
                other_wire.db_obj.start_position_pegboard_id = far_pegboard
                other_wire.objpegboard.set_start_position(far_point_pegboard)
            else:
                other_wire.db_obj.stop_position_pegboard_id = far_pegboard
                other_wire.objpegboard.set_stop_position(far_point_pegboard)

        # A free far end has no schematic point; a dangling end never has
        # one either, so there is nothing to change then.
        if far_2d is not None:
            far_point_2d = ptables.pjt_points2d_table[far_2d].point

            if other_end == 'start':
                other_wire.db_obj.start_position2d_id = far_2d
                other_wire.objschematic.set_start_position(far_point_2d)
            else:
                other_wire.db_obj.stop_position2d_id = far_2d
                other_wire.objschematic.set_stop_position(far_point_2d)

        # The seam point is interior now, so it needs its marker.
        cls._ensure_layout(project, 'point3d_id', seam_3d)

        if pegboard_present:
            cls._ensure_layout(project, 'point_pegboard_id', seam_pegboard)

        if far_sibling is not None:
            if other_end == 'start':
                other_end_point = other_wire.obj3d.start_position
            else:
                other_end_point = other_wire.obj3d.stop_position

            other_wire.set_sibling(far_sibling, other_end_point)
            far_sibling.replace_wire(wire_obj, other_wire)

        if other_wire.db_obj.circuit_id is None:
            other_wire.db_obj.circuit_id = wire_obj.db_obj.circuit_id

        # wire_markers remain 3D-only -- a separate, not-yet-view-agnostic
        # feature (see objects.objects_3d.wire_marker), out of scope for
        # this pass.
        for marker in project.wire_markers:
            if marker.db_obj.wire_id == own_id:
                marker.db_obj.wire_id = other_id
                marker.obj3d.rebind_wire(other_wire.db_obj)

        if mainframe.get_selected() is wire_obj:
            wire_obj.set_selected(False)

        wire_obj.delete()

        # wire_obj's own seam points are dropped now that nothing refers to
        # them -- unless it shared the other wire's point, in which case
        # there is nothing separate to drop.
        if discard_3d != seam_3d:
            delete_layouts_at(layouts_table, 'point3d_id', discard_3d)
            ptables.pjt_points3d_table[discard_3d].delete()

        if pegboard_present and discard_pegboard != seam_pegboard:
            delete_layouts_at(layouts_table, 'point_pegboard_id', discard_pegboard)
            ptables.pjt_points_pegboard_table[discard_pegboard].delete()

        other_wire.obj3d.refresh_waypoints()

        if pegboard_present:
            other_wire.objpegboard.refresh_waypoints()

        _wire_reroute.on_wire_attached(project, other_wire)

        _wire_circuit.reconcile_wire_circuit(project, other_wire)

        return other_wire

    @_check_types.do
    def _raw_move_delta(self, anchor: _point.Point,
                        last_pos: _point.Point, delta: _point.Point) -> _point.Point:

        """
        Turn a screen space mouse movement into a world space movement.

        The anchor is projected to the screen, the raw mouse delta is added and the
        result is unprojected at the anchor's depth. The math is the same as that of
        ``drag_handlers.editor_3d.DragHandler3D._delta3d``, moved here because it is
        view-agnostic camera projection. The first call records :attr:`pick_offset`.

        :param anchor: The world position being dragged.
        :type anchor: :class:`~harness_designer.geometry.point.Point`

        :param last_pos: Position after the previous move.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param delta: Mouse movement on screen.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :returns: The un-locked world space movement for this frame.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        anchor_screen = self.canvas.camera.ProjectPoint(anchor)
        depth = anchor_screen.z

        screen_new = anchor_screen + delta
        screen_new.z = depth

        world_hit = self.canvas.camera.UnprojectPoint(screen_new)
        pick_world = self.canvas.camera.UnprojectPoint(anchor_screen)

        if self.pick_offset is None:
            self.pick_offset = anchor - pick_world

        world_hit += self.pick_offset

        return world_hit - last_pos

    @_check_types.do
    def _move_delta(self, anchor: _point.Point,
                    last_pos: _point.Point, delta: _point.Point, aabb: np.ndarray) -> _point.Point:

        """
        The movement actually applied this frame.

        The default is the raw projection delta, which suits a view whose camera needs
        neither axis disambiguation nor a hard axis floor. Neither concrete view uses
        it unchanged: the 3D view overrides it to lock to whichever axis dominated once
        the first few events have settled (see
        ``DragHandler3D._axis_locked_delta3d``), since its free orbit camera makes a
        raw screen delta ambiguous, and the peg board view overrides it to clamp Y to
        exactly 0 every frame, against float32 depth precision drift compounding across
        a drag (confirmed 2026-09-13: the mechanism behind a live "wire drops below the
        floor" bug). The name is unique to this mixin, so a concrete override always
        wins regardless of base class order.

        :param anchor: The world position being dragged.
        :type anchor: :class:`~harness_designer.geometry.point.Point`

        :param last_pos: Position after the previous move.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param delta: Mouse movement on screen.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param aabb: Bounding box of the dragged object's view object; unused here, for
                     the overrides.
        :type aabb: :class:`~numpy.ndarray`

        :returns: The world space movement to apply.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._raw_move_delta(anchor, last_pos, delta)

    @_check_types.do
    def _apply_budget_clamp(self, moving_points: list[_point.Point],  # NOQA
                            delta: _point.Point) -> _point.Point:

        """
        Limit a movement so a drag never exceeds a length budget.

        Clamping a drag so it does not stretch a touching wire or bundle segment past
        its remaining length budget is a peg board concept (see the
        ``drag_handlers.editor_pegboard`` module docstring: "it will not pull the
        things that are at the other ends"). It is **not yet implemented for the peg
        board**: the existing peg board segment drag
        (``Wire._max_scale_within_budget``) computes it per point against
        ``chain_edges.touching_edges``, but that logic assumes the old, always two
        point, segment-only plan, and generalizing it to this algorithm's single point
        (true end) case is follow-up work.

        The one limit applied is the 3D view's: the pigtail of a solder sleeve that
        comes with one is at most ``sleeve.PIGTAIL_LENGTH_MM`` long, measured from the
        middle of the sleeve (:meth:`_clamp_sleeve_pigtail`).

        :param moving_points: The points about to be moved.
        :type moving_points: list[:class:`~harness_designer.geometry.point.Point`]

        :param delta: The proposed movement.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :returns: The movement to apply.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self._clamp_sleeve_pigtail(moving_points, delta)

    @_check_types.do
    def _clamp_sleeve_pigtail(self, moving_points: list[_point.Point], delta: _point.Point) -> _point.Point:  # NOQA

        """
        Keep a catalog solder sleeve's pigtail from being dragged too long.

        The limit (user, 2026-11-11) is ``sleeve.PIGTAIL_LENGTH_MM`` (150 mm), counted
        from the MIDDLE of the sleeve along the wire's route (the sleeve's end, each
        bend, the end being dragged). A drag that would make it longer is shortened to
        the longest it may be. One that does not make it longer is left alone, so a
        pigtail that is already too long can still be pulled in. A wire that is not the
        pigtail of such a sleeve, and every drag in the peg board view (which does not
        draw sleeves), is not limited.

        :param moving_points: The points about to be moved.
        :type moving_points: list[:class:`~harness_designer.geometry.point.Point`]

        :param delta: The proposed movement.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :returns: *delta*, or a shortened movement.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        target = self.target
        project = self.canvas.mainframe.project

        if self._points_table(project) is not project.ptables.pjt_points3d_table:
            return delta

        sleeve = None
        sleeve_at_stop = False

        for sibling, at_stop in ((target.start_sibling, False), (target.stop_sibling, True)):
            part = getattr(getattr(sibling, 'db_obj', None), 'part', None)

            if part is not None and getattr(part, 'is_solder_sleeve', False) and part.has_pigtail:
                sleeve, sleeve_at_stop = sibling, at_stop
                break

        if sleeve is None:
            return delta

        wire_db = target.db_obj
        route = [wire_db.start_position3d, *(p.point for p in wire_db.waypoints3d), wire_db.stop_position3d]

        if sleeve_at_stop:
            route.reverse()

        points = [np.asarray(p.as_numpy, dtype=np.float64) for p in route]
        row = sleeve.db_obj
        centre = (np.asarray(row.start_position3d.as_numpy, dtype=np.float64) +
                  np.asarray(row.stop_position3d.as_numpy, dtype=np.float64)) / 2.0
        longest = _sleeve_shape.PIGTAIL_LENGTH_MM - float(np.linalg.norm(centre - points[0]))

        step = np.asarray(delta.as_numpy, dtype=np.float64)
        moved = [i for i, p in enumerate(points)
                 if any(float(np.linalg.norm(p - np.asarray(m.as_numpy, dtype=np.float64))) < 1e-6 for m in moving_points)]

        if not moved:
            return delta

        def length(t: float) -> float:
            """
            Length of the pigtail's route after part of the movement.

            :param t: Fraction of the movement applied to the moved points.
            :type t: float

            :returns: The route length.
            :rtype: float
            """

            shifted = [p + step * t if i in moved else p for i, p in enumerate(points)]
            return float(sum(np.linalg.norm(b - a) for a, b in zip(shifted, shifted[1:])))

        if length(1.0) <= max(longest, length(0.0)) + 1e-6:
            return delta

        if length(0.0) >= longest:
            return _point.Point(0.0, 0.0, 0.0)

        low, high = 0.0, 1.0

        for _ in range(24):
            middle = (low + high) / 2.0

            if length(middle) <= longest:
                low = middle
            else:
                high = middle

        return _point.Point(*(float(v) for v in step * low))

    @_check_types.do
    def _arm_drag(self, canvas: "_canvas_window_base.CanvasWindowBase",
                  target: _WireOrCable,  plan: WireDragPlan) -> None:

        """
        Set up this instance's drag state from a plan.

        When the plan's moving point may snap, the snap probe set and the message
        overlay are built too. A move gesture is opened on the project for the drag's
        whole lifetime (WRITE_DESIGN.md section 4.12), so that the position writes made
        on every frame are deferred into one batched flush instead of reaching the
        database one at a time. :meth:`_disarm_drag` closes it.

        This is not a constructor: call it from the concrete class's ``__init__``,
        after the base class has been initialized.

        :param canvas: The canvas the drag happens in.
        :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_window_base.CanvasWindowBase`

        :param target: The wire or cable being dragged.
        :type target: :class:`~harness_designer.objects.wire.Wire` |
                      :class:`~harness_designer.objects.cable.Cable`

        :param plan: What to drag.
        :type plan: :class:`WireDragPlan`
        """

        self.canvas = canvas
        self.target = target

        self.moving = plan.moving
        self.anchor = plan.anchor
        self.last_pos = self.anchor.copy()
        self.snap_point = plan.snap_point

        self._snap_probes = None
        self._overlay = None
        self.snapped_kind = None
        self.snapped_target = None
        self.pick_offset = None

        if self.snap_point is not None:
            wire_part = target.db_obj.part
            if wire_part is not None:
                self._snap_probes = self._SnapProbeSet(
                    canvas.mainframe, wire_part, exclude_wire=target)

                self._overlay = _wire_snap.SnapOverlay(
                    self._get_editor(canvas.mainframe))

        # Open the move gesture for this drag's whole lifetime -- see
        # drag_handlers.editor_pegboard.generic.Generic.__init__ for the
        # same hook and WRITE_DESIGN.md section 4.12. Closed in
        # _disarm_drag below. Last statement on purpose, same precedent.
        # Without this, every position write a wire-body/waypoint drag
        # makes (every frame, via Point.__iadd__) hits the database
        # immediately and individually instead of deferring into the
        # gesture's own batched flush -- confirmed live, 2026-10-12:
        # neither drag_handlers.editor_3d.wire nor .editor_pegboard.wire
        # (both built on this mixin) ever opened a gesture at all.
        canvas.mainframe.project.begin_gesture()

    @_check_types.do
    def _disarm_drag(self) -> None:
        """
        Release what :meth:`_arm_drag` acquired.

        Closes the snap probes, discards the overlay and ends the move gesture. Call it
        from the concrete class's ``delete``, before the base class's ``delete``; it is
        not ``delete`` itself.
        """

        try:
            if self._snap_probes is not None:
                self._snap_probes.close()
                self._snap_probes = None

            if self._overlay is not None:
                self._overlay.deleteLater()
                self._overlay = None
        finally:
            # Close the gesture opened in _arm_drag -- see that method's
            # own comment. In a finally so a raise above never leaves it
            # open, deferring every later write app-wide until something
            # else happens to close it.
            self.canvas.mainframe.project.end_gesture()

    @_debug.logfunc
    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:
        """
        Handle one mouse move of the drag.

        While a snap probe set exists, the real cursor position is hit tested. On a hit
        the dragged end is moved exactly onto the target, ``snapped_kind`` and
        ``snapped_target`` are set for the button-up handling, and any compatibility
        message is shown (it never blocks the snap). Otherwise the points are moved by
        the mouse movement, after :meth:`_move_delta` and :meth:`_apply_budget_clamp`.

        :param delta: Mouse movement on screen since the previous event.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Current mouse position on screen.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        # Lets the 3D axis-locked move keep the dragged point under the pointer.
        self.cursor = mouse_pos

        if self._snap_probes is not None:
            # Hit-test against the real cursor position, not a position
            # reconstructed from the (possibly axis-locked) dragged
            # point's own screen projection -- once axis-locking has
            # engaged, the dragged point's screen position only ever
            # moves along the locked axis, so it drifts further and
            # further from where the mouse actually is.
            picked = _object_picker.find_object(mouse_pos, self.canvas.camera, self.canvas)

            kind, target = _wire_snap.get_snap_info(picked)

            if kind is not None:
                # Purely informational -- never gates the snap/commit,
                # even for a genuine AWG-range mismatch (confirmed
                # 2026-08-06): always allow the connection, just flag a
                # potential issue for the user to resolve afterward.
                wire_part = self.target.db_obj.part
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

                elif self._overlay is not None:
                    self._overlay.hide_message()

                target_point = _wire_snap.snap_point(kind, target)

                moving_point = self.moving[0]
                moving_point += target_point - moving_point

                self.snapped_kind = kind
                self.snapped_target = target

                # A copy -- never the live target Point itself, which the
                # next drag event (or a snap-to-something-else) would
                # otherwise mutate in place via the arithmetic above.
                self.anchor = target_point.copy()
                self.last_pos = self.anchor.copy()
                return

            if self._overlay is not None:
                self._overlay.hide_message()

            self.snapped_kind = None
            self.snapped_target = None

        move_delta = self._move_delta(
            self.anchor, self.last_pos, delta,
            self._get_view_object(self.target).aabb)

        if move_delta is None:
            return

        move_delta = self._apply_budget_clamp(self.moving, move_delta)

        for point in self.moving:
            point += move_delta

        self.anchor += move_delta
        self.last_pos = self.anchor.copy()
