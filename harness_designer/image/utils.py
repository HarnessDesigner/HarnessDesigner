# © 2025-2026 Kevin G. Schlosser

"""
PIL and Qt conversion helpers used by :mod:`harness_designer.image`.
"""

import io
from PIL import Image
from PySide6 import QtGui

from .. import check_types as _check_types


@_check_types.do
def bytes_data_2_pil_image(data: bytes) -> Image.Image:
    """
    Decode image bytes into an ``RGBA`` PIL image.

    :param data: Encoded image bytes, normally PNG.
    :type data: bytes

    :returns: The decoded image.
    :rtype: :class:`~PIL.Image.Image`

    :raises OSError: If the bytes cannot be decoded as an image.
    """

    buf = io.BytesIO(data)
    buf.seek(0)
    img = Image.open(buf).convert('RGBA')
    buf.close()
    return img


@_check_types.do
def pil_image_2_png_bytes(img: Image.Image) -> bytes:
    """
    Encode a PIL image as PNG bytes.

    :param img: Image to encode.
    :type img: :class:`~PIL.Image.Image`

    :returns: The PNG data.
    :rtype: bytes
    """

    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    data = buf.getvalue()
    buf.close()
    return data


@_check_types.do
def bytes_data_2_qpixmap(data: bytes) -> QtGui.QPixmap:
    """
    Load PNG bytes into a Qt pixmap.

    :param data: PNG encoded image bytes.
    :type data: bytes

    :returns: The pixmap.
    :rtype: :class:`~PySide6.QtGui.QPixmap`
    """

    pm = QtGui.QPixmap()
    pm.loadFromData(data, 'PNG')
    return pm


@_check_types.do
def pil_image_2_qpixmap(img: Image.Image) -> QtGui.QPixmap:
    """
    Convert a PIL image into a Qt pixmap.

    :param img: Image to convert.
    :type img: :class:`~PIL.Image.Image`

    :returns: The pixmap.
    :rtype: :class:`~PySide6.QtGui.QPixmap`
    """

    img_rgba = img.convert('RGBA')
    data = img_rgba.tobytes('raw', 'RGBA')
    qimg = QtGui.QImage(data, img_rgba.width, img_rgba.height, QtGui.QImage.Format_RGBA8888)
    pm = QtGui.QPixmap.fromImage(qimg)
    return pm


@_check_types.do
def pil_image_2_qimage(img: Image.Image) -> QtGui.QImage:
    """
    Convert a PIL image into a Qt image.

    The returned image is a copy, so it does not depend on the temporary pixel
    buffer it was made from.

    :param img: Image to convert.
    :type img: :class:`~PIL.Image.Image`

    :returns: The Qt image.
    :rtype: :class:`~PySide6.QtGui.QImage`
    """

    img_rgba = img.convert('RGBA')
    data = img_rgba.tobytes('raw', 'RGBA')
    qimg = QtGui.QImage(data, img_rgba.width, img_rgba.height, QtGui.QImage.Format_RGBA8888)
    return qimg.copy()


@_check_types.do
def resize_pil_image(img: Image.Image, width: int, height: int | None = None) -> Image.Image:
    """
    Resize a PIL image with Lanczos resampling.

    :param img: Image to resize.
    :type img: :class:`~PIL.Image.Image`

    :param width: New width in pixels.
    :type width: int

    :param height: New height in pixels. When not given it is worked out from
                   *width* to keep the aspect ratio.
    :type height: int | None

    :returns: The resized image.
    :rtype: :class:`~PIL.Image.Image`
    """

    if height is None:
        height = int(width * (img.size[1] / img.size[0]))
    return img.resize((width, height), resample=Image.Resampling.LANCZOS)


@_check_types.do
def rotate_pil_image(img: Image.Image, angle: float) -> Image.Image:
    """
    Rotate a PIL image counter-clockwise with bicubic resampling.

    The canvas grows to hold the whole rotated image and the new corners are
    transparent.

    :param img: Image to rotate.
    :type img: :class:`~PIL.Image.Image`

    :param angle: Rotation angle in degrees.
    :type angle: float

    :returns: The rotated image.
    :rtype: :class:`~PIL.Image.Image`
    """

    return img.rotate(angle, Image.Resampling.BICUBIC, expand=True,
                      fillcolor=(0, 0, 0, 0))


@_check_types.do
def pil_image_2_qcursor(img: Image.Image,
                        hotspot_x: int | None = None,
                        hotspot_y: int | None = None) -> QtGui.QCursor:
    """
    Make a Qt cursor from a PIL image.

    :param img: Image to use for the cursor.
    :type img: :class:`~PIL.Image.Image`

    :param hotspot_x: X coordinate of the hotspot, the image center when not given.
    :type hotspot_x: int | None

    :param hotspot_y: Y coordinate of the hotspot, the image center when not given.
    :type hotspot_y: int | None

    :returns: The cursor.
    :rtype: :class:`~PySide6.QtGui.QCursor`
    """

    if hotspot_x is None:
        hotspot_x = img.width // 2
    if hotspot_y is None:
        hotspot_y = img.height // 2
    pm = pil_image_2_qpixmap(img)
    return QtGui.QCursor(pm, hotspot_x, hotspot_y)
