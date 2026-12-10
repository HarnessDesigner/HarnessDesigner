# © 2025-2026 Kevin G. Schlosser

"""
The ``file_types`` lookup table and its row class.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import NameMixin
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class FileTypesTable(TableBase):
    """
    Lookup table of the file types resources are stored as.
    """

    __table_name__ = 'file_types'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``file_types`` table is missing any fields.

        :returns: ``True`` when fields have to be added.
        :rtype: bool
        """

        from ..create_database import file_types

        return file_types.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``file_types`` table.

        :param splash: Splash screen. Not used here.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import file_types

        file_types.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add any missing fields to the ``file_types`` table.
        """

        from ..create_database import file_types

        file_types.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["FileType"]:
        """
        Iterate over every file type in the table.

        :returns: A generator that yields each file type.
        :rtype: Iterable[:class:`FileType`]
        """

        for db_id in TableBase.__iter__(self):
            yield FileType(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "FileType":
        """
        Return one file type, looked up by row id or name.

        :param item: The row id (int or bytes), or the name (str).
        :type item: int | bytes | str

        :returns: The file type.
        :rtype: :class:`FileType`

        :raises IndexError: When there is no row with that id.

        :raises KeyError: When no row has that name.
        """

        if isinstance(item, (int, bytes)):
            if item in FileType or item in self:
                return FileType(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', name=item)
        if db_id:
            return FileType(self, db_id[0][0])

        raise KeyError(item)

    @property
    @_check_types.do
    def choices(self) -> list[str]:
        """
        The distinct file type names in the table.

        :returns: The names.
        :rtype: list[str]
        """

        return [row[0] for row in self.execute(f'SELECT DISTINCT name FROM {self.__table_name__};')]

    @_check_types.do
    def insert(self, name: str, mfg_id: bytes, description: str) -> "FileType":
        """
        Add a file type to the table.

        :param name: Name.
        :type name: str

        :param mfg_id: Id of the manufacturer.
        :type mfg_id: bytes

        :param description: Description.
        :type description: str

        :returns: The new entry.
        :rtype: :class:`FileType`
        """

        db_id = TableBase.insert(self, name=name, mfg_id=mfg_id, description=description)
        return FileType(self, db_id)


class FileType(EntryBase, NameMixin):
    """
    One file type: its name, extension, MIME type and use.
    """

    _table: FileTypesTable = None

    _stored_extension: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def extension(self) -> str:
        """
        The file extension.

        :returns: The file extension.
        :rtype: str
        """

        if self._stored_extension is DefaultStoredValue:
            self._stored_extension = self._table.select('extension', id=self._db_id)[0][0]

        return self._stored_extension

    @extension.setter
    @_check_types.do
    def extension(self, value: str) -> None:
        """
        Set the file extension and save it.

        :param value: The new file extension.
        :type value: str
        """

        self._stored_extension = value
        self._table.update(self._db_id, extension=value)
        self._populate('extension')

    _stored_mimetype: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def mimetype(self) -> str:
        """
        The MIME type.

        :returns: The MIME type.
        :rtype: str
        """

        if self._stored_mimetype is DefaultStoredValue:
            self._stored_mimetype = self._table.select('mimetype', id=self._db_id)[0][0]

        return self._stored_mimetype

    @mimetype.setter
    @_check_types.do
    def mimetype(self, value: str) -> None:
        """
        Set the MIME type and save it.

        :param value: The new MIME type.
        :type value: str
        """

        self._stored_mimetype = value
        self._table.update(self._db_id, mimetype=value)
        self._populate('mimetype')

    _stored_is_model: DefaultStoredValueType | bool = DefaultStoredValue

    @property
    @_check_types.do
    def is_model(self) -> bool:
        """
        Whether files of this type are 3D models.

        :returns: ``True`` for a model type.
        :rtype: bool
        """

        if self._stored_is_model is DefaultStoredValue:
            self._stored_is_model = bool(self._table.select('is_model', id=self._db_id)[0][0])

        return self._stored_is_model

    @is_model.setter
    @_check_types.do
    def is_model(self, value: bool) -> None:
        """
        Set whether files of this type are 3D models and save it.

        :param value: ``True`` for a model type.
        :type value: bool
        """

        self._stored_is_model = value
        self._table.update(self._db_id, is_model=int(value))
        self._populate('is_model')
