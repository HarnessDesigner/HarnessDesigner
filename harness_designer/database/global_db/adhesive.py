# © 2025-2026 Kevin G. Schlosser

"""
The ``adhesives`` catalog table and its row class.
"""

from typing import TYPE_CHECKING
from typing import Iterable as _Iterable

from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import DescriptionMixin
from ... import check_types as _check_types


class AdhesivesTable(TableBase):
    """
    The catalog table of adhesives.
    """

    __table_name__ = 'adhesives'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``adhesives`` table is missing any fields.

        :returns: ``True`` when fields have to be added.
        :rtype: bool
        """

        from ..create_database import adhesives

        return adhesives.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``adhesives`` table.

        :param splash: Splash screen. Not used here.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import adhesives

        adhesives.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add any missing fields to the ``adhesives`` table.
        """

        from ..create_database import adhesives

        adhesives.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Adhesive"]:
        """
        Iterate over every adhesive in the table.

        :returns: A generator that yields each adhesive.
        :rtype: Iterable[:class:`Adhesive`]
        """

        for db_id in TableBase.__iter__(self):
            yield Adhesive(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Adhesive":
        """
        Return one adhesive, looked up by row id or adhesive code.

        :param item: The row id (int or bytes), or the adhesive code (str).
        :type item: int | bytes | str

        :returns: The adhesive.
        :rtype: :class:`Adhesive`

        :raises IndexError: When there is no row with that id.

        :raises KeyError: When no row has that adhesive code.
        """

        if isinstance(item, (int, bytes)):
            if item in Adhesive or item in self:
                return Adhesive(self, item)
            raise IndexError(str(item))

        db_id = self.select('id', code=item)
        if db_id:
            return Adhesive(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, code: str, description: str) -> "Adhesive":
        """
        Add an adhesive to the table.

        :param code: Code that identifies the adhesive.
        :type code: str

        :param description: Description of the adhesive.
        :type description: str

        :returns: The new entry.
        :rtype: :class:`Adhesive`
        """

        db_id = TableBase.insert(self, code=code, description=description)
        return Adhesive(self, db_id)


class Adhesive(EntryBase, DescriptionMixin):
    """
    One adhesive of the catalog.

    It is identified by a code and can list the part numbers of the accessories
    that go with it.
    """

    _table: AdhesivesTable = None

    _stored_code: DefaultStoredValueType | str = DefaultStoredValue

    @property
    @_check_types.do
    def code(self) -> str:
        """
        The code that identifies the adhesive.

        :returns: The code that identifies the adhesive.
        :rtype: str
        """

        if self._stored_code is DefaultStoredValue:
            self._stored_code = self._table.select('code', id=self._db_id)[0][0]

        return self._stored_code

    @code.setter
    @_check_types.do
    def code(self, value: str) -> None:
        """
        Set the adhesive code and save it.

        :param value: The new code.
        :type value: str
        """

        self._stored_code = value
        self._table.update(self._db_id, code=value)
        self._populate('code')

    _stored_accessory_part_nums: DefaultStoredValueType | list[str] = DefaultStoredValue

    @property
    @_check_types.do
    def accessory_part_nums(self) -> list[str]:
        """
        The part numbers of the related accessories.

        :returns: A copy of the part number list. It holds one empty string when none are recorded.
        :rtype: list[str]
        """

        if self._stored_accessory_part_nums is DefaultStoredValue:
            part_nums = self._table.select('accessory_part_nums', id=self._db_id)[0][0]
            self._stored_accessory_part_nums = part_nums[1:-1].split(', ')

        return list(self._stored_accessory_part_nums)

    @accessory_part_nums.setter
    @_check_types.do
    def accessory_part_nums(self, value: list[str]) -> None:
        """
        Set the related accessory part numbers and save them.

        :param value: The new part numbers.
        :type value: list[str]
        """

        self._stored_accessory_part_nums = value
        self._stored_accessories = DefaultStoredValue

        db_value = f'[{", ".join(value)}]'
        self._table.update(self._db_id, accessory_part_nums=db_value)
        self._populate('accessory_part_nums')

    _stored_accessories: DefaultStoredValueType | list["_accessory.Accessory"] = DefaultStoredValue

    @property
    @_check_types.do
    def accessories(self) -> list["_accessory.Accessory"]:
        """
        The related accessories.

        :returns: A copy of the list. Part numbers with no row in the catalog are left out.
        :rtype: list[:class:`~harness_designer.database.global_db.accessory.Accessory`]
        """

        if self._stored_accessories is DefaultStoredValue:
            part_numbers = [pn for pn in self.accessory_part_nums if pn]

            if not part_numbers:
                self._stored_accessories = []
            else:
                accessories_table = self._table.db.accessories_table
                placeholders = ', '.join('?' * len(part_numbers))
                accessories_table.execute(
                    f'SELECT id, part_number FROM accessories WHERE part_number IN ({placeholders});',
                    part_numbers
                )
                found = {part_number: db_id for db_id, part_number in accessories_table.fetchall()}

                self._stored_accessories = [
                    _accessory.Accessory(accessories_table, found[pn])
                    for pn in part_numbers if pn in found
                ]

        return list(self._stored_accessories)


from . import accessory as _accessory  # NOQA


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen
