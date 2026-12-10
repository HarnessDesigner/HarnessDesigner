# © 2025-2026 Kevin G. Schlosser

"""Which plugins the user turned on, and activating them without holding up the GUI. See PLUGIN_DESIGN.md.

No Qt here. The one thing the manager needs from the GUI is ``post(func, *args)``,
which runs ``func`` on the GUI thread (``app.CallAfter``): plugins are activated on a
worker thread (a plugin that needs a library triggers a pip install), and every result
is handed back through ``post``.
"""

from collections.abc import Callable

import threading

from . import container as _container
from . import loader as _loader
from .. import check_types as _check_types
from .. import config as _config
from .. import logger as _logger


# plugins shipped with the application that are turned on until the user turns them off: TE Connectivity Parts
_ON_BY_DEFAULT = ('f51bc2f2-fb84-4830-a9e9-d8f89ece0cbc',)


class PluginManager:
    """Lists the plugins, keeps the user's choice of enabled ones and activates them in the background.

    :param post: ``post(func, *args)`` runs ``func`` on the GUI thread.
    :param progress: Called on the GUI thread with a status line while a library is installed.
    """

    @_check_types.do
    def __init__(self, post: Callable, progress: Callable[[str], None]):
        self._post = post
        self._progress = progress
        self._loader = _loader.PluginLoader(progress=self._on_worker_progress)
        self._lock = threading.Lock()
        self._busy: set[str] = set()

        # Plugins whose registration could not be read: not listed, shown in the dialog with the reason.
        self.failed: list[_container.PluginContainer] = []

    @_check_types.do
    def discover(self) -> list[_container.PluginContainer]:
        """Read every plugin up to its ``RegisterPlugin`` call (nothing is installed); returns the listed plugins."""

        results = self._loader.discover()
        self.failed = [container for container in results if not container.ok]
        self._migrate_folder_ids()
        self._enable_defaults()

        return self.containers()

    @_check_types.do
    def _enable_defaults(self) -> None:
        """Turn on the plugins that are on by default, each the first time it is found: one the user has turned off
        since stays off (``Config.plugins.defaults_applied``)."""

        applied = list(_config.Config.plugins.defaults_applied)
        listed = {container.plugin_id for container in self.containers()}
        new = [plugin_id for plugin_id in _ON_BY_DEFAULT if plugin_id in listed and plugin_id not in applied]

        if not new:
            return

        enabled = self.enabled()
        _config.Config.plugins.enabled = enabled + [plugin_id for plugin_id in new if plugin_id not in enabled]
        _config.Config.plugins.defaults_applied = applied + new

    @_check_types.do
    def _migrate_folder_ids(self) -> None:
        """Plugins used to be known by their folder name. Re-key what is saved under a folder name (the list of
        plugins turned on, and each plugin's settings) to the plugin's GUID. A folder name two listed plugins share
        is ambiguous and left alone."""

        by_folder: dict[str, list[_container.PluginContainer]] = {}

        for container in self.containers():
            by_folder.setdefault(container.folder, []).append(container)

        renames = {
            folder: found[0].plugin_id
            for folder, found in by_folder.items()
            if len(found) == 1 and folder != found[0].plugin_id
        }

        if not renames:
            return

        enabled = self.enabled()
        moved = []

        for plugin_id in enabled:
            plugin_id = renames.get(plugin_id, plugin_id)

            if plugin_id not in moved:
                moved.append(plugin_id)

        if moved != enabled:
            _config.Config.plugins.enabled = moved

        settings = dict(_config.Config.plugins.settings)
        changed = False

        for folder, plugin_id in renames.items():
            if folder not in settings:
                continue

            old = settings.pop(folder)
            settings.setdefault(plugin_id, old)
            changed = True

        if changed:
            _config.Config.plugins.settings = settings

    @_check_types.do
    def containers(self, *, active: bool | None = None) -> list[_container.PluginContainer]:
        """The listed plugins (``active``: ``True`` / ``False`` keeps only the activated / not activated ones)."""

        return _container.get_containers(active=active)

    @_check_types.do
    def enabled(self) -> list[str]:
        """The ``plugin_id`` of every plugin the user turned on (``Config.plugins.enabled``)."""

        return list(_config.Config.plugins.enabled)

    @_check_types.do
    def set_enabled(self, plugin_ids: list[str]) -> None:
        """Save which plugins are turned on."""

        _config.Config.plugins.enabled = list(plugin_ids)

    @_check_types.do
    def enabled_containers(self) -> list[_container.PluginContainer]:
        """The listed plugins that are turned on."""

        enabled = self.enabled()

        return [container for container in self.containers() if container.plugin_id in enabled]

    @_check_types.do
    def activate(
        self,
        containers: list[_container.PluginContainer],
        on_done: Callable[[_container.PluginContainer], None]
    ) -> None:
        """Activate the plugins that are not active yet, one after another on a worker thread.

        ``on_done(container)`` is called on the GUI thread for each one when it has finished; its
        ``error`` says whether it worked. A plugin that is already being activated is skipped.
        """

        with self._lock:
            todo = [
                container for container in containers
                if not container.active and container.plugin_id not in self._busy
            ]
            self._busy.update(container.plugin_id for container in todo)

        if not todo:
            return

        threading.Thread(
            target=self._run,
            args=(todo, on_done),
            name='plugin-activation',
            daemon=True
        ).start()

    @_check_types.do
    def _run(
        self,
        containers: list[_container.PluginContainer],
        on_done: Callable[[_container.PluginContainer], None]
    ) -> None:
        for container in containers:
            try:
                self._loader.activate(container)
            except Exception as err:
                # activate() only raises for a plugin it was not given by discover(); never let it end the thread.
                container.error = str(err)
                _logger.traceback(err, f'Activating plugin {container.plugin_id!r} failed')

            with self._lock:
                self._busy.discard(container.plugin_id)

            self._post(on_done, container)

    @_check_types.do
    def _on_worker_progress(self, message: str) -> None:
        self._post(self._progress, message)
