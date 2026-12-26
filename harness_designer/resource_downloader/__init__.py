# © 2025-2026 Kevin G. Schlosser

"""
Background downloading of the catalog's files.

Images, data sheets, CAD files and 3D models are collected on pools of worker threads;
:class:`~harness_designer.resource_downloader.manager.DownloadManager` is what the rest of the application uses.

This file holds imports and nothing else: the names the rest of the application uses, so that it can write
``resource_downloader.collect_resource`` instead of knowing which file a name lives in.

* ``constants``: the request headers and the ``RESOURCE_TYPE_*`` categories.
* ``exceptions``: the errors raised while collecting a resource.
* ``network``: HTTP requests and cookies.
* ``collect``: bringing a local file or a URL into the managed storage.
* ``pool``: the worker pools. ``db_broker``: a worker thread's database connection.
* ``image_handler``: the pool handler for images, data sheets and CAD files.
* ``model_convert``: reading a 3D model file into a mesh. ``model_handler``: the pool handler for models.
* ``manager``: :class:`~harness_designer.resource_downloader.manager.DownloadManager`, the one the application calls.

The handler modules (``image_handler``, ``model_handler``) and ``db_broker`` are not imported here: the manager imports them
when it starts, so that importing this package does not load OCP, pyassimp and pyfqmr.
"""

from .constants import (
    RESOURCE_TYPE_IMAGE,
    RESOURCE_TYPE_DATASHEET,
    RESOURCE_TYPE_CAD,
    RESOURCE_TYPE_MODEL
)

from .exceptions import (
    ResourceException,
    RequestsError,
    ImageReadError,
    SaveFileError,
    RemoveFileError,
    FileTypeNotSupportedError,
    ExistingFileNotFoundError
)

from .network import requests_get, handle_cookie
from .collect import collect_resource
from .manager import DownloadManager


__all__ = [
    'RESOURCE_TYPE_IMAGE',
    'RESOURCE_TYPE_DATASHEET',
    'RESOURCE_TYPE_CAD',
    'RESOURCE_TYPE_MODEL',
    'ResourceException',
    'RequestsError',
    'ImageReadError',
    'SaveFileError',
    'RemoveFileError',
    'FileTypeNotSupportedError',
    'ExistingFileNotFoundError',
    'requests_get',
    'handle_cookie',
    'collect_resource',
    'DownloadManager'
]
