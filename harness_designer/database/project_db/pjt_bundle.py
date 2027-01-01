# © 2025-2026 Kevin G. Schlosser

"""
Database layer for the bundles placed in a project.

:class:`PJTBundlesTable` wraps ``pjt_bundles``, :class:`PJTBundle` is one placed
bundle (a covered run of wires between two points) and
:class:`PJTBundleControl` is its property editor.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable, Union as _Union

import weakref
from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from ..global_db import bundle_cover as _bundle_cover
from ...geometry import line as _line
from ...geometry import point as _point
from . import circuit_solver as _circuit_solver
from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
from .mixins import (
    PartMixin,
    StartStopPosition3DMixin, StartStopPosition3DControl,
    StartStopPositionPegboardMixin, StartStopPositionPegboardControl,
    Visible3DMixin, Visible3DControl,
    VisiblePegboardMixin,
    NameMixin, NameControl,
    NotesMixin, NotesControl,
    SmoothMixin, SmoothControl,
    TablePositionPegMixin,
    TableHiddenMixin
)
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_concentric as _pjt_concentric
    from . import pjt_bundle_layout as _pjt_bundle_layout
    from . import pjt_wire as _pjt_wire
    from . import pjt_cable as _pjt_cable
    from . import pjt_point3d as _pjt_point3d
    from . import pjt_point_pegboard as _pjt_point_pegboard

    from ...objects import bundle as _bundle_obj
    from ... import ui as _ui


class PJTBundlesTable(PJTTableBase):
    """
    The ``pjt_bundles`` table: the placed bundles of the open project.
    """

    __table_name__ = 'pjt_bundles'

    _control: "PJTBundleControl" = None

    @property
    @_check_types.do
    def control(self) -> "PJTBundleControl":
        """
        The property editor shared by every bundle row.

        :returns: The editor made by :meth:`start_control`.
        :rtype: :class:`PJTBundleControl`

        :raises RuntimeError: :meth:`start_control` has not been called.
        """

        if self._control is None:
            raise RuntimeError('sanity check')

        return self._control

    @classmethod
    @_check_types.do
    def start_control(cls, mainframe: "_ui.MainFrame") -> None:
        """
        Create the hidden property editor for bundle rows.

        :param mainframe: The main window, used as the editor's parent.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        cls._control = PJTBundleControl(mainframe)
        cls._control.hide()

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``pjt_bundles`` table lacks any field of its schema.

        :returns: ``True`` when the table has to be updated.
        :rtype: bool
        """

        from ..create_database import bundle_covers

        return bundle_covers.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_bundles`` table.
        """

        from ..create_database import bundle_covers

        bundle_covers.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the missing fields to the ``pjt_bundles`` table.
        """

        from ..create_database import bundle_covers

        bundle_covers.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTBundle"]:
        """
        Iterate over the project's bundles.

        :returns: A generator that yields one :class:`PJTBundle` per row.
        :rtype: Iterable[PJTBundle]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTBundle(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTBundle":
        """
        Return the bundle with a given row id.

        :param item: Row id.
        :type item: int | bytes | str

        :returns: The row.
        :rtype: :class:`PJTBundle`

        :raises IndexError: There is no row with that id.

        :raises KeyError: ``item`` is a string.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTBundle or item in self:
                return PJTBundle(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(
        self, part_id: bytes, name: str, start_point3d_id: bytes, stop_point3d_id: bytes
    ) -> "PJTBundle":
        """
        Add a bundle between two 3D points, with its peg-board data table.

        The peg-board points are created for the new row, and a floating wire table is
        added for it midway between them.

        :param part_id: Bundle cover part.
        :type part_id: bytes

        :param name: Name of the bundle.
        :type name: str

        :param start_point3d_id: The bundle's own start point (``pjt_points3d`` row id).
                                 ``pjt_bundles.start_point3d_id`` is ``NOT NULL`` with
                                 no default, so it must be supplied at insert time (a
                                 fresh placeholder point works fine; callers reassign
                                 it later via ``start_position3d_id`` as placement or
                                 merge progresses).
        :type start_point3d_id: bytes

        :param stop_point3d_id: The same for the bundle's own stop point.
        :type stop_point3d_id: bytes

        :returns: The new row.
        :rtype: :class:`PJTBundle`
        """

        db_id = PJTTableBase.insert(
            self, part_id=part_id, name=name,
            start_point3d_id=start_point3d_id, stop_point3d_id=stop_point3d_id,
            start_point_pegboard_id=None, stop_point_pegboard_id=None,
            notes='', is_visible3d=1, is_visible_pegboard=1, smooth=None,
            table_point_peg_id=None, table_hidden=0)

        db_obj = PJTBundle(self, db_id)

        # See PJTHousingsTable.insert's own comment -- same wiring, every
        # anchor type that can own a peg-board data-table overlay gets
        # its own row created right here. A bundle has no single
        # position_pegboard of its own (StartStopPositionPegboardMixin,
        # not PositionPegboardMixin -- it runs between two points, not
        # one), so the placeholder position is the midpoint of its own
        # just-lazily-created start/stop peg-board points instead.
        from . import pjt_pegboard_table as _pjt_pegboard_table

        start = db_obj.start_position_pegboard
        stop = db_obj.stop_position_pegboard
        mid_x = (start.x + stop.x) / 2.0
        mid_z = (start.z + stop.z) / 2.0

        table_point_id = db_obj.table_position_peg_id
        self.db.pjt_pegboard_tables_table.insert(
            table_point_id, _point.Point(mid_x, 0.0, mid_z),
            _pjt_pegboard_table.DEFAULT_TABLE_WIDTH, _pjt_pegboard_table.DEFAULT_TABLE_HEIGHT)

        return db_obj


@capturable()
class PJTBundle(PJTEntryBase, PartMixin, StartStopPosition3DMixin,
                StartStopPositionPegboardMixin,
                Visible3DMixin, VisiblePegboardMixin, NameMixin, NotesMixin, SmoothMixin,
                TablePositionPegMixin, TableHiddenMixin):
    """
    One bundle placed in a project.

    It has a start and a stop point in the 3D view and on the peg board, interior
    waypoints kept in ``pjt_bundle_paths``, a bundle cover part and an optional
    floating peg-board wire table. Bundles are not shown in the schematic.
    """

    _table: PJTBundlesTable = None

    @property
    @dump_property(severity=2)
    @_check_types.do
    def diameter(self) -> float:
        """
        This bundle's own effective diameter, computed fresh on every access.

        It is never a stored column, and never cached: there is no single moment that
        could invalidate a cache (a wire added or removed, a concentric repack, or an
        attached transition branch's own catalog part changing could all move this
        number, and none of them notify this row).

        It was a stub before 2026-10-01 (the getter actually returned a
        ``pjt_concentrics`` row id, mislabeled as a diameter, and the setter was an
        unfinished TODO that wrote nothing at all; see ``BUNDLE_PLACEMENT.md`` section
        8/4c and ``objects.bom.build_bundle_cut_sheet``'s own workaround, now stale).
        It delegates to ``handlers.bundle_diameter.effective_diameter``; see that
        module's docstring for the real rule (the larger of what this bundle's own
        wires need and any attached transition branch's own catalog minimum, growing
        that branch's own ``diameter`` to match when the wires need more room than its
        minimum allows). Read-only: the old setter never did anything real, and there
        is no longer a single stored value here to set. Change the bundle's own wires
        or attached branch instead, and this follows automatically.

        :returns: The diameter in millimetres.
        :rtype: float
        """

        from ...handlers import bundle_diameter as _bundle_diameter

        return _bundle_diameter.effective_diameter(self)

    @_check_types.do
    def get_object(self) -> "_bundle_obj.Bundle":
        """
        Return the live scene object of this bundle.

        :returns: The object, or ``None`` when none is bound.
        :rtype: :class:`~harness_designer.objects.bundle.Bundle` | None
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
    def set_object(self, obj: "_bundle_obj.Bundle") -> None:
        """
        Bind the live scene object, keeping only a weak reference to it.

        Binding an object also runs the callbacks waiting on
        :meth:`~harness_designer.database.project_db.pjt_bases.PJTEntryBase.bind_object`.

        :param obj: The scene object, or ``None`` to unbind.
        :type obj: :class:`~harness_designer.objects.bundle.Bundle` | None
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @_check_types.do
    def delete(self) -> None:
        """
        Delete this bundle row, the layouts on its interior waypoints and those on a
        transition branch it was the only cover of.

        The waypoint point rows themselves are left alone, deliberately, not an
        oversight; see ``PJTWire.delete``'s own docstring for why (a waypoint point
        isn't necessarily owned exclusively by this bundle, so the same
        shared-anchor-point-reused-as-a-waypoint hazard applies here).

        Its cable-stack layout (``PJTConcentric.delete``) goes with it, unless a
        transition branch owns it too, and the bundle tag comes off every wire and
        cable route row. The wires and cables stay placed.

        This bundle's own waypoint list rows (``pjt_bundle_paths``) are deleted too, in
        every view. There is no cascade delete to rely on for the bundle layout
        markers, so those are cleaned up here explicitly (through the live object when
        there is one). The start and stop points themselves are never touched: they're
        owned by whatever transition or other bundle the endpoint is attached to, not
        by this bundle.

        Also cascades to this bundle's own peg-board data-table overlay row, if it has
        one (Phase 4 of the point-safety-check rollout, 2026-09-02, see TODO.md and
        ``TablePositionPegMixin.delete_table_overlay``'s own docstring).
        """

        layouts_table = self._table.db.pjt_bundle_layouts_table

        for point in self.waypoints3d:
            for row in layouts_table.select('id', point3d_id=point.db_id):
                layout_db = layouts_table[row[0]]
                layout_obj = layout_db.get_object()
                if layout_obj is not None:
                    layout_obj.delete()
                else:
                    layout_db.delete()

        for point in self.waypoints_pegboard:
            for row in layouts_table.select('id', point_pegboard_id=point.db_id):
                layout_db = layouts_table[row[0]]
                layout_obj = layout_db.get_object()
                if layout_obj is not None:
                    layout_obj.delete()
                else:
                    layout_db.delete()

        self._table.db.pjt_bundle_paths_table.delete_for_bundle(self.db_id)

        db = self._table.db

        # the cables stay placed; only their being in this bundle goes
        for row in db.pjt_bundle_cables_table.for_bundle(self.db_id):
            row.delete()

        concentrics = db.pjt_concentrics_table

        for row in concentrics.select('id', bundle_id=self.db_id):
            concentric = concentrics[row[0]]

            # one a transition branch owns too stays, as the branch's
            if concentric.transition_branch_id is None:
                concentric.delete()
            else:
                concentric.bundle_id = None

        # a branch this was the only cover on loses the layouts at its point
        branches = db.pjt_transition_branches_table

        for point_id in (self.start_position3d_id, self.stop_position3d_id):
            ending = self._table.select('id', OR=True, start_point3d_id=point_id, stop_point3d_id=point_id)
            if any(row[0] != self.db_id for row in ending):
                continue

            for row in branches.select('id', point3d_id=point_id):
                branches[row[0]].delete_layouts()

        # wires and cables keep their routes; they just no longer run through a bundle there
        for paths in (db.pjt_wire_paths_table, db.pjt_cable_paths_table):
            for path in paths.for_bundle(self.db_id):
                path.bundle_id = None

        self.delete_table_overlay()

        super().delete()

    @property
    @_check_types.do
    def waypoints3d(self) -> list["_pjt_point3d.PJTPoint3D"]:
        """
        Every interior 3D waypoint on this bundle, in chain order.

        Start and stop themselves are not included, see ``start_position3d`` and
        ``stop_position3d``.

        :returns: The 3D point rows.
        :rtype: list[PJTPoint3D]
        """

        points_table = self._table.db.pjt_points3d_table
        point_ids = self._table.db.pjt_bundle_paths_table.point_ids(self.db_id, '3d')

        return [points_table[point_id] for point_id in point_ids]

    @property
    @_check_types.do
    def waypoints_pegboard(self) -> list["_pjt_point_pegboard.PJTPointPegboard"]:
        """
        Every interior peg-board waypoint on this bundle, in chain order.

        Start and stop themselves are not included, see ``start_position_pegboard`` and
        ``stop_position_pegboard``. No schematic equivalent exists: bundles are never
        shown in the schematic view.

        :returns: The peg-board point rows.
        :rtype: list[PJTPointPegboard]
        """

        points_table = self._table.db.pjt_points_pegboard_table
        point_ids = self._table.db.pjt_bundle_paths_table.point_ids(self.db_id, 'pegboard')

        return [points_table[point_id] for point_id in point_ids]

    @property
    @_check_types.do
    def position_pegboard(self) -> "_point.Point":
        """
        A single peg-board position for readers that only know single-position anchors.

        Currently that is only ``objects_pegboard.table.Table.__init__``, for its
        connector line to this bundle's own floating wire table. A bundle has no single
        peg-board position of its own (``StartStopPositionPegboardMixin`` runs between
        two points, not one, unlike ``PositionPegboardMixin``).

        It is the first interior waypoint if this bundle has one, else the stop end,
        NOT a midpoint of start and stop (a bundle with waypoints can bend arbitrarily
        far from that straight-line midpoint, which would leave the connector line
        pointing at empty space next to the bundle rather than at a real point on its
        own path). It is always the real, live point of a point row, never a cached or
        derived copy, so it needs no rebinding when an endpoint's own point row is
        swapped for a different one (e.g. attaching to a transition branch).

        :returns: The point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        waypoints = self.waypoints_pegboard
        if waypoints:
            return waypoints[0].point

        return self.stop_position_pegboard

    @property
    @_check_types.do
    def table(self) -> PJTBundlesTable:
        """
        The table this row belongs to.

        :returns: The table.
        :rtype: :class:`PJTBundlesTable`
        """

        return self._table

    @property
    @dump_property(severity=1)
    @_check_types.do
    def length_mm(self) -> float:
        """
        Total routed length of the bundle in millimetres.

        The sum of every sub-segment from start, through each interior 3D waypoint in
        order, to stop. This is not the straight-line distance between the two
        endpoints, since a bundle can have any number of bends between them (see
        ``PJTWire.length_mm``, the same fix for the same reason).

        :returns: The length in millimetres.
        :rtype: float
        """

        points = [self.start_position3d, *(p.point for p in self.waypoints3d), self.stop_position3d]

        total = 0.0
        for a, b in zip(points, points[1:]):
            total += _line.Line(a, b).length()

        return total

    @property
    @_check_types.do
    def length_m(self) -> float:
        """
        Total routed length of the bundle in metres, see :attr:`length_mm`.

        :returns: The length in metres.
        :rtype: float
        """

        return self.length_mm / 1000.0

    @property
    @_check_types.do
    def wires(self) -> list["_pjt_wire.PJTWire"]:
        """
        Every real wire inside this bundle's own span, de-duplicated.

        Prefers the general ``pjt_wire_paths`` tag (``bundle_id``, see BUNDLE_DESIGN.md
        section 2.6, "membership must not depend on concentric packing"), falling back
        to this bundle's own concentric layers for as long as routing a wire through a
        bundle without concentric-twisting it has no UI entry point of its own (see
        BUNDLE_DESIGN.md section 2.6's own "Written, but never run" audit).

        In the fallback each row's own ``.wire`` is unwrapped: a layer's ``wires`` are
        ``PJTConcentricWire`` join rows, not ``PJTWire`` itself (a previous version
        returned those join rows directly, contradicting its declared return type and
        ``objects_3d.bundle.Bundle._delete``'s own ``concentric_wire.wire`` unwrap of
        exactly the same list). This mirrors the "general tag, concentric fallback"
        shape of ``PJTBundleLayout.attached_bundles`` and
        ``PJTWireLayout.attached_wires``.

        :returns: The wire rows.
        :rtype: list[PJTWire]
        """

        wire_ids = self._table.db.pjt_wire_paths_table.wire_ids_for_bundle(self.db_id)
        if wire_ids:
            return [self._table.db.pjt_wires_table[wire_id] for wire_id in wire_ids]

        concentric = self.concentric
        if concentric is None:
            return []

        res = []
        seen = set()
        for layer in concentric.layers:
            for concentric_wire in layer.wires:
                wire = concentric_wire.wire
                if wire.db_id not in seen:
                    seen.add(wire.db_id)
                    res.append(wire)

        return res

    @property
    @_check_types.do
    def cables(self) -> list["_pjt_cable.PJTCable"]:
        """
        Every cable that runs through this bundle.

        A cable's membership is its ``pjt_bundle_cables`` row, so unlike
        :attr:`wires` it does not depend on route tags or on the layout.

        :returns: The cable rows.
        :rtype: list[PJTCable]
        """

        return [row.member for row in self._table.db.pjt_bundle_cables_table.for_bundle(self.db_id)]

    @property
    @dump_property(severity=2)
    @_check_types.do
    def concentric(self) -> _Union["_pjt_concentric.PJTConcentric", None]:
        """
        This bundle's own concentric-twisting row.

        A skeleton bundle no longer gets an empty placeholder concentric row at
        placement time (concentric twisting is being redesigned, and not every harness
        is concentric-twisted, see ``objects_3d.bundle.Bundle.start_add``'s own
        docstring), so ``None`` is now the common case, not an edge case: every reader
        of this property must handle it.

        :returns: The concentric row, or ``None``.
        :rtype: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric` | None
        """

        rows = self.table.db.pjt_concentrics_table.select('id', bundle_id=self.db_id)
        concentric_id = rows[0][0] if rows else None
        if concentric_id is not None:
            return self.table.db.pjt_concentrics_table[concentric_id]
        
    @property
    @_check_types.do
    def bundle_type(self) -> "_circuit_solver.BundleType":
        """
        How this bundle's wires are packed, derived from the data and never stored.

        ``CONCENTRIC`` when it has a concentric row with layers, ``UNORGANIZED``
        otherwise (wires bundled without concentric rows). A wire in no bundle is
        ``UNPACKED``, which is not any bundle's type.

        :returns: The packing type.
        :rtype: :class:`~harness_designer.database.project_db.circuit_solver.BundleType`
        """

        concentric = self.concentric

        if concentric is not None and concentric.layers:
            return _circuit_solver.BundleType.CONCENTRIC

        return _circuit_solver.BundleType.UNORGANIZED

    @_check_types.do
    def thermal_data(self) -> "_circuit_solver.BundleData":
        """
        Return what the circuit solver needs to know about this bundle.

        That is how it is packed, its outside diameter in metres (the one the bundle
        diameter rule works out from the wires, read without changing anything) and
        every wire in it, the conductors of its cables included.

        :returns: The bundle data.
        :rtype: :class:`~harness_designer.database.project_db.circuit_solver.BundleData`
        """

        from ...handlers import bundle_diameter as _bundle_diameter

        diameter = _bundle_diameter.wires_diameter(self)

        wire_ids = [wire.db_id for wire in self.wires]

        for cable in self.cables:
            wire_ids.extend(conductor.db_id for conductor in cable.conductors)

        return _circuit_solver.BundleData(
            kind=self.bundle_type,
            diameter_m=(diameter or 0.0) / 1000.0,
            wire_ids=tuple(wire_ids))

    @property
    @_check_types.do
    def start_layout(self) -> _Union["_pjt_bundle_layout.PJTBundleLayout", None]:
        """
        The bundle layout sitting on this bundle's 3D start point.

        :returns: The layout row, or ``None``.
        :rtype: :class:`~harness_designer.database.project_db.pjt_bundle_layout.PJTBundleLayout` | None
        """

        db_ids = self._table.db.pjt_bundle_layouts_table.select('id', point3d_id=self.start_position3d_id)
        if not db_ids:
            return None

        return self._table.db.pjt_bundle_layouts_table[db_ids[0][0]]

    @property
    @_check_types.do
    def stop_layout(self) -> _Union["_pjt_bundle_layout.PJTBundleLayout", None]:
        """
        The bundle layout sitting on this bundle's 3D stop point.

        :returns: The layout row, or ``None``.
        :rtype: :class:`~harness_designer.database.project_db.pjt_bundle_layout.PJTBundleLayout` | None
        """

        db_ids = self._table.db.pjt_bundle_layouts_table.select('id', point3d_id=self.stop_position3d_id)
        if not db_ids:
            return None

        return self._table.db.pjt_bundle_layouts_table[db_ids[0][0]]

    _stored_part: _bundle_cover.BundleCover | DefaultStoredValueType | None = DefaultStoredValue
    
    @property
    @dump_property(severity=2)
    @_check_types.do
    def part(self) -> _bundle_cover.BundleCover:
        """
        The bundle cover part of this bundle. Looked up once and kept.

        :returns: The part, or ``None`` when the row has no part id.
        :rtype: :class:`~harness_designer.database.global_db.bundle_cover.BundleCover` | None
        """

        if self._stored_part is DefaultStoredValue:        
            part_id = self.part_id
            if part_id is None:
                self._stored_part = None
            else:
                self._stored_part = self._table.db.global_db.bundle_covers_table[part_id]
            
        return self._stored_part


class PJTBundleControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor of a bundle.

    The pages are General (name, notes, smoothing), Visible, Position
    (start and stop, 3D and peg board) and Part. A page is filled in only when it is shown.
    """

    @_check_types.do
    def set_obj(self, db_obj: PJTBundle | None) -> None:
        """
        Point the editor at a bundle row, or clear it.

        :param db_obj: The row to edit, or ``None``.
        :type db_obj: :class:`PJTBundle` | None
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
            self.name_ctrl.set_obj(self.db_obj)
            self.notes_ctrl.set_obj(self.db_obj)
            self.smooth_ctrl.set_obj(self.db_obj)
        elif page is self._visible_page:
            self.visible_ctrl.set_obj(self.db_obj)
        elif page is self._position_page:
            self.start_stop_ctrl.set_obj(self.db_obj)
            self.start_stop_pegboard_ctrl.set_obj(self.db_obj)
        elif page is self._part_page:
            if self.db_obj is None:
                self.part_ctrl.set_obj(None)
            else:
                self.part_ctrl.set_obj(self.db_obj.part)
        self._tab_loaded[index] = True

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the editor pages and their controls.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget
        """

        self.db_obj: PJTBundle | None = None
        super().__init__(parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')

        self.name_ctrl = NameControl(general_page)
        self.notes_ctrl = NotesControl(general_page)
        self.smooth_ctrl = SmoothControl(general_page)

        general_page.addWidget(self.name_ctrl)
        general_page.addWidget(self.notes_ctrl)
        general_page.addWidget(self.smooth_ctrl)

        self._visible_page = visible_page = _prop_ctrls.Category(self, 'Visible')
        self.visible_ctrl = Visible3DControl(visible_page)

        visible_page.addWidget(self.visible_ctrl)

        self._position_page = position_page = _prop_ctrls.Category(self, 'Position')
        self.start_stop_ctrl = StartStopPosition3DControl(position_page)
        self.start_stop_pegboard_ctrl = StartStopPositionPegboardControl(position_page)

        position_page.addWidget(self.start_stop_ctrl)

        position_page.addWidget(self.start_stop_pegboard_ctrl)

        self._part_page = part_page = _prop_ctrls.Category(self, 'Part')
        self.part_ctrl = _bundle_cover.BundleCoverControl(part_page)

        part_page.addWidget(self.part_ctrl)

        for page in (
            general_page,
            visible_page,
            position_page,
            part_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
