# © 2025-2026 Kevin G. Schlosser

"""``RegisterPlugin``: the first thing a plugin's ``__init__.py`` does. See PLUGIN_DESIGN.md."""

import uuid

from . import container as _container
from . import libraries as _libraries


# A plugin can span several categories: the category belongs to each plugin
# CLASS (``Plugin.plugin_type``) and a plugin's own ``plugin_type`` is the OR
# of its classes'. See PLUGIN_DESIGN.md.
PLUGIN_TYPE_MISC = 0x00
PLUGIN_TYPE_DATABASE = 0x01
PLUGIN_TYPE_SCRAPER = 0x02
PLUGIN_TYPE_3D = 0x04
PLUGIN_TYPE_SCHEMATIC = 0x08
PLUGIN_TYPE_PEGBOARD = 0x10
PLUGIN_TYPE_AI = 0x20
PLUGIN_TYPE_UI = 0x40
PLUGIN_TYPE_ALL = (
    PLUGIN_TYPE_DATABASE | PLUGIN_TYPE_SCRAPER | PLUGIN_TYPE_3D | PLUGIN_TYPE_SCHEMATIC |
    PLUGIN_TYPE_PEGBOARD | PLUGIN_TYPE_AI | PLUGIN_TYPE_UI
)


PLUGIN_TYPE_NAMES = {
    PLUGIN_TYPE_DATABASE: 'Database',
    PLUGIN_TYPE_SCRAPER: 'Scraper',
    PLUGIN_TYPE_3D: '3D',
    PLUGIN_TYPE_SCHEMATIC: 'Schematic',
    PLUGIN_TYPE_PEGBOARD: 'Pegboard',
    PLUGIN_TYPE_AI: 'AI',
    PLUGIN_TYPE_UI: 'UI'
}


def plugin_type_names(plugin_type: int) -> list[str]:
    """
    Return the labels of the categories in a ``plugin_type``, lowest bit first.

    :param plugin_type: ORed ``PLUGIN_TYPE_*`` bits.
    :type plugin_type: int

    :returns: The labels, or ``['General']`` for ``PLUGIN_TYPE_MISC``.
    :rtype: list[str]
    """

    names = [name for bit, name in PLUGIN_TYPE_NAMES.items() if plugin_type & bit]

    if not names:
        return ['General']

    return names


def normalise_plugin_id(value) -> str:
    """
    Return a plugin's id as the one canonical text.

    That text is a lower case, hyphenated GUID.

    :param value: The id to check, expected to be a GUID string.

    :returns: The canonical form.
    :rtype: str

    :raises TypeError: If *value* is not a string.
    :raises ValueError: If *value* is not a GUID, or is the all-zero GUID.
    """

    if not isinstance(value, str):
        raise TypeError(f'plugin_id must be a GUID string, not {value!r}')

    try:
        guid = uuid.UUID(value)
    except ValueError:
        raise ValueError(f'plugin_id {value!r} is not a GUID (make one with uuid.uuid4())') from None

    if guid.int == 0:
        raise ValueError('plugin_id must not be the all-zero GUID')

    return str(guid)


def get_plugins():
    """
    Return the registration data of every listed plugin, activated or not.

    :returns: The :class:`RegisterPlugin` instances.
    :rtype: list[:class:`RegisterPlugin`]
    """

    return [
        container.registration
        for container in _container.get_containers()
        if container.registration is not None
    ]


class _RegisterPluginMeta(type):
    """
    Turn ``RegisterPlugin(...)`` into the two-step handshake with the loader.

    Discovery (the plugin's data is not known yet): build the instance, hand it
    to the plugin's container and raise ``PluginRegistered``, so the rest of the
    module is not read -- nothing may be installed just to list a plugin.

    Activation (the data is already on the container): install the missing
    requirements and return the stored instance; the rest of the module loads.
    """

    def __call__(
        cls,
        *,
        plugin_id: str,
        name: str,
        version: str,
        author: str,
        description: str,
        plugin_type: int,
        license: str,
        url: str,
        support_url: str,
        icon: str | None = None,
        requirements: list | tuple = ()
    ):
        """
        Run the step of the handshake that fits the current load context.

        The arguments are those of :meth:`RegisterPlugin.__init__`. In an
        activation read only *name* and *plugin_id* are compared with the stored
        registration.

        :param plugin_id: The plugin's GUID.
        :type plugin_id: str

        :param name: The plugin's name.
        :type name: str

        :param version: The plugin's version.
        :type version: str

        :param author: Who wrote the plugin.
        :type author: str

        :param description: What the plugin does.
        :type description: str

        :param plugin_type: ORed ``PLUGIN_TYPE_*`` bits of the plugin's classes.
        :type plugin_type: int

        :param license: The plugin's license.
        :type license: str

        :param url: The plugin's web page.
        :type url: str

        :param support_url: Where to get support.
        :type support_url: str

        :param icon: The plugin's icon.
        :type icon: str | None

        :param requirements: :class:`~harness_designer.plugins.libraries.Requirement`
                             subclasses the plugin needs.
        :type requirements: list | tuple

        :returns: The stored registration (activation only; discovery never
                  returns).
        :rtype: :class:`RegisterPlugin`

        :raises RuntimeError: If no plugin is being loaded, the call is
                              repeated, the plugin was never discovered, or its
                              name or id changed between the two reads.
        :raises harness_designer.plugins.container.PluginRegistered:
            In a discovery read, to stop the module.
        """

        context = _container.current_context()

        if context is None:
            raise RuntimeError('RegisterPlugin() can only be called while a plugin is being loaded')

        container = context.container
        registration = container.registration

        if context.discovering:
            if registration is not None:
                raise RuntimeError('RegisterPlugin() was already called by this plugin')

            instance = super().__call__(
                plugin_id=plugin_id,
                name=name,
                version=version,
                author=author,
                description=description,
                plugin_type=plugin_type,
                license=license,
                url=url,
                support_url=support_url,
                icon=icon,
                requirements=requirements
            )
            container.registration = instance
            raise _container.PluginRegistered(name)

        if registration is None:
            raise RuntimeError('RegisterPlugin() was called for a plugin that was never discovered')

        if context.registered:
            raise RuntimeError('RegisterPlugin() was already called by this plugin')

        if name != registration.name:
            raise RuntimeError(
                f'the plugin was registered as {registration.name!r} and now calls itself {name!r}'
            )

        if normalise_plugin_id(plugin_id) != registration.plugin_id:
            raise RuntimeError(
                f'the plugin was registered with the id {registration.plugin_id} and now has {plugin_id!r}'
            )

        context.registered = True
        not_installed = _libraries.missing(registration.requirements)

        if not_installed:
            _libraries.ensure(registration.requirements, container.base_dir, context.progress)

        return registration


class RegisterPlugin(metaclass=_RegisterPluginMeta):
    """
    What a plugin says about itself; call it first in its ``__init__.py``.

    ``plugin_id`` is the plugin's identity: a GUID the author makes ONCE
    (``uuid.uuid4()``) and never changes. It, not the folder name, is what the
    application stores (which plugins are turned on, a plugin's settings, the
    plugins a project lists), so a plugin keeps its state when its folder is
    renamed or moved.

    The first time the plugin file is read the call stops the module (that read
    only gathers what the list of plugins shows); the second time, when the user
    has chosen the plugin, it installs ``requirements`` and the rest of the file
    loads. ``plugin_type`` is the ``PLUGIN_TYPE_*`` bits of every category the
    plugin's classes use, ORed together; it is what the list of plugins sorts
    by, and it has to match the plugin's classes.

    These are set during the second read:

    * plugin: The first constructed plugin class.
    * ui_menus: Menu bar items, from the ``ui_elements`` helper classes.
    * context_menus: Right-click menu items, likewise.
    * toolbar: The plugin's toolbar, likewise.
    * config_dialog: The plugin's settings page, likewise.
    """

    def __init__(
        self,
        *,
        plugin_id: str,
        name: str,
        version: str,
        author: str,
        description: str,
        plugin_type: int,
        license: str,
        url: str,
        support_url: str,
        icon: str | None = None,
        requirements: list | tuple = ()
    ):
        """
        Validate and store a plugin's registration data.

        :param plugin_id: The plugin's GUID.
        :type plugin_id: str

        :param name: The plugin's name.
        :type name: str

        :param version: The plugin's version.
        :type version: str

        :param author: Who wrote the plugin.
        :type author: str

        :param description: What the plugin does.
        :type description: str

        :param plugin_type: ORed ``PLUGIN_TYPE_*`` bits of the plugin's classes.
        :type plugin_type: int

        :param license: The plugin's license.
        :type license: str

        :param url: The plugin's web page.
        :type url: str

        :param support_url: Where to get support.
        :type support_url: str

        :param icon: The plugin's icon.
        :type icon: str | None

        :param requirements: :class:`~harness_designer.plugins.libraries.Requirement`
                             subclasses the plugin needs.
        :type requirements: list | tuple

        :raises TypeError: If ``plugin_type`` is not an integer, a requirement
                           is not a subclass of ``Requirement``, or
                           ``plugin_id`` is not a string.
        :raises ValueError: If ``plugin_type`` has unknown bits or ``plugin_id``
                            is not a usable GUID.
        """

        if not isinstance(plugin_type, int) or isinstance(plugin_type, bool):
            raise TypeError(f'plugin_type must be the PLUGIN_TYPE_* bits ORed together, not {plugin_type!r}')

        if plugin_type & ~PLUGIN_TYPE_ALL:
            raise ValueError(f'plugin_type {plugin_type:#x} has bits that are not a PLUGIN_TYPE_*')

        requirements = tuple(requirements)

        for requirement in requirements:
            if (
                not isinstance(requirement, type) or
                not issubclass(requirement, _libraries.Requirement) or
                requirement is _libraries.Requirement
            ):
                raise TypeError(f'requirements must be subclasses of Requirement, not {requirement!r}')

        self.plugin_id = normalise_plugin_id(plugin_id)
        self.name = name
        self.version = version
        self.author = author
        self.description = description
        self.plugin_type = plugin_type
        self.license = license
        self.url = url
        self.support_url = support_url
        self.icon = icon
        self.requirements = requirements

        self.config_dialog = None
        self.ui_menus = []
        self.context_menus = []
        self.toolbar = None
        self.plugin = None

    def clear_activation(self) -> None:
        """
        Forget everything filled in by an activation.

        A failed or retried activation starts from nothing.
        """

        self.config_dialog = None
        self.ui_menus = []
        self.context_menus = []
        self.toolbar = None
        self.plugin = None
