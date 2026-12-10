# © 2025-2026 Kevin G. Schlosser

"""The plugins a project lists: read, default and save them (``pjt_project_plugins``), and how they stand here.

A new project lists every plugin that is installed when it is created (:func:`list_installed`); the user edits the list
afterwards (``ui/dialogs/project_plugins_dialog.py``). Plugins are helpers, not requirements: a project opens whatever the
list says, and :func:`unmet` only names the listed plugins that were marked ``required`` and are not usable.
"""

from typing import Any

from ..plugins import project_plugins as _project_plugins
from .. import check_types as _check_types


@_check_types.do
def listed(ptables: Any) -> list[_project_plugins.Listed]:
    """The plugins the loaded project lists, in the order they were listed."""

    return [
        _project_plugins.Listed(row.plugin_id, row.name, row.version, row.required)
        for row in ptables.pjt_project_plugins_table
    ]


@_check_types.do
def list_installed(ptables: Any, manager: Any) -> int:
    """List every installed plugin the project does not list yet (as a helper). This is what a NEW project starts with.

    :param manager: The ``PluginManager`` (the installed plugins are its listed containers).
    :returns: How many plugins were added.
    """

    table = ptables.pjt_project_plugins_table
    added = 0

    for entry in _project_plugins.installed(manager.containers()):
        if table.for_plugin(entry.plugin_id) is None:
            table.insert(entry.plugin_id, entry.name, entry.version, entry.required)
            added += 1

    return added


@_check_types.do
def save(ptables: Any, entries: list[_project_plugins.Listed]) -> None:
    """Make the project's list exactly ``entries``: rows for plugins that are no longer in it are deleted, new ones are
    inserted and a changed name, version or ``required`` is written. A plugin is listed once (by its GUID)."""

    table = ptables.pjt_project_plugins_table
    wanted = {}

    for entry in entries:
        wanted[entry.plugin_id] = entry

    for row in list(table):
        entry = wanted.pop(row.plugin_id, None)

        if entry is None:
            row.delete()
            continue

        if row.name != entry.name:
            row.name = entry.name

        if row.version != entry.version:
            row.version = entry.version

        if row.required != entry.required:
            row.required = entry.required

    for entry in wanted.values():
        table.insert(entry.plugin_id, entry.name, entry.version, entry.required)


@_check_types.do
def statuses(ptables: Any, manager: Any) -> list[_project_plugins.PluginStatus]:
    """How each plugin the project lists stands in this installation."""

    return _project_plugins.evaluate(listed(ptables), manager.containers(), manager.enabled())


@_check_types.do
def unmet(ptables: Any, manager: Any) -> list[_project_plugins.PluginStatus]:
    """The listed plugins the project was marked as needing that are not usable here (none, unless someone marks one
    ``required``)."""

    return _project_plugins.unmet(statuses(ptables, manager))
