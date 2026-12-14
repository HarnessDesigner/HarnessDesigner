# © 2025-2026 Kevin G. Schlosser

"""
The table base class every page of the parts database editor builds on.

:class:`EditorList` shows one catalog table, fetching rows a window at a time
as the user scrolls, with multi-column sorting, per-column header search and
thumbnails.
"""

from typing import TYPE_CHECKING, Callable

import time
from collections import deque

from PySide6 import QtCore, QtGui, QtWidgets

from . import edit_dialog as _edit_dialog
from ... import config as _config
from ... import image as _image
from ... import check_types as _check_types

if TYPE_CHECKING:
    from .. import mainframe as _mainframe
    from ...database.global_db import image as _global_image


class _HeaderSearchPopup(QtWidgets.QWidget):
    """
    Small popup for typing a search value for one column.

    Shown on right-clicking a column header.

    Uses the ``Qt.Popup`` window flag, which Qt closes automatically on any click
    outside the widget or loss of focus, so "click outside cancels" needs no extra
    event handling.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, initial_text: str,
                 on_ok: Callable[[str], None]):
        """
        Build the popup with its text field and OK button.

        :param parent: Parent widget the popup is anchored near.
        :type parent: QtWidgets.QWidget

        :param initial_text: Current search text for the column, if any.
        :type initial_text: str

        :param on_ok: Called with the entered text when OK is pressed (Enter in the
                      field, or the button).
        :type on_ok: collections.abc.Callable[[str], None]
        """

        super().__init__(parent, QtCore.Qt.WindowType.Popup)
        self._on_ok = on_ok

        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)

        lay.addWidget(QtWidgets.QLabel('Search:', self))

        self._edit = QtWidgets.QLineEdit(self)
        self._edit.setText(initial_text)
        self._edit.setMinimumWidth(160)
        self._edit.returnPressed.connect(self._accept)  # NOQA
        lay.addWidget(self._edit)

        ok_btn = QtWidgets.QPushButton('OK', self)
        ok_btn.clicked.connect(self._accept)  # NOQA
        lay.addWidget(ok_btn)

        self._edit.selectAll()

    @_check_types.do
    def showEvent(self, event: QtGui.QShowEvent) -> None:
        """
        Grab focus into the text field once the popup is actually shown.

        :param event: Show event.
        :type event: QtGui.QShowEvent
        """

        super().showEvent(event)
        self._edit.setFocus()

    @_check_types.do
    def _accept(self) -> None:
        """
        Report the entered text and close the popup.
        """

        self._on_ok(self._edit.text())
        self.close()


class EditorDBConfig(metaclass=_config.ConfigDB):
    """
    Stored settings of the parts database editor.

    * double_click_average: Learned average gap in milliseconds between the two
                            presses of the user's double clicks. 0 means nothing
                            has been learned yet.
    """

    # Learned average gap (ms) between the two presses of the user's
    # double clicks. 0 means nothing has been learned yet.
    double_click_average = 0


class ScrollTracker:
    """
    Sizes the row window to fetch from how fast the user is scrolling.

    ``min_buffer`` and ``max_buffer`` are class attributes shared by every list;
    :meth:`EditorList.resizeEvent` sets them from the number of rows on screen.
    """

    min_buffer = 10
    max_buffer = 500

    @_check_types.do
    def __init__(self):
        """
        Start tracking from row 0.
        """

        self.last_row = 0
        self.last_time = time.monotonic_ns()
        self._start_query = time.monotonic_ns()
        self._query_elapsed = 0

    @_check_types.do
    def start_query(self) -> None:
        """
        Note the time a database query starts.
        """

        self._start_query = time.monotonic_ns()

    @_check_types.do
    def stop_query(self) -> None:
        """
        Add the time since :meth:`start_query` to the query time.

        That time is left out of the next scrolling speed measurement.
        """

        now = time.monotonic_ns()
        self._query_elapsed += (now - self._start_query) * 1e-9

    @_check_types.do
    def get_buffer_size(self, current_row: int) -> int:
        """
        Work out how many rows to fetch around a row.

        The scrolling speed in rows per second is measured since the last call, not
        counting time spent in queries. A faster scroll gives a bigger result, limited
        by ``min_buffer`` and ``max_buffer``.

        :param current_row: Row now being asked for.
        :type current_row: int

        :returns: Number of rows to fetch.
        :rtype: int
        """

        now = time.monotonic_ns()
        elapsed = (now - self.last_time) * 1e-9
        elapsed -= self._query_elapsed

        self._query_elapsed = 0

        if elapsed:
            velocity = abs(current_row - self.last_row) / elapsed
        else:
            velocity = 0

        self.last_row = current_row
        self.last_time = now

        res = int(min(self.max_buffer, max(self.min_buffer, velocity * 1.5) * 5))

        return res


class _EditorModel(QtCore.QAbstractTableModel):
    """
    The Qt model behind an :class:`EditorList`.

    Holds no data of its own; cell text and icons are asked for on demand from the
    list's row cache. Column 0 is the picture, and column ``n + 1`` is entry ``n``
    of the list's ``column_mapping``.
    """

    @_check_types.do
    def __init__(self, editor_list: "EditorList"):
        """
        Create the model for a list.

        :param editor_list: The list this model serves.
        :type editor_list: :class:`EditorList`
        """

        super().__init__()
        self._list = editor_list

    @_check_types.do
    def rowCount(self, parent: QtCore.QModelIndex = QtCore.QModelIndex()) -> int:
        """
        Return the number of rows matching the current filters.

        :param parent: Parent index; a table has no child rows.
        :type parent: QtCore.QModelIndex

        :returns: The row count, or 0 for a valid parent.
        :rtype: int
        """

        if parent.isValid():
            return 0

        return self._list._row_count  # NOQA

    @_check_types.do
    def columnCount(self, parent: QtCore.QModelIndex = QtCore.QModelIndex()) -> int:
        """
        Return the number of columns, the picture column included.

        :param parent: Parent index; a table has no child columns.
        :type parent: QtCore.QModelIndex

        :returns: The column count, or 0 for a valid parent.
        :rtype: int
        """

        if parent.isValid():
            return 0

        # +1 for icon column
        return len(self._list.column_mapping) + 1

    @_check_types.do
    def headerData(
        self,
        section: int,
        orientation: QtCore.Qt.Orientation,
        role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> str | None:

        """
        Return a column header's text.

        The label carries the column's header search text, and a triangle for its sort
        direction (with its priority when several columns are sorted).

        :param section: Column number; 0 is the picture column.
        :type section: int

        :param orientation: Only the horizontal header has text.
        :type orientation: QtCore.Qt.Orientation

        :param role: Only ``DisplayRole`` is answered.
        :type role: int

        :returns: The header text, or ``None``.
        :rtype: str | None
        """

        if (
            orientation != QtCore.Qt.Orientation.Horizontal or
            role != QtCore.Qt.ItemDataRole.DisplayRole
        ):
            return

        if section == 0:
            return ''

        col_key = section - 1
        if col_key not in self._list.column_mapping:
            return

        label = self._list.column_mapping[col_key][0]

        # Find this column in the sort stack and annotate the label.
        col_name = self._list.column_mapping[col_key][1]['alias']

        search_text = self._list._header_search.get(col_name)  # NOQA
        if search_text:
            label = f'{label} ["{search_text}"]'

        enumerated_data = enumerate(self._list.sort_columns, start=1)
        for priority, (sort_col, direction) in enumerated_data:
            if sort_col == col_name:
                # ASC = A at top, Z at bottom → triangle points down ▼
                # DESC = Z at top, A at bottom → triangle points up ▲
                triangle = '▼' if direction == 'ASC' else '▲'

                if len(self._list.sort_columns) > 1:
                    return f'{label} {triangle}({priority})'

                return f'{label} {triangle}'

        return label

    @_check_types.do
    def data(
        self,
        index: QtCore.QModelIndex,
        role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> QtGui.QIcon | str | QtCore.Qt.AlignmentFlag | None:

        """
        Return the picture, text or alignment of a cell.

        An exception is printed and raised again.

        :param index: The cell.
        :type index: QtCore.QModelIndex

        :param role: What is asked for.
        :type role: int

        :returns: The icon for column 0, the text of other cells, the alignment, or
                  ``None``.
        :rtype: QtGui.QIcon | str | QtCore.Qt.AlignmentFlag | None
        """

        try:
            if not index.isValid():
                return

            row_id = index.row()
            col_id = index.column()

            if role == QtCore.Qt.ItemDataRole.DecorationRole and col_id == 0:
                return self._list._get_icon(row_id)  # NOQA

            if role == QtCore.Qt.ItemDataRole.DisplayRole:
                if col_id == 0:
                    return

                return self._list._get_cell_text(row_id, col_id)  # NOQA

            if role == QtCore.Qt.ItemDataRole.TextAlignmentRole:
                col_key = col_id - 1
                if col_key in self._list.column_mapping:
                    col_name = self._list.column_mapping[col_key][1]['alias']
                    if col_name == 'model3d_id':
                        return QtCore.Qt.AlignmentFlag.AlignCenter

                return QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter

        except:  # NOQA
            import traceback
            traceback.print_exc()
            raise

    @_check_types.do
    def invalidate_row(self, row_id: int) -> None:
        """
        Tell the view that a row's cells have changed.

        :param row_id: Row index in the view.
        :type row_id: int
        """

        self.dataChanged.emit(self.index(row_id, 0),
                              self.index(row_id, self.columnCount() - 1))

    @_check_types.do
    def invalidate_icon(self, row_id: int) -> None:
        """
        Tell the view that a row's picture has changed.

        :param row_id: Row index in the view.
        :type row_id: int
        """

        idx = self.index(row_id, 0)
        self.dataChanged.emit(
            idx, idx, [QtCore.Qt.ItemDataRole.DecorationRole])

    @_check_types.do
    def reset_all(self) -> None:
        """
        Reset the model so the view asks for everything again.
        """

        self.beginResetModel()
        self.endResetModel()


class EditorList(QtWidgets.QTableView):
    """
    A table of one catalog table of the parts database.

    Subclasses describe their table with class attributes:

    * __table_name__: Name of the database table.
    * column_mapping: Column number to ``(label, info)`` or
                      ``(label, info, unique)``. ``info`` has ``alias`` and
                      ``field_name``, and for a foreign key also ``ref_table`` and
                      ``ref_field``.
    * _has_image: Whether rows have an ``image_id`` picture.
    * _has_model_3d: Whether the last column is the 3D model.
    * _hidden_fields: Names of columns of the table returned with each row but not
                      shown.
    * _hidden_subselects: Alias to a scalar sub-select, written with ``paged.id``
                          for the row's id. It is evaluated only for the rows of
                          the requested page, after the paging, not for every row
                          of the table.

    The hidden values are for what a page needs but does not show as a column (for
    the picture of a wire: the ids behind the name columns and the cable's
    conductors). They come from the same paged query, so a page never has to make a
    row object per line to get them. They cannot be used with ``_has_model_3d``,
    which reads the model flag from the end of the row.

    Signals:

    * itemSelected: The view row index, whenever a row becomes selected, including
                    when the selection moves from one row to another.
    * itemUnselected: Only when the state changes from a row being selected to
                      nothing being selected.
    """

    # Emitted with the visible row index whenever a row becomes selected,
    # including when the selection moves from one row to another.
    itemSelected = QtCore.Signal(int)

    # Emitted only when the state changes from a row being selected to
    # nothing being selected.
    itemUnselected = QtCore.Signal()

    # Rolling sample of measured double-click gaps (ms), shared by every
    # list so all pages contribute to the same learned average.
    _dc_samples: deque = deque(maxlen=5)

    # The deselect wait is the learned average plus headroom for the
    # user's slower-than-average double clicks, never below the floor
    # and never above the OS interval.
    _DESELECT_MARGIN = 1.5
    _DESELECT_MIN_MS = 150

    _no_image: QtGui.QIcon | None = None
    _download_0: QtGui.QIcon | None = None
    _download_1: QtGui.QIcon | None = None
    _download_2: QtGui.QIcon | None = None
    _download_3: QtGui.QIcon | None = None
    _download_4: QtGui.QIcon | None = None
    _download_5: QtGui.QIcon | None = None
    _has_image = True
    _has_model_3d = True
    __table_name__ = ''

    # Values a page needs for its rows that are not shown as a column (for the picture of a wire: the ids behind the name
    # columns and the cable's conductors). They are returned by the same paged query, after the columns and ``image_id``,
    # so a page never has to make a row object per line to get them. Not for a page with ``_has_model_3d`` (it reads the
    # model flag from the end of the row).
    #
    # ``_hidden_fields``: names of columns of the table itself, selected as they are.
    # ``_hidden_subselects``: alias -> a scalar sub-select, written with ``paged.id`` for the row's id. It is evaluated
    # only for the rows of the requested page, after the paging, not for every row of the table.
    _hidden_fields: tuple[str, ...] = ()
    _hidden_subselects: dict[str, str] = {}
    __query__ = ''
    column_mapping = {}

    # kept for compat; not used in Qt path
    resize_registered = False

    # ------------------------------------------------------------------
    # Public interface expected by the rest of the codebase
    # ------------------------------------------------------------------

    @_check_types.do
    def GetLabel(self) -> str:
        """
        Return the page's label, as used in the edit dialog's title.

        :returns: The label.
        :rtype: str
        """

        return self._label

    @_check_types.do
    def GetSelection(self) -> bytes | None:
        """
        Return the database id of the selected row.

        :returns: The id, or ``None`` when no row is selected or the selected row index
                  can no longer be read.
        :rtype: bytes | None
        """

        indexes = self.selectedIndexes()
        if not indexes:
            return None

        row = self.get_row(indexes[0].row())
        if row is None:
            # The selection model can still point at a row index that no
            # longer exists in the buffered window (e.g. a live table
            # refresh/filter reset raced with a selectionChanged signal
            # already queued on the event loop) -- same "nothing valid
            # selected" case the empty-indexes branch above already
            # returns None for.
            return None

        return row[1]

    @_check_types.do
    def set_filter(self, where_clause: str = '',
                   where_params: list | None = None) -> None:

        """
        Replace the active WHERE clause and refresh the list.

        The cached rows, icons and the selection are dropped and the rows counted
        again. Header searches stay in effect.

        :param where_clause: SQL condition without the ``WHERE`` keyword, on the table
                             alias ``t``; empty for no filter.
        :type where_clause: str

        :param where_params: Values for the ``?`` placeholders of the condition.
        :type where_params: list | None
        """

        self._where_clause = where_clause or ''
        self._where_params = list(where_params or [])
        self.rows.clear()
        self.bitmap_indexes.clear()
        self._clear_selection_state()
        self._row_count = self.record_count
        self._model.reset_all()

    @_check_types.do
    def _header_search_predicate(self, col: str, text: str) -> tuple[str, str]:
        """
        Build a self-contained ``LIKE`` predicate for one header-search column.

        Must not reference a JOINed table's alias directly (e.g. ``mfg_name.name``) the
        way the paginated results query's own SELECT can: :attr:`record_count`'s
        ``COUNT(*)`` query has no JOINs in scope, only ``t``, so an FK column is
        matched via a self-contained subquery instead (same technique already used by
        the search dialog's FK filter panels).

        :param col: Column alias, as used in ``column_mapping``.
        :type col: str

        :param text: Raw search text (unescaped, becomes a bound param).
        :type text: str

        :returns: The SQL fragment and its single bound parameter.
        :rtype: tuple[str, str]
        """

        for entry in self.column_mapping.values():
            info = entry[1]
            if info['alias'] != col:
                continue

            if 'ref_table' in info:
                sql = (f't.{info["field_name"]} IN ('
                       f'SELECT id FROM {info["ref_table"]} '
                       f'WHERE {info["ref_field"]} LIKE ?)')
            else:
                sql = f't.{info["field_name"]} LIKE ?'

            return sql, f'%{text}%'

        return f't.{col} LIKE ?', f'%{text}%'

    @_check_types.do
    def _combined_where(self) -> tuple[str, list]:
        """
        Combine the outside filter with the header searches, AND'd together.

        The outside filter is what :meth:`set_filter` set (e.g. the search dialog's
        keyword box and filter panels).

        :returns: The combined WHERE body (no ``WHERE`` keyword) and its bound
                  parameters, in the same order.
        :rtype: tuple[str, list]
        """

        clauses = []
        params: list = []

        if self._where_clause:
            clauses.append(f'({self._where_clause})')
            params.extend(self._where_params)

        for col, text in self._header_search.items():
            sql, param = self._header_search_predicate(col, text)
            clauses.append(sql)
            params.append(param)

        return " AND ".join(clauses), params

    @_check_types.do
    def _on_header_context_menu(self, pos: QtCore.QPoint) -> None:
        """
        Show the search popup for the header section that was right-clicked.

        The picture column has no search.

        :param pos: Click position, in the header's own coordinates.
        :type pos: QtCore.QPoint
        """

        header = self.horizontalHeader()
        logical = header.logicalIndexAt(pos)

        if logical <= 0 or logical not in self.column_lookup:
            return

        col_name = self.column_lookup[logical]
        current = self._header_search.get(col_name, '')

        popup = _HeaderSearchPopup(
            self, current,
            lambda text, col=col_name: self._apply_header_search(col, text))

        section_pos = header.sectionViewportPosition(logical)
        anchor = header.mapToGlobal(QtCore.QPoint(section_pos, header.height()))
        popup.move(anchor)
        popup.show()

    @_check_types.do
    def _apply_header_search(self, col: str, text: str) -> None:
        """
        Set or clear one column's header search and refresh the list.

        :param col: Column alias whose search value changed.
        :type col: str

        :param text: New search text; blank clears the search.
        :type text: str
        """

        text = text.strip()

        if text:
            self._header_search[col] = text
        else:
            self._header_search.pop(col, None)

        self.rows.clear()
        self.bitmap_indexes.clear()
        self._clear_selection_state()
        self._row_count = self.record_count
        self._model.reset_all()
        self._rebuild_sort_indicators()

    # ------------------------------------------------------------------
    # DB helpers
    # ------------------------------------------------------------------

    @_check_types.do
    def _build_query(self) -> str:
        """
        Build the paginated SELECT template from ``column_mapping``.

        Called once at construction. The static parts (column list, JOIN clauses, table
        name) are baked in; the dynamic parts are left as ``str.format`` placeholders:
        ``{sort_clause}``, ``{start_row}``, ``{end_row}`` and ``{where_clause}``.

        :returns: The query template.
        :rtype: str

        :raises RuntimeError: The page has hidden columns and ``_has_model_3d``.
        """

        select_cols = []
        joins = []

        for entry in self.column_mapping.values():
            info = entry[1]
            alias = info['alias']
            field_name = info['field_name']

            if 'ref_table' in info:
                select_cols.append(f'{alias}.{info["ref_field"]} AS {alias}')

                joins.append(f'LEFT JOIN {info["ref_table"]} AS {alias}'
                             f' ON {alias}.id = t.{field_name}')

            else:
                select_cols.append(f't.{field_name} AS {alias}')

        if self._has_image:
            select_cols.append('t.image_id AS image_id')

        if (self._hidden_fields or self._hidden_subselects) and self._has_model_3d:
            raise RuntimeError('hidden columns cannot be combined with _has_model_3d')

        for field_name in self._hidden_fields:
            select_cols.append(f't.{field_name} AS {field_name}')

        outer_cols = 'paged.*'

        for alias, subselect in self._hidden_subselects.items():
            outer_cols += f', ({subselect}) AS {alias}'

        query = (f'SELECT {outer_cols} FROM (SELECT ROW_NUMBER() OVER '
                 f'(ORDER BY {{sort_clause}}) AS RowNum, * '
                 f'FROM (SELECT {", ".join(select_cols)} '
                 f'FROM {self.__table_name__} AS t '
                 f'{" ".join(joins)} {{where_clause}}) AS base) AS paged '
                 f'WHERE RowNum BETWEEN {{start_row}} AND {{end_row}};')

        return query

    @_check_types.do
    def hidden_index(self, name: str) -> int:
        """
        Return the position in a row of a hidden field or sub-select.

        A row of :meth:`get_row` is ``(RowNum, the columns of column_mapping, image_id
        if the page has images, the hidden fields, the hidden sub-selects)``.

        :param name: A name from ``_hidden_fields`` or a key of ``_hidden_subselects``.
        :type name: str

        :returns: The index into the row tuple.
        :rtype: int

        :raises ValueError: ``name`` is not a hidden value of this page.
        """

        names = list(self._hidden_fields) + list(self._hidden_subselects)
        # RowNum, then one value per column of the mapping, then image_id
        return 1 + len(self.column_mapping) + (1 if self._has_image else 0) + names.index(name)

    @property
    @_check_types.do
    def record_count(self) -> int:
        """
        The number of rows matching the current filters.

        Each read runs a ``COUNT(*)`` query.

        :returns: The row count.
        :rtype: int
        """

        where_body, params = self._combined_where()

        sql = f'SELECT COUNT(*) FROM {self.table_name} AS t'
        if where_body:
            sql += f' WHERE {where_body}'
            self.table.execute(sql + ';', params)
        else:
            self.table.execute(sql + ';')

        return self.table.fetchall()[0][0]

    # ------------------------------------------------------------------
    # Multi-column sort helpers
    # ------------------------------------------------------------------

    @property
    @_check_types.do
    def sort_clause(self) -> str:
        """
        The ORDER BY expression for the current sort stack.

        ``sort_columns`` is a list of ``(column_name, 'ASC'|'DESC')`` pairs in priority
        order. When it is empty this is ``id ASC``, so the window function always has a
        deterministic ordering.

        :returns: The expression, without ``ORDER BY``.
        :rtype: str
        """

        if not self.sort_columns:
            return 'id ASC'

        return ', '.join(
            f'{col} {direction}' for col, direction in self.sort_columns)

    @_check_types.do
    def _column_is_unique(self, column_name: str) -> bool:
        """
        Whether a column is marked unique in ``column_mapping``.

        The mapping entry must be a 3-tuple ``(label, info, unique)``; a 2-tuple entry
        is treated as not unique.

        :param column_name: Column alias.
        :type column_name: str

        :returns: ``True`` if the column is marked unique.
        :rtype: bool
        """

        for entry in self.column_mapping.values():
            if entry[1]['alias'] != column_name:
                continue

            if len(entry) == 3:
                return entry[2]

        return False

    @_check_types.do
    def _sorted_column_index(self, column_name: str) -> int:
        """
        Return a column's position in the sort stack.

        :param column_name: Column alias.
        :type column_name: str

        :returns: The 0-based position in ``sort_columns``, or -1 when not present.
        :rtype: int
        """

        for i, (col, _dir) in enumerate(self.sort_columns):
            if col == column_name:
                return i

        return -1

    @_check_types.do
    def _active_unique_column(self) -> str | None:
        """
        Return the unique column that ends the sort stack, if one does.

        A unique column as the last entry blocks further additions.

        :returns: Its alias, or ``None``.
        :rtype: str | None
        """

        if not self.sort_columns:
            return None

        last_col, _ = self.sort_columns[-1]
        if self._column_is_unique(last_col):
            return last_col

        return None

    @_check_types.do
    def _rebuild_sort_indicators(self) -> None:
        """
        Repaint the header so every label shows the current sort state.

        ``_EditorModel.headerData`` puts the arrow and priority number directly in the
        label text. Qt's own sort indicator is not used, because it can only mark one
        section at a time.
        """

        self._model.headerDataChanged.emit(
            QtCore.Qt.Orientation.Horizontal, 0,
            self._model.columnCount() - 1)

    # ------------------------------------------------------------------
    # DB helpers
    # ------------------------------------------------------------------

    @_check_types.do
    def get_obj_id(self, row: int) -> bytes | None:
        """
        Query the database id of the record at one SQL row number.

        The current filters and sort order apply.

        :param row: ``RowNum`` of the record, which the query counts from 1.
        :type row: int

        :returns: The id, or ``None`` when there is no such row.
        :rtype: bytes | None
        """

        where_body, params = self._combined_where()
        where_sql = f'WHERE {where_body}' if where_body else ''

        sql = self._effective_query.format(sort_clause=self.sort_clause,
                                           row=row, start_row=row, end_row=row,
                                           where_clause=where_sql)

        if params:
            self.table.execute(sql, params)
        else:
            self.table.execute(sql)

        rows = self.table.fetchall()

        if rows:
            # rows[0][0] is RowNum; actual id is at index 1
            return rows[0][1]

    @_check_types.do
    def get_row(self, row: int) -> tuple | None:
        """
        Return a row from the cache, fetching a window of rows if it is missing.

        The size of the window comes from the scroll speed, and it is centred on *row*.

        :param row: Row index in the view.
        :type row: int

        :returns: The row tuple (see :meth:`hidden_index` for its layout), or ``None``.
        :rtype: tuple | None
        """

        if row not in self.rows:
            self.buffer_size = self.scroll_tracker.get_buffer_size(row)
            start_row = max(0, row - self.buffer_size // 2)
            end_row = start_row + self.buffer_size
            self.get_rows(start_row, end_row)
            self.current_row = row
            self.needs_pruning = True

        return self.rows.get(row, None)

    @_check_types.do
    def get_rows(self, start: int, stop: int) -> None:
        """
        Fetch a range of rows from the database into the cache.

        The rows whose ``RowNum`` lies between *start* and *stop* are cached under
        indexes counting up from *start*.

        :param start: First row of the range.
        :type start: int

        :param stop: Last row of the range, inclusive.
        :type stop: int
        """

        self.scroll_tracker.start_query()

        where_body, params = self._combined_where()
        where_sql = f'WHERE {where_body}' if where_body else ''

        sql = self._effective_query.format(sort_clause=self.sort_clause,
                                           start_row=start, end_row=stop,
                                           where_clause=where_sql)

        if params:
            self.table.execute(sql, params)
        else:
            self.table.execute(sql)

        rows = self.table.fetchall()

        if rows:
            self.rows.update({i + start: rows[i] for i in range(len(rows))})

        self.scroll_tracker.stop_query()

    @_check_types.do
    def prune_cache(self, current_row: int, buffer_size: int) -> None:
        """
        Drop cached rows that are far from the current row.

        Rows more than twice *buffer_size* away are dropped.

        :param current_row: Row to keep the cache around.
        :type current_row: int

        :param buffer_size: Size of the last fetched window.
        :type buffer_size: int
        """

        keep_range = buffer_size * 2
        min_row = current_row - keep_range
        max_row = current_row + keep_range

        self.rows = {k: v for k, v in self.rows.items()
                     if min_row <= k <= max_row}

    # ------------------------------------------------------------------
    # Model data helpers (called from _EditorModel)
    # ------------------------------------------------------------------

    @_check_types.do
    def _get_cell_text(self, row_id: int, col_id: int) -> str:
        """
        Return the text of a cell.

        Byte values are shown as hex. The 3D model column shows a check mark when the
        row has a model.

        :param row_id: Row index in the view.
        :type row_id: int

        :param col_id: Column index in the view; column 0 is the picture.
        :type col_id: int

        :returns: The text, empty when the row cannot be read.
        :rtype: str
        """

        if row_id < 0:
            return ''

        row = self.get_row(row_id)

        if row is None:
            return ''

        if self._has_model_3d:
            col_name = self.column_lookup.get(col_id, '')
            if col_name == 'model3d_id':
                return '\u2714' if row[-2] is not None else ''

        # row[0] is RowNum (the window-function prefix);
        # actual data starts at row[1]. col_id is already offset by 1 for
        # the icon column, so net index is col_id.
        value = row[col_id]

        if isinstance(value, bytes):
            return value.hex()

        return str(value)

    @_check_types.do
    def _update_progress(self, image: "_global_image.Image", step: int) -> None:
        """
        Show the download progress of an image as the row's picture.

        Called by the image loader. Images that are not being downloaded are ignored.

        :param image: The image being loaded.
        :type image: :class:`~harness_designer.database.global_db.image.Image`

        :param step: Progress step from 0 to 5, or -1 when the download failed.
        :type step: int
        """

        db_id = image.db_id
        if db_id not in self.downloading_images:
            return

        row_id = self.downloading_images[db_id][1]

        if step == -1:
            self.downloading_images[db_id][0] = EditorList._no_image
        else:
            self.downloading_images[db_id][0] = (
                self._download_0, self._download_1, self._download_2,
                self._download_3, self._download_4, self._download_5)[step]

        QtCore.QTimer.singleShot(
            0, lambda row=row_id: self._model.invalidate_icon(row))

    @_check_types.do
    def _load_icon(self, image: "_global_image.Image",
                   pixmap: QtGui.QPixmap) -> None:
        """
        Store a finished image as an icon and repaint the row waiting for it.

        Called by the image loader.

        :param image: The image that was loaded.
        :type image: :class:`~harness_designer.database.global_db.image.Image`

        :param pixmap: The picture, which is scaled to fit 64 x 64.
        :type pixmap: QtGui.QPixmap
        """

        db_id = image.db_id
        pixmap = pixmap.scaled(64, 64, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                               QtCore.Qt.TransformationMode.SmoothTransformation)

        self.bitmap_indexes[db_id] = QtGui.QIcon(pixmap)
        row_id = self.downloading_images[db_id][1]
        del self.downloading_images[db_id]

        QtCore.QTimer.singleShot(
            0, lambda row=row_id: self._model.invalidate_icon(row))

        # from ... import app
        # app.CallAfter(self._model.invalidate_row, row_id)

    @_check_types.do
    def _get_icon(self, row_id: int) -> QtGui.QIcon | None:
        """
        Return the picture of a row, starting to load it if needed.

        While the image loads, a download progress icon is returned. Pages without
        images and rows without an ``image_id`` get the "no image" icon.

        :param row_id: Row index in the view.
        :type row_id: int

        :returns: The icon, or ``None`` when the row cannot be read.
        :rtype: QtGui.QIcon | None
        """

        if row_id < 0:
            return None

        row = self.get_row(row_id)
        if row is None:
            return None

        # row[0] is RowNum; actual id is at index 1
        db_id = row[1]

        if db_id in self.downloading_images:
            return self.downloading_images[db_id][0]

        if db_id in self.bitmap_indexes:
            return self.bitmap_indexes[db_id]

        if not self._has_image:
            self.bitmap_indexes[db_id] = EditorList._no_image

            return EditorList._no_image

        image_id = row[-1]
        if image_id is None:
            self.bitmap_indexes[db_id] = EditorList._no_image

            return EditorList._no_image

        if image_id not in self.downloading_images:
            try:
                image = self.table.db.images_table[image_id]
            except AttributeError:
                # database has been closed
                return EditorList._no_image

            self.downloading_images[image_id] = [self._download_0, row_id]
            image.load(row[4], row[2], self._load_icon, self._update_progress)

        return self.downloading_images.get(
            image_id, [self.bitmap_indexes.get(image_id, EditorList._no_image)])[0]

    # ------------------------------------------------------------------
    # Qt event overrides
    # ------------------------------------------------------------------

    @_check_types.do
    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        """
        Resize the table and update the scroll buffer limits to match.

        The limits are set once the event loop has applied the new size.

        :param event: The resize event.
        :type event: QtGui.QResizeEvent
        """

        super().resizeEvent(event)

        @_check_types.do
        def _do() -> None:
            """
            Set the :class:`ScrollTracker` limits from the rows now on screen.
            """

            count = self.rowsPerPage()
            if count > 0:
                ScrollTracker.min_buffer = (count + 1) * 2
                ScrollTracker.max_buffer = (count + 1) * 2 * 60

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def rowsPerPage(self) -> int:
        """
        Return how many rows fit in the visible area.

        :returns: The row count, at least 1.
        :rtype: int
        """

        if self._row_height > 0:
            row_h = self._row_height
        else:
            row_h = 68

        return max(1, self.viewport().height() // row_h)

    @_check_types.do
    def contextMenuEvent(self, event: QtGui.QContextMenuEvent) -> None:
        """
        Show no context menu.

        A stub that subclasses may override.

        :param event: The context menu event.
        :type event: QtGui.QContextMenuEvent
        """

        # stub; subclasses may override
        pass

    @_check_types.do
    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Handle mouse presses, adding deselect behaviour.

        A left click on the row that is already selected, or on the empty area below the
        rows, clears the selection.

        A double click is delivered by Qt as a normal press first, so a click on the
        selected row only schedules the deselect; it is carried out after the
        double-click interval elapses with no second click.
        :meth:`mouseDoubleClickEvent` cancels it so a double click keeps the row
        selected and activates it.

        :param event: Mouse event.
        :type event: QtGui.QMouseEvent
        """

        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._deselect_timer.stop()
            self._pending_deselect_row = None
            self._last_press_ns = time.monotonic_ns()

            index = self.indexAt(event.position().toPoint())

            if not index.isValid():
                self.clearSelection()
                event.accept()
                return

            if self.selected is not None and index.row() == self.selected:
                self._pending_deselect_row = index.row()
                self._deselect_timer.start(self._deselect_wait_ms())
                event.accept()
                return

        super().mousePressEvent(event)

    @_check_types.do
    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent) -> None:
        """
        Handle double clicks, cancelling any pending deselect.

        Double-clicking an already-selected row keeps it selected and lets the default
        activation behaviour run. The gap between the two presses is also sampled to
        refine the learned double-click speed.

        :param event: Mouse event.
        :type event: QtGui.QMouseEvent
        """

        if (
            event.button() == QtCore.Qt.MouseButton.LeftButton and
            self._last_press_ns is not None
        ):
            gap_ms = (time.monotonic_ns() - self._last_press_ns) * 1e-6
            if 0 < gap_ms <= QtWidgets.QApplication.doubleClickInterval():
                self._record_double_click_gap(gap_ms)

        self._deselect_timer.stop()
        self._pending_deselect_row = None

        super().mouseDoubleClickEvent(event)

    @classmethod
    @_check_types.do
    def _record_double_click_gap(cls, gap_ms: float) -> None:
        """
        Fold a measured double-click gap into the learned average.

        The newest gap joins a rolling window of 5 samples. The highest and lowest
        samples are discarded (when there are at least 3), the previously stored average
        (when one exists) is added back in, and the mean of what remains becomes the
        new persisted average.

        :param gap_ms: Milliseconds between the two presses.
        :type gap_ms: float
        """

        cls._dc_samples.append(gap_ms)

        samples = sorted(cls._dc_samples)
        if len(samples) >= 3:
            samples = samples[1:-1]

        stored = EditorDBConfig.double_click_average
        if stored:
            samples.append(stored)

        EditorDBConfig.double_click_average = int(
            round(sum(samples) / len(samples)))

    @_check_types.do
    def _deselect_wait_ms(self) -> int:
        """
        How long a click on the selected row waits before deselecting.

        The wait is for a possible second click. It is the learned double-click average
        plus margin, clamped between :attr:`_DESELECT_MIN_MS` and the OS double-click
        interval. The OS interval is used until an average has been learned.

        :returns: Wait time in milliseconds.
        :rtype: int
        """

        os_interval = QtWidgets.QApplication.doubleClickInterval()
        avg = EditorDBConfig.double_click_average

        if not avg:
            return os_interval

        return int(min(os_interval,
                       max(self._DESELECT_MIN_MS, avg * self._DESELECT_MARGIN)))

    @_check_types.do
    def _on_deselect_timeout(self) -> None:
        """
        Carry out a deselect scheduled by :meth:`mousePressEvent`.

        Runs once the wait has passed with no second click, and does nothing if the
        selection has moved since.
        """

        row = self._pending_deselect_row
        self._pending_deselect_row = None

        if row is not None and self.selected == row:
            self.clearSelection()

    @_check_types.do
    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        """
        Handle key presses, clearing the selection on Escape.

        :param event: Key event.
        :type event: QtGui.QKeyEvent
        """

        if (
            event.key() == QtCore.Qt.Key.Key_Escape and
            self.selectionModel().hasSelection()
        ):
            self.clearSelection()
            event.accept()

            return

        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    # Slot handlers
    # ------------------------------------------------------------------

    @_check_types.do
    def _on_selection_changed(self, selected: QtCore.QItemSelection,
                              deselected: QtCore.QItemSelection) -> None:
        """
        Keep :attr:`selected` in step with the selection model.

        Emits :attr:`itemSelected` or :attr:`itemUnselected`.

        :param selected: Newly selected items.
        :type selected: QtCore.QItemSelection

        :param deselected: Newly deselected items.
        :type deselected: QtCore.QItemSelection
        """

        indexes = self.selectionModel().selectedIndexes()
        previous = self.selected

        if indexes:
            self.selected = indexes[0].row()
            self.itemSelected.emit(self.selected)
        else:
            self.selected = None
            if previous is not None:
                self.itemUnselected.emit()

    @_check_types.do
    def _clear_selection_state(self) -> None:
        """
        Clear :attr:`selected`, announcing it if a row was selected.

        Used by programmatic resets that bypass the selection model (filter changes,
        sort changes).
        """

        if self.selected is not None:
            self.selected = None
            self.itemUnselected.emit()

    @_check_types.do
    def _on_activated(self, index: QtCore.QModelIndex) -> None:
        """
        Open the edit dialog for an activated row.

        The row is read again from the database once the dialog closes.

        :param index: The activated cell.
        :type index: QtCore.QModelIndex
        """

        row_id = index.row()
        self.selected = row_id
        db_id = self.get_obj_id(row_id)
        obj = self.table[db_id]

        dlg = _edit_dialog.EditDialog(
            self.mainframe, 'Edit ' + self._label, obj)

        dlg.exec()

        if row_id in self.rows:
            del self.rows[row_id]

        self._model.invalidate_row(row_id)

    @_check_types.do
    def _on_header_clicked(self, logical_index: int) -> None:
        """
        Cycle a column through ascending, descending and unsorted.

        A newly sorted column is added at the end of the sort stack, unless the last
        column in it is unique, in which case the click is ignored.

        :param logical_index: Column number of the clicked header.
        :type logical_index: int
        """

        if logical_index not in self.column_lookup:
            return

        col_name = self.column_lookup[logical_index]
        pos = self._sorted_column_index(col_name)

        if pos == -1:
            # Column not currently sorted — try to append it.
            # Block if the last sorted column is unique (it already
            # produces a deterministic order on its own).
            blocking = self._active_unique_column()
            if blocking is not None:
                # Silently ignore; callers may connect a status-bar
                # message here if desired.
                return

            # First click → ASC
            self.sort_columns.append((col_name, 'ASC'))

        else:
            current_dir = self.sort_columns[pos][1]
            if current_dir == 'ASC':
                # Second click → DESC
                self.sort_columns[pos] = (col_name, 'DESC')
            else:
                # Third click → remove from sort stack entirely.
                # Re-number remaining entries (list order is preserved).
                self.sort_columns.pop(pos)

        self._rebuild_sort_indicators()
        self.rows.clear()
        self._clear_selection_state()
        self._model.reset_all()

    @_check_types.do
    def _on_idle(self) -> None:
        """
        Prune the row cache if rows were fetched since the last timer tick.
        """

        if self.needs_pruning:
            self.prune_cache(self.current_row, self.buffer_size)
            self.needs_pruning = False

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None,
                 mainframe: "_mainframe.MainFrame",
                 label: str, table):

        """
        Build the table view and load the row count.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget | None

        :param mainframe: Main application window.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

        :param label: Singular name of the part type, used in the edit dialog's title.
        :type label: str

        :param table: The catalog table to show.
        :type table: :class:`~harness_designer.database.global_db.bases.TableBase`
        """

        self._where_clause = ''
        self._where_params: list = []
        self._header_search: dict[str, str] = {}
        self._effective_query = self._build_query()

        self._label = label
        self.table_name = table.__table_name__
        self.table = table
        self.visible_row = 0
        self.scroll_tracker = ScrollTracker()
        self.bitmap_indexes = {}
        self.rows = {}
        self.selected = None
        self.mainframe = mainframe
        self.downloading_images = {}

        # [(col_name, 'ASC'|'DESC'), ...]
        self.sort_columns: list[tuple[str, str]] = []

        self.needs_pruning = False
        self.current_row = 0
        self._row_height = 68

        super().__init__(parent)

        self._row_count = self.record_count
        self._model = _EditorModel(self)
        self.setModel(self._model)

        self.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)

        self.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)

        self.setShowGrid(True)
        self.setAlternatingRowColors(True)

        self.setEditTriggers(
            QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)

        # manual sort via header click
        self.setSortingEnabled(False)

        self.setIconSize(QtCore.QSize(64, 64))
        self.verticalHeader().setDefaultSectionSize(68)
        self.verticalHeader().hide()

        header = self.horizontalHeader()
        header.setSectionsClickable(True)

        # arrows embedded in label text instead
        header.setSortIndicatorShown(False)

        # Right-click a header section for a per-column search popup.
        header.setContextMenuPolicy(
            QtCore.Qt.ContextMenuPolicy.CustomContextMenu)

        header.customContextMenuRequested.connect(
            self._on_header_context_menu)  # NOQA

        self.column_lookup = {}

        # icon column
        self.setColumnWidth(0, 72)
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Fixed)

        fm = self.fontMetrics()
        for i in sorted(self.column_mapping.keys()):
            label_text = self.column_mapping[i][0]
            column_name = self.column_mapping[i][1]['alias']

            # offset for icon column
            logical = i + 1
            self.column_lookup[logical] = column_name

            if column_name == 'model3d_id':
                header.setSectionResizeMode(
                    logical, QtWidgets.QHeaderView.ResizeMode.Fixed)
            else:
                header.setSectionResizeMode(
                    logical, QtWidgets.QHeaderView.ResizeMode.Interactive)

            offset = 100 if label_text == 'Description' else 25
            self.setColumnWidth(
                logical, fm.horizontalAdvance(label_text) + offset)

        self.max_column_count = len(self.column_mapping)
        self.buffer_size = self.rowsPerPage()

        self.selectionModel().selectionChanged.connect(
            self._on_selection_changed)

        self.activated.connect(self._on_activated)
        header.sectionClicked.connect(self._on_header_clicked)

        self._idle_timer = QtCore.QTimer(self)
        self._idle_timer.setInterval(200)
        self._idle_timer.timeout.connect(self._on_idle)
        self._idle_timer.start()

        # Deferred click-to-deselect; see mousePressEvent.
        self._pending_deselect_row = None
        self._last_press_ns = None
        self._deselect_timer = QtCore.QTimer(self)
        self._deselect_timer.setSingleShot(True)
        self._deselect_timer.timeout.connect(self._on_deselect_timeout)

        if EditorList._no_image is None:
            img = _image.images.no_image.resize(64, 64)
            EditorList._no_image = QtGui.QIcon(img.pixmap)

            img = _image.images.download_0.resize(64, 64)
            EditorList._download_0 = QtGui.QIcon(img.pixmap)

            img = _image.images.download_1.resize(64, 64)
            EditorList._download_1 = QtGui.QIcon(img.pixmap)

            img = _image.images.download_2.resize(64, 64)
            EditorList._download_2 = QtGui.QIcon(img.pixmap)

            img = _image.images.download_3.resize(64, 64)
            EditorList._download_3 = QtGui.QIcon(img.pixmap)

            img = _image.images.download_4.resize(64, 64)
            EditorList._download_4 = QtGui.QIcon(img.pixmap)

            img = _image.images.download_5.resize(64, 64)
            EditorList._download_5 = QtGui.QIcon(img.pixmap)

    # ------------------------------------------------------------------
    # Compatibility shims
    # ------------------------------------------------------------------

    @_check_types.do
    def Refresh(self, *_, **__) -> None:
        """
        Redraw the table.

        Any arguments are accepted and ignored. The cached rows and the row count are
        kept.

        :param _: Ignored positional arguments.

        :param __: Ignored keyword arguments.
        """

        self._model.reset_all()
        self.viewport().update()

    @_check_types.do
    def Destroy(self) -> None:
        """
        Stop the pruning timer and schedule the widget for deletion.
        """

        self._idle_timer.stop()
        self.deleteLater()
