# © 2025-2026 Kevin G. Schlosser

"""
Wire markers placed in a project: the table, the row object and the control.

This is the project side counterpart of the catalog part in
:mod:`harness_designer.database.global_db.wire_marker`. It defines
:class:`PJTWireMarkersTable`, :class:`PJTWireMarker` and
:class:`PJTWireMarkerControl`.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable, Union as _Union

import weakref
from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
from ..global_db import wire_marker as _wire_marker
from .mixins import (
    Position2DMixin, Position2DControl,
    Position3DMixin, Position3DControl,
    PositionPegboardMixin, PositionPegboardControl,
    VisiblePegboardMixin,
    PartMixin,
    Visible3DMixin, Visible3DControl,
    Visible2DMixin, Visible2DControl,
    NameMixin, NameControl,
    NotesMixin, NotesControl,
    SmoothMixin, SmoothControl
)
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_wire as _pjt_wire
    from ...objects import wire_marker as _wire_marker_obj
    from ... import ui as _ui


class PJTWireMarkersTable(PJTTableBase):
    """
    The ``pjt_wire_markers`` table: every wire marker placed in the project.

    Rows are returned as :class:`PJTWireMarker` objects. The table class also
    owns the one :class:`PJTWireMarkerControl` shared by all markers.
    """

    __table_name__ = 'pjt_wire_markers'

    _control: "PJTWireMarkerControl" = None

    @property
    @_check_types.do
    def control(self) -> "PJTWireMarkerControl":
        """
        The editor control shared by every wire marker.

        :returns: The control created by :meth:`start_control`.
        :rtype: :class:`PJTWireMarkerControl`

        :raises RuntimeError: :meth:`start_control` has not been called yet.
        """

        if self._control is None:
            raise RuntimeError('sanity check')

        return self._control

    @classmethod
    @_check_types.do
    def start_control(cls, mainframe: "_ui.MainFrame") -> None:
        """
        Create the shared wire marker editor control, hidden.

        :param mainframe: Main application window, the parent of the control.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        cls._control = PJTWireMarkerControl(mainframe)
        cls._control.hide()

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Check the stored ``pjt_wire_markers`` table against its schema definition.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import wire_markers

        return wire_markers.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_wire_markers`` table in the database.
        """

        from ..create_database import wire_markers

        wire_markers.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the columns of an existing ``pjt_wire_markers`` table up to date.
        """

        from ..create_database import wire_markers

        wire_markers.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTWireMarker"]:
        """
        Iterate over the wire markers of the project.

        :returns: A generator that yields one :class:`PJTWireMarker` per row.
        :rtype: Iterable[:class:`PJTWireMarker`]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTWireMarker(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTWireMarker":
        """
        Get the wire marker with a given row id.

        :param item: Row id of the marker.
        :type item: int | bytes | str

        :returns: The marker row object.
        :rtype: :class:`PJTWireMarker`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a ``str``; lookup by name is not supported.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTWireMarker or item in self:
                return PJTWireMarker(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, point2d_id: bytes, point3d_id: bytes,
               wire_id: bytes, part_id: bytes, label: str) -> "PJTWireMarker":
        """
        Add a wire marker to the project.

        The marker starts with an empty name and notes, no peg board point and
        visible in all views.

        :param point2d_id: Schematic point row of the marker.
        :type point2d_id: bytes

        :param point3d_id: 3D point row of the marker.
        :type point3d_id: bytes

        :param wire_id: Wire the marker is on.
        :type wire_id: bytes

        :param part_id: Catalog wire marker part.
        :type part_id: bytes

        :param label: Text printed on the marker.
        :type label: str

        :returns: The new marker.
        :rtype: :class:`PJTWireMarker`
        """

        db_id = PJTTableBase.insert(
            self, point2d_id=point2d_id, point3d_id=point3d_id,
            wire_id=wire_id, part_id=part_id, label=label, point_pegboard_id=None,
            name='', notes='', is_visible2d=1, is_visible3d=1, is_visible_pegboard=1, smooth=None)

        return PJTWireMarker(self, db_id)


@capturable()
class PJTWireMarker(PJTEntryBase, Position2DMixin, Position3DMixin, PositionPegboardMixin,
                    VisiblePegboardMixin, PartMixin,
                    Visible3DMixin, Visible2DMixin, NameMixin, NotesMixin, SmoothMixin):
    """
    One wire marker placed on a wire (a row of ``pjt_wire_markers``).

    It has a position in each view, the catalog part it is made from, the wire it
    is on and a label.
    """

    _table: PJTWireMarkersTable = None

    @_check_types.do
    def get_object(self) -> _Union["_wire_marker_obj.WireMarker", None]:
        """
        Get the live scene object of this marker.

        :returns: The marker object, or ``None`` when none is attached.
        :rtype: :class:`~harness_designer.objects.wire_marker.WireMarker` | None
        """

        if self._obj is not None:
            return self._obj()

        return self._obj

    @_check_types.do
    def __release_obj_ref(self, _: weakref.ref) -> None:
        """
        Forget the scene object once it has been garbage collected.

        :param _: The dead weak reference, unused.
        :type _: :class:`weakref.ref`
        """

        self._obj = None

    @_check_types.do
    def set_object(self, obj: "_wire_marker_obj.WireMarker") -> None:
        """
        Attach the live scene object to this row.

        Only a weak reference is kept. Callbacks registered with
        :meth:`bind_object` are run with the new object.

        :param obj: The marker object, or ``None`` to detach.
        :type obj: :class:`~harness_designer.objects.wire_marker.WireMarker`
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @property
    @_check_types.do
    def table(self) -> PJTWireMarkersTable:
        """
        The table this marker row belongs to.

        :returns: The wire markers table.
        :rtype: :class:`PJTWireMarkersTable`
        """

        return self._table

    @property
    @dump_property(severity=2)
    @_check_types.do
    def wire(self) -> "_pjt_wire.PJTWire":
        """
        The wire this marker is on.

        When the marker has a scene object and the wire row has none, the marker's
        object is registered with the wire row.

        :returns: The wire row.
        :rtype: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`
        """

        wire = self._table.db.pjt_wires_table[self.wire_id]

        if self._obj is not None and wire.get_object() is None:
            wire.add_object(self._obj())

        return wire

    @property
    @_check_types.do
    def wire_id(self) -> bytes:
        """
        Row id of the wire this marker is on.

        :returns: The ``wire_id`` column.
        :rtype: bytes
        """

        return self._table.select('wire_id', id=self._db_id)[0][0]

    @wire_id.setter
    @_check_types.do
    def wire_id(self, value: bytes) -> None:
        """
        Move the marker to another wire.

        :param value: Wire row id.
        :type value: bytes
        """

        self._table.update(self._db_id, wire_id=value)
        self._populate('wire_id')

    _stored_part: _wire_marker.WireMarker | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def part(self) -> _wire_marker.WireMarker:
        """
        The catalog part of the marker.

        The part is cached, and the marker's scene object, when there is one, is
        registered with it.

        :returns: The part, or ``None`` when the marker has no part id.
        :rtype: :class:`~harness_designer.database.global_db.wire_marker.WireMarker` | None
        """

        if self._stored_part is DefaultStoredValue:
            part_id = self.part_id
            if part_id is None:
                self._stored_part = None
            else:
                self._stored_part = self._table.db.global_db.wire_markers_table[part_id]

        if self._stored_part is not None:
            if self._obj is not None:
                self._stored_part.add_object(self._obj())

        return self._stored_part

    @property
    @dump_property(severity=2)
    @_check_types.do
    def label(self) -> str:
        """
        The text on the marker.

        :returns: The ``label`` column.
        :rtype: str
        """

        return self._table.select('label', id=self._db_id)[0][0]

    @label.setter
    @_check_types.do
    def label(self, value: str) -> None:
        """
        Set the text on the marker.

        :param value: The new text.
        :type value: str
        """

        self._table.update(self._db_id, label=value)
        self._populate('label')


class PJTWireMarkerControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor for one wire marker.

    The tabs are General, Position, Visible and Part, each filled only when first
    shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`).
    """

    @_check_types.do
    def set_obj(self, db_obj: PJTWireMarker | None) -> None:
        """
        Show a different marker in the control.

        :param db_obj: The marker to edit, or ``None`` to clear the control.
        :type db_obj: :class:`PJTWireMarker` | None
        """

        self._lazy_set_obj(db_obj)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill one tab from the current marker.

        :param index: Index of the tab to fill.
        :type index: int
        """

        page = self.widget(index)
        if page is self._general_page:
            self.name_ctrl.set_obj(self.db_obj)
            self.note_ctrl.set_obj(self.db_obj)
            self.smooth_ctrl.set_obj(self.db_obj)
        elif page is self._position_page:
            self.position2d_ctrl.set_obj(self.db_obj)
            self.position3d_ctrl.set_obj(self.db_obj)
            self.position_pegboard_ctrl.set_obj(self.db_obj)
        elif page is self._visible_page:
            self.visible2d_ctrl.set_obj(self.db_obj)
            self.visible3d_ctrl.set_obj(self.db_obj)
        elif page is self._part_page:
            self.wire_marker_ctrl.set_obj(None if self.db_obj is None else self.db_obj.part)
        self._tab_loaded[index] = True

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the tabs and their property widgets.

        :param parent: Widget that owns the control.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: PJTWireMarker | None = None

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')
        self.name_ctrl = NameControl(general_page)
        self.note_ctrl = NotesControl(general_page)
        self.smooth_ctrl = SmoothControl(general_page)

        general_page.addWidget(self.name_ctrl)
        general_page.addWidget(self.note_ctrl)
        general_page.addWidget(self.smooth_ctrl)

        self._position_page = position_page = _prop_ctrls.Category(self, 'Position')
        self.position2d_ctrl = Position2DControl(position_page)
        self.position3d_ctrl = Position3DControl(position_page)
        self.position_pegboard_ctrl = PositionPegboardControl(position_page)

        position_page.addWidget(self.position2d_ctrl)
        position_page.addWidget(self.position3d_ctrl)
        position_page.addWidget(self.position_pegboard_ctrl)

        self._visible_page = visible_page = _prop_ctrls.Category(self, 'Visible')
        self.visible2d_ctrl = Visible2DControl(visible_page)
        self.visible3d_ctrl = Visible3DControl(visible_page)

        visible_page.addWidget(self.visible2d_ctrl)
        visible_page.addWidget(self.visible3d_ctrl)

        self._part_page = part_page = _prop_ctrls.Category(self, 'Part')
        self.wire_marker_ctrl = _wire_marker.WireMarkerControl(part_page)

        part_page.addWidget(self.wire_marker_ctrl)

        for page in (
            general_page,
            position_page,
            visible_page,
            part_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
