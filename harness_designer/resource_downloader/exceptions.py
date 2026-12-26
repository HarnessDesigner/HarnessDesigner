# © 2025-2026 Kevin G. Schlosser

"""
The errors raised while collecting a resource.
"""

from .. import check_types as _check_types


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
