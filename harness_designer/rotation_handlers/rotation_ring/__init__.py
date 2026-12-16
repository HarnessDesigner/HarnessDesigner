# © 2025-2026 Kevin G. Schlosser

"""
Assembles one axis's torus, inner and outer rings into a gizmo.

:class:`RotationRing` joins a :class:`~.torus_ring.TorusRing`, an
:class:`~.inner_ring.InnerRing` and an :class:`~.outer_ring.OuterRing`, and
owns the show/hide/pickability state machine between them.

Initial state: only the torus ring is visible and pickable (the "always-on"
activation ring for this axis). Clicking it (see
:meth:`RotationRing.activate`) shows this axis's protractor (inner and outer
rings) and depickables the torus; the sibling axes' torus rings get dimmed
too, via :meth:`RotationRing.set_dimmed`, called by whatever owns all three
instances (the view gizmo's ``activate``), since dimming a sibling is a
cross-axis decision this class cannot make on its own.

HOW THE GIZMO STAYS FAST
------------------------
A protractor ring is a rigid object, so it is built ONCE in its own frame and
only ever carried to the world by a centre and a rotation: the washer is one
VBO, all 360 ticks are ONE VBO (one draw), the 360 pick boxes of the outer
ring are one NumPy array moved with one matmul, and the 36 degree labels are
placed by array math (a camera-facing billboard in 3D, lying along their tick
in the 2D views). Turning a ring costs about 2 ms and drawing one 0.7 ms (it
was 91 ms and 12 ms, with 397 draws per ring and a ``Point`` and ``Angle`` per
tick). The full description (the tick mesh, the label placement, the pick
arrays, what each event costs, the invariants and the measurements) is the
module docstring of :mod:`._protractor_base`; read it before changing anything
that draws, places or picks a tick or a label.
"""

from typing import TYPE_CHECKING, Union as _Union

from .torus_ring import TorusRing
from .inner_ring import InnerRing
from .outer_ring import OuterRing
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...gl import materials as _materials
from .. import rotation_mesh as _rotation_mesh
from ... import color as _color
from ... import check_types as _check_types
from ...gl import shaders as _shaders
from ...gl.canvas_base import camera_base as _camera_base


if TYPE_CHECKING:
    from ...gl import context as _gl_context


# Torus opacity while a sibling axis's protractor is active -- "the
# other 2 rings would becomes more transparent."
_DIMMED_ALPHA = 0.25
_NORMAL_ALPHA = 1.0


class RotationRing:
    """
    One axis's full protractor gizmo (torus, inner and outer rings).

    Radial layout, object outward to screen edge::

        object -> gap -> INNER protractor band -> torus -> OUTER protractor band

    The inner protractor is the "free rotate" ring: it spins with the object (see
    :class:`.inner_ring.InnerRing`), its ID sits just outside the object's own
    corner-to-corner reach, and its OD meets the torus ring, so the torus (the
    always-on, click-to-activate ring) sits on the seam between the two
    protractors. The outer protractor is fixed to world space (see
    :class:`.outer_ring.OuterRing`): its ID sits beyond the torus, its band is the
    same width as the inner one, and its ticks are what you click to snap the
    object's angle to an exact value. Both protractors' ``0`` ticks line up when
    the object's Euler value for this axis is ``0``; the outer ring never moves,
    so that alignment is also where the torus ring, at rest, visually sits.

    The inner and outer rings are only built when the axis is first activated.

    Public attributes:

    * axis: ``'x'``, ``'y'`` or ``'z'``.
    * center: The shared centre point.
    * obj_angle: The tracked object's angle.
    * radius: Torus ring radius.
    * object_radius: The object's corner-to-corner reach.
    * torus: The torus ring, or ``None`` when the gizmo has none.
    * inner: The inner ring, ``None`` until first activated.
    * outer: The outer ring, ``None`` until first activated.
    * is_active: Whether the protractor is showing.
    """

    # How far outside the object's own corner-to-corner reach the inner
    # protractor's ID sits, as a multiple of that reach. Needs enough
    # clearance for more than just avoiding the object visually -- the
    # inner protractor's own tick labels render just inside this ID (see
    # ProtractorRingBase's labels_outward=False), so this gap has to fit
    # real label text, not just a hairline. Only takes effect if
    # Config.rotation_handler.diameter_scale gives the torus enough of
    # its own headroom above this margin -- otherwise _MIN_BAND_WIDTH_SCALE
    # clamps the band down regardless (see _compute_radii).
    _INNER_ID_MARGIN = 1.25

    # Floor for the protractor band width, as a fraction of the torus
    # radius -- guards against a degenerate (zero/negative) band if
    # config ever puts the object's margin-padded reach at or beyond the
    # torus radius (e.g. diameter_scale set too small).
    _MIN_BAND_WIDTH_SCALE = 0.05

    # Kept smaller than ProtractorRingBase._TICK_DIAMETER_FRAC (as a
    # fraction of the same, roughly comparable torus/outer_radius
    # reference) so the washer's own flat faces never fully enclose the
    # tick cylinders -- a tick only reads as a visible raised mark if it
    # pokes out past the washer's own thickness on both sides.
    _PROTRACTOR_DEPTH_SCALE = 0.003

    # Gap between the inner and outer protractor bands when there is no
    # torus to seam them against (``has_torus=False``) -- a small purely
    # cosmetic separation, as a fraction of *radius*, standing in for the
    # torus-tube-sized gap the ``has_torus=True`` layout reserves instead.
    _NO_TORUS_GAP_SCALE = 0.02

    @_check_types.do
    def __init__(self, axis: str, center: _point.Point,
                 obj_angle: _angle.Angle, radius: float, object_radius: float,
                 tube_diameter_scale: float, color: _color.Color,
                 outer_color: _color.Color, label_size: float, context: "_gl_context.GLContext",
                 camera: _Union["_camera_base.CameraBase", None] = None, local_tilt: _angle.Angle | None = None,
                 has_torus: bool = True):
        """
        Build the torus (if any) and work out the protractor sizes.

        :param axis: ``'x'``, ``'y'`` or ``'z'``.
        :type axis: str

        :param center: World-space centre, shared (not copied) with the rest of the
                       gizmo.
        :type center: :class:`~harness_designer.geometry.point.Point`

        :param obj_angle: The tracked object's own angle (shared reference); every
                          sub-ring reads it directly instead of keeping a copy.
        :type obj_angle: :class:`~harness_designer.geometry.angle.Angle`

        :param radius: Torus ring radius, already including the clearance
                       ``Config.rotation_handler.diameter_scale`` adds beyond the
                       object.
        :type radius: float

        :param object_radius: The object's own corner-to-corner reach (half the full
                              diagonal), not clearance-scaled; used only to size the
                              inner protractor's ID.
        :type object_radius: float

        :param tube_diameter_scale: Torus tube thickness as a fraction of *radius*
                                    (``Config.rotation_handler.tube_diameter_scale``).
        :type tube_diameter_scale: float

        :param color: This axis's ring colour.
        :type color: :class:`~harness_designer.color.Color`

        :param outer_color: Neutral colour of the outer, world-fixed ring.
        :type outer_color: :class:`~harness_designer.color.Color`

        :param label_size: Font size of the tick numbers.
        :type label_size: float

        :param context: GL context the buffers belong to.
        :type context: :class:`~harness_designer.gl.context.GLContext`

        :param camera: Camera the labels turn to face, or ``None`` for the 2D views.
        :type camera: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase` | None

        :param local_tilt: Fixed rotation composed in front of every label's rotation,
                           or ``None``.
        :type local_tilt: :class:`~harness_designer.geometry.angle.Angle` | None

        :param has_torus: Whether this axis gets its own always-on torus. ``True`` for
                          the 3D gizmo, where clicking a torus picks the axis;
                          ``False`` for the single-axis schematic and peg board
                          gizmos, which activate the protractor up front.
        :type has_torus: bool
        """

        self.axis = axis
        self.center = center
        self.obj_angle = obj_angle
        self.radius = radius
        self.object_radius = object_radius
        self._tube_diameter_scale = tube_diameter_scale
        self._context = context
        self._camera = camera
        self._label_size = label_size
        self._local_tilt = local_tilt
        self._has_torus = has_torus

        self.is_active = False
        self._dimmed = False

        cr, cg, cb = color.rgb

        # Inner protractor matches this axis's own ring color (it IS this
        # axis, dragged directly); the outer protractor is deliberately a
        # separate, neutral color (see outer_color) so it never reads as
        # "belonging to" any one axis -- it's the world-fixed snap ring.
        self._inner_material = _materials.Glowing(
            _color.Color(cr, cg, cb, 40))

        ocr, ocg, ocb = outer_color.rgb

        self._outer_material = _materials.Glowing(
            _color.Color(ocr, ocg, ocb, 40))

        if has_torus:
            torus_material = _materials.Plastic(color)
            torus_angle = _rotation_mesh.slot_ring_angle(
                axis, obj_angle.as_euler_float)

            self.torus = TorusRing(center, torus_angle, radius,
                                   tube_diameter_scale, torus_material, context)
        else:
            self.torus = None

        # Every protractor position/offset this axis will ever need is
        # derived here, up front, from the same (radius, object_radius)
        # the torus above was just built from -- the tracked object's
        # size cannot change while these rings are being shown (nothing
        # resizes an object mid-rotation), so there is no reason to defer
        # this math to activation time the way building the actual
        # InnerRing/OuterRing GL objects still is (see below).
        (self._inner_id, self._inner_od,
         self._outer_id, self._outer_od) = self._compute_radii(
            radius, object_radius, tube_diameter_scale, has_torus)

        self._protractor_depth = radius * self._PROTRACTOR_DEPTH_SCALE

        # The protractor (inner + outer rings, each owning its own
        # per-axis disc-ring VBO -- see _protractor_base.py) is only
        # ever needed once this axis is actually activated, which for
        # any given right-click-to-rotate happens on at most one axis in
        # one view -- built lazily in _ensure_protractor (called from
        # activate()) instead of unconditionally here, so arming the
        # gizmo across all 3 views doesn't pay for up to 3x2 (3D) + 1x2
        # (schematic) + 1x2 (pegboard) = 10 protractor rings nobody may
        # ever look at. Only the GL objects themselves are deferred --
        # the sizes/offsets above are already known.
        self.inner: InnerRing | None = None
        self.outer: OuterRing | None = None

    @_check_types.do
    def _ensure_protractor(self) -> None:
        """
        Build :attr:`inner` and :attr:`outer` on first use.

        They are built from the sizes computed earlier, so this does nothing after
        the first activation.
        """

        if self.inner is not None:
            return

        self.inner = InnerRing(self.axis, self.center, self._inner_id,
                               self._inner_od, self._protractor_depth,
                               self._inner_material, self._label_size,
                               self.obj_angle, self._context, self._camera,
                               self._local_tilt)

        self.outer = OuterRing(self.axis, self.center, self._outer_id,
                               self._outer_od, self._protractor_depth,
                               self._outer_material, self._label_size,
                               self.obj_angle, self._context, self._camera,
                               self._local_tilt)

    # Gap between the torus ring and the OUTER protractor, as a multiple
    # of the torus *tube's* own diameter (its cross-section -- radius *
    # tube_diameter_scale -- not the major circle it sweeps around the
    # object) -- keeps the outer protractor visibly clear of the torus
    # now that the torus itself stays visible while a protractor is
    # shown (see RotationRing.activate()). The inner protractor's own
    # position is left alone -- only the outer one gets pushed out.
    _OUTER_GAP_SCALE = 1.0

    @classmethod
    @_check_types.do
    def _compute_radii(cls, radius: float, object_radius: float,
                       tube_diameter_scale: float,
                       has_torus: bool = True) -> tuple[float, float, float, float]:
        """
        Work out the two protractors' radii.

        The torus tube has thickness (``tube_diameter_scale * radius`` across), so
        each protractor's near edge is pulled away from the torus centerline so that
        neither intersects it. Without a torus the inner protractor's OD sits at
        *radius* and the outer one starts a small cosmetic gap beyond it
        (:attr:`_NO_TORUS_GAP_SCALE`). The band width is never allowed below
        :attr:`_MIN_BAND_WIDTH_SCALE` times *radius*.

        :param radius: Torus ring radius.
        :type radius: float

        :param object_radius: The object's corner-to-corner reach.
        :type object_radius: float

        :param tube_diameter_scale: Torus tube thickness as a fraction of *radius*.
        :type tube_diameter_scale: float

        :param has_torus: Whether there is a torus between the bands.
        :type has_torus: bool

        :returns: ``(inner_id, inner_od, outer_id, outer_od)``.
        :rtype: tuple[float, float, float, float]
        """

        if has_torus:
            tube_radius = radius * tube_diameter_scale / 2.0
            inner_od = radius - tube_radius
        else:
            tube_radius = 0.0
            inner_od = radius

        inner_id = object_radius * cls._INNER_ID_MARGIN

        band_width = inner_od - inner_id
        min_band_width = radius * cls._MIN_BAND_WIDTH_SCALE
        if band_width < min_band_width:
            band_width = min_band_width
            inner_id = inner_od - band_width

        if has_torus:
            # See _OUTER_GAP_SCALE above -- tube diameter (its
            # cross-section), not the major-circle diameter.
            tube_diameter = radius * tube_diameter_scale
            outer_gap = cls._OUTER_GAP_SCALE * tube_diameter
        else:
            outer_gap = radius * cls._NO_TORUS_GAP_SCALE

        outer_id = radius + tube_radius + outer_gap
        outer_od = outer_id + band_width

        return inner_id, inner_od, outer_id, outer_od

    @_check_types.do
    def on_object_angle_changed(self) -> None:
        """
        Refresh every sub-ring's orientation after the object rotated.

        It runs for all three axes whichever is active, since the nested Euler order
        means a change to one axis can move another's plane.
        """

        if self.torus is not None:
            self.torus.angle = _rotation_mesh.slot_ring_angle(
                self.axis, self.obj_angle.as_euler_float)

        if self.inner is not None:
            self.inner.on_object_angle_changed()
            self.outer.on_object_angle_changed()

    @_check_types.do
    def set_colors(self, color: _color.Color, outer_color: _color.Color) -> None:
        """
        Recolor the torus and both protractors.

        The protractor rings draw with the materials kept here, so ones already
        built change too.

        :param color: This axis's ring color.
        :type color: :class:`~harness_designer.color.Color`

        :param outer_color: Color of the outer protractor.
        :type outer_color: :class:`~harness_designer.color.Color`
        """

        cr, cg, cb = color.rgb
        self._inner_material.set_color(_color.Color(cr, cg, cb, 40))

        ocr, ocg, ocb = outer_color.rgb
        self._outer_material.set_color(_color.Color(ocr, ocg, ocb, 40))

        if self.torus is not None:
            self.torus.material.set_color(color)

            if self._dimmed:
                self.torus.material.diffuse[3] = _DIMMED_ALPHA

    @_check_types.do
    def set_tube_diameter_scale(self, tube_diameter_scale: float) -> None:
        """
        Rebuild the torus with a new tube thickness.

        The protractors are spaced around the tube, so follow this with
        :meth:`on_object_scale_changed`. Only for rings that have a torus.

        :param tube_diameter_scale: Tube diameter as a multiple of the ring radius.
        :type tube_diameter_scale: float
        """

        self._tube_diameter_scale = tube_diameter_scale
        self.torus.rebuild(tube_diameter_scale, self._context)

    @_check_types.do
    def on_object_scale_changed(self, radius: float,
                                object_radius: float) -> None:

        """
        Resize the gizmo for new radii.

        The caller works the radii out; this re-derives everything that depends on
        them. Protractor rings that exist are rebuilt.

        :param radius: New torus ring radius.
        :type radius: float

        :param object_radius: New object reach.
        :type object_radius: float
        """

        self.radius = radius
        self.object_radius = object_radius

        if self.torus is not None:
            self.torus.radius = radius

        (self._inner_id, self._inner_od,
         self._outer_id, self._outer_od) = self._compute_radii(
            radius, object_radius, self._tube_diameter_scale, self._has_torus)

        self._protractor_depth = radius * self._PROTRACTOR_DEPTH_SCALE

        if self.inner is None:
            # Not yet activated -- _ensure_protractor will build from the
            # freshly-cached values above whenever this axis's protractor
            # eventually gets built, so there's nothing further to do here.
            return

        self.inner.set_radii(self._inner_id, self._inner_od,
                             self._protractor_depth, self._context)

        self.outer.set_radii(self._outer_id, self._outer_od,
                             self._protractor_depth, self._context)

        if self.is_active:
            self.inner.reposition_all(self.inner._disc_rotation())  # NOQA
            self.outer.reposition_all(self.outer._disc_rotation())  # NOQA

    @_check_types.do
    def set_dimmed(self, flag: bool) -> None:
        """
        Dim or undim this axis's torus ring.

        Used on the axes that are not the one just activated. A dimmed torus stays
        pickable (clicking it is how the gizmo switches straight to that axis); only
        the active axis's torus is not. Does nothing to the display when there is no
        torus.

        :param flag: ``True`` to dim.
        :type flag: bool
        """

        self._dimmed = flag

        if self.torus is None:
            return

        if flag:
            self.torus.material.diffuse[3] = _DIMMED_ALPHA
        else:
            self.torus.material.diffuse[3] = _NORMAL_ALPHA

        self.torus.is_pickable = not self.is_active

    @_check_types.do
    def activate(self) -> None:
        """
        Show this axis's protractor.

        The torus stays visible (it is the seam between the two bands) but stops
        being pickable.
        """

        self._ensure_protractor()

        self.is_active = True
        if self.torus is not None:
            self.torus.is_pickable = False
        self.inner.is_visible = True
        self.outer.is_visible = True
        self.inner.reposition_all(self.inner._disc_rotation())  # NOQA
        self.outer.reposition_all(self.outer._disc_rotation())  # NOQA

    @_check_types.do
    def deactivate(self) -> None:
        """
        Hide the protractor and restore normal torus visibility and picking.

        Any drag on the inner ring is ended and the outer ring's hover cleared.
        """

        self.is_active = False
        if self.torus is not None:
            self.torus.is_visible = True
            self.torus.is_pickable = not self._dimmed

        if self.inner is None:
            return

        self.inner.is_visible = False
        self.outer.is_visible = False
        self.inner.end_drag()
        self.outer.clear_hover()

    @_check_types.do
    def hit_test_torus(self, mouse_pos: _point.Point,
                       camera: _camera_base.CameraBase) -> bool:
        """
        Test whether the mouse is on the torus ring.

        :param mouse_pos: Mouse position in screen coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param camera: Camera used for projection.
        :type camera: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase`

        :returns: ``True`` on a hit; ``False`` when there is no torus.
        :rtype: bool
        """

        if self.torus is None:
            return False

        return self.torus.hit_test(mouse_pos, camera)

    @_check_types.do
    def hit_test_inner(self, mouse_pos: _point.Point,
                       camera: _camera_base.CameraBase) -> bool:
        """
        Test whether the mouse is on the inner protractor band.

        :param mouse_pos: Mouse position in screen coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param camera: Camera used for projection.
        :type camera: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase`

        :returns: ``True`` on a hit; ``False`` when the protractor is not showing.
        :rtype: bool
        """

        return self.is_active and self.inner.hit_test(mouse_pos, camera)

    @_check_types.do
    def render(self, shaders: _shaders.ShaderProgram) -> None:
        """
        Draw the torus and, while active, the two protractor rings.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        if self.torus is not None:
            self.torus.render(shaders)

        if self.is_active:
            self.inner.render(shaders)
            self.outer.render(shaders)

    @_check_types.do
    def delete(self, context: "_gl_context.GLContext") -> None:
        """
        Free the GL buffers of every sub-ring that was built.

        :param context: GL context the buffers belong to.
        :type context: :class:`~harness_designer.gl.context.GLContext`
        """

        if self.torus is not None:
            self.torus.delete(context)

        if self.inner is not None:
            self.inner.delete(context)
            self.outer.delete(context)
