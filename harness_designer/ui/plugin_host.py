# © 2025-2026 Kevin G. Schlosser

"""Builds the application's real UI from what plugins described. See plugins/PLUGIN_DESIGN.md.

``PluginHost`` is the one place that touches Qt on behalf of plugins: it lists the plugins at
start-up, activates the ones the user turned on (on a worker thread, through
``plugins.PluginManager``) and, on the GUI thread, turns each activated plugin's
``RegisterPlugin`` slots into menu entries, a toolbar, right-click entries and a page of the
Preferences dialog. Every plugin callback is wrapped so a failing plugin is logged and never
reaches the event loop.
"""

from typing import TYPE_CHECKING, Any
from collections.abc import Callable

import os
from PySide6 import QtGui
from PySide6 import QtWidgets

from .. import app as _app
from .. import check_types as _check_types
from .. import image as _image
from .. import logger as _logger
from .. import plugins as _plugins
from .. import qt_settings as _qt_settings


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..objects import object_base as _object_base


class PluginHost:
    """Owns the plugin manager and everything built from the plugins' descriptions."""

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame"):
        self.mainframe = mainframe
        self.manager = _plugins.PluginManager(_app.CallAfter, self._on_progress)

        # Top-level menus a plugin asked for by title, and the built-in menus that already got
        # the separator that sets the plugins' entries apart.
        self._custom_menus: dict[str, QtWidgets.QMenu] = {}
        self._separated: set[int] = set()

    @_check_types.do
    def start(self) -> None:
        """List the plugins (nothing is installed) and start activating the ones that are turned on."""

        self.manager.discover()
        self.manager.activate(self.manager.enabled_containers(), self._on_activated)

    @_check_types.do
    def apply_selection(self, plugin_ids: list[str]) -> None:
        """Save the user's choice from the Plugins dialog and activate the plugins that were just turned on.

        A plugin that is already active cannot be unloaded: turning it off takes effect after a restart.
        """

        self.manager.set_enabled(plugin_ids)

        still_active = [
            container.registration.name for container in self.manager.containers(active=True)
            if container.plugin_id not in plugin_ids
        ]

        self.manager.activate(self.manager.enabled_containers(), self._on_activated)

        if still_active:
            names = '\n'.join(f'    {name}' for name in still_active)

            QtWidgets.QMessageBox.information(
                self.mainframe, 'Restart needed',
                f'These plugins stay loaded until Harness Designer is restarted:\n\n{names}')

    @_check_types.do
    def settings_pages(self) -> list[tuple[_plugins.PluginContainer, _plugins.PluginSettingsPage]]:
        """The Preferences page of every active plugin that has one."""

        pages = []

        for container in self.manager.containers(active=True):
            page = container.registration.config_dialog

            if page is not None:
                pages.append((container, page))

        return pages

    @_check_types.do
    def extend_context_menu(self, menu: QtWidgets.QMenu, obj: "_object_base.ObjectBase", view: int) -> None:
        """Add the active plugins' entries for ``obj`` to its right-click menu, about to be shown in ``view``."""

        target = self._target_of(obj)

        if target is None:
            return

        separated = False

        for container in self.manager.containers(active=True):
            for entry in container.registration.context_menus:
                if entry.target != target or not entry.views & view:
                    continue

                if not separated:
                    menu.addSeparator()
                    separated = True

                self._add_items(menu, entry.items)

    @_check_types.do
    def _on_progress(self, message: str) -> None:
        self.mainframe.statusBar().showMessage(message, 15000)

    @_check_types.do
    def _on_activated(self, container: _plugins.PluginContainer) -> None:
        """A plugin finished activating (on the GUI thread): say so, or build its UI."""

        if container.error is not None:
            self.mainframe.statusBar().showMessage(f'Plugin {container.plugin_id} failed: {container.error}', 15000)
            QtWidgets.QMessageBox.warning(
                self.mainframe, 'Plugin could not be loaded',
                f'{container.registration.name} could not be loaded:\n\n{container.error}')
            return

        try:
            self._build(container)
        except Exception as err:
            _logger.traceback(err, f'Building the UI of plugin {container.plugin_id!r} failed')
            self.mainframe.statusBar().showMessage(f'Plugin {container.plugin_id}: its UI could not be built', 15000)
            return

        self.mainframe.statusBar().showMessage(f'Plugin {container.registration.name} loaded', 5000)

    @_check_types.do
    def _build(self, container: _plugins.PluginContainer) -> None:
        registration = container.registration

        for entry in registration.ui_menus:
            self._add_menu(entry)

        if registration.toolbar is not None:
            self._add_toolbar(container, registration.toolbar)

    @_check_types.do
    def _add_menu(self, entry: _plugins.PluginMenu) -> None:
        bar = self.mainframe.system_menu

        builtin = {
            _plugins.MENU_FILE: bar.file,
            _plugins.MENU_EDIT: bar.edit,
            _plugins.MENU_VIEW: bar.view,
            _plugins.MENU_DATABASE: bar.database,
            _plugins.MENU_SETTINGS: bar.settings,
            _plugins.MENU_WINDOW: bar.window,
            _plugins.MENU_HELP: bar.help
        }

        menu = builtin.get(entry.menu)

        if menu is None:
            menu = self._custom_menus.get(entry.menu)

            if menu is None:
                # A new top-level menu goes in front of Window and Help.
                menu = QtWidgets.QMenu(entry.menu, bar)
                bar.insertMenu(bar.window.menuAction(), menu)
                self._custom_menus[entry.menu] = menu
        elif id(menu) not in self._separated:
            menu.addSeparator()
            self._separated.add(id(menu))

        self._add_items(menu, entry.items)

    @_check_types.do
    def _add_toolbar(self, container: _plugins.PluginContainer, toolbar: _plugins.PluginToolbar) -> None:
        bar = QtWidgets.QToolBar(toolbar.title, self.mainframe)
        bar.setObjectName('plugin_toolbar_' + container.plugin_id)

        self.mainframe.addToolBar(bar)
        self._add_items(bar, toolbar.items)

        # Same icon size and button style as the application's own toolbars.
        _qt_settings.apply_mainframe(self.mainframe)
        self.mainframe.system_menu.view.addAction(bar.toggleViewAction())

    @_check_types.do
    def _add_items(self, target: QtWidgets.QMenu | QtWidgets.QToolBar, items: list) -> None:
        for item in items:
            if isinstance(item, _plugins.PluginSeparator):
                target.addSeparator()
            elif isinstance(item, _plugins.PluginSubMenu):
                sub = QtWidgets.QMenu(item.title, target)
                icon = self._icon(item.icon)

                if icon is not None:
                    sub.setIcon(icon)

                target.addMenu(sub)
                self._add_items(sub, item.items)
            else:
                target.addAction(self._action(item, target))

    @_check_types.do
    def _action(self, item: _plugins.PluginAction, parent: QtWidgets.QWidget) -> QtGui.QAction:
        action = QtGui.QAction(item.text, parent)
        icon = self._icon(item.icon)

        if icon is not None:
            action.setIcon(icon)

        if item.tooltip:
            action.setToolTip(item.tooltip)
            action.setStatusTip(item.tooltip)

        if item.shortcut is not None:
            action.setShortcut(QtGui.QKeySequence(item.shortcut))

        action.setCheckable(item.checkable)
        action.setChecked(item.checked)
        action.setEnabled(item.enabled)

        callback = item.callback

        if item.checkable:
            def triggered(checked: bool = False) -> None:
                self._call(callback, checked)
        else:
            def triggered(checked: bool = False) -> None:
                self._call(callback)

        action.triggered.connect(triggered)
        return action

    @staticmethod
    @_check_types.do
    def _call(callback: Callable, *args: tuple[Any]) -> None:
        """Run a plugin's callback; whatever it raises is logged, it must not reach the event loop."""

        try:
            callback(*args)
        except Exception as err:
            _logger.traceback(err, 'A plugin action failed')

    @staticmethod
    @_check_types.do
    def _icon(name: str | None) -> QtGui.QIcon | None:
        """An icon file of the plugin, or the name of one of the application's own icons."""

        if name is None:
            return None

        if os.path.isfile(name):
            return QtGui.QIcon(name)

        try:
            image = getattr(_image.icons, name)
        except AttributeError:
            _logger.warning(f'A plugin asked for the icon {name!r}, which does not exist')
            return None

        return QtGui.QIcon(image.pixmap)

    @staticmethod
    @_check_types.do
    def _target_of(obj: "_object_base.ObjectBase") -> str | None:
        """The ``CONTEXT_TARGETS`` key of ``obj``, or ``None`` for an object plugins cannot add to."""

        if obj.is_boot:
            return 'boot'

        if obj.is_bundle:
            return 'bundle'

        if obj.is_bundle_layout:
            return 'bundle_layout'

        if obj.is_cable:
            return 'cable'

        if obj.is_cable_conductor:
            return 'conductor'

        if obj.is_cavity:
            return 'cavity'

        if obj.is_cover:
            return 'cover'

        if obj.is_cpa_lock:
            return 'cpa_lock'

        if obj.is_housing:
            return 'housing'

        if obj.is_note:
            return 'note'

        if obj.is_seal:
            return 'seal'

        if obj.is_splice:
            return 'splice'

        if obj.is_terminal:
            return 'terminal'

        if obj.is_tpa_lock:
            return 'tpa_lock'

        if obj.is_transition:
            return 'transition'

        if obj.is_wire:
            return 'wire'

        if obj.is_wire_layout:
            return 'wire_layout'

        if obj.is_wire_marker:
            return 'wire_marker'

        if obj.is_wire_service_loop:
            return 'wire_service_loop'

        return None
