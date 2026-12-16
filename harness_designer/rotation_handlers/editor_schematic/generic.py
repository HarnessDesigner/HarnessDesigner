# © 2025-2026 Kevin G. Schlosser

"""Schematic-editor rotation gizmo -- a single Y-axis
:class:`~..rotation_ring.RotationRing` (protractor only, no torus --
see below), reusing that exact same class (it only ever needed a GL
context and a camera, never anything 3D-view-specific) built around a
selected object. Same visual/interaction design as the 3D editor's own
3-axis gizmo (see :mod:`~..rotation_rings`'s own module docstring) --
just one axis, since the schematic view is permanently locked top-down
and only a rotation about world Y is ever meaningful here. Mirrors
:mod:`~..editor_3d.generic`'s own ``Rings3D`` almost exactly; see that
module for the fuller commentary this one deliberately doesn't repeat.

No torus ring (``has_torus=False``, see :class:`~..rotation_ring.
RotationRing`'s own docstring): the 3D gizmo's always-on torus exists so
the user can pick which of 3 axes to rotate about -- with only one axis
here, there is nothing to pick between, so the protractor is simply
already active the moment this gizmo is built (see :meth:`__init__`'s
own ``self.activate('y')`` call) instead of waiting for a click on a
ring that would otherwise be the only thing ever shown. Confirmed
2026-09-22 (Kevin) as the fix for both the pointless extra click and this
gizmo taking a visible moment to appear.
"""

from typing import TYPE_CHECKING

import numpy as np

from .. import rotation_ring
from ...objects.objects_schematic import base_schematic as _base_schematic
from ...geometry import point as _point
from ...geometry import angle as _angle
from ... import color as _color
from ... import config as _config
from ... import check_types as _check_types
from .. import _axis as _axis
from .. import rotation_mesh as _rotation_mesh
from ...shapes import text as _text
from ...gl import materials as _materials
from ...wire_routing import reroute as _wire_reroute


Config = _config.Config.editor_schematic

# gizmo settings that apply to rings already showing
_SIZE_SETTINGS = ('diameter_scale',)
_COLOR_SETTINGS = ('y_color', 'outer_ring_color')

AXES = ('y',)

LABEL_SIZE_SCALE = 0.045


if TYPE_CHECKING:
    from ... import ui as _ui
    from ... import objects as _objects
    from ...gl import shaders as _shaders
    from ...gl.canvas_base import camera_base as _camera_base
    from ...gl import context as _gl_context
    from .. import rotation_rings as _rotation_rings


class Rings2D(_base_schematic.BaseSchematic):
    """
    The single-Y-axis rotation gizmo of the schematic view.

    Owns one :class:`~.rotation_ring.RotationRing` (protractor only, no torus)
    built around the selected object. The protractor is active from the start,
    because with one axis there is nothing to pick. See the module docstring.
    """

    _rings: dict | None = None

    @_check_types.do
    def __init__(self, parent: "_rotation_rings.RotationRings", selected: "_objects.ObjectBase",
                 mainframe: "_ui.MainFrame"):
        """
        Build the protractor around the selected object and start following it.

        The ring is centered on a copy of the object's position, raised by
        ``Config.rotation_handler.ring_height`` so it draws above the object.

        :param parent: The wrapping gizmo.
        :type parent: :class:`~harness_designer.rotation_handlers.rotation_rings.RotationRings`

        :param selected: The object being rotated; its ``objschematic`` view is used.
        :type selected: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param mainframe: The application main frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        objschematic = selected.objschematic

        # Needed by detach() above and begin_inner_drag/end_inner_drag below
        # (the rotate gesture, WRITE_DESIGN.md section 4.12) -- stored
        # explicitly since BaseSchematic doesn't keep its own mainframe
        # reference. (detach()'s own self.mainframe.project use at line 247
        # had nothing to resolve it before this.)
        self.mainframe = mainframe

        self._axes = AXES
        self._active_axis = None

        self._build_colors()

        self._obj_view = objschematic
        self._selected = selected
        self._radius, self._object_radius = self._compute_radius_values()

        # Resolved once, here, not per angle change -- what's attached
        # doesn't change while this gizmo is up, same discipline
        # drag_handlers.editor_schematic.generic.Generic's own
        # self._attached uses (and the same sort: junction wires first,
        # then shortest-crow-flies-distance first -- see that class's
        # own docstring for why). Used by apply_drag_angle to re-route
        # every attached wire whenever the rotation actually changes.
        self._attached_wires = sorted(
            _wire_reroute.wires_attached_to(selected),
            key=lambda w: (not _wire_reroute.is_shield_group_wire(w), not _wire_reroute.is_junction_wire(w),
                           _wire_reroute.crow_flies_distance(w)))

        obj_angle = objschematic.angle
        obj_scale = objschematic.scale

        obj_angle.bind(self._on_obj_angle)
        self._obj_angle = obj_angle

        obj_scale.bind(self._on_obj_scale)
        self._obj_scale = obj_scale

        # The ring's own drawn geometry is centered on a COPY of
        # objschematic.position, its Y bumped up by
        # Config.rotation_handler.ring_height, so it renders above the
        # housing rectangle/cavity/terminal labels instead of coplanar
        # with (and blending/depth-fighting against) them -- this copy
        # marks only where the ring itself is drawn, it plays no part in
        # the actual rotation being performed on the tracked object.
        # Computed once, here -- see _update_position's own comment for
        # why this never needs to track the object afterward.
        self._ring_center = objschematic.position.copy()
        self._ring_center.y += float(Config.rotation_handler.ring_height)

        scale = _point.Point(1.0, 1.0, 1.0)
        angle = _angle.Angle.from_euler(0, 0, 0)

        with mainframe.editor2d.context:
            self._rings = {
                axis: rotation_ring.RotationRing(
                    axis, self._ring_center, obj_angle, self._radius, self._object_radius,
                    float(Config.rotation_handler.tube_diameter_scale),
                    self._colors[axis], self._outer_color, self._radius * LABEL_SIZE_SCALE,
                    mainframe.editor2d.context,
                    # No camera -- same reasoning as editor_pegboard.
                    # generic's own identical change: this view's camera
                    # is permanently locked top-down, the exact
                    # gimbal-lock orientation ProtractorRingBase's
                    # billboard math degenerates at. camera=None makes
                    # every tick label lie in the ring plane along its
                    # tick instead (see ProtractorRingBase's own "no
                    # camera at all" case) -- confirmed 2026-09-07
                    # (Kevin) as the fix.
                    None, local_tilt=_text.TOP_DOWN_TILT, has_torus=False)
                for axis in self._axes
            }

            # No torus to reuse a material from (has_torus=False, see the
            # module docstring) -- render() never uses this material
            # either way (see Rings3D's own identical comment), so any
            # valid material satisfies BaseSchematic.__init__'s own type
            # check; this axis's own ring color is as good as any.
            material = _materials.Generic(self._colors[self._axes[-1]])
            super().__init__(parent, None, None,
                             angle, objschematic.position, scale, material)

            # Only one axis, nothing to pick between -- skip the torus'
            # click-to-activate step and come up with the protractor
            # already active (see the module docstring). Still inside
            # the context manager above: unlike the 3D/pegboard gizmos'
            # own activate() (called later, from mouse handling, once
            # the canvas's own context is already current), this one
            # builds the protractor's GL objects during __init__ itself.
            self.activate('y')

        self._is_visible = True

        self._compute_obb()
        self._compute_aabb()

        self._bind_config()

    @_check_types.do
    def _build_colors(self) -> None:
        """
        Build the Y ring colour and the outer ring colour from the config.
        """

        ring_config = Config.rotation_handler
        self._colors = {axis: _color.Color(*ring_config.y_color) for axis in self._axes}
        self._outer_color = _color.Color(*ring_config.outer_ring_color)

    @_check_types.do
    def _bind_config(self) -> None:
        """
        Follow the gizmo settings, so edits apply to rings already showing.
        """

        ring_config = Config.rotation_handler

        for setting_name in _SIZE_SETTINGS:
            ring_config.bind(self._on_size_config, setting_name)

        for setting_name in _COLOR_SETTINGS:
            ring_config.bind(self._on_color_config, setting_name)

    @_check_types.do
    def _unbind_config(self) -> None:
        """
        Stop following the gizmo settings.
        """

        ring_config = Config.rotation_handler

        for setting_name in _SIZE_SETTINGS:
            ring_config.unbind(self._on_size_config, setting_name)

        for setting_name in _COLOR_SETTINGS:
            ring_config.unbind(self._on_color_config, setting_name)

    @_check_types.do
    def _on_size_config(self, _: _config.ConfigDB, setting_name: str) -> None:
        """
        Resize the rings after a size setting changed.

        :param _: Config section that changed.
        :type _: :class:`~harness_designer.config.ConfigDB`

        :param setting_name: Setting that changed.
        :type setting_name: str
        """

        self._compute_size()

        self.editor2d.Refresh()

    @_check_types.do
    def _on_color_config(self, _: _config.ConfigDB, setting_name: str) -> None:
        """
        Recolor the rings after a color setting changed.

        :param _: Config section that changed.
        :type _: :class:`~harness_designer.config.ConfigDB`

        :param setting_name: Setting that changed.
        :type setting_name: str
        """

        self._build_colors()

        for axis, ring in self._rings.items():
            ring.set_colors(self._colors[axis], self._outer_color)

        self.editor2d.Refresh()

    @property
    @_check_types.do
    def _context(self) -> "_gl_context.GLContext":
        """
        The schematic editor's GL context.

        :returns: The context.
        :rtype: :class:`~harness_designer.gl.context.GLContext`
        """

        return self.editor2d.context

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Follow a position change of the object.

        Only the gizmo's own position and culling bounds are updated. The ring's
        drawn centre is left alone: the object does not move while its rotation
        gizmo is up, so the offset set at construction stays right.

        :param position: The new position.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        self._o_position = position.copy()
        self.numpy_position[:] = position.as_numpy

        self._compute_obb()
        self._compute_aabb()

    @_check_types.do
    def _compute_aabb(self) -> None:
        """
        Copy the tracked object's AABB, so culling follows the object.
        """

        obj_aabb = self._obj_view.aabb

        for i in range(2):
            for j in range(3):
                self._aabb[i][j] = obj_aabb[i][j]

    @_check_types.do
    def _compute_obb(self) -> None:
        """
        Copy the tracked object's OBB, so culling follows the object.
        """

        self._obb = np.array(self._obj_view.obb, dtype=np.float32, copy=True)

    @_check_types.do
    def detach(self) -> None:
        """
        Unbind from the tracked object and free the rings' GL buffers.

        First it sweeps for any other wire of the project (one not attached to the
        rotated object, so never re-routed by :meth:`apply_drag_angle`) that the new
        footprint left too close. This is rotation's "the interaction is over" point,
        as releasing a drag is for dragging.
        """

        self._unbind_config()

        project = self.mainframe.project
        _wire_reroute.sweep_for_overlaps(project, self._selected, self._attached_wires)

        self._position.unbind(self._update_position)
        self._obj_angle.unbind(self._on_obj_angle)
        self._obj_scale.unbind(self._on_obj_scale)

        try:
            with self.editor2d.context:
                for ring in self._rings.values():
                    ring.delete(self.editor2d.context)
        except Exception:  # NOQA
            pass

    @_check_types.do
    def _compute_radius_values(self) -> tuple[float, float]:
        """
        Derive the gizmo sizes from the object's bounding box diagonal.

        Nothing is stored, so it can be called before the attributes exist. Attached
        parts are not included.

        :returns: ``(radius, object_radius)``, each at least 0.001.
        :rtype: tuple[float, float]
        """

        aabb = self._obj_view.aabb

        ring_config = Config.rotation_handler

        diagonal = float(np.linalg.norm(
            np.asarray(aabb[1], dtype=np.float64) -
            np.asarray(aabb[0], dtype=np.float64)))
        diameter = diagonal * float(ring_config.diameter_scale)

        radius = max(diameter / 2.0, 1e-3)
        object_radius = max(diagonal / 2.0, 1e-3)

        return radius, object_radius

    @_check_types.do
    def _compute_size(self) -> None:
        """
        Recompute the gizmo sizes and pass them on to every ring that exists.
        """

        self._radius, self._object_radius = self._compute_radius_values()

        rings = self._rings
        if rings is not None:
            for ring in rings.values():
                ring.on_object_scale_changed(self._radius, self._object_radius)

    @_check_types.do
    def apply_drag_angle(self, axis: str, value: float) -> None:
        """
        Write a dragged or snapped Euler value and re-route the attached wires.

        The value is first rounded to the nearest multiple of
        ``Config.rotation_handler.snap_angle``, because schematic housings are locked
        to cardinal orientations. Nothing is written or re-routed when the rounded
        value matches the stored one, which is the usual case during a drag.

        :param axis: ``'y'``, the only axis this gizmo has.
        :type axis: str

        :param value: New Euler value in degrees, before rounding.
        :type value: float
        """

        snap_angle = float(Config.rotation_handler.snap_angle)
        value = _rotation_mesh.wrap_angle(round(value / snap_angle) * snap_angle)

        if value == float(_axis.get_axis(self._obj_angle, axis)):
            return

        self._obj_angle.unbind(self._on_obj_angle)
        try:
            _axis.set_axis(self._obj_angle, axis, value)
        finally:
            self._obj_angle.bind(self._on_obj_angle)

        self._on_obj_angle(None)

        self._route_attached_wires()

    @_check_types.do
    def _route_attached_wires(self) -> None:
        """
        Re-route every wire attached to the object being rotated.

        A rotation moves each attached terminal's exit point and direction by a
        different amount, so there is no "does the old path still work" shortcut as
        there is for a drag: every attached wire is fully re-routed. The groups of
        shielded cables are routed first, then the other wires as one batch sharing a
        routing frame, so they settle around each other.
        """

        if not self._attached_wires:
            return

        project = self.mainframe.project

        # the wires of a shielded cable are routed as a group through their shield rings FIRST (user, 2026-11-12), then the rest
        for cable in _wire_reroute.shield_cables(self._attached_wires):
            _wire_reroute.route_shield_group(project, cable)

        plain = [w for w in self._attached_wires if not _wire_reroute.is_shield_group_wire(w)]
        frame = _wire_reroute.build_frame(project, plain)

        unsettled = set(plain)
        for wire in plain:
            unsettled.discard(wire)
            _wire_reroute.reroute_wire(project, wire, skip_wires=unsettled, frame=frame)

    @_check_types.do
    def pick(self, mouse_pos: _point.Point, camera: "_camera_base.CameraBase") -> str | None:
        """
        Return the axis whose torus ring is under the mouse.

        This gizmo has no torus; see
        :meth:`~.rotation_ring.RotationRing.hit_test_torus`.

        :param mouse_pos: Mouse position in screen coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param camera: Camera used for projection.
        :type camera: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase`

        :returns: The axis, or ``None``.
        :rtype: str | None
        """

        for axis in self._axes:
            if self._rings[axis].hit_test_torus(mouse_pos, camera):
                return axis
        return None

    @_check_types.do
    def activate(self, axis: str) -> None:
        """
        Show an axis's protractor.

        :param axis: ``'y'``, the only axis this gizmo has.
        :type axis: str
        """

        for a, ring in self._rings.items():
            if a == axis:
                ring.set_dimmed(False)
                ring.activate()
            else:
                ring.set_dimmed(True)

        self._active_axis = axis

    @_check_types.do
    def deactivate(self) -> None:
        """
        Hide the protractor.
        """

        for ring in self._rings.values():
            ring.deactivate()
            ring.set_dimmed(False)

        self._active_axis = None

    @property
    @_check_types.do
    def active_axis(self) -> str | None:
        """
        The axis whose protractor is showing.

        :returns: ``'y'`` or ``None``.
        :rtype: str | None
        """

        return self._active_axis

    @property
    @_check_types.do
    def is_inner_dragging(self) -> bool:
        """
        Whether a free-rotation drag is in progress on the inner band.

        :returns: ``True`` while dragging.
        :rtype: bool
        """

        if self._active_axis is None:
            return False

        return self._rings[self._active_axis].inner.is_dragging

    @_check_types.do
    def drag_reading(self) -> tuple | None:
        """
        Return what the mouse pointer shows while the inner band is dragged.

        :returns: ``(degrees, direction, rgba)``, where *direction* is
                  ``InnerRing.drag_sign``; ``None`` when nothing is being dragged.
        :rtype: tuple | None
        """

        if not self.is_inner_dragging:
            return None

        axis = self._active_axis

        return (float(_axis.get_axis(self._obj_angle, axis)), self._rings[axis].inner.drag_sign,
                tuple(Config.rotation_handler.y_color))

    @_check_types.do
    def begin_inner_drag(self, mouse_pos: _point.Point, camera: "_camera_base.CameraBase") -> bool:
        """
        Start a free-rotation drag on the inner band.

        A project write gesture is opened before the drag begins.

        :param mouse_pos: Mouse position in screen coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param camera: Camera used for projection.
        :type camera: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase`

        :returns: ``True`` when the mouse was on the band and a drag started.
        :rtype: bool
        """

        if self._active_axis is None:
            return False

        ring = self._rings[self._active_axis]
        if not ring.hit_test_inner(mouse_pos, camera):
            return False

        # Open the rotate gesture (WRITE_DESIGN.md section 4.12) BEFORE
        # begin_drag() -- see editor_3d/generic.py's identical hook for why
        # the ordering matters (is_dragging, not a normal return, is what
        # end_inner_drag's firing depends on).
        self.mainframe.project.begin_gesture()
        ring.inner.begin_drag(mouse_pos, camera)
        return True

    @_check_types.do
    def update_inner_drag(self, mouse_pos: _point.Point) -> None:
        """
        Advance the free-rotation drag, if any.

        :param mouse_pos: Mouse position in screen coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        if self._active_axis is None:
            return

        value = self._rings[self._active_axis].inner.update_drag(mouse_pos)
        if value is not None:
            self.apply_drag_angle(self._active_axis, value)

    @_check_types.do
    def end_inner_drag(self) -> None:
        """
        End the free-rotation drag and close the project write gesture.

        Does nothing when no axis is active. The gesture is closed even when ending
        the drag raises, otherwise every later write would stay deferred.
        """

        if self._active_axis is None:
            return

        try:
            self._rings[self._active_axis].inner.end_drag()
        finally:
            # Close the gesture opened in begin_inner_drag above. Must run
            # even if end_drag() raises, or the gesture would silently
            # stay open and defer every later write app-wide.
            self.mainframe.project.end_gesture()

    @_check_types.do
    def update_outer_hover(self, mouse_pos: _point.Point, camera: "_camera_base.CameraBase") -> None:
        """
        Update the nearest-tick hover highlight of the outer ring.

        :param mouse_pos: Mouse position in screen coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param camera: Camera used for projection.
        :type camera: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase`
        """

        if self._active_axis is None:
            return

        self._rings[self._active_axis].outer.update_hover(mouse_pos, camera)

    @_check_types.do
    def click_outer_snap(self) -> bool:
        """
        Snap to the hovered outer-ring tick.

        :returns: ``True`` when a tick was hovered and the snap happened, which lets
                  the caller tell a gizmo click from a miss.
        :rtype: bool
        """

        if self._active_axis is None:
            return False

        value = self._rings[self._active_axis].outer.click_hovered()
        if value is None:
            return False

        self.apply_drag_angle(self._active_axis, value)
        return True

    @_check_types.do
    def _on_obj_angle(self, _: "_angle.Angle") -> None:
        """
        Follow a rotation of the tracked object.

        Refreshes the rings and recomputes the culling bounds, whose shape changes
        with the angle.

        :param _: The changed angle; not used.
        :type _: :class:`~harness_designer.geometry.angle.Angle`
        """

        for ring in self._rings.values():
            ring.on_object_angle_changed()

        self._compute_obb()
        self._compute_aabb()

    @_check_types.do
    def _on_obj_scale(self, _: "_point.Point") -> None:
        """
        Resize the gizmo when the tracked object's scale changes.

        :param _: The changed scale; not used.
        :type _: :class:`~harness_designer.geometry.point.Point`
        """

        self._compute_size()

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the gizmo.

        Floor reflection and the stripe clip window are turned off for the draw.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        faces_program = shaders.faces

        with faces_program:
            faces_program.normal_mode = 0
            faces_program.has_reflection = 0
            faces_program.stripe_clip_start = 0.0
            faces_program.stripe_clip_stop = 0.0

            for ring in self._rings.values():
                ring.render(shaders)

            faces_program.has_reflection = 0
