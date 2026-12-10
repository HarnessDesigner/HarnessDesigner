# © 2025-2026 Kevin G. Schlosser

"""
Project notes (``pjt_notes``) and their property editor.

A note is a free-floating text label that lives in exactly one view: the
schematic, the 3D editor or the peg board.
"""

from typing import Iterable as _Iterable, TYPE_CHECKING

import weakref
from PySide6 import QtWidgets

from ...ui import prop_ctrls as _prop_ctrls
from ..common_db.lazy_tab_mixin import LazyTabMixin
from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue
from .mixins import (
    Angle3DMixin, Angle3DControl,
    Angle3DLockMixin, Angle3DLockControl,
    Angle2DMixin, Angle2DControl,
    AnglePegboardMixin, AnglePegboardControl,
    Position3DMixin, Position3DControl,
    Position2DMixin, Position2DControl,
    PositionPegboardMixin, PositionPegboardControl,
    Visible2DMixin, Visible2DControl,
    Visible3DMixin, Visible3DControl,
    VisiblePegboardMixin, VisiblePegboardControl,
    NotesMixin, NotesControl,
    SmoothMixin, SmoothControl,
    Scale3DMixin, Scale3DControl,
    ColorMixin, ColorControl
)
from ... import ocp_ops as _ocp_ops
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


if TYPE_CHECKING:
    from ...objects import note as _note_obj
    from ... import ui as _ui
    from ...ui.prop_ctrls import events as _prop_events


class PJTNotesTable(PJTTableBase):
    """
    Table of the project's notes (``pjt_notes``).

    It also holds the one property-editor control that all note rows share (see
    :meth:`start_control`).
    """

    __table_name__ = 'pjt_notes'

    _control: "PJTNoteControl" = None

    @property
    @_check_types.do
    def control(self) -> "PJTNoteControl":
        """
        Return the shared note property-editor control.

        :returns: The control created by :meth:`start_control`.
        :rtype: :class:`PJTNoteControl`

        :raises RuntimeError: :meth:`start_control` has not been called yet.
        """

        if self._control is None:
            raise RuntimeError('sanity check')

        return self._control

    @classmethod
    @_check_types.do
    def start_control(cls, mainframe: "_ui.MainFrame") -> None:
        """
        Create the shared note property-editor control, hidden.

        :param mainframe: Main application window, used as the control's parent.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`
        """

        cls._control = PJTNoteControl(mainframe)
        cls._control.hide()

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is out of step with its schema.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import notes

        return notes.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_notes`` table in the database.
        """

        from ..create_database import notes

        notes.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the existing table's fields up to the current schema.
        """

        from ..create_database import notes

        notes.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTNote"]:
        """
        Iterate over the notes of the open project.

        :returns: Yields one :class:`PJTNote` per row.
        :rtype: Iterable[PJTNote]
        """

        for db_id in PJTTableBase.__iter__(self):
            yield PJTNote(self, db_id)

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTNote":
        """
        Return the note row with the given database id.

        :param item: Row id to look up. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`PJTNote`

        :raises KeyError: ``item`` is not an ``int`` or ``bytes``.

        :raises IndexError: No row has that id.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTNote or item in self:
                return PJTNote(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def insert(
        self,
        point3d_id: bytes | None, point2d_id: bytes | None,
        point_pegboard_id: bytes | None, notes: str,
        size: int, h_align: int, style: int,
        color_id: bytes) -> "PJTNote":
        """
        Add a note to the project.

        A note belongs to exactly one view, never more than one -- exactly one of
        point2d_id/point3d_id/point_pegboard_id should be given (the caller leaves
        the other two ``None``), matching whichever view actually placed it. Nothing
        here creates that point row lazily (unlike most other placed-object types) --
        the caller is expected to have already created it (e.g. via
        ``pjt_points3d_table.insert(...)`` for a 3D-placed note) and pass its id in
        directly, same as every other reference column here. size/h_align/style are
        each a single value, not a separate copy per view -- see :class:`PJTNote`'s
        own class docstring. is_visible2d/is_visible3d/is_visible_pegboard are each a
        real, independent per-view column (see Visible2DMixin/Visible3DMixin/
        VisiblePegboardMixin) -- not passed here, they default to visible (1) the
        same as in every other object type's own insert().

        The rotations start at identity, the scale ids and ``smooth`` at ``None``
        and the 3D angle lock off.

        :param point3d_id: 3D point row id, for a note placed in the 3D editor.
        :type point3d_id: bytes | None

        :param point2d_id: 2D point row id, for a note placed in the schematic.
        :type point2d_id: bytes | None

        :param point_pegboard_id: Peg-board point row id, for a note placed on the
                                  peg board.
        :type point_pegboard_id: bytes | None

        :param notes: Text of the note.
        :type notes: str

        :param size: Font size.
        :type size: int

        :param h_align: Horizontal text alignment.
        :type h_align: int

        :param style: Font style.
        :type style: int

        :param color_id: Color row id for the text.
        :type color_id: bytes

        :returns: The new note row.
        :rtype: :class:`PJTNote`
        """

        db_id = PJTTableBase.insert(
            self, point2d_id=point2d_id, point3d_id=point3d_id,
            point_pegboard_id=point_pegboard_id, notes=notes,
            size=size, h_align=h_align, style=style,
            color_id=color_id, scale3d_id=None, scale2d_id=None, scale_pegboard_id=None,
            is_visible2d=1, is_visible3d=1, is_visible_pegboard=1,
            quat2d='[1.0, 0.0, 0.0, 0.0]', angle2d='[0.0, 0.0, 0.0]',
            quat3d='[1.0, 0.0, 0.0, 0.0]', angle3d='[0.0, 0.0, 0.0]', angle3d_lock=0,
            quat_pegboard='[1.0, 0.0, 0.0, 0.0]', angle_pegboard='[0.0, 0.0, 0.0]', smooth=None)

        return PJTNote(self, db_id)


@capturable()
class PJTNote(PJTEntryBase, Angle3DMixin, Angle3DLockMixin, Angle2DMixin, AnglePegboardMixin,
              NotesMixin, ColorMixin,
              Position3DMixin, Position2DMixin, PositionPegboardMixin,
              Visible2DMixin, Visible3DMixin, VisiblePegboardMixin,
              Scale3DMixin, SmoothMixin):
    """
    A text note placed in one view of the project.

    A note belongs to exactly one view, never more than one -- exactly one of
    point2d_id/point3d_id/point_pegboard_id (see position2d_id/position3d_id/
    position_pegboard_id below) is ever set, and that is what determines which
    view actually renders it, not a separate per-view size/style/alignment (see
    ``size``/``h_align``/``style`` below -- each a single, shared value).

    Visibility, unlike those, IS a real, independent column per view
    (Visible2DMixin/Visible3DMixin/VisiblePegboardMixin, inherited unchanged the
    same as for every other object type). With one shared column, the
    inert-placeholder construction for whichever TWO views a note does NOT belong
    to (see e.g. objects_pegboard/note.py's own __init__) would write "not
    visible" into that one value, permanently clobbering the visibility of the
    ONE view the note actually does belong to.
    """

    _table: PJTNotesTable = None

    @_check_types.do
    def get_object(self) -> "_note_obj.Note":
        """
        Return the live scene object of this note.

        :returns: The note object, or ``None`` when none is registered.
        :rtype: :class:`~harness_designer.objects.note.Note` | None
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
    def set_object(self, obj: "_note_obj.Note") -> None:
        """
        Register the live scene object of this note.

        Only a weak reference is kept, and the row's pending callbacks are bound to
        the object.

        :param obj: Scene object, or ``None`` to clear it.
        :type obj: :class:`~harness_designer.objects.note.Note`
        """

        if obj is not None:
            self._obj = weakref.ref(obj, self.__release_obj_ref)
            self._process_bind_callbacks(obj)
        else:
            self._obj = obj

    @property
    @_check_types.do
    def table(self) -> PJTNotesTable:
        """
        Return the table this row belongs to.

        :returns: The owning table.
        :rtype: :class:`PJTNotesTable`
        """

        return self._table

    @property
    @dump_property(severity=2)
    @_check_types.do
    def size(self) -> int:
        """
        Return this note's font size.

        Shared by every view that renders it (see :meth:`PJTNotesTable.insert`).

        :returns: The font size.
        :rtype: int
        """

        return self._table.select('size', id=self._db_id)[0][0]

    @size.setter
    @_check_types.do
    def size(self, value: int) -> None:
        """
        Store this note's font size.

        :param value: The new font size.
        :type value: int
        """

        self._table.update(self._db_id, size=value)
        self._populate('size')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def h_align(self) -> int:
        """
        Return this note's horizontal text alignment.

        Shared by every view that renders it (see :meth:`PJTNotesTable.insert`).

        :returns: The alignment value.
        :rtype: int
        """

        return self._table.select('h_align', id=self._db_id)[0][0]

    @h_align.setter
    @_check_types.do
    def h_align(self, value: int) -> None:
        """
        Store this note's horizontal text alignment.

        :param value: The new alignment value.
        :type value: int
        """

        self._table.update(self._db_id, h_align=value)
        self._populate('h_align')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def style(self) -> int:
        """
        Return this note's font style.

        Shared by every view that renders it (see :meth:`PJTNotesTable.insert`).

        :returns: The style value.
        :rtype: int
        """

        return self._table.select('style', id=self._db_id)[0][0]

    @style.setter
    @_check_types.do
    def style(self, value: int) -> None:
        """
        Store this note's font style.

        :param value: The new style value.
        :type value: int
        """

        self._table.update(self._db_id, style=value)
        self._populate('style')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def position2d_id(self) -> bytes | None:
        """
        Return the id of this note's 2D point, without ever creating one.

        Unlike ``Position2DMixin``'s own version, this never lazily creates a point
        row on read: this note either belongs to the 2D view (point2d_id already
        set) or it does not (see the class docstring). Silently creating one just
        because something read this property would defeat that distinction entirely,
        unlike e.g. a Housing, which always has a real position in every view once
        placed, so lazy-creating there is correct.

        :returns: The 2D point row id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('point2d_id', id=self._db_id)[0][0]

    @position2d_id.setter
    @_check_types.do
    def position2d_id(self, value: bytes | None) -> None:
        """
        Store this note's 2D point id and drop the cached 2D position.

        See the getter's docstring.

        :param value: The 2D point row id, or ``None``.
        :type value: bytes | None
        """

        self._stored_position2d = DefaultStoredValue

        self._table.update(self._db_id, point2d_id=value)
        self._populate('position2d_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def position3d_id(self) -> bytes | None:
        """
        Return the id of this note's 3D point, without ever creating one.

        Unlike ``Position3DMixin``'s own version, this never lazily creates a point
        row on read -- see :attr:`position2d_id` for why.

        :returns: The 3D point row id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('point3d_id', id=self._db_id)[0][0]

    @position3d_id.setter
    @_check_types.do
    def position3d_id(self, value: bytes | None) -> None:
        """
        Store this note's 3D point id and drop the cached 3D position.

        See the getter's docstring.

        :param value: The 3D point row id, or ``None``.
        :type value: bytes | None
        """

        self._stored_position3d = DefaultStoredValue

        self._table.update(self._db_id, point3d_id=value)
        self._populate('position3d_id')

    @property
    @dump_property(severity=2)
    @_check_types.do
    def position_pegboard_id(self) -> bytes | None:
        """
        Return the id of this note's peg-board point, without ever creating one.

        Unlike ``PositionPegboardMixin``'s own version, this never lazily creates a
        point row on read -- see :attr:`position2d_id` for why.

        :returns: The peg-board point row id, or ``None``.
        :rtype: bytes | None
        """

        return self._table.select('point_pegboard_id', id=self._db_id)[0][0]

    @position_pegboard_id.setter
    @_check_types.do
    def position_pegboard_id(self, value: bytes | None) -> None:
        """
        Store this note's peg-board point id and drop the cached position.

        See the getter's docstring.

        :param value: The peg-board point row id, or ``None``.
        :type value: bytes | None
        """

        self._stored_position_pegboard = DefaultStoredValue

        self._table.update(self._db_id, point_pegboard_id=value)
        self._populate('position_pegboard_id')


class PJTNoteControl(QtWidgets.QTabWidget, LazyTabMixin):
    """
    Tabbed property editor for a note.

    The pages are General (note text, smooth, color), Style, Align, Angle,
    Position and Visible. A page's controls are only filled when the page is
    first shown (see
    :class:`~harness_designer.database.common_db.lazy_tab_mixin.LazyTabMixin`).
    """

    @_check_types.do
    def set_obj(self, db_obj: PJTNote | None) -> None:
        """
        Show a note in the editor, or clear the editor.

        :param db_obj: The note row to edit, or ``None``.
        :type db_obj: :class:`PJTNote` | None
        """

        self._lazy_set_obj(db_obj)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill the controls of one page from the current note.

        On the Style and Align pages the control is disabled when there is no note,
        otherwise its choices are set and the note's value selected. The page is then
        marked as loaded.

        :param index: Index of the page to fill.
        :type index: int
        """

        page = self.widget(index)
        if page is self._general_page:
            self.note_ctrl.set_obj(self.db_obj)
            self.smooth_ctrl.set_obj(self.db_obj)
            self.color_control.set_obj(self.db_obj)
        elif page is self._angle_page:
            self.angle2d_ctrl.set_obj(self.db_obj)
            self.angle3d_ctrl.set_obj(self.db_obj)
            self.angle_pegboard_ctrl.set_obj(self.db_obj)
            self.angle3d_lock_ctrl.set_obj(self.db_obj)
        elif page is self._position_page:
            self.position2d_ctrl.set_obj(self.db_obj)
            self.position3d_ctrl.set_obj(self.db_obj)
            self.position_pegboard_ctrl.set_obj(self.db_obj)
        elif page is self._visible_page:
            self.visible2d_ctrl.set_obj(self.db_obj)
            self.visible3d_ctrl.set_obj(self.db_obj)
            self.visible_pegboard_ctrl.set_obj(self.db_obj)
        elif page is self._style_page:
            if self.db_obj is None:
                self.style_ctrl.Enable(False)
            else:
                self.style_ctrl.SetLabels(['Normal', 'Bold', 'Italic', 'Bold Italic'])
                self.style_ctrl.SetItems(
                    [_ocp_ops.FontStyle.REGULAR, _ocp_ops.FontStyle.BOLD,
                     _ocp_ops.FontStyle.ITALIC, _ocp_ops.FontStyle.BOLDITALIC])
                self.style_ctrl.Enable(True)
                self.style_ctrl.SetValue(self.db_obj.style)
        elif page is self._align_page:
            if self.db_obj is None:
                self.align_ctrl.Enable(False)
            else:
                self.align_ctrl.SetLabels(['Left', 'Center', 'Right'])
                self.align_ctrl.SetItems(
                    [_ocp_ops.TextAlign.LEFT, _ocp_ops.TextAlign.CENTER,
                     _ocp_ops.TextAlign.RIGHT])
                self.align_ctrl.Enable(True)
                self.align_ctrl.SetValue(self.db_obj.h_align)
        self._tab_loaded[index] = True

    @_check_types.do
    def _on_align(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the alignment picked in the Align control.

        :param evt: Property change event carrying the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.h_align = value

    @_check_types.do
    def _on_style(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Store the font style picked in the Style control.

        :param evt: Property change event carrying the new value.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        value = evt.GetValue()
        self.db_obj.style = value

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the pages and their controls.

        :param parent: Parent widget.
        :type parent: :class:`PySide6.QtWidgets.QWidget`
        """

        self.db_obj: PJTNote | None = None

        QtWidgets.QTabWidget.__init__(self, parent)
        self.setTabPosition(QtWidgets.QTabWidget.TabPosition.North)
        self.setUsesScrollButtons(True)

        self._general_page = general_page = _prop_ctrls.Category(self, 'General')
        self.note_ctrl = NotesControl(general_page)
        self.smooth_ctrl = SmoothControl(general_page)
        self.color_control = ColorControl(general_page)

        general_page.addWidget(self.note_ctrl)
        general_page.addWidget(self.smooth_ctrl)
        general_page.addWidget(self.color_control)

        self._style_page = style_page = _prop_ctrls.Category(self, 'Style')
        self.style_ctrl = _prop_ctrls.EnumProperty(style_page, 'Style')

        style_page.addWidget(self.style_ctrl)

        self._align_page = align_page = _prop_ctrls.Category(self, 'Align')
        self.align_ctrl = _prop_ctrls.EnumProperty(align_page, 'Align')

        align_page.addWidget(self.align_ctrl)

        self.style_ctrl.propertyChanged.connect(self._on_style)
        self.align_ctrl.propertyChanged.connect(self._on_align)

        self._angle_page = angle_page = _prop_ctrls.Category(self, 'Angle')
        self.angle2d_ctrl = Angle2DControl(angle_page)
        self.angle3d_ctrl = Angle3DControl(angle_page)
        self.angle_pegboard_ctrl = AnglePegboardControl(angle_page)
        self.angle3d_lock_ctrl = Angle3DLockControl(angle_page)

        angle_page.addWidget(self.angle2d_ctrl)
        angle_page.addWidget(self.angle3d_ctrl)
        angle_page.addWidget(self.angle_pegboard_ctrl)
        angle_page.addWidget(self.angle3d_lock_ctrl)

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
        self.visible_pegboard_ctrl = VisiblePegboardControl(visible_page)

        visible_page.addWidget(self.visible2d_ctrl)
        visible_page.addWidget(self.visible3d_ctrl)
        visible_page.addWidget(self.visible_pegboard_ctrl)

        for page in (
            general_page,
            angle_page,
            position_page,
            visible_page,
            style_page,
            align_page
        ):
            self.addTab(page, page.GetLabel())

        self._init_lazy_tabs()
