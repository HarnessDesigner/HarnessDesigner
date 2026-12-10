# © 2025-2026 Kevin G. Schlosser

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
    """Represent a bundle layout in :mod:`harness_designer.objects.objects_3d.bundle_layout`.

    UNKNOWN details are inferred from the class name and surrounding code.
    """
    __dump_schema__ = (
        Attr('_diameter', severity=2),
    )

    parent: "_bundle_layout.BundleLayout" = None
    db_obj: "_pjt_bundle_layout.PJTBundleLayout" = None

    # Sits on the bundle's centerline, inside its OBB by design -- see
    # Base3D._pick_priority.
    _pick_priority = 1

    @_check_types.do
    def __init__(self, parent: "_bundle_layout.BundleLayout",
                 db_obj: "_pjt_bundle_layout.PJTBundleLayout"):
        """Initialise the :class:`BundleLayout` instance.

        UNKNOWN details are inferred from the callable name and signature.

        :param parent: Parent object.
        :type parent: :class:`_bundle_layout.BundleLayout`
        :param db_obj: Database-backed object.
        :type db_obj: :class:`_pjt_bundle_layout.PJTBundleLayout`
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
        """The waypoint is placed: this layout keeps no geometry, the route draws its own corner (objects/mixins/waypoint_handles.py)."""
        self._vbo = None

    @_check_types.do
    def _delete(self) -> None:
        """Take this layout's waypoint out of its bundle before the layout goes (``handlers.bundle_layout_handler.remove_waypoint``)."""
        from ...handlers import bundle_layout_handler as _bundle_layout_handler  # NOQA -- avoid a cycle at import time

        _bundle_layout_handler.remove_waypoint(self.mainframe.project, self.db_obj, '3d')
        super()._delete()

    @_check_types.do
    def can_rotate(self) -> bool:
        """A layout waypoint has no independent orientation of its own
        (its ``_angle`` above is a fresh, never-synced dummy purely to
        satisfy ``BaseVar``'s constructor) -- reject the rotation gizmo
        outright rather than relying on the base class's default
        ``self._angle is not None`` check, which would otherwise arm it.
        """
        return False

    @property
    @_check_types.do
    def smooth(self) -> bool:
        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_bundles

        return smooth

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        self._smooth = value

        try:
            self.db_obj.smooth = value
        except AttributeError:
            pass

    @_check_types.do
    def set_diameter(self, value: float) -> None:
        """Set this layout's own displayed diameter to match whatever
        bundle it sits on.

        A BundleLayout is always an ordinary interior waypoint of exactly
        one bundle now (or none, if unattached) -- it never marks a
        boundary between two separate bundle rows any more (see
        objects.objects_3d.bundle.Bundle.set_diameter), so there is no
        sibling bundle at this same position left to cascade into.
        """
        self._diameter = value
        size = value * _handles.HANDLE_SCALE
        scale = _point.Point(size, size, size)
        diff = self._scale - scale
        self._scale += diff

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame", bundle: "_bundle_facade.Bundle",
        initial_pos: _point.Point | None = None
    ) -> "_bundle_layout.BundleLayout":
        """Interactive placement of a new waypoint on *bundle*, pinned to
        it for the whole session -- see
        add_handlers.editor_3d.bundle_layout's own module docstring.
        *initial_pos* seeds the live preview's starting position (the
        exact point that was right-clicked to open the "Add Layout" menu
        item, when available) so the preview appears right where the
        user clicked rather than snapping elsewhere first.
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
        """Forwards to an active add-session (see start_add); falls back
        to Base3D's own generic drag/rotation handling otherwise.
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
        """Return the context menu.

        UNKNOWN details are inferred from the callable name and signature.

        :returns: Return value. UNKNOWN details.
        :rtype: UNKNOWN
        """
        return BundleLayoutMenu(self.mainframe.editor3d.editor, self)


class BundleLayoutMenu(QtWidgets.QMenu):
    """Represent a bundle layout menu in :mod:`harness_designer.objects.objects_3d.bundle_layout`.

    UNKNOWN details are inferred from the class name and surrounding code.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_3d.Editor3DPanel", selected: "BundleLayout"):
        """Initialise the :class:`BundleLayoutMenu` instance.

        UNKNOWN details are inferred from the callable name and signature.

        :param canvas: Canvas instance.
        :type canvas: UNKNOWN
        :param selected: Value for ``selected``.
        :type selected: UNKNOWN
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
        """Start the interactive transition placement flow."""
        from . import transition as _transition_3d

        mainframe = self.selected.mainframe

        @_check_types.do
        def _do() -> None:
            part_id = _menu_ops.get_part_id(
                mainframe, mainframe.editor_db.editor.transitions,
                mainframe.global_db.transitions_table, 'Add Transition')

            if part_id is None:
                return

            _transition_3d.Transition.start_add(mainframe, part_id)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_delete(self) -> None:
        """Delete this bundle layout from the project."""
        _menu_ops.delete_object(self.selected)
