# © 2025-2026 Kevin G. Schlosser

"""
The 3D view of a bundle waypoint (bundle layout) and its context menu.
"""

from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtCore, QtWidgets

from ...geometry import point as _point
from ...geometry import angle as _angle
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from . import base_3d as _base_3d
from . import menu_ops as _menu_ops
from ..mixins import waypoint_handles as _handles
from ...shapes import sphere as _sphere
from ... import config as _config
from ... import color as _color
from ... import check_types as _check_types
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ...ui.editor_3d import editor_3d as _editor_3d
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_bundle_layout as _pjt_bundle_layout
    from .. import bundle_layout as _bundle_layout
    from .. import bundle as _bundle_facade
    from ... import ui as _ui


Config = _config.Config.editor_3d


@capturable()
class BundleLayout(_base_3d.Base3D):
    """
    The 3D view of a waypoint on a bundle.

    The view is data only (a position, a diameter and the row the routing logic
    reads): it has no vbo, so it is never drawn or picked, because the bundle draws
    its own rounded corner there. It has a sphere only while the waypoint is being
    placed, and where it joins a bundle cover to a transition branch (see
    :meth:`show_branch_joint`). A placed waypoint is dragged and deleted through its
    bundle (see ``objects/mixins/waypoint_handles.py``).

    ``_pick_priority`` is raised because the layout sits on the bundle's
    centreline, inside the bundle's OBB by design.
    """

    __dump_schema__ = (
        Attr('_diameter', severity=2),
    )

    parent: "_bundle_layout.BundleLayout" = None
    db_obj: "_pjt_bundle_layout.PJTBundleLayout" = None

    # Sits on the bundle's centerline, inside its OBB by design -- see
    # Base3D._pick_priority.
    _pick_priority = 1

    # True once this layout is the drawn joint of a covered transition branch
    _branch_joint: bool = False

    @_check_types.do
    def __init__(self, parent: "_bundle_layout.BundleLayout",
                 db_obj: "_pjt_bundle_layout.PJTBundleLayout"):
        """
        Build the waypoint view and register it as a waypoint handle.

        A bundle layout row is exclusive to exactly one view, yet the wrapper builds
        all three view objects for every row. So a row placed on the peg board has no
        ``position3d_id`` and is the normal, expected case for an early return with no
        vbo, angle, scale or material (the 3D wire layout and the peg board bundle
        layout have the same guard). Without it the registration read
        ``_position.db_id`` off a ``None`` position, raised out of the wrapper's
        ``__init__`` and left a registered wrapper with no ``objpegboard`` at all.

        The diameter comes from the last attached bundle, or from the row itself when
        no bundle is attached.

        :param parent: The bundle layout wrapper object this view belongs to.
        :type parent: :class:`~harness_designer.objects.bundle_layout.BundleLayout`

        :param db_obj: The bundle layout's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_bundle_layout.PJTBundleLayout`
        """

        with parent.mainframe.editor3d.context:
            # A PJTBundleLayout row is exclusive to exactly one view (see
            # PJTWireLayout's own docstring) -- the facade always builds
            # all three view wrappers unconditionally for every row
            # (objects.bundle_layout.BundleLayout.__init__), regardless of
            # which one it actually belongs to. So this branch is the
            # normal, expected case for a row placed on the peg board --
            # no vbo/angle/scale/material at all, mirroring
            # objects_3d.wire_layout.WireLayout's and
            # objects_pegboard.bundle_layout.BundleLayout's own identical
            # guard. Without it the registration below read
            # ``_position.db_id`` off a ``None`` position, raised out of the
            # facade's __init__ and left a registered facade with no
            # ``objpegboard`` at all.
            if db_obj.position3d_id is None:
                self._diameter = db_obj.diameter
                super().__init__(parent, db_obj, None, None, None, None, None)
                return

            bundles = db_obj.attached_bundles

            if bundles:
                bundle = bundles[-1]
                bundle_obj = bundle.get_object()
                if bundle_obj is not None:
                    # The bundle's own live view object already caches its
                    # real current diameter (set at placement time, kept
                    # current by Bundle.diameter's setter) -- reading it
                    # directly here is both correct (matches whatever this
                    # bundle is actually rendered at, wires or no wires)
                    # and crash-safe: a brand-new skeleton bundle with no
                    # wires routed through it yet has no concentric layer
                    # at all, so falling through to `layers[-1]` below
                    # would raise IndexError.
                    self._diameter = bundle_obj.obj3d._diameter  # NOQA
                else:
                    concentric = bundle.concentric
                    layers = concentric.layers if concentric is not None else []
                    self._diameter = layers[-1].diameter if layers else bundle.part.min_dia
                color = bundle.part.color.ui
            else:
                self._diameter = db_obj.diameter
                color = _color.Color(0.5, 0.5, 0.5, 1.0)

            material = _materials.Rubber(color)

            size = self._diameter * _handles.HANDLE_SCALE
            scale = _point.Point(size, size, size)

            if _handles.wants_preview_geometry():
                vbo = _sphere.create_vbo()
            else:
                # a waypoint is not drawn or picked as an object: the route draws its own corner (objects/mixins/waypoint_handles.py)
                vbo = None

            angle = _angle.Angle()
            position = db_obj.position3d

            super().__init__(parent, db_obj, vbo, angle, position, scale, material)

            _handles.register(self)

    @_check_types.do
    def end_preview(self) -> None:
        """
        Drop the preview sphere once the waypoint has been placed.

        The layout keeps no geometry; the route draws its own corner (see
        ``objects/mixins/waypoint_handles.py``).
        """

        self._vbo = None

    @_check_types.do
    def _delete(self) -> None:
        """
        Take this waypoint out of its bundle, then do the base teardown.

        The removal is done by ``handlers.bundle_layout_handler.remove_waypoint``.
        """

        from ...handlers import bundle_layout_handler as _bundle_layout_handler  # NOQA -- avoid a cycle at import time

        _bundle_layout_handler.remove_waypoint(self.mainframe.project, self.db_obj, '3d')
        super()._delete()

    @_check_types.do
    def can_rotate(self) -> bool:
        """
        Whether the rotation gizmo may be armed, which is never for a waypoint.

        A layout waypoint has no orientation of its own (its ``_angle`` is a fresh,
        never synchronised dummy that only satisfies ``BaseVar``'s constructor), so
        this rejects the gizmo outright instead of relying on the base class's
        ``self._angle is not None`` check, which would arm it.

        :returns: ``False``.
        :rtype: bool
        """

        return False

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the waypoint is drawn with smooth shading.

        :returns: The row's own setting, or the editor's ``smooth_bundles`` default when
                  the row has none.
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
        Store the smoothing setting on the view and on the database row.

        :param value: ``True`` or ``False``, or ``None`` to follow the editor's
                      default.
        :type value: bool | None
        """

        self._smooth = value

        try:
            self.db_obj.smooth = value
        except AttributeError:
            pass

    @_check_types.do
    def set_diameter(self, value: float) -> None:
        """
        Set the layout's diameter to match the bundle it sits on.

        A bundle layout is always an ordinary interior waypoint of exactly one bundle
        (or of none, if unattached). It never marks a boundary between two bundle rows
        (see :meth:`~harness_designer.objects.objects_3d.bundle.Bundle.set_diameter`),
        so there is no sibling bundle at this position to cascade into. A branch's
        joint stays the branch's size whatever is passed.

        :param value: Diameter of the bundle in mm.
        :type value: float
        """

        if self._branch_joint:
            self.resize_branch_joint()
            return

        self._diameter = value
        size = value * _handles.HANDLE_SCALE
        self._scale += _point.Point(size, size, size) - self._scale

    @_check_types.do
    def show_branch_joint(self) -> None:
        """
        Draw this layout as the joint between a transition branch and the bundle cover on it.

        The branch and the cover are two tubes that end on one point, which leaves a notch wherever they meet at an angle.
        The joint is a sphere the branch's own diameter that closes it. It is never picked, so a click there reaches the
        cover or the transition; it moves and turns with the transition.
        """

        self._branch_joint = True
        self._pick_priority = -1

        with self.editor.context:
            self._vbo = _sphere.create_vbo()

        self.resize_branch_joint()

    @_check_types.do
    def resize_branch_joint(self) -> None:
        """
        Size the joint to its branch.
        """

        self._diameter = self.db_obj.diameter

        with self.editor.context:
            self._scale += _point.Point(self._diameter, self._diameter, self._diameter) - self._scale
            self._compute_obb()
            self._compute_aabb()

        self.editor.Refresh(False)

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame", bundle: "_bundle_facade.Bundle",
        initial_pos: _point.Point | None = None
    ) -> "_bundle_layout.BundleLayout":
        """
        Start placing a new waypoint on a bundle.

        A point and a layout row are inserted and the layout is shown as a preview
        sphere while a session pinned to ``bundle`` places it (see the module docstring
        of ``add_handlers.editor_3d.bundle_layout``).

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param bundle: Bundle the waypoint is added to.
        :type bundle: :class:`~harness_designer.objects.bundle.Bundle`

        :param initial_pos: Starting position of the preview, normally the point that
                            was right clicked to open the menu, so the preview appears
                            where the user clicked. ``None`` starts at the origin.
        :type initial_pos: :class:`~harness_designer.geometry.point.Point` | None

        :returns: The wrapper object of the new layout.
        :rtype: :class:`~harness_designer.objects.bundle_layout.BundleLayout`
        """

        canvas = mainframe.editor3d.editor
        ptables = mainframe.project.ptables

        if initial_pos is None:
            initial_pos = _point.Point(0.0, 0.0, 0.0)

        pos_db = ptables.pjt_points3d_table.insert(
            float(initial_pos.x), float(initial_pos.y), float(initial_pos.z))

        layout_db = ptables.pjt_bundle_layouts_table.insert(point3d_id=pos_db.db_id)

        from .. import bundle_layout as _bundle_layout_facade

        # drawn while it is placed, as a sphere HANDLE_SCALE times the bundle's diameter (nothing is attached to it yet to size it by)
        with _handles.preview_geometry():
            facade = _bundle_layout_facade.BundleLayout(mainframe, layout_db)

        facade.obj3d.is_visible = False
        facade.obj3d.set_diameter(bundle.obj3d._diameter)  # NOQA

        from ...add_handlers.editor_3d import bundle_layout as _add_bundle_layout

        handler = _add_bundle_layout.BundleLayout(canvas, facade, bundle)
        facade.obj3d._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.obj3d

        return facade

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Route a mouse event to the placement session or to the base handling.

        While a session armed by :meth:`start_add` is active the event goes to it, and
        the session is dropped once it has finished. Otherwise the generic handling of
        :class:`~harness_designer.objects.objects_3d.base_3d.Base3D` applies.

        :param last_pos: Mouse position at the previous event.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Mouse position of this event.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse moved since the button went down.
        :type had_motion: bool

        :param interaction_type: Which mouse event this is.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Wrapper object under the mouse, or ``None``.
        :type clicked_object: :class:`~harness_designer.objects.ObjectBase` | None

        :returns: ``True`` when the event was consumed.
        :rtype: bool
        """

        from ...add_handlers.editor_3d import bundle_layout as _add_bundle_layout  # NOQA -- avoid a cycle at import time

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

    @_check_types.do
    def get_context_menu(self) -> "BundleLayoutMenu":
        """
        Build the right click menu for this bundle layout.

        :returns: A new menu bound to this view.
        :rtype: :class:`BundleLayoutMenu`
        """

        return BundleLayoutMenu(self.mainframe.editor3d.editor, self)


class BundleLayoutMenu(QtWidgets.QMenu):
    """
    The right click menu of a bundle layout in the 3D editor.

    Offers Add Transition and Delete Layout.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_3d.Editor3DPanel", selected: "BundleLayout"):
        """
        Build the menu entries.

        :param canvas: The 3D editor's canvas panel.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param selected: The bundle layout view the menu was opened on.
        :type selected: :class:`BundleLayout`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        action = self.addAction('Add Transition')
        action.triggered.connect(self.on_add_transition)

        self.addSeparator()
        action = self.addAction('Delete Layout')
        action.triggered.connect(self.on_delete)

    @_check_types.do
    def on_add_transition(self) -> None:
        """
        Start placing a transition.

        The part is chosen, and the placement started, after the menu has closed.
        """

        from . import transition as _transition_3d

        mainframe = self.selected.mainframe

        @_check_types.do
        def _do() -> None:
            """
            Pick a transition part and start its placement session.
            """

            part_id = _menu_ops.get_part_id(
                mainframe, mainframe.editor_db.editor.transitions,
                mainframe.global_db.transitions_table, 'Add Transition')

            if part_id is None:
                return

            _transition_3d.Transition.start_add(mainframe, part_id)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this bundle layout from the project.
        """

        _menu_ops.delete_object(self.selected)
