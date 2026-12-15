# © 2025-2026 Kevin G. Schlosser

"""
The object browser dock: a searchable tree of the objects in the project.

The tree has one top-level item per object category. Under each object are its
properties' related objects (cross-references). Items hold only weak references,
so they are pruned when an object dies. Selecting an item selects the object in
every editor.
"""

from typing import TYPE_CHECKING, Any, Union as _Union

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

import re
import weakref

from ...objects import boot as _boot
from ...objects import bundle as _bundle
from ...objects import cable as _cable
from ...objects import cavity as _cavity
from ...objects import circuit as _circuit
from ...objects import cover as _cover
from ...objects import cpa_lock as _cpa_lock
from ...objects import housing as _housing
from ...objects import note as _note
from ...objects import seal as _seal
from ...objects import splice as _splice
from ...objects import terminal as _terminal
from ...objects import tpa_lock as _tpa_lock
from ...objects import transition as _transition
from ...objects import wire as _wire
from ...objects import wire_marker as _wire_marker
from ...objects import wire_service_loop as _wire_service_loop

from .. import dock_base as _dock_base
from ... import app as _app
from ... import check_types as _check_types
from ...objects import object_base as _object_base

if TYPE_CHECKING:
    from .. import mainframe as _mainframe
    from ...database.project_db import pjt_bases as _pjt_bases
    from ...database.project_db import pjt_bundle as _pjt_bundle
    from ...database.project_db import pjt_cavity as _pjt_cavity
    from ...database.common_db import callback as _callback
    from ...database.project_db import pjt_circuit as _pjt_circuit
    from ...database.project_db import pjt_splice as _pjt_splice
    from ...database.project_db import pjt_terminal as _pjt_terminal
    from ...database.project_db import pjt_transition as _pjt_transition
    from ...database.project_db import pjt_wire as _pjt_wire


# Matches a ':' or '.' used as a search path level marker -- only when it
# has no adjacent whitespace, which is what distinguishes a marker from a
# literal character in a name (e.g. "Housing 1.5"). See
# ObjectBrowserPanel._split_path_query.
_PATH_SEPARATOR_RE = re.compile(r'(?<=\S)[:.](?=\S)')


class ObjectBrowser(_dock_base.DockBase):
    """
    The object browser's dock, titled "Object Browser".

    A :class:`~harness_designer.ui.dock_base.DockBase` holding an
    :class:`ObjectBrowserPanel`, placed in the left dock area. Its methods forward
    to the panel and run on the main thread whatever thread calls them.
    """

    @_check_types.do
    def __init__(self, mainframe: "_mainframe.MainFrame"):
        """
        Build the panel and the dock around it.

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self._ui_obj = ObjectBrowserPanel(mainframe)
        super().__init__(mainframe, 'Object Browser', 'object_browser',
                         QtCore.Qt.DockWidgetArea.LeftDockWidgetArea)

    @_app.call_on_main_now
    @_check_types.do
    def add_boot(self, obj: _boot.Boot) -> None:
        """
        List a boot in the tree.

        :param obj: The boot.
        :type obj: :class:`~harness_designer.objects.boot.Boot`
        """

        self._ui_obj.add_boot(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_bundle(self, obj: _bundle.Bundle) -> None:
        """
        List a bundle in the tree.

        :param obj: The bundle.
        :type obj: :class:`~harness_designer.objects.bundle.Bundle`
        """

        self._ui_obj.add_bundle(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_cavity(self, obj: _cavity.Cavity) -> None:
        """
        List a cavity in the tree.

        :param obj: The cavity.
        :type obj: :class:`~harness_designer.objects.cavity.Cavity`
        """

        self._ui_obj.add_cavity(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_circuit(self, obj: _circuit.Circuit) -> None:
        """
        List a circuit in the tree.

        :param obj: The circuit.
        :type obj: :class:`~harness_designer.objects.circuit.Circuit`
        """

        self._ui_obj.add_circuit(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_cover(self, obj: _cover.Cover) -> None:
        """
        List a cover in the tree.

        :param obj: The cover.
        :type obj: :class:`~harness_designer.objects.cover.Cover`
        """

        self._ui_obj.add_cover(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_cpa_lock(self, obj: _cpa_lock.CPALock) -> None:
        """
        List a CPA lock in the tree.

        :param obj: The CPA lock.
        :type obj: :class:`~harness_designer.objects.cpa_lock.CPALock`
        """

        self._ui_obj.add_cpa_lock(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_housing(self, obj: _housing.Housing) -> None:
        """
        List a housing in the tree.

        :param obj: The housing.
        :type obj: :class:`~harness_designer.objects.housing.Housing`
        """

        self._ui_obj.add_housing(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_note(self, obj: _note.Note) -> None:
        """
        List a note in the tree.

        :param obj: The note.
        :type obj: :class:`~harness_designer.objects.note.Note`
        """

        self._ui_obj.add_note(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_seal(self, obj: _seal.Seal) -> None:
        """
        List a seal in the tree.

        :param obj: The seal.
        :type obj: :class:`~harness_designer.objects.seal.Seal`
        """

        self._ui_obj.add_seal(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_splice(self, obj: _splice.Splice) -> None:
        """
        List a splice in the tree.

        :param obj: The splice.
        :type obj: :class:`~harness_designer.objects.splice.Splice`
        """

        self._ui_obj.add_splice(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_terminal(self, obj: _terminal.Terminal) -> None:
        """
        List a terminal in the tree.

        :param obj: The terminal.
        :type obj: :class:`~harness_designer.objects.terminal.Terminal`
        """

        self._ui_obj.add_terminal(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_tpa_lock(self, obj: _tpa_lock.TPALock) -> None:
        """
        List a TPA lock in the tree.

        :param obj: The TPA lock.
        :type obj: :class:`~harness_designer.objects.tpa_lock.TPALock`
        """

        self._ui_obj.add_tpa_lock(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_transition(self, obj: _transition.Transition) -> None:
        """
        List a transition in the tree.

        :param obj: The transition.
        :type obj: :class:`~harness_designer.objects.transition.Transition`
        """

        self._ui_obj.add_transition(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_wire(self, obj: _wire.Wire) -> None:
        """
        List a wire in the tree.

        :param obj: The wire.
        :type obj: :class:`~harness_designer.objects.wire.Wire`
        """

        self._ui_obj.add_wire(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_wire_marker(self, obj: _wire_marker.WireMarker) -> None:
        """
        List a wire marker in the tree.

        :param obj: The wire marker.
        :type obj: :class:`~harness_designer.objects.wire_marker.WireMarker`
        """

        self._ui_obj.add_wire_marker(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_wire_service_loop(self, obj: _wire_service_loop.WireServiceLoop) -> None:
        """
        List a wire service loop under its wire.

        :param obj: The wire service loop.
        :type obj: :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop`
        """

        self._ui_obj.add_wire_service_loop(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_cable(self, obj: _cable.Cable) -> None:
        """
        List a cable in the tree.

        :param obj: The cable.
        :type obj: :class:`~harness_designer.objects.cable.Cable`
        """

        self._ui_obj.add_cable(obj)

    @_app.call_on_main_now
    @_check_types.do
    def refresh_cable(self, obj: _cable.Cable) -> None:
        """
        List a cable's conductors and leads again.

        :param obj: The cable.
        :type obj: :class:`~harness_designer.objects.cable.Cable`
        """

        self._ui_obj.refresh_cable(obj)

    @_app.call_on_main_now
    @_check_types.do
    def reset(self) -> None:
        """
        Empty the tree back to its category items.
        """

        self._ui_obj.reset()

    @_app.call_on_main_now
    @_check_types.do
    def set_selected(self, obj: _Union["_object_base.ObjectBase", None]) -> None:
        """
        Highlight the tree item of an object selected elsewhere.

        :param obj: The selected object, or ``None``.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        self._ui_obj.set_selected(obj)

    @_app.call_on_main_now
    @_check_types.do
    def add_object(self, obj: "_object_base.ObjectBase") -> None:
        """
        Remember an object in the panel's object list.

        The tree is not changed; the ``add_*`` methods of each type do that.

        :param obj: The object.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        self._ui_obj.add_object(obj)

    @_app.call_on_main_now
    @_check_types.do
    def remove_object(self, obj: "_object_base.ObjectBase") -> None:
        """
        Drop an object from the panel's object list.

        :param obj: The object.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        self._ui_obj.remove_object(obj)

    @property
    @_check_types.do
    def editor(self) -> "ObjectBrowserPanel":
        """
        The panel shown in the dock.

        :returns: The browser panel.
        :rtype: :class:`ObjectBrowserPanel`
        """

        return self._ui_obj


class _BrowserTree(QtWidgets.QTreeWidget):
    """
    The tree widget of :class:`ObjectBrowserPanel`.

    Moving to a different item, by clicking it *or* by arrow-key navigation (Qt
    fires the same ``currentItemChanged`` signal either way), selects that item's
    object in every editor, but only after a short delay. This does double duty:

    * A double click is delivered by Qt as a normal press first (the same problem
      and solution as in
      :class:`~harness_designer.ui.editor_db.base.EditorList`), so without the delay
      a double click would select the object (swapping whatever is shown in the
      object editor dock) an instant before opening the properties dialog for it,
      exactly the interaction the user wants kept apart. The wait reuses
      ``EditorDBConfig.double_click_average``, the same learned double-click speed
      ``EditorList`` maintains, so the feel is consistent app-wide instead of a
      second hand-picked constant.
    * Holding an arrow key re-fires ``currentItemChanged`` for every row passed
      over; restarting the same timer on each one means only the row the user
      actually stops on ends up selected and re-centred, instead of every transient
      row along the way.
    """

    _SELECT_MARGIN = 1.5
    _SELECT_MIN_MS = 150

    @_check_types.do
    def __init__(self, panel: "ObjectBrowserPanel"):
        """
        Create the tree and its select timer.

        :param panel: Owning panel, used to resolve tree items to objects.
        :type panel: :class:`ObjectBrowserPanel`
        """

        super().__init__(panel)
        self._panel = panel
        self._pending_ref = None
        self._suspend_current_changed = False

        self._select_timer = QtCore.QTimer(self)
        self._select_timer.setSingleShot(True)
        self._select_timer.timeout.connect(self._fire_pending_select)  # NOQA

        self.currentItemChanged.connect(self._on_current_item_changed)  # NOQA

    @_check_types.do
    def set_current_item_silently(self, item: QtWidgets.QTreeWidgetItem) -> None:
        """
        Make an item current without arming the deferred cross-editor select.

        Qt's ``currentItemChanged`` fires for a programmatic ``setCurrentItem`` exactly
        as for a real click or arrow-key press, and the signal gives no way to tell
        them apart. :meth:`ObjectBrowserPanel._focus_item` (driven by ``set_selected``,
        reflecting a selection that already happened elsewhere, not a fresh click by
        the user) uses this so that focusing an item never restarts the timer of
        :meth:`_on_current_item_changed`. Without it, a selection in progress would
        re-arm itself and fire :meth:`_fire_pending_select` again once the wait had
        passed, re-running ``select_object`` for whatever item happened to be current
        and showing the object editor's wait cursor again for no reason: confirmed
        2026-09-07 as the cause of the busy cursor flickering on repeat during a single
        selection.

        :param item: Item to make current.
        :type item: QtWidgets.QTreeWidgetItem
        """

        self._suspend_current_changed = True
        try:
            self.setCurrentItem(item)
        finally:
            self._suspend_current_changed = False

    @_check_types.do
    def _on_current_item_changed(self, current: QtWidgets.QTreeWidgetItem | None, _previous: QtWidgets.QTreeWidgetItem | None) -> None:
        """
        Schedule, or cancel, the deferred select when the current item changes.

        The change may come from a click or from keyboard navigation.

        :param current: Newly current item, or ``None``.
        :type current: QtWidgets.QTreeWidgetItem | None

        :param _previous: Previously current item (unused).
        :type _previous: QtWidgets.QTreeWidgetItem | None
        """

        if self._suspend_current_changed:
            return

        self._select_timer.stop()
        self._pending_ref = None

        if current is None:
            return

        ref = current.data(0, QtCore.Qt.ItemDataRole.UserRole)
        if ref is None or ref() is None:
            return

        self._pending_ref = ref
        self._select_timer.start(self._select_wait_ms())

    @_check_types.do
    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Cancel the pending select and open the object's properties dialog.

        :param event: Mouse event.
        :type event: QtGui.QMouseEvent
        """

        self._select_timer.stop()
        pending_ref = self._pending_ref
        self._pending_ref = None

        super().mouseDoubleClickEvent(event)

        if (
            event.button() != QtCore.Qt.MouseButton.LeftButton or
            pending_ref is None
        ):
            return

        obj = pending_ref()
        if obj is not None:
            self._panel.open_properties(obj)

    @_check_types.do
    def contextMenuEvent(self, event: QtGui.QContextMenuEvent) -> None:
        """
        Offer the circuit menu when a circuit's own tree item is right-clicked.

        No other item has a menu here.

        :param event: Context menu event.
        :type event: QtGui.QContextMenuEvent
        """

        item = self.itemAt(event.pos())
        if item is None:
            return

        ref = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
        if ref is None:
            return

        obj = self._panel._resolve_object(ref())  # NOQA
        if obj is None or not obj.is_circuit:
            return

        self._panel.show_circuit_menu(obj, event.globalPos())

    @_check_types.do
    def _fire_pending_select(self) -> None:
        """
        Run the deferred select once the double-click window has passed.

        The three editors are refreshed afterwards.
        """

        ref = self._pending_ref
        self._pending_ref = None
        if ref is None:
            return

        obj = ref()
        if obj is not None:
            self._panel.select_object(obj)
            self._panel.mainframe.editor2d.Refresh()
            self._panel.mainframe.editor3d.Refresh()
            self._panel.mainframe.editor_pegboard.Refresh()

    @_check_types.do
    def _select_wait_ms(self) -> int:
        """
        How long to wait for a second click before selecting.

        The wait is the learned double-click average plus margin, clamped between
        :attr:`_SELECT_MIN_MS` and the OS double-click interval; the OS interval until
        an average has been learned.

        :returns: Wait time in milliseconds.
        :rtype: int
        """

        from ..editor_db.base import EditorDBConfig as _EditorDBConfig

        os_interval = QtWidgets.QApplication.doubleClickInterval()
        avg = _EditorDBConfig.double_click_average

        if not avg:
            return os_interval

        return int(
            min(os_interval, max(self._SELECT_MIN_MS, avg * self._SELECT_MARGIN)))


class TreeItem:
    """
    Everything the tree holds for one object: its own item and its mentions.

    An object keeps this so that deleting it removes all of its items.
    """

    @_check_types.do
    def __init__(self, browser: "ObjectBrowserPanel",
                 treeitem: QtWidgets.QTreeWidgetItem, obj: "_object_base.ObjectBase"):
        """
        Record an object's canonical tree item.

        :param browser: The panel that owns the tree.
        :type browser: :class:`ObjectBrowserPanel`

        :param treeitem: The object's own item.
        :type treeitem: QtWidgets.QTreeWidgetItem

        :param obj: The object.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        self._treeitem = treeitem
        self._obj = obj
        self._browser = browser
        self._treeitems = []
        self._callbacks = []

    @_check_types.do
    def add_treeitem(self, treeitem: QtWidgets.QTreeWidgetItem) -> None:
        """
        Record a cross-reference item that mentions the object.

        :param treeitem: The item.
        :type treeitem: QtWidgets.QTreeWidgetItem
        """

        self._treeitems.append(treeitem)

    @_check_types.do
    def discard_treeitem(self, treeitem: QtWidgets.QTreeWidgetItem) -> None:
        """
        Forget a cross-reference item that was taken out of the tree.

        :meth:`delete` then does not go looking for it later. An item that was never
        recorded is ignored.

        :param treeitem: Item previously given to :meth:`add_treeitem`.
        :type treeitem: QtWidgets.QTreeWidgetItem
        """

        try:
            self._treeitems.remove(treeitem)
        except ValueError:
            pass

    @_check_types.do
    def add_callback(self, callback: "_callback.Callback") -> None:
        """
        Tie a database row callback binding to this item's lifetime.

        It is unbound when the item is deleted.

        :param callback: Binding returned by the row's ``bind``.
        :type callback: :class:`~harness_designer.database.common_db.callback.Callback`
        """

        self._callbacks.append(callback)

    @property
    @_check_types.do
    def treeitem(self) -> QtWidgets.QTreeWidgetItem:
        """
        The object's own tree item.

        :returns: The item.
        :rtype: QtWidgets.QTreeWidgetItem
        """

        return self._treeitem

    @property
    @_check_types.do
    def obj(self) -> "_object_base.ObjectBase":
        """
        The object the item stands for.

        :returns: The object.
        :rtype: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        return self._obj

    @_check_types.do
    def set_selected(self) -> None:
        """
        Highlight the object's item in the tree.
        """

        self._browser.set_selected(self._obj)

    @_check_types.do
    def delete(self) -> None:
        """
        Unbind the callbacks and take all of the object's items out of the tree.
        """

        for callback in self._callbacks:
            callback.unbind()

        self._callbacks = []

        self._browser.remove_object(self._obj)

        for treeitem in self._treeitems:
            self._browser.remove_treeitem(treeitem)

        self._browser.remove_treeitem(self._treeitem)


class ObjectBrowserPanel(QtWidgets.QWidget):
    """
    The tree of project objects with its search box.

    Each placed object gets an ``add_<type>`` call that lists it under its category
    with its related objects.
    """

    # Item data role marking an item as the canonical entry for the object
    # it references -- the one under its category (or, for a wire service
    # loop, under its wire) -- as opposed to a plain-text cross-reference
    # mention nested under a *different* object (e.g. "Housing: X" under a
    # Boot). Search only matches canonical entries; see _mark_canonical.
    _CANONICAL_ROLE = QtCore.Qt.ItemDataRole.UserRole + 1

    # Labels shown in the search category dropdown. _category_roots() maps
    # each label to its live category root item, which reset() rebuilds.
    _CATEGORY_ATTRS = (
        ('Boots', '_boots'),
        ('Bundles', '_bundles'),
        ('Cables', '_cables'),
        ('Cavities', '_cavities'),
        ('Circuits', '_circuits'),
        ('Covers', '_covers'),
        ('CPA Locks', '_cpa_locks'),
        ('Housings', '_housings'),
        ('Notes', '_notes'),
        ('Seals', '_seals'),
        ('Splices', '_splices'),
        ('Terminals', '_terminals'),
        ('TPA Locks', '_tpa_locks'),
        ('Transitions', '_transitions'),
        ('Wires', '_wires'),
        ('Wire Markers', '_wire_markers'),
    )

    @_check_types.do
    def __init__(self, parent: "_mainframe.MainFrame"):
        """
        Build the search row, the buttons and the empty tree.

        The category items are made by :meth:`reset`.

        :param parent: Main application window.
        :type parent: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        super().__init__(parent)
        self.mainframe = parent

        self._objects = []
        self._selected = None
        self._search_matches: list[QtWidgets.QTreeWidgetItem] = []
        self._search_index = -1

        self._treectrl = _BrowserTree(self)
        self._treectrl.setHeaderHidden(True)
        self._treectrl.setRootIsDecorated(True)
        self._treectrl.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)

        # Set when Qt destroys the tree widget, so a weakref callback (see
        # __remove_refs) knows it can no longer walk the tree. A plain
        # function, not a method of this class: when the whole panel is
        # deleted its own connections are dropped before its child widgets
        # are destroyed, so a method of this class would never be called.
        self._tree_destroyed = False

        def on_tree_destroyed(*_args: tuple[Any]) -> None:
            """
            Record that Qt has destroyed the tree widget.

            :param _args: Signal arguments; ignored.
            :type _args: tuple[typing.Any]
            """

            self._tree_destroyed = True

        self._treectrl.destroyed.connect(on_tree_destroyed)  # NOQA

        self._search_edit = QtWidgets.QLineEdit(self)
        self._search_edit.setPlaceholderText('Search...')
        self._search_edit.textChanged.connect(self._reset_search)  # NOQA
        self._search_edit.returnPressed.connect(self._on_search_clicked)  # NOQA

        self._search_category = QtWidgets.QComboBox(self)
        self._search_category.addItem('All Categories')
        for label, attr in self._CATEGORY_ATTRS:
            self._search_category.addItem(label)
        self._search_category.currentIndexChanged.connect(self._reset_search)  # NOQA

        self._search_button = QtWidgets.QPushButton('Search', self)
        self._search_button.clicked.connect(self._on_search_clicked)  # NOQA

        self._search_status = QtWidgets.QLabel('', self)

        self._expand_all_button = QtWidgets.QPushButton('Expand All', self)
        self._expand_all_button.clicked.connect(self._treectrl.expandAll)  # NOQA

        self._collapse_all_button = QtWidgets.QPushButton('Collapse All', self)
        self._collapse_all_button.clicked.connect(self._treectrl.collapseAll)  # NOQA

        search_row = QtWidgets.QHBoxLayout()
        search_row.addWidget(self._search_edit, 1)
        search_row.addWidget(self._search_category)
        search_row.addWidget(self._search_button)

        status_row = QtWidgets.QHBoxLayout()
        status_row.addWidget(self._search_status, 1)
        status_row.addWidget(self._expand_all_button)
        status_row.addWidget(self._collapse_all_button)

        h_layout = QtWidgets.QHBoxLayout()
        v_layout = QtWidgets.QVBoxLayout(self)

        v_layout.addLayout(search_row)
        v_layout.addLayout(status_row)

        h_layout.addWidget(self._treectrl)
        v_layout.addLayout(h_layout)

        self._boots: QtWidgets.QTreeWidgetItem | None = None
        self._bundles: QtWidgets.QTreeWidgetItem | None = None
        self._cavities: QtWidgets.QTreeWidgetItem | None = None
        self._circuits: QtWidgets.QTreeWidgetItem | None = None
        self._covers: QtWidgets.QTreeWidgetItem | None = None
        self._cpa_locks: QtWidgets.QTreeWidgetItem | None = None
        self._housings: QtWidgets.QTreeWidgetItem | None = None
        self._notes: QtWidgets.QTreeWidgetItem | None = None
        self._seals: QtWidgets.QTreeWidgetItem | None = None
        self._splices: QtWidgets.QTreeWidgetItem | None = None
        self._terminals: QtWidgets.QTreeWidgetItem | None = None
        self._tpa_locks: QtWidgets.QTreeWidgetItem | None = None
        self._transitions: QtWidgets.QTreeWidgetItem | None = None
        self._wires: QtWidgets.QTreeWidgetItem | None = None
        self._wire_markers: QtWidgets.QTreeWidgetItem | None = None
        self._weakrefs = []

        # Circuits whose member listing needs rebuilding, by circuit row id --
        # see _on_circuit_members_changed.
        self._dirty_circuits: dict[bytes, weakref.ref] = {}

    @_check_types.do
    def _append_item(self, parent: QtWidgets.QTreeWidgetItem, label: str,  # NOQA
                     has_children: bool = False) -> QtWidgets.QTreeWidgetItem:
        """
        Append a new item under another item.

        :param parent: Item to append to.
        :type parent: QtWidgets.QTreeWidgetItem

        :param label: Text of the new item.
        :type label: str

        :param has_children: Whether to show the expand indicator even with no
                             children.
        :type has_children: bool

        :returns: The new item.
        :rtype: QtWidgets.QTreeWidgetItem
        """

        item = QtWidgets.QTreeWidgetItem(parent, [label])
        if has_children:
            item.setChildIndicatorPolicy(
                QtWidgets.QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)

        return item

    @_check_types.do
    def _append_top_level_item(self, label: str,  # NOQA
                               has_children: bool = False) -> QtWidgets.QTreeWidgetItem:
        """
        Append a category item directly under the tree's invisible root.

        Kept separate instead of loosening the ``parent`` annotation of
        :meth:`_append_item`, which is called far more often with a real item; this
        case is used only by :meth:`reset`.

        :param label: Text of the category.
        :type label: str

        :param has_children: Whether to show the expand indicator even with no
                             children.
        :type has_children: bool

        :returns: The new item.
        :rtype: QtWidgets.QTreeWidgetItem
        """

        item = QtWidgets.QTreeWidgetItem(self._treectrl, [label])
        if has_children:
            item.setChildIndicatorPolicy(
                QtWidgets.QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)

        return item

    @property
    @_check_types.do
    def _tree_root(self) -> QtWidgets.QTreeWidgetItem:
        """
        The tree's own invisible root item.

        Its children are the category items (Boots, Bundles, ...); there is no visible
        "root" item wrapping them. Used by the whole-tree walks
        (:meth:`remove_treeitem`, ``__remove_refs``, :meth:`_find_path_matches`,
        :meth:`_find_name_matches`).

        :returns: The invisible root item.
        :rtype: QtWidgets.QTreeWidgetItem
        """

        return self._treectrl.invisibleRootItem()

    @_check_types.do
    def reset(self) -> None:
        """
        Empty the tree and make the category items again.
        """

        self._treectrl.clear()

        self._boots = self._append_top_level_item('Boots', True)
        self._bundles = self._append_top_level_item('Bundles', True)
        self._cables = self._append_top_level_item('Cables', True)
        self._cavities = self._append_top_level_item('Cavities', True)
        self._circuits = self._append_top_level_item('Circuits', True)
        self._covers = self._append_top_level_item('Covers', True)
        self._cpa_locks = self._append_top_level_item('CPA Locks', True)
        self._housings = self._append_top_level_item('Housings', True)
        self._notes = self._append_top_level_item('Notes', True)
        self._seals = self._append_top_level_item('Seals', True)
        self._splices = self._append_top_level_item('Splices', True)
        self._terminals = self._append_top_level_item('Terminals', True)
        self._tpa_locks = self._append_top_level_item('TPA Locks', True)
        self._transitions = self._append_top_level_item('Transitions', True)
        self._wires = self._append_top_level_item('Wires', True)
        self._wire_markers = self._append_top_level_item('Wire Markers', True)

        self._weakrefs = []
        self._dirty_circuits = {}

    @_check_types.do
    def remove_treeitem(self, treeitem: QtWidgets.QTreeWidgetItem) -> None:
        """
        Take an item out of the tree, wherever it is.

        :param treeitem: The item to remove.
        :type treeitem: QtWidgets.QTreeWidgetItem
        """

        @_check_types.do
        def iter_tree(parent: QtWidgets.QTreeWidgetItem) -> None:
            """
            Remove the wanted item from below a parent item.

            :param parent: Item whose descendants are searched.
            :type parent: QtWidgets.QTreeWidgetItem
            """

            for i in range(parent.childCount() - 1, -1, -1):
                child = parent.child(i)
                if child == treeitem:
                    parent.removeChild(child)
                elif child.childCount() > 0:
                    iter_tree(child)

        iter_tree(self._tree_root)

    @_app.call_on_main_now
    @_check_types.do
    def __remove_refs(self, ref: weakref.ref) -> None:
        """
        Weakref callback: remove the items of objects that have died.

        It runs on the main thread, and does nothing once the tree widget is destroyed.

        :param ref: The dead weak reference.
        :type ref: weakref.ref
        """

        # This runs whenever any tracked object dies, shutdown included,
        # and by then Qt may have destroyed the tree widget (see
        # _tree_destroyed). A weakref callback that raises can't be handled
        # by anything -- Python just prints "Exception ignored" -- so there
        # is nothing left to clean up once the widget is gone.
        if self._tree_destroyed:
            return

        @_check_types.do
        def iter_tree(parent: QtWidgets.QTreeWidgetItem) -> None:
            """
            Remove items with a dead reference from below a parent item.

            :param parent: Item whose descendants are searched.
            :type parent: QtWidgets.QTreeWidgetItem
            """

            for i in range(parent.childCount() - 1, -1, -1):
                child = parent.child(i)
                d_ref = child.data(0, QtCore.Qt.ItemDataRole.UserRole)
                if d_ref is not None:
                    data = d_ref()
                    if data is None:
                        parent.removeChild(child)
                        continue

                if child.childCount() > 0:
                    iter_tree(child)

        iter_tree(self._tree_root)

        try:
            self._weakrefs.remove(ref)
        except ValueError:
            pass

    @_check_types.do
    def _set_data(self, item: QtWidgets.QTreeWidgetItem, ref: weakref.ref) -> None:  # NOQA
        """
        Store the weak reference an item stands for.

        :param item: The tree item.
        :type item: QtWidgets.QTreeWidgetItem

        :param ref: Weak reference to an object or a database row.
        :type ref: weakref.ref
        """

        item.setData(0, QtCore.Qt.ItemDataRole.UserRole, ref)

    @_check_types.do
    def _mark_canonical(self, item: QtWidgets.QTreeWidgetItem) -> None:
        """
        Flag an item as an object's canonical entry.

        See ``_CANONICAL_ROLE``: search can then tell it apart from the mentions of the
        same object nested under unrelated items.

        :param item: Item to flag.
        :type item: QtWidgets.QTreeWidgetItem
        """

        item.setData(0, self._CANONICAL_ROLE, True)

    @staticmethod
    @_check_types.do
    def _set_treeitem(db_obj: "_pjt_bases.PJTEntryBase", treeitem: QtWidgets.QTreeWidgetItem) -> None:
        """
        Record a mention with the object of a database row.

        If the object or its own tree item does not exist yet, the record is made when
        it does.

        :param db_obj: Database row the item mentions.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_bases.PJTEntryBase`

        :param treeitem: The mention item.
        :type treeitem: QtWidgets.QTreeWidgetItem
        """

        obj = db_obj.get_object()

        if obj is None:
            @_check_types.do
            def _set_treeitem(obj_: "_object_base.ObjectBase") -> None:
                """
                Record the mention once the row has its object.

                :param obj_: The row's new object.
                :type obj_: :class:`~harness_designer.objects.object_base.ObjectBase`
                """

                obj_.get_treeitem().add_treeitem(treeitem)

            db_obj.bind_object(_set_treeitem)
        else:
            obj_treeitem = obj.get_treeitem()

            if obj_treeitem is None:
                @_check_types.do
                def _set_treeitem(treeitem_: "TreeItem") -> None:
                    """
                    Record the mention once the object has its tree item.

                    :param treeitem_: The object's new tree record.
                    :type treeitem_: :class:`TreeItem`
                    """

                    treeitem_.add_treeitem(treeitem)

                obj.bind_for_treeitem(_set_treeitem)
            else:
                obj_treeitem.add_treeitem(treeitem)

    # ── Reverse-lookup helpers ──────────────────────────────────────────
    # None of these relationships have a FK the "child" side can read
    # directly (a wire doesn't know its own bundle/splice, a bundle
    # doesn't know its own transitions) -- only the "parent" side does
    # (PJTBundle.wires, PJTSplice.wires, PJTTransitionBranch.bundle), so
    # showing them from the child's own tree entry means scanning the
    # project's full list of the parent type. Only run when building the
    # tree (add_*, not a hot path), so an O(n) scan per lookup is fine.

    @_check_types.do
    def _bundles_containing_wire(self, wire_db_obj: "_pjt_wire.PJTWire") -> list["_pjt_bundle.PJTBundle"]:
        """
        Every bundle this wire is a member of.

        :param wire_db_obj: The wire's row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: The ``pjt_bundles`` rows.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`]
        """

        wire_id = wire_db_obj.db_id
        results = []
        for bundle in self.mainframe.project.bundles:
            bundle_db = bundle.db_obj
            for w in bundle_db.wires:
                if w.db_id == wire_id:
                    results.append(bundle_db)
                    break

        return results

    @_check_types.do
    def _splices_containing_wire(self, wire_db_obj: "_pjt_wire.PJTWire") -> list["_pjt_splice.PJTSplice"]:
        """
        Every splice this wire is attached to.

        :param wire_db_obj: The wire's row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: The ``pjt_splices`` rows.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_splice.PJTSplice`]
        """

        wire_id = wire_db_obj.db_id
        results = []
        for splice in self.mainframe.project.splices:
            splice_db = splice.db_obj
            # PJTSplice.wires is three lists (start side, stop side, branch side), not a flat list
            if any(w.db_id == wire_id for side in splice_db.wires for w in side):
                results.append(splice_db)

        return results

    @_check_types.do
    def _wires_for_terminal(self, terminal_db_obj: "_pjt_terminal.PJTTerminal") -> list["_pjt_wire.PJTWire"]:
        """
        Every wire attached to this terminal.

        :param terminal_db_obj: The terminal's row.
        :type terminal_db_obj: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal`

        :returns: The ``pjt_wires`` rows.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_wire.PJTWire`]
        """

        terminal_id = terminal_db_obj.db_id
        results = []
        for wire in self.mainframe.project.wires:
            wire_db = wire.db_obj
            for t in wire_db.terminals:
                if t.db_id == terminal_id:
                    results.append(wire_db)
                    break

        return results

    @_check_types.do
    def _transitions_for_bundle(self, bundle_db_obj: "_pjt_bundle.PJTBundle") -> list[tuple["_pjt_transition.PJTTransition", int]]:
        """
        Every transition branch this bundle occupies.

        A bundle can occupy more than one branch of the same transition, so a
        transition may appear more than once.

        :param bundle_db_obj: The bundle's row.
        :type bundle_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

        :returns: ``(transition row, branch number)`` pairs.
        :rtype: list[tuple[PJTTransition, int]]
        """

        bundle_id = bundle_db_obj.db_id
        results = []
        for transition in self.mainframe.project.transitions:
            t_db = transition.db_obj
            branches = [t_db.branch1, t_db.branch2, t_db.branch3,
                        t_db.branch4, t_db.branch5, t_db.branch6]

            for i, branch in enumerate(branches):
                if branch is None:
                    continue

                b = branch.bundle
                if b is not None and b.db_id == bundle_id:
                    results.append((t_db, i + 1))

        return results

    @_check_types.do
    def _transitions_for_wire(self, wire_db_obj: "_pjt_wire.PJTWire") -> dict[bytes, list[Any]]:
        """
        The transitions a wire passes through, with their branch numbers.

        They are merged across every bundle the wire belongs to: a wire whose bundle
        passes through the same transition on more than one branch shows every branch
        under that one transition entry (see :meth:`add_wire`).

        :param wire_db_obj: The wire's row.
        :type wire_db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: Transition row id to ``[transition row, [branch numbers]]``.
        :rtype: dict[bytes, list[typing.Any]]
        """

        grouped = {}
        for bundle_db in self._bundles_containing_wire(wire_db_obj):
            for t_db, branch_num in self._transitions_for_bundle(bundle_db):
                entry = grouped.setdefault(t_db.db_id, [t_db, []])
                entry[1].append(branch_num)

        return grouped

    # ── Shared cross-reference builders ─────────────────────────────────
    # A cavity's seal/terminal children (and a terminal's own seal/wires
    # children) are shown in two places -- the canonical Cavities/
    # Terminals entry, and nested inside a housing's own Cavities group
    # (see add_housing) -- built here once so both stay in sync.

    @_check_types.do
    def _build_cavity_children(self, parent_item: QtWidgets.QTreeWidgetItem,
                               cavity_db_obj: "_pjt_cavity.PJTCavity") -> None:
        """
        Add a cavity's seal and seated terminal under an item.

        The terminal is expanded with :meth:`_build_terminal_children`. Used for both
        the entry under Cavities and the one inside a housing, so both stay in step.

        :param parent_item: Item to append under.
        :type parent_item: QtWidgets.QTreeWidgetItem

        :param cavity_db_obj: The cavity's row.
        :type cavity_db_obj: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`
        """

        seal = cavity_db_obj.seal
        if seal is not None:
            ref2 = weakref.ref(seal, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(parent_item, f'Seal: {seal.name}')
            self._set_data(child, ref2)

            self._set_treeitem(seal, child)

        terminal = cavity_db_obj.terminal
        if terminal is not None:
            ref2 = weakref.ref(terminal, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(
                parent_item, f'Terminal: {terminal.name}', True)

            self._set_data(child, ref2)
            self._set_treeitem(terminal, child)

            self._build_terminal_children(child, terminal)

    @_check_types.do
    def _build_terminal_children(self, parent_item: QtWidgets.QTreeWidgetItem,
                                 terminal_db_obj: "_pjt_terminal.PJTTerminal") -> None:
        """
        Add a terminal's seal and attached wires under an item.

        :param parent_item: Item to append under.
        :type parent_item: QtWidgets.QTreeWidgetItem

        :param terminal_db_obj: The terminal's row.
        :type terminal_db_obj: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal`
        """

        seal = terminal_db_obj.seal
        if seal is not None:
            ref2 = weakref.ref(seal, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(parent_item, f'Seal: {seal.name}')
            self._set_data(child, ref2)

            self._set_treeitem(seal, child)

        wires = self._wires_for_terminal(terminal_db_obj)
        if wires:
            wires_treeitem = self._append_item(parent_item, 'Wires', True)

            for wire in wires:
                ref2 = weakref.ref(wire, self.__remove_refs)
                self._weakrefs.append(ref2)
                child = self._append_item(wires_treeitem, f'Wire: {wire.name}')
                self._set_data(child, ref2)

                self._set_treeitem(wire, child)

    @_check_types.do
    def add_boot(self, obj: _boot.Boot) -> None:
        """
        List a boot under Boots, with its housing.

        :param obj: The boot.
        :type obj: :class:`~harness_designer.objects.boot.Boot`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(self._boots, obj.db_obj.name, True)
        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        housing = obj.db_obj.housing
        ref2 = weakref.ref(housing, self.__remove_refs)
        self._weakrefs.append(ref2)

        child = self._append_item(treeitem, f'Housing: {housing.name}')

        self._set_treeitem(housing, child)

        self._set_data(child, ref2)
        self._mark_canonical(treeitem)

        obj.set_treeitem(ti)

    @_check_types.do
    def add_bundle(self, obj: _bundle.Bundle) -> None:
        """
        List a bundle under Bundles, with its transitions and wires.

        :param obj: The bundle.
        :type obj: :class:`~harness_designer.objects.bundle.Bundle`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(self._bundles, obj.db_obj.name, True)
        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        transitions_treeitem = self._append_item(treeitem, 'Transitions', True)

        for t_db, branch_num in self._transitions_for_bundle(obj.db_obj):
            ref2 = weakref.ref(t_db, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(
                transitions_treeitem, f'Transition: {t_db.name} : {branch_num}')

            self._set_data(child, ref2)
            self._set_treeitem(t_db, child)

        wires_treeitem = self._append_item(treeitem, 'Wires', True)

        for wire in obj.db_obj.wires:
            ref2 = weakref.ref(wire, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(wires_treeitem, f'Wire: {wire.name}')
            self._set_data(child, ref2)

            self._set_treeitem(wire, child)

        self._mark_canonical(treeitem)
        obj.set_treeitem(ti)

    @_check_types.do
    def add_cavity(self, obj: _cavity.Cavity) -> None:
        """
        List a cavity under Cavities, with its seal, terminal and housing.

        :param obj: The cavity.
        :type obj: :class:`~harness_designer.objects.cavity.Cavity`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        housing = obj.db_obj.housing

        if housing is not None:
            label = f'Cavity: {housing.name} : {obj.db_obj.name}'
        else:
            label = f'Cavity: {obj.db_obj.name}'

        treeitem = self._append_item(self._cavities, label, True)

        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        self._build_cavity_children(treeitem, obj.db_obj)

        if housing is not None:
            ref2 = weakref.ref(housing, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(treeitem, f'Housing: {housing.name}')

            self._set_treeitem(housing, child)
            self._set_data(child, ref2)

        self._mark_canonical(treeitem)

        obj.set_treeitem(ti)

    @_check_types.do
    def add_cable(self, obj: _cable.Cable) -> None:
        """
        List a cable under Cables.

        It gets a Conductors group with one item per conductor (and the shield), each
        with its circuit and the lead wires attached to it. The conductors are
        selectable like any other object (the object editor shows their own control).
        :meth:`refresh_cable` lists them again when the conductors are made or an end
        is split or joined.

        :param obj: The cable.
        :type obj: :class:`~harness_designer.objects.cable.Cable`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(
            self._cables, obj.db_obj.name, True)

        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        self._fill_cable_children(obj, treeitem)

        self._mark_canonical(treeitem)
        obj.set_treeitem(ti)

    @_check_types.do
    def _fill_cable_children(self, obj: _cable.Cable, treeitem: QtWidgets.QTreeWidgetItem) -> None:
        """
        Add the Conductors group, with an item per conductor, to a cable's item.

        :param obj: The cable.
        :type obj: :class:`~harness_designer.objects.cable.Cable`

        :param treeitem: The cable's tree item.
        :type treeitem: QtWidgets.QTreeWidgetItem
        """

        group = self._append_item(treeitem, 'Conductors', True)

        for node in obj.conductor_objects:
            row = node.db_obj
            label = f'{row.name} (shield)' if row.is_shield else row.name

            node_ref = weakref.ref(node, self.__remove_refs)
            self._weakrefs.append(node_ref)

            item = self._append_item(group, label, True)
            self._set_data(item, node_ref)

            node_ti = TreeItem(self, item, node)

            circuit = row.circuit

            if circuit is not None:
                circuit_ref = weakref.ref(circuit, self.__remove_refs)
                self._weakrefs.append(circuit_ref)

                child = self._append_item(item, f'Circuit: {circuit.name}')
                self._set_data(child, circuit_ref)

                self._set_treeitem(circuit, child)

            leads = node.wires

            if leads:
                leads_item = self._append_item(item, 'Leads', True)

                for lead in leads:
                    lead_ref = weakref.ref(lead, self.__remove_refs)
                    self._weakrefs.append(lead_ref)

                    child = self._append_item(leads_item, f'Wire: {lead.db_obj.name}')
                    self._set_data(child, lead_ref)

            self._mark_canonical(item)
            node.set_treeitem(node_ti)

    @_check_types.do
    def _forget_children(self, item: QtWidgets.QTreeWidgetItem) -> None:
        """
        Remove every descendant of an item from the tree.

        What filling them registered is undone: the weakref of each, a conductor's link
        to its own item, and a mentioned object's record of the mention.

        :param item: The item whose children go.
        :type item: QtWidgets.QTreeWidgetItem
        """

        for i in range(item.childCount() - 1, -1, -1):
            child = item.child(i)

            self._forget_children(child)

            ref = child.data(0, QtCore.Qt.ItemDataRole.UserRole)

            if ref is not None:
                try:
                    self._weakrefs.remove(ref)
                except ValueError:
                    pass

                target = ref()

                if isinstance(target, _object_base.ObjectBase):
                    if target.is_cable_conductor:
                        target._treeitem = None  # NOQA
                elif target is not None:
                    target_obj = target.get_object()

                    if target_obj is not None and target_obj.get_treeitem() is not None:
                        target_obj.get_treeitem().discard_treeitem(child)

            item.removeChild(child)

    @_check_types.do
    def refresh_cable(self, obj: _cable.Cable) -> None:
        """
        List a cable's conductors and leads again.

        What the user had expanded stays expanded. Nothing happens for a cable that is
        not in the tree.

        :param obj: The cable.
        :type obj: :class:`~harness_designer.objects.cable.Cable`
        """

        ti = obj.get_treeitem()

        if ti is None:
            return

        treeitem = ti.treeitem

        # Deleted, or the tree was reset, since.
        if treeitem.treeWidget() is None:
            return

        expanded = set()

        for i in range(treeitem.childCount()):
            group = treeitem.child(i)

            for j in range(group.childCount()):
                if group.child(j).isExpanded():
                    expanded.add(group.child(j).text(0))

        group_expanded = treeitem.childCount() > 0 and treeitem.child(0).isExpanded()

        self._forget_children(treeitem)
        self._fill_cable_children(obj, treeitem)

        if treeitem.childCount() > 0:
            group = treeitem.child(0)
            group.setExpanded(group_expanded)

            for j in range(group.childCount()):
                group.child(j).setExpanded(group.child(j).text(0) in expanded)

    @_check_types.do
    def add_circuit(self, obj: _circuit.Circuit) -> None:
        """
        List a circuit under Circuits, with its members.

        The member listing is rebuilt whenever the circuit's membership changes (see
        :meth:`_on_circuit_members_changed`), so a circuit shown while it is still
        empty fills in as wires join it.

        :param obj: The circuit.
        :type obj: :class:`~harness_designer.objects.circuit.Circuit`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(
            self._circuits, obj.db_obj.label, True)

        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        self._fill_circuit_children(obj, treeitem)

        self._mark_canonical(treeitem)
        obj.set_treeitem(ti)

        ti.add_callback(
            obj.db_obj.bind(self._on_circuit_members_changed, 'members'))

    @_check_types.do
    def _fill_circuit_children(self, obj: _circuit.Circuit, treeitem: QtWidgets.QTreeWidgetItem) -> None:
        """
        Add the member groups under a circuit's tree item.

        The groups are Wires, Cable Conductors, Wire Service Loops, Terminals and
        Splices, with an entry per member.

        :param obj: The circuit.
        :type obj: :class:`~harness_designer.objects.circuit.Circuit`

        :param treeitem: The circuit's tree item.
        :type treeitem: QtWidgets.QTreeWidgetItem
        """

        db_obj = obj.db_obj

        groups = (
            ('Wires', 'Wire', db_obj.wires),
            ('Cable Conductors', 'Conductor', db_obj.cable_conductors),
            ('Wire Service Loops', 'Wire Loop', db_obj.wire_service_loops),
            ('Terminals', 'Terminal', db_obj.terminals),
            ('Splices', 'Splice', db_obj.splices),
        )

        for group_label, item_label, members in groups:
            group_treeitem = self._append_item(treeitem, group_label, True)

            for member in members:
                member_ref = weakref.ref(member, self.__remove_refs)
                self._weakrefs.append(member_ref)

                member_item = self._append_item(
                    group_treeitem, f'{item_label}: {member.name}')

                self._set_data(member_item, member_ref)

                # a conductor's own item (under its cable) is made when the cable is listed; this one is only a mention
                if group_label != 'Cable Conductors':
                    self._set_treeitem(member, member_item)

    @_check_types.do
    def _clear_circuit_children(self, treeitem: QtWidgets.QTreeWidgetItem) -> None:
        """
        Remove every group and member entry under a circuit's tree item.

        What :meth:`_fill_circuit_children` registered for each one is undone (the
        weakref, and the member's own record of the mention), so rebuilding does not
        pile up stale entries.

        :param treeitem: The circuit's tree item.
        :type treeitem: QtWidgets.QTreeWidgetItem
        """

        for i in range(treeitem.childCount() - 1, -1, -1):
            group = treeitem.child(i)

            for j in range(group.childCount() - 1, -1, -1):
                member_item = group.child(j)
                member_ref = member_item.data(0, QtCore.Qt.ItemDataRole.UserRole)

                if member_ref is None:
                    continue

                try:
                    self._weakrefs.remove(member_ref)
                except ValueError:
                    pass

                member = member_ref()
                if member is None:
                    continue

                member_obj = member.get_object()
                if member_obj is None:
                    continue

                member_ti = member_obj.get_treeitem()
                if member_ti is not None:
                    member_ti.discard_treeitem(member_item)

            treeitem.removeChild(group)

    @_app.call_on_main_now
    @_check_types.do
    def _on_circuit_members_changed(self, entry: "_pjt_circuit.PJTCircuit") -> None:
        """
        Arrange a rebuild of a circuit whose members changed.

        Bound to the circuit row's ``'members'`` tag.

        One wire joining a circuit changes membership several times in a row (the wire,
        the terminals at its ends, the start flag), and a merge changes it once per
        member moved. Rebuilding the listing each time would redo the same work over
        and over, so this only records the circuit and arranges a single rebuild for
        when control returns to the event loop.

        :param entry: The circuit whose members changed.
        :type entry: :class:`~harness_designer.database.project_db.pjt_circuit.PJTCircuit`
        """

        if not self._dirty_circuits:
            QtCore.QTimer.singleShot(0, self._flush_circuit_rebuilds)

        self._dirty_circuits[entry.db_id] = weakref.ref(entry)

    @_check_types.do
    def _flush_circuit_rebuilds(self) -> None:
        """
        Rebuild the member listing of every circuit recorded as changed.

        The groups the user had expanded stay expanded.
        """

        dirty = self._dirty_circuits
        self._dirty_circuits = {}

        if self._tree_destroyed:
            return

        for entry_ref in dirty.values():
            entry = entry_ref()
            if entry is None:
                continue

            obj = entry.get_object()
            if obj is None:
                continue

            ti = obj.get_treeitem()
            if ti is None:
                continue

            treeitem = ti.treeitem

            # Deleted (or the tree was reset) since the change was recorded.
            if treeitem.treeWidget() is None:
                continue

            expanded = {
                treeitem.child(i).text(0) for i in range(treeitem.childCount())
                if treeitem.child(i).isExpanded()}

            self._clear_circuit_children(treeitem)
            self._fill_circuit_children(obj, treeitem)

            for i in range(treeitem.childCount()):
                group = treeitem.child(i)
                group.setExpanded(group.text(0) in expanded)

    @_check_types.do
    def show_circuit_menu(self, obj: _circuit.Circuit, global_pos: QtCore.QPoint) -> None:
        """
        Show the right-click menu for a circuit's tree item.

        :param obj: The circuit that was right-clicked.
        :type obj: :class:`~harness_designer.objects.circuit.Circuit`

        :param global_pos: Where to show the menu, in screen coordinates.
        :type global_pos: QtCore.QPoint
        """

        menu = QtWidgets.QMenu(self)

        delete_action = menu.addAction('Delete Circuit')

        if menu.exec(global_pos) is delete_action:
            self._delete_circuit(obj)

    @_check_types.do
    def _delete_circuit(self, obj: _circuit.Circuit) -> None:
        """
        Ask, then delete a circuit.

        Deleting a circuit detaches its members (``PJTCircuit.delete``); it never
        deletes them.

        :param obj: The circuit to delete.
        :type obj: :class:`~harness_designer.objects.circuit.Circuit`
        """

        button = QtWidgets.QMessageBox.question(
            self.mainframe, 'Delete Circuit',
            f'Delete circuit {obj.db_obj.label}?\n\nIts wires, splices, '
            'terminals and wire service loops stay in the project, but no '
            'longer belong to a circuit.')

        if button == QtWidgets.QMessageBox.StandardButton.No:
            return

        # Either path clears the highlight a selected or traced circuit
        # leaves on its members.
        if self.mainframe.get_selected() is obj:
            obj.set_selected(False)
        else:
            obj.highlight(False)

        obj.delete()

    @_check_types.do
    def add_cover(self, obj: _cover.Cover) -> None:
        """
        List a cover under Covers, with its housing.

        :param obj: The cover.
        :type obj: :class:`~harness_designer.objects.cover.Cover`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(
            self._covers, obj.db_obj.name, True)

        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        housing = obj.db_obj.housing
        if housing is not None:
            ref2 = weakref.ref(housing, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(
                treeitem, f'Housing: {housing.name}')

            self._set_data(child, ref2)

            self._set_treeitem(housing, child)

        self._mark_canonical(treeitem)
        obj.set_treeitem(ti)

    @_check_types.do
    def add_cpa_lock(self, obj: _cpa_lock.CPALock) -> None:
        """
        List a CPA lock under CPA Locks, with its housing.

        :param obj: The CPA lock.
        :type obj: :class:`~harness_designer.objects.cpa_lock.CPALock`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(
            self._cpa_locks, obj.db_obj.name, True)

        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        housing = obj.db_obj.housing
        if housing is not None:
            ref2 = weakref.ref(housing, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(
                treeitem, f'Housing: {housing.name}')

            self._set_data(child, ref2)

            self._set_treeitem(housing, child)

        self._mark_canonical(treeitem)
        obj.set_treeitem(ti)

    @_check_types.do
    def add_housing(self, obj: _housing.Housing) -> None:
        """
        List a housing under Housings, with its accessories and cavities.

        The boot, cover, CPA lock, TPA locks and seal it has are listed, then a
        Cavities group.

        :param obj: The housing.
        :type obj: :class:`~harness_designer.objects.housing.Housing`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(
            self._housings, obj.db_obj.name, True)

        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        boot = obj.db_obj.boot
        cover = obj.db_obj.cover
        cpa_lock = obj.db_obj.cpa_lock
        tpa_lock1 = obj.db_obj.tpa_lock1
        tpa_lock2 = obj.db_obj.tpa_lock2
        seal = obj.db_obj.seal
        cavities = obj.db_obj.cavities

        if boot is not None:
            ref2 = weakref.ref(boot, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(treeitem, f'Boot: {boot.name}')
            self._set_data(child, ref2)

            self._set_treeitem(boot, child)

        if cover is not None:
            ref2 = weakref.ref(cover, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(treeitem, f'Cover: {cover.name}')
            self._set_data(child, ref2)

            self._set_treeitem(cover, child)

        if cpa_lock is not None:
            ref2 = weakref.ref(cpa_lock, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(
                treeitem, f'CPA Lock: {cpa_lock.name}')

            self._set_data(child, ref2)

            self._set_treeitem(cpa_lock, child)

        if tpa_lock1 is not None:
            ref2 = weakref.ref(tpa_lock1, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(
                treeitem, f'TPA Lock 1: {tpa_lock1.name}')

            self._set_data(child, ref2)

            self._set_treeitem(tpa_lock1, child)

        if tpa_lock2 is not None:
            ref2 = weakref.ref(tpa_lock2, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(
                treeitem, f'TPA Lock 2: {tpa_lock2.name}')

            self._set_data(child, ref2)

            self._set_treeitem(tpa_lock2, child)

        if seal is not None:
            ref2 = weakref.ref(seal, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(treeitem, f'Seal: {seal.name}')
            self._set_data(child, ref2)

            self._set_treeitem(seal, child)

        cavities_treeitem = self._append_item(
            treeitem, 'Cavities', True)

        for cavity in cavities:
            ref2 = weakref.ref(cavity, self.__remove_refs)
            self._weakrefs.append(ref2)
            cavityitem = self._append_item(
                cavities_treeitem, f'Cavity: {cavity.name}', True)

            self._set_data(cavityitem, ref2)

            self._set_treeitem(cavity, cavityitem)

            self._build_cavity_children(cavityitem, cavity)

        self._mark_canonical(treeitem)
        obj.set_treeitem(ti)

    @_check_types.do
    def add_note(self, obj: _note.Note) -> None:
        """
        List a note under Notes, labelled with its text.

        :param obj: The note.
        :type obj: :class:`~harness_designer.objects.note.Note`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(self._notes, obj.db_obj.notes)
        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        self._mark_canonical(treeitem)
        obj.set_treeitem(ti)

    @_check_types.do
    def add_seal(self, obj: _seal.Seal) -> None:
        """
        List a seal under Seals, with what it sits on.

        Only one of its terminal, cavity or housing is shown, in that order of
        preference.

        :param obj: The seal.
        :type obj: :class:`~harness_designer.objects.seal.Seal`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(
            self._seals, obj.db_obj.name, True)

        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        housing = obj.db_obj.housing
        cavity = obj.db_obj.cavity
        terminal = obj.db_obj.terminal

        if terminal is not None:
            ref2 = weakref.ref(terminal, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(
                treeitem, f'Terminal: {terminal.name}')

            self._set_data(child, ref2)

            self._set_treeitem(terminal, child)

        elif cavity is not None:
            ref2 = weakref.ref(cavity, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(treeitem, f'Cavity: {cavity.name}')
            self._set_data(child, ref2)

            self._set_treeitem(cavity, child)

        elif housing is not None:
            ref2 = weakref.ref(housing, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(
                treeitem, f'Housing: {housing.name}')

            self._set_data(child, ref2)

            self._set_treeitem(housing, child)

        self._mark_canonical(treeitem)
        obj.set_treeitem(ti)

    @_check_types.do
    def add_splice(self, obj: _splice.Splice) -> None:
        """
        List a splice under Splices, with its wires.

        :param obj: The splice.
        :type obj: :class:`~harness_designer.objects.splice.Splice`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(
            self._splices, obj.db_obj.name, True)

        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        # PJTSplice.wires is three lists (the wires on the start, the stop and the branch point), not one
        seen = set()

        for wire in (w for group in obj.db_obj.wires for w in group):
            if wire.db_id in seen:
                continue

            seen.add(wire.db_id)

            ref2 = weakref.ref(wire, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(treeitem, f'Wire: {wire.name}')
            self._set_data(child, ref2)

            self._set_treeitem(wire, child)

        self._mark_canonical(treeitem)
        obj.set_treeitem(ti)

    @_check_types.do
    def add_terminal(self, obj: _terminal.Terminal) -> None:
        """
        List a terminal under Terminals.

        Its cavity, seal, wires and circuit are listed under it.

        :param obj: The terminal.
        :type obj: :class:`~harness_designer.objects.terminal.Terminal`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(
            self._terminals, obj.db_obj.name, True)

        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        cavity = obj.db_obj.cavity
        circuit = obj.db_obj.circuit

        if cavity is not None:
            ref2 = weakref.ref(cavity, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(treeitem, f'Cavity: {cavity.name}')
            self._set_data(child, ref2)

            self._set_treeitem(cavity, child)

        self._build_terminal_children(treeitem, obj.db_obj)

        if circuit is not None:
            ref2 = weakref.ref(circuit, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(treeitem, f'Circuit: {circuit.name}')
            self._set_data(child, ref2)

            self._set_treeitem(circuit, child)

        self._mark_canonical(treeitem)
        obj.set_treeitem(ti)

    @_check_types.do
    def add_tpa_lock(self, obj: _tpa_lock.TPALock) -> None:
        """
        List a TPA lock under TPA Locks, with its housing.

        :param obj: The TPA lock.
        :type obj: :class:`~harness_designer.objects.tpa_lock.TPALock`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(
            self._tpa_locks, obj.db_obj.name, True)

        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        housing = obj.db_obj.housing
        ref2 = weakref.ref(housing, self.__remove_refs)
        self._weakrefs.append(ref2)
        child = self._append_item(treeitem, f'Housing: {housing.name}')
        self._set_data(child, ref2)

        self._set_treeitem(housing, child)

        self._mark_canonical(treeitem)
        obj.set_treeitem(ti)

    @_check_types.do
    def add_transition(self, obj: _transition.Transition) -> None:
        """
        List a transition under Transitions, with each branch.

        Each branch shows its bundle and wires.

        :param obj: The transition.
        :type obj: :class:`~harness_designer.objects.transition.Transition`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(
            self._transitions, obj.db_obj.name, True)

        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        branches = [obj.db_obj.branch1, obj.db_obj.branch2, obj.db_obj.branch3,
                    obj.db_obj.branch4, obj.db_obj.branch5, obj.db_obj.branch6]

        for i, branch in enumerate(branches):
            if branch is None:
                continue

            branch_treeitem = self._append_item(
                treeitem, f'Branch {i + 1}', True)

            bundle = branch.bundle
            if bundle is not None:
                ref2 = weakref.ref(bundle, self.__remove_refs)
                self._weakrefs.append(ref2)
                child = self._append_item(
                    branch_treeitem, f'Bundle: {bundle.name}')

                self._set_data(child, ref2)

                self._set_treeitem(bundle, child)

            wires_treeitem = self._append_item(
                branch_treeitem, 'Wires', True)

            for wire in branch.wires:
                ref2 = weakref.ref(wire, self.__remove_refs)
                self._weakrefs.append(ref2)
                child = self._append_item(
                    wires_treeitem, f'Wire: {wire.name}')

                self._set_data(child, ref2)

                self._set_treeitem(wire, child)

        self._mark_canonical(treeitem)
        obj.set_treeitem(ti)

    @_check_types.do
    def add_wire(self, obj: _wire.Wire) -> None:
        """
        List a wire under Wires, with its related objects.

        The circuit, terminals, splices, bundles, transitions and wire markers are
        listed under it.

        :param obj: The wire.
        :type obj: :class:`~harness_designer.objects.wire.Wire`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(
            self._wires, obj.db_obj.name, True)

        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        terminals = obj.db_obj.terminals
        circuit = obj.db_obj.circuit
        wire_markers = obj.db_obj.wire_markers

        if circuit is not None:
            ref2 = weakref.ref(circuit, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(treeitem, f'Circuit: {circuit.name}')
            self._set_data(child, ref2)

            self._set_treeitem(circuit, child)

        terminals_treeitem = self._append_item(
            treeitem, 'Terminals', True)

        for terminal in terminals:
            ref2 = weakref.ref(terminal, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(
                terminals_treeitem, f'Terminal: {terminal.name}')

            self._set_data(child, ref2)

            self._set_treeitem(terminal, child)

        splices_treeitem = self._append_item(
            treeitem, 'Splices', True)

        for splice in self._splices_containing_wire(obj.db_obj):
            ref2 = weakref.ref(splice, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(
                splices_treeitem, f'Splice: {splice.name}')

            self._set_data(child, ref2)

            self._set_treeitem(splice, child)

        bundles_treeitem = self._append_item(
            treeitem, 'Bundles', True)

        for bundle in self._bundles_containing_wire(obj.db_obj):
            ref2 = weakref.ref(bundle, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(
                bundles_treeitem, f'Bundle: {bundle.name}')

            self._set_data(child, ref2)

            self._set_treeitem(bundle, child)

        transitions_treeitem = self._append_item(
            treeitem, 'Transitions', True)

        for t_db, branch_nums in self._transitions_for_wire(obj.db_obj).values():
            ref2 = weakref.ref(t_db, self.__remove_refs)
            self._weakrefs.append(ref2)
            t_item = self._append_item(
                transitions_treeitem, f'Transition: {t_db.name}', True)

            self._set_data(t_item, ref2)
            self._set_treeitem(t_db, t_item)

            for branch_num in sorted(branch_nums):
                self._append_item(t_item, f'Branch: {branch_num}')

        markers_treeitem = self._append_item(
            treeitem, 'Wire Markers', True)

        for marker in wire_markers:
            ref2 = weakref.ref(marker, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(
                markers_treeitem, f'Marker: {marker.name}')

            self._set_data(child, ref2)

            self._set_treeitem(marker, child)

        self._mark_canonical(treeitem)
        obj.set_treeitem(ti)

    @_check_types.do
    def add_wire_marker(self, obj: _wire_marker.WireMarker) -> None:
        """
        List a wire marker under Wire Markers, with its wire.

        :param obj: The wire marker.
        :type obj: :class:`~harness_designer.objects.wire_marker.WireMarker`
        """

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(
            self._wire_markers, obj.db_obj.name, True)

        ti = TreeItem(self, treeitem, obj)

        self._set_data(treeitem, ref)

        wire = obj.db_obj.wire
        ref2 = weakref.ref(wire, self.__remove_refs)
        self._weakrefs.append(ref2)
        child = self._append_item(treeitem, f'Wire: {wire.name}')
        self._set_data(child, ref2)

        self._set_treeitem(wire, child)

        self._mark_canonical(treeitem)
        obj.set_treeitem(ti)

    @_check_types.do
    def add_wire_service_loop(self, obj: _wire_service_loop.WireServiceLoop) -> None:
        """
        List a wire service loop as a child of the wire it is attached to.

        A wire has at most one service loop, so loops are not a category of their own
        the way boots and seals are; each is shown under its wire's tree item. The
        wire's own item must already exist (``add_wire`` runs first, both during
        project load and for an interactive add onto an already placed wire);
        otherwise nothing is done.

        :param obj: The wire service loop.
        :type obj: :class:`~harness_designer.objects.wire_service_loop.WireServiceLoop`
        """

        wire = obj.db_obj.wire
        if wire is None:
            return

        wire_obj = wire.get_object()
        if wire_obj is None:
            return

        wire_treeitem = wire_obj.get_treeitem()
        if wire_treeitem is None:
            return

        ref = weakref.ref(obj, self.__remove_refs)
        self._weakrefs.append(ref)

        treeitem = self._append_item(wire_treeitem.treeitem,
                                     f'Wire Service Loop: {obj.db_obj.name}',
                                     True)

        self._set_data(treeitem, ref)

        ti = TreeItem(self, treeitem, obj)

        terminal = obj.db_obj.terminal
        circuit = obj.db_obj.circuit

        if terminal is not None:
            ref2 = weakref.ref(terminal, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(
                treeitem, f'Terminal: {terminal.name}')

            self._set_data(child, ref2)

            self._set_treeitem(terminal, child)

        if circuit is not None:
            ref2 = weakref.ref(circuit, self.__remove_refs)
            self._weakrefs.append(ref2)
            child = self._append_item(treeitem, f'Circuit: {circuit.name}')
            self._set_data(child, ref2)

            self._set_treeitem(circuit, child)

        self._mark_canonical(treeitem)
        obj.set_treeitem(ti)

    @_check_types.do
    def set_selected(self, obj: _Union["_object_base.ObjectBase", None]) -> None:
        """
        Reflect a selection made in one of the editors.

        The tree is expanded down to the object's item, which is highlighted and
        scrolled into view. The main window calls this for every selection change,
        including this panel's own: :meth:`select_object` calls it directly a second
        time after ``obj.set_selected(True)`` to make sure the tree ends up showing the
        object actually clicked, even if that object's selection cascade redirects the
        real selection elsewhere (e.g. a seated terminal's selection redirecting to its
        cavity or housing). Being called more than once per click is fine:
        :meth:`_focus_item` moves the tree with
        :meth:`_BrowserTree.set_current_item_silently`, so none of these calls re-arms
        the tree's deferred select timer (see that method for why a plain
        ``setCurrentItem`` would cause a reentrant, runaway busy-cursor flicker).

        :param obj: Newly selected object, or ``None`` on deselect.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        if obj is None:
            self._treectrl.clearSelection()
            self._treectrl.setCurrentItem(None)
            return

        treeitem = obj.get_treeitem()
        if treeitem is None:
            # object types the browser has no category for (project,
            # generic, project_model, wire_layout, bundle_layout) and
            # gizmo objects (RotationRings, MoveArrows) never get one
            return

        self._focus_item(treeitem.treeitem)

    @_check_types.do
    def _expand_ancestors(self, item: QtWidgets.QTreeWidgetItem) -> None:
        """
        Expand every ancestor of an item so that it is visible.

        :param item: Item to reveal.
        :type item: QtWidgets.QTreeWidgetItem
        """

        parent = item.parent()
        while parent is not None:
            parent.setExpanded(True)
            parent = parent.parent()

    @_check_types.do
    def _focus_item(self, item: QtWidgets.QTreeWidgetItem) -> None:
        """
        Expand down to an item, make it current and scroll it into view.

        Shared by :meth:`set_selected` (a selection made in an editor) and
        :meth:`_goto_match` (a search hit).

        :param item: Item to focus.
        :type item: QtWidgets.QTreeWidgetItem
        """

        self._expand_ancestors(item)
        self._treectrl.set_current_item_silently(item)
        self._treectrl.scrollToItem(item)

    @_check_types.do
    def _resolve_object(self, obj: _Union["_pjt_bases.PJTEntryBase", "_object_base.ObjectBase", None]) -> _Union["_object_base.ObjectBase", None]:
        """
        Turn what a tree item refers to into the object itself.

        Canonical entries (see :meth:`_mark_canonical`) refer to the object, but
        cross-reference children (e.g. "Housing: X" under a cavity, or "Cavity: X"
        under a housing) mostly refer to the database row. Rows have ``get_object()``
        to get back to their object;
        :class:`~harness_designer.objects.object_base.ObjectBase` does not, which is
        what tells the two apart here.

        :param obj: Value of a tree item's weak reference.
        :type obj: :class:`~harness_designer.database.project_db.pjt_bases.PJTEntryBase` | :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: The object, or ``None``.
        :rtype: :class:`~harness_designer.objects.object_base.ObjectBase` | None
        """

        if obj is None:
            return None

        if isinstance(obj, _object_base.ObjectBase):
            return obj

        return obj.get_object()

    @_check_types.do
    def select_object(self, obj: "_object_base.ObjectBase") -> None:
        """
        Make an object the active selection in every editor.

        Called once a single click's double-click window has passed with no second
        click, and for a search hit.

        :param obj: Object, or database row, whose tree item was clicked.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        obj = self._resolve_object(obj)
        if obj is None:
            return

        curr_selected = self.mainframe.get_selected()

        if obj is curr_selected:
            return

        self.mainframe._selection_source_editor = 'object_browser'  # NOQA

        if curr_selected is not None:
            curr_selected.set_selected(False)

        obj.set_selected(True)

        # obj.set_selected(True)'s own cascade can end up reflecting a
        # DIFFERENT object as the real selection than obj itself (e.g. a
        # seated terminal's selection redirecting to its cavity/housing
        # somewhere downstream) -- this call makes sure the tree still
        # ends up showing the object actually clicked here, regardless
        # of what the rest of the cascade decided. Calling set_selected
        # twice for one click is fine; what actually caused the earlier
        # busy-cursor flicker was setCurrentItem re-arming the tree's own
        # deferred select timer each time -- fixed at the source in
        # _focus_item/_BrowserTree.set_current_item_silently instead of
        # here, so this stays.
        self.set_selected(obj)

    @_check_types.do
    def open_properties(self, obj: "_object_base.ObjectBase") -> None:
        """
        Open the modeless properties dialog of an object.

        The current selection is not touched, so the object editor dock can keep
        showing a different object. Called on double click.

        :param obj: Object, or database row, whose tree item was double-clicked.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        obj = self._resolve_object(obj)
        if obj is None:
            return

        from ...objects.objects_3d import menu_ops as _menu_ops

        _menu_ops.show_properties_for_object(self.mainframe, obj)

    @_check_types.do
    def _category_roots(self) -> dict[str, QtWidgets.QTreeWidgetItem]:
        """
        Map each category label to its current root item.

        Resolved fresh on every call rather than cached, since :meth:`reset` replaces
        every category item.

        :returns: Category label to item.
        :rtype: dict[str, QtWidgets.QTreeWidgetItem]
        """

        return {
            'Boots': self._boots,
            'Bundles': self._bundles,
            'Cables': self._cables,
            'Cavities': self._cavities,
            'Circuits': self._circuits,
            'Covers': self._covers,
            'CPA Locks': self._cpa_locks,
            'Housings': self._housings,
            'Notes': self._notes,
            'Seals': self._seals,
            'Splices': self._splices,
            'Terminals': self._terminals,
            'TPA Locks': self._tpa_locks,
            'Transitions': self._transitions,
            'Wires': self._wires,
            'Wire Markers': self._wire_markers,
        }

    @_check_types.do
    def _ancestor_category(self, item: QtWidgets.QTreeWidgetItem) -> QtWidgets.QTreeWidgetItem | None:
        """
        Return the category item an item lives under.

        It walks up to the nearest ancestor that is a category root: a wire service
        loop's item, for example, is a child of its wire's item, itself a child of
        "Wires", two levels up.

        :param item: Item to categorize.
        :type item: QtWidgets.QTreeWidgetItem

        :returns: The category item, or ``None``.
        :rtype: QtWidgets.QTreeWidgetItem | None
        """

        roots = self._category_roots().values()

        parent = item.parent()
        while parent is not None:
            for root in roots:
                if root is parent:
                    return parent

            parent = parent.parent()

        return None

    @_check_types.do
    def _find_matches(self, keyword: str,
                      category_label: str) -> list[QtWidgets.QTreeWidgetItem]:
        """
        Return the search hits, trying a path search before a plain name search.

        The text may use ``:`` or ``.`` as a level marker to walk down the tree as
        displayed: ``"Housing 1:Cavity 1"`` finds items under "Housing 1" (any depth,
        including mentions such as "Cavity: Cavity 1") that contain "Cavity 1". A
        marker only counts with no adjacent whitespace, so
        ``"Housing 1 : Cavity 1"`` is one plain string. If there is no marker, or the
        path search finds nothing (the character was part of a real name, e.g.
        "Housing 1.5"), the whole text is matched against each *canonical* item's
        label; mentions never match in that fallback.

        :param keyword: Lowercased search text.
        :type keyword: str

        :param category_label: Combo box selection; ``'All Categories'`` (or anything
                               without a category item) searches everything.
        :type category_label: str

        :returns: The matching items.
        :rtype: list[QtWidgets.QTreeWidgetItem]
        """

        segments = self._split_path_query(keyword)

        if len(segments) > 1:
            path_matches = self._find_path_matches(segments, category_label)
            if path_matches:
                return path_matches

        return self._find_name_matches(keyword, category_label)

    @_check_types.do
    def _split_path_query(self, keyword: str) -> list[str]:
        """
        Split search text on a ``:`` or ``.`` level marker.

        Either character works and both can be mixed; a character only counts as a
        marker when it has no adjacent whitespace, which tells it apart from a literal
        character in a name.

        :param keyword: Search text (already lowercased).
        :type keyword: str

        :returns: The segments, or ``[keyword]`` when there is no marker.
        :rtype: list[str]
        """

        segments = [s for s in _PATH_SEPARATOR_RE.split(keyword) if s]
        return segments if len(segments) > 1 else [keyword]

    @_check_types.do
    def _find_path_matches(self, segments: list[str],
                           category_label: str) -> list[QtWidgets.QTreeWidgetItem]:
        """
        Resolve a marker-separated path, one segment per tree level.

        Every item, canonical or mention, is fair game: the point is to follow the tree
        as displayed, and a housing's cavities, for instance, appear under it only as
        mentions (their canonical entries are under "Cavities").

        :param segments: Path segments from top to bottom.
        :type segments: list[str]

        :param category_label: Restricts the first segment's search as
                               :meth:`_find_name_matches` does; later segments only
                               search inside items already found.
        :type category_label: str

        :returns: The matching items.
        :rtype: list[QtWidgets.QTreeWidgetItem]
        """

        category_root = self._category_roots().get(category_label)
        if category_root is not None:
            start = category_root
        else:
            start = self._tree_root

        if start is None:
            return []

        candidates = self._items_containing(start, segments[0])

        for segment in segments[1:]:
            next_candidates = []
            for candidate in candidates:
                next_candidates.extend(self._items_containing(candidate, segment))

            candidates = next_candidates
            if not candidates:
                break

        return candidates

    @_check_types.do
    def _items_containing(self, root_item: QtWidgets.QTreeWidgetItem,
                          needle: str) -> list[QtWidgets.QTreeWidgetItem]:
        """
        Every descendant of an item whose label contains some text.

        The item itself is not included.

        :param root_item: Item to search under.
        :type root_item: QtWidgets.QTreeWidgetItem

        :param needle: Lowercased text to look for.
        :type needle: str

        :returns: The matching items.
        :rtype: list[QtWidgets.QTreeWidgetItem]
        """

        found = []

        @_check_types.do
        def _walk(parent: QtWidgets.QTreeWidgetItem) -> None:
            """
            Collect the matches below a parent item.

            :param parent: Item whose descendants are searched.
            :type parent: QtWidgets.QTreeWidgetItem
            """

            for i in range(parent.childCount()):
                child = parent.child(i)
                if needle in child.text(0).lower():
                    found.append(child)

                _walk(child)

        _walk(root_item)

        return found

    @_check_types.do
    def _find_name_matches(self, keyword: str,
                           category_label: str) -> list[QtWidgets.QTreeWidgetItem]:
        """
        Every canonical item whose label contains the search text.

        Mentions (e.g. "Housing: X" under a boot) are never matched, only entries that
        :meth:`_mark_canonical` flagged.

        :param keyword: Lowercased search text.
        :type keyword: str

        :param category_label: Combo box selection; ``'All Categories'`` (or anything
                               without a category item) searches everything.
        :type category_label: str

        :returns: The matching items.
        :rtype: list[QtWidgets.QTreeWidgetItem]
        """

        category_root = self._category_roots().get(category_label)
        matches = []

        @_check_types.do
        def _walk(parent: QtWidgets.QTreeWidgetItem) -> None:
            """
            Collect the matches below a parent item.

            :param parent: Item whose descendants are searched.
            :type parent: QtWidgets.QTreeWidgetItem
            """

            for i in range(parent.childCount()):
                child = parent.child(i)

                if (
                    child.data(0, self._CANONICAL_ROLE) and
                    keyword in child.text(0).lower() and
                    (category_root is None or self._ancestor_category(child) is category_root)
                ):
                    matches.append(child)

                _walk(child)

        _walk(self._tree_root)

        return matches

    @_check_types.do
    def _reset_search(self, *_) -> None:
        """
        Forget the search position when the text or category changes.

        The next Search click then starts from the first match.

        :param _: Signal arguments; ignored.
        """

        self._search_index = -1
        self._search_status.setText('')

    @_check_types.do
    def _on_search_clicked(self) -> None:
        """
        Jump to the next match, wrapping to the first after the last.
        """

        keyword = self._search_edit.text().strip().lower()
        if not keyword:
            self._reset_search()
            return

        matches = self._find_matches(keyword, self._search_category.currentText())

        if not matches:
            self._search_index = -1
            self._search_status.setText('No matches')
            return

        self._search_index = (self._search_index + 1) % len(matches)
        self._goto_match(matches[self._search_index])
        self._search_status.setText(f'{self._search_index + 1} of {len(matches)}')

    @_check_types.do
    def _goto_match(self, item: QtWidgets.QTreeWidgetItem) -> None:
        """
        Focus a search hit and select its object in every editor.

        The same as clicking the row, but immediate, since a deliberate Search click
        carries no double-click ambiguity to guard against.

        :param item: Matched item.
        :type item: QtWidgets.QTreeWidgetItem
        """

        self._focus_item(item)

        ref = item.data(0, QtCore.Qt.ItemDataRole.UserRole)

        if ref is not None:
            obj = ref()

            if obj is not None:
                self.select_object(obj)

    @_check_types.do
    def add_object(self, obj: "_object_base.ObjectBase") -> None:
        """
        Remember an object in the panel's object list.

        :param obj: The object.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        self._objects.append(obj)

    @_check_types.do
    def remove_object(self, obj: "_object_base.ObjectBase") -> None:
        """
        Drop an object from the panel's object list, if it is there.

        :param obj: The object.
        :type obj: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        try:
            self._objects.remove(obj)
        except ValueError:
            pass
