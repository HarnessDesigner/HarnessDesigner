# © 2025-2026 Kevin G. Schlosser

"""
Pools of worker threads that download images, datasheets, CAD files and 3D
models in the background, and the progress and error reports they send to
the main thread.
"""


from typing import TYPE_CHECKING, Any, Union as _Union

import os
import sys
import json
import threading

from . import pool as _pool
from . import constants as _constants


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.global_db import image as _image
    from ..database.global_db import resource_state as _resource_state
    from ..database.global_db import datasheet as _datasheet
    from ..database.global_db import cad as _cad
    from ..database.global_db import model3d as _model3d


# Jobs queued to one thread before the next job goes to another thread. A
# model is converted as well as downloaded, so it takes far longer than an
# image. The image number is only where a new thread starts: when no more
# threads can start, the thread with the fewest jobs gets the next one.
MODEL_QUEUE_LIMIT = 3
IMAGE_QUEUE_LIMIT = 10

# The last step of a model conversion, which is also its progress bar's range.
_MODEL_LAST_STEP = 11


class DownloadManager:
    """
    Run the image and model download pools for the main UI thread.

    * mainframe: Main application frame.
    """

    def __init__(self, mainframe: "_ui.MainFrame"):
        """
        Set up the manager; no threads are started yet.

        On a machine with fewer than 4 cpu cores an error dialog is shown, the
        main frame is closed and the application exits.

        :param mainframe: Main application frame that receives the progress and
                          the error dialogs.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        self.mainframe = mainframe
        self._progress_lock = threading.Lock()

        # model id -> (part number, step), one entry for each conversion
        # that is running
        self._model_progress: dict[int, tuple[str, int]] = {}
        self._images: _pool.WorkerPool | None = None
        self._models: _pool.WorkerPool | None = None

        self._core_count = os.cpu_count()

        if self._core_count < 4:
            from ..ui.dialogs import error as _error

            dlg = _error.ErrorDialog(
                self.mainframe,
                'Application needs a minimim of 4 cpu cores to run.',
                'Core Count Error')

            dlg.exec()

            self.mainframe.close()
            sys.exit(1)

        from .. import app

        self._app = app

    def start(self, credentials: dict[str, Any]) -> None:
        """
        Start the first thread of each pool.

        :param credentials: How the threads open their own connections to the
                            database, as ``db_broker.connect_to_database`` wants
                            it.
        :type credentials: dict[str, Any]
        """

        from . import image_handler
        from . import model_handler

        self._images = _pool.WorkerPool(
            'image_download', image_handler.ImageHandler(credentials),
            IMAGE_QUEUE_LIMIT)

        self._models = _pool.WorkerPool(
            'model_download', model_handler.ModelHandler(credentials, self),
            MODEL_QUEUE_LIMIT)

        self._images.start()
        self._models.start()

    def _get_resource(
        self,
        priority: int,
        obj_type: int,
        db_obj: _Union["_image.Image", "_datasheet.Datasheet", "_cad.CAD"],
        resource_db: "_resource_state.ResourceState",
        mfg: str,
        part_number: str,
        path: str
    ) -> None:
        """
        Queue a file download on the image pool.

        :param priority: Lower numbers are done first.
        :type priority: int

        :param obj_type: One of the ``resources.RESOURCE_TYPE_*`` values.
        :type obj_type: int

        :param db_obj: Row of the file.
        :type db_obj: :class:`~harness_designer.database.global_db.image.Image` | :class:`~harness_designer.database.global_db.datasheet.Datasheet` | :class:`~harness_designer.database.global_db.cad.CAD`

        :param resource_db: Resource state row of the download.
        :type resource_db: :class:`~harness_designer.database.global_db.resource_state.ResourceState`

        :param mfg: Manufacturer name.
        :type mfg: str

        :param part_number: Part number.
        :type part_number: str

        :param path: Source path or address of the file.
        :type path: str
        """

        data = {
            'id': db_obj.db_id,
            'type': obj_type,
            'mfg': mfg,
            'part_number': part_number,
            'path': path,
            'priority': priority,
            'step': 0
        }

        self._images.add(_pool.Job(db_obj, resource_db, priority, data))

    def get_image(self, priority: int, image_db: "_image.Image",
                  resource_db: "_resource_state.ResourceState", mfg: str,
                  part_number: str, path: str) -> None:

        """
        Queue an image for background collection.

        :param priority: Lower numbers are done first.
        :type priority: int

        :param image_db: The image row.
        :type image_db: :class:`~harness_designer.database.global_db.image.Image`

        :param resource_db: The resource state row of the download.
        :type resource_db: :class:`~harness_designer.database.global_db.resource_state.ResourceState`

        :param mfg: Manufacturer name.
        :type mfg: str

        :param part_number: Part number.
        :type part_number: str

        :param path: Source path or address of the file.
        :type path: str
        """

        self._get_resource(priority, _constants.RESOURCE_TYPE_IMAGE,
                           image_db, resource_db, mfg, part_number, path)

    def get_datasheet(self, priority: int, datasheet_db: "_datasheet.Datasheet",
                      resource_db: "_resource_state.ResourceState", mfg: str,
                      part_number: str, path: str) -> None:

        """
        Queue a data sheet for background collection.

        :param priority: Lower numbers are done first.
        :type priority: int

        :param datasheet_db: The data sheet row.
        :type datasheet_db: :class:`~harness_designer.database.global_db.datasheet.Datasheet`

        :param resource_db: The resource state row of the download.
        :type resource_db: :class:`~harness_designer.database.global_db.resource_state.ResourceState`

        :param mfg: Manufacturer name.
        :type mfg: str

        :param part_number: Part number.
        :type part_number: str

        :param path: Source path or address of the file.
        :type path: str
        """

        self._get_resource(priority, _constants.RESOURCE_TYPE_DATASHEET,
                           datasheet_db, resource_db, mfg, part_number, path)

    def get_cad(self, priority: int, cad_db: "_cad.CAD",
                resource_db: "_resource_state.ResourceState", mfg: str,
                part_number: str, path: str) -> None:

        """
        Queue a CAD file for background collection.

        :param priority: Lower numbers are done first.
        :type priority: int

        :param cad_db: The CAD row.
        :type cad_db: :class:`~harness_designer.database.global_db.cad.CAD`

        :param resource_db: The resource state row of the download.
        :type resource_db: :class:`~harness_designer.database.global_db.resource_state.ResourceState`

        :param mfg: Manufacturer name.
        :type mfg: str

        :param part_number: Part number.
        :type part_number: str

        :param path: Source path or address of the file.
        :type path: str
        """

        self._get_resource(priority, _constants.RESOURCE_TYPE_CAD,
                           cad_db, resource_db, mfg, part_number, path)

    def get_model(self, model_db: "_model3d.Model3D",
                  resource_db: "_resource_state.ResourceState",
                  mfg: str, part_number: str, path: str) -> None:

        """
        Queue a model for download and conversion.

        Models are converted in the order they were asked for.

        :param model_db: The model row.
        :type model_db: :class:`~harness_designer.database.global_db.model3d.Model3D`

        :param resource_db: The resource state row of the download.
        :type resource_db: :class:`~harness_designer.database.global_db.resource_state.ResourceState`

        :param mfg: Manufacturer name.
        :type mfg: str

        :param part_number: Part number.
        :type part_number: str

        :param path: Folder the converted model is saved in.
        :type path: str
        """

        data = {
            'id': model_db.db_id,
            'mfg': mfg,
            'part_number': part_number,
            'path': path,
            'use_loose_tessellation': False,
            'step': 0
        }

        # models are done in the order they were asked for
        self._models.add(_pool.Job(model_db, resource_db, 0, data))

    def model_step(self, job: _pool.Job, step: int) -> None:
        """
        Report that a conversion reached a step; called on a pool thread.

        With several conversions running, the bar shows whichever reported last,
        and goes away with the last one.

        :param job: The conversion.
        :type job: :class:`~harness_designer.resource_downloader.pool.Job`

        :param step: The step it reached.
        :type step: int
        """

        job_id = job.data['id']
        bar_part = str(job.data['part_number'])
        bar_step = step

        # the calls are made while the lock is held so that they reach the
        # main thread in the order the steps happened
        with self._progress_lock:
            start = not self._model_progress

            if step == _MODEL_LAST_STEP:
                self._model_progress.pop(job_id, None)

                # the bar belongs to the conversions that are still running
                for bar_part, bar_step in self._model_progress.values():
                    break
            else:
                self._model_progress[job_id] = (bar_part, step)

            self._app.CallAfter(
                self._show_model_step, start, bar_step, bar_part,
                step, job.key, job.resource)

    def _show_model_step(
        self,
        start: bool,
        bar_step: int,
        bar_part: str,
        step: int,
        model_db: "_model3d.Model3D",
        resource_db: "_resource_state.ResourceState"
    ) -> None:

        """
        Show a conversion step; runs on the main thread.

        On the last step the resource state row is deleted and the model row is
        told the download is complete.

        :param start: Whether the progress bar has to be started first.
        :type start: bool

        :param bar_step: Step the progress bar shows.
        :type bar_step: int

        :param bar_part: Part number the progress bar shows.
        :type bar_part: str

        :param step: Step the reporting conversion reached.
        :type step: int

        :param model_db: Row of the reporting conversion's model.
        :type model_db: :class:`~harness_designer.database.global_db.model3d.Model3D`

        :param resource_db: Resource state row of that download.
        :type resource_db: :class:`~harness_designer.database.global_db.resource_state.ResourceState`
        """

        if start:
            self.mainframe.start_progress('', _MODEL_LAST_STEP)

        self.mainframe.set_progress(bar_step, bar_part)
        resource_db.update_progress(step)

        if step == _MODEL_LAST_STEP:
            resource_db.delete()
            model_db.download_complete()

    def model_error(self, job: _pool.Job, message: dict[str, Any],
                    title: str) -> None:

        """
        Report that a conversion failed; called on a pool thread.

        :param job: The conversion.
        :type job: :class:`~harness_designer.resource_downloader.pool.Job`

        :param message: What is known about the error.
        :type message: dict[str, Any]

        :param title: Title of the dialog that shows it.
        :type title: str
        """

        with self._progress_lock:
            self._model_progress.pop(job.data['id'], None)
            last = not self._model_progress

            self._app.CallAfter(
                self._show_model_error, job.resource, message.copy(),
                title, last)

    def _show_model_error(
        self,
        resource_db: "_resource_state.ResourceState",
        message: dict[str, Any],
        title: str,
        last: bool
    ) -> None:

        """
        Record a failed conversion and show it; runs on the main thread.

        :param resource_db: Resource state row of the download.
        :type resource_db: :class:`~harness_designer.database.global_db.resource_state.ResourceState`

        :param message: What is known about the error.
        :type message: dict[str, Any]

        :param title: Title of the error dialog.
        :type title: str

        :param last: Whether no conversion is left running, so the progress bar
                     is ended.
        :type last: bool
        """

        from ..ui.dialogs import error as _error

        if last:
            self.mainframe.end_progress_bar()

        resource_db.set_error(**message)

        dlg = _error.ErrorDialog(
            self.mainframe, json.dumps(message, indent=4, default=str), title)

        dlg.exec()

    @property
    def is_stopped(self) -> bool:
        """
        Whether every worker thread has ended.

        :returns: ``True`` when they all have, or none were started.
        :rtype: bool
        """

        for pool in (self._images, self._models):
            if pool is not None and not pool.is_stopped:
                return False

        return True

    def stop(self) -> None:
        """
        Drop what is queued and tell the worker threads to end.

        A model that is being converted is finished first.
        """

        for pool in (self._images, self._models):
            if pool is not None:
                pool.stop()
