# © 2025-2026 Kevin G. Schlosser

"""
The 3D view of a housing cavity and its context menu.
"""

from typing import TYPE_CHECKING, Union as _Union

import numpy as np

from PySide6 import QtWidgets
from PySide6 import QtCore

from . import base_3d as _base_3d
from . import menu_ops as _menu_ops
from . import cavity_surface as _cavity_surface
from ...shapes import cylinder as _cylinder
from ...shapes import box as _box
from ...gl import materials as _materials
from ...geometry import point as _point
from ... import color as _color
from ... import check_types as _check_types
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ...database.project_db import pjt_cavity as _pjt_cavity
    from .. import cavity as _cavity
    from . import housing as _housing3d
    from ...gl import shaders as _shaders


# the colour a cavity's surfaces are drawn in when nothing else is asked for
_SURFACE_COLOR = (0.85, 0.85, 0.85, 0.35)


@capturable()
class Cavity(_base_3d.Base3D):
    """
    The 3D view of one cavity of a housing.

    The view is a translucent box, or a cylinder for a round terminal, that is
    normally invisible: the housing's own mesh is what is shown, and the shape
    only exists to make the cavity pickable and snappable while a session
    highlights it. A selected cavity instead lights up its surface or marker on
    the housing mesh.

    The selection and overlay state belongs to the cavity; the housing only
    supplies the shared mesh picker and the meshes of the surfaces. Public attributes:

    * surf_idx: Index of the housing mesh surface matched to the terminal side,
                -1 when there is none.
    * wire_surf_idx: Index of the surface matched to the wire side, -1 when there
                     is none.
    * terminal_surf_idxs, wire_surf_idxs: Every mesh surface of each side. A side
      picked by hand in the housing editor can have more than one.
    * wire_surface, terminal_surface: The two
      :class:`~harness_designer.objects.objects_3d.cavity_surface.CavitySurface`
      of the cavity, which are picked and draw the highlights. They have no mesh
      until the housing has matched its model.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('surf_idx', severity=2),
        Attr('wire_surf_idx', severity=2),
        Attr('_terminal_marker', severity=2),
        Attr('_wire_marker', severity=2),
    )

    parent: "_cavity.Cavity" = None
    db_obj: "_pjt_cavity.PJTCavity" = None

    @_check_types.do
    def set_selected(self, state: bool) -> None:
        """
        Select or deselect the cavity; nothing is added to the base behaviour.

        :param state: ``True`` to select, ``False`` to deselect.
        :type state: bool
        """

        super().set_selected(state)

    @property
    @_check_types.do
    def _housing_3d(self) -> _Union["_housing3d.Housing", None]:
        """
        The 3D view of the housing that owns this cavity.

        Resolved on each use (never cached) through the database row's housing. The
        selected overlay and the markers need it every frame: the housing draws them,
        with its own position, angle and scale. Which side to highlight, and whether
        to at all, is this cavity's own state.

        :returns: The housing view, or ``None`` when it can't be resolved.
        :rtype: :class:`~harness_designer.objects.objects_3d.housing.Housing` | None
        """

        housing_pjt = self.db_obj.housing
        housing_obj = housing_pjt.get_object() if housing_pjt is not None else None
        if housing_obj is None:
            return None

        return housing_obj.obj3d

    @_check_types.do
    def identify(self, material: _materials.GLMaterial | None) -> None:
        """
        Highlight, or stop highlighting, the cavity for an add or snap session.

        A cavity's own box or cylinder is invisible by default (``is_visible3d``
        defaults to 0, see ``database.create_database.cavities.pjt_table``).
        ``BaseVar.identify`` only swaps the display material and never touches
        visibility, so a cavity identified by for example
        :meth:`~harness_designer.objects.objects_3d.terminal.Terminal.start_add` used
        to stay invisible. Invisible objects never reach ``camera.objects_in_view``
        (see ``Canvas._draw_scene``), so ``is_in_3dview`` was always false for every
        cavity and the terminal placement's snap pool was always empty. The cavity is
        therefore shown while it carries an override material and hidden again once
        the override is cleared.

        :param material: Highlight material, or ``None`` to clear the highlight.
        :type material: :class:`~harness_designer.gl.materials.GLMaterial` | None
        """

        super().identify(material)
        self.is_visible = material is not None

    @_check_types.do
    def get_context_menu(self) -> "CavityMenu":
        """
        Build the right click menu for this cavity.

        :returns: A new menu bound to this view.
        :rtype: :class:`CavityMenu`
        """

        return CavityMenu(self)

    @_check_types.do
    def __init__(self, parent: "_cavity.Cavity",
                 db_obj: "_pjt_cavity.PJTCavity"):
        """
        Build the cavity's shape from the part and project rows.

        The shape is scaled by the part and placed by the project cavity's own
        position and world space angle.

        :param parent: The cavity wrapper object this view belongs to.
        :type parent: :class:`~harness_designer.objects.cavity.Cavity`

        :param db_obj: The cavity's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`
        """

        with parent.mainframe.editor3d.context:
            self._part = db_obj.part
            scale = db_obj.part.scale
            # Use the global part angle for the Base3D binding (drives _update_angle
            # when the part definition changes). The project-specific world-space
            # angle is stored separately and used for rendering.
            angle = db_obj.angle3d
            position = db_obj.position3d
            material = _materials.Metallic(_color.Color(200, 200, 200, 75))

            if db_obj.part.round_terminal:
                vbo = _cylinder.create_vbo()
            else:
                vbo = _box.create_vbo()

            super().__init__(parent, db_obj, vbo, angle, position, scale, material)
            self.surf_idx: int = -1
            self.wire_surf_idx: int = -1
            self.terminal_surf_idxs: list[int] = []
            self.wire_surf_idxs: list[int] = []
            # a housing model has its wire side toward -Z and its terminal side
            # toward +Z
            self.wire_surface = _cavity_surface.CavitySurface(self, -1.0, _SURFACE_COLOR)
            self.terminal_surface = _cavity_surface.CavitySurface(self, 1.0, _SURFACE_COLOR)
            # Set instead of wire_surf_idx when Cavity.render_wire_marker is
            # True (the wire side has no distinguishable real mesh surface
            # of its own), and/or _terminal_marker when this cavity has no
            # distinguishable recessed mesh surface at all -- both built and
            # owned directly by Housing3D.match_cavity_surfaces(), which
            # still needs the housing's whole mesh to compute them but
            # assigns the result straight onto the cavity they belong to,
            # not a housing-side list.
            self._terminal_marker: _Union["_housing3d._CavityMarker", None] = None
            self._wire_marker: _Union["_housing3d._CavityMarker", None] = None

            # Which side of this cavity the housing's last try_pick_cavity hit
            # landed on -- set by Housing3D.try_pick_cavity,
            # read by CavityMenu to decide whether "Add Wire" belongs on the
            # menu, and by render_selected_overlay below to decide which
            # side to highlight.
            self._selected_is_wire_side: bool = False

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the cavity and its persistent marker decals.

        A marker is the always on visual cue for a cavity with no recessed mesh
        surface of its own (``_terminal_marker``) and/or with a wire side wall shared
        with other cavities (``_wire_marker``). They are drawn whether or not the
        cavity is selected; the highlight colour is the job of
        :meth:`render_selected_overlay`.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        super().render(shaders)

        for surface in (self.terminal_surface, self.wire_surface):
            if surface.is_marker:
                surface.render(shaders)

    @_check_types.do
    def render_selected_overlay(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Highlight the cavity's surface or marker on the housing while selected.

        Driven only by ``is_selected``, so it lights up however the cavity became
        selected (a click on the housing mesh, the object browser or code, which all
        go through ``ObjectBase.set_selected``).

        ``Base3D.render_selected_overlay`` is deliberately not called: it draws an
        AABB / OBB wireframe gated on ``is_visible``, which is wrong here, since the
        cavity's own shape is invisible by design (see :meth:`identify`), so that
        guard would always suppress it.

        The side that is highlighted is the one that was relevant to how the cavity
        got selected (``_selected_is_wire_side``, set by the housing's surface pick),
        falling back to the terminal side.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        if not self.is_selected:
            return

        housing_3d = self._housing_3d
        if housing_3d is None:
            return

        picker = housing_3d._picker  # NOQA
        if picker is None:
            return

        r, g, b, a = picker.overlay_color
        color = (r / 255.0, g / 255.0, b / 255.0, a / 255.0)

        if self._selected_is_wire_side and self.wire_surface.has_mesh:
            self.wire_surface.render(shaders, color)
            return

        self.terminal_surface.render(shaders, color)

    @_check_types.do
    def wire_surface_center(self) -> _point.Point | None:
        """
        Work out where the wire leaves the housing for this cavity.

        This is the world space centre of the cavity's wire side mesh surface, or of
        its synthetic wire marker for a cavity that shares its wire side wall with
        others. It is the real mesh location of the wire exit, so it is better than
        any geometric approximation whenever it is available. The centre is the mean
        of all triangle corner positions (the same as the surface matching uses), not
        an area weighted centroid.

        :returns: The centre, or ``None`` when the housing has no picker yet or the
                  surface matching found nothing for this cavity; callers then fall
                  back to a geometric approximation.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        housing_3d = self._housing_3d
        if housing_3d is None:
            return None

        picker = housing_3d._picker  # NOQA
        if picker is None:
            return None

        if 0 <= self.wire_surf_idx < len(picker.surfaces):
            surf = picker.surfaces[self.wire_surf_idx]
            verts = picker.vertices
            rot = picker.rot_mat
            scale = picker.scale_arr
            pos = picker.pos_arr

            tri_arr = np.asarray(surf.tri_indices, dtype=np.int64)
            idx = (tri_arr[:, None] * 3 + np.arange(3, dtype=np.int64)).ravel()
            positions = (verts[idx] * scale) @ rot + pos
            center = positions.mean(axis=0)
            return _point.Point(float(center[0]), float(center[1]), float(center[2]))

        if self._wire_marker is not None:
            rot = picker.rot_mat
            scale = picker.scale_arr
            pos = picker.pos_arr

            positions = (self._wire_marker.local_verts.astype(np.float64) * scale) @ rot + pos
            center = positions.mean(axis=0)
            return _point.Point(float(center[0]), float(center[1]), float(center[2]))

        return None
    #
    # @_check_types.do
    # def _update_position(self, position: _point.Point):
    #     accessory = self.db_obj.terminal or self.db_obj.seal
    #     if accessory is not None:
    #         delta = position - self._o_position
    #         pos = accessory.position3d
    #         pos += delta
    #
    #     super()._update_position(position)

    @property
    @_check_types.do
    def seal_position(self) -> _point.Point:
        """
        The position a seal in this cavity goes to.

        :returns: The cavity's own 3D position point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self.db_obj.position3d


class CavityMenu(QtWidgets.QMenu):
    """
    The right click menu of a cavity in the 3D editor.

    Used for the cavity object itself and for a highlighted wire side plane, which
    also offers Add Wire.
    """

    @_check_types.do
    def __init__(self, cavity_3d: Cavity):
        """
        Build the menu entries from what the cavity currently holds.

        A cavity holds either a terminal or a plug seal, never both, and a seated
        terminal may carry a wire seal. Entries that do not apply are disabled.

        :param cavity_3d: The cavity view the menu was opened on. A cavity view
                          always has a project cavity row, so its ``db_obj`` is used
                          directly.
        :type cavity_3d: :class:`Cavity`
        """

        QtWidgets.QMenu.__init__(self)
        self._cavity_3d = cavity_3d

        pjt_cavity = cavity_3d.db_obj
        has_terminal = pjt_cavity.terminal is not None

        # A cavity holds a terminal XOR a cavity-level (plug) seal, never
        # both -- pjt_cavity.seal only ever finds a seal linked via
        # cavity_id. Once a terminal is seated, any seal on it (a wire
        # seal) is linked via terminal_id instead, invisible to
        # pjt_cavity.seal -- must go through pjt_cavity.terminal.seal to
        # see it. See PJTHousing._update_angle3d for the same distinction.
        if has_terminal:
            has_seal = pjt_cavity.terminal.seal is not None
        else:
            has_seal = pjt_cavity.seal is not None

        if has_terminal:
            action = self.addAction('Edit Terminal')
            action.triggered.connect(self.on_edit_terminal)
        else:
            action = self.addAction('Add Terminal')
            action.setEnabled(not has_seal)
            action.triggered.connect(self.on_add_terminal)

        # Deleting a terminal also deletes its wire seal (see
        # objects.terminal.Terminal.delete) and dangles any attached wires.
        action = self.addAction('Delete Terminal')
        action.setEnabled(has_terminal)
        action.triggered.connect(self.on_delete_terminal)

        # Single "Add Seal" covers both a cavity plug seal (no terminal
        # present) and a wire seal on the terminal (terminal present) --
        # on_add_seal decides which; grayed out once one is already
        # attached rather than switching to a separate "Edit" action.
        action = self.addAction('Add Seal')
        action.setEnabled(not has_seal)
        action.triggered.connect(self.on_add_seal)

        # Same plug-vs-wire seal split as on_add_seal (see has_seal above).
        action = self.addAction('Delete Seal')
        action.setEnabled(has_seal)
        action.triggered.connect(self.on_delete_seal)

        if cavity_3d._selected_is_wire_side:  # NOQA
            action = self.addAction('Add Wire')
            action.setEnabled(has_terminal)
            action.triggered.connect(self.on_add_wire)

        self.addSeparator()
        action = self.addAction('Select')
        action.triggered.connect(self.on_select)

        self.addSeparator()
        action = self.addAction('Properties')
        action.triggered.connect(self.on_properties)

    @_check_types.do
    def on_add_terminal(self) -> None:
        """
        Add a terminal into this cavity.
        """

        from . import terminal as _terminal_3d

        mainframe = self._cavity_3d.mainframe
        housing_wrapper = self._cavity_3d.db_obj.housing.get_object()
        cavity_obj = self._cavity_3d.parent

        # start_add's own Mode 1 (housing AND cavity given) finalizes
        # synchronously and never arms an interactive session -- still
        # deferred past the menu closing since it may open a modal
        # part-search dialog, same reasoning menu_ops.run_attached_handler
        # exists for.
        @_check_types.do
        def _do() -> None:
            """
            Run the terminal's placement start for this cavity.

            With both the housing and the cavity given it finishes at once without an
            interactive session. It is deferred past the menu closing because it may open
            a modal part search dialog.
            """

            _terminal_3d.Terminal.start_add(
                mainframe, housing=housing_wrapper, cavity=cavity_obj)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_seal(self) -> None:
        """
        Add a seal to the cavity.

        With a terminal seated this is a wire seal on the terminal, asking for
        confirmation first when the catalog does not mark the terminal as sealable
        (scraped catalog data is not reliable enough to block it outright).
        Otherwise it is a plug seal in the cavity itself.
        """

        from . import seal as _seal_3d

        mainframe = self._cavity_3d.mainframe
        terminal_db = self._cavity_3d.db_obj.terminal

        if terminal_db is None:
            cavity_obj = self._cavity_3d.parent

            @_check_types.do
            def _do() -> None:
                """
                Run the seal's placement start for this cavity.
                """

                _seal_3d.Seal.start_add(mainframe, cavity=cavity_obj)

            QtCore.QTimer.singleShot(0, _do)
            return

        terminal_obj = terminal_db.get_object()
        if terminal_obj is None:
            return

        if not terminal_db.part.sealing:
            # Manufacturer-scraped catalog data isn't reliable enough to
            # block a wire seal outright just because this terminal's own
            # "sealing" field came back 0/unset -- confirm with the user
            # instead of silently trusting or silently ignoring it.
            res = QtWidgets.QMessageBox.question(
                mainframe,
                'Add Wire Seal',
                f'"{terminal_db.part.part_number}" is not marked as a '
                f'sealable terminal in the parts catalog. Add a wire '
                f'seal to it anyway?')

            if res != QtWidgets.QMessageBox.StandardButton.Yes:
                return

        @_check_types.do
        def _do() -> None:
            """
            Run the seal's placement start for the seated terminal.
            """

            _seal_3d.Seal.start_add(mainframe, terminal=terminal_obj)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_delete_terminal(self) -> None:
        """
        Delete the terminal seated in this cavity, and its wire seal.
        """

        @_check_types.do
        def _do() -> None:
            """
            Delete the seated terminal's wrapper object, if there is one.
            """

            terminal_db = self._cavity_3d.db_obj.terminal
            if terminal_db is None:
                return

            terminal_obj = terminal_db.get_object()
            if terminal_obj is None:
                return

            terminal_obj.delete()

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_delete_seal(self) -> None:
        """
        Delete the seal in this cavity.

        That is the wire seal on the seated terminal if there is one, otherwise the
        cavity's plug seal.
        """

        @_check_types.do
        def _do() -> None:
            """
            Delete the seal's wrapper object, if there is one.
            """

            pjt_cavity = self._cavity_3d.db_obj
            terminal_db = pjt_cavity.terminal

            if terminal_db is not None:
                seal_db = terminal_db.seal
            else:
                seal_db = pjt_cavity.seal

            if seal_db is None:
                return

            seal_obj = seal_db.get_object()
            if seal_obj is None:
                return

            seal_obj.delete()

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_wire(self) -> None:
        """
        Start placing a wire from the terminal in this cavity.
        """

        from . import wire as _wire_3d

        terminal_db = self._cavity_3d.db_obj.terminal
        if terminal_db is None:
            return
        terminal_obj = terminal_db.get_object()
        if terminal_obj is None:
            return

        mainframe = self._cavity_3d.mainframe

        @_check_types.do
        def _do() -> None:
            """
            Run the wire's placement start for the terminal.
            """

            _wire_3d.Wire.start_add(mainframe, terminal=terminal_obj)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_edit_terminal(self) -> None:
        """
        Open the properties dialog for the terminal in this cavity.
        """

        @_check_types.do
        def _do() -> None:
            """
            Show the seated terminal's properties, if it has a 3D view.
            """

            terminal_db = self._cavity_3d.db_obj.terminal
            if terminal_db is None:
                return
            parent = terminal_db.get_object()
            if parent is None or parent.obj3d is None:
                return
            _menu_ops.show_properties(parent.obj3d)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_select(self) -> None:
        """
        Make this cavity the active selection in all of the editors.
        """

        _menu_ops.select_object(self._cavity_3d)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Open the properties dialog for this cavity.
        """

        _menu_ops.show_properties(self._cavity_3d)
