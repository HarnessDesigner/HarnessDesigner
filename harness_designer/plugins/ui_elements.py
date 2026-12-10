# © 2025-2026 Kevin G. Schlosser

"""The helper classes a plugin uses to add UI. See PLUGIN_DESIGN.md.

Every class here only DESCRIBES an element: no Qt is imported and no widget is
made. A plugin creates the descriptions at module level, below its
``RegisterPlugin(...)`` call, and while the loader activates the plugin each one
adds itself to the plugin's ``RegisterPlugin`` instance:

=====================  ===================================================
``PluginMenu``         ``registration.ui_menus`` (menu bar items)
``PluginContextMenu``  ``registration.context_menus`` (object right-click menus)
``PluginToolbar``      ``registration.toolbar`` (one per plugin)
``PluginSettingsPage`` ``registration.config_dialog`` (one per plugin)
=====================  ===================================================

The application reads those slots and builds the real menus, toolbar button
and Preferences page from them, on the GUI thread (not built yet). Created
outside a plugin load (in a test, or in a plugin's constructor) a description
is just an object and is attached to nothing.
"""

from collections.abc import Callable

import os

from . import container as _container
from .. import check_types as _check_types


# The menu bar menus a plugin can add to (``ui/system_menu/``). Any other
# string makes the application add a new top-level menu with that title.
MENU_FILE = 'file'
MENU_EDIT = 'edit'
MENU_VIEW = 'view'
MENU_DATABASE = 'database'
MENU_SETTINGS = 'settings'
MENU_WINDOW = 'window'
MENU_HELP = 'help'

# The editors an object's context menu exists in.
VIEW_3D = 0x01
VIEW_SCHEMATIC = 0x02
VIEW_PEGBOARD = 0x04
VIEW_ALL = VIEW_3D | VIEW_SCHEMATIC | VIEW_PEGBOARD

# The objects that have a right-click menu, and in which editors (read off the
# ``*Menu`` classes in ``objects/objects_3d``, ``objects_schematic`` and
# ``objects_pegboard`` on 2026-11-20).
CONTEXT_TARGETS = {
    'boot': VIEW_3D,
    'bundle': VIEW_3D | VIEW_PEGBOARD,
    'bundle_layout': VIEW_3D,
    'cable': VIEW_3D | VIEW_PEGBOARD,
    'cavity': VIEW_3D,
    'conductor': VIEW_SCHEMATIC,
    'cover': VIEW_3D,
    'cpa_lock': VIEW_3D,
    'housing': VIEW_3D | VIEW_SCHEMATIC | VIEW_PEGBOARD,
    'note': VIEW_3D | VIEW_SCHEMATIC,
    'seal': VIEW_3D,
    'splice': VIEW_3D | VIEW_SCHEMATIC,
    'terminal': VIEW_3D | VIEW_SCHEMATIC,
    'tpa_lock': VIEW_3D,
    'transition': VIEW_3D | VIEW_PEGBOARD,
    'wire': VIEW_3D | VIEW_SCHEMATIC | VIEW_PEGBOARD,
    'wire_layout': VIEW_3D,
    'wire_marker': VIEW_3D,
    'wire_service_loop': VIEW_3D,
}


def _resolve_icon(icon: str | None) -> str | None:
    """An icon is an application icon name, or a file in the plugin's folder (made absolute)."""

    if icon is None:
        return None

    context = _container.current_context()

    if context is not None:
        candidate = os.path.join(context.container.base_dir, icon)

        if os.path.isfile(candidate):
            return os.path.abspath(candidate)

    return icon


def _text(value, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TypeError(f'{what} must be a non-empty string, not {value!r}')

    return value.strip()


class _PluginElement:
    """Base of the descriptions that attach themselves to the plugin being activated."""

    def __init__(self):
        context = _container.current_context()

        # Nothing to attach to outside a load, or during discovery (only the data above
        # ``RegisterPlugin`` runs then); in an activation the registration is always set.
        if context is None or context.discovering:
            return

        self._attach(context.container.registration)

    def _attach(self, registration) -> None:
        raise NotImplementedError


class PluginSeparator:
    """A divider line between items of a menu or toolbar."""


class PluginAction:
    """One clickable entry of a menu, context menu or toolbar.

    :param text: The label.
    :param callback: Called with no arguments when the entry is used; with the new state
        (a bool) instead if ``checkable``. Runs on the GUI thread.
    :param icon: An application icon name, or a file in the plugin's folder.
    :param tooltip: Status-bar / tooltip text.
    :param shortcut: A key sequence such as ``'Ctrl+Shift+K'``.
    :param checkable: A toggle entry; ``checked`` is its start state.
    """

    @_check_types.do
    def __init__(
        self,
        text: str,
        callback: Callable,
        *,
        icon: str | None = None,
        tooltip: str = '',
        shortcut: str | None = None,
        checkable: bool = False,
        checked: bool = False,
        enabled: bool = True
    ):
        if not callable(callback):
            raise TypeError(f'callback must be callable, not {callback!r}')

        self.text = _text(text, 'text')
        self.callback = callback
        self.icon = _resolve_icon(icon)
        self.tooltip = tooltip
        self.shortcut = shortcut
        self.checkable = checkable
        self.checked = checked
        self.enabled = enabled


def _check_items(items, allowed: tuple, what: str) -> list:
    if isinstance(items, (str, bytes)) or not hasattr(items, '__iter__'):
        raise TypeError(f'{what} items must be a list, not {items!r}')

    items = list(items)

    if not items:
        raise ValueError(f'{what} has no items')

    for item in items:
        if not isinstance(item, allowed):
            names = ', '.join(cls.__name__ for cls in allowed)
            raise TypeError(f'{what} items must be one of {names}, not {item!r}')

    return items


class PluginSubMenu:
    """A nested menu inside a menu or context menu."""

    @_check_types.do
    def __init__(self, title: str, items: list, *, icon: str | None = None):
        self.title = _text(title, 'title')
        self.icon = _resolve_icon(icon)
        self.items = _check_items(items, (PluginAction, PluginSeparator, PluginSubMenu), f'submenu {title!r}')


class PluginMenu(_PluginElement):
    """Items added to a menu bar menu.

    :param menu: One of the ``MENU_*`` names, or any other text for a new top-level menu of that title.
    """

    @_check_types.do
    def __init__(self, menu: str, items: list):
        self.menu = _text(menu, 'menu')
        self.items = _check_items(items, (PluginAction, PluginSeparator, PluginSubMenu), f'menu {menu!r}')
        super().__init__()

    def _attach(self, registration) -> None:
        registration.ui_menus.append(self)


class PluginContextMenu(_PluginElement):
    """Items added to an object's right-click menu.

    :param target: A key of ``CONTEXT_TARGETS`` (``'housing'``, ``'wire'``, ...).
    :param views: The ``VIEW_*`` bits the entries appear in; ``None`` = every editor the object's menu exists
        in. Asking for an editor the object has no menu in is an error.
    """

    @_check_types.do
    def __init__(self, target: str, items: list, *, views: int | None = None):
        if target not in CONTEXT_TARGETS:
            raise ValueError(f'{target!r} has no context menu; one of: {", ".join(sorted(CONTEXT_TARGETS))}')

        available = CONTEXT_TARGETS[target]

        if views is None:
            views = available

        if not views or views & ~available:
            raise ValueError(f'the {target!r} context menu exists in view bits {available:#x}, not {views:#x}')

        self.target = target
        self.views = views
        self.items = _check_items(items, (PluginAction, PluginSeparator, PluginSubMenu), f'context menu {target!r}')
        super().__init__()

    def _attach(self, registration) -> None:
        registration.context_menus.append(self)


class PluginToolbar(_PluginElement):
    """The plugin's own toolbar (one per plugin).

    :param title: The toolbar's name (shown in View's toolbar list).
    :param items: ``PluginAction`` and ``PluginSeparator`` only; a toolbar has no submenus.
    """

    @_check_types.do
    def __init__(self, title: str, items: list):
        self.title = _text(title, 'title')
        self.items = _check_items(items, (PluginAction, PluginSeparator), f'toolbar {title!r}')
        super().__init__()

    def _attach(self, registration) -> None:
        if registration.toolbar is not None:
            raise RuntimeError('a plugin can have only one PluginToolbar')

        registration.toolbar = self


class PluginSettingsPage(_PluginElement):
    """The plugin's page in Settings > Preferences (one per plugin; shown under Plugins).

    :param title: The page's entry in the Preferences tree.
    :param factory: ``factory(parent, mainframe)`` -> the page, built lazily on the GUI thread the first
        time it is opened: the same kind of object as ``ui/dialogs/preferences/page_base.PreferencesPage``,
        whose constructor takes exactly those two arguments (a widget whose ``apply() -> list[str]``
        writes its settings and returns the labels of those that need a restart). It is normally the
        page class itself. Qt is imported by the plugin's
        own module, never by this class. A first-run "set up" dialog (an API key, say) is a button on
        this page, or a ``PluginAction`` that opens it.
    """

    @_check_types.do
    def __init__(self, title: str, factory: Callable):
        if not callable(factory):
            raise TypeError(f'factory must be callable, not {factory!r}')

        self.title = _text(title, 'title')
        self.factory = factory
        super().__init__()

    def _attach(self, registration) -> None:
        if registration.config_dialog is not None:
            raise RuntimeError('a plugin can have only one PluginSettingsPage')

        registration.config_dialog = self
