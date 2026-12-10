# © 2025-2026 Kevin G. Schlosser

"""
Row mixin and editor control for a part's color.
"""

from collections.abc import Callable
from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtGui

from ....ui import prop_ctrls as _prop_ctrls
from .base import BaseMixin, DefaultStoredValue, DefaultStoredValueType
from .... import check_types as _check_types


if TYPE_CHECKING:
    from .... import color as _color
    from ....ui.prop_ctrls import events as _prop_events
    from PySide6 import QtWidgets


class ColorMixin(BaseMixin):
    """
    Add the ``color_id`` column and the color it refers to.
    """

    _stored_color: _Union[DefaultStoredValueType, "_color.Color"] = DefaultStoredValue

    @property
    @_check_types.do
    def color(self) -> "_color.Color":
        """
        The color of the part, read once and cached.

        :returns: The ``colors`` row.
        :rtype: :class:`~harness_designer.database.global_db.color.Color`
        """

        if self._stored_color is DefaultStoredValue:
            self._stored_color = self._table.db.colors_table[self.color_id]

        return self._stored_color

    _stored_color_id: bytes | DefaultStoredValueType = DefaultStoredValue

    @property
    @_check_types.do
    def color_id(self) -> bytes:
        """
        Row id of the part's color.

        :returns: The stored id.
        :rtype: bytes
        """

        if self._stored_color_id is DefaultStoredValue:
            self._stored_color_id = self._table.select('color_id', id=self._db_id)[0][0]

        return self._stored_color_id

    @color_id.setter
    @_check_types.do
    def color_id(self, value: bytes) -> None:
        """
        Set the color id, write it to the database and notify the callbacks.

        :param value: Row id in ``colors``.
        :type value: bytes
        """

        self._stored_color_id = value
        self._stored_color = DefaultStoredValue

        self._table.update(self._db_id, color_id=value)
        self._populate('color_id')


@_check_types.do
def _color_of(db_obj: "ColorMixin") -> _Union["_color.Color", None]:
    """
    Return the color of a db object; the default getter of :class:`ColorControl`.

    :param db_obj: Object that has a color.
    :type db_obj: :class:`ColorMixin`

    :returns: The color row.
    :rtype: :class:`~harness_designer.database.global_db.color.Color` | None
    """

    return db_obj.color


@_check_types.do
def _set_color_id(db_obj: "ColorMixin", db_id: bytes) -> None:
    """
    Set the color of a db object; the default setter of :class:`ColorControl`.

    :param db_obj: Object to change.
    :type db_obj: :class:`ColorMixin`

    :param db_id: Row id in ``colors``.
    :type db_id: bytes
    """

    db_obj.color_id = db_id


class ColorControl(_prop_ctrls.ColorProperty):
    """
    Color property editor for a color of a db object.

    By default it edits ``color``; :meth:`SetTarget` points it at another color of
    the object.
    """

    @_check_types.do
    def __init__(self, parent: "QtWidgets.QWidget"):
        """
        Create the "Color" property and connect its change signal.

        :param parent: Parent widget.
        :type parent: PySide6.QtWidgets.QWidget
        """

        self.choices: list[list[str, int]] | None = None
        self.db_obj: ColorMixin | None = None
        self._get_target: Callable[[ColorMixin], _Union["_color.Color", None]] = _color_of
        self._set_target_id: Callable[[ColorMixin, bytes], None] = _set_color_id

        super().__init__(parent, 'Color')

        self.propertyChanged.connect(self._on_color)

    @_check_types.do
    def SetTarget(self, get_target: Callable[[ColorMixin], _Union["_color.Color", None]],
                  set_target_id: Callable[[ColorMixin, bytes], None]) -> None:
        """
        Choose which color of the db object this control edits.

        :param get_target: Returns the color object on the db object.
        :type get_target: Callable

        :param set_target_id: Stores the id of a color on the db object.
        :type set_target_id: Callable
        """

        self._get_target = get_target
        self._set_target_id = set_target_id

    @_check_types.do
    def set_obj(self, db_obj: ColorMixin | None) -> None:
        """
        Show the targeted color of a row.

        The list of choices is read from the ``colors`` table. With no row the control
        is emptied, shows black and is disabled.

        :param db_obj: Row to edit, or ``None``.
        :type db_obj: :class:`ColorMixin` | None
        """

        self.db_obj = db_obj

        if db_obj is None:
            self.choices = []

            self.SetItems(self.choices)
            self.SetValue(['', QtGui.QColor(0, 0, 0)])
            self.setEnabled(False)
        else:
            color = self._get_target(db_obj)

            db_obj.table.execute('SELECT name, rgb from colors;')
            rows = db_obj.table.fetchall()
            self.choices = [list(row) for row in rows]

            self.SetItems(self.choices)
            self.SetValue([color.name, color.ui])
            self.setEnabled(True)

    @_check_types.do
    def _on_color(self, evt: "_prop_events.PropertyEvent") -> None:
        """
        Assign the chosen color to the row and refresh the 3D editor.

        A name that is not in ``colors`` is added with the chosen value. For an existing
        name whose stored RGBA differs from the chosen one, the ``colors`` row itself
        is changed, which affects everything that uses that color.

        :param evt: Property change event whose value is ``(name, color)``.
        :type evt: :class:`~harness_designer.ui.prop_ctrls.events.PropertyEvent`
        """

        name, color = evt.GetValue()

        self.db_obj.table.execute(f'SELECT id, rgb FROM colors WHERE name="{name}";')
        rows = self.db_obj.table.fetchall()

        r = color.GetRed()
        g = color.GetGreen()
        b = color.GetBlue()
        a = color.GetAlpha()

        rgba = r << 24 | g << 16 | b << 8 | a

        if rows:
            db_id, stored_rgba = rows[0]

            if rgba != stored_rgba:
                self._set_target_id(self.db_obj, db_id)
                self._get_target(self.db_obj).rgb = rgba
        else:
            db_obj = self.db_obj.table.db.colors_table.insert(name, rgba)
            db_id = db_obj.db_id

            self.choices.append([name, color])
            self.SetItems(self.choices)
            self.SetValue([name, color])

        self._set_target_id(self.db_obj, db_id)
        self.db_obj.table.db.mainframe.editor3d.Refresh()
