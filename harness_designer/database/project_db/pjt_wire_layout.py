# © 2025-2026 Kevin G. Schlosser

"""
Wire layout markers of a project: the table, the row object and the control.

A wire layout is the draggable handle on a wire waypoint. This module
defines :class:`PJTWireLayoutsTable`, :class:`PJTWireLayout` and
:class:`PJTWireLayoutControl`.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable, Union as _Union

import weakref
from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
from ...geometry import point as _point
from .mixins import (
    PositionPegboardControl,
    Position3DControl,
    Position2DControl,
    Visible3DMixin, Visible2DControl,
    Visible2DMixin, Visible3DControl,
    VisiblePegboardMixin,
    SmoothMixin, SmoothControl
)
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_wire as _pjt_wire
    from . import pjt_point3d as _pjt_point3d
    from . import pjt_point2d as _pjt_point2d
    from . import pjt_point_pegboard as _pjt_point_pegboard
    from ...objects import wire_layout as _wire_layout_obj
    from ... import ui as _ui


class PJTWireLayoutsTable(PJTTableBase):
    """
    The ``pjt_wire_layouts`` table: one row per wire waypoint handle.

    Rows are returned as :class:`PJTWireLayout` objects. The table class also
    owns the one :class:`PJTWireLayoutControl` shared by all layouts.
    """

    __table_name__ = 'pjt_wire_layouts'

    _control: "PJTWireLayoutControl" = None

    @property
    @_check_types.do
    def control(self) -> "PJTWireLayoutControl":
        """
        The editor control shared by every wire layout.

        :returns: The control created by :meth:`start_control`.
        :rtype: :class:`PJTWireLayoutControl`

        :raises RuntimeError: :meth:`start_control` has not been called yet.
        """

        if self._control is None:
            raise RuntimeError('sanity check')

        return self._control

    @classmethod
    @_check_types.do
    def start_control(cls, mainframe: "_ui.MainFrame") -> None:
        """
        Create the shared wire layout editor control, hidden.

        :param mainframe: Main application window, the parent of the control.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        cls._control = PJTWireLayoutControl(mainframe)
        cls._control.hide()

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Check the stored ``pjt_wire_layouts`` table against its schema definition.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import wire_layouts

        return wire_layouts.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_wire_layouts`` table in the database.
        """

        from ..create_database import wire_layouts

        wire_layouts.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the columns of an existing ``pjt_wire_layouts`` table up to date.
        """

        from ..create_database import wire_layouts

        wire_layouts.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTWireLayout"]:
        """
        Iterate over the wire layouts of the project.

        :returns: A generator that yields one :class:`PJTWireLayout` per row.
        :rtype: Iterable[:class:`PJTWireLayout`]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTWireLayout(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTWireLayout":
        """
        Get the wire layout with a given row id.

        :param item: Row id of the layout.
        :type item: int | bytes | str

        :returns: The layout row object.
        :rtype: :class:`PJTWireLayout`

        :raises IndexError: *item* is an id that is not in the table.

        :raises KeyError: *item* is a ``str``; lookup by name is not supported.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTWireLayout or item in self:
                return PJTWireLayout(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, point3d_id: bytes | None = None, point2d_id: bytes | None = None,
               point_pegboard_id: bytes | None = None) -> "PJTWireLayout":
        """
        Create a layout row marking a waypoint in exactly one view.

        Pass whichever one point id the waypoint was placed in (see the exclusivity
        rule on :class:`PJTWireLayout`); the other two columns stay ``NULL``. The new
        row is visible in all views.

        :param point3d_id: 3D waypoint point, when the waypoint was placed in the
                           3D view.
        :type point3d_id: bytes | None

        :param point2d_id: Schematic waypoint point, when the waypoint was placed in
                           the schematic view.
        :type point2d_id: bytes | None

        :param point_pegboard_id: Peg board waypoint point, when the waypoint was
                                  placed in the peg board view.
        :type point_pegboard_id: bytes | None

        :returns: The new layout.
        :rtype: :class:`PJTWireLayout`

        :raises ValueError: Not exactly one of the three ids was given.
        """

        given = [v for v in (point3d_id, point2d_id, point_pegboard_id) if v is not None]
        if len(given) != 1:
            raise ValueError(
                'insert() takes exactly one of point3d_id/point2d_id/point_pegboard_id')

        db_id = PJTTableBase.insert(
            self, point3d_id=point3d_id, point2d_id=point2d_id,
            point_pegboard_id=point_pegboard_id, notes='',
            is_visible2d=1, is_visible3d=1, is_visible_pegboard=1, smooth=None)
        return PJTWireLayout(self, db_id)

    @_check_types.do
    def for_point2d_id(self, point2d_id: bytes) -> _Union["PJTWireLayout", None]:
        """
        Find the layout whose schematic position is a given point.

        The schematic counterpart of :meth:`for_point_pegboard_id`.

        :param point2d_id: The waypoint's own point row id.
        :type point2d_id: bytes

        :returns: The matching layout row, or ``None`` if no row references the
                  point.
        :rtype: :class:`PJTWireLayout` | None
        """

        rows = self.select('id', point2d_id=point2d_id)
        if not rows:
            return None

        return self[rows[0][0]]

    @_check_types.do
    def for_point_pegboard_id(self, point_pegboard_id: bytes) -> _Union["PJTWireLayout", None]:
        """
        Find the layout whose peg board position is a given point.

        Resolves a bare ``pjt_points_pegboard`` waypoint row back to its owning
        layout object. A waypoint has no back-reference of its own (see
        :class:`~harness_designer.database.project_db.pjt_point_pegboard.PJTPointPegboard`),
        so this is the only way to find which draggable object a point belongs to.

        :param point_pegboard_id: The waypoint's own point row id.
        :type point_pegboard_id: bytes

        :returns: The matching layout row, or ``None`` if no row references the
                  point.
        :rtype: :class:`PJTWireLayout` | None
        """

        rows = self.select('id', point_pegboard_id=point_pegboard_id)
        if not rows:
            return None

        return self[rows[0][0]]


@capturable()
class PJTWireLayout(PJTEntryBase, Visible3DMixin, Visible2DMixin, VisiblePegboardMixin, SmoothMixin):
    """
    The handle on one wire waypoint (a row of ``pjt_wire_layouts``).

    Exactly one of :attr:`position3d`, :attr:`position2d` and
    :attr:`position_pegboard` is ever non-``NULL`` per row: a layout is keyed to
    the view its waypoint was placed in, since a wire's waypoint count differs
    per view (e.g. 30 waypoints in 3D, 2 on the peg board, 0 in the schematic,
    see ``PJTWire.waypoints3d`` / ``waypoints2d`` / ``waypoints_pegboard``).

    This deliberately does NOT use ``Position3DMixin``, ``Position2DMixin`` or
    ``PositionPegboardMixin``. Their shared blind "auto-create a default row if
    NULL" getter is wrong here (asking for the wrong view's position must return
    ``None``, not silently create and return a stray point), so all three
    positions are hand-written, with every setter clearing the other two columns
    to enforce the exclusivity.

    Class attributes:

    * is_snap_probe: ``True`` only for
                     :class:`~harness_designer.database.project_db.pseudo_wire_layout.PseudoPJTWireLayout`,
                     an invisible snap probe that must still count as a pick
                     candidate. A real row is always ``False``.
    * is_cable_split_point: ``True`` only for the pseudo marker where a cable
                            conductor's lead meets the trunk
                            (``pseudo_wire_layout.PseudoCableSplitLayout``):
                            drawn, never stored, never picked.
    """

    _table: PJTWireLayoutsTable = None

    # True only for PseudoPJTWireLayout (see pseudo_wire_layout.py) -- an
    # invisible snap probe that must still count as a pick candidate even
    # though it never actually renders. A real row is always False.
    is_snap_probe: bool = False

    # True only for the pseudo marker where a cable conductor's lead meets the trunk (pseudo_wire_layout.PseudoCableSplitLayout):
    # drawn, never stored, never picked.
    is_cable_split_point: bool = False

    _stored_position3d: _Union["_pjt_point3d.PJTPoint3D", None, DefaultStoredValueType] = DefaultStoredValue

    @property
    @_check_types.do
    def position3d(self) -> _point.Point | None:
        """
        This waypoint's 3D position.

        Never creates a point, see the class docstring.

        :returns: The point, or ``None`` if this layout marks a waypoint placed in a
                  different view.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        if self._stored_position3d is DefaultStoredValue:
            point_id = self.position3d_id

            if point_id is None:
                self._stored_position3d = None
            else:
                self._stored_position3d = self._table.db.pjt_points3d_table[point_id]

        if self._stored_position3d is not None:
            if self._obj is not None:
                self._stored_position3d.add_object(self._obj())

            point = self._stored_position3d.point
        else:
            point = None

        return point

    @property
    @dump_property(severity=2)
    @_check_types.do
    def position3d_id(self) -> bytes | None:
        """
        This waypoint's ``pjt_points3d`` row id.

        :returns: The point row id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('point3d_id', id=self._db_id)[0][0]

    @position3d_id.setter
    @_check_types.do
    def position3d_id(self, value: bytes | None) -> None:
        """
        Set the 3D point row of this waypoint.

        ``position2d_id`` and ``position_pegboard_id`` are cleared to ``NULL`` so
        exactly one view stays populated.

        :param value: 3D point row id, or ``None``.
        :type value: bytes | None
        """

        self._stored_position3d = DefaultStoredValue
        self._stored_position2d = None
        self._stored_position_pegboard = None

        self._table.update(self._db_id, point3d_id=value, point2d_id=None, point_pegboard_id=None)
        self._populate('position3d_id')
        self._populate('position2d_id')
        self._populate('position_pegboard_id')

    _stored_position2d: _Union["_pjt_point2d.PJTPoint2D", None, DefaultStoredValueType] = DefaultStoredValue

    @property
    @_check_types.do
    def position2d(self) -> _point.Point | None:
        """
        This waypoint's schematic position.

        Never creates a point, see the class docstring.

        :returns: The point, or ``None`` if this layout marks a waypoint placed in a
                  different view.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        if self._stored_position2d is DefaultStoredValue:
            point_id = self.position2d_id

            if point_id is None:
                self._stored_position2d = None
            else:
                self._stored_position2d = self._table.db.pjt_points2d_table[point_id]

        if self._stored_position2d is not None:
            if self._obj is not None:
                self._stored_position2d.add_object(self._obj())

            point = self._stored_position2d.point
        else:
            point = None

        return point

    @property
    @dump_property(severity=2)
    @_check_types.do
    def position2d_id(self) -> bytes | None:
        """
        This waypoint's ``pjt_points2d`` row id.

        :returns: The point row id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('point2d_id', id=self._db_id)[0][0]

    @position2d_id.setter
    @_check_types.do
    def position2d_id(self, value: bytes | None) -> None:
        """
        Set the schematic point row of this waypoint.

        ``position3d_id`` and ``position_pegboard_id`` are cleared to ``NULL`` so
        exactly one view stays populated.

        :param value: Schematic point row id, or ``None``.
        :type value: bytes | None
        """

        self._stored_position2d = DefaultStoredValue
        self._stored_position3d = None
        self._stored_position_pegboard = None

        self._table.update(self._db_id, point2d_id=value, point3d_id=None, point_pegboard_id=None)
        self._populate('position2d_id')
        self._populate('position3d_id')
        self._populate('position_pegboard_id')

    _stored_position_pegboard: _Union["_pjt_point_pegboard.PJTPointPegboard", None, DefaultStoredValueType] = DefaultStoredValue

    @property
    @_check_types.do
    def position_pegboard(self) -> _point.Point | None:
        """
        This waypoint's peg board position.

        Never creates a point, see the class docstring.

        :returns: The point, or ``None`` if this layout marks a waypoint placed in a
                  different view.
        :rtype: :class:`~harness_designer.geometry.point.Point` | None
        """

        if self._stored_position_pegboard is DefaultStoredValue:
            point_id = self.position_pegboard_id

            if point_id is None:
                self._stored_position_pegboard = None
            else:
                self._stored_position_pegboard = self._table.db.pjt_points_pegboard_table[point_id]

        if self._stored_position_pegboard is not None:
            if self._obj is not None:
                self._stored_position_pegboard.add_object(self._obj())

            point = self._stored_position_pegboard.point
        else:
            point = None

        return point

    @property
    @dump_property(severity=2)
    @_check_types.do
    def position_pegboard_id(self) -> bytes | None:
        """
        This waypoint's ``pjt_points_pegboard`` row id.

        :returns: The point row id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('point_pegboard_id', id=self._db_id)[0][0]

    @position_pegboard_id.setter
    @_check_types.do
    def position_pegboard_id(self, value: bytes | None) -> None:
        """
        Set the peg board point row of this waypoint.

        ``position3d_id`` and ``position2d_id`` are cleared to ``NULL`` so exactly
        one view stays populated.

        :param value: Peg board point row id, or ``None``.
        :type value: bytes | None
        """

        self._stored_position_pegboard = DefaultStoredValue
        self._stored_position3d = None
        self._stored_position2d = None

        self._table.update(self._db_id, point_pegboard_id=value, point3d_id=None, point2d_id=None)
        self._populate('position_pegboard_id')
        self._populate('position3d_id')
        self._populate('position2d_id')

    @_check_types.do
    def get_object(self) -> "_wire_layout_obj.WireLayout":
        """
        Get the live scene object of this layout.

        :returns: The layout object, or ``None`` when none is attached.
        :rtype: :class:`~harness_designer.objects.wire_layout.WireLayout`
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
    def set_object(self, obj: "_wire_layout_obj.WireLayout") -> None:
        """
        Attach the live scene object to this row.

        Only a weak reference is kept. Callbacks registered with
        :meth:`bind_object` are run with the new object.

        :param obj: The layout object, or ``None`` to detach.
        :type obj: :class:`~harness_designer.objects.wire_layout.WireLayout`
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @property
    @dump_property(severity=2)
    @_check_types.do
    def attached_wires(self) -> list["_pjt_wire.PJTWire"]:
        """
        The wire(s) this layout marks a point on.

        Two cases are checked, in the view the layout belongs to:

        * The point is a wire's own true start or stop (a layout placed at an
          endpoint, or a splice's or service loop's cut point, possibly two wires,
          one on each side).
        * Failing that, the point is an interior waypoint in the route of one or
          more wires (``pjt_wire_paths`` rows referencing it): an ordinary bend,
          one of a terminal's own back or cavity routing points (see
          ``objects.terminal.Terminal.add_wire``), or a point several wires share.

        A route can also belong to a cable's conductor, which is not a
        ``pjt_wires`` row; the conductor row is returned for those. The schematic
        draws a conductor whose two leads both end on a terminal or splice as one
        run along a route of its own.

        :returns: The wire rows (or cable conductor rows); empty when the layout has
                  no point or nothing uses it.
        :rtype: list[:class:`~harness_designer.database.project_db.pjt_wire.PJTWire`]
        """

        point3d_id = self.position3d_id
        if point3d_id is not None:
            view = '3d'
            start_col, stop_col = 'start_point3d_id', 'stop_point3d_id'
            point_id = point3d_id
        else:
            point2d_id = self.position2d_id
            if point2d_id is not None:
                view = '2d'
                start_col, stop_col = 'start_point2d_id', 'stop_point2d_id'
                point_id = point2d_id
            else:
                point_pegboard_id = self.position_pegboard_id
                if point_pegboard_id is None:
                    return []

                view = 'pegboard'
                start_col, stop_col = 'start_point_pegboard_id', 'stop_point_pegboard_id'
                point_id = point_pegboard_id

        db_ids = self._table.db.pjt_wires_table.select(
            "id", OR=True, **{start_col: point_id, stop_col: point_id})

        res = [self._table.db.pjt_wires_table[db_id[0]] for db_id in db_ids]
        if res:
            return res

        wire_ids = self._table.db.pjt_wire_paths_table.wire_ids_for_point(view, point_id)

        # A route can belong to a cable's conductor (``pjt_cable_conductors``, which is not a ``pjt_wires`` row): the schematic
        # draws a conductor whose two leads both end on a terminal or splice as one run along a route of its own.
        wires = self._table.db.pjt_wires_table
        conductors = self._table.db.pjt_cable_conductors_table
        found = []

        for wire_id in wire_ids:
            try:
                found.append(wires[wire_id])
            except IndexError:
                found.append(conductors[wire_id])

        return found

    @property
    @dump_property(severity=1)
    @_check_types.do
    def diameter(self) -> float:
        """
        Diameter of this waypoint handle, in millimeters.

        Never a stored column; it is the outside diameter of the first wire in
        :attr:`attached_wires`, since every wire sharing one waypoint marks the same
        physical bend. A layout that is not (yet) attached to any wire falls back to
        ``3.0``, the same default ``objects_pegboard.wire_layout.WireLayout`` and
        ``objects_3d.wire_layout.WireLayout`` use in their own ``__init__``.

        :returns: The diameter in millimeters.
        :rtype: float
        """

        wires = self.attached_wires
        if wires:
            return wires[0].part.od_mm

        return 3.0

    @property
    @_check_types.do
    def table(self) -> PJTWireLayoutsTable:
        """
        The table this layout row belongs to.

        :returns: The wire layouts table.
        :rtype: :class:`PJTWireLayoutsTable`
        """

        return self._table


class PJTWireLayoutControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor for one wire layout.

    The tabs are General, Position and Visible, each filled only when first
    shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`).
    """

    @_check_types.do
    def set_obj(self, db_obj: PJTWireLayout | None) -> None:
        """
        Show a different layout in the control.

        :param db_obj: The layout to edit, or ``None`` to clear the control.
        :type db_obj: :class:`PJTWireLayout` | None
        """

        self._lazy_set_obj(db_obj)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill one tab from the current layout.

        :param index: Index of the tab to fill.
        :type index: int
        """

        page = self.widget(index)
        if page is self._general_page:
            self.smooth_ctrl.set_obj(self.db_obj)
        elif page is self._position_page:
            self.position2d_ctrl.set_obj(self.db_obj)
            self.position3d_ctrl.set_obj(self.db_obj)
            self.position_pegboard_ctrl.set_obj(self.db_obj)
        elif page is self._visible_page:
            self.visible2d_ctrl.set_obj(self.db_obj)
            self.visible3d_ctrl.set_obj(self.db_obj)
        self._tab_loaded[index] = True

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the tabs and their property widgets.

        :param parent: Widget that owns the control.
        :type parent: :class:`~PySide6.QtWidgets.QWidget`
        """

        self.db_obj: PJTWireLayout | None = None

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')
        self.smooth_ctrl = SmoothControl(general_page)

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

        for page in (
            general_page,
            position_page,
            visible_page,
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
