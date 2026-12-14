# © 2025-2026 Kevin G. Schlosser

"""A plugin's own settings, kept in the application's Config database. See PLUGIN_DESIGN.md.

``Config.plugins.settings`` is one dict: plugin id -> that plugin's settings (a dict of plain JSON
values). Never put a secret here (an API key): those belong in the system credential store, the way
``plugins/plugins/claude_plugin`` and ``gemini_plugin`` keep theirs.
"""

from typing import Any

from .. import check_types as _check_types
from .. import config as _config


@_check_types.do
def load_settings(plugin_id: str) -> dict[str, Any]:
    """
    Return a copy of the settings saved for a plugin.

    :param plugin_id: The plugin's GUID.
    :type plugin_id: str

    :returns: The settings, empty if the plugin never saved any.
    :rtype: dict[str, Any]
    """

    return dict(_config.Config.plugins.settings.get(plugin_id, {}))


@_check_types.do
def save_settings(plugin_id: str, values: dict[str, Any]) -> None:
    """
    Replace the settings saved for a plugin.

    A new dictionary is assigned to the config value, because changing the
    stored one in place would not be written to the database.

    :param plugin_id: The plugin's GUID.
    :type plugin_id: str

    :param values: The settings, plain JSON values only. Never a secret.
    :type values: dict[str, Any]
    """

    # A new dict is assigned: changing the stored one in place would not be written to the database.
    everyone = dict(_config.Config.plugins.settings)
    everyone[plugin_id] = dict(values)
    _config.Config.plugins.settings = everyone
