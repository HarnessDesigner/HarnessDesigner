# © 2025-2026 Kevin G. Schlosser

"""
The ``wire_types`` lookup table and its row wrapper.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from .bases import EntryBase, TableBase
from .mixins import NameMixin
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class WireTypesTable(TableBase):
    """
    The wire types lookup table, which ``wires.wire_type_id`` points at.

    It holds names such as "Wire", "Coaxial" and "Ribbon". Items of the table are
    :class:`WireType` rows.
    """

    __table_name__ = 'wire_types'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return the result of the schema's ``is_ok`` check for this table.

        :returns: The value of the ``wire_types`` table definition's ``is_ok``, which
                  decides whether :meth:`_update_table_in_db` is run.
        :rtype: bool
        """

        from ..create_database import wire_types

        return wire_types.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``wire_types`` table in the database.

        The table is created empty; no rows are added.

        :param splash: Splash screen that shows the progress. Not used.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import wire_types

        wire_types.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns that the ``wire_types`` table is missing.
        """

        from ..create_database import wire_types

        wire_types.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["WireType"]:
        """
        Iterate over every wire type.

        :returns: A generator that yields one row wrapper per row.
        :rtype: Iterable[:class:`WireType`]
        """

        for db_id in TableBase.__iter__(self):
            yield WireType(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "WireType":
        """
        Return a wire type by row id or by name.

        :param item: Row id (``int`` or ``bytes``), or the wire type name (``str``).
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`WireType`

        :raises IndexError: There is no wire type with that id.

        :raises KeyError: There is no wire type with that name.
        """

        if isinstance(item, (int, bytes)):
            if item in WireType or item in self:
                return WireType(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', name=item)
        if db_id:
            return WireType(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, name: str) -> "WireType":
        """
        Add a wire type and return it.

        :param name: Name of the wire type.
        :type name: str

        :returns: The new row.
        :rtype: :class:`WireType`
        """

        db_id = TableBase.insert(self, name=name)
        return WireType(self, db_id)

    @property
    @_check_types.do
    def choices(self) -> list[str]:
        """
        Every wire type name in the table.

        :returns: The distinct names.
        :rtype: list[str]
        """

        return [row[0] for row in self.execute(f'SELECT DISTINCT name FROM {self.__table_name__};')]


class WireType(EntryBase, NameMixin):
    """
    One row of the ``wire_types`` table.

    The only column besides the id is the name, which comes from
    :class:`~harness_designer.database.global_db.mixins.name.NameMixin`.
    """

    _table: WireTypesTable = None
