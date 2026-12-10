# © 2025-2026 Kevin G. Schlosser

"""
Helpers for downloading and normalising external resource files.
"""

import tempfile
import requests
import time
import uuid
import os
import io
import shutil
import zipfile
from PIL import Image
import requests.exceptions
from urllib.parse import urlsplit
import http.cookiejar

from . import check_types as _check_types

COOKIES = {}

header = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Encoding": "gzip, deflate, br, zstd",
    "Accept-Language": "en-US,en;q=0.9",
    "Connection": "keep-alive",
    "Priority": "u=0, i",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-GPC": "1",
    "Upgrade-Insecure-Requests": "1",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:151.0) "
        "Gecko/20100101 Firefox/151.0"
    )
}


class ResourceException(Exception):
    """
    Base class of the errors raised while collecting a resource.

    Subclasses set ``__msg__``, which is used as the exception message.
    """

    __msg__ = 'Resource Base Exception'

    @_check_types.do
    def __init__(self):
        """
        Create the exception with the class message ``__msg__``.
        """

        super().__init__(self.__msg__)


class RequestsError(ResourceException):
    """
    A download failed.

    Public attributes:

    * ``code``: HTTP status code.
    * ``url``: The URL that failed.
    """

    __msg__ = ''

    @_check_types.do
    def __init__(self, msg: str, code: int, url: str):
        """
        Store the failure details.

        :param msg: Error message, the HTTP reason phrase.
        :type msg: str

        :param code: HTTP status code.
        :type code: int

        :param url: The URL that failed.
        :type url: str
        """

        self.__msg__ = msg
        self.code = code
        self.url = url
        super().__init__()


class ImageReadError(ResourceException):
    """
    A collected image could not be opened.

    Public attributes:

    * ``path``: Path of the file.
    * ``code``: Always -10.
    """

    __msg__ = 'Image Read Error'

    @_check_types.do
    def __init__(self, path: str):
        """
        Store the path of the unreadable image.

        :param path: Path of the file.
        :type path: str
        """

        self.path = path
        self.code = -10
        super().__init__()


class SaveFileError(ResourceException):
    """
    A resource could not be written to disk.

    Public attributes:

    * ``path``: Path being written.
    * ``code``: Error number.
    """

    __msg__ = 'Save File Error'

    @_check_types.do
    def __init__(self, path: str, code: int):
        """
        Store the path and error number.

        :param path: Path being written.
        :type path: str

        :param code: Error number.
        :type code: int
        """

        self.path = path
        self.code = code
        super().__init__()


class RemoveFileError(ResourceException):
    """
    A superseded file could not be removed.

    Public attributes:

    * ``path``: Path of the file.
    * ``code``: Error number.
    """

    __msg__ = 'Remove File Error'

    @_check_types.do
    def __init__(self, path: str, code: int):
        """
        Store the path and error number.

        :param path: Path of the file.
        :type path: str

        :param code: Error number.
        :type code: int
        """

        self.path = path
        self.code = code
        super().__init__()


class FileTypeNotSupportedError(ResourceException):
    """
    The resource is not of a file type listed for its category.

    Public attributes:

    * ``path``: Path or URL of the resource.
    * ``code``: Always -20.
    """

    __msg__ = 'File Type Not Supported'

    @_check_types.do
    def __init__(self, path: str):
        """
        Store the path of the rejected resource.

        :param path: Path or URL of the resource.
        :type path: str
        """

        self.path = path
        self.code = -20
        super().__init__()


class ExistingFileNotFoundError(ResourceException):
    """
    A local file that was to be collected does not exist.

    Public attributes:

    * ``path``: Path of the missing file.
    * ``code``: Always -30.
    """

    __msg__ = 'File Not Found'

    @_check_types.do
    def __init__(self, path: str):
        """
        Store the path of the missing file.

        :param path: Path of the missing file.
        :type path: str
        """

        self.path = path
        self.code = -30
        super().__init__()


@_check_types.do
def handle_cookie(response: requests.Response) -> None:
    """
    Remember the cookies of a response, by domain.

    Only cookies that specify a domain are kept, in :data:`COOKIES`.

    :param response: HTTP response returned by :mod:`requests`.
    :type response: :class:`~requests.Response`
    """

    for cookie in response.cookies:
        if not cookie.domain_specified:
            continue

        domain = cookie.domain
        if domain:
            if cookie.domain.startswith('.'):
                domain = domain[1:]

            if domain not in COOKIES:
                COOKIES[domain] = {}

            COOKIES[domain][cookie.name] = cookie


@_check_types.do
def requests_get(
    url: str,
    is_retry: bool = False,
    **kwargs: object
) -> tuple[requests.Response, str | None, str]:

    """
    Fetch a URL with browser like headers and the cookies remembered for it.

    TE URLs have a doubled slash fixed, and a 503 from ``api.te.com`` is retried
    on ``www.te.com``. A request that raises is tried once more. The response
    cookies are remembered.

    :param url: Resource URL to request.
    :type url: str

    :param is_retry: Whether this is the second attempt. Used internally, for
                     requests to TE need the cookie of the first.
    :type is_retry: bool

    :param kwargs: Extra keyword arguments passed to :func:`requests.get`.
    :type kwargs: object

    :returns: The response, the content type without its parameters
              (``None`` if there is none) and the URL actually used.
    :rtype: tuple[:class:`~requests.Response`, str | None, str]

    :raises RequestsError: If the second attempt fails as well.
    """

    if 'api.te.com' in url or 'www.te.com' in url:
        url = url.replace('//content', '/content')

    split_url = urlsplit(url)

    cookies = http.cookiejar.CookieJar()
    domain = split_url.netloc
    path = split_url.path

    for cookie_domain in COOKIES.keys():
        if domain.endswith(cookie_domain):
            domain_cookies = COOKIES[cookie_domain]
            for cookie in domain_cookies.values():
                if cookie.path_specified:
                    if path.startswith(cookie.path):
                        cookies.set_cookie(cookie)
                else:
                    cookies.set_cookie(cookie)
    try:
        response = requests.get(url, headers=header, cookies=cookies, **kwargs)

        if response.status_code == 503:
            if 'api.te.com' in url:
                url = url.replace('api.te.com', 'www.te.com')

                return requests_get(url, is_retry=False, **kwargs)

    except requests.exceptions.RequestException as err:
        if err.response.status_code == 503:
            if 'api.te.com' in url:
                url = url.replace('api.te.com', 'www.te.com')

                return requests_get(url, is_retry=False, **kwargs)

        if is_retry:
            new_err = RequestsError(
                err.response.reason, err.response.status_code, url)

            raise new_err from err
        else:
            return requests_get(url, is_retry=True, **kwargs)

    handle_cookie(response)

    content_type = response.headers.get(
        'content-type', response.headers.get('Content-Type', ''))

    if content_type:
        content_type = content_type.split(';')[0]
    else:
        content_type = None

    return response, content_type, url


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

    response, content_type, used_url = requests_get(url, is_retry=False)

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
                raise FileTypeNotSupportedError(used_url)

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
                    raise FileTypeNotSupportedError(used_url)

            data = response.content
    else:
        candidate_exts = [e for e in extensions if e in used_url]
        if candidate_exts:
            ext = candidate_exts[0]
        else:
            raise FileTypeNotSupportedError(used_url)

        data = response.content

    uuid_ = str(uuid.uuid4())
    model_path = os.path.join(tempfile.gettempdir(), uuid_ + ext)

    try:
        with open(model_path, 'wb') as f:
            f.write(data)
    except OSError as err:
        raise SaveFileError(model_path, err.errno)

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

    response, content_type, used_url = requests_get(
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

                raise FileTypeNotSupportedError(used_url)

            data = zf.read(file_name)

        elif content_type in mime_types:
            ext = mime_types[content_type]
            data = response.content
        else:
            raise FileTypeNotSupportedError(used_url)
    else:
        candidate_exts = [e for e in extensions if e in used_url]
        if candidate_exts:
            ext = candidate_exts[0]
            data = response.content
        else:
            raise FileTypeNotSupportedError(used_url)

    uuid_ = str(uuid.uuid4())
    image_path = os.path.join(image_path, uuid_[:2], uuid_ + ext)

    try:
        with open(image_path, 'wb') as f:
            f.write(data)
    except OSError as err:
        raise SaveFileError(image_path, err.errno)

    return image_path


RESOURCE_TYPE_IMAGE = 1
RESOURCE_TYPE_DATASHEET = 2
RESOURCE_TYPE_CAD = 3
RESOURCE_TYPE_MODEL = 4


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

    if image_type == RESOURCE_TYPE_IMAGE:
        path_name = 'image_path'
        is_type = 'is_image=1'
    elif image_type == RESOURCE_TYPE_DATASHEET:
        path_name = 'datasheet_path'
        is_type = 'is_datasheet=1'
    elif image_type == RESOURCE_TYPE_CAD:
        path_name = 'cad_path'
        is_type = 'is_cad=1'
    elif image_type == RESOURCE_TYPE_MODEL:
        path_name = 'model_path'
        is_type = 'is_model=1'
    else:
        return None

    con.execute(f'SELECT value FROM settings WHERE name="{path_name}";')
    image_path = con.fetchall()[0][0]

    if in_path.startswith('http'):
        if image_type == RESOURCE_TYPE_MODEL:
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

                if image_type == RESOURCE_TYPE_MODEL:
                    image_path = tempfile.gettempdir()

                image_path = os.path.join(image_path, uuid_ + '.' + ext)

                if not os.path.exists(in_path):
                    raise ExistingFileNotFoundError(in_path)

                shutil.copyfile(in_path, image_path)
                break
        else:
            raise FileTypeNotSupportedError(in_path)

    if image_type == RESOURCE_TYPE_IMAGE:
        # we want to resize the image to fit into a 256, 256 preview so to do
        # that the aspect ratio needs to be calculate. we have to first
        # determine the long "side" and then set that one to 256 and using the
        # aspect ratio set the smaller size to 256 * aspect. We also want the
        # image to be properly centered in that 256 x 256 because one side might
        # be smaller so we create a new empty image and paste the resized image

        try:
            img = Image.open(image_path)
        except Exception as err:  # NOQA
            raise ImageReadError(image_path) from err

        img = _reformat_image(img)

        new_image_path = os.path.splitext(image_path)[0] + '.png'

        try:
            img.save(new_image_path)
        except Exception as err:  # NOQA
            raise SaveFileError(new_image_path, -50)

        if image_path != new_image_path:
            try:
                os.remove(image_path)
            except OSError as err:
                raise RemoveFileError(image_path, err.errno) from err

        image_path = new_image_path

    filename = os.path.split(image_path)[-1]
    uuid_, ext = os.path.splitext(filename)

    con.execute(
        f'SELECT id FROM file_types WHERE {is_type} AND extension="{ext[1:]}";')

    file_type_id = con.fetchall()[0][0]

    if image_type == RESOURCE_TYPE_MODEL:
        return image_path, file_type_id

    return uuid_, file_type_id
