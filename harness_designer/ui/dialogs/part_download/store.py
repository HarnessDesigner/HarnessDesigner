# © 2025-2026 Kevin G. Schlosser

"""The dialog's database work. No Qt here; call it on the GUI thread.

The connector logs a failed statement and carries on, so :meth:`Store.add`
reads the new row back before it says the part was added.
"""

from typing import TYPE_CHECKING, Any

from . import part_types as _part_types
from .... import check_types as _check_types


if TYPE_CHECKING:
    from ....database.db_connectors import base as _connector_base


_CHUNK = 200


class Store:

    @_check_types.do
    def __init__(self, con: "_connector_base.ConnectorBase"):
        self._con = con

    @_check_types.do
    def choices(self, spec: _part_types.FieldSpec) -> list[str]:
        """The values of a choice field's lookup table."""
        # the names come from part_types, never from outside the program
        self._con.execute(f'SELECT DISTINCT {spec.column} FROM {spec.lookup} ORDER BY {spec.column};')
        return [str(row[0]) for row in self._con.fetchall() if row[0] not in (None, '')]

    @_check_types.do
    def existing(self, part_numbers: list[str]) -> dict[str, str]:
        """Which of ``part_numbers`` are in the catalog already: part number -> table."""
        found: dict[str, str] = {}
        wanted = {number.upper(): number for number in part_numbers if number}
        numbers = list(wanted)

        for table in _part_types.PART_TYPES:
            for start in range(0, len(numbers), _CHUNK):
                chunk = numbers[start:start + _CHUNK]
                # both spellings, so the part_number index is still used
                values = list(dict.fromkeys(chunk + [wanted[number] for number in chunk]))
                marks = ', '.join('?' for _ in values)
                self._con.execute(f'SELECT part_number FROM {table} WHERE part_number IN ({marks});', values)

                for row in self._con.fetchall():
                    original = wanted.get(str(row[0]).upper())

                    if original is not None:
                        found.setdefault(original, table)

        return found

    @_check_types.do
    def add(self, part_type: _part_types.PartType, values: dict[str, Any]) -> None:
        """Add the part. Raises ``RuntimeError`` when the database did not take it."""
        arguments = dict(values)
        arguments.setdefault('description', '')

        part_type.add(self._con, **arguments)

        self._con.execute(f'SELECT COUNT(*) FROM {part_type.table} WHERE part_number=?;',
                          (arguments['part_number'],))
        rows = self._con.fetchall()

        if not rows or not rows[0][0]:
            raise RuntimeError('The database did not accept the part. The log has the reason.')
