# © 2025-2026 Kevin G. Schlosser

"""
The 3D view of a seal, its placement start and its context menu.
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np
from PySide6 import QtWidgets

from ...ui.widgets import context_menus as _context_menus
from ...geometry import point as _point
from . import base_3d as _base_3d
from . import menu_ops as _menu_ops
from ...shapes import cylinder as _cylinder
from ...shapes import box as _box
from ...gl import vbo as _vbo
from ...gl import materials as _materials
from ...gl.canvas_base import interaction as _interaction
from ... import config as _config
from ... import color as _color
from ... import utils as _utils
from ... import ocp_ops as _ocp_ops
from ... import check_types as _check_types
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ...ui.editor_3d import editor_3d as _editor_3d
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_seal as _pjt_seal
    from .. import seal as _seal
    from .. import housing as _housing_facade
    from .. import terminal as _terminal_facade
    from .. import cavity as _cavity_facade
    from ... import ui as _ui


Config = _config.Config.editor_3d


@capturable()
class Seal(_base_3d.Base3D):
    """
    The 3D view of a seal.

    The mesh depends on the part's seal category:

    * SWS: A mesh built from the part's length and diameters, pooled under the
           manufacturer and part number.
    * PLUG: The shared unit cylinder scaled to the part's outside diameter and
            length.
    * anything else: The shared unit box scaled to the part's width, height and
                     length.

    The material is rubber in the part's colour, and a 3D model, when the part
    has one, replaces the mesh once it has loaded.

    ``_vbo_id`` is the pool id of the SWS mesh and ``None`` for the other
    categories. It is exposed so the peg board's seal view can look up the same
    pooled buffer and hold its own reference counted handle on it.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_vbo_id', severity=2),
    )

    parent: "_seal.Seal" = None
    db_obj: "_pjt_seal.PJTSeal" = None

    # PooledVBOHandler's own lookup id for the SWS mesh built below (``None``
    # for Plug/box types, which use a plain shared unit primitive instead) --
    # exposed so objects_pegboard.seal.Seal can re-resolve the exact same
    # pooled VBO via PooledVBOHandler(vbo_id) rather than aliasing self._vbo
    # directly, giving it its own properly ref-counted handle on the pool.
    _vbo_id: str | None = None

    @_check_types.do
    def __init__(self, parent: "_seal.Seal", db_obj: "_pjt_seal.PJTSeal"):
        """
        Build the seal's mesh and start loading the part's model.

        :param parent: The seal wrapper object this view belongs to.
        :type parent: :class:`~harness_designer.objects.seal.Seal`

        :param db_obj: The seal's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_seal.PJTSeal`
        """

        with parent.mainframe.editor3d.context:
            self._part = db_obj.part

            model = self._part.model3d
            category = self._part.type.category

            if category == 'SWS':
                vbo_id = self._part.manufacturer.name
                vbo_id += ':' + self._part.part_number
                vbo_id += ':3d'
                self._vbo_id = vbo_id

                length = self._part.length
                o_dia = self._part.o_dia
                scale = _point.Point(1.0, 1.0, 1.0)

                if vbo_id in _vbo.PooledVBOHandler:
                    vbo = _vbo.PooledVBOHandler(vbo_id)
                else:
                    i_dia = self._part.i_dia
                    vertices, faces = _ocp_ops.build_sws_seal_mesh(length, o_dia, i_dia)

                    packed, count = _utils.compute_normals(vertices, faces)
                    vertices = packed[:count * 3].reshape(-1, 3)

                    aabb1, aabb2 = _utils.compute_aabb(vertices)
                    obb = _utils.compute_obb(aabb1, aabb2)
                    aabb = np.array([aabb1.as_float, aabb2.as_float], dtype=np.float32)

                    vbo = _vbo.PooledVBOHandler(vbo_id, packed, count, aabb=aabb, obb=obb)

            elif category == 'PLUG':
                self._vbo_id = None
                vbo = _cylinder.create_vbo()
                length = self._part.length
                o_dia = self._part.o_dia
                scale = _point.Point(o_dia, o_dia, length)
            else:
                self._vbo_id = None
                vbo = _box.create_vbo()
                scale = _point.Point(self._part.width, self._part.height, self._part.length)

            material = _materials.Rubber(self._part.color.ui)
            angle = db_obj.angle3d

            super().__init__(parent, db_obj, vbo, angle, db_obj.position3d, scale, material)

        if model is not None:
            model.load(self._part.manufacturer.name,
                       self._part.part_number, self._set_model)

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the seal is drawn with smooth shading.

        :returns: The row's own setting, or the editor's ``smooth_seals`` default when
                  the row has none.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_seals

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

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame", housing: _Union["_housing_facade.Housing", None] = None,
        terminal: _Union["_terminal_facade.Terminal", None] = None,
        cavity: _Union["_cavity_facade.Cavity", None] = None
    ) -> _Union["_seal.Seal", None]:
        """
        Create a seal and arm the session that places it.

        There are four placement modes (see the module docstring of
        ``add_handlers.editor_3d.seal``), chosen by which target is given:

        * housing: What the user picks in the search dialog decides the session. A
                   PLUG seal snaps to this housing's own empty cavities, an SWS seal
                   to this housing's own seated terminals, and any other category
                   (MAT, ACC) is attached to the housing at once.
        * terminal: An SWS seal placed at once on the terminal's wire position.
        * cavity: A plug seal or dummy pin placed at once in the cavity.
        * none: Free placement. The category decides what is highlighted as a target:
                sealing terminals (SWS), sealing housings (MAT) or empty cavities
                (plugs and dummy pins).

        A housing alone does not branch on a separate ``for_cavity`` flag decided
        before the user has even picked a part, so that this matches the housing
        "Seal" toolbar button (see the "Seal placement design spec" entry in
        TODO.md).

        With a target the part search dialog is always opened, pre-filtered for that
        target; without one the database editor's selection is used first.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param housing: Housing the seal is being added to, or ``None``.
        :type housing: :class:`~harness_designer.objects.housing.Housing` | None

        :param terminal: Terminal the seal is being added to, or ``None``.
        :type terminal: :class:`~harness_designer.objects.terminal.Terminal` | None

        :param cavity: Cavity the seal is being added to, or ``None``.
        :type cavity: :class:`~harness_designer.objects.cavity.Cavity` | None

        :returns: The new wrapper object, or ``None`` when a dialog was cancelled.
        :rtype: :class:`~harness_designer.objects.seal.Seal` | None
        """

        from ...handlers import handler_base as _handler_base
        from ...handlers import seal_handler as _seal_handler
        from ...ui.dialogs import part_search as _part_search
        from ...ui import editor_db as _editor_db
        from ...add_handlers.editor_3d import seal as _add_seal
        from ...database.create_database import seal_types as _seal_types
        from .. import seal as _seal_facade

        canvas = mainframe.editor3d.editor

        if housing is not None:
            # Filtered, not the raw array -- an unset compat_seals column
            # parses to [''] (one blank entry), not [] (see
            # CompatSealsMixin.compat_seals_array's own split(', ')), and
            # an unfiltered [''] passed to SearchParameters.from_part_numbers
            # would seed an exact `part_number = ''` search (matches
            # nothing) instead of from_part_numbers correctly recognizing
            # an empty list and falling back to "show everything".
            compat_pns = [pn for pn in housing.db_obj.part.compat_seals_array if pn]
            initial_params = _part_search.SearchParameters.from_part_numbers(compat_pns)
        elif terminal is not None:
            initial_params = _seal_handler.terminal_seal_search_params(mainframe, terminal)
        elif cavity is not None:
            # Housing's own compat_seals takes priority over the
            # size-based fallback (Terminals and housings alike carry
            # compat_seals; a bare cavity has none of its own).
            g_housing = cavity.db_obj.housing.part
            compat_pns = [pn for pn in g_housing.compat_seals_array if pn]

            if compat_pns:
                initial_params = _part_search.SearchParameters.from_part_numbers(compat_pns)
            else:
                g_cav = cavity.db_obj.part
                max_dim = max(g_cav.width or 0.0, g_cav.height or 0.0)
                initial_params = _add_seal.cavity_plug_search_params(max_dim)
        else:
            initial_params = None

        if housing is None and terminal is None and cavity is None:
            part_id = mainframe.editor_db.editor.seals.GetSelection()
        else:
            part_id = None

        if part_id is None:
            dlg = _part_search.SearchDialog(
                mainframe, _editor_db.SealsPage, mainframe.global_db.seals_table, 'Add Seal',
                initial_params=initial_params)

            if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                part_id = dlg.GetValue()
            else:
                part_id = None

            dlg.deleteLater()

            if part_id is None:
                return None

        ptables = mainframe.project.ptables
        part = ptables.global_db.seals_table[part_id]

        from ...ui.dialogs.dimensions_dialog import ensure_dimensions
        if not ensure_dimensions(mainframe, part, part.part_number):
            return None

        name = f'{part.manufacturer.name} {part.part_number}'
        type_name = part.type.name.lower()
        category = part.type.category
        is_dummy_pin = 'dummy' in type_name

        preview_material = _materials.Plastic(
            _color.Color(*_config.Config.colors.add_object.preview_color))
        highlight_material = _materials.Plastic(
            _color.Color(*_config.Config.colors.add_object.housing_highlight))
        compat_highlight_material = _materials.Plastic(
            _color.Color(*_config.Config.colors.add_object.splice_highlight))
        mismatch_material = _materials.Plastic(
            _color.Color(*_config.Config.colors.add_object.seal_size_mismatch_highlight))

        snap_targets = []

        if housing is not None and category == _seal_types.CATEGORY_PLUG:
            # This housing's own empty cavities -- one already occupied
            # by a terminal is not a valid snap target.
            for cav in housing.cavities:
                if cav.db_obj.terminal is not None:
                    continue

                cav.identify(compat_highlight_material)
                snap_targets.append(cav)

            pos_obj = ptables.pjt_points3d_table.insert(0, 0, 0)
            db_obj = ptables.pjt_seals_table.insert(
                part_id, name, pos_obj.db_id, None, None, None)

        elif housing is not None and category == _seal_types.CATEGORY_SWS:
            # This housing's own terminals that are actually seated in a
            # cavity -- never a bare cavity. Flag (not block) a wire
            # size that doesn't fit this seal's own opening.
            for cav in housing.cavities:
                pjt_terminal = cav.db_obj.terminal
                if pjt_terminal is None:
                    continue

                term_obj = pjt_terminal.get_object()
                if term_obj is None:
                    continue

                if _seal_handler.wire_seal_fit_ok(mainframe, term_obj, part):
                    term_obj.identify(highlight_material)
                else:
                    term_obj.identify(mismatch_material)

                snap_targets.append(term_obj)

            pos_obj = ptables.pjt_points3d_table.insert(0, 0, 0)
            db_obj = ptables.pjt_seals_table.insert(
                part_id, name, pos_obj.db_id, None, None, None)

        elif housing is not None:
            # MAT (or anything else not PLUG/SWS -- e.g. ACC) -- instant,
            # shares the housing's own seal slot point from the start.
            pos_id = housing.db_obj.seal_position3d_id
            db_obj = ptables.pjt_seals_table.insert(
                part_id, name, pos_id, housing.db_obj.db_id, None, None)

            # Peg-board equivalent -- same shared-point .attach(), on
            # position_pegboard/seal_position_pegboard instead. This
            # branch is instant (add_handlers.editor_3d.seal.Seal._finalize
            # skips its own snap-resolution block for an instant session),
            # so this is the only place it can be seeded. Confirmed
            # 2026-09-11 (Kevin).
            housing.db_obj.seal_position_pegboard.attach(db_obj.position_pegboard)

        elif terminal is not None:
            # Mode 2: SWS on terminal -- independent point seeded at the
            # terminal's current back-point coordinates (see
            # handlers.seal_handler's own set_part docstring for why this
            # is never attached/merged to the terminal's own point).
            wire_pos = terminal.db_obj.wire_position3d
            p3d = ptables.pjt_points3d_table.insert(
                float(wire_pos.x), float(wire_pos.y), float(wire_pos.z))
            db_obj = ptables.pjt_seals_table.insert(
                part_id, name, p3d.db_id, None, terminal.db_obj.db_id, None)

            # Peg-board equivalent -- same reasoning as the housing branch
            # above (this mode is also instant).
            wire_pos_pegboard = terminal.db_obj.wire_position_pegboard
            pegboard_position = db_obj.position_pegboard
            pegboard_position += wire_pos_pegboard - pegboard_position

        elif cavity is not None:
            # Mode 3: PLUG or dummy pin on cavity.
            pjt_cavity = cavity.db_obj
            if is_dummy_pin:
                gender = pjt_cavity.housing.part.gender.name.lower()
                if gender == 'male':
                    tx, ty, tz = pjt_cavity.position3d.as_float
                else:
                    tx, ty, tz = _add_seal.cavity_midpoint(pjt_cavity)
            else:
                tx, ty, tz = _add_seal.cavity_midpoint(pjt_cavity)

            p3d = ptables.pjt_points3d_table.insert(tx, ty, tz)
            db_obj = ptables.pjt_seals_table.insert(
                part_id, name, p3d.db_id, None, None, pjt_cavity.db_id)

            # Peg-board equivalent -- same reasoning as the housing branch
            # above (this mode is also instant).
            if is_dummy_pin:
                gender = pjt_cavity.housing.part.gender.name.lower()
                if gender == 'male':
                    px, py, pz = pjt_cavity.position_pegboard.as_float
                else:
                    px, py, pz = _add_seal.cavity_midpoint_pegboard(pjt_cavity)
            else:
                px, py, pz = _add_seal.cavity_midpoint_pegboard(pjt_cavity)

            pegboard_position = db_obj.position_pegboard
            pegboard_position += _point.Point(px, py, pz) - pegboard_position

        else:
            # Mode 4: free interactive -- target type depends on category.
            compat_pns_h = set(part.compat_housings_array)
            compat_pns_t = set(part.compat_terminals_array)
            is_sws = category == _seal_types.CATEGORY_SWS
            is_mat = category == _seal_types.CATEGORY_MAT

            if is_sws:
                for t in mainframe.project.terminals:
                    if not t.db_obj.part.sealing:
                        continue

                    if t.db_obj.part.part_number in compat_pns_t:
                        t.identify(compat_highlight_material)
                    else:
                        t.identify(highlight_material)

                    snap_targets.append(t)

            elif is_mat:
                for h in mainframe.project.housings:
                    if not h.db_obj.part.sealing:
                        continue

                    if h.db_obj.part.part_number in compat_pns_h:
                        h.identify(compat_highlight_material)
                    else:
                        h.identify(highlight_material)

                    snap_targets.append(h)

            else:  # PLUG or dummy pin
                for cav in mainframe.project.cavities:
                    if cav.db_obj.terminal is not None:
                        continue

                    if cav.db_obj.housing.part.part_number in compat_pns_h:
                        cav.identify(compat_highlight_material)
                    else:
                        cav.identify(highlight_material)

                    snap_targets.append(cav)

            pos_obj = ptables.pjt_points3d_table.insert(0, 0, 0)
            db_obj = ptables.pjt_seals_table.insert(
                part_id, name, pos_obj.db_id, None, None, None)

        # Instant == a single already-known target (housing MAT/ACC,
        # a specific terminal, or a specific cavity) -- everything else
        # (housing PLUG/SWS, or Mode 4's free placement) needs the user
        # to hover/click a snap target first.
        is_instant = (
            (housing is not None and category not in
             (_seal_types.CATEGORY_PLUG, _seal_types.CATEGORY_SWS))
            or terminal is not None
            or cavity is not None
        )

        facade = _seal_facade.Seal(mainframe, db_obj)
        facade.identify(preview_material)

        if housing is not None and is_instant:
            _handler_base.HandlerBase.set_angle_from_housing(facade, housing)
        elif terminal is not None:
            pjt_cavity = terminal.db_obj.cavity
            if pjt_cavity is not None:
                _handler_base.HandlerBase.set_angle_from_cavity(facade, pjt_cavity)
        elif cavity is not None:
            _handler_base.HandlerBase.set_angle_from_cavity(facade, cavity.db_obj)

        handler = _add_seal.Seal(
            canvas, facade, housing, terminal, cavity, is_instant, snap_targets, is_dummy_pin)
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
        the session is dropped once it has finished. Otherwise the generic drag and
        rotation handling of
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

        from ...add_handlers.editor_3d import seal as _add_seal  # NOQA -- avoid a cycle at import time

        if isinstance(self._active_handler, _add_seal.Seal):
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
    def get_context_menu(self) -> "SealMenu":
        """
        Build the right click menu for this seal.

        :returns: A new menu bound to this view.
        :rtype: :class:`SealMenu`
        """

        return SealMenu(self.mainframe.editor3d.editor, self)


class SealMenu(QtWidgets.QMenu):
    """
    The right click menu of a seal in the 3D editor.

    Offers the rotate and mirror submenus, then Select, Clone, Delete and
    Properties.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_3d.Editor3DPanel", selected: "Seal"):
        """
        Build the menu entries.

        :param canvas: The 3D editor's canvas panel.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param selected: The seal view the menu was opened on.
        :type selected: :class:`Seal`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        rotate_menu = _context_menus.Rotate3DMenu(canvas, selected.parent)
        self.addMenu(rotate_menu)

        mirror_menu = _context_menus.Mirror3DMenu(canvas, selected.parent)
        self.addMenu(mirror_menu)

        self.addSeparator()
        action = self.addAction('Select')
        action.triggered.connect(self.on_select)

        action = self.addAction('Clone')
        action.triggered.connect(self.on_clone)

        self.addSeparator()
        action = self.addAction('Delete')
        action.triggered.connect(self.on_delete)

        self.addSeparator()
        action = self.addAction('Properties')
        action.triggered.connect(self.on_properties)

    @_check_types.do
    def on_select(self) -> None:
        """
        Make this seal the active selection in all of the editors.
        """

        _menu_ops.select_object(self.selected)

    @_check_types.do
    def on_clone(self) -> None:
        """
        Arm clone mode using this seal as the template.
        """

        _menu_ops.clone_object(self.selected)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this seal from the project.
        """

        _menu_ops.delete_object(self.selected)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Open the properties dialog for this seal.
        """

        _menu_ops.show_properties(self.selected)
