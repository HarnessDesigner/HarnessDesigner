# © 2025-2026 Kevin G. Schlosser

"""Global-DB table class for ``concentric_decisions``.

This module exposes :class:`ConcentricDecisionsTable`, which creates the ``concentric_decisions`` table when it is
missing and reads and writes its rows as plain dictionaries. There is deliberately no per-row entry class: the rows are
read and written only by :mod:`harness_designer.concentric.decisions`, which turns them into its own record type, and a
singleton wrapper per row would only add a cache that has to be kept in step with that code.
"""

from typing import TYPE_CHECKING
from typing import Any

from .bases import TableBase
from ..create_database import concentric_decisions as _concentric_decisions
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


# The columns in the order ``records`` returns them.
_COLUMNS = ('id', 'user_id', 'kind', 'signature', 'situation', 'question', 'options', 'answer', 'reason', 'source',
            'rules_version', 'created_at')


class ConcentricDecisionsTable(TableBase):
    """The questions the user answered about concentric-twist layouts, with the answers (not tied to a project).

    Every read and write is made for one user (``user_id``): on MySQL the rows of one user are never shown to another.
    """

    __table_name__ = 'concentric_decisions'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``concentric_decisions`` table is missing any fields.

        :returns: ``True`` when fields have to be added.
        :rtype: bool
        """

        return _concentric_decisions.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, _: "_splash_screen.Splash") -> None:
        """
        Create the ``concentric_decisions`` table.

        :param _: Splash screen. Not used.
        :type _: :class:`~harness_designer.splash_screen.Splash`
        """

        _concentric_decisions.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add any missing fields to the ``concentric_decisions`` table.
        """

        _concentric_decisions.table.update_fields(self)

    @_check_types.do
    def add(self, **columns: Any) -> bytes:
        """
        Add a row.

        :param columns: The column values (``id`` is generated).
        :type columns: Any

        :returns: The new row's id.
        :rtype: bytes
        """

        return TableBase.insert(self, **columns)

    @_check_types.do
    def records(self, user_id: int, kind: str | None = None) -> list[dict[str, Any]]:
        """
        Return the rows of one user, oldest first, optionally only those of one
        situation kind.

        :param user_id: The user the rows belong to.
        :type user_id: int

        :param kind: Only rows of this situation kind when given.
        :type kind: str | None

        :returns: One dictionary per row, with the keys of ``_COLUMNS``.
        :rtype: list[dict[str, Any]]
        """

        where = 'user_id = ?'
        params: list[Any] = [user_id]

        if kind is not None:
            where += ' AND kind = ?'
            params.append(kind)

        self.execute(f'SELECT {", ".join(_COLUMNS)} FROM {self.__table_name__} WHERE {where} '
                     f'ORDER BY created_at, id;', params)

        return [dict(zip(_COLUMNS, row)) for row in self.fetchall()]

    @_check_types.do
    def change(self, user_id: int, db_id: bytes, **columns: Any) -> bool:
        """
        Change columns of one row, only when it belongs to *user_id*.

        :param user_id: The user the rows belong to.
        :type user_id: int

        :param db_id: Id of the row.
        :type db_id: bytes

        :param columns: New values by column name.
        :type columns: Any

        :returns: ``True`` when a row of that user was changed.
        :rtype: bool
        """

        if not columns:
            return False

        self.execute(f'SELECT id FROM {self.__table_name__} WHERE id = ? AND user_id = ?;', (db_id, user_id))

        if not self.fetchall():
            return False

        TableBase.update(self, db_id, **columns)
        return True

    @_check_types.do
    def remove(self, user_id: int, db_id: bytes) -> bool:
        """
        Delete one row, only when it belongs to *user_id*.

        :param user_id: The user the rows belong to.
        :type user_id: int

        :param db_id: Id of the row.
        :type db_id: bytes

        :returns: ``True`` when a row of that user was deleted.
        :rtype: bool
        """

        self.execute(f'SELECT id FROM {self.__table_name__} WHERE id = ? AND user_id = ?;', (db_id, user_id))

        if not self.fetchall():
            return False

        TableBase.delete(self, db_id)
        return True

    @_check_types.do
    def remove_all(self, user_id: int) -> int:
        """
        Delete every row of one user ("forget everything").

        :param user_id: The user the rows belong to.
        :type user_id: int

        :returns: How many rows were deleted.
        :rtype: int
        """

        self.execute(f'SELECT id FROM {self.__table_name__} WHERE user_id = ?;', (user_id,))
        ids = [row[0] for row in self.fetchall()]

        for db_id in ids:
            TableBase.delete(self, db_id)

        return len(ids)
