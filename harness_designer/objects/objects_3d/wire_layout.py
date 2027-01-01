# © 2025-2026 Kevin G. Schlosser

"""
3D editor view of a wire layout (a waypoint on a wire's route).

A layout's view object is data only: it has no VBO, so it is never drawn or
picked, and the wire draws its own rounded corner. The wire picks and drags
its waypoints itself (see
:mod:`harness_designer.objects.mixins.waypoint_handles`). Only the marker
where a split cable's conductor leaves the trunk, the markers at the two ends
of a wire service loop, a wire placement snap probe and the preview of a
waypoint being placed keep a sphere.

Also holds :class:`WireLayoutMenu`, the layout's context menu.
"""

from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtCore, QtWidgets

from ...geometry import point as _point
from ...geometry import angle as _angle
from . import base_3d as _base_3d
from . import menu_ops as _menu_ops
from ..mixins import waypoint_handles as _handles
from ...shapes import sphere as _sphere
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ... import config as _config
from ... import color as _color
from ... import check_types as _check_types
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ...ui.editor_3d import editor_3d as _editor_3d
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_wire_layout as _pjt_wire_layout
    from .. import wire_layout as _wire_layout
    from .. import wire as _wire_facade
    from ... import ui as _ui


Config = _config.Config.editor_3d

# A snap probe's own wire part diameter is often too thin to feel like it's
# snapping at all (a 1-2mm wire gives a 1-2mm catch sphere) -- floor it to
# this, matching the generous, fixed catch radius the transition-branch/
# bundle snap already uses (handlers.transition_handler/bundle_layout_handler's
# own _SNAP_THRESHOLD). Never applied to a real (non-probe) wire-bend marker,
# which must stay sized to the actual wire for a correct visual.
_SNAP_PROBE_MIN_DIAMETER = 10.0


@capturable()
class WireLayout(_base_3d.Base3D):
    """
    3D view object of a waypoint on a wire's route.

    Holds the waypoint's position and the project row the routing logic reads.
    It keeps a sphere only in the cases listed in the module docstring; in every
    other case it has no VBO.

    A project row belongs to exactly one view. For a row that has no 3D point
    (a peg board or schematic layout) the object is built with no VBO, angle,
    position, scale or material.
    """

    __dump_schema__ = (
        Attr('_bundle_layout_point_id', severity=2),
    )

    parent: "_wire_layout.WireLayout" = None
    db_obj: "_pjt_wire_layout.PJTWireLayout" = None

    # Sits on the wire's centerline, inside its OBB by design -- see
    # Base3D._pick_priority.
    _pick_priority = 1

    @_check_types.do
    def __init__(self, parent: "_wire_layout.WireLayout",
                 db_obj: "_pjt_wire_layout.PJTWireLayout"):
        """
        Build the 3D view of a wire layout row and register it by point.

        The diameter and color come from the first wire attached to the row (3 mm and
        grey when there is none). A snap probe is never thinner than
        ``_SNAP_PROBE_MIN_DIAMETER``. A cable split point and an end of a service
        loop are the wire's own size, are drawn and are never picked. Any other
        marker is scaled up to the waypoint handle size.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.wire_layout.WireLayout`

        :param db_obj: Project database row of the layout.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayout`
        """

        with parent.mainframe.editor3d.context:
            self._bundle_layout_point_id = None

            # A PJTWireLayout row is exclusive to exactly one view (see
            # the class docstring on PJTWireLayout itself) -- the facade
            # always builds all three view wrappers unconditionally for
            # every row (objects.wire_layout.WireLayout.__init__),
            # regardless of which one it actually belongs to. This
            # branch is the normal, expected case for a row placed in
            # the peg-board or schematic view -- no vbo/angle/scale/
            # material at all, mirroring objects_pegboard.wire_layout.
            # WireLayout's own identical guard.
            if db_obj.position3d_id is None:
                super().__init__(parent, db_obj, None, None, None, None, None)
                return

            wires = db_obj.attached_wires
            if wires:
                diameter = wires[0].part.od_mm
                color = wires[0].part.color.ui
            else:
                diameter = 3.0
                color = _color.Color(0.5, 0.5, 0.5, 1.0)

            try:
                is_snap_probe = db_obj.is_snap_probe  # NOQA
            except AttributeError:
                is_snap_probe = False

            # A joint marker is only drawn: where a cable's conductor leaves the trunk, and where a wire meets a service loop at
            # either end of it. The loop's row is written before its two layouts, so this holds while one is being placed too.
            loops = parent.mainframe.project.ptables.pjt_wire_service_loops_table
            point_id = db_obj.position3d_id
            is_joint = db_obj.is_cable_split_point or bool(
                loops.select('id', OR=True, start_point3d_id=point_id, stop_point3d_id=point_id))

            if is_snap_probe:
                diameter = max(diameter, _SNAP_PROBE_MIN_DIAMETER)
            elif not is_joint:
                # the handle (and the preview of one being placed) is bigger than the wire: easy to see and to hit. A joint
                # marker is the wire's own size, so it meets the wire without a step
                diameter *= _handles.HANDLE_SCALE

            material = _materials.Plastic(color)

            scale = _point.Point(diameter, diameter, diameter)
            if is_snap_probe or is_joint or _handles.wants_preview_geometry():
                vbo = _sphere.create_vbo()
            else:
                # a waypoint is not drawn or picked as an object: the route draws its own corner (objects/mixins/waypoint_handles.py)
                vbo = None
            angle = _angle.Angle()
            position = db_obj.position3d
            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

            # a joint marker is only drawn: nothing to pick, drag or menu
            if is_joint:
                self._pick_priority = -1

            _handles.register(self)

    @_check_types.do
    def end_preview(self) -> None:
        """
        Drop the preview sphere once the waypoint has been placed.

        The layout keeps no geometry after that; the route draws its own corner.
        """

        self._vbo = None

    @_check_types.do
    def can_rotate(self) -> bool:
        """
        Refuse the rotation gizmo.

        A waypoint has no orientation of its own: its ``_angle`` is a fresh, never
        synced dummy that only satisfies the base class constructor. The base class
        test (``self._angle is not None``) would otherwise arm the gizmo.

        :returns: Always False.
        :rtype: bool
        """

        return False

    @_check_types.do
    def can_drag(self) -> bool:
        """
        Tell whether this waypoint may be dragged.

        False for a terminal's own back point and, when the terminal is seated, its
        cavity's own back point (see ``objects.terminal.Terminal.add_wire``). That is
        the mandatory straight run out of a terminal, which must always match the
        terminal's or cavity's real geometry.

        The first wire on a terminal has this layout's point literally be the
        terminal's or cavity's ``wire_position3d`` row (not a copy). Dragging it
        would move the shared anchor out from under every other wire on that terminal
        and the terminal's own stub, permanently, since nothing ever moves it back. A
        later wire on the same terminal gets a clone (``parent_point_id`` pointing at
        that row) that is only kept in step by a housing move, so a direct drag would
        just as permanently pull it away from the terminal.

        False as well for a wire guard point, which only moves when the bundle end
        next to it moves. An ordinary bend placed by the user is unaffected.

        :returns: True if the waypoint may be dragged.
        :rtype: bool
        """

        if not super().can_drag():
            return False

        point_id = self.db_obj.position3d_id
        if point_id is None:
            return True

        from ...objects import terminal as _terminal
        from ...handlers import wire_routing_handler as _wire_routing_handler

        ptables = self.parent.mainframe.project.ptables

        # A wire guard (BUNDLE_PLACEMENT.md section 12) can only ever
        # move when the bundle end it sits next to moves -- never by a
        # direct drag on the guard itself.
        if _wire_routing_handler.is_guard_point(ptables, '3d', point_id):
            return False

        point_row = ptables.pjt_points3d_table[point_id]

        # The shared point IS this row's own id (the first wire on a
        # terminal); a later wire's own clone instead points at it via
        # parent_point_id -- either way, this is the row a terminal/cavity
        # would recognize as its own.
        identity = point_row.parent_point_id
        if identity is None:
            identity = point_row.db_id

        for wire in self.db_obj.attached_wires:
            wire_obj = wire.get_object()
            if wire_obj is None:
                continue

            for sibling in (wire_obj.start_sibling, wire_obj.stop_sibling):
                if not isinstance(sibling, _terminal.Terminal):
                    continue

                if identity == sibling.db_obj.wire_position3d_id:
                    return False

                cavity = sibling.db_obj.cavity
                if cavity is not None and identity == cavity.wire_position3d_id:
                    return False

        return True

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the marker is drawn smooth shaded.

        Falls back to the 3D editor's ``smooth_wires`` setting when the row has no
        value of its own.

        :returns: True for smooth shading.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_wires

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

    @property
    @_check_types.do
    def wire_position(self) -> _point.Point:
        """
        Position of the waypoint.

        :returns: The same Point as :attr:`position`.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self.position

    @_check_types.do
    def _sync_from_bundle_layout_point(self, point: _point.Point) -> None:
        """
        Move this layout onto a bundle layout point after that point has moved.

        The two share coordinates but not the Point instance. Does nothing once this
        object has been deleted.

        :param point: The bundle layout Point to follow.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        if self._is_deleted:
            return

        # Update our center to match the bundle layout point
        delta = point - self._position
        self._position += delta

    @_check_types.do
    def bind_to_bundle_layout_point(self, bundle_layout_point: _point.Point) -> None:
        """
        Follow a bundle layout point, so the wire follows bundle movement.

        Any earlier binding is removed first, and the position is synced at once.
        Only the point's database id is stored, so no strong reference is kept.

        :param bundle_layout_point: Point of the bundle layout to follow.
        :type bundle_layout_point: :class:`~harness_designer.geometry.point.Point`
        """

        if self._bundle_layout_point_id is not None:
            # Already bound, unbind first
            self.unbind_from_bundle_layout_point()

        # Store the db_id for tracking (not a strong reference)
        self._bundle_layout_point_id = bundle_layout_point.db_id

        # Bind our sync callback to the bundle layout point
        bundle_layout_point.bind(self._sync_from_bundle_layout_point)

        # Initial sync
        self._sync_from_bundle_layout_point(bundle_layout_point)

    @_check_types.do
    def unbind_from_bundle_layout_point(self) -> None:
        """
        Stop following the bound bundle layout point, if there is one.

        Used when a wire is unbundled. The point is looked up again by its database
        id; an error from that (the point may be gone) is ignored.
        """

        if self._bundle_layout_point_id is None:
            return

        # Use db_id-based lookup to get the point without holding strong reference
        # The PointMeta cache will return the same instance if it still exists
        try:
            bundle_layout_point = _point.Point(0.0, 0.0, 0.0,
                                               db_id=self._bundle_layout_point_id)

            bundle_layout_point.unbind(self._sync_from_bundle_layout_point)

        except:  # NOQA
            # Point may have been garbage collected
            pass

        self._bundle_layout_point_id = None

    @_check_types.do
    def _delete(self) -> None:
        """
        Remove the bundle binding and take the bend out of the wire, then delete.
        """

        self.unbind_from_bundle_layout_point()
        self._reconnect_wires()
        super()._delete()

    @_check_types.do
    def _reconnect_wires(self) -> None:
        """
        Remove this layout's own bend from the wire or wires it sits on.

        What happens depends on how many distinct wire rows attach here (see
        ``PJTWireLayout.attached_wires``):

        * one: the common case, an ordinary waypoint on a single wire. The waypoint
               and its point row are deleted (later waypoints are renumbered), which
               leaves a straight line between the neighbours.
        * two: a real seam between separate rows (the cut point of a splice or
               service loop, or a wire to wire join). The two are merged back with
               ``handlers.wire_topology.merge_wires``, the reverse of
               ``split_wire_at_point``.
        * none: the layout sits at an actual endpoint and was never anyone's
                waypoint, so there is nothing to reconnect.

        A layout placed in another view (``position3d_id`` is None, for example a
        bend routed in the schematic only) has nothing in 3D to reconnect and the
        method does nothing.
        """

        point_id = self.db_obj.position3d_id
        if point_id is None:
            return

        pjt_wires = self.db_obj.attached_wires

        if len(pjt_wires) == 2:
            objs = [pjt_wire.get_object() for pjt_wire in pjt_wires]
            if None in objs:
                return

            wire_a, wire_b = objs
            if wire_a.db_obj.stop_position3d_id == point_id:
                upstream, downstream = wire_a, wire_b
            else:
                upstream, downstream = wire_b, wire_a

            from ...handlers import wire_topology as _wire_topology

            _wire_topology.merge_wires(self.mainframe.project, upstream, downstream)
            return

        if len(pjt_wires) != 1:
            return

        ptables = self.mainframe.project.ptables
        wire_db = pjt_wires[0]

        # Not a waypoint of this wire (e.g. the layout sits on the wire's
        # own start/stop) -- nothing in the route to remove.
        if wire_db.db_id not in ptables.pjt_wire_paths_table.wire_ids_for_point('3d', point_id):
            return

        wire_obj = wire_db.get_object()

        # PJTPoint3D.delete() refuses outright while is_referenced() is
        # True -- and this wire's own route row still references the
        # point -- so the row has to be removed first, or delete() would
        # silently no-op, leaving this waypoint in the database forever
        # (confirmed 2026-09-16 via the schematic-side equivalent).
        # Removing it also renumbers the rest of the wire's route.
        ptables.pjt_wire_paths_table.remove(wire_db.db_id, '3d', point_id)
        ptables.pjt_points3d_table[point_id].delete()

        if wire_obj is not None:
            view = wire_obj.obj3d
            # a wire row with no view of this kind (the conductor of a cable, a wire whose views are
            # already gone while a cable is being deleted) has no route registration to refresh
            if view is not None:
                view.refresh_waypoints()

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame", wire: "_wire_facade.Wire",
        initial_pos: _point.Point | None = None
    ) -> "_wire_layout.WireLayout":
        """
        Start the interactive placement of a new waypoint on a wire.

        A point and a layout row are inserted, shown as a preview sphere
        ``HANDLE_SCALE`` times the wire's diameter, and an add handler that keeps the
        preview on *wire* is made active on the 3D canvas (see
        :mod:`harness_designer.add_handlers.editor_3d.wire_layout`).

        :param mainframe: Application main window.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param wire: Wire the waypoint is added to.
        :type wire: :class:`~harness_designer.objects.wire.Wire`

        :param initial_pos: Starting position of the preview, normally the point that
                            was right clicked to open "Add Layout". The origin when
                            None.
        :type initial_pos: :class:`~harness_designer.geometry.point.Point` | None

        :returns: Wrapper object of the new layout.
        :rtype: :class:`~harness_designer.objects.wire_layout.WireLayout`
        """

        canvas = mainframe.editor3d.editor
        ptables = mainframe.project.ptables

        if initial_pos is None:
            initial_pos = _point.Point(0.0, 0.0, 0.0)

        pos_db = ptables.pjt_points3d_table.insert(
            float(initial_pos.x), float(initial_pos.y), float(initial_pos.z))

        layout_db = ptables.pjt_wire_layouts_table.insert(pos_db.db_id)

        from .. import wire_layout as _wire_layout_facade

        # drawn while it is placed, as a sphere HANDLE_SCALE times the wire's diameter (nothing is attached to it yet to size it by)
        with _handles.preview_geometry():
            facade = _wire_layout_facade.WireLayout(mainframe, layout_db)

        facade.obj3d.is_visible = False
        size = wire.obj3d._scale.x * _handles.HANDLE_SCALE  # NOQA
        facade.obj3d._scale.x = size  # NOQA
        facade.obj3d._scale.y = size  # NOQA
        facade.obj3d._scale.z = size  # NOQA

        from ...add_handlers.editor_3d import wire_layout as _add_wire_layout

        handler = _add_wire_layout.WireLayout(canvas, facade, wire)
        facade.obj3d._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.obj3d

        return facade

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Pass mouse input to an active add session, else to the base class.

        A finished add handler is released. The handler is held in a local because a
        CANCEL can delete this object's facade, which clears ``_active_handler``
        before the call returns.

        :param last_pos: Previous mouse position.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Current mouse position.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse moved since the button went down.
        :type had_motion: bool

        :param interaction_type: Kind of mouse event.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse, or None.
        :type clicked_object: :class:`~harness_designer.objects.ObjectBase` | None

        :returns: True if the event was consumed.
        :rtype: bool
        """

        from ...add_handlers.editor_3d import wire_layout as _add_wire_layout  # NOQA -- avoid a cycle at import time

        if isinstance(self._active_handler, _add_wire_layout.WireLayout):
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
    def get_context_menu(self) -> "WireLayoutMenu":
        """
        Build the right click menu for this layout.

        :returns: New menu for this layout.
        :rtype: :class:`WireLayoutMenu`
        """

        return WireLayoutMenu(self.mainframe.editor3d.editor, self)


class WireLayoutMenu(QtWidgets.QMenu):
    """
    Context menu of a wire layout in the 3D editor.

    Offers Add Splice, Trace Circuit, Select and Delete Layout.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_3d.Editor3DPanel", selected: "WireLayout"):
        """
        Build the menu actions.

        :param canvas: 3D editor canvas the menu is shown on.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param selected: Layout view the menu acts on.
        :type selected: :class:`WireLayout`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        action = self.addAction('Add Splice')
        action.triggered.connect(self.on_add_splice)

        self.addSeparator()
        action = self.addAction('Trace Circuit')
        action.triggered.connect(self.on_trace_circuit)

        action = self.addAction('Select')
        action.triggered.connect(self.on_select)

        self.addSeparator()
        action = self.addAction('Delete Layout')
        action.triggered.connect(self.on_delete)

    @_check_types.do
    def on_add_splice(self) -> None:
        """
        Start the interactive splice placement on the next event loop tick.
        """

        from . import splice as _splice_3d

        mainframe = self.selected.mainframe

        @_check_types.do
        def _do() -> None:
            """
            Start the splice placement.
            """

            _splice_3d.Splice.start_add(mainframe)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_trace_circuit(self) -> None:
        """
        Highlight every object on the circuit of the first attached wire.

        Does nothing when no wire is attached.
        """

        wires = self.selected.db_obj.attached_wires

        if wires:
            _menu_ops.trace_circuit(self.selected, wires[0])

    @_check_types.do
    def on_select(self) -> None:
        """
        Make this wire layout the active selection.
        """

        _menu_ops.select_object(self.selected)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this wire layout from the project.
        """

        _menu_ops.delete_object(self.selected)
