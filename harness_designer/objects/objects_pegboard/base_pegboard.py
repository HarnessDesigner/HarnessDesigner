# © 2025-2026 Kevin G. Schlosser

"""
Base class of the peg board editor's view objects.

Holds :class:`BasePegboard` and :func:`notify_table_wires_changed`. The base
class covers positioning, visibility, drag and rotation handling, the model
load hook and the life of an anchor's floating wire table and concentric
section widgets.
"""

from typing import TYPE_CHECKING, Union as _Union, Any
import functools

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
    from . import transition as _transition_pegboard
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
    """
    Refresh an anchor's peg board wire table after its wires changed.

    Call this where a wire's connection to an anchor is actually made or removed:
    ``objects.terminal.Terminal.add_wire`` (a housing, through the seated
    terminal's cavity), the ``pjt_concentric_wires_table.insert`` call site in
    ``add_handlers.editor_3d.bundle`` (a bundle) and
    ``handlers.transition_handler`` (a transition; ``PJTTransition.wires`` is the
    union of its branches' wires, and a branch has no table of its own). It is
    not a broadcast for any wire change, because only the call site that changed
    membership knows which anchors were affected.

    Does nothing when the anchor has no table row, or has a row but no live view
    this session.

    :param anchor_db_obj: Anchor row whose wires just changed.
    :type anchor_db_obj: :class:`~harness_designer.database.project_db.pjt_housing.PJTHousing` | :class:`~harness_designer.database.project_db.pjt_transition.PJTTransition` | :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`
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
    Base class for the peg board editor's view of an object.

    Every :class:`~harness_designer.objects.object_base.ObjectBase` subclass gets
    its own dedicated peg board class (this one or a subclass), never one shared
    placeholder used across unrelated types, even for types with nothing to draw.
    A concrete class per type keeps type hints precise (and lets Cython type each
    attribute exactly), as ``objschematic`` and ``obj3d`` do.

    The API and internals follow
    :class:`~harness_designer.objects.objects_3d.base_3d.Base3D` closely: the
    same ``position``, ``angle``, ``scale``, ``material`` and ``vbo`` members, the
    same ``_update_position``, ``_update_angle``, ``_update_scale``,
    ``_compute_obb``, ``_compute_aabb`` and ``set_selected`` shape, and the same
    ``_set_model`` hook for a model that loads later. There is no richer subclass
    for the types that are drawn: one constructor handles both a drawn object
    (``vbo``, ``angle``, ``position``, ``scale`` and ``material`` given) and one
    with no rendering presence (all left None).

    Position and rotation are real, independent, database backed values, read from
    ``db_obj.position_pegboard`` and ``db_obj.angle_pegboard`` (the
    ``PositionPegboardMixin`` and ``AnglePegboardMixin`` of the database layer,
    which mirror ``position3d`` and ``angle3d``: a shared ``pjt_points_pegboard``
    table with a foreign key column, and redundant quaternion and Euler text
    columns). Every change is written to the database at once through the mixin's
    bound callback, with no batching or deferred commit, as for live 3D dragging.

    Public attributes:

    * pegboard: The peg board editor.
    * point3d_id: Id of the peg board point that identifies this object as an
                  anchor (despite the name), or None.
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
        vbo: _Union[_vbo.VBOHandlerBase, _text.Text, "_transition_pegboard._PegBody", None] = None,
        angle: _angle.Angle | None = None,
        position: _point.Point | None = None,
        scale: _point.Point | None = None,
        material: _materials.GLMaterial | None = None
    ):
        """
        Set up the peg board view and build its table view if it owns a table row.

        Every anchor type creates its table row when it is inserted. A row that has
        no live view yet (a new row, or a project just loaded) gets one here, so the
        table appears without "Show Table". The row's ``is_visible_pegboard`` is left
        alone: a table the user closed still gets a view, which draws nothing until
        it is shown again.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.object_base.ObjectBase`

        :param db_obj: Database row behind the object.
        :type db_obj: :class:`~harness_designer.database.global_db.bases.EntryBase` | :class:`~harness_designer.database.project_db.pjt_bases.PJTEntryBase` | None

        :param vbo: Mesh to render with: a placeholder shape until a model has loaded
                    and :meth:`_set_model` swaps in the real one. None only for
                    objects with no peg board presence. Passing None also leaves
                    position, angle, scale and material unset whatever is passed for
                    them, so a drawn type must never do that.
        :type vbo: :class:`~harness_designer.gl.vbo.VBOHandlerBase` | :class:`~harness_designer.shapes.text.Text` | :class:`~harness_designer.objects.objects_pegboard.transition._PegBody` | None

        :param angle: Live, bindable peg board rotation (``db_obj.angle_pegboard``).
        :type angle: :class:`~harness_designer.geometry.angle.Angle` | None

        :param position: Live, bindable peg board position
                         (``db_obj.position_pegboard``).
        :type position: :class:`~harness_designer.geometry.point.Point` | None

        :param scale: A freshly built scale, never borrowed from ``obj3d`` (another
                      view's live, mutable instance): read from ``db_obj.scale3d``
                      where there is one, else computed from the catalog part.
        :type scale: :class:`~harness_designer.geometry.point.Point` | None

        :param material: A freshly built material from the catalog part's color,
                         never borrowed from ``obj3d``.
        :type material: :class:`~harness_designer.gl.materials.GLMaterial` | None
        """

        self.pegboard: "_editor_pegboard.EditorPegboard" = parent.mainframe.editor_pegboard

        self._aabb_manager = parent.mainframe.bounds_manager.editor_pegboard.aabb
        self._obb_manager = parent.mainframe.bounds_manager.editor_pegboard.obb

        # Identity key for gl.canvas_pegboard's bundle-graph matching and
        # this anchor's own data-table(s) -- set by each real subclass's
        # __init__ (housing/splice/transition/terminal); left None for
        # every do-nothing objects_pegboard stub, and for a seated Terminal.
        self.point3d_id: bytes | None = None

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
        """
        Drag the object, locked to the X/Z board plane.

        The view's camera looks straight down world Y, so Y movement is never
        meaningful here.

        :param delta: Movement; its Y component is ignored.
        :type delta: :class:`~harness_designer.geometry.point.Point`
        """

        super().drag(_point.Point(delta.x, 0.0, delta.z))

    @_check_types.do
    def touching_budgets(self) -> list:
        """
        Get the length budgets of wire and bundle edges that end at this anchor.

        This is the version for a real anchor (housing, terminal, transition), whose
        point is a start or stop of wires and bundles. The wire and bundle layout
        classes override it for interior waypoints.

        Every wire and bundle in the project is scanned, because there is no reverse
        index from a point to what references it. It is cheap enough to call once
        when a drag is armed, never per mouse move.

        :returns: ``(neighbor_x, neighbor_z, max_length_mm)`` tuples, empty when
                  :attr:`point3d_id` is None.
        :rtype: list[tuple[float, float, float]]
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
        """
        Get this anchor's ``pjt_pegboard_tables`` row.

        Only housings, bundles, transitions and splices can have one, which is
        decided by the wrapper's ``is_*`` flags.

        :returns: The row, or None.
        :rtype: :class:`~harness_designer.database.project_db.pjt_pegboard_table.PJTPegboardTable` | None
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
        """
        Build the live table view for a row unless there already is one.

        The table is made of widgets, so it is built on the main thread, also while a
        project loads on its own thread. ``is_visible_pegboard`` is not touched.

        :param table_row: The table's database row.
        :type table_row: :class:`~harness_designer.database.project_db.pjt_pegboard_table.PJTPegboardTable`
        """

        if table_row.get_object() is not None:
            return

        from ...objects import pegboard_table as _pegboard_table_obj

        # a table is widgets: they are made on the main thread, also while the project loads on its own thread
        if self.parent.mainframe.project_loading:
            # the table is a widget, so the main thread makes it; a loader does not wait for it
            _task_threads.post_to_main(
                functools.partial(_pegboard_table_obj.PegboardTable, self.parent.mainframe, table_row))
        else:
            _task_threads.run_on_main(_pegboard_table_obj.PegboardTable, self.parent.mainframe, table_row)

    @_check_types.do
    def has_visible_table(self) -> bool:
        """
        Tell whether this anchor's wire table exists and is shown.

        Used to disable the "Show Table" context menu action.

        :returns: True if the table is shown.
        :rtype: bool
        """

        table_row = self._table_row()
        return table_row is not None and bool(table_row.is_visible_pegboard)

    @_check_types.do
    def show_table(self) -> None:
        """
        Show this anchor's wire table, creating it if it has none.

        Normally the row already exists and is only made visible again, with a live
        view built if this session has none. An older anchor without a row gets one
        here, at the nearest free spot among the objects in view.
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
        """
        Tell whether a concentric's section widget exists and is shown.

        Used to disable the "Show Concentric Section" context menu action.

        :param concentric: The concentric, or None when there is none yet.
        :type concentric: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric` | None

        :returns: True if the widget is shown. False for None.
        :rtype: bool
        """

        if concentric is None:
            return False

        row = concentric.pegboard_section
        return row is not None and bool(row.is_visible_pegboard)

    @_check_types.do
    def show_concentric_section(self, concentric: "_pjt_concentric.PJTConcentric", anchor: _point.Point) -> None:
        """
        Show a concentric's section widget.

        The first time, its row is made at the free spot nearest *anchor*; after the
        user closed it, it is shown again (see
        ``objects.pegboard_section.PegboardSection.show``).

        :param concentric: Concentric to show, picked by the caller (see
                           ``handlers.concentric_handler``).
        :type concentric: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`

        :param anchor: Point to place the widget near, picked by the caller because a
                       bundle has no single position of its own (its midpoint).
        :type anchor: :class:`~harness_designer.geometry.point.Point`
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
        """
        The peg board editor this view belongs to.

        :returns: The editor.
        :rtype: :class:`~harness_designer.ui.editor_pegboard.EditorPegboard`
        """

        return self.pegboard

    @_check_types.do
    def __is_visible_callback(self, *_: tuple[Any], **__: dict[str, Any]) -> None:
        """
        Refresh the cached visibility after the database row changed.

        :param _: Positional callback arguments, not used.
        :type _: tuple

        :param __: Keyword callback arguments, not used.
        :type __: dict
        """

        self._is_visible = self.db_obj.is_visible_pegboard  # NOQA

    @property
    @_check_types.do
    def is_visible(self) -> bool:
        """
        Whether the object is visible on the peg board.

        :returns: The cached visibility.
        :rtype: bool
        """

        return self._is_visible

    @is_visible.setter
    @_check_types.do
    def is_visible(self, value: bool) -> None:
        """
        Show or hide the object and store that in the database row.

        A row without a peg board visibility column only changes this object.

        :param value: True to show the object.
        :type value: bool
        """

        self._is_visible = value

        try:
            self.db_obj.is_visible_pegboard = value
        except AttributeError:
            pass

    @_check_types.do
    def set_visible_cache(self, value: bool) -> None:
        """
        Set visibility on this object only, without writing the database row.

        Used while a drag hides or restores a waypoint layout, so that nothing is
        written to the database each frame. The :attr:`is_visible` setter does write
        the row.

        :param value: Visibility to apply.
        :type value: bool
        """

        self._is_visible = value


    @property
    @_check_types.do
    def _selected_color(self) -> _color.Color:
        """
        Color of a selected object, from the peg board editor settings.

        :returns: A new color built from the setting.
        :rtype: :class:`~harness_designer.color.Color`
        """

        return _color.Color(*Config.selected_color)

    @_debug.logfunc
    @_check_types.do
    def _set_model(self, model: "_model3d.Model3D") -> None:
        """
        Swap the placeholder VBO for the part's real model.

        The pooled VBO of the model is reused when it exists. Otherwise the mesh is
        loaded from the model's data file, placed with the model's own angle and
        position, and pooled. It is acquired only on a thread without a GL context of
        its own, since a vertex array belongs to the context that made it. The scale
        is taken from ``db_obj.scale3d`` where there is one, and the bounding boxes
        are recomputed.

        :param model: Catalog 3D model of the part.
        :type model: :class:`~harness_designer.database.global_db.model3d.Model3D`
        """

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
        """
        The wrapper object that owns this view.

        The same as :attr:`parent`, named to match the rendering and hit testing code
        in ``gl.canvas_pegboard`` (for example ``anchor.obj.is_selected``).

        :returns: The wrapper object.
        :rtype: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        return self.parent

    @_check_types.do
    def _delete_table_overlay(self) -> None:
        """
        Delete this anchor's wire table: its live view and its database row.

        Called from :meth:`_delete`, which ``ObjectBase.delete()`` runs on every
        delete path: a user delete from any editor, and also cancelling a housing
        placement, where the add handler calls ``ObjectBase.delete()`` directly and
        never goes through this view's ``delete()``. Every anchor builds its table
        view in :meth:`__init__`, even for a placement preview, so each of those
        paths has a table to clean up.

        Types without a table get None from :meth:`_table_row` and are skipped, so
        this is done here once instead of in each anchor class.

        The row is deleted here rather than by the anchor row's own ``delete()``
        (``TablePositionPegMixin.delete_table_overlay``), which runs last in a long
        cascade, after this view is gone.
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
        """
        Tear down the table overlay, any armed handler and the bounds slots.
        """

        self._delete_table_overlay()

        if self._active_handler is not None:
            try:
                self._active_handler.delete()
            finally:
                self._active_handler = None

        self._release_bounds()
        self.pegboard.Refresh()

    @property
    @_check_types.do
    def drag_is_behind(self) -> bool:
        """
        Whether the drag step just run left some of the mouse's way to go. Read by the rope pull thread.

        :returns: See :attr:`~harness_designer.drag_handlers.editor_pegboard.DragHandlerPegboard.behind`.
        :rtype: bool
        """

        return self._active_handler is not None and self._active_handler.behind

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point | None, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Arm and drive the drag or rotation of a selected object.

        A right press on the selected object arms the rotation ring and a left press
        arms the drag. ``Wire`` and ``Bundle`` override this with their own segment
        drag logic and get no rotation support.

        :param last_pos: Previous mouse position.
        :type last_pos: :class:`~harness_designer.geometry.point.Point` | None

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

        from ...rotation_handlers import rotation_rings as _rotation_rings  # NOQA -- avoid a cycle at import time
        from ...drag_handlers.editor_pegboard import rope_pull_thread as _rope_pull_thread  # NOQA -- avoid a cycle at import time

        # a release or a cancel: steps of the drag may still be running on the rope pull thread
        if self._active_handler is not None and interaction_type is not _interaction.MouseInteraction.MOVE:
            _rope_pull_thread.THREAD.wait_idle()

        # Escape: close whatever is armed, the rotation gizmo or a drag
        if (
            interaction_type is _interaction.MouseInteraction.CANCEL and
            self._active_handler is not None
        ):
            try:
                self._active_handler.delete()
            finally:
                self._active_handler = None

            return True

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
        """
        Create the drag handler for a press on this selected object.

        This is also the handler a waypoint handle arms (see
        :mod:`harness_designer.objects.mixins.waypoint_handles`).

        :returns: The plain drag of the object's position, locked to X/Z.
        :rtype: :class:`~harness_designer.drag_handlers.base.DragHandlerBase`
        """

        from ...drag_handlers.editor_pegboard import generic as _drag_generic  # NOQA -- avoid a cycle at import time

        return _drag_generic.Generic(self.pegboard.editor, self.parent)

    @_check_types.do
    def _handle_rotation_interaction(
        self, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction,
        clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Pass one mouse event to the armed rotation ring.

        The same shape as ``Base3D._handle_rotation_interaction``, with a single Y
        axis ring: only events that hit the gizmo are consumed, and it is closed by a
        right release (not a press) without motion, so the camera controls keep
        working while it is shown. This gizmo has no torus and its one axis is always
        active, so a left click that misses both protractor bands is a click off: the
        ring closes on the release if nothing moved, and a left drag on open space
        still pans the camera with the ring left up.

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
        """
        Draw the armed drag or rotation handler, if there is one.

        Called by the canvas's selected object rendering, not as a tail call of
        ``render()``, and the handler is not registered as a scene object of its own
        (see ``Base3D.render_handler`` for why). Nothing is drawn for an object
        without geometry.

        :param shaders: Shader program to draw with.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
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
