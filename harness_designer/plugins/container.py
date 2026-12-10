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
    """A plugin could not be loaded; the message is fit to show the user."""


class PluginRegistered(Exception):
    """Raised by the first ``RegisterPlugin(...)`` call of a plugin to stop its module being read any further."""


class PluginContainer:
    """One plugin: its registration data and every ``Plugin`` class it defines.

    ``registration`` is set by discovery. ``classes`` / ``instances`` / ``module``
    are filled by activation (``active`` is then ``True``). ``error`` is the
    reason the last discovery or activation failed, otherwise ``None``.

    ``folder`` is the plugin's folder name (it only names the module); the plugin's identity is
    :attr:`plugin_id`, the GUID in its ``RegisterPlugin`` call. A plugin whose registration could not be read has no
    GUID, so its ``plugin_id`` is its folder name until it registers.
    """

    @_check_types.do
    def __init__(self, *, folder: str, module_name: str, base_dir: str, trusted: bool):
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
        """The plugin's GUID (canonical text), or its folder name while it has not registered."""

        if self.registration is None:
            return self.folder

        return self.registration.plugin_id

    @property
    def ok(self) -> bool:
        return self.error is None and self.registration is not None

    @property
    def plugin_type(self) -> int:
        """The ``PLUGIN_TYPE_*`` bits the plugin declared in ``RegisterPlugin`` (``0`` if it has not registered).

        Known from discovery on, so the list of plugins can be sorted by it. Activation checks that the
        plugin's classes use exactly these categories.
        """

        if self.registration is None:
            return 0

        return self.registration.plugin_type

    @property
    def classes_plugin_type(self) -> int:
        """The OR of the categories of the classes the plugin defined (``0`` until it is activated)."""

        bits = 0

        for cls in self.classes:
            bits |= cls.plugin_type

        return bits

    @_check_types.do
    def classes_of(self, category: type) -> list[type]:
        """The container's classes that are a ``category`` (e.g. ``AIPlugin``)."""

        return [cls for cls in self.classes if issubclass(cls, category)]


class _LoadContext:

    def __init__(
        self,
        container: PluginContainer,
        discovering: bool,
        progress: Callable[[str], None] | None
    ):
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
    """Open the load context for ``container`` while its plugin module is read; yields the context."""

    global _context

    with _load_lock:
        _context = _LoadContext(container, discovering, progress)

        try:
            yield _context
        finally:
            _context = None


def current_context() -> _LoadContext | None:
    """The open load context, or ``None`` when no plugin is being read."""

    return _context


@_check_types.do
def class_defined(cls: type) -> None:
    """Called by ``Plugin.__init_subclass__`` for every subclass; adds the plugin's own to its container."""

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
    """List a discovered plugin (one whose ``RegisterPlugin`` data was read) so the application can offer it."""

    _registry[container.plugin_id] = container


@_check_types.do
def get_container(plugin_id: str) -> PluginContainer | None:
    return _registry.get(plugin_id)


@_check_types.do
def get_containers(plugin_type: int = 0, *, active: bool | None = None) -> list[PluginContainer]:
    """Every listed plugin.

    :param plugin_type: Only plugins that declared at least one of these categories (any ``PLUGIN_TYPE_*``
        bits ORed); ``0`` means all.
    :param active: ``True`` / ``False`` keeps only activated / not activated plugins; ``None`` keeps both.
    """

    found = []

    for container in _registry.values():
        if active is not None and container.active != active:
            continue

        if plugin_type and not container.plugin_type & plugin_type:
            continue

        found.append(container)

    return found
