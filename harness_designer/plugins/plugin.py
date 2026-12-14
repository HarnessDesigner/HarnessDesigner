# © 2025-2026 Kevin G. Schlosser

"""``Plugin`` and the category mixins. See PLUGIN_DESIGN.md.

A plugin class always derives from ``Plugin`` and, for each category it
belongs to, from that category's mixin (``AIPlugin``, ``DatabasePlugin``,
``ScraperPlugin``, ``UIPlugin``); the mixins are optional and stack, so a plugin
that spans categories lists several::

    class MyScraper(harness_designer.plugins.Plugin,
                    harness_designer.plugins.ScraperPlugin,
                    harness_designer.plugins.DatabasePlugin):
        ...

The plugin module calls ``RegisterPlugin(...)`` first and defines its classes
below it; the loader adds every class that derives from ``Plugin`` to the
plugin's ``PluginContainer``. The ``PLUGIN_TYPE_*`` bits ORed into
``RegisterPlugin(plugin_type=...)`` must be the ones the classes' mixins carry.
"""

from . import container as _container
from . import register as _register
from .ai import base as _ai_base
from .scraper import base as _scraper_base


class Plugin:
    """
    Base of every plugin class; subclass it plus any category mixins that apply.

    ``plugin_type`` of a subclass is the OR of the ``plugin_type`` of every
    mixin in its bases (a mixin declares its own bit; ``Plugin`` itself is
    ``PLUGIN_TYPE_MISC``). A mixin on its own is not a plugin class: only a
    class that derives from ``Plugin`` is reported to the loader.
    """

    plugin_type = _register.PLUGIN_TYPE_MISC

    def __init_subclass__(cls, **kwargs):
        """
        Work out a new subclass's ``plugin_type`` and report it to the loader.

        :param kwargs: Class keyword arguments, passed on to ``super()``.

        :raises RuntimeError: If the class belongs to a plugin being loaded and
                              is defined before ``RegisterPlugin()`` was called.
        """

        super().__init_subclass__(**kwargs)

        bits = 0

        for base in cls.__mro__:
            bits |= base.__dict__.get('plugin_type', 0)

        cls.plugin_type = bits
        _container.class_defined(cls)


class AIPlugin(_ai_base.AIBase):
    """
    Mixin: the plugin provides an AI backend.

    It is :class:`~harness_designer.plugins.ai.base.AIBase` with the
    ``PLUGIN_TYPE_AI`` bit.
    """

    plugin_type = _register.PLUGIN_TYPE_AI


class DatabasePlugin:
    """
    Mixin: the plugin provides a database.
    """

    plugin_type = _register.PLUGIN_TYPE_DATABASE


class ScraperPlugin(_scraper_base.ScraperBase):
    """
    Mixin: the plugin provides a source of part data.

    It is :class:`~harness_designer.plugins.scraper.base.ScraperBase` with the
    ``PLUGIN_TYPE_SCRAPER`` bit.
    """

    plugin_type = _register.PLUGIN_TYPE_SCRAPER


class UIPlugin:
    """
    Mixin: the plugin adds UI.
    """

    plugin_type = _register.PLUGIN_TYPE_UI
