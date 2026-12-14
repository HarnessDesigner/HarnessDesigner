# © 2025-2026 Kevin G. Schlosser

"""
The housing editor dialog for catalog housings.

The dialog shows the housing model in its own 3D scene, lets the user pick
wire side and terminal side surfaces on it, detects cavities from those
surfaces (or from shapes drawn by hand and holes cut through a face) and
commits them to the parts database.
"""

from typing import TYPE_CHECKING, Any, Union as _Union

import numpy as np
from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from . import config as _dialog_config
from . import housing_obj as _housing_obj
from . import cavity_panel as _cavity_panel
from . import accessory_panel as _accessory_panel
from . import connector_analysis as _analysis
from . import analysis_panel as _analysis_panel
from . import tree_panels as _tree_panels
from . import cavity_paint_dialog as _cavity_paint_dialog
from .. import dialog_base as _dialog_base
from ....gl import canvas_3d as _canvas_3d
from ....utils.mesh_surface_picker import MeshSurfacePicker as _MeshSurfacePicker
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .... import bounds as _bounds
    from .... import objects as _objects
    from .... import ui as _ui
    from ....database.global_db import housing as _global_housing
    from ....gl import context as _gl_context
    from ....utils import mesh_surface as _mesh_surface


Config = _dialog_config.Config


@_check_types.do
def _shape_polygon_points(kind: str, params: dict, segments: int = 24) -> list:
    """
    Build the world space outline points of a manually drawn cavity marker.

    :param kind: ``'circle'``, anything else is treated as a rectangle.
    :type kind: str

    :param params: The schema produced by
                   :func:`~.connector_analysis.classify_loop`: ``center``, ``u``
                   and ``v``, plus ``radius`` (circle) or ``half_w`` and
                   ``half_h`` (rectangle).
    :type params: dict

    :param segments: Number of points around a circle.
    :type segments: int

    :returns: The outline points, four corners for a rectangle.
    :rtype: list
    """

    center = np.asarray(params['center'], dtype=np.float64)
    u = np.asarray(params['u'], dtype=np.float64)
    v = np.asarray(params['v'], dtype=np.float64)

    if kind == 'circle':
        r = float(params['radius'])
        angles = np.linspace(0.0, 2.0 * np.pi, segments, endpoint=False)

        return [center + r * (np.cos(a) * u + np.sin(a) * v) for a in angles]

    hw = float(params['half_w'])
    hh = float(params['half_h'])

    return [
        center - hw * u - hh * v,
        center + hw * u - hh * v,
        center + hw * u + hh * v,
        center - hw * u + hh * v,
    ]


_TERMINAL_COLORS: list[tuple[float, float, float]] = [
    (0.20, 0.60, 1.00),
    (0.20, 0.90, 0.40),
    (1.00, 0.70, 0.10),
    (0.90, 0.20, 0.90),
    (0.10, 0.90, 0.90),
    (1.00, 0.40, 0.20),
]


class SurfaceOverlay(QtWidgets.QWidget):
    """
    Transparent child widget that draws surface highlights over the 3D canvas.

    The picked surfaces, pending cavities, hand drawn shapes and selected holes
    are projected with the camera matrix and painted in 2D.
    """

    @_check_types.do
    def __init__(self, gl_widget: QtWidgets.QWidget, dialog: "HousingEditorDialog"):
        """
        Attach the overlay to the GL widget and keep it in step with it.

        :param gl_widget: Widget that renders the 3D scene.  The overlay covers
                          it.
        :type gl_widget: :class:`~PySide6.QtWidgets.QWidget`

        :param dialog: Dialog whose selection state is drawn.
        :type dialog: :class:`HousingEditorDialog`
        """

        super().__init__(gl_widget)
        self._dialog = dialog
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setGeometry(gl_widget.rect())
        gl_widget.installEventFilter(self)
        # frameSwapped fires after each GL frame is composited — reliable for
        # tracking camera movement without any UpdateRequest timing guesswork.
        gl_widget.frameSwapped.connect(self.update)
        self.show()
        self.raise_()

    @_check_types.do
    def eventFilter(self, obj: QtWidgets.QWidget, event: QtCore.QEvent) -> bool:
        """
        Resize the overlay whenever the GL widget is resized.

        :param obj: The GL widget.
        :type obj: :class:`~PySide6.QtWidgets.QWidget`

        :param event: Event sent to the widget.
        :type event: :class:`~PySide6.QtCore.QEvent`

        :returns: Always ``False``, so the event is still delivered.
        :rtype: bool
        """

        if event.type() == QtCore.QEvent.Type.Resize:
            self.setGeometry(QtCore.QRect(0, 0, obj.width(), obj.height()))

        return False

    @_check_types.do
    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        """
        Draw all highlights for the current camera view.

        Drawn in order: the wire plane groups (orange, red when selected in the
        tree), the terminal plane groups (blue, red when selected), the surfaces
        of the selected cavity tab when no pick mode is active (yellow wire,
        cyan terminal), the individual terminal surfaces, the pending cavities
        and finally the hand drawn shapes and selected holes.

        Nothing is drawn until the mesh surfaces and the camera matrices exist.

        :param event: Paint event from Qt, not used.
        :type event: :class:`~PySide6.QtGui.QPaintEvent`
        """

        dlg = self._dialog
        if not dlg.surfaces or dlg.vertices is None:
            return

        camera = dlg.canvas._canvas.camera  # NOQA

        if camera.clip is None or camera.viewport is None:
            return

        # camera.clip = projection @ modelview, already computed each frame.
        # viewport is in physical pixels; divide by DPR for logical QPainter coords.
        clip_mat = camera.clip.astype(np.float64)
        vx, vy, vw, vh = camera.viewport
        dpr = dlg.canvas._canvas.devicePixelRatio()  # NOQA

        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)

        verts = dlg.vertices.reshape(-1, 3).astype(np.float64)

        @_check_types.do
        def project(pt: np.ndarray) -> QtCore.QPointF | None:
            """
            Project a world space point into logical widget coordinates.

            :param pt: ``(x, y, z)`` position.
            :type pt: :class:`numpy.ndarray`

            :returns: The widget position, or ``None`` if the homogeneous ``w``
                      of the projected point is close to zero.
            :rtype: :class:`~PySide6.QtCore.QPointF` | None
            """

            v = np.array([pt[0], pt[1], pt[2], 1.0], dtype=np.float64)
            clip = clip_mat @ v

            w_val = float(clip[3])
            if abs(w_val) < 1e-8:
                return None

            ndc = clip / w_val
            # Physical screen coords → logical widget coords (÷ DPR)
            sx = float((ndc[0] + 1.0) * 0.5 * vw + vx) / dpr
            sy = float((1.0 - ndc[1]) * 0.5 * vh + vy) / dpr

            return QtCore.QPointF(sx, sy)

        @_check_types.do
        def draw_surf(surf_: "_mesh_surface.Surface", r_: int, g_: int, b_: int, alpha: int = 80) -> None:
            """
            Fill all triangles of a surface with one colour.

            A triangle with a corner that cannot be projected is skipped.

            :param surf_: Surface to draw.
            :type surf_: :class:`~harness_designer.utils.mesh_surface.Surface`

            :param r_: Red component, 0 - 255.
            :type r_: int

            :param g_: Green component, 0 - 255.
            :type g_: int

            :param b_: Blue component, 0 - 255.
            :type b_: int

            :param alpha: Opacity, 0 - 255.
            :type alpha: int
            """

            painter.setBrush(QtGui.QBrush(QtGui.QColor(r_, g_, b_, alpha)))
            for ti_ in surf_.tri_indices:
                pts_ = [project(verts[3 * ti_ + k]) for k in range(3)]

                if all(p is not None for p in pts_):
                    painter.drawPolygon(QtGui.QPolygonF(pts_))

        # --- wire plane groups (orange) --- always shown, independent of
        # select_mode -- both trees are visible/interactive simultaneously
        # now, not gated to whichever pick mode is active.
        wire_active = bool(dlg.wire_sel_surf_idxs)

        for group in dlg.wire_plane_groups:
            for si in group:
                if not wire_active:
                    draw_surf(dlg.surfaces[si], 255, 140, 0, 80)
                elif si in dlg.wire_sel_surf_idxs:
                    # selected → bright red
                    draw_surf(dlg.surfaces[si], 255, 40, 40, 200)
                else:
                    # unselected → dim orange
                    draw_surf(dlg.surfaces[si], 255, 140, 0, 20)

        # --- terminal plane groups (blue) ---
        term_active = bool(dlg.term_sel_surf_idxs)

        for gi, group in enumerate(dlg.term_plane_groups):
            # An inverted group's holes stand in for it (drawn further
            # down); the plane itself is only a faint reminder of where
            # they are.
            inverted = dlg.term_plane_seeds[gi] in dlg.term_inverted_seeds

            for si in group:
                if inverted:
                    draw_surf(dlg.surfaces[si], 51, 153, 255, 15)
                elif not term_active:
                    draw_surf(dlg.surfaces[si], 51, 153, 255, 80)
                elif si in dlg.term_sel_surf_idxs:
                    # selected → bright red
                    draw_surf(dlg.surfaces[si], 255, 40, 40, 200)
                else:
                    # unselected → dim blue
                    draw_surf(dlg.surfaces[si], 51, 153, 255, 20)

        # --- selected cavity surface highlights
        # (only when not in a pick mode) ---
        if dlg.select_mode is None:
            w_si = dlg.selected_cavity_wire_si
            t_si = dlg.selected_cavity_term_si

            if 0 <= w_si < len(dlg.surfaces):
                # yellow = wire
                draw_surf(dlg.surfaces[w_si], 255, 220, 0, 120)
            if 0 <= t_si < len(dlg.surfaces):
                # cyan = terminal
                draw_surf(dlg.surfaces[t_si], 0, 210, 255, 120)

        # --- individual terminals (per-surface colours) ---
        for idx in dlg.terminal_surf_idxs:
            surf = dlg.surfaces[idx]
            rf, gf, bf = dlg.terminal_surf_colors.get(idx, (0.5, 0.5, 0.5))
            draw_surf(surf, int(rf * 255), int(gf * 255), int(bf * 255))

        # --- pending (not yet accepted) cavity overlays ---
        items = dlg.cavity_tree_panel.items()
        if items:
            selected = dlg.analysis_selected

            for i, item in enumerate(items):
                if i == selected:
                    rgba = (80, 255, 80, 130)
                else:
                    rgba = (200, 200, 200, 55)

                painter.setBrush(QtGui.QBrush(QtGui.QColor(*rgba)))

                cavity_verts = item.verts.reshape(-1, 3).astype(np.float64)
                n_tris = len(cavity_verts) // 3
                for ti in range(n_tris):
                    pts = [project(cavity_verts[3 * ti + k]) for k in range(3)]
                    if all(p is not None for p in pts):
                        painter.drawPolygon(QtGui.QPolygonF(pts))

        # --- manually-drawn cavity markers (single-plane housings) ---
        @_check_types.do
        def draw_shape(kind: str, params: dict[str, Any], r_: int, g_: int, b_: int, a_: int = 140) -> None:
            """
            Fill the outline of a circle or rectangle cavity marker.

            The marker is skipped if any of its points cannot be projected.

            :param kind: ``'circle'`` or ``'rect'``.
            :type kind: str

            :param params: Shape parameters, see :func:`_shape_polygon_points`.
            :type params: dict[str, typing.Any]

            :param r_: Red component, 0 - 255.
            :type r_: int

            :param g_: Green component, 0 - 255.
            :type g_: int

            :param b_: Blue component, 0 - 255.
            :type b_: int

            :param a_: Opacity, 0 - 255.
            :type a_: int
            """

            poly_pts = [project(pt) for pt in _shape_polygon_points(kind, params)]
            if all(p is not None for p in poly_pts):
                painter.setBrush(QtGui.QBrush(QtGui.QColor(r_, g_, b_, a_)))
                painter.drawPolygon(QtGui.QPolygonF(poly_pts))

        for m in dlg.manual_cavities:
            # green = finalized
            draw_shape(m['kind'], m['params'], 40, 220, 80)

        # --- holes selected in place of their plane's surface ---
        for h in dlg.hole_cavities:
            if h['source_si'] in dlg.term_sel_surf_idxs:
                # selected → bright red
                draw_shape(h['kind'], h['params'], 255, 40, 40, 200)
            elif term_active:
                # unselected while something else is → dim blue
                draw_shape(h['kind'], h['params'], 51, 153, 255, 50)
            else:
                draw_shape(h['kind'], h['params'], 51, 153, 255, 140)

        painter.end()


class _SurfaceSelectFilter(QtCore.QObject):
    """
    Event filter on the inner canvas that turns clicks into surface picks.

    A click only picks when a pick mode is active, and a press that turns into a
    drag (camera movement) is ignored.
    """

    @_check_types.do
    def __init__(self, dialog: "HousingEditorDialog"):
        """
        Install the filter on the dialog's GL canvas.

        :param dialog: Dialog that receives the picked surfaces.
        :type dialog: :class:`HousingEditorDialog`
        """

        super().__init__(dialog.canvas._canvas)  # NOQA
        self._dialog = dialog
        self._is_moved = False

        dialog.canvas._canvas.installEventFilter(self)  # NOQA

    # ── event filter ─────────────────────────────────────────────────────────

    _QtEvents = (QtGui.QMouseEvent | QtCore.QChildEvent | QtCore.QEvent |
                 QtCore.QDynamicPropertyChangeEvent | QtGui.QMoveEvent |
                 QtGui.QResizeEvent | QtGui.QPaintEvent | QtGui.QShowEvent |
                 QtGui.QEnterEvent | QtGui.QHoverEvent | QtGui.QInputMethodQueryEvent |
                 QtGui.QFocusEvent | QtGui.QContextMenuEvent | QtGui.QWheelEvent |
                 QtGui.QKeyEvent | QtGui.QHideEvent)

    @_check_types.do
    def eventFilter(self, obj: QtCore.QObject, event: QtCore.QEvent | QtGui.QMouseEvent) -> bool:
        """
        Pick a surface on a left click that did not move.

        :param obj: Object the event was sent to, not used.
        :type obj: :class:`~PySide6.QtCore.QObject`

        :param event: Event sent to the canvas.
        :type event: :class:`~PySide6.QtCore.QEvent` |
                     :class:`~PySide6.QtGui.QMouseEvent`

        :returns: Always ``False``, so the canvas still handles the event.
        :rtype: bool
        """

        dlg = self._dialog
        t = event.type()

        if t == QtCore.QEvent.Type.MouseButtonPress:
            if event.button() == QtCore.Qt.MouseButton.LeftButton:
                self._is_moved = False

        elif t == QtCore.QEvent.Type.MouseMove:
            self._is_moved = True

        elif t == QtCore.QEvent.Type.MouseButtonRelease:
            if (
                not self._is_moved and
                event.button() == QtCore.Qt.MouseButton.LeftButton and
                dlg.select_mode is not None and
                dlg.surfaces
            ):

                pos = event.position().toPoint()
                idx = dlg.pick_surface_at(pos.x(), pos.y())
                if idx >= 0:
                    dlg.assign_surface(idx)

        return False


class HousingEditorDialog(_dialog_base.BaseDialog):
    """
    Housing editor with integrated surface picking for cavity detection.

    The dialog owns a self-contained 3D scene and stands in for the main window
    towards it, providing ``editor3d``, ``context``, ``config``,
    ``bounds_manager`` and ``Refresh``.

    The tabs below the canvas are "Cavity Detection", "Cavities" and
    "Accessories".  OK is disabled while the detection tab is being viewed until
    "Accept Cavities" has been clicked once.  Call :meth:`SetValue` to load a
    housing before showing the dialog.

    * db_obj: Catalog housing being edited.
    * canvas: The dialog's 3D canvas.
    * housing: The dialog's own housing scene object.
    * cavity_panel: Cavity tabs.
    * accessory_panel: Accessory tabs.
    * surfaces: Planar surfaces of the housing mesh.
    * select_mode: ``'wire'``, ``'terminal_plane'``, ``'terminal'`` or ``None``.
    * manual_cavities: Hand drawn cavities as ``{'kind', 'params'}`` dicts.
    * hole_cavities: Holes selected in place of their plane, the same dicts plus
      ``'source_si'``.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame"):
        """
        Build the dialog, its 3D canvas and the picking controls.

        The canvas gets its own bounds manager so that its objects never mix
        into the picking pools of the live editors.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`
        """

        self.db_obj = None

        _dialog_base.BaseDialog.__init__(
            self, parent, 'Edit Housing', size=(1200, 900))

        # OK is disabled only while BOTH: the Cavity Detection tab is the
        # one being viewed, AND Accept Cavities hasn't been clicked yet this
        # session -- viewing any other tab (Cavities/Accessories) enables
        # it immediately, since there's no picking work in view to force a
        # decision on; once Accept Cavities is clicked it's a permanent,
        # literal one-time gate regardless of which tab is viewed after
        # that (see _on_accept_cavities / _on_controls_tab_changed).
        self._cavities_accepted: bool = False
        self._ok_button = self.button_box.button(
            QtWidgets.QDialogButtonBox.StandardButton.Ok)
        self._ok_button.setEnabled(False)

        w = Config.editor_3d.virtual_canvas.width
        h = Config.editor_3d.virtual_canvas.height

        self._obj_handler = None

        # This dialog's canvas is its own self-contained scene (the
        # housing being edited -- plus its HousingPegboard/
        # HousingSchematic facades, which need editor_pegboard/
        # editor_schematic bounds views even though only the 3D canvas
        # is ever shown), not a view into the real mainframe's
        # editor_3d/editor_pegboard/editor_schematic canvases -- it must
        # not share the real mainframe's pooled AABB/OBB arrays, or
        # objects added here would get mixed into the live editors'
        # picking pools while this dialog is open, and left there as a
        # stale entry after it closes.
        from .... import bounds as _bounds
        self._bounds_manager = _bounds.Manager()

        # Passes *self* (not self.panel) as the canvas's "mainframe" --
        # Qt widget-parenting is unaffected (the layout's addWidget()
        # below reparents the canvas to self.panel regardless), but
        # anything the canvas builds on its own (e.g. FocalPoint, created
        # in Canvas.initializeGL()) resolves canvas.mainframe.editor3d
        # through this dialog's own editor3d/context/config/Refresh
        # forwarding -- self.panel is a plain QWidget with none of that.
        self.canvas = _canvas_3d.Canvas3D(
            self, Config.editor_3d, size=(w, h))

        self.controls = QtWidgets.QTabWidget(self.panel)

        self.housing: _housing_obj.Housing = None
        self.cavity_panel: _cavity_panel.CavityPanel = None
        self.accessory_panel: _accessory_panel.AccessoryPanel = None
        self._selected_obj = None
        self.surface_overlay: SurfaceOverlay | None = None

        # ── surface-picking state ─────────────────────────────────────────────
        self.vertices: np.ndarray | None = None
        self.surfaces: list["_mesh_surface.Surface"] = []
        self._picker: _MeshSurfacePicker | None = None
        self.select_mode: str | None = None
        # Plane groups: each entry is a list of
        # surface indices on one clicked plane.
        self.wire_plane_groups: list[list[int]] = []
        self.term_plane_groups: list[list[int]] = []
        # Seed surface index per group — used to
        # re-expand when tolerance changes.
        self.wire_plane_seeds: list[int] = []
        self.term_plane_seeds: list[int] = []
        # Per-group sets of surfaces the user manually removed;
        # excluded from re-expansion.
        self.wire_plane_excludes: list[set[int]] = []
        self.term_plane_excludes: list[set[int]] = []
        # Plane distance tolerance for coplanar grouping.
        self.plane_tol: float = 0.05
        # Individual terminal surfaces (Add Terminal mode)
        self.terminal_surf_idxs: list[int] = []
        self.terminal_surf_colors: dict[int, tuple[float, float, float]] = {}
        self.terminal_overrides: dict[int, str] = {}
        self.term_color_idx: int = 0
        # Tree selection: global surface indices currently highlighted in
        # each tree, independent of one another -- both trees are visible
        # and interactive simultaneously now, not mode-gated.
        self.wire_sel_surf_idxs: set[int] = set()
        self.term_sel_surf_idxs: set[int] = set()
        # Per-surface area cache (world-space, from MeshSurfacePicker
        # surfaces) -- cheap to compute but shared by every plane-tree
        # reload and the "Group by Size" view, so memoize it.
        self._surface_area_cache: dict[int, float] = {}
        # Surfaces highlighted because the matching cavity tab is selected.
        # -1 = none (cavity loaded from DB has no session-time surface index).
        self.selected_cavity_wire_si: int = -1
        self.selected_cavity_term_si: int = -1
        self.length_factor: float = 1.0
        self.surface_filter: _SurfaceSelectFilter | None = None

        # ── manual cavity drawing (single-plane housings) ──────────────────────
        # Drawn through cavity_paint_dialog.CavityPaintDialog (a 2-D paint-
        # style editor opened on a flattened projection of the selected
        # terminal plane) when the housing has no distinct recessed mesh
        # surface per cavity.

        # Finalized manual draws: [{'kind': 'circle'|'rect', 'params': {...}}]
        # params schema matches connector_analysis.classify_loop's output.
        self.manual_cavities: list[dict] = []

        # ── hole selection (housings whose cavities are holes cut through a
        # surface rather than recessed surfaces of their own) ────────────────
        # Seed surface index of every terminal plane group whose holes were
        # selected instead of the plane itself (right-click menu on the
        # terminal tree). Keyed by seed, not group index, so it survives
        # groups being added/removed.
        self.term_inverted_seeds: set[int] = set()

        # Holes of the inverted groups, rebuilt by _rebuild_hole_cavities():
        # [{'kind', 'params', 'source_si'}]. Same kind/params schema as
        # manual_cavities, and analysed/committed through that same path
        # (synthetic 3D marker) -- they only differ in where they come from.
        self.hole_cavities: list[dict] = []

        # surface index -> that surface's holes (independent of the plane
        # tolerance, and the loop extraction isn't free, so memoized).
        self._surface_holes_cache: dict[int, list[dict]] = {}

        # ── analysis preview state ────────────────────────────────────────────
        self.analysis_selected: int = -1

        # Relocated at the end of __init__ to sit left of the dialog's own
        # OK button, separated from OK/Cancel by a gap, once
        # self.button_box exists.
        self._btn_accept_cavities = QtWidgets.QPushButton('Accept Cavities')
        self._btn_accept_cavities.setStyleSheet(
            'QPushButton { padding: 4px 12px; }')

        self._btn_accept_cavities.clicked.connect(self._on_accept_cavities)

        # ── bottom area: a single always-present notebook. The picking
        # trees live in their own tab ("Cavity Detection") alongside
        # Cavities/Accessories (added later, in SetValue) instead of being
        # swapped away to a separate page -- this lets the user come back
        # to picking after Accept Cavities instead of it being one-way.
        # No hard maximumHeight here: self.controls is now a direct
        # splitter pane below, and a fixed ceiling fights the splitter's
        # own size negotiation -- it can freeze the sash once the pane's
        # natural minimum size gets close to that ceiling. The splitter's
        # initial setSizes(...) call below picks a sane starting split
        # instead; dragging is then unconstrained beyond each pane's own
        # natural minimum size.
        self._picking_page = QtWidgets.QWidget(self.controls)
        picking_layout = QtWidgets.QVBoxLayout(self._picking_page)
        picking_layout.setContentsMargins(4, 4, 4, 4)
        picking_layout.setSpacing(4)

        # Wire/terminal pick mode is no longer toggled by a button here --
        # selecting an item (including the "Click me to add surfaces."
        # placeholder) in the wire or terminal tree itself now arms that
        # side's pick mode (see _on_wire_sel_changed/_on_term_sel_changed).
        settings_row = QtWidgets.QHBoxLayout()

        self._len_label = QtWidgets.QLabel('Length: 100%', self._picking_page)
        self._len_slider = QtWidgets.QSlider(
            QtCore.Qt.Orientation.Horizontal, self._picking_page)

        self._len_slider.setRange(10, 100)
        self._len_slider.setValue(100)
        self._len_slider.setFixedWidth(120)

        settings_row.addWidget(self._len_label)
        settings_row.addWidget(self._len_slider)
        settings_row.addSpacing(12)

        self._tol_label = QtWidgets.QLabel('Tol: 0.05', self._picking_page)

        self._tol_slider = QtWidgets.QSlider(
            QtCore.Qt.Orientation.Horizontal, self._picking_page)

        # 0.01 – 0.50 in 0.01 steps
        self._tol_slider.setRange(1, 50)

        # default 0.05
        self._tol_slider.setValue(5)

        self._tol_slider.setFixedWidth(100)
        settings_row.addWidget(self._tol_label)
        settings_row.addWidget(self._tol_slider)
        settings_row.addStretch(1)

        self._len_slider.valueChanged.connect(self._on_length_changed)
        self._tol_slider.valueChanged.connect(self._on_tol_changed)

        picking_layout.addLayout(settings_row)

        trees_row = QtWidgets.QHBoxLayout()

        self.wire_tree_panel = _tree_panels.PlaneTreePanel(
            self._picking_page, is_terminal=False, caption='Wire-Side Surfaces')
        self.term_tree_panel = _tree_panels.PlaneTreePanel(
            self._picking_page, is_terminal=True, caption='Terminal-Side Surfaces')
        self.cavity_tree_panel = _tree_panels.CavityTreePanel(
            self._picking_page, caption='Detected Cavities')

        arrow_col = QtWidgets.QVBoxLayout()
        arrow_col.addStretch(1)
        self._btn_analyze = QtWidgets.QPushButton('→', self._picking_page)
        self._btn_analyze.setEnabled(False)
        analyze_font = self._btn_analyze.font()
        analyze_font.setPointSize(analyze_font.pointSize() + 8)
        analyze_font.setBold(True)
        self._btn_analyze.setFont(analyze_font)
        self._btn_analyze.setFixedSize(44, 44)
        self._btn_analyze.setToolTip('Analyze')
        arrow_col.addWidget(self._btn_analyze)
        arrow_col.addStretch(1)

        trees_row.addWidget(self.wire_tree_panel, 1)
        trees_row.addWidget(self.term_tree_panel, 1)
        trees_row.addLayout(arrow_col)
        trees_row.addWidget(self.cavity_tree_panel, 1)

        picking_layout.addLayout(trees_row, 1)

        self._edit_panel = _analysis_panel.EditPanel(self._picking_page)
        picking_layout.addWidget(self._edit_panel)

        # First tab added to an empty QTabWidget becomes current immediately
        # (before currentChanged is connected below), so Accept Cavities'
        # initial visibility is set explicitly rather than relying on that
        # first, unobserved signal.
        self.controls.addTab(self._picking_page, 'Cavity Detection')
        self._btn_accept_cavities.setVisible(True)
        self.controls.currentChanged.connect(self._on_controls_tab_changed)

        self.wire_tree_panel.selectionChanged.connect(self._on_wire_sel_changed)
        self.wire_tree_panel.removeRequested.connect(self._on_wire_remove)
        self.wire_tree_panel.removeAllRequested.connect(self._on_remove_all_wire)

        self.term_tree_panel.selectionChanged.connect(self._on_term_sel_changed)
        self.term_tree_panel.removeRequested.connect(self._on_term_remove)
        self.term_tree_panel.drawCavitiesRequested.connect(self._on_draw_cavities_requested)
        self.term_tree_panel.removeManualRequested.connect(self._on_remove_manual_cavity)
        self.term_tree_panel.invertHolesRequested.connect(self._on_term_invert_holes)
        self.term_tree_panel.addTerminalToggled.connect(self._on_add_terminal_toggled)
        self.term_tree_panel.clearTerminalsRequested.connect(self._clear_terminals)

        self.cavity_tree_panel.selectionChanged.connect(
            self._on_cavity_tree_sel_changed)
        self.cavity_tree_panel.removeAllRequested.connect(
            self._on_remove_all_cavities)

        self._edit_panel.itemChanged.connect(self._on_cavity_item_edited)

        self._btn_analyze.clicked.connect(self.run_analysis)

        # ── main layout ───────────────────────────────────────────────────────
        # A draggable sash between the canvas and the notebook below it, so
        # the user can trade canvas height for more room to work in the
        # trees, or vice versa.
        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical, self.panel)
        splitter.setHandleWidth(3)
        splitter.addWidget(self.canvas)
        splitter.addWidget(self.controls)
        # Dragging the sash overrides these, but on an ordinary dialog
        # resize the canvas should absorb the extra/lost space, not the
        # (already height-capped) controls area below it.
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([600, 340])

        v_layout = QtWidgets.QVBoxLayout(self.panel)
        v_layout.addWidget(splitter, 1)

        # ── relocate Accept Cavities next to the dialog's own OK/Cancel ───────
        # BaseDialog.__init__ already built its own bottom row as
        # `root.addWidget(self.button_box)` -- pull button_box back out and
        # rebuild that row as [stretch, Accept Cavities, vline, button_box]
        # so the whole cluster sits at the right edge of the dialog (like
        # OK/Cancel always have), with Accept Cavities just a small ~20px
        # gap (a vertical rule sunk into the middle of it) away from OK --
        # visually separate from the OK/Cancel pair, not clear across the
        # dialog from it.
        accept_sep = QtWidgets.QFrame(self)
        accept_sep.setFrameShape(QtWidgets.QFrame.Shape.VLine)
        accept_sep.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)

        root_layout = self.layout()
        button_box_idx = root_layout.indexOf(self.button_box)
        root_layout.removeWidget(self.button_box)

        bottom_row = QtWidgets.QHBoxLayout()
        bottom_row.addStretch(1)
        bottom_row.addWidget(self._btn_accept_cavities)
        bottom_row.addSpacing(8)
        bottom_row.addWidget(accept_sep)
        bottom_row.addSpacing(8)
        bottom_row.addWidget(self.button_box)
        root_layout.insertLayout(button_box_idx, bottom_row)

    @property
    @_check_types.do
    def can_select(self) -> bool:
        """
        Whether clicking may select objects in the 3D scene.

        :returns: ``False`` while a surface pick mode is active.
        :rtype: bool
        """

        return self.select_mode not in ('wire', 'terminal_plane', 'terminal')

    # ── SetValue ──────────────────────────────────────────────────────────────

    @_check_types.do
    def SetValue(self, db_obj: "_global_housing.Housing") -> None:
        """
        Load a catalog housing into the dialog.

        Creates the 3D housing, the cavity and accessory tabs, the surface
        picking filter and overlay, and finds the planar surfaces of the mesh.

        :param db_obj: Housing to edit.
        :type db_obj: :class:`~harness_designer.database.global_db.housing.Housing`
        """

        self.db_obj = db_obj

        self.housing = _housing_obj.Housing(self, db_obj)

        self.cavity_panel = _cavity_panel.CavityPanel(
            self, self.controls, self.housing.obj3d)

        self.accessory_panel = _accessory_panel.AccessoryPanel(
            self, self.controls, self.housing.obj3d)

        self.controls.addTab(self.cavity_panel, 'Cavities')
        self.controls.addTab(self.accessory_panel, 'Accessories')

        self.cavity_panel.cavitySelected.connect(self._on_cavity_selected)

        # Install surface-picking event filter on the inner GL widget
        self.surface_filter = _SurfaceSelectFilter(self)
        self.surface_overlay = SurfaceOverlay(self.canvas._canvas, self)  # NOQA

        # Housing3D pre-bakes model.angle3d / model.position3d into the VBO so
        # its own position/angle/scale are identity.  MeshSurfacePicker therefore
        # works in world space — no additional transform is applied to the ray.
        self._picker = _MeshSurfacePicker(self.housing.obj3d, self.canvas)

        # (N*3, 3) float64, world space
        self.vertices = self._picker.vertices

        # MeshSurfacePicker.Surface list
        self.surfaces = self._picker.surfaces

        # Populates both trees with their "Click me to add surfaces."
        # placeholder -- without this, the trees start out genuinely empty
        # (no rows at all, placeholder included) and the user would have
        # nothing to click to ever enter wire/terminal pick mode.
        self._reload_wire_tree()
        self._reload_term_tree()

        self.wire_tree_panel.set_info(
            f'Mesh loaded — {len(self.surfaces)} surfaces detected')

        self.update()

    # ── surface picking ───────────────────────────────────────────────────────

    @_check_types.do
    def pick_surface_at(self, px: int, py: int) -> int:
        """
        Return the mesh surface under a canvas position.

        :param px: X position on the canvas in pixels.
        :type px: int

        :param py: Y position on the canvas in pixels.
        :type py: int

        :returns: Surface index, or ``-1`` if nothing was hit or there is no
                  picker.
        :rtype: int
        """

        if self._picker is None:
            return -1

        idx, _ = self._picker.pick_surface_at(px, py)

        return idx

    # ── selection modes ───────────────────────────────────────────────────────

    @_check_types.do
    def _next_color(self) -> tuple[float, float, float]:
        """
        Return the next colour for an individually picked terminal surface.

        :returns: ``(r, g, b)`` in the range 0 - 1, cycling through the palette.
        :rtype: tuple[float, float, float]
        """

        col = _TERMINAL_COLORS[self.term_color_idx % len(_TERMINAL_COLORS)]
        self.term_color_idx += 1

        return col

    @_check_types.do
    def _on_add_terminal_toggled(self, checked: bool) -> None:
        """
        Enter or leave the mode that picks individual terminal recesses.

        :param checked: ``True`` to enter the mode.
        :type checked: bool
        """

        if checked:
            # Clear both plane trees' own selections first, while
            # select_mode still holds whatever it was before -- lets their
            # reentrant selectionChanged handlers (fired by clearSelection()
            # below) correctly notice they're no longer the active mode
            # before this method claims it explicitly.
            self.wire_tree_panel.clear_tree_selection()
            self.term_tree_panel.clear_tree_selection()
            self.select_mode = 'terminal'
            self.wire_tree_panel.set_info('')
            self.term_tree_panel.set_info(
                'Click individual terminal recesses to add/remove')
        else:
            if self.select_mode == 'terminal':
                self.select_mode = None
            self.term_tree_panel.set_info('')

    @_check_types.do
    def _manual_cavity_idxs_for_plane(
        self, normal: np.ndarray, plane_dist: float,
    ) -> list[int]:
        """
        Return the hand drawn cavities that lie on a plane.

        This is the same geometric match that :meth:`_manual_covered_group_idxs`
        uses, but it returns indexes into :attr:`manual_cavities` instead of
        plane group indexes.

        :param normal: Unit normal of the plane.
        :type normal: :class:`numpy.ndarray`

        :param plane_dist: Signed distance of the plane from the origin.
        :type plane_dist: float

        :returns: Indexes into :attr:`manual_cavities`.
        :rtype: list[int]
        """

        tol = self.plane_tol
        result = []

        for i, m in enumerate(self.manual_cavities):
            n = np.asarray(m['params']['normal'], dtype=np.float64)
            n /= np.linalg.norm(n) + 1e-12
            d = float(np.asarray(m['params']['center'], dtype=np.float64) @ n)

            if float(np.dot(n, normal)) > 0.98 and abs(d - plane_dist) < tol:
                result.append(i)

        return result

    @_check_types.do
    def _on_draw_cavities_requested(self, group_idx: int) -> None:
        """
        Open the paint dialog to draw cavities on a terminal plane.

        The plane group's boundary loops and the shapes already drawn on that
        plane are projected into local 2D coordinates.  If the paint dialog is
        accepted, its shapes replace the ones that were on the plane.

        :param group_idx: Index into the terminal plane groups.
        :type group_idx: int
        """

        if not (0 <= group_idx < len(self.term_plane_seeds)):
            return

        seed = self.term_plane_seeds[group_idx]
        if not (0 <= seed < len(self.surfaces)):
            return

        surf = self.surfaces[seed]
        normal = np.asarray(surf.normal, dtype=np.float64)
        normal /= np.linalg.norm(normal) + 1e-12
        plane_dist = float(surf.plane_dist)
        anchor = normal * plane_dist
        u, v = _analysis.plane_frame(normal)

        tri_indices = [
            ti for si in self.term_plane_groups[group_idx]
            for ti in self.surfaces[si].tri_indices
        ]
        loops = _analysis.extract_boundary_loops(tri_indices, self.vertices)

        outline_loops = []
        for loop in loops:
            rel = loop.astype(np.float64) - anchor
            outline_loops.append(
                [(float(p @ u), float(p @ v)) for p in rel])

        existing_idxs = self._manual_cavity_idxs_for_plane(normal, plane_dist)
        existing_shapes = []
        for i in existing_idxs:
            m = self.manual_cavities[i]
            center = np.asarray(m['params']['center'], dtype=np.float64)
            rel = center - anchor
            shape = dict(kind=m['kind'], x=float(rel @ u), y=float(rel @ v))

            if m['kind'] == 'circle':
                shape['radius'] = float(m['params']['radius'])
            else:
                shape['half_w'] = float(m['params']['half_w'])
                shape['half_h'] = float(m['params']['half_h'])

            existing_shapes.append(shape)

        dialog = _cavity_paint_dialog.CavityPaintDialog(
            self, outline_loops, existing_shapes)

        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return

        for i in sorted(existing_idxs, reverse=True):
            self.manual_cavities.pop(i)

        for shape in dialog.result_shapes():
            center = (anchor + shape['x'] * u + shape['y'] * v).astype(np.float32)
            params = dict(
                normal=normal.astype(np.float32), u=u.astype(np.float32),
                v=v.astype(np.float32), center=center,
                radius=float(shape['radius']),
                half_w=float(shape['half_w']), half_h=float(shape['half_h']))

            self.manual_cavities.append(dict(kind=shape['kind'], params=params))

        self._reload_term_tree()
        self._update_analyze_enabled()

        if self.surface_overlay is not None:
            self.surface_overlay.update()

        n = len(self.manual_cavities)
        self.term_tree_panel.set_info(
            f'{n} cavity shape{"s" if n != 1 else ""} drawn manually.'
            f' Run Analyze when ready.' if n else 'No manually-drawn cavities.')

    @_check_types.do
    def _on_remove_manual_cavity(self, idxs: list) -> None:
        """
        Delete hand drawn cavities.

        :param idxs: Indexes into :attr:`manual_cavities`.
        :type idxs: list
        """

        if not idxs:
            return

        for i in sorted(set(idxs), reverse=True):
            if 0 <= i < len(self.manual_cavities):
                self.manual_cavities.pop(i)

        self._reload_term_tree()
        self._update_analyze_enabled()

        if self.surface_overlay is not None:
            self.surface_overlay.update()

        n = len(self.manual_cavities)
        self.term_tree_panel.set_info(
            f'{n} cavity shape{"s" if n != 1 else ""} drawn manually.'
            if n else 'All manually-drawn cavities removed.')

    @_check_types.do
    def assign_surface(self, idx: int) -> None:
        """
        Apply a surface picked on the canvas to the active pick mode.

        In the wire and terminal plane modes the surface's plane is added or
        removed. In the individual terminal mode the single surface is added or
        removed.

        :param idx: Index of the picked surface.
        :type idx: int
        """

        if self.select_mode in ('wire', 'terminal_plane'):
            self._toggle_plane_group(idx)

        elif self.select_mode == 'terminal':
            if idx in self.terminal_surf_idxs:
                self.terminal_surf_idxs.remove(idx)
                self.terminal_surf_colors.pop(idx, None)
                self.term_tree_panel.set_info(
                    f'Terminal removed ({len(self.terminal_surf_idxs)} selected)')
            else:
                color = self._next_color()
                self.terminal_surf_idxs.append(idx)
                self.terminal_surf_colors[idx] = color
                self.term_tree_panel.set_info(
                    f'Terminal added ({len(self.terminal_surf_idxs)} selected)')

            self._update_analyze_enabled()

        if self.surface_overlay is not None:
            self.surface_overlay.update()

    @_check_types.do
    def _coplanar_idxs(self, idx: int) -> list[int]:
        """
        Return the surfaces on the same plane as a surface.

        The plane distance tolerance is :attr:`plane_tol`.

        :param idx: Index of the reference surface.
        :type idx: int

        :returns: Surface indexes, including ``idx``.
        :rtype: list[int]
        """

        ref = self.surfaces[idx]
        tol = self.plane_tol

        return [
            i for i, s in enumerate(self.surfaces)
            if (float(np.dot(s.normal, ref.normal)) > 0.98
                and abs(s.plane_dist - ref.plane_dist) < tol)
        ]

    @_check_types.do
    def _toggle_plane_group(self, idx: int) -> None:
        """
        Add or remove the plane of a picked surface.

        Works on the wire or the terminal groups depending on
        :attr:`select_mode`. If the surface, or any surface coplanar with it, is
        already in a group that group is removed, otherwise a new group is
        added.  The tree is kept selected so that pick mode stays active.

        :param idx: Index of the picked surface.
        :type idx: int
        """

        is_wire = self.select_mode == 'wire'
        groups = self.wire_plane_groups if is_wire else self.term_plane_groups
        seeds = self.wire_plane_seeds if is_wire else self.term_plane_seeds
        excludes = self.wire_plane_excludes if is_wire else self.term_plane_excludes
        panel = self.wire_tree_panel if is_wire else self.term_tree_panel
        label = 'Wire' if is_wire else 'Terminal'

        plane_idxs = self._coplanar_idxs(idx)
        idx_set = set(plane_idxs)

        # Find if the clicked surface already belongs to any existing group.
        existing = next(
            (gi for gi, g in enumerate(groups) if idx in g or idx_set.intersection(g)),
            None)

        if existing is not None:
            groups.pop(existing)
            seeds.pop(existing)
            excludes.pop(existing)
            n = len(groups)

            panel.set_info(
                f'{label}: plane removed ({n} plane{"s" if n != 1 else ""} selected)')
        else:
            groups.append(plane_idxs)
            seeds.append(idx)
            excludes.append(set())
            n = len(groups)

            panel.set_info(
                f'{label}: {len(plane_idxs)} surface'
                f'{"s" if len(plane_idxs) != 1 else ""} added'
                f' ({n} plane{"s" if n != 1 else ""} total)')

        if is_wire:
            self._reload_wire_tree()
        else:
            self._reload_term_tree()

        # Keep this tree "active" after the reload's fresh (unselected)
        # rebuild -- select_mode is derived from tree selection now, so
        # without this a single 3D-canvas click would add the plane and
        # then immediately fall back out of pick mode.
        panel.select_last_top_level()

        self._update_analyze_enabled()

    @_check_types.do
    def _surface_area(self, si: int) -> float:
        """
        Return the area of a surface, computing it once.

        :param si: Surface index.
        :type si: int

        :returns: Area in mesh units squared.
        :rtype: float
        """

        if si not in self._surface_area_cache:
            self._surface_area_cache[si] = _analysis.surface_area(
                self.surfaces[si], self.vertices)

        return self._surface_area_cache[si]

    @_check_types.do
    def _reload_wire_tree(self) -> None:
        """
        Refill the wire side tree from the wire plane groups.
        """

        areas = {si: self._surface_area(si)
                 for group in self.wire_plane_groups for si in group}

        self.wire_tree_panel.load(self.wire_plane_groups, self.surfaces, areas)

    @_check_types.do
    def _reload_term_tree(self) -> None:
        """
        Refill the terminal side tree and rebuild the selected holes.

        Every change to the terminal plane groups ends up here, so this is the
        one place where the hole list is kept in step with them.
        """

        areas = {si: self._surface_area(si)
                 for group in self.term_plane_groups for si in group}

        # Every change to the terminal plane groups (add/remove/re-expand/
        # clear) ends up here, so this is the one place the hole list is
        # kept in step with them.
        self._rebuild_hole_cavities()

        group_holes: dict[int, int] = {}
        for gi, seed in enumerate(self.term_plane_seeds):
            if seed in self.term_inverted_seeds:
                group_holes[gi] = sum(
                    1 for h in self.hole_cavities
                    if h['source_si'] in self.term_plane_groups[gi])

        self.term_tree_panel.load(
            self.term_plane_groups, self.surfaces, areas, group_holes,
            self.manual_cavities)

    @_check_types.do
    def _surface_holes(self, si: int) -> list[dict]:
        """
        Return the holes of a surface, computing them once.

        :param si: Surface index.
        :type si: int

        :returns: ``{'kind', 'params'}`` dicts, see
                  :func:`~.connector_analysis.surface_holes`.
        :rtype: list[dict]
        """

        if si not in self._surface_holes_cache:
            self._surface_holes_cache[si] = _analysis.surface_holes(
                self.surfaces[si], self.vertices)

        return self._surface_holes_cache[si]

    @_check_types.do
    def _rebuild_hole_cavities(self) -> None:
        """
        Rebuild :attr:`hole_cavities` from the inverted terminal plane groups.

        Inverted markers of plane groups that no longer exist are dropped first,
        so a plane that is picked again later starts out as a plain plane.
        """

        # A group that no longer exists can't stay inverted -- if its seed
        # surface is picked again later it starts out as a plain plane.
        self.term_inverted_seeds.intersection_update(self.term_plane_seeds)

        holes: list[dict] = []
        for gi, seed in enumerate(self.term_plane_seeds):
            if seed not in self.term_inverted_seeds:
                continue

            for si in self.term_plane_groups[gi]:
                for hole in self._surface_holes(si):
                    holes.append(dict(
                        kind=hole['kind'], params=hole['params'], source_si=si))

        self.hole_cavities = holes

    @_check_types.do
    def _on_term_invert_holes(self, group_idxs: list) -> None:
        """
        Switch plane groups between selecting the surface and selecting its
        holes.

        This is for housings whose cavities are holes cut through a face rather
        than recessed surfaces the picker can click.  If all of the given groups
        are inverted they are restored, otherwise every group that has holes is
        inverted.

        :param group_idxs: Indexes into the terminal plane groups.
        :type group_idxs: list
        """

        group_idxs = [g for g in group_idxs
                      if 0 <= g < len(self.term_plane_seeds)]
        if not group_idxs:
            return

        seeds = [self.term_plane_seeds[g] for g in group_idxs]

        if all(seed in self.term_inverted_seeds for seed in seeds):
            self.term_inverted_seeds.difference_update(seeds)
            message = 'Terminal: surface selection restored'
        else:
            n_inverted = 0
            for g, seed in zip(group_idxs, seeds):
                if seed in self.term_inverted_seeds:
                    continue

                if any(self._surface_holes(si)
                       for si in self.term_plane_groups[g]):
                    self.term_inverted_seeds.add(seed)
                    n_inverted += 1

            if not n_inverted:
                self.term_tree_panel.set_info(
                    'No holes found in the selected plane(s).')
                return

            message = (f'Terminal: holes selected instead of the surface'
                       f' on {n_inverted} plane{"s" if n_inverted != 1 else ""}'
                       f' — run Analyze when ready')

        self._reload_term_tree()

        # The rebuild dropped the tree selection; put it back so the plane
        # stays selected (and pick mode stays armed) like before.
        self.term_tree_panel.select_groups(group_idxs)
        self.term_tree_panel.set_info(message)

        self._update_analyze_enabled()

        if self.surface_overlay is not None:
            self.surface_overlay.update()

    @_check_types.do
    def _update_analyze_enabled(self) -> None:
        """
        Enable the Analyze button when there is something to analyze.

        That takes at least one wire plane and at least one terminal plane,
        terminal surface, hand drawn cavity or selected hole.
        """

        enabled = bool(self.wire_plane_groups) and bool(
            self.term_plane_groups or self.terminal_surf_idxs or
            self.manual_cavities or self.hole_cavities)

        self._btn_analyze.setEnabled(enabled)

    # ── analysis ──────────────────────────────────────────────────────────────

    @_check_types.do
    def _manual_covered_group_idxs(self) -> set:
        """
        Return the terminal plane groups that must not be analyzed as surfaces.

        A group is covered when its holes are selected, or when it is coplanar
        with a hand drawn cavity or selected hole, since the original single
        surface is then ignored.  The match is geometric rather than index
        based, so it stays correct while groups are added and removed
        independently of the drawn shapes.

        :returns: Indexes into the terminal plane groups.
        :rtype: set
        """

        tol = self.plane_tol
        covered = set()

        # A plane whose holes were selected is covered outright -- its
        # surface is never itself a cavity.
        for gi, seed in enumerate(self.term_plane_seeds):
            if seed in self.term_inverted_seeds:
                covered.add(gi)

        for m in self.manual_cavities + self.hole_cavities:
            n = np.asarray(m['params']['normal'], dtype=np.float64)
            n /= np.linalg.norm(n) + 1e-12
            d = float(np.asarray(m['params']['center'], dtype=np.float64) @ n)

            for gi, seed in enumerate(self.term_plane_seeds):
                s = self.surfaces[seed]

                if (float(np.dot(s.normal, n)) > 0.98 and
                        abs(float(s.plane_dist) - d) < tol):
                    covered.add(gi)

        return covered

    @_check_types.do
    def _match_wire_surface(self, n_t: np.ndarray, boundary_pts: np.ndarray,
                            wire_surf_items: list[tuple[int, "_mesh_surface.Surface"]]
                            ) -> tuple[int | None, _Union["_mesh_surface.Surface", None], np.ndarray | None]:
        """
        Find the wire side surface that belongs to a terminal shape.

        The wanted surface fully contains the terminal shape's own footprint
        once extruded straight along the terminal normal.  Merely being the
        nearest in cross section is not enough, a nearby but wrong wire surface
        (too small, or belonging to a different cavity) must never be picked
        just because its centroid happens to be close.  When more than one
        surface contains the shape the one with the smallest area wins.

        When none contains it, the nearest in cross section is used so that a
        hairline containment miss from mesh imprecision does not drop the
        cavity.

        :param n_t: Unit normal of the terminal side.
        :type n_t: :class:`numpy.ndarray`

        :param boundary_pts: ``(N, 3)`` outline points of the terminal shape.
        :type boundary_pts: :class:`numpy.ndarray`

        :param wire_surf_items: ``(surface index, surface)`` pairs to choose
                                from.
        :type wire_surf_items: list[tuple[int, :class:`~harness_designer.utils.mesh_surface.Surface`]]

        :returns: ``(surface index, surface, centroid)`` of the match, all
                  ``None`` if there are no candidates.
        :rtype: tuple[int | None, :class:`~harness_designer.utils.mesh_surface.Surface` | None, :class:`numpy.ndarray` | None]
        """

        best_ws_si = None
        best_ws = None
        best_wc = None
        best_area = float('inf')

        for wsi, ws in wire_surf_items:
            ws_n = ws.normal.astype(np.float64)
            ws_n /= np.linalg.norm(ws_n) + 1e-12

            denom = float(np.dot(ws_n, n_t))
            if abs(denom) < 1e-9:
                continue

            # Extrude each boundary point straight along the terminal's own
            # normal until it reaches this candidate's plane.
            t = (float(ws.plane_dist) - boundary_pts @ ws_n) / denom
            projected = boundary_pts + t[:, None] * n_t

            if not _analysis.surface_contains_points(ws, projected, self.vertices):
                continue

            area = _analysis.surface_area(ws, self.vertices)
            if area < best_area:
                best_area = area
                best_ws_si = wsi
                best_ws = ws
                best_wc = _analysis.surface_centroid(ws, self.vertices)

        if best_ws_si is None:
            # No candidate fully contains the projected shape -- fall back
            # to nearest-in-cross-section so a hairline containment miss
            # (real-world mesh imprecision) doesn't just drop the cavity.
            c_t = boundary_pts.mean(axis=0)
            c_t_perp = c_t - float(np.dot(c_t, n_t)) * n_t
            best_d = float('inf')

            for wsi, ws in wire_surf_items:
                wc = _analysis.surface_centroid(ws, self.vertices)
                c_w_perp = wc - float(np.dot(wc, n_t)) * n_t
                d = float(np.linalg.norm(c_t_perp - c_w_perp))

                if d < best_d:
                    best_d = d
                    best_ws_si, best_ws, best_wc = wsi, ws, wc

        return best_ws_si, best_ws, best_wc

    @_check_types.do
    def run_analysis(self) -> None:
        """
        Detect cavities from the selected surfaces and shapes and preview them.

        Each selected terminal surface that is not covered by a drawn shape or
        selected hole has its footprint classified, and each drawn shape or hole
        is used as it is.  All are matched with a wire side surface to get their
        length. A terminal surface whose analysis raises is left out.

        The results are sorted top to bottom and left to right, numbered after
        the existing cavities and loaded into the detected cavity list.  Nothing
        reaches the database until "Accept Cavities" is clicked.
        """

        covered_groups = self._manual_covered_group_idxs()

        all_terminal = [i for gi, grp in enumerate(self.term_plane_groups)
                        if gi not in covered_groups
                        for i in grp]

        for i in self.terminal_surf_idxs:
            if i not in all_terminal:
                all_terminal.append(i)

        # Flatten all selected wire surfaces, keeping their picker surface index.
        wire_surf_items: list[tuple[int, "_mesh_surface.Surface"]] = [(si, self.surfaces[si])
                                                     for grp in self.wire_plane_groups
                                                     for si in grp]

        results = []
        for ti in all_terminal:
            term_surf = self.surfaces[ti]
            n_t = term_surf.normal.astype(np.float64)
            n_t /= np.linalg.norm(n_t) + 1e-12

            try:
                kind, params = _analysis.get_surface_shape(
                    term_surf, self.vertices)

                override = self.terminal_overrides.get(ti)
                if override in ('circle', 'rect'):
                    kind = override

                boundary_pts = np.array(
                    _shape_polygon_points(kind, params), dtype=np.float64)

                best_ws_si, best_ws, best_wc = self._match_wire_surface(
                    n_t, boundary_pts, wire_surf_items)

                (kind, params,
                 verts, _norms) = _analysis.generate_terminal_geometry(
                    term_surf, best_ws, self.vertices,
                    kind_override=self.terminal_overrides.get(ti),
                    length_factor=self.length_factor,
                )
            except Exception:  # NOQA
                continue

            d_start = term_surf.plane_dist
            d_full = float(np.dot(best_wc, n_t))
            d_end = d_start + (d_full - d_start) * self.length_factor

            center = np.array(params['center'], dtype=np.float64)
            u_ax, v_ax = _analysis.plane_frame(n_t)
            proj_u = float(center @ u_ax)
            proj_v = float(center @ v_ax)
            # Just this cavity's own surfaces -- not _group_containing's
            # whole coplanar-selection group, which can span several
            # cavities that happen to share a plane (see wire_is_shared
            # below for the legitimate wire-side sharing case).
            wire_indices = [best_ws_si]
            term_indices = [ti]

            results.append((kind, params, d_start, d_end, proj_u, proj_v, verts,
                            best_ws_si, ti, False, wire_indices, term_indices))

        # Manually-drawn cavities: kind/params are already known (from the
        # user's drag), so skip generate_terminal_geometry's mesh-boundary
        # shape detection and go straight to generate_hole_geometry — only
        # the matching wire-side plane still needs to be found, to compute
        # the cavity's length. Holes selected in place of a plane's surface
        # take exactly the same route: no cavity-shaped mesh surface of
        # their own, so they're committed as manual (synthetic-marker)
        # cavities, which is what makes them selectable in the 3D editor.
        for m in self.manual_cavities + self.hole_cavities:
            params = dict(m['params'])
            n_t = np.asarray(params['normal'], dtype=np.float64)
            n_t /= np.linalg.norm(n_t) + 1e-12
            c_t = np.asarray(params['center'], dtype=np.float64)

            boundary_pts = np.array(
                _shape_polygon_points(m['kind'], params), dtype=np.float64)

            best_ws_si, _best_ws, best_wc = self._match_wire_surface(
                n_t, boundary_pts, wire_surf_items)

            d_start = float(c_t @ n_t)
            d_full = float(best_wc @ n_t)
            d_end = d_start + (d_full - d_start) * self.length_factor

            verts, _norms = _analysis.generate_hole_geometry(
                m['kind'], params, d_start, d_end)

            u_ax, v_ax = _analysis.plane_frame(n_t)
            proj_u = float(c_t @ u_ax)
            proj_v = float(c_t @ v_ax)
            wire_indices = [best_ws_si]

            results.append(
                (m['kind'], params, d_start, d_end, proj_u, proj_v, verts,
                 best_ws_si, -1, True, wire_indices, []))

        if not results:
            self.cavity_tree_panel.set_info('Analysis produced no results.')
            return

        # Flag cavities whose matched wire-side surface is shared with
        # another cavity — real per-cavity wire-side mesh geometry doesn't
        # exist for these (the manufacturer modeled one continuous wire-side
        # wall), so match_cavity_surfaces() will render/click-test a
        # synthetic marker for the wire side instead, built from this
        # cavity's own OBB back face (already computed above from its
        # terminal-side footprint extruded to d_end) rather than the shared
        # real surface.
        wire_si_counts: dict = {}
        for r in results:
            wire_si = r[7]
            if wire_si >= 0:
                wire_si_counts[wire_si] = wire_si_counts.get(wire_si, 0) + 1

        # Sort: top-to-bottom (decreasing proj_v), left-to-right (increasing proj_u)
        results.sort(key=lambda r_: (-r_[5], r_[4]))

        # Build preview items — names continue from existing cavity count
        existing = len(self.cavity_panel.cavities) if self.cavity_panel else 0
        items = []
        for i, (kind, params, d_start, d_end, _pu, _pv, verts, wire_si,
                term_si, is_manual, wire_indices, term_indices) in enumerate(results):

            item = _analysis_panel.AnalysisItem(
                name=str(existing + i + 1),
                kind=kind,
                params=dict(params),   # copy so edits don't alias the source
                d_start=d_start,
                d_end=d_end,
                verts=verts,
                wire_surf_si=wire_si,
                term_surf_si=term_si,
                is_manual=is_manual,
                wire_surf_indices=wire_indices,
                term_surf_indices=term_indices,
                wire_is_shared=wire_si_counts.get(wire_si, 0) > 1,
            )
            items.append(item)

        self.analysis_selected = 0
        self.cavity_tree_panel.load(items)

        if self.surface_overlay is not None:
            self.surface_overlay.update()

        self.cavity_tree_panel.set_info(
            f'{len(results)} cavities detected — click Accept Cavities when ready.')

    @_check_types.do
    def _on_accept_cavities(self) -> None:
        """
        Commit the detected cavities and clear the picking state.

        This also releases the OK button for the rest of the session and
        switches to the "Cavities" tab.
        """

        if self.cavity_panel is not None:
            items = self.cavity_tree_panel.items()
            start_idx = len(self.cavity_panel.cavities)
            for i, item in enumerate(items):
                self.cavity_panel.commit_cavity(start_idx + i, item)

            self.cavity_tree_panel.load([])
            self._edit_panel.load(None)
            self.analysis_selected = -1

        self._clear_all()

        if self.surface_overlay is not None:
            self.surface_overlay.update()

        self._cavities_accepted = True
        self._ok_button.setEnabled(True)

        # Jump to the Cavities tab to show what was just committed --
        # this also hides Accept Cavities via _on_controls_tab_changed,
        # since it's no longer the tab being viewed.
        if self.cavity_panel is not None:
            self.controls.setCurrentWidget(self.cavity_panel)

    @_check_types.do
    def _on_controls_tab_changed(self, index: int) -> None:
        """
        Show "Accept Cavities" only on the detection tab and gate OK with it.

        :param index: Index of the newly shown tab.
        :type index: int
        """

        is_picking_tab = self.controls.widget(index) is self._picking_page
        self._btn_accept_cavities.setVisible(is_picking_tab)

        if not self._cavities_accepted:
            self._ok_button.setEnabled(not is_picking_tab)

    @_check_types.do
    def _on_cavity_tree_sel_changed(self, item_idxs: list) -> None:
        """
        Load the selected detected cavity into the edit panel.

        :param item_idxs: Selected rows, only the first is used.
        :type item_idxs: list
        """

        items = self.cavity_tree_panel.items()

        if item_idxs and 0 <= item_idxs[0] < len(items):
            self.analysis_selected = item_idxs[0]
            self._edit_panel.load(items[self.analysis_selected])
        else:
            self.analysis_selected = -1
            self._edit_panel.load(None)

        if self.surface_overlay is not None:
            self.surface_overlay.update()

    @_check_types.do
    def _on_remove_all_cavities(self) -> None:
        """
        Throw away all detected cavities that have not been accepted.
        """

        self.cavity_tree_panel.load([])
        self._edit_panel.load(None)
        self.analysis_selected = -1

        if self.surface_overlay is not None:
            self.surface_overlay.update()

        self.cavity_tree_panel.set_info('All detected cavities removed.')

    @_check_types.do
    def _on_cavity_item_edited(self) -> None:
        """
        Refresh the list labels and overlay after a detected cavity was edited.
        """

        self.cavity_tree_panel.refresh_labels()

        if self.surface_overlay is not None:
            self.surface_overlay.update()

    # ── toolbar helpers ───────────────────────────────────────────────────────

    @_check_types.do
    def _on_length_changed(self, value: int) -> None:
        """
        Set how much of the full cavity depth the next analysis uses.

        :param value: Slider value in percent.
        :type value: int
        """

        self._len_label.setText(f'Length: {value}%')
        self.length_factor = value / 100.0

    @_check_types.do
    def _on_tol_changed(self, value: int) -> None:
        """
        Set the plane distance tolerance and regroup the selected planes.

        :param value: Slider value in hundredths.
        :type value: int
        """

        self.plane_tol = value / 100.0
        self._tol_label.setText(f'Tol: {self.plane_tol:.2f}')
        self._reexpand_all_groups()

    @_check_types.do
    def _reexpand_all_groups(self) -> None:
        """
        Recompute every plane group from its seed surface.

        Surfaces the user removed from a group stay removed.
        """

        for i, seed in enumerate(self.wire_plane_seeds):
            expanded = self._coplanar_idxs(seed)
            self.wire_plane_groups[i] = [
                si for si in expanded if si not in self.wire_plane_excludes[i]]

        for i, seed in enumerate(self.term_plane_seeds):
            expanded = self._coplanar_idxs(seed)
            self.term_plane_groups[i] = [
                si for si in expanded if si not in self.term_plane_excludes[i]]

        self._reload_wire_tree()
        self._reload_term_tree()

        if self.surface_overlay is not None:
            self.surface_overlay.update()

    @_check_types.do
    def _clear_terminals(self) -> None:
        """
        Forget all terminal side picks, drawn cavities and selected holes.
        """

        self.term_plane_groups = []
        self.term_plane_seeds = []
        self.term_plane_excludes = []
        self.terminal_surf_idxs.clear()
        self.terminal_surf_colors.clear()
        self.terminal_overrides.clear()
        self.term_color_idx = 0
        self.manual_cavities = []
        self.term_inverted_seeds.clear()
        self.hole_cavities = []

        self.wire_tree_panel.clear_tree_selection()
        self.term_tree_panel.set_add_terminal_checked(False)
        self.select_mode = None

        self._reload_term_tree()
        self._update_analyze_enabled()

        if self.surface_overlay is not None:
            self.surface_overlay.update()

        self.term_tree_panel.set_info('Terminals cleared.')

    @_check_types.do
    def _clear_all(self) -> None:
        """
        Forget all wire side and terminal side picks.
        """

        self.wire_plane_groups = []
        self.wire_plane_seeds = []
        self.wire_plane_excludes = []
        self._reload_wire_tree()
        self._clear_terminals()

    @_check_types.do
    def _on_remove_all_wire(self) -> None:
        """
        Forget all wire side planes.
        """

        self.wire_plane_groups = []
        self.wire_plane_seeds = []
        self.wire_plane_excludes = []
        self._reload_wire_tree()
        self._update_analyze_enabled()

        if self.surface_overlay is not None:
            self.surface_overlay.update()

        self.wire_tree_panel.set_info('All wire planes removed.')

    # ── plane tree event handlers ─────────────────────────────────────────────

    @_check_types.do
    def _on_wire_sel_changed(self, surf_idxs: list) -> None:
        """
        Arm or disarm wire pick mode from the wire tree selection.

        Selecting anything, the placeholder row included, arms the mode and
        deselects the terminal side so only one tree is ever active.

        :param surf_idxs: Surface indexes of the selected rows.
        :type surf_idxs: list
        """

        self.wire_sel_surf_idxs = set(surf_idxs)

        if self.wire_tree_panel.has_selection():
            # An active selection here (including the empty-tree
            # placeholder) arms wire pick mode -- deselect the terminal
            # side so only one tree is ever "active" at a time. select_mode
            # is set BEFORE clearing the other tree's selection so its own
            # reentrant selectionChanged handler sees the already-updated
            # mode instead of stomping back to None.
            self.select_mode = 'wire'
            self.term_tree_panel.set_add_terminal_checked(False)
            self.term_tree_panel.clear_tree_selection()
            self.term_tree_panel.set_info('')
            self.wire_tree_panel.set_info(
                'Click a wire-side plane to add it — click a selected'
                ' plane again to remove')
        elif self.select_mode == 'wire':
            self.select_mode = None
            self.wire_tree_panel.set_info('')

        if self.surface_overlay is not None:
            self.surface_overlay.update()

    @_check_types.do
    def _on_term_sel_changed(self, surf_idxs: list) -> None:
        """
        Arm or disarm terminal plane pick mode from the terminal tree selection.

        :param surf_idxs: Surface indexes of the selected rows.
        :type surf_idxs: list
        """

        self.term_sel_surf_idxs = set(surf_idxs)

        if self.term_tree_panel.has_selection():
            self.select_mode = 'terminal_plane'
            self.term_tree_panel.set_add_terminal_checked(False)
            self.wire_tree_panel.clear_tree_selection()
            self.wire_tree_panel.set_info('')
            self.term_tree_panel.set_info(
                'Click a terminal plane to add it — click again to remove')
        elif self.select_mode == 'terminal_plane':
            self.select_mode = None
            self.term_tree_panel.set_info('')

        if self.surface_overlay is not None:
            self.surface_overlay.update()

    @_check_types.do
    def _remove_from_groups(
        self, surf_idxs: list,
        groups: list, seeds: list, excludes: list,
    ) -> None:
        """
        Take surfaces out of the plane groups and drop groups that become empty.

        The removed surfaces are remembered in the group's excludes so that
        regrouping does not add them back.  The lists are changed in place.

        :param surf_idxs: Surface indexes to remove.
        :type surf_idxs: list

        :param groups: Plane groups, one list of surface indexes each.
        :type groups: list

        :param seeds: Seed surface index of each group.
        :type seeds: list

        :param excludes: Set of removed surface indexes of each group.
        :type excludes: list
        """

        to_remove = set(surf_idxs)
        empty_groups: list[int] = []

        for g, group in enumerate(groups):
            removed = [si for si in group if si in to_remove]
            if not removed:
                continue

            groups[g] = [si for si in group if si not in to_remove]
            excludes[g].update(removed)

            if not groups[g]:
                empty_groups.append(g)

        # Highest index first so popping doesn't shift the indices still
        # to be popped.
        for g in sorted(empty_groups, reverse=True):
            groups.pop(g)
            seeds.pop(g)
            excludes.pop(g)

    @_check_types.do
    def _on_wire_remove(self, surf_idxs: list) -> None:
        """
        Remove surfaces from the wire side.

        :param surf_idxs: Surface indexes to remove.
        :type surf_idxs: list
        """

        if not surf_idxs:
            return

        self._remove_from_groups(
            surf_idxs, self.wire_plane_groups,
            self.wire_plane_seeds, self.wire_plane_excludes)

        self._reload_wire_tree()
        self._update_analyze_enabled()

        if self.surface_overlay is not None:
            self.surface_overlay.update()

    @_check_types.do
    def _on_term_remove(self, surf_idxs: list) -> None:
        """
        Remove surfaces from the terminal side.

        :param surf_idxs: Surface indexes to remove.
        :type surf_idxs: list
        """

        if not surf_idxs:
            return

        self._remove_from_groups(
            surf_idxs, self.term_plane_groups,
            self.term_plane_seeds, self.term_plane_excludes)

        self._reload_term_tree()
        self._update_analyze_enabled()

        if self.surface_overlay is not None:
            self.surface_overlay.update()

    @_check_types.do
    def _on_cavity_selected(self, wire_si: int, term_si: int) -> None:
        """
        Highlight the surfaces of the cavity whose tab is active.

        :param wire_si: Wire side surface index, ``-1`` if unknown.
        :type wire_si: int

        :param term_si: Terminal side surface index, ``-1`` if unknown.
        :type term_si: int
        """

        self.selected_cavity_wire_si = wire_si
        self.selected_cavity_term_si = term_si

        if self.surface_overlay is not None:
            self.surface_overlay.update()

    # ── boilerplate (unchanged from original) ─────────────────────────────────

    @_check_types.do
    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        """
        Release the surface picker and the canvas when the dialog is closed.

        :param event: Close event from Qt.
        :type event: :class:`~PySide6.QtGui.QCloseEvent`
        """

        if self._picker is not None:
            self._picker.cleanup()

        self.canvas.cleanup()
        super().closeEvent(event)

    @property
    @_check_types.do
    def editor2d(self) -> None:
        """
        There is no schematic editor in this dialog.

        :returns: Always ``None``.
        :rtype: None
        """

        return None

    @property
    @_check_types.do
    def editor3d(self) -> "HousingEditorDialog":
        """
        The dialog itself, which acts as the 3D editor of its own scene.

        :returns: ``self``.
        :rtype: HousingEditorDialog
        """

        return self

    @property
    @_check_types.do
    def editor_pegboard(self) -> None:
        """
        There is no peg board editor in this dialog.

        :returns: Always ``None``.
        :rtype: None
        """

        return None

    @property
    @_check_types.do
    def bounds_manager(self) -> "_bounds.Manager":
        """
        Bounding box storage that belongs to this dialog's scene only.

        :returns: The dialog's bounds manager.
        :rtype: :class:`~harness_designer.bounds.Manager`
        """

        return self._bounds_manager

    @_check_types.do
    def add_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Add an object to the dialog's 3D scene.

        :param obj: Object to add.
        :type obj: :class:`~harness_designer.objects.ObjectBase`
        """

        self.canvas.add_object(obj)

    @_check_types.do
    def remove_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Remove an object from the dialog's 3D scene.

        :param obj: Object to remove.
        :type obj: :class:`~harness_designer.objects.ObjectBase`
        """

        self.canvas.remove_object(obj)

    @_check_types.do
    def _set_selected(self, obj: _Union["_objects.ObjectBase", None]) -> None:
        """
        Record the selected object and tell the canvas about it.

        :param obj: Selected object, or ``None``.
        :type obj: :class:`~harness_designer.objects.ObjectBase` | None
        """

        self._selected_obj = obj
        self.canvas.set_selected(obj)

    @_check_types.do
    def set_selected(self, obj: _Union["_objects.ObjectBase", None]) -> None:  # NOQA
        """
        Select an object.

        ``None`` is ignored.

        :param obj: Object to select.
        :type obj: :class:`~harness_designer.objects.ObjectBase` | None
        """

        if obj is not None:
            obj.set_selected(True)

    @_check_types.do
    def get_selected(self) -> _Union["_objects.ObjectBase", None]:
        """
        Return the selected object.

        :returns: The object, or ``None``.
        :rtype: :class:`~harness_designer.objects.ObjectBase` | None
        """

        return self._selected_obj

    # `Config.editor_3d`'s metaclass is `ConfigDB`, a `type` subclass, so a
    # bare `type` return annotation here would trip Cython's pure-Python-mode
    # ArgTypeTest (it rejects any `type` subclass) on every access. Keep this
    # `object`, not `type`.
    @property
    @_check_types.do
    def config(self) -> object:
        """
        Configuration of the dialog's 3D scene.

        The annotation is ``object`` on purpose, see the comment above the
        property.

        :returns: The ``editor_3d`` settings class of the dialog's
                  configuration.
        :rtype: 
        """

        return Config.editor_3d

    @_check_types.do
    def Refresh(self, *_, **__) -> None:
        """
        Repaint the canvas and the surface overlay.

        :param _: Ignored.

        :param __: Ignored.
        """

        self.canvas.update()
        if self.surface_overlay is not None:
            self.surface_overlay.update()

    @property
    @_check_types.do
    def context(self) -> "_gl_context.GLContext":
        """
        OpenGL context of the dialog's canvas.

        :returns: The canvas context.
        :rtype: :class:`~harness_designer.gl.context.GLContext`
        """

        return self.canvas.context
