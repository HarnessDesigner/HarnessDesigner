# © 2025-2026 Kevin G. Schlosser

"""
Lazy image and cursor loading for :mod:`harness_designer.image`.

:class:`Image` wraps one PNG asset and converts it on demand.
:class:`ImageLoader` replaces this module in :data:`sys.modules`, so that the
asset folders and PNG files below it can be reached as attributes and are only
loaded when they are first used.
"""

from typing import TYPE_CHECKING, Any, Union as _Union

import sys
import os
import numpy as np
from PIL import Image as _Image
from PySide6 import QtGui

from . import utils
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..database.global_db import wire as _wire
    from ..database.global_db import wire_conductor as _wire_conductor
    from ..database.project_db import pjt_wire as _pjt_wire
    from ..database.project_db import pjt_wire_service_loop as _pjt_wire_service_loop
    from . import wire_images as _wire_images


BASE_PATH = os.path.dirname(__file__)


class Image:
    """
    A PNG asset that is converted to whatever form is asked for.

    The data comes from a file path or from PNG bytes held in memory. The
    properties give it as a PIL image, a Qt pixmap or a Qt cursor. The methods that
    change it (crop, resize, rotate, recolor) and the ``|`` and ``+`` operators all
    return a new :class:`Image` and leave this one alone.

    Public attributes:

    * name: Logical name of the asset.
    """

    @_check_types.do
    def __init__(self, name: str, path: str | None = None, png_data: bytes | None = None):
        """
        Store where the image data comes from; nothing is read yet.

        :param name: Logical asset name.
        :type name: str

        :param path: Path of a PNG file, used when *png_data* is not given.
        :type path: str | None

        :param png_data: PNG bytes held in memory.
        :type png_data: bytes | None
        """

        self._path = path
        self._png_data = png_data
        self.name = name

    @property
    @_check_types.do
    def png_data(self) -> bytes:
        """
        The image as PNG bytes.

        The bytes held in memory are returned if there are any, otherwise the file is
        read on every access.

        :returns: The PNG data.
        :rtype: bytes

        :raises OSError: If the file cannot be read.
        """

        if self._png_data is not None:
            return self._png_data

        with open(self._path, 'rb') as f:
            return f.read()

    @property
    @_check_types.do
    def pil(self) -> _Image.Image:
        """
        The image as an ``RGBA`` PIL image, decoded on every access.

        :returns: The decoded image.
        :rtype: :class:`~PIL.Image.Image`
        """

        return utils.bytes_data_2_pil_image(self.png_data)

    # Kept for any callers that still use .pil_image (alias)
    @property
    @_check_types.do
    def pil_image(self) -> _Image.Image:
        """
        Alias of :attr:`pil`, kept for callers that still use this name.

        :returns: The decoded image.
        :rtype: :class:`~PIL.Image.Image`
        """

        return self.pil

    @property
    @_check_types.do
    def pixmap(self) -> QtGui.QPixmap:
        """
        The image as a Qt pixmap.

        :returns: A new pixmap.
        :rtype: :class:`~PySide6.QtGui.QPixmap`
        """

        return utils.bytes_data_2_qpixmap(self.png_data)

    @property
    @_check_types.do
    def disabled_pixmap(self) -> QtGui.QPixmap:
        """
        A greyscale, half opacity pixmap of the image for disabled controls.

        :returns: A new pixmap.
        :rtype: :class:`~PySide6.QtGui.QPixmap`
        """

        pil = self.pil.convert('RGBA')
        r, g, b, a = pil.split()

        # Convert to greyscale and halve opacity to simulate a disabled icon
        grey = _Image.merge('RGBA', [r, g, b, a])
        grey = grey.convert('LA').convert('RGBA')
        r2, g2, b2, a2 = grey.split()

        a2 = a2.point(lambda p: p // 2)
        disabled = _Image.merge('RGBA', [r2, g2, b2, a2])
        return utils.pil_image_2_qpixmap(disabled)

    @property
    @_check_types.do
    def cursor(self) -> QtGui.QCursor:
        """
        The image as a Qt cursor with its hotspot in the center.

        :returns: A new cursor.
        :rtype: :class:`~PySide6.QtGui.QCursor`
        """

        return utils.pil_image_2_qcursor(self.pil)

    @_check_types.do
    def crop(self, x1: int, y1: int, x2: int, y2: int) -> "Image":
        """
        Cut a rectangle out of the image.

        :param x1: Left edge of the rectangle.
        :type x1: int

        :param y1: Top edge of the rectangle.
        :type y1: int

        :param x2: Right edge of the rectangle.
        :type x2: int

        :param y2: Bottom edge of the rectangle.
        :type y2: int

        :returns: A new image holding the rectangle.
        :rtype: :class:`Image`
        """

        pil = self.pil.convert('RGBA')
        pil = pil.crop((x1, y1, x2, y2))
        return Image(self.name, png_data=utils.pil_image_2_png_bytes(pil))

    @_check_types.do
    def resize(self, w: int, h: int) -> "Image":
        """
        Stretch the image to an exact size.

        :param w: New width in pixels.
        :type w: int

        :param h: New height in pixels.
        :type h: int

        :returns: A new, resized image.
        :rtype: :class:`Image`
        """

        pil = utils.resize_pil_image(self.pil, w, h)
        return Image(self.name, png_data=utils.pil_image_2_png_bytes(pil))

    @_check_types.do
    def resize_keep_aspect(self, w: int, h: int) -> "Image":
        """
        Scale the image to fit a box without distorting it.

        Unlike :meth:`resize`, which stretches to the exact target size, this scales
        down (or up) uniformly so the whole image fits inside the box, then centers it
        both ways on a transparent ``(w, h)`` canvas. For example a 400x100 image
        resized to ``(64, 64)`` becomes 64x16, centered vertically in a 64x64 canvas.

        :param w: Canvas width in pixels.
        :type w: int

        :param h: Canvas height in pixels.
        :type h: int

        :returns: A new image exactly ``(w, h)`` in size.
        :rtype: :class:`Image`
        """

        img = self.pil
        src_w, src_h = img.size

        scale = min(w / src_w, h / src_h)
        new_w = max(1, round(src_w * scale))
        new_h = max(1, round(src_h * scale))

        resized = img.resize((new_w, new_h), resample=_Image.Resampling.LANCZOS)

        canvas = _Image.new('RGBA', (w, h), (0, 0, 0, 0))
        x = (w - new_w) // 2
        y = (h - new_h) // 2
        canvas.paste(resized, (x, y), mask=resized)

        data = utils.pil_image_2_png_bytes(canvas)
        img.close()
        resized.close()
        canvas.close()

        return Image(self.name, png_data=data)

    @_check_types.do
    def rotate(self, angle: int | float) -> "Image":
        """
        Rotate the image counter-clockwise, growing the canvas to fit.

        :param angle: Rotation angle in degrees.
        :type angle: int | float

        :returns: A new, rotated image.
        :rtype: :class:`Image`
        """

        pil = utils.rotate_pil_image(self.pil, angle)
        return Image(self.name, png_data=utils.pil_image_2_png_bytes(pil))

    @_check_types.do
    def recolor(self, r: int, g: int, b: int) -> "Image":
        """
        Paint every pixel one color while keeping its alpha.

        :param r: Red channel value.
        :type r: int

        :param g: Green channel value.
        :type g: int

        :param b: Blue channel value.
        :type b: int

        :returns: A new, recolored image.
        :rtype: :class:`Image`
        """

        img = utils.bytes_data_2_pil_image(self.png_data)

        arr = np.asarray(img)
        arr = arr.copy()
        arr[..., 0] = r
        arr[..., 1] = g
        arr[..., 2] = b

        recolored = _Image.fromarray(arr, 'RGBA')
        res = Image(self.name, png_data=utils.pil_image_2_png_bytes(recolored))
        img.close()
        recolored.close()
        return res

    @_check_types.do
    def __or__(self, other: "Image") -> "Image":
        """
        Join two images on a new canvas sized to hold them side by side.

        The canvas is transparent, as wide as both images together and as tall as the
        taller of the two. The result is named ``'<name>|<other name>'``.

        :param other: The second image.
        :type other: :class:`Image`

        :returns: A new, combined image.
        :rtype: :class:`Image`
        """

        img1 = self.pil
        img2 = other.pil

        w1, h1 = img1.size
        w2, h2 = img2.size

        w = w1 + w2

        if h1 > h2:
            h = h1
            img = _Image.new('RGBA', (w, h), (0, 0, 0, 0))
            x_offset = int((h1 - h2) / 2)
            y_offset = w1
            img.paste(img1)
            img.paste(img2, (x_offset, y_offset))
        else:
            h = h2
            img = _Image.new('RGBA', (w, h), (0, 0, 0, 0))
            x_offset = int((h2 - h1) / 2)
            y_offset = w1
            img.paste(img1, (0, y_offset))
            img.paste(img2, (x_offset, 0))

        data = utils.pil_image_2_png_bytes(img)
        img1.close()
        img2.close()
        img.close()

        return Image(f'{self.name}|{other.name}', png_data=data)

    @_check_types.do
    def __add__(self, other: "Image") -> "Image":
        """
        Lay another image on top of this one, centered.

        The result has the size of this image, so a larger *other* is clipped. The
        other image's alpha is used as the paste mask, and the result is named
        ``'<name>+<other name>'``.

        :param other: The image to put on top.
        :type other: :class:`Image`

        :returns: A new, combined image.
        :rtype: :class:`Image`
        """

        img1 = self.pil
        img2 = other.pil

        w1, h1 = img1.size
        w2, h2 = img2.size

        x_offset = (w1 - w2) // 2 if w1 != w2 else 0
        y_offset = (h1 - h2) // 2 if h1 != h2 else 0

        result = img1.copy()
        result.paste(img2, (x_offset, y_offset), mask=img2)

        data = utils.pil_image_2_png_bytes(result)
        img1.close()
        img2.close()
        result.close()

        return Image(f'{self.name}+{other.name}', png_data=data)


# This is a dynamic loader that acts like a module.
# Done to save memory by only loading icons/images that are actually used.
class ImageLoader:
    """
    Expose a folder's subfolders and PNG files as lazily loaded attributes.

    A subfolder becomes another :class:`ImageLoader` and ``<name>.png`` becomes an
    :class:`Image`, each made on first access and then kept on the loader. This
    saves memory by loading only the icons and images actually used. The loader of
    the package folder stands in for the module, so names defined in the module are
    found through it too. The loader of the ``images`` folder also has
    ``build_wire(row)`` for wire pictures.
    """

    @_check_types.do
    def __init__(self, path: str):
        """
        Set up the loader for one folder.

        When *path* is :data:`BASE_PATH` the loader takes over the module's special
        attributes and replaces the module in :data:`sys.modules`, so attribute access
        on the package resolves lazily.

        :param path: Folder to expose.
        :type path: str
        """

        mod = sys.modules[__name__]

        if path == BASE_PATH:
            self.__dict__['__name__'] = __name__
            self.__dict__['__file__'] = mod.__file__
            self.__dict__['__package__'] = mod.__package__
            self.__dict__['__doc__'] = mod.__doc__
            self.__dict__['__loader__'] = mod.__loader__
            self.__dict__['__spec__'] = mod.__spec__
            self.__dict__['__path__'] = mod.__path__
            self.__dict__['___cached__'] = mod.__cached__

            sys.modules[__name__] = self
        else:
            self.__name__ = os.path.split(path)[-1]

        self.__dict__['__original_module__'] = mod

        self.__base_path__ = path
        if self.__name__ == 'images':
            self.build_wire = self.__build_wire

    @_check_types.do
    def __build_wire(
        self,
        row: _Union["_wire.Wire", "_pjt_wire.PJTWire", "_pjt_wire_service_loop.PJTWireServiceLoop", "_wire_conductor.WireConductor", "_wire_images.WireImageRow"]
    ) -> _Union[Image, None]:
        """
        Get the picture of a wire (``images.build_wire(row)``).

        This is the one place a wire picture is asked for. Which image class draws it
        (single wire, twisted pair or triple, cable, coax, service loop) is decided
        from the row by :func:`~harness_designer.image.wire_images.build_image`, and
        those classes cache by how the wire looks, so there is no cache here.
        ``wire_images`` is imported on the first call, not by this module, because its
        classes subclass :class:`Image`.

        :param row: The row to draw: a catalog ``Wire``, a project ``PJTWire``, a
                    project ``PJTWireServiceLoop`` or, from a list that does not make
                    row objects, a ``WireImageRow``.
        :type row: :class:`~harness_designer.database.global_db.wire.Wire` |
                   :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` |
                   :class:`~harness_designer.database.project_db.pjt_wire_service_loop.PJTWireServiceLoop` |
                   :class:`~harness_designer.database.global_db.wire_conductor.WireConductor` |
                   :class:`~harness_designer.image.wire_images.WireImageRow`

        :returns: The image, or ``None`` when the row cannot be drawn.
        :rtype: :class:`Image` | None
        """

        from . import wire_images

        return wire_images.build_image(row)

    @_check_types.do
    def __getattr__(self, item: str) -> Any:
        """
        Load a sub-loader or an :class:`Image` the first time it is asked for.

        The loader's own attributes are looked at first, then the original module's,
        then a subfolder of that name and last ``<item>.png``.

        :param item: Attribute name to resolve.
        :type item: str

        :returns: The module attribute, :class:`ImageLoader` or :class:`Image`.
        :rtype: 

        :raises AttributeError: If there is no such folder or PNG file.
        """

        if item in self.__dict__:
            return self.__dict__[item]

        module_dict = self.__original_module__.__dict__
        if item in module_dict:
            return module_dict[item]

        path_ = os.path.join(self.__base_path__, item)

        if os.path.isdir(path_):
            attr = ImageLoader(path_)
            self.__dict__[item] = attr
            return attr

        path_ += '.png'

        if os.path.exists(path_):
            attr = Image(item, path_)
            self.__dict__[item] = attr
            return attr

        raise AttributeError(item)


__base = ImageLoader(BASE_PATH)


if TYPE_CHECKING:

    class ip:
        """
        Type checking only namespace for the IP rating images.
        """

        IP1X: Image = ...
        IP2X: Image = ...
        IP3X: Image = ...
        IP4X: Image = ...
        IP5X: Image = ...
        IP6X: Image = ...
        IPX1: Image = ...
        IPX2: Image = ...
        IPX3: Image = ...
        IPX4: Image = ...
        IPX5: Image = ...
        IPX6: Image = ...
        IPX6K: Image = ...
        IPX7: Image = ...
        IPX8: Image = ...
        IPX9: Image = ...
        IPX9K: Image = ...

    class cursors(ImageLoader):
        """
        Type checking only namespace for the cursor images.
        """

        back_angle: Image = ...
        forward_angle: Image = ...
        left_bottom_corner_rotate: Image = ...
        left_right: Image = ...
        left_top_corner_rotate: Image = ...
        move: Image = ...
        pointer: Image = ...
        right_bottom_corner_rotate: Image = ...
        right_top_corner_rotate: Image = ...
        rotate: Image = ...
        up_down: Image = ...

    class icons(ImageLoader):
        """
        Type checking only namespace for the icon images.
        """

        align_horizontal_center: Image = ...
        align_left_edge: Image = ...
        align_right_edge: Image = ...
        align_top_edge: Image = ...
        align_vertical_center: Image = ...
        aling_bottom_edge: Image = ...
        aspect_ratio: Image = ...
        bom: Image = ...
        bundle_cover: Image = ...
        camera: Image = ...
        checkbox: Image = ...
        circle: Image = ...
        connect: Image = ...
        connector: Image = ...
        cpa_lock: Image = ...
        cover: Image = ...
        crop: Image = ...
        cut: Image = ...
        duplicate: Image = ...
        eraser: Image = ...
        file_3ds: Image = ...
        file_import_3d: Image = ...
        flashlight: Image = ...
        flip: Image = ...
        flip_horizontal: Image = ...
        flip_vertical: Image = ...
        flip_x: Image = ...
        flip_y: Image = ...
        flip_z: Image = ...
        hor_vert: Image = ...
        hor_vert_ang: Image = ...
        internet: Image = ...
        layers: Image = ...
        lighting: Image = ...
        light_bulb: Image = ...
        lock: Image = ...
        mip_mapping: Image = ...
        move: Image = ...
        move_x: Image = ...
        move_y: Image = ...
        move_z: Image = ...
        normals: Image = ...
        notes: Image = ...
        note_pen: Image = ...
        rotate: Image = ...
        rotate_camera: Image = ...
        rotate_x: Image = ...
        rotate_y: Image = ...
        rotate_z: Image = ...
        run_script: Image = ...
        scale: Image = ...
        scale_x: Image = ...
        scale_y: Image = ...
        scale_z: Image = ...
        seal: Image = ...
        select_object: Image = ...
        settings: Image = ...
        show_wireframe: Image = ...
        splice: Image = ...
        spot_light: Image = ...
        square: Image = ...
        stop_script: Image = ...
        subdivide_mesh: Image = ...
        terminal: Image = ...
        tool: Image = ...
        tpa_lock: Image = ...
        transition: Image = ...
        uncheckbox: Image = ...
        unlock: Image = ...
        windows: Image = ...
        wire: Image = ...
        zoom_in: Image = ...
        zoom_out: Image = ...
        roll_left: Image = ...
        roll_right: Image = ...
        flip_forward: Image = ...
        flip_backward: Image = ...
        rotate_left: Image = ...
        rotate_right: Image = ...

    class images(ImageLoader):
        """
        Type checking only namespace for the general images.
        """

        header_600x80: Image = ...
        no_image: Image = ...
        download_0: Image = ...
        download_1: Image = ...
        download_2: Image = ...
        download_3: Image = ...
        download_4: Image = ...
        download_5: Image = ...
        wire_base: Image = ...
        wire_conductor: Image = ...
        wire_stripe: Image = ...
        wire_shadow: Image = ...

        @staticmethod
        def build_wire(
            row: _Union["_wire.Wire", "_pjt_wire.PJTWire", "_pjt_wire_service_loop.PJTWireServiceLoop", "_wire_conductor.WireConductor", "_wire_images.WireImageRow"]  # NOQA
        ) -> _Union[Image, None]:
            """
            Type checking stub of the wire picture builder.

            At run time the loader of the ``images`` folder supplies this as
            ``ImageLoader.__build_wire``.

            :param row: The row to draw.
            :type row: :class:`~harness_designer.database.global_db.wire.Wire` |
                       :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` |
                       :class:`~harness_designer.database.project_db.pjt_wire_service_loop.PJTWireServiceLoop` |
                       :class:`~harness_designer.database.global_db.wire_conductor.WireConductor` |
                       :class:`~harness_designer.image.wire_images.WireImageRow`

            :returns: The image, or ``None`` when the row cannot be drawn.
            :rtype: :class:`Image` | None
            """

            pass
