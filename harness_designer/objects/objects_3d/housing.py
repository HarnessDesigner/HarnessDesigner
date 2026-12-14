# © 2025-2026 Kevin G. Schlosser

"""
The 3D view of a connector housing and its context menu.

Besides drawing the housing, this works out which surfaces of its mesh belong
to which cavity, builds stand-in markers where there is no distinct surface,
picks cavities with a ray and draws the highlight decals on the mesh.
"""

from typing import TYPE_CHECKING, Union as _Union
from dataclasses import dataclass

import numpy as np
from PySide6 import QtWidgets
from PySide6 import QtCore
from OpenGL import GL

from ...ui.widgets import context_menus as _context_menus
from ...geometry import point as _point
from ...geometry import angle as _angle
from ...ui.dialogs import housing_editor as _housing_editor
from ...ui.widgets import float_ctrl as _float_ctrl
from ...ui.dialogs import error as _error_dialog
from . import base_3d as _base_3d
from . import menu_ops as _menu_ops
from ...gl.canvas_base import interaction as _interaction
from ...shapes import box as _box
from ...utils import mesh_surface_picker as _mesh_surface_picker
from ...gl import materials as _materials
from ...gl import vbo as _vbo
from ... import color as _color
from ... import config as _config

from ... import debug as _debug
from ... import check_types as _check_types
from ... import task_threads as _task_threads
from ...crash_dump import Attr, capturable, dump_property

if TYPE_CHECKING:
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_housing as _pjt_housing
    from ...database.global_db import model3d as _model3d
    from . import cavity as _cavity3d
    from .. import housing as _housing
    from ... import ui as _ui
    from ...gl import shaders as _shaders


Config = _config.Config.editor_3d


@dataclass
class _CavityMarker:
    """
    A decal standing in for a cavity face with no mesh surface of its own.

    A circle or rectangle used for single plane housings. Its position, direction
    and size come from the cavity's stored OBB, and all vectors are in the
    housing's local mesh space (the frame ``MeshSurfacePicker.vertices`` uses).

    The attributes are:

    * cavity_3d: The cavity view the marker belongs to.
    * kind: ``'circle'`` or ``'rect'``.
    * normal: Unit normal of the decal's plane.
    * u: Unit vector across the decal.
    * v: Unit vector along the decal's other side.
    * center: Centre of the decal.
    * half_w: Half the width; for a circle the radius.
    * half_h: Half the height.
    * local_verts: ``(3N, 3)`` float32 triangle soup in local space.
    * side: ``'terminal'`` or ``'wire'``, the face this stands in for.
    """

    cavity_3d: "_cavity3d.Cavity"
    kind: str                # 'circle' | 'rect'
    normal: np.ndarray
    u: np.ndarray
    v: np.ndarray
    center: np.ndarray
    half_w: float
    half_h: float
    local_verts: np.ndarray  # (3N, 3) float32 triangle soup, local space
    side: str                # 'terminal' | 'wire' -- which face this stands in for


@_check_types.do
def _build_marker_local_verts(
    kind: str, center: np.ndarray, u: np.ndarray, v: np.ndarray,
    half_w: float, half_h: float, segments: int = 24,
) -> np.ndarray:
    """
    Build the triangle soup of a marker decal.

    The result is in the same local space as the OBB the values were derived from.
    Winding does not matter, since the decals are drawn unlit.

    :param kind: ``'circle'`` for a fan of triangles, anything else for a
                 rectangle.
    :type kind: str

    :param center: Centre of the decal.
    :type center: :class:`numpy.ndarray`

    :param u: Unit vector across the decal.
    :type u: :class:`numpy.ndarray`

    :param v: Unit vector along the decal's other side.
    :type v: :class:`numpy.ndarray`

    :param half_w: Half the width; for a circle the radius.
    :type half_w: float

    :param half_h: Half the height, not used for a circle.
    :type half_h: float

    :param segments: Number of triangles a circle is made of.
    :type segments: int

    :returns: ``(3N, 3)`` float32 array of triangle corners.
    :rtype: :class:`numpy.ndarray`
    """

    if kind == 'circle':
        r = half_w  # half_w == half_h for round cavities
        angles = np.linspace(0.0, 2.0 * np.pi, segments, endpoint=False)
        ring = [center + r * (np.cos(a) * u + np.sin(a) * v) for a in angles]
        verts = []
        for i in range(segments):
            j = (i + 1) % segments
            verts.extend([center, ring[i], ring[j]])
        return np.array(verts, dtype=np.float32)

    c0 = center - half_w * u - half_h * v
    c1 = center + half_w * u - half_h * v
    c2 = center + half_w * u + half_h * v
    c3 = center - half_w * u + half_h * v
    return np.array([c0, c1, c2, c0, c2, c3], dtype=np.float32)


@capturable()
class Housing(_base_3d.Base3D):
    """
    The 3D view of a connector housing.

    The housing starts out as a box of the part's width, height and length in the
    part's colour; when the part has a 3D model, the model is loaded and replaces
    the box. A part with a zero dimension makes the user enter the dimensions
    first.

    The view owns the ray picker over its mesh, which every one of its cavities
    shares. Each cavity's selection, overlay and marker state lives on the cavity
    view itself (see ``objects_3d/cavity.py``); ``_surf_to_cavity`` is only a
    derived surface index to cavity lookup used to send a ray hit to the right
    cavity, rebuilt on every :meth:`match_cavity_surfaces` pass and never treated
    as selection state.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_picker', severity=2),
        Attr('_surf_to_cavity', severity=2),
    )

    parent: "_housing.Housing" = None
    db_obj: "_pjt_housing.PJTHousing" = None

    @_check_types.do
    def __init__(self, parent: "_housing.Housing",
                 db_obj: "_pjt_housing.PJTHousing"):
        """
        Build the placeholder box, the surface picker and start loading the model.

        It also sets up the caches of the overlay decals. The decals are redrawn every
        frame (persistent cavity markers, every seated terminal's overlay), and this
        housing's ``render()`` runs more than once per frame while selected (see the
        deferred colour and depth only passes of ``CanvasBase._draw_scene`` for a
        selected translucent object), so recomputing and uploading on every call made
        camera movement stutter visibly:

        * _overlay_vbos: One persistent vertex buffer per decal, keyed by
                         ``('surf', surf_idx)`` or ``('marker', id(marker))``.
        * _overlay_positions: The exact positions array last drawn for each key, kept
                              alive so that an ``is`` check can skip the normal, pack
                              and upload work when the same array comes back.
        * _overlay_geom_cache: Set up for transformed decal geometry; nothing
                               currently stores anything in it.

        :param parent: The housing wrapper object this view belongs to.
        :type parent: :class:`~harness_designer.objects.housing.Housing`

        :param db_obj: The housing's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_housing.PJTHousing`
        """

        with parent.mainframe.editor3d.context:
            self._part = db_obj.part

            model = self._part.model3d

            vbo = _box.create_vbo()

            width = self._part.width
            height = self._part.height
            length = self._part.length

            if 0.0 in (length, width, height):
                length, width, height = _task_threads.run_on_main(
                    self._ask_dimensions, parent.mainframe, db_obj, length, width, height)

            scale = _point.Point(width, height, length)
            material = _materials.Plastic(self._part.color.ui)
            angle = db_obj.angle3d

            super().__init__(parent, db_obj, vbo, angle, db_obj.position3d, scale, material)

        canvas3d = parent.mainframe.editor3d.editor
        self._picker = _mesh_surface_picker.MeshSurfacePicker(self, canvas3d)
        # Thin, derived surf_idx -> Cavity3D lookup used only to dispatch a
        # ray-cast hit to the right cavity (on_surface_selected/
        # try_pick_cavity below) -- rebuilt from scratch on every
        # match_cavity_surfaces() pass, never treated as authoritative
        # selection state. Each cavity's own selection/overlay/marker state
        # lives on the Cavity3D itself (see objects_3d/cavity.py) -- driven
        # by the same generic is_selected/render_selected_overlay()
        # mechanism every other object type already uses, not by a
        # housing-side side-channel.
        self._surf_to_cavity: dict = {}
        # One persistent VBO per decal drawn by _draw_overlay_faces (keyed
        # by ('surf', surf_idx) / ('marker', marker_idx)) -- these decals
        # redraw every single frame (persistent cavity markers, every
        # seated terminal's overlay), and this housing's own render() runs
        # more than once per frame while selected (see
        # canvas_base.CanvasBase._draw_scene's deferred color + depth-only
        # passes for a selected translucent object), so a naive
        # recompute-and-reupload on every call made camera movement
        # visibly stutter with any cavities/terminals selected. Two
        # caches keep repeat calls (same frame's extra render() pass, or a
        # later frame where only the camera -- not this housing -- moved)
        # cheap:
        # - _overlay_positions[key]: the exact positions_world array
        #   object last drawn for this key, kept alive so an `is` check
        #   in _draw_overlay_faces can skip the normal/pack/GPU-upload
        #   work entirely when the caller hands back the same object.
        # - _overlay_geom_cache[key]: (transform_stamp, positions_world) --
        #   lets render_surface_overlay/render_marker_overlay skip
        #   re-gathering + re-transforming a decal's own local vertices (an
        #   indexed-array times a matrix, done fresh every call previously)
        #   whenever this housing's own rotation/scale/position haven't
        #   changed since. See _overlay_transform_stamp.
        self._overlay_vbos: dict = {}
        self._overlay_positions: dict = {}
        self._overlay_geom_cache: dict = {}

        if model is not None:
            model.load(self._part.manufacturer.name,
                       self._part.part_number, self._set_model)

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the housing is drawn with smooth shading.

        :returns: The row's own setting, or the editor's ``smooth_housings`` default when
                  the row has none.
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

    @property
    @dump_property(severity=2)
    @_check_types.do
    def cavities(self) -> list["_cavity3d.Cavity"]:
        """
        The 3D views of this housing's cavities.

        :returns: One view per cavity that has a 3D view.
        :rtype: list[:class:`~harness_designer.objects.objects_3d.cavity.Cavity`]
        """

        return [c.obj3d for c in self.parent.cavities
                if c is not None and c.obj3d is not None]

    @_check_types.do
    def _set_model(self, model: "_model3d.Model3D") -> None:
        """
        Take over a loaded model and match the cavities to its surfaces.

        This callback runs from the background model download dispatch
        (``process.manager``), which never acquires a GL context before calling it,
        unlike ``__init__``, which already works inside one.

        For a part that has no cavities yet the housing editor is opened first, to
        create them, and the project cavity rows that could not be made at insert time
        (the model was still downloading then) are backfilled.

        The context is deliberately not held across that dialog:
        ``HousingEditorDialog`` has its own preview canvas with its own context, which
        repaints throughout the modal loop and takes the thread's current context away
        every time. Everything inside the dialog acquires its own context before
        touching GL, so only the parts directly in this method need one.
        ``match_cavity_surfaces`` does, since this callback has no context current.

        :param model: The loaded catalog 3D model.
        :type model: :class:`~harness_designer.database.global_db.model3d.Model3D`
        """

        # This callback runs from the background model-download dispatch
        # (process.manager), which never acquires a GL context before
        # calling it -- unlike the normal __init__ path, which already
        # wraps its own dialog/VBO work in a `with context:` block.
        #
        # Deliberately NOT held across dlg.exec() below: HousingEditorDialog
        # has its own embedded 3D preview canvas with its own separate
        # GLContext (dialog.context), which repaints throughout dlg.exec()'s
        # modal event loop -- every such repaint calls makeCurrent() on THAT
        # context, silently stealing thread-current-ness away from whatever
        # this method holds. Everything inside the dialog already correctly
        # acquires its own context immediately before touching GL (see
        # cavity_obj.py/accessory_obj.py/housing_obj.py) -- only the parts
        # directly in this method need their own `with`.
        mainframe_ctx = self.parent.mainframe.editor3d.context

        for cavity in self._part.cavities:
            if cavity is not None:
                break
        else:
            _task_threads.run_on_main(self._edit_new_part, mainframe_ctx)

            # The dialog is what just created the global cavities for this
            # catalog part (none existed yet). This housing's own pjt_cavity
            # rows never got created at insert time (the model was still
            # downloading then), so backfill them now that the global
            # cavities finally exist.
            self.db_obj.update_cavities()

        # super()._set_model() already wraps its own VBO work in
        # `with ... .context:` internally -- no outer wrap needed here.
        super()._set_model(model)

        # match_cavity_surfaces' own caller in handlers.housing_handler
        # (AddHousingHandler.release_capture) runs from a mouse-click event
        # on the editor3d canvas, which already has a context implicitly
        # current -- this callback doesn't, hence the `with` here.
        with mainframe_ctx:
            self.match_cavity_surfaces()

    @_check_types.do
    def _edit_new_part(self, mainframe_ctx) -> None:
        """
        Show the housing editor for a catalog part that has no cavities yet.

        Runs on the main thread.

        :param mainframe_ctx: GL context of the 3D editor, held while the dialog is
                              built.
        :type mainframe_ctx: :class:`~harness_designer.gl.context.GLContext`
        """

        from ...ui.dialogs import housing_editor

        with mainframe_ctx:
            dlg = housing_editor.HousingEditorDialog(self.parent.mainframe)
            dlg.SetValue(self._part)

        dlg.exec()
        dlg.deleteLater()

    @property
    @_check_types.do
    def seal_position(self) -> _point.Point:
        """
        The position a seal on the housing goes to.

        :returns: The row's 3D seal position point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self.db_obj.seal_position3d

    @_check_types.do
    def _build_wire_marker(self, cavity_3d: "_cavity3d.Cavity") -> None:
        """
        Build a cavity's synthetic wire side marker.

        It is the click target for a wire side wall the cavity shares with others.
        Its shape and direction come from the back face of the cavity's OBB (corners 0
        to 3; 4 to 7 are the terminal face, see ``Cavity3D.apply_analysis``). That
        face sits where the cavity's length ends, which is short of the wall whenever
        the length slider was under 100%, so when the stored wire surface is known the
        face is projected along the cavity axis onto that surface's plane, and the
        marker then lies on the wall the wire actually leaves through.

        Nothing is built for a cavity with no OBB or a degenerate face.

        :param cavity_3d: Cavity whose ``_wire_marker`` is set.
        :type cavity_3d: :class:`~harness_designer.objects.objects_3d.cavity.Cavity`
        """

        part = cavity_3d.db_obj.part
        obb = part.obb
        if obb is None:
            return

        obb_f = obb.astype(np.float64)
        c0, c1, c2, c3 = obb_f[0], obb_f[1], obb_f[2], obb_f[3]
        u_vec = c2 - c0
        v_vec = c1 - c0
        half_w = float(np.linalg.norm(u_vec)) / 2.0
        half_h = float(np.linalg.norm(v_vec)) / 2.0
        if half_w < 1e-9 or half_h < 1e-9:
            return

        u_dir = u_vec / (half_w * 2.0)
        v_dir = v_vec / (half_h * 2.0)
        normal = np.cross(u_dir, v_dir)
        n_norm = np.linalg.norm(normal)
        if n_norm < 1e-9:
            return
        normal /= n_norm
        center = (c0 + c1 + c2 + c3) / 4.0

        surfaces = self._picker.surfaces
        wire_idxs = [i for i in part.wire_surf_indices if 0 <= i < len(surfaces)]
        if wire_idxs:
            axis = obb_f[4:].mean(axis=0) - center
            axis_len = float(np.linalg.norm(axis))
            surf = surfaces[wire_idxs[0]]
            surf_normal = np.asarray(surf.normal, dtype=np.float64)
            axis_dot = float(axis @ surf_normal)

            # Skip when the cavity axis runs (nearly) parallel to the wall --
            # there's no meaningful intersection to project onto.
            if axis_len > 1e-9 and abs(axis_dot) > 1e-6 * axis_len:
                verts = self._picker.vertices
                tri_arr = np.asarray(surf.tri_indices, dtype=np.int64)
                idx = (tri_arr[:, None] * 3 + np.arange(3, dtype=np.int64)).ravel()
                wall_point = verts[idx].mean(axis=0)
                t = float((wall_point - center) @ surf_normal) / axis_dot
                center = center + t * axis

        kind = 'circle' if part.round_terminal else 'rect'
        local_verts = _build_marker_local_verts(
            kind, center, u_dir, v_dir, half_w, half_h)

        cavity_3d._wire_marker = _CavityMarker(  # NOQA
            cavity_3d=cavity_3d, kind=kind, normal=normal, u=u_dir,
            v=v_dir, center=center, half_w=half_w, half_h=half_h,
            local_verts=local_verts, side='wire')

    @_check_types.do
    def _match_marker_cavity_wire_side(self, cavity_3d: "_cavity3d.Cavity") -> None:
        """
        Find the wire side of a cavity whose terminal side is a marker.

        Cavities with a hand drawn or hole derived terminal marker skip the normal
        surface matching, so without this they would have no wire side click target.
        A shared wall gets the projected wire marker. An own wall uses that real
        surface: the mapping stored when the cavity was accepted in the housing editor
        or, when that is missing or stale, the nearest unclaimed wire parallel surface
        to the cavity's wire face.

        :param cavity_3d: Cavity to match.
        :type cavity_3d: :class:`~harness_designer.objects.objects_3d.cavity.Cavity`
        """

        part = cavity_3d.db_obj.part
        if part.render_wire_marker:
            self._build_wire_marker(cavity_3d)
            return

        surfaces = self._picker.surfaces
        n_surf = len(surfaces)

        wire_idxs = [i for i in part.wire_surf_indices if 0 <= i < n_surf]
        if not wire_idxs:
            obb = part.obb
            if obb is None or not n_surf:
                return

            obb_f = obb.astype(np.float64)
            wire_center = obb_f[:4].mean(axis=0)
            axis = obb_f[4:].mean(axis=0) - wire_center
            axis /= np.linalg.norm(axis) + 1e-12

            verts = self._picker.vertices
            best_si = -1
            best_dist = float('inf')
            for si, surf in enumerate(surfaces):
                if si in self._surf_to_cavity:
                    continue

                if abs(float(np.asarray(surf.normal, dtype=np.float64) @ axis)) <= 0.85:
                    continue

                idxs = [3 * ti + j for ti in surf.tri_indices for j in range(3)]
                dist = float(np.linalg.norm(verts[idxs].mean(axis=0) - wire_center))
                if dist < best_dist:
                    best_dist = dist
                    best_si = si

            if best_si < 0:
                return

            wire_idxs = [best_si]

        cavity_3d.wire_surf_idx = wire_idxs[0]
        for si in wire_idxs:
            self._surf_to_cavity.setdefault(si, cavity_3d)

    @_debug.logfunc
    @_check_types.do
    def match_cavity_surfaces(self) -> None:
        """
        Match the cavities to surfaces of the housing mesh and build the markers.

        Finding the surfaces (coplanar grouping and connected components) depends only
        on the part's mesh, so it is the same for every placement of a catalog part.
        The part object is shared by all of them, so the first placement computes the
        surfaces and later ones reuse them.

        The assignments of every cavity are cleared first, since this can run again
        (for example after the model is simplified again). Then:

        * Cavities that render a terminal marker get one built from their OBB, so they
          do not compete for a real surface.
        * The wire side of each cavity is either a synthetic marker (a wall shared
          with other cavities) or a real surface of its own.
        * Cavities whose surfaces were picked by hand in the housing editor (stored on
          the catalog cavity row) just replay that mapping, bounds checked so a stale
          mapping from before a re-simplification falls back to the search below.
        * The rest are matched by distance from the OBB's faces to the surface
          centroids, only among surfaces parallel to the cavity axis. Terminal faces
          are assigned one surface each, nearest pairs first. Wire faces are matched
          per cavity without exclusivity, since many cavities legitimately share one
          flat wall, though surfaces already taken as a terminal face stay off limits.
        """

        # Surface computation (coplanar grouping + connected components) is
        # purely a function of this part's mesh geometry -- identical for
        # every placement of the same catalog part regardless of its own
        # position/angle/scale. self._part is a singleton shared across
        # every such placement (see _EntrySingleton in database.global_db.
        # bases), so the first placement to get here computes it and every
        # later one just reuses the cached result instead of repeating the
        # same expensive analysis.
        cached_surfaces = self._part.mesh_surfaces
        if cached_surfaces is not None:
            self._picker.update_vbo(surfaces=cached_surfaces)
        else:
            self._picker.update_vbo()
            self._part.mesh_surfaces = self._picker.surfaces

        surfaces = self._picker.surfaces
        cavities = self.cavities

        self._surf_to_cavity = {}

        # Idempotent: clear each cavity's own prior marker/surface
        # assignment before recomputing, since this pass can legitimately
        # rerun (e.g. a model re-simplification).
        for cavity_3d in cavities:
            cavity_3d._terminal_marker = None  # NOQA
            cavity_3d._wire_marker = None  # NOQA

        # Cavities with no distinguishable recessed mesh surface of their own
        # (single-plane housings) get a synthetic marker instead, built
        # directly from their OBB — they must not compete for a real surface
        # slot in the nearest-neighbor matching below.
        marker_cavities = [c for c in cavities if c.db_obj.part.render_terminal_marker]
        normal_cavities = [c for c in cavities if not c.db_obj.part.render_terminal_marker]

        for cavity_3d in marker_cavities:
            obb = cavity_3d.db_obj.part.obb
            if obb is None:
                continue

            obb_f = obb.astype(np.float64)
            c4, c5, c6, c7 = obb_f[4], obb_f[5], obb_f[6], obb_f[7]
            u_vec = c6 - c4
            v_vec = c5 - c4
            half_w = float(np.linalg.norm(u_vec)) / 2.0
            half_h = float(np.linalg.norm(v_vec)) / 2.0
            if half_w < 1e-9 or half_h < 1e-9:
                continue

            u_dir = u_vec / (half_w * 2.0)
            v_dir = v_vec / (half_h * 2.0)
            normal = np.cross(u_dir, v_dir)
            n_norm = np.linalg.norm(normal)
            if n_norm < 1e-9:
                continue
            normal /= n_norm
            center = (c4 + c5 + c6 + c7) / 4.0

            kind = 'circle' if cavity_3d.db_obj.part.round_terminal else 'rect'
            local_verts = _build_marker_local_verts(
                kind, center, u_dir, v_dir, half_w, half_h)

            cavity_3d._terminal_marker = _CavityMarker(  # NOQA
                cavity_3d=cavity_3d, kind=kind, normal=normal, u=u_dir,
                v=v_dir, center=center, half_w=half_w, half_h=half_h,
                local_verts=local_verts, side='terminal')

        # Wire side. Whatever way a cavity's terminal side came about (a
        # picked mesh surface, a hand-drawn shape, or a detected hole), its
        # wire side is one of two things:
        #   * a wall surface shared with other cavities
        #     (Cavity.render_wire_marker) -- no click target of its own, so
        #     the cavity's terminal footprint is projected onto that wall
        #     and drawn/clicked as a synthetic marker; or
        #   * a wall surface all to itself -- that real surface is the
        #     click target.
        # Both are handled below for every cavity, marker or normal.
        for cavity_3d in normal_cavities:
            if cavity_3d.db_obj.part.render_wire_marker:
                self._build_wire_marker(cavity_3d)

        for cavity_3d in marker_cavities:
            self._match_marker_cavity_wire_side(cavity_3d)

        if not surfaces or not normal_cavities:
            return

        n_surf = len(surfaces)

        # Cavities whose terminal/wire surfaces were already hand-picked in
        # the housing editor (persisted on the catalog Cavity row) skip the
        # nearest-neighbor OBB heuristic entirely — just replay the stored
        # mapping. That heuristic (centroid + distance-matrix computation
        # over every surface in the mesh) is the expensive part of a project
        # load with many cavities; once a part has been through the editor
        # this whole block below never runs for it again. Bounds-checked
        # against the current surface count so a stale mapping from before a
        # model re-simplification falls back to the heuristic instead of
        # pointing at the wrong surface.
        heuristic_cavities = []
        for cavity_3d in normal_cavities:
            part = cavity_3d.db_obj.part
            if part is None:
                heuristic_cavities.append(cavity_3d)
                continue

            term_idxs = [i for i in part.terminal_surf_indices if 0 <= i < n_surf]
            # A wire-marker cavity's stored wire_surf_indices (if any) point
            # at the shared real surface it was matched against in the
            # editor -- it now has its own synthetic marker instead (built
            # above), so never reuse the shared index here.
            if part.render_wire_marker:
                wire_idxs = []
            else:
                wire_idxs = [i for i in part.wire_surf_indices if 0 <= i < n_surf]

            if not term_idxs and not wire_idxs:
                heuristic_cavities.append(cavity_3d)
                continue

            if term_idxs:
                cavity_3d.surf_idx = term_idxs[0]
                for si in term_idxs:
                    self._surf_to_cavity[si] = cavity_3d

            if wire_idxs:
                cavity_3d.wire_surf_idx = wire_idxs[0]
                for si in wire_idxs:
                    self._surf_to_cavity[si] = cavity_3d

        if not heuristic_cavities:
            return

        normal_cavities = heuristic_cavities

        verts = self._picker.vertices
        n_cav = len(normal_cavities)
        centroids = np.empty((n_surf, 3), dtype=np.float64)
        surf_normals = np.empty((n_surf, 3), dtype=np.float64)
        for i, surf in enumerate(surfaces):
            idxs = [3 * ti + j for ti in surf.tri_indices for j in range(3)]
            centroids[i] = verts[idxs].mean(axis=0)
            surf_normals[i] = np.asarray(surf.normal, dtype=np.float64)

        # Build separate distance matrices for terminal (corners 4-7) and
        # wire (corners 0-3) faces.  Both use the cavity-axis parallel filter
        # since |dot| > 0.85 accepts normals pointing either way along the axis.
        term_dist = np.full((n_cav, n_surf), np.inf)
        wire_dist = np.full((n_cav, n_surf), np.inf)
        for ci, cavity_3d in enumerate(normal_cavities):
            part = cavity_3d.db_obj.part
            obb = part.obb if part is not None else None
            if obb is not None:
                obb_f = obb.astype(np.float64)
                term_center = obb_f[4:].mean(axis=0)
                wire_center = obb_f[:4].mean(axis=0)
                cav_axis = term_center - wire_center
                cav_axis /= np.linalg.norm(cav_axis) + 1e-12
                dots = np.abs(surf_normals @ cav_axis)
                parallel = dots > 0.85
                t_dists = np.linalg.norm(centroids - term_center, axis=1)
                w_dists = np.linalg.norm(centroids - wire_center, axis=1)
                if parallel.any():
                    t_dists = np.where(parallel, t_dists, np.inf)
                    w_dists = np.where(parallel, w_dists, np.inf)
                term_dist[ci] = t_dists
                wire_dist[ci] = w_dists
            else:
                entry = part.position3d.as_numpy.astype(np.float64)
                term_dist[ci] = np.linalg.norm(centroids - entry, axis=1)

        # Don't let the heuristic reassign surfaces already claimed by the
        # stored-index fast path above.
        assigned_surfs: set = set(self._surf_to_cavity.keys())

        # First pass: terminal faces — sets the primary surf_idx on each cavity.
        assigned_cavs: set = set()
        flat = term_dist.ravel()
        for k in np.argsort(flat):
            if flat[k] == np.inf:
                break
            ci = int(k) // n_surf
            si = int(k) % n_surf
            if ci not in assigned_cavs and si not in assigned_surfs:
                normal_cavities[ci].surf_idx = si
                self._surf_to_cavity[si] = normal_cavities[ci]
                assigned_cavs.add(ci)
                assigned_surfs.add(si)

        # Second pass: wire faces — matched independently per cavity, NOT a
        # global exclusive assignment like the terminal pass above. Many
        # cavities legitimately share one flat wire-side wall surface, so
        # forcing cross-cavity exclusivity here meant every cavity after the
        # first (closest) one lost its real, shared wire surface to the
        # exclusion set and fell through to whatever unrelated surface was
        # next-nearest in the global sort -- the wrong one. Surfaces already
        # claimed as *some* cavity's terminal surface (pass 1) are still off
        # limits; a shared wire surface's click-target cavity is whichever
        # one claims it first (inherent ambiguity of a shared surface), but
        # each cavity's own wire_surf_idx is now always its true nearest
        # wire-parallel surface.
        for ci, cavity_3d in enumerate(normal_cavities):
            if cavity_3d.db_obj.part.render_wire_marker:
                continue  # already has a synthetic wire marker, above

            row = wire_dist[ci].copy()
            if assigned_surfs:
                row[list(assigned_surfs)] = np.inf
            si = int(np.argmin(row))
            if row[si] == np.inf:
                continue
            cavity_3d.wire_surf_idx = si
            self._surf_to_cavity.setdefault(si, cavity_3d)

    @_check_types.do
    def _pick_marker(
            self, x: int, y: int
    ) -> _Union[tuple["_cavity3d.Cavity", "_CavityMarker"], tuple[None, None]]:
        """
        Cast a ray at every cavity's synthetic markers.

        Markers are checked before the real mesh surfaces (see
        :meth:`try_pick_cavity`) so they act as the click target for cavities with no
        recessed geometry of their own. This is a lookup only; nothing is selected.

        :param x: Mouse x position in the canvas, pixels.
        :type x: int

        :param y: Mouse y position in the canvas, pixels.
        :type y: int

        :returns: ``(cavity_3d, marker)`` for the closest hit, or ``(None, None)``.
        :rtype: tuple[:class:`~harness_designer.objects.objects_3d.cavity.Cavity`,
                :class:`_CavityMarker`] | tuple[None, None]
        """

        origin_w, direction_w = self._picker.compute_ray_world(x, y)
        if origin_w is None:
            return None, None

        origin_l, direction_l = self._picker.transform_ray_to_local(
            origin_w, direction_w)
        if origin_l is None:
            return None, None

        best_cavity = None
        best_marker = None
        best_t = float('inf')
        for cavity_3d in self.cavities:
            for marker in (cavity_3d._terminal_marker, cavity_3d._wire_marker):  # NOQA
                if marker is None:
                    continue

                denom = float(direction_l @ marker.normal)
                if abs(denom) < 1e-9:
                    continue

                t = float((marker.center - origin_l) @ marker.normal) / denom
                if t < 0.0 or t >= best_t:
                    continue

                hit = origin_l + t * direction_l
                delta = hit - marker.center
                du = float(delta @ marker.u)
                dv = float(delta @ marker.v)

                if marker.kind == 'circle':
                    if du * du + dv * dv > marker.half_w * marker.half_w:
                        continue
                elif abs(du) > marker.half_w or abs(dv) > marker.half_h:
                    continue

                best_t = t
                best_cavity = cavity_3d
                best_marker = marker

        return best_cavity, best_marker

    @_check_types.do
    def on_surface_selected(self, idx: int) -> _Union["_cavity3d.Cavity", None]:
        """
        Resolve a hit on a mesh surface to the cavity it belongs to.

        A lookup that also records which side was hit
        (``_selected_is_wire_side``, read by ``CavityMenu`` to decide whether "Add
        Wire" is offered). Selection and overlay state are left alone: the cavity's
        own ``is_selected`` and ``render_selected_overlay`` show the highlight once
        the caller selects it.

        :param idx: Index of the surface that was hit.
        :type idx: int

        :returns: The cavity, or ``None`` when no cavity owns the surface.
        :rtype: :class:`~harness_designer.objects.objects_3d.cavity.Cavity` | None
        """

        cavity_3d = self._surf_to_cavity.get(idx)
        if cavity_3d is not None:
            cavity_3d._selected_is_wire_side = (idx != cavity_3d.surf_idx)  # NOQA
        return cavity_3d

    @_check_types.do
    def try_pick_cavity(self, x: int, y: int) -> _Union["_cavity3d.Cavity", None]:
        """
        Find the cavity under a canvas position.

        Markers are checked first, being the only click target for cavities with no
        recessed surface of their own. Only surfaces already matched to a cavity are
        tested, since the rest of the housing shell can never be a cavity hit. Nothing
        is selected; that is up to the caller.

        :param x: Mouse x position in the canvas, pixels.
        :type x: int

        :param y: Mouse y position in the canvas, pixels.
        :type y: int

        :returns: The cavity hit, or ``None``.
        :rtype: :class:`~harness_designer.objects.objects_3d.cavity.Cavity` | None
        """

        cavity_3d, marker = self._pick_marker(x, y)
        if cavity_3d is not None:
            cavity_3d._selected_is_wire_side = (marker.side == 'wire')  # NOQA
            return cavity_3d

        # Only ray-test surfaces already married to a cavity by
        # match_cavity_surfaces() at load time — the rest of the housing
        # shell can never be a cavity hit and shouldn't be tested per click.
        idx, _ = self._picker.pick_surface_at(
            x, y, candidate_indices=self._surf_to_cavity.keys())
        if idx < 0:
            return None
        return self.on_surface_selected(idx)

    @_check_types.do
    def _draw_overlay_faces(self, shaders: "_shaders.ShaderProgram", key: tuple[str, int],
                            positions_world: np.ndarray, color: tuple[float, float, float, float] | np.ndarray) -> None:
        """
        Draw a translucent decal on top of geometry that is already rendered.

        It goes through the same faces shader as every other mesh face. This replaced
        a fixed function immediate mode draw (``glEnableClientState`` /
        ``glVertexPointer`` / ``glColor4f`` after ``glUseProgram(0)``) that silently
        stopped producing visible pixels once the renderer moved to the shader
        pipeline.

        ``positions_world`` is already in world space, so it is drawn with an identity
        transform and a flat normal per triangle, a decal having no curvature of its
        own to shade. Depth is not written and a polygon offset keeps it above the
        surface under it.

        The decal's buffer is kept per ``key`` and uploaded again only when a
        different positions array is passed. Allocating a new buffer on each of the
        several calls per frame made camera movement stutter whenever a housing with
        cavities or terminals was selected.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`

        :param key: Identifies the decal's buffer, ``('surf', surf_idx)`` or
                    ``('marker', id(marker))``; the same surface or marker always
                    uses the same key whoever is colouring it.
        :type key: tuple[str, int]

        :param positions_world: Triangle corners in world space, a multiple of three.
        :type positions_world: :class:`numpy.ndarray`

        :param color: RGBA with components from 0.0 to 1.0 (as
                      ``GLMaterial.diffuse``).
        :type color: tuple[float, float, float, float] | :class:`numpy.ndarray`
        """

        vert_count = len(positions_world)
        if vert_count == 0 or vert_count % 3 != 0:
            return

        vbo = self._overlay_vbos.get(key)

        # positions_world is itself cache-returned unchanged by the caller
        # (see _overlay_geom_cache/_overlay_transform_stamp) whenever this
        # housing's transform hasn't moved since it was last computed --
        # an identity match here means the normal/pack/upload work below
        # would only reproduce what's already on the GPU, so skip all of
        # it (kept alive in self._overlay_positions specifically so this
        # `is` check can never accidentally match a *different*, GC'd-and-
        # reused array at the same address).
        if vbo is not None and self._overlay_positions.get(key) is positions_world:
            pass
        else:
            tris = positions_world.reshape(-1, 3, 3).astype(np.float64)
            normals = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
            lengths = np.linalg.norm(normals, axis=1, keepdims=True)
            lengths[lengths < 1e-12] = 1.0
            normals = np.repeat((normals / lengths).astype(np.float32), 3, axis=0)

            packed = np.concatenate([
                positions_world.astype(np.float32).reshape(-1),
                normals.reshape(-1),
                normals.reshape(-1),
            ])

            if vbo is None:
                vbo = _vbo.NonPooledVBOHandler(packed, vert_count)
                self._overlay_vbos[key] = vbo
            else:
                vbo.update(packed, vert_count)

            self._overlay_positions[key] = positions_world

        # Color() treats a float channel as already 0.0-1.0 and scales it
        # to 0-255 itself (see color.py's __init__) -- color's components
        # are already that same 0.0-1.0 range, so they pass straight
        # through unscaled.
        material = _materials.Generic(_color.Color(*color))

        faces_program = shaders.faces

        with faces_program:
            material.set(faces_program)

            GL.glDepthMask(GL.GL_FALSE)
            GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPolygonOffset(-1.0, -1.0)

            vbo.render(
                faces_program,
                _point.Point(0.0, 0.0, 0.0), _angle.Angle(), _point.Point(1.0, 1.0, 1.0), False)

            GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPolygonOffset(0.0, 0.0)
            GL.glDepthMask(GL.GL_TRUE)

    @_check_types.do
    def render_surface_overlay(
            self, shaders: "_shaders.ShaderProgram", surf_idx: int,
            color: tuple[float, float, float, float] | np.ndarray) -> None:
        """
        Draw a colour overlay on one of the housing's mesh surfaces.

        Used by objects that keep a surface marked (for example a terminal marking the
        wire side and pin side faces of its cavity), independently of the picker's own
        single selection highlight. An index out of range draws nothing.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`

        :param surf_idx: Index of the surface in the picker.
        :type surf_idx: int

        :param color: RGBA with components from 0.0 to 1.0.
        :type color: tuple[float, float, float, float] | :class:`numpy.ndarray`
        """

        picker = self._picker
        if picker is None or surf_idx is None or surf_idx < 0:
            return

        if surf_idx >= len(picker.surfaces):
            return

        surf = picker.surfaces[surf_idx]
        verts = picker.vertices     # (N, 3) float64, housing local space
        rot = picker.rot_mat
        scale = picker.scale_arr
        pos = picker.pos_arr

        # Gather vertex indices for the surface and transform to world
        # space in one vectorised step.
        tri_arr = np.asarray(surf.tri_indices, dtype=np.int64)
        idx = (tri_arr[:, None] * 3 + np.arange(3, dtype=np.int64)).ravel()
        positions = ((verts[idx] * scale) @ rot + pos).astype(np.float32)

        self._draw_overlay_faces(shaders, ('surf', surf_idx), positions, color)

    @_check_types.do
    def render_marker_overlay(
            self, shaders: "_shaders.ShaderProgram", marker: _CavityMarker,
            color: tuple[float, float, float, float] | np.ndarray) -> None:
        """
        Draw a colour overlay on one synthetic cavity marker.

        The marker counterpart of :meth:`render_surface_overlay`. A placed terminal
        uses it to colour match its cavity's wire side marker, and the cavity view for
        its own persistent and selected decals.

        The buffer is cached by ``id(marker)`` (a plain ``@dataclass`` is unhashable),
        which is stable while the marker lives, since it is built once by
        :meth:`match_cavity_surfaces` and held by its cavity.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`

        :param marker: The marker, owned by its cavity view. ``None`` draws nothing.
        :type marker: :class:`_CavityMarker`

        :param color: RGBA with components from 0.0 to 1.0.
        :type color: tuple[float, float, float, float] | :class:`numpy.ndarray`
        """

        if marker is None:
            return

        picker = self._picker
        rot = picker.rot_mat
        scale = picker.scale_arr
        pos = picker.pos_arr

        positions = ((marker.local_verts.astype(np.float64) * scale) @
                     rot + pos).astype(np.float32)

        self._draw_overlay_faces(shaders, ('marker', id(marker)), positions, color)

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the housing and then the overlays of its seated terminals.

        ``CanvasBase._draw_scene`` renders a selected translucent object a second time
        per frame, a depth only pass with the colour mask off. The overlay decals are
        invisible on that pass and never write depth, so they are skipped there.
        Drawing them twice is what made camera movement stutter with a housing
        selected.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        super().render(shaders)

        # CanvasBase._draw_scene runs a selected translucent object's own
        # render() a *second* time per frame -- a depth-only "supplemental"
        # pass (glColorMask all-FALSE) purely so this housing's own depth
        # gets written before the floor draws, since the first (color)
        # pass deliberately left depth writes off. None of the overlay
        # decals below are visible with color masked off, and none of
        # them ever write depth themselves either (each disables its own
        # GL_DEPTH_WRITEMASK) -- so on that pass they're pure wasted work:
        # every decal still re-toggles GL_POLYGON_OFFSET_FILL/depth-mask
        # state and rebinds/unbinds faces_program around itself, on top
        # of whatever state churn the outer depth-only pass already set
        # up. This is what actually made camera movement stutter with a
        # housing selected -- not simply "more draw calls" (200 unselected
        # housings with terminals, each drawing these same overlays once,
        # cause no stutter at all; selecting even one does) -- skip it
        # entirely rather than doing it twice every frame.
        if not any(GL.glGetBooleanv(GL.GL_COLOR_WRITEMASK)):
            return

        self._render_terminal_overlays(shaders)

    @_check_types.do
    def _render_terminal_overlays(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the cavity overlay of every seated terminal.

        Done right after the housing's own mesh so the order of the two draws is
        always the same; see ``Terminal.render_cavity_overlay`` for why this can't be
        left to each terminal's own ``render()``.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        for cavity in self.db_obj.cavities:
            terminal_db = cavity.terminal
            if terminal_db is None:
                continue

            terminal_obj = terminal_db.get_object()
            if terminal_obj is None or terminal_obj.obj3d is None:
                continue

            terminal_obj.obj3d.render_cavity_overlay(shaders)

    @_check_types.do
    def _delete(self) -> None:
        """
        Free the picker and the overlay buffers, then do the base teardown.
        """

        self._picker.cleanup()
        self._picker = None

        if self._overlay_vbos:
            with self.mainframe.editor3d.context:
                for vbo in self._overlay_vbos.values():
                    vbo.release()

            self._overlay_vbos = {}
            self._overlay_positions = {}
            self._overlay_geom_cache = {}

        super()._delete()

    @_check_types.do
    def get_context_menu(self) -> "HousingMenu":
        """
        Build the right click menu for this housing.

        :returns: A new menu bound to this view.
        :rtype: :class:`HousingMenu`
        """

        return HousingMenu(self.mainframe, self)

    @staticmethod
    @_check_types.do
    def _ask_dimensions(mainframe: "_ui.MainFrame", db_obj: "_pjt_housing.PJTHousing",
                        length: float, width: float, height: float) -> tuple[float, float, float]:
        """
        Ask for the dimensions of a part that has none, and store them.

        Runs on the main thread. The dialog is shown again until none of the three
        values is zero, and the values are then written to ``db_obj``.

        :param mainframe: Main application frame, used as the dialog's owner.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param db_obj: The housing row the dimensions are stored through.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_housing.PJTHousing`

        :param length: Current length in mm, shown as the starting value.
        :type length: float

        :param width: Current width in mm, shown as the starting value.
        :type width: float

        :param height: Current height in mm, shown as the starting value.
        :type height: float

        :returns: The ``(length, width, height)`` that were entered.
        :rtype: tuple[float, float, float]
        """

        length_ctrl = _float_ctrl.FloatCtrl(
            None, 'Length', 0.00, 500.0, 0.01)

        width_ctrl = _float_ctrl.FloatCtrl(
            None, 'Width', 0.00, 500.0, 0.01)

        height_ctrl = _float_ctrl.FloatCtrl(
            None, 'Height', 0.00, 500.0, 0.01)

        length_ctrl.SetValue(length)
        width_ctrl.SetValue(width)
        height_ctrl.SetValue(height)

        dlg = _error_dialog.ErrorDialog(
            mainframe,
            'Dimensions are not valid.\n\nPlease set correct dimensions.',
            'Dimension Error', length_ctrl, width_ctrl, height_ctrl)

        while 0.0 in (length, width, height):
            dlg.exec()
            length = length_ctrl.GetValue()
            width = width_ctrl.GetValue()
            height = height_ctrl.GetValue()

        db_obj.length = length
        db_obj.width = width
        db_obj.height = height

        return length, width, height

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame", mouse_pos: _point.Point | None = None
    ) -> _Union["_housing.Housing", None]:
        """
        Create a housing and arm the single click session that places it.

        The part selected in the database editor is used, else a part search dialog is
        opened, and the part's dimensions are asked for when it has none. The housing
        is made at a placeholder position (see
        ``add_handlers.editor_3d.housing.Housing``).

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param mouse_pos: Canvas position of the click that opened the empty space
                          menu. When given the housing is placed there at once instead
                          of following the cursor.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point` | None

        :returns: The new wrapper object, or ``None`` when a dialog was cancelled.
        :rtype: :class:`~harness_designer.objects.housing.Housing` | None
        """

        canvas = mainframe.editor3d.editor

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

        from ...ui.dialogs.dimensions_dialog import ensure_dimensions
        if not ensure_dimensions(mainframe, part, part.part_number):
            return None

        name = f'{part.manufacturer.name} {part.part_number}'
        position = ptables.pjt_points3d_table.insert(0, 0, 0)

        db_obj = ptables.pjt_housings_table.insert(part_id, name, position.db_id)
        facade = _housing_facade.Housing(mainframe, db_obj)

        from ...add_handlers.editor_3d import housing as _add_housing
        from ...add_handlers import base as _add_base

        handler = _add_housing.Housing(canvas, facade)
        facade.obj3d._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.obj3d

        # *mouse_pos* (the empty-space context menu's own click) places it
        # right there instead of leaving it following the cursor.
        if mouse_pos is not None:
            _add_base.click_at(canvas, facade.obj3d, mouse_pos)

        return facade

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point | None, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Route a mouse event to the placement session or to the base handling.

        While a session armed by :meth:`start_add` is active the event goes to it, and
        the session is dropped once it has finished. Otherwise the generic drag and
        rotation handling of
        :class:`~harness_designer.objects.objects_3d.base_3d.Base3D` applies, a
        housing having no drag of its own.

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

        from ...add_handlers.editor_3d import housing as _add_housing  # NOQA -- avoid a cycle at import time

        if isinstance(self._active_handler, _add_housing.Housing):
            # A local reference, not another read of self._active_handler
            # below -- a CANCEL can delete this housing's own facade,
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


class HousingMenu(QtWidgets.QMenu):
    """
    The right click menu of a housing in the 3D editor.

    Offers adding a mat seal (only for a sealing housing whose seal type is MAT),
    terminals, CPA and TPA locks, a cover and a boot, then the rotate and mirror
    submenus, Select, Clone, Delete, Properties and the Housing Editor.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame", obj: Housing):
        """
        Build the menu entries.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param obj: The housing view the menu was opened on.
        :type obj: :class:`Housing`
        """

        QtWidgets.QMenu.__init__(self)
        self.mainframe = mainframe
        self.canvas = mainframe.editor3d.editor
        self.obj = obj

        part = self.obj.db_obj.part
        seal_type = part.seal_type
        if part.sealing and seal_type is not None and seal_type.category == 'MAT':
            action = self.addAction('Add Mat Seal')
            action.triggered.connect(self.on_add_mat_seal)

        action = self.addAction('Add Terminal')
        action.triggered.connect(self.on_add_terminal)

        action = self.addAction('Add CPA Lock')
        action.triggered.connect(self.on_add_cpa_lock)

        action = self.addAction('Add TPA Lock')
        action.triggered.connect(self.on_add_tpa_lock)

        action = self.addAction('Add Cover')
        action.triggered.connect(self.on_add_cover)

        action = self.addAction('Add Boot')
        action.triggered.connect(self.on_add_boot)

        self.addSeparator()

        rotate_menu = _context_menus.Rotate3DMenu(self.canvas, obj.parent)
        self.addMenu(rotate_menu)

        mirror_menu = _context_menus.Mirror3DMenu(self.canvas, obj.parent)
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

        action = self.addAction('Housing Editor')
        action.triggered.connect(self.on_housing_editor)

    @_check_types.do
    def on_housing_editor(self) -> None:
        """
        Open the housing editor on this housing's catalog part.

        The dialog is opened after the menu has closed.
        """

        @_check_types.do
        def _do(housing) -> None:
            """
            Show the housing editor dialog for a part.

            :param housing: Catalog housing part to edit.
            :type housing: :class:`~harness_designer.database.global_db.housing.Housing`
            """

            dlg = _housing_editor.HousingEditorDialog(self.mainframe)

            QtCore.QTimer.singleShot(0, lambda: dlg.SetValue(housing))

            dlg.exec()

        QtCore.QTimer.singleShot(0, lambda: _do(self.obj.db_obj.part))

    @_check_types.do
    def on_add_mat_seal(self) -> None:
        """
        Attach a mat seal to this housing.
        """

        from . import seal as _seal_3d

        mainframe = self.mainframe
        housing = self.obj.parent

        @_check_types.do
        def _do() -> None:
            """
            Run the seal's placement start for this housing.
            """

            _seal_3d.Seal.start_add(mainframe, housing=housing)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_terminal(self) -> None:
        """
        Add terminals into this housing's cavities with a snapping preview.
        """

        from . import terminal as _terminal_3d

        mainframe = self.mainframe
        housing = self.obj.parent

        @_check_types.do
        def _do() -> None:
            """
            Run the terminal's placement start for this housing.
            """

            _terminal_3d.Terminal.start_add(mainframe, housing=housing)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_cpa_lock(self) -> None:
        """
        Attach a CPA lock to this housing.
        """

        from . import cpa_lock as _cpa_lock_3d

        mainframe = self.mainframe
        housing = self.obj.parent

        @_check_types.do
        def _do() -> None:
            """
            Run the CPA lock's placement start for this housing.
            """

            _cpa_lock_3d.CPALock.start_add(mainframe, housing=housing)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_tpa_lock(self) -> None:
        """
        Attach a TPA lock to this housing.
        """

        from . import tpa_lock as _tpa_lock_3d

        mainframe = self.mainframe
        housing = self.obj.parent

        @_check_types.do
        def _do() -> None:
            """
            Run the TPA lock's placement start for this housing.
            """

            _tpa_lock_3d.TPALock.start_add(mainframe, housing=housing)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_cover(self) -> None:
        """
        Attach a cover to this housing.
        """

        from . import cover as _cover_3d

        mainframe = self.mainframe
        housing = self.obj.parent

        @_check_types.do
        def _do() -> None:
            """
            Run the cover's placement start for this housing.
            """

            _cover_3d.Cover.start_add(mainframe, housing=housing)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_boot(self) -> None:
        """
        Attach a boot to this housing.

        The part choice is made after the menu has closed.
        """

        @_check_types.do
        def _do() -> None:
            """
            Pick a boot part and add it to the housing.
            """

            from .. import boot as _boot_obj
            from ...ui.dialogs import part_search as _part_search

            housing = self.obj.db_obj

            try:
                compat_boots = housing.part.compat_boots_array
            except AttributeError:
                compat_boots = []

            part_id = _menu_ops.get_part_id(
                self.mainframe, self.mainframe.editor_db.editor.boots,
                self.mainframe.global_db.boots_table, 'Add Boot',
                initial_params=_part_search.SearchParameters.from_part_numbers(compat_boots))

            if part_id is None:
                return

            db_obj = self.mainframe.project.ptables.pjt_boots_table.insert(
                part_id, housing.boot_position3d_id, housing.db_id)

            from ...handlers import handler_base as _handler_base
            _handler_base.set_angle_from_housing(db_obj, housing)

            boot = _boot_obj.Boot(self.mainframe, db_obj)
            self.mainframe.project.add_boot(boot)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_select(self) -> None:
        """
        Make this housing the active selection in all of the editors.
        """

        _menu_ops.select_object(self.obj)

    @_check_types.do
    def on_clone(self) -> None:
        """
        Arm clone mode using this housing as the template.
        """

        _menu_ops.clone_object(self.obj)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this housing from the project.
        """

        _menu_ops.delete_object(self.obj)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Open the properties dialog for this housing.
        """

        _menu_ops.show_properties(self.obj)
