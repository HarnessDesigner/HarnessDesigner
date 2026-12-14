# © 2025-2026 Kevin G. Schlosser

"""What a project says about the plugins it uses, and whether this installation has them.

No Qt and no database: ``handlers/project_plugins_handler.py`` reads and writes the project's rows and hands plain
:class:`Listed` entries here. A plugin is identified by its GUID (``RegisterPlugin(plugin_id=...)``); the name and the
version a project lists are only what the plugin was called and which version it was when it was listed.

A plugin is a HELPER unless its entry is marked ``required``. Nothing marks one by default and nothing refuses to open a
project for a missing helper; :func:`unmet` is the one place that says which listed plugins a project cannot do without
and this installation does not provide.
"""

import dataclasses
import enum

from . import container as _container


class State(enum.Enum):
    """
    Where a listed plugin stands in THIS installation.

    * ACTIVE: Installed, turned on and running.
    * ON: Installed and turned on, still loading.
    * OFF: Installed, not turned on.
    * ERROR: Installed, but it could not be loaded.
    * MISSING: Not installed.
    """

    ACTIVE = 'Active'  # installed, turned on and running
    ON = 'On'  # installed and turned on, still loading
    OFF = 'Off'  # installed, not turned on
    ERROR = 'Error'  # installed, but it could not be loaded
    MISSING = 'Not installed'


@dataclasses.dataclass(frozen=True)
class Listed:
    """
    A plugin that a project lists.

    * plugin_id: The plugin's GUID.
    * name: What the plugin was called when it was listed.
    * version: Which version it was when it was listed.
    * required: Whether the project cannot do without it.
    """

    plugin_id: str
    name: str
    version: str
    required: bool = False


@dataclasses.dataclass(frozen=True)
class PluginStatus:
    """
    A listed plugin and how it stands in this installation.

    * listed: The project's :class:`Listed` entry.
    * state: Its :class:`State` here.
    * installed_version: Version of the installed plugin, ``None`` when it is
                         not installed.
    * error: Why it could not be loaded, ``None`` when that does not apply.
    """

    listed: Listed
    state: State
    installed_version: str | None = None
    error: str | None = None

    @property
    def version_differs(self) -> bool:
        """
        Whether the installed plugin is not the version the project listed.

        :returns: ``False`` when the plugin is not installed.
        :rtype: bool
        """

        return self.installed_version is not None and self.installed_version != self.listed.version

    @property
    def unmet(self) -> bool:
        """
        Whether the project needs this plugin and it is not usable here.

        :returns: ``True`` for a required plugin that is not installed, is off
                  or failed to load.
        :rtype: bool
        """

        return self.listed.required and self.state in (State.MISSING, State.OFF, State.ERROR)


def installed(containers: list[_container.PluginContainer]) -> list[Listed]:
    """
    Return every installed plugin as a helper entry.

    The entries are ready to be listed in a project. A plugin counts as
    installed when it registered.

    :param containers: The discovered plugins.
    :type containers: list[:class:`~harness_designer.plugins.container.PluginContainer`]

    :returns: One entry per registered plugin, none marked required.
    :rtype: list[:class:`Listed`]
    """

    return [
        Listed(container.plugin_id, container.registration.name, container.registration.version)
        for container in containers
        if container.registration is not None
    ]


def evaluate(
    listed: list[Listed],
    containers: list[_container.PluginContainer],
    enabled: list[str]
) -> list[PluginStatus]:
    """
    Work out how each plugin a project lists stands in this installation.

    Plugins are matched by their GUID.

    :param listed: The project's entries.
    :type listed: list[:class:`Listed`]

    :param containers: The installed plugins.
    :type containers: list[:class:`~harness_designer.plugins.container.PluginContainer`]

    :param enabled: The GUIDs the user turned on.
    :type enabled: list[str]

    :returns: One status per entry, in the same order.
    :rtype: list[:class:`PluginStatus`]
    """

    found = {container.plugin_id: container for container in containers if container.registration is not None}
    statuses = []

    for entry in listed:
        container = found.get(entry.plugin_id)

        if container is None:
            statuses.append(PluginStatus(entry, State.MISSING))
            continue

        version = container.registration.version

        if container.active:
            state = State.ACTIVE
        elif container.error is not None:
            state = State.ERROR
        elif entry.plugin_id in enabled:
            state = State.ON
        else:
            state = State.OFF

        statuses.append(PluginStatus(entry, state, version, container.error))

    return statuses


def unmet(statuses: list[PluginStatus]) -> list[PluginStatus]:
    """
    Return the entries a project cannot do without that are not usable here.

    This is the one place that answers that question; nothing refuses to open a
    project for a missing helper.

    :param statuses: Statuses from :func:`evaluate`.
    :type statuses: list[:class:`PluginStatus`]

    :returns: The statuses whose :attr:`PluginStatus.unmet` is ``True``.
    :rtype: list[:class:`PluginStatus`]
    """

    return [status for status in statuses if status.unmet]
