# © 2025-2026 Kevin G. Schlosser

"""The Network tab: every fetch / XHR call the page has made."""

from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtWidgets

from ...scraping import capture_model as _capture_model
from ... import check_types as _check_types

# The list is a rolling window: a page that polls every second would
# otherwise grow it without bound.
MAX_REQUESTS = 2000

_COLUMNS = ('#', 'Method', 'Status', 'Type', 'Size', 'Time', 'URL')
_ERROR_COLOR = QtGui.QColor(220, 80, 80)
_JSON_COLOR = QtGui.QColor(110, 180, 110)


class NetworkModel(QtCore.QAbstractTableModel):
    """
    Table model of the captured requests, oldest first.

    It keeps at most ``MAX_REQUESTS`` of them.
    """

    @_check_types.do
    def __init__(self, parent: QtCore.QObject | None = None):
        """
        Create an empty model.

        :param parent: Qt parent object.
        :type parent: :class:`~PySide6.QtCore.QObject` | None
        """

        super().__init__(parent)
        self._requests: list[_capture_model.CapturedRequest] = []

    @_check_types.do
    def add(self, request: _capture_model.CapturedRequest) -> None:
        """
        Append a request, dropping the oldest one when the list is full.

        :param request: The captured request.
        :type request: :class:`~harness_designer.scraping.capture_model.CapturedRequest`
        """

        if len(self._requests) >= MAX_REQUESTS:
            self.beginRemoveRows(QtCore.QModelIndex(), 0, 0)
            del self._requests[0]
            self.endRemoveRows()

        row = len(self._requests)
        self.beginInsertRows(QtCore.QModelIndex(), row, row)
        self._requests.append(request)
        self.endInsertRows()

    @_check_types.do
    def clear(self) -> None:
        """
        Remove every request.
        """

        self.beginResetModel()
        self._requests.clear()
        self.endResetModel()

    @_check_types.do
    def request_at(self, row: int) -> _capture_model.CapturedRequest:
        """
        Return the request in a row.

        :param row: Row number in this model.
        :type row: int

        :returns: The request.
        :rtype: :class:`~harness_designer.scraping.capture_model.CapturedRequest`
        """

        return self._requests[row]

    @_check_types.do
    def rowCount(self, parent: QtCore.QModelIndex = QtCore.QModelIndex()) -> int:  # NOQA -- Qt override
        """
        Return the number of requests.

        :param parent: Parent index; a valid one has no rows.
        :type parent: :class:`~PySide6.QtCore.QModelIndex`

        :returns: The row count.
        :rtype: int
        """

        if parent.isValid():
            return 0

        return len(self._requests)

    @_check_types.do
    def columnCount(self, parent: QtCore.QModelIndex = QtCore.QModelIndex()) -> int:  # NOQA -- Qt override
        """
        Return the number of columns.

        :param parent: Parent index; a valid one has no columns.
        :type parent: :class:`~PySide6.QtCore.QModelIndex`

        :returns: The column count.
        :rtype: int
        """

        if parent.isValid():
            return 0

        return len(_COLUMNS)

    @_check_types.do
    def headerData(self, section: int, orientation: QtCore.Qt.Orientation,  # NOQA -- Qt override
                   role: int = QtCore.Qt.ItemDataRole.DisplayRole) -> object:
        """
        Return the column titles.

        :param section: Column number.
        :type section: int

        :param orientation: Header orientation.
        :type orientation: :class:`~PySide6.QtCore.Qt.Orientation`

        :param role: Qt data role.
        :type role: int

        :returns: The title for a horizontal display role, otherwise ``None``.
        :rtype: 
        """

        if orientation == QtCore.Qt.Orientation.Horizontal and role == QtCore.Qt.ItemDataRole.DisplayRole:
            return _COLUMNS[section]

        return None

    @_check_types.do
    def data(self, index: QtCore.QModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole) -> object:  # NOQA
        """
        Return the text, tooltip, color or alignment of a cell.

        Failed and error status rows are red and the type of a JSON response green.

        :param index: Cell index.
        :type index: :class:`~PySide6.QtCore.QModelIndex`

        :param role: Qt data role.
        :type role: int

        :returns: The value for the role, or ``None``.
        :rtype: 
        """

        if not index.isValid():
            return None

        request = self._requests[index.row()]
        column = index.column()

        if role == QtCore.Qt.ItemDataRole.DisplayRole:
            return self._text(request, column)

        if role == QtCore.Qt.ItemDataRole.ToolTipRole and column == 6:
            return request.url

        if role == QtCore.Qt.ItemDataRole.ForegroundRole:
            if request.status == 0 or request.status >= 400:
                return _ERROR_COLOR

            if column == 3 and request.is_json:
                return _JSON_COLOR

        if role == QtCore.Qt.ItemDataRole.TextAlignmentRole and column in (0, 2, 4, 5):
            return int(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)

        return None

    @_check_types.do
    def _text(self, request: _capture_model.CapturedRequest, column: int) -> str:
        """
        Format one cell of a request.

        :param request: The request in the row.
        :type request: :class:`~harness_designer.scraping.capture_model.CapturedRequest`

        :param column: Column number.
        :type column: int

        :returns: The display text.
        :rtype: str
        """

        if column == 0:
            return str(request.number)

        if column == 1:
            return request.method

        if column == 2:
            if request.status == 0:
                return 'failed'

            return str(request.status)

        if column == 3:
            if request.is_json:
                return 'json'

            return request.content_type.split('/')[-1] or '-'

        if column == 4:
            return _capture_model.describe_size(request.size)

        if column == 5:
            return f'{request.duration_ms} ms'

        return request.display_url


class _FilterModel(QtCore.QSortFilterProxyModel):
    """
    Proxy showing the requests that match the filter.

    A row is shown when its URL, content type or method contains the filter
    text; optionally only JSON responses are shown.
    """

    @_check_types.do
    def __init__(self, parent: QtCore.QObject | None = None):
        """
        Create the proxy with no filter.

        :param parent: Qt parent object.
        :type parent: :class:`~PySide6.QtCore.QObject` | None
        """

        super().__init__(parent)
        self._text = ''
        self._json_only = False

    @_check_types.do
    def set_text(self, text: str) -> None:
        """
        Set the filter text; case and outer spaces are ignored.

        :param text: Text to look for.
        :type text: str
        """

        self.beginFilterChange()
        self._text = text.strip().lower()
        self.endFilterChange(QtCore.QSortFilterProxyModel.Direction.Rows)

    @_check_types.do
    def set_json_only(self, json_only: bool) -> None:
        """
        Show only JSON responses or all of them.

        :param json_only: ``True`` to hide everything that is not JSON.
        :type json_only: bool
        """

        self.beginFilterChange()
        self._json_only = json_only
        self.endFilterChange(QtCore.QSortFilterProxyModel.Direction.Rows)

    @_check_types.do
    def filterAcceptsRow(self, source_row: int, source_parent: QtCore.QModelIndex) -> bool:  # NOQA -- Qt override
        """
        Tell whether a source row passes the filter.

        :param source_row: Row in the source model.
        :type source_row: int

        :param source_parent: Parent index in the source model.
        :type source_parent: :class:`~PySide6.QtCore.QModelIndex`

        :returns: ``True`` to show the row.
        :rtype: bool
        """

        model = self.sourceModel()
        request = model.request_at(source_row)

        if self._json_only and not request.is_json:
            return False

        if not self._text:
            return True

        haystack = f'{request.url} {request.content_type} {request.method}'.lower()
        return self._text in haystack


class NetworkPanel(QtWidgets.QWidget):
    """
    The Network tab: the fetch and XHR calls the page has made.

    Public signals:

    * requestSelected: A row was selected (``CapturedRequest``).
    * requestsCleared: The list was cleared.
    """

    requestSelected = QtCore.Signal(object)
    requestsCleared = QtCore.Signal()

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None):
        """
        Build the filter bar and the request table.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None
        """

        super().__init__(parent)
        self._model = NetworkModel(self)
        self._filter = _FilterModel(self)
        self._filter.setSourceModel(self._model)

        self._search = QtWidgets.QLineEdit(self)
        self._search.setPlaceholderText('Filter by URL or type')
        self._search.setClearButtonEnabled(True)
        self._json_only = QtWidgets.QCheckBox('JSON only', self)
        self._clear = QtWidgets.QPushButton('Clear', self)

        self._table = QtWidgets.QTableView(self)
        self._table.setModel(self._filter)
        self._table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        self._table.verticalHeader().hide()
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setColumnWidth(0, 40)
        self._table.setColumnWidth(1, 60)
        self._table.setColumnWidth(2, 55)
        self._table.setColumnWidth(3, 60)
        self._table.setColumnWidth(4, 70)
        self._table.setColumnWidth(5, 70)

        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(self._search, 1)
        bar.addWidget(self._json_only)
        bar.addWidget(self._clear)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(bar)
        layout.addWidget(self._table, 1)

        self._search.textChanged.connect(self._filter.set_text)
        self._json_only.toggled.connect(self._filter.set_json_only)
        self._clear.clicked.connect(self.clear)
        self._table.selectionModel().currentRowChanged.connect(self._row_changed)

    @_check_types.do
    def add_request(self, request: _capture_model.CapturedRequest) -> None:
        """
        Add a request to the table.

        The view follows the newest row only if it was already at the bottom.

        :param request: The captured request.
        :type request: :class:`~harness_designer.scraping.capture_model.CapturedRequest`
        """

        # Keep the view at the newest row only when it already was.
        bar = self._table.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 2

        self._model.add(request)
        if at_bottom:
            self._table.scrollToBottom()

    @_check_types.do
    def clear(self) -> None:
        """
        Remove every request and emit ``requestsCleared``.
        """

        self._model.clear()
        self.requestsCleared.emit()

    @_check_types.do
    def request_count(self) -> int:
        """
        Return how many requests are held.

        :returns: The count.
        :rtype: int
        """

        return self._model.rowCount()

    @_check_types.do
    def visible_request_count(self) -> int:
        """
        Return how many requests pass the filter.

        :returns: The count.
        :rtype: int
        """

        return self._filter.rowCount()

    @_check_types.do
    def select_row(self, row: int) -> None:
        """
        Select a visible row, as the user would by clicking it.

        :param row: Row number among the visible rows.
        :type row: int
        """

        self._table.selectRow(row)
        self._row_changed(self._filter.index(row, 0), QtCore.QModelIndex())

    @_check_types.do
    def _row_changed(self, current: QtCore.QModelIndex, previous: QtCore.QModelIndex) -> None:
        """
        Emit ``requestSelected`` for the new current row.

        :param current: New current index in the filtered model.
        :type current: :class:`~PySide6.QtCore.QModelIndex`

        :param previous: Previous current index; not used.
        :type previous: :class:`~PySide6.QtCore.QModelIndex`
        """

        if not current.isValid():
            return

        source = self._filter.mapToSource(current)
        self.requestSelected.emit(self._model.request_at(source.row()))
