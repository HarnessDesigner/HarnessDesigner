# © 2025-2026 Kevin G. Schlosser

"""
Bringing a local file or a URL into the application's managed storage: download or copy, unzip, re-format an image.
"""

import tempfile
import uuid
import os
import io
import shutil
import zipfile
from PIL import Image

from .. import check_types as _check_types
from . import constants as _constants
from . import exceptions as _exceptions
from . import network as _network


@_check_types.do
def _download_model(con, url: str, is_type: str) -> str:
    """
    Download a 3D model into the temporary directory under a new name.

    A zip is searched for the first file with a model extension. Otherwise the
    extension comes from the content type or, failing that, from the URL.

    :param con: Database connector, used to read the ``file_types`` table.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param url: Source URL.
    :type url: str

    :param is_type: SQL condition selecting the file types,
                    such as ``'is_model=1'``.
    :type is_type: str

    :returns: Path of the saved file.
    :rtype: str

    :raises FileTypeNotSupportedError: If no supported extension can be found.

    :raises SaveFileError: If the file cannot be written.
    """

    con.execute(f'SELECT mimetype, extension FROM file_types WHERE {is_type};')
    rows = con.fetchall()
    mime_types = {k: '.' + v for k, v in rows}
    extensions = ['.' + row[1] for row in rows]

    response, content_type, used_url = _network.requests_get(url, is_retry=False)

    if content_type is not None:
        if content_type in (
            'application/zip',
            'application/x-zip-compressed',
            'model/step+zip'
        ):
            buf = io.BytesIO(response.content)
            zf = zipfile.ZipFile(buf)
            names = zf.namelist()
            for file_name in names:
                ext = os.path.splitext(file_name)[-1]
                if ext in extensions:
                    break

            else:
                zf.close()
                buf.close()
                raise _exceptions.FileTypeNotSupportedError(used_url)

            data = zf.read(file_name)
            zf.close()
            buf.close()
        else:
            if content_type in mime_types:
                ext = mime_types[content_type]
            else:
                candidate_exts = [e for e in extensions if e in used_url]
                if candidate_exts:
                    ext = candidate_exts[0]
                else:
                    raise _exceptions.FileTypeNotSupportedError(used_url)

            data = response.content
    else:
        candidate_exts = [e for e in extensions if e in used_url]
        if candidate_exts:
            ext = candidate_exts[0]
        else:
            raise _exceptions.FileTypeNotSupportedError(used_url)

        data = response.content

    uuid_ = str(uuid.uuid4())
    model_path = os.path.join(tempfile.gettempdir(), uuid_ + ext)

    try:
        with open(model_path, 'wb') as f:
            f.write(data)
    except OSError as err:
        raise _exceptions.SaveFileError(model_path, err.errno)

    return model_path


@_check_types.do
def _reformat_image(img: Image.Image) -> Image.Image:
    """
    Resize an image into a 256x256 RGBA preview.

    The long side becomes 250 pixels and the image is centred on a square filled
    with the colour of its top left pixel.

    :param img: Source image.
    :type img: :class:`~PIL.Image.Image`

    :returns: The preview image.
    :rtype: :class:`~PIL.Image.Image`
    """

    img = img.convert('RGBA')
    o_w, o_h = img.size

    if o_w > o_h:
        aspect_ratio = o_w / o_h

        w = 250
        h = int(w / aspect_ratio)
    else:
        aspect_ratio = o_h / o_w

        h = 250
        w = int(h / aspect_ratio)

    img = img.resize((w, h), Image.Resampling.LANCZOS)

    r, g, b, a = img.getpixel((0, 0))

    new_img = Image.new('RGBA', (256, 256), (r, g, b, a))

    offset_x = int((256 - w) / 2)
    offset_y = int((256 - h) / 2)

    new_img.paste(img, (offset_x, offset_y))
    return new_img


@_check_types.do
def _download_image(con, url: str, image_path: str, is_type: str) -> str:
    """
    Download an image, datasheet or CAD file and save it under a new name.

    Manufacturers serve these differently: the extension may be in the link,
    only the content type in the response header may tell it, or several files
    may be wrapped in a zip (then the first with a supported extension is used).
    The file is saved as ``<image_path>/<first 2 of the uuid>/<uuid><ext>``.

    :param con: Database connector, used to read the ``file_types`` table.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param url: Source URL.
    :type url: str

    :param image_path: Destination directory.
    :type image_path: str

    :param is_type: SQL condition selecting the file types, such as
                    ``'is_image=1'``.
    :type is_type: str

    :returns: Path of the saved file.
    :rtype: str

    :raises FileTypeNotSupportedError: If no supported extension can be found.

    :raises SaveFileError: If the file cannot be written.
    """

    # Downloading an image is not a trivial thing to do. This is because of
    # manufacturers handling images differently. Some there is a single image
    # and the link contains the extension of the image and that is used to
    # determine the type of image it is. Other times there is no extension and
    # the mime type that gets passed back in the header file is what is used to
    # determine what needs to be added for an extension. They also encapsulate
    # more than one image into a zip file and in those cases the file extension
    # is available and that is what gets used.

    con.execute(f'SELECT mimetype, extension FROM file_types WHERE {is_type};')
    rows = con.fetchall()
    mime_types = {k: '.' + v for k, v in rows}
    extensions = ['.' + row[1] for row in rows]

    response, content_type, used_url = _network.requests_get(
        url, is_retry=False, timeout=1000)

    if content_type is not None:
        if content_type in ('application/zip', 'application/x-zip-compressed'):
            buf = io.BytesIO(response.content)
            zf = zipfile.ZipFile(buf)

            names = zf.namelist()
            for file_name in names:
                ext = os.path.splitext(file_name)[-1]
                if ext in extensions:
                    break
            else:
                zf.close()
                buf.close()

                raise _exceptions.FileTypeNotSupportedError(used_url)

            data = zf.read(file_name)

        elif content_type in mime_types:
            ext = mime_types[content_type]
            data = response.content
        else:
            raise _exceptions.FileTypeNotSupportedError(used_url)
    else:
        candidate_exts = [e for e in extensions if e in used_url]
        if candidate_exts:
            ext = candidate_exts[0]
            data = response.content
        else:
            raise _exceptions.FileTypeNotSupportedError(used_url)

    uuid_ = str(uuid.uuid4())
    image_path = os.path.join(image_path, uuid_[:2], uuid_ + ext)

    try:
        with open(image_path, 'wb') as f:
            f.write(data)
    except OSError as err:
        raise _exceptions.SaveFileError(image_path, err.errno)

    return image_path


@_check_types.do
def collect_resource(
    con,
    image_type: int,
    in_path: str | None
) -> tuple[str, bytes] | None:

    """
    Bring a local file or URL into the application's managed storage.

    The file is copied or downloaded into the directory of its category under a
    new UUID name. An image is also turned into a 256x256 PNG preview, replacing
    the file it was made from.

    :param con: Database connector, used to read the settings and file types.
    :type con: :class:`~harness_designer.database.db_connectors.base.ConnectorBase`

    :param image_type: Resource category, one of:

                       * :data:`RESOURCE_TYPE_IMAGE`: An image.
                       * :data:`RESOURCE_TYPE_DATASHEET`: A datasheet.
                       * :data:`RESOURCE_TYPE_CAD`: A CAD drawing.
                       * :data:`RESOURCE_TYPE_MODEL`: A 3D model.
    :type image_type: int

    :param in_path: Local path or URL of the resource.
    :type in_path: str | None

    :returns: ``(uuid, file type id)``; for a model the full path of the file
              takes the place of the uuid. ``None`` if there is no path or the
              category is unknown.
    :rtype: tuple[str, bytes] | None

    :raises ExistingFileNotFoundError: If a local file does not exist.

    :raises FileTypeNotSupportedError: If the file type is not supported.

    :raises ImageReadError: If a collected image cannot be opened.

    :raises SaveFileError: If a file cannot be written.

    :raises RemoveFileError: If the file the preview replaces cannot be removed.

    :raises RequestsError: If a download fails.
    """

    if not in_path:
        return None

    if image_type == _constants.RESOURCE_TYPE_IMAGE:
        path_name = 'image_path'
        is_type = 'is_image=1'
    elif image_type == _constants.RESOURCE_TYPE_DATASHEET:
        path_name = 'datasheet_path'
        is_type = 'is_datasheet=1'
    elif image_type == _constants.RESOURCE_TYPE_CAD:
        path_name = 'cad_path'
        is_type = 'is_cad=1'
    elif image_type == _constants.RESOURCE_TYPE_MODEL:
        path_name = 'model_path'
        is_type = 'is_model=1'
    else:
        return None

    con.execute(f'SELECT value FROM settings WHERE name="{path_name}";')
    image_path = con.fetchall()[0][0]

    if in_path.startswith('http'):
        if image_type == _constants.RESOURCE_TYPE_MODEL:
            image_path = _download_model(con, in_path, is_type)
        else:
            image_path = _download_image(con, in_path, image_path, is_type)

        if image_path is None:
            return None
    else:
        con.execute(f'SELECT extension FROM file_types WHERE {is_type};')
        rows = con.fetchall()
        for row in rows:
            ext = row[0]
            if in_path.endswith('.' + ext):
                uuid_ = str(uuid.uuid4())

                if image_type == _constants.RESOURCE_TYPE_MODEL:
                    image_path = tempfile.gettempdir()

                image_path = os.path.join(image_path, uuid_ + '.' + ext)

                if not os.path.exists(in_path):
                    raise _exceptions.ExistingFileNotFoundError(in_path)

                shutil.copyfile(in_path, image_path)
                break
        else:
            raise _exceptions.FileTypeNotSupportedError(in_path)

    if image_type == _constants.RESOURCE_TYPE_IMAGE:
        # we want to resize the image to fit into a 256, 256 preview so to do
        # that the aspect ratio needs to be calculate. we have to first
        # determine the long "side" and then set that one to 256 and using the
        # aspect ratio set the smaller size to 256 * aspect. We also want the
        # image to be properly centered in that 256 x 256 because one side might
        # be smaller so we create a new empty image and paste the resized image

        try:
            img = Image.open(image_path)
        except Exception as err:  # NOQA
            raise _exceptions.ImageReadError(image_path) from err

        img = _reformat_image(img)

        new_image_path = os.path.splitext(image_path)[0] + '.png'

        try:
            img.save(new_image_path)
        except Exception as err:  # NOQA
            raise _exceptions.SaveFileError(new_image_path, -50)

        if image_path != new_image_path:
            try:
                os.remove(image_path)
            except OSError as err:
                raise _exceptions.RemoveFileError(image_path, err.errno) from err

        image_path = new_image_path

    filename = os.path.split(image_path)[-1]
    uuid_, ext = os.path.splitext(filename)

    con.execute(
        f'SELECT id FROM file_types WHERE {is_type} AND extension="{ext[1:]}";')

    file_type_id = con.fetchall()[0][0]

    if image_type == _constants.RESOURCE_TYPE_MODEL:
        return image_path, file_type_id

    return uuid_, file_type_id
