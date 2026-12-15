# © 2025-2026 Kevin G. Schlosser

"""
Placed seals (``pjt_seals``) and their property editor.

A seal is a housing seal, a seal on a terminal or a plug in a cavity.
"""

from typing import Any, TYPE_CHECKING, Iterable as _Iterable, Union as _Union

import weakref
from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from ..global_db import seal as _seal
from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
from . import housing_slots_pegboard as _housing_slots_pegboard
from .mixins import (
    Angle3DMixin, Angle3DControl,
    Position3DMixin, Position3DControl,
    PositionPegboardMixin, PositionPegboardControl,
    AnglePegboardMixin, AnglePegboardControl,
    VisiblePegboardMixin,
    PartMixin,
    HousingMixin,
    Visible3DMixin, Visible3DControl,
    NameMixin, NameControl,
    NotesMixin, NotesControl,
    SmoothMixin, SmoothControl,
    Scale3DMixin, Scale3DControl,
    ScalePegboardMixin, ScalePegboardControl
)
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from . import pjt_cavity as _pjt_cavity
    from . import pjt_terminal as _pjt_terminal
    from ...objects import seal as _seal_obj
    from ... import ui as _ui


class PJTSealsTable(PJTTableBase):
    """
    Table of the project's placed seals (``pjt_seals``).

    It also holds the one property-editor control that all seal rows share (see
    :meth:`start_control`), and keeps the pooled housing slots in step when a
    seal is added or moved to another owner.
    """

    __table_name__ = 'pjt_seals'

    _control: "PJTSealControl" = None

    @property
    @_check_types.do
    def control(self) -> "PJTSealControl":
        """
        Return the shared seal property-editor control.

        :returns: The control created by :meth:`start_control`.
        :rtype: :class:`PJTSealControl`

        :raises RuntimeError: :meth:`start_control` has not been called yet.
        """

        if self._control is None:
            raise RuntimeError('sanity check')

        return self._control

    @classmethod
    @_check_types.do
    def start_control(cls, mainframe: "_ui.MainFrame") -> None:
        """
        Create the shared seal property-editor control, hidden.

        :param mainframe: Main application window, used as the control's parent.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        cls._control = PJTSealControl(mainframe)
        cls._control.hide()

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is out of step with its schema.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import seals

        return seals.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_seals`` table in the database.
        """

        from ..create_database import seals

        seals.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the existing table's fields up to the current schema.
        """

        from ..create_database import seals

        seals.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTSeal"]:
        """
        Iterate over the seals of the open project.

        :returns: Yields one :class:`PJTSeal` per row.
        :rtype: Iterable[PJTSeal]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTSeal(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTSeal":
        """
        Return the seal row with the given database id.

        :param item: Row id to look up. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`PJTSeal`

        :raises KeyError: ``item`` is not an ``int`` or ``bytes``.

        :raises IndexError: No row has that id.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTSeal or item in self:
                return PJTSeal(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def update(self, db_id: int | bytes, **kwargs: dict[str, Any]) -> None:
        """
        Write columns of a seal row and rebind its pooled slot if needed.

        A seal that sits on a terminal or plugs a cavity has a point of its own in
        its cavity's pooled slots; setting its point or its owner binds it (see the
        module docstring of ``pjt_housing.py``, section 6). Both the 3D and the
        peg-board slot pools are told.

        :param db_id: The row id.
        :type db_id: int | bytes

        :param kwargs: Column names and their new values.
        :type kwargs: dict[str, Any]
        """

        super().update(db_id, **kwargs)

        for name in ('point3d_id', 'terminal_id', 'cavity_id', 'housing_id'):
            if name in kwargs:
                self.db.slot_pools3d.seal_changed(db_id)
                break

        if not _housing_slots_pegboard.SEAL_COLUMNS.isdisjoint(kwargs):
            self.db.slot_pools_pegboard.seal_changed(db_id)

    @_check_types.do
    def insert(self, part_id: bytes, name: str, position3d_id: bytes, housing_id: bytes | None,
               terminal_id: bytes | None, cavity_id: bytes | None = None) -> "PJTSeal":
        """
        Add a placed seal to the project.

        A seal on a terminal and the terminal's seal point
        (``pjt_terminals.seal_point3d_id``) are ONE row (one slot in the housing's
        pool): when the terminal already has a seal point it is used, and the point
        the caller made is deleted when nothing else uses it. The seal's own point is
        then bound to its cavity's slot (see "POOLED 3D STORAGE", section 6, of the
        module docstring of ``pjt_housing``).

        :param part_id: Catalog seal id.
        :type part_id: bytes

        :param name: Name of the placed seal.
        :type name: str

        :param position3d_id: 3D point row id for the seal.
        :type position3d_id: bytes

        :param housing_id: Housing the seal belongs to, or ``None``.
        :type housing_id: bytes | None

        :param terminal_id: Terminal the seal sits on, or ``None``.
        :type terminal_id: bytes | None

        :param cavity_id: Cavity the seal plugs, or ``None``.
        :type cavity_id: bytes | None

        :returns: The new row.
        :rtype: :class:`PJTSeal`
        """

        # A seal on a terminal and the terminal's seal point (``pjt_terminals.seal_point3d_id``) are ONE row (one slot
        # in the housing's pool): the terminal's row is used, and the point the caller made is dropped when
        # nothing else uses it.
        if terminal_id is not None:
            shared = self.db.pjt_terminals_table[terminal_id].seal_position3d_id

            if shared is not None and shared != position3d_id:
                given = position3d_id
                position3d_id = shared

                if given is not None:
                    self.db.pjt_points3d_table[given].delete()

        db_id = PJTTableBase.insert(
            self, part_id=part_id, name=name, point3d_id=position3d_id,
            housing_id=housing_id, terminal_id=terminal_id, cavity_id=cavity_id,
            scale3d_id=None, scale_pegboard_id=None, point_pegboard_id=None, notes='',
            quat3d='[1.0, 0.0, 0.0, 0.0]', angle3d='[0.0, 0.0, 0.0]',
            quat_pegboard='[1.0, 0.0, 0.0, 0.0]', angle_pegboard='[0.0, 0.0, 0.0]',
            is_visible3d=1, is_visible_pegboard=1, smooth=None)

        # Bind the seal's own point to its cavity's slot (module docstring of pjt_housing.py,
        # "POOLED 3D STORAGE", section 6).
        self.db.slot_pools3d.seal_changed(db_id)
        self.db.slot_pools_pegboard.seal_changed(db_id)

        seal = PJTSeal(self, db_id)

        return seal


@capturable()
class PJTSeal(PJTEntryBase, Angle3DMixin, Position3DMixin, PositionPegboardMixin,
              AnglePegboardMixin, VisiblePegboardMixin, NotesMixin, Scale3DMixin,
              ScalePegboardMixin, PartMixin, HousingMixin, Visible3DMixin, NameMixin,
              SmoothMixin):
    """
    One seal placed in a project.
    """

    _table: PJTSealsTable = None

    @_check_types.do
    def delete(self) -> None:
        """
        Delete this seal.

        ``PJTCavity.seal`` has no local cache to clear -- it always reads straight
        through -- so nothing further is needed once the row itself is gone.
        """

        PJTEntryBase.delete(self)

    @_check_types.do
    def get_object(self) -> "_seal_obj.Seal":
        """
        Return the live scene object of this seal.

        :returns: The scene object, or ``None`` when none is registered.
        :rtype: :class:`~harness_designer.objects.seal.Seal` | None
        """

        if self._obj is not None:
            return self._obj()

        return self._obj

    @_check_types.do
    def __release_obj_ref(self, _: weakref.ref) -> None:
        """
        Forget the scene object once it has been garbage collected.

        :param _: The dead weak reference (unused).
        :type _: weakref.ref
        """

        self._obj = None

    @_check_types.do
    def set_object(self, obj: "_seal_obj.Seal") -> None:
        """
        Register the live scene object of this seal.

        Only a weak reference is kept, and the row's pending callbacks are bound to
        the object.

        :param obj: Scene object, or ``None`` to clear it.
        :type obj: :class:`~harness_designer.objects.seal.Seal`
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @property
    @_check_types.do
    def table(self) -> PJTSealsTable:
        """
        Return the table this row belongs to.

        :returns: The owning table.
        :rtype: :class:`PJTSealsTable`
        """

        return self._table

    _stored_part: _seal.Seal | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def part(self) -> _seal.Seal:
        """
        Return the catalog seal of this placed seal.

        The part is looked up once and cached. When a scene object is registered it
        is also added to the part's objects on every access.

        :returns: The catalog part, or ``None`` when the row has no part id.
        :rtype: :class:`~harness_designer.database.global_db.seal.Seal` | None
        """

        if self._stored_part is DefaultStoredValue:
            part_id = self.part_id

            if part_id is None:
                self._stored_part = None
            else:
                self._stored_part = self._table.db.global_db.seals_table[part_id]
            
        if self._stored_part is not None:
            if self._obj is not None:
                self._stored_part.add_object(self._obj())
                
        return self._stored_part

    @property
    @dump_property(severity=2)
    @_check_types.do
    def terminal(self) -> "_pjt_terminal.PJTTerminal":
        """
        Return the terminal this seal sits on.

        :returns: The terminal row, or ``None`` when the seal is on no terminal.
        :rtype: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal` | None
        """

        terminal_id = self.terminal_id
        if terminal_id is not None:
            return self._table.db.pjt_terminals_table[terminal_id]

    @property
    @_check_types.do
    def terminal_id(self) -> bytes:
        """
        Return the id of the terminal this seal sits on.

        :returns: The terminal row id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('terminal_id', id=self._db_id)[0][0]

    @terminal_id.setter
    @_check_types.do
    def terminal_id(self, value: bytes) -> None:
        """
        Store the id of the terminal this seal sits on.

        :param value: The terminal row id.
        :type value: bytes
        """

        self._table.update(self._db_id, terminal_id=value)
        self._populate('terminal_id')

    _stored_cavity: "_pjt_cavity.PJTCavity" = None

    @property
    @dump_property(severity=2)
    @_check_types.do
    def cavity(self) -> _Union["_pjt_cavity.PJTCavity", None]:
        """
        Return the cavity this seal plugs.

        The row is cached once a scene object is registered for this seal and can be
        registered on it.

        :returns: The cavity row, or ``None`` when there is no cavity.
        :rtype: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity` | None
        """

        if self._stored_cavity is None:
            db_id = self.cavity_id

            if db_id is None:
                return None

            cavity = self._table.db.pjt_cavities_table[db_id]

            if self._obj is None:
                return cavity

            self._stored_cavity = cavity
            cavity.add_object(self._obj())

        return self._stored_cavity

    @property
    @_check_types.do
    def cavity_id(self) -> bytes | None:
        """
        Return the id of the cavity this seal plugs.

        :returns: The cavity row id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('cavity_id', id=self._db_id)[0][0]

    @cavity_id.setter
    @_check_types.do
    def cavity_id(self, value: bytes) -> None:
        """
        Store the id of the cavity this seal plugs.

        :param value: The cavity row id.
        :type value: bytes
        """

        self._stored_cavity = None

        self._table.update(self._db_id, cavity_id=value)
        self._populate('cavity_id')


class PJTSealControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor for a placed seal.

    The pages are General, Angle, Position, Visible and Part. A page's controls
    are only filled when the page is first shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`).
    """

    @_check_types.do
    def set_obj(self, db_obj: PJTSeal | None) -> None:
        """
        Show a seal in the editor, or clear the editor.

        :param db_obj: The row to edit, or ``None``.
        :type db_obj: :class:`PJTSeal` | None
        """

        self._lazy_set_obj(db_obj)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill the controls of one page from the current row and mark it loaded.

        :param index: Index of the page to fill.
        :type index: int
        """

        page = self.widget(index)
        if page is self._general_page:
            self.name_ctrl.set_obj(self.db_obj)
            self.note_ctrl.set_obj(self.db_obj)
            self.smooth_ctrl.set_obj(self.db_obj)
        elif page is self._angle_page:
            self.angle3d_ctrl.set_obj(self.db_obj)
            self.angle_pegboard_ctrl.set_obj(self.db_obj)
        elif page is self._position_page:
            self.position3d_ctrl.set_obj(self.db_obj)
            self.position_pegboard_ctrl.set_obj(self.db_obj)
        elif page is self._visible_page:
            self.visible3d_ctrl.set_obj(self.db_obj)
        elif page is self._part_page:
            self.seal_ctrl.set_obj(None if self.db_obj is None else self.db_obj.part)
        self._tab_loaded[index] = True

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the pages and their controls.

        :param parent: Parent widget.
        :type parent: :class:`PySide6.QtWidgets.QWidget`
        """

        self.db_obj: PJTSeal | None = None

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

        self._angle_page = angle_page = _prop_ctrls.Category(self, 'Angle')
        self.angle3d_ctrl = Angle3DControl(angle_page)
        self.angle_pegboard_ctrl = AnglePegboardControl(angle_page)

        angle_page.addWidget(self.angle3d_ctrl)

        angle_page.addWidget(self.angle_pegboard_ctrl)

        self._position_page = position_page = _prop_ctrls.Category(self, 'Position')
        self.position3d_ctrl = Position3DControl(position_page)
        self.position_pegboard_ctrl = PositionPegboardControl(position_page)

        position_page.addWidget(self.position3d_ctrl)

        position_page.addWidget(self.position_pegboard_ctrl)

        self._visible_page = visible_page = _prop_ctrls.Category(self, 'Visible')
        self.visible3d_ctrl = Visible3DControl(visible_page)

        visible_page.addWidget(self.visible3d_ctrl)

        self._part_page = part_page = _prop_ctrls.Category(self, 'Part')

        from ..global_db import seal as _seal  # NOQA

        self.seal_ctrl = _seal.SealControl(part_page)

        part_page.addWidget(self.seal_ctrl)

        for page in (
            general_page,
            angle_page,
            position_page,
            visible_page,
            part_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
