# © 2025-2026 Kevin G. Schlosser

"""The plugin API. A plugin does ``import harness_designer`` and uses ``harness_designer.plugins.<name>``.

See PLUGIN_DESIGN.md.
"""

from . import container as _container
from . import libraries as _libraries
from . import loader as _loader
from . import manager as _manager
from . import plugin as _plugin
from . import register as _register
from . import scraper
from . import storage as _storage
from . import ui_elements as _ui_elements


PLUGIN_TYPE_MISC = _register.PLUGIN_TYPE_MISC
PLUGIN_TYPE_DATABASE = _register.PLUGIN_TYPE_DATABASE
PLUGIN_TYPE_SCRAPER = _register.PLUGIN_TYPE_SCRAPER
PLUGIN_TYPE_3D = _register.PLUGIN_TYPE_3D
PLUGIN_TYPE_SCHEMATIC = _register.PLUGIN_TYPE_SCHEMATIC
PLUGIN_TYPE_PEGBOARD = _register.PLUGIN_TYPE_PEGBOARD
PLUGIN_TYPE_AI = _register.PLUGIN_TYPE_AI
PLUGIN_TYPE_UI = _register.PLUGIN_TYPE_UI

RegisterPlugin = _register.RegisterPlugin

Requirement = _libraries.Requirement
LibraryInstallError = _libraries.LibraryInstallError

get_plugins = _register.get_plugins
normalise_plugin_id = _register.normalise_plugin_id
plugin_type_names = _register.plugin_type_names
PluginContainer = _container.PluginContainer
PluginLoadError = _container.PluginLoadError
get_container = _container.get_container
get_containers = _container.get_containers

Plugin = _plugin.Plugin
AIPlugin = _plugin.AIPlugin
DatabasePlugin = _plugin.DatabasePlugin
ScraperPlugin = _plugin.ScraperPlugin
UIPlugin = _plugin.UIPlugin

PluginLoader = _loader.PluginLoader
PluginManager = _manager.PluginManager

load_settings = _storage.load_settings
save_settings = _storage.save_settings

PluginAction = _ui_elements.PluginAction
PluginSeparator = _ui_elements.PluginSeparator
PluginSubMenu = _ui_elements.PluginSubMenu
PluginMenu = _ui_elements.PluginMenu
PluginContextMenu = _ui_elements.PluginContextMenu
PluginToolbar = _ui_elements.PluginToolbar
PluginSettingsPage = _ui_elements.PluginSettingsPage

MENU_FILE = _ui_elements.MENU_FILE
MENU_EDIT = _ui_elements.MENU_EDIT
MENU_VIEW = _ui_elements.MENU_VIEW
MENU_DATABASE = _ui_elements.MENU_DATABASE
MENU_SETTINGS = _ui_elements.MENU_SETTINGS
MENU_WINDOW = _ui_elements.MENU_WINDOW
MENU_HELP = _ui_elements.MENU_HELP

VIEW_3D = _ui_elements.VIEW_3D
VIEW_SCHEMATIC = _ui_elements.VIEW_SCHEMATIC
VIEW_PEGBOARD = _ui_elements.VIEW_PEGBOARD
VIEW_ALL = _ui_elements.VIEW_ALL
CONTEXT_TARGETS = _ui_elements.CONTEXT_TARGETS


del _container, _libraries, _loader, _manager, _plugin, _register, _storage, _ui_elements
