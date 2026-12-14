# © 2025-2026 Kevin G. Schlosser

"""Page containers for the Preferences dialog.

Every page, and every group of settings inside one, answers
``apply() -> list[str]``: it writes whatever the user changed to ``Config``
and returns the labels of the changed settings that only take effect after a
restart, so the dialog can tell the user once at the end.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets

from . import fields as _fields
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .... import ui as _ui


class FieldGroup(QtWidgets.QGroupBox):
    """
    Titled group box with one labelled row per setting field.

    * fields: The :class:`~.fields.Field` objects shown.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None, title: str,
                 fields: list[_fields.Field]):
        """
        Build the form.  Labels of restart-only settings get a ``*``.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param title: Title of the group box.
        :type title: str

        :param fields: Fields to show.
        :type fields: list[:class:`~harness_designer.ui.dialogs.preferences.fields.Field`]
        """

        super().__init__(title, parent)

        self.fields = fields

        form = QtWidgets.QFormLayout(self)

        for field in fields:
            label = field.label + ':'
            if field.restart:
                label = field.label + ' *:'

            form.addRow(label, field.build(self))

    @_check_types.do
    def apply(self) -> list[str]:
        """
        Write the changed fields to ``Config``.

        :returns: Labels of the changed settings that need a restart.
        :rtype: list[str]
        """

        changed = [field for field in self.fields if field.apply()]

        return [field.label for field in changed if field.restart]


class PreferencesPage(QtWidgets.QWidget):
    """
    A scrollable column of setting groups.

    Add widgets that have an ``apply() -> list[str]`` method with
    :meth:`add_group` or :meth:`add_item`, then call :meth:`finish`.

    * mainframe: The main window.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None, mainframe: "_ui.MainFrame"):
        """
        Create the empty scrollable page.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param mainframe: The main window.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        super().__init__(parent)

        self.mainframe = mainframe
        self._items: list[QtWidgets.QWidget] = []

        scroll = QtWidgets.QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)

        body = QtWidgets.QWidget(scroll)
        self._layout = QtWidgets.QVBoxLayout(body)
        scroll.setWidget(body)

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    @_check_types.do
    def add_group(self, title: str, fields: list[_fields.Field]) -> FieldGroup:
        """
        Add a group box of fields to the page.

        :param title: Title of the group box.
        :type title: str

        :param fields: Fields to show.
        :type fields: list[:class:`~harness_designer.ui.dialogs.preferences.fields.Field`]

        :returns: The new group.
        :rtype: FieldGroup
        """

        group = FieldGroup(self, title, fields)
        self.add_item(group)

        return group

    @_check_types.do
    def add_item(self, item: QtWidgets.QWidget) -> None:
        """
        Add a widget that has ``apply() -> list[str]``.

        :param item: Widget to add.
        :type item: :class:`~PySide6.QtWidgets.QWidget`
        """

        self._items.append(item)
        self._layout.addWidget(item)

    @_check_types.do
    def add_note(self, text: str) -> None:
        """
        Add a line of explanation that is not a setting.

        :param text: Text of the note.
        :type text: str
        """

        note = QtWidgets.QLabel(text, self)
        note.setWordWrap(True)
        self._layout.addWidget(note)

    @_check_types.do
    def finish(self) -> None:
        """
        Push the groups to the top of the page.  Call this last.
        """

        self._layout.addStretch(1)

    @_check_types.do
    def apply(self) -> list[str]:
        """
        Apply every item on the page.

        :returns: Labels of the changed settings that need a restart.
        :rtype: list[str]
        """

        restart: list[str] = []

        for item in self._items:
            restart.extend(item.apply())  # NOQA

        return restart


class TabbedPanel(QtWidgets.QWidget):
    """
    A notebook of pages shown as one panel of the Preferences dialog.

    The panel always builds every tab, whichever tab the tree asked for, so
    :meth:`set_tab` can be called right after construction.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None):
        """
        Create the empty notebook.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None
        """

        super().__init__(parent)

        self._tabs = QtWidgets.QTabWidget(self)
        self._pages: list[PreferencesPage] = []

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._tabs)

    @_check_types.do
    def add_tab(self, title: str, page: PreferencesPage) -> None:
        """
        Add a page as a new tab.

        :param title: Tab caption.
        :type title: str

        :param page: Page to show in the tab.
        :type page: PreferencesPage
        """

        self._pages.append(page)
        self._tabs.addTab(page, title)

    @_check_types.do
    def set_tab(self, index: int) -> None:
        """
        Bring a tab to the front.

        :param index: Tab index.
        :type index: int
        """

        self._tabs.setCurrentIndex(index)

    @_check_types.do
    def apply(self) -> list[str]:
        """
        Apply every page.

        :returns: Labels of the changed settings that need a restart.
        :rtype: list[str]
        """

        restart: list[str] = []

        for page in self._pages:
            restart.extend(page.apply())

        return restart
