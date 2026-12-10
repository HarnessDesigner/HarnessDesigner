# © 2025-2026 Kevin G. Schlosser

"""Finds plugin folders and reads their ``__init__.py`` twice. See PLUGIN_DESIGN.md.

* :meth:`PluginLoader.discover` reads each plugin up to its ``RegisterPlugin(...)``
  call, which stops the module. That gives the list of plugins a user can pick
  from, and installs nothing.
* :meth:`PluginLoader.activate` reads the chosen plugin again; this time the rest
  of the file loads (its missing libraries are installed first) and the plugin
  classes are constructed.

Two places are walked: the application's own ``plugins/plugins/`` (trusted;
imported by its dotted name) and ``<appdata>/plugins/`` (user-added; the
``__init__.py`` is loaded by path). Nothing here imports Qt. Run ``activate`` on
a worker thread: installing a library takes seconds to minutes.
"""

from collections.abc import Callable

import ast
import importlib
import importlib.util
import os
import sys

from . import container as _container
from .. import check_types as _check_types
from .. import logger as _logger
from ..utils import paths as _paths


PLUGINS_DIR_NAME = 'plugins'
USER_MODULE_PREFIX = 'harness_designer_plugin_'
BUNDLED_PACKAGE = 'harness_designer.plugins.plugins'


@_check_types.do
def bundled_plugins_dir() -> str:
    """The folder of plugins that ship inside the application."""

    return os.path.join(os.path.dirname(os.path.abspath(__file__)), PLUGINS_DIR_NAME)


@_check_types.do
def user_plugins_dir() -> str:
    """The folder user-added plugins live in, ``<appdata>/plugins`` (created if needed)."""

    path = os.path.join(_paths.get_appdata(), PLUGINS_DIR_NAME)
    os.makedirs(path, exist_ok=True)
    return path


@_check_types.do
def _declares_plugin(entry: str) -> bool:
    """``True`` if the file has a top-level ``RegisterPlugin(...)`` statement, found by parsing it (nothing is run).

    A folder that does not is not a plugin (an ordinary package that happens to sit in a plugins
    folder): it is left alone instead of being imported, which would run all of its code. A file that
    does not parse counts as a plugin, so that importing it reports the syntax error.
    """

    try:
        with open(entry, 'rb') as f:
            tree = ast.parse(f.read(), entry)
    except SyntaxError:
        return True

    for node in tree.body:
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            continue

        func = node.value.func

        if isinstance(func, ast.Name) and func.id == 'RegisterPlugin':
            return True

        if isinstance(func, ast.Attribute) and func.attr == 'RegisterPlugin':
            return True

    return False


class PluginLoader:
    """Discovers and activates plugins. Neither ever raises for a broken plugin: ``container.error`` is set instead.

    :param user_dir: Folder with user plugins; default :func:`user_plugins_dir`.
    :param bundled_dir: Folder with the application's own plugins; default :func:`bundled_plugins_dir`.
    :param progress: Called with a short status line when an install starts (on the activating thread).
    """

    @_check_types.do
    def __init__(
        self,
        *,
        user_dir: str | None = None,
        bundled_dir: str | None = None,
        progress: Callable[[str], None] | None = None
    ):
        self.user_dir = ''
        self.bundled_dir = ''
        self._progress = progress

        if user_dir is None:
            self.user_dir = user_plugins_dir()
        else:
            self.user_dir = user_dir

        if bundled_dir is None:
            self.bundled_dir = bundled_plugins_dir()
        else:
            self.bundled_dir = bundled_dir

    @_check_types.do
    def discover(self) -> list[_container.PluginContainer]:
        """Read every plugin folder up to its ``RegisterPlugin`` call, the application's own first.

        Plugins that registered are listed (``get_containers()``); the ones that
        failed are returned too, with ``error`` set, but are not listed. Safe to
        call again: a plugin that is already listed comes back as it is.
        """

        results = []

        for trusted, directory in ((True, self.bundled_dir), (False, self.user_dir)):
            for folder in self._folders(directory):
                results.append(self.discover_folder(folder, trusted=trusted))

        return results

    @_check_types.do
    def discover_folder(self, folder: str, *, trusted: bool) -> _container.PluginContainer:
        """Discover one plugin. ``trusted`` = part of the application (imported by dotted name)."""

        folder_name = os.path.basename(os.path.normpath(folder))
        base_dir = os.path.abspath(folder)

        for listed in _container.get_containers():
            if listed.base_dir == base_dir:
                return listed

        if trusted:
            module_name = BUNDLED_PACKAGE + '.' + folder_name
        else:
            module_name = USER_MODULE_PREFIX + folder_name

        container = _container.PluginContainer(
            folder=folder_name,
            module_name=module_name,
            base_dir=base_dir,
            trusted=trusted
        )

        try:
            self._discover(container)
        except Exception as err:
            container.error = str(err)
            _logger.traceback(err, f'Plugin in {base_dir!r} failed to register')
            return container

        _container.add_to_registry(container)
        return container

    @_check_types.do
    def activate(self, container: _container.PluginContainer) -> _container.PluginContainer:
        """Read a discovered plugin a second time: install its libraries, load the rest of its file, construct its classes.

        Does nothing for a plugin that is already active. On failure ``container.error`` says why, the plugin's
        modules are dropped and the plugin stays listed (it can be activated again).
        """

        if container.registration is None or _container.get_container(container.plugin_id) is not container:
            raise ValueError(f'{container.plugin_id!r} was not discovered by a loader')

        if container.active:
            return container

        container.error = None
        container.registration.clear_activation()

        try:
            self._activate(container)
        except Exception as err:
            container.error = str(err)
            container.classes.clear()
            container.instances.clear()
            container.registration.clear_activation()
            container.module = None
            self._forget_modules(container.module_name)
            _logger.traceback(err, f'Plugin {container.plugin_id!r} failed to load')

        return container

    @_check_types.do
    def _discover(self, container: _container.PluginContainer) -> None:
        self._check_loadable(container)

        try:
            with _container.loading(container, discovering=True):
                self._read_module(container)
        except _container.PluginRegistered:
            pass
        else:
            raise _container.PluginLoadError('it never called RegisterPlugin()')
        finally:
            # Only the plugin's data is wanted; the second read starts from nothing.
            self._forget_modules(container.module_name)

        if container.registration is None:
            raise _container.PluginLoadError('it never called RegisterPlugin()')

        # The application's own plugins are read first, so a user plugin that copies one's id is the one refused.
        other = _container.get_container(container.plugin_id)

        if other is not None:
            raise _container.PluginLoadError(
                f'its plugin id {container.plugin_id} is already used by the plugin in {other.base_dir!r}'
            )

        name = container.registration.name

        for other in _container.get_containers():
            if other.registration.name == name:
                raise _container.PluginLoadError(f'the plugin name {name!r} is already used by {other.plugin_id!r}')

    @_check_types.do
    def _activate(self, container: _container.PluginContainer) -> None:
        self._check_loadable(container)

        with _container.loading(container, discovering=False, progress=self._progress) as context:
            container.module = self._read_module(container)

        if not context.registered:
            raise _container.PluginLoadError('it did not call RegisterPlugin() when it was loaded')

        if not container.classes:
            raise _container.PluginLoadError('it defines no plugin class after RegisterPlugin()')

        declared = container.plugin_type
        used = container.classes_plugin_type

        if declared != used:
            raise _container.PluginLoadError(
                f'RegisterPlugin(plugin_type={declared:#x}) does not match its classes, which use {used:#x}'
            )

        for cls in container.classes:
            try:
                container.instances.append(cls())
            except Exception as err:
                raise _container.PluginLoadError(f'{cls.__name__}() raised {err!r}') from err

        container.registration.plugin = container.instances[0]
        container.active = True

    @staticmethod
    @_check_types.do
    def _check_loadable(container: _container.PluginContainer) -> None:
        if not container.folder.isidentifier():
            raise _container.PluginLoadError('its folder name is not a valid Python name')

        if container.module_name in sys.modules:
            raise _container.PluginLoadError('its module name is already in use')

    @_check_types.do
    def _read_module(self, container: _container.PluginContainer):
        """Import the plugin's ``__init__.py`` (inside an open load context)."""

        if container.trusted:
            return importlib.import_module(container.module_name)

        entry = os.path.join(container.base_dir, '__init__.py')

        # The folder is the module's search path, so ``from . import helper``
        # inside the plugin finds the files next to ``__init__.py``.
        spec = importlib.util.spec_from_file_location(
            container.module_name,
            entry,
            submodule_search_locations=[container.base_dir]
        )

        if spec is None or spec.loader is None:
            raise _container.PluginLoadError('its __init__.py cannot be imported')

        module = importlib.util.module_from_spec(spec)
        sys.modules[container.module_name] = module
        spec.loader.exec_module(module)
        return module

    @staticmethod
    @_check_types.do
    def _forget_modules(module_name: str) -> None:
        """Remove a plugin's module and its submodules, so the next read starts clean."""

        prefix = module_name + '.'

        for name in list(sys.modules):
            if name == module_name or name.startswith(prefix):
                del sys.modules[name]

    @staticmethod
    @_check_types.do
    def _folders(directory: str) -> list[str]:
        """The sub-directories of ``directory`` that hold an ``__init__.py`` (``_`` and ``.`` names are skipped)."""

        found = []

        if not os.path.isdir(directory):
            return found

        for name in sorted(os.listdir(directory)):
            if name.startswith('_') or name.startswith('.'):
                continue

            path = os.path.join(directory, name)
            entry = os.path.join(path, '__init__.py')

            if os.path.isfile(entry) and _declares_plugin(entry):
                found.append(path)

        return found
