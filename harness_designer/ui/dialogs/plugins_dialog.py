# © 2025-2026 Kevin G. Schlosser

"""Settings > Plugins: the list of plugins the application found, to turn on or off."""

from typing import TYPE_CHECKING

import html
from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from . import dialog_base as _dialog_base
from ... import check_types as _check_types
from ... import plugins as _plugins


if TYPE_CHECKING:
    from ... import ui as _ui


_COLUMNS = ['Name', 'Type', 'Version', 'Author', 'License', 'Status']
_TYPE_COLUMN = 1


class PluginsDialog(_dialog_base.BaseDialog):
    """
    Every plugin that was found, with a check box to turn it on.

    The list comes from reading each plugin up to its ``RegisterPlugin`` call, so
    nothing in it has been installed or run beyond that. The details under the list
    say what turning a plugin on installs. A plugin that could not be read is
    listed in red with the reason and cannot be ticked. :meth:`selected_ids` is the
    choice, for ``PluginHost.apply_selection``.

    Public attributes:

    * tree: The list of plugins.
    * details: Details of the selected plugin.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame"):
        """
        List the plugins of the plugin manager, ordered by type and name.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`
        """

        super().__init__(parent, 'Plugins', size=(980, 600))

        manager = parent.plugin_host.manager
        enabled = manager.enabled()

        self.tree = QtWidgets.QTreeWidget(self.panel)
        self.tree.setColumnCount(len(_COLUMNS))
        self.tree.setHeaderLabels(_COLUMNS)
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)

        self.details = QtWidgets.QTextBrowser(self.panel)
        self.details.setOpenExternalLinks(True)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical, self.panel)
        splitter.addWidget(self.tree)
        splitter.addWidget(self.details)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

        layout = QtWidgets.QVBoxLayout(self.panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)

        self._containers: dict[str, _plugins.PluginContainer] = {}

        # By type, then name: the same order the Type column sorts in.
        listed = sorted(manager.containers(), key=self._sort_key)

        for container in listed:
            self._add_row(container, container.plugin_id in enabled)

        for container in manager.failed:
            self._add_failed_row(container)

        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(_TYPE_COLUMN, QtCore.Qt.SortOrder.AscendingOrder)

        for column in range(len(_COLUMNS)):
            self.tree.resizeColumnToContents(column)

        self.tree.currentItemChanged.connect(self._on_item_changed)

        if self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        else:
            self.details.setHtml('<p>No plugins were found.</p>')

    @_check_types.do
    def selected_ids(self) -> list[str]:
        """
        Get the choice the user made.

        :returns: The ``plugin_id`` of every ticked plugin.
        :rtype: list[str]
        """

        found = []

        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)

            if item.flags() & QtCore.Qt.ItemFlag.ItemIsUserCheckable:
                if item.checkState(0) == QtCore.Qt.CheckState.Checked:
                    found.append(item.data(0, QtCore.Qt.ItemDataRole.UserRole))

        return found

    @staticmethod
    @_check_types.do
    def _type_text(container: _plugins.PluginContainer) -> str:
        """
        Get the text of a plugin's types.

        :param container: The plugin.
        :type container: :class:`~harness_designer.plugins.PluginContainer`

        :returns: The type names, separated by commas.
        :rtype: str
        """

        return ', '.join(_plugins.plugin_type_names(container.plugin_type))

    @_check_types.do
    def _sort_key(self, container: _plugins.PluginContainer) -> tuple[str, str]:
        """
        Get the key that orders plugins by type, then name.

        :param container: The plugin.
        :type container: :class:`~harness_designer.plugins.PluginContainer`

        :returns: The type text and the lower case name.
        :rtype: tuple[str, str]
        """

        return self._type_text(container), container.registration.name.lower()

    @_check_types.do
    def _status(self, container: _plugins.PluginContainer, enabled: bool) -> str:
        """
        Get the status shown for a plugin.

        :param container: The plugin.
        :type container: :class:`~harness_designer.plugins.PluginContainer`

        :param enabled: Whether the plugin is turned on.
        :type enabled: bool

        :returns: ``'Active'``, ``'Error'``, ``'On'`` or ``'Off'``.
        :rtype: str
        """

        if container.active:
            return 'Active'

        if container.error is not None:
            return 'Error'

        if enabled:
            return 'On'

        return 'Off'

    @_check_types.do
    def _add_row(self, container: _plugins.PluginContainer, enabled: bool) -> None:
        """
        Add the row of a plugin that could be read.

        :param container: The plugin.
        :type container: :class:`~harness_designer.plugins.PluginContainer`

        :param enabled: Whether to tick its check box.
        :type enabled: bool
        """

        registration = container.registration

        item = QtWidgets.QTreeWidgetItem(self.tree, [
            registration.name,
            self._type_text(container),
            registration.version,
            registration.author,
            registration.license,
            self._status(container, enabled)
        ])

        item.setData(0, QtCore.Qt.ItemDataRole.UserRole, container.plugin_id)
        item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)

        if enabled:
            item.setCheckState(0, QtCore.Qt.CheckState.Checked)
        else:
            item.setCheckState(0, QtCore.Qt.CheckState.Unchecked)

        self._containers[container.plugin_id] = container

    @_check_types.do
    def _add_failed_row(self, container: _plugins.PluginContainer) -> None:
        """
        Add a red row, without a check box, for a plugin that could not be read.

        :param container: The plugin.
        :type container: :class:`~harness_designer.plugins.PluginContainer`
        """

        item = QtWidgets.QTreeWidgetItem(self.tree, [container.plugin_id, '', '', '', '', 'Error'])
        item.setData(0, QtCore.Qt.ItemDataRole.UserRole, container.plugin_id)
        item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsUserCheckable)

        red = QtGui.QBrush(QtGui.QColor('red'))

        for column in range(len(_COLUMNS)):
            item.setForeground(column, red)

        self._containers[container.plugin_id] = container

    @_check_types.do
    def _on_item_changed(
        self,
        current: QtWidgets.QTreeWidgetItem | None,
        previous: QtWidgets.QTreeWidgetItem | None
    ) -> None:
        """
        Show the details of the newly selected plugin.

        :param current: The selected item.
        :type current: QtWidgets.QTreeWidgetItem | None

        :param previous: The item selected before, not used.
        :type previous: QtWidgets.QTreeWidgetItem | None
        """

        if current is None:
            return

        container = self._containers[current.data(0, QtCore.Qt.ItemDataRole.UserRole)]
        self.details.setHtml(self._describe(container))

    @_check_types.do
    def _describe(self, container: _plugins.PluginContainer) -> str:
        """
        Build the details text of a plugin.

        For a readable plugin it has the description, author, license, where it came
        from, links, the libraries turning it on installs, any loading error and a
        warning about trust. Otherwise it has the reason the plugin could not be read.

        :param container: The plugin.
        :type container: :class:`~harness_designer.plugins.PluginContainer`

        :returns: The HTML.
        :rtype: str
        """

        parts = []

        if container.registration is None:
            parts.append(f'<h3>{html.escape(container.plugin_id)}</h3>')
            parts.append('<p style="color:red">This plugin could not be read:<br>'
                         f'{html.escape(container.error)}</p>')
            return ''.join(parts)

        registration = container.registration

        parts.append(f'<h3>{html.escape(registration.name)} {html.escape(registration.version)}</h3>')

        if registration.description:
            parts.append(f'<p>{html.escape(registration.description)}</p>')

        parts.append(f'<p>By {html.escape(registration.author)}. License: {html.escape(registration.license)}.</p>')

        if container.trusted:
            parts.append('<p>Comes with Harness Designer.</p>')
        else:
            parts.append(f'<p>Added by the user, from <code>{html.escape(container.base_dir)}</code>.</p>')

        links = []

        for label, url in (('Home page', registration.url), ('Support', registration.support_url)):
            if url:
                links.append(f'<a href="{html.escape(url)}">{label}</a>')

        if links:
            parts.append('<p>' + ' &middot; '.join(links) + '</p>')

        if registration.requirements:
            packages = ''.join(f'<li>{html.escape(req.package)}</li>' for req in registration.requirements)
            parts.append(f'<p>Turning it on installs these libraries, if they are not there yet:</p><ul>{packages}</ul>')

        if container.error is not None:
            parts.append(f'<p style="color:red">It could not be loaded:<br>{html.escape(container.error)}</p>')

        if container.active:
            parts.append('<p>It is loaded now; turning it off takes effect after a restart.</p>')

        parts.append('<p><i>A plugin runs with the full rights of the application. Only turn on plugins '
                     'you trust.</i></p>')

        return ''.join(parts)
