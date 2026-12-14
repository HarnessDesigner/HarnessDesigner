# © 2025-2026 Kevin G. Schlosser

"""
The header image shown across the top of the application's dialogs.
"""

import sys

from PySide6 import QtWidgets
from PySide6 import QtGui

from ... import image as _image
from ... import check_types as _check_types


class Header(QtWidgets.QWidget):
    """
    A dialog header, an image with the dialog's title drawn on it.

    Used by :class:`~harness_designer.ui.dialogs.dialog_base.BaseDialog` in place of
    the native title bar.

    Public attributes:

    * full_header: The uncropped header image.
    * label: The title text.
    * bitmap: The label widget that shows the composed image.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str, size: tuple[int, int]):
        """
        Crop the header image, draw the title on it and show it.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget

        :param label: Title text.
        :type label: str

        :param size: Width and height of the dialog. The image is cropped to the width
                     when it is greater than 0.
        :type size: tuple[int, int]
        """

        super().__init__(parent)
        self.setMaximumWidth(1920)
        self.setMinimumWidth(200)

        self.setMaximumHeight(80)
        self.setMinimumHeight(80)

        self.setFrameShape = lambda *a: None  # compat stub

        # Load the header pixmap from the image module.
        # _image.images.header is expected to expose .pixmap (a QPixmap)
        # as converted in the image module. Fall back gracefully if not yet
        # converted.
        self.full_header = _image.images.header
        w = size[0]

        if w > 0:
            img = self.full_header.crop(0, 0, w, 80)
        else:
            img = self.full_header

        base_pixmap = QtGui.QPixmap(img.pixmap)

        self.label = label

        # Composite the label text onto a copy of the base pixmap.
        pixmap = self._render_bitmap(base_pixmap)

        self.bitmap = QtWidgets.QLabel(self)
        self.bitmap.setPixmap(pixmap)
        if sys.platform.startswith('win'):
            self.bitmap.setFrameShape(QtWidgets.QFrame.Shape.WinPanel)
        else:
            self.bitmap.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)

        self.bitmap.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)
        self.bitmap.setLineWidth(4)

        header_sizer = QtWidgets.QHBoxLayout()
        header_sizer.addWidget(self.bitmap, 1)

        sizer = QtWidgets.QVBoxLayout(self)
        sizer.addLayout(header_sizer)

    @_check_types.do
    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        """
        Crop the header image to the new size and draw the title again.

        :param event: The resize event.
        :type event: QtGui.QResizeEvent
        """

        QtWidgets.QWidget.resizeEvent(self, event)

        size = self.size()
        w = size.width()
        h = size.height()

        img = self.full_header.crop(0, 0, w, h)
        base_pixmap = QtGui.QPixmap(img.pixmap)
        pixmap = self._render_bitmap(base_pixmap)
        self.bitmap.setPixmap(pixmap)
        self.update()

    @_check_types.do
    def _render_bitmap(self, base_pixmap: QtGui.QPixmap) -> QtGui.QPixmap:
        """
        Draw the title onto a copy of the header image.

        The italic font size is chosen so that the title fits in about 273 by 30
        pixels.

        :param base_pixmap: Image to draw on, left unchanged.
        :type base_pixmap: QtGui.QPixmap

        :returns: The image with the title.
        :rtype: QtGui.QPixmap
        """

        # Find the best font size so the label fits in roughly 273x25 px.
        font = QtGui.QFont(self.font())
        font.setItalic(True)

        for size in range(6, 48):
            font.setPointSize(size)
            fm = QtGui.QFontMetrics(font)
            r = fm.boundingRect(self.label)

            if r.width() > 273 or r.height() > 30:
                font.setPointSize(max(6, size - 1))
                break

        pixmap = QtGui.QPixmap(base_pixmap)
        painter = QtGui.QPainter(pixmap)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(0, 0, 0))
        painter.drawText(12, 12 + QtGui.QFontMetrics(font).ascent(), self.label)
        painter.end()

        return pixmap
