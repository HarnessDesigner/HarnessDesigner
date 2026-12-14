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
    """
    List the plugins, keep the enabled choice and activate in the background.

    * failed: Containers of the plugins whose registration could not be read.
              They are not listed, and the dialog shows them with the reason.
    """

    @_check_types.do
    def __init__(self, post: Callable, progress: Callable[[str], None]):
        """
        Create the manager and its loader.

        :param post: ``post(func, *args)`` runs ``func`` on the GUI thread.
        :type post: Callable

        :param progress: Called on the GUI thread with a status line while a
                         library is installed.
        :type progress: Callable[[str], None]
        """

        self._post = post
        self._progress = progress
        self._loader = _loader.PluginLoader(progress=self._on_worker_progress)
        self._lock = threading.Lock()
        self._busy: set[str] = set()

        # Plugins whose registration could not be read: not listed, shown in the dialog with the reason.
        self.failed: list[_container.PluginContainer] = []

    @_check_types.do
    def discover(self) -> list[_container.PluginContainer]:
        """
        Read every plugin up to its ``RegisterPlugin`` call.

        Nothing is installed. Settings saved under folder names are re-keyed to
        plugin ids, and the plugins that are on by default are turned on the
        first time.

        :returns: The listed plugins.
        :rtype: list[:class:`~harness_designer.plugins.container.PluginContainer`]
        """

        results = self._loader.discover()
        self.failed = [container for container in results if not container.ok]
        self._migrate_folder_ids()
        self._enable_defaults()

        return self.containers()

    @_check_types.do
    def _enable_defaults(self) -> None:
        """
        Turn on the plugins that are on by default, each the first time it is
        found.

        A plugin the user has turned off since stays off; the ones already
        handled are remembered in ``Config.plugins.defaults_applied``.
        """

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
        """
        Re-key saved plugin data from folder names to plugin GUIDs.

        Plugins used to be known by their folder name. What is saved under a
        folder name (the list of plugins turned on, and each plugin's settings)
        is moved to the plugin's GUID. A folder name that two listed plugins
        share is ambiguous and is left alone.
        """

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
        """
        Return the listed plugins.

        :param active: ``True`` or ``False`` keeps only the activated or not
                       activated ones; ``None`` keeps both.
        :type active: bool | None

        :returns: The matching containers.
        :rtype: list[:class:`~harness_designer.plugins.container.PluginContainer`]
        """

        return _container.get_containers(active=active)

    @_check_types.do
    def enabled(self) -> list[str]:
        """
        Return the plugins the user turned on.

        :returns: The ``plugin_id`` of each, from ``Config.plugins.enabled``.
        :rtype: list[str]
        """

        return list(_config.Config.plugins.enabled)

    @_check_types.do
    def set_enabled(self, plugin_ids: list[str]) -> None:
        """
        Save which plugins are turned on.

        :param plugin_ids: Ids of the plugins that are on.
        :type plugin_ids: list[str]
        """

        _config.Config.plugins.enabled = list(plugin_ids)

    @_check_types.do
    def enabled_containers(self) -> list[_container.PluginContainer]:
        """
        Return the listed plugins that are turned on.

        :returns: Their containers.
        :rtype: list[:class:`~harness_designer.plugins.container.PluginContainer`]
        """

        enabled = self.enabled()

        return [container for container in self.containers() if container.plugin_id in enabled]

    @_check_types.do
    def activate(
        self,
        containers: list[_container.PluginContainer],
        on_done: Callable[[_container.PluginContainer], None]
    ) -> None:
        """
        Activate plugins one after another on a worker thread.

        Plugins that are active already, or are being activated now, are
        skipped. The call returns at once.

        :param containers: The plugins to activate.
        :type containers: list[:class:`~harness_designer.plugins.container.PluginContainer`]

        :param on_done: Called on the GUI thread for each plugin when it has
                        finished; the container's ``error`` says whether it
                        worked.
        :type on_done: Callable[[:class:`~harness_designer.plugins.container.PluginContainer`], None]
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
        """
        Worker thread body that activates the plugins in turn.

        No exception is allowed to end the thread.

        :param containers: The plugins to activate.
        :type containers: list[:class:`~harness_designer.plugins.container.PluginContainer`]

        :param on_done: Posted to the GUI thread once per finished plugin.
        :type on_done: Callable[[:class:`~harness_designer.plugins.container.PluginContainer`], None]
        """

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
        """
        Forward a status line from the worker thread to the GUI thread.

        :param message: The status line.
        :type message: str
        """

        self._post(self._progress, message)
