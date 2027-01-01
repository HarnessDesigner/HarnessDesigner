# © 2025-2026 Kevin G. Schlosser

"""
Peg board view of a housing and its context menu.
"""

from typing import TYPE_CHECKING, Union as _Union


from PySide6 import QtWidgets

from . import base_pegboard as _base_pegboard
# from ...gl.canvas_pegboard import flatten as _flatten
# from ...gl.canvas_pegboard import table_rows as _table_rows
from ...shapes import box as _box
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ...geometry import point as _point
from ... import check_types as _check_types
from ... import config as _config
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ...ui.editor_pegboard import editor_pegboard as _editor_pegboard
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_housing as _pjt_housing
    from .. import housing as _housing
    from ...database.global_db import model3d as _model3d
    from ... import ui as _ui


Config = _config.Config.editor_pegboard


@capturable()
class Housing(_base_pegboard.BasePegboard):
    """
    Peg board view of a housing.

    A housing is one of the anchors wires and bundles attach to. It is drawn as a
    box of the housing's size until its 3D model has loaded, then with that
    model. Its position and angle are the peg board ones, its scale is the shared
    ``db_obj.scale3d`` and its material is its own, built from the part's color.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_model', severity=2),
    )

    db_obj: "_pjt_housing.PJTHousing"

    @_check_types.do
    def __init__(self, parent: "_housing.Housing",
                 db_obj: "_pjt_housing.PJTHousing"):
        """
        Build the view with a placeholder box and start loading the real model.

        Scale and material are never borrowed from ``obj3d``: those are another
        view's live objects, and sharing them would couple the two views.

        :param parent: Wrapper object that owns this view.
        :type parent: :class:`~harness_designer.objects.housing.Housing`

        :param db_obj: Project database row of the housing.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_housing.PJTHousing`
        """

        self._part = db_obj.part
        self._model = self._part.model3d

        # Placeholder-then-real-model lifecycle, same as Base3D itself
        # (objects.objects_3d.housing.Housing.__init__): a unit box, scaled
        # to the housing's own real width/height/length -- swapped for the
        # real mesh once model.load()'s callback fires (_set_model) --
        # never vbo=None, which would leave position/angle/scale/material
        # unset entirely (see BasePegboard.__init__'s vbo-is-None branch).
        #
        # scale/material are built fresh here, never borrowed from
        # obj3d -- obj3d's own Scale/GLMaterial instances are that OTHER
        # view's own live, mutable objects; sharing them would silently
        # couple this view's rendering to whatever the 3D editor happens
        # to do to its own copies. scale comes straight from the database
        # (db_obj.scale3d, the one shared physical size -- there is no
        # separate scale_pegboard, unlike position/angle); material is
        # rebuilt from the catalog part's own color, mirroring
        # objects_3d.housing.Housing.__init__'s own construction exactly.
        with parent.mainframe.editor_pegboard.context:
            vbo = _box.create_vbo()

            super().__init__(
                parent, db_obj,
                vbo=vbo,
                angle=db_obj.angle_pegboard,
                position=db_obj.position_pegboard,
                scale=db_obj.scale3d,
                material=_materials.Plastic(self._part.color.ui),
            )

        # Identity key for gl.canvas_pegboard's bundle-graph matching
        # (Canvas builds {anchor.point3d_id: anchor} to resolve which live
        # anchor a bundle chain's start/stop point3d_id claims) -- keyed
        # by this housing's own peg-board point, not its 3D one, so it
        # actually matches what PJTBundle/PJTWire's own
        # start_position_pegboard_id/stop_position_pegboard_id reference.
        self.point3d_id = db_obj.position_pegboard_id

        if self._model is not None:
            self._model.load(
                self._part.manufacturer.name, self._part.part_number, self._set_model)

    @_check_types.do
    def load_model(self, model: "_model3d.Model3D") -> None:
        """
        Show a model that the part did not have when this view was made.

        :param model: The part's model.
        :type model: :class:`~harness_designer.database.global_db.model3d.Model3D`
        """

        self._model = model
        model.load(self._part.manufacturer.name, self._part.part_number, self._set_model)

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame", mouse_pos: _point.Point | None = None
    ) -> _Union["_housing.Housing", None]:
        """
        Start adding a housing on the peg board with a single click placement.

        The part is the one selected in the database editor, else one picked in a
        search dialog. The housing is inserted into the project and an add handler is
        made active. Its peg board point is created the first time it is read.

        :param mainframe: Application main window.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param mouse_pos: Screen position to place it at straight away (the click of
                          the empty space context menu). When None it follows the
                          cursor.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point` | None

        :returns: Wrapper object of the new housing, or None when the part dialog was
                  cancelled.
        :rtype: :class:`~harness_designer.objects.housing.Housing` | None
        """

        canvas = mainframe.editor_pegboard.editor

        part_id = mainframe.editor_db.editor.housings.GetSelection()

        if part_id is None:
            from ...ui.dialogs import part_search as _part_search
            from ...ui import editor_db as _editor_db

            dlg = _part_search.SearchDialog(
                mainframe, _editor_db.HousingsPage, mainframe.global_db.housings_table,
                'Add Housing')

            if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                part_id = dlg.GetValue()
            else:
                part_id = None

            dlg.deleteLater()

            if part_id is None:
                return None

        from .. import housing as _housing_facade

        ptables = mainframe.project.ptables
        part = mainframe.project.gtables.housings_table[part_id]
        name = f'{part.manufacturer.name} {part.part_number}'
        position = ptables.pjt_points3d_table.insert(0, 0, 0)

        db_obj = ptables.pjt_housings_table.insert(part_id, name, position.db_id)
        facade = _housing_facade.Housing(mainframe, db_obj)

        from ...add_handlers.editor_pegboard import housing as _add_housing
        from ...add_handlers import base as _add_base

        handler = _add_housing.Housing(canvas, facade)
        facade.objpegboard._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.objpegboard

        # *mouse_pos* (the empty-space context menu's own click) places it
        # right there instead of leaving it following the cursor.
        if mouse_pos is not None:
            _add_base.click_at(canvas, facade.objpegboard, mouse_pos)

        return facade

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point | None, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Pass mouse input to an active add session, else to the base class.

        A finished add handler is released. The handler is held in a local because a
        CANCEL can delete this object's facade, which clears ``_active_handler``
        before the call returns.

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

        from ...add_handlers.editor_pegboard import housing as _add_housing  # NOQA -- avoid a cycle at import time

        if isinstance(self._active_handler, _add_housing.Housing):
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

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the housing is drawn smooth shaded.

        Falls back to the peg board editor's ``smooth_housings`` setting when the row
        has no value of its own.

        :returns: True for smooth shading.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_housings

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
    def get_context_menu(self) -> "HousingMenu":
        """
        Build the right click menu for this housing.

        :returns: New menu for this housing.
        :rtype: :class:`HousingMenu`
        """

        return HousingMenu(self.pegboard.editor, self)


class HousingMenu(QtWidgets.QMenu):
    """
    Right click menu of a housing on the peg board.

    Offers Show Table, Select, Delete and Properties.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_pegboard.EditorPegboardPanel", selected: "Housing"):
        """
        Build the menu actions.

        Show Table is disabled while the table is already shown.

        :param canvas: Peg board canvas the menu is shown on.
        :type canvas: :class:`~harness_designer.ui.editor_pegboard.editor_pegboard.EditorPegboardPanel`

        :param selected: Housing view the menu acts on.
        :type selected: :class:`Housing`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        action = self.addAction('Show Table')
        action.setEnabled(not self.selected.has_visible_table())
        action.triggered.connect(self.on_show_table)

        self.addSeparator()
        action = self.addAction('Select')
        action.triggered.connect(self.on_select)

        self.addSeparator()
        action = self.addAction('Delete')
        action.triggered.connect(self.on_delete)

        self.addSeparator()
        action = self.addAction('Properties')
        action.triggered.connect(self.on_properties)

    @_check_types.do
    def on_show_table(self) -> None:
        """
        Show this housing's wire table, creating it the first time.
        """

        self.selected.show_table()

    @_check_types.do
    def on_select(self) -> None:
        """
        Make this housing the active selection.
        """

        from ...objects.objects_3d import menu_ops as _menu_ops
        _menu_ops.select_object_for_object(self.selected.parent.mainframe, self.selected.parent)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this housing from the project.
        """

        from ...objects.objects_3d import menu_ops as _menu_ops
        _menu_ops.delete_object(self.selected)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Show this housing's properties in the object editor.
        """

        from ...objects.objects_3d import menu_ops as _menu_ops
        _menu_ops.show_properties_for_object(self.selected.parent.mainframe, self.selected.parent)