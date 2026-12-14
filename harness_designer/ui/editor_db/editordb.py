# © 2025-2026 Kevin G. Schlosser

"""
The dock of the parts database editor, with one tab per catalog part type.
"""

from typing import TYPE_CHECKING


from PySide6 import QtCore, QtWidgets

from . import accessory as _accessory
from . import boot as _boot
from . import bundle_cover as _bundle_cover
from . import cover as _cover
from . import cpa_lock as _cpa_lock
from . import housing as _housing
from . import seal as _seal
from . import splice as _splice
from . import terminal as _terminal
from . import tpa_lock as _tpa_lock
from . import transition as _transition
from . import wire as _wire
from . import wire_marker as _wire_marker
from .. import dock_base as _dock_base
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...database import global_db as _global_db
    from .. import mainframe as _mainframe


class EditorDB(_dock_base.DockBase):
    """
    The parts database editor's dock, titled "Database Editor".

    A :class:`~harness_designer.ui.dock_base.DockBase` holding an
    :class:`EditorDBPanel`, placed in the left dock area. The panel's pages are
    also reachable as properties of this object.
    """

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Build the panel and the dock around it.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self._ui_obj = EditorDBPanel(mainframe)
        super().__init__(mainframe, 'Database Editor', 'editor_db',
                         QtCore.Qt.DockWidgetArea.LeftDockWidgetArea)

    @property
    @_check_types.do
    def editor(self) -> "EditorDBPanel":
        """
        The panel shown in the dock.

        :returns: The tab panel.
        :rtype: :class:`EditorDBPanel`
        """

        return self._ui_obj

    @_check_types.do
    def load_db(self, g_db: "_global_db.GLBTables") -> None:
        """
        Create the pages for a parts database.

        :param g_db: The global parts database tables.
        :type g_db: :class:`~harness_designer.database.global_db.GLBTables`
        """

        self._ui_obj.load_db(g_db)

    @property
    @_check_types.do
    def accessories(self) -> _accessory.AccessoriesPage:
        """
        The accessories page.

        :returns: The page, ``None`` before :meth:`load_db`.
        :rtype: :class:`~harness_designer.ui.editor_db.accessory.AccessoriesPage`
        """

        return self._ui_obj.accessories

    @property
    @_check_types.do
    def boots(self) -> _boot.BootsPage:
        """
        The boots page.

        :returns: The page, ``None`` before :meth:`load_db`.
        :rtype: :class:`~harness_designer.ui.editor_db.boot.BootsPage`
        """

        return self._ui_obj.boots

    @property
    @_check_types.do
    def bundle_covers(self) -> _bundle_cover.BundleCoversPage:
        """
        The bundle covers page.

        :returns: The page, ``None`` before :meth:`load_db`.
        :rtype: :class:`~harness_designer.ui.editor_db.bundle_cover.BundleCoversPage`
        """

        return self._ui_obj.bundle_covers

    @property
    @_check_types.do
    def covers(self) -> _cover.CoversPage:
        """
        The covers page.

        :returns: The page, ``None`` before :meth:`load_db`.
        :rtype: :class:`~harness_designer.ui.editor_db.cover.CoversPage`
        """

        return self._ui_obj.covers

    @property
    @_check_types.do
    def cpa_locks(self) -> _cpa_lock.CPALocksPage:
        """
        The CPA locks page.

        :returns: The page, ``None`` before :meth:`load_db`.
        :rtype: :class:`~harness_designer.ui.editor_db.cpa_lock.CPALocksPage`
        """

        return self._ui_obj.cpa_locks

    @property
    @_check_types.do
    def housings(self) -> _housing.HousingsPage:
        """
        The housings page.

        :returns: The page, ``None`` before :meth:`load_db`.
        :rtype: :class:`~harness_designer.ui.editor_db.housing.HousingsPage`
        """

        return self._ui_obj.housings

    @property
    @_check_types.do
    def seals(self) -> _seal.SealsPage:
        """
        The seals page.

        :returns: The page, ``None`` before :meth:`load_db`.
        :rtype: :class:`~harness_designer.ui.editor_db.seal.SealsPage`
        """

        return self._ui_obj.seals

    @property
    @_check_types.do
    def splices(self) -> _splice.SplicesPage:
        """
        The splices page.

        :returns: The page, ``None`` before :meth:`load_db`.
        :rtype: :class:`~harness_designer.ui.editor_db.splice.SplicesPage`
        """

        return self._ui_obj.splices

    @property
    @_check_types.do
    def terminals(self) -> _terminal.TerminalsPage:
        """
        The terminals page.

        :returns: The page, ``None`` before :meth:`load_db`.
        :rtype: :class:`~harness_designer.ui.editor_db.terminal.TerminalsPage`
        """

        return self._ui_obj.terminals

    @property
    @_check_types.do
    def tpa_locks(self) -> _tpa_lock.TPALocksPage:
        """
        The TPA locks page.

        :returns: The page, ``None`` before :meth:`load_db`.
        :rtype: :class:`~harness_designer.ui.editor_db.tpa_lock.TPALocksPage`
        """

        return self._ui_obj.tpa_locks

    @property
    @_check_types.do
    def transitions(self) -> _transition.TransitionsPage:
        """
        The transitions page.

        :returns: The page, ``None`` before :meth:`load_db`.
        :rtype: :class:`~harness_designer.ui.editor_db.transition.TransitionsPage`
        """

        return self._ui_obj.transitions

    @property
    @_check_types.do
    def wires(self) -> _wire.WiresPage:
        """
        The wires page.

        :returns: The page, ``None`` before :meth:`load_db`.
        :rtype: :class:`~harness_designer.ui.editor_db.wire.WiresPage`
        """

        return self._ui_obj.wires

    @property
    @_check_types.do
    def wire_markers(self) -> _wire_marker.WireMarkersPage:
        """
        The wire markers page.

        :returns: The page, ``None`` before :meth:`load_db`.
        :rtype: :class:`~harness_designer.ui.editor_db.wire_marker.WireMarkersPage`
        """

        return self._ui_obj.wire_markers


class EditorDBPanel(QtWidgets.QTabWidget):
    """
    The tab widget with one page per catalog part type.

    The pages are built by :meth:`load_db` and are then available as
    ``accessories``, ``boots``, ``bundle_covers``, ``covers``, ``cpa_locks``,
    ``housings``, ``seals``, ``splices``, ``terminals``, ``tpa_locks``,
    ``transitions``, ``wires`` and ``wire_markers``. The tabs can be moved and the
    tab bar scrolls.
    """

    @_check_types.do
    def __init__(self, parent: "_mainframe.MainFrame"):
        """
        Create the tab widget with no pages yet.

        :param parent: Main application window.
        :type parent: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        super().__init__(parent)

        self.g_db: "_global_db.GLBTables" = None
        self.mainframe = parent

        self.accessories: _accessory.AccessoriesPage = None
        self.boots: _boot.BootsPage = None
        self.bundle_covers: _bundle_cover.BundleCoversPage = None
        self.covers: _cover.CoversPage = None
        self.cpa_locks: _cpa_lock.CPALocksPage = None
        self.housings: _housing.HousingsPage = None
        self.seals: _seal.SealsPage = None
        self.splices: _splice.SplicesPage = None
        self.terminals: _terminal.TerminalsPage = None
        self.tpa_locks: _tpa_lock.TPALocksPage = None
        self.transitions: _transition.TransitionsPage = None
        self.wires: _wire.WiresPage = None
        self.wire_markers: _wire_marker.WireMarkersPage = None

        # Tab bar scrolls when there are many tabs (matches AUI_NB_SCROLL_BUTTONS)
        self.setUsesScrollButtons(True)
        self.setMovable(True)  # matches AUI_NB_TAB_MOVE

    @_check_types.do
    def load_db(self, g_db: "_global_db.GLBTables") -> None:
        """
        Create one page per part type and add each as a tab.

        :param g_db: The global parts database tables.
        :type g_db: :class:`~harness_designer.database.global_db.GLBTables`
        """

        self.g_db = g_db

        self.accessories = _accessory.AccessoriesPage(
            self, self.mainframe, 'Accessory', g_db.accessories_table)
        self.addTab(self.accessories, 'Accessories')

        self.boots = _boot.BootsPage(
            self, self.mainframe, 'Boots', g_db.boots_table)
        self.addTab(self.boots, 'Boots')

        self.bundle_covers = _bundle_cover.BundleCoversPage(
            self, self.mainframe, 'Bundle Cover', g_db.bundle_covers_table)
        self.addTab(self.bundle_covers, 'Bundle Covers')

        self.covers = _cover.CoversPage(
            self, self.mainframe, 'Cover', g_db.covers_table)
        self.addTab(self.covers, 'Covers')

        self.cpa_locks = _cpa_lock.CPALocksPage(
            self, self.mainframe, 'CPA Lock', g_db.cpa_locks_table)
        self.addTab(self.cpa_locks, 'CPA Locks')

        self.housings = _housing.HousingsPage(
            self, self.mainframe, 'Housing', g_db.housings_table)
        self.addTab(self.housings, 'Housings')

        self.seals = _seal.SealsPage(
            self, self.mainframe, 'Seal', g_db.seals_table)
        self.addTab(self.seals, 'Seals')

        self.splices = _splice.SplicesPage(
            self, self.mainframe, 'Splice', g_db.splices_table)
        self.addTab(self.splices, 'Splices')

        self.terminals = _terminal.TerminalsPage(
            self, self.mainframe, 'Terminal', g_db.terminals_table)
        self.addTab(self.terminals, 'Terminals')

        self.tpa_locks = _tpa_lock.TPALocksPage(
            self, self.mainframe, 'TPA Lock', g_db.tpa_locks_table)
        self.addTab(self.tpa_locks, 'TPA Locks')

        self.transitions = _transition.TransitionsPage(
            self, self.mainframe, 'Transition', g_db.transitions_table)
        self.addTab(self.transitions, 'Transitions')

        self.wires = _wire.WiresPage(
            self, self.mainframe, 'Wire', g_db.wires_table)
        self.addTab(self.wires, 'Wires')

        self.wire_markers = _wire_marker.WireMarkersPage(
            self, self.mainframe, 'Wire Marker', g_db.wire_markers_table)
        self.addTab(self.wire_markers, 'Wire Markers')

    @_check_types.do
    def Refresh(self, *_, **__) -> None:
        """
        Schedule a repaint of the panel.

        Any arguments are accepted and ignored.

        :param _: Ignored positional arguments.

        :param __: Ignored keyword arguments.
        """

        self.update()
