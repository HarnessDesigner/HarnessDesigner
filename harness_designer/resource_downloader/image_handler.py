# © 2025-2026 Kevin G. Schlosser

"""
Downloading of images, data sheets and CAD files on pool threads.

Progress and errors are sent to the main thread with ``app.CallAfter``.
"""

from typing import TYPE_CHECKING, Any, Union as _Union

import traceback

from . import pool as _pool
from . import collect as _collect
from . import constants as _constants
from . import exceptions as _exceptions

if TYPE_CHECKING:
    from . import db_broker as _db_broker
    from ..database.global_db import image as _image
    from ..database.global_db import resource_state as _resource_state
    from ..database.global_db import datasheet as _datasheet
    from ..database.global_db import cad as _cad


# Errors a retry cannot help with.
_NO_RETRY = (-500, -100, -600, -20)


def _show_progress(
    resource: "_resource_state.ResourceState",
    db_obj: _Union["_image.Image", "_datasheet.Datasheet", "_cad.CAD"],
    step: int
) -> None:

    """
    Record a download's progress; runs on the main thread.

    :param resource: Resource state row of the download.
    :type resource: :class:`~harness_designer.database.global_db.resource_state.ResourceState`

    :param db_obj: Row of the file being downloaded.
    :type db_obj: :class:`~harness_designer.database.global_db.image.Image` | :class:`~harness_designer.database.global_db.datasheet.Datasheet` | :class:`~harness_designer.database.global_db.cad.CAD`

    :param step: Step that was reached.
    :type step: int
    """

    db_obj.set_progress(step)
    resource.update_progress(step)


def _show_done(
    resource: "_resource_state.ResourceState",
    db_obj: _Union["_image.Image", "_datasheet.Datasheet", "_cad.CAD"]
) -> None:

    """
    Finish a successful download; runs on the main thread.

    The resource state row is deleted and the file's row is told the download is
    complete.

    :param resource: Resource state row of the download.
    :type resource: :class:`~harness_designer.database.global_db.resource_state.ResourceState`

    :param db_obj: Row of the downloaded file.
    :type db_obj: :class:`~harness_designer.database.global_db.image.Image` | :class:`~harness_designer.database.global_db.datasheet.Datasheet` | :class:`~harness_designer.database.global_db.cad.CAD`
    """

    db_obj.set_progress(5)
    resource.delete()
    db_obj.download_complete()


def _show_error(
    resource: "_resource_state.ResourceState",
    db_obj: _Union["_image.Image", "_datasheet.Datasheet", "_cad.CAD"],
    message: dict[str, Any]
) -> None:

    """
    Record a failed download; runs on the main thread.

    :param resource: Resource state row of the download.
    :type resource: :class:`~harness_designer.database.global_db.resource_state.ResourceState`

    :param db_obj: Row of the file that failed.
    :type db_obj: :class:`~harness_designer.database.global_db.image.Image` | :class:`~harness_designer.database.global_db.datasheet.Datasheet` | :class:`~harness_designer.database.global_db.cad.CAD`

    :param message: The job's data plus what is known about the error.
    :type message: dict[str, Any]
    """

    db_obj.set_progress(-1)
    resource.set_error(**message)


class ImageHandler(_pool.Handler):
    """
    Download and register the images, data sheets and CAD files that are
    missing.

    Each thread has a database connection of its own; the only thing written
    through it is the file's uuid and file type.
    """

    def __init__(self, credentials: dict[str, Any]):
        """
        Store how to open the database.

        :param credentials: How to open the database, as
                            ``db_broker.connect_to_database`` wants it.
        :type credentials: dict[str, Any]
        """

        from .. import app

        self._credentials = credentials
        self._app = app

    def open(self) -> "_db_broker.BaseConnector":
        """
        Open the database connection of a pool thread.

        :returns: The connector, which the pool passes to :meth:`run`.
        :rtype: :class:`~harness_designer.resource_downloader.db_broker.BaseConnector`

        :raises RuntimeError: If the database type is unknown.
        """

        from . import db_broker

        connector = db_broker.connect_to_database(self._credentials)

        if connector is None:
            raise RuntimeError('IMAGE DOWNLOADER: unknown database type')

        return connector

    def close(self, state: "_db_broker.BaseConnector") -> None:
        """
        Close a pool thread's database connection.

        :param state: The connector that :meth:`open` returned.
        :type state: :class:`~harness_designer.resource_downloader.db_broker.BaseConnector`
        """

        state.close()

    def _step(self, job: _pool.Job, message: dict[str, Any], step: int) -> None:
        """
        Report a step of a download to the main thread.

        Step 5 is the last one and finishes the download.

        :param job: The download.
        :type job: :class:`~harness_designer.resource_downloader.pool.Job`

        :param message: The job's report; its ``step`` is set.
        :type message: dict[str, Any]

        :param step: Step that was reached, 1 to 5.
        :type step: int
        """

        message['step'] = step

        if step == 5:
            self._app.CallAfter(_show_done, job.resource, job.key)
        else:
            self._app.CallAfter(_show_progress, job.resource, job.key, step)

    def _error(self, job: _pool.Job, message: dict[str, Any]) -> None:
        """
        Report a failed download to the main thread.

        ``allow_retry`` is cleared for the errors a retry cannot help with.

        :param job: The download.
        :type job: :class:`~harness_designer.resource_downloader.pool.Job`

        :param message: The job's report, holding ``err_no``.
        :type message: dict[str, Any]
        """

        message['allow_retry'] = message['err_no'] not in _NO_RETRY

        self._app.CallAfter(_show_error, job.resource, job.key, message)

    def fail(self, job: _pool.Job, err_no: int, err_msg: str, trace: str) -> None:
        """
        Report a download that ended in an error nothing else handled.

        :param job: The download.
        :type job: :class:`~harness_designer.resource_downloader.pool.Job`

        :param err_no: Error number.
        :type err_no: int

        :param err_msg: Error message.
        :type err_msg: str

        :param trace: Formatted traceback.
        :type trace: str
        """

        message = job.data.copy()

        message['step'] = 0
        message['err_no'] = err_no
        message['err_msg'] = err_msg
        message['traceback'] = trace

        self._error(job, message)

    def run(self, state: "_db_broker.BaseConnector", job: _pool.Job) -> None:
        """
        Download one file and record its uuid and file type.

        Failures are reported to the main thread rather than raised.

        :param state: The thread's database connector.
        :type state: :class:`~harness_designer.resource_downloader.db_broker.BaseConnector`

        :param job: The download; its data holds the row ``id`` and resource
                    ``type``.
        :type job: :class:`~harness_designer.resource_downloader.pool.Job`
        """

        connector = state
        db_id = job.data['id']
        type_ = job.data['type']

        message = job.data.copy()

        # Step 1: the work has started. The claim is already held and the
        # resource state row gets its progress through the main thread.
        self._step(job, message, 1)

        if type_ == _constants.RESOURCE_TYPE_CAD:
            table_name = 'cads'
        elif type_ == _constants.RESOURCE_TYPE_DATASHEET:
            table_name = 'datasheets'
        elif type_ == _constants.RESOURCE_TYPE_IMAGE:
            table_name = 'images'
        else:
            message['err_no'] = -100
            message['err_msg'] = f'Unknown resource type ({type_})'
            self._error(job, message)

            return

        connector.execute(
            f'SELECT uuid, path FROM {table_name} WHERE id=?;', (db_id,))

        image = connector.fetchall()

        if not image:
            message['err_no'] = -500
            message['err_msg'] = (f'Record does not exist in '
                                  f'table "{table_name}" ({db_id})')
            self._error(job, message)

            return

        self._step(job, message, 2)

        uuid, path = image[0]

        if uuid is not None or not path:
            message['err_no'] = -600
            message['err_msg'] = (f'Record uuid or path is not '
                                  f'correct "{table_name}" ({db_id})')
            self._error(job, message)

            return

        self._step(job, message, 3)

        try:
            values = _collect.collect_resource(connector, type_, path)

        except _exceptions.RequestsError as err:
            message['err_no'] = err.code
            message['err_msg'] = err.__msg__
            message['err_path'] = err.url
            message['traceback'] = ''.join(traceback.format_exception(err))
            self._error(job, message)

            return

        # catchall for all other resource exceptions
        except _exceptions.ResourceException as err:
            message['err_no'] = err.code  # NOQA
            message['err_msg'] = err.__msg__
            message['err_path'] = err.path  # NOQA
            message['traceback'] = ''.join(traceback.format_exception(err))
            self._error(job, message)

            return

        if values is None:
            message['err_no'] = -1000
            message['err_msg'] = (f'This should not occur '
                                  f'"{table_name}" ({db_id})')
            self._error(job, message)

            return

        self._step(job, message, 4)

        file_id, file_type_id = values

        # Only DB write permitted here: uuid and file_type_id.
        connector.execute(
            f'UPDATE {table_name} SET file_type_id=?, uuid=? '
            f'WHERE id=?;', (file_type_id, file_id, db_id))

        connector.commit()

        self._step(job, message, 5)
