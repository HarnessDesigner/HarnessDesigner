# © 2025-2026 Kevin G. Schlosser

"""
The per-project list of plugins (``pjt_project_plugins``).

Each row names one plugin the project lists, by its GUID, with the name and
version it had and whether the project needs it.
"""

from typing import Iterable as _Iterable

from .pjt_bases import PJTEntryBase, PJTTableBase
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


class PJTProjectPluginsTable(PJTTableBase):
    """
    The plugins a project lists (``pjt_project_plugins``).

    A row holds a plugin's GUID, name and version, and whether the project needs
    it. A plugin is listed once (by its GUID).
    """

    __table_name__ = 'pjt_project_plugins'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is out of step with its schema.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import project_plugins

        return project_plugins.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_project_plugins`` table in the database.
        """

        from ..create_database import project_plugins

        project_plugins.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the existing table's fields up to the current schema.
        """

        from ..create_database import project_plugins

        project_plugins.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTProjectPlugin"]:
        """
        Iterate over the plugin rows of the open project.

        :returns: Yields one :class:`PJTProjectPlugin` per listed plugin.
        :rtype: Iterable[PJTProjectPlugin]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTProjectPlugin(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTProjectPlugin":
        """
        Return the plugin row with the given database id.

        :param item: Row id to look up. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`PJTProjectPlugin`

        :raises KeyError: ``item`` is not an ``int`` or ``bytes``.

        :raises IndexError: No row has that id.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTProjectPlugin or item in self:
                return PJTProjectPlugin(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def for_plugin(self, plugin_id: str) -> "PJTProjectPlugin | None":
        """
        Return the row that lists the plugin with the given GUID.

        :param plugin_id: The plugin's GUID.
        :type plugin_id: str

        :returns: The row, or ``None`` when the plugin is not listed.
        :rtype: :class:`PJTProjectPlugin` | None
        """

        found = self.select('id', plugin_id=plugin_id)

        if not found:
            return None

        return PJTProjectPlugin(self, found[0][0])

    @_check_types.do
    def insert(self, plugin_id: str, name: str, version: str, required: bool = False) -> "PJTProjectPlugin":
        """
        List a plugin in the project.

        :param plugin_id: The plugin's GUID.
        :type plugin_id: str

        :param name: The plugin's name.
        :type name: str

        :param version: The plugin's version.
        :type version: str

        :param required: Whether the project needs the plugin.
        :type required: bool

        :returns: The new row.
        :rtype: :class:`PJTProjectPlugin`

        :raises ValueError: The plugin is already listed.
        """

        if self.for_plugin(plugin_id) is not None:
            raise ValueError(f'the plugin {plugin_id} is already listed')

        db_id = PJTTableBase.insert(self, plugin_id=plugin_id, name=name, version=version, required=int(required))
        return PJTProjectPlugin(self, db_id)


@capturable()
class PJTProjectPlugin(PJTEntryBase):
    """
    One plugin a project lists.
    """

    _table: PJTProjectPluginsTable = None

    @property
    @_check_types.do
    def table(self) -> PJTProjectPluginsTable:
        """
        Return the table this row belongs to.

        :returns: The owning table.
        :rtype: :class:`PJTProjectPluginsTable`
        """

        return self._table

    @property
    @dump_property(severity=2)
    @_check_types.do
    def plugin_id(self) -> str:
        """
        Return the plugin's GUID (canonical text).

        It never changes: a different plugin is a different row.

        :returns: The GUID.
        :rtype: str
        """

        return self._table.select('plugin_id', id=self._db_id)[0][0]

    @property
    @dump_property(severity=2)
    @_check_types.do
    def name(self) -> str:
        """
        Return the plugin's name when it was listed (or last refreshed).

        :returns: The name.
        :rtype: str
        """

        return self._table.select('name', id=self._db_id)[0][0]

    @name.setter
    @_check_types.do
    def name(self, value: str) -> None:
        """
        Set the stored plugin name.

        :param value: The new name.
        :type value: str
        """

        self._table.update(self._db_id, name=value)
        self._populate('name')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def version(self) -> str:
        """
        Return the plugin's version when it was listed (or last refreshed).

        :returns: The version.
        :rtype: str
        """

        return self._table.select('version', id=self._db_id)[0][0]

    @version.setter
    @_check_types.do
    def version(self, value: str) -> None:
        """
        Set the stored plugin version.

        :param value: The new version.
        :type value: str
        """

        self._table.update(self._db_id, version=value)
        self._populate('version')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def required(self) -> bool:
        """
        Return whether the project cannot be used without this plugin.

        ``False`` means the plugin is only a helper.

        :returns: ``True`` when the plugin is required.
        :rtype: bool
        """

        return bool(self._table.select('required', id=self._db_id)[0][0])

    @required.setter
    @_check_types.do
    def required(self, value: bool) -> None:
        """
        Set whether the project needs this plugin.

        :param value: ``True`` when the plugin is required.
        :type value: bool
        """

        self._table.update(self._db_id, required=int(value))
        self._populate('required')
