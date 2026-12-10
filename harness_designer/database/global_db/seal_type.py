# © 2025-2026 Kevin G. Schlosser

"""
Catalog table of seal types.

The ``seal_types`` lookup table. Besides the manufacturer's name for the
type, each row has a category, which is what placement logic branches
on.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import NameMixin
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class SealTypesTable(TableBase):
    """
    Table of the ``seal_types`` rows.
    """

    __table_name__: str = 'seal_types'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``seal_types`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        from ..create_database import seal_types

        return seal_types.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``seal_types`` table from its schema definition.

        :param splash: Start-up splash screen; not used.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import seal_types

        seal_types.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``seal_types`` table is missing.
        """

        from ..create_database import seal_types

        seal_types.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["SealType"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`SealType` per row.
        :rtype: Iterable[:class:`SealType`]
        """

        for db_id in TableBase.__iter__(self):
            yield SealType(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "SealType":
        """
        Return the :class:`SealType` with the given row id or name.

        An id whose row wrapper is already alive is answered without querying
        the database.

        :param item: Row id, or the value of the ``name`` column.
        :type item: int | bytes | str

        :returns: The row wrapper (one shared instance per row).
        :rtype: :class:`SealType`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a string that matches no ``name``.
        """

        if isinstance(item, (int, bytes)):
            if item in SealType or item in self:
                return SealType(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', name=item)
        if db_id:
            return SealType(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, name: str, category: str) -> "SealType":
        """
        Add a seal type.

        :param name: Manufacturer-facing type name (unique).
        :type name: str

        :param category: One of ``create_database.seal_types.CATEGORIES``.
                         Required, since this is what a placement session
                         actually branches on (see
                         ``add_handlers.editor_3d.seal``), independent of
                         whatever free text *name* a manufacturer happens to
                         use.
        :type category: str

        :returns: The new row.
        :rtype: :class:`SealType`
        """

        db_id = TableBase.insert(self, name=name, category=category)
        return SealType(self, db_id)

    @property
    @_check_types.do
    def choices(self) -> list[str]:
        """
        Return the names of all rows.

        Queries the database on every access.

        :returns: The distinct values of the ``name`` column.
        :rtype: list[str]
        """

        return [row[0] for row in self.execute(f'SELECT DISTINCT name FROM {self.__table_name__};')]


class SealType(EntryBase, NameMixin):
    """
    One row of the ``seal_types`` table.
    """

    _table: SealTypesTable = None

    _stored_category: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def category(self) -> str:
        """
        Return the category of this seal type.

        This is what placement logic (see ``add_handlers.editor_3d.seal``)
        actually branches on, independent of the type's own manufacturer facing
        :attr:`name`. Cached after the first read.

        :returns: One of ``create_database.seal_types.CATEGORIES``.
        :rtype: str
        """

        if self._stored_category is DefaultStoredValue:
            self._stored_category = self._table.select('category', id=self._db_id)[0][0]

        return self._stored_category

    @category.setter
    @_check_types.do
    def category(self, value: str) -> None:
        """
        Set the category of this seal type.

        Writes the column and runs the callbacks bound to ``'category'``.

        :param value: One of ``create_database.seal_types.CATEGORIES``.
        :type value: str
        """

        self._stored_category = value
        self._table.update(self._db_id, category=value)
        self._populate('category')
