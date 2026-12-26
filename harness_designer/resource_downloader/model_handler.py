# © 2025-2026 Kevin G. Schlosser

"""
Converting 3D models on pool threads.

A source file is read and reduced by :mod:`~harness_designer.resource_downloader.model_convert`, then given normals and saved
as an ``.hdm`` file; only its metadata goes into the database. Each conversion runs on a thread of its own so that a
watchdog can give up on it.
"""

from typing import TYPE_CHECKING, Any

import os
import threading
import numpy as np
import traceback
import uuid as _uuid

from .. import utils as _utils
from .. import config as _config
from .. import logger as _logger
from . import pool as _pool
from . import collect as _collect
from . import constants as _constants
from . import exceptions as _exceptions
from . import model_convert as _model_convert

if TYPE_CHECKING:
    from . import manager as _manager
    from . import db_broker as _db_broker


MODEL_ERROR_TITLE = '3D Model Conversion Error'
MODEL_WATCHDOG_TITLE = '3D Model Conversion Watchdog timeout'


class _Cancelled(Exception):
    """
    Raised inside a conversion the watchdog gave up on.

    It is raised at the conversion's next step, so that it stops without saving
    anything.
    """


class _Conversion(threading.Thread):
    """
    Download and convert one model on a thread of its own.

    It has its own database connection, so that its thread in the pool can give
    up on it when it takes too long: a thread cannot be stopped from outside, so
    a conversion that is given up on is left to finish, and ``cancelled`` stops
    it from saving anything once it does.

    * handler: The :class:`ModelHandler` that started it.
    * job: The download being converted.
    * use_loose_tessellation: Whether STEP files get the coarse tessellation.
    * cancelled: Set when the conversion is given up on.
    * exception: The unexpected exception that ended it, or ``None``.
    """

    def __init__(self, handler: "ModelHandler", job: _pool.Job,
                 use_loose_tessellation: bool, cancelled: threading.Event):
        """
        Set up the thread; it is not started.

        :param handler: Handler that opens the connection and owns the manager.
        :type handler: :class:`ModelHandler`

        :param job: The download to convert.
        :type job: :class:`~harness_designer.resource_downloader.pool.Job`

        :param use_loose_tessellation: Whether to use the coarse tessellation.
        :type use_loose_tessellation: bool

        :param cancelled: Set by the caller to give up on the conversion.
        :type cancelled: :class:`~threading.Event`
        """

        self.handler = handler
        self.job = job
        self.use_loose_tessellation = use_loose_tessellation
        self.cancelled = cancelled
        self.exception = None

        threading.Thread.__init__(self, name='model_conversion')
        self.daemon = True

    def _step(self, step: int) -> None:
        """
        Record and report that a step was reached.

        :param step: The step.
        :type step: int

        :raises _Cancelled: If the conversion has been given up on.
        """

        if self.cancelled.is_set():
            raise _Cancelled()

        self.job.data['step'] = step
        self.handler.manager.model_step(self.job, step)

    def _error(self, **fields: Any) -> None:
        """
        Report that the conversion failed.

        :param fields: Error details added to the job's data.
        :type fields: Any

        :raises _Cancelled: If the conversion has been given up on.
        """

        if self.cancelled.is_set():
            raise _Cancelled()

        message = self.job.data

        message.update(fields)

        self.handler.manager.model_error(self.job, message, MODEL_ERROR_TITLE)

    def run(self) -> None:
        """
        Thread body: open a connection, convert, and close it.

        An unexpected exception is kept in ``exception`` for the waiting thread.
        """

        connector = None

        try:
            connector = self.handler.connect()
            self._convert(connector)

        except _Cancelled:
            pass

        except Exception as err:  # NOQA
            self.exception = err

        finally:
            if connector is not None:
                connector.close()

    def _convert(self, connector: "_db_broker.BaseConnector") -> None:
        """
        Download the model, convert it and record the result.

        Steps 1 to 11 are reported along the way. Expected failures are reported
        through :meth:`_error` and end the conversion. The downloaded source
        file is removed once the database row has been updated.

        :param connector: This thread's database connection.
        :type connector: :class:`~harness_designer.resource_downloader.db_broker.BaseConnector`

        :raises _Cancelled: If the conversion has been given up on.
        """

        message = self.job.data

        model_id = message['id']
        model_dir = message['path']

        self._step(1)

        connector.execute(f'SELECT target_count, aggressiveness, '
                          f'update_rate, iterations, simplify, '
                          f'path FROM models3d WHERE id=?;', (model_id,))

        model_data = connector.fetchall()

        if not model_data:
            self._error(err_msg='invalid database row', err_no=-10001,
                        allow_retry=False)
            return

        self._step(2)

        (target_count, aggressiveness, update_rate,
         iterations, simplify, path) = model_data[0]

        if not path:
            self._error(err_msg='invalid model url/path', err_no=-10002,
                        allow_retry=True)
            return

        self._step(3)

        try:
            file_path = _collect.collect_resource(
                connector, _constants.RESOURCE_TYPE_MODEL, path)
        except _exceptions.RequestsError as err:
            self._error(err_no=err.code, err_msg=err.__msg__,
                        traceback=''.join(traceback.format_exception(err)),
                        allow_retry=True)
            return

        # catchall for all other resource exceptions
        except _exceptions.ResourceException as err:
            self._error(err_no=err.code, err_msg=err.__msg__,  # NOQA
                        err_path=err.path,  # NOQA
                        traceback=''.join(traceback.format_exception(err)),
                        allow_retry=False)
            return

        if file_path is None:
            self._error(
                err_no=-10003, allow_retry=False,
                err_msg=f'This should not occur "models3d" ({model_id})')
            return

        self._step(4)

        model_path, file_type_id = file_path

        connector.execute(
            f'SELECT extension FROM file_types WHERE id=?;', (file_type_id,))

        rows = connector.fetchall()

        if not rows:
            self._error(err_msg='unsupported file type', err_no=-10004,
                        allow_retry=False)
            return

        ext = rows[0][0]

        self._step(5)

        if not os.path.exists(model_path):
            self._error(err_msg=f'file does not exist ("{model_path}")',
                        err_no=-10005, allow_retry=False)
            return

        if ext.lower() in ('step', 'stp'):
            assembly_markers = _model_convert.find_assembly_markers(model_path)

            if assembly_markers:
                self._error(
                    err_msg=(
                        f'Manufacturer "{message["mfg"]}", part number '
                        f'"{message["part_number"]}": this STEP file bundles multiple '
                        f'assembled part instances instead of a single part (found: '
                        f'{", ".join(assembly_markers)}). Mesh simplification has no '
                        f'way to reduce triangle count across bodies it does not know '
                        f'are related, so this file needs to be split into separate '
                        f'model files -- one per part -- before it can be imported.'),
                    err_no=-10006, allow_retry=False, model_path=model_path)
                return

        try:
            vertices, faces = _model_convert.load_model(
                model_path,
                use_loose_tessellation=self.use_loose_tessellation)
        except _model_convert.ModelLoadError as err:
            self._error(
                err_msg=(f'Manufacturer "{message["mfg"]}", part number '
                         f'"{message["part_number"]}": the {ext.upper()} '
                         f'file {err}'),
                err_no=-10007, allow_retry=False, model_path=model_path)
            return

        vertices = _model_convert.center_model(vertices)

        if simplify:
            self._step(6)

            vertices, faces = _model_convert.reduce_triangles(
                vertices, faces, target_count, aggressiveness, iterations
            )

        self._step(7)

        packed, vertex_count = _utils.compute_normals(vertices, faces)

        self._step(8)

        # The packed array is saved as an uncompressed .hdm file: a
        # short text header (see utils/hdm.py) followed by the plain
        # .npy data. The main thread opens the file as a numpy memory map
        # and streams it straight into the GPU vertex buffer.
        unpacked_verts = packed[:vertex_count * 3].reshape(-1, 3)
        aabb1, aabb2 = _utils.compute_aabb(unpacked_verts)

        aabb = np.array(
            [aabb1.as_float, aabb2.as_float], dtype=np.float32)

        aabb = [[float(str(item2)) for item2 in item1]
                for item1 in aabb.tolist()]

        obb = _utils.compute_obb(aabb1, aabb2)

        obb = [[float(str(item2)) for item2 in item1]
               for item1 in obb.tolist()]

        uuid = str(_uuid.uuid4())

        directory = os.path.join(model_dir, uuid[:2])
        os.makedirs(directory, exist_ok=True)

        # nothing is written for a conversion the watchdog gave up on
        if self.cancelled.is_set():
            raise _Cancelled()

        _utils.save_hdm(os.path.join(
            directory, f'{uuid}{_utils.HDM_EXTENSION}'), packed)

        self._step(9)

        # Only DB writes permitted here: uuid, file_type_id and the model
        # metadata (vertex_count, aabb, obb).
        connector.execute('UPDATE models3d SET file_type_id=?, uuid=?, '
                          'vertex_count=?, aabb=?, obb=? WHERE id=?;',
                          (file_type_id, uuid, vertex_count,
                           str(aabb), str(obb), model_id))

        connector.commit()

        self._step(10)

        os.remove(model_path)

        # Step 11: final success; the main thread updates resource_state.
        self._step(11)


class ModelHandler(_pool.Handler):
    """
    Download and convert models.

    Each job is converted on a thread of its own that the pool's thread waits
    for, up to the watchdog time.

    * manager: The :class:`~harness_designer.resource_downloader.manager.DownloadManager`
               that gets the progress and the errors.
    """

    def __init__(self, credentials: dict[str, Any],
                 manager: "_manager.DownloadManager"):

        """
        Store how to open the database and who to report to.

        :param credentials: How to open the database, as
                            ``db_broker.connect_to_database`` wants it.
        :type credentials: dict[str, Any]

        :param manager: Gets the progress and the errors.
        :type manager: :class:`~harness_designer.resource_downloader.manager.DownloadManager`
        """

        self._credentials = credentials
        self.manager = manager

    def connect(self) -> "_db_broker.BaseConnector":
        """
        Open a database connection for a conversion.

        :returns: The connector.
        :rtype: :class:`~harness_designer.resource_downloader.db_broker.BaseConnector`

        :raises RuntimeError: If the database type is unknown.
        """

        from . import db_broker

        connector = db_broker.connect_to_database(self._credentials)

        if connector is None:
            raise RuntimeError('MODEL DOWNLOADER: unknown database type')

        return connector

    def open(self) -> None:
        """
        Set up nothing for a pool thread.

        A conversion opens the connection it uses itself.
        """

        # a conversion opens the connection it uses itself
        return None

    def close(self, state: None) -> None:
        """
        Release nothing when a pool thread ends.

        :param state: What :meth:`open` returned, always ``None``.
        :type state: None
        """

        pass

    def _convert(self, job: _pool.Job, use_loose_tessellation: bool,
                 timeout: float) -> bool:

        """
        Convert on a new thread and wait for it.

        When it does not finish in time it is marked cancelled and left to end
        on its own. An unexpected exception in it is reported with :meth:`fail`.

        :param job: The download to convert.
        :type job: :class:`~harness_designer.resource_downloader.pool.Job`

        :param use_loose_tessellation: Whether to use the coarse tessellation.
        :type use_loose_tessellation: bool

        :param timeout: Longest time to wait, seconds.
        :type timeout: float

        :returns: ``False`` when it did not finish in *timeout* seconds.
        :rtype: bool
        """

        cancelled = threading.Event()

        conversion = _Conversion(
            self, job, use_loose_tessellation, cancelled)

        conversion.start()
        conversion.join(timeout)

        if conversion.is_alive():
            cancelled.set()

            return False

        if conversion.exception is not None:
            trace = ''.join(traceback.format_exception(conversion.exception))

            self.fail(job, -10000, 'Unknown Error', trace)

        return True

    def run(self, state: None, job: _pool.Job) -> None:
        """
        Convert one model under the watchdog.

        A timeout on the default tessellation is retried once with the coarse
        one; a second timeout is reported as the error.

        :param state: Unused, always ``None``.
        :type state: None

        :param job: The download to convert.
        :type job: :class:`~harness_designer.resource_downloader.pool.Job`
        """

        timeout = float(_config.Config.resources.model_watchdog_timeout)

        if self._convert(job, job.data['use_loose_tessellation'], timeout):
            return

        if not job.data['use_loose_tessellation']:
            # The default (tight) tessellation hung the watchdog: try once
            # more with the coarser settings, without bothering the user.
            # Only a second timeout is a failure.
            _logger.info(
                f'MODEL PROCESS: watchdog timeout on default tessellation '
                f'for part "{job.data["part_number"]}" -- retrying with '
                f'coarser tessellation settings.')

            job.data['use_loose_tessellation'] = True

            if self._convert(job, True, timeout):
                return

        message = job.data

        message['err_no'] = -10100
        message['err_msg'] = 'watchdog timeout'
        message['allow_retry'] = False

        self.manager.model_error(job, message, MODEL_WATCHDOG_TITLE)

    def fail(self, job: _pool.Job, err_no: int, err_msg: str, trace: str) -> None:
        """
        Report a conversion that ended in an error nothing else handled.

        :param job: The download.
        :type job: :class:`~harness_designer.resource_downloader.pool.Job`

        :param err_no: Error number; a retry is allowed only for ``-20000``.
        :type err_no: int

        :param err_msg: Error message.
        :type err_msg: str

        :param trace: Formatted traceback.
        :type trace: str
        """

        message = job.data

        message['err_no'] = err_no
        message['err_msg'] = err_msg
        message['tb'] = trace
        message['allow_retry'] = err_no == -20000

        self.manager.model_error(job, message, MODEL_ERROR_TITLE)
