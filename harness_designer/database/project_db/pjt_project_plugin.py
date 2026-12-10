# © 2025-2026 Kevin G. Schlosser

from typing import Iterable as _Iterable

from .pjt_bases import PJTEntryBase, PJTTableBase
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


class PJTProjectPluginsTable(PJTTableBase):
    """The plugins a project lists (``pjt_project_plugins``): a plugin's GUID, name and version, and whether the project
    needs it. A plugin is listed once (by its GUID)."""
    __table_name__ = 'pjt_project_plugins'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        from ..create_database import project_plugins

        return project_plugins.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        from ..create_database import project_plugins

        project_plugins.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        from ..create_database import project_plugins

        project_plugins.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTProjectPlugin"]:
        for db_id in PJTTableBase.__iter__(self):
            yield PJTProjectPlugin(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTProjectPlugin":
        if isinstance(item, (int, bytes)):
            if item in PJTProjectPlugin or item in self:
                return PJTProjectPlugin(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def for_plugin(self, plugin_id: str) -> "PJTProjectPlugin | None":
        """The row that lists the plugin with this GUID, or ``None``."""
        found = self.select('id', plugin_id=plugin_id)

        if not found:
            return None

        return PJTProjectPlugin(self, found[0][0])

    @_check_types.do
    def insert(self, plugin_id: str, name: str, version: str, required: bool = False) -> "PJTProjectPlugin":
        """List a plugin.

        :raises ValueError: the plugin is already listed.
        """
        if self.for_plugin(plugin_id) is not None:
            raise ValueError(f'the plugin {plugin_id} is already listed')

        db_id = PJTTableBase.insert(self, plugin_id=plugin_id, name=name, version=version, required=int(required))
        return PJTProjectPlugin(self, db_id)


@capturable()
class PJTProjectPlugin(PJTEntryBase):
    """One plugin a project lists."""
    _table: PJTProjectPluginsTable = None

    @property
    @_check_types.do
    def table(self) -> PJTProjectPluginsTable:
        return self._table

    @property
    @dump_property(severity=2)
    @_check_types.do
    def plugin_id(self) -> str:
        """The plugin's GUID (canonical text). Never changes: a different plugin is a different row."""
        return self._table.select('plugin_id', id=self._db_id)[0][0]

    @property
    @dump_property(severity=2)
    @_check_types.do
    def name(self) -> str:
        """The plugin's name when it was listed (or last refreshed)."""
        return self._table.select('name', id=self._db_id)[0][0]

    @name.setter
    @_check_types.do
    def name(self, value: str) -> None:
        self._table.update(self._db_id, name=value)
        self._populate('name')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def version(self) -> str:
        """The plugin's version when it was listed (or last refreshed)."""
        return self._table.select('version', id=self._db_id)[0][0]

    @version.setter
    @_check_types.do
    def version(self, value: str) -> None:
        self._table.update(self._db_id, version=value)
        self._populate('version')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def required(self) -> bool:
        """``True`` when the project cannot be used without this plugin (a helper otherwise)."""
        return bool(self._table.select('required', id=self._db_id)[0][0])

    @required.setter
    @_check_types.do
    def required(self, value: bool) -> None:
        self._table.update(self._db_id, required=int(value))
        self._populate('required')
