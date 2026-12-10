# © 2025-2026 Kevin G. Schlosser

from typing import TYPE_CHECKING, Any, Union as _Union

import traceback

from . import pool as _pool
from .. import resources as _resources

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
    Runs on the main thread.
    """

    db_obj.set_progress(step)
    resource.update_progress(step)


def _show_done(
    resource: "_resource_state.ResourceState",
    db_obj: _Union["_image.Image", "_datasheet.Datasheet", "_cad.CAD"]
) -> None:

    """
    Runs on the main thread.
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
    Runs on the main thread.
    """

    db_obj.set_progress(-1)
    resource.set_error(**message)


class ImageHandler(_pool.Handler):
    """
    Downloads and registers the images, datasheets and CAD files that are
    missing from the resource folders. Each thread has a database connection
    of its own; the only thing written through it is the file's uuid and
    file type.
    """

    def __init__(self, credentials: dict[str, Any]):
        """
        :param credentials: How to open the database, as
                            ``db_broker.connect_to_database`` wants it.
        :type credentials: dict[str, Any]
        """

        from .. import app

        self._credentials = credentials
        self._app = app

    def open(self) -> "_db_broker.BaseConnector":
        from . import db_broker

        connector = db_broker.connect_to_database(self._credentials)

        if connector is None:
            raise RuntimeError('IMAGE DOWNLOADER: unknown database type')

        return connector

    def close(self, state: "_db_broker.BaseConnector") -> None:
        state.close()

    def _step(self, job: _pool.Job, message: dict[str, Any], step: int) -> None:
        message['step'] = step

        if step == 5:
            self._app.CallAfter(_show_done, job.resource, job.key)
        else:
            self._app.CallAfter(_show_progress, job.resource, job.key, step)

    def _error(self, job: _pool.Job, message: dict[str, Any]) -> None:
        message['allow_retry'] = message['err_no'] not in _NO_RETRY

        self._app.CallAfter(_show_error, job.resource, job.key, message)

    def fail(self, job: _pool.Job, err_no: int, err_msg: str, trace: str) -> None:
        message = job.data.copy()

        message['step'] = 0
        message['err_no'] = err_no
        message['err_msg'] = err_msg
        message['traceback'] = trace

        self._error(job, message)

    def run(self, state: "_db_broker.BaseConnector", job: _pool.Job) -> None:
        connector = state
        db_id = job.data['id']
        type_ = job.data['type']

        message = job.data.copy()

        # Step 1: the work has started. The claim is already held and the
        # resource state row gets its progress through the main thread.
        self._step(job, message, 1)

        if type_ == _resources.RESOURCE_TYPE_CAD:
            table_name = 'cads'
        elif type_ == _resources.RESOURCE_TYPE_DATASHEET:
            table_name = 'datasheets'
        elif type_ == _resources.RESOURCE_TYPE_IMAGE:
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
            values = _resources.collect_resource(connector, type_, path)

        except _resources.RequestsError as err:
            message['err_no'] = err.code
            message['err_msg'] = err.__msg__
            message['err_path'] = err.url
            message['traceback'] = ''.join(traceback.format_exception(err))
            self._error(job, message)

            return

        # catchall for all other resource exceptions
        except _resources.ResourceException as err:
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
