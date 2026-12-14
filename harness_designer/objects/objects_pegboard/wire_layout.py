# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a wire layout, a waypoint on a wire's board route.
"""

from typing import TYPE_CHECKING, Union as _Union

from . import base_pegboard as _base_pegboard
from ..mixins import waypoint_handles as _handles
from . import chain_edges as _chain_edges
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ...shapes import sphere as _sphere
from ... import color as _color
from ... import check_types as _check_types
from ... import config as _config


if TYPE_CHECKING:
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_wire_layout as _pjt_wire_layout
    from .. import wire_layout as _wire_layout
    from .. import wire as _wire_facade
    from ... import ui as _ui


Config = _config.Config.editor_pegboard


class WireLayout(_base_pegboard.BasePegboard):
    """
    Peg board view of a wire layout (grab handle) at a bend of its wire.

    It follows the 3D wire layout (same diameter and color fallback, same
    ``_pick_priority`` and ``can_rotate``) but is built independently of
    ``obj3d``, as the peg board wire is.

    A placed waypoint is data only: it has no VBO, so it is never drawn or picked,
    and it is dragged and deleted through its wire
    (``objects/mixins/waypoint_handles.py``). Only the marker where a cable
    conductor leaves the trunk, and the preview of a waypoint being placed, keep a
    sphere. Without a VBO nothing can be rendered or picked, because
    ``BaseVar.render`` and the box code both need one.
    """

    _parent: "_wire_layout.WireLayout" = None
    db_obj: "_pjt_wire_layout.PJTWireLayout"

    # Sits on the wire's own centerline, inside its OBB by design --
    # mirrors objects_3d.wire_layout.WireLayout._pick_priority.
    _pick_priority = 1

    @_check_types.do
    def __init__(self, parent: "_wire_layout.WireLayout",
                 db_obj: "_pjt_wire_layout.PJTWireLayout"):
        """
        Build the waypoint, or an inert placeholder for another view's layout.

        A layout row belongs to exactly one view, but the facade builds all three view
        wrappers for every row, so a row without ``position_pegboard_id`` is the normal
        case for one placed in the 3D or schematic view and gets no rendering presence.

        Otherwise the diameter and color come from the attached wire (3 mm gray without
        one). The diameter is scaled by the handle scale, except for a cable split
        point, whose marker is the conductor's own size so it meets the lead without a
        step and is only drawn, never picked. The view is registered with the waypoint
        handles.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.wire_layout.WireLayout`

        :param db_obj: Project database row of the layout.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayout`
        """

        # A PJTWireLayout row is exclusive to exactly one view (see the
        # class docstring on PJTWireLayout itself) -- the facade always
        # builds all three view wrappers unconditionally for every row
        # (objects.wire_layout.WireLayout.__init__), regardless of which
        # one it actually belongs to. So this branch is the normal,
        # expected case for a row placed in the 3D or schematic view --
        # no vbo/angle/scale/material at all, mirroring
        # base_pegboard.BasePegboard.__init__'s "no rendering presence"
        # contract exactly (can_drag()/drag()/render()/picking all
        # already no-op gracefully on a None position).
        if db_obj.position_pegboard_id is None:
            super().__init__(parent, db_obj, position=None)
            self.point3d_id = None
            return

        wires = db_obj.attached_wires
        if wires:
            diameter = wires[0].part.od_mm
            color = wires[0].part.color.ui
        else:
            diameter = 3.0
            color = _color.Color(0.5, 0.5, 0.5, 1.0)

        material = _materials.Plastic(color)

        # the handle (and the preview of one being placed) is bigger than the wire: easy to see and to hit. The marker where a
        # cable's conductor leaves the trunk is the conductor's own size, so it meets the lead without a step
        if not db_obj.is_cable_split_point:
            diameter *= _handles.HANDLE_SCALE

        scale = _point.Point(diameter, diameter, diameter)
        angle = _angle.Angle()
        position = db_obj.position_pegboard

        with parent.mainframe.editor_pegboard.context:
            if db_obj.is_cable_split_point or _handles.wants_preview_geometry():
                vbo = _sphere.create_vbo()
            else:
                # a waypoint is not drawn or picked as an object: the route draws its own corner (objects/mixins/waypoint_handles.py)
                vbo = None

            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

        self.point3d_id = db_obj.position_pegboard_id

        # the pseudo marker where a cable conductor's lead meets the cable strip is only drawn (see the 3D view)
        if db_obj.is_cable_split_point:
            self._pick_priority = -1

        _handles.register(self)

    @_check_types.do
    def end_preview(self) -> None:
        """
        Drop the preview sphere once the waypoint is placed.

        The layout keeps no geometry after that; the route draws its own corner.
        """

        self._vbo = None

    @_check_types.do
    def can_rotate(self) -> bool:
        """
        A waypoint cannot be rotated; its angle only satisfies the base class.

        :returns: Always False.
        :rtype: bool
        """

        return False

    @_check_types.do
    def _delete(self) -> None:
        """
        Remove this layout's bend from its wire, then tear the view down.

        ``ObjectBase.delete`` calls every view's ``_delete`` whichever view the row
        belongs to, and each view's waypoints are a separate set.
        """

        self._reconnect_wires()
        super()._delete()

    @_check_types.do
    def _reconnect_wires(self) -> None:
        """
        Remove this layout's waypoint from the peg board route of its wire.

        The route row is removed before the point, because a point that is still
        referenced refuses to be deleted and would stay in the database for good.
        The wire's view, if it has one of this kind, then refreshes its route
        registration.

        Nothing happens when the layout is not a peg board waypoint or is not on the
        wire's route. A seam between two wires is also left alone: merging on the peg
        board is not implemented (``handlers.wire_topology.merge_wires`` only carries
        3D and schematic waypoints), and removing the point would lose data a real
        merge needs.
        """

        point_id = self.db_obj.position_pegboard_id
        if point_id is None:
            return

        pjt_wires = self.db_obj.attached_wires
        if len(pjt_wires) != 1:
            return

        ptables = self.parent.mainframe.project.ptables
        wire_db = pjt_wires[0]

        # Not a waypoint of this wire (e.g. the layout sits on the wire's
        # own start/stop) -- nothing in the route to remove.
        if wire_db.db_id not in ptables.pjt_wire_paths_table.wire_ids_for_point('pegboard', point_id):
            return

        # PJTPointPegboard.delete() refuses outright while
        # is_referenced() is True -- and this wire's own route row still
        # references the point -- so the row has to be removed first, or
        # delete() would silently no-op, leaving this waypoint in the
        # database forever. Removing it also renumbers the rest of the
        # wire's route.
        wire_obj = wire_db.get_object()

        ptables.pjt_wire_paths_table.remove(wire_db.db_id, 'pegboard', point_id)
        ptables.pjt_points_pegboard_table[point_id].delete()

        if wire_obj is not None:
            view = wire_obj.objpegboard
            # a wire row with no view of this kind (the conductor of a cable, a wire whose views are
            # already gone while a cable is being deleted) has no route registration to refresh
            if view is not None:
                view.refresh_waypoints()

    @_check_types.do
    def can_drag(self) -> bool:
        """
        Whether this waypoint may be dragged by itself.

        A wire guard (``BUNDLE_PLACEMENT.md`` section 12) only moves with the bundle end
        beside it. A waypoint at a terminal's or cavity's own wire routing point gets
        its position from the housing, so the housing has to be moved instead
        (2026-09-13). The test is ``is_anchor_point``, the same one the wire's segment
        drag uses, so the two rules cannot drift apart.

        :returns: True when the waypoint can be dragged.
        :rtype: bool
        """

        point_pegboard_id = self.db_obj.position_pegboard_id
        if point_pegboard_id is not None:
            # A wire guard (BUNDLE_PLACEMENT.md section 12) can only ever
            # move when the bundle end it sits next to moves -- never by
            # a direct drag on the guard itself.
            from ...handlers import wire_routing_handler as _wire_routing_handler

            ptables = self.parent.mainframe.project.ptables
            if _wire_routing_handler.is_guard_point(ptables, 'pegboard', point_pegboard_id):
                return False

        if self.point3d_id is None:
            return super().can_drag()

        from ...drag_handlers.editor_pegboard import wire as _wire_pegboard  # NOQA -- avoid a cycle at import time

        project = self.parent.mainframe.project
        if _wire_pegboard.Wire.is_anchor_point(project, self.point3d_id):
            return False

        return super().can_drag()

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the handle is drawn with smooth shading.

        :returns: The row's setting, or the configured default for wires when it has
                  none.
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
        Set the smooth shading flag and save it to the database row if it can be.

        :param value: True for smooth shading, None for the configured default.
        :type value: bool | None
        """

        self._smooth = value

        try:
            self.db_obj.smooth = value
        except AttributeError:
            pass

    @_check_types.do
    def touching_budgets(self) -> list:
        """
        Get the length budgets of the wire segments on both sides of this waypoint.

        A waypoint is always inside its wire's chain, so there are two. The waypoint's
        row gives the wire, and ``chain_edges.touching_edges`` walks the chain.

        :returns: One ``(neighbor_x, neighbor_z, max_length_mm)`` per segment, empty
                  when this is not a peg board waypoint of a wire.
        :rtype: list[tuple[float, float, float]]
        """

        if self.point3d_id is None:
            return []

        project = self.parent.mainframe.project
        waypoint_row = project.ptables.pjt_points_pegboard_table[self.point3d_id]

        if waypoint_row.wire_id is None:
            return []

        wire_db_obj = project.ptables.pjt_wires_table[waypoint_row.wire_id]
        return _chain_edges.touching_edges(wire_db_obj, self.point3d_id)

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame", wire: "_wire_facade.Wire",
        initial_pos: _point.Point | None = None
    ) -> "_wire_layout.WireLayout":
        """
        Start placing a new waypoint on a wire's peg board route.

        The rows are inserted and a preview sphere made, and an add handler that stays
        pinned to *wire* is armed (see ``add_handlers.editor_pegboard.wire_layout``).

        :param mainframe: The application main window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param wire: Wire the waypoint is added to.
        :type wire: :class:`~harness_designer.objects.wire.Wire`

        :param initial_pos: Where the preview starts, such as the point that was right
                            clicked for the menu; None starts at the origin.
        :type initial_pos: :class:`~harness_designer.geometry.point.Point` | None

        :returns: The new layout facade.
        :rtype: :class:`~harness_designer.objects.wire_layout.WireLayout`
        """

        canvas = mainframe.editor_pegboard.editor
        ptables = mainframe.project.ptables

        if initial_pos is None:
            initial_pos = _point.Point(0.0, 0.0, 0.0)

        pos_db = ptables.pjt_points_pegboard_table.insert(0.0, 0.0, 0.0)
        layout_db = ptables.pjt_wire_layouts_table.insert(point_pegboard_id=pos_db.db_id)

        from .. import wire_layout as _wire_layout_facade

        # drawn while it is placed, as a sphere HANDLE_SCALE times the wire's diameter (nothing is attached to it yet to size it by)
        with _handles.preview_geometry():
            facade = _wire_layout_facade.WireLayout(mainframe, layout_db)

        facade.objpegboard.is_visible = False
        size = wire.objpegboard._scale.x * _handles.HANDLE_SCALE  # NOQA
        facade.objpegboard._scale.x = size  # NOQA
        facade.objpegboard._scale.y = size  # NOQA
        facade.objpegboard._scale.z = size  # NOQA

        pos = facade.objpegboard.position
        pos += initial_pos - pos

        from ...add_handlers.editor_pegboard import wire_layout as _add_wire_layout

        handler = _add_wire_layout.WireLayout(canvas, facade, wire)
        facade.objpegboard._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.objpegboard

        return facade

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Forward events to an active add session, else do the generic handling.

        :param last_pos: Mouse position of the previous event, in canvas pixels.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Mouse position of this event, in canvas pixels.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: True when the mouse moved while the button was held.
        :type had_motion: bool

        :param interaction_type: Which button action happened.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the pointer, or None.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` |
                              None

        :returns: True when the event was consumed.
        :rtype: bool
        """

        from ...add_handlers.editor_pegboard import wire_layout as _add_wire_layout  # NOQA -- avoid a cycle at import time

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
