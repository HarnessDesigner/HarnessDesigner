# © 2025-2026 Kevin G. Schlosser

"""The Gemini AI plugin: Google's Gemini as an AI backend, with the user's own Google AI key. See plugins/PLUGIN_DESIGN.md."""

import harness_designer

from .settings import PLUGIN_ID  # the plugin's identity (a GUID): the settings are saved under it too


class GenAIRequirement(harness_designer.plugins.Requirement):
    """
    The ``google-genai`` library, at least the version the plugin was written
    for.
    """

    import_name = 'google.genai'
    package = 'google-genai>=3.6.1'  # the version this plugin was written against


harness_designer.plugins.RegisterPlugin(
    plugin_id=PLUGIN_ID,
    name='Gemini',
    version='1.0.0',
    author='Kevin G. Schlosser',
    description='Uses Google\'s Gemini, with your own Google AI account and API key (it has a free tier), as an AI backend.',
    plugin_type=harness_designer.plugins.PLUGIN_TYPE_AI,
    license='Same as Harness Designer',
    url='https://ai.google.dev/',
    support_url='https://aistudio.google.com/apikey',
    requirements=[GenAIRequirement]
)


# Imported below RegisterPlugin on purpose: the first read of this file stops at the call above, and
# these import the SDK that the requirement above installs.
from . import adapter as _adapter
from . import settings_page as _settings_page


GeminiPlugin = _adapter.GeminiPlugin

harness_designer.plugins.PluginSettingsPage('Gemini', _settings_page.GeminiSettingsPage)
