# © 2025-2026 Kevin G. Schlosser

"""
The drop down list of schematic symbols with a search field above it.
"""

from typing import TYPE_CHECKING

from PySide6 import QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui

from ...shapes import symbols as _symbols
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ...database.global_db import electrical_symbol as _electrical_symbol


def image_size(height: int) -> QtCore.QSize:
    """
    The size a symbol's image is shown at; the images are 5 wide to 3 high.

    :param height: Height in pixels.
    :type height: int

    :returns: The size.
    :rtype: :class:`~PySide6.QtCore.QSize`
    """

    return QtCore.QSize(height * 5 // 3, height)


# what a symbol's black image is shown in on a dark background
_ON_DARK = QtGui.QColor(200, 200, 200)


@_check_types.do
def symbol_icon(path: str, widget: QtWidgets.QWidget) -> QtGui.QIcon:
    """
    A symbol's image as an icon that shows on the widget's background.

    The images are black on transparent. On a dark background they are recoloured
    light gray; the file is not changed.

    :param path: The image file.
    :type path: str

    :param widget: The widget the icon is shown on.
    :type widget: :class:`~PySide6.QtWidgets.QWidget`

    :returns: The icon.
    :rtype: :class:`~PySide6.QtGui.QIcon`
    """

    widget.ensurePolished()

    if widget.palette().color(widget.backgroundRole()).lightness() >= 128:
        return QtGui.QIcon(path)

    pixmap = QtGui.QPixmap(path)

    if pixmap.isNull():
        return QtGui.QIcon(path)

    painter = QtGui.QPainter(pixmap)
    painter.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(pixmap.rect(), _ON_DARK)
    painter.end()

    return QtGui.QIcon(pixmap)


class SymbolSearch(QtWidgets.QWidget):
    """
    A search field over the symbols' images and names.

    The search ignores case and finds every symbol whose name holds each of the
    typed words anywhere. The one highlighted, which Enter picks, is the closest
    match: the name itself, else one starting with what is typed, else one with a
    word starting with it, else the first listed.

    Public attributes and signals:

    * search: The search field.
    * symbols: The list.
    * chosen: Signal carrying the row id of the picked symbol.
    """

    chosen = QtCore.Signal(bytes)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the empty list.

        :param parent: The owning widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        super().__init__(parent)

        self.search = QtWidgets.QLineEdit(self)
        self.search.setPlaceholderText('Search')
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._on_search)
        self.search.returnPressed.connect(self._on_return)

        self.symbols = QtWidgets.QListWidget(self)
        self.symbols.setUniformItemSizes(True)
        self.symbols.itemClicked.connect(self._on_item)
        self.symbols.itemActivated.connect(self._on_item)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(self.search)
        layout.addWidget(self.symbols)

        self.setFixedSize(320, 420)

    @_check_types.do
    def fill(self, parts: list["_electrical_symbol.ElectricalSymbol"], height: int) -> None:
        """
        List symbols by name and clear the search.

        :param parts: The symbols.
        :type parts: list[:class:`~harness_designer.database.global_db.electrical_symbol.ElectricalSymbol`]

        :param height: Height of the images.
        :type height: int
        """

        self.symbols.clear()
        self.symbols.setIconSize(image_size(height))

        named = sorted(((_symbols.display_name(part.name), part) for part in parts), key=lambda pair: pair[0].casefold())

        for name, part in named:
            item = QtWidgets.QListWidgetItem(symbol_icon(part.icon_path, self.symbols.viewport()), name)
            item.setData(QtCore.Qt.ItemDataRole.UserRole, part.db_id)
            self.symbols.addItem(item)

        self.search.clear()

    @_check_types.do
    def _on_search(self, text: str) -> None:
        """
        Show only the symbols that match.

        :param text: What is typed in the search field.
        :type text: str
        """

        words = text.casefold().split()
        typed = ' '.join(words)
        best = None
        best_rank = 4

        for row in range(self.symbols.count()):
            item = self.symbols.item(row)
            name = item.text().casefold()
            item.setHidden(not all(word in name for word in words))

            if item.isHidden():
                continue

            if name == typed:
                rank = 0
            elif name.startswith(typed):
                rank = 1
            elif f' {typed}' in name:
                rank = 2
            else:
                rank = 3

            if rank < best_rank:
                best, best_rank = item, rank

        if best is not None:
            self.symbols.setCurrentItem(best)
            self.symbols.scrollToItem(best)

    @_check_types.do
    def _on_return(self) -> None:
        """
        Pick the highlighted symbol when Enter is pressed in the search field.
        """

        item = self.symbols.currentItem()

        if item is not None and not item.isHidden():
            self._on_item(item)

    @_check_types.do
    def _on_item(self, item: QtWidgets.QListWidgetItem) -> None:
        """
        Report a picked symbol.

        :param item: Its entry.
        :type item: :class:`~PySide6.QtWidgets.QListWidgetItem`
        """

        self.chosen.emit(item.data(QtCore.Qt.ItemDataRole.UserRole))
