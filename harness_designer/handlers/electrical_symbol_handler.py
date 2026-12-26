# © 2025-2026 Kevin G. Schlosser

"""
Adding a user's own schematic symbol.

The user picks an SVG file and the PNG used as its icon, then places and names the
connection points. Both files are copied, with a new GUID as their name, next to
an ``.hdm`` of the symbol's triangles; the originals are not changed.
"""

from typing import TYPE_CHECKING

import os
import shutil
import uuid
import numpy as np

from PySide6 import QtWidgets
from PySide6 import QtGui

from ..shapes import symbols as _symbols
from ..ui.dialogs import electrical_symbol_pins as _pins_dialog
from .. import utils as _utils
from .. import logger as _logger
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database import global_db as _global_db


_TITLE = 'Add Schematic Symbol'


@_check_types.do
def save(global_db: "_global_db.GLBTables", name: str, svg_path: str, png_path: str,
         mesh: np.ndarray, pins: list[tuple[str, float, float]]) -> bytes:
    """
    Store a user's symbol: its files first, then its rows.

    The row is made last so that another seat never sees a symbol without files.
    Nothing is left behind when a step fails.

    :param global_db: The global database tables.
    :type global_db: :class:`~harness_designer.database.global_db.GLBTables`

    :param name: Name shown to the user.
    :type name: str

    :param svg_path: The user's SVG file.
    :type svg_path: str

    :param png_path: The user's PNG file.
    :type png_path: str

    :param mesh: The symbol's triangles.
    :type mesh: :class:`numpy.ndarray`

    :param pins: ``(name, x, z)`` of each connection point, from the centre.
    :type pins: list[tuple[str, float, float]]

    :returns: The new symbol's row id.
    :rtype: bytes
    """

    guid = str(uuid.uuid4())
    svg, png, hdm = [_symbols.user_file(guid, extension)
                     for extension in ('.svg', '.png', _utils.HDM_EXTENSION)]
    symbol = None

    try:
        os.makedirs(os.path.dirname(svg), exist_ok=True)
        shutil.copyfile(svg_path, svg)
        shutil.copyfile(png_path, png)
        _utils.save_hdm(hdm, mesh)

        symbol = global_db.electrical_symbols_table.insert(guid=guid, name=name, is_user=True)

        for pin_name, x, z in pins:
            global_db.electrical_symbol_pins_table.insert(
                symbol_id=symbol.db_id, name=pin_name, x=x, y=0.0, z=z)

    except Exception:
        if symbol is not None:
            global_db.electrical_symbols_table.delete(symbol.db_id)

        for path in (svg, png, hdm):
            if os.path.exists(path):
                os.remove(path)

        raise

    return symbol.db_id


@_check_types.do
def add_symbol(mainframe: "_ui.MainFrame", parent: QtWidgets.QWidget) -> bytes | None:
    """
    Ask for a symbol's files and connection points and add it.

    Cancelling any of the steps adds nothing.

    :param mainframe: The main window.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param parent: The widget the file dialogs belong to.
    :type parent: :class:`~PySide6.QtWidgets.QWidget`

    :returns: The new symbol's row id, or ``None``.
    :rtype: bytes | None
    """

    svg_path, _ = QtWidgets.QFileDialog.getOpenFileName(
        parent, f'{_TITLE}: the SVG file', '', 'SVG files (*.svg)')

    if not svg_path:
        return None

    try:
        mesh, line_ends = _symbols.build_user_mesh(svg_path)
    except Exception as err:  # NOQA -- whatever is wrong with the file, say so
        _logger.traceback(err, f'unable to read the symbol {svg_path}')
        QtWidgets.QMessageBox.warning(parent, _TITLE, f'This SVG file cannot be used:\n\n{err}')
        return None

    name = os.path.splitext(os.path.basename(svg_path))[0]

    # start in the SVG's folder, on the PNG of the same name when there is one
    start = os.path.splitext(svg_path)[0] + '.png'
    if not os.path.exists(start):
        start = os.path.dirname(svg_path)

    png_path, _ = QtWidgets.QFileDialog.getOpenFileName(
        parent, f'{_TITLE}: the PNG file for its button', start, 'PNG files (*.png)')

    if not png_path:
        return None

    if QtGui.QImage(png_path).isNull():
        QtWidgets.QMessageBox.warning(parent, _TITLE, 'This PNG file cannot be read.')
        return None

    dialog = _pins_dialog.ElectricalSymbolPinsDialog(mainframe, name, mesh, line_ends)

    try:
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return None

        pins = dialog.GetValue()
    finally:
        dialog.deleteLater()

    try:
        return save(mainframe.global_db, name, svg_path, png_path, mesh, pins)
    except Exception as err:  # NOQA -- a share that cannot be written, a database error
        _logger.traceback(err, f'unable to add the symbol {name}')
        QtWidgets.QMessageBox.warning(parent, _TITLE, f'The symbol was not added:\n\n{err}')
        return None
