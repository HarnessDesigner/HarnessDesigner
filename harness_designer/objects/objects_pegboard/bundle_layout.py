# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a bundle layout (a waypoint on a bundle's route).

The view is data only and is not drawn or picked: the bundle draws its own
corner and drags its waypoints itself (see
:mod:`harness_designer.objects.mixins.waypoint_handles`). Only the preview of
a waypoint being placed keeps a sphere.
"""

from typing import TYPE_CHECKING, Union as _Union

from . import base_pegboard as _base_pegboard
from ..mixins import waypoint_handles as _handles
from . import chain_edges as _chain_edges
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...gl.canvas_base import interaction as _interaction
from ... import check_types as _check_types
from ...shapes import sphere as _sphere
from ...gl import materials as _materials
from ... import color as _color
from ... import config as _config


if TYPE_CHECKING:
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_bundle_layout as _pjt_bundle_layout
    from .. import bundle_layout as _bundle_layout
    from .. import bundle as _bundle_facade
    from ... import ui as _ui


Config = _config.Config.editor_pegboard


class BundleLayout(_base_pegboard.BasePegboard):
    """
    Peg board view of a waypoint on a bundle's route.

    A layout row belongs to exactly one view. For a row without a peg board point
    (one placed in 3D) the object is built with no position or geometry, and
    :attr:`point3d_id` is None. A placed one is drawn only where it joins a bundle
    cover to a transition branch (see :meth:`show_branch_joint`).
    """

    _parent: "_bundle_layout.BundleLayout" = None
    db_obj: "_pjt_bundle_layout.PJTBundleLayout"

    @_check_types.do
    def __init__(self, parent: "_bundle_layout.BundleLayout",
                 db_obj: "_pjt_bundle_layout.PJTBundleLayout"):
        """
        Build the view of a bundle layout row and register it by point.

        The preview sphere's diameter and color come from the last bundle attached to
        the row, or from the row itself (in neutral grey) when there is none, scaled
        up to the waypoint handle size.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.bundle_layout.BundleLayout`

        :param db_obj: Project database row of the layout.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_bundle_layout.PJTBundleLayout`
        """

        # A PJTBundleLayout row is exclusive to exactly one view (see
        # PJTWireLayout's own docstring -- PJTBundleLayout mirrors the
        # same exclusivity rule) -- the facade always builds all view
        # wrappers unconditionally for every row (objects.bundle_layout.
        # BundleLayout.__init__), regardless of which one it actually
        # belongs to. So this branch is the normal, expected case for a
        # row placed in the 3D view instead -- no vbo/angle/scale/
        # material at all, mirroring base_pegboard.BasePegboard.
        # __init__'s "no rendering presence" contract exactly
        # (can_drag()/drag()/render()/picking all already no-op
        # gracefully on a None position).
        if db_obj.position_pegboard_id is None:
            super().__init__(parent, db_obj, position=None)
            self.point3d_id = None
            return

        position = db_obj.position_pegboard
        angle = _angle.Angle.from_euler(0.0, 0.0, 0.0)

        # Mirrors objects_3d.bundle_layout.BundleLayout.__init__'s own
        # construction exactly: diameter/color come from whatever real
        # bundle this waypoint sits on (its outermost concentric layer's
        # diameter, its part's own color) when it's attached to one,
        # falling back to the row's own bare diameter + a neutral gray
        # when it isn't (unattached waypoint).
        bundles = db_obj.attached_bundles

        if bundles:
            bundle = bundles[-1]
            bundle_obj = bundle.get_object()
            if bundle_obj is not None:
                # See objects_3d.bundle_layout.BundleLayout.__init__'s own
                # comment -- the bundle's own live view object already
                # caches its real current diameter, and reading it
                # directly here is crash-safe against a skeleton bundle
                # with no concentric row at all (the normal case now).
                diameter = bundle_obj.obj3d._diameter  # NOQA
            else:
                concentric = bundle.concentric
                layers = concentric.layers if concentric is not None else []
                diameter = layers[-1].diameter if layers else bundle.part.min_dia
            color = bundle.part.color.ui
        else:
            diameter = db_obj.diameter
            color = _color.Color(0.5, 0.5, 0.5, 1.0)

        size = diameter * _handles.HANDLE_SCALE
        scale = _point.Point(size, size, size)
        material = _materials.Rubber(color)

        with parent.mainframe.editor_pegboard.context:
            if _handles.wants_preview_geometry():
                vbo = _sphere.create_vbo()
            else:
                # a waypoint is not drawn or picked as an object: the route draws its own corner (objects/mixins/waypoint_handles.py)
                vbo = None

            super().__init__(parent, db_obj, vbo, angle,
                             position, scale, material)

        self.point3d_id = db_obj.position_pegboard_id

        _handles.register(self)

    @_check_types.do
    def end_preview(self) -> None:
        """
        Drop the preview sphere once the waypoint has been placed.
        """

        self._vbo = None

    @_check_types.do
    def show_branch_joint(self) -> None:
        """
        Draw this layout as the joint between a transition branch and the bundle cover on it.

        The branch and the cover are two tubes that end on one point, which leaves a notch wherever they meet at an angle.
        The joint is a sphere the branch's own diameter that closes it. It is never picked, so a click there reaches the
        cover or the transition; it moves and turns with the transition.
        """

        self._pick_priority = -1

        with self.editor.context:
            self._vbo = _sphere.create_vbo()

        self.resize_branch_joint()

    @_check_types.do
    def resize_branch_joint(self) -> None:
        """
        Size the joint to its branch.
        """

        diameter = self.db_obj.diameter

        with self.editor.context:
            self._scale += _point.Point(diameter, diameter, diameter) - self._scale
            self._compute_obb()
            self._compute_aabb()

        self.editor.Refresh(False)

    @_check_types.do
    def _delete(self) -> None:
        """
        Take the waypoint out of its bundle's route, then delete the view.
        """

        from ...handlers import bundle_layout_handler as _bundle_layout_handler  # NOQA -- avoid a cycle at import time

        _bundle_layout_handler.remove_waypoint(self.parent.mainframe.project, self.db_obj, 'pegboard')
        super()._delete()

    @_check_types.do
    def can_rotate(self) -> bool:
        """
        Refuse the rotation gizmo.

        The fixed angle built in :meth:`__init__` only satisfies the bounding box
        math; a waypoint has no orientation of its own, and the base class test
        (``self._angle is not None``) would otherwise arm the gizmo.

        :returns: Always False.
        :rtype: bool
        """

        return False

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the marker is drawn smooth shaded.

        Falls back to the peg board editor's ``smooth_bundles`` setting when the row
        has no value of its own.

        :returns: True for smooth shading.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_bundles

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

    @_check_types.do
    def touching_budgets(self) -> list:
        """
        Get the length budgets of the two bundle segments at this waypoint.

        The bundle is found from the waypoint's point, and the chain walk is done by
        :func:`~harness_designer.objects.objects_pegboard.chain_edges.touching_edges`.

        :returns: ``(neighbor_x, neighbor_z, max_length_mm)`` tuples, empty when the
                  layout has no point or no bundle uses it.
        :rtype: list[tuple[float, float, float]]
        """

        if self.point3d_id is None:
            return []

        ptables = self.parent.mainframe.project.ptables
        bundle_ids = ptables.pjt_bundle_paths_table.bundle_ids_for_point(
            'pegboard', self.point3d_id)

        if not bundle_ids:
            return []

        bundle_db_obj = ptables.pjt_bundles_table[bundle_ids[0]]
        return _chain_edges.touching_edges(bundle_db_obj, self.point3d_id)

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame", bundle: "_bundle_facade.Bundle",
        initial_pos: _point.Point | None = None
    ) -> "_bundle_layout.BundleLayout":
        """
        Start the interactive placement of a new waypoint on a bundle.

        A point and a layout row are inserted, shown as a preview sphere
        ``HANDLE_SCALE`` times the bundle's diameter, and an add handler that keeps
        the preview on *bundle* is made active on the peg board canvas (see
        :mod:`harness_designer.add_handlers.editor_pegboard.bundle_layout`).

        :param mainframe: Application main window.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param bundle: Bundle the waypoint is added to.
        :type bundle: :class:`~harness_designer.objects.bundle.Bundle`

        :param initial_pos: Starting board position of the preview, normally the point
                            that was right clicked to open the menu. The origin when
                            None.
        :type initial_pos: :class:`~harness_designer.geometry.point.Point` | None

        :returns: Wrapper object of the new layout.
        :rtype: :class:`~harness_designer.objects.bundle_layout.BundleLayout`
        """

        canvas = mainframe.editor_pegboard.editor
        ptables = mainframe.project.ptables

        if initial_pos is None:
            initial_pos = _point.Point(0.0, 0.0, 0.0)

        pos_db = ptables.pjt_points_pegboard_table.insert(0.0, 0.0, 0.0)
        layout_db = ptables.pjt_bundle_layouts_table.insert(point_pegboard_id=pos_db.db_id)

        from .. import bundle_layout as _bundle_layout_facade

        # drawn while it is placed, as a sphere HANDLE_SCALE times the bundle's diameter (nothing is attached to it yet to size it by)
        with _handles.preview_geometry():
            facade = _bundle_layout_facade.BundleLayout(mainframe, layout_db)

        facade.objpegboard.is_visible = False
        size = bundle.objpegboard._diameter * _handles.HANDLE_SCALE  # NOQA
        facade.objpegboard._scale.x = size  # NOQA
        facade.objpegboard._scale.y = size  # NOQA
        facade.objpegboard._scale.z = size  # NOQA

        pos = facade.objpegboard.position
        pos += initial_pos - pos

        from ...add_handlers.editor_pegboard import bundle_layout as _add_bundle_layout

        handler = _add_bundle_layout.BundleLayout(canvas, facade, bundle)
        facade.objpegboard._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.objpegboard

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
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: True if the event was consumed.
        :rtype: bool
        """

        from ...add_handlers.editor_pegboard import bundle_layout as _add_bundle_layout  # NOQA -- avoid a cycle at import time

        if isinstance(self._active_handler, _add_bundle_layout.BundleLayout):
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
