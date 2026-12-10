# © 2025-2026 Kevin G. Schlosser

"""
The ``cads`` file table and its row class.
"""

from collections.abc import Callable
from typing import Iterable as _Iterable, TYPE_CHECKING, Union as _Union

import os
from PySide6 import QtGui
from PySide6 import QtPdf
from PySide6 import QtSvg
import ezdxf
import weakref

from ... import resources as _resources
from ..create_database import cads as _cads
from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import file_types as _file_types
    from ... import splash_screen as _splash_screen


class CADsTable(TableBase):
    """
    The table of CAD files that parts refer to.
    """

    __table_name__ = 'cads'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``cads`` table is missing any fields.

        :returns: ``True`` when fields have to be added.
        :rtype: bool
        """

        return _cads.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, _: "_splash_screen.Splash") -> None:
        """
        Create the ``cads`` table.

        :param _: Splash screen. Not used.
        :type _: :class:`~harness_designer.splash_screen.Splash`
        """

        _cads.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add any missing fields to the ``cads`` table.
        """

        _cads.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["CAD"]:
        """
        Iterate over every CAD file in the table.

        :returns: A generator that yields each CAD file.
        :rtype: Iterable[:class:`CAD`]
        """

        for db_id in TableBase.__iter__(self):
            yield CAD(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "CAD":
        """
        Return the CAD file with the given row id.

        :param item: The row id. A str cannot be looked up in this table.
        :type item: int | bytes | str

        :returns: The CAD file.
        :rtype: :class:`CAD`

        :raises IndexError: When there is no row with that id.

        :raises KeyError: When *item* is a str.
        """

        if isinstance(item, (int, bytes)):
            if item in CAD or item in self:
                return CAD(self, item)
            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, path: str) -> "CAD":  # NOQA
        """
        Return the CAD file entry for a path, creating the row if there is none.

        :param path: Path or address the CAD file comes from.
        :type path: str

        :returns: The entry, or ``None`` when no row could be made for the path.
        :rtype: :class:`CAD` | None
        """

        self._con.execute(f'SELECT id FROM cads WHERE path="{path}";')
        rows = self._con.fetchall()
        if rows:
            db_id = rows[0][0]
        else:
            db_id = _cads.get_cad_id(self._con, path)
            if db_id is None:
                return None

        return CAD(self, db_id)


class CAD(EntryBase):
    """
    One CAD file resource.

    The file itself is kept under the ``cad_path`` folder, named by the row's
    ``uuid`` and the extension of its file type.
    """

    _table: CADsTable = None
    _callbacks = {}

    @_check_types.do
    def load(self, mfg: str, part_number: str, callback: Callable[..., None]) -> QtGui.QPixmap:
        """
        Load the CAD file and hand it to a callback.

        When the file is already on disk it is opened and *callback* is called right
        away, along with any callbacks still waiting for it. Otherwise the download is
        queued with the process manager, if the resource state still allows a try, and
        the callback is held weakly until the file arrives. Downloading in the
        background is done for multi-seat environments, so that downloads are not
        duplicated, and so that failed downloads can be audited and a system
        administrator can fix what is wrong.

        The object passed to the callback depends on the file extension.

        * ``.pdf``: :class:`PySide6.QtPdf.QPdfDocument`
        * ``.dxf``: an ``ezdxf`` drawing
        * ``.svg``: :class:`PySide6.QtSvg.QSvgRenderer`
        * anything else: :class:`PySide6.QtGui.QPixmap`

        :param mfg: Manufacturer of the part.
        :type mfg: str

        :param part_number: Part number of the part that uses this CAD file.
        :type part_number: str

        :param callback: Bound method called as ``callback(entry, document)``, where *entry* is this :class:`CAD`.
        :type callback: :class:`~collections.abc.Callable`

        :returns: Nothing; the loaded document is only passed to *callback*, whatever the
                  return annotation says.
        :rtype: None
        """

        file = self.data_path

        if file is None:

            if (_resources.RESOURCE_TYPE_CAD, self.db_id) in self._table.db.resource_state_table:
                resource_state = self._table.db.resource_state_table[(_resources.RESOURCE_TYPE_CAD, self.db_id)]
            else:
                resource_state = self._table.db.resource_state_table.insert(_resources.RESOURCE_TYPE_CAD, self.db_id)

            if resource_state.allow_retry:
                if resource_state.progress == -1:
                    resource_state.progress = 0

                @_check_types.do
                def _do() -> None:
                    """
                    Open the downloaded file and call every waiting callback once.
                    """

                    # ensures the callbacks only get called a simgle time
                    if self.db_id not in self._callbacks:
                        return

                    file_ = self.data_path
                    if file_ is not None:
                        # we need to determine the type of
                        # file type that is being used
                        if file_.endswith('.pdf'):
                            data_ = QtPdf.QPdfDocument()
                            data_.load(file_)
                        elif file_.endswith('.dxf'):
                            data_ = ezdxf.readfile(file_)
                        elif file_.endswith('.svg'):
                            data_ = QtSvg.QSvgRenderer(file_)
                        else:
                            data_ = QtGui.QPixmap(file_)

                        for ref_ in self._callbacks[self.db_id]:
                            cb_ = ref_()
                            if cb_ is None:
                                continue

                            cb_(self, data_)

                        del self._callbacks[self.db_id]

                if self.db_id not in self._callbacks:
                    self._callbacks[self.db_id] = []

                self._callbacks[self.db_id].append(weakref.WeakMethod(callback))

                cad_path = self._table.db.settings_table['cad_path']

                self._table.db.mainframe.process_manager.get_cad(
                    self, resource_state, mfg, part_number, cad_path, _do)
        else:
            # we need to determine the type of file type that is being used

            if file.endswith('.pdf'):
                data = QtPdf.QPdfDocument()
                data.load(file)
            elif file.endswith('.dxf'):
                data = ezdxf.readfile(file)
            elif file.endswith('.svg'):
                data = QtSvg.QSvgRenderer(file)
            else:
                data = QtGui.QPixmap(file)

            if self.db_id in self._callbacks:
                for ref in self._callbacks[self.db_id]:
                    cb = ref()
                    if cb is None:
                        continue

                    cb(self, data)

                del self._callbacks[self.db_id]

            callback(self, data)

    @property
    @_check_types.do
    def data_path(self) -> str | None:
        """
        Path of the CAD file on disk.

        :returns: The path, or ``None`` when the file has not been downloaded.
        :rtype: str | None
        """

        file_id = self.uuid
        if file_id is None:
            return None

        file_type = self.file_type

        cad_path = self._table.db.settings_table['cad_path']
        path = os.path.join(cad_path, file_id[:2], f'{file_id}.{file_type.extension}')

        if os.path.exists(path):
            return path

    _stored_path: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def path(self) -> str:
        """
        The source path recorded for the CAD file.

        :returns: The value of the ``path`` column.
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
        The name the downloaded file is stored under.

        :returns: The uuid, or ``None`` when there is none yet.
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
        The file type of the downloaded file.

        :returns: The file type, or ``None`` when none is set.
        :rtype: :class:`~harness_designer.database.global_db.file_types.FileType` | None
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
        The id of the file type.

        :returns: The row id, or ``None`` when none is set.
        :rtype: bytes | None
        """

        if self._stored_file_type_id is DefaultStoredValue:
            self._stored_file_type_id = self._table.select('file_type_id', id=self._db_id)[0][0]

        return self._stored_file_type_id

    @file_type_id.setter
    @_check_types.do
    def file_type_id(self, value: bytes) -> None:
        """
        Set the file type id and save it.

        :param value: Row id in the ``file_types`` table.
        :type value: bytes
        """

        self._stored_file_type_id = value
        self._stored_file_type = DefaultStoredValue

        self._table.update(self._db_id, file_type_id=value)
        self._populate('file_type_id')
