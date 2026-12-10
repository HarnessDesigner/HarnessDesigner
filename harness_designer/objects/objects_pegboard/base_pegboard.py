# © 2025-2026 Kevin G. Schlosser

from typing import TYPE_CHECKING, Union as _Union, Any

from ...geometry import point as _point
from ...geometry import angle as _angle
from ... import color as _color
from ... import config as _config
from ... import utils as _utils
from ...gl import materials as _materials
from .. import objectsvar as _objectsvar
from ...gl import vbo as _vbo
from ...gl import context as _gl_context
from ...gl.canvas_base import interaction as _interaction
from ...shapes import text as _text
from . import chain_edges as _chain_edges
from . import table_placement as _table_placement

from ... import debug as _debug
from ... import check_types as _check_types
from ... import task_threads as _task_threads
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ...drag_handlers import base as _drag_base
    from ...database.project_db import pjt_housing as _pjt_housing
    from ...database.project_db import pjt_transition as _pjt_transition
    from ...database.project_db import pjt_bundle as _pjt_bundle
    from ...database.project_db import pjt_concentric as _pjt_concentric
    from .. import ObjectBase as _ObjectBase
    from ...ui import editor_pegboard as _editor_pegboard
    from ...database import project_db as _project_db
    from ...database.global_db import bases as _glb_bases
    from ...database.global_db import model3d as _model3d
    from ...database.project_db import pjt_pegboard_table as _pjt_pegboard_table
    from ...gl import shaders as _shaders


Config = _config.Config.editor_pegboard


@_check_types.do
def notify_table_wires_changed(anchor_db_obj: _Union["_pjt_housing.PJTHousing", "_pjt_transition.PJTTransition", "_pjt_bundle.PJTBundle"]) -> None:
    """Tell *anchor_db_obj*'s own peg-board wire table (if it currently
    has a live one) that its wire membership just changed, so its
    ``WireTable`` requeries instead of showing a stale row set.

    Call this from wherever a wire's connection to an anchor is
    actually established/removed -- ``objects.terminal.Terminal.
    add_wire`` (housing, via the seated terminal's own cavity),
    ``add_handlers.editor_3d.bundle``'s ``pjt_concentric_wires_table.
    insert`` call site (bundle), and ``handlers.transition_handler``'s
    (transition -- ``PJTTransition.wires`` is the union of its
    branches' own; a branch has no table of its own). NOT
    from a general "any wire changed anywhere" broadcast -- only the
    call site that just changed membership actually knows which
    anchor(s) were affected.

    No-op if *anchor_db_obj* has no table row yet,
    or has a row but no live view built for it this session (its table
    has never actually been shown).

    :param anchor_db_obj: The anchor row whose wires just changed.
    """
    point_id = anchor_db_obj.table_position_peg_id_raw
    if point_id is None:
        return

    table_row = anchor_db_obj.table.db.pjt_pegboard_tables_table.get_from_point_pegboard_id(point_id)
    if table_row is None:
        return

    table_obj = table_row.get_object()
    if table_obj is None:
        return

    table_obj.objpegboard.refresh_wires()


@capturable()
class BasePegboard(_objectsvar.BaseVar):
    """
    Base class for Peg Board Editor representations of objects.

    Every :class:`~harness_designer.objects.object_base.ObjectBase`
    subclass gets its own dedicated peg-board wrapper class (this one, or a
    subclass of it) -- never a single shared generic placeholder used
    across unrelated types, even for object types that have no rendering
    presence on the board. A dedicated concrete class per type keeps type
    hints precise (and lets Cython type each attribute exactly) the same
    way ``objschematic``/``obj3d`` already do.

    Mirrors ``objects.objects_3d.base_3d.Base3D``'s API and internals as
    closely as possible (same ``position``/``angle``/``scale``/``material``/
    ``vbo`` surface, same ``_update_position``/``_update_angle``/
    ``_update_scale``/``_compute_obb``/``_compute_aabb``/``set_selected``
    shape, same ``_set_model`` async-model-load hook) -- there is
    deliberately no separate "richer" subclass for the 4 anchor types that
    render (housing, splice, transition, bare terminal): this class handles
    both the "real anchor" case (``vbo``/``angle``/``position``/``scale``/
    ``material`` all provided) and the "no rendering presence" case (all of
    those left ``None``) via one constructor. Most object types (notes,
    cavities, covers, seals, locks, wire sub-features, etc.) construct this
    base directly with everything left at its ``None`` default and add
    nothing else.

    Position/rotation are real, independent, DB-backed values -- not split
    apart into separate x/z floats or a separately-recombined quaternion --
    read straight from ``db_obj.position_pegboard``/``db_obj.angle_pegboard``
    (see ``database.project_db.mixins.position_pegboard.
    PositionPegboardMixin``/``mixins.angle_pegboard.AnglePegboardMixin``,
    which mirror ``position3d``/``angle3d`` exactly: a shared
    ``pjt_points_pegboard`` table + FK column, and
    redundant quat/Euler TEXT columns, respectively). Every mutation writes
    to the database immediately via the mixin's own bound callback -- same
    "no batching, no deferred commit" discipline ``position3d``/``angle3d``
    already use for live 3D dragging.
    """

    __dump_schema__ = (
        # Identity key for gl.canvas_pegboard's bundle-graph matching --
        # genuinely new vs. BaseVar (not just a repeat of parent/db_obj),
        # and the one thing every concrete anchor subclass sets its own
        # way (see housing.py/terminal.py/splice.py/transition.py).
        Attr('point3d_id', severity=2),
    )

    # Local-canvas mouse position that opened this object's context menu,
    # stashed by mainframe.py's _on_obj_right_click_pegboard right before it
    # calls get_context_menu() -- mirrors Base3D's own
    # _context_menu_click_pos exactly (see Wire's own get_context_menu
    # override, which reads this to place a new waypoint at the actual
    # click point instead of the wire's midpoint).
    _context_menu_click_pos: _point.Point | None = None

    @_check_types.do
    def __init__(
        self,
        parent: "_ObjectBase",
        db_obj: _Union["_glb_bases.EntryBase", "_project_db.PJTEntryBase", None],
        vbo: _vbo.VBOHandlerBase | _text.Text | None = None,
        angle: _angle.Angle | None = None,
        position: _point.Point | None = None,
        scale: _point.Point | None = None,
        material: _materials.GLMaterial | None = None
    ):
        """
        Initialise the :class:`BasePegboard` instance.

        :param parent: Parent object.
        :type parent: _ObjectBase
        :param db_obj: Database-backed object.
        :type db_obj: :class:`_project_db.PJTEntryBase`
        :param vbo: The mesh VBO to render with -- a placeholder box/
            cylinder (matching the housing/splice/terminal subclasses'
            own ``objects.objects_3d`` counterparts' placeholder-shape
            choice) until an anchor type's model finishes its (possibly
            async) load and :meth:`_set_model` swaps in the real one.
            ``None`` only for object types with no peg-board rendering
            presence at all (every do-nothing ``objects_pegboard`` stub, and a
            seated :class:`~harness_designer.objects.objects_pegboard.terminal.Terminal`)
            -- passing ``None`` here also leaves ``position``/``angle``/
            ``scale``/``material`` entirely unset, regardless of what's
            passed for them, so real anchor types must never do this.
        :type vbo: :class:`_vbo.VBOHandlerBase` | None
        :param angle: Live, bindable peg-board rotation (``db_obj.angle_pegboard``).
        :type angle: :class:`_angle.Angle` | None
        :param position: Live, bindable peg-board position (``db_obj.position_pegboard``).
        :type position: :class:`_point.Point` | None
        :param scale: A freshly-built scale, never borrowed from ``obj3d``
            (another view's own live, mutable instance) -- either read
            straight from the database (``db_obj.scale3d``, when that
            mixin is present) or computed fresh from the catalog part's
            own dimensions, matching how ``objects_3d`` builds its own.
        :type scale: :class:`_point.Point` | None
        :param material: A freshly-built material, never borrowed from
            ``obj3d`` -- rebuilt from the catalog part's own color, same
            construction ``objects_3d`` uses for its own material.
        :type material: :class:`_materials.GLMaterial` | None
        """

        self.pegboard: "_editor_pegboard.EditorPegboard" = parent.mainframe.editor_pegboard

        self._aabb_manager = parent.mainframe.bounds_manager.editor_pegboard.aabb
        self._obb_manager = parent.mainframe.bounds_manager.editor_pegboard.obb

        # Identity key for gl.canvas_pegboard's bundle-graph matching and
        # this anchor's own data-table(s) -- set by each real subclass's
        # __init__ (housing/splice/transition/terminal); left None for
        # every do-nothing objects_pegboard stub, and for a seated Terminal.
        self.point3d_id: int | None = None

        super().__init__(parent, db_obj, vbo, angle, position, scale, material)

        try:
            self._is_visible = self.db_obj.is_visible_pegboard  # NOQA
            self.db_obj.bind(self.__is_visible_callback, 'is_visible_pegboard')
        except AttributeError:
            self._is_visible = False

        # If this anchor already owns a peg-board data-table overlay row
        # (every anchor type's own DB-layer insert() creates one eagerly
        # now, see e.g. pjt_housing.PJTHousingsTable.insert) but this
        # session has never actually built a live view for it yet (a
        # brand new row -- or an existing one from a project just loaded
        # from disk), build one right here so the table actually appears
        # without requiring a "Show Table" click first. Deliberately
        # does NOT touch the row's own is_visible_pegboard either way --
        # a table the user previously closed (is_visible_pegboard=False)
        # still gets its live view constructed (so its own render() can
        # correctly skip drawing, and so a later "Show Table" click has
        # something to re-show), it just doesn't display anything yet.
        table_row = self._table_row()
        if table_row is not None:
            self._ensure_table_object(table_row)

    @_check_types.do
    def drag(self, delta: _point.Point) -> None:
        """Same as :meth:`BaseVar.drag`, but locked to the X/Z board
        plane -- this view's camera is permanently locked top-down
        looking straight down world Y, so Y movement is never meaningful
        here regardless of object type.
        """
        super().drag(_point.Point(delta.x, 0.0, delta.z))

    @_check_types.do
    def touching_budgets(self) -> list:
        """Return the length budget(s) for every wire/bundle segment
        directly attached to this anchor's own peg-board point.

        Default implementation for a real anchor (housing/terminal/
        transition -- anything with a real, DB-backed :attr:`point3d_id`
        that's a genuine start/stop endpoint for wires/bundles, not a
        waypoint along one -- ``wire_layout.WireLayout``/
        ``bundle_layout.BundleLayout`` override this instead with their
        own interior-waypoint version, see their own docstrings).

        Scans every wire and bundle in the project for one whose start or
        stop point matches this anchor's own :attr:`point3d_id` -- there
        is no reverse index from a point to the wires/bundles that
        reference it. Cheap enough to only ever call once per drag-arm
        (never per mouse-move) -- same cost/call-frequency discipline the
        pre-migration graph-based version used.
        """
        if self.point3d_id is None:
            return []

        project = self.parent.mainframe.project
        budgets = []

        for wire in project.ptables.pjt_wires_table:
            budgets.extend(_chain_edges.touching_edges(wire, self.point3d_id))

        for bundle in project.ptables.pjt_bundles_table:
            budgets.extend(_chain_edges.touching_edges(bundle, self.point3d_id))

        return budgets

    @_check_types.do
    def _table_row(self) -> _Union["_pjt_pegboard_table.PJTPegboardTable", None]:
        """This anchor's own ``pjt_pegboard_tables`` row, or ``None``.

        Only meaningful for anchor types mixing in ``mixins.
        table_position_peg.TablePositionPegMixin`` (housing/bundle/
        transition/splice) -- every other peg-board object type returns
        ``None`` here, decided by its own ``is_*`` flags rather than a
        ``getattr`` probe. Used by both :meth:`has_visible_table` and
        :meth:`show_table`.
        """
        if not (self.parent.is_housing or self.parent.is_bundle
                or self.parent.is_transition or self.parent.is_splice):
            return None

        point_id = self.db_obj.table_position_peg_id_raw
        if point_id is None:
            return None

        return self.db_obj.table.db.pjt_pegboard_tables_table.get_from_point_pegboard_id(point_id)

    @_check_types.do
    def _ensure_table_object(self, table_row: "_pjt_pegboard_table.PJTPegboardTable") -> None:
        """Build the live ``objects.pegboard_table.PegboardTable`` facade
        for *table_row* if this session hasn't already (``get_object()``
        stays ``None`` until one is constructed -- see
        ``pjt_pegboard_table.PJTPegboardTable.set_object``, called from
        that facade's own ``__init__``). A no-op if one already exists.
        Never touches ``is_visible_pegboard`` either way -- see callers.
        """
        if table_row.get_object() is not None:
            return

        from ...objects import pegboard_table as _pegboard_table_obj

        # a table is widgets: they are made on the main thread, also while the project loads on its own thread
        _task_threads.run_on_main(_pegboard_table_obj.PegboardTable, self.parent.mainframe, table_row)

    @_check_types.do
    def has_visible_table(self) -> bool:
        """Whether this anchor's own peg-board table currently exists
        and is shown -- used to disable the "Show Table" context-menu
        action while it already is (see ``objects_pegboard.housing``/
        ``bundle``/``transition``'s own context menus).
        """
        table_row = self._table_row()
        return table_row is not None and bool(table_row.is_visible_pegboard)

    @_check_types.do
    def show_table(self) -> None:
        """Show this anchor's own peg-board table.

        In the normal case (a row already exists -- every anchor
        type's own DB-layer ``insert()`` creates one eagerly now, see
        e.g. ``pjt_housing.PJTHousingsTable.insert``) this just flips
        ``is_visible_pegboard`` back to ``True`` and, if this session
        has never actually constructed a live view for it yet (e.g. a
        project freshly loaded from disk), builds one now.

        Falls back to creating the row here for a legacy anchor that
        predates that DB-layer wiring -- unlike that eager, naive-
        placeholder creation, THIS path has real live view/AABB data
        available (``self.pegboard.camera.objects_in_view``), so it
        runs the actual nearest-free-spot search
        (``table_placement.find_free_position``).
        """
        from ...database.project_db import pjt_pegboard_table as _pjt_pegboard_table

        table_row = self._table_row()

        if table_row is None:
            point_id = self.db_obj.table_position_peg_id  # lazily creates

            width, height = (_pjt_pegboard_table.DEFAULT_TABLE_WIDTH,
                             _pjt_pegboard_table.DEFAULT_TABLE_HEIGHT)

            obstacles = _table_placement.obstacle_rects_from_objects(
                self._aabb_manager.visible_objects())
            free_pos = _table_placement.find_free_position(
                self.position, width, height, obstacles)

            table_row = self.db_obj.table.db.pjt_pegboard_tables_table.insert(
                point_id, free_pos, width, height)
        else:
            table_row.is_visible_pegboard = True

        self._ensure_table_object(table_row)

        self.pegboard.Refresh()

    @_check_types.do
    def concentric_section_visible(self, concentric: _Union["_pjt_concentric.PJTConcentric", None]) -> bool:
        """Whether *concentric*'s section widget exists and is shown -- used to
        disable the "Show Concentric Section" context-menu action while it is.
        ``None`` (no concentric yet) is not shown."""
        if concentric is None:
            return False

        row = concentric.pegboard_section
        return row is not None and bool(row.is_visible_pegboard)

    @_check_types.do
    def show_concentric_section(self, concentric: "_pjt_concentric.PJTConcentric", anchor: _point.Point) -> None:
        """Show *concentric*'s section widget -- creating its row at the
        nearest free spot to *anchor* the first time, re-showing it after the
        user closed it (see ``objects.pegboard_section.PegboardSection.show``)
        -- the way :meth:`show_table` does for a wire table.

        The caller picks *anchor* (a bundle has no single position of its own:
        its midpoint) and the concentric (``handlers.concentric_handler``).
        """
        from ...objects import pegboard_section as _pegboard_section_obj  # NOQA -- avoid a cycle at import time

        obstacles = _table_placement.obstacle_rects_from_objects(
            self._aabb_manager.visible_objects())

        _pegboard_section_obj.PegboardSection.show(
            self.parent.mainframe, concentric, anchor, obstacles)

        self.pegboard.Refresh()

    @property
    @_check_types.do
    def editor(self) -> "_editor_pegboard.EditorPegboard":
        return self.pegboard

    @_check_types.do
    def __is_visible_callback(self, *_: tuple[Any], **__: dict[str, Any]) -> None:
        self._is_visible = self.db_obj.is_visible_pegboard  # NOQA

    @property
    @_check_types.do
    def is_visible(self) -> bool:
        """
        Get object visibility

        :rtype: bool
        """

        return self._is_visible

    @is_visible.setter
    @_check_types.do
    def is_visible(self, value: bool) -> None:
        """
        Set object visibility.

        :type value: bool
        """
        self._is_visible = value

        try:
            self.db_obj.is_visible_pegboard = value
        except AttributeError:
            pass

    @_check_types.do
    def set_visible_cache(self, value: bool) -> None:
        """Set object visibility on this peg-board object only, without
        writing the database row (the ``is_visible`` setter does write it).

        Used while a drag hides or restores a waypoint layout, so no
        database write happens per frame.

        :param value: Visibility to apply.
        """
        self._is_visible = value


    @property
    @_check_types.do
    def _selected_color(self) -> _color.Color:
        return _color.Color(*Config.selected_color)

    @_debug.logfunc
    @_check_types.do
    def _set_model(self, model: "_model3d.Model3D") -> None:
        with self.pegboard.context:
            uuid = model.uuid

            if uuid in _vbo.PooledVBOHandler:
                vbo = _vbo.PooledVBOHandler(uuid)
            else:
                packed = _utils.load_hdm(model.data_path).reshape(-1, 3)

                angle = model.angle3d
                position = model.position3d
                count = model.vertex_count

                obb = model.obb
                aabb = model.aabb

                obb @= angle
                aabb @= angle

                obb += position
                aabb += position

                packed @= angle
                packed[:count] += position

                packed = packed.reshape(-1)

                vbo = _vbo.PooledVBOHandler(uuid, packed, count, aabb=aabb, obb=obb)

            # a vertex array belongs to the context that made it: a loader thread leaves it to the view that first draws
            if not _gl_context.CONTEXTS.has_own_context:
                vbo.acquire()

            self._vbo = vbo
            try:
                scale = self.db_obj.scale3d  # NOQA
                self._scale.unbind(self._update_scale)
                self._scale = scale
                self._o_scale = self._scale.copy()
                self._scale.bind(self._update_scale)

            except AttributeError:
                pass

            self.position.unbind(self._update_position)
            self.angle.unbind(self._update_angle)

            self._compute_obb()
            self._compute_aabb()

            self.position.bind(self._update_position)
            self.angle.bind(self._update_angle)

        self.pegboard.Refresh()

    @property
    @_check_types.do
    def obj(self) -> "_ObjectBase":
        """Return the owning :class:`ObjectBase` wrapper (back-reference).

        Same object as :attr:`parent` -- named ``obj`` to match the
        rendering/hit-testing code in ``gl.canvas_pegboard`` (e.g.
        ``anchor.obj.is_selected``).

        :returns: Property value.
        :rtype: _ObjectBase
        """
        return self.parent

    @_check_types.do
    def _delete_table_overlay(self) -> None:
        """Tear down this anchor's own peg-board data-table overlay -- its
        live VIEW object (``objects.pegboard_table.PegboardTable``: GL
        texture, hidden off-screen ``QMdiArea``, its registration with
        the peg-board editor) AND its ``pjt_pegboard_tables`` ROW.

        Called from :meth:`_delete`, which ``ObjectBase.delete()`` runs
        on every delete path -- a user delete from any editor, and also
        cancelling a housing placement, where the add handler calls
        ``ObjectBase.delete()`` directly and never goes through this
        view's own ``delete()``. Every anchor builds its table view in
        ``__init__`` (see the end of that method), even for a placement
        preview, so every one of those paths has a table to clean up.

        Only anchor types mixing in ``TablePositionPegMixin`` have a
        ``table_position_peg_id_raw`` attribute at all -- every other
        peg-board object type (wires, splices, terminals, notes, ...)
        gets ``None`` back from :meth:`_table_row` and is skipped, so
        this is done here once rather than duplicated in each of that
        mixin's concrete anchor types' own peg-board view class.

        The row is deleted here rather than left to the anchor DB row's
        own ``delete()`` (``TablePositionPegMixin.delete_table_overlay``)
        because that runs last in a long cascade, after this view is
        already gone.
        """
        table_row = self._table_row()
        if table_row is None:
            return

        table_obj = table_row.get_object()
        if table_obj is not None:
            # PegboardTable.delete() also deletes the row itself.
            table_obj.delete()
        else:
            table_row.delete()

    @_check_types.do
    def _delete(self) -> None:
        self._delete_table_overlay()

        if self._active_handler is not None:
            try:
                self._active_handler.delete()
            finally:
                self._active_handler = None

        self._release_bounds()
        self.pegboard.Refresh()

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point | None, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """Generic locked-X/Z drag arming/dispatch, plus rotation-gizmo
        arming/dispatch (see rotation_handlers.rotation_rings.
        RotationRings) -- applies to any peg-board anchor that doesn't
        need bespoke drag behavior (see drag_handlers.editor_pegboard.
        generic.Generic's own docstring for the full list). Wire/Bundle
        override this outright with their own segment-drag arm/forward
        logic instead of this generic one -- and get no rotation support
        at all as a result, same reasoning as objects_3d.base_3d.
        Base3D's own version of this docstring.
        """
        from ...rotation_handlers import rotation_rings as _rotation_rings  # NOQA -- avoid a cycle at import time

        if isinstance(self._active_handler, _rotation_rings.RotationRings):
            return self._handle_rotation_interaction(
                current_pos, had_motion, interaction_type, clicked_object)

        if self._active_handler is not None:
            if interaction_type is _interaction.MouseInteraction.MOVE:
                self._active_handler(current_pos - last_pos, current_pos)
                return True

            if interaction_type is _interaction.MouseInteraction.LEFT_UP:
                # Released even if delete() raises: a handler whose delete()
                # has run (and closed its gesture) must never be left armed,
                # or every later release deletes it a second time and its
                # end_gesture() fails with no gesture open.
                try:
                    self._active_handler.delete()
                finally:
                    self._active_handler = None

                # No real drag happened -- let a plain click-release fall
                # through to the default select/deselect toggle instead of
                # being eaten here (see objects_3d.base_3d.handle_interaction).
                return had_motion

            return False

        if (
            interaction_type is _interaction.MouseInteraction.RIGHT_DOWN and
            clicked_object is self.parent and
            self.parent.mainframe.get_selected() is self.parent and
            self.can_rotate()
        ):
            self._active_handler = _rotation_rings.RotationRings(self.pegboard.editor, self.parent)
            self._rotation_just_armed = True
            return True

        if (
            interaction_type is _interaction.MouseInteraction.LEFT_DOWN and
            clicked_object is self.parent and
            self.parent.mainframe.get_selected() is self.parent and
            self.can_drag()
        ):
            self._active_handler = self._create_drag_handler()
            return True

        return False

    @_check_types.do
    def _create_drag_handler(self) -> "_drag_base.DragHandlerBase":
        """The drag handler :meth:`handle_interaction` arms when a press on this already-selected object is a drag (and the one a
        waypoint handle arms, ``objects/mixins/waypoint_handles.py``): the plain locked-X/Z drag of the object's position."""
        from ...drag_handlers.editor_pegboard import generic as _drag_generic  # NOQA -- avoid a cycle at import time

        return _drag_generic.Generic(self.pegboard.editor, self.parent)

    @_check_types.do
    def _handle_rotation_interaction(
        self, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction,
        clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """Forward one mouse event to the already-armed rotation gizmo --
        see objects_3d.base_3d.Base3D._handle_rotation_interaction (same
        shape, this view's own single Y-axis ring instead of 3 axes, and
        the same "only consume what actually hit the gizmo" rule, plus
        the same RIGHT_UP-not-RIGHT_DOWN, motion-gated toggle-off, so the
        camera's own mouse controls still work while the ring/protractor
        are on screen).

        Simpler than Base3D's own LEFT_DOWN branch: this view's gizmo has
        no torus and comes up with its one axis already active (see
        rotation_handlers.editor_pegboard.generic's own module
        docstring), so there is no "pick a torus to activate" state and
        no sibling axis to switch to -- a miss on both protractor bands
        is a click-off: the gizmo closes on the LEFT_UP if nothing moved
        in between (see :attr:`_rotation_click_missed`), so a left-drag
        on open space still pans the camera with the gizmo left up.
        """
        rings = self._active_handler
        camera = self.pegboard.editor.camera

        if interaction_type is _interaction.MouseInteraction.RIGHT_DOWN:
            return False

        if interaction_type is _interaction.MouseInteraction.RIGHT_UP:
            if self._rotation_just_armed:
                self._rotation_just_armed = False
                return True

            if had_motion:
                return False

            rings.delete()
            self._active_handler = None
            return True

        if interaction_type is _interaction.MouseInteraction.MOVE:
            if rings.objpegboard.is_inner_dragging:
                rings.objpegboard.update_inner_drag(current_pos)
                return True

            if rings.objpegboard.active_axis is not None:
                rings.objpegboard.update_outer_hover(current_pos, camera)

            return False

        if interaction_type is _interaction.MouseInteraction.LEFT_UP:
            if rings.objpegboard.is_inner_dragging:
                rings.objpegboard.end_inner_drag()
                return True

            missed = self._rotation_click_missed
            self._rotation_click_missed = False

            if missed and not had_motion:
                # See Base3D._handle_rotation_interaction's own LEFT_UP.
                rings.delete()
                self._active_handler = None

            return False

        if interaction_type is _interaction.MouseInteraction.LEFT_DOWN:
            self._rotation_click_missed = False

            if rings.objpegboard.begin_inner_drag(current_pos, camera):
                return True

            if rings.objpegboard.click_outer_snap():
                return True

            self._rotation_click_missed = True
            return False

        return False

    @_check_types.do
    def render_handler(self, shaders: "_shaders.ShaderProgram") -> None:
        """Render whatever's currently armed on :attr:`_active_handler`
        (a drag or rotation handler) -- e.g. the rotation-rings
        protractor (this view has no move-arrows axis-lock gizmo of its
        own, same reasoning as the schematic view -- a locked top-down
        2D drag has no ambiguous axis to lock at all).

        Called directly by ``canvas_base.py``'s own selected-object
        rendering, not an automatic ``render()`` tail call, and the
        handler itself is deliberately never registered as its own scene
        object via ``mainframe.add_object`` -- see
        ``objects_3d.base_3d.Base3D.render_handler``'s own docstring
        (same shape, this view's own single Y-axis ring instead of 3
        axes) for the full reasoning.
        """
        if self._active_handler is None:
            return

        if (
            self._vbo is None or
            self._position is None or
            self._scale is None or
            self._angle is None
        ):
            return

        # Every handler type exposes the same render(shaders) entry
        # point -- see objects_3d.base_3d.Base3D.render_handler's own
        # docstring for the full reasoning (same shape, this view's own
        # single Y-axis ring instead of 3 axes).
        self._active_handler.render(shaders)
