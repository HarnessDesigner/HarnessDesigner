# © 2025-2026 Kevin G. Schlosser

"""``PluginContainer`` (a plugin's registration data married to its classes), the load context and the registry.

See PLUGIN_DESIGN.md. A plugin's ``__init__.py`` is read twice:

* **discovery** -- ``RegisterPlugin(...)`` stores its data on the plugin's
  container and raises :class:`PluginRegistered`, which stops the module right
  there. Nothing below it runs and nothing is installed; this is what feeds
  the list of plugins a user picks from.
* **activation** -- ``RegisterPlugin(...)`` finds the data already on the
  container, so it raises nothing: it installs the missing requirements and
  returns the stored instance, and the rest of the module loads.

While the loader reads a plugin it opens a *load context* (:func:`loading`);
``RegisterPlugin`` and ``Plugin.__init_subclass__`` only act inside it, on the
container the loader made for the plugin being read. This module must not
import ``register`` (``register`` imports this one).
"""

from collections.abc import Callable
from types import ModuleType

import contextlib
import threading

from .. import check_types as _check_types


class PluginLoadError(Exception):
    """
    A plugin could not be loaded.

    The message is fit to show the user.
    """


class PluginRegistered(Exception):
    """
    Stop a plugin module from being read any further.

    Raised by the first ``RegisterPlugin(...)`` call of a plugin, the one made
    during discovery, so that nothing below that call runs.
    """


class PluginContainer:
    """
    One plugin: its registration data and every ``Plugin`` class it defines.

    ``registration`` is set by discovery. ``classes``, ``instances`` and
    ``module`` are filled by activation, after which ``active`` is ``True``.

    ``folder`` is the plugin's folder name and only names the module; the
    plugin's identity is :attr:`plugin_id`, the GUID in its ``RegisterPlugin``
    call. A plugin whose registration could not be read has no GUID, so its
    ``plugin_id`` is its folder name until it registers.

    * folder: Name of the plugin's folder.
    * module_name: Dotted name the plugin module is imported as.
    * base_dir: The plugin's folder on disk.
    * trusted: ``True`` for a plugin that ships with the application.
    * registration: The plugin's ``RegisterPlugin`` instance, ``None`` until it
                    has registered.
    * classes: The ``Plugin`` subclasses the plugin defined.
    * instances: One instance of each of those classes, made at activation.
    * module: The imported plugin module, ``None`` until activation.
    * error: Reason the last discovery or activation failed, otherwise ``None``.
    * active: Whether the plugin has been activated.
    """

    @_check_types.do
    def __init__(self, *, folder: str, module_name: str, base_dir: str, trusted: bool):
        """
        Create the container for a plugin that has not been read yet.

        :param folder: Name of the plugin's folder.
        :type folder: str

        :param module_name: Dotted name the plugin module is imported as.
        :type module_name: str

        :param base_dir: The plugin's folder on disk.
        :type base_dir: str

        :param trusted: Whether the plugin ships with the application.
        :type trusted: bool
        """

        self.folder = folder
        self.module_name = module_name
        self.base_dir = base_dir
        self.trusted = trusted
        self.registration = None  # the plugin's RegisterPlugin instance
        self.classes: list[type] = []
        self.instances: list = []
        self.module: ModuleType | None = None
        self.error: str | None = None
        self.active = False

    @property
    def plugin_id(self) -> str:
        """
        The plugin's identity.

        :returns: The GUID as canonical text, or the folder name while the
                  plugin has not registered.
        :rtype: str
        """

        if self.registration is None:
            return self.folder

        return self.registration.plugin_id

    @property
    def ok(self) -> bool:
        """
        Whether the plugin registered and has no recorded error.

        :returns: ``True`` when the plugin is usable.
        :rtype: bool
        """

        return self.error is None and self.registration is not None

    @property
    def plugin_type(self) -> int:
        """
        The categories the plugin declared in ``RegisterPlugin``.

        They are known from discovery on, so the list of plugins can be sorted
        by them. Activation checks that the plugin's classes use exactly these
        categories.

        :returns: ORed ``PLUGIN_TYPE_*`` bits, ``0`` if the plugin has not
                  registered.
        :rtype: int
        """

        if self.registration is None:
            return 0

        return self.registration.plugin_type

    @property
    def classes_plugin_type(self) -> int:
        """
        The categories of the classes the plugin defined.

        :returns: ORed ``PLUGIN_TYPE_*`` bits of every class in ``classes``,
                  ``0`` until the plugin is activated.
        :rtype: int
        """

        bits = 0

        for cls in self.classes:
            bits |= cls.plugin_type

        return bits

    @_check_types.do
    def classes_of(self, category: type) -> list[type]:
        """
        Return the container's classes that belong to a category.

        :param category: Class to filter by, such as ``AIPlugin``.
        :type category: type

        :returns: The classes that are subclasses of *category*.
        :rtype: list[type]
        """

        return [cls for cls in self.classes if issubclass(cls, category)]


class _LoadContext:
    """
    State of the plugin module that is being read right now.

    * container: The :class:`PluginContainer` of the plugin being read.
    * discovering: ``True`` for a discovery read, ``False`` for activation.
    * progress: Callback for status lines while libraries install, or ``None``.
    * registered: Activation only; set once the plugin's ``RegisterPlugin`` call
                  went through.
    """

    def __init__(
        self,
        container: PluginContainer,
        discovering: bool,
        progress: Callable[[str], None] | None
    ):
        """
        Record what is being read and how.

        :param container: Container of the plugin being read.
        :type container: :class:`PluginContainer`

        :param discovering: ``True`` for a discovery read, ``False`` for
                            activation.
        :type discovering: bool

        :param progress: Called with a status line while libraries are
                         installed.
        :type progress: Callable[[str], None] | None
        """

        self.container = container
        self.discovering = discovering
        self.progress = progress
        # Activation only: set once the plugin's RegisterPlugin() call went through.
        self.registered = False


# ``_context`` is one module-level slot, so one plugin is read at a time.
_load_lock = threading.Lock()
_context: _LoadContext | None = None

_registry: dict[str, PluginContainer] = {}


@contextlib.contextmanager
@_check_types.do
def loading(
    container: PluginContainer,
    *,
    discovering: bool,
    progress: Callable[[str], None] | None = None
):
    """
    Open the load context while a plugin module is read.

    There is a single module-level context slot, guarded by a lock, so only one
    plugin is read at a time. The slot is cleared when the block ends, even if
    it raised.

    This is a context manager.

    :param container: Container of the plugin being read.
    :type container: :class:`PluginContainer`

    :param discovering: ``True`` for a discovery read, ``False`` for activation.
    :type discovering: bool

    :param progress: Called with a status line while libraries are installed.
    :type progress: Callable[[str], None] | None

    :returns: A context manager that yields the :class:`_LoadContext`.
    :rtype: Iterator[_LoadContext]
    """

    global _context

    with _load_lock:
        _context = _LoadContext(container, discovering, progress)

        try:
            yield _context
        finally:
            _context = None


def current_context() -> _LoadContext | None:
    """
    Return the open load context.

    :returns: The context, or ``None`` when no plugin is being read.
    :rtype: :class:`_LoadContext` | None
    """

    return _context


@_check_types.do
def class_defined(cls: type) -> None:
    """
    Add a plugin's own class to its container.

    Called by ``Plugin.__init_subclass__`` for every subclass. It does nothing
    outside a load context, for classes whose name starts with ``_``, and for
    classes that do not come from the plugin's module or its submodules, such as
    ones the plugin merely imports.

    :param cls: The class that was just defined.
    :type cls: type

    :raises RuntimeError: If the class is defined before ``RegisterPlugin()``
                          was called.
    """

    context = _context

    if context is None:
        return

    if cls.__name__.startswith('_'):
        return

    container = context.container
    module_name = cls.__module__

    # A class the plugin merely imports (or one an app module defines while the
    # plugin pulls it in for the first time) is not the plugin's.
    if module_name != container.module_name and not module_name.startswith(container.module_name + '.'):
        return

    if container.registration is None:
        raise RuntimeError(f'{cls.__name__} is defined before RegisterPlugin() was called')

    container.classes.append(cls)


@_check_types.do
def add_to_registry(container: PluginContainer) -> None:
    """
    List a discovered plugin so the application can offer it.

    A discovered plugin is one whose ``RegisterPlugin`` data was read. It is
    stored under its plugin id.

    :param container: Container of the discovered plugin.
    :type container: :class:`PluginContainer`
    """

    _registry[container.plugin_id] = container


@_check_types.do
def get_container(plugin_id: str) -> PluginContainer | None:
    """
    Return the listed plugin with a given id.

    :param plugin_id: The plugin's id.
    :type plugin_id: str

    :returns: Its container, or ``None`` when no listed plugin has that id.
    :rtype: :class:`PluginContainer` | None
    """

    return _registry.get(plugin_id)


@_check_types.do
def get_containers(plugin_type: int = 0, *, active: bool | None = None) -> list[PluginContainer]:
    """
    Return the listed plugins, optionally filtered.

    :param plugin_type: Only plugins that declared at least one of these
                        categories (any ``PLUGIN_TYPE_*`` bits ORed); ``0``
                        means all.
    :type plugin_type: int

    :param active: ``True`` or ``False`` keeps only activated or not activated
                   plugins; ``None`` keeps both.
    :type active: bool | None

    :returns: The matching containers.
    :rtype: list[PluginContainer]
    """

    found = []

    for container in _registry.values():
        if active is not None and container.active != active:
            continue

        if plugin_type and not container.plugin_type & plugin_type:
            continue

        found.append(container)

    return found
