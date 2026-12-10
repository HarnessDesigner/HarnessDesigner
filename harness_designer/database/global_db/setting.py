# © 2025-2026 Kevin G. Schlosser

"""
Table of the name and value settings kept in the database.
"""

from typing import Any
from typing import TYPE_CHECKING

from .bases import TableBase
from ... import utils as _utils
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import splash_screen as _splash_screen


class SettingsTable(TableBase):
    """
    Table of the ``settings`` rows.

    Unlike the other tables there is no row wrapper: indexing returns the
    stored value itself.
    """

    __table_name__ = 'settings'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``settings`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        from ..create_database import settings

        return settings.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``settings`` table and its first rows.

        The rows (and the folders they name) are made by
        ``create_database.settings.add_records`` under the application data
        folder.

        :param splash: Start-up splash screen, used to show progress.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import settings

        settings.table.add_to_db(self)
        settings.add_records(self._con, splash, _utils.get_appdata())

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``settings`` table is missing.
        """

        from ..create_database import settings

        settings.table.update_fields(self)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> Any:
        """
        Return the value of a setting.

        The stored text is passed to ``eval``; when that raises ``SyntaxError``
        the text itself is returned.

        :param item: Setting name, or row id.
        :type item: int | bytes | str

        :returns: The setting value.
        :rtype: Any

        :raises IndexError: No row has the id *item*.

        :raises AttributeError: No setting is named *item*.
        """

        if isinstance(item, (int, bytes)):
            value = self.select('value', id=item)
            if not value:
                raise IndexError(str(item))

            try:
                return eval(value[0][0])
            except SyntaxError:
                return value[0][0]

        value = self.select('value', name=item)

        if not value:
            raise AttributeError(item)

        try:
            return eval(value[0][0])
        except SyntaxError:
            return value[0][0]
