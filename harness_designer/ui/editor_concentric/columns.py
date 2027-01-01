# © 2025-2026 Kevin G. Schlosser

"""
The data columns of the Concentric Editor's layer tables.

The wire, part and circuit columns carry the names the peg board's wire table
uses (``ui/pegboard_table/column_defs.py``), so the two tables read alike.
"""

from typing import TYPE_CHECKING, Any

from PySide6 import QtCore
from PySide6 import QtWidgets

from ..pegboard_table import column_defs as _column_defs
from ...config import Config as _Config
from ...database import id_generator as _id_generator
from ...handlers import concentric_edit_handler as _edit_handler
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...database import project_db as _project_db


__all__ = ['labels', 'shown', 'set_shown', 'RowValues', 'ColumnDialog']


_PART_COLUMNS = ('part_number', 'description', 'manufacturer', 'family', 'series', 'color', 'stripe_color', 'min_temp',
                 'max_temp', 'material', 'core_material', 'num_conductors', 'shielded', 'tpi', 'wire_size_dia',
                 'wire_size_cross', 'wire_size_awg', 'od_mm', 'strands')
_WIRE_COLUMNS = ('is_filler_wire', 'wire_notes', 'circuit_num', 'circuit_name', 'circuit_notes', 'circuit_description')
_OWN_COLUMNS = {
    'from_end': 'From',
    'to_end': 'To',
    'section_length': 'Length in Section (mm)',
    'wire_length': 'Wire Length (mm)',
    'current': 'Current (A)',
    'temperature': 'Temperature (°C)',
}


@_check_types.do
def labels() -> dict[str, str]:
    """
    Every column that can be shown.

    :returns: Column key to header text, in the order they are offered.
    :rtype: dict[str, str]
    """

    shared = {info['alias']: label for label, info in _column_defs.COLUMN_DEFS}
    out = {key: shared[key] for key in _WIRE_COLUMNS}
    out.update({key: shared[key] for key in _PART_COLUMNS})
    out.update(_OWN_COLUMNS)
    return out


@_check_types.do
def shown() -> list[str]:
    """
    The columns the user chose.

    :returns: Column keys, in order.
    :rtype: list[str]
    """

    known = labels()
    return [key for key in _Config.concentric_editor.columns if key in known]


@_check_types.do
def set_shown(keys: list[str]) -> None:
    """
    Save the columns the user chose.

    :param keys: Column keys, in order.
    :type keys:  list[str]
    """

    _Config.concentric_editor.columns = list(keys)


class RowValues:
    """
    The text of each cell, for the wires of one section.
    """

    @_check_types.do
    def __init__(self, ptables: "_project_db.PJTTables", section: _edit_handler.Section):
        """
        Get ready to describe a section's wires.

        :param ptables: The project tables.
        :type ptables:  :class:`~harness_designer.database.project_db.PJTTables`

        :param section: The section.
        :type section:  :class:`~harness_designer.handlers.concentric_edit_handler.Section`
        """

        self._ptables = ptables
        self._section = section
        self._solutions: dict = {}

    @_check_types.do
    def _solved(self, wire: Any, values: str) -> str:
        """
        A figure the circuit solver works out for a wire.

        :param wire: The wire.
        :type wire:  :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :param values: ``'amps'`` or ``'temperature'``.
        :type values:  str

        :returns: The figure, ``''`` when the wire is in no circuit or has none.
        :rtype: str
        """

        circuit = wire.circuit

        if circuit is None:
            return ''

        if circuit.db_id not in self._solutions:
            self._solutions[circuit.db_id] = circuit.solve()

        solution = self._solutions[circuit.db_id]

        if solution is None:
            return ''

        value = getattr(solution, values).get(wire.db_id)

        if value is None:
            return ''

        return f'{value:.3g}'

    @_check_types.do
    def _part_text(self, key: str, part: Any) -> str:
        """
        A column of the wire's catalog part.

        :param key: Column key.
        :type key:  str

        :param part: The part.
        :type part:  :class:`~harness_designer.database.global_db.wire.Wire`

        :returns: The text.
        :rtype: str
        """

        references = {'manufacturer': 'mfg_id', 'family': 'family_id', 'series': 'series_id', 'color': 'color_id',
                      'stripe_color': 'stripe_color_id', 'min_temp': 'min_temp_id', 'max_temp': 'max_temp_id',
                      'material': 'material_id', 'core_material': 'core_material_id'}

        if key in references:
            db_id = getattr(part, references[key])

            # for a colour the nil id is Black, and "no colour" is a row of its own
            none_id = _id_generator.NIL_UUID

            if key in ('color', 'stripe_color'):
                none_id = _id_generator.NO_COLOR_UUID

            if db_id is None or db_id == none_id.bytes:
                return ''

            record = getattr(part, key)

            if key == 'core_material':
                return record.description or record.symbol or ''

            return str(record.name or '')

        names = {'wire_size_dia': 'conductor_dia_mm', 'wire_size_cross': 'size_mm2', 'wire_size_awg': 'size_awg'}
        value = getattr(part, names.get(key, key))

        if key == 'shielded':
            if value:
                return 'Yes'

            return 'No'

        if value is None:
            return ''

        if isinstance(value, float):
            return f'{value:.4g}'

        return str(value)

    @_check_types.do
    def _cable_text(self, key: str, cable: Any) -> str:
        """
        The text of one cell of a cable's row.

        A cable has no circuit of its own, so the circuit and solver columns are
        empty; its ends are what its conductors' leads go to.

        :param key: Column key, not one of the part's.
        :type key:  str

        :param cable: The cable.
        :type cable:  :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

        :returns: The text.
        :rtype: str
        """

        if key == 'from_end':
            return _edit_handler.cable_end_text(self._ptables, cable, True)

        if key == 'to_end':
            return _edit_handler.cable_end_text(self._ptables, cable, False)

        if key == 'is_filler_wire':
            return 'No'

        if key == 'wire_notes':
            return cable.notes or ''

        if key == 'section_length':
            return f'{self._section.bundle.length_mm:.0f}'

        if key == 'wire_length':
            return f'{cable.length_mm:.0f}'

        return ''

    @_check_types.do
    def text(self, key: str, wire: Any) -> str:
        """
        The text of one cell.

        :param key: Column key.
        :type key:  str

        :param wire: The wire, or cable.
        :type wire:  :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: The text.
        :rtype: str
        """

        if key in _PART_COLUMNS:
            return self._part_text(key, wire.part)

        if wire.db_id in self._section.cables:
            return self._cable_text(key, wire)

        if key == 'from_end':
            return _edit_handler.end_text(self._ptables, wire.start_position3d_id)

        if key == 'to_end':
            return _edit_handler.end_text(self._ptables, wire.stop_position3d_id)

        if key == 'is_filler_wire':
            if wire.is_filler_wire:
                return 'Yes'

            return 'No'

        if key == 'wire_notes':
            return wire.notes or ''

        if key == 'section_length':
            return f'{self._section.bundle.length_mm:.0f}'

        if key == 'wire_length':
            return f'{wire.length_mm:.0f}'

        if key == 'current':
            return self._solved(wire, 'amps')

        if key == 'temperature':
            return self._solved(wire, 'temperature')

        circuit = wire.circuit

        if circuit is None:
            return ''

        names = {'circuit_num': 'circuit_num', 'circuit_name': 'name', 'circuit_notes': 'notes',
                 'circuit_description': 'description'}
        value = getattr(circuit, names[key])

        if value is None:
            return ''

        return str(value)


class ColumnDialog(QtWidgets.QDialog):
    """
    Pick the columns of the layer tables and put them in order.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the dialog with the columns shown now ticked and first.

        :param parent: The parent widget.
        :type parent:  :class:`PySide6.QtWidgets.QWidget`
        """

        super().__init__(parent)

        self.setWindowTitle('Edit Columns')
        self.resize(360, 560)

        self._list = QtWidgets.QListWidget(self)
        self._list.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.InternalMove)

        known = labels()
        chosen = shown()

        for key in chosen + [key for key in known if key not in chosen]:
            item = QtWidgets.QListWidgetItem(known[key], self._list)
            item.setData(QtCore.Qt.ItemDataRole.UserRole, key)
            item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)

            if key in chosen:
                item.setCheckState(QtCore.Qt.CheckState.Checked)
            else:
                item.setCheckState(QtCore.Qt.CheckState.Unchecked)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(QtWidgets.QLabel('Tick the data to show. Drag a name to move its column.', self))
        layout.addWidget(self._list, 1)
        layout.addWidget(buttons)

    @_check_types.do
    def keys(self) -> list[str]:
        """
        The ticked columns, top to bottom.

        :returns: Column keys.
        :rtype: list[str]
        """

        items = [self._list.item(row) for row in range(self._list.count())]
        return [item.data(QtCore.Qt.ItemDataRole.UserRole) for item in items
                if item.checkState() == QtCore.Qt.CheckState.Checked]
