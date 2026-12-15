# © 2025-2026 Kevin G. Schlosser

"""
A panel for searching a database table with checkbox filters.

:class:`SearchPanel` is the public widget: filter columns, a result list and a
picture of the selected part.
"""

from typing import TYPE_CHECKING, Any, Union as _Union

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui
from ... import check_types as _check_types

# from ... import config as _config
# from ...gl import canvas3d
# from ...objects.objects_3d import base_3d as _base_3d
# from ... import objects as _objects
# from ...gl import materials as _materials
# from ...geometry import angle as _angle
# from ...geometry import point as _point
# from ... import utils as _utils

if TYPE_CHECKING:
    from ...database import global_db as _global_db
    from ...database import project_db as _project_db


# ---------------------------------------------------------------------------
# Custom signals (replaces newevent.NewEvent / NewCommandEvent)
# ---------------------------------------------------------------------------
# SearchChangedEvent and EVT_SEARCH_CHANGED_EVENT are replaced by the
# SearchPanel.search_changed signal.  Any code that previously posted these
# events should connect to that signal instead.


class _ItemRow(QtWidgets.QWidget):
    """
    A label and check box row inside :class:`_ItemsPanel`.

    Public attributes:

    * st: The label.
    * ctrl: The check box.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str):
        """
        Create the label and the check box.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param label: Text of the label.
        :type label: str
        """

        super().__init__(parent)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        self.st = QtWidgets.QLabel(label, self)
        self.ctrl = QtWidgets.QCheckBox(self)
        layout.addWidget(self.st, 0)
        layout.addWidget(self.ctrl, 0)

    @_check_types.do
    def GetValue(self) -> bool:
        """
        Whether the row is checked.

        :returns: ``True`` when checked.
        :rtype: bool
        """

        return self.ctrl.isChecked()

    @_check_types.do
    def GetName(self) -> str:
        """
        The text of the row.

        :returns: The label text.
        :rtype: str
        """

        return self.st.text()


class _ItemsPanel(QtWidgets.QScrollArea):
    """
    Scrollable list of label and check box rows.

    Public attributes:

    * items: The :class:`_ItemRow` objects.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, choices: list[str]):
        """
        Create one row per choice.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`

        :param choices: Labels of the rows.
        :type choices: list[str]
        """

        super().__init__(parent)
        self.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidgetResizable(True)

        container = QtWidgets.QWidget()
        self._layout = QtWidgets.QVBoxLayout(container)
        self._layout.setContentsMargins(4, 4, 4, 4)
        self._layout.setSpacing(2)
        self.setWidget(container)

        self.items: list[_ItemRow] = []
        for choice in choices:
            row = _ItemRow(container, choice)
            self._layout.addWidget(row)
            self.items.append(row)

        self._layout.addStretch()

    @_check_types.do
    def Reset(self) -> None:
        """
        Uncheck every row.
        """

        for item in self.items:
            item.ctrl.setChecked(False)

    @_check_types.do
    def GetValues(self) -> list[_ItemRow]:
        """
        The checked rows.

        :returns: The checked rows, in order.
        :rtype: list[_ItemRow]
        """

        return [item for item in self.items if item.GetValue()]


class _SearchPanelField(QtWidgets.QFrame):
    """
    A titled, scrollable check box list for one search dimension.

    Public attributes:

    * changed: Signal emitted when a box changes or the field is reset.
    * values: The distinct values of the column, read from the table.
    """

    changed: QtCore.SignalInstance = QtCore.Signal()

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, label: str, params: list[str],
                 types: list[type]):
        """
        Read the column's distinct values and build a check box for each.

        :param parent: The panel the field belongs to; it supplies the table.
        :type parent: :class:`_SearchPanel`

        :param label: Title of the field.
        :type label: str

        :param params: The column's ``search_params`` entry: the column name,
                       optionally followed by the referenced table and the column of
                       that table to show.
        :type params: list[str]

        :param types: ``[type]`` for a plain column, or ``[int, type]`` for a reference
                      into another table.
        :type types: list[type]
        """

        super().__init__(parent)
        self.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
        self.parent_panel = parent
        self.params = params
        self.types = types
        self.values = parent.db_table.get_unique(*params)

        if len(types) == 1:
            choices = [str(value[0]) for value in self.values]
        else:
            choices = [str(value[1]) for value in self.values]

        layout = QtWidgets.QVBoxLayout(self)

        st = QtWidgets.QLabel(label, self)
        st.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(st)

        self.items_panel = _ItemsPanel(self, choices)
        layout.addWidget(self.items_panel, 1)

        self.reset_button = QtWidgets.QPushButton('Reset', self)
        self.reset_button.clicked.connect(self._on_reset)
        layout.addWidget(
            self.reset_button, 0, QtCore.Qt.AlignmentFlag.AlignRight)

        # Forward checkbox changes upward
        for row in self.items_panel.items:
            row.ctrl.stateChanged.connect(lambda _: self.changed.emit())

    @_check_types.do
    def _on_reset(self) -> None:
        """
        Uncheck every box and emit ``changed``.
        """

        self.items_panel.Reset()
        self.changed.emit()

    @_check_types.do
    def GetValues(self) -> dict:
        """
        The search filter for the checked boxes.

        For a reference column the checked display values are turned back into the ids
        of the referenced records.

        :returns: ``{column name: [values]}``, or an empty dict when nothing is
                  checked.
        :rtype: dict
        """

        values = self.items_panel.GetValues()
        res = []
        if len(self.types) == 1:
            type_ = self.types[0]
            for value in values:
                res.append(type_(value.GetName()))
        else:
            type_ = self.types[1]
            for value in values:
                v = type_(value.GetName())
                for row in self.values:
                    if row[1] == v:
                        res.append(row[0])
                        break
        if res:
            return {self.params[0]: res}
        return {}


class _SearchPanel(QtWidgets.QScrollArea):
    """
    Horizontal row of :class:`_SearchPanelField` columns.

    Public attributes:

    * db_table: The table being searched.
    * search_items: The table's column descriptions.
    * fields: One field per searchable column.
    * columns: The label of every column of the results.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget,
                 db_table: _Union["_global_db.TableBase", "_project_db.PJTTableBase"]):
        """
        Build a field for every searchable column of the table.

        :param parent: The search panel that receives the results.
        :type parent: :class:`SearchPanel`

        :param db_table: The table to search.
        :type db_table: :class:`~harness_designer.database.global_db.bases.TableBase` | :class:`~harness_designer.database.project_db.pjt_bases.PJTTableBase`
        """

        super().__init__(parent)
        self.setHorizontalScrollBarPolicy(
            QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        self.setVerticalScrollBarPolicy(
            QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.setWidgetResizable(True)

        self.parent_panel = parent
        self.db_table = db_table
        self.search_items = db_table.search_items

        self.fields: list[_SearchPanelField] = []
        self.columns: list[str] = []
        self._search_all_parts = False
        self._compat_parts = ()

        container = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(container)
        layout.setContentsMargins(4, 4, 4, 4)
        self.setWidget(container)

        for key in sorted(self.search_items.keys()):
            value = self.search_items[key]
            self.columns.append(value['label'])
            if 'search_params' in value:
                field = _SearchPanelField(self, value['label'],
                                          value['search_params'], value['type'])
                self.fields.append(field)
                layout.addWidget(field, 1)
                field.changed.connect(self.on_update)

    @_check_types.do
    def SetSearchAllParts(self, flag: bool) -> None:
        """
        Choose whether to ignore the compatible part restriction.

        :param flag: ``True`` to search every part.
        :type flag: bool
        """

        self._search_all_parts = flag

    @_check_types.do
    def SetCompatParts(self, *compat_parts) -> None:
        """
        Set the part numbers the search is limited to.

        :param compat_parts: The part numbers.
        :type compat_parts: str
        """

        self._compat_parts = compat_parts

    @_check_types.do
    def load(self) -> None:
        """
        Run the search for the current selection.
        """

        self.on_update()

    @_check_types.do
    def on_update(self) -> None:
        """
        Search with the checked values and hand the results to the parent.
        """

        cmd = {}
        for field in self.fields:
            cmd.update(field.GetValues())

        if self._search_all_parts:
            con, results = self.db_table.search(self.search_items, **cmd)
        else:
            con, results = self.db_table.search(self.search_items,
                                                *self._compat_parts, **cmd)

        self.parent_panel.SetResults(con, results)


class _ResultCtrl(QtWidgets.QTreeWidget):
    """
    The list of search results.

    Public attributes:

    * con: The table the remaining rows are fetched from.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, columns: list[str]):
        """
        Create the empty result list.

        :param parent: The search panel.
        :type parent: :class:`SearchPanel`

        :param columns: Column headers.
        :type columns: list[str]
        """

        super().__init__(parent)
        self.parent_panel = parent
        self._selected_db_id = None
        self._loaded_results: list = []
        self.results = None
        self.con = None

        self.setRootIsDecorated(False)
        self.setAlternatingRowColors(True)
        self.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)

        self.setColumnCount(len(columns))
        self.setHeaderLabels(columns)
        self.header().setSectionResizeMode(
            QtWidgets.QHeaderView.ResizeMode.ResizeToContents)

        self.itemSelectionChanged.connect(self._on_selection_changed)
        self.itemActivated.connect(self._on_activated)

    @_check_types.do
    def GetValue(self) -> bytes | None:
        """
        The database id of the selected result.

        :returns: The id, or ``None`` when nothing has been selected.
        :rtype: bytes | None
        """

        return self._selected_db_id

    @_check_types.do
    def _on_selection_changed(self) -> None:
        """
        Remember the selected part and show its picture.
        """

        items = self.selectedItems()
        if not items:
            return
        item = items[0]
        row = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
        if row is None:
            return
        db_id = row[0]
        self._selected_db_id = db_id
        obj = self.parent_panel.table[db_id]
        self.parent_panel.set_image(obj.image)

    @_check_types.do
    def _on_activated(self, item: QtWidgets.QTreeWidgetItem, _column: int) -> None:
        """
        Choose a result and accept the dialog that holds the panel.

        :param item: The double-clicked (activated) row.
        :type item: :class:`~PySide6.QtWidgets.QTreeWidgetItem`

        :param _column: Column that was activated; not used.
        :type _column: int
        """

        row = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
        if row is None:
            return

        db_id = row[0]
        self._selected_db_id = db_id
        top = self.window()
        if isinstance(top, QtWidgets.QDialog):
            top.accept()

    @_check_types.do
    def SetValues(self, con: _Union["_global_db.TableBase", "_project_db.PJTTableBase"], results: tuple[int | str | bytes | float | None, ...] | None) -> None:
        """
        Show a new set of search results.

        :param con: The table that ran the search; the remaining rows are read with its
                    ``fetchone``.
        :type con: :class:`~harness_designer.database.global_db.bases.TableBase` | :class:`~harness_designer.database.project_db.pjt_bases.PJTTableBase`

        :param results: The first result row: the number of matches, the row id and the
                        display columns; ``None`` when nothing matched.
        :type results: tuple[int | str | bytes | float | None, ...] or None
        """

        self.clear()
        self._loaded_results = []
        self.con = con

        # no row at all means the search matched nothing
        if results is None:
            return

        count = results[0]
        first_row = results[1:]
        if first_row and first_row[0] is not None:
            self._append_row(first_row)

        # Lazily load remaining rows when the user scrolls
        # (Qt's QTreeWidget is not truly virtual; load all rows eagerly for
        # correctness — the DB cursor is held open and consumed on demand)
        self._load_remaining(count)

    @_check_types.do
    def _append_row(self, row: tuple[int | str | bytes | float | None, ...]) -> None:
        """
        Add one result to the list.

        :param row: The row id followed by the display columns.
        :type row: tuple[int | str | bytes | float | None, ...]
        """

        item = QtWidgets.QTreeWidgetItem([str(col) for col in row[1:]])
        item.setData(0, QtCore.Qt.ItemDataRole.UserRole, row)
        self.addTopLevelItem(item)
        self._loaded_results.append(row)

    @_check_types.do
    def _load_remaining(self, count: int) -> None:
        """
        Fetch and add the other rows of the search.

        All of them are loaded at once, because Qt's tree widget is not virtual.

        :param count: Number of matches.
        :type count: int
        """

        if self.con is None:
            return
        while len(self._loaded_results) < count:
            line = self.con.fetchone()
            if line is None:
                break
            # every row starts with the number of matches, which is not a column
            self._append_row(line[1:])


class SearchPanel(QtWidgets.QWidget):
    """
    Top-level composite search widget: filters, results and a part picture.

    Public attributes:

    * search_changed: Signal; it is declared but not emitted anywhere in this
                      module.
    * table: The table being searched.
    """

    search_changed: QtCore.SignalInstance = QtCore.Signal()

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None,
                 table: _Union["_global_db.TableBase", "_project_db.PJTTableBase", None] = None,
                 *compat_parts: tuple[Any]):
        """
        Build the widgets and run the first search.

        Without compatible parts the "Search All Parts" box is checked and disabled.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None

        :param table: The table to search. The default ``None`` cannot be used: the
                      table is read at once.
        :type table: :class:`~harness_designer.database.global_db.bases.TableBase` | :class:`~harness_designer.database.project_db.pjt_bases.PJTTableBase` | None

        :param compat_parts: Part numbers to limit the search to.
        :type compat_parts: tuple[Any]
        """

        super().__init__(parent)

        self.parent_panel = parent
        self.table = table
        self._object = None

        self.search_panel = _SearchPanel(self, table)
        self.result_ctrl = _ResultCtrl(self, self.search_panel.columns)
        self.image_ctrl = QtWidgets.QLabel(self)
        self.image_ctrl.setFixedSize(600, 480)
        self.image_ctrl.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

        self._search_all_parts = QtWidgets.QCheckBox('Search All Parts', self)
        self._search_all_parts.stateChanged.connect(self._on_search_all_parts)

        if not compat_parts:
            self._search_all_parts.setChecked(True)
            self._search_all_parts.setEnabled(False)
            self.search_panel.SetSearchAllParts(True)
        else:
            self.search_panel.SetCompatParts(*compat_parts)
            self.search_panel.SetSearchAllParts(False)

        left = QtWidgets.QVBoxLayout()
        left.addWidget(self.search_panel)
        left.addWidget(self._search_all_parts)
        left.addWidget(self.result_ctrl)

        right = QtWidgets.QVBoxLayout()
        right.addWidget(self.image_ctrl)

        main = QtWidgets.QHBoxLayout(self)
        main.addLayout(left, 1)
        main.addLayout(right, 1)

        self.search_panel.load()

    @_check_types.do
    def _on_search_all_parts(self, state: int) -> None:
        """
        Search again after the "Search All Parts" box changes.

        :param state: Check state of the box.
        :type state: int
        """

        self.search_panel.SetSearchAllParts(bool(state))
        self.search_panel.load()

    @_check_types.do
    def set_image(self, image) -> None:
        """
        Show a part picture, scaled to fit, or blank the picture.

        :param image: An object whose ``data_path`` is the picture file, or ``None``.
        """

        if image is None:
            self.image_ctrl.setPixmap(QtGui.QPixmap())
        else:
            pm = QtGui.QPixmap(image.data_path)
            self.image_ctrl.setPixmap(
                pm.scaled(self.image_ctrl.size(),
                          QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                          QtCore.Qt.TransformationMode.SmoothTransformation))

    @_check_types.do
    def SetResults(self, con: _Union["_global_db.TableBase", "_project_db.PJTTableBase"], results: tuple[int | str | bytes | float | None, ...] | None) -> None:
        """
        Show search results in the result list.

        :param con: The table that ran the search.
        :type con: :class:`~harness_designer.database.global_db.bases.TableBase` | :class:`~harness_designer.database.project_db.pjt_bases.PJTTableBase`

        :param results: The first result row, ``None`` when nothing matched.
        :type results: tuple[int | str | bytes | float | None, ...] or None
        """

        self.result_ctrl.SetValues(con, results)

    @_check_types.do
    def GetValue(self) -> bytes | None:
        """
        The database id of the selected result.

        :returns: The id, or ``None`` when nothing has been selected.
        :rtype: bytes | None
        """

        return self.result_ctrl.GetValue()
