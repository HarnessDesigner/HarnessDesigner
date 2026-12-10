# © 2025-2026 Kevin G. Schlosser

"""
Placed TPA locks (``pjt_tpa_locks``) and their property editor.

A TPA (terminal position assurance) lock is a housing accessory shown in the
3D editor only; it has no peg-board columns.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable

import weakref
from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
from ..global_db import tpa_lock as _tpa_lock
from .mixins import (
    Angle3DMixin, Angle3DControl,
    Position3DMixin, Position3DControl,
    PartMixin,
    HousingMixin,
    Visible3DMixin, Visible3DControl,
    NameMixin, NameControl,
    NotesMixin, NotesControl,
    SmoothMixin, SmoothControl,
    Scale3DMixin, Scale3DControl
)
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from ...objects import tpa_lock as _tpa_lock_obj
    from ... import ui as _ui


class PJTTPALocksTable(PJTTableBase):
    """
    Table of the project's placed TPA locks (``pjt_tpa_locks``).

    It also holds the one property-editor control that all TPA lock rows share
    (see :meth:`start_control`).
    """

    __table_name__ = 'pjt_tpa_locks'

    _control: "PJTTPALockControl" = None

    @property
    @_check_types.do
    def control(self) -> "PJTTPALockControl":
        """
        Return the shared TPA lock property-editor control.

        :returns: The control created by :meth:`start_control`.
        :rtype: :class:`PJTTPALockControl`

        :raises RuntimeError: :meth:`start_control` has not been called yet.
        """

        if self._control is None:
            raise RuntimeError('sanity check')

        return self._control

    @classmethod
    @_check_types.do
    def start_control(cls, mainframe: "_ui.MainFrame") -> None:
        """
        Create the shared TPA lock property-editor control, hidden.

        :param mainframe: Main application window, used as the control's parent.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        cls._control = PJTTPALockControl(mainframe)
        cls._control.hide()

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is out of step with its schema.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import tpa_locks

        return tpa_locks.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_tpa_locks`` table in the database.
        """

        from ..create_database import tpa_locks

        tpa_locks.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the existing table's fields up to the current schema.
        """

        from ..create_database import tpa_locks

        tpa_locks.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTTPALock"]:
        """
        Iterate over the TPA locks of the open project.

        :returns: Yields one :class:`PJTTPALock` per row.
        :rtype: Iterable[PJTTPALock]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTTPALock(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTTPALock":
        """
        Return the TPA lock row with the given database id.

        :param item: Row id to look up. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`PJTTPALock`

        :raises KeyError: ``item`` is not an ``int`` or ``bytes``.

        :raises IndexError: No row has that id.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTTPALock or item in self:
                return PJTTPALock(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, part_id: bytes, name: str, position3d_id: bytes, idx: int, housing_id: bytes | None = None) -> "PJTTPALock":
        """
        Add a placed TPA lock to the project.

        It starts unrotated, visible, with empty notes and no scale or smooth value.

        :param part_id: Catalog TPA lock id.
        :type part_id: bytes

        :param name: Name of the placed lock.
        :type name: str

        :param position3d_id: 3D point row id the lock sits on.
        :type position3d_id: bytes

        :param idx: Value of the ``idx`` column: which of the housing's TPA locks
                    this is.
        :type idx: int

        :param housing_id: Housing the lock belongs to, or ``None``.
        :type housing_id: bytes | None

        :returns: The new row.
        :rtype: :class:`PJTTPALock`
        """

        db_id = PJTTableBase.insert(
            self, part_id=part_id, name=name, point3d_id=position3d_id, housing_id=housing_id, idx=idx,
            scale3d_id=None, notes='', quat3d='[1.0, 0.0, 0.0, 0.0]', angle3d='[0.0, 0.0, 0.0]',
            is_visible3d=1, smooth=None)

        return PJTTPALock(self, db_id)


@capturable()
class PJTTPALock(PJTEntryBase, Angle3DMixin, Position3DMixin, PartMixin, Scale3DMixin,
                 HousingMixin, Visible3DMixin, NameMixin, NotesMixin, SmoothMixin):
    """
    One TPA lock placed in a project.
    """

    _table: PJTTPALocksTable = None

    @_check_types.do
    def get_object(self) -> "_tpa_lock_obj.TPALock":
        """
        Return the live scene object of this TPA lock.

        :returns: The scene object, or ``None`` when none is registered.
        :rtype: :class:`~harness_designer.objects.tpa_lock.TPALock` | None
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
    def set_object(self, obj: "_tpa_lock_obj.TPALock") -> None:
        """
        Register the live scene object of this TPA lock.

        Only a weak reference is kept, and the row's pending callbacks are bound to
        the object.

        :param obj: Scene object, or ``None`` to clear it.
        :type obj: :class:`~harness_designer.objects.tpa_lock.TPALock`
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @property
    @dump_property(severity=2)
    @_check_types.do
    def idx(self) -> int:
        """
        Return the lock's ``idx`` value (which of the housing's TPA locks it is).

        :returns: The index.
        :rtype: int
        """

        return self._table.select('idx', id=self._db_id)[0][0]

    @idx.setter
    @_check_types.do
    def idx(self, value: int) -> None:
        """
        Store the lock's ``idx`` value.

        :param value: The new index.
        :type value: int
        """

        self._table.update(self._db_id, idx=value)
        self._populate('idx')

    @property
    @_check_types.do
    def table(self) -> PJTTPALocksTable:
        """
        Return the table this row belongs to.

        :returns: The owning table.
        :rtype: :class:`PJTTPALocksTable`
        """

        return self._table

    _stored_part: _tpa_lock.TPALock | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def part(self) -> _tpa_lock.TPALock:
        """
        Return the catalog TPA lock of this placed lock.

        The part is looked up once and cached. When a scene object is registered it
        is also added to the part's objects on every access.

        :returns: The catalog part, or ``None`` when the row has no part id.
        :rtype: :class:`~harness_designer.database.global_db.tpa_lock.TPALock` | None
        """

        if self._stored_part is DefaultStoredValue:
            part_id = self.part_id

            if part_id is None:
                self._stored_part = None
            else:
                self._stored_part = self._table.db.global_db.tpa_locks_table[part_id]

        if self._stored_part is not None:
            if self._obj is not None:
                self._stored_part.add_object(self._obj())

        return self._stored_part


class PJTTPALockControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor for a placed TPA lock.

    The pages are General, Angle, Position, Visible and Part. A page's controls
    are only filled when the page is first shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`).
    """

    @_check_types.do
    def set_obj(self, db_obj: PJTTPALock | None) -> None:
        """
        Show a TPA lock in the editor, or clear the editor.

        :param db_obj: The row to edit, or ``None``.
        :type db_obj: :class:`PJTTPALock` | None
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
        elif page is self._position_page:
            self.position3d_ctrl.set_obj(self.db_obj)
        elif page is self._visible_page:
            self.visible3d_ctrl.set_obj(self.db_obj)
        elif page is self._part_page:
            self.tpa_lock_ctrl.set_obj(None if self.db_obj is None else self.db_obj.part)
        self._tab_loaded[index] = True

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the pages and their controls.

        :param parent: Parent widget.
        :type parent: :class:`PySide6.QtWidgets.QWidget`
        """

        self.db_obj: PJTTPALock | None = None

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

        angle_page.addWidget(self.angle3d_ctrl)

        self._position_page = position_page = _prop_ctrls.Category(self, 'Position')
        self.position3d_ctrl = Position3DControl(position_page)

        position_page.addWidget(self.position3d_ctrl)

        self._visible_page = visible_page = _prop_ctrls.Category(self, 'Visible')
        self.visible3d_ctrl = Visible3DControl(visible_page)

        visible_page.addWidget(self.visible3d_ctrl)

        self._part_page = part_page = _prop_ctrls.Category(self, 'Part')
        self.tpa_lock_ctrl = _tpa_lock.TPALockControl(part_page)

        part_page.addWidget(self.tpa_lock_ctrl)

        for page in (
            general_page,
            angle_page,
            position_page,
            visible_page,
            part_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
