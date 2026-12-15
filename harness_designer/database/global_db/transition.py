# © 2025-2026 Kevin G. Schlosser

"""
Catalog table of harness transitions.

The ``transitions`` table, the :class:`Transition` row wrapper and
:class:`TransitionControl`, the property editor for a transition. The
branches of a transition are rows of their own, see
:mod:`~harness_designer.database.global_db.transition_branch`.
"""

from typing import Iterable as _Iterable, TYPE_CHECKING, Union as _Union

from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import (
    PartNumberMixin, PartNumberControl,
    SeriesMixin, SeriesControl,
    MaterialMixin, MaterialControl,
    FamilyMixin, FamilyControl,
    ManufacturerMixin, ManufacturerControl,
    DescriptionMixin, DescriptionControl,
    ColorMixin, ColorControl,
    ProtectionMixin, ProtectionControl,
    AdhesiveMixin, AdhesiveControl,
    ResourceMixin, ResourcesControl,
    TemperatureMixin, TemperatureControl,
    WeightMixin, WeightControl
)
from ...geometry import point as _point
from ...geometry import angle as _angle
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import transition_branch as _transition_branch
    from . import shape as _shape
    from ... import splash_screen as _splash_screen
    from ...ui.prop_ctrls import events as _prop_events


class TransitionsTable(TableBase):
    """
    Table of the ``transitions`` rows.
    """

    __table_name__ = 'transitions'

    _control: "TransitionControl" = None

    @property
    @_check_types.do
    def control(self) -> "TransitionControl":
        """
        Return the property editor of this table.

        Created, hidden, with the main window as its parent on first access.

        :returns: The one editor shared by all rows of the table.
        :rtype: :class:`TransitionControl`
        """

        if self._control is None:
            self._control = TransitionControl(self.db.mainframe)
            self._control.hide()
        return self._control

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``transitions`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        from ..create_database import transitions

        return transitions.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, splash: "_splash_screen.Splash") -> None:
        """
        Create the ``transitions`` table from its schema definition.

        :param splash: Start-up splash screen; not used.
        :type splash: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import transitions

        transitions.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``transitions`` table is missing.
        """

        from ..create_database import transitions

        transitions.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["Transition"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`Transition` per row.
        :rtype: Iterable[:class:`Transition`]
        """

        for db_id in TableBase.__iter__(self):
            yield Transition(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "Transition":
        """
        Return the :class:`Transition` with the given row id or part number.

        An id whose row wrapper is already alive is answered without querying
        the database.

        :param item: Row id, or the value of the ``part_number`` column.
        :type item: int | bytes | str

        :returns: The row wrapper (one shared instance per row).
        :rtype: :class:`Transition`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a string that matches no ``part_number``.
        """

        if isinstance(item, (int, bytes)):
            if item in Transition or item in self:
                return Transition(self, item)

            raise IndexError(str(item))

        db_id = self.select('id', part_number=item)
        if db_id:
            return Transition(self, db_id[0][0])

        raise KeyError(item)

    @_check_types.do
    def insert(self, part_number: str, mfg_id: bytes, description: str, family_id: bytes,
               series_id: bytes, color_id: bytes, material_id: bytes, branch_count: int,
               shape_id: bytes, protection_id: bytes, adhesive_ids: list[bytes],
               cad_id: bytes, datasheet_id: bytes, image_id: bytes, min_temp_id: bytes,
               max_temp_id: bytes, weight: float) -> "Transition":
        """
        Add a transition.

        :param part_number: Part number.
        :type part_number: str

        :param mfg_id: Manufacturer row id.
        :type mfg_id: bytes

        :param description: Free text description.
        :type description: str

        :param family_id: Family row id.
        :type family_id: bytes

        :param series_id: Series row id.
        :type series_id: bytes

        :param color_id: Color row id.
        :type color_id: bytes

        :param material_id: Material row id.
        :type material_id: bytes

        :param branch_count: Number of branches.
        :type branch_count: int

        :param shape_id: Shape row id.
        :type shape_id: bytes

        :param protection_id: Protection row id.
        :type protection_id: bytes

        :param adhesive_ids: Adhesive row ids; stored as text.
        :type adhesive_ids: list[bytes]

        :param cad_id: CAD file row id.
        :type cad_id: bytes

        :param datasheet_id: Datasheet row id.
        :type datasheet_id: bytes

        :param image_id: Image row id.
        :type image_id: bytes

        :param min_temp_id: Row id of the minimum temperature.
        :type min_temp_id: bytes

        :param max_temp_id: Row id of the maximum temperature.
        :type max_temp_id: bytes

        :param weight: Weight in grams.
        :type weight: float

        :returns: The new row.
        :rtype: :class:`Transition`
        """

        db_id = TableBase.insert(self, part_number=part_number, mfg_id=mfg_id, description=description,
                                 family_id=family_id, series_id=series_id, color_id=color_id,
                                 material_id=material_id, branch_count=branch_count, shape_id=shape_id,
                                 protection_id=protection_id, adhesive_ids=str(adhesive_ids),
                                 cad_id=cad_id, datasheet_id=datasheet_id, image_id=image_id,
                                 min_temp_id=min_temp_id, max_temp_id=max_temp_id, weight=weight)

        return Transition(self, db_id)

    @property
    @_check_types.do
    def search_items(self) -> dict:
        """
        Return the column description used by the part search.

        :returns: Column index to a dict with the label, value type and database
                  fields of that column, in the form taken by
                  ``TableBase.search``.
        :rtype: dict
        """

        ret = {
            0: {
                'label': 'Part Number',
                'type': [str],
                'out_params': 'part_number'
            },
            1: {
                'label': 'Description',
                'type': [str],
                'out_params': 'description'
            },
            2: {
                'label': 'Manufacturer',
                'type': [int, str],
                'search_params': ['mfg_id', 'manufacturers', 'name']
            },
            3: {
                'label': 'Family',
                'type': [int, str],
                'search_params': ['family_id', 'families', 'name']
            },
            4: {
                'label': 'Series',
                'type': [int, str],
                'search_params': ['series_id', 'series', 'name']
            },
            5: {
                'label': 'Branch Count',
                'type': [int],
                'search_params': ['branch_count']
            },
            6: {
                'label': 'Shape',
                'type': [int, str],
                'search_params': ['shape_id', 'shapes', 'name']
            },
            7: {
                'label': 'Color',
                'type': [int, str],
                'search_params': ['color_id', 'colors', 'name']
            },
            8: {
                'label': 'Material',
                'type': [int, str],
                'search_params': ['material_id', 'materials', 'name']
            },
            9: {
                'label': 'Temperature (Min)',
                'type': [int, str],
                'search_params': ['min_temp_id', 'temperatures', 'name']
            },
            10: {
                'label': 'Temperature (Max)',
                'type': [int, str],
                'search_params': ['max_temp_id', 'temperatures', 'name']
            },
            11: {
                'label': 'Weight (g)',
                'type': [float],
                'search_params': ['weight']
            }
        }

        return ret


class Transition(EntryBase, PartNumberMixin, SeriesMixin, MaterialMixin, FamilyMixin,
                 ManufacturerMixin, DescriptionMixin, ColorMixin, ProtectionMixin, AdhesiveMixin,
                 ResourceMixin, TemperatureMixin, WeightMixin):
    """
    One row of the ``transitions`` table.

    Most properties come from the mixins; this class adds the branch count,
    the branches themselves and the shape.
    """
    
    _table: TransitionsTable = None

    _stored_branch_count: int | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def branch_count(self) -> int:
        """
        Return the number of branches.

        Read from the database on first access and cached on this instance.

        :returns: The ``branch_count`` column.
        :rtype: int
        """

        if self._stored_branch_count is DefaultStoredValue:
            self._stored_branch_count = self._table.select('branch_count', id=self._db_id)[0][0]

        return self._stored_branch_count

    @branch_count.setter
    @_check_types.do
    def branch_count(self, value: int) -> None:
        """
        Set the number of branches.

        Writes the column, drops the cached branch list and runs the callbacks
        bound to ``'branch_count'``.

        :param value: New value for the column.
        :type value: int
        """

        self._stored_branch_count = value
        self._stored_branches = DefaultStoredValue
        self._table.update(self._db_id, branch_count=value)
        self._populate('branch_count')

    _stored_branches: DefaultStoredValueType | list = DefaultStoredValue

    @property
    @_check_types.do
    def branches(self) -> list["_transition_branch.TransitionBranch"]:
        """
        Return the branches in ``idx`` order.

        The list is cached until :attr:`branch_count` is changed or
        :meth:`invalidate_branches` is called. Consumers use the branches by
        position, so each one is placed at its own ``idx`` (see
        ``TRANSITION_DESIGN.md`` sections 6 and 7).

        :returns: A new list of :attr:`branch_count` entries; position *n* holds
                  the branch with ``idx`` *n* (0 based), ``None`` where there is
                  no row.
        :rtype: list[:class:`~harness_designer.database.global_db.transition_branch.TransitionBranch`]
        """

        if self._stored_branches is DefaultStoredValue:
            from . import transition_branch as _transition_branch_module

            branches_table = self._table.db.transition_branches_table
            rows = branches_table.select('id', 'idx', transition_id=self._db_id)

            # idx is 0-based in the actual catalog data (confirmed directly
            # against harness_designer.db -- every part's rows are
            # 0, 1, 2, ... up to branch_count - 1) -- this used to be
            # `res[idx - 1]`, silently rotating the list by one slot (and
            # wrapping idx=0 to the LAST slot via Python's negative
            # indexing) instead of raising. Fixed per TRANSITION_DESIGN.md
            # section 6/7 step 5 -- flagged there as a real bug to fix
            # before wiring up real branch objects against this list,
            # which by-position consumers (Transition.start_add,
            # TransitionControl._load_tab's branch tabs, this dialog's own
            # preview.py) all now depend on being correct.
            res = [None] * self.branch_count
            for branch_id, idx in rows:
                # rows past the branch count stay in the table, so that raising
                # the count again brings them back
                if idx < len(res):
                    res[idx] = _transition_branch_module.TransitionBranch(branches_table, branch_id)

            self._stored_branches = res

        return list(self._stored_branches)

    @_check_types.do
    def invalidate_branches(self) -> None:
        """
        Force the next :attr:`branches` access to query the database again.

        Branches are inserted and deleted directly through
        ``TransitionBranchesTable`` (see ``TransitionControl._on_branch_count``),
        not through a setter on this class, so anything that adds or removes a
        branch row for this transition must call this afterward to keep the
        cached list in sync, including on a singleton reference obtained
        separately from the one that performed the change.
        """

        self._stored_branches = DefaultStoredValue

    _stored_shape: _Union[DefaultStoredValueType, "_shape.Shape"] = DefaultStoredValue

    @property
    @_check_types.do
    def shape(self) -> "_shape.Shape":
        """
        Return the shape of the transition.

        Cached after the first read.

        :returns: The shape row.
        :rtype: :class:`~harness_designer.database.global_db.shape.Shape`
        """

        if self._stored_shape is DefaultStoredValue:
            shape_id = self.shape_id
            from .shape import Shape

            self._stored_shape = Shape(self._table.db.shapes_table, shape_id)

        return self._stored_shape

    _stored_shape_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def shape_id(self) -> bytes:
        """
        Return the shape id.

        Read from the database on first access and cached on this instance.

        :returns: Row id in the ``shapes`` table.
        :rtype: bytes
        """

        if self._stored_shape_id is DefaultStoredValue:
            self._stored_shape_id = self._table.select('shape_id', id=self._db_id)[0][0]

        return self._stored_shape_id

    @shape_id.setter
    @_check_types.do
    def shape_id(self, value: bytes) -> None:
        """
        Set the shape id.

        Writes the column, drops the cached shape and runs the callbacks bound
        to ``'shape_id'``.

        :param value: New value for the column.
        :type value: bytes
        """

        self._stored_shape_id = value
        self._stored_shape = DefaultStoredValue

        self._table.update(self._db_id, shape_id=value)
        self._populate('shape_id')


class TransitionControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Property editor for a :class:`Transition`.

    A tab widget with one page per group of transition properties. A page is
    filled in the first time it is shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`),
    so only the visible tab queries the database.

    The Branches page holds a nested tab widget with one
    :class:`~harness_designer.database.global_db.transition_branch.TransitionBranchControl`
    per branch.
    """

    @_check_types.do
    def set_obj(self, db_obj: Transition | None) -> None:
        """
        Show a transition in the control.

        The branch tabs of the previously shown transition are removed and their
        controls hidden first. Only the current tab is loaded now.

        :param db_obj: The transition to edit.
        :type db_obj: :class:`Transition` | None
        """

        if self.db_obj is not None:
            for branch_ctrl in self.branches:
                self.branch_page.removeTab(self.branch_page.indexOf(branch_ctrl))
                branch_ctrl.hide()
                branch_ctrl.setParent(self.db_obj.table.db.mainframe)

            self.branches = []
        self._lazy_set_obj(db_obj)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill one tab page with the current part.

        Loading the Branches page adds one branch editor tab per branch.

        :param index: Index of the tab.
        :type index: int
        """

        page = self.widget(index)
        if page is self._general_page:
            self.part_number_ctrl.set_obj(self.db_obj)
            self.description_ctrl.set_obj(self.db_obj)
            self.color_ctrl.set_obj(self.db_obj)
            self.weight_ctrl.set_obj(self.db_obj)
            self.material_ctrl.set_obj(self.db_obj)
            self.protection_ctrl.set_obj(self.db_obj)
            self.adhesive_ctrl.set_obj(self.db_obj)
        elif page is self.mfg_page:
            self.mfg_page.set_obj(self.db_obj)
        elif page is self.family_page:
            self.family_page.set_obj(self.db_obj)
        elif page is self.series_page:
            self.series_page.set_obj(self.db_obj)
        elif page is self.temperature_page:
            self.temperature_page.set_obj(self.db_obj)
        elif page is self.resources_page:
            self.resources_page.set_obj(self.db_obj)
        elif page is self._branch_category_page:
            if self.db_obj is None:
                self.branch_count_ctrl.SetValue(0)
                self.branch_count_ctrl.setEnabled(False)
            else:
                self.branch_count_ctrl.SetValue(self.db_obj.branch_count)
                self.branch_count_ctrl.setEnabled(True)
                for i, branch in enumerate(self.db_obj.branches):
                    branch_ctrl = self.db_obj.table.db.transition_branches_table.get_control(i)
                    branch_ctrl.set_obj(branch)
                    branch_ctrl.setParent(self.branch_page)
                    self.branch_page.addTab(branch_ctrl, branch_ctrl.GetLabel())
                    self.branches.append(branch_ctrl)
        self._tab_loaded[index] = True

    @_check_types.do
    def _on_branch_count(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the branch count entered in the editor.

        Raising the count adds a tab for each new branch, using the existing
        branch row for that index or inserting a default one. Lowering it
        removes the last tabs; their rows stay in the database.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        new_value = evt.GetValue()
        branches_table = self.db_obj.table.db.transition_branches_table

        # idx is 0-based: the branches are 0 .. branch_count - 1
        for idx in range(len(self.branches), new_value):
            self.db_obj.table.execute(
                'SELECT id FROM transition_branches WHERE idx=? AND transition_id=?;',
                (idx, self.db_obj.db_id))
            rows = self.db_obj.table.fetchall()

            if rows:
                branch = branches_table[rows[0][0]]
            else:
                branch = branches_table.insert(
                    transition_id=self.db_obj.db_id, idx=idx,
                    bulb_offset=None, bulb_length=None, min_dia=0.01, max_dia=0.01,
                    length=0.01, angle=_angle.Angle.from_euler(0.0, 0.0, 0.0),
                    offset=_point.Point(0.0, 0.0, 0.0),
                    flange_height=None, flange_width=None)

            branch_ctrl = branches_table.get_control(idx)
            branch_ctrl.set_obj(branch)
            branch_ctrl.setParent(self.branch_page)
            self.branch_page.addTab(branch_ctrl, branch_ctrl.GetLabel())
            self.branches.append(branch_ctrl)

        while len(self.branches) > new_value:
            branch_ctrl = self.branches.pop()
            self.branch_page.removeTab(self.branch_page.indexOf(branch_ctrl))
            branch_ctrl.setParent(self.db_obj.table.db.mainframe)
            branch_ctrl.hide()

        self.db_obj.branch_count = new_value

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the tab pages and connect their signals.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: Transition | None = None
        self.branches = []

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')

        self.part_number_ctrl = PartNumberControl(general_page)
        self.description_ctrl = DescriptionControl(general_page)
        self.color_ctrl = ColorControl(general_page)
        self.weight_ctrl = WeightControl(general_page)
        self.material_ctrl = MaterialControl(general_page)
        self.protection_ctrl = ProtectionControl(general_page)
        self.adhesive_ctrl = AdhesiveControl(general_page)

        general_page.addWidget(self.part_number_ctrl)
        general_page.addWidget(self.description_ctrl)
        general_page.addWidget(self.color_ctrl)
        general_page.addWidget(self.weight_ctrl)
        general_page.addWidget(self.material_ctrl)
        general_page.addWidget(self.protection_ctrl)
        general_page.addWidget(self.adhesive_ctrl)

        self._branch_category_page = branch_page = _prop_ctrls.Category(self, 'Branches')

        self.branch_count_ctrl = _prop_ctrls.IntProperty(
            branch_page, 'Branch Count', min_value=0, max_value=6)

        self.branch_page = QtWidgets.QTabWidget(branch_page)
        self.branch_page.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.branch_page.setUsesScrollButtons(True)

        branch_page.addWidget(self.branch_count_ctrl)
        branch_page.addWidget(self.branch_page)

        self.branch_count_ctrl.propertyChanged.connect(self._on_branch_count)

        self.mfg_page = ManufacturerControl(self)
        self.family_page = FamilyControl(self)
        self.series_page = SeriesControl(self)
        self.temperature_page = TemperatureControl(self)

        self.resources_page = ResourcesControl(self)

        for page in (
            general_page,
            self.mfg_page,
            self.family_page,
            self.series_page,
            self.temperature_page,
            self.resources_page,
            branch_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
