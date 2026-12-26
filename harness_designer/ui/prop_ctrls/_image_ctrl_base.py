# © 2025-2026 Kevin G. Schlosser

"""
Image and PDF thumbnail preview shared by the image and datasheet controls.
"""

import os
import io
import time
import tempfile
import zipfile

from PIL import Image

from PySide6 import QtCore, QtGui, QtPdf, QtWidgets

from ... import image as _image
from ... import resource_downloader as _resource_downloader
from ... import check_types as _check_types


@_check_types.do
def _pil_to_pixmap(pil_img: Image.Image) -> QtGui.QPixmap:
    """
    Convert a PIL image to a ``QPixmap``.

    :param pil_img: Source image; it is converted to RGBA first.
    :type pil_img: :class:`PIL.Image.Image`

    :returns: The pixmap.
    :rtype: :class:`~PySide6.QtGui.QPixmap`
    """

    pil_img = pil_img.convert('RGBA')
    data = pil_img.tobytes('raw', 'RGBA')
    qimg = QtGui.QImage(data, pil_img.width, pil_img.height, QtGui.QImage.Format.Format_RGBA8888)
    return QtGui.QPixmap.fromImage(qimg)


@_check_types.do
def _no_image_pixmap() -> QtGui.QPixmap:
    """
    Build the 100x100 "no image" placeholder.

    :returns: The placeholder pixmap.
    :rtype: :class:`~PySide6.QtGui.QPixmap`
    """

    return _pil_to_pixmap(_image.images.no_image.resize(100, 100).pil_image)


class ImageCtrl(QtWidgets.QWidget):
    """
    A 100x100 sunken label showing a thumbnail of an image or PDF.

    The source may be a local file or a URL, including a zip download that
    holds a supported file. A "no image" picture is shown when it can not be
    loaded.

    Public attributes:

    * file_types: Dict mapping each accepted MIME type to its file extension,
                  without the leading dot.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, file_types: dict[str, str],
                 original_path: str | None, saved_path: str | None,
                 support_pdf: bool = False):
        """
        Build the preview label and load the initial image.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param file_types: MIME type to file extension (without the dot) mapping.
        :type file_types: dict[str, str]

        :param original_path: Path or URL the image came from. It is what :meth:`GetValue`
                              reports, and it is loaded when *saved_path* is ``None``.
        :type original_path: str | None

        :param saved_path: Local saved copy to load in preference to *original_path*.
        :type saved_path: str | None

        :param support_pdf: Render the first page of PDF files.
        :type support_pdf: bool
        """

        super().__init__(parent)
        self._support_pdf = support_pdf
        self.file_types = file_types

        self._pdf_widget = None  # populated lazily if PDF support needed
        self._path = original_path or ''

        self._image_label = QtWidgets.QLabel(self)
        self._image_label.setFrameShape(QtWidgets.QFrame.Shape.Panel)
        self._image_label.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)
        self._image_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self._image_label.setFixedSize(100, 100)
        self._image_label.setPixmap(_no_image_pixmap())

        layout = QtWidgets.QVBoxLayout()
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self._image_label, stretch=1)
        layout.addLayout(row, stretch=1)
        self.setLayout(layout)

        if saved_path is not None:
            self._load_pil(saved_path)
        elif original_path:
            self.get_image(original_path)

    @_check_types.do
    def SetFileTypes(self, file_types: dict[str, str]) -> None:
        """
        Replace the accepted file types.

        :param file_types: MIME type to file extension (without the dot) mapping.
        :type file_types: dict[str, str]
        """

        self.file_types = file_types

    @_check_types.do
    def _set_pixmap(self, pixmap: QtGui.QPixmap) -> None:
        """
        Show a pixmap scaled to fit 100x100, keeping its aspect ratio.

        :param pixmap: Picture to show.
        :type pixmap: :class:`~PySide6.QtGui.QPixmap`
        """

        self._image_label.setPixmap(
            pixmap.scaled(100, 100, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                          QtCore.Qt.TransformationMode.SmoothTransformation))

    @_check_types.do
    def _set_pdf(self, path: str) -> None:
        """
        Show the first page of a PDF as a thumbnail.

        When the page can not be rendered the label shows ``PDF`` and the file name
        instead.

        :param path: Local PDF file.
        :type path: str
        """

        rendered = False

        # Primary: QPdfDocument (Qt 6.4+)
        try:
            doc = QtPdf.QPdfDocument(None)
            doc.load(path)
            if doc.pageCount() > 0:
                page_size = doc.pagePointSize(0)
                if page_size.width() > 0 and page_size.height() > 0:
                    scale = min(100 / page_size.width(), 100 / page_size.height())

                    render_size = QtCore.QSizeF(page_size.width() * scale,
                                                page_size.height() * scale).toSize()

                    img = doc.render(0, render_size)
                    if not img.isNull():
                        self._set_pixmap(QtGui.QPixmap.fromImage(img))
                        rendered = True
            doc.close()
        except (ImportError, Exception):
            pass

        if not rendered:
            self._image_label.setText(f'PDF\n{os.path.basename(path)}')

    @_check_types.do
    def _load_pil(self, path: str) -> None:
        """
        Load a local image file and show it resized to 100x100.

        The "no image" picture is shown when the file can not be read.

        :param path: Local image file.
        :type path: str
        """

        try:
            img = Image.open(path).convert('RGBA').resize(
                (100, 100), Image.Resampling.LANCZOS)

            self._set_pixmap(_pil_to_pixmap(img))
        except Exception:  # NOQA
            self._set_pixmap(_no_image_pixmap())

    @_check_types.do
    def get_image(self, path: str) -> bool:
        """
        Load an image from a file or URL into the preview.

        A URL is downloaded and written to a file in the temporary directory first.
        The type is taken from the reported content type (a zip archive is searched
        for a file with an accepted extension) or, without one, from an accepted
        extension appearing in the URL. A local path must end with an accepted
        extension. The picture is scaled to fit a transparent 100x100 canvas.

        :param path: Local file path or ``http`` URL.
        :type path: str

        :returns: ``True`` if the file was accepted and shown (a PDF counts even when
                  only its name could be shown), otherwise ``False``.
        :rtype: bool
        """

        mime_types = self.file_types
        extensions = {'.' + v: k for k, v in self.file_types.items()}

        if path.startswith('http'):
            time.sleep(0.01)
            try:
                response, content_type = _resource_downloader.requests_get(path, timeout=1000)
            except Exception:  # NOQA
                self._set_pixmap(_no_image_pixmap())
                return False

            if content_type is not None:
                if content_type in ('application/zip', 'application/x-zip-compressed'):
                    buf = io.BytesIO(response.content)
                    zf = zipfile.ZipFile(buf)
                    for file_name in zf.namelist():
                        ext = os.path.splitext(file_name)[-1]
                        if ext in extensions:
                            break
                    else:
                        self._set_pixmap(_no_image_pixmap())
                        return False

                    data = zf.read(file_name)
                elif content_type in mime_types:
                    ext = '.' + mime_types[content_type]
                    data = response.content
                else:
                    self._set_pixmap(_no_image_pixmap())
                    return False
            else:
                matches = [e for e in extensions if e[1:] in path]
                if matches:
                    ext = matches[0]
                    data = response.content
                else:
                    self._set_pixmap(_no_image_pixmap())
                    return False

            tempdir = tempfile.gettempdir()
            image_path = os.path.join(
                tempdir, 'harness_designer_temp_image' + ext)
            with open(image_path, 'wb') as f:
                f.write(data)
        else:
            for ext in extensions:
                if path.endswith(ext):
                    image_path = path
                    break
            else:
                self._set_pixmap(_no_image_pixmap())
                return False

        if image_path.endswith('.pdf') and self._support_pdf:
            self._set_pdf(image_path)
            return True

        try:
            img = Image.open(image_path)
        except Exception:  # NOQA
            self._set_pixmap(_no_image_pixmap())
            return False

        w, h = img.size
        if w > h:
            ratio = h / w
            w, h = 100, int(100 * ratio)
        else:
            ratio = w / h
            w, h = int(100 * ratio), 100

        img = img.resize((w, h), Image.Resampling.LANCZOS)
        canvas = Image.new('RGBA', (100, 100), (0, 0, 0, 0))
        canvas.paste(img, ((100 - w) // 2, (100 - h) // 2))
        self._set_pixmap(_pil_to_pixmap(canvas))
        return True

    @_check_types.do
    def GetValue(self) -> str:
        """
        Return the path or URL of the current image.

        :returns: The source path, ``''`` after a failed :meth:`SetValue`.
        :rtype: str
        """

        return self._path

    @_check_types.do
    def SetValue(self, value: str) -> bool:
        """
        Load a new image and remember its source if it loaded.

        :param value: Local file path or URL.
        :type value: str

        :returns: ``True`` if the image loaded.
        :rtype: bool
        """

        if self.get_image(value):
            self._path = value
            return True
        self._path = ''
        return False
