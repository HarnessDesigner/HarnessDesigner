# © 2025-2026 Kevin G. Schlosser

"""
Schematic view of a wire layout, the round drag handle on a wire's bend.
"""

from typing import TYPE_CHECKING


from PySide6 import QtWidgets

from . import base_schematic as _base_schematic
from ...geometry import angle as _angle
from ...geometry import point as _point
from ... import config as _config
from ... import color as _color
from ...gl import materials as _materials
from ...shapes import sphere as _sphere
from ...shapes import taper as _taper
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...ui.editor_schematic import editor_schematic as _editor_schematic
    from ...database.project_db import pjt_wire_layout as _pjt_wire_layout
    from .. import wire_layout as _wire_layout
    from ...gl import shaders as _shaders


Config = _config.Config.editor_schematic


class WireLayout(_base_schematic.BaseSchematic):
    """
    Schematic view of a wire layout (drag handle).

    It is the shared ``shapes/sphere.py`` mesh, colored like its attached wire (a
    fixed gray in the case, which should not happen, of no attached wire) and sized
    at the same fixed wire diameter the schematic wire is drawn at, not the wire's
    ``od_mm``, so it is never a different size from the wire it sits on.

    ``_pick_priority`` is 1 because it sits on the wire's own centerline.
    """

    _parent: "_wire_layout.WireLayout" = None
    db_obj: "_pjt_wire_layout.PJTWireLayout"

    # Sits on the wire's own centerline/OBB by design -- see
    # objects.objectsvar.base_var.BaseVar._pick_priority.
    _pick_priority = 1

    @_check_types.do
    def __init__(self, parent: "_wire_layout.WireLayout",
                 db_obj: "_pjt_wire_layout.PJTWireLayout"):
        """
        Build the handle, or an inert placeholder for another view's layout.

        A layout row belongs to exactly one view, but the facade builds all three view
        wrappers for every row, so a row without ``position2d_id`` (placed in 3D or the
        peg board) is the normal case and gets no mesh or transform. A static identity
        angle is used otherwise: there is no angle column, and without an angle the box
        code would leave the handle impossible to pick.

        :param parent: Facade object this view belongs to.
        :type parent: :class:`~harness_designer.objects.wire_layout.WireLayout`

        :param db_obj: Project database row of the layout.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire_layout.PJTWireLayout`
        """

        # A PJTWireLayout row is exclusive to exactly one view (see the
        # class docstring on PJTWireLayout itself) -- the facade always
        # builds all three view wrappers unconditionally for every row
        # (objects.wire_layout.WireLayout.__init__), regardless of which
        # one it actually belongs to. This branch is the normal,
        # expected case for a row placed in the 3D or peg-board view --
        # no vbo/angle/scale/material at all, mirroring
        # objects_pegboard.wire_layout.WireLayout's own identical guard.
        if db_obj.position2d_id is None:
            super().__init__(parent, db_obj, None, None, None, None, None)
            return

        position = db_obj.position2d

        # PJTWireLayout has Position2DMixin but no angle2d mixin -- a
        # sphere is rotationally symmetric so the value never matters
        # visually, but BaseVar._compute_obb/_compute_aabb both bail out
        # entirely when self._angle is None, which would leave this
        # handle permanently unpickable. A static, unbound identity
        # Angle (not DB-backed -- there's no column to bind to) gives
        # that math a real rotation to use -- same fix
        # objects_schematic/splice.py's Splice uses for the same reason.
        angle = _angle.Angle.from_euler(0.0, 0.0, 0.0)

        wires = db_obj.attached_wires
        color = wires[0].part.color.ui if wires else _color.Color(0.5, 0.5, 0.5, 1.0)
        material = _materials.Generic(color)

        # Same fixed value objects_schematic/wire.py's Wire itself uses --
        # deliberately never a different size from the wire it sits on,
        # not the wire's real od_mm.
        diameter = Config.object_sizes.wire.diameter
        scale = _point.Point(diameter, diameter, diameter)

        with parent.mainframe.editor2d.editor.context:
            vbo = _sphere.create_vbo()
            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the handle: hidden on a bend until picked out, thin on a shield wire.

        A wire rounds its corners, so a handle on a bend would poke out past it. It is
        only drawn while it is selected or highlighted, and can be clicked either way.

        On a bend or end of a shield wire, which is thin, a handle of the full wire size
        would show as a dot that appears and disappears as the route changes, so it is
        drawn as thin as the wire.

        :param shaders: The canvas's compiled shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        from . import wire as _wire_view

        if self._position is None or self._scale is None:
            super().render(shaders)
            return

        if self._material is self._unselected_material and _wire_view.is_bend(self._position):
            self._mark_pickable()
            return

        if id(self._position) not in _wire_view.THIN_POINTS:
            super().render(shaders)
            return

        real_scale = self._scale
        thin = real_scale.x * _taper.END_RATIO
        self._scale = _point.Point(thin, thin, thin)

        try:
            super().render(shaders)
        finally:
            self._scale = real_scale

    @_check_types.do
    def _mark_pickable(self) -> None:
        """
        Keep a handle that is not drawn this frame clickable.

        Picking only looks at objects marked visible in the frame, which drawing does.
        """

        if not self.is_visible or self._vbo is None:
            return

        if self._vbo.is_dirty:
            self._compute_aabb()
            self._compute_obb()

        self._aabb_manager.mark_visible(self._aabb_index)
        self._obb_manager.mark_visible(self._obb_index)

    @_check_types.do
    def can_rotate(self) -> bool:
        """
        A wire layout cannot be rotated.

        Its angle exists only for the bounding box math; without this override the base
        class would offer the rotation gizmo.

        :returns: Always False.
        :rtype: bool
        """

        return False

    @_check_types.do
    def _delete(self) -> None:
        """
        Remove this layout's bend from its wire, then tear the view down.

        ``ObjectBase.delete`` calls every view's ``_delete`` whichever view the row
        belongs to.
        """

        self._reconnect_wires()
        super()._delete()

    @_check_types.do
    def _reconnect_wires(self) -> None:
        """
        Remove this layout's waypoint from the schematic route of its wire.

        The route row is removed before the point, because a point that is still
        referenced refuses to be deleted and would stay in the database for good.
        The wire's view, if it has one of this kind, then refreshes its segment
        registration.

        Nothing happens when the layout is not a schematic waypoint, when it is not on
        the wire's route (it sits on the wire's own start or stop), or when it joins two
        wires: merging those is ``handlers.wire_topology.merge_wires``'s job, called by
        whatever removes a splice or service loop.
        """

        point_id = self.db_obj.position2d_id
        if point_id is None:
            return

        pjt_wires = self.db_obj.attached_wires
        if len(pjt_wires) != 1:
            return

        ptables = self.mainframe.project.ptables
        wire_db = pjt_wires[0]

        # Not a waypoint of this wire (e.g. the layout sits on the wire's
        # own start/stop) -- nothing in the route to remove.
        if wire_db.db_id not in ptables.pjt_wire_paths_table.wire_ids_for_point('2d', point_id):
            return

        wire_obj = wire_db.get_object()

        # PJTPoint2D.delete() refuses outright while is_referenced() is
        # True -- and this wire's own route row still references the
        # point -- so the row has to be removed first, or delete() would
        # silently no-op, leaving this waypoint in the database forever.
        # Removing it also renumbers the rest of the wire's route.
        ptables.pjt_wire_paths_table.remove(wire_db.db_id, '2d', point_id)
        ptables.pjt_points2d_table[point_id].delete()

        # The wire's own segment-pool registration (see
        # objects_schematic/wire.py's Wire._register_segments) still lists
        # the deleted point until told the path changed.
        if wire_obj is not None:
            view = wire_obj.objschematic
            # a wire row with no view of this kind (the conductor of a cable, a wire whose views are
            # already gone while a cable is being deleted) has no route registration to refresh
            if view is not None:
                view.refresh_waypoints()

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


class WireLayoutMenu(QtWidgets.QMenu):
    """
    Right click menu of a wire layout in the schematic.

    Its entries do nothing yet, and nothing creates it at present: the schematic
    ``WireLayout`` does not override ``get_context_menu``.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_schematic.EditorSchematicPanel", selected: "WireLayout"):
        """
        Build the menu actions.

        :param canvas: The schematic editor panel.
        :type canvas: :class:`~harness_designer.ui.editor_schematic.editor_schematic.EditorSchematicPanel`

        :param selected: The layout's schematic view.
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
        action = self.addAction('Delete')
        action.triggered.connect(self.on_delete)

    @_check_types.do
    def on_add_splice(self) -> None:
        """
        The "Add Splice" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_trace_circuit(self) -> None:
        """
        The "Trace Circuit" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_select(self) -> None:
        """
        The "Select" entry. Not implemented; does nothing.
        """

        pass

    @_check_types.do
    def on_delete(self) -> None:
        """
        The "Delete" entry. Not implemented; does nothing.
        """

        pass
