# © 2025-2026 Kevin G. Schlosser

"""
The Concentric Editor dock: the whole harness, and a sheet for every bundled section.
"""

from typing import TYPE_CHECKING
import functools
import math

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from .. import qt_guard as _guard
from . import harness_view as _harness_view
from . import sheet as _sheet
from .. import dock_base as _dock_base
from ..dialogs import concentric_repack_dialog as _repack_dialog
from ...handlers import bundle_diameter as _bundle_diameter
from ...handlers import concentric_edit_handler as _edit_handler
from ...concentric import edit as _edit
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui
    from ...database import project_db as _project_db


__all__ = ['EditorConcentric', 'EditorConcentricPanel']


class EditorConcentric(_dock_base.DockBase):
    """
    The dock that holds the editor.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame"):
        """
        Create the dock.

        :param mainframe: The main window.
        :type mainframe:  :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        self._ui_obj = EditorConcentricPanel(mainframe)

        super().__init__(mainframe, 'Concentric Editor', 'editor_concentric',
                         QtCore.Qt.DockWidgetArea.LeftDockWidgetArea)

    @property
    @_check_types.do
    def editor(self) -> "EditorConcentricPanel":
        """
        The panel inside the dock.

        :returns: The panel.
        :rtype: :class:`EditorConcentricPanel`
        """

        return self._ui_obj


class EditorConcentricPanel(QtWidgets.QWidget):
    """
    A tab for the harness and one per bundle, like the sheets of a spreadsheet.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame"):
        """
        Create the empty editor.

        :param mainframe: The main window.
        :type mainframe:  :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        super().__init__(mainframe)

        self._mainframe = mainframe
        self._ptables: "_project_db.PJTTables" = None
        self._stale = True
        self._dialog = None

        self._repack_all = QtWidgets.QPushButton('Re-pack the harness with AI...', self)
        self._repack_all.clicked.connect(self._on_repack_all)
        refresh = QtWidgets.QPushButton('Refresh', self)
        refresh.clicked.connect(self._on_refresh)

        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(self._repack_all)
        bar.addStretch(1)
        bar.addWidget(refresh)

        self._tabs = QtWidgets.QTabWidget(self)
        self._tabs.setTabPosition(QtWidgets.QTabWidget.TabPosition.South)
        self._tabs.setUsesScrollButtons(True)
        self._tabs.currentChanged.connect(self._on_tab)

        self._harness = _harness_view.HarnessView(self)
        self._harness.section_picked.connect(self.show_section)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(bar)
        layout.addWidget(self._tabs, 1)

    @_check_types.do
    def load_project(self, ptables: "_project_db.PJTTables | None") -> None:
        """
        Take the tables of the open project, or drop them when it closes.

        Nothing is read until the editor is on screen.

        :param ptables: The project tables, None when no project is open.
        :type ptables:  :class:`~harness_designer.database.project_db.PJTTables` | None
        """

        self._ptables = ptables
        self._stale = True

        if ptables is None or self.isVisible():
            self.rebuild()

    @_check_types.do
    def rebuild(self) -> None:
        """
        Make the tabs again from the project's bundles.
        """

        current = self._tabs.currentWidget()
        shown = None

        if isinstance(current, _sheet.SectionSheet):
            shown = current.bundle_id

        self._tabs.blockSignals(True)

        while self._tabs.count():
            widget = self._tabs.widget(0)
            self._tabs.removeTab(0)

            if widget is not self._harness:
                widget.deleteLater()

        self._repack_all.setEnabled(self._ptables is not None)

        if self._ptables is not None:
            self._tabs.addTab(self._harness, 'Harness')

            for bundle in self._ptables.pjt_bundles_table:
                sheet = _sheet.SectionSheet(self._mainframe, self._ptables, bundle.db_id, self)
                sheet.changed.connect(self._on_changed)
                sheet.ai_requested.connect(self._on_repack_one)
                index = self._tabs.addTab(sheet, bundle.name[:32])
                self._tabs.setTabToolTip(index, bundle.name)

        self._tabs.blockSignals(False)
        self._stale = False

        if self._ptables is None:
            self._harness.set_drawing(_harness_view.HarnessDrawing())
            return

        self._update_harness()

        if shown is not None:
            self.show_section(shown)

    @_check_types.do
    def _sheets(self) -> list:
        """
        The bundle sheets.

        :returns: The sheets, in tab order.
        :rtype: list[:class:`~harness_designer.ui.editor_concentric.sheet.SectionSheet`]
        """

        widgets = [self._tabs.widget(index) for index in range(self._tabs.count())]
        return [widget for widget in widgets if isinstance(widget, _sheet.SectionSheet)]

    @_check_types.do
    def _bundles_changed(self) -> bool:
        """
        Whether bundles were added or deleted since the sheets were made.

        :returns: True when the sheets are not one for each bundle.
        :rtype: bool
        """

        if self._ptables is None:
            return False

        made = {sheet.bundle_id for sheet in self._sheets()}
        return made != {bundle.db_id for bundle in self._ptables.pjt_bundles_table}

    @_check_types.do
    def _update_harness(self) -> None:
        """
        Read every section and draw the harness; mark the tabs with problems.
        """

        ptables = self._ptables
        drawing = _harness_view.HarnessDrawing()
        routed = {}
        cables = set()
        titles = {}

        for bundle in ptables.pjt_bundles_table:
            section = _edit_handler.load(bundle)
            faults = _edit_handler.faults(section)
            errors = sum(1 for fault in faults if fault.severity == _edit.ERROR)
            diameter = 0.0

            if section.states:
                diameter = _edit.measure(section.states, section.diameters)[-1].end_diameter

            ends = [bundle.start_position_pegboard,
                    *[waypoint.point for waypoint in bundle.waypoints_pegboard],
                    bundle.stop_position_pegboard]
            points = [(float(point.x), float(point.z)) for point in ends]
            drawing.bundles.append(_harness_view.HarnessBundle(
                bundle.db_id, bundle.name.split(' ')[0], points, diameter, len(section.wires), errors))
            titles[bundle.db_id] = bundle.name[:32]

            if errors:
                titles[bundle.db_id] = '\u26a0 ' + bundle.name[:32]

            routed.update(section.wires)
            cables.update(section.cables)

            for branch in _bundle_diameter._attached_branches(bundle):  # NOQA
                center = branch.transition.position_pegboard
                center = (float(center.x), float(center.z))
                near = min(points[0], points[-1], key=functools.partial(math.dist, center))
                drawing.routes.append([center, near])

        # a cable reaches its connectors through its conductors' leads
        for cable_id in cables:
            for conductor in routed[cable_id].conductors:
                routed.update({lead.db_id: lead for lead in ptables.pjt_wires_table.leads_of(conductor.db_id)})

        for wire in routed.values():
            route = [wire.start_position_pegboard,
                     *[waypoint.point for waypoint in wire.waypoints_pegboard],
                     wire.stop_position_pegboard]
            drawing.routes.append([(float(point.x), float(point.z)) for point in route])

        for transition in ptables.pjt_transitions_table:
            position = transition.position_pegboard
            drawing.transitions.append((transition.name, float(position.x), float(position.z)))

        for housing in ptables.pjt_housings_table:
            position = housing.position_pegboard
            drawing.housings.append((housing.name, float(position.x), float(position.z)))

        self._harness.set_drawing(drawing)

        for index in range(self._tabs.count()):
            widget = self._tabs.widget(index)

            if isinstance(widget, _sheet.SectionSheet):
                self._tabs.setTabText(index, titles[widget.bundle_id])

    @_guard.guarded
    @_check_types.do
    def show_section(self, bundle_id: bytes) -> None:
        """
        Open the sheet of a bundle.

        :param bundle_id: The bundle.
        :type bundle_id:  bytes
        """

        for sheet in self._sheets():
            if sheet.bundle_id == bundle_id:
                if self._tabs.currentWidget() is sheet:
                    sheet.reload()
                else:
                    self._tabs.setCurrentWidget(sheet)

                break

    @_guard.guarded
    @_check_types.do
    def _on_tab(self, index: int) -> None:
        """
        Read the sheet that was just opened, so it is current.

        :param index: The tab, -1 when there is none.
        :type index:  int
        """

        widget = self._tabs.widget(index)

        if isinstance(widget, _sheet.SectionSheet):
            widget.reload()
        elif widget is self._harness:
            self._update_harness()

    @_guard.guarded
    @_check_types.do
    def _on_changed(self) -> None:
        """
        A sheet wrote its section: bring the harness drawing up to date.
        """

        self._update_harness()

    @_guard.guarded
    @_check_types.do
    def _on_refresh(self, _checked: bool = False) -> None:
        """
        Read everything again.
        """

        self.rebuild()

    @_check_types.do
    def _open_repack(self, bundle_ids: list[bytes]) -> None:
        """
        Open the AI dialog for some sections.

        :param bundle_ids: The bundles to re-pack, in order.
        :type bundle_ids:  list[bytes]
        """

        bundles = [self._ptables.pjt_bundles_table[bundle_id] for bundle_id in bundle_ids]
        self._dialog = _repack_dialog.RepackDialog(self._mainframe, self._ptables, bundles)
        self._dialog.finished.connect(self._on_repack_done)
        self._dialog.open()
        self._dialog.start()

    @_guard.guarded
    @_check_types.do
    def _on_repack_one(self, bundle_id: bytes) -> None:
        """
        Re-pack one section with the AI.

        :param bundle_id: The bundle.
        :type bundle_id:  bytes
        """

        self._open_repack([bundle_id])

    @_guard.guarded
    @_check_types.do
    def _on_repack_all(self, _checked: bool = False) -> None:
        """
        Re-pack every section with the AI.
        """

        self._open_repack([bundle.db_id for bundle in self._ptables.pjt_bundles_table])

    @_guard.guarded
    @_check_types.do
    def _on_repack_done(self, _result: int) -> None:
        """
        Show what the dialog wrote.
        """

        self.rebuild()

    @_check_types.do
    def reload_shown(self) -> None:
        """
        Read the project again after something outside the editor changed a bundle.

        Does nothing while the editor is hidden: showing it reads everything.
        """

        if not self.isVisible() or self._ptables is None:
            return

        self._on_tab(self._tabs.currentIndex())
        self._update_harness()

    @_guard.guarded
    @_check_types.do
    def showEvent(self, event: QtGui.QShowEvent) -> None:
        """
        Read the project when the editor comes on screen.

        :param event: The show event.
        :type event:  :class:`PySide6.QtGui.QShowEvent`
        """

        super().showEvent(event)

        if self._stale or self._bundles_changed():
            self.rebuild()
        elif self._ptables is not None:
            self._on_tab(self._tabs.currentIndex())

    @_check_types.do
    def Refresh(self, *_, **__) -> None:
        """
        Repaint.
        """

        self.update()
