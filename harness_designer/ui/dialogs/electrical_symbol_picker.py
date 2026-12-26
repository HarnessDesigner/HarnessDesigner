# © 2025-2026 Kevin G. Schlosser

"""
Dialog that picks the symbol to put in a housing's box in the schematic.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets
from PySide6 import QtCore

from . import dialog_base as _dialog_base
from ..widgets import symbol_search as _symbol_search
from ...shapes import symbols as _symbols
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui


class ElectricalSymbolDialog(_dialog_base.BaseDialog):
    """
    The symbols of the database as named icons.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame"):
        """
        List every symbol with its icon.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`
        """

        super().__init__(parent, 'Add Symbol', size=(720, 520))

        self._part_ids: list[bytes] = []

        self.symbols = QtWidgets.QListWidget(self.panel)
        self.symbols.setViewMode(QtWidgets.QListView.ViewMode.IconMode)
        self.symbols.setResizeMode(QtWidgets.QListView.ResizeMode.Adjust)
        self.symbols.setMovement(QtWidgets.QListView.Movement.Static)
        self.symbols.setIconSize(QtCore.QSize(100, 60))
        self.symbols.setGridSize(QtCore.QSize(130, 100))
        self.symbols.setWordWrap(True)
        self.symbols.itemDoubleClicked.connect(self._on_double_click)

        self._fill()

        new_symbol = self.button_box.addButton('New Symbol...', QtWidgets.QDialogButtonBox.ButtonRole.ActionRole)
        new_symbol.clicked.connect(self._on_new_symbol)

        layout = QtWidgets.QVBoxLayout(self.panel)
        layout.addWidget(self.symbols)

    @_check_types.do
    def _fill(self) -> None:
        """
        List the symbols of the database, by name.
        """

        parts = sorted(self.mainframe.global_db.electrical_symbols_table, key=lambda part: part.name.lower())

        self._part_ids = []
        self.symbols.clear()

        for part in parts:
            self._part_ids.append(part.db_id)
            icon = _symbol_search.symbol_icon(part.icon_path, self.symbols.viewport())
            self.symbols.addItem(QtWidgets.QListWidgetItem(icon, _symbols.display_name(part.name)))

    @_check_types.do
    def _on_new_symbol(self, *_: object) -> None:
        """
        Add a symbol of the user's own and select it.
        """

        from ...handlers import electrical_symbol_handler as _symbol_handler

        db_id = _symbol_handler.add_symbol(self.mainframe, self)

        if db_id is None:
            return

        self._fill()
        self.symbols.setCurrentRow(self._part_ids.index(db_id))

    @_check_types.do
    def _on_double_click(self, _: QtWidgets.QListWidgetItem) -> None:
        """
        Take the double clicked symbol.
        """

        self.accept()

    @_check_types.do
    def GetValue(self) -> bytes | None:
        """
        The chosen symbol.

        :returns: Its row id, or ``None`` when nothing is chosen.
        :rtype: bytes | None
        """

        row = self.symbols.currentRow()

        if row < 0:
            return None

        return self._part_ids[row]
