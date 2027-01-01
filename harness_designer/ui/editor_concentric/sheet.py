# © 2025-2026 Kevin G. Schlosser

"""
One sheet of the Concentric Editor: a bundle section, a table per layer and its cross-section.
"""

from typing import TYPE_CHECKING, Any
import operator

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from . import columns as _columns
from .. import qt_guard as _guard
from .. import cable_bundle_menu as _cable_bundle_menu
from . import layer_table as _layer_table
from . import section_graphic as _section_graphic
from ..concentric_section import section_model as _section_model
from ..dialogs import concentric_layout_dialog as _layout_dialog
from ...concentric import edit as _edit
from ...handlers import bundle_diameter as _bundle_diameter
from ...handlers import concentric_handler as _concentric_handler
from ...handlers import concentric_edit_handler as _edit_handler
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui
    from ...database import project_db as _project_db


__all__ = ['SectionSheet']


@_check_types.do
def _fault_html(fault: _edit.Fault) -> str:
    """
    A fault as coloured text: red for an error, amber for a warning.

    :param fault: The fault.
    :type fault:  :class:`~harness_designer.concentric.edit.Fault`

    :returns: Rich text.
    :rtype: str
    """

    color = '#d89000'

    if fault.severity == _edit.ERROR:
        color = '#e1463c'

    return f'<span style="color:{color}">{fault.text}</span>'


class LayerBox(QtWidgets.QFrame):
    """
    One layer: its figures, its controls, its faults and its table.
    """

    ratio_changed = QtCore.Signal(int, float)
    direction_changed = QtCore.Signal(int, str)
    filler_added = QtCore.Signal(int)
    filler_removed = QtCore.Signal(int)
    focused = QtCore.Signal(int)

    @_check_types.do
    def __init__(self, layer: int, state: _edit.LayerState, info: _edit.LayerInfo, members: str, sizes: str,
                 faults: list[_edit.Fault], parent: QtWidgets.QWidget):
        """
        Build the box.

        :param layer: Layer index.
        :type layer:  int

        :param state: The layer.
        :type state:  :class:`~harness_designer.concentric.edit.LayerState`

        :param info: Its measurements.
        :type info:  :class:`~harness_designer.concentric.edit.LayerInfo`

        :param members: How many wires and cables are in it, as text.
        :type members:  str

        :param sizes: The different wire sizes, as text.
        :type sizes:  str

        :param faults: What is wrong with the layer.
        :type faults:  list[:class:`~harness_designer.concentric.edit.Fault`]

        :param parent: The parent widget.
        :type parent:  :class:`PySide6.QtWidgets.QWidget`
        """

        super().__init__(parent)

        self.layer = layer

        self.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)

        fillers = ''

        if layer:
            fillers = f', {_edit.counted(state.fillers, "filler")}'

        title = QtWidgets.QLabel(f'<b>{_edit.layer_name(layer)}</b> &nbsp; '
                                 f'{members}{fillers}', self)
        figures = QtWidgets.QLabel(
            f'Sizes: {sizes or "none"}<br>Starting diameter: {info.start_diameter:.2f} mm &nbsp; '
            f'Ending diameter: {info.end_diameter:.2f} mm<br>Lay: {state.direction} hand, '
            f'lay length {info.lay_length:.1f} mm', self)
        figures.setWordWrap(True)

        self.direction = QtWidgets.QComboBox(self)
        self.direction.addItems(['left', 'right'])
        self.direction.setCurrentText(state.direction)
        self.direction.textActivated.connect(self._on_direction)

        self.ratio = QtWidgets.QDoubleSpinBox(self)
        self.ratio.setRange(4.0, 40.0)
        self.ratio.setDecimals(1)
        self.ratio.setSuffix('x diameter')
        self.ratio.setKeyboardTracking(False)
        self.ratio.setValue(state.lay_ratio)
        self.ratio.valueChanged.connect(self._on_ratio)

        controls = QtWidgets.QHBoxLayout()
        controls.addWidget(QtWidgets.QLabel('Lay direction', self))
        controls.addWidget(self.direction)
        controls.addWidget(QtWidgets.QLabel('Lay length', self))
        controls.addWidget(self.ratio)
        controls.addStretch(1)

        if layer:
            add = QtWidgets.QPushButton('Add filler', self)
            add.clicked.connect(self._on_add_filler)
            remove = QtWidgets.QPushButton('Remove filler', self)
            remove.setEnabled(bool(state.fillers))
            remove.clicked.connect(self._on_remove_filler)
            controls.addWidget(add)
            controls.addWidget(remove)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(figures)
        layout.addLayout(controls)

        for fault in faults:
            label = QtWidgets.QLabel(_fault_html(fault), self)
            label.setWordWrap(True)
            layout.addWidget(label)

        self.table = _layer_table.LayerTable(layer, self)
        layout.addWidget(self.table)

    @_guard.guarded
    @_check_types.do
    def mousePressEvent(self, event: Any) -> None:
        """
        Focus the layer in the drawing.

        :param event: The mouse event.
        :type event:  :class:`PySide6.QtGui.QMouseEvent`
        """

        self.focused.emit(self.layer)

    @_guard.guarded
    @_check_types.do
    def _on_direction(self, text: str) -> None:
        """
        Report a chosen lay direction.

        :param text: ``'left'`` or ``'right'``.
        :type text:  str
        """

        self.direction_changed.emit(self.layer, text)

    @_guard.guarded
    @_check_types.do
    def _on_ratio(self, value: float) -> None:
        """
        Report a chosen lay ratio.

        :param value: Lay length as a multiple of the diameter.
        :type value:  float
        """

        self.ratio_changed.emit(self.layer, value)

    @_guard.guarded
    @_check_types.do
    def _on_add_filler(self, _checked: bool = False) -> None:
        """
        Ask for one more filler.
        """

        self.filler_added.emit(self.layer)

    @_guard.guarded
    @_check_types.do
    def _on_remove_filler(self, _checked: bool = False) -> None:
        """
        Ask for one filler less.
        """

        self.filler_removed.emit(self.layer)


class SectionSheet(QtWidgets.QWidget):
    """
    The sheet of one bundle.
    """

    changed = QtCore.Signal()  # the section was written
    ai_requested = QtCore.Signal(object)  # bundle id

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame", ptables: "_project_db.PJTTables", bundle_id: bytes,
                 parent: QtWidgets.QWidget):
        """
        Build the sheet's frame; :meth:`reload` fills it.

        :param mainframe: The main window.
        :type mainframe:  :class:`~harness_designer.ui.mainframe.MainFrame`

        :param ptables: The project tables.
        :type ptables:  :class:`~harness_designer.database.project_db.PJTTables`

        :param bundle_id: The bundle shown.
        :type bundle_id:  bytes

        :param parent: The parent widget.
        :type parent:  :class:`PySide6.QtWidgets.QWidget`
        """

        super().__init__(parent)

        self.bundle_id = bundle_id

        self._mainframe = mainframe
        self._ptables = ptables
        self._section: _edit_handler.Section = None
        self._boxes: list[LayerBox] = []
        self._tables: list[_layer_table.LayerTable] = []
        self._pending = None

        self._summary = QtWidgets.QLabel(self)
        self._summary.setWordWrap(True)
        self._notes = QtWidgets.QLabel(self)
        self._notes.setWordWrap(True)

        ai = QtWidgets.QPushButton('Re-pack with AI...', self)
        ai.clicked.connect(self._on_ai)
        solve = QtWidgets.QPushButton('Re-pack by the rules...', self)
        solve.clicked.connect(self._on_solve)
        add_cable = QtWidgets.QPushButton('Add a cable...', self)
        add_cable.clicked.connect(self._on_add_cable)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(self._summary, 1)
        top.addWidget(add_cable)
        top.addWidget(solve)
        top.addWidget(ai)

        self._scroll = QtWidgets.QScrollArea(self)
        self._scroll.setWidgetResizable(True)

        self._graphic = _section_graphic.SectionGraphic(self)
        self._graphic.picked.connect(self._on_picked)
        self._graphic.layer_picked.connect(self._focus_layer)
        self._graphic.moved.connect(self._on_dropped)
        self._graphic.menu_requested.connect(self._on_menu)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal, self)
        splitter.addWidget(self._scroll)
        splitter.addWidget(self._graphic)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([600, 440])

        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self._notes)
        layout.addWidget(splitter, 1)

    @_check_types.do
    def _sizes_text(self, wire_ids: list) -> str:
        """
        The different wire sizes among some wires.

        :param wire_ids: The wires.
        :type wire_ids:  list

        :returns: e.g. ``'18 AWG (1.65 mm), 22 AWG (1.19 mm)'``, biggest first.
        :rtype: str
        """

        found = {}

        for wire_id in wire_ids:
            awg = self._section.wires[wire_id].part.size_awg
            diameter = self._section.diameters[wire_id]

            if wire_id in self._section.cables:
                found[(diameter, 'cable')] = f'cable ({diameter:.2f} mm)'
            elif awg is None:
                found[(diameter, awg)] = f'{diameter:.2f} mm'
            else:
                found[(diameter, awg)] = f'{awg} AWG ({diameter:.2f} mm)'

        return ', '.join(found[key] for key in sorted(found, key=operator.itemgetter(0), reverse=True))

    @_check_types.do
    def _members_text(self, keys: list) -> str:
        """
        How many wires and how many cables some ids are, as text.

        :param keys: Ids of wires and cables of this section.
        :type keys:  list

        :returns: Such as ``'3 wires, 1 cable'``.
        :rtype: str
        """

        cables = sum(1 for key in keys if key in self._section.cables)
        counts = []

        if len(keys) > cables or not cables:
            counts.append(_edit.counted(len(keys) - cables, "wire"))

        if cables:
            counts.append(_edit.counted(cables, "cable"))

        return ', '.join(counts)

    @_check_types.do
    def _rows(self, values: _columns.RowValues, keys: list[str], positions: list[tuple], fault_of: dict,
              filler_diameter: float, filler_fault: str) -> list[tuple]:
        """
        The rows of one table.

        :param values: Makes the cell texts.
        :type values:  :class:`~harness_designer.ui.editor_concentric.columns.RowValues`

        :param keys: The data columns.
        :type keys:  list[str]

        :param positions: ``(key, position text)`` per row.
        :type positions:  list[tuple]

        :param fault_of: Wire id to the text of what is wrong with it.
        :type fault_of:  dict

        :param filler_diameter: Diameter of a filler of this layer.
        :type filler_diameter:  float

        :param filler_fault: What is wrong with the fillers, or ``''``.
        :type filler_fault:  str

        :returns: Rows for :meth:`~.layer_table.LayerTable.fill`.
        :rtype: list[tuple]
        """

        rows = []

        for key, position in positions:
            if isinstance(key, tuple):
                filled = {'part_number': 'Filler wire', 'od_mm': f'{filler_diameter:.4g}'}
                rows.append((key, [position] + [filled.get(column, '') for column in keys], filler_fault))
                continue

            wire = self._section.wires[key]

            if key in self._section.cables:
                position = f'{position} (cable)'

            rows.append((key, [position] + [values.text(column, wire) for column in keys], fault_of.get(key, '')))

        return rows

    @_check_types.do
    def reload(self) -> None:
        """
        Read the section from the project and show it.
        """

        scrolled = self._scroll.verticalScrollBar().value()
        bundle = self._ptables.pjt_bundles_table[self.bundle_id]
        section = _edit_handler.load(bundle)
        self._section = section

        faults = _edit_handler.faults(section)
        states = section.states
        infos = _edit.measure(states, section.diameters)
        part = bundle.part

        fault_of: dict = {}

        for fault in faults:
            for wire_id in fault.wires:
                if wire_id in fault_of:
                    fault_of[wire_id] += f'\n{fault.text}'
                else:
                    fault_of[wire_id] = fault.text

        outer = 0.0

        if infos:
            outer = infos[-1].end_diameter

        fillers = sum(state.fillers for state in states)
        errors = sum(1 for fault in faults if fault.severity == _edit.ERROR)
        state_text = '<span style="color:#3c9a4e">no problems</span>'

        if errors:
            state_text = f'<span style="color:#e1463c"><b>{_edit.counted(errors, "problem")}</b></span>'

        self._summary.setText(
            f'<b>{bundle.name}</b><br>{self._members_text(list(section.wires))}, '
            f'{_edit.counted(fillers, "filler")}, {_edit.counted(len(states), "layer")} &nbsp; '
            f'{outer:.2f} mm across &nbsp; cover takes {part.min_dia:.2f} to {part.max_dia:.2f} mm &nbsp; {state_text}')

        whole = [fault for fault in faults if fault.layer is None]
        self._notes.setText('<br>'.join(_fault_html(fault) for fault in whole))
        self._notes.setVisible(bool(whole))

        values = _columns.RowValues(self._ptables, section)
        keys = _columns.shown()
        labels = _columns.labels()
        headers = ['Position'] + [labels[key] for key in keys]

        body = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(body)
        self._boxes = []
        self._tables = []

        for index, (state, info) in enumerate(zip(states, infos)):
            own = [fault for fault in faults if fault.layer == index]
            held = state.wires + state.gaps
            box = LayerBox(index, state, info, self._members_text(held), self._sizes_text(held), own, body)
            box.ratio_changed.connect(self._on_ratio)
            box.direction_changed.connect(self._on_direction)
            box.filler_added.connect(self._add_filler)
            box.filler_removed.connect(self._remove_filler)
            box.focused.connect(self._focus_layer)

            positions = [(wire_id, str(number)) for number, wire_id in enumerate(state.wires, 1)]
            positions += [(wire_id, 'in a gap') for wire_id in state.gaps]
            positions += [(('filler', index), 'filler')] * state.fillers
            filler_fault = next((fault.text for fault in own if 'filler' in fault.text.lower()
                                 and not fault.wires), '')
            box.table.fill(headers, self._rows(values, keys, positions, fault_of, info.filler_diameter, filler_fault))

            layout.addWidget(box)
            self._boxes.append(box)
            self._tables.append(box.table)

        zone = _layer_table.DropZone(len(states), body)
        zone.dropped.connect(self._on_dropped)
        layout.addWidget(zone)

        layout.addWidget(QtWidgets.QLabel('<b>Not in a layer</b>', body))
        unplaced = _layer_table.LayerTable(_layer_table.UNPLACED, body)
        unplaced.fill(headers, self._rows(values, keys, [(wire_id, '-') for wire_id in
                                                         section.unplaced + section.no_diameter], fault_of, 0.0, ''))
        layout.addWidget(unplaced)
        self._tables.append(unplaced)
        layout.addStretch(1)

        for table in self._tables:
            table.dropped.connect(self._on_dropped)
            table.picked.connect(self._on_picked)
            table.menu_requested.connect(self._on_menu)
            table.columns_requested.connect(self._edit_columns)

        self._scroll.setWidget(body)
        self._scroll.verticalScrollBar().setValue(scrolled)
        self._graphic.set_drawing(self._drawing(faults, infos, part.max_dia))

    @_check_types.do
    def _drawing(self, faults: list[_edit.Fault], infos: list[_edit.LayerInfo],
                 cover: float) -> _section_graphic.SectionDrawing:
        """
        Describe the section for the graphic.

        :param faults: What is wrong.
        :type faults:  list[:class:`~harness_designer.concentric.edit.Fault`]

        :param infos: The layers' measurements.
        :type infos:  list[:class:`~harness_designer.concentric.edit.LayerInfo`]

        :param cover: Largest diameter the cover takes.
        :type cover:  float

        :returns: The drawing.
        :rtype: :class:`~harness_designer.ui.editor_concentric.section_graphic.SectionDrawing`
        """

        section = self._section
        drawing = _section_graphic.SectionDrawing(infos=infos, diameters=section.diameters, cover=cover)

        if not section.states:
            return drawing

        drawing.places, drawing.fillers = _edit.places(section.states, section.diameters)

        for index, state in enumerate(section.states):
            for number, wire_id in enumerate(state.wires + state.gaps):
                wire = section.wires[wire_id]
                drawing.layer_of[wire_id] = index
                drawing.names[wire_id] = ''

                if wire_id in section.cables:
                    drawing.names[wire_id] = wire.name or 'Cable'
                elif wire.circuit is not None:
                    drawing.names[wire_id] = f'C{wire.circuit.circuit_num}'

                cable = _concentric_handler._cable_for(wire.part, wire_id)  # NOQA

                if cable.conductors and cable.conductors[0].stripe_rgb is not None:
                    cable.conductors[0].stripe_angle_deg = _section_model.stripe_angle_for(wire_id, number)

                drawing.cables[wire_id] = cable

        for fault in faults:
            drawing.faulty_wires.update(fault.wires)

            if fault.layer is not None and fault.severity == _edit.ERROR:
                drawing.faulty_layers.add(fault.layer)

        return drawing

    @_guard.guarded
    @_check_types.do
    def _on_picked(self, key: Any) -> None:
        """
        Show one pick in the drawing and in the tables.

        :param key: The key, or None.
        """

        self._graphic.set_picked(key)

        for table in self._tables:
            table.select_key(key)

        if key is None:
            return

        for table in self._tables:
            if table.selected_keys():
                self._scroll.ensureWidgetVisible(table)
                break

    @_guard.guarded
    @_check_types.do
    def _focus_layer(self, layer: int) -> None:
        """
        Bring one layer forward in the drawing and into view in the tables.

        :param layer: Layer index, -1 for none.
        :type layer:  int
        """

        self._graphic.set_focus_layer(layer)

        if 0 <= layer < len(self._boxes):
            self._scroll.ensureWidgetVisible(self._boxes[layer])

    @_guard.guarded
    @_check_types.do
    def _on_dropped(self, keys: list, target: int, position: int) -> None:
        """
        Take a drop from a table or the drawing. The move waits for the drag to
        end, because it rebuilds the table the drag started in.

        :param keys: What was dropped.
        :type keys:  list

        :param target: Layer index, :data:`~.layer_table.UNPLACED` or
                       :data:`~.section_graphic.NEW_LAYER`.
        :type target:  int

        :param position: Position in the layer.
        :type position:  int
        """

        if target == _section_graphic.NEW_LAYER:
            target = len(self._section.states)

        self._pending = (keys, target, position)
        QtCore.QTimer.singleShot(0, self._apply_pending)

    @_guard.guarded
    @_check_types.do
    def _apply_pending(self) -> None:
        """
        Carry out the waiting move.
        """

        if self._pending is None:
            return

        keys, target, position = self._pending
        self._pending = None
        self.move_keys(keys, target, position)

    @_check_types.do
    def move_keys(self, keys: list, target: int, position: int) -> None:
        """
        Move wires and fillers to a layer and write the section.

        :param keys: Wire ids and ``('filler', layer)`` tuples.
        :type keys:  list

        :param target: Layer index, one past the last for a new layer, or
                       :data:`~.layer_table.UNPLACED` to take wires out.
        :type target:  int

        :param position: Position among the target layer's wires.
        :type position:  int
        """

        section = self._section
        states = section.states
        layers = len(states)
        fillers = [key for key in keys if isinstance(key, tuple)]
        wires = [key for key in keys if not isinstance(key, tuple) and key in section.diameters]
        refused = []

        if target == _layer_table.UNPLACED:
            refused = [wire_id for wire_id in wires if wire_id not in section.routed]
            wires = [wire_id for wire_id in wires if wire_id in section.routed]

        if target == layers:
            states.append(_edit.LayerState())

        if 0 <= target < len(states):
            ahead = states[target].wires[:position]
            position -= sum(1 for wire_id in ahead if wire_id in wires)

        for _name, source in fillers:
            if source != target:
                states[source].fillers -= 1

                if target > 0:
                    states[target].fillers += 1

        for state in states:
            state.wires = [wire_id for wire_id in state.wires if wire_id not in wires]
            state.gaps = [wire_id for wire_id in state.gaps if wire_id not in wires]

        if target >= 0:
            states[target].wires[position:position] = wires

        section.states = [state for index, state in enumerate(states)
                          if not index or state.wires or state.gaps or state.fillers]

        if len(section.states) != layers:
            _edit.rule_directions(section.states)

        self._save()

        if refused:
            self._notes.setText('These wires are known to be in this bundle only because they are in a layer, so they '
                                'stay in one.')
            self._notes.setVisible(True)

    @_check_types.do
    def _save(self) -> None:
        """
        Write the section, read it back and tell the others.
        """

        _edit_handler.save(self._ptables, self._section)
        self._after_change(self._section.concentric)

    @_check_types.do
    def _after_change(self, concentric: Any) -> None:
        """
        Bring the sheet, the bundle's size and the other editors up to date.

        :param concentric: The bundle's layout, or None when it has none.
        :type concentric:  :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric` | None
        """

        bundle_obj = self._ptables.pjt_bundles_table[self.bundle_id].get_object()

        self.reload()

        if bundle_obj is not None:
            _bundle_diameter.refresh_diameter(bundle_obj)

        if concentric is not None:
            _layout_dialog.refresh_section(concentric)

        self.changed.emit()

    @_guard.guarded
    @_check_types.do
    def _on_ratio(self, layer: int, value: float) -> None:
        """
        Change a layer's lay ratio.

        :param layer: Layer index.
        :type layer:  int

        :param value: Lay length as a multiple of the diameter.
        :type value:  float
        """

        self._section.states[layer].lay_ratio = value
        QtCore.QTimer.singleShot(0, self._save_later)

    @_guard.guarded
    @_check_types.do
    def _on_direction(self, layer: int, direction: str) -> None:
        """
        Change a layer's lay direction.

        :param layer: Layer index.
        :type layer:  int

        :param direction: ``'left'`` or ``'right'``.
        :type direction:  str
        """

        self._section.states[layer].direction = direction
        QtCore.QTimer.singleShot(0, self._save_later)

    @_guard.guarded
    @_check_types.do
    def _save_later(self) -> None:
        """
        Write after the control that asked for it has finished with its signal.
        """

        self._save()

    @_guard.guarded
    @_check_types.do
    def _add_filler(self, layer: int) -> None:
        """
        Add one filler to a layer.

        :param layer: Layer index.
        :type layer:  int
        """

        self._section.states[layer].fillers += 1
        QtCore.QTimer.singleShot(0, self._save_later)

    @_guard.guarded
    @_check_types.do
    def _remove_filler(self, layer: int) -> None:
        """
        Take one filler out of a layer.

        :param layer: Layer index.
        :type layer:  int
        """

        self._section.states[layer].fillers -= 1
        QtCore.QTimer.singleShot(0, self._save_later)

    @_guard.guarded
    @_check_types.do
    def _on_menu(self, key: Any, layer: int, position: QtCore.QPoint) -> None:
        """
        The right-click menu of a row or of the drawing.

        :param key: What was clicked, or None.

        :param layer: The layer clicked in.
        :type layer:  int

        :param position: Global position of the click.
        :type position:  :class:`PySide6.QtCore.QPoint`
        """

        states = self._section.states
        menu = QtWidgets.QMenu(self)
        actions = {}

        if key is not None and key in self._section.cables:
            actions[menu.addAction('Remove this cable from the bundle')] = ('take', key)

        if isinstance(key, tuple):
            actions[menu.addAction('Remove this filler')] = ('remove', key[1])
        elif key is not None:
            move = menu.addMenu('Move to')

            for index in range(len(states)):
                actions[move.addAction(_edit.layer_name(index))] = ('move', index)

            actions[move.addAction('A new outer layer')] = ('move', len(states))

            if key in self._section.routed:
                actions[move.addAction('Out of the layers')] = ('move', _layer_table.UNPLACED)

        if 0 < layer < len(states):
            actions[menu.addAction(f'Add a filler wire to {_edit.layer_name(layer)}')] = ('add', layer)

        edit = menu.addAction('Edit columns...')
        chosen = menu.exec(position)

        if chosen == edit:
            self._edit_columns()
        elif chosen in actions:
            action, target = actions[chosen]

            if action == 'move':
                position = 0

                if 0 <= target < len(states):
                    position = len(states[target].wires)

                self.move_keys([key], target, position)
            elif action == 'add':
                self._add_filler(target)
            elif action == 'take':
                bundle = self._ptables.pjt_bundles_table[self.bundle_id]
                _cable_bundle_menu.take_out_of_bundle(self._ptables, bundle, self._ptables.pjt_cables_table[target])
                self._after_change(_concentric_handler.find_concentric_for_bundle(bundle))
            else:
                self._remove_filler(target)

    @_guard.guarded
    @_check_types.do
    def _edit_columns(self) -> None:
        """
        Let the user pick the columns.
        """

        dialog = _columns.ColumnDialog(self)

        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return

        _columns.set_shown(dialog.keys())
        self.reload()

    @_guard.guarded
    @_check_types.do
    def _on_add_cable(self, _checked: bool = False) -> None:
        """
        Offer the project's cables that are not in this bundle and put the picked one in.
        """

        bundle = self._ptables.pjt_bundles_table[self.bundle_id]
        menu = QtWidgets.QMenu(self)
        actions = {}

        for cable in self._ptables.pjt_cables_table:
            if cable.db_id not in self._section.cables:
                label = f'{cable.name or "Cable"} ({cable.part.part_number})'
                actions[menu.addAction(label)] = cable

        if not actions:
            menu.addAction('No other cables in the project').setEnabled(False)

        chosen = menu.exec(QtGui.QCursor.pos())

        if chosen not in actions:
            return

        _cable_bundle_menu.put_in_bundle(self._ptables, bundle, actions[chosen])
        self._after_change(_concentric_handler.find_concentric_for_bundle(bundle))

    @_guard.guarded
    @_check_types.do
    def _on_ai(self, _checked: bool = False) -> None:
        """
        Ask for this section to be re-packed with the AI.
        """

        self.ai_requested.emit(self.bundle_id)

    @_guard.guarded
    @_check_types.do
    def _on_solve(self, _checked: bool = False) -> None:
        """
        Re-pack this section with the layer rules.
        """

        if not self._section.wires:
            return

        concentric = _edit_handler.prepare_repack(self._ptables, self._section)
        _layout_dialog.repack_concentric(self._mainframe, concentric)
        self.reload()
        self.changed.emit()
