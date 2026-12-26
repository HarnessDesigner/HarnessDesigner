# © 2025-2026 Kevin G. Schlosser

"""
Catalog table of part images.

One row of the ``images`` table per image file or URL. The class
:class:`ImagesTable` creates and looks up rows and :class:`Image` wraps a
single row, including the background download of its file.
"""

from collections.abc import Callable
from typing import Iterable as _Iterable, TYPE_CHECKING, Union as _Union

import os
from PySide6 import QtGui
import weakref

from ... import resource_downloader as _resource_downloader
from ..create_database import images as _images
from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import file_types as _file_types
    from ... import splash_screen as _splash_screen


class ImagesTable(TableBase):
    """
    Table of the ``images`` rows of the parts catalog.
    """

    __table_name__ = 'images'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``images`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        return _images.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, _: "_splash_screen.Splash") -> None:
        """
        Create the ``images`` table from its schema definition.

        :param _: Start-up splash screen; not used.
        :type _: :class:`~harness_designer.splash_screen.Splash`
        """

        _images.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``images`` table is missing.
        """

        _images.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Image"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`Image` per row.
        :rtype: Iterable[:class:`Image`]
        """

        for db_id in TableBase.__iter__(self):
            yield Image(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Image":
        """
        Return the :class:`Image` with the given row id.

        An id whose row wrapper is already alive is answered without querying
        the database.

        :param item: Row id.
        :type item: int | bytes | str

        :returns: The row wrapper (one shared instance per row).
        :rtype: :class:`Image`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is not a row id (``int`` or ``bytes``).
        """

        if isinstance(item, (int, bytes)):
            if item in Image or item in self:
                return Image(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, path: str) -> "Image":  # NOQA
        """
        Return the image row for a path, adding it if new.

        An existing row with the same ``path`` is reused. Otherwise the row is
        added by
        :func:`~harness_designer.database.create_database.images.get_image_id`: a
        URL (starting with ``http``) is only recorded, a local file is also
        collected into the image folder.

        :param path: File path or URL of the image.
        :type path: str

        :returns: The image row, or ``None`` when *path* is empty or the file
                  could not be collected.
        :rtype: :class:`Image` | None
        """

        self._con.execute(f'SELECT id FROM images WHERE path="{path}";')
        rows = self._con.fetchall()
        if rows:
            db_id = rows[0][0]
        else:
            db_id = _images.get_image_id(self._con, path)
            if db_id is None:
                return None

        return Image(self, db_id)


class Image(EntryBase):
    """
    One row of the ``images`` table.

    Pending download callbacks are kept on the class, keyed by row id, so
    they are shared by everything that asks for the same image.
    """

    _table: ImagesTable = None
    _download_callbacks = {}

    @_check_types.do
    def download_complete(self) -> None:
        """
        Run the done callbacks of a finished download.

        Does nothing when nobody is waiting on this image. The download ran on a
        separate database connection, so the row cache and the cached columns
        are reloaded first. When the file is there it is loaded into a
        :class:`~PySide6.QtGui.QPixmap`, each done callback that is still alive
        is called with ``(image, pixmap)``, and the callbacks of this image are
        dropped.
        """

        if self.db_id not in self._download_callbacks:
            return

        # The download ran on a pool thread with a DB connection of its own,
        # so uuid/path/file_type_id may already be cached stale (None) on
        # this instance from a pre-download read (e.g. `load()`'s
        # `self.data_path` check), and in the table's row cache too, which
        # is what `select()` answers from. Force a fresh DB read at both
        # levels.
        self._table.reload_row(self.db_id)
        self._stored_uuid = DefaultStoredValue
        self._stored_path = DefaultStoredValue
        self._stored_file_type_id = DefaultStoredValue
        self._stored_file_type = DefaultStoredValue

        file_ = self.data_path
        if file_ is not None:
            pixmap_ = QtGui.QPixmap(file_)

            for ref_, _ in self._download_callbacks[self.db_id]:
                cb_ = ref_()
                if cb_ is None:
                    continue

                cb_(self, pixmap_)

            del self._download_callbacks[self.db_id]

    @_check_types.do
    def set_progress(self, step: int) -> None:
        """
        Report a download step to the progress callbacks.

        Does nothing when nobody is waiting on this image.

        :param step: Progress value handed to each live callback as
                     ``(image, step)``.
        :type step: int
        """

        if self.db_id not in self._download_callbacks:
            return

        for _, ref_ in self._download_callbacks[self.db_id]:
            cb_ = ref_()
            if cb_ is None:
                continue

            cb_(self, step)

    @_check_types.do
    def load(self, mfg: str, part_number: str, done_callback: Callable[..., None], progress_callback: Callable[..., None]) -> None:
        """
        Load the image, downloading it first if needed.

        The download is done in the background so that in multi seat
        environments an image is not downloaded twice, and so that failed
        downloads can be audited and fixed by a system administrator.

        When the file is already on disk the callbacks are registered and run
        right away. Otherwise the ``resource_state`` row of this image is looked
        up or created: if a retry is allowed the callbacks are registered and a
        download is queued with the download manager, if not *progress_callback*
        is called with ``-1``.

        Both callbacks are held through :class:`weakref.WeakMethod`, so they must
        be bound methods.

        :param mfg: Manufacturer of the part.
        :type mfg: str

        :param part_number: Part number of the part that uses this image.
        :type part_number: str

        :param done_callback: Called with the :class:`Image` and a
                              :class:`~PySide6.QtGui.QPixmap` once the file is
                              there.
        :type done_callback: Callable[..., None]

        :param progress_callback: Called with the :class:`Image` and an ``int``
                                  progress step.
        :type progress_callback: Callable[..., None]
        """

        file = self.data_path

        if file is None:
            if (_resource_downloader.RESOURCE_TYPE_IMAGE, self.db_id) in self._table.db.resource_state_table:
                resource_state = self._table.db.resource_state_table[(_resource_downloader.RESOURCE_TYPE_IMAGE, self.db_id)]
            else:
                resource_state = self._table.db.resource_state_table.insert(_resource_downloader.RESOURCE_TYPE_IMAGE, self.db_id)

            if resource_state.allow_retry:
                if resource_state.progress == -1:
                    resource_state.progress = 0

                if self.db_id not in self._download_callbacks:
                    self._download_callbacks[self.db_id] = []

                self._download_callbacks[self.db_id].append((
                    weakref.WeakMethod(done_callback),
                    weakref.WeakMethod(progress_callback)))

                image_path = self._table.db.settings_table['image_path']

                self._table.db.mainframe.download_manager.get_image(
                    10, self, resource_state, mfg, part_number, image_path)
            else:
                progress_callback(self, -1)
        else:
            if self.db_id not in self._download_callbacks:
                self._download_callbacks[self.db_id] = []

            self._download_callbacks[self.db_id].append((
                weakref.WeakMethod(done_callback),
                weakref.WeakMethod(progress_callback)))
            self.set_progress(5)
            self.download_complete()

    @property
    @_check_types.do
    def data_path(self) -> str | None:
        """
        Return the path of the image file on disk.

        :returns: ``<image_path>/<uuid[:2]>/<uuid>.png``, or ``None`` when the row
                  has no ``uuid`` or the file does not exist.
        :rtype: str | None
        """

        file_id = self.uuid

        if file_id is None:
            return None

        image_path = self._table.db.settings_table['image_path']

        hex_path = file_id[:2]
        path = os.path.join(image_path, hex_path, f'{file_id}.png')

        if not os.path.exists(path):
            return None

        return path

    _stored_path: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def path(self) -> str:
        """
        Return the source path or URL of the image.

        Cached after the first read.

        :returns: The ``path`` column.
        :rtype: str
        """

        if self._stored_path is DefaultStoredValue:
            self._stored_path = self._table.select('path', id=self._db_id)[0][0]

        return self._stored_path

    _stored_uuid: DefaultStoredValueType | str | None = DefaultStoredValue

    @property
    @_check_types.do
    def uuid(self) -> str | None:
        """
        Return the uuid the image file is stored under.

        Cached after the first read.

        :returns: The ``uuid`` column, ``None`` until the file has been collected.
        :rtype: str | None
        """

        if self._stored_uuid is DefaultStoredValue:
            self._stored_uuid = self._table.select('uuid', id=self._db_id)[0][0]

        return self._stored_uuid

    _stored_file_type: _Union[DefaultStoredValueType, "_file_types.FileType", None] = DefaultStoredValue

    @property
    @_check_types.do
    def file_type(self) -> "_file_types.FileType":
        """
        Return the file type of the image.

        Cached after the first read.

        :returns: The file type row, or ``None`` when no file type is set.
        :rtype: :class:`~harness_designer.database.global_db.file_types.FileType`
                | None
        """

        if self._stored_file_type is DefaultStoredValue:
            db_id = self.file_type_id
            if db_id is None:
                self._stored_file_type = None
            else:
                self._stored_file_type = self._table.db.file_types_table[db_id]

        return self._stored_file_type

    _stored_file_type_id: bytes | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def file_type_id(self) -> bytes | None:
        """
        Return the file type id of the image.

        Cached after the first read.

        :returns: The ``file_type_id`` column.
        :rtype: bytes | None
        """

        if self._stored_file_type_id is DefaultStoredValue:
            self._stored_file_type_id = self._table.select('file_type_id', id=self._db_id)[0][0]

        return self._stored_file_type_id

    @file_type_id.setter
    @_check_types.do
    def file_type_id(self, value: bytes) -> None:
        """
        Set the file type id of the image.

        Writes the column, drops the cached file type and runs the callbacks
        bound to ``'file_type_id'``.

        :param value: Row id in the ``file_types`` table.
        :type value: bytes
        """

        self._stored_file_type_id = value
        self._stored_file_type = DefaultStoredValue

        self._table.update(self._db_id, file_type_id=value)
        self._populate('file_type_id')
