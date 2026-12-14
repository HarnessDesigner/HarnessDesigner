# © 2025-2026 Kevin G. Schlosser

"""The Claude AI plugin. See plugins/PLUGIN_DESIGN.md.

The Claude API client itself is the sibling package ``claude_ai`` (a library: the scraper's
assistant imports it directly); this folder is the plugin that makes Claude one of the AI backends
the application can use through ``plugins/ai``'s Job / Session contract.
"""

import harness_designer


class AnthropicRequirement(harness_designer.plugins.Requirement):
    """
    The ``anthropic`` library, at the version the application itself pins.
    """

    import_name = 'anthropic'
    package = 'anthropic==1.15.0'  # the version the application itself is built and tested with


harness_designer.plugins.RegisterPlugin(
    plugin_id='0b43ff18-d347-410e-adab-be0ba441ab03',  # this plugin's identity: made once, never changed
    name='Claude',
    version='1.0.0',
    author='Kevin G. Schlosser',
    description='Uses Anthropic\'s Claude, with your own Anthropic account and API key, as an AI backend.',
    plugin_type=harness_designer.plugins.PLUGIN_TYPE_AI,
    license='Same as Harness Designer',
    url='https://www.anthropic.com/claude',
    support_url='https://console.anthropic.com/settings/keys',
    requirements=[AnthropicRequirement]
)


# Imported below RegisterPlugin on purpose: the first read of this file stops at the call above.
from . import adapter as _adapter
from . import settings_page as _settings_page


ClaudePlugin = _adapter.ClaudePlugin

harness_designer.plugins.PluginSettingsPage('Claude', _settings_page.ClaudeSettingsPage)
