# © 2025-2026 Kevin G. Schlosser

"""
Two widgets that display PDF, raster image, SVG and DXF content.

* :class:`CADDatasheetCtrl`: Viewer with an integrated toolbar.
* :class:`CADDatasheetPreviewCtrl`: Read-only thumbnail (no controls, no
                                    mouse).

Neither opens files: the caller passes an already loaded object to one of the
``set_*`` methods (``set_pixmap``, ``set_pdf``, ``set_svg``, ``set_dxf``) and
resets with ``clear``. DXF content needs ezdxf 1.0 or newer
(``pip install ezdxf``); only its model space is rendered. ``_DXF_BG`` sets the
canvas colour behind a DXF drawing so that CAD colour index 7 (white/black)
renders correctly; set it to ``None`` to use the default background.

Zoom controls of the viewer:

* Toolbar +/- buttons: 25 % coarse step.
* Ctrl + scroll: About 10 % fine step, proportional (smooth on trackpads).
* Ctrl + = or Ctrl + +: Zoom in 25 % (dedicated mouse zoom buttons send
                        these).
* Ctrl + -: Zoom out 25 %.
* Ctrl + 0: Reset to 100 %.
"""

from typing import Any

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6 import QtGui

from PySide6 import QtPdf
from PySide6 import QtPdfWidgets
from PySide6 import QtSvg
from PySide6 import QtSvgWidgets
from PySide6 import QtWidgets
from ... import check_types as _check_types


# ── Zoom ──────────────────────────────────────────────────────────────────────

_ZOOM_PRESETS: list[tuple[str, float]] = [
    ("25%",  0.25), ("50%",  0.50), ("75%",  0.75), ("100%", 1.00),
    ("125%", 1.25), ("150%", 1.50), ("175%", 1.75), ("200%", 2.00),
    ("300%", 3.00), ("400%", 4.00),
]

_FIT_WIDTH = "Fit Width"
_FIT_PAGE = "Fit Page"
_ZOOM_STEP = 1.25    # toolbar +/− button (25 %)
_ZOOM_STEP_WHEEL = 1.10    # Ctrl+scroll fine step (10 % per standard notch)
_ZOOM_MIN = 0.05
_ZOOM_MAX = 16.0

# ── DXF canvas colour ─────────────────────────────────────────────────────────
# CAD colour-index 7 ("white/black") appears white on dark backgrounds.
# Set to None to use whatever the QGraphicsView background is.
_DXF_BG: str | None = "#1e1e1e"

# ── Stack pane indices ────────────────────────────────────────────────────────
_PANE_PDF = 0
_PANE_IMAGE = 1   # raster, SVG and DXF all share this pane


# ── Shared helpers ────────────────────────────────────────────────────────────

@_check_types.do
def _small_btn(text: str, tooltip: str = "") -> QtWidgets.QPushButton:
    """
    Create a narrow toolbar button.

    :param text: Label of the button.
    :type text: str

    :param tooltip: Tooltip; none is set when empty.
    :type tooltip: str

    :returns: The 28 pixel wide button.
    :rtype: :class:`~PySide6.QtWidgets.QPushButton`
    """

    btn = QtWidgets.QPushButton(text)
    btn.setFixedWidth(28)

    if tooltip:
        btn.setToolTip(tooltip)

    return btn


@_check_types.do
def _vline() -> QtWidgets.QFrame:
    """
    Create a vertical separator line for the toolbar.

    :returns: The separator.
    :rtype: :class:`~PySide6.QtWidgets.QFrame`
    """

    sep = QtWidgets.QFrame()
    sep.setFrameShape(QtWidgets.QFrame.Shape.VLine)
    sep.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)

    return sep


# ══════════════════════════════════════════════════════════════════════════════
# _ImageView  (internal)
# ══════════════════════════════════════════════════════════════════════════════
class _ImageView(QtWidgets.QGraphicsView):
    """
    Graphics view that renders raster images, SVG and DXF.

    Left drag pans, Ctrl + scroll zooms (proportionally, fine grained) and a plain
    scroll scrolls.

    Public attributes:

    * zoom_changed: Signal carrying the new zoom factor.
    """

    zoom_changed: QtCore.SignalInstance = QtCore.Signal(float)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None):
        """
        Create the empty view and its scene.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None
        """

        super().__init__(parent)
        self._scene = QtWidgets.QGraphicsScene(self)
        self._renderer: QtSvg.QSvgRenderer | None = None   # keeps SVG renderer alive
        self._zoom = 1.0

        self.setScene(self._scene)
        self.setDragMode(QtWidgets.QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QtWidgets.QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QtWidgets.QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setRenderHints(
            QtGui.QPainter.RenderHint.Antialiasing |
            QtGui.QPainter.RenderHint.SmoothPixmapTransform)

        self.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

    # ── content loaders ───────────────────────────────────────────────────────

    @_check_types.do
    def set_pixmap(self, pixmap: QtGui.QPixmap) -> None:
        """
        Show a raster image at 100 %.

        :param pixmap: The image.
        :type pixmap: :class:`~PySide6.QtGui.QPixmap`
        """

        self._clear(reset_bg=True)
        item = self._scene.addPixmap(pixmap)
        self._scene.setSceneRect(item.boundingRect())
        self._reset_zoom()

    @_check_types.do
    def set_svg(self, renderer: QtSvg.QSvgRenderer) -> str | None:
        """
        Show an SVG at 100 %.

        The renderer is kept referenced for as long as it is shown.

        :param renderer: Renderer loaded with the SVG.
        :type renderer: :class:`~PySide6.QtSvg.QSvgRenderer`

        :returns: ``None`` on success, otherwise an error message.
        :rtype: str | None
        """

        if not renderer.isValid():
            return "Invalid SVG renderer"

        self._clear(reset_bg=True)
        self._renderer = renderer
        item = QtSvgWidgets.QGraphicsSvgItem()
        item.setSharedRenderer(renderer)
        self._scene.addItem(item)
        self._scene.setSceneRect(item.boundingRect())
        self._reset_zoom()
        return None

    @_check_types.do
    def set_dxf(self, drawing: Any) -> str | None:
        """
        Render the model space of an ezdxf drawing into the scene.

        :param drawing: The ezdxf ``Drawing``.
        :type drawing: Any

        :returns: ``None`` on success, otherwise an error message (ezdxf missing,
                  rendering failed or nothing to draw).
        :rtype: str | None
        """

        try:
            from ezdxf.addons.drawing import RenderContext, Frontend
            from ezdxf.addons.drawing.pyqt import PyQtBackend
            from ezdxf.addons.drawing.config import Configuration
        except ImportError:
            return "DXF support requires ezdxf — pip install ezdxf"

        self._clear(reset_bg=False)
        if _DXF_BG:
            self._scene.setBackgroundBrush(QtGui.QBrush(QtGui.QColor(_DXF_BG)))

        try:
            backend = PyQtBackend(scene=self._scene)
            if _DXF_BG:
                backend.set_background(_DXF_BG)

            ctx = RenderContext(drawing)
            config = Configuration()
            Frontend(ctx, backend, config=config).draw_layout(drawing.modelspace())

        except Exception as exc:
            return f"DXF render error: {exc}"

        rect = self._scene.itemsBoundingRect()
        if rect.isEmpty():
            return "DXF file produced no drawable geometry"

        self._scene.setSceneRect(rect)
        self._reset_zoom()
        return None

    # ── zoom ──────────────────────────────────────────────────────────────────

    @_check_types.do
    def set_zoom(self, factor: float) -> None:
        """
        Set the zoom to an absolute factor and announce it.

        :param factor: Scale factor, 1.0 being 100 %; limited to the allowed range.
        :type factor: float
        """

        factor = max(_ZOOM_MIN, min(factor, _ZOOM_MAX))
        self.resetTransform()
        self.scale(factor, factor)
        self._zoom = factor
        self.zoom_changed.emit(factor)

    @_check_types.do
    def zoom_by(self, multiplier: float) -> None:
        """
        Multiply the current zoom.

        :param multiplier: Factor applied to the current zoom.
        :type multiplier: float
        """

        self.set_zoom(self._zoom * multiplier)

    @_check_types.do
    def fit_page(self) -> None:
        """
        Scale the view so the whole content is visible.

        Does nothing when the scene is empty.
        """

        if not self._scene.items():
            return
        self.fitInView(self._scene.sceneRect(), QtCore.Qt.AspectRatioMode.KeepAspectRatio)
        self._zoom = self.transform().m11()
        self.zoom_changed.emit(self._zoom)

    @_check_types.do
    def fit_width(self) -> None:
        """
        Scale the view so the content is as wide as the viewport.

        Does nothing when the scene is empty.
        """

        if not self._scene.items():
            return

        vw = self.viewport().width()
        sw = self._scene.sceneRect().width()
        if sw > 0:
            self.set_zoom(vw / sw)

    @property
    @_check_types.do
    def zoom_factor(self) -> float:
        """
        The current zoom factor.

        :returns: The factor, 1.0 being 100 %.
        :rtype: float
        """

        return self._zoom

    # ── private ───────────────────────────────────────────────────────────────

    @_check_types.do
    def _clear(self, *, reset_bg: bool) -> None:
        """
        Remove the content of the scene.

        :param reset_bg: ``True`` to also restore the default background.
        :type reset_bg: bool
        """

        self._scene.clear()
        self._renderer = None

        if reset_bg:
            self._scene.setBackgroundBrush(QtGui.QBrush())

    @_check_types.do
    def _reset_zoom(self) -> None:
        """
        Return the view to 100 % without emitting ``zoom_changed``.
        """

        self.resetTransform()
        self._zoom = 1.0

    @_check_types.do
    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:
        """
        Zoom on Ctrl + scroll, otherwise scroll as usual.

        :param event: The wheel event.
        :type event: :class:`~PySide6.QtGui.QWheelEvent`
        """

        if event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            if delta:
                self.zoom_by(_ZOOM_STEP_WHEEL ** (delta / 120.0))

            event.accept()
        else:
            super().wheelEvent(event)


# ══════════════════════════════════════════════════════════════════════════════
# _PDFPanFilter  (internal)
# ══════════════════════════════════════════════════════════════════════════════
class _PDFPanFilter(QtCore.QObject):
    """
    Event filter that adds drag panning and Ctrl + scroll zoom to a PDF view.

    It is installed on the viewport of a
    :class:`~PySide6.QtPdfWidgets.QPdfView`. A left drag pans, Ctrl + scroll zooms
    and emits ``zoom_changed``, and a plain scroll passes through unchanged.
    """

    zoom_changed: QtCore.SignalInstance = QtCore.Signal(float)

    @_check_types.do
    def __init__(self, pdf_view: QtPdfWidgets.QPdfView):
        """
        Install the filter on the view's viewport and set the hand cursor.

        :param pdf_view: The PDF view; also the filter's parent.
        :type pdf_view: :class:`~PySide6.QtPdfWidgets.QPdfView`
        """

        super().__init__(pdf_view)
        self._view = pdf_view
        self._dragging = False
        self._last = QtCore.QPoint()
        vp = pdf_view.viewport()
        vp.setCursor(QtCore.Qt.CursorShape.OpenHandCursor)
        vp.installEventFilter(self)

    @_check_types.do
    def eventFilter(self, obj: QtCore.QObject, event: QtGui.QMouseEvent | QtGui.QWheelEvent) -> bool:
        """
        Turn left drags into panning and Ctrl + scroll into zooming.

        :param obj: The watched viewport.
        :type obj: :class:`~PySide6.QtCore.QObject`

        :param event: The event sent to the viewport.
        :type event: :class:`~PySide6.QtGui.QMouseEvent` | :class:`~PySide6.QtGui.QWheelEvent`

        :returns: ``True`` when the event was consumed here.
        :rtype: bool
        """

        t = event.type()

        if t == QtCore.QEvent.Type.MouseButtonPress:
            if event.button() == QtCore.Qt.MouseButton.LeftButton:
                self._dragging = True
                self._last = event.globalPosition().toPoint()
                obj.setCursor(QtCore.Qt.CursorShape.ClosedHandCursor)
                return True

        elif t == QtCore.QEvent.Type.MouseMove:
            if self._dragging:
                pos = event.globalPosition().toPoint()
                delta = pos - self._last
                self._last = pos

                self._view.horizontalScrollBar().setValue(
                    self._view.horizontalScrollBar().value() - delta.x())

                self._view.verticalScrollBar().setValue(
                    self._view.verticalScrollBar().value() - delta.y())

                return True

        elif t == QtCore.QEvent.Type.MouseButtonRelease:
            if event.button() == QtCore.Qt.MouseButton.LeftButton and self._dragging:
                self._dragging = False
                obj.setCursor(QtCore.Qt.CursorShape.OpenHandCursor)
                return True

        elif t == QtCore.QEvent.Type.Wheel:
            if event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier:
                wheel_delta_y = event.angleDelta().y()
                if wheel_delta_y:
                    factor = _ZOOM_STEP_WHEEL ** (wheel_delta_y / 120.0)

                    new_f = max(
                        _ZOOM_MIN, min(self._view.zoomFactor() * factor, _ZOOM_MAX))

                    self._view.setZoomMode(QtPdfWidgets.QPdfView.ZoomMode.Custom)
                    self._view.setZoomFactor(new_f)
                    self.zoom_changed.emit(new_f)

                return True

        return False


# ══════════════════════════════════════════════════════════════════════════════
# DocumentViewer
# ══════════════════════════════════════════════════════════════════════════════
class CADDatasheetCtrl(QtWidgets.QWidget):
    """
    Full-featured document viewer with an integrated toolbar.

    The toolbar (page navigation, zoom and the continuous / single page toggle) is
    part of the widget, not of the parent dialog, so the widget can be placed
    freely in any layout alongside other controls.

    Content is loaded by calling one of the ``set_*`` methods with an already
    constructed object; there is no file-open UI. PDFs go to a
    :class:`~PySide6.QtPdfWidgets.QPdfView`, everything else to an
    :class:`_ImageView`.

    Public attributes:

    * page_changed: Signal (current page, total pages), 1-based, emitted when the
                    shown PDF page changes.
    * zoom_changed: Signal carrying the new zoom factor.
    """

    page_changed: QtCore.SignalInstance = QtCore.Signal(int, int)
    zoom_changed: QtCore.SignalInstance = QtCore.Signal(float)

    # ── init ──────────────────────────────────────────────────────────────────

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None):
        """
        Build the toolbar, the two content panes and the zoom shortcuts.

        Everything in the toolbar starts disabled.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None
        """

        super().__init__(parent)
        self._pdf_doc: QtPdf.QPdfDocument | None = None
        self._mode = _PANE_IMAGE   # start on blank image pane

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(bar)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)

        # Page navigation
        self._btn_prev = _small_btn("‹", "Previous page  (←  /  PgUp)")
        self._btn_next = _small_btn("›", "Next page  (→  /  PgDn)")
        self._page_input = QtWidgets.QLineEdit("—")
        self._page_input.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self._page_input.setFixedWidth(52)
        self._page_input.setToolTip("Current page — press Enter to jump")
        self._lbl_total = QtWidgets.QLabel("/ —")
        self._lbl_total.setToolTip("Total pages")

        for w in (self._btn_prev, self._page_input, self._lbl_total, self._btn_next):
            lay.addWidget(w)

        lay.addWidget(_vline())

        # Zoom
        self._btn_zoom_out = _small_btn(
            "−", "Zoom out  (Ctrl+−  or  Ctrl+scroll ↓)")

        self._btn_zoom_in = _small_btn(
            "+", "Zoom in   (Ctrl++  or  Ctrl+scroll ↑)")

        self._zoom_combo = QtWidgets.QComboBox()
        self._zoom_combo.setEditable(True)
        self._zoom_combo.setFixedWidth(108)
        self._zoom_combo.setToolTip("Zoom — pick a preset or type a percentage")
        self._zoom_combo.addItems([lbl for lbl, _ in _ZOOM_PRESETS])
        self._zoom_combo.addItem(_FIT_WIDTH)
        self._zoom_combo.addItem(_FIT_PAGE)
        self._zoom_combo.setCurrentText("100%")

        if le := self._zoom_combo.lineEdit():
            le.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

        for w in (self._btn_zoom_out, self._zoom_combo, self._btn_zoom_in):
            lay.addWidget(w)

        lay.addWidget(_vline())

        # Page-mode toggle (PDF only; disabled for other types)
        self._btn_mode = QtWidgets.QPushButton("Continuous")
        self._btn_mode.setCheckable(True)
        self._btn_mode.setChecked(True)
        self._btn_mode.setToolTip(
            "Toggle between continuous scroll and single-page mode")

        lay.addWidget(self._btn_mode)

        # Start fully disabled
        self._set_nav_enabled(False)
        self._set_zoom_enabled(False)
        self._btn_mode.setEnabled(False)

        root.addWidget(bar)

        self._stack = QtWidgets.QStackedWidget(self)

        self._pdf_view = QtPdfWidgets.QPdfView(self)
        self._pdf_view.setPageMode(QtPdfWidgets.QPdfView.PageMode.MultiPage)
        self._pdf_view.setZoomMode(QtPdfWidgets.QPdfView.ZoomMode.Custom)
        self._pdf_view.setZoomFactor(1.0)
        self._pan_filter = _PDFPanFilter(self._pdf_view)
        self._stack.addWidget(self._pdf_view)  # _PANE_PDF = 0

        self._img_view = _ImageView(self)
        self._stack.addWidget(self._img_view)  # _PANE_IMAGE = 1

        self._stack.setCurrentIndex(_PANE_IMAGE)
        root.addWidget(self._stack)

        self._btn_prev.clicked.connect(self._go_prev)
        self._btn_next.clicked.connect(self._go_next)
        self._page_input.returnPressed.connect(self._jump_to_input_page)

        self._btn_zoom_in.clicked.connect(self._zoom_in)
        self._btn_zoom_out.clicked.connect(self._zoom_out)
        self._zoom_combo.currentIndexChanged.connect(
            self._on_zoom_index_changed)

        if le := self._zoom_combo.lineEdit():
            le.returnPressed.connect(self._on_zoom_typed)

        self._btn_mode.clicked.connect(self._toggle_page_mode)

        # PDF page change
        self._pdf_view.pageNavigator().currentPageChanged.connect(
            self._on_pdf_page_changed)

        # Zoom-from-scroll (PDF pan filter & image view both emit zoom_changed)
        self._pan_filter.zoom_changed.connect(self._on_zoom_changed_external)
        self._img_view.zoom_changed.connect(self._on_zoom_changed_external)

        # Browser-standard keyboard zoom — also catches dedicated mouse zoom buttons
        _ctx = QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut

        for seq, slot in (
            ("Ctrl+=", self._zoom_in),
            ("Ctrl++", self._zoom_in),
            ("Ctrl+-", self._zoom_out),
            ("Ctrl+0", self._zoom_reset),
        ):
            sc = QtGui.QShortcut(QtGui.QKeySequence(seq), self)
            sc.setContext(_ctx)
            sc.activated.connect(slot)

    # ── public API ────────────────────────────────────────────────────────────

    @_check_types.do
    def set_pixmap(self, pixmap: QtGui.QPixmap) -> None:
        """
        Display a raster image, fitted to the pane.

        :param pixmap: The image.
        :type pixmap: :class:`~PySide6.QtGui.QPixmap`
        """

        self._img_view.set_pixmap(pixmap)
        self._activate_image_pane()

    @_check_types.do
    def set_pdf(self, document: QtPdf.QPdfDocument) -> None:
        """
        Display an already loaded PDF document.

        :param document: The document; it must be in the
                         ``QPdfDocument.Status.Ready`` state.
        :type document: :class:`~PySide6.QtPdf.QPdfDocument`
        """

        self._pdf_doc = document
        self._mode = _PANE_PDF
        self._pdf_view.setDocument(document)
        self._stack.setCurrentIndex(_PANE_PDF)

        n = document.pageCount()
        self._page_input.setValidator(QtGui.QIntValidator(1, max(n, 1), self))
        self._lbl_total.setText(f"/ {n}")
        self._page_input.setText("1")
        self._set_nav_enabled(True)
        self._set_zoom_enabled(True)
        self._btn_mode.setEnabled(True)
        self._refresh_pdf_nav()

    @_check_types.do
    def set_svg(self, renderer: QtSvg.QSvgRenderer) -> str | None:
        """
        Display an SVG, fitted to the pane.

        :param renderer: Renderer loaded with the SVG.
        :type renderer: :class:`~PySide6.QtSvg.QSvgRenderer`

        :returns: ``None`` on success, otherwise an error message.
        :rtype: str | None
        """

        err = self._img_view.set_svg(renderer)
        if err:
            return err

        self._activate_image_pane()

        return None

    @_check_types.do
    def set_dxf(self, drawing: Any) -> str | None:
        """
        Display the model space of an ezdxf drawing, fitted to the pane.

        :param drawing: The ezdxf ``Drawing``.
        :type drawing: Any

        :returns: ``None`` on success, otherwise an error message.
        :rtype: str | None
        """

        err = self._img_view.set_dxf(drawing)
        if err:
            return err

        self._activate_image_pane()

        return None

    @_check_types.do
    def clear(self) -> None:
        """
        Reset the viewer to an empty state with the toolbar disabled.
        """

        self._pdf_doc = None
        self._pdf_view.setDocument(None)
        self._img_view._clear(reset_bg=True)  # NOQA
        self._mode = _PANE_IMAGE
        self._stack.setCurrentIndex(_PANE_IMAGE)
        self._page_input.setText("—")
        self._lbl_total.setText("/ —")
        self._set_nav_enabled(False)
        self._set_zoom_enabled(False)
        self._btn_mode.setEnabled(False)

    # ── private: enable helpers ───────────────────────────────────────────────

    @_check_types.do
    def _set_nav_enabled(self, enabled: bool) -> None:
        """
        Enable or disable the previous, next and page number controls.

        :param enabled: ``True`` to enable them.
        :type enabled: bool
        """

        for w in (self._btn_prev, self._btn_next, self._page_input):
            w.setEnabled(enabled)

    @_check_types.do
    def _set_zoom_enabled(self, enabled: bool) -> None:
        """
        Enable or disable the zoom controls.

        :param enabled: ``True`` to enable them.
        :type enabled: bool
        """

        for w in (self._btn_zoom_in, self._btn_zoom_out, self._zoom_combo):
            w.setEnabled(enabled)

    # ── private: image-pane activation ───────────────────────────────────────

    @_check_types.do
    def _activate_image_pane(self) -> None:
        """
        Show the image pane and set the toolbar up for single-page content.

        Fitting the content to the pane and updating the zoom box are deferred with
        zero-length timers.
        """

        self._mode = _PANE_IMAGE
        self._stack.setCurrentIndex(_PANE_IMAGE)
        self._page_input.setValidator(QtGui.QIntValidator(1, 1, self))
        self._page_input.setText("1")
        self._lbl_total.setText("/ 1")
        self._set_nav_enabled(False)   # locked to 1 / 1
        self._set_zoom_enabled(True)
        self._btn_mode.setEnabled(False)
        QtCore.QTimer.singleShot(0, self._img_view.fit_page)
        QtCore.QTimer.singleShot(0, lambda: self._sync_zoom_combo(self._img_view.zoom_factor))

    # ── private: PDF navigation ───────────────────────────────────────────────

    @QtCore.Slot(int)
    @_check_types.do
    def _on_pdf_page_changed(self, page: int) -> None:   # 0-based
        """
        Update the page box and buttons and emit ``page_changed``.

        Ignored while the image pane is shown.

        :param page: New page number, 0-based.
        :type page: int
        """

        if self._mode != _PANE_PDF:
            return

        self._page_input.setText(str(page + 1))
        self._refresh_pdf_nav()
        n = self._pdf_doc.pageCount() if self._pdf_doc else 0
        self.page_changed.emit(page + 1, n)

    @_check_types.do
    def _refresh_pdf_nav(self) -> None:
        """
        Enable the previous and next buttons according to the current page.
        """

        page = self._pdf_view.pageNavigator().currentPage()
        total = self._pdf_doc.pageCount() if self._pdf_doc else 0
        self._btn_prev.setEnabled(page > 0)
        self._btn_next.setEnabled(page < total - 1)

    @QtCore.Slot()
    @_check_types.do
    def _go_prev(self) -> None:
        """
        Jump to the previous PDF page.
        """

        if self._mode != _PANE_PDF:
            return

        nav = self._pdf_view.pageNavigator()

        p = nav.currentPage()
        if p > 0:
            nav.jump(p - 1, QtCore.QPointF())

    @QtCore.Slot()
    @_check_types.do
    def _go_next(self) -> None:
        """
        Jump to the next PDF page.
        """

        if self._mode != _PANE_PDF:
            return

        nav = self._pdf_view.pageNavigator()
        p = nav.currentPage()

        if self._pdf_doc:
            total = self._pdf_doc.pageCount()
        else:
            total = 0

        if p < total - 1:
            nav.jump(p + 1, QtCore.QPointF())

    @QtCore.Slot()
    @_check_types.do
    def _jump_to_input_page(self) -> None:
        """
        Jump to the page number typed into the page box.

        The number is limited to the pages of the document.
        """

        if self._mode != _PANE_PDF or not self._pdf_doc:
            return

        try:
            page = int(self._page_input.text()) - 1
        except ValueError:
            return

        page = max(0, min(page, self._pdf_doc.pageCount() - 1))
        self._pdf_view.pageNavigator().jump(page, QtCore.QPointF())

    # ── private: page-mode toggle ─────────────────────────────────────────────

    @QtCore.Slot(bool)
    @_check_types.do
    def _toggle_page_mode(self, checked: bool) -> None:
        """
        Switch the PDF view between continuous and single page mode.

        :param checked: ``True`` for continuous scrolling.
        :type checked: bool
        """

        if checked:
            self._pdf_view.setPageMode(QtPdfWidgets.QPdfView.PageMode.MultiPage)
            self._btn_mode.setText("Continuous")
        else:
            self._pdf_view.setPageMode(QtPdfWidgets.QPdfView.PageMode.SinglePage)
            self._btn_mode.setText("Single Page")

    # ── private: zoom ─────────────────────────────────────────────────────────

    @QtCore.Slot()
    @_check_types.do
    def _zoom_in(self) -> None:
        """
        Zoom in by one toolbar step.
        """

        if self._mode == _PANE_PDF:
            self._pdf_view.setZoomMode(QtPdfWidgets.QPdfView.ZoomMode.Custom)
            new_f = min(self._pdf_view.zoomFactor() * _ZOOM_STEP, _ZOOM_MAX)
            self._pdf_view.setZoomFactor(new_f)
            self._sync_zoom_combo(new_f)
        else:
            self._img_view.zoom_by(_ZOOM_STEP)

    @QtCore.Slot()
    @_check_types.do
    def _zoom_out(self) -> None:
        """
        Zoom out by one toolbar step.
        """

        if self._mode == _PANE_PDF:
            self._pdf_view.setZoomMode(QtPdfWidgets.QPdfView.ZoomMode.Custom)
            new_f = max(self._pdf_view.zoomFactor() / _ZOOM_STEP, _ZOOM_MIN)
            self._pdf_view.setZoomFactor(new_f)
            self._sync_zoom_combo(new_f)
        else:
            self._img_view.zoom_by(1.0 / _ZOOM_STEP)

    @QtCore.Slot()
    @_check_types.do
    def _zoom_reset(self) -> None:
        """
        Return to 100 %.
        """

        if self._mode == _PANE_PDF:
            self._pdf_view.setZoomMode(QtPdfWidgets.QPdfView.ZoomMode.Custom)
            self._pdf_view.setZoomFactor(1.0)
            self._sync_zoom_combo(1.0)
        else:
            self._img_view.set_zoom(1.0)

    @QtCore.Slot(int)
    @_check_types.do
    def _on_zoom_index_changed(self, idx: int) -> None:
        """
        Apply the zoom entry picked from the zoom box.

        :param idx: Index of the picked entry.
        :type idx: int
        """

        self._apply_zoom_text(self._zoom_combo.itemText(idx))

    @QtCore.Slot()
    @_check_types.do
    def _on_zoom_typed(self) -> None:
        """
        Apply the zoom text typed into the zoom box.
        """

        if le := self._zoom_combo.lineEdit():
            self._apply_zoom_text(le.text())

    @_check_types.do
    def _apply_zoom_text(self, text: str) -> None:
        """
        Apply a zoom box text to the pane that is shown.

        It may be "Fit Width", "Fit Page", a preset or a typed percentage. Text that is
        none of these is ignored.

        :param text: The text.
        :type text: str
        """

        text = text.strip()
        if text == _FIT_WIDTH:
            if self._mode == _PANE_PDF:
                self._pdf_view.setZoomMode(QtPdfWidgets.QPdfView.ZoomMode.FitToWidth)
            else:
                self._img_view.fit_width()

            return

        if text == _FIT_PAGE:
            if self._mode == _PANE_PDF:
                self._pdf_view.setZoomMode(QtPdfWidgets.QPdfView.ZoomMode.FitInView)
            else:
                self._img_view.fit_page()

            return

        for label, factor in _ZOOM_PRESETS:
            if label == text:
                self._set_zoom_factor(factor)

                return

        try:
            factor = float(text.rstrip("%")) / 100.0
            self._set_zoom_factor(max(_ZOOM_MIN, min(factor, _ZOOM_MAX)))
        except ValueError:
            pass

    @_check_types.do
    def _set_zoom_factor(self, factor: float) -> None:
        """
        Set the zoom of the pane that is shown.

        :param factor: Scale factor, 1.0 being 100 %.
        :type factor: float
        """

        if self._mode == _PANE_PDF:
            self._pdf_view.setZoomMode(QtPdfWidgets.QPdfView.ZoomMode.Custom)
            self._pdf_view.setZoomFactor(factor)
        else:
            self._img_view.set_zoom(factor)

    @QtCore.Slot(float)
    @_check_types.do
    def _on_zoom_changed_external(self, factor: float) -> None:
        """
        Follow a zoom made by scrolling or fitting.

        Receives ``zoom_changed`` from :class:`_PDFPanFilter` or :class:`_ImageView`.

        :param factor: The new zoom factor.
        :type factor: float
        """

        self._sync_zoom_combo(factor)
        self.zoom_changed.emit(factor)

    @_check_types.do
    def _sync_zoom_combo(self, factor: float) -> None:
        """
        Show a zoom factor in the zoom box and emit ``zoom_changed``.

        :param factor: The zoom factor.
        :type factor: float
        """

        pct = f"{round(factor * 100)}%"
        self._zoom_combo.blockSignals(True)

        idx = self._zoom_combo.findText(pct)
        if idx >= 0:
            self._zoom_combo.setCurrentIndex(idx)
        elif le := self._zoom_combo.lineEdit():
            le.setText(pct)

        self._zoom_combo.blockSignals(False)
        self.zoom_changed.emit(factor)


# ══════════════════════════════════════════════════════════════════════════════
# DocumentPreview
# ══════════════════════════════════════════════════════════════════════════════
class CADDatasheetPreviewCtrl(QtWidgets.QWidget):
    """
    Read-only thumbnail of a document's first page (or only content).

    It has no toolbar and ignores mouse and keyboard input. Content is scaled to
    fit the widget while keeping its aspect ratio, so the caller sets the widget's
    size. PDF, SVG and DXF content is rendered once with ``_RENDER_LONG_EDGE``
    pixels on its longer axis, for sharp output on high DPI screens.
    """

    # px for internal render (change for quality/memory trade-off)
    _RENDER_LONG_EDGE = 1200

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None):
        """
        Create the empty preview; it never takes keyboard focus.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None
        """

        super().__init__(parent)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self._pixmap: QtGui.QPixmap | None = None

    # ── content setters ───────────────────────────────────────────────────────

    @_check_types.do
    def set_pixmap(self, pixmap: QtGui.QPixmap) -> None:
        """
        Display a raster image.

        :param pixmap: The image.
        :type pixmap: :class:`~PySide6.QtGui.QPixmap`
        """

        self._pixmap = pixmap
        self.update()

    @_check_types.do
    def set_pdf(self, document: QtPdf.QPdfDocument, page: int = 0) -> None:
        """
        Render one page of an already loaded PDF document.

        The preview is left blank when the document is not ready, has no such page or
        the page cannot be rendered.

        :param document: The document.
        :type document: :class:`~PySide6.QtPdf.QPdfDocument`

        :param page: Page to show, 0-based.
        :type page: int
        """

        if (
            document.status() != QtPdf.QPdfDocument.Status.Ready or
            document.pageCount() == 0 or
            page >= document.pageCount()
        ):
            self._pixmap = None
            self.update()
            return

        page_pt = document.pagePointSize(page)   # QSizeF in typographic points
        if page_pt.isEmpty():
            self._pixmap = None
            self.update()
            return

        render_size = self._aspect_size(page_pt.width(), page_pt.height())
        image = document.render(page, render_size)

        if not image.isNull():
            self._pixmap = QtGui.QPixmap.fromImage(image)
        else:
            self._pixmap = None

        self.update()

    @_check_types.do
    def set_svg(self, renderer: QtSvg.QSvgRenderer) -> str | None:
        """
        Render an SVG thumbnail.

        :param renderer: Renderer loaded with the SVG.
        :type renderer: :class:`~PySide6.QtSvg.QSvgRenderer`

        :returns: ``None`` on success, otherwise an error message.
        :rtype: str | None
        """

        if not renderer.isValid():
            self._pixmap = None
            self.update()
            return "Invalid SVG renderer"

        ds = renderer.defaultSize()   # QSize in logical pixels
        if ds.isEmpty():
            self._pixmap = None
            self.update()
            return "SVG has no default size"

        render_size = self._aspect_size(ds.width(), ds.height())
        image = QtGui.QImage(render_size, QtGui.QImage.Format.Format_ARGB32)
        image.fill(QtCore.Qt.GlobalColor.transparent)
        painter = QtGui.QPainter(image)

        renderer.render(
            painter, QtCore.QRectF(0, 0, render_size.width(), render_size.height()))

        painter.end()
        self._pixmap = QtGui.QPixmap.fromImage(image)
        self.update()

        return None

    @_check_types.do
    def set_dxf(self, drawing: Any) -> str | None:
        """
        Render the model space of an ezdxf drawing as a thumbnail.

        :param drawing: The ezdxf ``Drawing``.
        :type drawing: Any

        :returns: ``None`` on success, otherwise an error message.
        :rtype: str | None
        """

        try:
            from ezdxf.addons.drawing import RenderContext, Frontend
            from ezdxf.addons.drawing.pyqt import PyQtBackend
            from ezdxf.addons.drawing.config import Configuration
        except ImportError:
            return "DXF support requires ezdxf — pip install ezdxf"

        try:
            scene = QtWidgets.QGraphicsScene()
            backend = PyQtBackend(scene=scene)

            if _DXF_BG:
                backend.set_background(_DXF_BG)

            ctx = RenderContext(drawing)

            Frontend(ctx, backend, Configuration()).draw_layout(
                drawing.modelspace())

        except Exception as exc:
            return f"DXF render error: {exc}"

        scene.setSceneRect(scene.itemsBoundingRect())
        if scene.sceneRect().isEmpty():
            return "DXF file produced no drawable geometry"

        br = scene.sceneRect()
        render_size = self._aspect_size(br.width(), br.height())

        if _DXF_BG:
            bg_color = QtGui.QColor(_DXF_BG)
        else:
            bg_color = QtGui.QColor(QtCore.Qt.GlobalColor.white)

        image = QtGui.QImage(render_size, QtGui.QImage.Format.Format_ARGB32)
        image.fill(bg_color)
        painter = QtGui.QPainter(image)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        scene.render(painter, QtCore.QRectF(image.rect()), scene.sceneRect())
        painter.end()

        self._pixmap = QtGui.QPixmap.fromImage(image)
        self.update()

    @_check_types.do
    def clear(self) -> None:
        """
        Blank the preview.
        """

        self._pixmap = None
        self.update()

    # ── painting ──────────────────────────────────────────────────────────────

    @_check_types.do
    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        """
        Draw the thumbnail centred and scaled to the widget.

        :param event: The paint event.
        :type event: :class:`~PySide6.QtGui.QPaintEvent`
        """

        if not self._pixmap or self._pixmap.isNull():
            return

        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)

        scaled = self._pixmap.scaled(
            self.size(), QtCore.Qt.AspectRatioMode.KeepAspectRatio,
            QtCore.Qt.TransformationMode.SmoothTransformation)

        x = (self.width() - scaled.width()) // 2
        y = (self.height() - scaled.height()) // 2
        painter.drawPixmap(x, y, scaled)

    # ── block all interaction ─────────────────────────────────────────────────

    @_check_types.do
    def mousePressEvent(self, e: QtGui.QMouseEvent) -> None:
        """
        Swallow mouse presses; the preview is not interactive.

        :param e: The mouse event.
        :type e: :class:`~PySide6.QtGui.QMouseEvent`
        """

        e.accept()

    @_check_types.do
    def mouseMoveEvent(self, e: QtGui.QMouseEvent) -> None:
        """
        Swallow mouse movement.

        :param e: The mouse event.
        :type e: :class:`~PySide6.QtGui.QMouseEvent`
        """

        e.accept()

    @_check_types.do
    def mouseReleaseEvent(self, e: QtGui.QMouseEvent) -> None:
        """
        Swallow mouse releases.

        :param e: The mouse event.
        :type e: :class:`~PySide6.QtGui.QMouseEvent`
        """

        e.accept()

    @_check_types.do
    def mouseDoubleClickEvent(self, e: QtGui.QMouseEvent) -> None:
        """
        Swallow double clicks.

        :param e: The mouse event.
        :type e: :class:`~PySide6.QtGui.QMouseEvent`
        """

        e.accept()

    @_check_types.do
    def wheelEvent(self, e: QtGui.QWheelEvent) -> None:
        """
        Swallow wheel events.

        :param e: The wheel event.
        :type e: :class:`~PySide6.QtGui.QWheelEvent`
        """

        e.accept()

    @_check_types.do
    def contextMenuEvent(self, e: QtGui.QContextMenuEvent) -> None:
        """
        Swallow context menu requests.

        :param e: The context menu event.
        :type e: :class:`~PySide6.QtGui.QContextMenuEvent`
        """

        e.accept()

    @_check_types.do
    def keyPressEvent(self, e: QtGui.QKeyEvent) -> None:
        """
        Swallow key presses.

        :param e: The key event.
        :type e: :class:`~PySide6.QtGui.QKeyEvent`
        """

        e.accept()

    # ── private ───────────────────────────────────────────────────────────────

    @_check_types.do
    def _aspect_size(self, w: float, h: float) -> QtCore.QSize:
        """
        Work out the render size for content of a given shape.

        The longer axis is ``_RENDER_LONG_EDGE`` pixels and the aspect ratio is kept.
        Content without a positive width and height gives a square.

        :param w: Content width.
        :type w: float

        :param h: Content height.
        :type h: float

        :returns: The size to render at.
        :rtype: :class:`~PySide6.QtCore.QSize`
        """

        if w <= 0 or h <= 0:
            return QtCore.QSize(self._RENDER_LONG_EDGE, self._RENDER_LONG_EDGE)

        if w >= h:
            return QtCore.QSize(self._RENDER_LONG_EDGE,
                                max(1, int(h / w * self._RENDER_LONG_EDGE)))

        return QtCore.QSize(max(1, int(w / h * self._RENDER_LONG_EDGE)),
                            self._RENDER_LONG_EDGE)
