# © 2025-2026 Kevin G. Schlosser

"""The parts providers that are loaded right now."""

from ... import check_types as _check_types
from .. import container as _container
from .. import register as _register
from . import base as _base


@_check_types.do
def active_providers() -> list[_base.ScraperBase]:
    """Every provider of every active parts plugin, sorted by name."""
    providers = [instance
                 for plugin in _container.get_containers(_register.PLUGIN_TYPE_SCRAPER, active=True)
                 for instance in plugin.instances if isinstance(instance, _base.ScraperBase)]

    return sorted(providers, key=lambda provider: provider.name.lower())


@_check_types.do
def provider_for_url(url: str) -> _base.ScraperBase | None:
    for provider in active_providers():
        if provider.handles_url(url):
            return provider

    return None
