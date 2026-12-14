# © 2025-2026 Kevin G. Schlosser

"""
Database layer for the boot accessories placed in a project.

:class:`PJTBootsTable` wraps the ``pjt_boots`` table, :class:`PJTBoot` is one placed
boot and :class:`PJTBootControl` is its property editor.
"""

from typing import TYPE_CHECKING, Iterable as _Iterable

import weakref
from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from ..global_db import boot as _boot
from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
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
    from ...objects import boot as _boot_obj
    from ... import ui as _ui


class PJTBootsTable(PJTTableBase):
    """
    The ``pjt_boots`` table: the placed boots of the open project.
    """

    __table_name__ = 'pjt_boots'

    _control: "PJTBootControl" = None

    @property
    @_check_types.do
    def control(self) -> "PJTBootControl":
        """
        The property editor shared by every placed boot.

        :returns: The editor made by :meth:`start_control`.
        :rtype: :class:`PJTBootControl`

        :raises RuntimeError: :meth:`start_control` has not been called.
        """

        if self._control is None:
            raise RuntimeError('sanity check')

        return self._control

    @classmethod
    @_check_types.do
    def start_control(cls, mainframe: "_ui.MainFrame") -> None:
        """
        Create the hidden property editor for boot rows.

        :param mainframe: The main window, used as the editor's parent.
        :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        cls._control = PJTBootControl(mainframe)
        cls._control.hide()

    @_check_types.do
    def get_from_position3d_id(self, position3d_id: bytes) -> "PJTBoot":
        """
        Return the boot placed at a 3D point.

        :param position3d_id: Row id of the 3D point.
        :type position3d_id: bytes

        :returns: The first boot using that point, or ``None``.
        :rtype: :class:`PJTBoot` | None
        """

        rows = self.select('id', position3d_id=position3d_id)
        if rows:
            return self[rows[0][0]]

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the ``pjt_boots`` table lacks any field of its schema.

        :returns: ``True`` when the table has to be updated.
        :rtype: bool
        """

        from ..create_database import boots

        return boots.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_boots`` table.
        """

        from ..create_database import boots

        boots.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the missing fields to the ``pjt_boots`` table.
        """

        from ..create_database import boots

        boots.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTBoot"]:
        """
        Iterate over the project's placed boots.

        :returns: A generator that yields one :class:`PJTBoot` per row.
        :rtype: Iterable[PJTBoot]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTBoot(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTBoot":
        """
        Return the placed boot with a given row id.

        :param item: Row id.
        :type item: int | bytes | str

        :returns: The row.
        :rtype: :class:`PJTBoot`

        :raises IndexError: There is no row with that id.

        :raises KeyError: ``item`` is a string.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTBoot or item in self:
                return PJTBoot(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(self, part_id: bytes, position3d_id: bytes, housing_id: bytes | None) -> "PJTBoot":
        """
        Add a placed boot, unrotated and visible.

        :param part_id: Catalog part of the boot.
        :type part_id: bytes

        :param position3d_id: Row id of the 3D point giving its position.
        :type position3d_id: bytes

        :param housing_id: Row id of the housing it belongs to, or ``None``.
        :type housing_id: bytes | None

        :returns: The new row.
        :rtype: :class:`PJTBoot`
        """

        db_id = PJTTableBase.insert(
            self, part_id=part_id, point3d_id=position3d_id, housing_id=housing_id,
            scale3d_id=None, name='', notes='', quat3d='[1.0, 0.0, 0.0, 0.0]',
            angle3d='[0.0, 0.0, 0.0]', is_visible3d=1, is_visible_pegboard=1,
            smooth=None)

        return PJTBoot(self, db_id)


@capturable()
class PJTBoot(PJTEntryBase, Angle3DMixin, Position3DMixin, PartMixin, Scale3DMixin,
              HousingMixin, Visible3DMixin, NameMixin, NotesMixin, SmoothMixin):
    """
    One boot placed in a project.

    Position, angle, scale, visibility, name, notes, smoothing, the catalog part
    and the owning housing come from the mixins. There are no peg-board position or
    angle properties.
    """

    _table: PJTBootsTable = None

    @_check_types.do
    def get_object(self) -> "_boot_obj.Boot":
        """
        Return the live scene object of this boot.

        :returns: The object, or ``None`` when none is bound.
        :rtype: :class:`~harness_designer.objects.boot.Boot` | None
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
    def set_object(self, obj: "_boot_obj.Boot") -> None:
        """
        Bind the live scene object, keeping only a weak reference to it.

        Binding an object also runs the callbacks waiting on
        :meth:`~harness_designer.database.project_db.pjt_bases.PJTEntryBase.bind_object`.

        :param obj: The scene object, or ``None`` to unbind.
        :type obj: :class:`~harness_designer.objects.boot.Boot` | None
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @property
    @_check_types.do
    def table(self) -> PJTBootsTable:
        """
        The table this row belongs to.

        :returns: The table.
        :rtype: :class:`PJTBootsTable`
        """

        return self._table

    _stored_part: _boot.Boot | DefaultStoredValueType | None = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def part(self) -> _boot.Boot:
        """
        The catalog part of this boot.

        Looked up once and kept. When a scene object is bound it is registered with the
        part so that it reloads when the part changes.

        :returns: The part, or ``None`` when the row has no part id.
        :rtype: :class:`~harness_designer.database.global_db.boot.Boot` | None
        """

        if self._stored_part is DefaultStoredValue:                        
            part_id = self.part_id

            if part_id is None:
                self._stored_part = None
            else:                
                self._stored_part = self._table.db.global_db.boots_table[part_id]
                
        if self._stored_part is not None:
            if self._obj is not None:
                self._stored_part.add_object(self._obj())
        
        return self._stored_part


class PJTBootControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor of a placed boot.

    The pages are General (name, notes, smoothing), Angle, Position, Visible and
    Part. A page is filled in only when it is shown.
    """

    @_check_types.do
    def set_obj(self, db_obj: PJTBoot | None) -> None:
        """
        Point the editor at a boot row, or clear it.

        :param db_obj: The row to edit, or ``None``.
        :type db_obj: :class:`PJTBoot` | None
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
            self.note_ctrl.set_obj(self.db_obj)
            self.smooth_ctrl.set_obj(self.db_obj)
        elif page is self._angle_page:
            self.angle3d_ctrl.set_obj(self.db_obj)
        elif page is self._position_page:
            self.position3d_ctrl.set_obj(self.db_obj)
        elif page is self._visible_page:
            self.visible3d_ctrl.set_obj(self.db_obj)
        elif page is self._part_page:
            self.boot_ctrl.set_obj(None if self.db_obj is None else self.db_obj.part)
        self._tab_loaded[index] = True

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the editor pages and their controls.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget
        """

        self.db_obj: PJTBoot | None = None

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

        from ..global_db import boot as _boot  # NOQA

        self.boot_ctrl = _boot.BootControl(part_page)

        part_page.addWidget(self.boot_ctrl)

        for page in (
            general_page,
            angle_page,
            position_page,
            visible_page,
            part_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
