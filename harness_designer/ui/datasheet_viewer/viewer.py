# © 2025-2026 Kevin G. Schlosser

"""
Widgets that show a datasheet file, either a PDF or a raster image.
"""

import os


from PySide6 import QtCore, QtGui, QtPdf, QtPdfWidgets, QtWidgets

from ... import image as _image
from ... import check_types as _check_types


class ImageViewer(QtWidgets.QWidget):
    """
    A pan and zoom viewer for a datasheet image.

    The image is drawn on a black background, centred on an axis when it is smaller
    than the widget on that axis. Dragging with the left mouse button pans it and
    the mouse wheel zooms it.

    Public attributes:

    * pixmap: The loaded image.
    * filename: A file to delete when the viewer closes, ``None`` by default.
    * scale: The current zoom factor.
    * hand_cursor: Cursor shown while not dragging.
    * grab_cursor: Cursor shown while dragging.
    * coords: Mouse position of the last drag step.
    * offset_x: Horizontal pan offset in pixels, zero or negative once dragged.
    * offset_y: Vertical pan offset in pixels, zero or negative once dragged.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None, img: str):
        """
        Load the image and set up the pan and zoom state.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget | None

        :param img: Path of the image file.
        :type img: str
        """

        QtWidgets.QWidget.__init__(self, parent)

        self.pixmap = QtGui.QPixmap(img)
        self.filename = None

        self.scale = 1.0

        self.hand_cursor = _image.cursors.hand.cursor
        self.grab_cursor = _image.cursors.grab.cursor

        self.setCursor(self.hand_cursor)

        self.coords = QtCore.QPoint(0, 0)
        self.offset_x = 0
        self.offset_y = 0

        self.setMouseTracking(True)
        self._dragging = False

    @_check_types.do
    def mousePressEvent(self, evt: QtGui.QMouseEvent) -> None:
        """
        Start a drag when the left button is pressed.

        The mouse is grabbed and the grab cursor shown until the button is released.

        :param evt: The mouse press event.
        :type evt: QtGui.QMouseEvent
        """

        if evt.button() == QtCore.Qt.LeftButton and not self._dragging:
            self._dragging = True
            self.grabMouse()
            self.setCursor(self.grab_cursor)
            self.coords = evt.position().toPoint()

    @_check_types.do
    def mouseReleaseEvent(self, evt: QtGui.QMouseEvent) -> None:
        """
        End the drag when the left button is released.

        :param evt: The mouse release event.
        :type evt: QtGui.QMouseEvent
        """

        if evt.button() == QtCore.Qt.LeftButton and self._dragging:
            self._dragging = False
            self.releaseMouse()
            self.setCursor(self.hand_cursor)
            self.coords = QtCore.QPoint(0, 0)

    @_check_types.do
    def mouseMoveEvent(self, evt: QtGui.QMouseEvent) -> None:
        """
        Pan the image while dragging.

        The pan offsets are clamped against the widget and image sizes (without regard
        to the zoom factor) and a repaint is scheduled.

        :param evt: The mouse move event.
        :type evt: QtGui.QMouseEvent
        """

        if self._dragging:
            pos = evt.position().toPoint()
            x1, y1 = pos.x(), pos.y()
            x2, y2 = self.coords.x(), self.coords.y()

            self.coords = pos

            diff_x = x2 - x1
            diff_y = y2 - y1
            self.offset_x += diff_x
            self.offset_y += diff_y

            w = self.pixmap.width()
            h = self.pixmap.height()
            cw = self.width()
            ch = self.height()

            if self.offset_x > 0:
                self.offset_x = 0
            elif self.offset_x < cw - w:
                self.offset_x = cw - w

            if self.offset_y > 0:
                self.offset_y = 0
            elif self.offset_y < ch - h:
                self.offset_y = ch - h

            QtCore.QTimer.singleShot(0, self.update)

    @_check_types.do
    def wheelEvent(self, evt: QtGui.QWheelEvent) -> None:
        """
        Zoom the image with the mouse wheel and schedule a repaint.

        :param evt: The wheel event.
        :type evt: QtGui.QWheelEvent
        """

        self.scale += evt.angleDelta().y() / 8000.0
        QtCore.QTimer.singleShot(0, self.update)

    @_check_types.do
    def paintEvent(self, evt: QtGui.QPaintEvent) -> None:
        """
        Draw the image at the current zoom factor and pan offset.

        :param evt: The paint event.
        :type evt: QtGui.QPaintEvent
        """

        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtCore.Qt.black)

        cw = self.width()
        ch = self.height()
        w = self.pixmap.width()
        h = self.pixmap.height()

        x = 0 if w >= cw else int((cw - w) / 2)
        y = 0 if h >= ch else int((ch - h) / 2)

        painter.setTransform(QtGui.QTransform().scale(self.scale, self.scale))
        painter.drawPixmap(x + self.offset_x, y + self.offset_y, self.pixmap)
        painter.end()

    @_check_types.do
    def closeEvent(self, evt: QtGui.QCloseEvent) -> None:
        """
        Delete the file named by ``filename``, if one is set, and close.

        :param evt: The close event.
        :type evt: QtGui.QCloseEvent
        """

        if self.filename is not None:
            os.remove(self.filename)
        evt.accept()


class PDFViewer(QtWidgets.QWidget):
    """
    A multi-page PDF viewer with a page selector and zoom buttons.

    Built on Qt's ``QPdfDocument`` and ``QPdfView``.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None, pdf_file: str):
        """
        Load the PDF and build the toolbar and page view.

        The view starts fitted to the window. If an :class:`ImportError` is raised
        while building it, a label saying the viewer is unavailable is shown instead.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget | None

        :param pdf_file: Path of the PDF file.
        :type pdf_file: str
        """

        QtWidgets.QWidget.__init__(self, parent)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)

        # Native QPdfView (Qt 6.4+)
        try:

            self._doc = QtPdf.QPdfDocument(self)
            self._doc.load(pdf_file)

            self._view = QtPdfWidgets.QPdfView(self)
            self._view.setDocument(self._doc)
            self._view.setPageMode(QtPdfWidgets.QPdfView.PageMode.MultiPage)
            self._view.setZoomMode(QtPdfWidgets.QPdfView.ZoomMode.FitInView)

            # Navigation toolbar using standard Qt actions
            toolbar = QtWidgets.QToolBar(self)
            toolbar.setMovable(False)

            self._page_spin = QtWidgets.QSpinBox(self)
            self._page_spin.setMinimum(1)
            self._page_spin.setMaximum(max(1, self._doc.pageCount()))
            self._page_spin.valueChanged.connect(self._go_to_page)

            toolbar.addWidget(QtWidgets.QLabel("Page:", self))
            toolbar.addWidget(self._page_spin)
            toolbar.addWidget(QtWidgets.QLabel(f"of {self._doc.pageCount()}", self))

            act_zoom_in = QtWidgets.QAction("Zoom In", self)
            act_zoom_in.triggered.connect(lambda: self._zoom(1.25))
            act_zoom_out = QtWidgets.QAction("Zoom Out", self)
            act_zoom_out.triggered.connect(lambda: self._zoom(0.8))
            toolbar.addAction(act_zoom_in)
            toolbar.addAction(act_zoom_out)

            layout.addWidget(toolbar)
            layout.addWidget(self._view, 1)
            self._zoom_factor = 1.0

        except ImportError:
            lbl = QtWidgets.QLabel(f"PDF viewer unavailable.\nInstall PySide6-QtPdf to view:\n{pdf_file}", self)
            lbl.setAlignment(QtCore.Qt.AlignCenter)
            lbl.setWordWrap(True)
            layout.addWidget(lbl, 1)

    @_check_types.do
    def _go_to_page(self, page_number: int) -> None:
        """
        Scroll the view to a page.

        Errors from the page navigator are ignored.

        :param page_number: Page to show, counting from 1.
        :type page_number: int
        """

        # QPdfView.PageNavigator is available via navigator()
        try:
            self._view.pageNavigator().jump(page_number - 1, QtCore.QPoint())
        except Exception:  # NOQA
            pass

    @_check_types.do
    def _zoom(self, factor: float) -> None:
        """
        Multiply the zoom factor and apply it to the view.

        Errors from the view are ignored.

        :param factor: Multiplier for the current zoom factor, above 1 zooms in.
        :type factor: float
        """

        self._zoom_factor *= factor
        try:
            self._view.setZoomFactor(self._zoom_factor)
        except Exception:  # NOQA
            pass


class DatasheetViewer(QtWidgets.QWidget):
    """
    A widget that shows a datasheet with the viewer that suits its file type.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None, datasheet: str):
        """
        Create the viewer for the datasheet file.

        A file with a ``pdf`` extension is shown with :class:`PDFViewer`, anything else
        with :class:`ImageViewer`.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget | None

        :param datasheet: Path of the datasheet file.
        :type datasheet: str
        """

        QtWidgets.QWidget.__init__(self, parent)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)

        format_type = os.path.splitext(datasheet)[-1][1:].lower()

        if format_type == 'pdf':
            ctrl = PDFViewer(self, datasheet)
        else:
            ctrl = ImageViewer(self, datasheet)

        layout.addWidget(ctrl, 1)
