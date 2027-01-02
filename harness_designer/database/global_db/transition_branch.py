# © 2025-2026 Kevin G. Schlosser

"""
Catalog table of the branches of transitions.

The ``transition_branches`` table, the :class:`TransitionBranch` row
wrapper and :class:`TransitionBranchControl`, the editor for one branch.
The ``offset``, ``bulb_offset`` and ``angle`` values are literal world
space values per branch (see ``TRANSITION_DESIGN.md``).
"""

from typing import Iterable as _Iterable, TYPE_CHECKING, Union as _Union

import ast

from ...ui import prop_ctrls as _prop_ctrls
from .bases import EntryBase, TableBase, DefaultStoredValue, DefaultStoredValueType
from ...geometry import point as _point
from ...geometry import angle as _angle
from ... import check_types as _check_types


if TYPE_CHECKING:
    from . import transition as _transition
    from . import bundle_cover as _bundle_cover
    from ...ui.prop_ctrls import events as _prop_events
    from PySide6 import QtWidgets
    from ... import splash_screen as _splash_screen


class TransitionBranchesTable(TableBase):
    """
    Table of the ``transition_branches`` rows.
    """

    __table_name__ = 'transition_branches'

    _controls: list["TransitionBranchControl"] = []

    @_check_types.do
    def get_control(self, index: int) -> "TransitionBranchControl":
        """
        Return the editor for the branch at a position, making it if needed.

        :param index: Position of the branch, starting at 0.
        :type index: int

        :returns: The editor control for that position.
        :rtype: :class:`TransitionBranchControl`
        """

        while len(self._controls) <= index:
            ctrl = TransitionBranchControl(self.db.mainframe)
            ctrl.hide()
            self._controls.append(ctrl)

        return self._controls[index]

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``transition_branches`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        from ..create_database import transition_branches

        return transition_branches.table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, _: "_splash_screen.Splash") -> None:
        """
        Create the ``transition_branches`` table from its schema definition.

        :param _: Start-up splash screen; not used.
        :type _: :class:`~harness_designer.splash_screen.Splash`
        """

        from ..create_database import transition_branches

        transition_branches.table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``transition_branches`` table is missing.
        """

        from ..create_database import transition_branches

        transition_branches.table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["TransitionBranch"]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`TransitionBranch` per row.
        :rtype: Iterable[:class:`TransitionBranch`]
        """

        for db_id in TableBase.__iter__(self):
            yield TransitionBranch(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "TransitionBranch":
        """
        Return the :class:`TransitionBranch` with the given row id.

        An id whose row wrapper is already alive is answered without querying
        the database.

        :param item: Row id.
        :type item: int | bytes | str

        :returns: The row wrapper (one shared instance per row).
        :rtype: :class:`TransitionBranch`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is not a row id (``int`` or ``bytes``).
        """

        if isinstance(item, (int, bytes)):
            if item in TransitionBranch or item in self:
                return TransitionBranch(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, transition_id: bytes, idx: int, bulb_offset: _point.Point | None,
               bulb_length: float | None, min_dia: float, max_dia: float, length: float,
               angle: _angle.Angle, offset: _point.Point, flange_height: float | None,
               flange_width: float | None) -> "TransitionBranch":
        """
        Add a branch to a transition.

        :param transition_id: Row id of the transition.
        :type transition_id: bytes

        :param idx: Position of the branch, starting at 0.
        :type idx: int

        :param bulb_offset: Offset of the bulb, if any.
        :type bulb_offset: :class:`~harness_designer.geometry.point.Point` | None

        :param bulb_length: Length of the bulb in millimeters, if any.
        :type bulb_length: float | None

        :param min_dia: Smallest diameter in millimeters.
        :type min_dia: float

        :param max_dia: Largest diameter in millimeters.
        :type max_dia: float

        :param length: Length in millimeters.
        :type length: float

        :param angle: Direction of the branch.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`

        :param offset: Start point of the branch.
        :type offset: :class:`~harness_designer.geometry.point.Point`

        :param flange_height: Flange height in millimeters.
        :type flange_height: float | None

        :param flange_width: Flange width in millimeters.
        :type flange_width: float | None

        :returns: The new row.
        :rtype: :class:`TransitionBranch`
        """

        if bulb_offset is None:
            bulb_offset_str = None
        else:
            bulb_offset_str = str(list(bulb_offset.as_float))

        db_id = TableBase.insert(self, transition_id=transition_id, idx=idx,
                                 bulb_offset=bulb_offset_str, bulb_length=bulb_length,
                                 min_dia=min_dia, max_dia=max_dia,
                                 length=length, angle=str(list(angle.as_euler_float)),
                                 offset=str(list(offset.as_float)),
                                 flange_height=flange_height, flange_width=flange_width)

        return TransitionBranch(self, db_id)


class TransitionBranch(EntryBase):
    """
    One branch of a transition.

    A row of the ``transition_branches`` table: where the branch starts,
    which way it points, and its length, diameters, bulb and flange.
    """

    _table: TransitionBranchesTable = None

    _stored_transition: _Union[DefaultStoredValueType, "_transition.Transition"] = DefaultStoredValue

    @property
    @_check_types.do
    def transition(self) -> "_transition.Transition":
        """
        Return the transition this branch belongs to.

        Cached after the first read.

        :returns: The transition row.
        :rtype: :class:`~harness_designer.database.global_db.transition.Transition`
        """

        if self._stored_transition is DefaultStoredValue:
            from .transition import Transition

            tran_id = self.transition_id

            self._stored_transition = Transition(self._table.db.transitions_table, tran_id)

        return self._stored_transition

    _stored_transition_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def transition_id(self) -> bytes:
        """
        Return the row id of the owning transition.

        Cached after the first read.

        :returns: The transition row id.
        :rtype: bytes
        """

        if self._stored_transition_id is DefaultStoredValue:
            self._stored_transition_id = self._table.select('transition_id', id=self._db_id)[0][0]

        return self._stored_transition_id

    _stored_idx: int | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def idx(self) -> int:
        """
        Return the position of the branch in its transition.

        Read from the database on first access and cached on this instance.

        :returns: 0 based index.
        :rtype: int
        """

        if self._stored_idx is DefaultStoredValue:
            self._stored_idx = self._table.select('idx', id=self._db_id)[0][0]

        return self._stored_idx

    @idx.setter
    @_check_types.do
    def idx(self, value: int) -> None:
        """
        Set the position of the branch in its transition.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'idx'``.

        :param value: New value for the column.
        :type value: int
        """

        self._stored_idx = value
        self._table.update(self._db_id, idx=value)
        self._populate('idx')

    _stored_bulb_offset: _point.Point | DefaultStoredValueType | None = DefaultStoredValue

    @property
    @_check_types.do
    def bulb_offset(self) -> _point.Point | None:
        """
        Return the offset of the bulb.

        Parsed from the ``"[x, y, z]"`` text of the column (see
        ``TRANSITION_DESIGN.md``) and cached.

        :returns: The offset, or ``None`` when the branch has no bulb offset.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        if self._stored_bulb_offset is DefaultStoredValue:
            offset = self._table.select('bulb_offset', id=self._db_id)[0][0]
            if offset is None:
                self._stored_bulb_offset = None
            else:
                # 3-axis "[x, y, z]" text (see TRANSITION_DESIGN.md) --
                # previously only the first 2 axes were read and z was
                # hardcoded to 0, a leftover from the old 2-axis column.
                x, y, z = ast.literal_eval(offset)
                self._stored_bulb_offset = _point.Point(x, y, z)

        return self._stored_bulb_offset

    @bulb_offset.setter
    @_check_types.do
    def bulb_offset(self, value: _point.Point | None) -> None:
        """
        Set the offset of the bulb.

        Writes the column and runs the callbacks bound to ``'bulb_offset'``.

        :param value: New offset, or ``None`` to clear the column.
        :type value: :class:`~harness_designer.geometry.point.Point` | None
        """

        self._stored_bulb_offset = value
        if value is None:
            self._table.update(self._db_id, bulb_offset=None)
        else:
            self._table.update(self._db_id, bulb_offset=str(list(value.as_float)))
        self._populate('bulb_offset')

    _stored_bulb_length: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def bulb_length(self) -> float:
        """
        Return the length of the bulb.

        Read from the database on first access and cached on this instance.

        :returns: Millimeters; 0.0 when the column is NULL.
        :rtype: float
        """

        if self._stored_bulb_length is DefaultStoredValue:
            length = self._table.select('bulb_length', id=self._db_id)[0][0]

            if length is None:
                length = 0.0

            self._stored_bulb_length = length

        return self._stored_bulb_length

    @bulb_length.setter
    @_check_types.do
    def bulb_length(self, value: float) -> None:
        """
        Set the length of the bulb.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'bulb_length'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_bulb_length = value
        self._table.update(self._db_id, bulb_length=value)
        self._populate('bulb_length')

    @property
    @_check_types.do
    def compat_bundle_covers(self) -> list["_bundle_cover.BundleCover"]:
        """
        Return the bundle covers that suit this branch.

        Walks the whole bundle cover table on every access.

        :returns: The bundle covers whose diameter range overlaps that of the
                  branch.
        :rtype: list[:class:`~harness_designer.database.global_db.bundle_cover.BundleCover`]
        """

        min_dia = self.min_dia
        max_dia = self.max_dia

        res = []

        for bundle_cover in self._table.db.bundle_covers_table:
            if bundle_cover.min_dia < max_dia and bundle_cover.max_dia > min_dia:
                res.append(bundle_cover)

        return res

    _stored_min_dia: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def min_dia(self) -> float:
        """
        Return the smallest diameter.

        Read from the database on first access and cached on this instance.

        :returns: Millimeters.
        :rtype: float
        """

        if self._stored_min_dia is DefaultStoredValue:
            self._stored_min_dia = self._table.select('min_dia', id=self._db_id)[0][0]

        return self._stored_min_dia

    @min_dia.setter
    @_check_types.do
    def min_dia(self, value: float) -> None:
        """
        Set the smallest diameter.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'min_dia'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_min_dia = value
        self._table.update(self._db_id, min_dia=value)
        self._populate('min_dia')

    _stored_max_dia: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def max_dia(self) -> float:
        """
        Return the largest diameter.

        Read from the database on first access and cached on this instance.

        :returns: Millimeters.
        :rtype: float
        """

        if self._stored_max_dia is DefaultStoredValue:
            self._stored_max_dia = self._table.select('max_dia', id=self._db_id)[0][0]

        return self._stored_max_dia

    @max_dia.setter
    @_check_types.do
    def max_dia(self, value: float) -> None:
        """
        Set the largest diameter.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'max_dia'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_max_dia = value
        self._table.update(self._db_id, max_dia=value)
        self._populate('max_dia')

    _stored_length: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def length(self) -> float:
        """
        Return the length of the branch.

        Read from the database on first access and cached on this instance.

        :returns: Millimeters.
        :rtype: float
        """

        if self._stored_length is DefaultStoredValue:
            self._stored_length = self._table.select('length', id=self._db_id)[0][0]

        return self._stored_length

    @length.setter
    @_check_types.do
    def length(self, value: float) -> None:
        """
        Set the length of the branch.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'length'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_length = value
        self._table.update(self._db_id, length=value)
        self._populate('length')

    _stored_angle: _angle.Angle | DefaultStoredValueType = DefaultStoredValue

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
        """
        Write a change made to the live angle back to the database.

        Also runs the callbacks bound to ``'angle'``.

        :param angle: The changed angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        self._table.update(self._db_id, angle=str(list(angle.as_euler_float)))
        self._populate('angle')

    @property
    @_check_types.do
    def angle(self) -> _angle.Angle:
        """
        Return the direction of the branch.

        Stored as the text ``"[x, y, z]"``. The returned angle is cached and
        live: changing it writes the new value to the database.

        :returns: Euler degrees about the X, Y and Z axes.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        if self._stored_angle is DefaultStoredValue:
            x, y, z = ast.literal_eval(self._table.select('angle', id=self._db_id)[0][0])

            angle = _angle.Angle.from_euler(x, y, z)
            angle.bind(self._update_angle)
            self._stored_angle = angle

        return self._stored_angle

    @angle.setter
    @_check_types.do
    def angle(self, value: _angle.Angle) -> None:
        """
        Set the direction of the branch.

        The previous angle is unbound and the value is written immediately.

        :param value: New angle; it becomes the live angle of this branch.
        :type value: :class:`~harness_designer.geometry.angle.Angle`
        """

        self.angle.unbind(self._update_angle)

        value.bind(self._update_angle)
        self._stored_angle = value
        self._update_angle(value)

    _stored_offset: _point.Point | DefaultStoredValueType = DefaultStoredValue

    @_check_types.do
    def _update_offset(self, point: _point.Point) -> None:
        """
        Write a change made to the live offset back to the database.

        Also runs the callbacks bound to ``'offset'``.

        :param point: The changed point.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        self._table.update(self._db_id, offset=str(list(point.as_float)))
        self._populate('offset')

    @property
    @_check_types.do
    def offset(self) -> _point.Point:
        """
        Return where the branch starts.

        Stored as the text ``"[x, y, z]"``. The returned point is cached and
        live: changing it writes the new value to the database.

        :returns: Position in millimeters.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_offset is DefaultStoredValue:
            x, y, z = ast.literal_eval(self._table.select('offset', id=self._db_id)[0][0])

            point = _point.Point(x, y, z)
            point.bind(self._update_offset)
            self._stored_offset = point

        return self._stored_offset

    @offset.setter
    @_check_types.do
    def offset(self, value: _point.Point) -> None:
        """
        Set where the branch starts.

        The previous point is unbound and the value is written immediately.

        :param value: New point; it becomes the live offset of this branch.
        :type value: :class:`~harness_designer.geometry.point.Point`
        """

        self.offset.unbind(self._update_offset)

        value.bind(self._update_offset)
        self._stored_offset = value
        self._update_offset(value)

    _stored_flange_height: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def flange_height(self) -> float:
        """
        Return the flange height.

        Read from the database on first access and cached on this instance.

        :returns: Millimeters.
        :rtype: float
        """

        if self._stored_flange_height is DefaultStoredValue:
            self._stored_flange_height = self._table.select('flange_height', id=self._db_id)[0][0]

        return self._stored_flange_height

    @flange_height.setter
    @_check_types.do
    def flange_height(self, value: float) -> None:
        """
        Set the flange height.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'flange_height'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_flange_height = value
        self._table.update(self._db_id, flange_height=value)
        self._populate('flange_height')

    _stored_flange_width: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def flange_width(self) -> float:
        """
        Return the flange width.

        Read from the database on first access and cached on this instance.

        :returns: Millimeters.
        :rtype: float
        """

        if self._stored_flange_width is DefaultStoredValue:
            self._stored_flange_width = self._table.select('flange_width', id=self._db_id)[0][0]

        return self._stored_flange_width

    @flange_width.setter
    @_check_types.do
    def flange_width(self, value: float) -> None:
        """
        Set the flange width.

        Updates the cached value, writes the column and runs the callbacks bound
        to ``'flange_width'``.

        :param value: New value for the column.
        :type value: float
        """

        self._stored_flange_width = value
        self._table.update(self._db_id, flange_width=value)
        self._populate('flange_width')


class TransitionBranchControl(_prop_ctrls.Category):
    """
    Property editor for one transition branch.

    A property category holding the length, angle, offset, bulb and
    flange fields. The angle and offset editors change the live objects of
    the branch, which save themselves; the other fields are saved by the
    handlers of this class.
    """

    @_check_types.do
    def set_obj(self, db_obj: TransitionBranch | None) -> None:
        """
        Show a branch in the control.

        With ``None`` the fields are reset to defaults and disabled.

        :param db_obj: The branch to edit.
        :type db_obj: :class:`TransitionBranch` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.length_ctrl.SetValue(0.01)
            self.angle_ctrl.SetValue(None)
            self.offset_ctrl.SetValue(None)
            self.bulb_offset_ctrl.SetValue(None)
            self.bulb_length_ctrl.SetValue(0.0)
            self.min_dia_ctrl.SetValue(0.01)
            self.max_dia_ctrl.SetValue(0.01)
            self.flange_height_ctrl.SetValue(0.0)
            self.flange_width_ctrl.SetValue(0.0)

            self.length_ctrl.setEnabled(False)
            self.angle_ctrl.setEnabled(False)
            self.offset_ctrl.setEnabled(False)
            self.bulb_offset_ctrl.setEnabled(False)
            self.bulb_length_ctrl.setEnabled(False)
            self.min_dia_ctrl.setEnabled(False)
            self.max_dia_ctrl.setEnabled(False)
            self.flange_height_ctrl.setEnabled(False)
            self.flange_width_ctrl.setEnabled(False)
        else:
            self.length_ctrl.SetValue(db_obj.length)
            self.angle_ctrl.SetValue(db_obj.angle)
            self.offset_ctrl.SetValue(db_obj.offset)
            self.bulb_offset_ctrl.SetValue(db_obj.bulb_offset)
            self.bulb_length_ctrl.SetValue(db_obj.bulb_length)
            self.min_dia_ctrl.SetValue(db_obj.min_dia)
            self.max_dia_ctrl.SetValue(db_obj.max_dia)

            # both columns are NULL for a branch with no flange
            if db_obj.flange_height is None:
                self.flange_height_ctrl.SetValue(0.0)
            else:
                self.flange_height_ctrl.SetValue(db_obj.flange_height)

            if db_obj.flange_width is None:
                self.flange_width_ctrl.SetValue(0.0)
            else:
                self.flange_width_ctrl.SetValue(db_obj.flange_width)

            self.length_ctrl.setEnabled(True)
            self.angle_ctrl.setEnabled(True)
            self.offset_ctrl.setEnabled(True)
            self.bulb_offset_ctrl.setEnabled(True)
            self.bulb_length_ctrl.setEnabled(True)
            self.min_dia_ctrl.setEnabled(True)
            self.max_dia_ctrl.setEnabled(True)
            self.flange_height_ctrl.setEnabled(True)
            self.flange_width_ctrl.setEnabled(True)

    @_check_types.do
    def _on_length(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the length entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.length = value

    @_check_types.do
    def _on_bulb_length(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the bulb length entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.bulb_length = value

    @_check_types.do
    def _on_min_dia(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the smallest diameter entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.min_dia = value

    @_check_types.do
    def _on_max_dia(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the largest diameter entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.max_dia = value

    @_check_types.do
    def _on_flange_height(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the flange height entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.flange_height = value

    @_check_types.do
    def _on_flange_width(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Save the flange width entered in the editor.

        :param evt: Property change event that holds the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.flange_width = value

    @_check_types.do
    def SetIndex(self, index: int) -> None:
        """
        Label the control with the number of its branch.

        :param index: Number shown after ``'Branch '``.
        :type index: int
        """

        self.SetLabel(f'Branch {index}')

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Build the property fields and connect their signals.

        :param parent: Parent widget.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: TransitionBranch | None = None
        super().__init__(parent, 'Branch')

        self.length_ctrl = _prop_ctrls.FloatProperty(
            self, 'Length',
            min_value=0.01, max_value=999.9, increment=0.01, units='mm')

        self.addWidget(self.length_ctrl)

        # both edit the branch's live Angle / Point, which write themselves
        # back to the database
        self.angle_ctrl = _prop_ctrls.AngleProperty(self, 'Angle', axes='xyz')

        self.addWidget(self.angle_ctrl)

        self.offset_ctrl = _prop_ctrls.PositionProperty(self, 'Offset', axes='xyz')

        self.addWidget(self.offset_ctrl)

        bulb_group = _prop_ctrls.Property(self, f'Bulb', orientation='vertical')

        self.addWidget(bulb_group)

        self.bulb_offset_ctrl = _prop_ctrls.PositionProperty(bulb_group, 'Offset', axes='xy')
        bulb_group.addWidget(self.bulb_offset_ctrl)

        self.bulb_length_ctrl = _prop_ctrls.FloatProperty(
            bulb_group, 'Length',
            min_value=0.00, max_value=999.9, increment=0.01, units='mm')

        bulb_group.addWidget(self.bulb_length_ctrl)

        size_group = _prop_ctrls.Property(bulb_group, 'Diameter', orientation='vertical')

        bulb_group.addWidget(size_group)

        self.min_dia_ctrl = _prop_ctrls.FloatProperty(
            size_group, 'Minimum',
            min_value=0.01, max_value=999.9, increment=0.01, units='mm')

        size_group.addWidget(self.min_dia_ctrl)

        self.max_dia_ctrl = _prop_ctrls.FloatProperty(
            size_group, 'Maximum',
            min_value=0.01, max_value=999.9, increment=0.01, units='mm')

        size_group.addWidget(self.max_dia_ctrl)

        flange_group = _prop_ctrls.Property(self, 'Flange', orientation='vertical')

        self.addWidget(flange_group)

        self.flange_height_ctrl = _prop_ctrls.FloatProperty(
            flange_group, 'Height',
            min_value=0.00, max_value=999.9, increment=0.01, units='mm')

        self.flange_width_ctrl = _prop_ctrls.FloatProperty(
            flange_group, 'Width',
            min_value=0.00, max_value=999.9, increment=0.01, units='mm')

        flange_group.addWidget(self.flange_height_ctrl)
        flange_group.addWidget(self.flange_width_ctrl)

        self.length_ctrl.propertyChanged.connect(self._on_length)
        self.bulb_length_ctrl.propertyChanged.connect(self._on_bulb_length)
        self.min_dia_ctrl.propertyChanged.connect(self._on_min_dia)
        self.max_dia_ctrl.propertyChanged.connect(self._on_max_dia)
        self.flange_height_ctrl.propertyChanged.connect(self._on_flange_height)
        self.flange_width_ctrl.propertyChanged.connect(self._on_flange_width)
