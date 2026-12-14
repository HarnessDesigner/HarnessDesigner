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
    """
    Return the folder of plugins that ship inside the application.

    :returns: Path of ``plugins/plugins`` next to this module.
    :rtype: str
    """

    return os.path.join(os.path.dirname(os.path.abspath(__file__)), PLUGINS_DIR_NAME)


@_check_types.do
def user_plugins_dir() -> str:
    """
    Return the folder that user-added plugins live in.

    The folder is created if needed.

    :returns: Path of ``<appdata>/plugins``.
    :rtype: str
    """

    path = os.path.join(_paths.get_appdata(), PLUGINS_DIR_NAME)
    os.makedirs(path, exist_ok=True)
    return path


@_check_types.do
def _declares_plugin(entry: str) -> bool:
    """
    Whether a file has a top-level ``RegisterPlugin(...)`` statement.

    The answer is found by parsing the file; nothing is run. A folder whose file
    has no such statement is not a plugin (an ordinary package that happens to
    sit in a plugins folder): it is left alone instead of being imported, which
    would run all of its code. A file that does not parse counts as a plugin, so
    that importing it reports the syntax error.

    :param entry: Path of the folder's ``__init__.py``.
    :type entry: str

    :returns: ``True`` if the file should be treated as a plugin.
    :rtype: bool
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
    """
    Discover and activate plugins.

    Neither operation raises for a broken plugin: ``container.error`` is set
    instead.

    * user_dir: Folder with user plugins.
    * bundled_dir: Folder with the application's own plugins.
    """

    @_check_types.do
    def __init__(
        self,
        *,
        user_dir: str | None = None,
        bundled_dir: str | None = None,
        progress: Callable[[str], None] | None = None
    ):
        """
        Set which folders are searched for plugins.

        :param user_dir: Folder with user plugins; default
                         :func:`user_plugins_dir`.
        :type user_dir: str | None

        :param bundled_dir: Folder with the application's own plugins; default
                            :func:`bundled_plugins_dir`.
        :type bundled_dir: str | None

        :param progress: Called with a short status line when an install starts,
                         on the thread that is activating.
        :type progress: Callable[[str], None] | None
        """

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
        """
        Read every plugin folder up to its ``RegisterPlugin`` call.

        The application's own plugins are read first. Plugins that registered
        are listed (see
        :func:`~harness_designer.plugins.container.get_containers`); the ones
        that failed are returned too, with ``error`` set, but are not listed. It
        is safe to call again: a plugin that is already listed comes back as it
        is.

        :returns: One container per plugin folder found.
        :rtype: list[:class:`~harness_designer.plugins.container.PluginContainer`]
        """

        results = []

        for trusted, directory in ((True, self.bundled_dir), (False, self.user_dir)):
            for folder in self._folders(directory):
                results.append(self.discover_folder(folder, trusted=trusted))

        return results

    @_check_types.do
    def discover_folder(self, folder: str, *, trusted: bool) -> _container.PluginContainer:
        """
        Discover one plugin.

        A plugin that is already listed is recognised by its folder path and
        returned unchanged. Otherwise the plugin is read up to its
        ``RegisterPlugin`` call and, if that works, listed.

        :param folder: The plugin's folder.
        :type folder: str

        :param trusted: Whether the plugin is part of the application, in which
                        case it is imported by its dotted name.
        :type trusted: bool

        :returns: The plugin's container; ``error`` says why when discovery
                  failed.
        :rtype: :class:`~harness_designer.plugins.container.PluginContainer`
        """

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
        """
        Read a discovered plugin a second time and construct its classes.

        Its missing libraries are installed, the rest of its file is loaded and
        its classes are instantiated. It does nothing for a plugin that is
        already active. On failure ``container.error`` says why, the plugin's
        modules are dropped and the plugin stays listed, so it can be activated
        again.

        :param container: A container this loader's discovery listed.
        :type container: :class:`~harness_designer.plugins.container.PluginContainer`

        :returns: The same container.
        :rtype: :class:`~harness_designer.plugins.container.PluginContainer`

        :raises ValueError: If the plugin was not discovered by a loader.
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
        """
        Read a plugin up to its ``RegisterPlugin`` call and check its identity.

        The half-read module is dropped from ``sys.modules`` afterwards. The
        application's own plugins are read first, so a user plugin that copies
        the id of one of them is the one refused.

        :param container: Container of the plugin to read.
        :type container: :class:`~harness_designer.plugins.container.PluginContainer`

        :raises harness_designer.plugins.container.PluginLoadError:
            If the folder cannot be loaded, ``RegisterPlugin()`` was never
            called, or the plugin's id or name is already used by another listed
            plugin.
        """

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
        """
        Load the whole plugin module and construct its classes.

        The first constructed class becomes ``registration.plugin`` and the
        container is marked active.

        :param container: Container of the plugin to activate.
        :type container: :class:`~harness_designer.plugins.container.PluginContainer`

        :raises harness_designer.plugins.container.PluginLoadError:
            If the folder cannot be loaded, ``RegisterPlugin()`` is not called,
            no plugin class is defined, the declared ``plugin_type`` differs
            from the categories of the classes, or a class raises while being
            constructed.
        """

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
        """
        Refuse a plugin whose module cannot be imported under its name.

        :param container: Container of the plugin.
        :type container: :class:`~harness_designer.plugins.container.PluginContainer`

        :raises harness_designer.plugins.container.PluginLoadError:
            If the folder name is not a valid Python name, or the module name is
            already in ``sys.modules``.
        """

        if not container.folder.isidentifier():
            raise _container.PluginLoadError('its folder name is not a valid Python name')

        if container.module_name in sys.modules:
            raise _container.PluginLoadError('its module name is already in use')

    @_check_types.do
    def _read_module(self, container: _container.PluginContainer):
        """
        Import the plugin's ``__init__.py``.

        Call this inside an open load context. A trusted plugin is imported by
        its dotted name; a user plugin is loaded from its path, with its folder
        as the module's search path so that ``from . import helper`` inside the
        plugin finds the files next to ``__init__.py``.

        :param container: Container of the plugin.
        :type container: :class:`~harness_designer.plugins.container.PluginContainer`

        :returns: The imported module.
        :rtype: :class:`~types.ModuleType`

        :raises harness_designer.plugins.container.PluginLoadError:
            If no import spec can be made for a user plugin's ``__init__.py``.
        """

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
        """
        Remove a plugin's module and submodules, so the next read starts clean.

        :param module_name: The plugin's module name.
        :type module_name: str
        """

        prefix = module_name + '.'

        for name in list(sys.modules):
            if name == module_name or name.startswith(prefix):
                del sys.modules[name]

    @staticmethod
    @_check_types.do
    def _folders(directory: str) -> list[str]:
        """
        Return the sub-directories of a folder that hold a plugin.

        A plugin folder has an ``__init__.py`` that calls ``RegisterPlugin``.
        Names that start with ``_`` or ``.`` are skipped.

        :param directory: Folder to search; it need not exist.
        :type directory: str

        :returns: Paths of the plugin folders, sorted by name.
        :rtype: list[str]
        """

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
