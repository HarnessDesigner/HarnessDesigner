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
    """Where a listed plugin stands in THIS installation."""

    ACTIVE = 'Active'  # installed, turned on and running
    ON = 'On'  # installed and turned on, still loading
    OFF = 'Off'  # installed, not turned on
    ERROR = 'Error'  # installed, but it could not be loaded
    MISSING = 'Not installed'


@dataclasses.dataclass(frozen=True)
class Listed:
    """A plugin a project lists."""

    plugin_id: str
    name: str
    version: str
    required: bool = False


@dataclasses.dataclass(frozen=True)
class PluginStatus:
    """A listed plugin and how it stands here. ``installed_version`` / ``error`` are ``None`` when they do not apply."""

    listed: Listed
    state: State
    installed_version: str | None = None
    error: str | None = None

    @property
    def version_differs(self) -> bool:
        """The installed plugin is not the version the project listed."""

        return self.installed_version is not None and self.installed_version != self.listed.version

    @property
    def unmet(self) -> bool:
        """The project needs this plugin and it is not usable here (not installed, off, or failed)."""

        return self.listed.required and self.state in (State.MISSING, State.OFF, State.ERROR)


def installed(containers: list[_container.PluginContainer]) -> list[Listed]:
    """Every installed plugin (one that registered) as a helper entry, ready to be listed in a project."""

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
    """How each listed plugin stands: found by its GUID among ``containers`` (the installed plugins), ``enabled`` is
    the GUIDs the user turned on."""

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
    """The entries a project cannot do without that are not usable here."""

    return [status for status in statuses if status.unmet]
