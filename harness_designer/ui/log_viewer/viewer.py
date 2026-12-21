# © 2025-2026 Kevin G. Schlosser

"""
The log viewer panel: a tree of log files beside a table of their entries.

The tree lists the archives and log files, broken down by date and hour, which
are read on background threads when expanded or selected. The file being
written to is followed live, also across a log rotation.
"""

from typing import TYPE_CHECKING, Union as _Union

import threading
import os
import sys
import types
import pandas as pd

from PySide6 import QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui

from harness_designer import app as _app
from ...logger.log_handler import RotationEvent, LOG_COLUMNS, PANDAS_LOCK
from ... import check_types as _check_types

if TYPE_CHECKING:
    from ... import logger as _logger


# The message is the one wide, multiline column: the table gives it all the room that is left.
_MESSAGE_COL = LOG_COLUMNS.index('message')


# ---------------------------------------------------------------------------
# Log level colours (replaces wx.ItemAttr colour mapping)
# ---------------------------------------------------------------------------

_LEVEL_COLOURS = {
    'ERROR':     QtGui.QColor(QtCore.Qt.GlobalColor.red),
    'TRACEBACK': QtGui.QColor(QtCore.Qt.GlobalColor.red),
    'WARNING':   QtGui.QColor(255, 140, 0),
    'WARN':      QtGui.QColor(255, 140, 0),
    'NOTICE':    QtGui.QColor(0, 100, 200),
    'DEBUG':     QtGui.QColor(128, 128, 128),
}


class _LogMessageDelegate(QtWidgets.QStyledItemDelegate):
    """
    Paint multiline log messages without soft wrapping.
    """

    _TEXT_HORIZONTAL_PADDING = 6
    _TEXT_VERTICAL_PADDING = 4

    @_check_types.do
    def paint(self, painter: QtGui.QPainter, option: QtWidgets.QStyleOptionViewItem, index: QtCore.QModelIndex) -> None:
        """
        Draw a cell, breaking the message only at its own newlines.

        Columns other than the message are painted as usual. Painting a message cell
        also sets the height of its row.

        :param painter: The painter.
        :type painter: QtGui.QPainter

        :param option: The item's style options.
        :type option: QtWidgets.QStyleOptionViewItem

        :param index: The item.
        :type index: QtCore.QModelIndex
        """

        if index.column() != _MESSAGE_COL:
            super().paint(painter, option, index)
            return

        opt = QtWidgets.QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)

        view = opt.widget
        if isinstance(view, VirtualLogListCtrl):
            view._ensure_row_height_for_index(index)  # NOQA

        text = opt.text
        opt.text = ''

        if opt.widget is not None:
            style = opt.widget.style()
        else:
            style = QtWidgets.QApplication.style()

        style.drawControl(QtWidgets.QStyle.ControlElement.CE_ItemViewItem,
                          opt, painter, opt.widget)

        text_rect = style.subElementRect(
            QtWidgets.QStyle.SubElement.SE_ItemViewItemText, opt, opt.widget)
        text_rect.adjust(self._TEXT_HORIZONTAL_PADDING,
                         self._TEXT_VERTICAL_PADDING,
                         -self._TEXT_HORIZONTAL_PADDING,
                         -self._TEXT_VERTICAL_PADDING)

        painter.save()
        painter.setFont(opt.font)
        if opt.state & QtWidgets.QStyle.StateFlag.State_Selected:
            painter.setPen(
                opt.palette.color(QtGui.QPalette.ColorRole.HighlightedText))
        else:
            foreground = index.data(QtCore.Qt.ItemDataRole.ForegroundRole)
            if isinstance(foreground, QtGui.QBrush):
                painter.setPen(foreground.color())
            elif isinstance(foreground, QtGui.QColor):
                painter.setPen(foreground)
            else:
                painter.setPen(opt.palette.color(QtGui.QPalette.ColorRole.Text))

        flags = (QtCore.Qt.AlignmentFlag.AlignLeft |
                 QtCore.Qt.AlignmentFlag.AlignTop |
                 QtCore.Qt.TextFlag.TextExpandTabs |
                 QtCore.Qt.TextFlag.TextDontClip)

        painter.drawText(text_rect, flags, text)
        painter.restore()

    @_check_types.do
    def sizeHint(self, option: QtWidgets.QStyleOptionViewItem, index: QtCore.QModelIndex) -> QtCore.QSize:
        """
        Return the size a cell wants.

        A message is as tall as its number of lines and as wide as its longest one.

        :param option: The item's style options.
        :type option: QtWidgets.QStyleOptionViewItem

        :param index: The item.
        :type index: QtCore.QModelIndex

        :returns: The size.
        :rtype: QtCore.QSize
        """

        size = super().sizeHint(option, index)
        if index.column() != _MESSAGE_COL:
            return size

        text = index.data(QtCore.Qt.ItemDataRole.DisplayRole)
        if not text:
            return size

        font_metrics = option.fontMetrics
        lines = str(text).splitlines() or ['']
        line_count = max(1, len(lines))
        height = (
            font_metrics.lineSpacing() * line_count +
            (self._TEXT_VERTICAL_PADDING * 2)
        )
        width = size.width()

        longest_line = max(lines, key=len, default='')
        width = max(
            width,
            font_metrics.horizontalAdvance(longest_line) +
            (self._TEXT_HORIZONTAL_PADDING * 2)
        )

        return QtCore.QSize(width, height)


# ---------------------------------------------------------------------------
# VirtualLogListCtrl replacement: QAbstractTableModel + QTableView
# ---------------------------------------------------------------------------

class _LogModel(QtCore.QAbstractTableModel):
    """
    The table model of the log entries, backed by a pandas DataFrame.

    The columns are those of ``log_handler.LOG_COLUMNS``, in that order, so a
    column number is also a DataFrame column position.
    """

    # Column order is fixed and matches self._data's column order exactly
    # (build_message(), _create_logfile() and the CSV header all take it from
    # LOG_COLUMNS), so index.column() can be used as a DataFrame column
    # position directly instead of going through a name.
    _HEADERS = ['Timestamp', 'Level', 'Thread', 'Message']
    _COLS = LOG_COLUMNS
    _LEVEL_COL = _COLS.index('level')

    @_check_types.do
    def __init__(self, parent: QtCore.QObject | None = None):
        """
        Create an empty model.

        :param parent: Qt parent object.
        :type parent: QtCore.QObject | None
        """

        super().__init__(parent)

        with PANDAS_LOCK:
            self._data = pd.DataFrame(columns=LOG_COLUMNS)

    @_check_types.do
    def rowCount(self, parent: QtCore.QModelIndex = QtCore.QModelIndex()) -> int:
        """
        Return the number of log entries.

        :param parent: Parent index; not used.
        :type parent: QtCore.QModelIndex

        :returns: The number of rows.
        :rtype: int
        """

        return len(self._data)

    @_check_types.do
    def columnCount(self, parent: QtCore.QModelIndex = QtCore.QModelIndex()) -> int:
        """
        Return the number of columns.

        :param parent: Parent index; not used.
        :type parent: QtCore.QModelIndex

        :returns: The number of columns.
        :rtype: int
        """

        return len(self._HEADERS)

    @_check_types.do
    def headerData(self, section: int, orientation: QtCore.Qt.Orientation, role: int = QtCore.Qt.ItemDataRole.DisplayRole) -> str | None:
        """
        Return the title of a column.

        :param section: Column number.
        :type section: int

        :param orientation: Only the horizontal header has titles.
        :type orientation: QtCore.Qt.Orientation

        :param role: Only ``DisplayRole`` is answered.
        :type role: int

        :returns: The title, or ``None``.
        :rtype: str | None
        """

        if (
            orientation == QtCore.Qt.Orientation.Horizontal and
            role == QtCore.Qt.ItemDataRole.DisplayRole
        ):
            return self._HEADERS[section]

    @_check_types.do
    def data(self, index: QtCore.QModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole) -> str | QtGui.QColor | None:
        """
        Return the text of a cell, or the colour its log level gives it.

        :param index: The cell.
        :type index: QtCore.QModelIndex

        :param role: What is asked for.
        :type role: int

        :returns: The text, the colour, or ``None``.
        :rtype: str | QtGui.QColor | None
        """

        row = index.row()
        if not index.isValid() or row >= len(self._data):
            return None

        # .iat is pandas' positional scalar accessor - row/column indexes
        # straight in, no intermediate Series and no name lookup. data()
        # runs once per visible cell on every repaint/scroll, so avoiding
        # that per-call Series allocation actually matters here.
        if role == QtCore.Qt.ItemDataRole.DisplayRole:
            return str(self._data.iat[row, index.column()])

        if role == QtCore.Qt.ItemDataRole.ForegroundRole:
            level = str(self._data.iat[row, self._LEVEL_COL]).upper()
            for key, colour in _LEVEL_COLOURS.items():
                if key in level:
                    return colour

        return None

    @_check_types.do
    def set_data(self, df: pd.DataFrame) -> None:
        """
        Replace all entries and reset the model.

        The DataFrame is kept, not copied: nothing changes its columns in place.

        :param df: The log entries.
        :type df: pandas.DataFrame
        """

        self.beginResetModel()

        # No copy: nothing here or downstream ever mutates a column on this
        # DataFrame in place, and every source (log_handler.write(),
        # read_log(), the filter helpers below) already hands over a
        # correctly-typed, independently-owned DataFrame.
        if not df.empty:
            self._data = df
        else:
            with PANDAS_LOCK:
                self._data = pd.DataFrame(columns=LOG_COLUMNS)

        self.endResetModel()

    @_check_types.do
    def append_data(self, df: pd.DataFrame) -> None:
        """
        Add entries after the existing ones.

        :param df: The new entries; nothing happens when it is empty.
        :type df: pandas.DataFrame
        """

        if df.empty:
            return

        first = len(self._data)
        last = first + len(df) - 1
        self.beginInsertRows(QtCore.QModelIndex(), first, last)

        with PANDAS_LOCK:
            self._data = pd.concat([self._data, df], ignore_index=True)

        self.endInsertRows()


class VirtualLogListCtrl(QtWidgets.QTableView):
    """
    The read-only table of log entries.

    Rows are one line high; a row with a multiline message is made taller when it
    is painted.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None):
        """
        Create the table with its model, column widths and message delegate.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget | None
        """

        super().__init__(parent)

        self._model = _LogModel(self)
        self.setModel(self._model)

        self.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)

        self.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)

        self.setEditTriggers(
            QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)

        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self.verticalHeader().setVisible(False)

        self.verticalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.ResizeMode.Fixed)

        self.setItemDelegateForColumn(_MESSAGE_COL, _LogMessageDelegate(self))

        hdr = self.horizontalHeader()
        hdr.resizeSection(0, 180)
        hdr.resizeSection(1, 100)
        hdr.resizeSection(2, 160)
        hdr.setSectionResizeMode(
            _MESSAGE_COL, QtWidgets.QHeaderView.ResizeMode.Stretch)
        hdr.sectionResized.connect(self._on_section_resized)

        self._is_destroyed = False

        self._default_row_height = max(
            self.fontMetrics().height() + 8,
            self.verticalHeader().defaultSectionSize()
        )
        self.verticalHeader().setDefaultSectionSize(self._default_row_height)
        self._multiline_height_cache: dict[int, int] = {}
        self._height_update_guard = False

    @_check_types.do
    def Destroy(self) -> None:
        """
        Mark the table destroyed and schedule it for deletion.
        """

        self._is_destroyed = True
        self.deleteLater()

    @_check_types.do
    def _row_height_for_text(self, text: str) -> int:
        """
        The row height needed to show a message.

        :param text: The message.
        :type text: str

        :returns: Height in pixels for its number of lines, with margins.
        :rtype: int
        """

        font_metrics = self.fontMetrics()
        lines = str(text).splitlines() or ['']
        line_count = max(1, len(lines))
        top_bottom_margins = 8
        return (font_metrics.lineSpacing() * line_count) + top_bottom_margins

    @_check_types.do
    def _ensure_row_height_for_index(self, index: QtCore.QModelIndex) -> None:
        """
        Make the row of a multiline message tall enough.

        Heights are cached by row.

        :param index: A cell of the row, normally the message cell.
        :type index: QtCore.QModelIndex
        """

        if self._height_update_guard or not index.isValid():
            return

        row = index.row()
        if row < 0:
            return

        text = index.data(QtCore.Qt.ItemDataRole.DisplayRole)
        if not text or '\n' not in text:
            return

        height = self._multiline_height_cache.get(row)
        if height is None:
            height = max(self._default_row_height, self._row_height_for_text(text))
            self._multiline_height_cache[row] = height

        if self.rowHeight(row) == height:
            return

        self._height_update_guard = True
        try:
            self.setRowHeight(row, height)
        finally:
            self._height_update_guard = False

    @_check_types.do
    def is_at_bottom(self) -> bool:
        """
        Whether the view is scrolled to its last row.

        :returns: ``True`` when at the bottom.
        :rtype: bool
        """

        scrollbar = self.verticalScrollBar()
        return scrollbar.value() >= scrollbar.maximum()

    @_check_types.do
    def AppendData(self, data: pd.DataFrame) -> None:
        """
        Append rows, staying at the bottom if the view was there.

        The caller must already be on the main thread: ``ViewerPanel.new_data`` only
        reaches here there.

        :param data: The new log entries.
        :type data: pandas.DataFrame
        """

        if self._is_destroyed:
            return

        was_at_bottom = self.is_at_bottom()
        self._model.append_data(data)
        self.viewport().update()

        if was_at_bottom:
            self.scrollToBottom()

    @_check_types.do
    def SetData(self, df: pd.DataFrame) -> None:
        """
        Show a different set of log entries.

        :param df: The entries.
        :type df: pandas.DataFrame
        """

        self._multiline_height_cache.clear()
        self._model.set_data(df)
        self.viewport().update()

    @_check_types.do
    def _on_section_resized(self, logical_index: int,
                            _old_size: int, _new_size: int) -> None:
        """
        Do nothing when a column is resized.

        Row height depends only on the number of newlines, not on column width.

        :param logical_index: Column number.
        :type logical_index: int

        :param _old_size: Old width.
        :type _old_size: int

        :param _new_size: New width.
        :type _new_size: int
        """

        # Row height depends only on explicit newline count, not column width.
        return


# ---------------------------------------------------------------------------
# LogViewerPanel — QSplitter replacing wx.SplitterWindow
# ---------------------------------------------------------------------------

class ViewerPanel(QtWidgets.QSplitter):
    """
    A tree of log files and archives beside the table of their entries.

    The entries of the file being written to are kept in memory and updated by the
    log handler; other files, dates and hours are read when selected.

    * logger: The logger whose files are shown.
    * treectrl: The tree.
    * log_list: The table.
    * current_data: The entries last displayed.
    * expanded_items: ``id()`` of the tree items whose children are loaded.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None, logger: _Union["_logger.Log", types.ModuleType]):
        """
        Build the tree and the table and start following the log.

        The tree and the current log are loaded once the event loop regains control.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget | None

        :param logger: The logger, which gives the log handler and records errors.
        :type logger: :class:`~harness_designer.logger.log_handler.Log` | types.ModuleType
        """

        super().__init__(QtCore.Qt.Orientation.Horizontal, parent)

        self.logger = logger
        self._is_destroyed = False
        with PANDAS_LOCK:
            self.current_data = pd.DataFrame()

        self.expanded_items: set = set()

        # The full, ever-growing content of the currently-active (still
        # being written to) log file. Kept up to date by new_data() below,
        # which only ever runs on this thread (see the bind() call further
        # down), so nothing needs to lock access to it. Selecting the
        # active file's tree node reads from here instead of re-parsing it
        # off disk, and avoids re-reading a file the writer thread might
        # be appending to at that exact moment.
        with PANDAS_LOCK:
            self._active_buffer = pd.DataFrame(columns=LOG_COLUMNS)

        # True only when the tree's unfiltered active-file node is what's
        # currently selected - date/hour-filtered views and other files
        # are snapshots and don't live-update.
        self._viewing_active = False
        # counts the tree selections, so a file that finishes loading after
        # another one was picked is not shown over it
        self._load_generation = 0

        # Left pane: tree
        self.treectrl = QtWidgets.QTreeWidget(self)
        self.treectrl.setHeaderHidden(True)
        self.treectrl.setRootIsDecorated(True)
        self.root = QtWidgets.QTreeWidgetItem(self.treectrl, ['Logs'])
        self.treectrl.addTopLevelItem(self.root)

        # Right pane: log list
        self.log_list = VirtualLogListCtrl(self)

        self.addWidget(self.treectrl)
        self.addWidget(self.log_list)
        self.setSizes([200, 800])
        self.setCollapsible(0, False)
        self.setCollapsible(1, False)

        self.treectrl.itemSelectionChanged.connect(
            self._on_tree_selection_changed)

        self.treectrl.itemExpanded.connect(self.on_tree_expanding)
        self.treectrl.itemCollapsed.connect(self.on_tree_collapsed)

        # set while new_data() keeps failing, so the failure is reported once for each run of failures
        self._new_data_failed = False

        # The log's writer thread calls new_data(); its call_on_main_now decorator passes each call to the main thread.
        logger.log_handler.bind(self.new_data)

        @_check_types.do
        def _do() -> None:
            """
            Load the tree and the current log, with a wait cursor.
            """

            QtWidgets.QApplication.setOverrideCursor(
                QtCore.Qt.CursorShape.WaitCursor)

            try:
                self.load()
                self._load_current_log_initial()
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()

        # Defers _do() until the event loop regains control - this call is
        # already on the main thread (construction always is), so it's
        # CallLater's job, not CallAfter's.
        _app.CallLater(_do)

    @_check_types.do
    def Destroy(self) -> None:
        """
        Stop accepting log entries and schedule the panel for deletion.
        """

        self._is_destroyed = True
        self.log_list.Destroy()
        self.deleteLater()

    @_check_types.do
    def _clear_active_buffer(self) -> None:
        """
        Empty the active file's buffer.

        Called when a new, empty log file starts, so nothing from the rotated-out file
        lingers in it.
        """

        with PANDAS_LOCK:
            self._active_buffer = pd.DataFrame(columns=LOG_COLUMNS)

    @_check_types.do
    def _extend_active_buffer(self, df: pd.DataFrame) -> None:
        """
        Add entries to the active file's buffer.

        Used both for the initial full read of the active file at startup and for
        individual live entries as they are written: a concat onto the (empty, at
        startup) buffer handles a thousand-row DataFrame the same way it handles a
        single-row one, so there is no separate "initial load" code path.

        :param df: The entries.
        :type df: pandas.DataFrame
        """

        with PANDAS_LOCK:
            self._active_buffer = pd.concat(
                [self._active_buffer, df], ignore_index=True)

    @_check_types.do
    def _load_current_log_initial(self) -> None:
        """
        Read the active log file into the buffer and show it.

        A failure is logged.
        """

        try:
            current_log_path = self.logger.log_handler.get_current_log_path()
            if current_log_path and os.path.exists(current_log_path):
                df = self._read_log_file(current_log_path)
                self._extend_active_buffer(df)
                self._viewing_active = True
                self.current_data = self._active_buffer
                self.log_list.SetData(self._active_buffer)

        except Exception as e:
            self.logger.error(f"Failed to load initial log: {e}")

    @_app.call_on_main_now
    @_check_types.do
    def new_data(self, data: pd.DataFrame | RotationEvent) -> None:
        """
        Take an entry or a rotation from the log handler.

        This is the callback bound with ``LogHandler.bind()``. The log writer thread
        calls it; ``call_on_main_now`` runs it on the main thread, without making the
        writer wait.

        A failure is written once for each run of failures to the real stderr, and NOT
        logged: this panel is fed by the log, so logging the failure would send it
        straight back here, and a failure that lasts becomes an endless chain of errors
        (seen 2026-12-09, when the widgets were already deleted at shutdown).

        :param data: A DataFrame for a new entry, or a rotation event.
        :type data: pandas.DataFrame | :class:`~harness_designer.logger.log_handler.RotationEvent`
        """

        if self._is_destroyed:
            return

        try:
            if isinstance(data, RotationEvent):
                self._handle_rotation(data)
            else:
                self._handle_new_row(data)

            self._new_data_failed = False
        except Exception as e:  # NOQA
            if self._new_data_failed:
                return

            self._new_data_failed = True

            if sys.__stderr__ is not None:
                try:
                    sys.__stderr__.write(f"Error in the log viewer: {e}\n")
                except Exception:  # NOQA
                    pass

    @_check_types.do
    def _handle_new_row(self, df: pd.DataFrame) -> None:
        """
        Take an entry written to the still-open active file.

        :param df: The entry.
        :type df: pandas.DataFrame
        """

        self._extend_active_buffer(df)
        if self._viewing_active:
            # AppendData scrolls the new row into view only if the view
            # was already scrolled to the bottom.
            self.log_list.AppendData(df)

    @_check_types.do
    def _handle_rotation(self, event: RotationEvent) -> None:
        """
        React to the active file rotating to a new one at its size limit.

        ``event.closed_path`` is where the old active file's content now lives on its
        own; if that same rotation also archived it (and other closed files),
        ``event.archive_path`` is set and ``closed_path`` only exists as a member of
        that archive now. Either is needed to keep following it correctly if the user
        was reading its history rather than watching its tail.

        :param event: The rotation.
        :type event: :class:`~harness_designer.logger.log_handler.RotationEvent`
        """

        # Was the tail of the file that just rotated out what was on
        # screen? Check before clearing anything - AppendData() for the
        # entry that triggered this rotation has already run by this
        # point (write() notifies before checking the size), so this
        # reflects "were they following the file that just closed."
        was_following_tail = self._viewing_active and self.log_list.is_at_bottom()
        was_viewing_active = self._viewing_active

        self._clear_active_buffer()
        self.load()

        if was_following_tail:
            # Keep following: switch to the new (currently empty) active
            # file. _viewing_active stays True.
            active_path = self.logger.log_handler.get_current_log_path()
            self._select_tree_item_for_path(active_path)
            self.current_data = self._active_buffer
            self.log_list.SetData(self._active_buffer)
        elif was_viewing_active:
            # Was reading the file that just rotated out, scrolled away
            # from its tail - leave the displayed content exactly as-is,
            # just point the tree selection at wherever it lives now
            # instead of the now-stale "pending" one load() just dropped.
            self._viewing_active = False
            if event.archive_path is not None:
                self._select_archived_file(
                    event.archive_path, os.path.basename(event.closed_path))
            else:
                self._select_tree_item_for_path(event.closed_path)
        # else: viewing something else entirely (another file, a filtered
        # view, an archive) - the active file rotating doesn't concern
        # this view beyond the tree refresh above.

    @_check_types.do
    def _select_tree_item_for_path(self, path: str) -> bool:
        """
        Select the tree item of a log file without reloading the table.

        :meth:`_handle_rotation` has already decided what is displayed.

        :param path: Path of the log file.
        :type path: str

        :returns: ``True`` if the item was found.
        :rtype: bool
        """

        for i in range(self.root.childCount()):
            child = self.root.child(i)
            item_data = child.data(0, QtCore.Qt.ItemDataRole.UserRole)
            if item_data and item_data.get('type') == 'file' \
                    and item_data.get('path') == path:
                self.treectrl.blockSignals(True)
                try:
                    self.treectrl.setCurrentItem(child)
                finally:
                    self.treectrl.blockSignals(False)
                return True
        return False

    @_check_types.do
    def _select_archived_file(self, archive_path: str, filename: str) -> bool:
        """
        Select a file inside an archive without reloading the table.

        The archive's (just created, so not yet expanded) tree item is found, its
        member list loaded and the file selected, for the same reason as
        :meth:`_select_tree_item_for_path`.

        :param archive_path: Path of the archive.
        :type archive_path: str

        :param filename: Name of the log file in the archive.
        :type filename: str

        :returns: ``True`` if the file was found.
        :rtype: bool
        """

        for i in range(self.root.childCount()):
            archive_item = self.root.child(i)
            item_data = archive_item.data(0, QtCore.Qt.ItemDataRole.UserRole)
            if not item_data or item_data.get('type') != 'archive' \
                    or item_data.get('path') != archive_path:
                continue

            self._load_archive_files(archive_item, archive_path, id(archive_item))

            for j in range(archive_item.childCount()):
                file_item = archive_item.child(j)
                file_data = file_item.data(0, QtCore.Qt.ItemDataRole.UserRole)
                if file_data and file_data.get('filename') == filename:
                    self.treectrl.blockSignals(True)
                    try:
                        archive_item.setExpanded(True)
                        self.treectrl.setCurrentItem(file_item)
                    finally:
                        self.treectrl.blockSignals(False)
                    return True
            return False

        return False

    # ------------------------------------------------------------------
    # Tree selection
    # ------------------------------------------------------------------

    @_check_types.do
    def _on_tree_selection_changed(self) -> None:
        """
        Show the entries of the selected tree item.

        The active file is shown from the buffer in memory, which also avoids reading
        it while the writer thread is appending to it. Anything else is read on a
        background thread.
        """

        items = self.treectrl.selectedItems()
        if not items:
            return

        item = items[0]
        data = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
        if not data:
            return

        item_type = data.get('type')
        is_active_file = (
            item_type == 'file'
            and data['path'] == self.logger.log_handler.get_current_log_path())
        self._viewing_active = is_active_file
        self._load_generation += 1

        if is_active_file:
            # Already have the full, up-to-date content in memory via
            # new_data() - no need to re-read it off disk (and no risk of
            # reading it while the writer thread is mid-append).
            self.current_data = self._active_buffer
            self.log_list.SetData(self._active_buffer)
        elif item_type == 'file':
            self._load_log_data(data['path'])
        elif item_type == 'date':
            self._load_log_data(data['file'], date_filter=data['date'])
        elif item_type == 'hour':
            self._load_log_data(
                data['file'], date_filter=data['date'], hour_filter=data['hour'])
        elif item_type == 'archive_file':
            self._load_archive_file(data['archive_path'], data['filename'])
        elif item_type == 'archive_date':
            self._load_archive_file(
                data['archive_path'], data['filename'], date_filter=data['date'])
        elif item_type == 'archive_hour':
            self._load_archive_file(
                data['archive_path'], data['filename'],
                date_filter=data['date'], hour_filter=data['hour'])

    @_check_types.do
    def on_tree_expanding(self, item: QtWidgets.QTreeWidgetItem) -> None:
        """
        Load the children of a tree item the first time it is expanded.

        :param item: The expanded item.
        :type item: QtWidgets.QTreeWidgetItem
        """

        item_id = id(item)
        if item_id in self.expanded_items:
            return

        data = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
        if not data:
            return

        item_type = data.get('type')
        if item_type == 'file':
            self._load_dates_for_file(item, data['path'], item_id)
        elif item_type == 'date':
            self._load_hours_for_date(item, data['file'], data['date'], item_id)
        elif item_type == 'archive':
            self._load_archive_files(item, data['path'], item_id)
        elif item_type == 'archive_file':
            self._load_dates_for_archive_file(
                item, data['archive_path'], data['filename'], item_id)
        elif item_type == 'archive_date':
            self._load_hours_for_archive_date(
                item, data['archive_path'], data['filename'], data['date'], item_id)

    @_check_types.do
    def on_tree_collapsed(self, item: QtWidgets.QTreeWidgetItem) -> None:
        """
        Drop a collapsed item's children, to be loaded again next time.

        :param item: The collapsed item.
        :type item: QtWidgets.QTreeWidgetItem
        """

        item_id = id(item)
        self.expanded_items.discard(item_id)
        item.takeChildren()
        QtWidgets.QTreeWidgetItem(item, ['Loading...'])

    # ------------------------------------------------------------------
    # Lazy-load helpers
    # ------------------------------------------------------------------

    @_check_types.do
    def _load_dates_for_file(self, file_item: QtWidgets.QTreeWidgetItem,
                             log_path: str, item_id: int) -> None:
        """
        List the dates in a log file under its tree item, in the background.

        :param file_item: The file's tree item.
        :type file_item: QtWidgets.QTreeWidgetItem

        :param log_path: Path of the log file.
        :type log_path: str

        :param item_id: ``id()`` of the tree item.
        :type item_id: int
        """

        file_item.takeChildren()
        QtWidgets.QTreeWidgetItem(file_item, ['Loading dates...'])

        @_check_types.do
        def load_dates() -> None:
            """
            Read the dates and hand them to the main thread.
            """

            dates = self._get_dates_in_log(log_path)
            _app.CallAfter(self._populate_dates, file_item, log_path, dates, item_id)

        threading.Thread(target=load_dates, daemon=True).start()

    @_check_types.do
    def _populate_dates(self, parent_item: QtWidgets.QTreeWidgetItem, log_path: str,
                        dates: list[str], item_id: int) -> None:
        """
        Add the date items under a log file's tree item.

        :param parent_item: The file's tree item.
        :type parent_item: QtWidgets.QTreeWidgetItem

        :param log_path: Path of the log file.
        :type log_path: str

        :param dates: Dates as ``YYYY-MM-DD``.
        :type dates: list[str]

        :param item_id: ``id()`` of the tree item.
        :type item_id: int
        """

        parent_item.takeChildren()
        self.expanded_items.add(item_id)

        if not dates:
            QtWidgets.QTreeWidgetItem(parent_item, ['(No dates found)'])
            return

        for date_str in dates:
            date_item = QtWidgets.QTreeWidgetItem(parent_item, [date_str])
            date_item.setData(0,
                              QtCore.Qt.ItemDataRole.UserRole,
                              {'type': 'date', 'file': log_path, 'date': date_str})

            QtWidgets.QTreeWidgetItem(date_item, ['Loading...'])

    @_check_types.do
    def _load_hours_for_date(self, date_item: QtWidgets.QTreeWidgetItem, log_path: str,
                             date_str: str, item_id: int) -> None:
        """
        List the hours of one date under its tree item, in the background.

        :param date_item: The date's tree item.
        :type date_item: QtWidgets.QTreeWidgetItem

        :param log_path: Path of the log file.
        :type log_path: str

        :param date_str: The date.
        :type date_str: str

        :param item_id: ``id()`` of the tree item.
        :type item_id: int
        """

        date_item.takeChildren()
        QtWidgets.QTreeWidgetItem(date_item, ['Loading hours...'])

        @_check_types.do
        def load_hours() -> None:
            """
            Read the hours and hand them to the main thread.
            """

            hours = self._get_hours_in_date(log_path, date_str)
            _app.CallAfter(self._populate_hours,
                           date_item, log_path, date_str, hours, item_id, False)

        threading.Thread(target=load_hours, daemon=True).start()

    @_check_types.do
    def _populate_hours(self, parent_item: QtWidgets.QTreeWidgetItem,
                        log_path: str | None, date_str: str,
                        hours: list[int], item_id: int, is_archive: bool,
                        archive_path: str | None = None, filename: str | None = None) -> None:
        """
        Add the hour items under a date's tree item.

        :param parent_item: The date's tree item.
        :type parent_item: QtWidgets.QTreeWidgetItem

        :param log_path: Path of the log file, ``None`` for an archived one.
        :type log_path: str | None

        :param date_str: The date.
        :type date_str: str

        :param hours: Hours of the day that have entries.
        :type hours: list[int]

        :param item_id: ``id()`` of the tree item.
        :type item_id: int

        :param is_archive: Whether the date is in an archived file.
        :type is_archive: bool

        :param archive_path: Path of the archive, for an archived file.
        :type archive_path: str | None

        :param filename: Name of the file in the archive.
        :type filename: str | None
        """

        parent_item.takeChildren()
        self.expanded_items.add(item_id)
        if not hours:
            QtWidgets.QTreeWidgetItem(parent_item, ['(No hours found)'])
            return

        for hour in hours:
            hour_label = f"{hour:02d}:00 - {hour:02d}:59"
            hour_item = QtWidgets.QTreeWidgetItem(parent_item, [hour_label])
            if is_archive:
                hour_item.setData(0,
                                  QtCore.Qt.ItemDataRole.UserRole,
                                  {'type': 'archive_hour',
                                   'archive_path': archive_path, 'filename': filename,
                                   'date': date_str, 'hour': hour})

            else:
                hour_item.setData(0, QtCore.Qt.ItemDataRole.UserRole,
                                  {'type': 'hour', 'file': log_path,
                                   'date': date_str, 'hour': hour})

    @_check_types.do
    def _load_archive_files(self, archive_item: QtWidgets.QTreeWidgetItem,
                            archive_path: str, item_id: int) -> None:
        """
        List the log files of an archive under its tree item.

        A failure is logged and shown in the tree.

        :param archive_item: The archive's tree item.
        :type archive_item: QtWidgets.QTreeWidgetItem

        :param archive_path: Path of the archive.
        :type archive_path: str

        :param item_id: ``id()`` of the tree item.
        :type item_id: int
        """

        archive_item.takeChildren()
        try:
            names = self.logger.log_handler.list_archive_contents(archive_path)
            self.expanded_items.add(item_id)
            for name in names:
                if name.endswith('.log'):
                    child = QtWidgets.QTreeWidgetItem(archive_item, [name])
                    child.setData(0, QtCore.Qt.ItemDataRole.UserRole,
                                  {'type': 'archive_file',
                                   'archive_path': archive_path, 'filename': name})

                    QtWidgets.QTreeWidgetItem(child, ['Loading...'])
        except Exception as e:
            self.logger.error(f"Failed to load archive {archive_path}: {e}")
            QtWidgets.QTreeWidgetItem(archive_item, ['(Error loading archive)'])

    @_check_types.do
    def _load_dates_for_archive_file(self, file_item: QtWidgets.QTreeWidgetItem,
                                     archive_path: str, filename: str, item_id: int) -> None:
        """
        List the dates in an archived file under its item, in the background.

        :param file_item: The file's tree item.
        :type file_item: QtWidgets.QTreeWidgetItem

        :param archive_path: Path of the archive.
        :type archive_path: str

        :param filename: Name of the file in the archive.
        :type filename: str

        :param item_id: ``id()`` of the tree item.
        :type item_id: int
        """

        file_item.takeChildren()
        QtWidgets.QTreeWidgetItem(file_item, ['Loading dates...'])

        @_check_types.do
        def load_dates() -> None:
            """
            Read the dates and hand them to the main thread.
            """

            dates = self._get_dates_in_archive(archive_path, filename)

            _app.CallAfter(self._populate_archive_dates,
                           file_item, archive_path, filename, dates, item_id)

        threading.Thread(target=load_dates, daemon=True).start()

    @_check_types.do
    def _populate_archive_dates(self, parent_item: QtWidgets.QTreeWidgetItem,
                                archive_path: str, filename: str,
                                dates: list[str], item_id: int) -> None:
        """
        Add the date items under an archived file's tree item.

        :param parent_item: The file's tree item.
        :type parent_item: QtWidgets.QTreeWidgetItem

        :param archive_path: Path of the archive.
        :type archive_path: str

        :param filename: Name of the file in the archive.
        :type filename: str

        :param dates: Dates as ``YYYY-MM-DD``.
        :type dates: list[str]

        :param item_id: ``id()`` of the tree item.
        :type item_id: int
        """

        parent_item.takeChildren()
        self.expanded_items.add(item_id)
        if not dates:
            QtWidgets.QTreeWidgetItem(parent_item, ['(No dates found)'])
            return
        for date_str in dates:
            date_item = QtWidgets.QTreeWidgetItem(parent_item, [date_str])
            date_item.setData(0, QtCore.Qt.ItemDataRole.UserRole,
                              {'type': 'archive_date', 'archive_path': archive_path,
                               'filename': filename, 'date': date_str})

            QtWidgets.QTreeWidgetItem(date_item, ['Loading...'])

    @_check_types.do
    def _load_hours_for_archive_date(self, date_item: QtWidgets.QTreeWidgetItem,
                                     archive_path: str, filename: str,
                                     date_str: str, item_id: int) -> None:
        """
        List the hours of a date in an archived file, in the background.

        :param date_item: The date's tree item.
        :type date_item: QtWidgets.QTreeWidgetItem

        :param archive_path: Path of the archive.
        :type archive_path: str

        :param filename: Name of the file in the archive.
        :type filename: str

        :param date_str: The date.
        :type date_str: str

        :param item_id: ``id()`` of the tree item.
        :type item_id: int
        """

        date_item.takeChildren()
        QtWidgets.QTreeWidgetItem(date_item, ['Loading hours...'])

        @_check_types.do
        def load_hours() -> None:
            """
            Read the hours and hand them to the main thread.
            """

            hours = self._get_hours_in_archive_date(archive_path, filename, date_str)

            _app.CallAfter(self._populate_hours,
                           date_item, None, date_str, hours, item_id,
                           True, archive_path, filename)

        threading.Thread(target=load_hours, daemon=True).start()

    # ------------------------------------------------------------------
    # Data loading
    # ------------------------------------------------------------------

    @_check_types.do
    def _load_log_data(self, log_path: str, date_filter: str | None = None,
                       hour_filter: int | None = None) -> None:
        """
        Read a log file in the background and show it.

        :param log_path: Path of the log file.
        :type log_path: str

        :param date_filter: Show only this date.
        :type date_filter: str | None

        :param hour_filter: Show only this hour of that date; ignored without a date.
        :type hour_filter: int | None
        """

        generation = self._load_generation

        @_check_types.do
        def load_data() -> None:
            """
            Read and filter the file, then hand it to the main thread.
            """

            df = self._read_log_file(log_path)
            if date_filter and hour_filter is not None:
                df = self._filter_by_date_and_hour(df, date_filter, hour_filter)
            elif date_filter:
                df = self._filter_by_date(df, date_filter)

            _app.CallAfter(self._display_log_data, df, generation)

        threading.Thread(target=load_data, daemon=True).start()

    @_check_types.do
    def _load_archive_file(self, archive_path: str, filename: str,
                           date_filter: str | None = None,
                           hour_filter: int | None = None) -> None:
        """
        Read an archived log file in the background and show it.

        :param archive_path: Path of the archive.
        :type archive_path: str

        :param filename: Name of the file in the archive.
        :type filename: str

        :param date_filter: Show only this date.
        :type date_filter: str | None

        :param hour_filter: Show only this hour of that date; ignored without a date.
        :type hour_filter: int | None
        """

        generation = self._load_generation

        @_check_types.do
        def load_data() -> None:
            """
            Read and filter the file, then hand it to the main thread.
            """

            df = self._read_archive_file(archive_path, filename)
            if date_filter and hour_filter is not None:
                df = self._filter_by_date_and_hour(df, date_filter, hour_filter)
            elif date_filter:
                df = self._filter_by_date(df, date_filter)

            _app.CallAfter(self._display_log_data, df, generation)

        threading.Thread(target=load_data, daemon=True).start()

    @_check_types.do
    def _display_log_data(self, df: pd.DataFrame, generation: int) -> None:
        """
        Show entries loaded from a file, unless another item was picked since.

        :param df: The entries.
        :type df: pandas.DataFrame

        :param generation: The selection count when the load began.
        :type generation: int
        """

        if generation != self._load_generation:
            return

        self.current_data = df
        self.log_list.SetData(df)

    # ------------------------------------------------------------------
    # File / data helpers (I/O delegated to LogHandler; this layer just
    # adds the UI-facing error handling and empty-DataFrame fallback).
    # ------------------------------------------------------------------

    @_check_types.do
    def _read_log_file(self, log_path: str) -> pd.DataFrame:
        """
        Read a log file through the log handler.

        :param log_path: Path of the log file.
        :type log_path: str

        :returns: The entries; empty if reading fails, which is logged.
        :rtype: pandas.DataFrame
        """

        try:
            return self.logger.log_handler.read_log(log_path)
        except Exception as e:
            self.logger.error(f"Failed to read log file {log_path}: {e}")

            with PANDAS_LOCK:
                return pd.DataFrame(columns=LOG_COLUMNS)

    @_check_types.do
    def _read_archive_file(self, archive_path: str, filename: str) -> pd.DataFrame:
        """
        Read an archived log file through the log handler.

        :param archive_path: Path of the archive.
        :type archive_path: str

        :param filename: Name of the file in the archive.
        :type filename: str

        :returns: The entries; empty if reading fails, which is logged.
        :rtype: pandas.DataFrame
        """

        try:
            return self.logger.log_handler.read_archived_log(archive_path, filename)
        except Exception as e:
            self.logger.error(f"Failed to read archive file {filename}: {e}")

            with PANDAS_LOCK:
                return pd.DataFrame(columns=LOG_COLUMNS)

    @_check_types.do
    def _get_dates_in_log(self, log_path: str) -> list[str]:
        """
        The dates that have entries in a log file.

        :param log_path: Path of the log file.
        :type log_path: str

        :returns: Dates as ``YYYY-MM-DD``, newest first.
        :rtype: list[str]
        """

        df = self._read_log_file(log_path)
        if df.empty:
            return []

        with PANDAS_LOCK:
            dates = df['timestamp'].dt.date.unique()

        return sorted([str(d) for d in dates], reverse=True)

    @_check_types.do
    def _get_dates_in_archive(self, archive_path: str, filename: str) -> list[str]:
        """
        The dates that have entries in an archived log file.

        :param archive_path: Path of the archive.
        :type archive_path: str

        :param filename: Name of the file in the archive.
        :type filename: str

        :returns: Dates as ``YYYY-MM-DD``, newest first.
        :rtype: list[str]
        """

        df = self._read_archive_file(archive_path, filename)
        if df.empty:
            return []

        with PANDAS_LOCK:
            dates = df['timestamp'].dt.date.unique()

        return sorted([str(d) for d in dates], reverse=True)

    @_check_types.do
    def _get_hours_in_date(self, log_path: str, date_str: str) -> list[int]:
        """
        The hours of a date that have entries in a log file.

        :param log_path: Path of the log file.
        :type log_path: str

        :param date_str: The date.
        :type date_str: str

        :returns: Hours 0 to 23, ascending.
        :rtype: list[int]
        """

        df = self._read_log_file(log_path)
        if df.empty:
            return []

        with PANDAS_LOCK:
            target_date = pd.to_datetime(date_str).date()
            df_date = df[df['timestamp'].dt.date == target_date]

            if df_date.empty:
                return []

            hours = df_date['timestamp'].dt.hour.unique().tolist()

        return sorted(hours)

    @_check_types.do
    def _get_hours_in_archive_date(self, archive_path: str, filename: str,
                                   date_str: str) -> list[int]:
        """
        The hours of a date that have entries in an archived log file.

        :param archive_path: Path of the archive.
        :type archive_path: str

        :param filename: Name of the file in the archive.
        :type filename: str

        :param date_str: The date.
        :type date_str: str

        :returns: Hours 0 to 23, ascending.
        :rtype: list[int]
        """

        df = self._read_archive_file(archive_path, filename)
        if df.empty:
            return []

        with PANDAS_LOCK:
            target_date = pd.to_datetime(date_str).date()
            df_date = df[df['timestamp'].dt.date == target_date]

            if df_date.empty:
                return []

            hours = df_date['timestamp'].dt.hour.unique().tolist()

        return sorted(hours)

    @staticmethod
    @_check_types.do
    def _filter_by_date(df: pd.DataFrame, date_str: str) -> pd.DataFrame:
        """
        Keep only the entries of one date.

        :param df: The entries.
        :type df: pandas.DataFrame

        :param date_str: The date.
        :type date_str: str

        :returns: The matching entries.
        :rtype: pandas.DataFrame
        """

        if df.empty:
            return df

        with PANDAS_LOCK:
            target_date = pd.to_datetime(date_str).date()
            return df[df['timestamp'].dt.date == target_date].copy()

    @staticmethod
    @_check_types.do
    def _filter_by_date_and_hour(df: pd.DataFrame, date_str: str,
                                 hour: int) -> pd.DataFrame:
        """
        Keep only the entries of one hour of one date.

        :param df: The entries.
        :type df: pandas.DataFrame

        :param date_str: The date.
        :type date_str: str

        :param hour: Hour of the day, 0 to 23.
        :type hour: int

        :returns: The matching entries.
        :rtype: pandas.DataFrame
        """

        if df.empty:
            return df

        with PANDAS_LOCK:
            target_date = pd.to_datetime(date_str).date()
            return df[(df['timestamp'].dt.date == target_date) &
                      (df['timestamp'].dt.hour == hour)].copy()

    @_check_types.do
    def load(self) -> None:
        """
        Rebuild the tree with the archives and log files.

        Their contents are loaded only when expanded.
        """

        self.treectrl.clear()
        self.expanded_items.clear()
        self.root = QtWidgets.QTreeWidgetItem(self.treectrl, ['Logs'])
        self.treectrl.addTopLevelItem(self.root)

        # File/archive names already encode the date range they cover, so
        # that's used directly as the tree label instead of file metadata.
        for archive_path in self.get_archives():
            label = os.path.splitext(os.path.basename(archive_path))[0]
            child = QtWidgets.QTreeWidgetItem(self.root, [label])

            child.setData(0, QtCore.Qt.ItemDataRole.UserRole,
                          {'type': 'archive', 'path': archive_path})

            QtWidgets.QTreeWidgetItem(child, ['Loading...'])

        for log_path in self.get_logfiles():
            label = os.path.splitext(os.path.basename(log_path))[0]
            child = QtWidgets.QTreeWidgetItem(self.root, [label])

            child.setData(0, QtCore.Qt.ItemDataRole.UserRole,
                          {'type': 'file', 'path': log_path})

            QtWidgets.QTreeWidgetItem(child, ['Loading...'])

        self.root.setExpanded(True)

    @_check_types.do
    def get_archives(self) -> list[str]:
        """
        Return the archive paths, newest first.

        :returns: The paths.
        :rtype: list[str]
        """

        return list(reversed(self.logger.log_handler.list_archives()))

    @_check_types.do
    def get_logfiles(self) -> list[str]:
        """
        Return the paths of the log files that are not archived, newest first.

        :returns: The paths.
        :rtype: list[str]
        """

        return list(reversed(self.logger.log_handler.list_logfiles()))

