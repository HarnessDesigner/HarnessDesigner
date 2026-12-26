# © 2025-2026 Kevin G. Schlosser

"""Global-DB table class for ``resource_state``.

This module exposes :class:`ResourceStateTable` which creates/migrates the
``resource_state`` table and its composite unique index.

The coordination helper functions (``ensure_row``, ``try_claim``,
``update_progress``, ``release_claim``, ``persist_error``) are defined in
:mod:`harness_designer.database.create_database.resource_state` and can be
imported from there directly by any module that needs them (including child
process workers that use the simplified ``db_broker`` connector).
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

import json
import socket
import datetime

from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from ... import resource_downloader as _resource_downloader
from ..create_database import resource_state as _resource_state
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


@_check_types.do
def _hostname() -> str:
    """
    Return the short local host name of this seat.

    :returns: The host name, ``'unknown'`` when it cannot be read.
    :rtype: str
    """

    try:
        return socket.gethostname()
    except Exception:  # NOQA
        return 'unknown'


@_check_types.do
def _now_iso() -> str:
    """
    Return the current UTC time as an ISO-8601 string.

    :returns: Time stamp such as ``2026-01-31T13:45:00``.
    :rtype: str
    """

    return datetime.datetime.now(
        datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')


_TYPE_TO_FIELD = {
    _resource_downloader.RESOURCE_TYPE_CAD: 'cad_id',
    _resource_downloader.RESOURCE_TYPE_DATASHEET: 'datasheet_id',
    _resource_downloader.RESOURCE_TYPE_IMAGE: 'image_id',
    _resource_downloader.RESOURCE_TYPE_MODEL: 'model3d_id'
}


class ResourceStateTable(TableBase):
    """Manage the shared ``resource_state`` coordination table.

    One row per ``(resource_type, resource_id)`` pair tracks progress,
    claiming host, and the last error blob for multi-seat deduplication.
    """

    __table_name__ = 'resource_state'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``resource_state`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        return _resource_state.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, _: "_splash_screen.Splash") -> None:
        """
        Create the ``resource_state`` table from its schema definition.

        :param _: Start-up splash screen; not used.
        :type _: :class:`~harness_designer.splash_screen.Splash`
        """

        _resource_state.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``resource_state`` table is missing.
        """

        _resource_state.table.update_fields(self)

    @_check_types.do
    def __contains__(self, item: tuple[int, bytes]) -> bool:
        """
        Report whether a resource has a state row.

        :param item: ``(resource_type, resource_id)``: one of the
                     ``RESOURCE_TYPE_*`` constants of
                     :mod:`harness_designer.resource_downloader` and the row id of that
                     resource.
        :type item: tuple[int, bytes]

        :returns: ``True`` when a row exists.
        :rtype: bool

        :raises KeyError: The resource type is unknown.
        """

        resource_type, resource_id = item
        field_name = _TYPE_TO_FIELD[resource_type]

        self.execute(f'SELECT id FROM {self.__table_name__} WHERE {field_name}=?;', (resource_id,))
        rows = self.fetchall()
        if rows:
            return True

        return False

    @_check_types.do
    def __getitem__(self, item: tuple[int, bytes]) -> "ResourceState":
        """
        Return the state row of a resource.

        :param item: ``(resource_type, resource_id)``: one of the
                     ``RESOURCE_TYPE_*`` constants of
                     :mod:`harness_designer.resource_downloader` and the row id of that
                     resource.
        :type item: tuple[int, bytes]

        :returns: The state row.
        :rtype: :class:`ResourceState`

        :raises KeyError: The resource has no row, or the resource type is
                          unknown.
        """

        resource_type, resource_id = item
        field_name = _TYPE_TO_FIELD[resource_type]

        self.execute(f'SELECT id FROM {self.__table_name__} WHERE {field_name}=?;', (resource_id,))
        rows = self.fetchall()

        if rows:
            db_id = rows[0][0]

            return ResourceState(self, db_id)

        raise KeyError('invalid resource id')

    @_check_types.do
    def insert(self, resource_type: int, resource_id: bytes) -> "ResourceState":
        """
        Add the state row of a resource.

        :param resource_type: One of the ``RESOURCE_TYPE_*`` constants; selects
                              which id column is filled.
        :type resource_type: int

        :param resource_id: Row id of the image, datasheet, CAD file or model.
        :type resource_id: bytes

        :returns: The new row.
        :rtype: :class:`ResourceState`
        """

        field_name = _TYPE_TO_FIELD[resource_type]

        kwargs = {field_name: resource_id}

        db_id = TableBase.insert(self, **kwargs)

        return ResourceState(self, db_id)


class ResourceState(EntryBase):
    """
    Download and conversion state of one resource.

    Wraps a ``resource_state`` row. Exactly one of the four id columns says
    which resource it is for; the other columns record progress, the host
    that claimed the job and the last error, so that several seats sharing a
    database do not repeat each other's work.
    """

    _table: ResourceStateTable = None

    _stored_image_id: DefaultStoredValueType | bytes | None = DefaultStoredValue

    @property
    @_check_types.do
    def image_id(self) -> bytes | None:
        """
        Return the row id of the image.

        Cached after the first read.

        :returns: The ``image_id`` column, ``None`` when this row is for another
                  kind of resource.
        :rtype: bytes | None
        """

        if self._stored_image_id is DefaultStoredValue:
            self._stored_image_id = self._table.select('image_id', id=self._db_id)[0][0]

        return self._stored_image_id

    _stored_datasheet_id: DefaultStoredValueType | bytes | None = DefaultStoredValue

    @property
    @_check_types.do
    def datasheet_id(self) -> bytes | None:
        """
        Return the row id of the datasheet.

        Cached after the first read.

        :returns: The ``datasheet_id`` column, ``None`` when this row is for
                  another kind of resource.
        :rtype: bytes | None
        """

        if self._stored_datasheet_id is DefaultStoredValue:
            self._stored_datasheet_id = self._table.select('datasheet_id', id=self._db_id)[0][0]

        return self._stored_datasheet_id

    _stored_cad_id: DefaultStoredValueType | bytes | None = DefaultStoredValue

    @property
    @_check_types.do
    def cad_id(self) -> bytes | None:
        """
        Return the row id of the CAD file.

        Cached after the first read.

        :returns: The ``cad_id`` column, ``None`` when this row is for another
                  kind of resource.
        :rtype: bytes | None
        """

        if self._stored_cad_id is DefaultStoredValue:
            self._stored_cad_id = self._table.select('cad_id', id=self._db_id)[0][0]

        return self._stored_cad_id

    _stored_model3d_id: DefaultStoredValueType | bytes | None = DefaultStoredValue

    @property
    @_check_types.do
    def model3d_id(self) -> bytes | None:
        """
        Return the row id of the 3D model.

        Cached after the first read.

        :returns: The ``model3d_id`` column, ``None`` when this row is for another
                  kind of resource.
        :rtype: bytes | None
        """

        if self._stored_model3d_id is DefaultStoredValue:
            self._stored_model3d_id = self._table.select('model3d_id', id=self._db_id)[0][0]

        return self._stored_model3d_id

    _stored_progress: DefaultStoredValueType | int = DefaultStoredValue

    @property
    @_check_types.do
    def progress(self) -> int:
        """
        Return the progress step of the job.

        Cached after the first read.

        :returns: The ``progress`` column.
        :rtype: int
        """

        if self._stored_progress is DefaultStoredValue:
            self._stored_progress = self._table.select('progress', id=self._db_id)[0][0]

        return self._stored_progress

    @progress.setter
    @_check_types.do
    def progress(self, value: int) -> None:
        """
        Set the progress step of the job.

        Writing ``0`` while no host has claimed the row also records this host
        and the current time as the claim.

        :param value: New value for the column.
        :type value: int
        """

        if value == 0 and self.claimed_by_host is None:
            self.claimed_by_host = _hostname()
            self.claimed_at = _now_iso()

        self._stored_progress = value
        self._table.update(self._db_id, progress=value)

    _stored_claimed_by_host: DefaultStoredValueType | str | None = DefaultStoredValue

    @property
    @_check_types.do
    def claimed_by_host(self) -> str | None:
        """
        Return the host that claimed the job.

        Cached after the first read.

        :returns: The ``claimed_by_host`` column, ``None`` when unclaimed.
        :rtype: str | None
        """

        if self._stored_claimed_by_host is DefaultStoredValue:
            self._stored_claimed_by_host = self._table.select('claimed_by_host', id=self._db_id)[0][0]

        return self._stored_claimed_by_host

    @claimed_by_host.setter
    @_check_types.do
    def claimed_by_host(self, value: str) -> None:
        """
        Set the host that claimed the job.

        Updates the cached value and writes the column.

        :param value: New value for the column.
        :type value: str
        """

        self._stored_claimed_by_host = value
        self._table.update(self._db_id, claimed_by_host=value)

    _stored_claimed_at: DefaultStoredValueType | str | None = DefaultStoredValue

    @property
    @_check_types.do
    def claimed_at(self) -> str | None:
        """
        Return the time the job was claimed.

        Cached after the first read.

        :returns: ISO-8601 UTC time stamp, ``None`` when unclaimed.
        :rtype: str | None
        """

        if self._stored_claimed_at is DefaultStoredValue:
            self._stored_claimed_at = self._table.select('claimed_at', id=self._db_id)[0][0]

        return self._stored_claimed_at

    @claimed_at.setter
    @_check_types.do
    def claimed_at(self, value: str) -> None:
        """
        Set the time the job was claimed.

        Updates the cached value and writes the column.

        :param value: New value for the column.
        :type value: str
        """

        self._stored_claimed_at = value
        self._table.update(self._db_id, claimed_at=value)

    _stored_updated_at: DefaultStoredValueType | str | None = DefaultStoredValue

    @property
    @_check_types.do
    def updated_at(self) -> str | None:
        """
        Return the time of the last progress update.

        Cached after the first read.

        :returns: ISO-8601 UTC time stamp or ``None``.
        :rtype: str | None
        """

        if self._stored_updated_at is DefaultStoredValue:
            self._stored_updated_at = self._table.select('updated_at', id=self._db_id)[0][0]

        return self._stored_updated_at

    @updated_at.setter
    @_check_types.do
    def updated_at(self, value: str) -> None:
        """
        Set the time of the last progress update.

        Updates the cached value and writes the column.

        :param value: New value for the column.
        :type value: str
        """

        self._stored_updated_at = value
        self._table.update(self._db_id, updated_at=value)

    @_check_types.do
    def update_progress(self, step: int) -> None:
        """
        Record a progress step and when it happened.

        :param step: New value of :attr:`progress`.
        :type step: int
        """

        self.progress = step
        self.updated_at = _now_iso()

    _stored_retry_count: DefaultStoredValueType | int = DefaultStoredValue

    @property
    @_check_types.do
    def retry_count(self) -> int:
        """
        Return the number of repeated failures.

        Cached after the first read.

        :returns: The ``retry_count`` column.
        :rtype: int
        """

        if self._stored_retry_count is DefaultStoredValue:
            self._stored_retry_count = self._table.select('retry_count', id=self._db_id)[0][0]

        return self._stored_retry_count

    @retry_count.setter
    @_check_types.do
    def retry_count(self, value: int) -> None:
        """
        Set the number of repeated failures.

        Updates the cached value and writes the column.

        :param value: New value for the column.
        :type value: int
        """

        self._stored_retry_count = value
        self._table.update(self._db_id, retry_count=value)

    _stored_error_step: DefaultStoredValueType | int | None = DefaultStoredValue

    @property
    @_check_types.do
    def error_step(self) -> int | None:
        """
        Return the progress step of the first error.

        Cached after the first read.

        :returns: The ``error_step`` column, ``None`` when no error was recorded.
        :rtype: int | None
        """

        if self._stored_error_step is DefaultStoredValue:
            self._stored_error_step = self._table.select('error_step', id=self._db_id)[0][0]

        return self._stored_error_step

    @error_step.setter
    @_check_types.do
    def error_step(self, value: int | None) -> None:
        """
        Set the progress step of the first error.

        Updates the cached value and writes the column.

        :param value: New value for the column.
        :type value: int | None
        """

        self._stored_error_step = value
        self._table.update(self._db_id, error_step=value)

    _stored_error_blob: DefaultStoredValueType | str | None = DefaultStoredValue

    @property
    @_check_types.do
    def error_blob(self) -> str | None:
        """
        Return the details of the last error.

        Cached after the first read.

        :returns: A JSON document, or ``None`` when no error was recorded.
        :rtype: str | None
        """

        if self._stored_error_blob is DefaultStoredValue:
            self._stored_error_blob = self._table.select('error_blob', id=self._db_id)[0][0]

        return self._stored_error_blob

    @_check_types.do
    def set_error(self, step: int, allow_retry: bool, **error_blob) -> None:
        """
        Record a failed download or conversion.

        Does nothing when the row is already gone: an error can be reported for
        a job whose successful completion deleted the same row, and there is
        nothing left to record it against.

        Stores this host, the current time and *allow_retry*, keeps the step of
        the first error in :attr:`error_step`, and saves the details as JSON.
        :attr:`retry_count` is incremented when an error blob was already stored.

        :param step: Progress step at which the failure happened.
        :type step: int

        :param allow_retry: Whether the job may be tried again.
        :type allow_retry: bool

        :param error_blob: Any further details of the failure; stored in the
                           JSON blob together with *step*.
        :type error_blob: dict[str, Any]
        """

        # This resource's own row can already be gone by the time this
        # runs -- an error can be reported for a job whose successful
        # completion already deleted this same row. Every property read
        # below assumes the row still exists (`select(...)[0][0]`, which
        # raises IndexError on zero rows) -- nothing useful to record an
        # error against once it's gone.
        if not self._table.select('id', id=self._db_id):
            return

        self.error_host = _hostname()
        self.error_at = _now_iso()
        self.allow_retry = allow_retry

        if self.error_step is None:
            self.error_step = step

        error_blob['step'] = step

        new_blob = json.dumps(error_blob, default=str)
        old_blob = self.error_blob

        if old_blob is None:
            self.error_blob = new_blob

        else:
            if new_blob != old_blob:
                self.error_blob = new_blob

            self.retry_count += 1

    @error_blob.setter
    @_check_types.do
    def error_blob(self, value: str | None) -> None:
        """
        Set the details of the last error.

        Updates the cached value and writes the column.

        :param value: JSON text, or ``None``.
        :type value: str | None
        """

        self._stored_error_blob = value
        self._table.update(self._db_id, error_blob=value)

    _stored_error_at: DefaultStoredValueType | str | None = DefaultStoredValue

    @property
    @_check_types.do
    def error_at(self) -> str | None:
        """
        Return the time of the last error.

        Cached after the first read.

        :returns: ISO-8601 UTC time stamp or ``None``.
        :rtype: str | None
        """

        if self._stored_error_at is DefaultStoredValue:
            self._stored_error_at = self._table.select('error_at', id=self._db_id)[0][0]

        return self._stored_error_at

    @error_at.setter
    @_check_types.do
    def error_at(self, value: str) -> None:
        """
        Set the time of the last error.

        Updates the cached value and writes the column.

        :param value: New value for the column.
        :type value: str
        """

        self._stored_error_at = value
        self._table.update(self._db_id, error_at=value)

    _stored_error_host: DefaultStoredValueType | str | None = DefaultStoredValue

    @property
    @_check_types.do
    def error_host(self) -> str | None:
        """
        Return the host the last error happened on.

        Cached after the first read.

        :returns: Host name or ``None``.
        :rtype: str | None
        """

        if self._stored_error_host is DefaultStoredValue:
            self._stored_error_host = self._table.select('error_host', id=self._db_id)[0][0]

        return self._stored_error_host

    @error_host.setter
    @_check_types.do
    def error_host(self, value: str) -> None:
        """
        Set the host the last error happened on.

        Updates the cached value and writes the column.

        :param value: New value for the column.
        :type value: str
        """

        self._stored_error_host = value
        self._table.update(self._db_id, error_host=value)

    _stored_allow_retry: DefaultStoredValueType | bool = DefaultStoredValue

    @property
    @_check_types.do
    def allow_retry(self) -> bool:
        """
        Return whether the job may be tried again.

        Cached after the first read.

        :returns: The ``allow_retry`` column.
        :rtype: bool
        """

        if self._stored_allow_retry is DefaultStoredValue:
            self._stored_allow_retry = bool(self._table.select('allow_retry', id=self._db_id)[0][0])

        return self._stored_allow_retry

    @allow_retry.setter
    @_check_types.do
    def allow_retry(self, value: bool) -> None:
        """
        Set whether the job may be tried again.

        Updates the cached value and writes the column.

        :param value: New value for the column.
        :type value: bool
        """

        self._stored_allow_retry = value
        self._table.update(self._db_id, allow_retry=int(value))
