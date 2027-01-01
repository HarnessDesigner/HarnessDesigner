# © 2025-2026 Kevin G. Schlosser

"""
Database layer for bundle layouts, the draggable points on a bundle.

:class:`PJTBundleLayoutsTable` wraps ``pjt_bundle_layouts``,
:class:`PJTBundleLayout` is one layout (a waypoint of a bundle in the 3D view or
on the peg board) and :class:`PJTBundleLayoutControl` is its property editor.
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
    Visible3DMixin, Visible3DControl,
    VisiblePegboardMixin,
    NotesMixin, NotesControl,
    SmoothMixin, SmoothControl
)
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_bundle as _pjt_bundle
    from . import pjt_point3d as _pjt_point3d
    from . import pjt_point_pegboard as _pjt_point_pegboard

    from ...objects import bundle_layout as _bundle_layout_obj
    from ... import ui as _ui


class PJTBundleLayoutsTable(PJTTableBase):
    """
    The ``pjt_bundle_layouts`` table: the bundle layouts of the open project.
    """

    __table_name__ = 'pjt_bundle_layouts'

    _control: "PJTBundleLayoutControl" = None

    @property
    @_check_types.do
    def control(self) -> "PJTBundleLayoutControl":
        """
        The property editor shared by every bundle layout row.

        :returns: The editor made by :meth:`start_control`.
        :rtype: :class:`PJTBundleLayoutControl`

        :raises RuntimeError: :meth:`start_control` has not been called.
        """

        if self._control is None:
            raise RuntimeError('sanity check')

        return self._control

    @classmethod
    @_check_types.do
    def start_control(cls, mainframe: "_ui.MainFrame") -> None:
        """
        Create the hidden property editor for bundle layout rows.

        :param mainframe: The main window, used as the editor's parent.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        cls._control = PJTBundleLayoutControl(mainframe)
        cls._control.hide()

    @_check_types.do
    def get_from_position3d_id(self, position3d_id: bytes) -> "PJTBundleLayout":
        """
        Return the bundle layout placed at a 3D point.

        :param position3d_id: Row id of the 3D point.
        :type position3d_id: bytes

        :returns: The first layout using that point, or ``None``.
        :rtype: :class:`PJTBundleLayout` | None
        """

        rows = self.select('id', point3d_id=position3d_id)
        if rows:
            return self[rows[0][0]]

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``pjt_bundle_layouts`` table lacks any field of its schema.

        :returns: ``True`` when the table has to be updated.
        :rtype: bool
        """

        from ..create_database import bundle_cover_layouts

        return bundle_cover_layouts.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_bundle_layouts`` table.
        """

        from ..create_database import bundle_cover_layouts

        bundle_cover_layouts.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the missing fields to the ``pjt_bundle_layouts`` table.
        """

        from ..create_database import bundle_cover_layouts

        bundle_cover_layouts.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTBundleLayout"]:
        """
        Iterate over the project's bundle layouts.

        :returns: A generator that yields one :class:`PJTBundleLayout` per row.
        :rtype: Iterable[PJTBundleLayout]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTBundleLayout(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTBundleLayout":
        """
        Return the bundle layout with a given row id.

        :param item: Row id.
        :type item: int | bytes | str

        :returns: The row.
        :rtype: :class:`PJTBundleLayout`

        :raises IndexError: There is no row with that id.

        :raises KeyError: ``item`` is a string.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTBundleLayout or item in self:
                return PJTBundleLayout(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, point3d_id: bytes | None = None,
               point_pegboard_id: bytes | None = None) -> "PJTBundleLayout":
        """
        Create a bundle-layout row marking a waypoint in exactly one view.

        Pass whichever one point id the waypoint was placed in (see the exclusivity
        rule on :class:`PJTBundleLayout`); the other stays ``NULL``. Mirrors
        ``PJTWireLayoutsTable.insert`` exactly, with no ``diameter`` parameter since a
        bundle layout's diameter is never a stored column, always derived from its
        attached bundle (see :attr:`PJTBundleLayout.diameter`).

        :param point3d_id: Row id of the 3D waypoint point, when this waypoint was
                           placed in the 3D view.
        :type point3d_id: bytes | None

        :param point_pegboard_id: Row id of the peg-board waypoint point, when this
                                  waypoint was placed in the peg-board view.
        :type point_pegboard_id: bytes | None

        :returns: The new row.
        :rtype: :class:`PJTBundleLayout`

        :raises ValueError: Not exactly one point id was given.
        """

        if (point3d_id is None) == (point_pegboard_id is None):
            raise ValueError(
                'insert() takes exactly one of point3d_id/point_pegboard_id')

        db_id = PJTTableBase.insert(
            self, point3d_id=point3d_id, point_pegboard_id=point_pegboard_id,
            notes='', is_visible3d=1, is_visible_pegboard=1, smooth=None)

        return PJTBundleLayout(self, db_id)

    @_check_types.do
    def for_point_pegboard_id(self, point_pegboard_id: bytes) -> _Union["PJTBundleLayout", None]:
        """
        Return the bundle layout whose peg-board position is a given point.

        See ``PJTWireLayoutsTable.for_point_pegboard_id``, which has the same purpose
        and shape; this mirrors it for bundles.

        :param point_pegboard_id: The waypoint's peg-board point row id.
        :type point_pegboard_id: bytes

        :returns: The matching layout row, or ``None``.
        :rtype: PJTBundleLayout | None
        """

        rows = self.select('id', point_pegboard_id=point_pegboard_id)
        if not rows:
            return None

        return self[rows[0][0]]


@capturable()
class PJTBundleLayout(PJTEntryBase, Visible3DMixin, VisiblePegboardMixin, NotesMixin, SmoothMixin):
    """
    One draggable point on a bundle, in the 3D view or on the peg board.

    Exactly one of :attr:`position3d`/:attr:`position_pegboard` is ever
    non-``NULL`` per row (there is no schematic variant, since bundles are never
    shown in the schematic view). This mirrors ``PJTWireLayout``'s own exclusive
    position handling exactly; see that class's docstring for the full rationale.
    Deliberately does NOT use ``Position3DMixin``/``PositionPegboardMixin``: both
    positions are hand-written here instead, with each setter clearing the other
    column to enforce the exclusivity.
    """

    _table: PJTBundleLayoutsTable = None

    _stored_position3d: _Union["_pjt_point3d.PJTPoint3D", None, DefaultStoredValueType] = DefaultStoredValue

    @property
    @_check_types.do
    def position3d(self) -> _point.Point | None:
        """
        This waypoint's 3D position. Never auto-creates a point.

        :returns: The point, or ``None`` if this layout marks a waypoint placed in the
                  peg-board view instead.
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
        This waypoint's ``pjt_points3d`` row id. Never auto-creates a point.

        :returns: The id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('point3d_id', id=self._db_id)[0][0]

    @position3d_id.setter
    @_check_types.do
    def position3d_id(self, value: bytes | None) -> None:
        """
        Set this waypoint's 3D point row id.

        ``point_pegboard_id`` is cleared to ``NULL`` so exactly one view stays
        populated.

        :param value: The 3D point row id.
        :type value: bytes | None
        """

        self._stored_position3d = DefaultStoredValue
        self._stored_position_pegboard = None

        self._table.update(self._db_id, point3d_id=value, point_pegboard_id=None)
        self._populate('position3d_id')
        self._populate('position_pegboard_id')

    _stored_position_pegboard: _Union["_pjt_point_pegboard.PJTPointPegboard", None, DefaultStoredValueType] = DefaultStoredValue

    @property
    @_check_types.do
    def position_pegboard(self) -> _point.Point | None:
        """
        This waypoint's peg-board position. Never auto-creates a point.

        :returns: The point, or ``None`` if this layout marks a waypoint placed in the
                  3D view instead.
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
        This waypoint's ``pjt_points_pegboard`` row id. Never auto-creates a point.

        :returns: The id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('point_pegboard_id', id=self._db_id)[0][0]

    @position_pegboard_id.setter
    @_check_types.do
    def position_pegboard_id(self, value: bytes | None) -> None:
        """
        Set this waypoint's peg-board point row id.

        ``point3d_id`` is cleared to ``NULL`` so exactly one view stays populated.

        :param value: The peg-board point row id.
        :type value: bytes | None
        """

        self._stored_position_pegboard = DefaultStoredValue
        self._stored_position3d = None

        self._table.update(self._db_id, point_pegboard_id=value, point3d_id=None)
        self._populate('position_pegboard_id')
        self._populate('position3d_id')

    @_check_types.do
    def get_object(self) -> "_bundle_layout_obj.BundleLayout":
        """
        Return the live scene object of this bundle layout.

        :returns: The object, or ``None`` when none is bound.
        :rtype: :class:`~harness_designer.objects.bundle_layout.BundleLayout` | None
        """

        if self._obj is not None:
            return self._obj()

        return self._obj

    @_check_types.do
    def __release_obj_ref(self, _: weakref.ref) -> None:
        """
        Forget the scene object once it has been collected.

        :param _: The dead weak reference. Unused.
        :type _: weakref.ref
        """

        self._obj = None

    @_check_types.do
    def set_object(self, obj: "_bundle_layout_obj.BundleLayout") -> None:
        """
        Bind the live scene object, keeping only a weak reference to it.

        Binding an object also runs the callbacks waiting on
        :meth:`~harness_designer.database.project_db.pjt_bases.PJTEntryBase.bind_object`.

        :param obj: The scene object, or ``None`` to unbind.
        :type obj: :class:`~harness_designer.objects.bundle_layout.BundleLayout` | None
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @property
    @dump_property(severity=2)
    @_check_types.do
    def attached_bundles(self) -> list["_pjt_bundle.PJTBundle"]:
        """
        Every bundle whose true start or stop lands on this layout's point.

        Falls back to the bundles whose own waypoint list (``pjt_bundle_paths``)
        contains the point when no start/stop match is found, i.e. the layout sits on
        an interior waypoint rather than a bundle's true endpoint, mirroring
        ``PJTWireLayout.attached_wires``.

        :returns: Bundles attached at this layout's position.
        :rtype: list[PJTBundle]
        """

        point3d_id = self.position3d_id
        if point3d_id is not None:
            view = '3d'
            start_col, stop_col = 'start_point3d_id', 'stop_point3d_id'
            point_id = point3d_id
        else:
            point_pegboard_id = self.position_pegboard_id
            if point_pegboard_id is None:
                return []

            view = 'pegboard'
            start_col, stop_col = 'start_point_pegboard_id', 'stop_point_pegboard_id'
            point_id = point_pegboard_id

        db_ids = self._table.db.pjt_bundles_table.select(
            "id", OR=True, **{start_col: point_id, stop_col: point_id})

        res = [self._table.db.pjt_bundles_table[db_id[0]] for db_id in db_ids]
        if res:
            return res

        bundle_ids = self._table.db.pjt_bundle_paths_table.bundle_ids_for_point(view, point_id)

        return [self._table.db.pjt_bundles_table[bundle_id] for bundle_id in bundle_ids]

    @property
    @_check_types.do
    def table(self) -> PJTBundleLayoutsTable:
        """
        The table this row belongs to.

        :returns: The table.
        :rtype: :class:`PJTBundleLayoutsTable`
        """

        return self._table
    
    @property
    @dump_property(severity=1)
    @_check_types.do
    def diameter(self) -> float:
        """
        This layout's diameter: that of the transition branch whose point it is on,
        else derived from the bundle it is attached to.

        It is never a stored column (there is no ``diameter`` column on
        ``pjt_bundle_layouts``). Off a branch, the last of :attr:`attached_bundles` is used: the
        diameter of its live 3D object when there is one, else its outermost
        concentric layer's diameter (mirroring ``PJTWireLayout.diameter``'s own
        reasoning for wires), else its part's minimum diameter. A layout that isn't
        (yet) attached to any bundle gets a bare default of 3.0, mirroring the fallback
        ``objects_pegboard.bundle_layout.BundleLayout`` and
        ``objects_3d.bundle_layout.BundleLayout`` use inline in their own
        ``__init__``.

        :returns: The diameter in millimetres.
        :rtype: float
        """

        # on a transition branch's point the layout is the branch's size
        point3d_id = self.position3d_id
        if point3d_id is not None:
            column, point_id = 'point3d_id', point3d_id
        else:
            column, point_id = 'point_pegboard_id', self.position_pegboard_id

        rows = self._table.db.pjt_transition_branches_table.select('diameter', **{column: point_id})
        if rows:
            return rows[0][0]

        bundles = self.attached_bundles
        if bundles:
            bundle = bundles[-1]
            bundle_obj = bundle.get_object()
            if bundle_obj is not None:
                return bundle_obj.obj3d._diameter  # NOQA

            concentric = bundle.concentric
            layers = concentric.layers if concentric is not None else []
            if layers:
                return layers[-1].diameter

            return bundle.part.min_dia

        return 3.0


class PJTBundleLayoutControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor of a bundle layout.

    The pages are General (notes, smoothing, read-only diameter),
    Visible and Position (3D and peg board). A page is filled in only when it is shown.
    """

    @_check_types.do
    def set_obj(self, db_obj: PJTBundleLayout | None) -> None:
        """
        Point the editor at a bundle layout row, or clear it.

        :param db_obj: The row to edit, or ``None``.
        :type db_obj: :class:`PJTBundleLayout` | None
        """

        self._lazy_set_obj(db_obj)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill the controls of one page from the current row.

        :param index: Index of the page to load.
        :type index: int
        """

        page = self.widget(index)
        if page is self._general_page:
            self.notes_ctrl.set_obj(self.db_obj)
            self.smooth_ctrl.set_obj(self.db_obj)
            if self.db_obj is None:
                self.diameter_ctrl.SetValue('')
            else:
                self.diameter_ctrl.SetValue(str(self.db_obj.diameter))
        elif page is self._visible_page:
            self.visible_ctrl.set_obj(self.db_obj)
        elif page is self._position_page:
            self.position_ctrl.set_obj(self.db_obj)
            self.position_pegboard_ctrl.set_obj(self.db_obj)
        self._tab_loaded[index] = True

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the editor pages and their controls.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget
        """

        self.db_obj: PJTBundleLayout | None = None
        super().__init__(parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')
        self.notes_ctrl = NotesControl(general_page)
        self.smooth_ctrl = SmoothControl(general_page)

        self.diameter_ctrl = _prop_ctrls.StringProperty(general_page, 'Diameter', read_only=True)

        general_page.addWidget(self.notes_ctrl)
        general_page.addWidget(self.smooth_ctrl)
        general_page.addWidget(self.diameter_ctrl)

        self._position_page = position_page = _prop_ctrls.Category(self, 'Position')
        self.position_ctrl = Position3DControl(position_page)
        self.position_pegboard_ctrl = PositionPegboardControl(position_page)

        position_page.addWidget(self.position_ctrl)

        position_page.addWidget(self.position_pegboard_ctrl)

        self._visible_page = visible_page = _prop_ctrls.Category(self, 'Visible')
        self.visible_ctrl = Visible3DControl(visible_page)

        visible_page.addWidget(self.visible_ctrl)

        for page in (
            general_page,
            visible_page,
            position_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
